# One-click connectors

Admin → **Connectors** is a card per outside service with one **Connect** button (OAuth). The client signs in with the service and approves access. Nobody finds or pastes a key. Admin → **Connections**, the key-pasting list, stays as the fallback.

## What is built in

| Connector id | Service | What connecting does | Env for the platform app |
|---|---|---|---|
| `supabase_connect` | Supabase | lists the orgs and projects the user granted; the user picks the project their app uses; fills the existing `supabase` credential (`url`, `anon_key`, `service_role_key`) from the Management API | `SUPABASE_OAUTH_CLIENT_ID` / `_SECRET` |
| `github` | GitHub | stores a token with `repo read:user` for a builder | `GITHUB_OAUTH_CLIENT_ID` / `_SECRET` |
| `netlify_connect` | Netlify | stores a token for sites, deploys and env vars (Netlify has no scopes) | `NETLIFY_OAUTH_CLIENT_ID` / `_SECRET` |

The entries live in `app/config/connectors-catalog.json` and are merged under the operator's `platform-credentials.json`, which wins on any id it also defines. Each card stays disabled ("Not available yet") until both env vars for its provider are set. The existing OAuth entries (Google, Facebook, Instagram, QuickBooks) show up in the same view.

## Supabase flow

1. **Connect**: authorize at `https://api.supabase.com/v1/oauth/authorize` with PKCE S256. No `scope` parameter is sent, because Supabase scopes are set on the app itself.
2. **Callback**: exchange at `POST https://api.supabase.com/v1/oauth/token`. The body is form-encoded, the client id and secret go in an **HTTP Basic** header, and the PKCE `code_verifier` is included. Refresh uses the same endpoint with `grant_type=refresh_token`.
3. **Picker**: `GET /v1/organizations`, `GET /v1/projects` (plus `GET /v1/profile` for the email, best effort). If the currently saved Project URL points to a project outside the connected org, the picker says so in plain words. That is the "another account owns your app's project" case.
4. **Fill**: `GET /v1/projects/{ref}/api-keys?reveal=true`. The legacy `anon` + `service_role` JWT keys are used first. If the project rejects them, the new `sb_publishable_` + `sb_secret_` keys are used. The keys are validated (below) before saving, and the save goes through `set_credential`, so they sync to `.openclaw.env` and openclaw restarts exactly as with a paste.
5. **Disconnect**: the refresh token is revoked with `POST /v1/oauth/revoke`, then the token file is moved aside to `.revoked`. It is never deleted. The filled project keys stay saved.

Docs: [Supabase OAuth integration guide](https://supabase.com/docs/guides/integrations/build-a-supabase-oauth-integration), [OAuth scopes](https://supabase.com/docs/guides/integrations/build-a-supabase-oauth-integration/oauth-scopes), [Management API spec](https://api.supabase.com/api/v1-json).

## Validate before save (paste path)

Every save of the `supabase` credential is checked against the project in box 1. The check has three verdicts, never two:

| Check | Verdict |
|---|---|
| legacy JWT key whose `ref` differs from the URL's project ref | **fail**, offline, names both projects |
| secret key in the anon box, or publishable key in the service box | **fail**, offline |
| expired JWT | **fail** |
| service key: `GET <url>/rest/v1/` with `apikey` → 200 | **pass** |
| anon key: `GET <url>/auth/v1/settings` with `apikey` → 200 | **pass** |
| 401/403 with "Invalid API key" | **fail**: "different project, or deleted/rotated" |
| unreachable, timeout, 5xx/540, anything else | **cannot_tell**, saved but marked unverified |

A **fail** is not saved. The response is 422 and the UI offers "Save anyway". Every verdict is stored next to the values, together with a fingerprint of those values. The card shows *Working* / *Rejected by provider* / *Saved, not verified* / *Saved, not checked yet*, and never plain "Connected", for a credential that has a validator. A verdict whose fingerprint no longer matches the saved values counts as unchecked. The **Test** button runs the same check.

## Redirect URIs: the relay

Each tenant has its own domain, and not every provider will take one redirect URI per tenant:

| Provider | Callback URLs per app (measured in their docs, 2026-09-27) |
|---|---|
| Supabase | several (dashboard form "Add URL"), https only. Supabase's own docs recommend a state-based relay for dynamic URLs |
| GitHub OAuth App | up to 10. Optional subdomain wildcard matching, which GitHub warns against |
| Netlify | one "Redirect URI" field |

Entries with `oauth.redirect: "relay"` therefore use ONE platform callback when `OAUTH_RELAY_BASE_URL` is set:

```
<OAUTH_RELAY_BASE_URL>/api/vault/oauth/relay/<provider>
```

The relay is public, like the callback, and serves GET only. It reads the tenant domain `d` from `state`, checks it against `OAUTH_RELAY_ALLOWED_DOMAINS` (`.example.com` = any subdomain, and an empty list refuses everything), and sends a 302 to `https://<d>/api/vault/oauth/callback/<provider>` with `code` and `state` untouched. It reads no vault and exchanges nothing. The tenant callback still verifies its own single-use state nonce (F-6). The PKCE verifier never leaves the tenant, so a code delivered to the wrong place cannot be redeemed. The same `redirect_uri` is used at authorize and at exchange. When `OAUTH_RELAY_BASE_URL` is empty, the entry falls back to the per-tenant callback.

Both relay env vars must be identical on every instance, because they are read when the connect URL is built and again when the code is exchanged.

## Also fixed on the way

- Token refresh read only the legacy `platform-oauth.json`, so every env-configured provider (Google included) failed to refresh after its first access token expired. It now uses the same app-credential resolution as authorize/exchange.
- The expiry check refreshed only after the token had been dead for 60 s. It now refreshes 60 s before expiry.
- Tokens without `refresh_token` or `expires_in` (Netlify) read as disconnected. They no longer invent a 1 h expiry.
- GitHub's 200 + `{"error": ...}` token response is treated as a failure, and `Accept: application/json` is sent on every token request.

## Files

`app/connect/connectors.py` (Supabase client, validator, PKCE, relay) · `app/keys/vault.py` (catalog merge, OAuth plumbing, verdict storage) · `app/keys/vault_routes.py` (`/api/vault/connectors*`, `/api/vault/oauth/relay/<provider>`, validate-before-save) · `app/config/connectors-catalog.json` · `web/admin/index.html` (Connectors panel) · `tests/test_vault_connectors.py`.

## Search apps

The plus menu of the chat always has the Connectors part. Under **Logins and keys** it lists what the owner types in themselves (the same entries as Connections in `/admin`, without model and voice keys or keys the platform provides). A row opens a form; the values go to `PUT /api/vault/credentials/<id>` and saved values are not shown again. A saved entry reads "Saved", never "Connected"; an entry nothing reads says so. Where there is nothing to list, the part says that nothing can be connected yet.

Under **Add a connector**, choose **Browse connectors**. The first visit loads
`app/config/app-directory.json` through `GET /api/vault/apps`. Search checks names,
aliases and purposes across the full directory and allows for typos. Choose a category
and an availability filter to narrow the results. Each page shows up to 24 cards.

**Ready to connect** includes **Needs a key** and **Sign in**. Sign-in requires a configured
provider. Only an existing account reported as connected can show **Connected**.
Other entries show **Not available yet**. Open a card to see its details or request help.
The directory states below describe the detail view when there is no existing connector.

| `state` | Shown as | What can be pressed |
|---|---|---|
| `ready` | Ready to connect: own key, address, header and test call checked by hand | **Set it up**: the server saves the same draft an agent would (reads only), and the usual card, key page and test follow |
| `try` | You can try it with a key: steps read from the vendor's pages, not tried | the guided creation with the app's name |
| `signin` | Sign-in is being set up | **Tell me when it is ready** |
| `shared` | Nothing to connect | nothing |
| `no` | Not possible yet, with the other way where one was checked | nothing |
| `unchecked` | Not checked yet | **Let your agent find out** (guided creation) |

401 and 403 to the key test always count as "refused". A `ready` entry may name further codes in `connect.refused` (Cloudflare answers a short wrong key with 400); they count only for that entry's own test call.

The file is generated outside this repository and holds vendor facts in our own words only. `tests/test_app_directory.py` checks its shape, that every link is https on the vendor's own domain, that nothing else is in it, and that every `ready` entry passes `app/connect/connector_recipes.py`.

### Wishes, for whoever runs the installation

`vault/connector-wishes.json` in the account's own folder (mode 0600: whoever collects it runs as the same user as the server):

```json
{"version": 1, "wishes": [{"app": "jobber", "date": "2026-12-24", "kind": "wish"}]}
```

`app` is an `id` of the list. `kind` is `wish` ("Tell me when it is ready") or `worked` (a connector to that app passed its test **and** the owner left "may be offered to other users" ticked; unticking or removing takes it back). One entry per app and kind, the first date stays. No key, host, account or person is written. An app that is not in the list is not noted here; its recipe tells about it. Nothing collects these files yet.

Files: `app/pages/app_directory.py`, `app/pages/app_directory_routes.py`, `web/ui/connectors/FindApp.js`.

A saved entry has **Remove** (also on its row in `/admin`), which asks first and calls `DELETE /api/vault/credentials/<id>`. It takes the value out of the vault and out of `.env` / `.openclaw.env`, puts back what the file said before the first save, and restarts what a save restarts. Only a line that still holds what was saved is touched; keys the platform set and sign-ins (they have Disconnect) are refused. `removed: false` means something may still hold the value: an add-on, a settings folder the app cannot reach, or a file that could not be written (then the entry stays, to try again). Entries saved before this existed have no note of what stood in the file before, so their line is taken out without putting anything back.

Where the app cannot reach an env file (a hosted container sees only the vault) the vault keeps `not_removed`: `{<id>: {<consumer>: {since, told, names: {<ENV_NAME>: {sha, older?, before?}}}}}`. `sha`/`older` are SHA-256 fingerprints of what was saved, never a value; `before` is what the file said before the first save, only when known, and can itself be a secret, kept with the same protection as other vault values. The host is asked with `POST /key-not-removed/<tenant>` (id and consumer names only) and, after measuring that the running container no longer has the value, calls `services.vault.mark_removed`. Saving the login again takes the mark back.

## Connector icons

Browse orders the filtered cards by what the current account can do, with connected apps first,
then sign-in, key entry and unavailable apps. In each group the 60 editorial picks in
`FindApp.js` lead, followed by the remaining names alphabetically. Typed searches keep their
relevance order. A mark identifies an app or its provider. Only the status describes availability.

The menu uses a local sprite at `web/static/connector-icons.svg`. Brand and solid category paths
come from [Font Awesome Free 7.1.0](https://github.com/FortAwesome/Font-Awesome/tree/7.1.0/svgs)
by Fonticons, Inc. ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)).
The second brand block uses [Simple Icons 15.0.0](https://github.com/simple-icons/simple-icons/tree/15.0.0/icons)
([CC0 collection](https://github.com/simple-icons/simple-icons/blob/15.0.0/LICENSE.md)).
The sprite groups unchanged path data under local IDs and the menu sets colors for dark tiles.
[Individual brand rights](https://github.com/simple-icons/simple-icons/blob/15.0.0/DISCLAIMER.md) remain with their owners.
Check the exact service and brand guidance before adding a path. Register its color in
`DIRECTORY_MARKS` in `ConnectorsMenu.js`, or map a product to its parent in `PROVIDERS`.
Use a category when identity or permission is uncertain.

### Add a matching category icon

1. Pick a distinct, recognizable object from [Free Solid 7.1.0](https://github.com/FortAwesome/Font-Awesome/tree/7.1.0/svgs/solid).
   Choose one filled path that stays legible at the smallest menu size.
2. Copy only its original viewBox and path data to the Font Awesome block as
   `<symbol id="cat_example" viewBox="0 0 W H"><path d="…"/></symbol>`. Keep the attribution.
   Leave color, sizing and accessibility to the shared tile renderer.
3. Map the exact directory category name to that symbol in `CATEGORY_MARKS`.
   Each category uses its own shape in the same light blue. Unknown groups get the puzzle piece.
4. Run `node tests/js/connectors-plus-menu.test.js`, `node tests/js/find-app.test.js`
   and `python3 -m pytest -q tests/test_connectors_menu_browser.py -k directory` with Chromium installed.
   Check that the symbol draws without clipping and is distinct beside its nearest neighbor.

## Housecall Pro offline replay

Run `python3 -m pytest -q tests/test_housecall_replay.py` to replay synthetic
Get Jobs pages. The reader in `app/connect/housecall_replay.py` lists scheduled
and in-progress visits by local start date. It checks company and page coverage
and returns only job ID, start time with offset and status. It makes no network
requests. Live account access and directory readiness remain unchanged.
