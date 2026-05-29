"""Read application form questions from targets.json and tally their frequency.

This scanner is intentionally read-only: it opens pages headlessly, extracts
visible labels and group legends, and never fills fields or clicks submit.
"""

from __future__ import annotations

import argparse
import json
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

from playwright.sync_api import Browser, Page, TimeoutError, sync_playwright

from backend.questions import normalize_question


ROOT = Path(__file__).resolve().parents[1]
TARGETS_PATH = ROOT / "targets.json"
OUTPUT_PATH = ROOT / "question_frequency.json"
SUPPORTED_ATS = {"greenhouse", "ashby", "lever"}


def load_json(path: Path) -> Any:
    if not path.exists():
        raise SystemExit(f"Missing required file: {path}")
    return json.loads(path.read_text(encoding="utf-8-sig"))


def detect_blocker(page: Page) -> str | None:
    body_text = []
    for frame in page.frames:
        if frame.url == "about:blank":
            continue
        try:
            if frame.locator("body").count() > 0:
                body_text.append(frame.locator("body").inner_text(timeout=1500).lower())
        except Exception:
            continue
    text = " ".join(body_text)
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


def collect_labels(page: Page) -> list[str]:
    labels: list[str] = []
    script = """
    () => {
      const clean = (text) => (text || '').replace(/\\s+/g, ' ').trim();
      const visible = (el) => {
        const style = window.getComputedStyle(el);
        const rect = el.getBoundingClientRect();
        return !el.disabled && style.visibility !== 'hidden' &&
          style.display !== 'none' && rect.width > 0 && rect.height > 0;
      };
      const textById = (ids) => clean(ids.split(/\\s+/).map((id) => {
        const node = document.getElementById(id);
        return node ? (node.innerText || node.textContent) : '';
      }).filter(Boolean).join(' '));
      const legendFor = (el) => {
        const fieldset = el.closest('fieldset');
        if (fieldset) {
          const legend = fieldset.querySelector('legend');
          if (legend) return clean(legend.innerText || legend.textContent);
        }
        const group = el.closest('[role="group"], [role="radiogroup"], [aria-labelledby]');
        if (group && group.getAttribute('aria-labelledby')) {
          return textById(group.getAttribute('aria-labelledby'));
        }
        return '';
      };
      const labelFor = (el) => {
        const parts = [];
        const type = (el.getAttribute('type') || '').toLowerCase();
        const groupLabel = ['radio', 'checkbox'].includes(type) ? legendFor(el) : '';
        if (groupLabel) parts.push(groupLabel);
        if (el.getAttribute('aria-label')) parts.push(el.getAttribute('aria-label'));
        if (el.getAttribute('aria-labelledby')) parts.push(textById(el.getAttribute('aria-labelledby')));
        if (el.id) {
          document.querySelectorAll(`label[for="${CSS.escape(el.id)}"]`).forEach((label) => {
            parts.push(label.innerText || label.textContent);
          });
        }
        const parentLabel = el.closest('label');
        if (parentLabel) parts.push(parentLabel.innerText || parentLabel.textContent);
        const container = el.closest(
          '.field, .field-row, .application-question, .custom-question, .question, ' +
          '[data-qa], [class*="question"], [class*="field"], [class*="form-field"]'
        );
        if (container) parts.push(container.innerText || container.textContent);
        parts.push(el.placeholder, el.name, el.id);
        return clean(parts.filter(Boolean).join(' ')).slice(0, 700);
      };
      const controls = Array.from(document.querySelectorAll(
        'input:not([type=hidden]):not([type=submit]):not([type=button]), textarea, select'
      ));
      const controlLabels = controls.filter(visible).map(labelFor).filter(Boolean);
      const legends = Array.from(document.querySelectorAll('fieldset legend'))
        .filter((legend) => visible(legend))
        .map((legend) => clean(legend.innerText || legend.textContent))
        .filter(Boolean);
      return [...controlLabels, ...legends];
    }
    """
    for frame in page.frames:
        if frame.url == "about:blank":
            continue
        try:
            values = frame.evaluate(script)
        except Exception:
            continue
        labels.extend(str(value) for value in values if str(value).strip())
    return labels


def scan_job(browser: Browser, job: dict[str, Any]) -> tuple[list[str], str | None]:
    page = browser.new_page()
    try:
        page.goto(job["url"], wait_until="domcontentloaded", timeout=45000)
        page.wait_for_timeout(2500)
        blocker = detect_blocker(page)
        if blocker:
            return [], blocker
        return collect_labels(page), None
    except TimeoutError as exc:
        return [], str(exc)
    finally:
        page.close()


def selected_jobs(targets: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        job
        for job in targets
        if str(job.get("ats") or "").lower() in SUPPORTED_ATS and job.get("url")
    ]


def build_frequency(jobs: list[dict[str, Any]], *, delay: float, limit: int | None) -> list[dict[str, Any]]:
    counts: dict[str, int] = defaultdict(int)
    examples: dict[str, list[str]] = defaultdict(list)
    selected = jobs[:limit] if limit is not None else jobs

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            for index, job in enumerate(selected, start=1):
                company = str(job.get("company") or "Unknown")
                print(f"[{index}/{len(selected)}] scanning {company}: {job.get('title') or 'Untitled'}")
                labels, blocker = scan_job(browser, job)
                if blocker:
                    print(f"  skipped: {blocker}")
                seen_for_job: set[str] = set()
                for label in labels:
                    normalized = normalize_question(label, company)
                    if not normalized or normalized in seen_for_job:
                        continue
                    seen_for_job.add(normalized)
                    counts[normalized] += 1
                    if company not in examples[normalized] and len(examples[normalized]) < 5:
                        examples[normalized].append(company)
                if index < len(selected):
                    time.sleep(delay)
        finally:
            browser.close()

    return [
        {"question": question, "count": count, "example_companies": examples[question]}
        for question, count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description="Scan ATS application questions and count frequency.")
    parser.add_argument("--targets", type=Path, default=TARGETS_PATH)
    parser.add_argument("--output", type=Path, default=OUTPUT_PATH)
    parser.add_argument("--limit", type=int, help="maximum number of jobs to scan")
    parser.add_argument("--delay", type=float, default=1.5, help="seconds to wait between page requests")
    args = parser.parse_args()

    targets = load_json(args.targets)
    if not isinstance(targets, list):
        raise SystemExit("targets.json must contain a list of jobs.")

    jobs = selected_jobs(targets)
    print(f"Found {len(jobs)} supported ATS job(s).")
    frequency = build_frequency(jobs, delay=max(args.delay, 0.5), limit=args.limit)
    args.output.write_text(json.dumps(frequency, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {len(frequency)} question(s) to {args.output}")


if __name__ == "__main__":
    main()
