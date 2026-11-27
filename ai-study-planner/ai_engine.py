"""
GenAI layer: talks to Google Gemini to create study plans and quizzes.

If no GEMINI_API_KEY is set (or the API call fails), it falls back to a
rule-based offline generator so the app still works for a demo.
"""
import json
import os
import re
from datetime import date, timedelta

MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

_client = None


def _get_client():
    """Create the Gemini client once (lazy), or return None if unavailable."""
    global _client
    if _client is not None:
        return _client
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key or api_key == "your_api_key_here":
        return None
    try:
        from google import genai
        _client = genai.Client(api_key=api_key)
        return _client
    except ImportError:
        return None


def ai_available():
    return _get_client() is not None


def _ask_gemini_json(prompt):
    """Send a prompt to Gemini and parse the JSON reply."""
    client = _get_client()
    response = client.models.generate_content(
        model=MODEL,
        contents=prompt,
        config={"response_mime_type": "application/json", "temperature": 0.4},
    )
    text = response.text.strip()
    # Strip ```json fences in case the model adds them anyway
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.MULTILINE).strip()
    return json.loads(text)


# =====================================================================
# 1. STUDY PLAN
# =====================================================================
PLAN_PROMPT = """You are an expert academic study planner.
Create a realistic day-by-day study schedule for a student.

Start date: {start}
Last day of the plan: {end}
Available study hours per day: {hours}

Subjects (with exam date, difficulty and topics):
{subjects}

Rules:
- Schedule only between the start date and the last day (inclusive).
- Never schedule a subject after its exam date.
- Total hours per day must not exceed {hours}.
- Give harder subjects and nearer exams more time.
- Cover every topic at least once; split big topics across days.
- Put a "Revision" session for each subject on the day before its exam.
- Use activity types such as: Learn concepts, Practice problems, Make notes, Revision, Mock test.
- Hours should be in multiples of 0.5.

Reply ONLY with JSON in exactly this format:
{{
  "days": [
    {{"date": "YYYY-MM-DD",
      "tasks": [{{"subject": "...", "topic": "...", "activity": "...", "hours": 1.5}}]}}
  ],
  "tips": ["3 to 5 short, personalised study tips"]
}}"""


def _format_subjects(subjects):
    lines = []
    for s in subjects:
        lines.append(
            f"- {s['name']} | exam: {s['exam_date']} | difficulty: {s['difficulty']} | "
            f"topics: {', '.join(s['topics']) or 'general syllabus'}"
        )
    return "\n".join(lines)


def _validate_plan(data, start, end, hours, subjects):
    """Keep only well-formed tasks inside the allowed date range."""
    valid_subjects = {s["name"].lower(): s for s in subjects}
    days = []
    for day in data.get("days", []):
        try:
            d = date.fromisoformat(day["date"])
        except (KeyError, ValueError, TypeError):
            continue
        if not (start <= d <= end):
            continue
        tasks, used = [], 0.0
        for t in day.get("tasks", []):
            try:
                h = round(float(t["hours"]) * 2) / 2
            except (KeyError, ValueError, TypeError):
                continue
            subj = valid_subjects.get(str(t.get("subject", "")).lower())
            if subj and d > date.fromisoformat(subj["exam_date"]):
                continue  # never study a subject after its exam
            if h <= 0 or used + h > hours + 0.01:
                continue
            used += h
            tasks.append({
                "subject": str(t.get("subject", "General")),
                "topic": str(t.get("topic", "Study")),
                "activity": str(t.get("activity", "")),
                "hours": h,
            })
        if tasks:
            days.append({"date": d.isoformat(), "tasks": tasks})
    days.sort(key=lambda x: x["date"])
    tips = [str(x) for x in data.get("tips", [])][:5]
    return days, tips


def generate_study_plan(subjects, daily_hours, start):
    """
    subjects: list of {name, exam_date (YYYY-MM-DD), difficulty, topics[list]}
    Returns (days, tips, source) where source is 'gemini' or 'offline'.
    """
    end = max(date.fromisoformat(s["exam_date"]) for s in subjects)
    if ai_available():
        try:
            prompt = PLAN_PROMPT.format(
                start=start, end=end, hours=daily_hours,
                subjects=_format_subjects(subjects),
            )
            data = _ask_gemini_json(prompt)
            days, tips = _validate_plan(data, start, end, daily_hours, subjects)
            if days:
                return days, tips, "gemini"
        except Exception as exc:  # network error, bad JSON, quota, etc.
            print(f"[ai_engine] Gemini plan failed, using offline planner: {exc}")
    days, tips = _offline_plan(subjects, daily_hours, start)
    return days, tips, "offline"


def _offline_plan(subjects, daily_hours, start):
    """Rule-based fallback planner (weighted round-robin)."""
    weight = {"easy": 1, "medium": 2, "hard": 3}
    queues = {}
    for s in subjects:
        topics = s["topics"] or ["Syllabus overview", "Core concepts", "Practice problems"]
        # Hard subjects get each topic twice (learn + practice)
        acts = ["Learn concepts", "Practice problems"] if s["difficulty"] == "hard" else ["Learn concepts"]
        queues[s["name"]] = [(t, a) for t in topics for a in acts]

    end = max(date.fromisoformat(s["exam_date"]) for s in subjects)
    days, d = [], start
    while d <= end:
        tasks, left = [], daily_hours
        # Revision the day before each exam takes priority
        for s in subjects:
            exam = date.fromisoformat(s["exam_date"])
            if d == exam - timedelta(days=1) and left >= 1:
                h = min(2.0, left)
                tasks.append({"subject": s["name"], "topic": "Full syllabus",
                              "activity": "Revision", "hours": h})
                left -= h
        # Active subjects sorted by urgency (closer exam, harder = first)
        active = [s for s in subjects if date.fromisoformat(s["exam_date"]) > d]
        active.sort(key=lambda s: ((date.fromisoformat(s["exam_date"]) - d).days
                                   / weight.get(s["difficulty"], 2)))
        # Keep cycling through subjects until the day's hours are used up
        passes = 0
        while active and left >= 0.5 and passes < 4:
            for s in active:
                if left < 0.5:
                    break
                q = queues[s["name"]]
                topic, act = q.pop(0) if q else ("Previous topics", "Practice problems")
                h = min(1.5 if s["difficulty"] == "hard" else 1.0, left)
                tasks.append({"subject": s["name"], "topic": topic, "activity": act, "hours": h})
                left -= h
            passes += 1
        if tasks:
            days.append({"date": d.isoformat(), "tasks": tasks})
        d += timedelta(days=1)

    tips = [
        "Use the Pomodoro technique: 25 minutes focus, 5 minutes break.",
        "Start each day with the hardest subject while your mind is fresh.",
        "Test yourself with the Quiz page after finishing each topic.",
        "Sleep 7–8 hours, especially the night before an exam.",
    ]
    return days, tips


# =====================================================================
# 2. QUIZ GENERATOR
# =====================================================================
QUIZ_PROMPT = """You are an experienced teacher writing a multiple-choice quiz.
Topic: {topic}
Difficulty: {difficulty}
Number of questions: {n}

Rules:
- Each question has exactly 4 options and exactly one correct answer.
- Vary the position of the correct answer.
- Questions should test understanding, not just definitions.
- Give a one or two sentence explanation for the correct answer.

Reply ONLY with JSON in exactly this format:
{{"questions": [
  {{"question": "...", "options": ["A", "B", "C", "D"], "answer_index": 0, "explanation": "..."}}
]}}"""


def _validate_quiz(data, n):
    out = []
    for q in data.get("questions", []):
        opts = q.get("options", [])
        idx = q.get("answer_index")
        if (isinstance(q.get("question"), str) and isinstance(opts, list)
                and len(opts) == 4 and isinstance(idx, int) and 0 <= idx < 4):
            out.append({"question": q["question"], "options": [str(o) for o in opts],
                        "answer_index": idx, "explanation": str(q.get("explanation", ""))})
    return out[:n]


def generate_quiz(topic, n=5, difficulty="medium"):
    """Returns (questions, source)."""
    if ai_available():
        try:
            data = _ask_gemini_json(QUIZ_PROMPT.format(topic=topic, difficulty=difficulty, n=n))
            questions = _validate_quiz(data, n)
            if questions:
                return questions, "gemini"
        except Exception as exc:
            print(f"[ai_engine] Gemini quiz failed, using offline bank: {exc}")
    return _offline_quiz(topic, n), "offline"


# Small built-in question bank used only in offline/demo mode
_BANK = {
    "python": [
        ("Which keyword defines a function in Python?", ["func", "def", "function", "lambda"], 1,
         "'def' starts a function definition; 'lambda' creates small anonymous functions."),
        ("What is the output of len([1, [2, 3], 4])?", ["4", "3", "2", "Error"], 1,
         "The nested list counts as a single element, so there are 3 items."),
        ("Which data type is immutable?", ["list", "dict", "set", "tuple"], 3,
         "Tuples cannot be changed after creation."),
        ("What does 'pip' do?", ["Runs tests", "Installs packages", "Compiles code", "Formats code"], 1,
         "pip is Python's package installer."),
        ("What is 7 // 2 in Python 3?", ["3.5", "3", "4", "1"], 1,
         "'//' is floor division, so 7 // 2 = 3."),
    ],
    "dbms": [
        ("Which normal form removes partial dependency?", ["1NF", "2NF", "3NF", "BCNF"], 1,
         "2NF requires every non-key attribute to depend on the whole primary key."),
        ("Which SQL command removes a table completely?", ["DELETE", "TRUNCATE", "DROP", "REMOVE"], 2,
         "DROP deletes the table structure and data."),
        ("ACID: what does 'I' stand for?", ["Integrity", "Isolation", "Indexing", "Immutability"], 1,
         "Isolation means concurrent transactions don't interfere."),
        ("A foreign key refers to…", ["A unique index", "A primary key in another table", "A view", "A trigger"], 1,
         "A foreign key links to the primary key of another table."),
        ("Which join returns only matching rows?", ["LEFT JOIN", "RIGHT JOIN", "FULL JOIN", "INNER JOIN"], 3,
         "INNER JOIN keeps only rows that match in both tables."),
    ],
    "machine learning": [
        ("Which is a supervised learning algorithm?", ["K-Means", "PCA", "Linear Regression", "Apriori"], 2,
         "Linear regression learns from labelled data."),
        ("Overfitting means the model…", ["Is too simple", "Memorises training data", "Has no parameters", "Trains too fast"], 1,
         "An overfit model does well on training data but poorly on new data."),
        ("What is used to evaluate a classifier?", ["MSE", "Confusion matrix", "R-squared", "Elbow method"], 1,
         "A confusion matrix shows true/false positives and negatives."),
        ("What does a learning rate control?", ["Dataset size", "Step size of weight updates", "Number of layers", "Batch order"], 1,
         "It sets how big each gradient descent step is."),
        ("Which technique reduces overfitting?", ["More epochs", "Regularization", "Removing validation set", "Bigger model"], 1,
         "Regularization (L1/L2, dropout) penalises complexity."),
    ],
}


def _offline_quiz(topic, n):
    key = next((k for k in _BANK if k in topic.lower()), None)
    pool = _BANK[key] if key else [
        (f"[Demo mode] Add a GEMINI_API_KEY to get real questions about '{topic}'. "
         f"Which file should the key go in?", [".env", "app.py", "README.md", "style.css"], 0,
         "Copy .env.example to .env and paste your key there."),
    ]
    return [{"question": q, "options": o, "answer_index": a, "explanation": e}
            for q, o, a, e in pool[:n]]
