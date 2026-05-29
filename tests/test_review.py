import asyncio

import pytest
from fastapi import HTTPException

from backend import db
from backend import main


def test_review_job_requires_existing_filled_application(monkeypatch):
    monkeypatch.setattr(db, "get_job_by_id", lambda job_id: {"id": job_id, "ats": "greenhouse"})
    monkeypatch.setattr(db, "get_profile", lambda: {"first_name": "Ada"})
    monkeypatch.setattr(db, "get_latest_application_for_job", lambda job_id: None)

    with pytest.raises(HTTPException) as exc:
        asyncio.run(main.review_job("job-1"))

    assert exc.value.status_code == 400
    assert exc.value.detail == "This job has not been filled yet."


def test_review_job_reopens_filled_application(monkeypatch):
    class StubAdapter:
        async def open_for_review(self, job, profile, drafted_answers):
            assert drafted_answers == {"Why us?": "Because."}
            return {"ok": True, "message": "opened"}

    monkeypatch.setattr(db, "get_job_by_id", lambda job_id: {"id": job_id, "ats": "greenhouse"})
    monkeypatch.setattr(db, "get_profile", lambda: {"first_name": "Ada"})
    monkeypatch.setattr(
        db,
        "get_latest_application_for_job",
        lambda job_id: {"status": "filled", "drafted_answers": {"Why us?": "Because."}},
    )
    monkeypatch.setattr(main, "GreenhouseAdapter", StubAdapter)

    assert asyncio.run(main.review_job("job-1")) == {"ok": True, "message": "opened"}
