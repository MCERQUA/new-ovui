# Connector comparison

[Filter the full table as CSV](connector-matrix.csv) · [Setup instructions and limitations](connector-coverage.md)

The first opportunity is to finish the sign-in paths for **Gmail, Google Calendar and
Google Drive**. Both public catalogs list them. In OpenVoiceUI, test one read operation
per service after consent, then verify that revoking access stops the operation.
Slack needs an access review before it can follow the same path.

## What we compared

| Source | Checked (UTC) | Scope |
| --- | --- | --- |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/claude.svg" width="20" alt=""> [Claude Marketplace](https://claude.com/marketplace/plugins) | 2026-12-31 | 1,187 remote connector listings. Excludes 132 local extensions and the separate plugin collection. |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/openai.svg" width="20" alt=""> [OpenAI ChatGPT Plugins](https://openai.com/business/plugins/) | 2026-12-31 | 219 unique listings in the public business catalog, including workflow bundles. Category repeats count once. |
| [OpenVoiceUI directory](../../app/config/app-directory.json) and [built-in connectors](../../app/config/connectors-catalog.json) | 2026-12-31 | All 365 directory entries, checked against built-in OAuth setup at [57931ce](https://github.com/MCERQUA/new-ovui/tree/57931ceed02b63438c55ca6dabd18b6a42627c42/app/config). The directory records its last update as 2026-12-23. |

The snapshot contains **1,510 rows**. Of the 365 local entries, 123 also appear in
at least one of these public lists. Across the two public catalogs, 132 rows have
listings on both platforms. Follow the links in each row to inspect the originals.

A dash means no matching entry in this snapshot. Features available elsewhere, such as
native integrations, private apps and custom MCP servers, can still exist. The OpenAI
column covers the business plugin catalog only. [ChatGPT app availability](https://help.openai.com/en/articles/11487775-connected-apps-in-chatgpt)
varies with account, region and workspace. A product match says nothing about equivalent permissions or actions.

## How to read the decisions

- **We have it** (25) means a setup route exists. Three have built-in OAuth, eight more
  have key setup, and 14 depend on the installation. Verify the account separately.
  The state column tracks the directory alone. For example, Supabase has [OAuth setup](one-click-connectors.md)
  while its key flow remains at `try`.
- **We should have it** (357) identifies backlog candidates. That includes the 334
  directory entries still needing sign-in, key verification or access research and
  23 proposed additions for common work such as presentations, meetings and billing.
- **Not needed** (1,128) is a prioritization recommendation for this release. It covers
  six blocked direct routes and 1,122 other listings outside the proposed scope.
  Reconsider them when a concrete workflow calls for one.

## Matching, marks and refresh

Match by product name and review aliases such as Teams and Microsoft Teams.
The CSV preserves the exact listing titles, links and directory IDs. Multiple links
on one row preserve alternate versions such as Salesforce beta and the retiring
QuickBooks connector. Suite and specialist products have their own rows. For example,
Microsoft 365 and Outlook Calendar are separate.

The 543 service images link to marks supplied through Claude Marketplace or
[Simple Icons](https://github.com/simple-icons/simple-icons) (versions 14.15.0 and
11.15.0). All trademarks belong to their owners. Rows without a verified public
image use the service name and available directory links. Remote images may change.
The application loads none of these images from this document.

For a refresh, review the remote records in Claude's connector directory and the
unique listing paths across OpenAI's business plugin categories. Update the CSV
and the dated totals together. Preserve alternate titles in link order, separated
by ` / `. Use public HTTPS image URLs only. Omit temporary or signed URLs.
Run `python3 tools/connector_matrix.py --write` and `python3 -m pytest -q tests/test_connector_matrix.py`.

<!-- Generated from connector-matrix.csv by tools/connector_matrix.py -->

## Available setup paths (25)

| Service | Claude | OpenAI | OpenVoiceUI | Decision | Basis |
| --- | --- | --- | --- | --- | --- |
| AgentMail | [AgentMail](https://claude.com/marketplace/plugins/agentmail-connector) | — | shared | We have it | Installation dependent |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/anthropic.svg" width="20" height="20" alt=""> Anthropic | — | — | shared | We have it | Installation dependent |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/calendly.svg" width="20" height="20" alt=""> Calendly | [Calendly](https://claude.com/marketplace/plugins/calendly) | — | ready | We have it | Key setup |
| <img src="https://assets.claude.com/78ce573663fc5a1e9da126acc8c324f9fbb4cca7.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Clerk | [Clerk](https://claude.com/marketplace/plugins/clerk) | — | shared | We have it | Installation dependent |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/cloudflare.svg" width="20" height="20" alt=""> Cloudflare | [Cloudflare](https://claude.com/marketplace/plugins/cloudflare-connector) | [Cloudflare](https://openai.com/business/plugins/cloudflare) | ready | We have it | Key setup |
| CompanyCam | — | — | ready | We have it | Key setup |
| DataForSEO | — | [DataForSEO](https://openai.com/business/plugins/dataforseo) | shared | We have it | Installation dependent |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/github.svg" width="20" height="20" alt=""> GitHub | — | [GitHub](https://openai.com/business/plugins/github) | ready | We have it | OAuth setup |
| <img src="https://assets.claude.com/bda3faa160049db0717dd8198338f5a12eea5fc2.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> GoDaddy | [GoDaddy](https://claude.com/marketplace/plugins/godaddy) | [GoDaddy](https://openai.com/business/plugins/godaddy) | ready | We have it | Key setup |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/googlegemini.svg" width="20" height="20" alt=""> Google Gemini | — | — | shared | We have it | Installation dependent |
| Grok (xAI) | — | — | shared | We have it | Installation dependent |
| <img src="https://assets.claude.com/cb89159037733bf1e8c66783990c1d38c53231d4.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> HubSpot | [HubSpot](https://claude.com/marketplace/plugins/hubspot) | [HubSpot](https://openai.com/business/plugins/hubspot) | ready | We have it | Key setup |
| <img src="https://inkbox.ai/static/logos/inkbox-logo.png" width="20" height="20" alt=""> InkBox | [Inkbox](https://claude.com/marketplace/plugins/inkbox) | — | shared | We have it | Installation dependent |
| <img src="https://assets.claude.com/949ad8b2de4362c0b945dda5655db3a666ded338.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Jotform | [Jotform](https://claude.com/marketplace/plugins/jotform) | — | ready | We have it | Key setup |
| <img src="https://assets.claude.com/2efde1bb1e1c303fa112d7ed9dc654dbd2b74c17.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Netlify | [Netlify](https://claude.com/marketplace/plugins/netlify) | — | shared | We have it | OAuth setup |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/openai.svg" width="20" height="20" alt=""> OpenAI | — | — | shared | We have it | Installation dependent |
| Postiz | — | — | shared | We have it | Installation dependent |
| Resemble AI | — | — | shared | We have it | Installation dependent |
| <img src="https://assets.claude.com/dc42d869bb2720080daf9a4deb37feeed5d11133.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Square | [Square](https://claude.com/marketplace/plugins/square) | — | ready | We have it | Key setup |
| <img src="https://assets.claude.com/07bae35b38ae52ac6425e5a507288a7bfabc1ffd.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Stripe | [Stripe](https://claude.com/marketplace/plugins/stripe-connector) | [Stripe](https://openai.com/business/plugins/stripe) | ready | We have it | Key setup |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/suno.svg" width="20" height="20" alt=""> Suno | — | — | shared | We have it | Installation dependent |
| <img src="https://assets.claude.com/89209c1f16bf517eb431ff08e811de0778d70689.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Supabase | [Supabase](https://claude.com/marketplace/plugins/supabase-connector) | [Supabase](https://openai.com/business/plugins/supabase) | try | We have it | OAuth setup |
| Telnyx | — | — | shared | We have it | Installation dependent |
| Twenty CRM | — | — | shared | We have it | Installation dependent |
| <img src="https://assets.claude.com/87309bf8f3adb5b2ddbdf30c7fa8c2a979b25b5b.png?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Twilio | [Twilio](https://claude.com/marketplace/plugins/twilio) | — | shared | We have it | Installation dependent |

## Existing entries to finish (108)

| Service | Claude | OpenAI | OpenVoiceUI | Decision | Basis |
| --- | --- | --- | --- | --- | --- |
| <img src="https://assets.claude.com/92169743496290c6de29cc5e3d8a35bdfc647284.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> ActiveCampaign | [ActiveCampaign](https://claude.com/marketplace/plugins/activecampaign-connector) | [ActiveCampaign](https://openai.com/business/plugins/activecampaign) | try | We should have it | Verify key flow |
| <img src="https://ahrefs.com/favicon.ico" width="20" height="20" alt=""> Ahrefs | [Ahrefs](https://claude.com/marketplace/plugins/ahrefs) | [Ahrefs](https://openai.com/business/plugins/ahrefs) | unchecked | We should have it | Check provider access |
| <img src="https://assets.claude.com/9c9bf1b0c0919a10b29b5e06e40de567cc4af41e.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Airtable | [Airtable](https://claude.com/marketplace/plugins/airtable-connector) | [Airtable](https://openai.com/business/plugins/airtable) | signin | We should have it | Complete sign-in |
| <img src="https://assets.claude.com/c4222ebd178f7b8c54c7ecda700dc110267a67dc.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Apollo | [Apollo.io](https://claude.com/marketplace/plugins/apollo-connector) | — | unchecked | We should have it | Check provider access |
| <img src="https://assets.claude.com/afd2ecc5d1ddcedf60ce9d230297b84286373bdb.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Asana | [Asana](https://claude.com/marketplace/plugins/asana-connector) | [Asana](https://openai.com/business/plugins/asana) | try | We should have it | Verify key flow |
| <img src="https://assets.claude.com/abc1d22f08ba9235f005175066f96e473dbaeb71.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Attio | [Attio](https://claude.com/marketplace/plugins/attio) | — | unchecked | We should have it | Check provider access |
| <img src="https://staticfe.bamboohr.com/assets/images/bamboohr-brand/bamboohr-brand-app-icon.svg" width="20" height="20" alt=""> BambooHR | [BambooHR](https://claude.com/marketplace/plugins/bamboohr) | — | unchecked | We should have it | Check provider access |
| beehiiv | [beehiiv](https://claude.com/marketplace/plugins/beehiiv-connector) | — | signin | We should have it | Complete sign-in |
| Bill.com | [BILL](https://claude.com/marketplace/plugins/bill) | [BILL](https://openai.com/business/plugins/bill) | unchecked | We should have it | Check provider access |
| <img src="https://assets.claude.com/11f81df36177359e07a76903f59116d6f7e4f856.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Box | [Box](https://claude.com/marketplace/plugins/box-connector) | [Box](https://openai.com/business/plugins/box) | unchecked | We should have it | Check provider access |
| <img src="https://assets.claude.com/c3b498e7519319818cedeaff481af81bea33f1c1.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Brevo | [Brevo](https://claude.com/marketplace/plugins/brevo) | — | try | We should have it | Verify key flow |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/brex.svg" width="20" height="20" alt=""> Brex | [Brex](https://claude.com/marketplace/plugins/brex) | [Brex](https://openai.com/business/plugins/brex) | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/buffer.svg" width="20" height="20" alt=""> Buffer | [Buffer](https://claude.com/marketplace/plugins/buffer) | — | signin | We should have it | Complete sign-in |
| <img src="https://assets.claude.com/e476a6c2c2f961f5f2120482f37b1daafc1506d9.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Canva | [Canva](https://claude.com/marketplace/plugins/canva-connector) | [Canva](https://openai.com/business/plugins/canva) | unchecked | We should have it | Check provider access |
| Capsule | — | [Capsule CRM](https://openai.com/business/plugins/capsule-crm) | unchecked | We should have it | Check provider access |
| <img src="https://assets.claude.com/78c66d19e01aae47f0f409ac2a39ee99649369fb.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> ClickUp | [ClickUp](https://claude.com/marketplace/plugins/clickup) | [ClickUp](https://openai.com/business/plugins/clickup) | unchecked | We should have it | Check provider access |
| <img src="https://assets.claude.com/878bf9530c63952923c2c3e43e2e1ddc9faada0a.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Close | [Close](https://claude.com/marketplace/plugins/close) | — | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/coinbase.svg" width="20" height="20" alt=""> Coinbase | [Coinbase](https://claude.com/marketplace/plugins/coinbase) | — | unchecked | We should have it | Check provider access |
| Constant Contact | [Constant Contact](https://claude.com/marketplace/plugins/constant-contact) | — | signin | We should have it | Complete sign-in |
| Deel | [Deel](https://claude.com/marketplace/plugins/deel) | — | try | We should have it | Verify key flow |
| <img src="https://assets.claude.com/ba7ca4130d8cc357b77e73c015405788b7920a7e.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Descript | [Descript](https://claude.com/marketplace/plugins/descript) | [Descript](https://openai.com/business/plugins/descript) | unchecked | We should have it | Check provider access |
| Dext | [Dext](https://claude.com/marketplace/plugins/dext) | — | unchecked | We should have it | Check provider access |
| <img src="https://assets.claude.com/5a174f719f8a4f692a39b4f08a707f7284021f63.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> DocuSign | [Docusign](https://claude.com/marketplace/plugins/docusign) | [Docusign](https://openai.com/business/plugins/docusign) | signin | We should have it | Complete sign-in |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/dropbox.svg" width="20" height="20" alt=""> Dropbox | [Dropbox](https://claude.com/marketplace/plugins/dropbox-connector) | [Dropbox](https://openai.com/business/plugins/dropbox) | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/elevenlabs.svg" width="20" height="20" alt=""> ElevenLabs | [ElevenLabs](https://claude.com/marketplace/plugins/elevenlabs) | — | try | We should have it | Verify key flow |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/evernote.svg" width="20" height="20" alt=""> Evernote | [Evernote](https://claude.com/marketplace/plugins/evernote) | — | signin | We should have it | Complete sign-in |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/expensify.svg" width="20" height="20" alt=""> Expensify | [Expensify](https://claude.com/marketplace/plugins/expensify) | [Expensify](https://openai.com/business/plugins/expensify) | unchecked | We should have it | Check provider access |
| Fathom | [Fathom – Your Meeting Intelligence Layer](https://claude.com/marketplace/plugins/fathom) | — | unchecked | We should have it | Check provider access |
| <img src="https://assets.claude.com/58e9c84c9e164137b0e9f532e05cb242d46204f9.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Figma | [Figma](https://claude.com/marketplace/plugins/figma-connector) | [Figma](https://openai.com/business/plugins/figma) | try | We should have it | Verify key flow |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/framer.svg" width="20" height="20" alt=""> Framer | [Framer](https://claude.com/marketplace/plugins/framer) | [Framer](https://openai.com/business/plugins/framer) | unchecked | We should have it | Check provider access |
| FreshBooks | [FreshBooks](https://claude.com/marketplace/plugins/freshbooks) | — | unchecked | We should have it | Check provider access |
| Front | — | [Front](https://openai.com/business/plugins/front) | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/gitlab.svg" width="20" height="20" alt=""> GitLab | — | [GitLab (Beta)](https://openai.com/business/plugins/gitlab) | unchecked | We should have it | Check provider access |
| <img src="https://assets.claude.com/53ca8822f4c024f9b358b1e44148a1dc3c616dbe.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Gmail | [Gmail](https://claude.com/marketplace/plugins/gmail) | [Gmail](https://openai.com/business/plugins/gmail) | signin | We should have it | Complete sign-in |
| <img src="https://assets.claude.com/2871eab3d411e1a215ee835b17497387da66f2e5.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> GoCardless | [GoCardless](https://claude.com/marketplace/plugins/gocardless) | — | signin | We should have it | Complete sign-in |
| <img src="https://assets.claude.com/646945a1897f9146e5221ee6ace82001a2e52f4d.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Google Calendar | [Google Calendar](https://claude.com/marketplace/plugins/google-calendar) | [Google Calendar](https://openai.com/business/plugins/google-calendar) | signin | We should have it | Complete sign-in |
| <img src="https://assets.claude.com/47ee632eba0659118eeb2f82c03a891e67f98c17.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Google Docs | [Google Docs](https://claude.com/marketplace/plugins/google-docs) | — | signin | We should have it | Complete sign-in |
| <img src="https://assets.claude.com/a8994e05e594a562449127d44e0fe86c31d8e41c.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Google Drive | [Google Drive](https://claude.com/marketplace/plugins/google-drive) | [Google Drive](https://openai.com/business/plugins/google-drive) | signin | We should have it | Complete sign-in |
| <img src="https://assets.claude.com/b979d8269c7fa4593910e53d6872c869ef9ff8d1.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Google Sheets | [Google Sheets](https://claude.com/marketplace/plugins/google-sheets) | — | signin | We should have it | Complete sign-in |
| <img src="https://assets.claude.com/a558609780f1418a7364aa94d2789aa8e497f6ac.png?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Gusto | [Gusto](https://claude.com/marketplace/plugins/gusto) | [Gusto](https://openai.com/business/plugins/gusto) | signin | We should have it | Complete sign-in |
| HeyGen | — | [HeyGen](https://openai.com/business/plugins/heygen) | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/hostinger.svg" width="20" height="20" alt=""> Hostinger | [Hostinger Connector](https://claude.com/marketplace/plugins/hostinger-connector) | — | unchecked | We should have it | Check provider access |
| <img src="https://assets.claude.com/44cd00c8fd699b5802a6aa2c060bead22869a809.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Hugging Face | [Hugging Face](https://claude.com/marketplace/plugins/hugging-face) | — | try | We should have it | Verify key flow |
| <img src="https://assets.claude.com/b334d34d91a0e4cbb5ea5a343e7a618f91bfb3a3.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Indeed | [Indeed](https://claude.com/marketplace/plugins/indeed) | — | unchecked | We should have it | Check provider access |
| <img src="https://assets.claude.com/37ce5968b2e46e9c696132cd4970baeeff9a08f0.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Intercom | [Intercom](https://claude.com/marketplace/plugins/intercom-connector) | — | unchecked | We should have it | Check provider access |
| <img src="https://cdn.brandfolder.io/L88VEPO4/at/nm552h955xncwkncv55mx3p/Jobber-Logo-Badge-Black.png" width="20" height="20" alt=""> Jobber | [Jobber](https://claude.com/marketplace/plugins/jobber) | — | signin | We should have it | Complete sign-in |
| <img src="https://cdn.kit.com/assets/logos/1000x1000.png" width="20" height="20" alt=""> Kit | [Kit](https://claude.com/marketplace/plugins/kit-mcp) | — | unchecked | We should have it | Check provider access |
| <img src="https://assets.claude.com/52f4d99222eb5c46607a9d121f5857a50c8a0429.png?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Klaviyo | [Klaviyo](https://claude.com/marketplace/plugins/klaviyo) | [Klaviyo](https://openai.com/business/plugins/klaviyo) | unchecked | We should have it | Check provider access |
| <img src="https://a.storyblok.com/f/343876/31x31/aedd9ac987/lemlist-logo-svg.svg" width="20" height="20" alt=""> Lemlist | [lemlist](https://claude.com/marketplace/plugins/lemlist) | — | unchecked | We should have it | Check provider access |
| <img src="https://assets.claude.com/ed172e953866fead6b10ab99ba870471a1ad4053.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Linear | [Linear](https://claude.com/marketplace/plugins/linear-connector) | [Linear](https://openai.com/business/plugins/linear) | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@11.15.0/icons/linkedin.svg" width="20" height="20" alt=""> LinkedIn | — | [LinkedIn](https://openai.com/business/plugins/linkedin) | signin | We should have it | Complete sign-in |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/mailchimp.svg" width="20" height="20" alt=""> Mailchimp | [Intuit Mailchimp](https://claude.com/marketplace/plugins/intuit-mailchimp) | [Intuit Mailchimp](https://openai.com/business/plugins/mailchimp) | try | We should have it | Verify key flow |
| <img src="https://assets.claude.com/9260fbfee051d5538232ad23f676fc112b5f55ea.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> MailerLite | [MailerLite](https://claude.com/marketplace/plugins/mailerlite) | — | unchecked | We should have it | Check provider access |
| <img src="https://assets.claude.com/ce45499b35ca9acbcd4a7190096fe39b8e0a9e35.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Make | [Make](https://claude.com/marketplace/plugins/make-connector) | — | signin | We should have it | Complete sign-in |
| <img src="https://assets.claude.com/69e63d56ffd7decdb50305c6b83326cbf20295a2.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Mercury | [Mercury](https://claude.com/marketplace/plugins/mercury) | [Mercury](https://openai.com/business/plugins/mercury) | try | We should have it | Verify key flow |
| <img src="https://metricool.com/wp-content/uploads/cropped-web-app-manifest-512x512-1-180x180.png" width="20" height="20" alt=""> Metricool | [Metricool Social Media Management](https://claude.com/marketplace/plugins/metricool-social-media-management) | [Metricool](https://openai.com/business/plugins/metricool) | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@11.15.0/icons/microsoftteams.svg" width="20" height="20" alt=""> Microsoft Teams | — | [Teams](https://openai.com/business/plugins/microsoft-teams) | signin | We should have it | Complete sign-in |
| <img src="https://assets.claude.com/5fb0a516312ee2ff16b91847fa95a370469ef94c.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Mixpanel | [Mixpanel](https://claude.com/marketplace/plugins/mixpanel-connector) | [Mixpanel](https://openai.com/business/plugins/mixpanel) | unchecked | We should have it | Check provider access |
| monday.com | [monday.com](https://claude.com/marketplace/plugins/monday) | [monday.com](https://openai.com/business/plugins/monday-com) | try | We should have it | Verify key flow |
| <img src="https://assets.claude.com/8abc94b22ea5ca04fe83377a5cf4064d4de34c62.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> n8n | [n8n](https://claude.com/marketplace/plugins/n8n) | — | try | We should have it | Verify key flow |
| Neon | [Neon](https://claude.com/marketplace/plugins/neon-connector) | — | unchecked | We should have it | Check provider access |
| NetSuite | [NetSuite](https://claude.com/marketplace/plugins/oracle-netsuite) | [NetSuite](https://openai.com/business/plugins/netsuite) | unchecked | We should have it | Check provider access |
| <img src="https://assets.claude.com/517cb0a746dcf968ce8efda7613b69101b536a52.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Notion | [Notion](https://claude.com/marketplace/plugins/notion-connector) | [Notion](https://openai.com/business/plugins/notion) | try | We should have it | Verify key flow |
| <img src="https://assets.claude.com/8432d475073b97a160091a6c9eccd4764a943490.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Otter.ai | [Otter.ai](https://claude.com/marketplace/plugins/otter-ai) | — | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@11.15.0/icons/microsoftoutlook.svg" width="20" height="20" alt=""> Outlook | — | [Outlook Email](https://openai.com/business/plugins/microsoft-outlook-email) | signin | We should have it | Complete sign-in |
| Outlook Calendar | — | [Outlook Calendar](https://openai.com/business/plugins/microsoft-outlook-calendar) | signin | We should have it | Complete sign-in |
| <img src="https://assets.claude.com/34081c40a23f275339fa5690a56d90927151f631.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> PandaDoc | [PandaDoc](https://claude.com/marketplace/plugins/pandadoc-connector) | [PandaDoc](https://openai.com/business/plugins/pandadoc) | try | We should have it | Verify key flow |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/paypal.svg" width="20" height="20" alt=""> PayPal | [PayPal](https://claude.com/marketplace/plugins/paypal-connector) | [PayPal](https://openai.com/business/plugins/paypal) | unchecked | We should have it | Check provider access |
| Pipedrive | [Pipedrive](https://claude.com/marketplace/plugins/pipedrive-mcp) | [Pipedrive](https://openai.com/business/plugins/pipedrive) | unchecked | We should have it | Check provider access |
| <img src="https://assets.claude.com/f91e21cd00fa879f08a3b4aaffc527d726b83f6d.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> PostHog | [PostHog](https://claude.com/marketplace/plugins/posthog-connector) | — | signin | We should have it | Complete sign-in |
| <img src="https://storage.googleapis.com/media-assets-299d7136-cb52-d546-ee02-34bc1307c35f/mcp-directory/icons/quickbooks.svg" width="20" height="20" alt=""> QuickBooks | [&#91;Retiring&#93; Intuit QuickBooks](https://claude.com/marketplace/plugins/quickbooks) · [Intuit QuickBooks](https://claude.com/marketplace/plugins/intuit-quickbooks-labs) | [Intuit QuickBooks](https://openai.com/business/plugins/quickbooks) | signin | We should have it | Complete sign-in |
| <img src="https://assets.claude.com/5c6e07f2d54a7f447ff8528c48350263b622b5ff.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Ramp | [Ramp](https://claude.com/marketplace/plugins/ramp) | [Ramp](https://openai.com/business/plugins/ramp) | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/resend.svg" width="20" height="20" alt=""> Resend | [Resend](https://claude.com/marketplace/plugins/resend-connector) | — | unchecked | We should have it | Check provider access |
| Restream | [Restream](https://claude.com/marketplace/plugins/restream) | — | unchecked | We should have it | Check provider access |
| <img src="https://assets.claude.com/2f0d6517e29d30e3516eaf81c2ab4c5d4c768c08.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Resy | [Resy](https://claude.com/marketplace/plugins/resy) | — | unchecked | We should have it | Check provider access |
| <img src="https://cdn.prod.website-files.com/685be7dcd32275d3830651d3/685be7dcd32275d383065e48_RS_favicon.png" width="20" height="20" alt=""> Riverside | [Riverside](https://claude.com/marketplace/plugins/riverside-connector) | — | unchecked | We should have it | Check provider access |
| Runway | — | [Runway](https://openai.com/business/plugins/runway) | signin | We should have it | Complete sign-in |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/salesforce.svg" width="20" height="20" alt=""> Salesforce | [Salesforce - Beta](https://claude.com/marketplace/plugins/salesforce-headless-360) · [Salesforce](https://claude.com/marketplace/plugins/salesforce-connector) | [Salesforce](https://openai.com/business/plugins/salesforce) | unchecked | We should have it | Check provider access |
| <img src="https://www.samsara.com/favicon.ico" width="20" height="20" alt=""> Samsara | [Samsara](https://claude.com/marketplace/plugins/samsara-mcp) | — | unchecked | We should have it | Check provider access |
| <img src="https://assets.claude.com/5f7448b4b369e7cc7e34485b2bdc76ee73c475d0.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Semrush | [Semrush](https://claude.com/marketplace/plugins/semrush) | [Semrush](https://openai.com/business/plugins/semrush) | unchecked | We should have it | Check provider access |
| <img src="https://assets.claude.com/f24f6113c38d2230059154c964071a6a1bb440f2.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Sentry | [Sentry](https://claude.com/marketplace/plugins/sentry-connector) | — | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@11.15.0/icons/microsoftsharepoint.svg" width="20" height="20" alt=""> SharePoint | — | [SharePoint](https://openai.com/business/plugins/microsoft-sharepoint) | signin | We should have it | Complete sign-in |
| <img src="https://cdn.prod.website-files.com/6462967bbf70fa5b5b227351/662680002605ee5735982802_img-shipp-favicon-256x256.png" width="20" height="20" alt=""> Shippo | [Shippo](https://claude.com/marketplace/plugins/shippo-connector) | — | try | We should have it | Verify key flow |
| <img src="https://assets.claude.com/625f40fd713ca178d49e75e5f8df15e0e0843d40.png?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Shopify | [Shopify](https://claude.com/marketplace/plugins/shopify) | [Shopify](https://openai.com/business/plugins/shopify) | unchecked | We should have it | Check provider access |
| <img src="https://assets.claude.com/53a436c6fa77756e4777d21ee5ceeb0710b21123.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> SignNow | [SignNow](https://claude.com/marketplace/plugins/signnow) | — | unchecked | We should have it | Check provider access |
| <img src="https://assets.claude.com/bdf25f3db0bfe9b74855f504c31bd8522659edae.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Slack | [Slack](https://claude.com/marketplace/plugins/slack-connector) | [Slack](https://openai.com/business/plugins/slack) | unchecked | We should have it | Check provider access |
| <img src="https://assets.claude.com/15147068c2ce3b8fde1fc930182875bee6fdaa80.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Smartsheet | [Smartsheet](https://claude.com/marketplace/plugins/smartsheet) | [Smartsheet US](https://openai.com/business/plugins/smartsheet-us) | try | We should have it | Verify key flow |
| <img src="https://assets.claude.com/1f1b0d51c9561a9bd4de38331a65b5af8069e0a8.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Spotify | [Spotify](https://claude.com/marketplace/plugins/spotify) | — | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/squarespace.svg" width="20" height="20" alt=""> Squarespace | [Squarespace](https://claude.com/marketplace/plugins/squarespace) | — | try | We should have it | Verify key flow |
| Synthesia | — | [Synthesia](https://openai.com/business/plugins/synthesia) | unchecked | We should have it | Check provider access |
| <img src="https://tally.so/tally-square.png" width="20" height="20" alt=""> Tally | [Tally](https://claude.com/marketplace/plugins/tally) | — | try | We should have it | Verify key flow |
| <img src="https://assets.claude.com/16f4e66f772857ed2093744a727b1e637d6353b5.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Thumbtack | [Thumbtack](https://claude.com/marketplace/plugins/thumbtack) | — | unchecked | We should have it | Check provider access |
| <img src="https://assets.claude.com/e1157d48112ac67ee043776e5e4e37ac5f4b0fd6.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Todoist | [Todoist](https://claude.com/marketplace/plugins/todoist) | — | try | We should have it | Verify key flow |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/trello.svg" width="20" height="20" alt=""> Trello | [Trello](https://claude.com/marketplace/plugins/trello) | [Trello](https://openai.com/business/plugins/trello) | unchecked | We should have it | Check provider access |
| <img src="https://assets.claude.com/f8c4f0634cd056e248c7ea396b1839b922470ac6.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Vercel | [Vercel](https://claude.com/marketplace/plugins/vercel-connector) | [Vercel](https://openai.com/business/plugins/vercel) | try | We should have it | Verify key flow |
| <img src="https://assets.claude.com/700a7228cfea01478228aef93e47e313146041d1.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Webflow | [Webflow](https://claude.com/marketplace/plugins/webflow) | [Webflow](https://openai.com/business/plugins/webflow) | try | We should have it | Verify key flow |
| <img src="https://assets.claude.com/455f156f11435ca3466e57532a4f9148714c4f2b.png?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Wix | [Wix](https://claude.com/marketplace/plugins/wix-connector) | [Wix](https://openai.com/business/plugins/wix) | signin | We should have it | Complete sign-in |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/wordpress.svg" width="20" height="20" alt=""> WordPress | [WordPress](https://claude.com/marketplace/plugins/wordpress-com) | [WordPress](https://openai.com/business/plugins/wordpress) | try | We should have it | Verify key flow |
| <img src="https://assets.claude.com/7077604ce752a10efa4548d42189d955e18d2f02.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Wrike | [Wrike](https://claude.com/marketplace/plugins/wrike) | — | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/xero.svg" width="20" height="20" alt=""> Xero | [Xero](https://claude.com/marketplace/plugins/xero) | [Xero](https://openai.com/business/plugins/xero) | signin | We should have it | Complete sign-in |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/yelp.svg" width="20" height="20" alt=""> Yelp | [Yelp](https://claude.com/marketplace/plugins/yelp) | — | try | We should have it | Verify key flow |
| <img src="https://assets.claude.com/47f22a5129fd644c95a682e474b104001065dd42.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Zapier | [Zapier](https://claude.com/marketplace/plugins/zapier-connector) | — | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/zendesk.svg" width="20" height="20" alt=""> Zendesk | — | [Zendesk Plugin](https://openai.com/business/plugins/zendesk) | unchecked | We should have it | Check provider access |
| <img src="https://assets.claude.com/e4724bb1a10d9bb8a8afd5b8bf1f362ad607ba07.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> ZipRecruiter | [ZipRecruiter](https://claude.com/marketplace/plugins/ziprecruiter) | — | unchecked | We should have it | Check provider access |
| <img src="https://assets.claude.com/76e19d7493efd9a7a211df0953ad71864c292e9a.png?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Zoho Books | [Zoho Books](https://claude.com/marketplace/plugins/zoho-books) · [Zoho Books](https://claude.com/marketplace/plugins/zohobooks) | — | unchecked | We should have it | Check provider access |
| <img src="https://assets.claude.com/e96b9a75f3d779e0e57e3b636ee6f01cdb676db6.png?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Zoho CRM | [Zoho CRM](https://claude.com/marketplace/plugins/zoho-crm) · [Zoho CRM](https://claude.com/marketplace/plugins/zohocrm) | [Zoho CRM](https://openai.com/business/plugins/zoho-crm) | unchecked | We should have it | Check provider access |
| <img src="https://assets.claude.com/5d13b21d7329cefe058a60e9df0455a8594d3f6e.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Zoom | [Zoom for Claude](https://claude.com/marketplace/plugins/zoom-for-claude) | [Zoom](https://openai.com/business/plugins/zoom) | signin | We should have it | Complete sign-in |
| <img src="https://assets.claude.com/0f3930d9b7f55af25702b0c9b01a7b8471016626.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> ZoomInfo | [ZoomInfo](https://claude.com/marketplace/plugins/zoominfo-connector) | [ZoomInfo](https://openai.com/business/plugins/zoominfo) | unchecked | We should have it | Check provider access |

## Proposed additions (23)

| Service | Claude | OpenAI | OpenVoiceUI | Decision | Basis |
| --- | --- | --- | --- | --- | --- |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@11.15.0/icons/adobe.svg" width="20" height="20" alt=""> Adobe | [Adobe](https://claude.com/marketplace/plugins/adobe-creativity) | [Adobe](https://openai.com/business/plugins/adobe) | — | We should have it | Creative work |
| <img src="https://assets.claude.com/8aa6ad728cfe811f74a7b65b92b44fe774b1fe17.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Atlassian | [Atlassian](https://claude.com/marketplace/plugins/atlassian-connector) | [Atlassian](https://openai.com/business/plugins/atlassian) | — | We should have it | Issue tracking |
| <img src="https://assets.claude.com/2566d14671b071da1092073b5d93f721734e4b24.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Clay | [Clay](https://claude.com/marketplace/plugins/clay) | [Clay](https://openai.com/business/plugins/clay) | — | We should have it | Sales leads |
| <img src="https://www.clio.com/favicons/production-apple-touch-icon.png" width="20" height="20" alt=""> Clio | [Clio](https://claude.com/marketplace/plugins/clio) | [Clio](https://openai.com/business/plugins/clio) | — | We should have it | Case management |
| <img src="https://assets.claude.com/c333fef83e9315faddcc618991d96f69fff0d799.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Cloudinary | [Cloudinary](https://claude.com/marketplace/plugins/cloudinary-connector) | [Cloudinary](https://openai.com/business/plugins/cloudinary) | — | We should have it | Media assets |
| <img src="https://raw.githubusercontent.com/customerio/claude-plugin/main/assets/logo.svg" width="20" height="20" alt=""> Customer.io | [Customer.io](https://claude.com/marketplace/plugins/customer-io-connector) | [Customer.io](https://openai.com/business/plugins/customer-io) | — | We should have it | Customer communication |
| <img src="https://assets.claude.com/79f04b766714ed201029e194202db93555ff8640.png?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Datadog | [Datadog](https://claude.com/marketplace/plugins/datadog-connector) | [Datadog](https://openai.com/business/plugins/datadog) | — | We should have it | Monitoring |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/firebase.svg" width="20" height="20" alt=""> Firebase | — | [Firebase](https://openai.com/business/plugins/firebase) | — | We should have it | App development |
| <img src="https://assets.claude.com/b5927935bff4921de950d7df34cf122743f96f66.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Firecrawl | [Firecrawl](https://claude.com/marketplace/plugins/firecrawl-connector) | — | — | We should have it | Web extraction |
| <img src="https://assets.claude.com/1fc345b13acca2abf8afced93f0d506e29a9f542.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Fireflies | [Fireflies](https://claude.com/marketplace/plugins/fireflies) | — | — | We should have it | Meeting notes |
| Follow Up Boss | — | [Follow Up Boss](https://openai.com/business/plugins/follow-up-boss) | — | We should have it | Sales leads |
| Gong | [Gong](https://claude.com/marketplace/plugins/gong) | [Gong](https://openai.com/business/plugins/gong) | — | We should have it | Sales calls |
| <img src="https://storage.googleapis.com/media-assets-299d7136-cb52-d546-ee02-34bc1307c35f/mcp-directory/icons/bigquery.png" width="20" height="20" alt=""> Google Cloud BigQuery | [Google Cloud BigQuery](https://claude.com/marketplace/plugins/bigquery-connector) | [BigQuery](https://openai.com/business/plugins/bigquery) | — | We should have it | Analytics |
| <img src="https://assets.claude.com/6db6b6d9ad649d27db26aadcfc941674d2f047a7.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Google Slides | [Google Slides](https://claude.com/marketplace/plugins/google-slides) | — | — | We should have it | Presentations |
| Gorgias | — | [Gorgias](https://openai.com/business/plugins/gorgias) | — | We should have it | Customer support |
| <img src="https://assets.claude.com/a83ae3578683861df7947b5397bb557b0ba73826.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Granola | [Granola](https://claude.com/marketplace/plugins/granola) | — | — | We should have it | Meeting notes |
| HoneyBook | — | [HoneyBook](https://openai.com/business/plugins/honeybook) | — | We should have it | Project billing |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@11.15.0/icons/microsoft.svg" width="20" height="20" alt=""> Microsoft 365 | [Microsoft 365](https://claude.com/marketplace/plugins/microsoft-365) | — | — | We should have it | Suite access |
| <img src="https://assets.claude.com/e64f9962a277a8943b084a17b6a9386a7eb95a61.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Miro | [Miro](https://claude.com/marketplace/plugins/miro-connector) | [Miro](https://openai.com/business/plugins/miro) | — | We should have it | Planning boards |
| MongoDB Atlas | [MongoDB Atlas](https://claude.com/marketplace/plugins/mongodb-atlas) | [MongoDB Atlas](https://openai.com/business/plugins/mongodb) | — | We should have it | App development |
| <img src="https://assets.claude.com/c40c955f7cfeecc53b2db70a17bf9e55c0f760aa.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Postman | [Postman](https://claude.com/marketplace/plugins/postman-connector) | [Postman](https://openai.com/business/plugins/postman) | — | We should have it | API workflows |
| <img src="https://assets.claude.com/dfdd2ff52c29f3e682bbfcce8c1e0c12c6413f58.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Snowflake | [Snowflake](https://claude.com/marketplace/plugins/snowflake) | [Snowflake](https://openai.com/business/plugins/snowflake) | — | We should have it | Analytics |
| Workable MCP Server | — | [Workable MCP Server](https://openai.com/business/plugins/workable) | — | We should have it | Hiring |

## Blocked entries (6)

| Service | Claude | OpenAI | OpenVoiceUI | Decision | Basis |
| --- | --- | --- | --- | --- | --- |
| Angi | — | — | no | Not needed | No direct route |
| Better Business Bureau | — | — | no | Not needed | No direct route |
| Bing Places | — | — | no | Not needed | No direct route |
| Graco | — | — | no | Not needed | No direct route |
| Home Depot Pro | — | — | no | Not needed | No direct route |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/nextdoor.svg" width="20" height="20" alt=""> Nextdoor | — | — | no | Not needed | No direct route |

## Other entries in our backlog (226)

<details><summary>Show comparison</summary>

| Service | Claude | OpenAI | OpenVoiceUI | Decision | Basis |
| --- | --- | --- | --- | --- | --- |
| ABC Supply | — | — | unchecked | We should have it | Check provider access |
| AccuLynx | — | — | unchecked | We should have it | Check provider access |
| ACORD | — | — | unchecked | We should have it | Check provider access |
| Acuity Scheduling | — | — | try | We should have it | Verify key flow |
| Adobe Acrobat Sign | — | — | unchecked | We should have it | Check provider access |
| Adobe Creative Cloud | — | — | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/adp.svg" width="20" height="20" alt=""> ADP | — | — | unchecked | We should have it | Check provider access |
| AgencyBloc | — | — | unchecked | We should have it | Check provider access |
| AgencyZoom | — | — | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/aircall.svg" width="20" height="20" alt=""> Aircall | — | — | unchecked | We should have it | Check provider access |
| Amazon Seller Central | — | — | unchecked | We should have it | Check provider access |
| AMS360 | — | — | unchecked | We should have it | Check provider access |
| Apple Business Connect | — | — | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/applemusic.svg" width="20" height="20" alt=""> Apple Music | — | — | unchecked | We should have it | Check provider access |
| Applied Epic | — | — | unchecked | We should have it | Check provider access |
| Authorize.net | — | — | unchecked | We should have it | Check provider access |
| Autodesk Construction Cloud | — | — | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/bandcamp.svg" width="20" height="20" alt=""> Bandcamp | — | — | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/basecamp.svg" width="20" height="20" alt=""> Basecamp | — | — | signin | We should have it | Complete sign-in |
| Beacon (QXO) | — | — | unchecked | We should have it | Check provider access |
| Better Proposals | — | — | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/bigcommerce.svg" width="20" height="20" alt=""> BigCommerce | — | — | unchecked | We should have it | Check provider access |
| Birdeye | — | — | signin | We should have it | Complete sign-in |
| BloomNation | — | — | unchecked | We should have it | Check provider access |
| Bluebeam | — | — | unchecked | We should have it | Check provider access |
| Bluehost | — | — | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/bluesky.svg" width="20" height="20" alt=""> Bluesky | — | — | signin | We should have it | Complete sign-in |
| Booksy | — | — | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/braintree.svg" width="20" height="20" alt=""> Braintree | — | — | unchecked | We should have it | Check provider access |
| BrightLocal | — | — | unchecked | We should have it | Check provider access |
| Buildertrend | — | — | unchecked | We should have it | Check provider access |
| BuildingConnected | — | — | unchecked | We should have it | Check provider access |
| BuildOps | — | — | unchecked | We should have it | Check provider access |
| Cal.com | — | — | try | We should have it | Verify key flow |
| CallRail | — | — | unchecked | We should have it | Check provider access |
| Canopy Connect | — | — | signin | We should have it | Complete sign-in |
| CapCut | — | — | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/clockify.svg" width="20" height="20" alt=""> Clockify | — | — | unchecked | We should have it | Check provider access |
| Clover | — | — | unchecked | We should have it | Check provider access |
| CoConstruct | — | — | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/coda.svg" width="20" height="20" alt=""> Coda | — | — | unchecked | We should have it | Check provider access |
| Commusoft | — | — | try | We should have it | Verify key flow |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/confluence.svg" width="20" height="20" alt=""> Confluence | — | — | unchecked | We should have it | Check provider access |
| Connecteam | — | — | try | We should have it | Verify key flow |
| Contractor Foreman | — | — | unchecked | We should have it | Check provider access |
| Copper | — | — | unchecked | We should have it | Check provider access |
| Crisp | — | — | unchecked | We should have it | Check provider access |
| Dialpad | — | — | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/discord.svg" width="20" height="20" alt=""> Discord | — | — | try | We should have it | Verify key flow |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/distrokid.svg" width="20" height="20" alt=""> DistroKid | — | — | unchecked | We should have it | Check provider access |
| Doodle | — | — | unchecked | We should have it | Check provider access |
| Dropbox Sign | — | — | unchecked | We should have it | Check provider access |
| Duda | — | — | unchecked | We should have it | Check provider access |
| EagleView | — | — | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/ebay.svg" width="20" height="20" alt=""> eBay | — | — | unchecked | We should have it | Check provider access |
| Ecwid | — | — | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/etsy.svg" width="20" height="20" alt=""> Etsy | — | — | unchecked | We should have it | Check provider access |
| Excel | — | — | signin | We should have it | Complete sign-in |
| EZLynx | — | — | unchecked | We should have it | Check provider access |
| Facebook Pages | — | — | signin | We should have it | Complete sign-in |
| Faire | — | — | unchecked | We should have it | Check provider access |
| fal.ai | — | — | unchecked | We should have it | Check provider access |
| Fergus | — | — | unchecked | We should have it | Check provider access |
| FieldEdge | — | — | unchecked | We should have it | Check provider access |
| FieldPulse | — | — | unchecked | We should have it | Check provider access |
| Fieldwire | — | — | unchecked | We should have it | Check provider access |
| Fireflies.ai | — | — | unchecked | We should have it | Check provider access |
| FloristWare | — | — | unchecked | We should have it | Check provider access |
| Freshdesk | — | — | unchecked | We should have it | Check provider access |
| Freshsales | — | — | unchecked | We should have it | Check provider access |
| FTD | — | — | unchecked | We should have it | Check provider access |
| GatherUp | — | — | unchecked | We should have it | Check provider access |
| GoHighLevel | — | — | try | We should have it | Verify key flow |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/googleads.svg" width="20" height="20" alt=""> Google Ads | — | — | signin | We should have it | Complete sign-in |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/googleanalytics.svg" width="20" height="20" alt=""> Google Analytics | — | — | signin | We should have it | Complete sign-in |
| Google Business Profile | — | — | signin | We should have it | Complete sign-in |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/googlechat.svg" width="20" height="20" alt=""> Google Chat | — | — | signin | We should have it | Complete sign-in |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/googleforms.svg" width="20" height="20" alt=""> Google Forms | — | — | signin | We should have it | Complete sign-in |
| Google Local Services Ads | — | — | signin | We should have it | Complete sign-in |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/googlemeet.svg" width="20" height="20" alt=""> Google Meet | — | — | signin | We should have it | Complete sign-in |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/googlesearchconsole.svg" width="20" height="20" alt=""> Google Search Console | — | — | signin | We should have it | Complete sign-in |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/googletagmanager.svg" width="20" height="20" alt=""> Google Tag Manager | — | — | signin | We should have it | Complete sign-in |
| Google Voice | — | — | unchecked | We should have it | Check provider access |
| GorillaDesk | — | — | unchecked | We should have it | Check provider access |
| Grainger | — | — | unchecked | We should have it | Check provider access |
| Grasshopper | — | — | unchecked | We should have it | Check provider access |
| GreenSky | — | — | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/gumroad.svg" width="20" height="20" alt=""> Gumroad | — | — | unchecked | We should have it | Check provider access |
| HawkSoft | — | — | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/hearth.svg" width="20" height="20" alt=""> Hearth | — | — | unchecked | We should have it | Check provider access |
| Helcim | — | — | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/helpscout.svg" width="20" height="20" alt=""> Help Scout | — | — | unchecked | We should have it | Check provider access |
| Homebase | — | — | try | We should have it | Verify key flow |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/hootsuite.svg" width="20" height="20" alt=""> Hootsuite | — | — | signin | We should have it | Complete sign-in |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/hotjar.svg" width="20" height="20" alt=""> Hotjar | — | — | unchecked | We should have it | Check provider access |
| Housecall Pro | — | — | try | We should have it | Verify key flow |
| Houzz Pro | — | — | unchecked | We should have it | Check provider access |
| HOVER | — | — | signin | We should have it | Complete sign-in |
| IDI Distributors | — | — | unchecked | We should have it | Check provider access |
| Indio | — | — | unchecked | We should have it | Check provider access |
| Insightly | — | — | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/instagram.svg" width="20" height="20" alt=""> Instagram | — | — | signin | We should have it | Complete sign-in |
| Instantly | — | — | try | We should have it | Verify key flow |
| JD Edwards | — | — | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/jira.svg" width="20" height="20" alt=""> Jira | — | — | unchecked | We should have it | Check provider access |
| JobNimbus | — | — | try | We should have it | Verify key flow |
| JobTread | — | — | unchecked | We should have it | Check provider access |
| JustCall | — | — | try | We should have it | Verify key flow |
| Keap | — | — | unchecked | We should have it | Check provider access |
| Kickserv | — | — | unchecked | We should have it | Check provider access |
| Knowify | — | — | unchecked | We should have it | Check provider access |
| Later | — | — | unchecked | We should have it | Check provider access |
| LeadConnector | — | — | unchecked | We should have it | Check provider access |
| Leap | — | — | unchecked | We should have it | Check provider access |
| LinkedIn Ads | — | — | signin | We should have it | Complete sign-in |
| Linxup | — | — | unchecked | We should have it | Check provider access |
| Lowe&#x27;s Pro | — | — | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/mailgun.svg" width="20" height="20" alt=""> Mailgun | — | — | unchecked | We should have it | Check provider access |
| Markate | — | — | unchecked | We should have it | Check provider access |
| Meshy | — | — | try | We should have it | Verify key flow |
| Meta Ads | — | — | signin | We should have it | Complete sign-in |
| Method:Field Services | — | — | unchecked | We should have it | Check provider access |
| mHelpDesk | — | — | unchecked | We should have it | Check provider access |
| Microsoft Advertising | — | — | signin | We should have it | Complete sign-in |
| Microsoft Clarity | — | — | unchecked | We should have it | Check provider access |
| Microsoft Dynamics 365 | — | — | unchecked | We should have it | Check provider access |
| Midjourney | — | — | unchecked | We should have it | Check provider access |
| Mindbody | — | — | unchecked | We should have it | Check provider access |
| Motive | — | — | unchecked | We should have it | Check provider access |
| Moz | — | — | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/namecheap.svg" width="20" height="20" alt=""> Namecheap | — | — | unchecked | We should have it | Check provider access |
| Nextiva | — | — | unchecked | We should have it | Check provider access |
| NiceJob | — | — | unchecked | We should have it | Check provider access |
| NowCerts | — | — | unchecked | We should have it | Check provider access |
| Nutshell | — | — | try | We should have it | Verify key flow |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/obsstudio.svg" width="20" height="20" alt=""> OBS Studio | — | — | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/obsidian.svg" width="20" height="20" alt=""> Obsidian | — | — | unchecked | We should have it | Check provider access |
| OneDrive | — | — | signin | We should have it | Complete sign-in |
| OpenPhone | — | — | unchecked | We should have it | Check provider access |
| OpenTable | — | — | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/patreon.svg" width="20" height="20" alt=""> Patreon | — | — | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/paychex.svg" width="20" height="20" alt=""> Paychex | — | — | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/perplexity.svg" width="20" height="20" alt=""> Perplexity | — | — | try | We should have it | Verify key flow |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/pinterest.svg" width="20" height="20" alt=""> Pinterest | — | — | signin | We should have it | Complete sign-in |
| Plaid | — | — | signin | We should have it | Complete sign-in |
| PlanHub | — | — | unchecked | We should have it | Check provider access |
| PlanSwift | — | — | unchecked | We should have it | Check provider access |
| Podium | — | — | unchecked | We should have it | Check provider access |
| Porch | — | — | unchecked | We should have it | Check provider access |
| Postmark | — | — | unchecked | We should have it | Check provider access |
| Printful | — | — | unchecked | We should have it | Check provider access |
| Printify | — | — | unchecked | We should have it | Check provider access |
| Procore | — | — | unchecked | We should have it | Check provider access |
| Proposify | — | — | unchecked | We should have it | Check provider access |
| QQCatalyst | — | — | unchecked | We should have it | Check provider access |
| QuickBooks Time | — | — | signin | We should have it | Complete sign-in |
| QuoteIQ | — | — | signin | We should have it | Complete sign-in |
| Qwilr | — | — | unchecked | We should have it | Check provider access |
| Raken | — | — | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/reddit.svg" width="20" height="20" alt=""> Reddit | — | — | signin | We should have it | Complete sign-in |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/replicate.svg" width="20" height="20" alt=""> Replicate | — | — | try | We should have it | Verify key flow |
| ResponsiBid | — | — | unchecked | We should have it | Check provider access |
| RingCentral | — | — | unchecked | We should have it | Check provider access |
| Rippling | — | — | unchecked | We should have it | Check provider access |
| Roofr | — | — | unchecked | We should have it | Check provider access |
| RoofSnap | — | — | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/sage.svg" width="20" height="20" alt=""> Sage | — | — | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/sendgrid.svg" width="20" height="20" alt=""> SendGrid | — | — | try | We should have it | Verify key flow |
| Service Fusion | — | — | unchecked | We should have it | Check provider access |
| ServiceBox | — | — | unchecked | We should have it | Check provider access |
| ServiceM8 | — | — | try | We should have it | Verify key flow |
| ServiceTitan | — | — | unchecked | We should have it | Check provider access |
| Setmore | — | — | unchecked | We should have it | Check provider access |
| ShipStation | — | — | unchecked | We should have it | Check provider access |
| SignWell | — | — | unchecked | We should have it | Check provider access |
| SimpleTexting | — | — | try | We should have it | Verify key flow |
| SimplyBook.me | — | — | unchecked | We should have it | Check provider access |
| Simpro | — | — | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/sketchup.svg" width="20" height="20" alt=""> SketchUp | — | — | unchecked | We should have it | Check provider access |
| SlickText | — | — | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/snapchat.svg" width="20" height="20" alt=""> Snapchat | — | — | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/soundcloud.svg" width="20" height="20" alt=""> SoundCloud | — | — | unchecked | We should have it | Check provider access |
| SPI (Specialty Products &amp; Insulation) | — | — | unchecked | We should have it | Check provider access |
| Sprout Social | — | — | unchecked | We should have it | Check provider access |
| SRS Distribution | — | — | unchecked | We should have it | Check provider access |
| STACK Takeoff | — | — | unchecked | We should have it | Check provider access |
| StreamYard | — | — | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/substack.svg" width="20" height="20" alt=""> Substack | — | — | unchecked | We should have it | Check provider access |
| SumoQuote | — | — | try | We should have it | Verify key flow |
| Tawk.to | — | — | unchecked | We should have it | Check provider access |
| Teamwork | — | — | signin | We should have it | Complete sign-in |
| Teleflora | — | — | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/telegram.svg" width="20" height="20" alt=""> Telegram | — | — | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/threads.svg" width="20" height="20" alt=""> Threads | — | — | signin | We should have it | Complete sign-in |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/tiktok.svg" width="20" height="20" alt=""> TikTok | — | — | signin | We should have it | Complete sign-in |
| TikTok Ads | — | — | signin | We should have it | Complete sign-in |
| Toast | — | — | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/toggl.svg" width="20" height="20" alt=""> Toggl | — | — | unchecked | We should have it | Check provider access |
| Tradify | — | — | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/trustpilot.svg" width="20" height="20" alt=""> Trustpilot | — | — | unchecked | We should have it | Check provider access |
| TurboRater | — | — | unchecked | We should have it | Check provider access |
| TurboTax | — | — | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/twitch.svg" width="20" height="20" alt=""> Twitch | — | — | signin | We should have it | Complete sign-in |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/typeform.svg" width="20" height="20" alt=""> Typeform | — | — | signin | We should have it | Complete sign-in |
| Udio | — | — | unchecked | We should have it | Check provider access |
| Uline | — | — | unchecked | We should have it | Check provider access |
| Vagaro | — | — | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/venmo.svg" width="20" height="20" alt=""> Venmo | — | — | unchecked | We should have it | Check provider access |
| Verizon Connect | — | — | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/vimeo.svg" width="20" height="20" alt=""> Vimeo | — | — | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/vonage.svg" width="20" height="20" alt=""> Vonage | — | — | try | We should have it | Verify key flow |
| Wave | — | — | unchecked | We should have it | Check provider access |
| WhatConverts | — | — | unchecked | We should have it | Check provider access |
| WhatsApp Business | — | — | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/wheniwork.svg" width="20" height="20" alt=""> When I Work | — | — | unchecked | We should have it | Check provider access |
| Whitespark | — | — | unchecked | We should have it | Check provider access |
| Wisetack | — | — | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/woocommerce.svg" width="20" height="20" alt=""> WooCommerce | — | — | unchecked | We should have it | Check provider access |
| Workiz | — | — | unchecked | We should have it | Check provider access |
| X (Twitter) | — | — | signin | We should have it | Complete sign-in |
| Xactimate | — | — | unchecked | We should have it | Check provider access |
| Yext | — | — | unchecked | We should have it | Check provider access |
| YouCanBookMe | — | — | unchecked | We should have it | Check provider access |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/youtube.svg" width="20" height="20" alt=""> YouTube | — | — | signin | We should have it | Complete sign-in |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/zelle.svg" width="20" height="20" alt=""> Zelle | — | — | unchecked | We should have it | Check provider access |
| Zuper | — | — | unchecked | We should have it | Check provider access |

</details>

## Other listings on both platforms (67)

<details><summary>Show comparison</summary>

| Service | Claude | OpenAI | OpenVoiceUI | Decision | Basis |
| --- | --- | --- | --- | --- | --- |
| <img src="https://assets.claude.com/01bd40346f00e79de7b2de999e893189661ff8bb.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Amplitude | [Amplitude](https://claude.com/marketplace/plugins/amplitude-connector) | [Amplitude](https://openai.com/business/plugins/amplitude) | — | Not needed | Outside first release |
| Articulate | [Articulate](https://claude.com/marketplace/plugins/articulate) | [Articulate](https://openai.com/business/plugins/articulate) | — | Not needed | Outside first release |
| Ashby | [Ashby](https://claude.com/marketplace/plugins/ashby) | [Ashby](https://openai.com/business/plugins/ashby) | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/6466a4a442f9a21c0113d92c8bec2542bae6cb01.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Aurora | [Aurora](https://claude.com/marketplace/plugins/aurora) | [Aurora](https://openai.com/business/plugins/consolio-aurora) | — | Not needed | Outside first release |
| Autodesk Product Help | [Autodesk Product Help](https://claude.com/marketplace/plugins/autodesk-product-help) | [Autodesk Product Help](https://openai.com/business/plugins/autodesk-product-help) | — | Not needed | Outside first release |
| Backstory | [Backstory](https://claude.com/marketplace/plugins/backstory) | [Backstory](https://openai.com/business/plugins/backstory) | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/e4bc7978d5d404c961ba83c31e3c7040e36e09e1.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> BioRender | [BioRender](https://claude.com/marketplace/plugins/biorender-connector) | [BioRender](https://openai.com/business/plugins/biorender) | — | Not needed | Outside first release |
| BoldTrail | [BoldTrail](https://claude.com/marketplace/plugins/boldtrail) | [BoldTrail](https://openai.com/business/plugins/boldtrail) | — | Not needed | Outside first release |
| BoldTrail BackOffice | [BoldTrail BackOffice](https://claude.com/marketplace/plugins/boldtrail-backoffice) | [BoldTrail BackOffice](https://openai.com/business/plugins/boldtrail-backoffice) | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/b0366c713abbe497c2e91f29049108405b532271.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Campfire | [Campfire](https://claude.com/marketplace/plugins/campfire) | [Campfire](https://openai.com/business/plugins/campfire) | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/clickhouse.svg" width="20" height="20" alt=""> ClickHouse | [ClickHouse](https://claude.com/marketplace/plugins/clickhouse-connector) | [ClickHouse](https://openai.com/business/plugins/clickhouse) | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/0683b9d158e41d2f067e134641da08842e14303e.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Common Room | [Common Room](https://claude.com/marketplace/plugins/common-room-connector) | [Common Room](https://openai.com/business/plugins/common-room) | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/f2c4fe502ff7ed84fa426b28bc05756b13b76ccf.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Consensus | [Consensus](https://claude.com/marketplace/plugins/consensus-connector) | [Consensus](https://openai.com/business/plugins/consensus) | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/3232534e7746c4377b7cbb78a74df2d18edf230b.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> CourtListener | [CourtListener](https://claude.com/marketplace/plugins/courtlistener) | [CourtListener](https://openai.com/business/plugins/courtlistener) | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/d0f6dca964546bb69954c56e0befe4666c600e00.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Daloopa | [Daloopa](https://claude.com/marketplace/plugins/daloopa-connector) | [Daloopa](https://openai.com/business/plugins/daloopa) | — | Not needed | Outside first release |
| <img src="https://storage.googleapis.com/media-assets-299d7136-cb52-d546-ee02-34bc1307c35f/mcp-directory/icons/databricks-genie.svg" width="20" height="20" alt=""> Databricks Genie | [Databricks Genie](https://claude.com/marketplace/plugins/databricks-connector) | [Databricks Genie](https://openai.com/business/plugins/databricks) | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/b2ccf9e47efc0d9753db2ffaf043f28613512853.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> dbt | [dbt](https://claude.com/marketplace/plugins/dbt) | [dbt](https://openai.com/business/plugins/dbt) | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/072d697eb40a47bfbb10519e9037c14756f49dec.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Definely | [Definely](https://claude.com/marketplace/plugins/definely) | [Definely](https://openai.com/business/plugins/definely) | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/a3271cee6a90133427e35f1bf955041dc9682931.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Descrybe Legal Engine | [Descrybe Legal Engine](https://claude.com/marketplace/plugins/descrybe) | [Descrybe Legal Engine](https://openai.com/business/plugins/descrybe) | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/3900be23997567a70b0cd7d8924abd5bfd2d97e7.png?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Elicit | [Elicit](https://claude.com/marketplace/plugins/elicit) | [Elicit](https://openai.com/business/plugins/elicit) | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/9fd43ae0fc73e31e14fed87be0ce69ebf5a47792.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Everlaw | [Everlaw](https://claude.com/marketplace/plugins/everlaw) | [Everlaw](https://openai.com/business/plugins/everlaw) | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/7f4923c6d539de05ba12fc396fd2466bd2e9d8c3.png?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> FactSet AI-Ready Data | [FactSet AI-Ready Data](https://claude.com/marketplace/plugins/factset) | [FactSet AI-Ready Data](https://openai.com/business/plugins/factset) | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/frontify.svg" width="20" height="20" alt=""> Frontify | [Frontify](https://claude.com/marketplace/plugins/frontify) | [Frontify](https://openai.com/business/plugins/frontify) | — | Not needed | Outside first release |
| <img src="https://raw.githubusercontent.com/fullstorydev/fullstory-skills/308ee64947801f9ee5080506486c7495eca01d05/.claude-plugin/icon.svg" width="20" height="20" alt=""> Fullstory | [Fullstory](https://claude.com/marketplace/plugins/fullstory-connector) | [Fullstory](https://openai.com/business/plugins/fullstory) | — | Not needed | Outside first release |
| Funnel | [Funnel](https://claude.com/marketplace/plugins/funnel) | [Funnel](https://openai.com/business/plugins/funnel) | — | Not needed | Outside first release |
| <img src="https://raw.githubusercontent.com/grafana/ai-marketplace/12be5634a492f73c189d466c5449d09b853ad7a4/plugins/grafana-cloud-mcp/assets/logo.svg" width="20" height="20" alt=""> Grafana Cloud | [Grafana Cloud](https://claude.com/marketplace/plugins/grafana-cloud) | [Grafana Cloud](https://openai.com/business/plugins/grafana-cloud) | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/1a01745b4fbcfb8d75f0f2a761024720abbd6cb2.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Harvey | [Harvey](https://claude.com/marketplace/plugins/harvey) | [Harvey](https://openai.com/business/plugins/harvey) | — | Not needed | Outside first release |
| HighQ | [HighQ](https://claude.com/marketplace/plugins/tr-highq) | [HighQ](https://openai.com/business/plugins/thomson-reuters-highq) | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/b5267ca87602feb30ec7d58addeab8fe5c4cdb02.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Honeycomb | [Honeycomb](https://claude.com/marketplace/plugins/honeycomb-connector) | [Honeycomb](https://openai.com/business/plugins/honeycomb) | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/563e3e6bb892c29c588285d2a5043d0ba4dfd778.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> iManage Work | [iManage Work](https://claude.com/marketplace/plugins/imanage) | [iManage Work](https://openai.com/business/plugins/imanage-work) | — | Not needed | Outside first release |
| Intapp Celeste | [Intapp Celeste](https://claude.com/marketplace/plugins/intapp-celeste) | [Intapp Celeste](https://openai.com/business/plugins/intapp-celeste) | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/4b4dffdb47d20c0879d8dee1d2922310cc21a5b8.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Interactive Brokers (IBKR) | [Interactive Brokers (IBKR)](https://claude.com/marketplace/plugins/interactive-brokers) | [Interactive Brokers (IBKR)](https://openai.com/business/plugins/interactive-brokers) | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/0ac1d5098007447f019dafd5d1c218e697131c3e.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Ironclad Contracts | [Ironclad Contracts](https://claude.com/marketplace/plugins/ironclad) | [Ironclad Contracts](https://openai.com/business/plugins/ironclad-contracts) | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/7ee466e550dcfc95a00e27a5de62adf9f33e2009.png?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Lattice | [Lattice](https://claude.com/marketplace/plugins/lattice) | [Lattice](https://openai.com/business/plugins/lattice) | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/a9c26b73ce0b40f44c2ae498cedd8be06ea98ad9.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Legal Data Hunter | [Legal Data Hunter](https://claude.com/marketplace/plugins/legal-data-hunter) | [Legal Data Hunter](https://openai.com/business/plugins/legal-data-hunter) | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/7b20f9196480c15f86ab13624e86175a1e83a60d.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> LegalZoom | [LegalZoom](https://claude.com/marketplace/plugins/legalzoom-connector) | [LegalZoom](https://openai.com/business/plugins/legalzoom) | — | Not needed | Outside first release |
| Legora | [Legora](https://claude.com/marketplace/plugins/legora) | [Legora](https://openai.com/business/plugins/legora) | — | Not needed | Outside first release |
| Litera | [Litera](https://claude.com/marketplace/plugins/litera) | [Litera](https://openai.com/business/plugins/litera) | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/a059e2dce522de7b5622b9f4c4fc46c90cdc45da.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> LSEG | [LSEG](https://claude.com/marketplace/plugins/london-stock-exchange-group) | [LSEG](https://openai.com/business/plugins/lseg) | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/ae52ff0a79f9931a66e34951f0b39f446244683d.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Malwarebytes | [Malwarebytes](https://claude.com/marketplace/plugins/malwarebytes) | [Malwarebytes](https://openai.com/business/plugins/malwarebytes) | — | Not needed | Outside first release |
| <img src="https://cdn.prod.website-files.com/627cdcca8bc0d25e49b26705/62bc0e0e1f862535209da6cd_Manatal%20logo%20256x256.png" width="20" height="20" alt=""> Manatal | [Manatal](https://claude.com/marketplace/plugins/manatal) | [Manatal](https://openai.com/business/plugins/manatal) | — | Not needed | Outside first release |
| Meltwater | [Meltwater](https://claude.com/marketplace/plugins/meltwater) | [Meltwater](https://openai.com/business/plugins/meltwater) | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/deb68dd6c8c5d8a1977abb1c58b2dcdc9b84aeb3.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Metaview | [Metaview](https://claude.com/marketplace/plugins/metaview) | [Metaview](https://openai.com/business/plugins/metaview) | — | Not needed | Outside first release |
| Microsoft Dataverse | [Microsoft Dataverse](https://claude.com/marketplace/plugins/dataverse-connector) | [Microsoft Dataverse](https://openai.com/business/plugins/microsoft-dataverse) | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/7d913baf73380480f41bf0e59bd256bd57aee77c.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Morningstar | [Morningstar](https://claude.com/marketplace/plugins/morningstar-connector) | [Morningstar](https://openai.com/business/plugins/morningstar) | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/39835a30d11b69a206a763bc55a12522f946afce.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> NetDocuments | [NetDocuments](https://claude.com/marketplace/plugins/netdocuments) | [NetDocuments](https://openai.com/business/plugins/netdocuments) | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/17d2eb1f1c9798167d013e7b634bf8f128225586.png?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Outreach | [Outreach](https://claude.com/marketplace/plugins/outreach) | [Outreach](https://openai.com/business/plugins/outreach) | — | Not needed | Outside first release |
| Patlytics | [Patlytics](https://claude.com/marketplace/plugins/patlytics) | [Patlytics](https://openai.com/business/plugins/patlytics) | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/62b738798cb3651cdae83bb154094bd0133119cd.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Pylon | [Pylon](https://claude.com/marketplace/plugins/pylon) | [Pylon](https://openai.com/business/plugins/pylon) | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/0149d4964b4cbf0fa2620c2cf7db843782dabab1.png?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Quartr | [Quartr](https://claude.com/marketplace/plugins/quartr) | [Quartr](https://openai.com/business/plugins/quartr) | — | Not needed | Outside first release |
| QuickStart | [QuickStart](https://claude.com/marketplace/plugins/quickstart) | [QuickStart](https://openai.com/business/plugins/oracle-netsuite-quickstart) | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/85bdce3034c990b3deffea060fc4b744c048c46c.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Relativity | [Relativity](https://claude.com/marketplace/plugins/relativity) | [Relativity](https://openai.com/business/plugins/relativity) | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/4f5e6308c9b060a94db01fd43eb89855c06080e1.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Rillet | [Rillet](https://claude.com/marketplace/plugins/rillet) | [Rillet](https://openai.com/business/plugins/rillet) | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/477839843c12ef16caecfb9f268685cd537f0ac6.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Salesloft | [Salesloft](https://claude.com/marketplace/plugins/salesloft) | [Salesloft](https://openai.com/business/plugins/salesloft) | — | Not needed | Outside first release |
| Sandstone | [Sandstone](https://claude.com/marketplace/plugins/sandstone) | [Sandstone](https://openai.com/business/plugins/sandstone) | — | Not needed | Outside first release |
| SciSpace | [SciSpace](https://claude.com/marketplace/plugins/scispace) | [SciSpace](https://openai.com/business/plugins/scispace) | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/2739dd738a15a7888267ca8fed434d10ad7d95e5.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Scite | [Scite](https://claude.com/marketplace/plugins/scite) | [Scite](https://openai.com/business/plugins/scite) | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/shutterstock.svg" width="20" height="20" alt=""> Shutterstock | [Shutterstock](https://claude.com/marketplace/plugins/shutterstock) | [Shutterstock](https://openai.com/business/plugins/shutterstock) | — | Not needed | Outside first release |
| Teamtailor | [Teamtailor](https://claude.com/marketplace/plugins/teamtailor) | [Teamtailor](https://openai.com/business/plugins/teamtailor) | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/f16d33eebc8bd1ed4173bb798c4a1d16c4692fea.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Third Bridge | [Third Bridge](https://claude.com/marketplace/plugins/third-bridge) | [Third Bridge](https://openai.com/business/plugins/third-bridge) | — | Not needed | Outside first release |
| Triple Whale | [Triple Whale](https://claude.com/marketplace/plugins/triple-whale) | [Triple Whale](https://openai.com/business/plugins/triple-whale) | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/e91994eb3c6cc9097c1ee0ece1151ae92d3300e6.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Unthread | [Unthread](https://claude.com/marketplace/plugins/unthread) | [Unthread](https://openai.com/business/plugins/unthread) | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/upwork.svg" width="20" height="20" alt=""> Upwork | [Upwork](https://claude.com/marketplace/plugins/upwork) | [Upwork](https://openai.com/business/plugins/upwork) | — | Not needed | Outside first release |
| Vanta | [Vanta](https://claude.com/marketplace/plugins/vanta-connector) | [Vanta](https://openai.com/business/plugins/vanta) | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/f4e416e3635b80335fd10dbd602a88caa4be89ab.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Wiley Scholar Gateway | [Wiley Scholar Gateway](https://claude.com/marketplace/plugins/scholar-gateway) | [Wiley Scholar Gateway](https://openai.com/business/plugins/scholar-gateway) | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/7dfdd86329de5a08d9c276529fa061f28fc033d2.png?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Windsor.ai | [Windsor.ai](https://claude.com/marketplace/plugins/windsor-ai-connector) | [Windsor.ai](https://openai.com/business/plugins/windsor-ai) | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/c7761cdd6c04ee7a4a1a4b0a389cf1dfa2f04031.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Wolfram | [Wolfram](https://claude.com/marketplace/plugins/wolfram) | [Wolfram](https://openai.com/business/plugins/wolfram) | — | Not needed | Outside first release |

</details>

## Other OpenAI listings (68)

<details><summary>Show comparison</summary>

| Service | Claude | OpenAI | OpenVoiceUI | Decision | Basis |
| --- | --- | --- | --- | --- | --- |
| Adobe Acrobat | — | [Adobe Acrobat](https://openai.com/business/plugins/adobe-acrobat) | — | Not needed | Outside first release |
| Adobe Express | — | [Adobe Express](https://openai.com/business/plugins/adobe-express) | — | Not needed | Outside first release |
| AgencyAnalytics | — | [AgencyAnalytics](https://openai.com/business/plugins/agencyanalytics) | — | Not needed | Outside first release |
| Amplemarket | — | [Amplemarket](https://openai.com/business/plugins/amplemarket) | — | Not needed | Outside first release |
| Audioscrape | — | [Audioscrape](https://openai.com/business/plugins/audioscrape) | — | Not needed | Outside first release |
| AWS Core | — | [AWS Core](https://openai.com/business/plugins/aws-core) | — | Not needed | Outside first release |
| AWS Data Analytics | — | [AWS Data Analytics](https://openai.com/business/plugins/aws-data-analytics) | — | Not needed | Outside first release |
| Azure Cosmos DB | — | [Azure Cosmos DB](https://openai.com/business/plugins/microsoft-azure-cosmosdb) | — | Not needed | Outside first release |
| ChatGPT Ads Manager | — | [ChatGPT Ads Manager](https://openai.com/business/plugins/chatgpt-ads-manager) | — | Not needed | Outside first release |
| Client Keeper Real Estate CRM | — | [Client Keeper Real Estate CRM](https://openai.com/business/plugins/client-keeper) | — | Not needed | Outside first release |
| Cloze | — | [Cloze](https://openai.com/business/plugins/cloze) | — | Not needed | Outside first release |
| Codex Security | — | [Codex Security](https://openai.com/business/plugins/codex-security) | — | Not needed | Outside first release |
| Coursera Learning | — | [Coursera Learning](https://openai.com/business/plugins/coursera-learning) | — | Not needed | Outside first release |
| Creative Production | — | [Creative Production](https://openai.com/business/plugins/creative-production) | — | Not needed | Outside first release |
| Data | — | [Data](https://openai.com/business/plugins/data) | — | Not needed | Outside first release |
| DeepJudge | — | [DeepJudge](https://openai.com/business/plugins/deepjudge) | — | Not needed | Outside first release |
| Double | — | [Double](https://openai.com/business/plugins/double) | — | Not needed | Outside first release |
| EasyReply | — | [EasyReply](https://openai.com/business/plugins/easyreply) | — | Not needed | Outside first release |
| Explain Video Generator | — | [Explain Video Generator](https://openai.com/business/plugins/explain-video-generator) | — | Not needed | Outside first release |
| GC AI | — | [GC AI](https://openai.com/business/plugins/gc-ai) | — | Not needed | Outside first release |
| Gleap | — | [Gleap](https://openai.com/business/plugins/gleap) | — | Not needed | Outside first release |
| GSC Wizard - SEO analysis | — | [GSC Wizard - SEO analysis](https://openai.com/business/plugins/gsc-wizard) | — | Not needed | Outside first release |
| Higgsfield | — | [Higgsfield](https://openai.com/business/plugins/higgsfield) | — | Not needed | Outside first release |
| Ignition | — | [Ignition](https://openai.com/business/plugins/ignition) | — | Not needed | Outside first release |
| invideo | — | [invideo](https://openai.com/business/plugins/invideo) | — | Not needed | Outside first release |
| Jiminny | — | [Jiminny](https://openai.com/business/plugins/jiminny) | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/khanacademy.svg" width="20" height="20" alt=""> Khan Academy | — | [Khan Academy](https://openai.com/business/plugins/khan-academy) | — | Not needed | Outside first release |
| Kling AI for Terminal | — | [Kling AI for Terminal](https://openai.com/business/plugins/kling-ai) | — | Not needed | Outside first release |
| Krea | — | [Krea](https://openai.com/business/plugins/krea) | — | Not needed | Outside first release |
| Laurel | — | [Laurel](https://openai.com/business/plugins/laurel) | — | Not needed | Outside first release |
| Life Sciences NGS Analysis | — | [Life Sciences NGS Analysis](https://openai.com/business/plugins/life-sciences-ngs-analysis) | — | Not needed | Outside first release |
| Lofty | — | [Lofty](https://openai.com/business/plugins/lofty) | — | Not needed | Outside first release |
| Magnific | — | [Magnific](https://openai.com/business/plugins/magnific) | — | Not needed | Outside first release |
| Marketing | — | [Marketing](https://openai.com/business/plugins/marketing) | — | Not needed | Outside first release |
| Microsoft Power BI | — | [Microsoft Power BI](https://openai.com/business/plugins/microsoft-power-bi) | — | Not needed | Outside first release |
| Midpage Legal Research: US Law | — | [Midpage Legal Research: US Law](https://openai.com/business/plugins/midpage) | — | Not needed | Outside first release |
| monday CRM | — | [monday CRM](https://openai.com/business/plugins/monday-crm) | — | Not needed | Outside first release |
| Muninx | — | [Muninx](https://openai.com/business/plugins/muninx) | — | Not needed | Outside first release |
| NetSuite AI Companion | — | [NetSuite AI Companion](https://openai.com/business/plugins/oracle-netsuite-ai-companion) | — | Not needed | Outside first release |
| NetSuite Finance Analyst | — | [NetSuite Finance Analyst](https://openai.com/business/plugins/oracle-netsuite-finance-analyst) | — | Not needed | Outside first release |
| NetSuite SuiteCloud | — | [NetSuite SuiteCloud](https://openai.com/business/plugins/oracle-netsuite-suitecloud) | — | Not needed | Outside first release |
| NetSuite SuiteSkills | — | [NetSuite SuiteSkills](https://openai.com/business/plugins/oracle-netsuite-suiteskills) | — | Not needed | Outside first release |
| NVIDIA Skills | — | [NVIDIA Skills](https://openai.com/business/plugins/nvidia-skills) | — | Not needed | Outside first release |
| OpenAI Certified | — | [OpenAI Certified](https://openai.com/business/plugins/openai-certified) | — | Not needed | Outside first release |
| Oracle Analytics | — | [Oracle Analytics](https://openai.com/business/plugins/oracle-analytics-cloud) | — | Not needed | Outside first release |
| Pedra | — | [Pedra](https://openai.com/business/plugins/pedra) | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/picsart.svg" width="20" height="20" alt=""> Picsart | — | [Picsart](https://openai.com/business/plugins/picsart) | — | Not needed | Outside first release |
| PitchBook | — | [PitchBook](https://openai.com/business/plugins/pitchbook) | — | Not needed | Outside first release |
| Product Design | — | [Product Design](https://openai.com/business/plugins/product-design) | — | Not needed | Outside first release |
| QuickStage | — | [QuickStage](https://openai.com/business/plugins/quickstage) | — | Not needed | Outside first release |
| Real Estate Agent | — | [Real Estate Agent](https://openai.com/business/plugins/real-estate-agent) | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/redis.svg" width="20" height="20" alt=""> Redis | — | [Redis](https://openai.com/business/plugins/redis) | — | Not needed | Outside first release |
| Respond.io | — | [Respond.io](https://openai.com/business/plugins/respond-io) | — | Not needed | Outside first release |
| Rox | — | [Rox](https://openai.com/business/plugins/rox) | — | Not needed | Outside first release |
| S&amp;P Global - Deterministic | — | [S&amp;P Global - Deterministic](https://openai.com/business/plugins/sp-global-deterministic) | — | Not needed | Outside first release |
| Sales | — | [Sales](https://openai.com/business/plugins/sales) | — | Not needed | Outside first release |
| Sider Scholar | — | [Sider Scholar](https://openai.com/business/plugins/sider-scholar) | — | Not needed | Outside first release |
| Streak | — | [Streak](https://openai.com/business/plugins/streak) | — | Not needed | Outside first release |
| Support Ticket Validator | — | [Support Ticket Validator](https://openai.com/business/plugins/support-ticket-validator) | — | Not needed | Outside first release |
| Tableau | — | [Tableau](https://openai.com/business/plugins/tableau) | — | Not needed | Outside first release |
| Text | — | [Text](https://openai.com/business/plugins/text) | — | Not needed | Outside first release |
| Transkriptor | — | [Transkriptor](https://openai.com/business/plugins/transkriptor) | — | Not needed | Outside first release |
| Trellis Law | — | [Trellis Law](https://openai.com/business/plugins/trellis-law) | — | Not needed | Outside first release |
| Twilio Developer Kit | — | [Twilio Developer Kit](https://openai.com/business/plugins/twilio-developer-kit) | — | Not needed | Outside first release |
| UniCourt | — | [UniCourt](https://openai.com/business/plugins/unicourt) | — | Not needed | Outside first release |
| VEED Video Generator | — | [VEED Video Generator](https://openai.com/business/plugins/veed-video-generator) | — | Not needed | Outside first release |
| Ventor | — | [Ventor](https://openai.com/business/plugins/ventor) | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/zotero.svg" width="20" height="20" alt=""> Zotero | — | [Zotero](https://openai.com/business/plugins/zotero) | — | Not needed | Outside first release |

</details>

## Other Claude listings (987)

<details><summary>Show comparison</summary>

| Service | Claude | OpenAI | OpenVoiceUI | Decision | Basis |
| --- | --- | --- | --- | --- | --- |
| <img src="https://assets.claude.com/ad0fabebc5f5a96f66f8d418fb0308f0372c4145.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> 1Password | [1Password](https://claude.com/marketplace/plugins/1password-connector) | — | — | Not needed | Outside first release |
| 8am MyCase | [8am MyCase](https://claude.com/marketplace/plugins/8am-mycase) | — | — | Not needed | Outside first release |
| <img src="https://framerusercontent.com/images/iqEm7ZRoZDFODBSqJVZqwBOutY.png" width="20" height="20" alt=""> Abacum | [Abacum](https://claude.com/marketplace/plugins/abacum-ai) | — | — | Not needed | Outside first release |
| Abency | [Abency](https://claude.com/marketplace/plugins/abency) | — | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/accuweather.svg" width="20" height="20" alt=""> AccuWeather® | [AccuWeather®](https://claude.com/marketplace/plugins/accuweather) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/53b996574a510261449a15be4f66b5d6cbab8d75.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Actively | [Actively](https://claude.com/marketplace/plugins/actively) | — | — | Not needed | Outside first release |
| <img src="https://raw.githubusercontent.com/adaptionlabs/adaption-claude-plugin/main/icon.png" width="20" height="20" alt=""> Adaption | [Adaption](https://claude.com/marketplace/plugins/adaption) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/73fb34c4126e99aa21f0f63e48c061963454ee06.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Addepar MCP | [Addepar MCP](https://claude.com/marketplace/plugins/addepar) | — | — | Not needed | Outside first release |
| Addgene | [Addgene](https://claude.com/marketplace/plugins/addgene) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/c4b6418a1e6b6ae317967d5115393213266a3b57.png?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> AdisInsight | [AdisInsight](https://claude.com/marketplace/plugins/adisinsight-connector) | — | — | Not needed | Outside first release |
| ADITUS Evo | [ADITUS Evo](https://claude.com/marketplace/plugins/aditus-evo) | — | — | Not needed | Outside first release |
| Adobe Customer Journey Analytics | [Adobe Customer Journey Analytics](https://claude.com/marketplace/plugins/adobe-cja) | — | — | Not needed | Outside first release |
| Adobe CX Enterprise Coworker | [Adobe CX Enterprise Coworker](https://claude.com/marketplace/plugins/adobe-marketing-agent) | — | — | Not needed | Outside first release |
| Adobe Experience Manager | [Adobe Experience Manager](https://claude.com/marketplace/plugins/adobe-experience-manager) | — | — | Not needed | Outside first release |
| Adobe Journey Optimizer | [Adobe Journey Optimizer](https://claude.com/marketplace/plugins/adobe-journey-optimizer) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/ab6d415c10d912cd2d45a734c2353daa1c78363e.png?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Adobe Workfront | [Adobe Workfront](https://claude.com/marketplace/plugins/adobe-workfront) | — | — | Not needed | Outside first release |
| <img src="https://storage.googleapis.com/adspirer-images-v1/brand/adspirer-logo-square.png" width="20" height="20" alt=""> Adspirer Ads &amp; Performance Marketing Agent | [Adspirer Ads &amp; Performance Marketing Agent](https://claude.com/marketplace/plugins/adspirer-ads-performance-marketing-agent) | — | — | Not needed | Outside first release |
| <img src="https://storage.googleapis.com/adspirer-images-v1/Brand%20%26%20Assets/icons/Adspirer.png" width="20" height="20" alt=""> Adspirer Marketing Analytics &amp; Attribution | [Adspirer Marketing Analytics &amp; Attribution](https://claude.com/marketplace/plugins/adspirer-marketing-analytics-attribution) | — | — | Not needed | Outside first release |
| <img src="https://storage.googleapis.com/adspirer-images-v1/Brand%20%26%20Assets/icons/Adspirer.png" width="20" height="20" alt=""> Adspirer Retail Media Ads | [Adspirer Retail Media Ads](https://claude.com/marketplace/plugins/adspirer-retail-media-ads) | — | — | Not needed | Outside first release |
| <img src="https://storage.googleapis.com/adspirer-images-v1/Brand%20%26%20Assets/icons/Adspirer.png" width="20" height="20" alt=""> Adspirer Search Ads | [Adspirer Search Ads](https://claude.com/marketplace/plugins/adspirer-search-ads-connector) | — | — | Not needed | Outside first release |
| <img src="https://storage.googleapis.com/adspirer-images-v1/Brand%20%26%20Assets/icons/Adspirer.png" width="20" height="20" alt=""> Adspirer Social Ads | [Adspirer Social Ads](https://claude.com/marketplace/plugins/adspirer-social-ads-connector) | — | — | Not needed | Outside first release |
| AdvisorWorld Reference Data | [AdvisorWorld Reference Data](https://claude.com/marketplace/plugins/advisorworld-reference-data) | — | — | Not needed | Outside first release |
| AdWhispr Ads | [AdWhispr Ads](https://claude.com/marketplace/plugins/adwhispr-ads) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/fab1e9328a2577dcb100448459287d8aea8db56f.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Affinity | [Affinity](https://claude.com/marketplace/plugins/affinity) | — | — | Not needed | Outside first release |
| AfterShip Channels for TikTok Shop | [AfterShip Channels for TikTok Shop](https://claude.com/marketplace/plugins/aftership-channels-for-tiktok-shop) | — | — | Not needed | Outside first release |
| AfterShip Post-Purchase | [AfterShip Post-Purchase](https://claude.com/marketplace/plugins/aftership-post-purchase) | — | — | Not needed | Outside first release |
| AgentPhone | [AgentPhone](https://claude.com/marketplace/plugins/agentphone) | — | — | Not needed | Outside first release |
| Agility CMS | [Agility CMS](https://claude.com/marketplace/plugins/agility-cms-connector) | — | — | Not needed | Outside first release |
| agri-mcp.tcit.cl | [agri-mcp.tcit.cl](https://claude.com/marketplace/plugins/agri-mcp-tcit-cl) | — | — | Not needed | Outside first release |
| AI Producer by OpusClip | [AI Producer by OpusClip](https://claude.com/marketplace/plugins/ai-producer-by-opusclip-connector) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/fdfd643597c51986382a35bb4d662d91ff5b4dd2.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Aiera | [Aiera](https://claude.com/marketplace/plugins/aiera) | — | — | Not needed | Outside first release |
| Airfield Directory | [Airfield Directory](https://claude.com/marketplace/plugins/airfield-directory) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/8554b5509e30589953ca5ae139d37fa774c1d09e.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> AirOps | [AirOps](https://claude.com/marketplace/plugins/airops) | — | — | Not needed | Outside first release |
| Airwallex | [Airwallex](https://claude.com/marketplace/plugins/airwallex-c8725a) | — | — | Not needed | Outside first release |
| Airwallex Developer | [Airwallex Developer](https://claude.com/marketplace/plugins/airwallex-connector) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/97fa218c174eb272df4295f7350112c7ed9be0b5.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Aiwyn Tax (formerly Column Tax) | [Aiwyn Tax (formerly Column Tax)](https://claude.com/marketplace/plugins/aiwyn-tax) | — | — | Not needed | Outside first release |
| Akil — New York City | [Akil — New York City](https://claude.com/marketplace/plugins/akil-nyc) | — | — | Not needed | Outside first release |
| Aleph | [Aleph](https://claude.com/marketplace/plugins/aleph) | — | — | Not needed | Outside first release |
| ALL Accor | [ALL Accor](https://claude.com/marketplace/plugins/all-accor) | — | — | Not needed | Outside first release |
| Allium | [Allium](https://claude.com/marketplace/plugins/allium-connector) | — | — | Not needed | Outside first release |
| Allo | [Allo](https://claude.com/marketplace/plugins/allo) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/50afe60d8823ba81e9343bc066bf19aa40e1b76a.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> AllTrails | [AllTrails](https://claude.com/marketplace/plugins/alltrails) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/c4ef5933e0c03d9668a718dfe14a5cfa09150d92.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Alma | [Alma](https://claude.com/marketplace/plugins/alma) | — | — | Not needed | Outside first release |
| Alpha Vantage MCP Server | [Alpha Vantage MCP Server](https://claude.com/marketplace/plugins/alpha-vantage) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/88798c60daa938b62bd4cd338a2a8ba19238177a.png?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> alphaXiv | [alphaXiv](https://claude.com/marketplace/plugins/alphaxiv) | — | — | Not needed | Outside first release |
| Alpic | [Alpic](https://claude.com/marketplace/plugins/alpic) | — | — | Not needed | Outside first release |
| Amass Connector | [Amass Connector](https://claude.com/marketplace/plugins/amass) | — | — | Not needed | Outside first release |
| Amazon Selling Partner | [Amazon Selling Partner](https://claude.com/marketplace/plugins/amazon-selling-partner-connector) | — | — | Not needed | Outside first release |
| Ambiguous | [Ambiguous](https://claude.com/marketplace/plugins/ambiguous) | — | — | Not needed | Outside first release |
| Ample Computer | [Ample Computer](https://claude.com/marketplace/plugins/ample-computer) | — | — | Not needed | Outside first release |
| AngelList | [AngelList](https://claude.com/marketplace/plugins/angellist) | — | — | Not needed | Outside first release |
| Anrok | [Anrok](https://claude.com/marketplace/plugins/anrok) | — | — | Not needed | Outside first release |
| <img src="https://storage.googleapis.com/media-assets-299d7136-cb52-d546-ee02-34bc1307c35f/mcp-directory/icons/economic-index.svg" width="20" height="20" alt=""> Anthropic Economic Index | [Anthropic Economic Index](https://claude.com/marketplace/plugins/economic-index) | — | — | Not needed | Outside first release |
| AnythingMCP | [AnythingMCP](https://claude.com/marketplace/plugins/anythingmcp) | — | — | Not needed | Outside first release |
| Apify | [Apify](https://claude.com/marketplace/plugins/apify-773fbb) | — | — | Not needed | Outside first release |
| App Builder by Jotform | [App Builder by Jotform](https://claude.com/marketplace/plugins/jotform-apps) | — | — | Not needed | Outside first release |
| AppFolio Realm-X | [AppFolio Realm-X](https://claude.com/marketplace/plugins/appfolio-realm-x) | — | — | Not needed | Outside first release |
| Aptus.AI - NextOS | [Aptus.AI - NextOS](https://claude.com/marketplace/plugins/aptus-ai-nextos) | — | — | Not needed | Outside first release |
| ARAG Spain Insurance Products | [ARAG Spain Insurance Products](https://claude.com/marketplace/plugins/arag-spain-insurance) | — | — | Not needed | Outside first release |
| Arca FDA, Trials &amp; PubMed | [Arca FDA, Trials &amp; PubMed](https://claude.com/marketplace/plugins/arca-life-sciences) | — | — | Not needed | Outside first release |
| Archera | [Archera](https://claude.com/marketplace/plugins/archera) | — | — | Not needed | Outside first release |
| Areta | [Areta](https://claude.com/marketplace/plugins/areta) | — | — | Not needed | Outside first release |
| Ask Analytics | [Ask Analytics](https://claude.com/marketplace/plugins/ask-analytics) | — | — | Not needed | Outside first release |
| Astravue App | [Astravue App](https://claude.com/marketplace/plugins/astravue) | — | — | Not needed | Outside first release |
| athenahealth (beta) | [athenahealth (beta)](https://claude.com/marketplace/plugins/athenahealth) | — | — | Not needed | Outside first release |
| AthenaHQ | [AthenaHQ](https://claude.com/marketplace/plugins/athenahq) | — | — | Not needed | Outside first release |
| athletedata | [athletedata](https://claude.com/marketplace/plugins/athletedata) | — | — | Not needed | Outside first release |
| Atlar | [Atlar](https://claude.com/marketplace/plugins/atlar) | — | — | Not needed | Outside first release |
| atlasFindings | [atlasFindings](https://claude.com/marketplace/plugins/atlasfindings) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/d5c2a4f80bae3f6371a4268b6c41c113a3daface.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Attention | [Attention](https://claude.com/marketplace/plugins/attention) | — | — | Not needed | Outside first release |
| Attentive | [Attentive](https://claude.com/marketplace/plugins/attentive) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/c94be556da446b3e191bc435a254f536c1348c9f.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Audible | [Audible](https://claude.com/marketplace/plugins/audible) | — | — | Not needed | Outside first release |
| august | [august](https://claude.com/marketplace/plugins/august-digital-twins) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/bd6e897c8c37f73314a3544d8f484b7cf6bf2060.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Aura | [Aura](https://claude.com/marketplace/plugins/aura) | — | — | Not needed | Outside first release |
| AUTONOMAD | [AUTONOMAD](https://claude.com/marketplace/plugins/autonomad) | — | — | Not needed | Outside first release |
| AutoRFP.ai | [AutoRFP.ai](https://claude.com/marketplace/plugins/autorfp-ai) | — | — | Not needed | Outside first release |
| Autosheet | [Autosheet](https://claude.com/marketplace/plugins/autosheet) | — | — | Not needed | Outside first release |
| auxi | [auxi](https://claude.com/marketplace/plugins/auxi) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/b6bd532add1b742c1db2e333ccefe82d555f4b95.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> AWS Marketplace | [AWS Marketplace](https://claude.com/marketplace/plugins/aws-marketplace) | — | — | Not needed | Outside first release |
| <img src="https://a0.awsstatic.com/libra-css/images/logos/aws_logo_smile_179x109.png" width="20" height="20" alt=""> AWS MCP | [AWS MCP](https://claude.com/marketplace/plugins/aws-mcp) | — | — | Not needed | Outside first release |
| <img src="https://a0.awsstatic.com/libra-css/images/site/touch-icon-ipad-144-smile.png" width="20" height="20" alt=""> AWS Web Search | [AWS Web Search](https://claude.com/marketplace/plugins/aws-web-search) | — | — | Not needed | Outside first release |
| Badger Maps (Standard) | [Badger Maps (Standard)](https://claude.com/marketplace/plugins/badger-maps-standard) | — | — | Not needed | Outside first release |
| Bajaj Finance | [Bajaj Finance](https://claude.com/marketplace/plugins/bajaj-finance) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/3d676d4cd90f3e876d4ac8fbb3ab8314b8497c22.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Base44 | [Base44](https://claude.com/marketplace/plugins/base44-connector) | — | — | Not needed | Outside first release |
| Beautiful.ai MCP | [Beautiful.ai MCP](https://claude.com/marketplace/plugins/beautiful-ai-v2) | — | — | Not needed | Outside first release |
| Belvo MCP | [Belvo MCP](https://claude.com/marketplace/plugins/belvo) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/1c981e9efbfd8c98ff0d86054d0c54defbd9c951.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Benchling | [Benchling](https://claude.com/marketplace/plugins/benchling) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/9ea87539ff2c6fe9b28eb3adfa2196b6f3d4ec32.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Benevity | [Benevity](https://claude.com/marketplace/plugins/benevity) | — | — | Not needed | Outside first release |
| Bigdata.com | [Bigdata.com](https://claude.com/marketplace/plugins/bigdata) | — | — | Not needed | Outside first release |
| BiggerPockets | [BiggerPockets](https://claude.com/marketplace/plugins/biggerpockets) | — | — | Not needed | Outside first release |
| Bigin by Zoho CRM | [Bigin by Zoho CRM](https://claude.com/marketplace/plugins/bigin-zohomcp-com) | — | — | Not needed | Outside first release |
| BillingMart | [BillingMart](https://claude.com/marketplace/plugins/billingmart) | — | — | Not needed | Outside first release |
| <img src="https://storage.googleapis.com/media-assets-299d7136-cb52-d546-ee02-34bc1307c35f/mcp-directory/icons/biorxiv.png" width="20" height="20" alt=""> bioRxiv | [bioRxiv](https://claude.com/marketplace/plugins/biorxiv-connector) | — | — | Not needed | Outside first release |
| Bird | [Bird](https://claude.com/marketplace/plugins/bird) | — | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/bitdefender.svg" width="20" height="20" alt=""> Bitdefender | [Bitdefender](https://claude.com/marketplace/plugins/bitdefender) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/69f10f32bdc04878e635ec020ec4d81b8ec68ba6.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Bitly | [Bitly](https://claude.com/marketplace/plugins/bitly) | — | — | Not needed | Outside first release |
| Bitmovin | [Bitmovin](https://claude.com/marketplace/plugins/bitmovin-connector) | — | — | Not needed | Outside first release |
| Bitpanda | [Bitpanda](https://claude.com/marketplace/plugins/bitpanda) | — | — | Not needed | Outside first release |
| Bitrise MCP | [Bitrise MCP](https://claude.com/marketplace/plugins/bitrise-mcp) | — | — | Not needed | Outside first release |
| Bitsight | [Bitsight](https://claude.com/marketplace/plugins/bitsight) | — | — | Not needed | Outside first release |
| Black Diamond | [Black Diamond](https://claude.com/marketplace/plugins/black-diamond) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/0bd022620c4d79a2b3a434fe6c111a25008a840b.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Blackbaud | [Blackbaud](https://claude.com/marketplace/plugins/blackbaud) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/f1b1e7da13cf74e3bf008094d9452a58c29acab6.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> BlackRock Advisor Center | [BlackRock Advisor Center](https://claude.com/marketplace/plugins/blackrock-advisor-center-connector) | — | — | Not needed | Outside first release |
| Blackthorn Forge MCP for Native Salesforce Event Management | [Blackthorn Forge MCP for Native Salesforce Event Management](https://claude.com/marketplace/plugins/blackthorn-beacon-event-management-for-salesforce) | — | — | Not needed | Outside first release |
| Blaze SQL | [Blaze SQL](https://claude.com/marketplace/plugins/blaze-sql) | — | — | Not needed | Outside first release |
| Bling MCP | [Bling MCP](https://claude.com/marketplace/plugins/bling-mcp) | — | — | Not needed | Outside first release |
| Bloomberg Law | [Bloomberg Law](https://claude.com/marketplace/plugins/bloomberg-law) | — | — | Not needed | Outside first release |
| Bluefish | [Bluefish](https://claude.com/marketplace/plugins/bluefish) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/e4dd9d4154f09ba2ee79a95789878413b3c3b362.png?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> BoardWise | [BoardWise](https://claude.com/marketplace/plugins/boardwise) | — | — | Not needed | Outside first release |
| bolna | [bolna](https://claude.com/marketplace/plugins/bolna) | — | — | Not needed | Outside first release |
| Bonsai | [Bonsai](https://claude.com/marketplace/plugins/bonsai) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/8ebae40f57c0a2e9e2d236e42a75b760e051741b.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Booking.com | [Booking.com](https://claude.com/marketplace/plugins/booking) | — | — | Not needed | Outside first release |
| Bota | [Bota](https://claude.com/marketplace/plugins/bota) | — | — | Not needed | Outside first release |
| Botify MCP | [Botify MCP](https://claude.com/marketplace/plugins/botify-mcp) | — | — | Not needed | Outside first release |
| Brand24 | [Brand24](https://claude.com/marketplace/plugins/pending-brand24) | — | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/brandfetch.svg" width="20" height="20" alt=""> Brandfetch | [Brandfetch](https://claude.com/marketplace/plugins/brandfetch) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/0e31ce8fa7d3362e3171925cb4d7b6310bba8849.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Braze | [Braze](https://claude.com/marketplace/plugins/braze) | — | — | Not needed | Outside first release |
| Breezing | [Breezing](https://claude.com/marketplace/plugins/breezing) | — | — | Not needed | Outside first release |
| Breezy HR MCP | [Breezy HR MCP](https://claude.com/marketplace/plugins/breezy-hr-mcp) | — | — | Not needed | Outside first release |
| Brek - Hotel Wholesale Booking | [Brek - Hotel Wholesale Booking](https://claude.com/marketplace/plugins/brek-hotel-wholesale-booking) | — | — | Not needed | Outside first release |
| Brightcove | [Brightcove](https://claude.com/marketplace/plugins/brightcove) | — | — | Not needed | Outside first release |
| Brightdeck | [Brightdeck](https://claude.com/marketplace/plugins/brightdeck-ai) | — | — | Not needed | Outside first release |
| Brightflag | [Brightflag](https://claude.com/marketplace/plugins/brightflag) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/f12570fd98b79590cd9794ef14f2285f83aa57ab.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> BrightHire | [BrightHire](https://claude.com/marketplace/plugins/brighthire) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/d4f1b6612747e1927d4f6bc17569335a3b6bc058.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Brisk Teaching | [Brisk Teaching](https://claude.com/marketplace/plugins/brisk-teaching) | — | — | Not needed | Outside first release |
| Bronto | [Bronto](https://claude.com/marketplace/plugins/bronto) | — | — | Not needed | Outside first release |
| BrowserStack | [BrowserStack](https://claude.com/marketplace/plugins/mcp-browserstack-com) | — | — | Not needed | Outside first release |
| Bubble | [Bubble](https://claude.com/marketplace/plugins/bubble-mcp) | — | — | Not needed | Outside first release |
| BWG Global Research | [BWG Global Research](https://claude.com/marketplace/plugins/bwg-global-research) | — | — | Not needed | Outside first release |
| Cafeteria | [Cafeteria](https://claude.com/marketplace/plugins/cafeteria) | — | — | Not needed | Outside first release |
| Caffeine | [Caffeine](https://claude.com/marketplace/plugins/caffeine) | — | — | Not needed | Outside first release |
| CAISey | [CAISey](https://claude.com/marketplace/plugins/caisey) | — | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/campaignmonitor.svg" width="20" height="20" alt=""> Campaign Monitor | [Campaign Monitor](https://claude.com/marketplace/plugins/campaign-monitor) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/1ed68b6f676dcd577ed2310a5b379f742a087ba5.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Canary Data | [Canary Data](https://claude.com/marketplace/plugins/canary-data) | — | — | Not needed | Outside first release |
| Candid | [Candid](https://claude.com/marketplace/plugins/candid) | — | — | Not needed | Outside first release |
| Capital Group | [Capital Group](https://claude.com/marketplace/plugins/capital-group) | — | — | Not needed | Outside first release |
| Carbon Arc | [Carbon Arc](https://claude.com/marketplace/plugins/carbonarc) | — | — | Not needed | Outside first release |
| Cardboard | [Cardboard](https://claude.com/marketplace/plugins/cardboard) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/ce576a50328fcc98d269a0ea29c4a576fb69b043.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> CargoAi | [CargoAi](https://claude.com/marketplace/plugins/cargoai) | — | — | Not needed | Outside first release |
| CarGurus | [CarGurus](https://claude.com/marketplace/plugins/cargurus) | — | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/carrefour.svg" width="20" height="20" alt=""> Carrefour | [Carrefour](https://claude.com/marketplace/plugins/carrefour) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/0a66a6ed705003f11055137b2db1bc6492971571.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Carta | [Carta](https://claude.com/marketplace/plugins/carta) | — | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/carto.svg" width="20" height="20" alt=""> CARTO | [CARTO](https://claude.com/marketplace/plugins/carto) | — | — | Not needed | Outside first release |
| Cashfree | [Cashfree](https://claude.com/marketplace/plugins/cashfree) | — | — | Not needed | Outside first release |
| Catalyst by Zoho | [Catalyst by Zoho](https://claude.com/marketplace/plugins/catalyst-by-zoho-connector) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/47252a8cecd4c7d9f1f4560087d5c1f941bc63d4.png?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> CB Insights | [CB Insights](https://claude.com/marketplace/plugins/cb-insights) | — | — | Not needed | Outside first release |
| CData Connect AI | [CData Connect AI](https://claude.com/marketplace/plugins/cdata-connect-ai) | — | — | Not needed | Outside first release |
| Celigo | [Celigo](https://claude.com/marketplace/plugins/celigo-connector) | — | — | Not needed | Outside first release |
| Ceviche | [Ceviche](https://claude.com/marketplace/plugins/ceviche) | — | — | Not needed | Outside first release |
| Chamelio | [Chamelio](https://claude.com/marketplace/plugins/chamelio) | — | — | Not needed | Outside first release |
| Chargebee | [Chargebee](https://claude.com/marketplace/plugins/chargebee) | — | — | Not needed | Outside first release |
| Chariot | [Chariot](https://claude.com/marketplace/plugins/chariot) | — | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/chartmogul.svg" width="20" height="20" alt=""> ChartMogul | [ChartMogul](https://claude.com/marketplace/plugins/chartmogul) | — | — | Not needed | Outside first release |
| Chaser | [Chaser](https://claude.com/marketplace/plugins/chaser) | — | — | Not needed | Outside first release |
| Chatbase | [Chatbase](https://claude.com/marketplace/plugins/chatbase) | — | — | Not needed | Outside first release |
| Check | [Check](https://claude.com/marketplace/plugins/pending-check) | — | — | Not needed | Outside first release |
| Checkatrade | [Checkatrade](https://claude.com/marketplace/plugins/checkatrade) | — | — | Not needed | Outside first release |
| Checkly | [Checkly](https://claude.com/marketplace/plugins/checkly-mcp) | — | — | Not needed | Outside first release |
| <img src="https://cdn.prod.website-files.com/64db80a5e88c6b1723ff760b/652d4e6c02966c743d614ba5_Webclip.png" width="20" height="20" alt=""> Checkout.com | [Checkout.com](https://claude.com/marketplace/plugins/checkout-com) | — | — | Not needed | Outside first release |
| <img src="https://storage.googleapis.com/media-assets-299d7136-cb52-d546-ee02-34bc1307c35f/mcp-directory/icons/chembl.png" width="20" height="20" alt=""> ChEMBL | [ChEMBL](https://claude.com/marketplace/plugins/chembl-connector) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/5b3ea3521eeead339a9523daa988775993d60934.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Chronograph | [Chronograph](https://claude.com/marketplace/plugins/chronograph) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/7ae7d5d816879215f799ba6f969235b2b7fcf613.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Circleback | [Circleback](https://claude.com/marketplace/plugins/circleback-connector) | — | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/circleci.svg" width="20" height="20" alt=""> CircleCI | [CircleCI](https://claude.com/marketplace/plugins/circleci) | — | — | Not needed | Outside first release |
| CiteLLM | [CiteLLM](https://claude.com/marketplace/plugins/citellm-connector) | — | — | Not needed | Outside first release |
| Civic IQ | [Civic IQ](https://claude.com/marketplace/plugins/civic-iq) | — | — | Not needed | Outside first release |
| Civitatis | [Civitatis](https://claude.com/marketplace/plugins/civitatis) | — | — | Not needed | Outside first release |
| Claap | [Claap](https://claude.com/marketplace/plugins/claap) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/0bd8d26ba6a35b054424c9ce5f8f508497117455.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Clarify | [Clarify](https://claude.com/marketplace/plugins/clarify) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/dce5b1d1c9c085d743153348ab17c21cf805bb86.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Clarity AI | [Clarity AI](https://claude.com/marketplace/plugins/clarity-ai) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/116cf01885da41321a111f523c8783e5d828726a.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Clarivate IPOne CompuMark Trademarks | [Clarivate IPOne CompuMark Trademarks](https://claude.com/marketplace/plugins/clarivate-compumark) | — | — | Not needed | Outside first release |
| Claude Academy | [Claude Academy](https://claude.com/marketplace/plugins/claude-academy) | — | — | Not needed | Outside first release |
| Claude Motion to Mirage | [Claude Motion to Mirage](https://claude.com/marketplace/plugins/claude-motion-to-mirage) | — | — | Not needed | Outside first release |
| Clear Street | [Clear Street](https://claude.com/marketplace/plugins/clearstreet) | — | — | Not needed | Outside first release |
| Clear Street Studio | [Clear Street Studio](https://claude.com/marketplace/plugins/clear-street-studio) | — | — | Not needed | Outside first release |
| Clerq MCP | [Clerq MCP](https://claude.com/marketplace/plugins/clerq-mcp) | — | — | Not needed | Outside first release |
| ClickFunnels | [ClickFunnels](https://claude.com/marketplace/plugins/clickfunnels) | — | — | Not needed | Outside first release |
| <img src="https://storage.googleapis.com/media-assets-299d7136-cb52-d546-ee02-34bc1307c35f/mcp-directory/icons/clinical-trials.png" width="20" height="20" alt=""> Clinical Trials | [Clinical Trials](https://claude.com/marketplace/plugins/clinical-trials-connector) | — | — | Not needed | Outside first release |
| CloudBees Unify MCP Server | [CloudBees Unify MCP Server](https://claude.com/marketplace/plugins/cloudbees-unify-mcp-server) | — | — | Not needed | Outside first release |
| Cloverleaf | [Cloverleaf](https://claude.com/marketplace/plugins/cloverleaf) | — | — | Not needed | Outside first release |
| Cloze MCP | [Cloze MCP](https://claude.com/marketplace/plugins/cloze) | — | — | Not needed | Outside first release |
| Clutch.co | [Clutch.co](https://claude.com/marketplace/plugins/clutch) | — | — | Not needed | Outside first release |
| CMS Coverage | [CMS Coverage](https://claude.com/marketplace/plugins/cms-coverage) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/b2fdb42d18a373f5c9ff79c3d925383060bac317.png?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> CoCounsel Legal | [CoCounsel Legal](https://claude.com/marketplace/plugins/cocounsel-legal-connector) | — | — | Not needed | Outside first release |
| CodeWords | [CodeWords](https://claude.com/marketplace/plugins/codewords) | — | — | Not needed | Outside first release |
| Coefficient SuperAgent | [Coefficient SuperAgent](https://claude.com/marketplace/plugins/coefficient) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/ebbdf16b15d9841828e8ac71541bfa0a515d56ae.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Cognito Forms | [Cognito Forms](https://claude.com/marketplace/plugins/cognito-forms) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/269f1a2c54b6c8508c8b68e2a734eff74b0a96be.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> CoinDesk | [CoinDesk](https://claude.com/marketplace/plugins/coindesk) | — | — | Not needed | Outside first release |
| CoinGecko | [CoinGecko](https://claude.com/marketplace/plugins/coingecko) | — | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/coinmarketcap.svg" width="20" height="20" alt=""> CoinMarketCap | [CoinMarketCap](https://claude.com/marketplace/plugins/coinmarketcap) | — | — | Not needed | Outside first release |
| Coinversa Pulse | [Coinversa Pulse](https://claude.com/marketplace/plugins/coinversa-pulse) | — | — | Not needed | Outside first release |
| Collibra | [Collibra](https://claude.com/marketplace/plugins/collibra) | — | — | Not needed | Outside first release |
| Community Funding NZ | [Community Funding NZ](https://claude.com/marketplace/plugins/community-funding-nz) | — | — | Not needed | Outside first release |
| Concentriq LS | [Concentriq LS](https://claude.com/marketplace/plugins/concentriq-ls) | — | — | Not needed | Outside first release |
| Conductor | [Conductor](https://claude.com/marketplace/plugins/conductor) | — | — | Not needed | Outside first release |
| Configure Memory | [Configure Memory](https://claude.com/marketplace/plugins/configure) | — | — | Not needed | Outside first release |
| <img src="https://cdn.prod.website-files.com/62aa2492f1114e6a77f39a86/6ac6a00cf343f4e48abbf461_logo-icon.svg" width="20" height="20" alt=""> Conquest MCP Server | [Conquest MCP Server](https://claude.com/marketplace/plugins/conquest-mcp-server) | — | — | Not needed | Outside first release |
| Contentful MCP | [Contentful MCP](https://claude.com/marketplace/plugins/contentful-mcp) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/9c34d5f357419bb079e12ec50ea9a375dc68cbea.png?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Contentsquare | [Contentsquare](https://claude.com/marketplace/plugins/contentsquare) | — | — | Not needed | Outside first release |
| Context7 | [Context7](https://claude.com/marketplace/plugins/context7-connector) | — | — | Not needed | Outside first release |
| Contract-Factory — Sociétés &amp; SIREN | [Contract-Factory — Sociétés &amp; SIREN](https://claude.com/marketplace/plugins/contract-factory-siren) | — | — | Not needed | Outside first release |
| Control Plane | [Control Plane](https://claude.com/marketplace/plugins/controlplane) | — | — | Not needed | Outside first release |
| Convex | [Convex](https://claude.com/marketplace/plugins/mcp-convex-dev) | — | — | Not needed | Outside first release |
| Copilot Money | [Copilot Money](https://claude.com/marketplace/plugins/copilot-money) | — | — | Not needed | Outside first release |
| Copy Any Design by WeInc | [Copy Any Design by WeInc](https://claude.com/marketplace/plugins/weinc-copy-any-design) | — | — | Not needed | Outside first release |
| Cora | [Cora](https://claude.com/marketplace/plugins/cora) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/9c3a8ba85b6e829d49c6989cda91840c558b9232.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Coralogix | [Coralogix](https://claude.com/marketplace/plugins/coralogix) | — | — | Not needed | Outside first release |
| CorralData | [CorralData](https://claude.com/marketplace/plugins/corraldata) | — | — | Not needed | Outside first release |
| <img src="https://is1-ssl.mzstatic.com/image/thumb/Purple112/v4/20/99/8f/20998fe7-dd23-ba49-aa02-8d0d939c5d7e/AppIcon-0-0-1x_U007emarketing-0-0-0-2-0-0-sRGB-0-0-0-GLES2_U002c0-512MB-85-220-0-0.png/1200x630wa.png" width="20" height="20" alt=""> Cortellis CMC Intelligence | [Cortellis CMC Intelligence](https://claude.com/marketplace/plugins/cortellis-cmc-intelligence) | — | — | Not needed | Outside first release |
| Cortellis Regulatory Intelligence | [Cortellis Regulatory Intelligence](https://claude.com/marketplace/plugins/cortellis-regulatory) | — | — | Not needed | Outside first release |
| Cotality | [Cotality](https://claude.com/marketplace/plugins/cotality-mcp-server) | — | — | Not needed | Outside first release |
| Coteach | [Coteach](https://claude.com/marketplace/plugins/coteach) | — | — | Not needed | Outside first release |
| Cottages | [Cottages](https://claude.com/marketplace/plugins/cottages) | — | — | Not needed | Outside first release |
| Countersignatory | [Countersignatory](https://claude.com/marketplace/plugins/countersignatory) | — | — | Not needed | Outside first release |
| Coupler.io | [Coupler.io](https://claude.com/marketplace/plugins/coupler-io) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/91c41bc5b6ea0bad485320ede61aaf9bdf3b072f.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Coursera | [Coursera](https://claude.com/marketplace/plugins/coursera) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/44234848778fb207162f0c511462decd459f4d2b.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Courtroom5 | [Courtroom5](https://claude.com/marketplace/plugins/courtroom5) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/0dc4a12f549b61758bde916affd54277d3e8d72d.png?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Craft | [Craft](https://claude.com/marketplace/plugins/craft) | — | — | Not needed | Outside first release |
| Craft.io | [Craft.io](https://claude.com/marketplace/plugins/craft-io) | — | — | Not needed | Outside first release |
| CREparser Deal Review | [CREparser Deal Review](https://claude.com/marketplace/plugins/creparser-deal-review-connector) | — | — | Not needed | Outside first release |
| CREparser Lease Abstraction | [CREparser Lease Abstraction](https://claude.com/marketplace/plugins/creparser-lease-abstraction-connector) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/b87ec6e46f61f735728904c74069c9d52b7ecb46.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Crossbeam | [Crossbeam](https://claude.com/marketplace/plugins/crossbeam) | — | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/crunchbase.svg" width="20" height="20" alt=""> Crunchbase | [Crunchbase](https://claude.com/marketplace/plugins/crunchbase-mcp) | — | — | Not needed | Outside first release |
| Crustdata: B2B Contacts, Prospecting &amp; Recruiting | [Crustdata: B2B Contacts, Prospecting &amp; Recruiting](https://claude.com/marketplace/plugins/crustdata) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/dd5391fb6579c6b96e969e8cc920a52a92af0b2a.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Crypto.com | [Crypto.com](https://claude.com/marketplace/plugins/crypto-com) | — | — | Not needed | Outside first release |
| Cube Software | [Cube Software](https://claude.com/marketplace/plugins/cube-software) | — | — | Not needed | Outside first release |
| D&amp;B Digital Audiences | [D&amp;B Digital Audiences](https://claude.com/marketplace/plugins/d-b-digital-audiences) | — | — | Not needed | Outside first release |
| D&amp;B Finance Analytics | [D&amp;B Finance Analytics](https://claude.com/marketplace/plugins/db-fa-mcp) | — | — | Not needed | Outside first release |
| D&amp;B Hoovers | [D&amp;B Hoovers](https://claude.com/marketplace/plugins/d-b-hoovers) | — | — | Not needed | Outside first release |
| D&amp;B Risk Analytics | [D&amp;B Risk Analytics](https://claude.com/marketplace/plugins/dnb-risk-analytics) | — | — | Not needed | Outside first release |
| Daffy MCP | [Daffy MCP](https://claude.com/marketplace/plugins/daffy-mcp) | — | — | Not needed | Outside first release |
| Dagster+ MCP | [Dagster+ MCP](https://claude.com/marketplace/plugins/dagster-mcp) | — | — | Not needed | Outside first release |
| Darwinbox | [Darwinbox](https://claude.com/marketplace/plugins/darwinbox-mcp) | — | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/datacamp.svg" width="20" height="20" alt=""> DataCamp | [DataCamp](https://claude.com/marketplace/plugins/datacamp) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/8636b304d4b397f14acc08d29a0ea01e1bf04502.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> DataGrail | [DataGrail](https://claude.com/marketplace/plugins/datagrail) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/a398a808ab2f534e8e7a5d1bc08e4c12a1ca1e01.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> DataHub | [DataHub](https://claude.com/marketplace/plugins/datahub) | — | — | Not needed | Outside first release |
| Datarails FinanceOS | [Datarails FinanceOS](https://claude.com/marketplace/plugins/datarails-financeos) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/e3b115fce72d31547c0858af4af4ab83a156c168.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Datasite | [Datasite](https://claude.com/marketplace/plugins/datasite) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/6754eec5f7b40e954793b23fee674ca6a3b33e28.png?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Day AI | [Day AI](https://claude.com/marketplace/plugins/day-ai) | — | — | Not needed | Outside first release |
| dealpuffin | [dealpuffin](https://claude.com/marketplace/plugins/dealpuffin) | — | — | Not needed | Outside first release |
| DeepIP | [DeepIP](https://claude.com/marketplace/plugins/deepip) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/222a34eadb1c26de683801bce6c0d8b52a5d007f.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> DeepL | [DeepL](https://claude.com/marketplace/plugins/deepl) | — | — | Not needed | Outside first release |
| Demographic and Health Surveys | [Demographic and Health Surveys](https://claude.com/marketplace/plugins/dhs-program) | — | — | Not needed | Outside first release |
| DevRev | [DevRev](https://claude.com/marketplace/plugins/devrev) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/ecd5c38fe5b51c08702982f259568d5ad58f1c85.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Dice | [Dice](https://claude.com/marketplace/plugins/dice) | — | — | Not needed | Outside first release |
| Didit | [Didit](https://claude.com/marketplace/plugins/didit) | — | — | Not needed | Outside first release |
| Diffit | [Diffit](https://claude.com/marketplace/plugins/diffit) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/6436ff17df846b6a5552353ad1fd42b81378873f.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Digits | [Digits](https://claude.com/marketplace/plugins/digits) | — | — | Not needed | Outside first release |
| DirectBooker | [DirectBooker](https://claude.com/marketplace/plugins/directbooker) | — | — | Not needed | Outside first release |
| Docfarm | [Docfarm](https://claude.com/marketplace/plugins/docfarm) | — | — | Not needed | Outside first release |
| DocSend | [DocSend](https://claude.com/marketplace/plugins/docsend-com) | — | — | Not needed | Outside first release |
| DocuSeal | [DocuSeal](https://claude.com/marketplace/plugins/docuseal) | — | — | Not needed | Outside first release |
| Domain for Anything by WeInc | [Domain for Anything by WeInc](https://claude.com/marketplace/plugins/weinc-domain-for-anything) | — | — | Not needed | Outside first release |
| Domino&#x27;s India | [Domino&#x27;s India](https://claude.com/marketplace/plugins/dominos-india) | — | — | Not needed | Outside first release |
| dot. | [dot.](https://claude.com/marketplace/plugins/leaveadot) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/8d7c27cf5688780c2c191e575ca0dbaceb76c304.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Dovetail | [Dovetail](https://claude.com/marketplace/plugins/dovetail) | — | — | Not needed | Outside first release |
| Dragonboat | [Dragonboat](https://claude.com/marketplace/plugins/dragonboat) | — | — | Not needed | Outside first release |
| Drata | [Drata](https://claude.com/marketplace/plugins/drata) | — | — | Not needed | Outside first release |
| Draup for Sales | [Draup for Sales](https://claude.com/marketplace/plugins/draup-for-sales) | — | — | Not needed | Outside first release |
| Dremio Cloud | [Dremio Cloud](https://claude.com/marketplace/plugins/dremio-cloud) | — | — | Not needed | Outside first release |
| DrugBank | [DrugBank](https://claude.com/marketplace/plugins/drugbank) | — | — | Not needed | Outside first release |
| <img src="https://cdn.prod.website-files.com/66bf861737ab5a556a15c52b/6abce8d7b7f998f627e92859_dualentry_social_profile-picture.jpg" width="20" height="20" alt=""> DualEntry | [DualEntry](https://claude.com/marketplace/plugins/dualentry) | — | — | Not needed | Outside first release |
| Duvo | [Duvo](https://claude.com/marketplace/plugins/duvo-mcp) | — | — | Not needed | Outside first release |
| EasyPost | [EasyPost](https://claude.com/marketplace/plugins/easypost) | — | — | Not needed | Outside first release |
| Eddie AI | [Eddie AI](https://claude.com/marketplace/plugins/eddie-ai) | — | — | Not needed | Outside first release |
| EDEN by Basecamp Research | [EDEN by Basecamp Research](https://claude.com/marketplace/plugins/eden-basecamp-research) | — | — | Not needed | Outside first release |
| eDreams | [eDreams](https://claude.com/marketplace/plugins/edreams) | — | — | Not needed | Outside first release |
| Eedi | [Eedi](https://claude.com/marketplace/plugins/eedi) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/58cc88c12c6c31a04d3748e0663d33fc955c06c3.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Egnyte | [Egnyte](https://claude.com/marketplace/plugins/egnyte) | — | — | Not needed | Outside first release |
| Elastic Cloud Serverless | [Elastic Cloud Serverless](https://claude.com/marketplace/plugins/elastic-cloud-serverless) | — | — | Not needed | Outside first release |
| Elfcare | [Elfcare](https://claude.com/marketplace/plugins/elfcare) | — | — | Not needed | Outside first release |
| <img src="https://storage.googleapis.com/embat-production-public/Embat%20logo%20-%20Dark%20blue.svg" width="20" height="20" alt=""> Embat | [Embat](https://claude.com/marketplace/plugins/embat) | — | — | Not needed | Outside first release |
| Energy Aspects | [Energy Aspects](https://claude.com/marketplace/plugins/energy-aspects) | — | — | Not needed | Outside first release |
| Enrichley | [Enrichley](https://claude.com/marketplace/plugins/enrichley) | — | — | Not needed | Outside first release |
| Entendre | [Entendre](https://claude.com/marketplace/plugins/entendre) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/2048cbb9ac2cad1ed0df9ce6af98a99673c3af9d.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Enterpret | [Enterpret](https://claude.com/marketplace/plugins/enterpret-wisdom) | — | — | Not needed | Outside first release |
| Epiq Access | [Epiq Access](https://claude.com/marketplace/plugins/epiq-access) | — | — | Not needed | Outside first release |
| Epiq AI | [Epiq AI](https://claude.com/marketplace/plugins/epiq-ai) | — | — | Not needed | Outside first release |
| Epiq Discover | [Epiq Discover](https://claude.com/marketplace/plugins/epiq-discover) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/d9b4c052d96e60221943fafb3b4574697c8f32fe.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Era Context | [Era Context](https://claude.com/marketplace/plugins/era-context) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/cb887102033b3bf3098d56c97a2db8f45c6f19a1.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Eraser | [Eraser](https://claude.com/marketplace/plugins/eraser) | — | — | Not needed | Outside first release |
| Etherscan | [Etherscan](https://claude.com/marketplace/plugins/etherscan) | — | — | Not needed | Outside first release |
| etoro | [etoro](https://claude.com/marketplace/plugins/etoro-connector) | — | — | Not needed | Outside first release |
| EULER | [EULER](https://claude.com/marketplace/plugins/euler) | — | — | Not needed | Outside first release |
| Eulerian Marketing Platform | [Eulerian Marketing Platform](https://claude.com/marketplace/plugins/eulerian-marketing-platform) | — | — | Not needed | Outside first release |
| Euromonitor Passport | [Euromonitor Passport](https://claude.com/marketplace/plugins/euromonitor-passport) | — | — | Not needed | Outside first release |
| Ex Parte | [Ex Parte](https://claude.com/marketplace/plugins/ex-parte) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/85bfec274e56a6d77be1d244b489b6ad7c0b709a.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Exa | [Exa](https://claude.com/marketplace/plugins/exa-connector) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/90b48b838c5bfa0bde5549b6571019f21f68edfa.png?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Excalidraw | [Excalidraw](https://claude.com/marketplace/plugins/excalidraw-app-demo) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/86abcca4425fcde6ad847045b402b3761d9c2296.png?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Expedia | [Expedia](https://claude.com/marketplace/plugins/expedia) | — | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/expo.svg" width="20" height="20" alt=""> Expo | [Expo](https://claude.com/marketplace/plugins/expo-connector) | — | — | Not needed | Outside first release |
| Extend | [Extend](https://claude.com/marketplace/plugins/extend) | — | — | Not needed | Outside first release |
| Faraday | [Faraday](https://claude.com/marketplace/plugins/faraday) | — | — | Not needed | Outside first release |
| Fastmail | [Fastmail](https://claude.com/marketplace/plugins/fastmail) | — | — | Not needed | Outside first release |
| Fax.Plus | [Fax.Plus](https://claude.com/marketplace/plugins/fax-plus) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/373c9b56c1fa3b9dddf1ab960eb9042a0af33832.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Fellow.ai | [Fellow.ai](https://claude.com/marketplace/plugins/fellow-ai) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/0890664288a350489cbd462120a7a0aff21a79b2.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Felt Maps | [Felt Maps](https://claude.com/marketplace/plugins/felt-maps) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/7b8af8fd98ec39338f24710b16faa7235c4f4ff8.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Fever Event Discovery | [Fever Event Discovery](https://claude.com/marketplace/plugins/fever-event-discovery) | — | — | Not needed | Outside first release |
| Fibery | [Fibery](https://claude.com/marketplace/plugins/fibery-connector) | — | — | Not needed | Outside first release |
| Files.com | [Files.com](https://claude.com/marketplace/plugins/files-com) | — | — | Not needed | Outside first release |
| Filevine | [Filevine](https://claude.com/marketplace/plugins/filevine-api) | — | — | Not needed | Outside first release |
| Finaloop | [Finaloop](https://claude.com/marketplace/plugins/plus-margins) | — | — | Not needed | Outside first release |
| Financial Datasets | [Financial Datasets](https://claude.com/marketplace/plugins/financial-datasets) | — | — | Not needed | Outside first release |
| Find Your Great | [Find Your Great](https://claude.com/marketplace/plugins/find-your-great) | — | — | Not needed | Outside first release |
| Fingerprint | [Fingerprint](https://claude.com/marketplace/plugins/fingerprint-connector) | — | — | Not needed | Outside first release |
| FINNY | [FINNY](https://claude.com/marketplace/plugins/finny) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/556da461c9e4cd23fd30559041afec9b2b23673c.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Fiscal.ai | [Fiscal.ai](https://claude.com/marketplace/plugins/fiscal-ai-connector) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/1e00430bcb4639ba7d482c6840b2243988366faf.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Fitch Solutions | [Fitch Solutions](https://claude.com/marketplace/plugins/fitch-solutions) | — | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/fiverr.svg" width="20" height="20" alt=""> Fiverr | [Fiverr](https://claude.com/marketplace/plugins/fiverr-mcp) | — | — | Not needed | Outside first release |
| Flexpa | [Flexpa](https://claude.com/marketplace/plugins/flexpa) | — | — | Not needed | Outside first release |
| <img src="https://raw.githubusercontent.com/flexport/client-mcp-plugins/refs/heads/main/assets/Flexport_Full_Colored_Mark_1x.png" width="20" height="20" alt=""> Flexport | [Flexport](https://claude.com/marketplace/plugins/flexport) | — | — | Not needed | Outside first release |
| Flipsnack | [Flipsnack](https://claude.com/marketplace/plugins/flipsnack) | — | — | Not needed | Outside first release |
| Floot | [Floot](https://claude.com/marketplace/plugins/floot-mcp-updated) | — | — | Not needed | Outside first release |
| Flourish | [Flourish](https://claude.com/marketplace/plugins/flourish-studio) | — | — | Not needed | Outside first release |
| Flourish Financial | [Flourish Financial](https://claude.com/marketplace/plugins/flourish-financial) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/80ae05130168e1c2df8cd519e223b46962b73ba1.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> FMP | [FMP](https://claude.com/marketplace/plugins/fmp) | — | — | Not needed | Outside first release |
| Fourthwall | [Fourthwall](https://claude.com/marketplace/plugins/fourthwall) | — | — | Not needed | Outside first release |
| Franklin Templeton Funds and Insights | [Franklin Templeton Funds and Insights](https://claude.com/marketplace/plugins/franklin-templeton-funds-and-insights) | — | — | Not needed | Outside first release |
| freee | [freee](https://claude.com/marketplace/plugins/freee-connector) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/2da28d3cb84ca5471905ebe3c3bc2a0357eb50ae.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Freshservice | [Freshservice](https://claude.com/marketplace/plugins/freshservice) | — | — | Not needed | Outside first release |
| Fulfil | [Fulfil](https://claude.com/marketplace/plugins/fulfil) | — | — | Not needed | Outside first release |
| FullEnrich | [FullEnrich](https://claude.com/marketplace/plugins/fullenrich-mcp) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/3431719791afbc7550cabea554a6215eed6708d3.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Function Health | [Function Health](https://claude.com/marketplace/plugins/function) | — | — | Not needed | Outside first release |
| Fundraise Up for Donors | [Fundraise Up for Donors](https://claude.com/marketplace/plugins/fundraise-up-for-donors) | — | — | Not needed | Outside first release |
| Fundraise Up for Organizations | [Fundraise Up for Organizations](https://claude.com/marketplace/plugins/fundraise-up-for-organizations) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/24f0a58d34a6b5db079f259ae3bca9f3b6cc6fdc.png?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Fyxer | [Fyxer](https://claude.com/marketplace/plugins/fyxer) | — | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/g2.svg" width="20" height="20" alt=""> G2 | [G2](https://claude.com/marketplace/plugins/g2) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/1a9cfd692fa82eb2cb2762879c5bd3a03b355f70.png?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Gainsight (CS) | [Gainsight (CS)](https://claude.com/marketplace/plugins/gainsight-cs) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/1a9cfd692fa82eb2cb2762879c5bd3a03b355f70.png?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Gainsight (Customer Communities) | [Gainsight (Customer Communities)](https://claude.com/marketplace/plugins/gainsight-customer-communities) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/1a9cfd692fa82eb2cb2762879c5bd3a03b355f70.png?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Gainsight (Staircase AI) | [Gainsight (Staircase AI)](https://claude.com/marketplace/plugins/gainsight-staircase-ai) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/2a378f5e9d136884701abca4f5ee0b0298b6a159.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Gamma | [Gamma](https://claude.com/marketplace/plugins/gamma) | — | — | Not needed | Outside first release |
| Geekbot | [Geekbot](https://claude.com/marketplace/plugins/geekbot) | — | — | Not needed | Outside first release |
| Gem | [Gem](https://claude.com/marketplace/plugins/gem) | — | — | Not needed | Outside first release |
| Gemini | [Gemini](https://claude.com/marketplace/plugins/gemini-mcp) | — | — | Not needed | Outside first release |
| General Legal | [General Legal](https://claude.com/marketplace/plugins/general-legal) | — | — | Not needed | Outside first release |
| General Translation | [General Translation](https://claude.com/marketplace/plugins/general-translation) | — | — | Not needed | Outside first release |
| GetSearchablePDF | [GetSearchablePDF](https://claude.com/marketplace/plugins/getsearchablepdf-connector) | — | — | Not needed | Outside first release |
| Getty Images | [Getty Images](https://claude.com/marketplace/plugins/getty-images) | — | — | Not needed | Outside first release |
| GetYourGuide | [GetYourGuide](https://claude.com/marketplace/plugins/getyourguide) | — | — | Not needed | Outside first release |
| GIS Cloud | [GIS Cloud](https://claude.com/marketplace/plugins/giscloud) | — | — | Not needed | Outside first release |
| Givebutter | [Givebutter](https://claude.com/marketplace/plugins/givebutter) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/aa98f199d547df9c4e745ebb5adb52852be11a2c.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Glean | [Glean](https://claude.com/marketplace/plugins/glean-connector) | — | — | Not needed | Outside first release |
| GleanMark | [GleanMark](https://claude.com/marketplace/plugins/gleanmark) | — | — | Not needed | Outside first release |
| GLG | [GLG](https://claude.com/marketplace/plugins/glg) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/e308e1ce2cefc0fc9f7e0a6d3cc51f67b528f33f.png?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Glovo | [Glovo](https://claude.com/marketplace/plugins/glovo) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/99f6285c1843419cd677ab4b467552ac81831011.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Goodnotes | [Goodnotes](https://claude.com/marketplace/plugins/goodnotes) | — | — | Not needed | Outside first release |
| Google Compute Engine | [Google Compute Engine](https://claude.com/marketplace/plugins/google-compute-engine) | — | — | Not needed | Outside first release |
| Goony | [Goony](https://claude.com/marketplace/plugins/goony) | — | — | Not needed | Outside first release |
| GoVola | [GoVola](https://claude.com/marketplace/plugins/govola) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/272f39b836975f2a6fb48a50537a0319b7b6462d.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> GovTribe | [GovTribe](https://claude.com/marketplace/plugins/govtribe) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/858808707aa62397a04b0c6e32557756a87fc820.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Grain | [Grain](https://claude.com/marketplace/plugins/grain) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/02447ea067dc2624af0c1eb2a51df059d6242b4c.png?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Granted | [Granted](https://claude.com/marketplace/plugins/granted) | — | — | Not needed | Outside first release |
| Graphify | [Graphify](https://claude.com/marketplace/plugins/graphify) | — | — | Not needed | Outside first release |
| <img src="https://www.datocms-assets.com/102461/1728074900-symbol.png" width="20" height="20" alt=""> GraphOS MCP Tools | [GraphOS MCP Tools](https://claude.com/marketplace/plugins/graphos-tools) | — | — | Not needed | Outside first release |
| Grasp | [Grasp](https://claude.com/marketplace/plugins/grasp-connector) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/d04a84fc9b30bda6c7116b677a4eaf00cfc3205d.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Grasshopper Bank | [Grasshopper Bank](https://claude.com/marketplace/plugins/grasshopper-bank) | — | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/greenhouse.svg" width="20" height="20" alt=""> Greenhouse | [Greenhouse](https://claude.com/marketplace/plugins/greenhouse-connector) | — | — | Not needed | Outside first release |
| GrowSurf | [GrowSurf](https://claude.com/marketplace/plugins/growsurf) | — | — | Not needed | Outside first release |
| grtwo-docs | [grtwo-docs](https://claude.com/marketplace/plugins/grtwo-docs) | — | — | Not needed | Outside first release |
| Guardz | [Guardz](https://claude.com/marketplace/plugins/guardz) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/260b2058cfa6a85487c40e0abf7f59cf95648364.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Guidepoint | [Guidepoint](https://claude.com/marketplace/plugins/guidepoint) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/ab2ab01d14675ae53bce4467be9932013b04c85e.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Guru | [Guru](https://claude.com/marketplace/plugins/guru) | — | — | Not needed | Outside first release |
| Haloo Trademark Clearance | [Haloo Trademark Clearance](https://claude.com/marketplace/plugins/haloo-trademark-clearance) | — | — | Not needed | Outside first release |
| Hanover Park | [Hanover Park](https://claude.com/marketplace/plugins/hanover-park) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/ab0153c16220a018400dd927f5ca5b2a52159d92.png?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Harmonic | [Harmonic](https://claude.com/marketplace/plugins/harmonic) | — | — | Not needed | Outside first release |
| Harness | [Harness](https://claude.com/marketplace/plugins/harness) | — | — | Not needed | Outside first release |
| Harvest | [Harvest](https://claude.com/marketplace/plugins/harvest-mcp) | — | — | Not needed | Outside first release |
| Health Data Avatar (HDA) | [Health Data Avatar (HDA)](https://claude.com/marketplace/plugins/health-data-avatar-hda) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/52bd2041ca2949123e33674d7906116f9dd0ef34.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> HealthEx | [HealthEx](https://claude.com/marketplace/plugins/healthex) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/7ec6f9759c8e7823688e8eea856085a72f1bbdf0.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Hebbia | [Hebbia](https://claude.com/marketplace/plugins/hebbia) | — | — | Not needed | Outside first release |
| Helena by Enrich Labs | [Helena by Enrich Labs](https://claude.com/marketplace/plugins/helena-by-enrich-labs) | — | — | Not needed | Outside first release |
| Helium 10 | [Helium 10](https://claude.com/marketplace/plugins/helium-10) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/1166a02c31da7b954355fa2be297f4ede0f74b82.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Helix GenoSphere | [Helix GenoSphere](https://claude.com/marketplace/plugins/helix-genosphere) | — | — | Not needed | Outside first release |
| Hertz Car Rental | [Hertz Car Rental](https://claude.com/marketplace/plugins/hertz-car-rental) | — | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/hevy.svg" width="20" height="20" alt=""> Hevy | [Hevy](https://claude.com/marketplace/plugins/hevy) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/75d781fa0d08aa33be4553500b3836f18a381a04.png?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Hex | [Hex](https://claude.com/marketplace/plugins/hex) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/a3829fa02ba4fccf9f64a03187490abad57ff620.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Highspot by Seismic | [Highspot by Seismic](https://claude.com/marketplace/plugins/highspot) | — | — | Not needed | Outside first release |
| Hive | [Hive](https://claude.com/marketplace/plugins/hive) | — | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/honeybadger.svg" width="20" height="20" alt=""> Honeybadger | [Honeybadger](https://claude.com/marketplace/plugins/honeybadger) | — | — | Not needed | Outside first release |
| Horizon3 NodeZero | [Horizon3 NodeZero](https://claude.com/marketplace/plugins/horizon3-nodezero) | — | — | Not needed | Outside first release |
| Hubstaff | [Hubstaff](https://claude.com/marketplace/plugins/hubstaff) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/6ddff37991f3f10f75b22451266dbfc04f3e05cc.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> HyperFrames by HeyGen | [HyperFrames by HeyGen](https://claude.com/marketplace/plugins/hyperframes-connector) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/ca67da558aa37bd5a9fe91f9463980cbfa9deea8.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> IBISWorld | [IBISWorld](https://claude.com/marketplace/plugins/ibisworld) | — | — | Not needed | Outside first release |
| <img src="https://storage.googleapis.com/media-assets-299d7136-cb52-d546-ee02-34bc1307c35f/mcp-directory/icons/icd-10-codes.svg" width="20" height="20" alt=""> ICD-10 Codes | [ICD-10 Codes](https://claude.com/marketplace/plugins/icd-10-codes) | — | — | Not needed | Outside first release |
| ICE Data Services | [ICE Data Services](https://claude.com/marketplace/plugins/ice-data-services) | — | — | Not needed | Outside first release |
| IDC Quanta | [IDC Quanta](https://claude.com/marketplace/plugins/idc-quanta-connector) | — | — | Not needed | Outside first release |
| idealista | [idealista](https://claude.com/marketplace/plugins/idealista) | — | — | Not needed | Outside first release |
| Ideals | [Ideals](https://claude.com/marketplace/plugins/vdr-ideals) | — | — | Not needed | Outside first release |
| Idiolect | [Idiolect](https://claude.com/marketplace/plugins/idiolect) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/3fb78bb2a200bbc838c3181e243eae3c0232311a.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> IFTTT | [IFTTT](https://claude.com/marketplace/plugins/ifttt) | — | — | Not needed | Outside first release |
| IHME GBD | [IHME GBD](https://claude.com/marketplace/plugins/ihme-gbd) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/f1c151e0916fd771b51766fd4cf158fe1d95d38b.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> incident.io | [incident.io](https://claude.com/marketplace/plugins/incident-io-connector) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/09b36ce6a39e849c23aac50ee145091435a35c3d.png?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Inductive Bio | [Inductive Bio](https://claude.com/marketplace/plugins/inductive-bio) | — | — | Not needed | Outside first release |
| InfiniteWatch MCP | [InfiniteWatch MCP](https://claude.com/marketplace/plugins/infinitewatch-mcp) | — | — | Not needed | Outside first release |
| Infobip Documentation | [Infobip Documentation](https://claude.com/marketplace/plugins/infobip-documentation) | — | — | Not needed | Outside first release |
| Infobip Message | [Infobip Message](https://claude.com/marketplace/plugins/infobip-message) | — | — | Not needed | Outside first release |
| Infor | [Infor](https://claude.com/marketplace/plugins/infor) | — | — | Not needed | Outside first release |
| Informatica Catalog Discovery | [Informatica Catalog Discovery](https://claude.com/marketplace/plugins/informatica-catalog-discovery) | — | — | Not needed | Outside first release |
| Informatica Data Exploration | [Informatica Data Exploration](https://claude.com/marketplace/plugins/informatica-data-exploration) | — | — | Not needed | Outside first release |
| InfoTrack | [InfoTrack](https://claude.com/marketplace/plugins/infotrack) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/b1f4b02bec7de6bd41fd4941dd0a1973ebf85b73.png?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Insider One | [Insider One](https://claude.com/marketplace/plugins/insider-one) | — | — | Not needed | Outside first release |
| Insight Timer | [Insight Timer](https://claude.com/marketplace/plugins/insight-timer) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/6929d8b897cca98b36c9c73666e4f81d76d11f12.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Instacart | [Instacart](https://claude.com/marketplace/plugins/instacart) | — | — | Not needed | Outside first release |
| Instant Website by WeInc | [Instant Website by WeInc](https://claude.com/marketplace/plugins/weinc-instant-website) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/bcb9d29ad67af05a513d6303f1529fa17da99218.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Instrumentl | [Instrumentl](https://claude.com/marketplace/plugins/instrumentl) | — | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/internetcomputer.svg" width="20" height="20" alt=""> Internet Computer | [Internet Computer](https://claude.com/marketplace/plugins/icp) | — | — | Not needed | Outside first release |
| Intralinks DealCentre AI | [Intralinks DealCentre AI](https://claude.com/marketplace/plugins/intralinks-dealcentre-ai) | — | — | Not needed | Outside first release |
| Introhive | [Introhive](https://claude.com/marketplace/plugins/introhive) | — | — | Not needed | Outside first release |
| <img src="https://storage.googleapis.com/media-assets-299d7136-cb52-d546-ee02-34bc1307c35f/mcp-directory/icons/quickbooks.svg" width="20" height="20" alt=""> Intuit Accountant Suite | [Intuit Accountant Suite](https://claude.com/marketplace/plugins/intuit-accountant-suite-connector) | — | — | Not needed | Outside first release |
| Intuit Credit Karma | [Intuit Credit Karma](https://claude.com/marketplace/plugins/intuit-credit-karma) | — | — | Not needed | Outside first release |
| Intuit Developer | [Intuit Developer](https://claude.com/marketplace/plugins/intuit-developer-connector) | — | — | Not needed | Outside first release |
| <img src="https://storage.googleapis.com/media-assets-299d7136-cb52-d546-ee02-34bc1307c35f/mcp-directory/icons/turbotax.svg" width="20" height="20" alt=""> Intuit TurboTax | [Intuit TurboTax](https://claude.com/marketplace/plugins/intuit-turbotax) | — | — | Not needed | Outside first release |
| Invesco for Advisors | [Invesco for Advisors](https://claude.com/marketplace/plugins/invesco-for-advisors) | — | — | Not needed | Outside first release |
| Invezgo | [Invezgo](https://claude.com/marketplace/plugins/invezgo) | — | — | Not needed | Outside first release |
| IP Author | [IP Author](https://claude.com/marketplace/plugins/ip-author) | — | — | Not needed | Outside first release |
| IronFlock | [IronFlock](https://claude.com/marketplace/plugins/ironflock-connector) | — | — | Not needed | Outside first release |
| isolved People Cloud | [isolved People Cloud](https://claude.com/marketplace/plugins/isolved) | — | — | Not needed | Outside first release |
| Isometric | [Isometric](https://claude.com/marketplace/plugins/isometric) | — | — | Not needed | Outside first release |
| item | [item](https://claude.com/marketplace/plugins/item) | — | — | Not needed | Outside first release |
| iubenda: Privacy policy &amp; cookie banner | [iubenda: Privacy policy &amp; cookie banner](https://claude.com/marketplace/plugins/iubenda) | — | — | Not needed | Outside first release |
| Ivo | [Ivo](https://claude.com/marketplace/plugins/ivo) | — | — | Not needed | Outside first release |
| J.P. Morgan Asset Management (55ip) | [J.P. Morgan Asset Management (55ip)](https://claude.com/marketplace/plugins/j-p-morgan-asset-management-55ip) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/c7a69abfe57cf6a84cc65a6f8a3e0369b5b248de.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Jam | [Jam](https://claude.com/marketplace/plugins/jam) | — | — | Not needed | Outside first release |
| <img src="https://cdn.prod.website-files.com/6807ee8d73c233fb82842313/6a1ddb6c015444b36eb1c428_Jasper%20Logo%20Square%202026.svg" width="20" height="20" alt=""> Jasper | [Jasper](https://claude.com/marketplace/plugins/jasper) | — | — | Not needed | Outside first release |
| Jedify | [Jedify](https://claude.com/marketplace/plugins/jedify) | — | — | Not needed | Outside first release |
| Jedox | [Jedox](https://claude.com/marketplace/plugins/jedox) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/0eeb8c333649b9a24ea2500a6dc6e916c8f8d903.png?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Jentic | [Jentic](https://claude.com/marketplace/plugins/jentic) | — | — | Not needed | Outside first release |
| Jetpost | [Jetpost](https://claude.com/marketplace/plugins/jetpost) | — | — | Not needed | Outside first release |
| Jitter | [Jitter](https://claude.com/marketplace/plugins/jitter) | — | — | Not needed | Outside first release |
| <img src="https://is1-ssl.mzstatic.com/image/thumb/Purple221/v4/82/ae/4c/82ae4ce7-6614-ea43-f543-d3cbd11e9726/AppIcon-0-0-1x_U007epad-0-10-0-85-220.png/512x512bb.png" width="20" height="20" alt=""> Jotform Sign | [Jotform Sign](https://claude.com/marketplace/plugins/jotform-sign) | — | — | Not needed | Outside first release |
| Juicebox | [Juicebox](https://claude.com/marketplace/plugins/juicebox) | — | — | Not needed | Outside first release |
| <img src="https://cdn.sanity.io/images/847auqai/production-v3/f9ff485d999851ac34079ad7c2a148e156c3ab10-250x250.svg" width="20" height="20" alt=""> Jump | [Jump](https://claude.com/marketplace/plugins/jump-mcp) | — | — | Not needed | Outside first release |
| JupiterOne | [JupiterOne](https://claude.com/marketplace/plugins/jupiterone) | — | — | Not needed | Outside first release |
| Juro contracts | [Juro contracts](https://claude.com/marketplace/plugins/juro) | — | — | Not needed | Outside first release |
| Jus AI by Jus Mundi (Light Mode) | [Jus AI by Jus Mundi (Light Mode)](https://claude.com/marketplace/plugins/jus-mundi) | — | — | Not needed | Outside first release |
| Justworks Official MCP Server | [Justworks Official MCP Server](https://claude.com/marketplace/plugins/justworks-official-mcp-server) | — | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/kahoot.svg" width="20" height="20" alt=""> Kahoot! | [Kahoot!](https://claude.com/marketplace/plugins/kahoot) | — | — | Not needed | Outside first release |
| Kajabi | [Kajabi](https://claude.com/marketplace/plugins/kajabi) | — | — | Not needed | Outside first release |
| Katana Cloud Inventory | [Katana Cloud Inventory](https://claude.com/marketplace/plugins/katana-cloud-inventory) | — | — | Not needed | Outside first release |
| Keel | [Keel](https://claude.com/marketplace/plugins/keel) | — | — | Not needed | Outside first release |
| Kepler | [Kepler](https://claude.com/marketplace/plugins/kepler) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/36186b4acdc8e8a13335109d5d081e260835b0d5.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Ketryx | [Ketryx](https://claude.com/marketplace/plugins/ketryx) | — | — | Not needed | Outside first release |
| Kick | [Kick](https://claude.com/marketplace/plugins/kick-co) | — | — | Not needed | Outside first release |
| Kindora Funder Discovery | [Kindora Funder Discovery](https://claude.com/marketplace/plugins/kindora-funder-discovery) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/41c2749e23d8b8bb815400757ebd306178419e01.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Kiwi.com | [Kiwi.com](https://claude.com/marketplace/plugins/kiwi-com) | — | — | Not needed | Outside first release |
| Klue | [Klue](https://claude.com/marketplace/plugins/klue-connector) | — | — | Not needed | Outside first release |
| KoalaFix | [KoalaFix](https://claude.com/marketplace/plugins/koalafix-connector) | — | — | Not needed | Outside first release |
| Kolena | [Kolena](https://claude.com/marketplace/plugins/kolena-connector) | — | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/komoot.svg" width="20" height="20" alt=""> komoot | [komoot](https://claude.com/marketplace/plugins/pending-komoot) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/6de182c801bd0b32bde801660f08d75b1132a55e.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Kpler | [Kpler](https://claude.com/marketplace/plugins/kpler) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/c4ec1a21b89b68debd1d8c025acc7759c7e94bfb.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Krisp | [Krisp](https://claude.com/marketplace/plugins/krisp) | — | — | Not needed | Outside first release |
| Kuliko AI | [Kuliko AI](https://claude.com/marketplace/plugins/kuliko-ai) | — | — | Not needed | Outside first release |
| Lacuna Research | [Lacuna Research](https://claude.com/marketplace/plugins/lacuna-research) | — | — | Not needed | Outside first release |
| lastminute.com | [lastminute.com](https://claude.com/marketplace/plugins/lastminute-com) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/e629bce68057d19e397128adca3da92142712f3c.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> LatchBio | [LatchBio](https://claude.com/marketplace/plugins/latchbio) | — | — | Not needed | Outside first release |
| Lawstronaut | [Lawstronaut](https://claude.com/marketplace/plugins/lawstronaut) | — | — | Not needed | Outside first release |
| Lawve AI | [Lawve AI](https://claude.com/marketplace/plugins/lawve-ai) | — | — | Not needed | Outside first release |
| LawVu | [LawVu](https://claude.com/marketplace/plugins/lawvu) | — | — | Not needed | Outside first release |
| LawY | [LawY](https://claude.com/marketplace/plugins/lawy) | — | — | Not needed | Outside first release |
| Leadfeeder | [Leadfeeder](https://claude.com/marketplace/plugins/leadfeeder-connector) | — | — | Not needed | Outside first release |
| LeanData MCP | [LeanData MCP](https://claude.com/marketplace/plugins/leandata-mcp) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/62162a8aba6991bc7a9493e28b8870257536ae6a.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Learning Commons | [Learning Commons](https://claude.com/marketplace/plugins/learning-commons-knowledge-graph) | — | — | Not needed | Outside first release |
| Legal Brain Agent | [Legal Brain Agent](https://claude.com/marketplace/plugins/legal-brain-agent) | — | — | Not needed | Outside first release |
| Legistry | [Legistry](https://claude.com/marketplace/plugins/legistry) | — | — | Not needed | Outside first release |
| Lena | [Lena](https://claude.com/marketplace/plugins/extuitive) | — | — | Not needed | Outside first release |
| LetsBot | [LetsBot](https://claude.com/marketplace/plugins/letsbot) | — | — | Not needed | Outside first release |
| LetsFG &#124; Book the best flights or hotels | [LetsFG &#124; Book the best flights or hotels](https://claude.com/marketplace/plugins/letsfg) | — | — | Not needed | Outside first release |
| Levels | [Levels](https://claude.com/marketplace/plugins/levels) | — | — | Not needed | Outside first release |
| Lifesight | [Lifesight](https://claude.com/marketplace/plugins/lifesight) | — | — | Not needed | Outside first release |
| Light | [Light](https://claude.com/marketplace/plugins/light) | — | — | Not needed | Outside first release |
| Lightbringer | [Lightbringer](https://claude.com/marketplace/plugins/lightbringer) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/b835a113f28602ea18382e0663c6926d2e047331.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Lightfield | [Lightfield](https://claude.com/marketplace/plugins/lightfield) | — | — | Not needed | Outside first release |
| LILT | [LILT](https://claude.com/marketplace/plugins/lilt) | — | — | Not needed | Outside first release |
| LinkedIn Hiring Pro | [LinkedIn Hiring Pro](https://claude.com/marketplace/plugins/linkedin-hiring-pro) | — | — | Not needed | Outside first release |
| Linkly | [Linkly](https://claude.com/marketplace/plugins/linkly-connector) | — | — | Not needed | Outside first release |
| LinkSquares | [LinkSquares](https://claude.com/marketplace/plugins/linksquares) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/621213d7ddef9c23c2f2f7e46f158c2ac5bbaa64.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Listen Labs | [Listen Labs](https://claude.com/marketplace/plugins/listen-labs) | — | — | Not needed | Outside first release |
| <img src="https://www.datocms-assets.com/1127/1633449106-logo-livestorm.png" width="20" height="20" alt=""> Livestorm | [Livestorm](https://claude.com/marketplace/plugins/livestorm) | — | — | Not needed | Outside first release |
| LlamaParse | [LlamaParse](https://claude.com/marketplace/plugins/llamaparse) | — | — | Not needed | Outside first release |
| Lloyd by The L Suite | [Lloyd by The L Suite](https://claude.com/marketplace/plugins/lloyd) | — | — | Not needed | Outside first release |
| Local Falcon | [Local Falcon](https://claude.com/marketplace/plugins/local-falcon) | — | — | Not needed | Outside first release |
| LogMeIn Resolve | [LogMeIn Resolve](https://claude.com/marketplace/plugins/logmein-resolve) | — | — | Not needed | Outside first release |
| LOIS | [LOIS](https://claude.com/marketplace/plugins/lois) | — | — | Not needed | Outside first release |
| Loomi Connect | [Loomi Connect](https://claude.com/marketplace/plugins/loomi-connect) | — | — | Not needed | Outside first release |
| Loopio | [Loopio](https://claude.com/marketplace/plugins/loopio) | — | — | Not needed | Outside first release |
| Loops | [Loops](https://claude.com/marketplace/plugins/loops) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/0c0b6b51eed41bfed58d7b8688bb2c525a20ad27.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Lorikeet | [Lorikeet](https://claude.com/marketplace/plugins/lorikeet) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/91600ba8839d48035fa701c5bd18d1a5230e3929.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Lovable | [Lovable](https://claude.com/marketplace/plugins/lovable-connector) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/15a32ec2717d86e3854f9c320ce016fb6baf4929.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Lucid | [Lucid](https://claude.com/marketplace/plugins/lucid-connector) | — | — | Not needed | Outside first release |
| Lukka Prediction Markets Data MCP | [Lukka Prediction Markets Data MCP](https://claude.com/marketplace/plugins/lukka-predmar) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/faed8816db8a196ba8ddfa4b8df04d656d393c31.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Lumin | [Lumin](https://claude.com/marketplace/plugins/lumin) | — | — | Not needed | Outside first release |
| Lumonic | [Lumonic](https://claude.com/marketplace/plugins/lumonic) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/235216dc50aedc74facaea0d55b9603572a94022.png?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> LunarCrush | [LunarCrush](https://claude.com/marketplace/plugins/lunarcrush) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/61b1c0c122c8629d9588792f8d77c008799c91d2.png?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Lusha | [Lusha](https://claude.com/marketplace/plugins/lusha-connector) | — | — | Not needed | Outside first release |
| LZ Virtual Mail | [LZ Virtual Mail](https://claude.com/marketplace/plugins/lz-virtual-mail) | — | — | Not needed | Outside first release |
| mabl | [mabl](https://claude.com/marketplace/plugins/mabl) | — | — | Not needed | Outside first release |
| Macaly Cloud | [Macaly Cloud](https://claude.com/marketplace/plugins/macaly-cloud) | — | — | Not needed | Outside first release |
| <img src="https://cdn.prod.website-files.com/681162abe1317db9f7d38dc1/682974c5661a89f886de1ab1_Macrobond_Website_Webclip_256x256.jpg" width="20" height="20" alt=""> Macrobond Assist | [Macrobond Assist](https://claude.com/marketplace/plugins/macrobond-ai-datafeed-mcp) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/6a6b2bd2e239f96528ebde33b4986dd9b831ab6c.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Magic Patterns | [Magic Patterns](https://claude.com/marketplace/plugins/magic-patterns) | — | — | Not needed | Outside first release |
| <img src="https://cdn.prod.website-files.com/645187265d5e5e386be40629/69446a90ee324df666f4baea_Favicon_32x32.webp" width="20" height="20" alt=""> MagicSchool AI | [MagicSchool AI](https://claude.com/marketplace/plugins/magicschool-ai) | — | — | Not needed | Outside first release |
| MAIA | [MAIA](https://claude.com/marketplace/plugins/maia) | — | — | Not needed | Outside first release |
| Mantic | [Mantic](https://claude.com/marketplace/plugins/mantic) | — | — | Not needed | Outside first release |
| Manufact | [Manufact](https://claude.com/marketplace/plugins/manufact) | — | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/mapbox.svg" width="20" height="20" alt=""> Mapbox | [Mapbox](https://claude.com/marketplace/plugins/mapbox-mcp) | — | — | Not needed | Outside first release |
| Mary | [Mary](https://claude.com/marketplace/plugins/mary) | — | — | Not needed | Outside first release |
| Maryland Community Compass | [Maryland Community Compass](https://claude.com/marketplace/plugins/maryland-compass) | — | — | Not needed | Outside first release |
| Mastercard Developers | [Mastercard Developers](https://claude.com/marketplace/plugins/mastercard-developers) | — | — | Not needed | Outside first release |
| Maven Bio | [Maven Bio](https://claude.com/marketplace/plugins/maven-bio) | — | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/mcafee.svg" width="20" height="20" alt=""> McAfee | [McAfee](https://claude.com/marketplace/plugins/mcafee) | — | — | Not needed | Outside first release |
| mcp.betterstack.com | [mcp.betterstack.com](https://claude.com/marketplace/plugins/betterstack) | — | — | Not needed | Outside first release |
| MCPJam | [MCPJam](https://claude.com/marketplace/plugins/mcpjam) | — | — | Not needed | Outside first release |
| MDN | [MDN](https://claude.com/marketplace/plugins/mdn) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/bc20b4d8c40290b9519f71ff0ab4cfb0404cf200.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Medidata | [Medidata](https://claude.com/marketplace/plugins/medidata-connector) | — | — | Not needed | Outside first release |
| Meeting.ai | [Meeting.ai](https://claude.com/marketplace/plugins/meeting-ai-connector) | — | — | Not needed | Outside first release |
| MeisterTask | [MeisterTask](https://claude.com/marketplace/plugins/meistertask) | — | — | Not needed | Outside first release |
| Meko | [Meko](https://claude.com/marketplace/plugins/meko) | — | — | Not needed | Outside first release |
| Melio | [Melio](https://claude.com/marketplace/plugins/melio) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/60bebbfbc8041a16b83b917cf9f148ddc56691b7.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Melon | [Melon](https://claude.com/marketplace/plugins/melon) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/a771f1e586f70d923ff4fe1770fd1689bc93c913.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Mem | [Mem](https://claude.com/marketplace/plugins/mem) | — | — | Not needed | Outside first release |
| <img src="https://framerusercontent.com/images/2ys67ADJdvcyGmQnhp8vKWSq8.svg" width="20" height="20" alt=""> Mem0 | [Mem0](https://claude.com/marketplace/plugins/mem0) | — | — | Not needed | Outside first release |
| Mend AppSec MCP | [Mend AppSec MCP](https://claude.com/marketplace/plugins/mend-appsec-mcp) | — | — | Not needed | Outside first release |
| Menti | [Menti](https://claude.com/marketplace/plugins/menti) | — | — | Not needed | Outside first release |
| Merch Maker | [Merch Maker](https://claude.com/marketplace/plugins/merch-maker) | — | — | Not needed | Outside first release |
| Merchkit | [Merchkit](https://claude.com/marketplace/plugins/merchkit) | — | — | Not needed | Outside first release |
| Meridian AI | [Meridian AI](https://claude.com/marketplace/plugins/meridian-ai) | — | — | Not needed | Outside first release |
| Meridian Connector for QuickBooks | [Meridian Connector for QuickBooks](https://claude.com/marketplace/plugins/meridian-connector-for-quickbooks) | — | — | Not needed | Outside first release |
| Meridian Connector for Xero | [Meridian Connector for Xero](https://claude.com/marketplace/plugins/meridian-connector-for-xero) | — | — | Not needed | Outside first release |
| Mermaid Chart | [Mermaid Chart](https://claude.com/marketplace/plugins/mermaid-chart) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/a57ba52bffd9c9d5cac4300df197a481439719c2.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Metabase | [Metabase](https://claude.com/marketplace/plugins/metabase) | — | — | Not needed | Outside first release |
| Metal | [Metal](https://claude.com/marketplace/plugins/metal) | — | — | Not needed | Outside first release |
| mgdb: metagenomic database | [mgdb: metagenomic database](https://claude.com/marketplace/plugins/mgdb) | — | — | Not needed | Outside first release |
| <img src="https://raw.githubusercontent.com/MGT-Insurance/claude-plugins/main/plugins/mgt-quoting/assets/icon.png" width="20" height="20" alt=""> MGT Quoting | [MGT Quoting](https://claude.com/marketplace/plugins/mgt-quoting) | — | — | Not needed | Outside first release |
| Microsoft Learn | [Microsoft Learn](https://claude.com/marketplace/plugins/microsoft-learn) | — | — | Not needed | Outside first release |
| Midpage Legal Research | [Midpage Legal Research](https://claude.com/marketplace/plugins/midpage) | — | — | Not needed | Outside first release |
| Migma | [Migma](https://claude.com/marketplace/plugins/migma) | — | — | Not needed | Outside first release |
| Military and Veteran Family Assistant | [Military and Veteran Family Assistant](https://claude.com/marketplace/plugins/military-and-veteran-family-assistant) | — | — | Not needed | Outside first release |
| Millentic | [Millentic](https://claude.com/marketplace/plugins/millentic) | — | — | Not needed | Outside first release |
| MindMeister | [MindMeister](https://claude.com/marketplace/plugins/mindmeister) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/f0df84493336a0fba7ba56a68b5a6cd2f4d99b80.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Mintlify | [Mintlify](https://claude.com/marketplace/plugins/mintlify-connector) | — | — | Not needed | Outside first release |
| Mitratech Legal | [Mitratech Legal](https://claude.com/marketplace/plugins/mitratech-legal) | — | — | Not needed | Outside first release |
| <img src="https://storage.googleapis.com/assets.mobbin.com/claude.ai/logo.svg" width="20" height="20" alt=""> Mobbin | [Mobbin](https://claude.com/marketplace/plugins/mobbin-connector) | — | — | Not needed | Outside first release |
| Moda - Slides and Designs | [Moda - Slides and Designs](https://claude.com/marketplace/plugins/moda) | — | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/modal.svg" width="20" height="20" alt=""> Modal | [Modal](https://claude.com/marketplace/plugins/modal) | — | — | Not needed | Outside first release |
| Mojo — Pocket Capture | [Mojo — Pocket Capture](https://claude.com/marketplace/plugins/pocket-capture) | — | — | Not needed | Outside first release |
| Mollie | [Mollie](https://claude.com/marketplace/plugins/mollie) | — | — | Not needed | Outside first release |
| Moneytree | [Moneytree](https://claude.com/marketplace/plugins/moneytree) | — | — | Not needed | Outside first release |
| Monk | [Monk](https://claude.com/marketplace/plugins/monk) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/64e891720947172b97dfd1cff423eea0bc74ed82.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Monte Carlo | [Monte Carlo](https://claude.com/marketplace/plugins/monte-carlo) | — | — | Not needed | Outside first release |
| Moody&#x27;s Credit MCP | [Moody&#x27;s Credit MCP](https://claude.com/marketplace/plugins/moodys-analytics) | — | — | Not needed | Outside first release |
| Morning Consult | [Morning Consult](https://claude.com/marketplace/plugins/morning-consult) | — | — | Not needed | Outside first release |
| Morningstar Credit Analytics | [Morningstar Credit Analytics](https://claude.com/marketplace/plugins/morningstar-credit-analytics) | — | — | Not needed | Outside first release |
| MoSPI | [MoSPI](https://claude.com/marketplace/plugins/mospi) | — | — | Not needed | Outside first release |
| Motherboard | [Motherboard](https://claude.com/marketplace/plugins/motherboard) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/f597e49ad2ee55fc94716e9c52051520f428da7b.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> MotherDuck | [MotherDuck](https://claude.com/marketplace/plugins/motherduck) | — | — | Not needed | Outside first release |
| Motion | [Motion](https://claude.com/marketplace/plugins/motion-so) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/1e2da2662e3d2b21d43a2fb64c7f8d0231e0bee9.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Motion Creative Analytics | [Motion Creative Analytics](https://claude.com/marketplace/plugins/motion) | — | — | Not needed | Outside first release |
| Motley AI | [Motley AI](https://claude.com/marketplace/plugins/motley-ai) | — | — | Not needed | Outside first release |
| MSCI Connector | [MSCI Connector](https://claude.com/marketplace/plugins/msci) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/1899b885041641704fbc6807bde3026b4859c40b.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> MT Newswires | [MT Newswires](https://claude.com/marketplace/plugins/mt-newswires) | — | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/mulesoft.svg" width="20" height="20" alt=""> MuleSoft | [MuleSoft](https://claude.com/marketplace/plugins/mulesoft) | — | — | Not needed | Outside first release |
| MuuMuu Domain byGMO Pepabo | [MuuMuu Domain byGMO Pepabo](https://claude.com/marketplace/plugins/muumuu-domain) | — | — | Not needed | Outside first release |
| MyBiils AI | [MyBiils AI](https://claude.com/marketplace/plugins/mybiils-ai) | — | — | Not needed | Outside first release |
| MyChatBot | [MyChatBot](https://claude.com/marketplace/plugins/mychatbot) | — | — | Not needed | Outside first release |
| MyGeotab MCP | [MyGeotab MCP](https://claude.com/marketplace/plugins/mygeotab-mcp-prod) | — | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/myob.svg" width="20" height="20" alt=""> MYOB | [MYOB](https://claude.com/marketplace/plugins/myob) | — | — | Not needed | Outside first release |
| Nansen | [Nansen](https://claude.com/marketplace/plugins/nansen) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/977f2d1ca3bbe45d898825b0125c0f5069be5274.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Natoma | [Natoma](https://claude.com/marketplace/plugins/natoma) | — | — | Not needed | Outside first release |
| Navan | [Navan](https://claude.com/marketplace/plugins/navan) | — | — | Not needed | Outside first release |
| <img src="https://images.ctfassets.net/ze344jjyx19q/6deE50iRtLQZJuzBRtZJTH/38da5a914dd3536e061f96f4662ab719/nCino-mark-256.png" width="20" height="20" alt=""> nCino MCP | [nCino MCP](https://claude.com/marketplace/plugins/ncino-mcp) | — | — | Not needed | Outside first release |
| <img src="https://images.ctfassets.net/ze344jjyx19q/6deE50iRtLQZJuzBRtZJTH/38da5a914dd3536e061f96f4662ab719/nCino-mark-256.png" width="20" height="20" alt=""> nCino Mortgage Admin MCP | [nCino Mortgage Admin MCP](https://claude.com/marketplace/plugins/ncino-mortgage-admin-mcp) | — | — | Not needed | Outside first release |
| <img src="https://images.ctfassets.net/ze344jjyx19q/6deE50iRtLQZJuzBRtZJTH/38da5a914dd3536e061f96f4662ab719/nCino-mark-256.png" width="20" height="20" alt=""> nCino Mortgage LO MCP | [nCino Mortgage LO MCP](https://claude.com/marketplace/plugins/ncino-mortgage-lo-mcp) | — | — | Not needed | Outside first release |
| neimo. | [neimo.](https://claude.com/marketplace/plugins/neimo) | — | — | Not needed | Outside first release |
| Nevis | [Nevis](https://claude.com/marketplace/plugins/nevis) | — | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/newrelic.svg" width="20" height="20" alt=""> New Relic | [New Relic](https://claude.com/marketplace/plugins/newrelic-connector) | — | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/ngrok.svg" width="20" height="20" alt=""> ngrok | [ngrok](https://claude.com/marketplace/plugins/ngrok-mcp) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/ffdee6ea408d9b910a304be5fc848c14d529ffdc.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Nimble | [Nimble](https://claude.com/marketplace/plugins/nimble-connector) | — | — | Not needed | Outside first release |
| Nimbus Land | [Nimbus Land](https://claude.com/marketplace/plugins/nimbus-land-connector) | — | — | Not needed | Outside first release |
| Ninout | [Ninout](https://claude.com/marketplace/plugins/ninout) | — | — | Not needed | Outside first release |
| Nooks | [Nooks](https://claude.com/marketplace/plugins/nooks) | — | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/norton.svg" width="20" height="20" alt=""> Norton | [Norton](https://claude.com/marketplace/plugins/norton) | — | — | Not needed | Outside first release |
| NOS | [NOS](https://claude.com/marketplace/plugins/nos) | — | — | Not needed | Outside first release |
| Notra | [Notra](https://claude.com/marketplace/plugins/notra) | — | — | Not needed | Outside first release |
| Novasol | [Novasol](https://claude.com/marketplace/plugins/novasol) | — | — | Not needed | Outside first release |
| <img src="https://storage.googleapis.com/media-assets-299d7136-cb52-d546-ee02-34bc1307c35f/mcp-directory/icons/npi-registry.svg" width="20" height="20" alt=""> NPI Registry | [NPI Registry](https://claude.com/marketplace/plugins/npi-registry) | — | — | Not needed | Outside first release |
| NSDAP Archiv - DER SPIEGEL | [NSDAP Archiv - DER SPIEGEL](https://claude.com/marketplace/plugins/nsdap-archiv-der-spiegel) | — | — | Not needed | Outside first release |
| NumbersGame MCP | [NumbersGame MCP](https://claude.com/marketplace/plugins/numbersgame-mcp) | — | — | Not needed | Outside first release |
| NumbersGame MCP Square | [NumbersGame MCP Square](https://claude.com/marketplace/plugins/numbersgame-mcp-square) | — | — | Not needed | Outside first release |
| NumbersGame Ramp | [NumbersGame Ramp](https://claude.com/marketplace/plugins/numbersgame-ramp) | — | — | Not needed | Outside first release |
| Nutshell CRM | [Nutshell CRM](https://claude.com/marketplace/plugins/nutshell-crm) | — | — | Not needed | Outside first release |
| Oak National Academy | [Oak National Academy](https://claude.com/marketplace/plugins/oak-national-academy-connector) | — | — | Not needed | Outside first release |
| OKX-Global-ATK-Simple | [OKX-Global-ATK-Simple](https://claude.com/marketplace/plugins/okx-global-atk-simple) | — | — | Not needed | Outside first release |
| Omega Point | [Omega Point](https://claude.com/marketplace/plugins/omega-point) | — | — | Not needed | Outside first release |
| Omni Analytics | [Omni Analytics](https://claude.com/marketplace/plugins/omni-analytics) | — | — | Not needed | Outside first release |
| Omnisend MCP | [Omnisend MCP](https://claude.com/marketplace/plugins/omnisend-mcp) | — | — | Not needed | Outside first release |
| OnChainDiligence | [OnChainDiligence](https://claude.com/marketplace/plugins/onchaindiligence) | — | — | Not needed | Outside first release |
| <img src="https://images.ctfassets.net/e3a511gf6wvh/tKohLIq3t6T2ktjnk5hIi/ae4e85f2fbb71437d54a84be1c955d20/Tile.svg" width="20" height="20" alt=""> OnePay | [OnePay](https://claude.com/marketplace/plugins/onepay) | — | — | Not needed | Outside first release |
| OneSignal | [OneSignal](https://claude.com/marketplace/plugins/onesignal-connector) | — | — | Not needed | Outside first release |
| Oneteam | [Oneteam](https://claude.com/marketplace/plugins/oneteam) | — | — | Not needed | Outside first release |
| Onfire | [Onfire](https://claude.com/marketplace/plugins/onfire) | — | — | Not needed | Outside first release |
| Ontora | [Ontora](https://claude.com/marketplace/plugins/ontora) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/a2afb2cf6d2a1713641ed683b60484a8e5a20bb2.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Ontra | [Ontra](https://claude.com/marketplace/plugins/ontra) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/0b5dc8da01421242391b961c83721efd9f770a61.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Open Targets | [Open Targets](https://claude.com/marketplace/plugins/open-targets-connector) | — | — | Not needed | Outside first release |
| OpenAlex | [OpenAlex](https://claude.com/marketplace/plugins/openalex) | — | — | Not needed | Outside first release |
| OpenLens | [OpenLens](https://claude.com/marketplace/plugins/openlens) | — | — | Not needed | Outside first release |
| OpenRush | [OpenRush](https://claude.com/marketplace/plugins/openrush) | — | — | Not needed | Outside first release |
| OpenSEO | [OpenSEO](https://claude.com/marketplace/plugins/openseo) | — | — | Not needed | Outside first release |
| OpenText SDP | [OpenText SDP](https://claude.com/marketplace/plugins/opentext-sdp) | — | — | Not needed | Outside first release |
| Optilogic | [Optilogic](https://claude.com/marketplace/plugins/optilogic) | — | — | Not needed | Outside first release |
| Opus Growth | [Opus Growth](https://claude.com/marketplace/plugins/opus-growth) | — | — | Not needed | Outside first release |
| OpusClip | [OpusClip](https://claude.com/marketplace/plugins/opusclip) | — | — | Not needed | Outside first release |
| Order by Cash App | [Order by Cash App](https://claude.com/marketplace/plugins/cash-app) | — | — | Not needed | Outside first release |
| Ordinal | [Ordinal](https://claude.com/marketplace/plugins/ordinal) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/cf889db74ab43ecfa0e6e4ae17a48b06aef68171.png?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Origin | [Origin](https://claude.com/marketplace/plugins/origin) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/9819593b25acf4ddd16c34934828bb8ed7e5d24a.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Orion | [Orion](https://claude.com/marketplace/plugins/orion-advisor-solutions) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/e0cfc82246fd0f441dead0193cb57f6d2e0a80e0.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Orion by Gravity | [Orion by Gravity](https://claude.com/marketplace/plugins/orion) | — | — | Not needed | Outside first release |
| Orla | [Orla](https://claude.com/marketplace/plugins/orla) | — | — | Not needed | Outside first release |
| Orshot | [Orshot](https://claude.com/marketplace/plugins/orshot-connector) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/22ac1e8d765c6d73cdbf9c395417833425d08201.png?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Otto Travel | [Otto Travel](https://claude.com/marketplace/plugins/otto-travel) | — | — | Not needed | Outside first release |
| Overstappen.nl | [Overstappen.nl](https://claude.com/marketplace/plugins/overstappen-nl) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/ffd90ea693796480ffd5c4c2b97a507adb09f05e.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Owkin | [Owkin](https://claude.com/marketplace/plugins/owkin-connector) | — | — | Not needed | Outside first release |
| Oxford Economics | [Oxford Economics](https://claude.com/marketplace/plugins/oxford-economics) | — | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/oreilly.svg" width="20" height="20" alt=""> O’Reilly | [O’Reilly](https://claude.com/marketplace/plugins/oreilly) | — | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/paddle.svg" width="20" height="20" alt=""> Paddle | [Paddle](https://claude.com/marketplace/plugins/paddle) | — | — | Not needed | Outside first release |
| Padlet | [Padlet](https://claude.com/marketplace/plugins/padlet-mcp) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/6de5cb00129aa64fecc1658b49d946c4f7169608.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> PagerDuty | [PagerDuty](https://claude.com/marketplace/plugins/pagerduty-connector) | — | — | Not needed | Outside first release |
| pagesjaunes | [pagesjaunes](https://claude.com/marketplace/plugins/pagesjaunes) | — | — | Not needed | Outside first release |
| Papermark | [Papermark](https://claude.com/marketplace/plugins/papermark) | — | — | Not needed | Outside first release |
| PaperOffice | [PaperOffice](https://claude.com/marketplace/plugins/paperoffice) | — | — | Not needed | Outside first release |
| Parallel Search | [Parallel Search](https://claude.com/marketplace/plugins/parallel-search) | — | — | Not needed | Outside first release |
| Paxton Legal Research | [Paxton Legal Research](https://claude.com/marketplace/plugins/paxton-legal-research) | — | — | Not needed | Outside first release |
| Paybooc | [Paybooc](https://claude.com/marketplace/plugins/paybooc-shopping-rewards) | — | — | Not needed | Outside first release |
| <img src="https://raw.githubusercontent.com/PaycorInc/paycor-wise-claude-plugin/main/.claude-plugin/icon.png" width="20" height="20" alt=""> Paycor WISE Assistant | [Paycor WISE Assistant](https://claude.com/marketplace/plugins/paycor-wise-assistant) | — | — | Not needed | Outside first release |
| Payhawk | [Payhawk](https://claude.com/marketplace/plugins/payhawk) | — | — | Not needed | Outside first release |
| Paytm Payment Gateway | [Paytm Payment Gateway](https://claude.com/marketplace/plugins/paytm-for-business) | — | — | Not needed | Outside first release |
| <img src="https://raw.githubusercontent.com/modelcontextprotocol/modelcontextprotocol/refs/heads/main/blog/static/favicon.svg" width="20" height="20" alt=""> PDF Viewer | [PDF Viewer](https://claude.com/marketplace/plugins/pdf-viewer-connector) | — | — | Not needed | Outside first release |
| PDF.net | [PDF.net](https://claude.com/marketplace/plugins/pdf-net) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/e337b4c55bdad29b98b6c58d9668dec087941d35.png?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Peec AI | [Peec AI](https://claude.com/marketplace/plugins/peec-ai) | — | — | Not needed | Outside first release |
| Pega Blueprint | [Pega Blueprint](https://claude.com/marketplace/plugins/pega-blueprint) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/dd4af1c3a98e9bfd7114daebf7f0484f131b8d43.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Pendo | [Pendo](https://claude.com/marketplace/plugins/pendo) | — | — | Not needed | Outside first release |
| Pennylane | [Pennylane](https://claude.com/marketplace/plugins/pennylane-mcp) | — | — | Not needed | Outside first release |
| Perplexity Computer | [Perplexity Computer](https://claude.com/marketplace/plugins/perplexity-computer) | — | — | Not needed | Outside first release |
| <img src="https://raw.githubusercontent.com/Perspective-AI/mcp/main/icon.png" width="20" height="20" alt=""> Perspective AI | [Perspective AI](https://claude.com/marketplace/plugins/perspective-ai) | — | — | Not needed | Outside first release |
| pg-aiguide | [pg-aiguide](https://claude.com/marketplace/plugins/pg-aiguide) | — | — | Not needed | Outside first release |
| PGA – Play Golf | [PGA – Play Golf](https://claude.com/marketplace/plugins/pga-play-golf) | — | — | Not needed | Outside first release |
| Phished | [Phished](https://claude.com/marketplace/plugins/phished-connector) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/a8cbe47cd185bf06bc3a315a0b3b5c4d6a44fe71.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Phoenix by HG Insights | [Phoenix by HG Insights](https://claude.com/marketplace/plugins/phoenix) | — | — | Not needed | Outside first release |
| Pi Security | [Pi Security](https://claude.com/marketplace/plugins/pi-security) | — | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/picpay.svg" width="20" height="20" alt=""> PicPay | [PicPay](https://claude.com/marketplace/plugins/picpay) | — | — | Not needed | Outside first release |
| Picsart Media Studio | [Picsart Media Studio](https://claude.com/marketplace/plugins/picsart-media-studio) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/82758870edb82594bd5110add5d6fce4e75eb13a.png?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Pigment | [Pigment](https://claude.com/marketplace/plugins/pigment-connector) | — | — | Not needed | Outside first release |
| Pine Labs Payments Assistant | [Pine Labs Payments Assistant](https://claude.com/marketplace/plugins/pine-labs-payments-assistant) | — | — | Not needed | Outside first release |
| Pinegap | [Pinegap](https://claude.com/marketplace/plugins/pinegap) | — | — | Not needed | Outside first release |
| Pinelabs one | [Pinelabs one](https://claude.com/marketplace/plugins/pinelabs-one) | — | — | Not needed | Outside first release |
| Pipe17 | [Pipe17](https://claude.com/marketplace/plugins/pipe17) | — | — | Not needed | Outside first release |
| Pitch | [Pitch](https://claude.com/marketplace/plugins/pitch) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/f04b4739b01842fe5312ed4b2051549079b0e1b5.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> PitchBook Premium | [PitchBook Premium](https://claude.com/marketplace/plugins/pitchbook) | — | — | Not needed | Outside first release |
| <img src="https://raw.githubusercontent.com/voygr-tech/placecall/main/assets/icon.png" width="20" height="20" alt=""> PlaceCall | [PlaceCall](https://claude.com/marketplace/plugins/placecall) | — | — | Not needed | Outside first release |
| Plaid Developer Tools | [Plaid Developer Tools](https://claude.com/marketplace/plugins/plaid) | — | — | Not needed | Outside first release |
| Planday | [Planday](https://claude.com/marketplace/plugins/planday) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/813131b320613b2a6fe1a22e6cc7e10f25531347.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> PlanetScale | [PlanetScale](https://claude.com/marketplace/plugins/planetscale-connector) | — | — | Not needed | Outside first release |
| Planning Center | [Planning Center](https://claude.com/marketplace/plugins/planning-center) | — | — | Not needed | Outside first release |
| Plaud | [Plaud](https://claude.com/marketplace/plugins/plaud) | — | — | Not needed | Outside first release |
| <img src="https://raw.githubusercontent.com/modelcontextprotocol/modelcontextprotocol/refs/heads/main/blog/static/favicon.svg" width="20" height="20" alt=""> Play Sheet Music | [Play Sheet Music](https://claude.com/marketplace/plugins/play-sheet-music) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/b08d2609108e0e393442701c7e45f5fd189aa1ce.png?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> PlayMCP | [PlayMCP](https://claude.com/marketplace/plugins/playmcp) | — | — | Not needed | Outside first release |
| Pliant | [Pliant](https://claude.com/marketplace/plugins/pliant) | — | — | Not needed | Outside first release |
| Plotly Cloud | [Plotly Cloud](https://claude.com/marketplace/plugins/plotly-cloud) | — | — | Not needed | Outside first release |
| Ploy | [Ploy](https://claude.com/marketplace/plugins/ploy) | — | — | Not needed | Outside first release |
| Plus AI MCP | [Plus AI MCP](https://claude.com/marketplace/plugins/plus-ai-mcp) | — | — | Not needed | Outside first release |
| PocketSmith Complete Access | [PocketSmith Complete Access](https://claude.com/marketplace/plugins/pocketsmith-complete-access) | — | — | Not needed | Outside first release |
| PointOne | [PointOne](https://claude.com/marketplace/plugins/pointone) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/4bd0833aacb654cc1711bc7171bae77e460427e9.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Polar Analytics | [Polar Analytics](https://claude.com/marketplace/plugins/polar-analytics) | — | — | Not needed | Outside first release |
| Polly | [Polly](https://claude.com/marketplace/plugins/polly) | — | — | Not needed | Outside first release |
| Polywhaler | [Polywhaler](https://claude.com/marketplace/plugins/polywhaler) | — | — | Not needed | Outside first release |
| Popcorn | [Popcorn](https://claude.com/marketplace/plugins/popcorn-mcp) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/4efd5077ac46efa6dfe794fad16605908b12e56d.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> PopHIVE | [PopHIVE](https://claude.com/marketplace/plugins/pophive) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/41b4ef7a05b28ac7ffd708ad7779493bcf298cee.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Port IO | [Port IO](https://claude.com/marketplace/plugins/port-io) | — | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/prefect.svg" width="20" height="20" alt=""> Prefect | [Prefect](https://claude.com/marketplace/plugins/prefect) | — | — | Not needed | Outside first release |
| Print.com BV | [Print.com BV](https://claude.com/marketplace/plugins/printdotcom) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/eba647b4fd7711be2df9a8c7753dcdc5286119d7.png?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Privacy.com | [Privacy.com](https://claude.com/marketplace/plugins/privacy) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/93f544cba97b3961707303a354051c51d13a431a.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Process Street | [Process Street](https://claude.com/marketplace/plugins/process-street) | — | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/producthunt.svg" width="20" height="20" alt=""> Product Hunt | [Product Hunt](https://claude.com/marketplace/plugins/product-hunt) | — | — | Not needed | Outside first release |
| Productboard | [Productboard](https://claude.com/marketplace/plugins/productboard) | — | — | Not needed | Outside first release |
| Productised | [Productised](https://claude.com/marketplace/plugins/productised) | — | — | Not needed | Outside first release |
| Productive | [Productive](https://claude.com/marketplace/plugins/productive-io) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/853d045bf1c80e7ff30cafc007070926c907e996.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Profound | [Profound](https://claude.com/marketplace/plugins/profound) | — | — | Not needed | Outside first release |
| Promptless | [Promptless](https://claude.com/marketplace/plugins/promptless) | — | — | Not needed | Outside first release |
| Prophecy DataGPT | [Prophecy DataGPT](https://claude.com/marketplace/plugins/datagpt-prophecy) | — | — | Not needed | Outside first release |
| Public Holdings | [Public Holdings](https://claude.com/marketplace/plugins/public-holdings) | — | — | Not needed | Outside first release |
| PubMatic | [PubMatic](https://claude.com/marketplace/plugins/pubmatic) | — | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/pubmed.svg" width="20" height="20" alt=""> PubMed | [PubMed](https://claude.com/marketplace/plugins/pubmed-connector) | — | — | Not needed | Outside first release |
| Pursuit | [Pursuit](https://claude.com/marketplace/plugins/pursuit) | — | — | Not needed | Outside first release |
| Pushwoosh ManyMoney | [Pushwoosh ManyMoney](https://claude.com/marketplace/plugins/pushwoosh-manymoney) | — | — | Not needed | Outside first release |
| Qlane | [Qlane](https://claude.com/marketplace/plugins/qlane-connector) | — | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/qlik.svg" width="20" height="20" alt=""> Qlik | [Qlik](https://claude.com/marketplace/plugins/qlik) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/b687e027e2872c9b0b6344e465b511530af5759b.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Qonto | [Qonto](https://claude.com/marketplace/plugins/qonto) | — | — | Not needed | Outside first release |
| <img src="https://raw.githubusercontent.com/qualialabs/qualia-connect-agent-plugin/main/plugin/assets/icon-dark.png" width="20" height="20" alt=""> Qualia Connect | [Qualia Connect](https://claude.com/marketplace/plugins/qualia-connect) | — | — | Not needed | Outside first release |
| Questrade | [Questrade](https://claude.com/marketplace/plugins/questrade) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/5803bde2a032fe84e6ccab8d28bd66c8d92f1ccf.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> QuickNode | [QuickNode](https://claude.com/marketplace/plugins/quicknode) | — | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/quizlet.svg" width="20" height="20" alt=""> Quizlet | [Quizlet](https://claude.com/marketplace/plugins/quizlet) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/e7f0b1bed22f21e593a4bfb64079f563d0955c71.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Quo | [Quo](https://claude.com/marketplace/plugins/quo) | — | — | Not needed | Outside first release |
| <img src="https://raw.githubusercontent.com/railcoretech/railcore-claude-plugin/main/.claude-plugin/icon.png" width="20" height="20" alt=""> RailCore | [RailCore](https://claude.com/marketplace/plugins/railcore-connector) | — | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/railway.svg" width="20" height="20" alt=""> Railway | [Railway](https://claude.com/marketplace/plugins/railway-connector) | — | — | Not needed | Outside first release |
| Raindrop | [Raindrop](https://claude.com/marketplace/plugins/raindrop-ai) | — | — | Not needed | Outside first release |
| RainFocus | [RainFocus](https://claude.com/marketplace/plugins/rainfocus) | — | — | Not needed | Outside first release |
| Rally MCP | [Rally MCP](https://claude.com/marketplace/plugins/rally-mcp) | — | — | Not needed | Outside first release |
| Ramp Data | [Ramp Data](https://claude.com/marketplace/plugins/ramp-data) | — | — | Not needed | Outside first release |
| Rampify | [Rampify](https://claude.com/marketplace/plugins/rampify) | — | — | Not needed | Outside first release |
| Rapid7 Platform MCP | [Rapid7 Platform MCP](https://claude.com/marketplace/plugins/rapid7-platform-mcp) | — | — | Not needed | Outside first release |
| Ratehub Mortgage | [Ratehub Mortgage](https://claude.com/marketplace/plugins/ratehub-mortgage) | — | — | Not needed | Outside first release |
| Ravio | [Ravio](https://claude.com/marketplace/plugins/ravio-mcp) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/2691c4e7ea7e16c94215c5be9f74a9dadff7b622.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Razorpay | [Razorpay](https://claude.com/marketplace/plugins/razorpay) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/3c78c4581b77c7ba511a330019ffd19cb0c4b65e.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Read AI – AI Meeting Notes, Transcripts &amp; Summaries | [Read AI – AI Meeting Notes, Transcripts &amp; Summaries](https://claude.com/marketplace/plugins/read-ai) | — | — | Not needed | Outside first release |
| Readwise | [Readwise](https://claude.com/marketplace/plugins/readwise) | — | — | Not needed | Outside first release |
| Reclaim.ai | [Reclaim.ai](https://claude.com/marketplace/plugins/reclaim-ai) | — | — | Not needed | Outside first release |
| Reco | [Reco](https://claude.com/marketplace/plugins/reco-connector) | — | — | Not needed | Outside first release |
| Remesh | [Remesh](https://claude.com/marketplace/plugins/remesh) | — | — | Not needed | Outside first release |
| Remote | [Remote](https://claude.com/marketplace/plugins/remote-com-connector) | — | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/render.svg" width="20" height="20" alt=""> Render | [Render](https://claude.com/marketplace/plugins/render-connector) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/bb2084910e5a6c9b296960492b3b3c545d151ab3.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Replit | [Replit](https://claude.com/marketplace/plugins/replit) | — | — | Not needed | Outside first release |
| Reply.io MCP for Claude | [Reply.io MCP for Claude](https://claude.com/marketplace/plugins/reply-io-mcp-for-claude) | — | — | Not needed | Outside first release |
| Reprise | [Reprise](https://claude.com/marketplace/plugins/reprise) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/8accd4c82f29b8328231fb60d9d1f40a7da783db.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Retool | [Retool](https://claude.com/marketplace/plugins/retool) | — | — | Not needed | Outside first release |
| Revalidata Contracts | [Revalidata Contracts](https://claude.com/marketplace/plugins/prism-mcp) | — | — | Not needed | Outside first release |
| Revax | [Revax](https://claude.com/marketplace/plugins/revax) | — | — | Not needed | Outside first release |
| Revealed | [Revealed](https://claude.com/marketplace/plugins/revealed) | — | — | Not needed | Outside first release |
| Revnu | [Revnu](https://claude.com/marketplace/plugins/revnu) | — | — | Not needed | Outside first release |
| Revolut X | [Revolut X](https://claude.com/marketplace/plugins/revolut-x-67e1d4) | — | — | Not needed | Outside first release |
| Revvity Signals AI | [Revvity Signals AI](https://claude.com/marketplace/plugins/revvity-signals-ai) | — | — | Not needed | Outside first release |
| Revyl | [Revyl](https://claude.com/marketplace/plugins/revyl) | — | — | Not needed | Outside first release |
| Rhizome AI | [Rhizome AI](https://claude.com/marketplace/plugins/rhizome-ai) | — | — | Not needed | Outside first release |
| RIA Sign | [RIA Sign](https://claude.com/marketplace/plugins/ria-sign) | — | — | Not needed | Outside first release |
| Richpanel AI | [Richpanel AI](https://claude.com/marketplace/plugins/richpanel-ai) | — | — | Not needed | Outside first release |
| RingCentral Chat | [RingCentral Chat](https://claude.com/marketplace/plugins/ringcentral-chat) | — | — | Not needed | Outside first release |
| RingCentral Phone | [RingCentral Phone](https://claude.com/marketplace/plugins/ringcentral-phone) | — | — | Not needed | Outside first release |
| Rippit | [Rippit](https://claude.com/marketplace/plugins/rippit) | — | — | Not needed | Outside first release |
| Risotto | [Risotto](https://claude.com/marketplace/plugins/risotto) | — | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/roamresearch.svg" width="20" height="20" alt=""> Roam Research | [Roam Research](https://claude.com/marketplace/plugins/roam-research) | — | — | Not needed | Outside first release |
| Robin (Workplace) | [Robin (Workplace)](https://claude.com/marketplace/plugins/robin-powered) | — | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/roboflow.svg" width="20" height="20" alt=""> Roboflow | [Roboflow](https://claude.com/marketplace/plugins/roboflow) | — | — | Not needed | Outside first release |
| Robutler | [Robutler](https://claude.com/marketplace/plugins/robutler) | — | — | Not needed | Outside first release |
| Rocket Lawyer | [Rocket Lawyer](https://claude.com/marketplace/plugins/rocketlawyer) | — | — | Not needed | Outside first release |
| RocketReach | [RocketReach](https://claude.com/marketplace/plugins/rocketreach-connector) | — | — | Not needed | Outside first release |
| Rockhopper | [Rockhopper](https://claude.com/marketplace/plugins/rockhopper) | — | — | Not needed | Outside first release |
| Rome2Rio | [Rome2Rio](https://claude.com/marketplace/plugins/rome2rio) | — | — | Not needed | Outside first release |
| Rootly | [Rootly](https://claude.com/marketplace/plugins/rootly-connector) | — | — | Not needed | Outside first release |
| RSVPify | [RSVPify](https://claude.com/marketplace/plugins/rsvpify) | — | — | Not needed | Outside first release |
| Rula | [Rula](https://claude.com/marketplace/plugins/rula) | — | — | Not needed | Outside first release |
| Runway (runway.team) | [Runway (runway.team)](https://claude.com/marketplace/plugins/runway-team) | — | — | Not needed | Outside first release |
| Runway Dev | [Runway Dev](https://claude.com/marketplace/plugins/runway-dev-connector) | — | — | Not needed | Outside first release |
| Rystad Energy - Ask Data | [Rystad Energy - Ask Data](https://claude.com/marketplace/plugins/rystad-energy-ask-data) | — | — | Not needed | Outside first release |
| S&amp;P - Deterministic Retrieval | [S&amp;P - Deterministic Retrieval](https://claude.com/marketplace/plugins/s-p-global) | — | — | Not needed | Outside first release |
| S&amp;P Global - Adaptive Retrieval | [S&amp;P Global - Adaptive Retrieval](https://claude.com/marketplace/plugins/s-p-global-adaptive-retrieval) | — | — | Not needed | Outside first release |
| Saily | [Saily](https://claude.com/marketplace/plugins/saily) | — | — | Not needed | Outside first release |
| Salesflare | [Salesflare](https://claude.com/marketplace/plugins/salesflare) | — | — | Not needed | Outside first release |
| <img src="https://raw.githubusercontent.com/Workday/everywhere/607c89dbaed4bcbdc7655da1748b01188f4209fb/plugins/sana/logo.png" width="20" height="20" alt=""> Sana from Workday | [Sana from Workday](https://claude.com/marketplace/plugins/workday) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/f2527dcde9f0b473e3602c710ec9fe8239064e63.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> SandboxAQ | [SandboxAQ](https://claude.com/marketplace/plugins/sandboxaq) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/22aba353d59581c4642113fdb5d11dd379a09f5b.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Sanity | [Sanity](https://claude.com/marketplace/plugins/sanity-connector) | — | — | Not needed | Outside first release |
| Savri | [Savri](https://claude.com/marketplace/plugins/savri) | — | — | Not needed | Outside first release |
| Sazabi | [Sazabi](https://claude.com/marketplace/plugins/sazabi) | — | — | Not needed | Outside first release |
| Scalable Capital | [Scalable Capital](https://claude.com/marketplace/plugins/scalable-capital) | — | — | Not needed | Outside first release |
| Schwab Advisor Services | [Schwab Advisor Services](https://claude.com/marketplace/plugins/schwab-advisor-services) | — | — | Not needed | Outside first release |
| Scribe MCP | [Scribe MCP](https://claude.com/marketplace/plugins/scribemcp) | — | — | Not needed | Outside first release |
| Scriptivox | [Scriptivox](https://claude.com/marketplace/plugins/scriptivox) | — | — | Not needed | Outside first release |
| Seamless | [Seamless](https://claude.com/marketplace/plugins/seamless) | — | — | Not needed | Outside first release |
| Secure AI Agents | [Secure AI Agents](https://claude.com/marketplace/plugins/pan-secure-ai-agents) | — | — | Not needed | Outside first release |
| Seismic | [Seismic](https://claude.com/marketplace/plugins/seismic) | — | — | Not needed | Outside first release |
| Send | [Send](https://claude.com/marketplace/plugins/send) | — | — | Not needed | Outside first release |
| Sendcloud | [Sendcloud](https://claude.com/marketplace/plugins/sendcloud-mcp) | — | — | Not needed | Outside first release |
| Sent | [Sent](https://claude.com/marketplace/plugins/sent-connector) | — | — | Not needed | Outside first release |
| Sequence | [Sequence](https://claude.com/marketplace/plugins/sequencehq) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/983d9d4f526ee31aa72b85f1fb22bd7e57c10740.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> ServiceNow | [ServiceNow](https://claude.com/marketplace/plugins/servicenow) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/58edc9dcdcce90610bb41e91fec17b85b1d5614f.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Shapes | [Shapes](https://claude.com/marketplace/plugins/shapes) | — | — | Not needed | Outside first release |
| ShipBob | [ShipBob](https://claude.com/marketplace/plugins/shipbob) | — | — | Not needed | Outside first release |
| ShipHero MCP | [ShipHero MCP](https://claude.com/marketplace/plugins/shiphero-mcp) | — | — | Not needed | Outside first release |
| Shipt | [Shipt](https://claude.com/marketplace/plugins/shipt) | — | — | Not needed | Outside first release |
| Shop | [Shop](https://claude.com/marketplace/plugins/shop) | — | — | Not needed | Outside first release |
| Shop by Razorpay | [Shop by Razorpay](https://claude.com/marketplace/plugins/razorpay-ace) | — | — | Not needed | Outside first release |
| Shopping by Supraise | [Shopping by Supraise](https://claude.com/marketplace/plugins/shopping) | — | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/shortcut.svg" width="20" height="20" alt=""> Shortcut | [Shortcut](https://claude.com/marketplace/plugins/shortcut) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/dd9f4de15b9d48bb6edf5a34036f0b81fd652fe4.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Sigma | [Sigma](https://claude.com/marketplace/plugins/sigma-connector) | — | — | Not needed | Outside first release |
| Signeasy | [Signeasy](https://claude.com/marketplace/plugins/signeasy) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/b445a821961b8c36cc6222acc3606af76fee6e93.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Similarweb | [Similarweb](https://claude.com/marketplace/plugins/similarweb) | — | — | Not needed | Outside first release |
| Sisense MCP | [Sisense MCP](https://claude.com/marketplace/plugins/sisense-mcp) | — | — | Not needed | Outside first release |
| SlickTrip | [SlickTrip](https://claude.com/marketplace/plugins/slicktrip) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/dfe4bdd6384cac18a79a74482209983818c88071.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> SlidesGPT | [SlidesGPT](https://claude.com/marketplace/plugins/slidesgpt) | — | — | Not needed | Outside first release |
| Smarter Drafter | [Smarter Drafter](https://claude.com/marketplace/plugins/smarter-drafter) | — | — | Not needed | Outside first release |
| Smartling | [Smartling](https://claude.com/marketplace/plugins/smartling) | — | — | Not needed | Outside first release |
| Snagajob | [Snagajob](https://claude.com/marketplace/plugins/snagajob) | — | — | Not needed | Outside first release |
| SNOMED CT Terminology | [SNOMED CT Terminology](https://claude.com/marketplace/plugins/snomed-ct-terminology) | — | — | Not needed | Outside first release |
| <img src="https://cdn.prod.website-files.com/6772e8855f7859bc8df95c78/6a21475ec7ab9fa1462a1790_Logomarkx1024h.png" width="20" height="20" alt=""> Softr | [Softr](https://claude.com/marketplace/plugins/softr) | — | — | Not needed | Outside first release |
| solstone | [solstone](https://claude.com/marketplace/plugins/solstone) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/893f845bfc75c3f8b14e3ba94455a23ebd57e0b8.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Solve Intelligence | [Solve Intelligence](https://claude.com/marketplace/plugins/solve-intelligence) | — | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/sonos.svg" width="20" height="20" alt=""> Sonos | [Sonos](https://claude.com/marketplace/plugins/sonos-mcp) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/03da8105a1cdce06dd94f3d7df2f8d155348cbe4.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Sourcegraph | [Sourcegraph](https://claude.com/marketplace/plugins/sourcegraph-connector) | — | — | Not needed | Outside first release |
| <img src="https://raw.githubusercontent.com/spacefast/plugins/main/assets/logo-400.png" width="20" height="20" alt=""> Spacefast | [Spacefast](https://claude.com/marketplace/plugins/spacefast) | — | — | Not needed | Outside first release |
| Spara | [Spara](https://claude.com/marketplace/plugins/spara) | — | — | Not needed | Outside first release |
| spArxx.io &#124; Zero-Knowledge Blockchain Timestamping | [spArxx.io &#124; Zero-Knowledge Blockchain Timestamping](https://claude.com/marketplace/plugins/sparxx-io) | — | — | Not needed | Outside first release |
| Specter | [Specter](https://claude.com/marketplace/plugins/specter) | — | — | Not needed | Outside first release |
| Speeda | [Speeda](https://claude.com/marketplace/plugins/speeda) | — | — | Not needed | Outside first release |
| Speko | [Speko](https://claude.com/marketplace/plugins/speko) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/256070b575eaa1f2fab66b2412a2586763bb80b0.png?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Spinach AI | [Spinach AI](https://claude.com/marketplace/plugins/spinach-ai) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/306dc8e91a5964b3dfa95762494e40c604c0cfee.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Splice | [Splice](https://claude.com/marketplace/plugins/splice) | — | — | Not needed | Outside first release |
| SpotDraft | [SpotDraft](https://claude.com/marketplace/plugins/spotdraft) | — | — | Not needed | Outside first release |
| Sprinto MCP | [Sprinto MCP](https://claude.com/marketplace/plugins/sprinto-mcp-plugins) | — | — | Not needed | Outside first release |
| Sprites | [Sprites](https://claude.com/marketplace/plugins/sprites) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/ec90c291f2f40709b36e81e37c3e887479e7a1cd.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Sprouts Data Intelligence | [Sprouts Data Intelligence](https://claude.com/marketplace/plugins/sprouts) | — | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/stackoverflow.svg" width="20" height="20" alt=""> Stack Overflow | [Stack Overflow](https://claude.com/marketplace/plugins/stack-overflow) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/bc0a2c816aa3448da4fd6b6f13dc4e1f6869a9ae.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Starburst | [Starburst](https://claude.com/marketplace/plugins/starburst) | — | — | Not needed | Outside first release |
| Statsig | [Statsig](https://claude.com/marketplace/plugins/statsig) | — | — | Not needed | Outside first release |
| Steadybit | [Steadybit](https://claude.com/marketplace/plugins/steadybit-connector) | — | — | Not needed | Outside first release |
| Stewdio | [Stewdio](https://claude.com/marketplace/plugins/stewdio) | — | — | Not needed | Outside first release |
| Strand AI | [Strand AI](https://claude.com/marketplace/plugins/strand-ai) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/23c6180c65e1de99954e3002499e0da7124de02d.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Strava | [Strava](https://claude.com/marketplace/plugins/strava) | — | — | Not needed | Outside first release |
| stub | [stub](https://claude.com/marketplace/plugins/stub) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/380418725ace819842daca12eefbd285f09353e6.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> StubHub | [StubHub](https://claude.com/marketplace/plugins/stubhub) | — | — | Not needed | Outside first release |
| Stytch | [Stytch](https://claude.com/marketplace/plugins/stytch) | — | — | Not needed | Outside first release |
| Subbly | [Subbly](https://claude.com/marketplace/plugins/subbly) | — | — | Not needed | Outside first release |
| Subframe | [Subframe](https://claude.com/marketplace/plugins/subframe) | — | — | Not needed | Outside first release |
| Substrate Claim Status | [Substrate Claim Status](https://claude.com/marketplace/plugins/substrate-claim-status) | — | — | Not needed | Outside first release |
| Subtext | [Subtext](https://claude.com/marketplace/plugins/subtext-connector) | — | — | Not needed | Outside first release |
| Subtotal: For Brands | [Subtotal: For Brands](https://claude.com/marketplace/plugins/subtotal) | — | — | Not needed | Outside first release |
| Subtotal: For Shoppers | [Subtotal: For Shoppers](https://claude.com/marketplace/plugins/my-subtotal) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/f8289f4fbb6ce04a5408fba84d5ceb7cd41c174f.png?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Sumble | [Sumble](https://claude.com/marketplace/plugins/sumble) | — | — | Not needed | Outside first release |
| Summ | [Summ](https://claude.com/marketplace/plugins/summ) | — | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/sumologic.svg" width="20" height="20" alt=""> Sumo Logic | [Sumo Logic](https://claude.com/marketplace/plugins/sumo-logic) | — | — | Not needed | Outside first release |
| Sumsub | [Sumsub](https://claude.com/marketplace/plugins/sumsub) | — | — | Not needed | Outside first release |
| Super.com | [Super.com](https://claude.com/marketplace/plugins/super-com) | — | — | Not needed | Outside first release |
| SuperBooks | [SuperBooks](https://claude.com/marketplace/plugins/superbooks) | — | — | Not needed | Outside first release |
| Superhuman Docs | [Superhuman Docs](https://claude.com/marketplace/plugins/superhuman-docs) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/e0e566f6d38766b747e44a5bd43983df9052ae33.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Superhuman Mail | [Superhuman Mail](https://claude.com/marketplace/plugins/superhuman-mail) | — | — | Not needed | Outside first release |
| SuperLawyer | [SuperLawyer](https://claude.com/marketplace/plugins/superlawyer) | — | — | Not needed | Outside first release |
| SuperMe | [SuperMe](https://claude.com/marketplace/plugins/superme-connector) | — | — | Not needed | Outside first release |
| Supermetrics Marketing Analytics | [Supermetrics Marketing Analytics](https://claude.com/marketplace/plugins/supermetrics-connector) | — | — | Not needed | Outside first release |
| Supersei CRM | [Supersei CRM](https://claude.com/marketplace/plugins/supersei-crm) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/4e12cb02b98464c1f16af398d9ab0578c85dbf4e.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> SurveyMonkey | [SurveyMonkey](https://claude.com/marketplace/plugins/surveymonkey) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/abde76af4b6a0d6141b2ee7e30998756d9294c33.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Swagger | [Swagger](https://claude.com/marketplace/plugins/swagger) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/06da471ee1f93b622e1339dfe3921f0d8780822d.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Sybill | [Sybill](https://claude.com/marketplace/plugins/sybill) | — | — | Not needed | Outside first release |
| Synapse.org | [Synapse.org](https://claude.com/marketplace/plugins/synapse-org) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/5c3ff492c18a90cc7837cf25a6cd61347dd40ddc.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Synthesize Bio | [Synthesize Bio](https://claude.com/marketplace/plugins/synthesize-bio) | — | — | Not needed | Outside first release |
| <img src="https://storage.googleapis.com/granular-changelog/style-changelog/synthflow_symbol.svg" width="20" height="20" alt=""> Synthflow | [Synthflow](https://claude.com/marketplace/plugins/synthflow-connector) | — | — | Not needed | Outside first release |
| Tabs | [Tabs](https://claude.com/marketplace/plugins/tabs) | — | — | Not needed | Outside first release |
| Tactiq | [Tactiq](https://claude.com/marketplace/plugins/tactiq) | — | — | Not needed | Outside first release |
| <img src="https://cdn.sanity.io/images/o8dlvrl5/production/ab799748c3afedbddde73eb827a3d099d0f49f56-88x88.svg" width="20" height="20" alt=""> Taktile | [Taktile](https://claude.com/marketplace/plugins/taktile) | — | — | Not needed | Outside first release |
| Tana | [Tana](https://claude.com/marketplace/plugins/tana) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/c765d45d6d82f745fb0987ffc88b0f3f50b55a9c.png?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Tango | [Tango](https://claude.com/marketplace/plugins/tango) | — | — | Not needed | Outside first release |
| Taokeh | [Taokeh](https://claude.com/marketplace/plugins/taokeh) | — | — | Not needed | Outside first release |
| Taplio | [Taplio](https://claude.com/marketplace/plugins/taplio) | — | — | Not needed | Outside first release |
| Taskaid | [Taskaid](https://claude.com/marketplace/plugins/taskaid-connector) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/d61f965641f12647a92f3be035ce3f64d1d689b9.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Taskrabbit Booking Assistance | [Taskrabbit Booking Assistance](https://claude.com/marketplace/plugins/taskrabbit) | — | — | Not needed | Outside first release |
| Tavily | [Tavily](https://claude.com/marketplace/plugins/tavily-connector) | — | — | Not needed | Outside first release |
| TaxAct | [TaxAct](https://claude.com/marketplace/plugins/taxact) | — | — | Not needed | Outside first release |
| Tella | [Tella](https://claude.com/marketplace/plugins/tella-connector) | — | — | Not needed | Outside first release |
| Terminal49 | [Terminal49](https://claude.com/marketplace/plugins/terminal49) | — | — | Not needed | Outside first release |
| TestChimp MCP | [TestChimp MCP](https://claude.com/marketplace/plugins/testchimp-mcp) | — | — | Not needed | Outside first release |
| TEXT TO QUANT | [TEXT TO QUANT](https://claude.com/marketplace/plugins/texttoquant) | — | — | Not needed | Outside first release |
| The Economist - Graphs | [The Economist - Graphs](https://claude.com/marketplace/plugins/the-economist-graphs) | — | — | Not needed | Outside first release |
| Theysaid | [Theysaid](https://claude.com/marketplace/plugins/theysaid) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/44165a45221a1c98d7cacce4debe6720a71ae231.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> ThoughtSpot Spotter | [ThoughtSpot Spotter](https://claude.com/marketplace/plugins/thoughtspot-spotter) | — | — | Not needed | Outside first release |
| <img src="https://raw.githubusercontent.com/modelcontextprotocol/modelcontextprotocol/refs/heads/main/blog/static/favicon.svg" width="20" height="20" alt=""> Three.js 3D Viewer | [Three.js 3D Viewer](https://claude.com/marketplace/plugins/threejs-3d-viewer) | — | — | Not needed | Outside first release |
| ThunderPhone | [ThunderPhone](https://claude.com/marketplace/plugins/thunderphone) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/599a7eb2e4df801ccd63332c8c8a01a50793b183.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Ticket Tailor | [Ticket Tailor](https://claude.com/marketplace/plugins/ticket-tailor) | — | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/ticketmaster.svg" width="20" height="20" alt=""> Ticketmaster | [Ticketmaster](https://claude.com/marketplace/plugins/ticketmaster) | — | — | Not needed | Outside first release |
| TikTok for Business | [TikTok for Business](https://claude.com/marketplace/plugins/tiktok-for-business) | — | — | Not needed | Outside first release |
| Tiller | [Tiller](https://claude.com/marketplace/plugins/tiller) | — | — | Not needed | Outside first release |
| Tineo | [Tineo](https://claude.com/marketplace/plugins/tineo) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/308aee077d42a027cb20bcd39ed0c5044a8d523e.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Tines | [Tines](https://claude.com/marketplace/plugins/tines) | — | — | Not needed | Outside first release |
| Tines 3B | [Tines 3B](https://claude.com/marketplace/plugins/tines-3b) | — | — | Not needed | Outside first release |
| TinyFish | [TinyFish](https://claude.com/marketplace/plugins/tinyfish-connector) | — | — | Not needed | Outside first release |
| Titan Email | [Titan Email](https://claude.com/marketplace/plugins/titan-email) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/f480d10cfcdad65317bb0e795e8034a1969a8f34.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> tl;dv - AI Note Taker &amp; Meeting Recorder: Transcripts, Summaries &amp; Meeting Minutes | [tl;dv - AI Note Taker &amp; Meeting Recorder: Transcripts, Summaries &amp; Meeting Minutes](https://claude.com/marketplace/plugins/tldv) | — | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/tldraw.svg" width="20" height="20" alt=""> tldraw | [tldraw](https://claude.com/marketplace/plugins/tldraw) | — | — | Not needed | Outside first release |
| Toffu | [Toffu](https://claude.com/marketplace/plugins/toffu) | — | — | Not needed | Outside first release |
| Tomorrow.io Weather MCP App | [Tomorrow.io Weather MCP App](https://claude.com/marketplace/plugins/tomorrow-io-weather-mcp-app) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/23c4e6353ad865f19616e2abc082533795e2c493.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> TomTom Maps | [TomTom Maps](https://claude.com/marketplace/plugins/tomtom-maps) | — | — | Not needed | Outside first release |
| TopCounsel by The L Suite | [TopCounsel by The L Suite](https://claude.com/marketplace/plugins/topcounsel) | — | — | Not needed | Outside first release |
| Tracy AI Interviewer | [Tracy AI Interviewer](https://claude.com/marketplace/plugins/tracy-at-qode) | — | — | Not needed | Outside first release |
| Trainual | [Trainual](https://claude.com/marketplace/plugins/mcp-trainual-com) | — | — | Not needed | Outside first release |
| TravExp | [TravExp](https://claude.com/marketplace/plugins/travexp) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/2348040abee40190b395108c47e104d3237fd8dd.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Tray.ai | [Tray.ai](https://claude.com/marketplace/plugins/tray-ai) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/e3c7387e5662689205aaea16c7d04e6f8e4a199a.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Trellis | [Trellis](https://claude.com/marketplace/plugins/trellis) | — | — | Not needed | Outside first release |
| TreppMCP | [TreppMCP](https://claude.com/marketplace/plugins/treppmcp) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/e06c166c93b76b6ed65d745e5cbe2fda231f8f0c.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Trimble SketchUp | [Trimble SketchUp](https://claude.com/marketplace/plugins/sketchup) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/bf1fbdd86cc3f69d8153273b15c3f8760fff9a37.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Tripadvisor | [Tripadvisor](https://claude.com/marketplace/plugins/tripadvisor) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/8d547f19ecd0534343f8d8b3a7657e18e50ca23f.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Trivago | [Trivago](https://claude.com/marketplace/plugins/trivago) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/5f48e60aecbfb972dc0a330d377c23badc0023e2.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Tropic | [Tropic](https://claude.com/marketplace/plugins/tropic) | — | — | Not needed | Outside first release |
| Trussi AI | [Trussi AI](https://claude.com/marketplace/plugins/trussi-ai) | — | — | Not needed | Outside first release |
| Trustfull | [Trustfull](https://claude.com/marketplace/plugins/trustfull) | — | — | Not needed | Outside first release |
| Tseha.io | [Tseha.io](https://claude.com/marketplace/plugins/tseha) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/8e2da6351e4268b16a80190ef8e3202e2011ba0b.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Turkish Airlines | [Turkish Airlines](https://claude.com/marketplace/plugins/turkish-airlines) | — | — | Not needed | Outside first release |
| Turo | [Turo](https://claude.com/marketplace/plugins/turo) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/d756f2c5cbe025a1ec211e7d121999d1288ae70a.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Turquoise | [Turquoise](https://claude.com/marketplace/plugins/turquoise) | — | — | Not needed | Outside first release |
| Twelve Data | [Twelve Data](https://claude.com/marketplace/plugins/twelvedata) | — | — | Not needed | Outside first release |
| Twinkle Hub | [Twinkle Hub](https://claude.com/marketplace/plugins/twinkle-hub) | — | — | Not needed | Outside first release |
| TwinMind | [TwinMind](https://claude.com/marketplace/plugins/twinmind-app) | — | — | Not needed | Outside first release |
| Type | [Type](https://claude.com/marketplace/plugins/type) | — | — | Not needed | Outside first release |
| Typefully - Social Media Scheduler | [Typefully - Social Media Scheduler](https://claude.com/marketplace/plugins/typefully) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/3aeef7cbc024cf2b1ea5f570fb1c984bbe6dd1ad.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Uber | [Uber](https://claude.com/marketplace/plugins/uber) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/58631cab1e46dccf00b847c7fab44f57a96c83e5.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Uber Eats | [Uber Eats](https://claude.com/marketplace/plugins/uber-eats) | — | — | Not needed | Outside first release |
| Ubersuggest | [Ubersuggest](https://claude.com/marketplace/plugins/ubersuggest-by-neil-patel) | — | — | Not needed | Outside first release |
| Udemy Business | [Udemy Business](https://claude.com/marketplace/plugins/udemy-business) | — | — | Not needed | Outside first release |
| UKG Anywhere | [UKG Anywhere](https://claude.com/marketplace/plugins/ukg-bryte-connector) | — | — | Not needed | Outside first release |
| Unblocked | [Unblocked](https://claude.com/marketplace/plugins/unblocked) | — | — | Not needed | Outside first release |
| Unify | [Unify](https://claude.com/marketplace/plugins/unify) | — | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/unsplash.svg" width="20" height="20" alt=""> Unsplash | [Unsplash](https://claude.com/marketplace/plugins/unsplash) | — | — | Not needed | Outside first release |
| Unstructured Transform | [Unstructured Transform](https://claude.com/marketplace/plugins/unstructured-transform) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/11328bbb8d3a43f2c52297dec0d91978d8402bf4.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Unwrap | [Unwrap](https://claude.com/marketplace/plugins/unwrap) | — | — | Not needed | Outside first release |
| USAFacts Government Data Connector | [USAFacts Government Data Connector](https://claude.com/marketplace/plugins/usafacts-connector) | — | — | Not needed | Outside first release |
| UserTesting | [UserTesting](https://claude.com/marketplace/plugins/usertesting) | — | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/v0.svg" width="20" height="20" alt=""> v0 | [v0](https://claude.com/marketplace/plugins/v0) | — | — | Not needed | Outside first release |
| Vaisala Xweather | [Vaisala Xweather](https://claude.com/marketplace/plugins/vaisala-xweather) | — | — | Not needed | Outside first release |
| Validity Engage | [Validity Engage](https://claude.com/marketplace/plugins/validity-engage) | — | — | Not needed | Outside first release |
| Valuecase App | [Valuecase App](https://claude.com/marketplace/plugins/valuecase-v2) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/115f44da14dfc74606c952a792ad297d7d46a001.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Vanguard Advisor Tools | [Vanguard Advisor Tools](https://claude.com/marketplace/plugins/vanguard-advisor-tools) | — | — | Not needed | Outside first release |
| Vani by Zoho | [Vani by Zoho](https://claude.com/marketplace/plugins/vani) | — | — | Not needed | Outside first release |
| Vapi MCP | [Vapi MCP](https://claude.com/marketplace/plugins/vapi-mcp) | — | — | Not needed | Outside first release |
| Vasara | [Vasara](https://claude.com/marketplace/plugins/vasara) | — | — | Not needed | Outside first release |
| Verisk Underwriting Intelligence | [Verisk Underwriting Intelligence](https://claude.com/marketplace/plugins/verisk-underwriting-intelligence) | — | — | Not needed | Outside first release |
| Verisk XactRestore | [Verisk XactRestore](https://claude.com/marketplace/plugins/verisk-xactrestore) | — | — | Not needed | Outside first release |
| Versine | [Versine](https://claude.com/marketplace/plugins/versine) | — | — | Not needed | Outside first release |
| Vertiso Memory | [Vertiso Memory](https://claude.com/marketplace/plugins/vertiso-memory) | — | — | Not needed | Outside first release |
| viaNexus vAST | [viaNexus vAST](https://claude.com/marketplace/plugins/vianexus-vast) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/ea9cbb52189314d215217a7a44fd9dae193afde9.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Viator | [Viator](https://claude.com/marketplace/plugins/viator) | — | — | Not needed | Outside first release |
| Vibe AI | [Vibe AI](https://claude.com/marketplace/plugins/vibe-ai) | — | — | Not needed | Outside first release |
| Vibe.co | [Vibe.co](https://claude.com/marketplace/plugins/vibe-co) | — | — | Not needed | Outside first release |
| Viberate music data | [Viberate music data](https://claude.com/marketplace/plugins/viberate) | — | — | Not needed | Outside first release |
| VideoDB | [VideoDB](https://claude.com/marketplace/plugins/videodb-connector) | — | — | Not needed | Outside first release |
| vidIQ | [vidIQ](https://claude.com/marketplace/plugins/vidiq-connector) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/7ab986ffc8be9dc420049199fd9f1bb052d86174.png?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Visier | [Visier](https://claude.com/marketplace/plugins/visier) | — | — | Not needed | Outside first release |
| VistaPrint | [VistaPrint](https://claude.com/marketplace/plugins/vistaprint) | — | — | Not needed | Outside first release |
| Vital Care Finder | [Vital Care Finder](https://claude.com/marketplace/plugins/vital-care-finder) | — | — | Not needed | Outside first release |
| <img src="https://cdn.prod.website-files.com/6a3a4a8fcc44f2d2fd7292c9/6ab15a92eb029ad5b31b320e_favicon-lime%20fond%20noir.png" width="20" height="20" alt=""> Voltn | [Voltn](https://claude.com/marketplace/plugins/voltn) | — | — | Not needed | Outside first release |
| Voluum | [Voluum](https://claude.com/marketplace/plugins/voluum) | — | — | Not needed | Outside first release |
| Voyado Customer Engagement | [Voyado Customer Engagement](https://claude.com/marketplace/plugins/voyado-customer-engagement) | — | — | Not needed | Outside first release |
| Vuetify MCP | [Vuetify MCP](https://claude.com/marketplace/plugins/vuetify-mcp) | — | — | Not needed | Outside first release |
| Vylo | [Vylo](https://claude.com/marketplace/plugins/vylo) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/1303f9ffc086ae2a33c8b0415dab30d153f41626.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Wealth.com | [Wealth.com](https://claude.com/marketplace/plugins/wealth-com) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/729da6613e76b07d0729c6f2c5d5fcb0e3314fbc.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Wealthbox | [Wealthbox](https://claude.com/marketplace/plugins/wealthbox-connector) | — | — | Not needed | Outside first release |
| Webex for Claude | [Webex for Claude](https://claude.com/marketplace/plugins/webex-suite) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/d39ff3510d3d287a5a54f30bb4bf62e5169ffd28.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Webex Meetings | [Webex Meetings](https://claude.com/marketplace/plugins/webex-meetings) | — | — | Not needed | Outside first release |
| WebMCP Evaluator | [WebMCP Evaluator](https://claude.com/marketplace/plugins/webmcp-evaluator) | — | — | Not needed | Outside first release |
| Website Generator by B12 | [Website Generator by B12](https://claude.com/marketplace/plugins/website-generator-by-b12) | — | — | Not needed | Outside first release |
| Webull | [Webull](https://claude.com/marketplace/plugins/webull) | — | — | Not needed | Outside first release |
| WeInc | [WeInc](https://claude.com/marketplace/plugins/weinc-connector) | — | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/wetransfer.svg" width="20" height="20" alt=""> WeTransfer | [WeTransfer](https://claude.com/marketplace/plugins/wetransfer) | — | — | Not needed | Outside first release |
| WeWeb | [WeWeb](https://claude.com/marketplace/plugins/weweb) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/862fa8c8e7604813e84c336a9c29f603b5bbc646.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Whimsical | [Whimsical](https://claude.com/marketplace/plugins/whimsical) | — | — | Not needed | Outside first release |
| Windmill HR | [Windmill HR](https://claude.com/marketplace/plugins/windmill-hr) | — | — | Not needed | Outside first release |
| Windsor.ai for Paid Media | [Windsor.ai for Paid Media](https://claude.com/marketplace/plugins/windsor-ai-for-paid-media) | — | — | Not needed | Outside first release |
| Windsor.ai for Social Media | [Windsor.ai for Social Media](https://claude.com/marketplace/plugins/windsor-ai-for-social-media-connector) | — | — | Not needed | Outside first release |
| Wingify | [Wingify](https://claude.com/marketplace/plugins/wingify) | — | — | Not needed | Outside first release |
| WisdomAI | [WisdomAI](https://claude.com/marketplace/plugins/wisdom) | — | — | Not needed | Outside first release |
| Wispr Flow | [Wispr Flow](https://claude.com/marketplace/plugins/wispr-flow) | — | — | Not needed | Outside first release |
| Within | [Within](https://claude.com/marketplace/plugins/within) | — | — | Not needed | Outside first release |
| Wonder | [Wonder](https://claude.com/marketplace/plugins/wonder) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/440c60df5368a4e84e9f1ba8a5ba322066be01c4.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Workable | [Workable](https://claude.com/marketplace/plugins/workable) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/030f2562793b71a8af00c9931992e7b8f65f8017.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Workato | [Workato](https://claude.com/marketplace/plugins/workato) | — | — | Not needed | Outside first release |
| WorkOS | [WorkOS](https://claude.com/marketplace/plugins/workos-connector) | — | — | Not needed | Outside first release |
| Wyndham Hotels and Resorts | [Wyndham Hotels and Resorts](https://claude.com/marketplace/plugins/wyndham-hotels) | — | — | Not needed | Outside first release |
| xTiles | [xTiles](https://claude.com/marketplace/plugins/xtiles) | — | — | Not needed | Outside first release |
| Yardi Deal Manager | [Yardi Deal Manager](https://claude.com/marketplace/plugins/yardi-deal-manager) | — | — | Not needed | Outside first release |
| Yardi Matrix | [Yardi Matrix](https://claude.com/marketplace/plugins/yardi-matrix) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/02c338c0d6d1ca9aa4d97a98f6a3afee5d92a091.jpg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Yardi Virtuoso | [Yardi Virtuoso](https://claude.com/marketplace/plugins/yardi-virtuoso) | — | — | Not needed | Outside first release |
| YouTrack | [YouTrack](https://claude.com/marketplace/plugins/youtrack) | — | — | Not needed | Outside first release |
| Zacks Data | [Zacks Data](https://claude.com/marketplace/plugins/zacks-data) | — | — | Not needed | Outside first release |
| Zendesk MCP Bridge | [Zendesk MCP Bridge](https://claude.com/marketplace/plugins/zendesk-mcp-bridge) | — | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/zillow.svg" width="20" height="20" alt=""> Zillow | [Zillow](https://claude.com/marketplace/plugins/zillow) | — | — | Not needed | Outside first release |
| Zip | [Zip](https://claude.com/marketplace/plugins/zip) | — | — | Not needed | Outside first release |
| <img src="https://cdn.prod.website-files.com/693ad62eeb48e420b2465a58/6984d179969335ec6c3c7b99_zite-icon.svg" width="20" height="20" alt=""> Zite | [Zite](https://claude.com/marketplace/plugins/zite) | — | — | Not needed | Outside first release |
| Zocdoc | [Zocdoc](https://claude.com/marketplace/plugins/zocdoc) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/61806994b878fc6a8a784d7d8d63ce3aa864d64e.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Zocks | [Zocks](https://claude.com/marketplace/plugins/zocks) | — | — | Not needed | Outside first release |
| Zoho Analytics Cloud | [Zoho Analytics Cloud](https://claude.com/marketplace/plugins/zohoanalytics) | — | — | Not needed | Outside first release |
| Zoho Billing | [Zoho Billing](https://claude.com/marketplace/plugins/zohobilling) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/0d0ff58ca20683011d91b3020daedd6d79b4dd9e.svg?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Zoho Desk | [Zoho Desk](https://claude.com/marketplace/plugins/zoho-desk) · [Zoho Desk](https://claude.com/marketplace/plugins/zohodesk) | — | — | Not needed | Outside first release |
| Zoho Invoice | [Zoho Invoice](https://claude.com/marketplace/plugins/zohoinvoice) | — | — | Not needed | Outside first release |
| Zoho Mail | [Zoho Mail](https://claude.com/marketplace/plugins/zohomail) | — | — | Not needed | Outside first release |
| Zoho PageSense | [Zoho PageSense](https://claude.com/marketplace/plugins/zohopagesense) | — | — | Not needed | Outside first release |
| Zoho Payroll | [Zoho Payroll](https://claude.com/marketplace/plugins/zohopayroll) | — | — | Not needed | Outside first release |
| Zoho People | [Zoho People](https://claude.com/marketplace/plugins/zohopeople) | — | — | Not needed | Outside first release |
| <img src="https://assets.claude.com/638dfb5eb6cef053c01b61b78ff1895e6c5ab4b2.png?w=128&amp;fit=max&amp;auto=format" width="20" height="20" alt=""> Zoho Projects | [Zoho Projects](https://claude.com/marketplace/plugins/zoho-projects) · [Zoho Projects](https://claude.com/marketplace/plugins/zohoprojects) | — | — | Not needed | Outside first release |
| Zoho Show | [Zoho Show](https://claude.com/marketplace/plugins/zoho-show) | — | — | Not needed | Outside first release |
| Zoho Sign | [Zoho Sign](https://claude.com/marketplace/plugins/zohosign) | — | — | Not needed | Outside first release |
| Zoho Solo | [Zoho Solo](https://claude.com/marketplace/plugins/zohosolo) | — | — | Not needed | Outside first release |
| Zoho Sprints | [Zoho Sprints](https://claude.com/marketplace/plugins/zohosprints) | — | — | Not needed | Outside first release |
| Zoho WorkDrive | [Zoho WorkDrive](https://claude.com/marketplace/plugins/zohoworkdrive) | — | — | Not needed | Outside first release |
| <img src="https://cdn.jsdelivr.net/npm/simple-icons@14.15.0/icons/zomato.svg" width="20" height="20" alt=""> Zomato | [Zomato](https://claude.com/marketplace/plugins/zomato) | — | — | Not needed | Outside first release |
| Zoom Canvas | [Zoom Canvas](https://claude.com/marketplace/plugins/zoom-canvas) | — | — | Not needed | Outside first release |
| Zoom Whiteboard for Claude | [Zoom Whiteboard for Claude](https://claude.com/marketplace/plugins/zoom-whiteboard-for-claude) | — | — | Not needed | Outside first release |
| 中央社新聞 CNA TAIWAN NEWS | [中央社新聞 CNA TAIWAN NEWS](https://claude.com/marketplace/plugins/cna-mcp) | — | — | Not needed | Outside first release |

</details>
