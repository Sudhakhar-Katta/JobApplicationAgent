import fetch_jobs
from backend.jobs import fetch_targets


def test_only_greenhouse_is_currently_auto_fillable():
    assert fetch_jobs.classify_ats("https://boards.greenhouse.io/acme/jobs/1") == ("greenhouse", True)
    assert fetch_jobs.classify_ats("https://jobs.ashbyhq.com/acme/1") == ("ashby", False)
    assert fetch_jobs.classify_ats("https://jobs.lever.co/acme/1") == ("lever", False)


def test_auto_fillable_filter_keeps_only_supported_adapter(monkeypatch):
    listings = [
        {"id": "g", "active": True, "season": "summer", "title": "Software Intern", "url": "https://boards.greenhouse.io/acme/jobs/1"},
        {"id": "a", "active": True, "season": "summer", "title": "Software Intern", "url": "https://jobs.ashbyhq.com/acme/1"},
    ]

    monkeypatch.setattr(fetch_jobs, "fetch_listings", lambda repo, branch: listings)
    targets = fetch_targets({"seasons": ["summer"], "titles": ["software"], "auto_fillable_only": True})

    assert [target["id"] for target in targets] == ["g"]
