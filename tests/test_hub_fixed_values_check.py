"""Tests for scripts/hub-fixed-values-check.mjs (DS-0013).

Runs the checker on two small made-up folders (one fixed, one reading data)
for D3, D9, D11, D14 and D16, on bad-root and throwing-row cases, and on the
real folder (exactly 21 rows).
"""
import os
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = Path(os.environ.get(
    "HUB_CHECK_SCRIPT", str(ROOT / "scripts" / "hub-fixed-values-check.mjs")
))
ROW_RE = re.compile(
    r"^(D\d+) (FIXED|READS_DATA|GONE|CANNOT-TELL|ERROR) (\S+:\d+) (.+)$"
)
OPEN_RE = re.compile(r"^open: (\d+)$")
CHECK_ROWS = ("D3", "D9", "D11", "D14", "D16")
ALL_ROWS = [f"D{i}" for i in range(1, 22)]


def run_check(folder: Path, script: Path = SCRIPT):
    proc = subprocess.run(
        ["node", str(script), str(folder)],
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

# A folder where every one of the 21 rows is settled as READS_DATA (no fixed
# value, no CANNOT-TELL, no ERROR). Used to check that exit 0 really means
# clean and that an ERROR or CANNOT-TELL row alone makes the exit nonzero.
CLEAN_FILES = {
    "nav.js": (
        "export const NAV = summary.menu || [\n"
        "  {\n"
        "    id: 'ads',\n"
        "    pages: [\n"
        "      { id: 'fb', label: ads_config.facebook },\n"
        "      { id: 'ig', label: ads_config.instagram },\n"
        "    ],\n"
        "  },\n"
        "];\n"
        "export const stepLabel = `The ${course.total} steps`;\n"
        "const TABS = NAV.slice(0, 4, menu.pinned);\n"
        "function listing(directories) {\n"
        "  return { label: 'Google Business', source: directories.map(d => d.name) };\n"
        "}\n"
    ),
    "api.js": (
        "export const SOURCES = {\n"
        "  'ads.board': { live: '/api/ads/board', fixture: null, ready: 'live' },\n"
        "  'caps': { live: summary.capabilities, ready: 'live' },\n"
        "};\n"
        "export async function badges() {\n"
        "  if (MODE !== 'live') return {};\n"
        "  const hub = await get('hub.summary');\n"
        "  return hub;\n"
        "}\n"
    ),
    "ads.js": (
        "function metaPage(api, name) {\n"
        "  return platforms.map(p => p.name).join(',');\n"
        "}\n"
        "function gaugesHtml(cfg) {\n"
        "  return cfg.gauges;\n"
        "}\n"
    ),
    "views/home.js": (
        "export const adsRow = { href: '#/ads', title: 'Advertising', "
        "meta: sections.ads.platforms.join(', ') };\n"
        "export const kpi = { state: c.awaiting_client > settings.waiting_warn ? 'warn' : 'ok' };\n"
    ),
    "views/home-live.js": (
        "const tz = company.timezone;\n"
        "const DOW_NAMES = ['Sun', 'Mon'];\n"
        "const today = new Intl.DateTimeFormat('en-US', { timeZone: tz }).format(new Date());\n"
    ),
    "views/account.js": (
        "const accountView = {\n"
        "  async platforms() {\n"
        "    const apps = connected_apps.map(x => ({ name: x.name, on: x.on }));\n"
        "    return apps;\n"
        "  },\n"
        "};\n"
    ),
    "app.js": (
        "async function liveShell() {\n"
        "  const prof = await api.get('business.profile');\n"
        "  const label = prof.data.name;\n"
        "  document.title = `${label} — Dashboard`;\n"
        "  sayBusiness(label);\n"
        "}\n"
        "function demoBar() {\n"
        "  if (api.isLive) return '';\n"
        "  return '<div class=\"demobar\">demo-only</div>';\n"
        "}\n"
    ),
    "views/payments.js": (
        "const money = usd;\n"
        "const companyCurrency = company.currency;\n"
        "const note = 'Stripe or similar';\n"
        "const processor = company.payment_processor;\n"
    ),
    "adapters.js": (
        "const JOB_STAGE_LABEL = job_schema.stages;\n"
    ),
    "views/ask.js": (
        "const stages = [...status_sets];\n"
    ),
    "views/live-sections.js": (
        "const profileView = {\n"
        "  async business(api) {\n"
        "    const prof = await api.get('business.profile');\n"
        "    return { name: prof.name };\n"
        "  },\n"
        "};\n"
    ),
}


def test_fixed_folder_reports_the_five_rows_fixed_and_exits_nonzero(tmp_path):
    folder = tmp_path / "fixed"
    write_folder(folder, FIXED_FILES)
    proc, rows, open_count = run_check(folder)

    assert set(rows) == set(ALL_ROWS)
    for row_id in CHECK_ROWS:
        assert rows[row_id]["status"] == "FIXED", rows[row_id]["raw"]
    for row_id in ALL_ROWS:
        if row_id not in CHECK_ROWS:
            # The other rows have no recognisable place in this small folder:
            # that is CANNOT-TELL, never GONE.
            assert rows[row_id]["status"] == "CANNOT-TELL", rows[row_id]["raw"]
    fixed_rows = [r for r in rows.values() if r["status"] == "FIXED"]
    assert len(fixed_rows) == len(CHECK_ROWS)
    assert open_count == len(fixed_rows) == 5
    # The fixed folder has open rows, so exit must not be 0.
    assert proc.returncode != 0, proc.stdout


def test_reads_data_folder_reports_reads_and_cannot_tell_for_missing_places(tmp_path):
    folder = tmp_path / "reads"
    write_folder(folder, READS_FILES)
    proc, rows, open_count = run_check(folder)

    assert set(rows) == set(ALL_ROWS)
    for row_id in CHECK_ROWS:
        assert rows[row_id]["status"] == "READS_DATA", rows[row_id]["raw"]
    # This folder also supplies the data reads for D15 (home-live.js).
    assert rows["D15"]["status"] == "READS_DATA", rows["D15"]["raw"]
    # Fixed values in this folder are only fallbacks beside a data read.
    assert not any(r["status"] == "FIXED" for r in rows.values()), [
        r["raw"] for r in rows.values() if r["status"] == "FIXED"
    ]
    for row_id in ALL_ROWS:
        if row_id not in CHECK_ROWS + ("D15",):
            assert rows[row_id]["status"] == "CANNOT-TELL", rows[row_id]["raw"]
    assert open_count == 0
    # Missing places are CANNOT-TELL and count as not clean, so exit is nonzero.
    assert proc.returncode != 0, proc.stdout + proc.stderr


@pytest.mark.parametrize("kind", ["missing", "empty", "not_hub", "file"])
def test_bad_root_is_an_error_not_21_gone_rows_with_exit_zero(tmp_path, kind):
    target = tmp_path / "root"
    if kind == "empty":
        target.mkdir()
    elif kind == "not_hub":
        target.mkdir()
        (target / "unrelated.js").write_text("export const x = 1;\n", encoding="utf-8")
    elif kind == "file":
        target.write_text("not a directory\n", encoding="utf-8")

    proc, rows, open_count = run_check(target)

    assert proc.returncode != 0, proc.stdout + proc.stderr
    assert "error:" in proc.stderr.lower(), proc.stderr
    assert rows == {}, f"bad root should not print row verdicts: {proc.stdout!r}"
    assert open_count is None


def test_clean_folder_all_rows_settled_exits_zero(tmp_path):
    folder = tmp_path / "clean"
    write_folder(folder, CLEAN_FILES)
    proc, rows, open_count = run_check(folder)

    assert set(rows) == set(ALL_ROWS)
    assert all(r["status"] in ("READS_DATA", "GONE") for r in rows.values()), [
        r["raw"] for r in rows.values()
        if r["status"] not in ("READS_DATA", "GONE")
    ]
    assert open_count == 0
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_row_that_throws_is_error_state_and_not_clean(tmp_path):
    folder = tmp_path / "clean"
    write_folder(folder, CLEAN_FILES)
    src = SCRIPT.read_text(encoding="utf-8")
    marker = "id: 'D1',\n    run() {\n"
    assert marker in src, "could not find D1 run() to inject a throw"
    broken = tmp_path / "broken-check.mjs"
    broken.write_text(
        src.replace(marker, marker + "      throw new Error('synthetic row boom');\n", 1),
        encoding="utf-8",
    )

    proc, rows, open_count = run_check(folder, script=broken)

    assert set(rows) == set(ALL_ROWS)
    assert rows["D1"]["status"] == "ERROR", rows["D1"]["raw"]
    assert "synthetic row boom" in rows["D1"]["reason"], rows["D1"]["raw"]
    for row_id in ALL_ROWS:
        if row_id != "D1":
            assert rows[row_id]["status"] in ("READS_DATA", "GONE"), rows[row_id]["raw"]
    fixed_count = sum(1 for r in rows.values() if r["status"] == "FIXED")
    assert open_count == fixed_count == 0
    assert proc.returncode != 0, proc.stdout + proc.stderr


def test_comments_and_strings_do_not_make_a_fixed_row_read_data(tmp_path):
    folder = tmp_path / "commented"
    files = dict(FIXED_FILES)
    files["views/home.js"] = files["views/home.js"] + (
        "// settings.waiting_warn is only mentioned in a comment\n"
        "/* settings.waiting_warn threshold */\n"
        "const note = 'settings.waiting_warn';\n"
        "const tpl = `settings.waiting_warn`;\n"
    )
    write_folder(folder, files)
    proc, rows, open_count = run_check(folder)

    assert rows["D16"]["status"] == "FIXED", rows["D16"]["raw"]
    assert rows["D16"]["loc"].endswith(":2"), rows["D16"]["raw"]


def test_untied_dead_code_data_read_is_cannot_tell_not_reads_data(tmp_path):
    folder = tmp_path / "dead"
    files = dict(FIXED_FILES)
    files["views/home.js"] = files["views/home.js"] + ("\n" * 25) + (
        "export function deadCode(settings) { return settings.waiting_warn; }\n"
    )
    write_folder(folder, files)
    proc, rows, open_count = run_check(folder)

    assert rows["D16"]["status"] == "CANNOT-TELL", rows["D16"]["raw"]


def test_gone_only_when_the_place_is_found(tmp_path):
    gone_files = {
        "nav.js": FIXED_FILES["nav.js"],
        "views/home.js": (
            "const kpi = { state: c.awaiting_client > warnAbove ? 'warn' : 'ok' };\n"
        ),
    }
    gone_folder = tmp_path / "gone"
    write_folder(gone_folder, gone_files)
    _, gone_rows, _ = run_check(gone_folder)
    assert gone_rows["D16"]["status"] == "GONE", gone_rows["D16"]["raw"]

    cannot_files = {
        "nav.js": FIXED_FILES["nav.js"],
        "views/home.js": "const unrelated = 1;\n",
    }
    cannot_folder = tmp_path / "cannot"
    write_folder(cannot_folder, cannot_files)
    _, cannot_rows, _ = run_check(cannot_folder)
    assert cannot_rows["D16"]["status"] == "CANNOT-TELL", cannot_rows["D16"]["raw"]


def test_real_folder_prints_exactly_21_rows_and_open_matches_exit_code():
    proc, rows, open_count = run_check(ROOT)

    assert len(rows) == 21, f"expected exactly 21 rows, got {len(rows)}"
    assert list(rows) == ALL_ROWS
    for row_id, row in rows.items():
        assert row["reason"].strip(), f"{row_id} has no reason"
    fixed_count = sum(1 for r in rows.values() if r["status"] == "FIXED")
    assert open_count == fixed_count
    clean = all(r["status"] in ("READS_DATA", "GONE") for r in rows.values())
    assert proc.returncode == (0 if clean else 1), proc.stdout + proc.stderr
