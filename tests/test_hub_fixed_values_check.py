"""Tests for scripts/hub-fixed-values-check.mjs (DS-0013).

Runs the checker on two small made-up folders (one fixed, one reading data)
for D3, D9, D11, D14 and D16, and on the real folder (exactly 21 rows).
"""
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "hub-fixed-values-check.mjs"
ROW_RE = re.compile(r"^(D\d+) (FIXED|READS_DATA|GONE) (\S+:\d+) (.+)$")
OPEN_RE = re.compile(r"^open: (\d+)$")
CHECK_ROWS = ("D3", "D9", "D11", "D14", "D16")


def run_check(folder: Path):
    proc = subprocess.run(
        ["node", str(SCRIPT), str(folder)],
        cwd=str(ROOT),
        text=True,
        capture_output=True,
    )
    rows = {}
    open_count = None
    for line in proc.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        m = ROW_RE.match(line)
        if m:
            row_id, status, loc, reason = m.groups()
            assert row_id not in rows, f"duplicate row {row_id}"
            rows[row_id] = {"status": status, "loc": loc, "reason": reason, "raw": line}
            continue
        o = OPEN_RE.match(line)
        if o:
            assert open_count is None, "two open lines"
            open_count = int(o.group(1))
            continue
        pytest.fail(f"unexpected checker output line: {line!r}")
    return proc, rows, open_count


def write_folder(base: Path, files):
    for rel, text in files.items():
        path = base / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


FIXED_FILES = {
    "nav.js": "{ id: 'modules', label: 'The 12 steps', view: 'plan.modules' },\n",
    "views/home.js": (
        "const rows = [{ href: '#/ads', icn: 'campaign', title: 'Advertising', "
        "meta: 'Google, Facebook, Instagram' }];\n"
        "const kpis = [{ state: c.awaiting_client > 10 ? 'warn' : 'ok' }];\n"
    ),
    "app.js": (
        "document.title = 'Demo Insulation Co. — Dashboard';\n"
        "sayBusiness('Demo Insulation Co.', 'AD');\n"
    ),
    "views/payments.js": (
        "import { usd } from '../money.js';\n"
        "const money = usd;\n"
    ),
}

READS_FILES = {
    "nav.js": (
        "const total = course.total ?? 12;\n"
        "export const stepLabel = `The ${total} steps`;\n"
    ),
    "views/home.js": (
        "const adsMeta = (sections.ads?.platforms || []).join(', ');\n"
        "const adsRow = { href: '#/ads', title: 'Advertising', meta: adsMeta };\n"
        "const warnAbove = settings.waiting_warn ?? 10;\n"
        "const kpi = { state: c.awaiting_client > warnAbove ? 'warn' : 'ok' };\n"
    ),
    "app.js": (
        "async function liveShell() {\n"
        "  const prof = await api.get('business.profile');\n"
        "  const label = prof.data.name;\n"
        "  document.title = `${label} — Dashboard`;\n"
        "  sayBusiness(label);\n"
        "}\n"
    ),
    "views/payments.js": (
        "const cur = company.currency || 'USD';\n"
        "const loc = company.locale || 'en-CA';\n"
        "const money = n => new Intl.NumberFormat(loc, "
        "{ style: 'currency', currency: cur }).format(n);\n"
    ),
    "views/home-live.js": (
        "const locale = company.locale || 'en-US';\n"
        "const tz = company.timezone;\n"
        "const today = new Intl.DateTimeFormat(locale, { timeZone: tz }).format(new Date());\n"
        "const money = (n, co) => new Intl.NumberFormat(co.locale, "
        "{ style: 'currency', currency: co.currency }).format(n);\n"
    ),
}


def test_fixed_folder_reports_the_five_rows_fixed_and_exits_nonzero(tmp_path):
    folder = tmp_path / "fixed"
    write_folder(folder, FIXED_FILES)
    proc, rows, open_count = run_check(folder)

    assert set(rows) == {f"D{i}" for i in range(1, 22)}
    for row_id in CHECK_ROWS:
        assert rows[row_id]["status"] == "FIXED", rows[row_id]["raw"]
    fixed_rows = [r for r in rows.values() if r["status"] == "FIXED"]
    assert len(fixed_rows) == len(CHECK_ROWS)
    assert open_count == len(fixed_rows) == 5
    # The fixed folder has open rows, so exit must not be 0.
    assert proc.returncode != 0, proc.stdout


def test_reads_data_folder_reports_the_five_rows_reading_data_and_exits_zero(tmp_path):
    folder = tmp_path / "reads"
    write_folder(folder, READS_FILES)
    proc, rows, open_count = run_check(folder)

    assert set(rows) == {f"D{i}" for i in range(1, 22)}
    for row_id in CHECK_ROWS:
        assert rows[row_id]["status"] == "READS_DATA", rows[row_id]["raw"]
    # Fixed values in this folder are only fallbacks beside a data read.
    assert not any(r["status"] == "FIXED" for r in rows.values()), [
        r["raw"] for r in rows.values() if r["status"] == "FIXED"
    ]
    assert open_count == 0
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_real_folder_prints_exactly_21_rows_and_open_matches_exit_code():
    proc, rows, open_count = run_check(ROOT)

    assert len(rows) == 21, f"expected exactly 21 rows, got {len(rows)}"
    assert list(rows) == [f"D{i}" for i in range(1, 22)]
    for row_id, row in rows.items():
        assert row["reason"].strip(), f"{row_id} has no reason"
    fixed_count = sum(1 for r in rows.values() if r["status"] == "FIXED")
    assert open_count == fixed_count
    assert proc.returncode == (0 if open_count == 0 else 1)
