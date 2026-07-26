"""
core.py — shared ATS engine
----------------------------
File parsing, resume scoring, and Q&A logic used by BOTH:
  - app.py (the Flask web app)
  - telegram_bot.py (the Telegram bot)

Keeping this in one place means both front-ends behave identically and
any future front-end (Discord, Slack, WhatsApp) can reuse it too.
"""

import os

import io
import json
import re
from urllib import response
import pdfplumber
import docx
from groq import Groq
from dotenv import load_dotenv

load_dotenv()

# ---- Gemini client ----
# Get a free API key at https://aistudio.google.com/app/apikey (no credit card needed)
MODEL = "llama-3.3-70b-versatile"

client = Groq(
    api_key=os.getenv("GROQ_API_KEY")
)


# ---------------------------------------------------------------------
# FILE PARSING
# ---------------------------------------------------------------------
def extract_text_from_bytes(file_bytes, filename):
    """Extract text from raw file bytes (used by the Telegram bot)."""
    filename_lower = filename.lower()

    if filename_lower.endswith(".pdf"):
        text = []
        with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
            for page in pdf.pages:
                page_text = page.extract_text()
                if page_text:
                    text.append(page_text)
        return "\n".join(text)

    elif filename_lower.endswith(".docx"):
        document = docx.Document(io.BytesIO(file_bytes))
        return "\n".join(p.text for p in document.paragraphs)

    elif filename_lower.endswith(".txt"):
        return file_bytes.decode("utf-8", errors="ignore")

    else:
        return ""  # unsupported file type


def extract_text(file_storage):
    """Extract text from a Flask FileStorage object (used by the web app)."""
    filename = file_storage.filename
    file_bytes = file_storage.read()
    return extract_text_from_bytes(file_bytes, filename)


# ---------------------------------------------------------------------
# SCORING LOGIC
# ---------------------------------------------------------------------
def score_resume(jd_text, resume_text, resume_name):
    """
    Sends the JD + one resume to Gemini and asks for a structured
    JSON scorecard. Returns a Python dict.

    Uses low temperature + explicit scoring rules so that trivial edits
    (formatting, rewording, typo fixes) don't shift the score — only
    genuine changes in substance (skills, experience, qualifications) should.
    """
    prompt = f"""You are an ATS (Applicant Tracking System) resume screener.

Compare the RESUME below against the JOB DESCRIPTION and evaluate the match.

SCORING RULES (follow strictly, for consistency):
- Score based ONLY on substantive content: skills, years of experience,
  qualifications, tools/technologies, responsibilities, and achievements.
- IGNORE formatting, word choice, phrasing, resume length, typos, or
  section ordering — these must NOT affect the score.
- Two resumes with the same underlying skills/experience but different
  wording or formatting should receive the same score.
- Be conservative and deterministic: base the score on clear evidence in
  the text, not assumptions about what the candidate "probably" also knows.

JOB DESCRIPTION:
{jd_text}

RESUME ({resume_name}):
{resume_text}

Respond with ONLY valid JSON (no markdown fences, no preamble) in exactly this shape:
{{
  "match_score": <integer 0-100>,
  "matched_skills": [<skills/requirements the resume already satisfies>],
  "missing_skills": [<skills/requirements from the JD that are missing or weak>],
  "strengths": [<short bullet points of what this candidate already has going for them>],
  "improvements": [<specific, actionable suggestions to improve the resume for THIS job>],
  "summary": "<2-3 sentence overall assessment>"
}}
"""

    response = client.chat.completions.create(
    model=MODEL,
    messages=[
        {
            "role": "user",
            "content": prompt
        }
    ],
    temperature=0.1,
)

    raw_text = response.choices[0].message.content.strip()
    raw_text = re.sub(r"^```json|```$", "", raw_text, flags=re.MULTILINE).strip()

    try:
        data = json.loads(raw_text)
    except json.JSONDecodeError:
        data = {
            "match_score": 0,
            "matched_skills": [],
            "missing_skills": [],
            "strengths": [],
            "improvements": ["Could not parse model response. Try again."],
            "summary": "Error parsing response from the model.",
        }

    data["resume_name"] = resume_name
    return data


# ---------------------------------------------------------------------
# COMPARATIVE RANKING - explain who's better and why, across all resumes
# ---------------------------------------------------------------------
def rank_resumes(results):
    """
    Takes the list of already-scored resumes (dicts from score_resume) and
    asks Gemini for a short comparative summary: who's the strongest match
    and why, referencing the actual scores/gaps already computed.
    Returns a plain-text summary string.
    """
    if len(results) < 2:
        return ""  # nothing to compare with only one resume

    listing = []
    for r in results:
        listing.append(
            f"- {r['resume_name']}: score {r['match_score']}/100. "
            f"Matched: {', '.join(r['matched_skills']) or 'none'}. "
            f"Missing: {', '.join(r['missing_skills']) or 'none'}."
        )
    listing_text = "\n".join(listing)

    prompt = f"""Here are ATS scoring results for multiple candidates against the same job:

{listing_text}

Write a short (3-5 sentence) comparative summary ranking these candidates
from strongest to weakest match, explaining briefly WHY the top candidate(s)
are ahead of the others. Be specific and reference the scores/gaps above.
Do not repeat the raw list — write it as a narrative summary.

FORMATTING: Plain text only. Do not use markdown — no asterisks, no bold
(**), no headers, no bullet symbols. Write it as normal flowing prose.
"""

    response = client.chat.completions.create(
    model=MODEL,
    messages=[
        {
            "role": "user",
            "content": prompt
        }
    ],
    temperature=0.2,
)

    return response.choices[0].message.content.strip()


# ---------------------------------------------------------------------
# CHATBOT Q&A
# ---------------------------------------------------------------------
def answer_question(question, jd_text, resumes, history=None):
    """
    jd_text: str
    resumes: dict {filename: text}
    history: optional list of (question, answer) tuples from earlier in
             this conversation, used so follow-up questions make sense.

    Answers using the uploaded JD/resumes as the primary source of truth
    for anything about the documents themselves, but is allowed to use
    general knowledge for advice-type questions (e.g. "what courses should
    I take to match this role") — as long as it ties that advice back to
    the specific gaps found in the documents.
    """
    context_parts = []
    if jd_text:
        context_parts.append(f"JOB DESCRIPTION:\n{jd_text}")

    for name, text in resumes.items():
        context_parts.append(f"RESUME — {name}:\n{text}")

    context = "\n\n---\n\n".join(context_parts)

    history_text = ""
    if history:
        turns = []
        for q, a in history[-5:]:  # keep the last 5 turns to bound prompt size
            turns.append(f"Q: {q}\nA: {a}")
        history_text = "PREVIOUS CONVERSATION (for context on follow-up questions):\n" + "\n\n".join(turns) + "\n\n"

    prompt = f"""You are an assistant helping with a job description and a set of
uploaded resumes.

For any factual question about the documents themselves (skills listed,
experience mentioned, what a resume says, etc.), base your answer strictly
on the documents below — if it isn't there, say so instead of guessing.

For advice-type questions (e.g. "what courses should I take to match this
role", "how can I improve my chances", "what skills are worth learning"),
you MAY use your general knowledge to give real, useful suggestions — but
ground the advice in the specific gaps you see between the resume(s) and
the job description, rather than generic advice.

If the question is a follow-up (e.g. "which of those is most important",
"tell me more about the second one"), use the previous conversation below
to understand what it's referring to.

{history_text}DOCUMENTS:
{context}

QUESTION: {question}

Answer clearly and concisely.

FORMATTING: Plain text only. Do not use markdown — no asterisks, no bold
(**), no headers, no inline bullet symbols. If you're listing multiple
points (e.g. several course suggestions), put each one on its own line
starting with a dash, like:
- First point here
- Second point here
Otherwise just write normal flowing sentences.
"""

    response = client.chat.completions.create(
    model=MODEL,
    messages=[
        {
            "role": "user",
            "content": prompt
        }
    ],
    temperature=0.4,
)

    return response.choices[0].message.content.strip()