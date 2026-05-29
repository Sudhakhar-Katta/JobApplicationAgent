from __future__ import annotations

import json
from typing import Any

import httpx


OLLAMA_URL = "http://localhost:11434/api/chat"


class OllamaError(RuntimeError):
    pass


async def chat(model: str, messages: list[dict[str, str]], *, timeout: float = 90.0) -> str:
    payload = {"model": model, "messages": messages, "stream": False}
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(OLLAMA_URL, json=payload)
            resp.raise_for_status()
    except httpx.RequestError as exc:
        raise OllamaError(
            "Ollama is unreachable at http://localhost:11434. Start Ollama and pull the configured model."
        ) from exc
    except httpx.HTTPStatusError as exc:
        raise OllamaError(f"Ollama returned HTTP {exc.response.status_code}: {exc.response.text}") from exc

    data = resp.json()
    content = (data.get("message") or {}).get("content")
    if not content:
        raise OllamaError("Ollama returned an empty response.")
    return content.strip()


def parse_json_object(text: str) -> dict[str, Any]:
    try:
        value = json.loads(text)
        return value if isinstance(value, dict) else {}
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start >= 0 and end > start:
            value = json.loads(text[start : end + 1])
            return value if isinstance(value, dict) else {}
    return {}


async def structure_profile(model: str, resume_text: str, blank_profile: dict[str, Any]) -> dict[str, Any]:
    prompt = (
        "Extract a job application profile from this resume. Return only valid JSON with exactly these keys. "
        "Use empty strings or false when unknown. Do not invent facts.\n\n"
        f"Schema/template:\n{json.dumps(blank_profile, indent=2)}\n\n"
        f"Resume text:\n{resume_text[:18000]}"
    )
    content = await chat(
        model,
        [
            {"role": "system", "content": "You extract structured applicant profiles as strict JSON."},
            {"role": "user", "content": prompt},
        ],
    )
    extracted = parse_json_object(content)
    merged = dict(blank_profile)
    for key in merged:
        if key in extracted and extracted[key] is not None:
            merged[key] = extracted[key]
    return merged


async def draft_answer(
    model: str,
    *,
    profile: dict[str, Any],
    raw_resume_text: str,
    company: str,
    role: str,
    question: str,
) -> str:
    content = await chat(
        model,
        [
            {
                "role": "system",
                "content": (
                    "Draft concise, truthful job application answers. Use only the provided profile/resume context. "
                    "If the answer is unknown, say what the applicant should verify."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"Company: {company}\nRole: {role}\nQuestion: {question}\n\n"
                    f"Profile:\n{json.dumps(profile, indent=2)}\n\n"
                    f"Resume text:\n{raw_resume_text[:12000]}\n\n"
                    "Draft the answer only, no preamble."
                ),
            },
        ],
    )
    return content.strip()
