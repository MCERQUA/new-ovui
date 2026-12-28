# The agent's workspace

One folder, the same for every agent program. The setup makes it once; after that it belongs to the person and is never overwritten.

    workspace/
      START.md          read first, every time: what is where, in under 60 lines. CLAUDE.md or AGENTS.md (the name the agent program reads) holds how to speak, and points here
      agent/            WHO-I-AM.md (name, voice, manner)  HOW-I-WORK.md (rules)  TOOLS.md (what I can use, one line each)
      person/           ABOUT.md (who they are, how they like things)  PEOPLE.md
      knowledge/        a wiki the agent keeps, see below
      projects/<name>/  README.md (goal, state, next step) and the project's files
      notes/YYYY/MM-DD.md   what happened that day, written as it happens
      work/             in progress now; empty when nothing is
      archive/          put away, never read unless asked
      files -> uploads, songs, pictures, pages (the storage folders)

Nothing else at the top. A file that fits nowhere goes to `work/`. No copies with dates in the name: the folder is under git, and
the app saves a version after each change.

The app and the agent container share this folder (`agent-workspace` in `compose.yml`), so what one writes the other sees.

## Knowledge: an LLM wiki

    knowledge/
      RULES.md     how pages are written (one page)
      index.md     every page: link, one line, when it was last checked. The agent opens this first and then only the page it needs
      log.md       what was added or changed, newest last
      sources/     what facts came from, unchanged (documents, transcripts, web pages with address and date)
      pages/       one subject a page: company, products, prices, places, people, how-to

A page starts with `about`, `sources`, `checked` (date), `sure` (yes, likely, guess), links to others as `[[page]]`, and says one thing once.

Three jobs, and the third is the one that matters: **take in** (a new source updates the pages it touches, the index and the log),
**answer** (index, then page, with where it came from) and **check**. The check is a small program without a model, run every
day: pages not looked at for too long, dead links, pages missing in the index, facts without a source, two pages about the same
subject. It writes a short list the agent works off, and the app shows whether the check ran. In an earlier trial the layout was
fine and the pages went stale; a knowledge folder without the check is not finished.

## What the agent is given at the start

`START.md`, `agent/`, `person/ABOUT.md` and `knowledge/index.md`: together at most 25,000 characters, measured by the check. Everything else is opened when needed.

## Moving an existing workspace in

A script reads an older workspace, shows what would go where, copies (never moves), and lists what it could not place.
