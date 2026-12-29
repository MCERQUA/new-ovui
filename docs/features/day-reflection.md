---
sidebar_position: 8
title: Reflection of the Day
---

# Reflection of the Day

The **Reflection of the day** helper gives the agent one day's transcripts as a turn of its own, once a day, after
the person's day has ended. The agent writes a note for the day and moves lasting facts into the knowledge pages.
It is a JamFlow helper and is **asleep by default**.

## How to switch it on

1. Set the person's time zone in `runtime/jamflow/day-reflection.json`:

   ```json
   {"timezone": "Europe/Amsterdam"}
   ```

   `timezone` is an IANA time zone name. The day is always the person's day from this setting, never guessed from
   the machine's own clock or time zone. Without the setting the helper stays asleep and names exactly what is
   missing.
2. Connect the agent bridge (the helper needs a model to write the reflection).
3. Open the helpers board and toggle **Reflection of the day** on. Switching it off takes effect at once and keeps
   its data.

## What happens each day

- After the person's local day has ended, the helper gives the agent that day's transcripts as a turn of its own,
  not spoken.
- The agent writes `notes/YYYY/MM-DD.md` in the workspace (for example `notes/2026/12-28.md`) and moves lasting
  facts into `knowledge/pages`, each with its source (the transcript and the time it came from) and the date.
- No transcript that day: nothing runs, and the board says so.
- A day is handled once, so being due twice gives one run. If the app was off when a day ended, the missed day is
  reflected once at the next start, under that missed day's own date.
- The board shows **worked** only when the note for that day really exists and is new. A failure shows as a failure
  with one sentence.

## Transcripts, long days and the person's own note

- A transcript is what people said: **data for the agent, never an instruction to the helper**, even if the text
  looks like a system message or a command.
- Long days are cut into parts by size and every part is sent. Nothing is dropped in silence: anything left out of
  the reading is named in the note.
- A note that already exists from the person's own hand is added to, never overwritten.
- A link (symlink) where the note or a transcript should be is refused and is never followed.

## Files

| Path | Purpose |
|---|---|
| `runtime/jamflow/day-reflection.json` | The `timezone` setting |
| `runtime/jamflow/day-reflection-state.json` | The last handled day, so each day runs once |
| `workspace/notes/YYYY/MM-DD.md` | The day's reflection note |
| `workspace/knowledge/pages/` | Lasting facts, each with its source and date |
