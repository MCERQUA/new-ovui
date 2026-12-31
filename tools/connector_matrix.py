"""Render the reviewed CSV as a side-by-side Markdown comparison, without network access."""
import csv
from html import escape
from pathlib import Path
import sys

DOCS = Path(__file__).resolve().parents[1] / "docs/features"
MATRIX = DOCS / "connector-matrix.csv"
REPORT = DOCS / "connector-matrix.md"
MARKER = "<!-- Generated from connector-matrix.csv by tools/connector_matrix.py -->"
DECISIONS = ("We have it", "We should have it", "Not needed")


def cell(text):
    return escape(text).replace("|", "&#124;").replace("[", "&#91;").replace("]", "&#93;")


def listing(row, provider):
    names = row[provider].split(" / ") if row[provider] else []
    links = row[provider + " listings"].split()
    if len(names) != len(links):
        raise ValueError(f"Mismatch between labels and links for {row['Service']}")
    return " · ".join(f"[{cell(n)}]({url})" for n, url in zip(names, links)) or "—"


def section(row):
    if row["Decision"] == DECISIONS[0]:
        return "Available setup paths"
    if row["Decision"] == DECISIONS[1]:
        if not row["Directory ID"]:
            return "Proposed additions"
        if row["Claude"] or row["OpenAI"]:
            return "Existing entries to finish"
        return "Other entries in our backlog"
    if row["Directory ID"]:
        return "Blocked entries"
    if row["Claude"] and row["OpenAI"]:
        return "Other listings on both platforms"
    return "Other Claude listings" if row["Claude"] else "Other OpenAI listings"


def render(rows):
    sections = {}
    for row in rows:
        if row["Decision"] not in DECISIONS:
            raise ValueError(f"Invalid decision for {row['Service']}")
        sections.setdefault(section(row), []).append(row)
    result = [MARKER, ""]
    for title in ("Available setup paths", "Existing entries to finish", "Proposed additions",
                  "Blocked entries", "Other entries in our backlog", "Other listings on both platforms",
                  "Other OpenAI listings", "Other Claude listings"):
        group = sections.get(title, [])
        if not group:
            continue
        result.extend([f"## {title} ({len(group)})", ""])
        # Keep the large secondary lists searchable in the CSV and compact here.
        collapsed = title.startswith("Other ")
        if collapsed:
            result.extend(["<details><summary>Show comparison</summary>", ""])
        result.extend(["| Service | Claude | OpenAI | OpenVoiceUI | Decision | Basis |",
                       "| --- | --- | --- | --- | --- | --- |"])
        for row in group:
            logo = escape(row["Logo"])
            image = f'<img src="{logo}" width="20" height="20" alt=""> ' if logo else ""
            state = row["Directory state"] or "—"
            result.append(
                f'| {image}{cell(row["Service"])} | {listing(row, "Claude")} | '
                f'{listing(row, "OpenAI")} | {state} | {row["Decision"]} | {cell(row["Basis"])} |'
            )
        result.append("")
        if collapsed:
            result.extend(["</details>", ""])
    return "\n".join(result)


def main():
    old = REPORT.read_text(encoding="utf-8")
    intro, marker, _ = old.partition(MARKER)
    if not marker:
        raise SystemExit("Missing matrix marker")
    with MATRIX.open(encoding="utf-8", newline="") as data:
        updated = intro + render(csv.DictReader(data))
    if sys.argv[1:] == ["--write"]:
        REPORT.write_text(updated, encoding="utf-8")
    elif updated != old:
        raise SystemExit("Run python3 tools/connector_matrix.py --write and review the diff.")


if __name__ == "__main__":
    main()
