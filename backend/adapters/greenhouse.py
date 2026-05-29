from __future__ import annotations

import asyncio
from threading import Lock
from typing import Any

from playwright.sync_api import sync_playwright

import apply_greenhouse as cli
from backend.adapters.base import ApplicationAdapter, DraftFn
from backend.questions import normalize_question


STANDARD_TERMS = (
    "first name",
    "last name",
    "email",
    "phone",
    "resume",
    "linkedin",
    "github",
    "website",
    "portfolio",
    "school",
    "university",
    "college",
    "degree",
    "major",
    "graduation",
    "authorized",
    "sponsorship",
    "visa",
    "gender",
    "race",
    "ethnicity",
    "veteran",
    "disability",
)


MAX_LIVE_SESSIONS = 3
_live_sessions: list[tuple[Any, Any, Any]] = []
_session_lock = Lock()


def _close_session(session: tuple[Any, Any, Any]) -> bool:
    playwright, browser, _page = session
    closed = False
    try:
        browser.close()
        closed = True
    except Exception:
        pass
    try:
        playwright.stop()
        closed = True
    except Exception:
        pass
    return closed


def _register_session(playwright: Any, browser: Any, page: Any) -> None:
    with _session_lock:
        _live_sessions.append((playwright, browser, page))
        while len(_live_sessions) > MAX_LIVE_SESSIONS:
            _close_session(_live_sessions.pop(0))


def _discard_session(playwright: Any, browser: Any, page: Any) -> None:
    session = (playwright, browser, page)
    with _session_lock:
        try:
            _live_sessions.remove(session)
        except ValueError:
            pass


class GreenhouseAdapter(ApplicationAdapter):
    ats = "greenhouse"

    @staticmethod
    def close_live_sessions() -> int:
        with _session_lock:
            sessions = list(_live_sessions)
            _live_sessions.clear()
        return sum(1 for session in sessions if _close_session(session))

    async def fill(
        self,
        job: dict[str, Any],
        profile: dict[str, Any],
        draft_answer: DraftFn,
    ) -> dict[str, Any]:
        return await asyncio.to_thread(self._fill_sync, job, profile, draft_answer)

    def _fill_sync(
        self,
        job: dict[str, Any],
        profile: dict[str, Any],
        draft_answer: DraftFn,
    ) -> dict[str, Any]:
        filled_fields: dict[str, Any] = {}
        drafted_answers: dict[str, str] = {}

        playwright = sync_playwright().start()
        browser = playwright.chromium.launch(headless=False)
        page = browser.new_page()
        _register_session(playwright, browser, page)

        try:
            page.goto(job["url"], wait_until="domcontentloaded", timeout=45000)
            page.wait_for_timeout(2500)
            blocker = cli.detect_blocker(page)
            if blocker:
                _discard_session(playwright, browser, page)
                _close_session((playwright, browser, page))
                return {
                    "status": "skipped",
                    "message": blocker,
                    "filled_fields": filled_fields,
                    "drafted_answers": drafted_answers,
                }

            ok, reason = cli.fill_application(page, profile)
            filled_fields = {
                "first_name": bool(profile.get("first_name")),
                "last_name": bool(profile.get("last_name")),
                "email": bool(profile.get("email")),
                "phone": bool(profile.get("phone")),
                "resume": bool(profile.get("resume_path")),
            }
            if not ok:
                _discard_session(playwright, browser, page)
                _close_session((playwright, browser, page))
                return {
                    "status": "skipped",
                    "message": reason,
                    "filled_fields": filled_fields,
                    "drafted_answers": drafted_answers,
                }

            for frame in cli.frames_for(page):
                for field in cli.field_infos(frame):
                    label = (field.label or "").strip()
                    if field.tag != "textarea" or not label:
                        continue
                    lower_label = label.lower()
                    if any(term in lower_label for term in STANDARD_TERMS):
                        continue
                    locator = cli.control(frame, field)
                    current = locator.input_value(timeout=1000)
                    if current.strip():
                        continue
                    answer = asyncio.run(draft_answer(label))
                    locator.fill(answer, timeout=3000)
                    drafted_answers[label[:180]] = answer

            return {
                "status": "review_required",
                "message": "Filled fields and left the browser open for human review. No submit button was clicked.",
                "filled_fields": filled_fields,
                "drafted_answers": drafted_answers,
            }
        except Exception as exc:
            _discard_session(playwright, browser, page)
            _close_session((playwright, browser, page))
            return {
                "status": "skipped",
                "message": str(exc),
                "filled_fields": filled_fields,
                "drafted_answers": drafted_answers,
            }

    async def open_for_review(
        self,
        job: dict[str, Any],
        profile: dict[str, Any],
        drafted_answers: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return await asyncio.to_thread(self._open_for_review_sync, job, profile, drafted_answers or {})

    def _open_for_review_sync(
        self,
        job: dict[str, Any],
        profile: dict[str, Any],
        drafted_answers: dict[str, Any],
    ) -> dict[str, Any]:
        playwright = sync_playwright().start()
        browser = playwright.chromium.launch(headless=False)
        page = browser.new_page()
        _register_session(playwright, browser, page)

        try:
            page.goto(job["url"], wait_until="domcontentloaded", timeout=45000)
            page.wait_for_timeout(2500)
            blocker = cli.detect_blocker(page)
            if blocker:
                _discard_session(playwright, browser, page)
                _close_session((playwright, browser, page))
                return {"ok": False, "message": blocker}

            ok, reason = cli.fill_application(page, profile)
            if not ok:
                _discard_session(playwright, browser, page)
                _close_session((playwright, browser, page))
                return {"ok": False, "message": reason}

            for frame in cli.frames_for(page):
                for field in cli.field_infos(frame):
                    label = (field.label or "").strip()
                    if field.tag != "textarea" or not label:
                        continue
                    normalized_label = normalize_question(label, job.get("company") or "")
                    if not normalized_label:
                        continue
                    answer = next(
                        (
                            str(value)
                            for question, value in drafted_answers.items()
                            if question
                            and (
                                normalize_question(str(question), job.get("company") or "") == normalized_label
                                or normalize_question(str(question), job.get("company") or "") in normalized_label
                                or normalized_label in normalize_question(str(question), job.get("company") or "")
                            )
                        ),
                        "",
                    )
                    if answer:
                        cli.control(frame, field).fill(answer, timeout=3000)

            page.bring_to_front()
            return {
                "ok": True,
                "message": "Opened the application for human review. No submit button was clicked.",
            }
        except Exception as exc:
            _discard_session(playwright, browser, page)
            _close_session((playwright, browser, page))
            return {"ok": False, "message": str(exc)}
