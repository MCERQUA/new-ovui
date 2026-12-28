#!/usr/bin/env bash
set -euo pipefail

AGENT_CLI="${AGENT_CLI:-claude}"
AGENT_WORKSPACE="${AGENT_WORKSPACE:-/workspace}"
AGENT_SESSION="${AGENT_SESSION:-agent}"
AGENT_CLIS_DIR="${AGENT_CLIS_DIR:-/usr/local/share/agent/clis}"
AGENT_INSTRUCTIONS_SRC="${AGENT_INSTRUCTIONS_SRC:-/usr/local/share/agent/AGENT.md}"
AGENT_TOKEN_FILE="${AGENT_TOKEN_FILE:-/run/agent-bridge/token}"
AGENT_STATE_DIR="${AGENT_STATE_DIR:-/var/lib/agent-bridge}"
AGENT_BRIDGE_HOST="${AGENT_BRIDGE_HOST:-0.0.0.0}"
AGENT_BRIDGE_PORT="${AGENT_BRIDGE_PORT:-18797}"

mkdir -p "$AGENT_WORKSPACE" "$(dirname "$AGENT_TOKEN_FILE")" "$AGENT_STATE_DIR"

# Create shared random bearer token once (mode 0640: owner rw, shared app group ro, world none) if missing.
if [ ! -s "$AGENT_TOKEN_FILE" ]; then
  python3 - "$AGENT_TOKEN_FILE" <<'PY'
import os, secrets, sys
path = sys.argv[1]
tmp = path + ".tmp"
fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o640)
with os.fdopen(fd, "w", encoding="utf-8") as fh:
    fh.write(secrets.token_hex(32) + "\n")
os.chmod(tmp, 0o640)
os.replace(tmp, path)
PY
fi

# Read CLI config (env var mapping + instructions file + launch command).
CLI_JSON="$AGENT_CLIS_DIR/${AGENT_CLI}.json"
if [ "$AGENT_CLI" != "custom" ] && [ ! -f "$CLI_JSON" ]; then
  echo "entrypoint: unknown AGENT_CLI='$AGENT_CLI' (missing $CLI_JSON)" >&2
  exit 64
fi

# Place AGENT.md under the CLI's instructions filename if absent (never overwrite user edits).
if [ -f "$AGENT_INSTRUCTIONS_SRC" ]; then
  INSTR_NAME="AGENTS.md"
  if [ -f "$CLI_JSON" ]; then
    INSTR_NAME="$(python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print(d.get("instructions_file") or "AGENTS.md")' "$CLI_JSON")"
  fi
  # The app shares this folder and may have started first: its one-line pointer to START.md is not a user edit.
  if [ ! -e "$AGENT_WORKSPACE/$INSTR_NAME" ] \
    || { [ ! -L "$AGENT_WORKSPACE/$INSTR_NAME" ] && [ "$(cat "$AGENT_WORKSPACE/$INSTR_NAME")" = "Read START.md first." ]; }; then
    cp "$AGENT_INSTRUCTIONS_SRC" "$AGENT_WORKSPACE/$INSTR_NAME"
  fi
fi

# Link every bundled skill folder into the CLI's own skills folder (never over an existing name).
AGENT_SKILLS_SRC="${AGENT_SKILLS_SRC:-/usr/local/share/agent/skills}"
if [ -d "$AGENT_SKILLS_SRC" ] && [ -f "$CLI_JSON" ]; then
  python3 - "$CLI_JSON" "$AGENT_SKILLS_SRC" "$AGENT_WORKSPACE" <<'PY'
import json, os, pathlib, sys
cfg = json.load(open(sys.argv[1], encoding="utf-8"))
src = pathlib.Path(sys.argv[2])
workspace = sys.argv[3]
home = os.environ.get("HOME", str(pathlib.Path.home()))
skills_dir = cfg.get("skills_dir")
if isinstance(skills_dir, str) and skills_dir.strip():
    dest = pathlib.Path(skills_dir.replace("${AGENT_WORKSPACE}", workspace).replace("${HOME}", home))
    dest.mkdir(parents=True, exist_ok=True)
    for skill in sorted(src.iterdir()):
        if not skill.is_dir() or skill.name.startswith("."):
            continue
        link = dest / skill.name
        if link.exists() or link.is_symlink():
            continue
        link.symlink_to(skill.resolve())
PY
fi

if [ "${AGENT_SKILLS_ONLY:-0}" = "1" ]; then
  exit 0
fi

# Apply non-secret CLI JSON seed files (onboarding/trust/permission defaults; merge only, never overwrite user keys).
if [ -f "$CLI_JSON" ]; then
  python3 - "$CLI_JSON" "$AGENT_WORKSPACE" <<'PY'
import json, os, pathlib, sys
cfg = json.load(open(sys.argv[1], encoding="utf-8"))
workspace = sys.argv[2]
home = os.environ.get("HOME", str(pathlib.Path.home()))

def expand(val):
    if isinstance(val, str):
        return val.replace("${AGENT_WORKSPACE}", workspace).replace("${HOME}", home)
    if isinstance(val, dict):
        return {expand(k): expand(v) for k, v in val.items()}
    if isinstance(val, list):
        return [expand(v) for v in val]
    return val

def merge_defaults(dst, defaults):
    for k, v in defaults.items():
        if k not in dst:
            dst[k] = v
        elif isinstance(dst[k], dict) and isinstance(v, dict):
            merge_defaults(dst[k], v)

for rel_path, defaults in (cfg.get("seed_json") or {}).items():
    target = pathlib.Path(expand(rel_path))
    target.parent.mkdir(parents=True, exist_ok=True)
    existing = {}
    if target.exists() and target.stat().st_size > 0:
        try:
            loaded = json.loads(target.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                existing = loaded
        except ValueError:
            continue
    merge_defaults(existing, expand(defaults))
    tmp = target.with_name(target.name + ".tmp")
    tmp.write_text(json.dumps(existing, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, target)
PY
fi

# Map neutral AGENT_MODEL_* provider settings into CLI-specific env vars (names come from CLI JSON; never written to disk).
if [ -f "$CLI_JSON" ]; then
  eval "$(python3 - "$CLI_JSON" <<'PY'
import json, os, shlex, sys
cfg = json.load(open(sys.argv[1], encoding="utf-8"))
env_map = cfg.get("env") or {}
for k, v in (cfg.get("extra_env") or {}).items():
    if k not in os.environ:
        print(f"export {k}={shlex.quote(str(v))}")

has_model_url = bool(os.environ.get("AGENT_MODEL_URL", ""))
if has_model_url:
    for u in (cfg.get("unset_with_model_url") or []):
        print(f"unset {u}")

key_slot = "model_key_with_url" if (has_model_url and "model_key_with_url" in env_map) else "model_key"
pairs = [
    ("model_url", "AGENT_MODEL_URL"),
    (key_slot, "AGENT_MODEL_KEY"),
    ("model", "AGENT_MODEL"),
]
for key, src_var in pairs:
    dst = env_map.get(key)
    val = os.environ.get(src_var, "")
    if not dst or not val:
        continue
    targets = dst if isinstance(dst, list) else [dst]
    for dst_var in targets:
        print(f"export {dst_var}={shlex.quote(val)}")
PY
)"
fi

export AGENT_BRIDGE_URL="http://127.0.0.1:${AGENT_BRIDGE_PORT}"
export AGENT_TOKEN_FILE

# Launch CLI inside detached tmux session if not already running.
if ! tmux has-session -t "=$AGENT_SESSION" 2>/dev/null; then
  if [ "$AGENT_CLI" = "custom" ]; then
    if [ -z "${AGENT_COMMAND:-}" ]; then
      echo "entrypoint: AGENT_CLI=custom requires AGENT_COMMAND" >&2
      exit 64
    fi
    tmux new-session -d -s "$AGENT_SESSION" -c "$AGENT_WORKSPACE" "$AGENT_COMMAND"
  else
    python3 - "$CLI_JSON" "$AGENT_SESSION" "$AGENT_WORKSPACE" <<'PY'
import json, os, subprocess, sys
cfg = json.load(open(sys.argv[1], encoding="utf-8"))
session, workspace = sys.argv[2], sys.argv[3]
launch = cfg.get("launch")
if not isinstance(launch, list) or not launch:
    raise SystemExit("CLI JSON missing non-empty launch list")
model = os.environ.get("AGENT_MODEL", "").strip()
if model and cfg.get("model_flag"):
    launch.extend([cfg["model_flag"], model])
subprocess.run(
    ["tmux", "new-session", "-d", "-s", session, "-c", workspace, *[str(x) for x in launch]],
    check=True,
)
PY
  fi
fi

exec python3 /usr/local/bin/agent-bridge.py \
  --host "$AGENT_BRIDGE_HOST" \
  --port "$AGENT_BRIDGE_PORT" \
  --session "$AGENT_SESSION" \
  --cli "$AGENT_CLI" \
  --cli-config "$CLI_JSON" \
  --token-file "$AGENT_TOKEN_FILE" \
  --state-dir "$AGENT_STATE_DIR"
