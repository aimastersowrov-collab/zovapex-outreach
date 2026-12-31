# Architecture

## Overview

```mermaid
flowchart LR
  B[Browser] --> W[Next.js web]
  W -->|/api same-origin proxy| A[FastAPI]
  A --> P[(PostgreSQL + RLS)]
  A --> R[(Redis)]
  R --> Q[Celery workers]
  Q --> P
  Q --> X[Website visitor, isolated]
  Q --> C[Claude API]
  Q --> V[Provider adapters]
  Q --> S[(S3-compatible storage)]
  H[Provider webhooks] --> A
```

A modular monolith: one Python package, deployed as API, worker and scheduler processes. The website visitor runs in its own container because it handles hostile input.

## Repository

```
apps/
  api/                  FastAPI + Celery (package: zovapex)
    zovapex/
      core/             config, db, security, errors, logging, rate limits
      models/           SQLAlchemy models
      modules/<name>/   routes, schemas, service per domain
      worker/           Celery app and tasks
    migrations/         Alembic
    tests/
  web/                  Next.js (App Router)
    src/app/            routes
    src/components/     ui primitives and app shell
    src/lib/            typed API client
    e2e/                Playwright
docs/
infra/                  Dockerfiles, Postgres role bootstrap
docker-compose.yml
```

Also: `visitor/` (the isolated service) and `modules/research/`. Later: `modules/{verification,compliance,drafts,sending,campaigns,inbox,analytics,billing}`, `ai/` and `providers/`.

## Decisions

| # | Decision | Why | Cost |
|---|---|---|---|
| 1 | Modular monolith | One transaction boundary for approval and eligibility rules | Must police module boundaries |
| 2 | Synchronous SQLAlchemy + psycopg 3 | The same service code runs in the API threadpool and in Celery. Slow work is never in a request | Concurrency bounded by threads; scale by process |
| 3 | Opaque server-side sessions in an HttpOnly cookie, not JWT | Immediate revocation; nothing readable by JS | One indexed lookup per request |
| 4 | Tenant context via transaction-local Postgres settings + forced RLS | A forgotten `WHERE` returns nothing instead of leaking | Every transaction must set context |
| 5 | Separate migration role and runtime role | Runtime role owns nothing, so it cannot disable RLS | Two database URLs |
| 6 | Composite foreign keys `(organization_id, id)` between tenant tables | FK checks bypass RLS; this blocks cross-tenant references | Extra unique constraint per parent |
| 7 | Web proxies `/api` | Same-origin cookies, no CORS surface | One extra hop |
| 8 | Agents are steps in a code-controlled pipeline, not a free-running loop | Predictable cost, resumable, auditable | Less exploratory |
| 9 | Provider adapters declare capabilities, including storage rights | Terms differ per provider and must be enforced in code | Slightly more adapter work |

## External dependencies and constraints

Checked 2026-12-31. "Confirm" means the primary document could not be opened from the build environment.

| Need | Choice | Constraint that shapes the design |
|---|---|---|
| Discovery | Foursquare Open Source Places (Apache 2.0 per its docs), user import | Read 2026-12-31. Delivered through a signed-in portal, so an operator exports Parquet files and loads them into the shared `places` table. No endpoint is assumed in code. Its `email` column is never read. Release-dated, so existence is reconfirmed from the website |
| Discovery | **Not Google Places** | Terms 3.2.3(a) forbid "copy and save business names, addresses, or user reviews" and storing content outside the service. A lead database is exactly that |
| Official website lookup | Foursquare `website` field, the customer's own list, or a person | See the next row |
| Official website lookup | **Not Brave Search API** | Its terms (read 2026-12-31) forbid storing or building a database of results, using results to replace its service, and any use "in connection with … unsolicited mass distribution of email" |
| AI | Anthropic Claude API, official SDK | Default `claude-opus-5-6`, model set per step. It requires 30-day data retention |
| Verification | ZeroBounce first, behind an adapter | Status mapping in COMPLIANCE.md |
| Sending | SMTP to the customer's own mailbox, then SES | AWS's Acceptable Use Policy bars unsolicited mass email. The SES adapter therefore accepts only recipients with recorded consent |
| Billing | Stripe first, adapter for regional gateways | Stripe is not available to businesses in every country; confirm for the operating entity |

References: [Google Maps Platform Terms](https://cloud.google.com/maps-platform/terms), [AWS AUP](https://aws.amazon.com/aup/), [SES review FAQs](https://docs.aws.amazon.com/ses/latest/dg/faqs-enforcement.html), [FSQ OS Places](https://docs.foursquare.com/data-products/docs/fsq-places-open-source), [Brave Search API terms](https://api-dashboard.search.brave.com/documentation/resources/terms-of-service), [ZeroBounce status codes](https://www.zerobounce.net/docs/email-validation-api-quickstart/v2-status-codes).

## Jobs

`automation_jobs` is the source of truth; Redis only carries job ids. States: `queued → running → succeeded | failed | cancelled`, plus `paused`.

- A handler does one small step per call. The step's writes and the job's new position commit in one transaction under a row lock, so a crash, a pause or a message delivered twice neither repeats nor loses work.
- Pause and cancel take the same lock and land between steps.
- Each start is counted before any work. After 4 starts without progress the job becomes `failed` and can be tried again by a person from where it stopped.
- After 20 seconds a job goes to the back of the queue, so imports cannot hold up account email.
- Every minute the scheduler re-queues active jobs that have not moved for 3 minutes. This also covers a queue outage when the job was created.
- Uploaded file contents live in the job and are removed when it succeeds or is cancelled.

- A step that waits for the outside world (`SlowStep`) first fetches without a transaction or lock, then stores in a locked one. If the job was paused, cancelled or moved meanwhile, the answer is discarded.
- A job has one worker at a time. Only the sweeper hands a silent job to another.
- Website research has its own queue, `research`, so slow websites do not hold up imports or email.

## Website research

`visitor` (measures) → `checks.py` (judges by fixed rules) → `matching.py` (compares with the user's services). No AI is used.

- The visitor opens the home page and up to 5 more pages that matter most, such as contact and services, as a phone would, and tests up to 20 more internal links.
- Every check always ends as a problem, as passed, or as not tested with a reason. Problems and passes need a page address, what was observed there, and a confidence from 1 to 100 with its reason. A database constraint refuses a claim without evidence.
- A website that refuses, asks for a human, or forbids it in `robots.txt` gets a report that says so and no findings. Nothing is bypassed.
- Another way of researching implements `Visitor` in `provider.py`. Another language is one entry in `languages.py`. Neither depends on a country.
- Service suggestions are computed when a report is read, so changing the services takes effect at once.

## Lead de-duplication

Fixed rules, no AI. Two records are the same business when they share a website host, or when their normalised names match in the same country and city or postcode and they do not have two different websites. Pages on shared platforms such as Facebook never identify a business. A duplicate adds its source and fills empty fields; it never overwrites. Automatic runs do not bring back a deleted lead. Creation is serialised per organization with an advisory lock.

Measured on the development container: two overlapping 10,000-row imports on four threads took 30 seconds and produced 10,000 leads; a search preview over 1 million places took 0.01–0.13 seconds.

## Sending safety

A send is one row with a unique idempotency key. Inside one transaction the worker locks the message, rechecks approval hash, suppression, eligibility, account state, limits and campaign state, then marks it `sending`. SMTP cannot guarantee exactly-once: if a worker dies after handing over the message, the row stays `sending` and goes to manual review. It is never retried automatically, because a duplicate cold email is worse than a missing one.

## Estimated running cost

AI cost per fully processed lead, at list prices and an assumed 29k input / 6k–9k output tokens (including thinking) over four steps. These are estimates to be replaced by measurements in Sprint 04.

| Model for all steps | Per lead | Per 1,000 leads |
|---|---|---|
| Claude Opus 5.6 ($4 / $20 per million) | $0.24–0.30 | $240–300 |
| Claude Sonnet 5.6 ($2 / $10) | $0.12–0.15 | $120–150 |
| Claude Haiku 5.5 ($0.10 / $0.50) | about $0.01 | $6–8 |

The Batch API halves this where a delay is acceptable. Verification pricing must be taken from the provider's current price page. Small production hosting (managed Postgres, Redis, three containers, storage, monitoring) is typically $100–300 per month; this is a planning range, not a quote.
