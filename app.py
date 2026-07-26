"""
ATS Resume Scorer - Web App
----------------------------
Upload a Job Description + multiple resumes.
Uses core.py for all parsing/scoring/Q&A logic (shared with the Telegram bot).

Run with:
    python app.py
Then open http://127.0.0.1:5000 in your browser.
"""

import os
import uuid
from flask import Flask, request, render_template_string, jsonify, session
from core import extract_text, score_resume, answer_question, rank_resumes

app = Flask(__name__)

# Needed so Flask can set a secure session cookie per browser.
# In production you'd set this via an environment variable instead.
app.secret_key = os.environ.get("FLASK_SECRET_KEY", os.urandom(24))

# ---- Per-session in-memory store ----
# Each browser gets its own private slot here, identified by a random ID
# stored in their session cookie. This means multiple people can use the
# app at the same time without overwriting each other's uploaded files.
# (Still resets if the server restarts — for real production use, you'd
# swap this dict for a database like Postgres or Redis.)
SESSIONS = {}  # {session_id: {"jd_text": ..., "resumes": {...}, "history": [...]}}


def get_session_data():
    """Returns (and creates if needed) this browser's private data slot."""
    if "sid" not in session:
        session["sid"] = str(uuid.uuid4())
    sid = session["sid"]
    if sid not in SESSIONS:
        SESSIONS[sid] = {"jd_text": "", "resumes": {}, "history": []}
    return SESSIONS[sid]

UPLOAD_PAGE = """
<!doctype html>
<html>
<head>
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>ATS Resume Scorer</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@500;700&family=Inter:wght@400;500;600&family=JetBrains+Mono:wght@500;600&display=swap" rel="stylesheet">
  <style>
    :root {
      --bg: #F4F2EA;
      --ink: #1B1A17;
      --ink-soft: #6B6A63;
      --panel: #FFFFFF;
      --border: #E3E0D3;
      --accent: #10664F;
      --accent-ink: #0B4636;
      --accent-soft: #E3F3EC;
    }
    * { box-sizing: border-box; }
    body {
      background: var(--bg); color: var(--ink);
      font-family: 'Inter', sans-serif;
      margin: 0; padding: 64px 24px 80px;
    }
    .wrap { max-width: 760px; margin: 0 auto; }
    .eyebrow {
      font-family: 'JetBrains Mono', monospace; font-size: 12px; font-weight: 600;
      letter-spacing: 0.14em; text-transform: uppercase; color: var(--accent-ink);
      display: flex; align-items: center; gap: 8px; margin-bottom: 14px;
    }
    .eyebrow::before { content: ''; width: 8px; height: 8px; background: var(--accent); border-radius: 50%; display: inline-block; }
    h1 {
      font-family: 'Space Grotesk', sans-serif; font-weight: 700;
      font-size: 40px; line-height: 1.15; margin: 0 0 12px;
    }
    .lede { color: var(--ink-soft); font-size: 16px; line-height: 1.6; margin: 0 0 40px; max-width: 520px; }

    form { display: flex; flex-direction: column; gap: 20px; }
    .panel {
      background: var(--panel); border: 1px solid var(--border); border-radius: 14px;
      padding: 22px 24px;
    }
    .panel-label {
      font-weight: 600; font-size: 14px; margin: 0 0 4px; display: block;
    }
    .panel-hint { font-size: 13px; color: var(--ink-soft); margin: 0 0 14px; }

    textarea {
      width: 100%; min-height: 130px; padding: 12px 14px; font-size: 14px;
      font-family: 'Inter', sans-serif; color: var(--ink);
      border: 1px solid var(--border); border-radius: 8px; resize: vertical;
      background: #FCFBF8;
    }
    textarea:focus, input[type=file]:focus-within { outline: 2px solid var(--accent); outline-offset: 1px; }

    .dropzone {
      border: 1.5px dashed var(--border); border-radius: 10px; padding: 18px;
      background: #FCFBF8; display: flex; align-items: center; gap: 12px;
      transition: border-color .15s ease;
    }
    .dropzone:hover { border-color: var(--accent); }
    .dropzone svg { flex-shrink: 0; color: var(--accent); }
    .dropzone input[type=file] { font-size: 13px; font-family: 'Inter', sans-serif; width: 100%; }

    .divider-row { display: flex; align-items: center; gap: 12px; color: var(--ink-soft); font-size: 12px; margin: -4px 0; }
    .divider-row::before, .divider-row::after { content: ''; flex: 1; height: 1px; background: var(--border); }

    button[type=submit] {
      margin-top: 8px; padding: 14px 22px; font-size: 15px; font-weight: 600;
      font-family: 'Inter', sans-serif; color: #fff; background: var(--accent);
      border: none; border-radius: 9px; cursor: pointer; letter-spacing: 0.01em;
      transition: background .15s ease, transform .1s ease;
    }
    button[type=submit]:hover { background: var(--accent-ink); }
    button[type=submit]:active { transform: scale(0.99); }
  </style>
</head>
<body>
  <div class="wrap">
    <div class="eyebrow">ATS engine</div>
    <h1>Get your resume score.</h1>
    <p class="lede">Upload a job description and one or more resumes. Get a consistent match score for each, a side-by-side ranking, and specific suggestions to close the gap.</p>

    <form action="/score" method="post" enctype="multipart/form-data">
      <div class="panel">
        <label class="panel-label" for="jd_text">Job description</label>
        <p class="panel-hint">Paste the text, or upload a file below — whichever's easier.</p>
        <textarea id="jd_text" name="jd_text" placeholder="Paste the job description here..."></textarea>
        <div style="height:14px"></div>
        <div class="dropzone">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/></svg>
          <input type="file" name="jd_files" multiple accept=".pdf,.docx,.txt">
        </div>
      </div>

      <div class="panel">
        <label class="panel-label">Resumes</label>
        <p class="panel-hint">Select multiple PDF, DOCX, or TXT files — one score per resume.</p>
        <div class="dropzone">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/></svg>
          <input type="file" name="resumes" multiple required accept=".pdf,.docx,.txt">
        </div>
      </div>

      <button type="submit">Score resumes →</button>
    </form>
  </div>
</body>
</html>
"""

RESULTS_PAGE = """
<!doctype html>
<html>
<head>
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>ATS Results</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@500;700&family=Inter:wght@400;500;600&family=JetBrains+Mono:wght@500;600&display=swap" rel="stylesheet">
  <style>
    :root {
      --bg: #F4F2EA;
      --ink: #1B1A17;
      --ink-soft: #6B6A63;
      --panel: #FFFFFF;
      --border: #E3E0D3;
      --accent: #10664F;
      --accent-ink: #0B4636;
      --accent-soft: #E3F3EC;
      --amber: #8A5A0B;
      --amber-soft: #FAEEDA;
      --coral: #A32D2D;
      --coral-soft: #FCEBEB;
    }
    * { box-sizing: border-box; }
    body {
      background: var(--bg); color: var(--ink);
      font-family: 'Inter', sans-serif;
      margin: 0; padding: 56px 20px 100px;
    }
    .wrap { max-width: 780px; margin: 0 auto; }
    .eyebrow {
      font-family: 'JetBrains Mono', monospace; font-size: 12px; font-weight: 600;
      letter-spacing: 0.14em; text-transform: uppercase; color: var(--accent-ink);
      display: flex; align-items: center; gap: 8px; margin-bottom: 12px;
    }
    .eyebrow::before { content: ''; width: 8px; height: 8px; background: var(--accent); border-radius: 50%; display: inline-block; }
    h1 { font-family: 'Space Grotesk', sans-serif; font-weight: 700; font-size: 32px; margin: 0 0 32px; }

    .ranking-card {
      background: var(--accent-soft); border: 1px solid var(--accent);
      border-radius: 14px; padding: 22px 24px; margin-bottom: 24px;
    }
    .ranking-card h2 {
      font-family: 'Space Grotesk', sans-serif; font-size: 16px; margin: 0 0 8px; color: var(--accent-ink);
    }
    .ranking-card p { margin: 0; font-size: 14.5px; line-height: 1.6; color: var(--ink); white-space: pre-line; }

    .card {
      background: var(--panel); border: 1px solid var(--border); border-radius: 14px;
      padding: 24px; margin-bottom: 20px;
    }
    .card-head { display: flex; align-items: center; gap: 18px; margin-bottom: 16px; }
    .ring {
      --pct: 0;
      width: 68px; height: 68px; border-radius: 50%; flex-shrink: 0;
      background: conic-gradient(var(--ring-color, var(--accent)) calc(var(--pct) * 3.6deg), #EDEAE0 0deg);
      display: flex; align-items: center; justify-content: center; position: relative;
    }
    .ring::before { content: ''; position: absolute; inset: 6px; background: var(--panel); border-radius: 50%; }
    .ring span {
      position: relative; z-index: 1; font-family: 'JetBrains Mono', monospace;
      font-weight: 600; font-size: 15px; color: var(--ring-color, var(--accent));
    }
    .card-head h2 { font-family: 'Space Grotesk', sans-serif; font-size: 18px; margin: 0 0 3px; }
    .card-head .summary { font-size: 13.5px; color: var(--ink-soft); line-height: 1.5; margin: 0; }

    .section-label {
      font-family: 'JetBrains Mono', monospace; font-size: 11px; font-weight: 600;
      letter-spacing: 0.08em; text-transform: uppercase; color: var(--ink-soft);
      margin: 18px 0 8px;
    }
    .chips { display: flex; flex-wrap: wrap; gap: 6px; }
    .chip {
      font-size: 12.5px; padding: 5px 11px; border-radius: 999px; font-weight: 500;
    }
    .chip.good { background: var(--accent-soft); color: var(--accent-ink); }
    .chip.gap { background: var(--coral-soft); color: var(--coral); }
    ul.plain { margin: 0; padding-left: 18px; font-size: 13.5px; line-height: 1.7; color: var(--ink); }

    #chat-box {
      background: var(--panel); border: 1px solid var(--border); border-radius: 14px;
      padding: 22px 24px; margin-top: 32px;
    }
    #chat-box h2 { font-family: 'Space Grotesk', sans-serif; font-size: 17px; margin: 0 0 14px; }
    #chat-log {
      height: 320px; overflow-y: auto; margin-bottom: 14px; padding-right: 6px;
    }
    .msg {
      font-size: 14px; line-height: 1.5; padding: 10px 14px; border-radius: 10px;
      max-width: 88%; margin-bottom: 10px; white-space: pre-line; word-wrap: break-word;
    }
    .msg:last-child { margin-bottom: 0; }
    .msg.user { margin-left: auto; background: var(--ink); color: #fff; }
    .msg.bot { margin-right: auto; background: #F1EFE6; color: var(--ink); }
    #chat-form { display: flex; gap: 8px; }
    #chat-input {
      flex: 1; padding: 11px 14px; font-size: 14px; font-family: 'Inter', sans-serif;
      border: 1px solid var(--border); border-radius: 8px; background: #FCFBF8;
    }
    #chat-input:focus { outline: 2px solid var(--accent); outline-offset: 1px; }
    #chat-send {
      padding: 11px 20px; font-weight: 600; font-size: 14px; color: #fff;
      background: var(--accent); border: none; border-radius: 8px; cursor: pointer;
    }
    #chat-send:hover { background: var(--accent-ink); }

    .back-link {
      display: inline-block; margin-top: 28px; font-size: 14px; color: var(--ink-soft);
      text-decoration: none; font-weight: 500;
    }
    .back-link:hover { color: var(--ink); }
  </style>
</head>
<body>
  <div class="wrap">
    <div class="eyebrow">Results</div>
    <h1>Scorecards</h1>

    {% if comparison %}
      <div class="ranking-card">
        <h2>Comparative ranking</h2>
        <p>{{ comparison }}</p>
      </div>
    {% endif %}

    {% for r in results %}
      {% set band = 'good' if r.match_score >= 75 else ('mid' if r.match_score >= 50 else 'bad') %}
      {% set ring_color = '#10664F' if band == 'good' else ('#8A5A0B' if band == 'mid' else '#A32D2D') %}
      <div class="card">
        <div class="card-head">
          <div class="ring" style="--pct: {{ r.match_score }}; --ring-color: {{ ring_color }};">
            <span>{{ r.match_score }}</span>
          </div>
          <div>
            <h2>{{ r.resume_name }}</h2>
            <p class="summary">{{ r.summary }}</p>
          </div>
        </div>

        <div class="section-label">Matched</div>
        <div class="chips">
          {% for s in r.matched_skills %}<span class="chip good">{{ s }}</span>{% endfor %}
          {% if not r.matched_skills %}<span class="chip good">None found</span>{% endif %}
        </div>

        <div class="section-label">Missing / weak</div>
        <div class="chips">
          {% for s in r.missing_skills %}<span class="chip gap">{{ s }}</span>{% endfor %}
          {% if not r.missing_skills %}<span class="chip gap">None</span>{% endif %}
        </div>

        <div class="section-label">Strengths</div>
        <ul class="plain">{% for s in r.strengths %}<li>{{ s }}</li>{% endfor %}</ul>

        <div class="section-label">Suggested improvements</div>
        <ul class="plain">{% for s in r.improvements %}<li>{{ s }}</li>{% endfor %}</ul>
      </div>
    {% endfor %}

    <div id="chat-box">
      <h2>Ask about these files</h2>
      <div id="chat-log"></div>
      <form id="chat-form">
        <input id="chat-input" type="text" placeholder="e.g. Which resume has the most AWS experience?" autocomplete="off">
        <button id="chat-send" type="submit">Ask</button>
      </form>
    </div>

    <a class="back-link" href="/">← Score more resumes</a>
  </div>

  <script>
    const form = document.getElementById('chat-form');
    const input = document.getElementById('chat-input');
    const log = document.getElementById('chat-log');

    function addMessage(who, text) {
      const div = document.createElement('div');
      div.className = 'msg ' + (who === 'You' ? 'user' : 'bot');
      div.textContent = text; // safe by default (no HTML injection); CSS white-space:pre-line shows real line breaks
      log.appendChild(div);
      log.scrollTop = log.scrollHeight;
    }

    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      const question = input.value.trim();
      if (!question) return;
      addMessage('You', question);
      input.value = '';
      addMessage('Bot', '…thinking…');

      const res = await fetch('/ask', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({question: question})
      });
      const data = await res.json();

      log.removeChild(log.lastChild);
      addMessage('Bot', data.answer);
    });
  </script>
</body>
</html>
"""


@app.route("/", methods=["GET"])
def index():
    return render_template_string(UPLOAD_PAGE)


@app.route("/score", methods=["POST"])
def score():
    jd_text = request.form.get("jd_text", "").strip()

    jd_files = request.files.getlist("jd_files")
    jd_file_texts = []
    for jf in jd_files:
        if jf and jf.filename:
            extracted = extract_text(jf).strip()
            if extracted:
                jd_file_texts.append(extracted)

    if jd_file_texts:
        combined = "\n\n".join(jd_file_texts)
        jd_text = f"{jd_text}\n\n{combined}".strip() if jd_text else combined

    if not jd_text:
        return "Error: please paste a job description or upload a JD file.", 400

    files = request.files.getlist("resumes")

    data = get_session_data()
    data["jd_text"] = jd_text
    data["resumes"] = {}
    data["history"] = []

    results = []
    for f in files:
        if not f.filename:
            continue
        resume_text = extract_text(f)
        if not resume_text.strip():
            continue
        data["resumes"][f.filename] = resume_text
        result = score_resume(jd_text, resume_text, f.filename)
        results.append(result)

    results.sort(key=lambda r: r.get("match_score", 0), reverse=True)

    comparison = rank_resumes(results) if len(results) > 1 else ""

    return render_template_string(RESULTS_PAGE, results=results, comparison=comparison)


@app.route("/ask", methods=["POST"])
def ask():
    req_data = request.get_json(silent=True) or {}
    question = req_data.get("question", "").strip()

    if not question:
        return jsonify({"answer": "Please type a question."})

    data = get_session_data()

    if not data["jd_text"] and not data["resumes"]:
        return jsonify({"answer": "Please upload and score a JD + resumes first."})

    try:
        answer = answer_question(question, data["jd_text"], data["resumes"], data["history"])
        data["history"].append((question, answer))
    except Exception as e:
        answer = f"Sorry, something went wrong answering that: {e}"

    return jsonify({"answer": answer})


if __name__ == "__main__":
    app.run(debug=True, port=5000)
