# Roadmap

Each sprint ends with passing tests, updated docs, and approval before the next begins. Sizes are relative, not dates.

| Sprint | Scope | Size | Needs from you |
|---|---|---|---|
| **01 Foundation** (done) | Monorepo, Docker, CI, auth, tenancy with RLS, roles, team, audit log, design system | M | – |
| **02 Leads** (done) | Service catalogue, lead records, CSV import, de-duplication, discovery adapters, job framework, encrypted credentials | L | Foursquare Places Portal account, to load a country |
| **03 Research** (built; real websites: see [RESEARCH_TESTING.md](RESEARCH_TESTING.md)) | Isolated visitor with SSRF defence, page selection, 24 fixed checks, evidence, rule-based service matching | L | Page about your robot; optional storage bucket |
| 04 Intelligence (postponed: needs a paid AI key) | Claude integration, problem ranking, service matching, evidence gate, evaluation set, cost tracking | L | Anthropic API key; 30 sample sites to label |
| 05 Contacts and compliance | Contact capture, verification adapter, consent records, suppression, country policy engine | L | Verification key; legal review of policies |
| 06 Writing | Writer, deterministic checks, QA reviewer, editor with versions | M | Your best past emails as tone examples |
| 07 Sending | Approvals, SMTP and SES adapters, campaigns, follow-ups, unsubscribe, webhooks, automatic pause | L | Test mailbox and domain |
| 08 Inbox | Sync, threading, reply classification, stop rules | M | Test mailbox |
| 09 Analytics | Full dashboard, reports, cost per qualified lead | M | – |
| 10 Commercial | Plans, usage limits, Stripe, regional gateway adapter, onboarding, workspace deletion | M | Payment account |
| 11 Production | Security review, load tests, restore rehearsal, two-factor sign-in, deployment | L | Hosting and domain |

No paid service is used so far. Sprints 04 and 06 are the only ones built around a paid AI model. Sprint 05 needs a verification provider, for which the terms and price are still to be checked. Any change of order needs approval.

## Open after Sprint 01

- Two-factor authentication, email address change, and workspace deletion are not built.
- Automated accessibility checks are not in CI yet.
- ESLint 9 and TypeScript 6 are pinned because Next.js's lint preset does not support newer majors. ESLint 9 no longer receives updates; upgrade when the preset allows it.

## Open after Sprint 02

- The directory loader was tested with invented records in Foursquare's documented format, not with a real export.
- Email columns are not imported until contacts and consent records exist (Sprint 05).
- Credential storage is built and tested but unused until the first integration needs a customer's key.
- Leads cannot be merged by hand, exported, or permanently erased yet. Retention periods in DATABASE.md are not enforced for leads.

## Open after Sprint 03

- Research completed on 22 real business websites, 15 of them small. Its accuracy on new websites has not been measured by a person (step 3 in RESEARCH_TESTING.md).
- Judgements about content quality, design and positioning, and the outreach angle, need the AI steps of Sprint 04.
- Checks that depend on wording work in English, German, French, Spanish, Italian and Dutch. Elsewhere they say "not tested".
- Speed is measured from our server under simulated phone conditions, not from the visitors' country.
- Reports and screenshots are not deleted after a period yet.

## Before Sprint 07

- Follow-ups (07) must not ship before reply reading (08), or they cannot stop on a reply. The order is to be decided.
- `integration_credentials` allows one credential per provider; several mailboxes need another key.
