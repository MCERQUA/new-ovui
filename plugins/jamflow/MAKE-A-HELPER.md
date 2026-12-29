# Make a helper

A plugin can add a helper to the JamFlow board by naming a small Python function in its `plugin.json`.
Without `"program"`, the helper still shows on the board as **not built yet**. The board never says it worked
until a real program returns `(True, one line)`.

## What the helper entry needs

Add the helper under `helpers` in the plugin's `plugin.json`:

- `id`, `name`, `what`: the name and one-line description shown on the board.
- `program`: `file.py:function` inside the same plugin folder, for example `"helper.py:run"`.
  The file may be in a subfolder of that plugin, but the path must stay inside the plugin folder.
  It must be a plain file, not a link (symlink).
- `every_s`: optional; the scheduler (`run_due_helpers`) runs an awake helper when this many seconds have passed.
- `limits`: `runs_per_day` caps scheduled runs per UTC day; `max_s` caps one run; `notices_per_day` caps `notify` per UTC day (default 3). A run over `max_s` is marked failed, and the next one does not start while it is still going.
- A new helper sleeps until the owner switches it on in the board. Leave `default_awake` out; only the helpers that come with the app use it.
- `needs`: optional connections or keys; `[]` means it needs nothing.
- `writes`: where its result goes.

The function receives a small context. Values are available both as `ctx["name"]` and `ctx.name`:

- `workspace_dir`: the workspace folder (`Path`), shared with the agent's own files. `ctx.workspace_folder` is an alias.
- `runtime_dir`: the runtime folder (`Path`)
- `canvas_dir`: the canvas pages folder (`Path`)
- `log`: a callable log writer (also has `.info`, `.warning`, `.error`; it is also a path string)
- `ask(text, limit_seconds)`: puts one question to the owner's agent program and returns its answer as text.
  If no agent is reachable, or it does not answer within `limit_seconds`, it raises a `RuntimeError` whose
  message says **not connected**.
- `notify(text)`: puts one line in front of the owner (the board's notice list). It returns `True` when the
  notice was added and `False` when this helper already used its notices for the UTC day (at most
  `limits.notices_per_day` a day, default `NOTIFY_PER_DAY` = 3, kept in the board). Empty text raises
  `ValueError`. Newlines are folded into one line.

The agent bridge address and password stay inside the board: `str(ctx)`, `repr(ctx)` and a JSON dump of the
context contain neither of them, so a helper may log or store its context safely.

It returns a pair `(ok, one line)`, for example `(True, "checked 2 page(s)")` or `(False, "folder missing")`.
An exception or a return that is not a pair is recorded as failed.

## Complete example

Save these two files in `plugins/my-helper/`:

`plugin.json`

```json
{
  "id": "my-helper",
  "name": "My Helper",
  "version": "1.0.0",
  "description": "Counts canvas pages and writes a small marker.",
  "helpers": [
    {
      "id": "my-helper",
      "name": "My Helper",
      "what": "Counts pages and writes a marker in the runtime folder.",
      "needs": [],
      "when": "every 10 min or by hand",
      "every_s": 600,
      "model": "none",
      "limits": {"runs_per_day": 4, "max_s": 10},
      "writes": "runtime/jamflow/helper-runs.jsonl",
      "program": "helper.py:run"
    }
  ]
}
```

`helper.py`

```python
def run(ctx):
    pages = sorted(ctx["canvas_dir"].glob("*.html"))
    marker = ctx["runtime_dir"] / "my-helper.txt"
    marker.write_text("checked %d page(s)\n" % len(pages), encoding="utf-8")
    ctx["log"]("checked %d page(s)" % len(pages))
    return True, "checked %d page(s)" % len(pages)
```

With those files in place, the board discovers the helper from `plugin.json` and `run_helper("my-helper")`
loads `helper.py` through the plugin loader, passes the context, and records the one-line result. The same helper
is picked up by `run_due_helpers()` once `every_s` has passed and `runs_per_day` allows it.
