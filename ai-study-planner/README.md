# StudyPilot: AI-Powered Study Planner

A GenAI lab project. It's a Flask web app that uses **Google Gemini** to build day-by-day study schedules, write practice quizzes on any topic and track your progress.

## Features

| Feature | What it does | Where GenAI is used |
|---|---|---|
| **AI study schedule** | Enter subjects, exam dates, difficulty, topics and daily hours. You get a dated plan with sessions (learn / practice / revise) and personalised tips. | Gemini creates the schedule as structured JSON |
| **AI quiz generator** | Enter any topic, pick a difficulty and a number of questions. You get MCQs with instant marking and explanations. | Gemini writes questions, options, answers and explanations |
| **Progress tracker** | Tick off tasks and see completion per subject, hours planned vs done, and your quiz score history (with charts). | Uses data from the two features above |

The app also has an **offline demo mode**. With no API key, a rule-based planner and a small sample question bank stand in, so the app always runs.

## Tech stack

- **Backend:** Python 3.10+, Flask
- **GenAI:** Google Gemini API (`google-genai` SDK, model `gemini-2.5-flash`)
- **Database:** SQLite (built into Python)
- **Frontend:** HTML, CSS, JavaScript (Jinja templates), Chart.js

## Project structure

```
ai-study-planner/
├── app.py              # Flask routes (pages + JSON API)
├── ai_engine.py        # Prompts, Gemini calls, output validation, offline fallback
├── database.py         # SQLite schema and queries
├── templates/          # base, index (planner), plan, quiz, progress pages
├── static/style.css    # Styling
├── requirements.txt
├── .env.example        # Copy to .env and add your API key
└── VIVA_QA.md          # Viva preparation questions & answers
```

## Setup (about 5 minutes)

```bash
# 1. Go into the project folder
cd ai-study-planner

# 2. Create a virtual environment (recommended)
python -m venv venv
venv\Scripts\activate          # Windows
# source venv/bin/activate     # macOS / Linux

# 3. Install dependencies
pip install -r requirements.txt

# 4. Add your Gemini API key
copy .env.example .env         # Windows   (macOS/Linux: cp .env.example .env)
#    then open .env and paste your key after GEMINI_API_KEY=
#    Get a free key: https://aistudio.google.com/apikey

# 5. Run
python app.py
```

Open **http://127.0.0.1:5000**. The badge in the top-right shows **"Gemini connected"** when your key is loaded, or **"Demo mode"** if it isn't.

> If Gemini returns a "model not found" error, Google has retired that model. Set `GEMINI_MODEL` in `.env` to a current one (see the model list in Google AI Studio).

## How it works

```
 Browser (form) ──► Flask route ──► ai_engine.py
                                      │ 1. Build prompt from user inputs (prompt engineering)
                                      │ 2. Call Gemini with response_mime_type = JSON
                                      │ 3. Parse + validate JSON (dates, hour limits, exam dates)
                                      │ 4. If anything fails → offline rule-based fallback
                                      ▼
                                  database.py (SQLite) ──► rendered page / JSON to browser
```

**Prompt engineering techniques used:**
- **Role prompting:** "You are an expert academic study planner".
- **Explicit constraints:** hour cap, no study after an exam date, revision the day before an exam.
- **Structured output:** an exact JSON schema in the prompt, plus Gemini's JSON response mode.
- **Low temperature (0.4):** consistent, rule-following output.

**Guardrails:** the app never trusts the model's output blindly. `_validate_plan` drops tasks with bad dates, tasks after an exam, and tasks that go over the daily hours. `_validate_quiz` keeps only questions with exactly 4 options and a valid answer index.

## Demo script for the lab

1. Show the badge reading "Gemini connected".
2. Create a plan with 3 subjects, for example DBMS (medium), OS (hard), ML (hard), with exams 5, 8 and 11 days away.
3. Point out that hard subjects get more hours, there's a revision day before each exam, and the AI tips.
4. Tick a few tasks and open **Progress** to show the charts.
5. Click **"quiz me"** on a task, take the quiz and show the explanations, then show the score on the Progress page.

## Future scope

- User login so several students can use it
- Calendar export (Google Calendar / .ics)
- Re-planning missed days automatically
- Making quizzes from your uploaded notes or PDFs (RAG)
- Email or WhatsApp reminders
