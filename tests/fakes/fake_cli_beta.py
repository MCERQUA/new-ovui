#!/usr/bin/env python3
"""Second fake CLI (beta) with a different prompt ('beta$ ') and busy indicator ('[BETA-BUSY]')."""
import hashlib, os, re, subprocess, sys, time
from pathlib import Path

SAY = os.environ["AGENT_SAY_BIN"]
TRACE = os.environ.get("FAKE_CLI_TRACE_FILE", "")
LINE_RE = re.compile(r"TURN\s+(t-[0-9a-f]{12})\s+FILE\s+(\S+)")

def _trace(msg):
    if TRACE:
        with open(TRACE, "a", encoding="utf-8") as fh:
            fh.write(msg + "\n")

def _say(*args):
    subprocess.run([sys.executable, SAY, *args], check=False)

print("beta$ ", end="", flush=True)
for raw in sys.stdin:
    m = LINE_RE.search(raw)
    if not m:
        print("beta$ ", end="", flush=True)
        continue
    tid, fpath = m.group(1), m.group(2)
    print("[BETA-BUSY]", flush=True)
    _trace(f"start:{tid}")
    body = Path(fpath).read_text(encoding="utf-8")
    if body.startswith("SLEEP:"):
        _, secs, rest = body.split(":", 2)
        time.sleep(float(secs))
        body = rest
    if body.startswith("EXACT_LEN:"):
        h = hashlib.sha256(body.encode("utf-8")).hexdigest()[:16]
        _say(tid, f"LEN={len(body)} SHA={h}")
    else:
        _say(tid, f"beta:{body.strip()}")
    _trace(f"end:{tid}")
    _say(tid, "--done")
    print("beta$ ", end="", flush=True)
