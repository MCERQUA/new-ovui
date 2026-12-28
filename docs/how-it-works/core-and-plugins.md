# Core and plugins

The core stays small. Everything else is a plugin that can be switched on, off, added and taken away without touching the core.

**Core:** talking (listen, speak, one conversation), the screen with pages, files and storage, sign-in, settings and keys, the plug
for the agent, the plugin system itself.

**Plugins that come in the box, switched on:** SEO dashboard, CRM, business hub (leads, tickets, schedule), bookings, quoting,
music and songs, pictures, connectors. **In the box, off:** video, games, 3D, the other agent programs, extra voices.
The first start looks complete; a person who wants less switches things off.

## What a plugin is

One folder with `plugin.json`. It may bring: routes, pages, a menu entry, an admin screen, tools and a short instruction for the
agent, a voice or speech service, an agent program, its own tables, its own settings and the names of the keys it needs.

* The core never names a plugin. Menus, admin screens, health and the agent's tool list are built from what is installed and on.
* A plugin uses the core through its documented helpers (`app/files/` for paths and safe I/O, `app/plugins/plugins.py` for hooks, `app/talk/gateways/base.py` for gateways), never through the core's inner files. Plugins
  talk to each other only through events and that interface, and say in `plugin.json` what they need.
* Off means off: no route, no menu entry, no line in the agent's instructions, no background work. Its data stays.
* A plugin that breaks is switched off with a message; the app starts without it.
* An update of the app never adds a page or plugin to a place that is in use. It offers it.

## The test that keeps it true

1. The app starts and passes the core tests with the `plugins/` folder empty.
2. It passes with each plugin alone, and with all of them.
3. A search over the core for any plugin's id finds nothing.

## Order

First take the built-in agent program out (`docs/how-it-works/agent-in-tmux.md`), then the plugin interface with one existing plugin moved onto it
(SEO dashboard, already a plugin), then one part a time out of the core: CRM and business hub, bookings and quoting, music, pictures, connectors.
Each step is one pull request, and nothing a person sees changes.

## What a plugin is (decided 28 December 2026)

Everything that is a system or a page is a plugin. Three sizes, one way to install:

1. **Page**: one page, nothing behind it.
2. **Page with its own data**: a page that stores or reads something through the app's common storage.
3. **System**: pages plus what they need to run: routes, a background helper, a database, a container.

The plugin says itself what it needs; the install sets all of it up, and taking it out stops all of it and keeps the data.
Nobody has to set up a second thing by hand for a plugin to work.

The install asks one question: **bare** (talk, agent, nothing else), **the usual set**, or **everything**. The choice can be changed at any
time in the store. Two tests hold this in place: the bare install starts and answers with no plugin at all, and the full install starts with all of them.
