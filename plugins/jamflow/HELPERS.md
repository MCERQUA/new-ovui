# The board of helpers (JamFlow)

One screen shows every helper that works in the background: what it does, whether it is awake, when it last did something, and what it needs.
After an install they are all there. Most are **asleep** until the person connects what they need or switches them on.

It is the same JamFlow as on the running system: same look, same movement, same way to use it. Only the content is different: it starts with
the few nodes below, and each installed plugin brings its own. So the program is taken over as it is; the list of our own nodes, our
machines, names and records are never copied. A picture of both side by side is the test.

## A helper

Comes from a plugin (`plugin.json`, `helpers`) or is added by the person:

    id, name, what it does in one line
    needs      connections or keys, for example `mail`
    when       a time, an event, or by hand
    model      default / local / a named one / none
    limits     most runs a day, most time a run
    writes     where its result goes

States, always measured: `not built` (there is no program behind it yet), `asleep` (says what is missing), `awake`, `working`, `failed` (with the reason), `switched off`.
The light is on only while a run is really going, from the run log. A helper that should have run and did not shows as `late`, not as fine.
In JamFlow, open **Map** and select **Reminders and promises** or **Reflection of the day**.
Use **Automatic runs** in the inspector to enable the schedule or stop future runs. Turning it off keeps the
helper's data. Turning it on does not start a manual run. Check the status below the switch for missing
requirements or a failed run. A schedule can be on while Reflection waits for a time zone.

## In the box

| Helper | Needs | At first |
|---|---|---|
| Backup of the workspace | the storage folder | awake |
| Knowledge check (old pages, dead links, facts without a source) | nothing, no model | awake |
| Knowledge daily check (writes knowledge/to-do.md) | nothing, no model | asleep |
| Reminders and promises | nothing | asleep |
| Reflection of the day | a model and the timezone in day-reflection.json | asleep |
| Learning from corrections | a model | not built yet |
| Check mail | a mailbox | not built yet |
| Check text messages | a number | not built yet |
| Bookkeeper | receipts or an account | not built yet |
| Website and SEO watch | a website, the SEO plugin | not built yet |
| Own helper | what the person says | made by "Add a helper" |

## Reminders and promises

The helper `reminders` reads `reminders.jsonl` in the workspace folder
(`WORKSPACE_DIR`, by default `runtime/workspace/`). The agent program can write the same file. One reminder per
line, each a JSON object:

    {"id": "dentist", "text": "Call the dentist", "due": "2026-12-30T09:00", "tz": "Europe/Amsterdam", "status": "open"}

- `"id"`: unique name of the reminder; used together with `"due"` to remember that it was noticed, so a reminder moved to a new time is noticed again once.
- `"text"`: what to show the owner.
- `"due"`: local date and time, without an offset.
- `"tz"`: time zone name (IANA, for example `Europe/Amsterdam`); summer and winter clock changes are followed.
- `"status"`: `"open"` (default), `"done"` or `"cancelled"`. Done and cancelled reminders give no notice.

When the time is due, an open reminder is put in front of the owner exactly once through the notice list, also
across a restart and after the app was off for a night; in the latter case it is noticed once and marked late
(`Late reminder: ...`). What was sent is kept in `runtime/jamflow/reminders-state.json`, saved after each
notice. A line that cannot be read (not JSON, or missing `"id"`, `"text"`, `"due"` or `"tz"`, or an unknown
time zone) is reported as **unreadable** with its line number on the helper's node, never dropped silently;
the other lines still work. If `reminders-state.json` exists but cannot be read, nothing is sent and the run
is not ok, naming the file. Reminders may show up to 50 notices a day; any held back by the notice limit are
counted in the run line and the run is not ok. The owner sees the notice list on the Overview page, newest
first, with the time in their own time zone.

## Reflection of the day

The helper `day-reflection` is asleep by default and runs once a day, after the person's own day has ended. The day is
their local day, taken from `timezone` in `runtime/jamflow/day-reflection.json` (an IANA name, for example
`Europe/Amsterdam`); the machine's own time zone is never guessed. Without that setting the helper stays asleep and says
exactly what is missing, naming the file.

On first start without a checkpoint it handles yesterday only. After downtime it resumes with
the earliest unfinished date. A failed day waits at least an hour before the next scheduled attempt.
The helper checks timestamps across server folders against the person's two local midnights.

The bridge uses a separate tool-free Claude CLI request for each part of a long transcript.
Other adapters fail closed. The helper validates the returned JSON, stages the complete result,
then appends it to `notes/YYYY/MM-DD.md` under lock. It saves dated, sourced quotations in
`knowledge/pages`. The model cannot choose paths or edit notes. Links are refused and unreadable
transcripts cause a retry; one left damaged for a day is named in the note and skipped. An empty day makes no model request.

To switch it on, set
the `timezone` in `runtime/jamflow/day-reflection.json`, connect the agent bridge, then select **Reflection of the day** on the map
and turn on **Automatic runs**.

## Learning that is allowed to stay

A lesson has: what happened, the person's own words, what to do next time, and a check that can fail. It is used on trial, counted when it
helped or did not, and goes away when it does not help. A reflection writes proposals; it never changes the agent's rules by itself.
The person sees the lessons and can delete one. Before building these two helpers, the experience from the running systems is
gone through and only what measurably worked is taken over.

## Model choice

Each helper names a kind of work, not a maker. The person chooses per helper: the main agent, a model on their own machine (any
OpenAI compatible address), another provider with their own key, or off. If the chosen model does not answer, the helper says so; it
does not quietly take a paid one.
