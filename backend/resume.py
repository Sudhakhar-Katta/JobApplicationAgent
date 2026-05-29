from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pdfplumber

from profile import blank_profile


def extract_pdf_text(path: Path) -> str:
    with pdfplumber.open(path) as pdf:
        return "\n".join(page.extract_text() or "" for page in pdf.pages)


def first_match(pattern: str, text: str, flags: int = re.IGNORECASE) -> str:
    match = re.search(pattern, text, flags)
    return match.group(0).strip() if match else ""


def heuristic_profile(resume_text: str, resume_path: Path) -> dict[str, Any]:
    profile = blank_profile()
    lines = [line.strip() for line in resume_text.splitlines() if line.strip()]
    if lines:
        parts = re.split(r"\s+", lines[0])
        if len(parts) >= 2:
            profile["first_name"] = parts[0]
            profile["last_name"] = parts[-1]
    profile["email"] = first_match(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", resume_text)
    profile["phone"] = first_match(r"(?:\+?1[\s.-]?)?(?:\(?\d{3}\)?[\s.-]?)\d{3}[\s.-]?\d{4}", resume_text)
    profile["linkedin"] = first_match(r"(?:https?://)?(?:www\.)?linkedin\.com/in/[^\s,;]+", resume_text)
    profile["github"] = first_match(r"(?:https?://)?(?:www\.)?github\.com/[^\s,;]+", resume_text)
    profile["website"] = first_match(r"https?://[^\s,;]+", resume_text)
    profile["resume_path"] = str(resume_path)
    school = next((line for line in lines if re.search(r"university|college|institute|school", line, re.I)), "")
    profile["school"] = school
    profile["degree"] = first_match(
        r"\b(?:B\.?S\.?|B\.?A\.?|M\.?S\.?|M\.?A\.?|Ph\.?D\.?|Bachelor(?:'s)?|Master(?:'s)?)\b",
        resume_text,
    )
    profile["grad_date"] = first_match(r"(?:May|June|December|Spring|Summer|Fall)\s+20\d{2}|20\d{2}", resume_text)
    return profile
