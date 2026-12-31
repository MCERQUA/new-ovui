"""Offline read of synthetic Housecall Pro GET /jobs pages."""

from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo


def _start(job):
    schedule = job.get("schedule")
    if not isinstance(schedule, dict):
        raise ValueError("Missing schedule")
    stamp = schedule.get("scheduled_start") or schedule.get("scheduled_start_local")
    if not isinstance(stamp, str) or "T" not in stamp:
        raise ValueError("Missing scheduled start time")
    start = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    if start.tzinfo is None:
        # The documented scheduled_start is UTC even in the offset-free example.
        if not schedule.get("scheduled_start"):
            raise ValueError("Local time requires an offset")
        start = start.replace(tzinfo=timezone.utc)
    return start.astimezone(timezone.utc)


def jobs_for_day(pages, *, company_id: str, day: date, time_zone: str):
    """List active visits starting on a local date from a complete replay.

    The caller supplies the expected company independently of the pages.
    Reject partial or mixed results before returning any jobs.
    """
    if not isinstance(company_id, str) or not company_id.strip() or type(day) is not date:
        raise ValueError("Expected a company ID and a calendar date")
    zone = ZoneInfo(time_zone)
    if not isinstance(pages, list) or not pages:
        raise ValueError("Expected a list of jobs pages")
    seen = set()
    visits = []
    total = None
    for number, page in enumerate(pages, 1):
        if not isinstance(page, dict) or not isinstance(page.get("jobs"), list):
            raise ValueError("Invalid jobs response")
        if any(type(page.get(k)) is not int for k in ("page", "total_pages", "total_items")):
            raise ValueError("Invalid pagination")
        if total is None:
            total = page["total_items"]
        if (page["page"] != number or page["total_items"] != total
                or page["total_pages"] != len(pages)
                and not (total == 0 and len(pages) == 1 and page["total_pages"] == 0)):
            raise ValueError("Inconsistent or incomplete jobs pages")
        for job in page["jobs"]:
            if not isinstance(job, dict) or job.get("company_id") != company_id:
                raise ValueError("Invalid job or unexpected company")
            key = job.get("id")
            if not isinstance(key, str) or not key.strip() or key in seen:
                raise ValueError("Missing or duplicate job ID")
            seen.add(key)
            status = job.get("work_status")
            if status in ("needs scheduling", "complete rated", "complete unrated",
                          "user canceled", "pro canceled"):
                continue
            if status not in ("scheduled", "in progress"):
                raise ValueError("Unknown job status")
            start = _start(job)
            local = start.astimezone(zone)
            if local.date() == day:
                visits.append((start, key, local.isoformat(), status))
    if len(seen) != total:
        raise ValueError("Job count mismatch")
    return [{"id": key, "start": local, "status": status}
            for _, key, local, status in sorted(visits)]
