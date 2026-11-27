"""
AI-Powered Study Planner — Flask web application (GenAI Lab Project)
Run:  python app.py   then open http://127.0.0.1:5000
"""
import os
from collections import defaultdict
from datetime import date

from flask import Flask, flash, jsonify, redirect, render_template, request, url_for

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

import ai_engine
import database as db

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY", "dev-secret-key")
db.init_db()


@app.context_processor
def inject_globals():
    return {"ai_on": ai_engine.ai_available(), "today": date.today().isoformat()}


# ---------------- Dashboard / plan creation ----------------
@app.route("/")
def index():
    return render_template("index.html", plans=db.list_plans())


@app.route("/plan/new", methods=["POST"])
def new_plan():
    f = request.form
    names, exams = f.getlist("subject_name"), f.getlist("exam_date")
    topics, diffs = f.getlist("topics"), f.getlist("difficulty")

    try:
        start = date.fromisoformat(f.get("start_date") or date.today().isoformat())
        hours = float(f.get("daily_hours", 4))
    except ValueError:
        flash("Please enter a valid start date and daily hours.", "error")
        return redirect(url_for("index"))

    subjects = []
    for name, exam, tps, diff in zip(names, exams, topics, diffs):
        if not name.strip() or not exam:
            continue
        try:
            exam_d = date.fromisoformat(exam)
        except ValueError:
            continue
        if exam_d <= start:
            flash(f"Exam date for '{name}' must be after the start date.", "error")
            return redirect(url_for("index"))
        subjects.append({
            "name": name.strip(),
            "exam_date": exam,
            "difficulty": diff if diff in ("easy", "medium", "hard") else "medium",
            "topics": [t.strip() for t in tps.split(",") if t.strip()],
        })

    if not subjects:
        flash("Add at least one subject with an exam date.", "error")
        return redirect(url_for("index"))
    if not 0.5 <= hours <= 16:
        flash("Daily study hours must be between 0.5 and 16.", "error")
        return redirect(url_for("index"))

    days, tips, source = ai_engine.generate_study_plan(subjects, hours, start)
    if not days:
        flash("Could not build a plan. Try a later exam date or more hours.", "error")
        return redirect(url_for("index"))

    title = f.get("title", "").strip() or "Plan: " + ", ".join(s["name"] for s in subjects)
    end = max(s["exam_date"] for s in subjects)
    plan_id = db.save_plan(title, hours, start.isoformat(), end, tips, source, days)
    flash("Study plan generated with Gemini AI!" if source == "gemini"
          else "Plan generated in offline demo mode (add a Gemini API key for AI plans).",
          "success" if source == "gemini" else "info")
    return redirect(url_for("view_plan", plan_id=plan_id))


@app.route("/plan/<int:plan_id>")
def view_plan(plan_id):
    plan, tasks = db.get_plan(plan_id)
    if not plan:
        flash("Plan not found.", "error")
        return redirect(url_for("index"))
    by_day = defaultdict(list)
    for t in tasks:
        by_day[t["date"]].append(t)
    done = sum(t["done"] for t in tasks)
    return render_template("plan.html", plan=plan, by_day=dict(by_day),
                           total=len(tasks), done=done,
                           tips=[x for x in (plan["tips"] or "").split("\n") if x])


@app.route("/plan/<int:plan_id>/delete", methods=["POST"])
def remove_plan(plan_id):
    db.delete_plan(plan_id)
    flash("Plan deleted.", "info")
    return redirect(url_for("index"))


@app.route("/api/task/<int:task_id>/toggle", methods=["POST"])
def api_toggle(task_id):
    state = db.toggle_task(task_id)
    if state is None:
        return jsonify(error="Task not found"), 404
    return jsonify(done=state)


# ---------------- Quiz ----------------
@app.route("/quiz")
def quiz():
    return render_template("quiz.html", prefill=request.args.get("topic", ""))


@app.route("/api/quiz", methods=["POST"])
def api_quiz():
    data = request.get_json(silent=True) or {}
    topic = str(data.get("topic", "")).strip()[:200]
    if not topic:
        return jsonify(error="Please enter a topic."), 400
    n = max(1, min(int(data.get("count", 5)), 15))
    diff = data.get("difficulty", "medium")
    questions, source = ai_engine.generate_quiz(topic, n, diff)
    return jsonify(questions=questions, source=source)


@app.route("/api/quiz/result", methods=["POST"])
def api_quiz_result():
    data = request.get_json(silent=True) or {}
    try:
        db.save_quiz_result(str(data["topic"])[:200], int(data["score"]), int(data["total"]))
    except (KeyError, ValueError):
        return jsonify(error="Invalid result"), 400
    return jsonify(ok=True)


# ---------------- Progress ----------------
@app.route("/progress")
def progress():
    plans = db.list_plans()
    plan_id = request.args.get("plan", type=int) or (plans[0]["id"] if plans else None)
    subject_stats, daily = {}, []
    plan = None
    if plan_id:
        plan, tasks = db.get_plan(plan_id)
        s_stats = defaultdict(lambda: {"total": 0, "done": 0, "hours": 0.0, "hours_done": 0.0})
        d_stats = defaultdict(lambda: {"planned": 0.0, "done": 0.0})
        for t in tasks:
            s = s_stats[t["subject"]]
            s["total"] += 1
            s["hours"] += t["hours"]
            d_stats[t["date"]]["planned"] += t["hours"]
            if t["done"]:
                s["done"] += 1
                s["hours_done"] += t["hours"]
                d_stats[t["date"]]["done"] += t["hours"]
        subject_stats = dict(s_stats)
        daily = [{"date": k, **v} for k, v in sorted(d_stats.items())]
    quizzes = db.list_quiz_results()
    return render_template("progress.html", plans=plans, plan=plan,
                           subject_stats=subject_stats, daily=daily,
                           quizzes=quizzes)


if __name__ == "__main__":
    app.run(debug=True)
