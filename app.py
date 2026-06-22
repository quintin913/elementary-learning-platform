from __future__ import annotations

import json
import os
from pathlib import Path

import psycopg
from flask import Flask, jsonify, request, send_from_directory


ROOT = Path(__file__).resolve().parent
STATIC_DIR = ROOT / "static"
SEED_PATH = ROOT / "seed_questions.json"

app = Flask(__name__, static_folder=str(STATIC_DIR))


def database_url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL is not configured")
    return url


def normalize_semester(value: str | None) -> str:
    if value in ("upper", "上", "1"):
        return "上"
    if value in ("lower", "下", "2", "ä¸‹"):
        return "下"
    return value or "下"


def connect():
    return psycopg.connect(database_url())


def admin_password() -> str:
    return os.environ.get("ADMIN_PASSWORD", "2468")


def admin_ok() -> bool:
    return request.headers.get("X-Admin-Password", "") == admin_password()


def init_db():
    with connect() as conn:
        conn.execute(
            """
            create table if not exists questions (
                id bigserial primary key,
                grade integer not null default 2,
                semester text not null default '下',
                subject text not null,
                subject_label text not null,
                lesson text not null,
                scope text not null,
                prompt text not null unique,
                choices_json text not null,
                answer text not null,
                explain text not null
            )
            """
        )
        conn.execute(
            """
            create table if not exists attempts (
                id bigserial primary key,
                at text not null,
                subject text,
                lesson text,
                prompt text,
                answer text,
                correct boolean not null
            )
            """
        )
        count = conn.execute("select count(*) from questions").fetchone()[0]
        if count == 0 and SEED_PATH.exists():
            rows = json.loads(SEED_PATH.read_text(encoding="utf-8"))
            with conn.cursor() as cur:
                cur.executemany(
                    """
                    insert into questions
                    (grade, semester, subject, subject_label, lesson, scope, prompt, choices_json, answer, explain)
                    values (%(grade)s, %(semester)s, %(subject)s, %(subject_label)s, %(lesson)s, %(scope)s,
                            %(prompt)s, %(choices_json)s, %(answer)s, %(explain)s)
                    on conflict (prompt) do nothing
                    """,
                    rows,
                )
        conn.commit()


@app.before_request
def ensure_db():
    init_db()


@app.get("/")
def index():
    return send_from_directory(STATIC_DIR, "index.html")


@app.get("/tw-grade2-learning-platform.html")
def legacy_index():
    return send_from_directory(STATIC_DIR, "index.html")


@app.get("/api/bank")
def bank():
    grade = int(request.args.get("grade", "2"))
    semester = normalize_semester(request.args.get("semester", "下"))
    with connect() as conn:
        rows = conn.execute(
            """
            select id, grade, semester, subject, subject_label, lesson, scope, prompt, choices_json, answer, explain
            from questions
            where grade = %s and semester = %s
            order by subject, lesson, id
            """,
            (grade, semester),
        ).fetchall()

    subjects = {}
    for row in rows:
        _, _, _, subject_key, subject_label, lesson_title, scope, prompt, choices_json, answer, explain = row
        subject = subjects.setdefault(subject_key, {"label": subject_label, "lessons": []})
        lesson = next((item for item in subject["lessons"] if item["title"] == lesson_title), None)
        if lesson is None:
            lesson = {
                "title": lesson_title,
                "scope": scope,
                "teach": ["這些題目由雲端 PostgreSQL 題庫載入，可持續增補。"],
                "examples": ["讀題後先說出方法，再選答案。"],
                "questions": [],
            }
            subject["lessons"].append(lesson)
        lesson["questions"].append(
            {
                "prompt": prompt,
                "choices": json.loads(choices_json),
                "answer": answer,
                "explain": explain,
            }
        )
    return jsonify({"grade": grade, "semester": semester, "questionCount": len(rows), "subjects": subjects})


@app.get("/api/questions")
def questions():
    grade = int(request.args.get("grade", "2"))
    semester = normalize_semester(request.args.get("semester", "下"))
    subject = request.args.get("subject", "")
    limit = max(1, min(int(request.args.get("limit", "80")), 300))
    where = "where grade = %s and semester = %s"
    params = [grade, semester]
    if subject:
        where += " and subject = %s"
        params.append(subject)
    with connect() as conn:
        total = conn.execute(f"select count(*) from questions {where}", params).fetchone()[0]
        rows = conn.execute(
            f"""
            select id, grade, semester, subject, subject_label, lesson, scope, prompt, choices_json, answer, explain
            from questions {where}
            order by id desc
            limit %s
            """,
            [*params, limit],
        ).fetchall()
    return jsonify(
        {
            "total": total,
            "questions": [
                {
                    "id": row[0],
                    "grade": row[1],
                    "semester": row[2],
                    "subject": row[3],
                    "subjectLabel": row[4],
                    "lesson": row[5],
                    "scope": row[6],
                    "prompt": row[7],
                    "choices": json.loads(row[8]),
                    "answer": row[9],
                    "explain": row[10],
                }
                for row in rows
            ],
        }
    )


@app.post("/api/question")
def add_question():
    if not admin_ok():
        return jsonify({"error": "unauthorized"}), 401
    data = request.get_json(force=True, silent=True) or {}
    choices = [str(item).strip() for item in data.get("choices", []) if str(item).strip()]
    answer = str(data.get("answer", "")).strip()
    if not data.get("prompt") or not answer or answer not in choices or len(choices) < 2:
        return jsonify({"error": "題目、答案與至少 2 個選項必填，且答案要在選項中。"}), 400

    subject = data.get("subject", "math")
    labels = {"math": "數學", "chinese": "國語", "english": "英文"}
    with connect() as conn:
        question_id = conn.execute(
            """
            insert into questions
            (grade, semester, subject, subject_label, lesson, scope, prompt, choices_json, answer, explain)
            values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            on conflict (prompt) do update set prompt = excluded.prompt
            returning id
            """,
            (
                int(data.get("grade", 2)),
                normalize_semester(data.get("semester", "下")),
                subject,
                labels.get(subject, subject),
                data.get("lesson", "家長自訂題庫"),
                data.get("scope", "家長自訂"),
                data.get("prompt", "").strip(),
                json.dumps(choices[:6], ensure_ascii=False),
                answer,
                data.get("explain", "請回到題目關鍵字判斷。"),
            ),
        ).fetchone()[0]
        conn.commit()
    return jsonify({"ok": True, "id": question_id})


@app.delete("/api/question")
def delete_question():
    if not admin_ok():
        return jsonify({"error": "unauthorized"}), 401
    question_id = int(request.args.get("id", "0"))
    with connect() as conn:
        conn.execute("delete from questions where id = %s", (question_id,))
        conn.commit()
    return jsonify({"ok": True})


@app.post("/api/admin-login")
def admin_login():
    data = request.get_json(force=True, silent=True) or {}
    return jsonify({"ok": str(data.get("password", "")) == admin_password()})


@app.post("/api/attempt")
def attempt():
    data = request.get_json(force=True, silent=True) or {}
    with connect() as conn:
        conn.execute(
            """
            insert into attempts (at, subject, lesson, prompt, answer, correct)
            values (%s, %s, %s, %s, %s, %s)
            """,
            (
                data.get("at", ""),
                data.get("subject", ""),
                data.get("lesson", ""),
                data.get("prompt", ""),
                data.get("answer", ""),
                bool(data.get("correct")),
            ),
        )
        conn.commit()
    return jsonify({"ok": True})


@app.get("/api/report")
def report():
    with connect() as conn:
        total = conn.execute("select count(*) from attempts").fetchone()[0]
        correct = conn.execute("select count(*) from attempts where correct = true").fetchone()[0]
    return jsonify({"attempts": total, "correct": correct})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "4180")))
