"""Create and optionally prefill a human-verified application profile."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any


PROFILE_PATH = Path("profile.json")
DECLINE = "Decline to self-identify"


def blank_profile() -> dict[str, Any]:
    return {
        "first_name": "",
        "last_name": "",
        "email": "",
        "phone": "",
        "location": "",
        "linkedin": "",
        "github": "",
        "website": "",
        "school": "",
        "degree": "",
        "major": "",
        "grad_date": "",
        "work_authorized": False,
        "needs_sponsorship": False,
        "gender": DECLINE,
        "race": DECLINE,
        "veteran": DECLINE,
        "disability": DECLINE,
        "resume_path": "",
    }


def extract_resume_text(resume_path: Path) -> str:
    try:
        import pdfplumber
    except ImportError as exc:
        raise SystemExit(
            "pdfplumber is required for resume extraction. Install dependencies first."
        ) from exc

    with pdfplumber.open(resume_path) as pdf:
        return "\n".join(page.extract_text() or "" for page in pdf.pages)


def first_match(pattern: str, text: str, flags: int = re.IGNORECASE) -> str:
    match = re.search(pattern, text, flags)
    return match.group(0).strip() if match else ""


def prefill_from_resume(profile: dict[str, Any], resume_path: Path) -> dict[str, Any]:
    text = extract_resume_text(resume_path)
    lines = [line.strip() for line in text.splitlines() if line.strip()]

    email = first_match(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", text)
    phone = first_match(
        r"(?:\+?1[\s.-]?)?(?:\(?\d{3}\)?[\s.-]?)\d{3}[\s.-]?\d{4}", text
    )
    linkedin = first_match(r"(?:https?://)?(?:www\.)?linkedin\.com/in/[^\s,;]+", text)
    github = first_match(r"(?:https?://)?(?:www\.)?github\.com/[^\s,;]+", text)
    website = first_match(r"https?://[^\s,;]+", text)

    if lines:
        name_parts = re.split(r"\s+", lines[0])
        if len(name_parts) >= 2:
            profile["first_name"] = profile["first_name"] or name_parts[0]
            profile["last_name"] = profile["last_name"] or name_parts[-1]

    profile["email"] = profile["email"] or email
    profile["phone"] = profile["phone"] or phone
    profile["linkedin"] = profile["linkedin"] or linkedin
    profile["github"] = profile["github"] or github
    if website and "linkedin.com" not in website and "github.com" not in website:
        profile["website"] = profile["website"] or website
    profile["resume_path"] = str(resume_path)

    school_line = next(
        (
            line
            for line in lines
            if re.search(r"university|college|institute|school", line, re.IGNORECASE)
        ),
        "",
    )
    if school_line:
        profile["school"] = profile["school"] or school_line

    degree = first_match(
        r"\b(?:B\.?S\.?|B\.?A\.?|M\.?S\.?|M\.?A\.?|Ph\.?D\.?|Bachelor(?:'s)?|Master(?:'s)?)\b",
        text,
    )
    if degree:
        profile["degree"] = profile["degree"] or degree

    grad_date = first_match(
        r"(?:May|June|December|Spring|Summer|Fall)\s+20\d{2}|20\d{2}", text
    )
    if grad_date:
        profile["grad_date"] = profile["grad_date"] or grad_date

    return profile


def write_profile(path: Path, profile: dict[str, Any]) -> None:
    path.write_text(json.dumps(profile, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Create a job application profile.json.")
    parser.add_argument(
        "--template",
        action="store_true",
        help="write a blank profile.json template",
    )
    parser.add_argument(
        "--resume",
        type=Path,
        help="optionally prefill the template from a resume PDF",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=PROFILE_PATH,
        help="output profile path, defaults to profile.json",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="overwrite an existing output file",
    )
    args = parser.parse_args()

    if not args.template and not args.resume:
        parser.error("use --template, optionally with --resume")

    if args.output.exists() and not args.force:
        raise SystemExit(f"{args.output} already exists. Use --force to overwrite it.")

    profile = blank_profile()
    if args.resume:
        if not args.resume.exists():
            raise SystemExit(f"Resume PDF not found: {args.resume}")
        profile = prefill_from_resume(profile, args.resume)

    write_profile(args.output, profile)
    print(f"Wrote {args.output}")
    if args.resume:
        print(
            "WARNING: Resume extraction is only a draft. Review profile.json manually; "
            "it is the source of truth used for applications."
        )


if __name__ == "__main__":
    main()
