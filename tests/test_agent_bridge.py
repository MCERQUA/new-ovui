"""Real-tmux integration tests for agent/ (bridge.py, say, clis/*.json).

Runs against a real tmux server (isolated via -L socket per test) with two distinct
fake CLIs (fake_cli_alpha.py and fake_cli_beta.py), zero network calls, and zero keys.
"""
from __future__ import annotations

import hashlib
import http.client
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
BRIDGE_PY = REPO / 'agent' / 'bridge.py'
SAY_BIN = REPO / 'agent' / 'say'
CLAUDE_JSON = REPO / 'agent' / 'clis' / 'claude.json'
AGENT_MD = REPO / 'agent' / 'AGENT.md'
ENTRYPOINT = REPO / 'agent' / 'entrypoint.sh'
DOCKERFILE = REPO / 'agent' / 'Dockerfile'
FAKES_DIR = REPO / "tests" / "fakes"

pytestmark = pytest.mark.skipif(shutil.which("tmux") is None, reason="tmux required")

CLI_PARAMS = [
    pytest.param(("alpha", FAKES_DIR / "fake_cli_alpha.py", FAKES_DIR / "cli_alpha.json"), id="fake-alpha"),
    pytest.param(("beta", FAKES_DIR / "fake_cli_beta.py", FAKES_DIR / "cli_beta.json"), id="fake-beta"),
]


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _http_json(port: int, method: str, path: str, token: str | None, body: dict | None = None, timeout: float = 10.0):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    headers = {}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    raw = None
    if body is not None:
        raw = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    try:
        conn.request(method, path, body=raw, headers=headers)
        resp = conn.getresponse()
        data = resp.read().decode("utf-8", errors="replace")
        parsed = json.loads(data) if data.strip() else {}
        return resp.status, parsed
    finally:
        conn.close()


def _stream_sse(port: int, token: str, body: dict, on_event=None, timeout: float = 15.0) -> list[tuple[str, dict]]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    raw = json.dumps(body).encode("utf-8")
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }
    events: list[tuple[str, dict]] = []
    try:
        conn.request("POST", "/turn", body=raw, headers=headers)
        resp = conn.getresponse()
        assert resp.status == 200, f"expected 200 SSE, got {resp.status}"
        ev_name = None
        while True:
            line = resp.fp.readline()
            if not line:
                break
            s = line.decode("utf-8", errors="replace").rstrip("\r\n")
            if s.startswith("event:"):
                ev_name = s[len("event:"):].strip()
            elif s.startswith("data:") and ev_name:
                payload = json.loads(s[len("data:"):].strip())
                events.append((ev_name, payload))
                if on_event is not None:
                    on_event(ev_name, payload)
                ev_name = None
    finally:
        conn.close()
    return events


class BridgeHarness:
    def __init__(self, tmp_path: Path, cli_name: str, cli_script: Path, cli_cfg: Path, extra_env: dict | None = None):
        self.tmp_path = tmp_path
        self.cli_name = cli_name
        self.cli_script = cli_script
        self.cli_cfg = cli_cfg
        self.socket_name = f"ovui-test-{secrets.token_hex(4)}"
        self.session = f"agent-{cli_name}"
        self.port = _free_port()
        self.token_file = tmp_path / "token"
        self.state_dir = tmp_path / "state"
        self.trace_file = tmp_path / "trace.log"
        self.extra_env = dict(extra_env or {})
        self.proc: subprocess.Popen | None = None
        self.token = ""

    def start_tmux(self) -> None:
        env = os.environ.copy()
        env.pop("TMUX", None)
        env["AGENT_BRIDGE_URL"] = f"http://127.0.0.1:{self.port}"
        env["AGENT_TOKEN_FILE"] = str(self.token_file)
        env["AGENT_SAY_BIN"] = str(SAY_BIN)
        env["FAKE_CLI_TRACE_FILE"] = str(self.trace_file)
        env.update(self.extra_env)
        subprocess.run(
            [
                "tmux", "-L", self.socket_name,
                "new-session", "-d", "-s", self.session, "-c", str(self.tmp_path),
                sys.executable, "-u", str(self.cli_script),
            ],
            env=env,
            check=True,
        )

    def start_bridge(
        self,
        push_reclaim_s: float = 0.6,
        idle_close_s: float = 3.0,
        ready_timeout_s: float = 60.0,
        startup_grace_s: float = 10.0,
    ) -> None:
        cmd = [
            sys.executable, "-u", str(BRIDGE_PY),
            "--host", "127.0.0.1",
            "--port", str(self.port),
            "--session", self.session,
            "--tmux-socket", self.socket_name,
            "--cli", self.cli_name,
            "--cli-config", str(self.cli_cfg),
            "--token-file", str(self.token_file),
            "--state-dir", str(self.state_dir),
            "--push-reclaim-s", str(push_reclaim_s),
            "--submit-check-delay", "0.15",
            "--idle-close-s", str(idle_close_s),
            "--ready-timeout-s", str(ready_timeout_s),
            "--startup-grace-s", str(startup_grace_s),
        ]
        self.proc = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            env={**os.environ, **self.extra_env},
        )
        deadline = time.monotonic() + 8.0
        while time.monotonic() < deadline:
            if self.token_file.is_file():
                tok = self.token_file.read_text(encoding="utf-8").strip()
                if tok:
                    self.token = tok
                    try:
                        code, _ = _http_json(self.port, "GET", "/health", self.token, timeout=1.0)
                        if code == 200:
                            return
                    except OSError:
                        pass
            time.sleep(0.05)
        raise RuntimeError("bridge failed to start in time")

    def wait_ready(self, expected: str = "ready", timeout: float = 6.0) -> dict:
        deadline = time.monotonic() + timeout
        last = {}
        while time.monotonic() < deadline:
            code, last = _http_json(self.port, "GET", "/health", self.token)
            if code == 200 and last.get("state") == expected:
                return last
            time.sleep(0.05)
        raise AssertionError(f"expected health state={expected!r}, got {last!r}")

    def stop_bridge(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=4.0)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=2.0)
        self.proc = None

    def kill_cli(self) -> None:
        subprocess.run(["tmux", "-L", self.socket_name, "kill-session", "-t", f"={self.session}"], check=False)

    def cleanup(self) -> None:
        self.stop_bridge()
        subprocess.run(["tmux", "-L", self.socket_name, "kill-server"], capture_output=True, check=False)


@pytest.fixture
def harness(tmp_path: Path, request):
    cli_name, cli_script, cli_cfg = request.param
    h = BridgeHarness(tmp_path, cli_name, cli_script, cli_cfg)
    h.start_tmux()
    h.start_bridge()
    h.wait_ready("ready")
    try:
        yield h
    finally:
        h.cleanup()


def test_part1_files_and_constraints():
    for p in (BRIDGE_PY, SAY_BIN, CLAUDE_JSON, AGENT_MD, ENTRYPOINT, DOCKERFILE):
        assert p.is_file(), f"missing {p}"
    bridge_lines = BRIDGE_PY.read_text(encoding="utf-8").splitlines()
    assert len(bridge_lines) < 700, f"bridge.py must be under 700 lines, got {len(bridge_lines)}"
    cfg = json.loads(CLAUDE_JSON.read_text(encoding="utf-8"))
    for key in ("install", "launch", "ready", "busy", "submit", "env"):
        assert key in cfg, f"claude.json missing {key}"
    # No secrets or JamBot-specific references in deploy/agent/
    for p in (BRIDGE_PY, SAY_BIN, CLAUDE_JSON, AGENT_MD, ENTRYPOINT, DOCKERFILE):
        txt = p.read_text(encoding="utf-8").lower()
        assert "jambot" not in txt and "/mnt/" + "system" not in txt and "/mnt/" + "clients" not in txt


@pytest.mark.parametrize("harness", CLI_PARAMS, indirect=True)
def test_normal_turn(harness: BridgeHarness):
    events = _stream_sse(harness.port, harness.token, {"text": "hello world", "speaker": "mike", "session": "s1"})
    names = [e[0] for e in events]
    assert names == ["accepted", "say", "done"]
    assert events[0][1]["turn"].startswith("t-")
    assert events[1][1]["text"] == f"{harness.cli_name}:hello world"


@pytest.mark.parametrize("harness", CLI_PARAMS, indirect=True)
def test_two_turns_at_once_serialized(harness: BridgeHarness):
    results: dict[str, list] = {}

    def run_turn(key: str, text: str):
        results[key] = _stream_sse(harness.port, harness.token, {"text": text})

    t1 = threading.Thread(target=run_turn, args=("t1", "SLEEP:0.4:first"))
    t2 = threading.Thread(target=run_turn, args=("t2", "second"))
    t1.start()
    time.sleep(0.1)
    t2.start()
    t1.join(timeout=12.0)
    t2.join(timeout=12.0)

    assert [e[0] for e in results["t1"]] == ["accepted", "say", "done"]
    assert [e[0] for e in results["t2"]] == ["accepted", "say", "done"]
    assert results["t1"][1][1]["text"] == f"{harness.cli_name}:first"
    assert results["t2"][1][1]["text"] == f"{harness.cli_name}:second"

    trace = harness.trace_file.read_text(encoding="utf-8").splitlines()
    assert len(trace) == 4
    assert trace[0].startswith("start:") and trace[1].startswith("end:")
    assert trace[2].startswith("start:") and trace[3].startswith("end:")
    assert trace[0].split(":")[1] == trace[1].split(":")[1]
    assert trace[2].split(":")[1] == trace[3].split(":")[1]


@pytest.mark.parametrize("harness", CLI_PARAMS, indirect=True)
def test_interrupt_drops_late_words(harness: BridgeHarness):
    seen_turn: list[str] = []

    def on_ev(name: str, payload: dict):
        if name == "accepted":
            seen_turn.append(payload["turn"])
            code, res = _http_json(harness.port, "POST", "/interrupt", harness.token, {"turn": payload["turn"]})
            assert code == 200 and res.get("ok") is True

    events = _stream_sse(harness.port, harness.token, {"text": "SLEEP:0.5:never speak this"}, on_event=on_ev)
    assert len(seen_turn) == 1
    assert all(e[0] != "say" for e in events), f"late words leaked to SSE: {events}"

    # Wait past CLI's sleep so its late `say` call actually hits the bridge, then verify push queue stays empty.
    time.sleep(0.8)
    code, push_res = _http_json(harness.port, "GET", "/push?wait=0.2", harness.token)
    assert code == 200 and push_res["item"] is None


@pytest.mark.parametrize("harness", CLI_PARAMS, indirect=True)
def test_detach_then_push_and_reoffer_unacked(harness: BridgeHarness):
    detached_turn: list[str] = []

    def on_ev(name: str, payload: dict):
        if name == "accepted":
            detached_turn.append(payload["turn"])
            code, res = _http_json(harness.port, "POST", "/detach", harness.token, {"turn": payload["turn"]})
            assert code == 200 and res.get("ok") is True

    events = _stream_sse(harness.port, harness.token, {"text": "SLEEP:0.5:push answer"}, on_event=on_ev)
    assert [e[0] for e in events] == ["accepted", "detached"]

    code, res1 = _http_json(harness.port, "GET", "/push?wait=5", harness.token)
    assert code == 200 and res1["item"] is not None
    item = res1["item"]
    assert item["turn"] == detached_turn[0]
    assert item["text"] == f"{harness.cli_name}:push answer"

    # Not acknowledged (delivered=false) -> offered again immediately.
    code, ack_false = _http_json(
        harness.port, "POST", "/push-ack", harness.token, {"id": item["id"], "delivered": False}
    )
    assert code == 200 and ack_false["state"] == "requeued"

    code, res2 = _http_json(harness.port, "GET", "/push?wait=2", harness.token)
    assert code == 200 and res2["item"]["id"] == item["id"]

    # Leave unacked past push_reclaim_s (0.6s) -> offered again automatically!
    time.sleep(0.75)
    code, res3 = _http_json(harness.port, "GET", "/push?wait=2", harness.token)
    assert code == 200 and res3["item"]["id"] == item["id"]

    # Now ack delivered=true -> cleared!
    code, ack_true = _http_json(
        harness.port, "POST", "/push-ack", harness.token, {"id": item["id"], "delivered": True}
    )
    assert code == 200 and ack_true["state"] == "delivered"
    code, res4 = _http_json(harness.port, "GET", "/push?wait=0.2", harness.token)
    assert code == 200 and res4["item"] is None


@pytest.mark.parametrize("harness", CLI_PARAMS, indirect=True)
def test_bridge_restarted_with_waiting_turn(harness: BridgeHarness):
    t1_accepted = threading.Event()
    t2_accepted = threading.Event()
    t2_id: list[str] = []

    def run_t1():
        try:
            _stream_sse(
                harness.port,
                harness.token,
                {"text": "SLEEP:1.0:holder"},
                on_event=lambda n, _p: t1_accepted.set() if n == "accepted" else None,
            )
        except OSError:
            pass

    def run_t2():
        try:
            _stream_sse(
                harness.port,
                harness.token,
                {"text": "survived restart"},
                on_event=lambda n, p: (t2_id.append(p["turn"]), t2_accepted.set()) if n == "accepted" else None,
            )
        except OSError:
            pass

    th1 = threading.Thread(target=run_t1, daemon=True)
    th2 = threading.Thread(target=run_t2, daemon=True)
    th1.start()
    assert t1_accepted.wait(timeout=4.0)
    time.sleep(0.15)
    th2.start()
    assert t2_accepted.wait(timeout=4.0)

    # Kill bridge while t1 is running in tmux and t2 is waiting on disk.
    harness.stop_bridge()
    harness.start_bridge()

    # Collect pushes until t2's answer arrives (t1 may also finish and push first).
    got_t2 = None
    deadline = time.monotonic() + 10.0
    while time.monotonic() < deadline:
        code, res = _http_json(harness.port, "GET", "/push?wait=2", harness.token)
        assert code == 200
        item = res["item"]
        if item is None:
            continue
        _http_json(harness.port, "POST", "/push-ack", harness.token, {"id": item["id"], "delivered": True})
        if item["turn"] == t2_id[0]:
            got_t2 = item
            break
    assert got_t2 is not None, "waiting turn was lost across bridge restart"
    assert got_t2["text"] == f"{harness.cli_name}:survived restart"


@pytest.mark.parametrize("harness", CLI_PARAMS, indirect=True)
def test_cli_killed_mid_turn_reports_down_and_speaks_nothing(harness: BridgeHarness):
    def on_ev(name: str, _payload: dict):
        if name == "accepted":
            threading.Timer(0.25, harness.kill_cli).start()

    events = _stream_sse(harness.port, harness.token, {"text": "SLEEP:5.0:never finishes"}, on_event=on_ev)
    names = [e[0] for e in events]
    assert "say" not in names, f"nothing should be spoken when CLI dies: {events}"
    assert "error" in names
    err_ev = next(p for n, p in events if n == "error")
    assert err_ev["why"] == "agent_down"

    code, health = _http_json(harness.port, "GET", "/health", harness.token)
    assert code == 200 and health["state"] == "down"


@pytest.mark.parametrize("harness", CLI_PARAMS, indirect=True)
def test_wrong_and_missing_token_rejected_401(harness: BridgeHarness):
    for bad_tok in (None, "", "wrong-token", harness.token[:-1] + ("0" if harness.token[-1] != "0" else "1")):
        code, _ = _http_json(harness.port, "GET", "/health", bad_tok)
        assert code == 401
        code, _ = _http_json(harness.port, "POST", "/turn", bad_tok, {"text": "hi"})
        assert code == 401
        code, _ = _http_json(harness.port, "GET", "/push?wait=0", bad_tok)
        assert code == 401
        code, _ = _http_json(harness.port, "POST", "/say", bad_tok, {"push": True, "text": "hi"})
        assert code == 401


@pytest.mark.parametrize("harness", CLI_PARAMS, indirect=True)
def test_hostile_text_and_200k_chars_unchanged_and_runs_nothing(harness: BridgeHarness, tmp_path: Path):
    pwned1 = tmp_path / "pwned1"
    pwned2 = tmp_path / "pwned2"
    payload = (
        f"EXACT_LEN:quotes '\"' and 'single'\n"
        f"subshell $(touch {pwned1}) and backticks `touch {pwned2}`\n"
        f"escapes \x1b[31mRED\x1b[0m\x07\x00 end\n"
        + ("A" * 200_000)
    )
    expected_clean = (
        f"EXACT_LEN:quotes '\"' and 'single'\n"
        f"subshell $(touch {pwned1}) and backticks `touch {pwned2}`\n"
        f"escapes [31mRED[0m end\n"
        + ("A" * 200_000)
    )
    expected_sha = hashlib.sha256(expected_clean.encode("utf-8")).hexdigest()[:16]

    events = _stream_sse(harness.port, harness.token, {"text": payload}, timeout=20.0)
    assert [e[0] for e in events] == ["accepted", "say", "done"]
    assert events[1][1]["text"] == f"LEN={len(expected_clean)} SHA={expected_sha}"
    assert not pwned1.exists(), "command substitution executed!"
    assert not pwned2.exists(), "backtick command executed!"

    tid = events[0][1]["turn"]
    saved = (harness.state_dir / "turns" / f"{tid}.txt").read_text(encoding="utf-8")
    assert saved == expected_clean


def test_needs_login_state_reported_live(tmp_path: Path):
    h = BridgeHarness(
        tmp_path,
        "alpha",
        FAKES_DIR / "fake_cli_alpha.py",
        FAKES_DIR / "cli_alpha.json",
        extra_env={"FAKE_CLI_NEEDS_LOGIN": "1"},
    )
    h.start_tmux()
    h.start_bridge()
    try:
        health = h.wait_ready("needs_login", timeout=5.0)
        assert health["state"] == "needs_login"
        assert "screen_tail" not in health
    finally:
        h.cleanup()


def test_stuck_input_retries_3_times_then_errors_without_speaking(tmp_path: Path):
    """A stuck CLI that leaves the typed line in the input box triggers submit retries then error."""
    stuck_cli = tmp_path / "stuck_cli.py"
    stuck_cli.write_text(
        "import sys, termios, time, tty\n"
        "print('stuck> ', end='', flush=True)\n"
        "# Echo characters into the pane without executing Enter so the line stays in the box.\n"
        "fd = sys.stdin.fileno()\n"
        "old = termios.tcgetattr(fd)\n"
        "try:\n"
        "    tty.setraw(fd)\n"
        "    while True:\n"
        "        ch = sys.stdin.read(1)\n"
        "        if not ch:\n"
        "            break\n"
        "        if ch not in ('\\r', '\\n', '\\x15'):\n"
        "            sys.stdout.write(ch)\n"
        "            sys.stdout.flush()\n"
        "finally:\n"
        "    termios.tcsetattr(fd, termios.TCSADRAIN, old)\n",
        encoding="utf-8",
    )
    stuck_cfg = tmp_path / "stuck.json"
    stuck_cfg.write_text(
        json.dumps({
            "name": "stuck",
            "ready": [r"(?m)^stuck>\s*$"],
            "busy": [r"NEVER_MATCHES_BUSY"],
            "needs_login": [r"NEVER_MATCHES_LOGIN"],
            "submit": "Enter",
        }),
        encoding="utf-8",
    )
    h = BridgeHarness(tmp_path, "stuck", stuck_cli, stuck_cfg)
    h.start_tmux()
    h.start_bridge()
    try:
        h.wait_ready("ready", timeout=5.0)
        events = _stream_sse(h.port, h.token, {"text": "will not submit"}, timeout=10.0)
        names = [e[0] for e in events]
        assert "say" not in names
        assert "error" in names
        err = next(p for n, p in events if n == "error")
        assert err["why"] == "submit_not_accepted"
    finally:
        h.cleanup()


def test_forgotten_say_done_closes_idle_and_second_turn_answers(tmp_path: Path):
    """Review #1: a CLI that forgets `say --done` auto-closes as closed='idle', unblocking turn 2."""
    h = BridgeHarness(tmp_path, "alpha", FAKES_DIR / "fake_cli_alpha.py", FAKES_DIR / "cli_alpha.json")
    h.start_tmux()
    h.start_bridge(idle_close_s=0.45)
    try:
        h.wait_ready("ready", timeout=5.0)
        ev1 = _stream_sse(h.port, h.token, {"text": "NO_DONE:first reply"}, timeout=10.0)
        assert [e[0] for e in ev1] == ["accepted", "say", "done"]
        assert ev1[1][1]["text"] == "alpha:first reply"
        assert ev1[2][1].get("closed") == "idle"

        ev2 = _stream_sse(h.port, h.token, {"text": "second reply"}, timeout=10.0)
        assert [e[0] for e in ev2] == ["accepted", "say", "done"]
        assert ev2[1][1]["text"] == "alpha:second reply"
        assert "closed" not in ev2[2][1]
    finally:
        h.cleanup()


def _alpha(tmp_path: Path, **env) -> BridgeHarness:
    h = BridgeHarness(tmp_path, "alpha", FAKES_DIR / "fake_cli_alpha.py", FAKES_DIR / "cli_alpha.json", extra_env=env)
    h.start_tmux()
    h.start_bridge(idle_close_s=0.45)
    h.wait_ready("ready", timeout=5.0)
    return h


def _reminders(h: BridgeHarness) -> int:
    return h.trace_file.read_text(encoding="utf-8").count("reminded:")


def test_an_answer_only_written_on_the_screen_is_asked_for_once_and_spoken(tmp_path: Path):
    """A model that writes the say command down without running it used to end the turn without a word."""
    h = _alpha(tmp_path)
    try:
        ev = _stream_sse(h.port, h.token, {"text": "WRITES_IT_DOWN:forty-two"}, timeout=10.0)
        assert [e[0] for e in ev] == ["accepted", "say", "done"]
        assert ev[1][1]["text"] == "alpha:said after the reminder"
        assert _reminders(h) == 1
        ev2 = _stream_sse(h.port, h.token, {"text": "next"}, timeout=10.0)
        assert ev2[1][1]["text"] == "alpha:next"
        assert _reminders(h) == 1
    finally:
        h.cleanup()


def test_a_second_silence_closes_the_turn_and_a_spoken_turn_is_never_reminded(tmp_path: Path):
    h = _alpha(tmp_path, FAKE_CLI_IGNORES_REMINDER="1")
    try:
        ev = _stream_sse(h.port, h.token, {"text": "WRITES_IT_DOWN:forty-two"}, timeout=10.0)
        assert [e[0] for e in ev] == ["accepted", "done"]
        assert ev[1][1].get("closed") == "idle"
        assert _reminders(h) == 1
        ev2 = _stream_sse(h.port, h.token, {"text": "NO_DONE:spoken, not closed"}, timeout=10.0)
        assert [e[0] for e in ev2] == ["accepted", "say", "done"]
        assert _reminders(h) == 1
    finally:
        h.cleanup()


def test_waiting_for_person_private_screen_and_ready_timeout(tmp_path: Path):
    """Review #2: stuck on an interactive prompt -> health='waiting_for_person' without terminal text, turn -> not_ready."""
    h = BridgeHarness(
        tmp_path,
        "alpha",
        FAKES_DIR / "fake_cli_alpha.py",
        FAKES_DIR / "cli_alpha.json",
        extra_env={"FAKE_CLI_WAIT_PERSON": "1"},
    )
    h.start_tmux()
    h.start_bridge(ready_timeout_s=0.6, startup_grace_s=0.15)
    try:
        health = h.wait_ready("waiting_for_person", timeout=5.0)
        assert health["state"] == "waiting_for_person"
        assert "screen_tail" not in health
        assert "Do you trust this folder?" not in json.dumps(health)

        events = _stream_sse(h.port, h.token, {"text": "hello"}, timeout=10.0)
        names = [e[0] for e in events]
        assert "say" not in names
        assert "error" in names
        err = next(p for n, p in events if n == "error")
        assert err["why"] == "not_ready"
    finally:
        h.cleanup()


def test_model_env_names_claude_json_and_pinned_dockerfile():
    """Reviews #2, #3, #4, #9: AGENT_MODEL_* naming, ANTHROPIC_AUTH_TOKEN, grey placeholder regex, pinned version."""
    import re as _re

    ep = ENTRYPOINT.read_text(encoding="utf-8")
    assert "AGENT_API_KEY" not in ep
    assert "AGENT_BASE_URL" not in ep
    for var in ("AGENT_MODEL_URL", "AGENT_MODEL_KEY", "AGENT_MODEL"):
        assert var in ep

    cfg = json.loads(CLAUDE_JSON.read_text(encoding="utf-8"))
    assert cfg["env"]["model_key_with_url"] == "ANTHROPIC_AUTH_TOKEN"
    assert "ANTHROPIC_API_KEY" in cfg.get("unset_with_model_url", [])
    assert cfg.get("interrupt") == "Escape"
    ready_patterns = [_re.compile(p) for p in cfg["ready"]]
    # Must match both an empty prompt and grey placeholder example text
    assert any(rx.search("❯") for rx in ready_patterns)
    assert any(rx.search('❯ Try "how does auth work?"') for rx in ready_patterns)

    df = DOCKERFILE.read_text(encoding="utf-8")
    assert _re.search(r"ARG\s+CLAUDE_CODE_VERSION=\d+\.\d+\.\d+", df), "Dockerfile must pin CLAUDE_CODE_VERSION"
    assert "@anthropic-ai/claude-code@${CLAUDE_CODE_VERSION}" in df


def test_needs_login_phrase_in_model_reply_does_not_poison_health(tmp_path: Path):
    """Review #5: 'Please run /login' inside model output while ready must NOT report needs_login."""
    h = BridgeHarness(tmp_path, "alpha", FAKES_DIR / "fake_cli_alpha.py", FAKES_DIR / "cli_alpha.json")
    h.start_tmux()
    h.start_bridge()
    try:
        h.wait_ready("ready", timeout=5.0)
        ev1 = _stream_sse(h.port, h.token, {"text": "PRINT_LOGIN:explain login"}, timeout=10.0)
        assert [e[0] for e in ev1] == ["accepted", "say", "done"]
        health = h.wait_ready("ready", timeout=3.0)
        assert health["state"] == "ready", f"false needs_login: {health}"

        ev2 = _stream_sse(h.port, h.token, {"text": "still works"}, timeout=10.0)
        assert [e[0] for e in ev2] == ["accepted", "say", "done"]
        assert ev2[1][1]["text"] == "alpha:still works"
    finally:
        h.cleanup()


def test_bridge_restart_does_not_retype_already_typed_active_turn(tmp_path: Path):
    """Review #6: active turn already typed into tmux is waited on after restart, never typed twice."""
    h = BridgeHarness(tmp_path, "alpha", FAKES_DIR / "fake_cli_alpha.py", FAKES_DIR / "cli_alpha.json")
    h.start_tmux()
    h.start_bridge()
    try:
        h.wait_ready("ready", timeout=5.0)
        t1_id: list[str] = []
        accepted = threading.Event()

        def run_t1():
            try:
                _stream_sse(
                    h.port,
                    h.token,
                    {"text": "SLEEP:2.0:typed once"},
                    on_event=lambda n, p: (t1_id.append(p["turn"]), accepted.set()) if n == "accepted" else None,
                )
            except OSError:
                pass

        th = threading.Thread(target=run_t1, daemon=True)
        th.start()
        assert accepted.wait(timeout=4.0)
        # Wait until fake CLI actually started executing t1 (i.e. bridge typed it and marked typed=True).
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            if h.trace_file.exists() and f"start:{t1_id[0]}" in h.trace_file.read_text(encoding="utf-8"):
                rec = json.loads((h.state_dir / "turns" / f"{t1_id[0]}.json").read_text(encoding="utf-8"))
                if rec.get("typed"):
                    break
            time.sleep(0.05)

        h.stop_bridge()
        h.start_bridge()

        code, res = _http_json(h.port, "GET", "/push?wait=5", h.token)
        assert code == 200 and res["item"] is not None
        assert res["item"]["turn"] == t1_id[0]
        assert res["item"]["text"] == "alpha:typed once"

        # Wait briefly to ensure no duplicate second execution occurs.
        time.sleep(0.4)
        lines = [ln.strip() for ln in h.trace_file.read_text(encoding="utf-8").splitlines() if ln.strip()]
        assert lines.count(f"start:{t1_id[0]}") == 1, f"active turn was typed twice: {lines}"
    finally:
        h.cleanup()


def test_detached_turn_error_delivered_via_push(tmp_path: Path):
    """Review #7: error on a detached turn enqueues push item with {'error': why}."""
    h = BridgeHarness(tmp_path, "alpha", FAKES_DIR / "fake_cli_alpha.py", FAKES_DIR / "cli_alpha.json")
    h.start_tmux()
    h.start_bridge()
    try:
        h.wait_ready("ready", timeout=5.0)
        tid_box: list[str] = []

        def on_ev(name: str, payload: dict):
            if name == "accepted":
                tid_box.append(payload["turn"])
                _http_json(h.port, "POST", "/detach", h.token, {"turn": payload["turn"]})

        events = _stream_sse(h.port, h.token, {"text": "SLEEP:5.0:will die"}, on_event=on_ev)
        assert [e[0] for e in events] == ["accepted", "detached"]
        time.sleep(0.2)
        h.kill_cli()

        code, res = _http_json(h.port, "GET", "/push?wait=5", h.token)
        assert code == 200 and res["item"] is not None
        assert res["item"]["turn"] == tid_box[0]
        assert res["item"].get("error") == "agent_down"
    finally:
        h.cleanup()


def test_interrupt_sends_key_only_for_active_turn(tmp_path: Path):
    """Review #8: interrupt sends CLI interrupt key for active turn only, never for a queued turn."""
    cfg = json.loads((FAKES_DIR / "cli_alpha.json").read_text(encoding="utf-8"))
    cfg["interrupt"] = "C-c"
    cfg_path = tmp_path / "alpha_int.json"
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")

    h = BridgeHarness(tmp_path, "alpha", FAKES_DIR / "fake_cli_alpha.py", cfg_path)
    h.start_tmux()
    h.start_bridge(ready_timeout_s=5.0)
    try:
        h.wait_ready("ready", timeout=5.0)
        t1_accepted = threading.Event()
        t2_accepted = threading.Event()
        t1_events: list[tuple[str, dict]] = []
        t2_id: list[str] = []

        def run_t1():
            t1_events.extend(
                _stream_sse(
                    h.port,
                    h.token,
                    {"text": "SLEEP:1.0:keep going"},
                    on_event=lambda n, _p: t1_accepted.set() if n == "accepted" else None,
                )
            )

        def run_t2():
            _stream_sse(
                h.port,
                h.token,
                {"text": "queued cancel"},
                on_event=lambda n, p: (t2_id.append(p["turn"]), t2_accepted.set()) if n == "accepted" else None,
            )

        th1 = threading.Thread(target=run_t1, daemon=True)
        th2 = threading.Thread(target=run_t2, daemon=True)
        th1.start()
        assert t1_accepted.wait(timeout=4.0)
        time.sleep(0.2)
        th2.start()
        assert t2_accepted.wait(timeout=4.0)

        # Interrupt queued t2 -> must NOT send C-c to active t1!
        code, r2 = _http_json(h.port, "POST", "/interrupt", h.token, {"turn": t2_id[0]})
        assert code == 200 and r2["ok"] is True and r2["key_sent"] is False
        th1.join(timeout=6.0)
        th2.join(timeout=4.0)
        assert [e[0] for e in t1_events] == ["accepted", "say", "done"]
        assert t1_events[1][1]["text"] == "alpha:keep going"
        trace_before = h.trace_file.read_text(encoding="utf-8") if h.trace_file.exists() else ""
        assert "sigint" not in trace_before

        # Now interrupt an ACTIVE slow turn -> MUST send C-c and abort quickly!
        t3_id: list[str] = []

        def on_t3(name: str, payload: dict):
            if name == "accepted":
                t3_id.append(payload["turn"])

        t3_start = time.monotonic()
        th3 = threading.Thread(
            target=lambda: _stream_sse(h.port, h.token, {"text": "SLEEP:8.0:abort me"}, on_event=on_t3),
            daemon=True,
        )
        th3.start()
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline and (
            not t3_id or not h.trace_file.exists() or f"start:{t3_id[0]}" not in h.trace_file.read_text(encoding="utf-8")
        ):
            time.sleep(0.05)
        code, r3 = _http_json(h.port, "POST", "/interrupt", h.token, {"turn": t3_id[0]})
        assert code == 200 and r3["ok"] is True and r3["key_sent"] is True
        th3.join(timeout=3.0)

        # Next turn succeeds quickly (<3s, proving CLI was actually interrupted and didn't sleep 8s).
        ev4 = _stream_sse(h.port, h.token, {"text": "after interrupt"}, timeout=6.0)
        elapsed = time.monotonic() - t3_start
        assert [e[0] for e in ev4] == ["accepted", "say", "done"]
        assert ev4[1][1]["text"] == "alpha:after interrupt"
        assert elapsed < 4.5, f"CLI did not abort on interrupt key (elapsed={elapsed:.2f}s)"
        assert "sigint" in h.trace_file.read_text(encoding="utf-8")
    finally:
        h.cleanup()


def test_the_agent_is_told_how_to_make_and_open_a_page():
    """On a real first start the agent searched the machine for minutes because nothing said how."""
    text = (Path(__file__).resolve().parent.parent / 'agent' / 'AGENT.md').read_text(encoding="utf-8")
    assert "canvas-pages/" in text and "[CANVAS:" in text
