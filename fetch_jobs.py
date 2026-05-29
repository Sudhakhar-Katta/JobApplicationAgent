#!/usr/bin/env python3
"""
fetch_jobs.py — Data layer for the job-application agent.

Pulls the structured listings.json from a cvrve/Simplify-style internship repo,
filters it to your criteria, classifies each posting's ATS platform, and writes
a clean target list (JSON + CSV) for the form-filling layer to consume.

Zero dependencies (stdlib only). Tested against vanshb03/Summer2027-Internships.

Examples:
    python fetch_jobs.py --seasons Summer --titles software,frontend,ml
    python fetch_jobs.py --needs-sponsorship --locations Remote,CA,"New York"
    python fetch_jobs.py --auto-fillable-only
"""

import argparse
import csv
import json
import sys
import urllib.request
from datetime import datetime, timezone
from urllib.parse import urlparse

RAW_URL = "https://raw.githubusercontent.com/{repo}/{branch}/.github/scripts/listings.json"

# Sponsorship values that block applicants who need visa sponsorship.
BLOCKS_SPONSORSHIP = {"U.S. Citizenship is Required", "Does Not Offer Sponsorship"}

# host substring -> (ats label, currently supported by the local filler?)
ATS_RULES = [
    ("greenhouse.io",      ("greenhouse", True)),
    ("ashbyhq.com",        ("ashby",      False)),
    ("lever.co",           ("lever",      False)),
    ("myworkdayjobs.com",  ("workday",    False)),
    ("icims.com",          ("icims",      False)),
    ("rippling.com",       ("rippling",   False)),
    ("workatastartup.com", ("ycombinator", False)),
    ("amazon.jobs",        ("amazon",     False)),
    ("tesla.com",          ("tesla",      False)),
]


def classify_ats(url: str):
    host = (urlparse(url).netloc or "").lower()
    for needle, result in ATS_RULES:
        if needle in host:
            return result
    return ("other", False)


def fetch_listings(repo: str, branch: str):
    url = RAW_URL.format(repo=repo, branch=branch)
    req = urllib.request.Request(url, headers={"User-Agent": "job-agent/1.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def matches(job, args) -> bool:
    if not args.include_inactive and not job.get("active", False):
        return False
    if args.seasons and (job.get("season") or "").lower() not in args.seasons:
        return False
    if args.needs_sponsorship and job.get("sponsorship") in BLOCKS_SPONSORSHIP:
        return False
    if args.titles:
        title = (job.get("title") or "").lower()
        if not any(k in title for k in args.titles):
            return False
    if args.locations:
        locs = " ".join(job.get("locations") or []).lower()
        if not any(k in locs for k in args.locations):
            return False
    return True


def to_target(job):
    ats, auto = classify_ats(job.get("url", ""))
    posted = job.get("date_posted")
    return {
        "company": job.get("company_name"),
        "title": job.get("title"),
        "locations": job.get("locations") or [],
        "season": job.get("season"),
        "sponsorship": job.get("sponsorship"),
        "url": job.get("url"),
        "ats": ats,
        "auto_fillable": auto,
        "date_posted": datetime.fromtimestamp(posted, tz=timezone.utc).date().isoformat()
        if posted else None,
        "id": job.get("id"),
        "status": "pending",  # NEXT: form-filler updates this -> filled / submitted / skipped
    }


def csv_list(value):
    return [v.strip().lower() for v in value.split(",") if v.strip()] if value else []


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--repo", default="vanshb03/Summer2027-Internships")
    p.add_argument("--branch", default="dev")
    p.add_argument("--seasons", type=csv_list, default=[], help="e.g. Summer,Winter")
    p.add_argument("--titles", type=csv_list, default=[], help="keyword substrings, e.g. software,ml,frontend")
    p.add_argument("--locations", type=csv_list, default=[], help="substrings, e.g. Remote,CA,\"New York\"")
    p.add_argument("--needs-sponsorship", action="store_true",
                   help="drop postings requiring citizenship / no sponsorship")
    p.add_argument("--include-inactive", action="store_true")
    p.add_argument("--auto-fillable-only", action="store_true",
                   help="keep only Greenhouse/Ashby/Lever (deterministic adapters)")
    p.add_argument("--out", default="targets.json")
    args = p.parse_args()

    try:
        listings = fetch_listings(args.repo, args.branch)
    except Exception as e:
        sys.exit(f"Failed to fetch listings: {e}")

    targets = [to_target(j) for j in listings if matches(j, args)]
    if args.auto_fillable_only:
        targets = [t for t in targets if t["auto_fillable"]]
    targets.sort(key=lambda t: t["date_posted"] or "", reverse=True)

    with open(args.out, "w") as f:
        json.dump(targets, f, indent=2)
    csv_path = args.out.rsplit(".", 1)[0] + ".csv"
    with open(csv_path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["company", "title", "locations", "season", "sponsorship", "ats", "auto_fillable", "url"])
        for t in targets:
            w.writerow([t["company"], t["title"], "; ".join(t["locations"]),
                        t["season"], t["sponsorship"], t["ats"], t["auto_fillable"], t["url"]])

    by_ats, auto_n = {}, 0
    for t in targets:
        by_ats[t["ats"]] = by_ats.get(t["ats"], 0) + 1
        auto_n += t["auto_fillable"]
    print(f"Pulled {len(listings)} listings -> {len(targets)} match your filters")
    print(f"Auto-fillable (Greenhouse/Ashby/Lever): {auto_n}")
    print("By ATS: " + ", ".join(f"{k}={v}" for k, v in sorted(by_ats.items(), key=lambda x: -x[1])))
    print(f"Wrote {args.out} and {csv_path}")


if __name__ == "__main__":
    main()
