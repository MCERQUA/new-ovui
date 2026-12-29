#!/usr/bin/env python3
"""Minimal fake CLI (alpha) for real-tmux bridge tests — prompt 'alpha> ', busy 'WORKING...'."""
import hashlib, os, re, signal, subprocess, sys, threading, time
from pathlib import Path

SAY = os.environ["AGENT_SAY_BIN"]
TRACE = os.environ.get("FAKE_CLI_TRACE_FILE", "")
LINE_RE = re.compile(r"TURN\s+(t-[0-9a-f]{12})\s+FILE\s+(\S+)")
REMIND_RE = re.compile(r"TURN\s+(t-[0-9a-f]{12})\s+NOT SPOKEN:")
_ABORT = threading.Event()


def _trace(msg):
    if TRACE:
        with open(TRACE, "a", encoding="utf-8") as fh:
            fh.write(msg + "\n")


def _say(*args):
    subprocess.run([sys.executable, SAY, *args], check=False)


def _on_sigint(_sig, _frame):
    _trace("sigint")
    _ABORT.set()


def _record_usage(fixture_path, tid):
    """Append a recorded sample session file to the fake CLI's session folder.

    The sample files hold only made-up text. Each written line gets the current
    UTC time when the fixture gives none, as a real CLI session record does.
    """
    import json
    from datetime import datetime, timezone

    home = os.environ.get("FAKE_CLAUDE_HOME", "")
    if not home:
        _trace(f"no-usage-home:{tid}")
        return
    dest = Path(home) / "projects" / "demo" / "session-demo.jsonl"
    dest.parent.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    out = []
    for raw in Path(fixture_path).read_text(encoding="utf-8").splitlines():
        if not raw.strip():
            continue
        try:
            obj = json.loads(raw)
        except ValueError:
            out.append(raw)
            continue
        if isinstance(obj, dict) and not obj.get("timestamp"):
            obj["timestamp"] = stamp
        out.append(json.dumps(obj))
    with open(dest, "a", encoding="utf-8") as fh:
        fh.write("\n".join(out) + "\n")
    _trace(f"recorded:{tid}")


signal.signal(signal.SIGINT, _on_sigint)

if os.environ.get("FAKE_CLI_NEEDS_LOGIN") == "1":
    print("Please run /login to authenticate.", flush=True)
    time.sleep(60)
    raise SystemExit(0)

if os.environ.get("FAKE_CLI_WAIT_PERSON") == "1":
    print("Do you trust this folder? (y/n)", flush=True)
    time.sleep(60)
    raise SystemExit(0)

print("alpha> ", end="", flush=True)
while True:
    try:
        raw = sys.stdin.readline()
    except KeyboardInterrupt:
        _trace("sigint")
        continue
    if not raw:
        break
    m = LINE_RE.search(raw)
    again = REMIND_RE.search(raw)
    if again:
        _trace(f"reminded:{again.group(1)}")
        if os.environ.get("FAKE_CLI_IGNORES_REMINDER") != "1":
            _say(again.group(1), "--done", "alpha:said after the reminder")
    if not m:
        print("alpha> ", end="", flush=True)
        continue
    tid, fpath = m.group(1), m.group(2)
    _ABORT.clear()
    print("WORKING...", flush=True)
    _trace(f"start:{tid}")
    body = Path(fpath).read_text(encoding="utf-8")
    if body.startswith("RECORD:"):
        _, fixture, rest = body.split(":", 2)
        _record_usage(fixture, tid)
        body = rest
    if body.startswith("WRITES_IT_DOWN:"):
        print(f'say {tid} --done "{body[len("WRITES_IT_DOWN:"):].strip()}"', flush=True)
        print("alpha> ", end="", flush=True)
        continue
    no_done = False
    if body.startswith("NO_DONE:"):
        no_done = True
        body = body[len("NO_DONE:"):]
    if body.startswith("PRINT_LOGIN:"):
        print("Example output: Please run /login when needed.", flush=True)
        body = body[len("PRINT_LOGIN:"):]
    if body.startswith("SLEEP:"):
        _, secs, rest = body.split(":", 2)
        deadline = time.monotonic() + float(secs)
        while time.monotonic() < deadline and not _ABORT.is_set():
            try:
                time.sleep(min(0.05, max(0.0, deadline - time.monotonic())))
            except KeyboardInterrupt:
                _trace("sigint")
                _ABORT.set()
        body = rest
    if not _ABORT.is_set():
        if body.startswith("EXACT_LEN:"):
            h = hashlib.sha256(body.encode("utf-8")).hexdigest()[:16]
            _say(tid, f"LEN={len(body)} SHA={h}")
        else:
            _say(tid, f"alpha:{body.strip()}")
    _trace(f"end:{tid}")
    if _ABORT.is_set():
        print("\nalpha> ", end="", flush=True)
    else:
        if not no_done:
            _say(tid, "--done")
        print("alpha> ", end="", flush=True)
