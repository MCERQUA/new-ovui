"""Source for every fixture is Housecall Pro's public Get Jobs example
https://docs.housecallpro.com/docs/housecall-public-api/6c97704da8bf3-get-jobs

_page uses the 200 response's PaginatedList envelope. _job uses its Job,
Customer and Schedule fields. Names, IDs and times are invented. Tests vary
those two examples for date boundaries, optional fields and bad responses.
"""

from datetime import date
from zoneinfo import ZoneInfoNotFoundError

import pytest

from app.connect.housecall_replay import jobs_for_day


def _job(key="visit-a", start="2026-11-01T09:15:00", status="scheduled"):
    return dict(id=key, work_status=status, company_id="sample-shop",
                customer=dict(first_name="Lumi", last_name="Cloudfern"),
                schedule=dict(scheduled_start=start))


def _page(*jobs, number=1, pages=1, total=None):
    return dict(page=number, page_size=10, total_pages=pages,
                total_items=len(jobs) if total is None else total, jobs=list(jobs))


def _read(*pages, zone="America/Los_Angeles"):
    return jobs_for_day(list(pages), company_id="sample-shop",
                        day=date(2026, 11, 1), time_zone=zone)


def test_sort_repeated_hour_by_instant_and_omit_customer_fields():
    first = _page(_job(), *[_job(str(i), status="pro canceled") for i in range(9)],
                  pages=2, total=11)
    second = _page(_job("visit-b", "2026-11-01T08:45:00Z", "in progress"),
                   number=2, pages=2, total=11)
    assert _read(first, second) == [
        dict(id="visit-b", start="2026-11-01T01:45:00-07:00", status="in progress"),
        dict(id="visit-a", start="2026-11-01T01:15:00-08:00", status="scheduled"),
    ]


def test_local_day_boundaries_and_offset_fallback():
    local = _job("last", None)
    local["schedule"]["scheduled_start_local"] = "2026-11-01T23:59:59-08:00"
    jobs = [local, _job("before", "2026-11-01T06:59:59Z"),
            _job("first", "2026-11-01T07:00:00Z"), _job("after", "2026-11-02T08:00:00Z")]
    assert [row["id"] for row in _read(_page(*jobs))] == ["first", "last"]


def test_inactive_and_empty():
    assert _read(_page(*[_job(s, None, s) for s in (
        "needs scheduling", "complete rated", "complete unrated", "pro canceled",
        "user canceled")])) == []
    assert _read(_page(pages=0)) == _read(_page()) == []


@pytest.mark.parametrize("pages", [
    [], [{"error": "bad request"}], [_page(_job(), pages=2)],
    [_page(_job(), number=2)], [_page(_job(), total=2)], [_page(_job(), _job())],
    [_page(_job(), dict(_job("other", status="user canceled"), company_id="other-shop"))],
    [_page(_job(status="unknown"))], [_page(_job(start=None))], [_page(_job(start="bad"))],
    [_page(dict(_job(), schedule=dict(scheduled_start_local="2026-11-01T01:00:00")))],
])
def test_reject_unreliable_results(pages):
    with pytest.raises(ValueError):
        _read(*pages)


def test_unknown_time_zone():
    with pytest.raises(ZoneInfoNotFoundError):
        _read(_page(), zone="Invalid/Place")
