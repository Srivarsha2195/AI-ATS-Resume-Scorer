# ATS Resume Scorer — Setup Guide (from scratch)

This runs on your own computer. Follow these steps in order.

## Step 1 — Install Python (skip if already installed)
- Go to https://www.python.org/downloads/
- Download and install Python 3.10 or newer
- **Windows only:** during install, check the box "Add Python to PATH"
- Verify it worked — open a terminal (Mac: Terminal app, Windows: Command Prompt) and run:
  ```
  python3 --version
  ```
  (On Windows it might just be `python --version`)

## Step 2 — Get the project files
Put `app.py`, `requirements.txt`, and this README into one folder, e.g. `ats-app`.

## Step 3 — Open a terminal in that folder
- Mac: right-click the folder → "New Terminal at Folder" (or `cd` into it)
- Windows: open Command Prompt, then `cd path\to\ats-app`

## Step 4 — Create a virtual environment (keeps dependencies isolated)
```
python3 -m venv venv
```
Activate it:
- Mac/Linux: `source venv/bin/activate`
- Windows: `venv\Scripts\activate`

You'll know it worked because your terminal prompt will show `(venv)` at the start.

## Step 5 — Install the required packages
```
pip install -r requirements.txt
```

## Step 6 — Get a free Gemini API key
1. Go to https://aistudio.google.com/app/apikey
2. Sign in with a Google account
3. Click "Create API key"
4. Copy the key that's shown

**No credit card required** — Google's free tier gives you real usage limits (enough for testing and small projects) on the Gemini Flash model this app uses.

## Step 7 — Set your API key as an environment variable
- Mac/Linux:
  ```
  export GEMINI_API_KEY=your-key-here
  ```
- Windows (Command Prompt):
  ```
  set GEMINI_API_KEY=your-key-here
  ```
Do this in the same terminal window you'll run the app from.

## Step 8 — Run the app
```
python3 app.py
```
You should see something like:
```
 * Running on http://127.0.0.1:5000
```

## Step 9 — Use it
1. Open http://127.0.0.1:5000 in your browser
2. Paste the job description text
3. Select multiple resume files (PDF, DOCX, or TXT)
4. Click "Score Resumes"
5. You'll get a ranked scorecard for each resume: match score, matched skills, missing skills, strengths, and specific improvement suggestions

---

## Telegram bot (Phase 2)
The scoring/Q&A logic now lives in `core.py`, shared by both the web app
(`app.py`) and the Telegram bot (`telegram_bot.py`) — same engine, different
front door.

### Setup
1. Open Telegram, message **@BotFather**, send `/newbot`, follow the prompts
2. Copy the token it gives you (looks like `123456:AAExxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx`)
3. **Never paste this token into a chat with anyone (including AI assistants) after you've generated it for real use** — treat it like a password. If you ever do expose it, revoke it via BotFather (`/mybots` → your bot → API Token → Revoke) and generate a new one.
4. In your terminal (with `(venv)` active), set it:
   ```
   export TELEGRAM_BOT_TOKEN=your-token-here
   ```
   (Windows: `set TELEGRAM_BOT_TOKEN=your-token-here`)
5. Make sure `GEMINI_API_KEY` is also still set in the same terminal (Step 7 earlier)
6. Install the new dependency:
   ```
   pip install -r requirements.txt
   ```
7. Run the bot:
   ```
   python3 telegram_bot.py
   ```
   You should see `Bot is running. Press Ctrl+C to stop.`

### Using it
Open Telegram, find your bot by the username you gave it, and send `/start`.
Then:
1. `/jd` → upload your job description file
2. `/resumes` → upload one or more resume files
3. `/score` → get ranked scorecards right in the chat
4. Type any question about the files — the bot answers using them as context
5. `/reset` → clear everything and start a new batch

The web app (`app.py`) and the bot can be run at the same time in two
separate terminals — they don't interfere with each other.

## Troubleshooting
- **"No module named flask" etc.** → make sure you activated the venv (Step 4) before installing (Step 5)
- **"GEMINI_API_KEY not set" or auth error** → repeat Step 7 in the same terminal you're running the app from
- **Rate limit / 429 error** → the free tier has per-minute request limits. If you're scoring many resumes at once, wait a minute and try again, or score a few at a time.
- **PDF text comes out empty** → the PDF might be a scanned image rather than real text; those need OCR, which isn't included yet
