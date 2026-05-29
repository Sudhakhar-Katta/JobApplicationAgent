from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Any


_SPACE_RE = re.compile(r"\s+")
_PUNCT_EDGE_RE = re.compile(r"^[\s:;,\-–—*?!.]+|[\s:;,\-–—*?!.]+$")


def normalize_question(question: str, company: str = "") -> str:
    value = _SPACE_RE.sub(" ", question or "").strip().lower()
    value = _PUNCT_EDGE_RE.sub("", value)
    if company:
        company_value = _SPACE_RE.sub(" ", company).strip().lower()
        if company_value:
            value = re.sub(rf"\b{re.escape(company_value)}\b", "", value)
            for part in re.split(r"[\s,.\-_/&()]+", company_value):
                if len(part) >= 3:
                    value = re.sub(rf"\b{re.escape(part)}\b", "", value)
    value = re.sub(r"\s+([:;,\-–—*?!.])", r"\1", value)
    value = _SPACE_RE.sub(" ", value).strip()
    return _PUNCT_EDGE_RE.sub("", value)


def match_answer(
    question: str,
    answers: dict[str, Any],
    *,
    company: str = "",
    threshold: float = 0.86,
) -> tuple[str, str] | None:
    normalized = normalize_question(question, company)
    if not normalized:
        return None

    normalized_answers = {
        normalize_question(key, company): str(value)
        for key, value in answers.items()
        if str(key).strip() and value not in (None, "")
    }
    if normalized in normalized_answers:
        return normalized, normalized_answers[normalized]

    best_key = ""
    best_answer = ""
    best_score = 0.0
    for key, answer in normalized_answers.items():
        if not key:
            continue
        score = SequenceMatcher(None, normalized, key).ratio()
        if score > best_score:
            best_key = key
            best_answer = answer
            best_score = score

    if best_score >= threshold:
        return best_key, best_answer
    return None
