# How this application is put together

One sentence: a small core that lets a person talk to an agent and see its pages; everything else is a plugin.

## The front page of the repository

```
app/          the server: one Python package
web/          the screen
agent/        the agent in tmux: container, bridge, skills
plugins/      everything optional, one folder each
install/      ways to install that are not "docker compose up"
pinokio/      the scripts of the Pinokio launcher; Pinokio itself looks for a folder of this name
tools/        programs for developers
docs/  tests/  .github/
compose.yml  Dockerfile  requirements.txt  .env.example  README.md  LICENSE
```

Nothing else lies on the front page. A new file there needs a reason in this document.

## app/

| Folder | Job | May use |
|---|---|---|
| `app/main.py`, `app/factory.py` | start the server, switch the parts on | all of app |
| `app/talk/` | a turn: hear, ask the agent, speak; the plug for agents and voices | files, people, keys, connect |
| `app/pages/` | the pages the agent makes, their versions, styles and faces | files, people |
| `app/people/` | sign-in, profiles, first start | keys, files |
| `app/keys/` | the locked place for keys | files |
| `app/connect/` | connectors and MCP | keys, people |
| `app/plugins/` | find, load, switch on and off | files, people |
| `app/files/` | every read and write on disk; the storage choice | nothing |
| `app/safety/` | limits, headers, what may stand in a log | nothing |
| `app/admin/` | the admin page's server part, health, updates | all of app |

## A plugin

```
plugins/<name>/
  plugin.json   name, what it needs, what it adds
  README.md     what it does, in ten lines
  server/       its own routes (optional)
  web/  pages/  its screen parts and pages (optional)
  skill/        what the agent learns when it is installed (optional)
  tests/        its own tests
```

## Rules a test checks

1. `app/` and `web/` never name a plugin. A plugin may use `app/`. A plugin uses another plugin only if its `plugin.json` says so.
2. With an empty `plugins/` folder except one agent, the app starts and a person can talk to it.
3. No code file over 800 lines. What is longer today is listed with its length in `tools/structure/too-long.txt`; a number there may only go down.
4. No name, address, account or path of any one person's installation.
5. One way to do a thing: one file store, one place for keys, one health answer.
6. Every folder of `app/` has a README of a few lines: its job, its door (the functions others may call).

## How we get there

`tools/structure/moves.tsv` gives every file of the starting copy its place ("-" = it stays behind, on the branch `starting-copy`). `check.py` fails when a file has no place, `ties.py` lists where the core still leans on a plugin.

1. **Cut the ties** in the old layout, one plugin at a time, tests green after each: OpenClaw, music, images, business, social, the rest. The core asks the plugin loader; it never imports.
2. **Build the clean tree**: `tools/structure/build.py` writes it from the moves into an empty folder, with the imports and paths rewritten, and runs all tests there. It can run as often as needed; nothing is moved by hand.
3. **Switch**: when all tests pass in the clean tree, it becomes `main`.
4. **Split the long files** (`app.js`, `conversation.py`, `canvas.py`, `vault.py`, `admin`), one per change.
