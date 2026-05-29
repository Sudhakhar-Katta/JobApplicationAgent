"""Fill pending Greenhouse applications from targets.json without submitting."""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from playwright.sync_api import Browser, Frame, Page, TimeoutError, sync_playwright


TARGETS_PATH = Path("targets.json")
PROFILE_PATH = Path("profile.json")


@dataclass
class FieldInfo:
    index: int
    tag: str
    input_type: str
    label: str


def load_json(path: Path) -> Any:
    if not path.exists():
        raise SystemExit(f"Missing required file: {path}")
    return json.loads(path.read_text(encoding="utf-8-sig"))


def save_targets(path: Path, targets: list[dict[str, Any]]) -> None:
    path.write_text(json.dumps(targets, indent=2) + "\n", encoding="utf-8")


def selected_targets(targets: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        target
        for target in targets
        if target.get("ats") == "greenhouse"
        and target.get("auto_fillable") is True
        and target.get("status") == "pending"
    ]


def label_pattern(terms: list[str]) -> re.Pattern[str]:
    return re.compile("|".join(re.escape(term) for term in terms), re.IGNORECASE)


def field_infos(frame: Frame) -> list[FieldInfo]:
    rows = frame.evaluate(
        """
        () => {
          const controls = Array.from(document.querySelectorAll(
            'input:not([type=hidden]), textarea, select'
          ));
          const visible = (el) => {
            if (el.type === 'file') return !el.disabled;
            const style = window.getComputedStyle(el);
            const rect = el.getBoundingClientRect();
            return !el.disabled && style.visibility !== 'hidden' &&
              style.display !== 'none' && rect.width > 0 && rect.height > 0;
          };
          const clean = (text) => (text || '').replace(/\\s+/g, ' ').trim();
          const textById = (ids) => ids.split(/\\s+/).map((id) => {
            const node = document.getElementById(id);
            return node ? clean(node.innerText || node.textContent) : '';
          }).filter(Boolean).join(' ');
          const labelText = (el) => {
            const parts = [];
            if (el.getAttribute('aria-label')) parts.push(el.getAttribute('aria-label'));
            if (el.getAttribute('aria-labelledby')) {
              parts.push(textById(el.getAttribute('aria-labelledby')));
            }
            if (el.id) {
              document.querySelectorAll(`label[for="${CSS.escape(el.id)}"]`).forEach(
                (label) => parts.push(label.innerText || label.textContent)
              );
            }
            const parentLabel = el.closest('label');
            if (parentLabel) parts.push(parentLabel.innerText || parentLabel.textContent);
            const container = el.closest(
              '.field, .field-row, .application-question, .custom-question, ' +
              '.question, [data-qa], [class*="question"], [class*="field"]'
            );
            if (container) parts.push(container.innerText || container.textContent);
            parts.push(el.placeholder, el.name, el.id);
            return clean(parts.filter(Boolean).join(' ')).slice(0, 700);
          };
          return controls.map((el, index) => ({
            index,
            tag: el.tagName.toLowerCase(),
            input_type: (el.getAttribute('type') || '').toLowerCase(),
            label: labelText(el)
          })).filter((row) => visible(controls[row.index]));
        }
        """
    )
    return [FieldInfo(**row) for row in rows]


def frames_for(page: Page) -> list[Frame]:
    return [frame for frame in page.frames if frame.url != "about:blank"]


def control(frame: Frame, field: FieldInfo):
    return frame.locator("input:not([type=hidden]), textarea, select").nth(field.index)


def find_field(
    page: Page,
    include_terms: list[str],
    *,
    exclude_terms: list[str] | None = None,
    input_types: set[str] | None = None,
) -> tuple[Frame, FieldInfo] | None:
    include = label_pattern(include_terms)
    excludes = [label_pattern(exclude_terms)] if exclude_terms else []
    for frame in frames_for(page):
        for field in field_infos(frame):
            label = field.label or ""
            if input_types and field.input_type not in input_types and field.tag != "textarea":
                continue
            if include.search(label) and not any(pattern.search(label) for pattern in excludes):
                return frame, field
    return None


def fill_text(page: Page, terms: list[str], value: str, *, exclude: list[str] | None = None) -> bool:
    if not value:
        return False
    found = find_field(page, terms, exclude_terms=exclude)
    if not found:
        return False
    frame, field = found
    locator = control(frame, field)
    locator.fill(value, timeout=3000)
    return True


def choose_option(page: Page, terms: list[str], desired: bool) -> bool:
    found = find_field(page, terms)
    if not found:
        return False
    frame, field = found
    locator = control(frame, field)
    label = field.label.lower()
    positive = desired

    yes_words = ["yes", "true", "authorized", "i am", "i do"]
    no_words = ["no", "false", "not", "decline", "i am not", "i do not"]
    desired_words = yes_words if positive else no_words
    fallback_words = no_words if positive else yes_words

    if field.tag == "select":
        options = locator.locator("option").all_inner_texts()
        for word in desired_words + fallback_words:
            match = next((option for option in options if word in option.lower()), None)
            if match:
                locator.select_option(label=match, timeout=3000)
                return True
        return False

    if field.input_type in {"checkbox", "radio"}:
        if field.input_type == "checkbox":
            if positive:
                locator.check(timeout=3000)
            else:
                locator.uncheck(timeout=3000)
            return True
        group_name = locator.get_attribute("name")
        if group_name:
            candidates = frame.locator(f'input[type="radio"][name="{group_name}"]')
            count = candidates.count()
            for index in range(count):
                candidate = candidates.nth(index)
                candidate_label = (
                    candidate.evaluate(
                        """
                        el => {
                          const id = el.id;
                          const byFor = id ? document.querySelector(`label[for="${CSS.escape(id)}"]`) : null;
                          const parent = el.closest('label');
                          return [byFor && byFor.innerText, parent && parent.innerText, el.value]
                            .filter(Boolean).join(' ');
                        }
                        """
                    )
                    or ""
                ).lower()
                if any(word in candidate_label for word in desired_words):
                    candidate.check(timeout=3000)
                    return True
        return False

    locator.fill("Yes" if positive else "No", timeout=3000)
    return True


def select_decline(page: Page, terms: list[str], value: str) -> bool:
    found = find_field(page, terms)
    if not found:
        return False
    frame, field = found
    locator = control(frame, field)
    decline_terms = [value.lower(), "decline", "do not wish", "prefer not", "not to answer"]

    if field.tag == "select":
        options = locator.locator("option").all_inner_texts()
        for term in decline_terms:
            match = next((option for option in options if term in option.lower()), None)
            if match:
                locator.select_option(label=match, timeout=3000)
                return True
    if field.input_type == "radio":
        name = locator.get_attribute("name")
        if name:
            candidates = frame.locator(f'input[type="radio"][name="{name}"]')
            for index in range(candidates.count()):
                candidate = candidates.nth(index)
                candidate_label = (
                    candidate.evaluate(
                        """
                        el => {
                          const id = el.id;
                          const byFor = id ? document.querySelector(`label[for="${CSS.escape(id)}"]`) : null;
                          const parent = el.closest('label');
                          return [byFor && byFor.innerText, parent && parent.innerText, el.value]
                            .filter(Boolean).join(' ');
                        }
                        """
                    )
                    or ""
                ).lower()
                if any(term in candidate_label for term in decline_terms):
                    candidate.check(timeout=3000)
                    return True
    return False


def upload_resume(page: Page, resume_path: str) -> bool:
    if not resume_path:
        return False
    path = Path(resume_path).expanduser()
    if not path.exists():
        raise FileNotFoundError(f"Resume path does not exist: {path}")
    for frame in frames_for(page):
        inputs = frame.locator('input[type="file"]')
        if inputs.count() > 0:
            inputs.first.set_input_files(str(path), timeout=5000)
            return True
    return False


def detect_blocker(page: Page) -> str | None:
    text = " ".join(
        frame.locator("body").inner_text(timeout=2000).lower()
        for frame in frames_for(page)
        if frame.locator("body").count() > 0
    )
    blockers = {
        "captcha": "captcha detected",
        "verify you are human": "human verification detected",
        "cloudflare": "bot detection page detected",
        "sign in": "login wall detected",
        "log in": "login wall detected",
    }
    for needle, reason in blockers.items():
        if needle in text:
            return reason
    return None


def fill_application(page: Page, profile: dict[str, Any]) -> tuple[bool, str]:
    required = {
        "first name": fill_text(page, ["first name", "given name"], profile["first_name"]),
        "last name": fill_text(page, ["last name", "family name", "surname"], profile["last_name"]),
        "email": fill_text(page, ["email"], profile["email"]),
        "phone": fill_text(page, ["phone", "mobile"], profile["phone"]),
        "resume": upload_resume(page, profile.get("resume_path", "")),
    }

    fill_text(page, ["linkedin", "linked in"], profile.get("linkedin", ""))
    fill_text(page, ["github", "git hub"], profile.get("github", ""))
    fill_text(page, ["website", "portfolio", "personal site"], profile.get("website", ""))
    fill_text(page, ["school", "university", "college"], profile.get("school", ""))
    fill_text(page, ["degree"], profile.get("degree", ""))
    fill_text(page, ["major", "field of study"], profile.get("major", ""))
    fill_text(page, ["graduation", "grad date"], profile.get("grad_date", ""))
    fill_text(page, ["location", "city"], profile.get("location", ""), exclude=["relocation"])

    choose_option(
        page,
        ["authorized", "work authorization", "legally authorized", "eligible to work"],
        bool(profile.get("work_authorized")),
    )
    choose_option(
        page,
        ["sponsorship", "visa", "immigration"],
        bool(profile.get("needs_sponsorship")),
    )
    select_decline(page, ["gender"], profile.get("gender", "Decline to self-identify"))
    select_decline(page, ["race", "ethnicity"], profile.get("race", "Decline to self-identify"))
    select_decline(page, ["veteran"], profile.get("veteran", "Decline to self-identify"))
    select_decline(page, ["disability"], profile.get("disability", "Decline to self-identify"))

    missing = [name for name, filled in required.items() if not filled]
    if missing:
        return False, "missing required fields: " + ", ".join(missing)
    return True, "filled required fields"


def process_target(browser: Browser, target: dict[str, Any], profile: dict[str, Any]) -> tuple[str, str]:
    page = browser.new_page()
    try:
        page.goto(target["url"], wait_until="domcontentloaded", timeout=45000)
        page.wait_for_timeout(2500)
        blocker = detect_blocker(page)
        if blocker:
            return "skipped", blocker

        ok, reason = fill_application(page, profile)
        if not ok:
            return "skipped", reason

        print("Review the form, then submit manually.")
        input("Press Enter after you have reviewed/submitted this job...")
        return "filled", reason
    except (TimeoutError, FileNotFoundError, RuntimeError) as exc:
        return "skipped", str(exc)
    finally:
        page.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Fill pending Greenhouse jobs.")
    parser.add_argument("--targets", type=Path, default=TARGETS_PATH)
    parser.add_argument("--profile", type=Path, default=PROFILE_PATH)
    parser.add_argument("--limit", type=int, help="maximum number of jobs to process")
    args = parser.parse_args()

    targets = load_json(args.targets)
    profile = load_json(args.profile)
    if not isinstance(targets, list):
        raise SystemExit("targets.json must contain a list of jobs.")

    pending = selected_targets(targets)
    if args.limit is not None:
        pending = pending[: args.limit]
    print(f"Found {len(pending)} pending Greenhouse job(s).")
    if not pending:
        return

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=False)
        try:
            for target in pending:
                label = f"{target.get('company', 'Unknown')} - {target.get('title', 'Unknown')}"
                status, reason = process_target(browser, target, profile)
                target["status"] = status
                if status == "skipped":
                    target["skip_reason"] = reason
                else:
                    target.pop("skip_reason", None)
                save_targets(args.targets, targets)
                print(f"{status.upper()}: {label} ({reason})")
        finally:
            browser.close()


if __name__ == "__main__":
    main()
