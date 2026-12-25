"""Preview US jobs or explicitly import one US title search into the Job Feed."""
import argparse
import os
import sys
from pathlib import Path
from urllib.parse import urlparse

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
BASE = "https://api.thejobsapi.com/v1"


def normalize(job):
    if not isinstance(job, dict) or job.get("country", "US") != "US":
        return None
    if not all(isinstance(job.get(f), str) and job[f].strip() for f in ("title", "organization", "url")):
        return None
    try:
        url = urlparse(job["url"])
    except ValueError:
        return None
    if url.scheme != "https" or not url.hostname or not isinstance(job.get("locations"), list):
        return None
    place = next((p for p in job["locations"] if isinstance(p, dict) and p.get("country") == "US"), None)
    if not place or not isinstance(place.get("city") or place.get("label") or "US", str):
        return None
    if any(not isinstance(job.get(name), (str, type(None))) for name in
           ("description_text", "posted_at", "work_arrangement")):
        return None
    salary = job.get("salary") or {}
    low = high = None
    if isinstance(salary, dict) and salary.get("currency") == "USD" and salary.get("period") == "YEAR":
        minimum, maximum = salary.get("min"), salary.get("max")
        if type(minimum) is int and type(maximum) is int and 0 < minimum <= maximum:
            low, high = minimum, maximum
        elif minimum in (None, 0) and type(maximum) is int and maximum > 0:
            high = maximum
    return {
        "job_title": job["title"], "employer_name": job["organization"],
        "job_city": place.get("city") or place.get("label"), "job_country": "US",
        "job_apply_link": job["url"], "job_description": job.get("description_text") or "",
        "job_posted_at_datetime_utc": job.get("posted_at"),
        "job_min_salary": low, "job_max_salary": high,
        "work_arrangement": "remote" if job.get("remote") is True else job.get("work_arrangement"),
    }


def fetch_jobs(title, key=None):
    params = {"limit": 25}
    headers = {}
    if title:
        params["title"] = title
    if key:
        params.update(country="US", description="text", window="24h")
        headers["Authorization"] = f"Bearer {key}"
    try:
        response = requests.get(BASE + ("/jobs" if key else "/demo/jobs"), params=params,
                                headers=headers, timeout=15, allow_redirects=False)
        if response.status_code != 200:
            raise SystemExit(f"The Jobs API returned HTTP {response.status_code}. Nothing imported.")
        data = response.json()
    except (requests.RequestException, ValueError):
        raise SystemExit("Could not read The Jobs API response. Nothing imported.") from None
    if not isinstance(data, dict) or not isinstance(data.get("jobs"), list):
        raise SystemExit("Missing jobs list. Nothing imported.")
    return [row for job in data["jobs"][:25] if (row := normalize(job))]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("title", nargs="?", default="")
    parser.add_argument("--account", action="store_true", help="Use THEJOBSAPI_KEY and save matches")
    args = parser.parse_args()
    title = args.title.strip()
    if not args.account:
        jobs = fetch_jobs(title)
        print(f"US sample: {len(jobs)} jobs on this page. Nothing saved.")
        for job in jobs:
            print(job["job_title"], job["employer_name"], job["job_apply_link"], sep=" | ")
        return
    if not title:
        parser.error("--account requires a job title")

    from app.core.job_collector import save_jobs
    from app.core.job_filters import flag_low_quality_jobs

    key = os.getenv("THEJOBSAPI_KEY", "").strip()
    if not key:
        parser.error("Set THEJOBSAPI_KEY in .env before importing")
    result = save_jobs(fetch_jobs(title, key), source="thejobsapi")
    if "error" in result:
        raise SystemExit("Could not save the jobs.")
    if result["new"]:
        flag_low_quality_jobs()


if __name__ == "__main__":
    main()
