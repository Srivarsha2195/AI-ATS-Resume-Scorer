"""
telegram_bot.py — ATS Resume Scorer, Telegram front-end
----------------------------------------------------------
Reuses core.py (same logic as the web app) so the scoring behavior is
identical — this file is just the "adapter" that connects Telegram to it.

How to use it in a chat:
  /start          - show instructions
  /jd             - switch to "JD mode": the next file(s) you send become the job description
  /resumes        - switch to "resume mode" (default): the next file(s) you send are resumes
  /score          - score all uploaded resumes against the current JD
  /reset          - clear everything and start over
  (plain text)    - ask a question about the uploaded JD/resumes (after scoring)

Run with:
    python telegram_bot.py
"""

import os
from dotenv import load_dotenv

load_dotenv()
import asyncio
import logging
from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

from core import extract_text_from_bytes, score_resume, answer_question, rank_resumes

logging.basicConfig(level=logging.INFO)

TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")

# Per-chat storage: {chat_id: {"jd_text": str, "resumes": {filename: text}, "mode": "jd"|"resume"}}
CHATS = {}


def get_chat_data(chat_id):
    if chat_id not in CHATS:
     CHATS[chat_id] = {
    "jd_text": "",
    "resumes": {},
    "mode": "resume",
    "history": []
}   
    return CHATS[chat_id]


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "👋 ATS Resume Scorer bot\n\n"
        "How to use:\n"
        "1. /jd then upload your job description file (PDF/DOCX/TXT)\n"
        "2. /resumes then upload one or more resume files\n"
        "3. /score to get ranked scorecards for every resume\n"
        "4. After scoring, just type a question to ask about any of the files\n"
        "5. /reset to start over\n"
    )


async def set_jd_mode(update: Update, context: ContextTypes.DEFAULT_TYPE):
    data = get_chat_data(update.effective_chat.id)
    data["mode"] = "jd"
    await update.message.reply_text("📋 JD mode on — send the job description file now.")


async def set_resume_mode(update: Update, context: ContextTypes.DEFAULT_TYPE):
    data = get_chat_data(update.effective_chat.id)
    data["mode"] = "resume"
    await update.message.reply_text("📄 Resume mode on — send resume file(s) now (one or several).")


async def reset(update: Update, context: ContextTypes.DEFAULT_TYPE):
    CHATS[update.effective_chat.id] = {
    "jd_text": "",
    "resumes": {},
    "mode": "resume",
    "history": []
}
    await update.message.reply_text("🔄 Cleared. Start again with /jd or /resumes.")


async def handle_document(update: Update, context: ContextTypes.DEFAULT_TYPE):
    data = get_chat_data(update.effective_chat.id)
    doc = update.message.document
    filename = doc.file_name

    tg_file = await doc.get_file()
    file_bytes = bytes(await tg_file.download_as_bytearray())

    text = extract_text_from_bytes(file_bytes, filename)
    if not text.strip():
        await update.message.reply_text(f"⚠️ Couldn't extract text from {filename} (unsupported or empty).")
        return

    if data["mode"] == "jd":
        data["jd_text"] = (data["jd_text"] + "\n\n" + text).strip()
        await update.message.reply_text(f"✅ Added to job description: {filename}")
    else:
        data["resumes"][filename] = text
        await update.message.reply_text(f"✅ Added resume: {filename} (total: {len(data['resumes'])})")


async def _keep_typing(chat, stop_event):
    """Keeps sending the 'typing...' indicator until stop_event is set."""
    while not stop_event.is_set():
        await chat.send_action("typing")
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=4)
        except asyncio.TimeoutError:
            pass


async def score_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    data = get_chat_data(update.effective_chat.id)

    if not data["jd_text"]:
        await update.message.reply_text("⚠️ No job description yet. Use /jd then upload a file first.")
        return
    if not data["resumes"]:
        await update.message.reply_text("⚠️ No resumes yet. Use /resumes then upload file(s) first.")
        return

    n = len(data["resumes"])
    await update.message.reply_text(f"⏳ Scoring {n} resume(s) in parallel — should take under a minute.")

    stop_typing = asyncio.Event()
    typing_task = asyncio.create_task(_keep_typing(update.message.chat, stop_typing))

    try:
        loop = asyncio.get_running_loop()

        # Run all resume scoring calls concurrently instead of one-by-one —
        # this is the main speedup, since each call to the AI model takes a
        # few seconds and doing them sequentially adds them all up.
        tasks = [
            loop.run_in_executor(None, score_resume, data["jd_text"], resume_text, filename)
            for filename, resume_text in data["resumes"].items()
        ]
        results = await asyncio.gather(*tasks)
        results = list(results)
        results.sort(key=lambda r: r.get("match_score", 0), reverse=True)

        comparison = ""
        if len(results) > 1:
            comparison = await loop.run_in_executor(None, rank_resumes, results)
    finally:
        stop_typing.set()
        await typing_task

    for r in results:
        message = (
            f"*{r['resume_name']}* — {r['match_score']}/100\n\n"
            f"{r['summary']}\n\n"
            f"✅ *Matched:* {', '.join(r['matched_skills']) or 'None'}\n\n"
            f"⚠️ *Missing:* {', '.join(r['missing_skills']) or 'None'}\n\n"
            f"💪 *Strengths:* {', '.join(r['strengths']) or 'None'}\n\n"
            f"💡 *Improve:* {', '.join(r['improvements']) or 'None'}"
        )
        await update.message.reply_text(message, parse_mode="Markdown")

    if comparison:
        await update.message.reply_text(f"🏆 *Comparative ranking*\n\n{comparison}", parse_mode="Markdown")

    await update.message.reply_text("You can now ask questions about these files — just type them.")


async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    data = get_chat_data(update.effective_chat.id)
    question = update.message.text.strip()

    if not data["jd_text"] and not data["resumes"]:
        await update.message.reply_text("Upload a JD and resumes first (see /start for instructions).")
        return

        await update.message.chat.send_action("typing")

        loop = asyncio.get_running_loop()

        try:
            answer = await loop.run_in_executor(
                None,
                answer_question,
                question,
                data["jd_text"],
                data["resumes"],
                data["history"],
            )
        except Exception as e:
            answer = f"Sorry, something went wrong: {e}"

        await update.message.reply_text(answer)
        data["history"].append((question, answer))

        # Keep only the latest 10 conversation turns
        if len(data["history"]) > 10:
           data["history"] = data["history"][-10:]

def main():
    if not TOKEN:
        raise RuntimeError("Set the TELEGRAM_BOT_TOKEN environment variable before running this.")

    app = (
    Application.builder()
    .token(TOKEN)
    .read_timeout(60)
    .write_timeout(60)
    .connect_timeout(60)
    .pool_timeout(60)
    .build()
)
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("jd", set_jd_mode))
    app.add_handler(CommandHandler("resumes", set_resume_mode))
    app.add_handler(CommandHandler("score", score_command))
    app.add_handler(CommandHandler("reset", reset))
    app.add_handler(MessageHandler(filters.Document.ALL, handle_document))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))

    print("Bot is running. Press Ctrl+C to stop.")
    app.run_polling()


if __name__ == "__main__":
    main()
