from __future__ import annotations

import asyncio
from typing import Any

from playwright.sync_api import sync_playwright

import apply_greenhouse as cli
from backend.adapters.base import ApplicationAdapter, DraftFn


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


_live_sessions: list[Any] = []


class GreenhouseAdapter(ApplicationAdapter):
    ats = "greenhouse"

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
        _live_sessions.append((playwright, browser, page))

        try:
            page.goto(job["url"], wait_until="domcontentloaded", timeout=45000)
            page.wait_for_timeout(2500)
            blocker = cli.detect_blocker(page)
            if blocker:
                browser.close()
                playwright.stop()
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
                browser.close()
                playwright.stop()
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
            try:
                browser.close()
                playwright.stop()
            except Exception:
                pass
            return {
                "status": "skipped",
                "message": str(exc),
                "filled_fields": filled_fields,
                "drafted_answers": drafted_answers,
            }
