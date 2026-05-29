from __future__ import annotations

from argparse import Namespace
from typing import Any

import fetch_jobs


def normalize_csv(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [item.strip().lower() for item in value.split(",") if item.strip()]
    return [str(item).strip().lower() for item in value if str(item).strip()]


def fetch_targets(filters: dict[str, Any]) -> list[dict[str, Any]]:
    args = Namespace(
        repo=filters.get("repo") or "vanshb03/Summer2027-Internships",
        branch=filters.get("branch") or "dev",
        seasons=normalize_csv(filters.get("seasons")),
        titles=normalize_csv(filters.get("titles")),
        locations=normalize_csv(filters.get("locations")),
        needs_sponsorship=bool(filters.get("needs_sponsorship")),
        include_inactive=bool(filters.get("include_inactive")),
        auto_fillable_only=bool(filters.get("auto_fillable_only")),
    )
    listings = fetch_jobs.fetch_listings(args.repo, args.branch)
    targets = [fetch_jobs.to_target(job) for job in listings if fetch_jobs.matches(job, args)]
    if args.auto_fillable_only:
        targets = [target for target in targets if target["auto_fillable"]]
    targets.sort(key=lambda target: target["date_posted"] or "", reverse=True)
    return targets
