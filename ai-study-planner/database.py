"""SQLite storage for study plans, tasks and quiz results."""
import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).parent / "study_planner.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS plans (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    title       TEXT NOT NULL,
    daily_hours REAL NOT NULL,
    start_date  TEXT NOT NULL,
    end_date    TEXT NOT NULL,
    tips        TEXT,
    source      TEXT,              -- 'gemini' or 'offline'
    created_at  TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS tasks (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    plan_id   INTEGER NOT NULL REFERENCES plans(id) ON DELETE CASCADE,
    date      TEXT NOT NULL,
    subject   TEXT NOT NULL,
    topic     TEXT NOT NULL,
    activity  TEXT,
    hours     REAL NOT NULL,
    done      INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS quiz_results (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    topic     TEXT NOT NULL,
    score     INTEGER NOT NULL,
    total     INTEGER NOT NULL,
    taken_at  TEXT DEFAULT CURRENT_TIMESTAMP
);
"""


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    with get_db() as conn:
        conn.executescript(SCHEMA)


# ---------- plans & tasks ----------
def save_plan(title, daily_hours, start_date, end_date, tips, source, days):
    with get_db() as conn:
        cur = conn.execute(
            "INSERT INTO plans (title, daily_hours, start_date, end_date, tips, source) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (title, daily_hours, start_date, end_date, "\n".join(tips), source),
        )
        plan_id = cur.lastrowid
        for day in days:
            for t in day["tasks"]:
                conn.execute(
                    "INSERT INTO tasks (plan_id, date, subject, topic, activity, hours) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (plan_id, day["date"], t["subject"], t["topic"],
                     t.get("activity", ""), float(t["hours"])),
                )
        return plan_id


def list_plans():
    with get_db() as conn:
        return conn.execute(
            """SELECT p.*, COUNT(t.id) AS total, COALESCE(SUM(t.done), 0) AS completed
               FROM plans p LEFT JOIN tasks t ON t.plan_id = p.id
               GROUP BY p.id ORDER BY p.id DESC"""
        ).fetchall()


def get_plan(plan_id):
    with get_db() as conn:
        plan = conn.execute("SELECT * FROM plans WHERE id = ?", (plan_id,)).fetchone()
        tasks = conn.execute(
            "SELECT * FROM tasks WHERE plan_id = ? ORDER BY date, id", (plan_id,)
        ).fetchall()
        return plan, tasks


def delete_plan(plan_id):
    with get_db() as conn:
        conn.execute("DELETE FROM plans WHERE id = ?", (plan_id,))


def toggle_task(task_id):
    with get_db() as conn:
        conn.execute("UPDATE tasks SET done = 1 - done WHERE id = ?", (task_id,))
        row = conn.execute("SELECT done FROM tasks WHERE id = ?", (task_id,)).fetchone()
        return bool(row["done"]) if row else None


# ---------- quiz ----------
def save_quiz_result(topic, score, total):
    with get_db() as conn:
        conn.execute(
            "INSERT INTO quiz_results (topic, score, total) VALUES (?, ?, ?)",
            (topic, score, total),
        )


def list_quiz_results(limit=20):
    with get_db() as conn:
        return conn.execute(
            "SELECT * FROM quiz_results ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
