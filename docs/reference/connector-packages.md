# Choosing a connector package

**Evaluate Authlib first for new provider sign-ins.** Its Flask client fits the existing Python
server and lets the operator keep tokens in the [local vault](../features/one-click-connectors.md).
Each provider still needs an app registration, scopes, API calls and tests. If maintaining those
integrations becomes the main expense, compare the same providers against Nango before adding a service.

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

For a first Authlib trial, use one read-only calendar connection and two test accounts. Check
consent, token renewal, a denied request, account isolation and revocation. Keep the directory
entry unavailable until the supported action works and disconnect stops access. This comparison
adds no dependency or service.
