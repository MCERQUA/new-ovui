#!/usr/bin/env python3
"""bridge.py — stdlib-only HTTP/SSE bridge between OpenVoiceUI and any CLI agent in tmux.

Bearer-token authenticated endpoints:
  GET  /health                     starting | waiting_for_person | ready | busy | needs_login | down
  POST /turn      {text,...}       SSE stream: accepted, say {text}, done, error {why}
  POST /say       {turn,text,done} internal mouth endpoint used by `agent/say`
  POST /interrupt {turn}           stop delivering words; send CLI interrupt key if active
  POST /detach    {turn}           close SSE stream; route later words and errors to push
  GET  /push?wait=25               long-poll for oldest unacknowledged push item
  POST /push-ack  {id,delivered}   ack delivered push or requeue if delivered=false
"""
from __future__ import annotations

import argparse, hmac, json, os, queue, re, secrets, signal, subprocess, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")
TURN_ID_RE = re.compile(r"^t-[0-9a-f]{12}$")
PUSH_ID_RE = re.compile(r"^p-[0-9a-f]{12}$")
MAX_BODY_BYTES = 2 * 1024 * 1024
MAX_TEXT_CHARS = 500_000
REMINDER = 'nobody heard your answer. Run now: say {tid} --done "your answer". Nothing to say? Run: say {tid} --done'


def sanitize_text(text: str) -> str:
    return CONTROL_RE.sub("", text.replace("\r\n", "\n").replace("\r", "\n"))


def atomic_write_text(path: Path, text: str, mode: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text); fh.flush(); os.fsync(fh.fileno())
        os.chmod(str(tmp), mode)
        os.replace(str(tmp), str(path))
    except Exception:
        try: os.unlink(str(tmp))
        except OSError: pass
        raise


def atomic_write_json(path: Path, obj: Any, mode: int = 0o644) -> None:
    atomic_write_text(path, json.dumps(obj, ensure_ascii=False, sort_keys=True) + "\n", mode=mode)


def ensure_token(token_file: Path) -> str:
    if token_file.is_file():
        tok = token_file.read_text(encoding="utf-8").strip()
        if tok:
            return tok
    tok = secrets.token_hex(32)
    atomic_write_text(token_file, tok + "\n", mode=0o640)
    return tok


def load_cli_config(cli_name: str, cli_config_path: Path | None) -> dict[str, Any]:
    if cli_config_path is None:
        cli_config_path = Path(__file__).with_name("clis") / f"{cli_name}.json"
    cfg = json.loads(cli_config_path.read_text(encoding="utf-8"))
    for key in ("ready", "busy"):
        if not isinstance(cfg.get(key), list) or not _compile(cfg[key]):
            raise ValueError(f"CLI descriptor needs {key} patterns")
    return cfg


def _compile(items: Any) -> list[re.Pattern[str]]:
    return [re.compile(p) for p in (items or []) if isinstance(p, str) and p]


class TmuxDriver:
    """Shell-free wrapper around tmux for live health inspection and safe typing."""

    def __init__(self, session: str, cli_cfg: dict[str, Any], socket_name: str | None = None):
        self.session, self.target, self.socket_name = session, f"={session}:", socket_name
        self.cli_name = str(cli_cfg.get("name") or "custom")
        self.submit_key = str(cli_cfg.get("submit") or "Enter")
        self.interrupt_key = str(cli_cfg.get("interrupt") or "")
        self.composer_re = re.compile(cli_cfg["composer"]) if cli_cfg.get("composer") else None
        self.ready_re = _compile(cli_cfg.get("ready"))
        self.busy_re = _compile(cli_cfg.get("busy"))
        self.login_re = _compile(cli_cfg.get("needs_login"))

    def _run(self, *args: str, timeout: float = 3.0) -> subprocess.CompletedProcess[str]:
        cmd = ["tmux", "-L", self.socket_name, *args] if self.socket_name else ["tmux", *args]
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)

    def is_alive(self) -> bool:
        try:
            r = self._run("list-panes", "-t", self.target, "-F", "#{pane_dead}")
            return r.returncode == 0 and any(ln.strip() == "0" for ln in r.stdout.splitlines())
        except (OSError, subprocess.TimeoutExpired):
            return False

    def capture(self) -> str | None:
        # Visible pane only. Never search scrollback for stale prompts.
        try:
            r = self._run("capture-pane", "-p", "-t", self.target)
            return r.stdout if r.returncode == 0 else None
        except (OSError, subprocess.TimeoutExpired):
            return None

    def state(self, active_turn: bool = False, check_login: bool = True, starting_grace: bool = False) -> str:
        if not self.is_alive():
            return "down"
        pane = self.capture()
        if pane is None:
            return "down"
        non_empty = [ln.rstrip() for ln in pane.splitlines() if ln.strip()]
        # A busy terminal can still show the idle composer below its progress line.
        tail = "\n".join(non_empty[-6:])
        if non_empty and any(rx.search(non_empty[-1]) for rx in self.ready_re):
            return "busy" if active_turn else "ready"
        if any(rx.search(tail) for rx in self.busy_re):
            return "busy"
        if any(rx.search(tail) for rx in self.ready_re):
            return "busy" if active_turn else "ready"
        if check_login and any(rx.search("\n".join(non_empty[-10:])) for rx in self.login_re):
            return "needs_login"
        return "starting" if starting_grace else "waiting_for_person"

    def _send_keys(self, *keys: str) -> bool:
        try:
            return self._run("send-keys", "-t", self.target, *keys).returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            return False

    def send_literal(self, line: str) -> bool: return self._send_keys("-l", "--", line)
    def send_submit(self) -> bool: return self._send_keys(self.submit_key)
    def send_interrupt(self) -> bool: return self._send_keys(self.interrupt_key) if self.interrupt_key else False
    def clear_input_line(self) -> None: self._send_keys("C-u")

    def line_still_in_box(self, marker: str) -> bool:
        pane = self.capture()
        if pane is None:
            return False
        non_empty = [ln.rstrip() for ln in pane.splitlines() if ln.strip()]
        if not non_empty:
            return False
        tail = "\n".join(non_empty[-6:])
        if any(rx.search(tail) for rx in self.busy_re):
            return False
        # A short completed turn can still be echoed above the empty composer.
        if self.composer_re:
            for i in range(len(non_empty) - 1, -1, -1):
                if self.composer_re.match(non_empty[i]):
                    return marker in "\n".join(non_empty[i:])
            return False
        # Legacy custom terminals may not describe a composer.
        return marker in "\n".join(non_empty[-4:])


class AgentBridge:
    """Durable turn queue, single-turn tmux dispatcher, SSE fanout, and push queue."""

    def __init__(
        self, *, tmux: TmuxDriver, state_dir: Path, token: str, model_name: str = "",
        submit_check_delay: float = 0.25, max_submit_retries: int = 3, push_reclaim_s: float = 30.0,
        poll_interval_s: float = 0.08, idle_close_s: float = 3.0, ready_timeout_s: float = 60.0,
        startup_grace_s: float = 10.0,
    ):
        self.tmux = tmux
        self.turns_dir, self.queue_file = state_dir / "turns", state_dir / "queue.json"
        self.push_pending = state_dir / "push" / "pending"
        self.push_inflight = state_dir / "push" / "inflight"
        self.push_delivered = state_dir / "push" / "delivered"
        for d in (self.turns_dir, self.push_pending, self.push_inflight, self.push_delivered):
            d.mkdir(parents=True, exist_ok=True)
        self.token, self.model_name = token, model_name
        self.submit_check_delay, self.max_submit_retries = submit_check_delay, max_submit_retries
        self.push_reclaim_s, self.poll_interval_s = push_reclaim_s, poll_interval_s
        self.idle_close_s, self.ready_timeout_s, self.startup_grace_s = idle_close_s, ready_timeout_s, startup_grace_s
        self._started_at = time.monotonic()

        self._lock = threading.RLock()
        self._work_cond = threading.Condition(self._lock)
        self._push_cond = threading.Condition(self._lock)
        self._stop = threading.Event()
        self._turns: dict[str, dict[str, Any]] = {}
        self._streams: dict[str, queue.Queue[tuple[str, dict[str, Any]]]] = {}
        self._queue: list[str] = []
        self._resumed_active_id: str | None = None
        self._active_turn_id: str | None = None
        self._active_got_activity = False

        self._recover_state()
        self._worker = threading.Thread(target=self._worker_loop, name="bridge-worker", daemon=True)
        self._worker.start()

    def stop(self) -> None:
        self._stop.set()
        with self._lock:
            self._work_cond.notify_all()
            self._push_cond.notify_all()
            for q in list(self._streams.values()):
                q.put(("close", {}))
        self._worker.join(timeout=3.0)

    def check_token(self, auth_header: str | None) -> bool:
        if not auth_header or not auth_header.startswith("Bearer "):
            return False
        got = auth_header[7:].strip()
        return bool(got) and hmac.compare_digest(got, self.token)

    def health(self) -> dict[str, Any]:
        with self._lock:
            active = self._active_turn_id is not None
        grace = (time.monotonic() - self._started_at) < self.startup_grace_s
        st = self.tmux.state(active_turn=active, check_login=True, starting_grace=grace)
        res: dict[str, Any] = {"cli": self.tmux.cli_name, "session": self.tmux.session, "model": self.model_name, "state": st}
        # Never forward terminal text, even while the owner is signing in.
        return res

    def _save_turn(self, rec: dict[str, Any]) -> None: atomic_write_json(self.turns_dir / f"{rec['turn']}.json", rec)
    def _save_queue(self) -> None: atomic_write_json(self.queue_file, list(self._queue))

    def _recover_state(self) -> None:
        loaded: dict[str, dict[str, Any]] = {}
        for p in sorted(self.turns_dir.glob("t-*.json")):
            try:
                rec = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(rec, dict) and isinstance(rec.get("turn"), str):
                    loaded[rec["turn"]] = rec
            except (OSError, ValueError):
                continue
        q_ids: list[str] = []
        if self.queue_file.is_file():
            try:
                raw_q = json.loads(self.queue_file.read_text(encoding="utf-8"))
                if isinstance(raw_q, list): q_ids = [x for x in raw_q if isinstance(x, str)]
            except (OSError, ValueError):
                pass
        self._turns, resumed = loaded, None
        for rec in sorted(loaded.values(), key=lambda r: float(r.get("started_at") or r.get("created_at") or 0.0)):
            if rec.get("status") == "active" and rec.get("typed") and not rec.get("interrupted"):
                rec["detached"] = True; self._save_turn(rec); resumed = rec["turn"]; break
        self._resumed_active_id = resumed
        queued, seen = [], ({resumed} if resumed else set())
        order = q_ids + [r["turn"] for r in sorted(loaded.values(), key=lambda r: float(r.get("created_at") or 0.0))]
        for tid in order:
            if tid in seen: continue
            rec = loaded.get(tid)
            if rec and rec.get("status") in ("queued", "active") and not rec.get("interrupted"):
                rec["status"], rec["detached"] = "queued", True
                self._save_turn(rec); queued.append(tid); seen.add(tid)
        self._queue = queued
        self._save_queue()

    def submit_turn(self, text: str, speaker: str = "", session: str = "", client_turn: str = "") -> tuple[str, queue.Queue[tuple[str, dict[str, Any]]]]:
        cleaned = sanitize_text(text)
        tid = f"t-{secrets.token_hex(6)}"
        txt_path = self.turns_dir / f"{tid}.txt"
        atomic_write_text(txt_path, cleaned)
        rec = {
            "turn": tid, "client_turn": client_turn, "speaker": speaker, "session": session,
            "file": str(txt_path), "status": "queued", "typed": False, "detached": False,
            "interrupted": False, "created_at": time.time(),
        }
        q: queue.Queue[tuple[str, dict[str, Any]]] = queue.Queue()
        with self._lock:
            self._save_turn(rec)
            self._turns[tid], self._streams[tid] = rec, q
            self._queue.append(tid)
            self._save_queue()
            self._work_cond.notify_all()
        return tid, q

    def handle_say(self, turn_id: str | None, text: str, done: bool, push_only: bool) -> dict[str, Any]:
        cleaned = sanitize_text(text) if text else ""
        if push_only:
            return {"status": "pushed", "id": self._enqueue_push(None, cleaned)} if cleaned else {"status": "empty"}
        if not turn_id or not TURN_ID_RE.match(turn_id):
            return {"status": "unknown"}
        with self._lock:
            rec = self._turns.get(turn_id)
            if rec is None:
                return {"status": "unknown"}
            if rec.get("status") == "error":
                return {"status": "error"}
            if rec.get("interrupted"):
                if self._active_turn_id == turn_id and done:
                    self._active_got_activity = True
                    self._work_cond.notify_all()
                return {"status": "interrupted"}
            if self._active_turn_id == turn_id:
                self._active_got_activity = True
            stream = self._streams.get(turn_id)
            is_live = stream is not None and not rec.get("detached") and rec.get("status") in ("queued", "active")
            status = "ok"
            if cleaned:
                if is_live:
                    stream.put(("say", {"turn": turn_id, "text": cleaned}))
                else:
                    status = f"pushed:{self._enqueue_push(turn_id, cleaned)}"
            if done:
                rec["status"], rec["finished_at"] = "done", time.time()
                self._save_turn(rec)
                if is_live and stream is not None:
                    stream.put(("done", {"turn": turn_id}))
                self._streams.pop(turn_id, None)
                self._work_cond.notify_all()
            return {"status": status}

    def interrupt(self, turn_id: str) -> dict[str, Any]:
        with self._lock:
            rec = self._turns.get(turn_id)
            if rec is None:
                return {"ok": False, "error": "unknown_turn"}
            send_key = (self._active_turn_id == turn_id and rec.get("status") == "active")
            rec["interrupted"] = True
            if rec.get("status") in ("queued", "active"):
                rec["status"], rec["finished_at"] = "interrupted", time.time()
            self._save_turn(rec)
            if turn_id in self._queue:
                self._queue = [x for x in self._queue if x != turn_id]
                self._save_queue()
            stream = self._streams.pop(turn_id, None)
            if stream is not None:
                stream.put(("interrupted", {"turn": turn_id}))
            self._work_cond.notify_all()
        if send_key:
            self.tmux.send_interrupt()
        return {"ok": True, "turn": turn_id, "key_sent": send_key and bool(self.tmux.interrupt_key)}

    def detach(self, turn_id: str) -> dict[str, Any]:
        with self._lock:
            rec = self._turns.get(turn_id)
            if rec is None:
                return {"ok": False, "error": "unknown_turn"}
            rec["detached"] = True
            self._save_turn(rec)
            stream = self._streams.pop(turn_id, None)
            if stream is not None:
                stream.put(("detached", {"turn": turn_id}))
            return {"ok": True, "turn": turn_id}

    def on_stream_disconnect(self, turn_id: str) -> None:
        with self._lock:
            self._streams.pop(turn_id, None)
            rec = self._turns.get(turn_id)
            if rec and not rec.get("interrupted") and rec.get("status") in ("queued", "active"):
                rec["detached"] = True
                self._save_turn(rec)

    def _enqueue_push(self, turn_id: str | None, text: str, error: str | None = None) -> str:
        pid = f"p-{secrets.token_hex(6)}"
        with self._lock:
            sess = str((self._turns.get(turn_id) or {}).get("session") or "") if turn_id else ""
            item: dict[str, Any] = {"id": pid, "turn": turn_id, "session": sess, "text": text, "ts": time.time()}
            if error is not None:
                item["error"] = error
            atomic_write_json(self.push_pending / f"{time.time_ns():020d}-{pid}.json", item)
            self._push_cond.notify_all()
        return pid

    def _reclaim_expired_inflight(self) -> None:
        now = time.time()
        for p in sorted(self.push_inflight.glob("*.json")):
            try: claimed_at = float(json.loads(p.read_text(encoding="utf-8")).get("claimed_at") or p.stat().st_mtime)
            except (OSError, ValueError): claimed_at = 0.0
            if now - claimed_at >= self.push_reclaim_s:
                try: os.replace(str(p), str(self.push_pending / p.name))
                except OSError: pass

    def poll_push(self, wait_s: float) -> dict[str, Any] | None:
        deadline = time.monotonic() + max(0.0, min(60.0, wait_s))
        with self._lock:
            while not self._stop.is_set():
                self._reclaim_expired_inflight()
                pending = sorted(self.push_pending.glob("*.json"))
                if pending:
                    src = pending[0]
                    try:
                        item = json.loads(src.read_text(encoding="utf-8"))
                    except (OSError, ValueError):
                        src.rename(src.with_suffix(".bad"))
                        continue
                    item["claimed_at"] = time.time()
                    atomic_write_json(self.push_inflight / src.name, item)
                    try:
                        os.unlink(str(src))
                    except OSError:
                        pass
                    out: dict[str, Any] = {
                        "id": item["id"], "turn": item.get("turn"), "session": item.get("session") or "",
                        "text": item.get("text", ""), "ts": item["ts"],
                    }
                    if "error" in item:
                        out["error"] = item["error"]
                    return out
                rem = deadline - time.monotonic()
                if rem <= 0:
                    return None
                self._push_cond.wait(timeout=min(rem, 0.25))
        return None

    def ack_push(self, push_id: str, delivered: bool) -> dict[str, Any]:
        if not push_id or not PUSH_ID_RE.match(push_id):
            return {"ok": False, "error": "invalid_id"}
        with self._lock:
            for folder in (self.push_inflight, self.push_pending):
                matches = list(folder.glob(f"*-{push_id}.json"))
                if not matches:
                    continue
                src = matches[0]
                if delivered:
                    os.replace(str(src), str(self.push_delivered / src.name))
                    return {"ok": True, "id": push_id, "state": "delivered"}
                if folder == self.push_inflight:
                    os.replace(str(src), str(self.push_pending / src.name))
                self._push_cond.notify_all()
                return {"ok": True, "id": push_id, "state": "requeued"}
        return {"ok": False, "error": "not_found"}

    def _fail_turn(self, tid: str, why: str) -> None:
        with self._lock:
            rec = self._turns.get(tid)
            detached = bool(rec and rec.get("detached"))
            if rec and rec.get("status") in ("queued", "active"):
                rec["status"], rec["error"], rec["finished_at"] = "error", why, time.time()
                self._save_turn(rec)
            stream = self._streams.pop(tid, None)
            if stream is not None and not detached:
                stream.put(("error", {"turn": tid, "why": why}))
            elif rec and not rec.get("interrupted"):
                self._enqueue_push(tid, "", error=why)

    def _close_turn_idle(self, tid: str) -> None:
        with self._lock:
            rec = self._turns.get(tid)
            if not rec or rec.get("status") != "active":
                return
            rec["status"], rec["closed"], rec["finished_at"] = "done", "idle", time.time()
            self._save_turn(rec)
            stream = self._streams.pop(tid, None)
            if stream is not None and not rec.get("detached"):
                stream.put(("done", {"turn": tid, "closed": "idle"}))

    def _deliver_turn_to_tmux(self, tid: str, txt_path: str) -> str | None:
        return self._type_for_turn(tid, f"TURN {tid} FILE", txt_path)

    def _type_for_turn(self, tid: str, marker: str, rest: str) -> str | None:
        if not self.tmux.send_literal(f"{marker} {rest}"):
            return "tmux_send_failed"
        if not self.tmux.send_submit():
            return "tmux_submit_failed"
        for attempt in range(self.max_submit_retries + 1):
            wait_end = time.monotonic() + self.submit_check_delay
            while time.monotonic() < wait_end and not self._stop.is_set():
                with self._lock:
                    rec = self._turns.get(tid)
                    if self._active_got_activity or not rec or rec.get("status") != "active":
                        return None
                if not self.tmux.is_alive():
                    return "agent_down"
                time.sleep(0.02)
            if not self.tmux.line_still_in_box(marker):
                return None
            if attempt < self.max_submit_retries and not self.tmux.send_submit():
                return "tmux_submit_failed"
        self.tmux.clear_input_line()
        return "submit_not_accepted"

    def _wait_active_turn(self, tid: str, remind: bool = True) -> None:
        ready_since: float | None = None
        while not self._stop.is_set():
            with self._lock:
                if not (self._turns.get(tid) and self._turns[tid].get("status") == "active"):
                    return
            if not self.tmux.is_alive():
                self._fail_turn(tid, "agent_down")
                return
            if self.idle_close_s > 0:
                if self.tmux.state(active_turn=False, check_login=False) == "ready":
                    ready_since = ready_since if ready_since is not None else time.monotonic()
                    if time.monotonic() - ready_since >= self.idle_close_s:
                        # Idle and nobody heard a word: the answer stayed on its own screen. Asked once, then closed.
                        if not remind or self._active_got_activity or self._type_for_turn(
                                tid, f"TURN {tid} NOT SPOKEN:", REMINDER.format(tid=tid)) is not None:
                            self._close_turn_idle(tid)
                            return
                        remind, ready_since = False, None
                else:
                    ready_since = None
            with self._lock:
                self._work_cond.wait(timeout=self.poll_interval_s)

    def _worker_loop(self) -> None:
        while not self._stop.is_set():
            already_typed = False
            with self._lock:
                while not self._resumed_active_id and not self._queue and not self._stop.is_set():
                    self._work_cond.wait(timeout=0.25)
                if self._stop.is_set():
                    break
                if self._resumed_active_id:
                    tid, self._resumed_active_id, already_typed = self._resumed_active_id, None, True
                    rec = self._turns.get(tid)
                    if not rec or rec.get("interrupted") or rec.get("status") != "active":
                        continue
                else:
                    tid = self._queue.pop(0)
                    self._save_queue()
                    rec = self._turns.get(tid)
                    if not rec or rec.get("interrupted") or rec.get("status") != "queued":
                        continue
                    rec["status"], rec["started_at"] = "active", time.time()
                    self._save_turn(rec)
                self._active_turn_id, self._active_got_activity, txt_path = tid, False, rec["file"]

            if not already_typed:
                ready_deadline = time.monotonic() + self.ready_timeout_s
                while not self._stop.is_set():
                    with self._lock:
                        if not (self._turns.get(tid) and self._turns[tid].get("status") == "active"):
                            break
                    st = self.tmux.state(active_turn=False, check_login=True)
                    if st in ("down", "needs_login"):
                        self._fail_turn(tid, "agent_down" if st == "down" else "needs_login")
                        break
                    if st == "ready":
                        break
                    if time.monotonic() >= ready_deadline:
                        self._fail_turn(tid, "not_ready")
                        break
                    time.sleep(self.poll_interval_s)

            with self._lock:
                still_active = bool(self._turns.get(tid) and self._turns[tid].get("status") == "active")
            if still_active and not self._stop.is_set():
                err = None if already_typed else self._deliver_turn_to_tmux(tid, txt_path)
                if err is not None:
                    self._fail_turn(tid, err)
                else:
                    if not already_typed:
                        with self._lock:
                            r = self._turns.get(tid)
                            if r and not r.get("typed"):
                                r["typed"] = True
                                self._save_turn(r)
                    # After a restart nobody knows whether this turn already spoke: no reminder, or it says it twice.
                    self._wait_active_turn(tid, remind=not already_typed)

            with self._lock:
                self._active_turn_id, self._active_got_activity = None, False


def make_handler(bridge: AgentBridge):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        def log_message(self, fmt: str, *args: Any) -> None:
            pass

        def _send_json(self, code: int, obj: dict[str, Any]) -> None:
            raw = (json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8")
            self.send_response(code); self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw))); self.send_header("Connection", "close")
            self.end_headers(); self.wfile.write(raw)

        def _require_auth(self) -> bool:
            if bridge.check_token(self.headers.get("Authorization")): return True
            self._send_json(401, {"error": "unauthorized"}); return False

        def _read_json(self) -> dict[str, Any] | None:
            try: length = int(self.headers.get("Content-Length") or "0")
            except ValueError: self._send_json(400, {"error": "invalid_content_length"}); return None
            if length < 0 or length > MAX_BODY_BYTES: self._send_json(413, {"error": "payload_too_large"}); return None
            try: data = json.loads((self.rfile.read(length) if length else b"{}").decode("utf-8"))
            except (UnicodeDecodeError, ValueError): self._send_json(400, {"error": "invalid_json"}); return None
            if not isinstance(data, dict): self._send_json(400, {"error": "json_object_required"}); return None
            return data

        def do_GET(self) -> None:
            if not self._require_auth():
                return
            parsed = urlparse(self.path)
            if parsed.path == "/health":
                return self._send_json(200, bridge.health())
            if parsed.path == "/push":
                qs = parse_qs(parsed.query)
                try:
                    wait_s = float((qs.get("wait") or ["25"])[0])
                except ValueError:
                    wait_s = 25.0
                return self._send_json(200, {"item": bridge.poll_push(wait_s)})
            self._send_json(404, {"error": "not_found"})

        def do_POST(self) -> None:
            if not self._require_auth():
                return
            path, data = urlparse(self.path).path, self._read_json()
            if data is None:
                return
            if path == "/turn":
                text = data.get("text")
                if not isinstance(text, str) or not text:
                    return self._send_json(400, {"error": "text_required"})
                if len(text) > MAX_TEXT_CHARS:
                    return self._send_json(413, {"error": "text_too_long"})
                tid, stream = bridge.submit_turn(
                    text=text, speaker=str(data.get("speaker") or ""),
                    session=str(data.get("session") or ""), client_turn=str(data.get("turn") or ""),
                )
                return self._stream_turn(tid, stream)
            if path == "/say":
                res = bridge.handle_say(
                    turn_id=data.get("turn") if isinstance(data.get("turn"), str) else None,
                    text=data.get("text") if isinstance(data.get("text"), str) else "",
                    done=bool(data.get("done")), push_only=bool(data.get("push")),
                )
                return self._send_json(404 if res.get("status") == "unknown" else 200, res)
            if path == "/interrupt":
                res = bridge.interrupt(str(data.get("turn") or ""))
                return self._send_json(200 if res.get("ok") else 404, res)
            if path == "/detach":
                res = bridge.detach(str(data.get("turn") or ""))
                return self._send_json(200 if res.get("ok") else 404, res)
            if path == "/push-ack":
                res = bridge.ack_push(str(data.get("id") or ""), bool(data.get("delivered")))
                return self._send_json(200 if res.get("ok") else 404, res)
            self._send_json(404, {"error": "not_found"})

        def _write_sse(self, event: str, payload: dict[str, Any]) -> None:
            self.wfile.write(f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n".encode("utf-8"))
            self.wfile.flush()

        def _stream_turn(self, tid: str, stream: queue.Queue[tuple[str, dict[str, Any]]]) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.end_headers()
            try:
                self._write_sse("accepted", {"turn": tid})
                while True:
                    try:
                        ev, payload = stream.get(timeout=5.0)
                    except queue.Empty:
                        self.wfile.write(b": keepalive\n\n")
                        self.wfile.flush()
                        continue
                    if ev == "close":
                        return
                    self._write_sse(ev, payload)
                    if ev in ("done", "error", "detached", "interrupted"):
                        return
            except (BrokenPipeError, ConnectionResetError, OSError):
                bridge.on_stream_disconnect(tid)

    return Handler


class ReusableThreadingHTTPServer(ThreadingHTTPServer):
    allow_reuse_address, daemon_threads = True, True


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Stdlib HTTP/SSE bridge to a CLI agent running inside tmux.")
    ap.add_argument("--host", default=os.environ.get("AGENT_BRIDGE_HOST", "127.0.0.1"))
    ap.add_argument("--port", type=int, default=int(os.environ.get("AGENT_BRIDGE_PORT", "18797")))
    ap.add_argument("--session", default=os.environ.get("AGENT_SESSION", "agent"))
    ap.add_argument("--tmux-socket", default=os.environ.get("AGENT_TMUX_SOCKET") or None)
    ap.add_argument("--cli", default=os.environ.get("AGENT_CLI", "claude"))
    ap.add_argument("--cli-config", default=os.environ.get("AGENT_CLI_CONFIG") or None)
    ap.add_argument("--token-file", default=os.environ.get("AGENT_TOKEN_FILE", "/run/agent-bridge/token"))
    ap.add_argument("--state-dir", default=os.environ.get("AGENT_STATE_DIR", "/var/lib/agent-bridge"))
    ap.add_argument("--push-reclaim-s", type=float, default=float(os.environ.get("AGENT_PUSH_RECLAIM_S", "30")))
    ap.add_argument("--submit-check-delay", type=float, default=float(os.environ.get("AGENT_SUBMIT_CHECK_DELAY", "0.25")))
    ap.add_argument("--idle-close-s", type=float, default=float(os.environ.get("AGENT_IDLE_CLOSE_S", "3.0")))
    ap.add_argument("--ready-timeout-s", type=float, default=float(os.environ.get("AGENT_READY_TIMEOUT_S", "60")))
    ap.add_argument("--startup-grace-s", type=float, default=float(os.environ.get("AGENT_STARTUP_GRACE_S", "10")))
    args = ap.parse_args(argv)

    token = ensure_token(Path(args.token_file))
    cli_cfg = load_cli_config(args.cli, Path(args.cli_config) if args.cli_config else None)
    tmux = TmuxDriver(session=args.session, cli_cfg=cli_cfg, socket_name=args.tmux_socket)
    bridge = AgentBridge(
        tmux=tmux, state_dir=Path(args.state_dir), token=token, model_name=os.environ.get("AGENT_MODEL", ""),
        submit_check_delay=args.submit_check_delay, push_reclaim_s=args.push_reclaim_s,
        idle_close_s=args.idle_close_s, ready_timeout_s=args.ready_timeout_s, startup_grace_s=args.startup_grace_s,
    )
    server = ReusableThreadingHTTPServer((args.host, args.port), make_handler(bridge))
    signal.signal(signal.SIGTERM, lambda *_: threading.Thread(target=server.shutdown, daemon=True).start())
    signal.signal(signal.SIGINT, lambda *_: threading.Thread(target=server.shutdown, daemon=True).start())
    try:
        server.serve_forever(poll_interval=0.2)
    finally:
        bridge.stop()
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
