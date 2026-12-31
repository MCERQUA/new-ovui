"""Offline checks for the dated comparison and its product matches."""
from collections import Counter
import csv
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

import pytest

from tools.connector_matrix import MARKER, MATRIX, REPORT, render

CONFIG = Path(__file__).resolve().parents[1] / "app/config"


def rows():
    with MATRIX.open(encoding="utf-8", newline="") as data:
        return list(csv.DictReader(data))


def test_sources_and_marks():
    data = rows()
    assert len(data) == len({r["Service"] for r in data}) == 1510
    assert all(r["Claude"] or r["OpenAI"] or r["Directory ID"] for r in data)
    assert sum(bool(r["Claude"] and r["OpenAI"]) for r in data) == 132
    assert sum(bool(r["Directory ID"] and (r["Claude"] or r["OpenAI"])) for r in data) == 123
    for name, base, count in (
        ("Claude", "https://claude.com/marketplace/plugins/", 1187),
        ("OpenAI", "https://openai.com/business/plugins/", 219),
    ):
        links = [url for r in data for url in r[name + " listings"].split()]
        assert len(links) == len(set(links)) == count
        assert all(re.fullmatch(re.escape(base) + r"[A-Za-z0-9-]+", url) for url in links)
    marks = [urlsplit(r["Logo"]) for r in data if r["Logo"]]
    assert len(marks) == 543
    for mark in marks:
        assert mark.scheme == "https" and mark.hostname and not mark.username
        assert not mark.fragment
        if mark.query:
            assert mark.hostname == "assets.claude.com" and mark.query == "w=128&fit=max&auto=format"
    assert all(not value.startswith(("=", "+", "-", "@", "\t")) for r in data for value in r.values())


def test_directory_routes_and_recommendations():
    apps = json.loads((CONFIG / "app-directory.json").read_text())["apps"]
    credentials = json.loads((CONFIG / "connectors-catalog.json").read_text())["credentials"]
    oauth = {a["name"] for a in credentials if a["type"] == "oauth2"}
    data = rows()
    local = {r["Directory ID"]: r for r in data if r["Directory ID"]}
    assert len(local) == sum(bool(r["Directory ID"]) for r in data) == len(apps) == 365
    for app in apps:
        r = local[app["id"]]
        assert (r["Service"], r["Directory state"]) == (app["name"], app["state"])
        if app["name"] in oauth:
            assert (r["Decision"], r["Basis"]) == ("We have it", "OAuth setup")
        elif app["state"] in ("ready", "shared"):
            assert r["Decision"] == "We have it"
        elif app["state"] == "no":
            assert r["Decision"] == "Not needed"
        else:
            assert r["Decision"] == "We should have it"
    assert all(r["Basis"] and (r["Directory ID"] or r["Decision"] != "We have it") for r in data)
    assert Counter(r["Decision"] for r in data) == {
        "We have it": 25, "We should have it": 357, "Not needed": 1128,
    }
    assert local["microsoft_teams"]["OpenAI"] == "Teams"
    assert local["capsule"]["OpenAI"] == "Capsule CRM"
    assert local["salesforce"]["Claude"].split(" / ") == ["Salesforce - Beta", "Salesforce"]
    assert local["quickbooks"]["Claude"].split(" / ") == ["[Retiring] Intuit QuickBooks", "Intuit QuickBooks"]
    assert not local["github"]["Claude"]  # No standalone remote listing in this snapshot.


def test_published_matrix_and_bad_input():
    data = rows()
    intro, _, _ = REPORT.read_text(encoding="utf-8").partition(MARKER)
    assert REPORT.read_text(encoding="utf-8") == intro + render(data)
    assert intro.count("2026-12-31") == 3
    with pytest.raises(ValueError, match="Invalid decision"):
        render([dict(data[0], Decision="unknown")])
    with pytest.raises(ValueError, match="Mismatch"):
        render([{**data[0], "Claude": "Example", "Claude listings": ""}])
