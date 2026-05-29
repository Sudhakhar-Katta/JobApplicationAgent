from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
UPLOAD_DIR = DATA_DIR / "uploads"
DB_PATH = DATA_DIR / "app.db"
ANSWER_BANK_PATH = DATA_DIR / "answer_bank.json"
QUESTION_FREQUENCY_PATH = ROOT / "question_frequency.json"


def connect() -> sqlite3.Connection:
    DATA_DIR.mkdir(exist_ok=True)
    UPLOAD_DIR.mkdir(exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with connect() as conn:
        conn.executescript(
            """
            create table if not exists profile (
                id integer primary key check (id = 1),
                data text not null,
                raw_resume_text text not null default '',
                resume_path text not null default '',
                updated_at text not null default current_timestamp
            );

            create table if not exists jobs (
                id text primary key,
                data text not null,
                status text not null default 'pending',
                skip_reason text,
                updated_at text not null default current_timestamp
            );

            create table if not exists applications (
                id integer primary key autoincrement,
                job_id text not null,
                company text,
                title text,
                status text not null,
                message text,
                filled_fields text not null default '{}',
                drafted_answers text not null default '{}',
                created_at text not null default current_timestamp,
                updated_at text not null default current_timestamp
            );

            create table if not exists settings (
                id integer primary key check (id = 1),
                data text not null,
                updated_at text not null default current_timestamp
            );
            """
        )
        if not conn.execute("select 1 from settings where id = 1").fetchone():
            conn.execute(
                "insert into settings (id, data) values (1, ?)",
                [
                    json.dumps(
                        {
                            "ollama_model": "llama3.2",
                            "repo": "vanshb03/Summer2027-Internships",
                            "branch": "dev",
                            "default_filters": {
                                "seasons": ["summer"],
                                "titles": ["software"],
                                "locations": [],
                                "needs_sponsorship": False,
                                "include_inactive": False,
                                "auto_fillable_only": True,
                            },
                        }
                    )
                ],
            )


def _json_load(value: str | None, fallback: Any) -> Any:
    if not value:
        return fallback
    return json.loads(value)


def get_settings() -> dict[str, Any]:
    init_db()
    with connect() as conn:
        row = conn.execute("select data from settings where id = 1").fetchone()
        return _json_load(row["data"] if row else None, {})


def save_settings(settings: dict[str, Any]) -> dict[str, Any]:
    init_db()
    with connect() as conn:
        conn.execute(
            """
            insert into settings (id, data, updated_at) values (1, ?, current_timestamp)
            on conflict(id) do update set data = excluded.data, updated_at = current_timestamp
            """,
            [json.dumps(settings)],
        )
    return settings


def get_profile() -> dict[str, Any] | None:
    init_db()
    with connect() as conn:
        row = conn.execute("select data, resume_path from profile where id = 1").fetchone()
        if not row:
            return None
        profile = _json_load(row["data"], {})
        profile["resume_path"] = profile.get("resume_path") or row["resume_path"]
        return profile


def get_raw_resume_text() -> str:
    init_db()
    with connect() as conn:
        row = conn.execute("select raw_resume_text from profile where id = 1").fetchone()
        return row["raw_resume_text"] if row else ""


def save_profile(profile: dict[str, Any], raw_resume_text: str | None = None) -> dict[str, Any]:
    init_db()
    existing_raw = get_raw_resume_text() if raw_resume_text is None else raw_resume_text
    resume_path = profile.get("resume_path", "")
    with connect() as conn:
        conn.execute(
            """
            insert into profile (id, data, raw_resume_text, resume_path, updated_at)
            values (1, ?, ?, ?, current_timestamp)
            on conflict(id) do update set
              data = excluded.data,
              raw_resume_text = excluded.raw_resume_text,
              resume_path = excluded.resume_path,
              updated_at = current_timestamp
            """,
            [json.dumps(profile), existing_raw, resume_path],
        )
    return profile


def upsert_jobs(jobs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    init_db()
    with connect() as conn:
        for job in jobs:
            status = job.get("status") or "pending"
            conn.execute(
                """
                insert into jobs (id, data, status, skip_reason, updated_at)
                values (?, ?, ?, ?, current_timestamp)
                on conflict(id) do update set
                  data = excluded.data,
                  status = excluded.status,
                  skip_reason = excluded.skip_reason,
                  updated_at = current_timestamp
                """,
                [job["id"], json.dumps(job), status, job.get("skip_reason")],
            )
    return jobs


def list_jobs() -> list[dict[str, Any]]:
    init_db()
    with connect() as conn:
        rows = conn.execute("select data, status, skip_reason from jobs order by updated_at desc").fetchall()
    jobs = []
    for row in rows:
        job = _json_load(row["data"], {})
        job["status"] = row["status"]
        if row["skip_reason"]:
            job["skip_reason"] = row["skip_reason"]
        jobs.append(job)
    return jobs


def get_jobs_by_ids(job_ids: list[str]) -> list[dict[str, Any]]:
    all_jobs = {job["id"]: job for job in list_jobs()}
    return [all_jobs[job_id] for job_id in job_ids if job_id in all_jobs]


def get_job_by_id(job_id: str) -> dict[str, Any] | None:
    init_db()
    with connect() as conn:
        row = conn.execute("select data, status, skip_reason from jobs where id = ?", [job_id]).fetchone()
    if not row:
        return None
    job = _json_load(row["data"], {})
    job["status"] = row["status"]
    if row["skip_reason"]:
        job["skip_reason"] = row["skip_reason"]
    return job


def update_job_status(job_id: str, status: str, reason: str | None = None) -> None:
    with connect() as conn:
        row = conn.execute("select data from jobs where id = ?", [job_id]).fetchone()
        if not row:
            return
        data = _json_load(row["data"], {})
        data["status"] = status
        if reason:
            data["skip_reason"] = reason
        else:
            data.pop("skip_reason", None)
        conn.execute(
            "update jobs set data = ?, status = ?, skip_reason = ?, updated_at = current_timestamp where id = ?",
            [json.dumps(data), status, reason, job_id],
        )


def add_application(job: dict[str, Any], status: str, message: str = "") -> int:
    with connect() as conn:
        cur = conn.execute(
            """
            insert into applications (job_id, company, title, status, message)
            values (?, ?, ?, ?, ?)
            """,
            [job["id"], job.get("company"), job.get("title"), status, message],
        )
        return int(cur.lastrowid)


def update_application(
    app_id: int,
    *,
    status: str,
    message: str = "",
    filled_fields: dict[str, Any] | None = None,
    drafted_answers: dict[str, Any] | None = None,
) -> None:
    with connect() as conn:
        conn.execute(
            """
            update applications
            set status = ?, message = ?, filled_fields = ?, drafted_answers = ?,
                updated_at = current_timestamp
            where id = ?
            """,
            [
                status,
                message,
                json.dumps(filled_fields or {}),
                json.dumps(drafted_answers or {}),
                app_id,
            ],
        )


def list_applications() -> list[dict[str, Any]]:
    init_db()
    with connect() as conn:
        rows = conn.execute("select * from applications order by id desc").fetchall()
    return [
        {
            "id": row["id"],
            "job_id": row["job_id"],
            "company": row["company"],
            "title": row["title"],
            "status": row["status"],
            "message": row["message"],
            "filled_fields": _json_load(row["filled_fields"], {}),
            "drafted_answers": _json_load(row["drafted_answers"], {}),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }
        for row in rows
    ]


def get_latest_application_for_job(job_id: str) -> dict[str, Any] | None:
    init_db()
    with connect() as conn:
        row = conn.execute(
            "select * from applications where job_id = ? order by id desc limit 1",
            [job_id],
        ).fetchone()
    if not row:
        return None
    return {
        "id": row["id"],
        "job_id": row["job_id"],
        "company": row["company"],
        "title": row["title"],
        "status": row["status"],
        "message": row["message"],
        "filled_fields": _json_load(row["filled_fields"], {}),
        "drafted_answers": _json_load(row["drafted_answers"], {}),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def update_application_drafts(app_id: int, drafts: dict[str, Any]) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute("select * from applications where id = ?", [app_id]).fetchone()
        if not row:
            return None
        conn.execute(
            "update applications set drafted_answers = ?, updated_at = current_timestamp where id = ?",
            [json.dumps(drafts), app_id],
        )
    return next((app for app in list_applications() if app["id"] == app_id), None)


def get_answers() -> dict[str, str]:
    DATA_DIR.mkdir(exist_ok=True)
    if not ANSWER_BANK_PATH.exists():
        return {}
    data = _json_load(ANSWER_BANK_PATH.read_text(encoding="utf-8-sig"), {})
    if not isinstance(data, dict):
        return {}
    return {str(key): str(value) for key, value in data.items() if value not in (None, "")}


def save_answers(answers: dict[str, Any]) -> dict[str, str]:
    from backend.questions import normalize_question

    DATA_DIR.mkdir(exist_ok=True)
    normalized = {}
    for key, value in answers.items():
        question = normalize_question(str(key))
        if question and value not in (None, ""):
            normalized[question] = str(value)
    ANSWER_BANK_PATH.write_text(json.dumps(normalized, indent=2) + "\n", encoding="utf-8")
    return normalized


def get_question_frequency() -> list[dict[str, Any]]:
    if not QUESTION_FREQUENCY_PATH.exists():
        return []
    data = _json_load(QUESTION_FREQUENCY_PATH.read_text(encoding="utf-8-sig"), [])
    if not isinstance(data, list):
        raise ValueError("question_frequency.json must contain a list.")
    return sorted(data, key=lambda item: (-(item.get("count") or 0), item.get("question") or ""))
