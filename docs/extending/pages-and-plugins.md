# Which page belongs where

Every screen that ships, and what it comes with. A page is one HTML file. It is one of three things:

- **App page**: part of the app, in `web/start/`. The app is not complete without it.
- **Simple plugin**: a page and nothing else. It uses what the app already offers.
- **Plugin with a server part**: a page plus its own routes, live connection, settings or keys. Until its settings are filled in, it says so.

How to make one: [building canvas pages](building-canvas-pages.md) and [plugin system](plugin-system.md).

## App pages

| Page | File |
|---|---|
| Desktop | `web/start/desktop.html` |
| File Explorer | `web/start/file-explorer.html` |
| Canvas Styles | `web/start/canvas-styles.html` |
| Icon Library | `web/start/icon-library.html` |
| Voice Cloning Studio | `web/start/voice-studio.html` |

## Simple plugins

| Page | File |
|---|---|
| MidiViz | `plugins/midiviz/pages/midiviz.html` |
| Website Creator | `plugins/websites/pages/website-setup.html` |

## Plugins with a server part

| Page | File |
|---|---|
| Booking | `plugins/booking/pages/booking.html` |
| Booking Setup | `plugins/booking/pages/booking-setup.html` |
| Calendar Setup | `plugins/booking/pages/cal-setup.html` |
| Co-Browsing | `plugins/browser/pages/browse-viewer.html` |
| Business hub | `plugins/business/hub/index.html` |
| Camera Capture | `plugins/capture/pages/camera-capture.html` |
| Site Capture | `plugins/capture/pages/site-capture.html` |
| Job Albums | `plugins/capture/pages/job-albums.html` |
| Import Conversations | `plugins/chatgpt-import/pages/chatgpt-import.html` |
| AI Image Studio | `plugins/images/pages/ai-image-creator.html` |
| Upload Center | `plugins/images/pages/bulk-image-uploader.html` |
| Design Template Gallery | `plugins/images/pages/design-templates.html` |
| Grid Creator | `plugins/images/pages/grid-creator.html` |
| Image Splitter | `plugins/images/pages/image-splitter.html` |
| [JamFlow board](../features/jamflow-builder.md) | `plugins/jamflow/ui/index.html` |
| Interactive Map | `plugins/maps/pages/interactive-map.html` |
| Audio Clip Creator | `plugins/music/pages/audio-clip-creator.html` |
| Beat Game | `plugins/music/pages/beat-game.html` |
| Dance Stage | `plugins/music/pages/dance-stage.html` |
| DJ Booth | `plugins/music/pages/dj-booth.html` |
| Sing Along | `plugins/music/pages/sing-along.html` |
| SEO Dashboard | `plugins/seo-platform/pages/seo-platform.html` |
| SEO Settings | `plugins/seo-platform/pages/seo-settings.html` |
| Post Feed | `plugins/social/pages/post-feed.html` |
| Post review | `plugins/social/web/review.html` |
| Terminal | `plugins/terminal/pages/terminal.html` |
| CRM | `plugins/twenty-crm/pages/crm.html` |
| CRM Setup | `plugins/twenty-crm/pages/crm-setup.html` |

The business hub also has a pack for insurance certificates, seven pages in
`plugins/business/schemas/packs/risk-transfer/pages/`. They appear only when that pack is switched on.

The Hermes and Animated Characters plugins fetch their pages from the plugin catalog when you install them.

A test (`tests/test_pages_doc.py`) keeps this list true: a new page without a line here fails.
