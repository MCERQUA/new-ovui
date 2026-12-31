# Choosing a connector package

**Use Authlib for OAuth sign-ins.** Its Python client runs inside the existing Flask server.
The vault keeps each account's tokens locally and handles renewal without another service.

OpenVoiceUI already exposes tools through an [internal Model Context Protocol (MCP) endpoint](../../app/connect/mcp_connectors.py).
MCP standardizes how an agent finds and calls tools. Each tool still needs permission to use the
underlying app. For example, signing in to an MCP server alone cannot grant access to a calendar.

## Options

Published prices in USD, checked December 2026. Budget separately for hosting, maintenance and
provider API fees. Vendor catalog totals say little about which actions work in a given account.

| Package | Coverage and sign-in | License and hosting | Cost |
| --- | --- | --- | --- |
| [Authlib](https://docs.authlib.org/en/latest/oauth2/client/web/flask.html) | OAuth and OpenID Connect for Flask. Handles redirects and token exchange. The application saves refreshed tokens. | [BSD-3-Clause](https://github.com/authlib/authlib/blob/main/authlib/__init__.py). Runs in the app. | No library fee. Budget engineering time per provider. |
| [Official MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) | Builds tool servers and clients. Its OAuth client can refresh tokens for an MCP server. Provider integrations remain separate. | [MIT](https://github.com/modelcontextprotocol/python-sdk/blob/main/LICENSE). Runs locally or over HTTP. | No SDK fee. Remote tools may charge separately. |
| [Nango](https://nango.dev/pricing) | Managed authorization, token refresh, proxy requests and syncs. The cloud catalog advertises authentication for 1,800+ APIs and MCP servers. | [Elastic License 2.0](https://github.com/NangoHQ/nango/blob/master/LICENSE) for the repository. [Free self-hosting](https://www.nango.dev/docs/guides/platform/self-hosting/self-hosting) covers auth and proxy only. | Cloud has a limited free tier. Paid usage starts at $50/month including $50 in credits. Full self-hosting requires an enterprise quote. |
| [Activepieces](https://www.activepieces.com/pricing) | Workflow builder with triggers and actions. [Connections](https://github.com/activepieces/activepieces/blob/main/brain/knowledge/connections-auth/app-connections.md) support API keys and OAuth refresh. | [MIT core with separate enterprise terms](https://github.com/activepieces/activepieces/blob/main/LICENSE). Cloud or self-hosted. | Free community core. The vendor's embedded builder starts at $36,000/year. |

## What would change the choice?

Choose the MCP SDK if the task is to call an external MCP server. Consider Activepieces if users
need to build multistep workflows themselves. For managed sign-in, check who holds tokens and
whether the license permits the proposed deployment before adopting a hosted service.

## Enable Authlib for connectors

Install the updated `requirements.txt` or rebuild the app image. Set `CONNECTORS_AUTHLIB=1`
in the server environment and restart the app. Only the exact value `1` enables the switch.
To return to the original client, set it to `0` and restart. The vault format stays the same.

The built-in GitHub connector uses Authlib for the authorization URL, code exchange and
token refresh. The operator still needs to [register the provider](../features/one-click-connectors.md).
State checks, relay handling, account policy, storage and disconnect stay with the app.
Each request uses a new session. A failed exchange ends the attempt.

An operator-supplied `google_calendar` entry also qualifies if it uses provider `google`
and only `https://www.googleapis.com/auth/calendar.events.readonly`. Both profiles require
PKCE and form-based client authentication. Other profiles use the original client.
This switch adds no directory listing, permissions or Calendar actions.

Run `python3 -m pytest -q tests/test_connector_authlib.py` to check both clients through the
vault routes with simulated responses. The [offline trial](../../tests/calendar_trial/README.md)
also checks event reads and revocation. Neither check requires a live account.
