# Product requirements

Status: baseline v1, 2026-12-31. The source brief is the user's specification; this file records how it is interpreted.

## Objective

Turn "target market + services" into a reviewed queue of researched, evidence-backed, legally eligible emails. The product's advantage is that every claim in an email traces back to something observed on the prospect's own public website.

## Users

| Persona | Needs |
|---|---|
| Agency owner (Owner/Admin) | New clients without a researcher on staff; no legal or deliverability surprises |
| Outreach manager (Manager) | Build campaigns, approve batches, watch results |
| SDR (Member) | Work leads, edit drafts, handle replies |
| Client or finance (Viewer) | Read-only reporting |

## Core flow

1. Define services and value propositions.
2. Define a target: industry, country, city, business type, quantity.
3. Discover businesses from permitted sources; de-duplicate; keep provenance.
4. Research each official website. Store pages, measured signals and evidence.
5. Identify and rank problems. Discard any without evidence.
6. Match each problem to at most the few services that address it.
7. Find published addresses, verify them, record the source context.
8. Policy engine decides eligibility. AI has no vote.
9. Draft, quality-check, then queue for human approval.
10. Recheck everything at send time, send, process events and replies.

## Modules and delivery sprint

| Module | Sprint |
|---|---|
| Foundation: auth, tenancy, RBAC, audit, design system | 01 |
| B Discovery, lead management, F service catalogue, CSV import | 02 |
| C Website research engine | 03 |
| D Problem intelligence, F matching | 04 |
| E Email discovery and verification, compliance policy engine | 05 |
| G Writer, H Quality assurance | 06 |
| I Approval, J Sending, L Campaigns | 07 |
| K Inbox and reply intelligence | 08 |
| A Full dashboard, M Analytics | 09 |
| Billing, plans, usage limits, onboarding | 10 |
| Security review, load tests, backups, deployment | 11 |

The compliance policy engine ships before anything can send.

## Product rules

- An unknown is shown as unknown. No invented metrics, contacts or findings.
- Dashboards read from the database. An empty workspace shows empty states.
- No open-rate headline metric. Opens are not tracked by default.
- Hybrid is the default automation mode. No unrestricted autonomous sending exists.
- A capability that is not finished is absent from the navigation, not mocked.

## Success measures

Positive reply rate, cost per qualified lead, draft approval rate without edits, share of draft claims with valid evidence (target 100%), complaint rate below 0.1%, bounce rate below 2%.

## Out of scope for v1

LinkedIn or social automation, SMS, calling, inbox "warm-up" networks, purchased contact lists.
