# The agent runs in tmux

OpenVoiceUI has one plug point for the program that thinks: `app/talk/gateways/base.py`. No program is built in.
What ships with the setup is a small **agent container** which launches the selected CLI in a tmux session.
Changing the bundled CLI requires rebuilding the agent image.

    browser -> openvoiceui (plugin tmux-agent) --HTTP, one token--> agent container: bridge.py -> tmux -> any CLI
                                              <--SSE: what it says--                      say "..."  <-

## Parts

| Part | Where |
|---|---|
| Agent container | `agent/Dockerfile`, `agent/entrypoint.sh`: slim base, tmux, git, python3, node, a normal user, no root |
| One file per CLI | `agent/clis/<name>.json`: `install`, `launch`, `ready`, `busy`, `submit`, `env` (names only) |
| Bridge | `agent/bridge.py`: Python standard library only, port 18797, inside the compose network only |
| Mouth | `agent/say`: `say <turn> "text"`, `say <turn> --done`. The only way words reach the voice. Works for every CLI that can run a shell command |
| Instructions | `agent/AGENT.md`: short, neutral, put in front of the CLI under the file name it reads (`CLAUDE.md`, `AGENTS.md`) |
| Skills | `agent/skills/`: mounted read-only at `/usr/local/share/agent/skills`; `agent/entrypoint.sh` links every skill folder into the CLI's `skills_dir` from `agent/clis/<name>.json` (`${HOME}/.claude/skills` for Claude Code), never over an existing folder. A CLI without `skills_dir` still finds them from `AGENT.md` |
| App side | `plugins/tmux-agent/{plugin.json,gateway.py}`: subclass of `GatewayBase`, imports nothing from another gateway |

## Settings (`.env`)

Set `AGENT_CLI` before building. Compose passes it to both the build and the running agent.
An unknown name stops the build.

- `claude` (default) installs Claude Code. Configure `AGENT_MODEL_URL`, `AGENT_MODEL_KEY` and `AGENT_MODEL` for
  an Anthropic-compatible provider.
- `codex` installs Codex 0.179.0. Leave the provider URL and key empty. Clear any previous model name or set
  `AGENT_MODEL` to a supported model. It becomes a single `--model` argument. Codex reads `/workspace/AGENTS.md`
  and discovers linked skills under `$HOME/.agents/skills`.
- `custom` installs neither program. Supply the executable in your own image, set `AGENT_COMMAND`, and adapt
  `agent/clis/custom.json` to its prompts. It must read turn files and invoke `say`.

In the attached agent terminal, choose device sign-in if available and follow the instructions there.
Never enter a sign-in code into the app or its settings. Codex manages its login inside the agent container.
Recreating that container may require signing in again. Review workspace trust and command approvals in
the terminal, including any request for local bridge access. Detach with Ctrl+B then D.
See the [Codex authentication guide](https://developers.openai.com/codex/auth/).

`AGENT_API_KEY` is the one OpenVoiceUI credential the agent receives: when sign-in is on, the agent sends it
as `X-Agent-Key` to make canvas pages, uploads, music and faces; it never permits admin paths. It is optional
and only needed when sign-in is on. It is the same `.env` entry the app uses, passed to the agent by the
compose file as a reference, never written as a literal.

A person may instead sign in inside the terminal with their own subscription (`docker compose exec agent tmux attach`).
The bridge checks the visible terminal against the selected descriptor in memory. It returns status only,
without terminal text. The app does not read or store Codex login files.

## Bridge

Every call needs `Authorization: Bearer <token>`. The token is made at first start (32 random bytes) and shared through a
volume only the two containers mount. A missing or wrong token is 401, compared in constant time.

* `POST /turn {turn, text, speaker, session}` -> SSE: `accepted`, `say {text}`, `done`, `error {why}`.
* `POST /interrupt {turn}`: the person speaks over the answer. Late words for that turn are not sent to the mouth.
* `POST /detach {turn}`: the app stops waiting, the agent keeps the words. The answer comes by push.
* `GET /push?wait=25` and `POST /push-ack {id, delivered}`: results that arrive after the turn. Not acknowledged = offered again.
* `GET /health`: `{cli, session, state}` with `starting | ready | busy | needs_login | waiting_for_person | down`, read from tmux now, never remembered.

One turn at a time goes into the terminal. More turns wait in order, and their words are never lost across a bridge restart
(written to disk before `accepted`).

An unfamiliar screen after startup yields `waiting_for_person`. The active gateway check on the admin
page says “this program's screen is not known”. No prompt is submitted while the screen is unknown.
Only `say` supplies speech. Terminal output, login prompts and health errors never become speech.

### Typing into the terminal

Text is data. It is written to a turn file and only one short fixed line with the turn number and that file's path is
typed, with `tmux send-keys -l` and a list of arguments, never through a shell. The turn number is made by the bridge.
Control characters are taken out of the text. The bridge looks whether the line was taken; if it is still in the input box
it presses submit again, at most 3 times, then `error`.

## Rules

* No sentence is ever spoken that the agent did not say. Down, late or empty = nothing spoken and an honest error on screen.
* The agent container has no docker socket, no host folder and no app secrets other than `AGENT_API_KEY`
  (pages, uploads, music, faces; never admin). It shares only the page, upload, transcript and music volumes
  with the app, plus the bundled `agent/skills/` folder read-only.
* Everything a browser needs to know about the agent (name, state, model) is read from `/health`, never written in the app.

## Verification

`tests/fakes/codex_screens.json` records Codex 0.179.0 in a 100×24 terminal with an isolated home.
The sign-in screen used no credentials. A local simulated Responses provider streamed a 36-row answer
through the real CLI. `tests/test_codex_cli.py` replays idle, working, sign-in, three streaming frames and
completion against both descriptors. Installer selection and launch arguments use stub commands.
A signed-in Codex question and spoken answer inside Docker remain unverified.

Tests with a **fake CLI** (a 30 line script in `tests/fakes/`) inside a real tmux, no network and no key:
a normal turn; two turns at once; interrupt; detach then push; bridge restarted with a waiting turn; CLI killed in the middle
(`down`, nothing spoken); wrong token; text with quotes, newlines, `$(...)`, backticks, escape characters and 200,000 letters
arrives unchanged and runs nothing; the same tests pass with a second fake CLI that has another prompt.
