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
Switching off takes effect at once and keeps its data. Nothing wakes by itself because of an update.

## In the box

| Helper | Needs | At first |
|---|---|---|
| Backup of the workspace | the storage folder | awake |
| Knowledge check (old pages, dead links, facts without a source) | nothing, no model | awake |
| Reminders and promises | nothing | not built yet |
| Reflection of the day | a model | not built yet |
| Learning from corrections | a model | not built yet |
| Check mail | a mailbox | not built yet |
| Check text messages | a number | not built yet |
| Bookkeeper | receipts or an account | not built yet |
| Website and SEO watch | a website, the SEO plugin | not built yet |
| Own helper | what the person says | made by "Add a helper" |

## Learning that is allowed to stay

A lesson has: what happened, the person's own words, what to do next time, and a check that can fail. It is used on trial, counted when it
helped or did not, and goes away when it does not help. A reflection writes proposals; it never changes the agent's rules by itself.
The person sees the lessons and can delete one. Before building these two helpers, the experience from the running systems is
gone through and only what measurably worked is taken over.

## Model choice

Each helper names a kind of work, not a maker. The person chooses per helper: the main agent, a model on their own machine (any
OpenAI compatible address), another provider with their own key, or off. If the chosen model does not answer, the helper says so; it
does not quietly take a paid one.
