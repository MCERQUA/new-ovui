"""Day-reflection reads event timestamps even when the server files a turn elsewhere."""
import json
import os
import time

import pytest

from plugins.jamflow.reflection_transcripts import read_transcripts


def _file(root, folder, name, text):
    path = root / "transcripts" / folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _turn(root, folder, name, stamp, text):
    return _file(root, folder, name + ".json",
                 json.dumps({"timestamp": stamp, "time": "12:00:00", "user": text}))


@pytest.mark.parametrize("day,zone,start,last,end", [
    ("2026-03-29", "Europe/Amsterdam", "2026-03-28T23:00:00Z",
     "2026-03-29T21:59:59.999Z", "2026-03-29T22:00:00Z"),
    ("2026-10-25", "Europe/Amsterdam", "2026-10-24T22:00:00Z",
     "2026-10-25T22:59:59.999Z", "2026-10-25T23:00:00Z"),
    ("2026-12-31", "America/Toronto", "2026-12-31T05:00:00Z",
     "2027-01-01T04:59:59.999Z", "2027-01-01T05:00:00Z"),
])
def test_utc_instants_between_local_midnights(tmp_path, day, zone, start, last, end):
    _turn(tmp_path, start[:10], "start", start, "first turn")
    _turn(tmp_path, last[:10], "last", last, "last turn")
    _turn(tmp_path, day, "end", end, "next day")
    files, omitted, error = read_transcripts(tmp_path, day, zone)
    assert not omitted and not error
    assert len(files) == 2
    assert "first turn" in files[0][1] and "last turn" in files[1][1]
    assert files[0][0] == start[:10] + "/start.json"


def test_mixed_file_fall_back_and_adjacent_day_do_not_repeat(tmp_path):
    _file(tmp_path, "2026-10-25", "turns.json", json.dumps([
        {"timestamp": "2026-10-25T02:30:00+02:00", "user": "early"},
        {"timestamp": "2026-10-25T02:30:00+01:00", "user": "late"},
        {"timestamp": "2026-10-25T23:00:00Z", "user": "tomorrow"},
    ]))
    for day, expected in [("25", ["early", "late"]), ("26", ["tomorrow"])]:
        files, _, err = read_transcripts(tmp_path, "2026-10-" + day, "Europe/Amsterdam")
        assert not err
        text = "\n".join(t for _, t in files)
        assert [s for s in ("early", "late", "tomorrow") if s in text] == expected


def test_text_transcripts_use_server_clock_for_legacy_date(tmp_path, monkeypatch):
    _file(tmp_path, "2026-03-29", "22-20-00_notes.txt",
          "Title: sample\nDate:  2026-03-29 22:20:00\nWords: 1\n\n---\n\nlate")
    try:
        with monkeypatch.context() as mp:
            mp.setenv("TZ", "UTC")
            time.tzset()
            files, _, err = read_transcripts(tmp_path, "2026-03-30", "Europe/Amsterdam")
            assert not err and len(files) == 1 and "late" in files[0][1]
            assert read_transcripts(tmp_path, "2026-03-29", "Europe/Amsterdam")[0] == []
    finally:
        time.tzset()


def test_listing_failure_retries_even_if_a_second_folder_had_entries(tmp_path, monkeypatch):
    _turn(tmp_path, "2026-03-28", "earlier", "2026-03-28T23:01:00Z", "yesterday")
    _turn(tmp_path, "2026-03-29", "later", "2026-03-29T06:00:00Z", "today")
    real = os.listdir
    def denied(path):
        if "later.json" in real(path):
            raise PermissionError("busy")
        return real(path)
    monkeypatch.setattr(os, "listdir", denied)
    files, _, error = read_transcripts(tmp_path, "2026-03-29", "Europe/Amsterdam")
    assert error and not files


def test_link_in_neighbouring_folder_refused(tmp_path):
    d = tmp_path / "transcripts"
    d.mkdir()
    (d / "2026-03-28").symlink_to(tmp_path, target_is_directory=True)
    assert read_transcripts(tmp_path, "2026-03-29", "Europe/Amsterdam")[2]


def test_malformed_turn_does_not_turn_a_failed_read_into_an_empty_day(tmp_path):
    _file(tmp_path, "2026-03-29", "12-00-00_turn.json", '{"timestamp":')
    files, _, error = read_transcripts(tmp_path, "2026-03-29", "UTC")
    assert not files and "12-00-00_turn.json" in error


def test_day_can_span_server_folders_two_dates_apart(tmp_path):
    # A server in UTC-11 stores this UTC+14 midnight under the previous year's penultimate date.
    _turn(tmp_path, "2026-12-30", "early", "2026-12-31T10:00:00Z", "early")
    _turn(tmp_path, "2026-12-31", "last", "2027-01-01T09:59:59Z", "last")
    files, _, error = read_transcripts(tmp_path, "2027-01-01", "Pacific/Kiritimati")
    assert not error
    assert [name for name, _ in files] == ["2026-12-30/early.json", "2026-12-31/last.json"]


def test_a_file_that_stays_damaged_is_named_and_does_not_hold_up_the_day(tmp_path):
    _file(tmp_path, "2026-03-29", "12-00-00_turn.json", '{"timestamp":')
    _turn(tmp_path, "2026-03-29", "good", "2026-03-29T13:00:00Z", "hello")
    old = time.time() - 90_000
    os.utime(tmp_path / "transcripts/2026-03-29/12-00-00_turn.json", (old, old))
    files, omitted, error = read_transcripts(tmp_path, "2026-03-29", "UTC")
    assert not error
    assert [name for name, _ in files] == ["2026-03-29/good.json"]
    assert omitted == [("2026-03-29/12-00-00_turn.json", "damaged")]
