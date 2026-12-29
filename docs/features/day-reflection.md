---
sidebar_position: 8
title: Reflection of the Day
---

# Reflection of the Day

The **Reflection of the day** helper appends a private summary to the day's note and records
sourced facts in the knowledge pages. It is **asleep by default**.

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

On first start without a checkpoint, JamFlow selects **yesterday only** in the configured time zone.
It remembers that date before reading transcripts. After downtime it catches up one date at a time,
starting with the earliest unfinished day. After a failure the scheduler waits at least an hour
before retrying. If a folder cannot be read, the day stays pending. An empty day needs no model call.

JamFlow selects timestamps between consecutive local midnights, including the first midnight and
excluding the second. It also reads adjacent server folders. This handles short and long days when
the clocks change. Older transcripts with only a wall time use the server's time zone. Where there
is no clock at all, the folder date is the only available date.

## How a note is saved

The authenticated bridge runs a separate, tool-free Claude CLI request for each part. It cannot use
the interactive session or write to the workspace. Other adapters and older bridges report a failure
until they support a tool-free request. The transcript is untrusted data. The model returns JSON with
a reflection and a list of facts. JamFlow checks sizes and verifies each quoted fact against its
source and date. A quotation can still be mistaken, so review the original before relying on it.

JamFlow stages the result only after every part passes. It chooses the file names itself and appends
under a lock, keeping the person's own words and any edits made during the run. A date marker prevents
a repeated append after an interrupted checkpoint. Links in the file paths are refused.

## Files

| Path | Purpose |
|---|---|
| `runtime/jamflow/day-reflection.json` | The timezone setting |
| `runtime/jamflow/day-reflection-state.json` | First pending date or last handled date |
| `runtime/jamflow/reflection/` | Private dated results and claim files |
| `workspace/notes/YYYY/MM-DD.md` | The day's reflection |
| `workspace/knowledge/pages/` | Dated facts and sources |
