# Database

PostgreSQL 16+. UUID primary keys, `timestamptz` everywhere, migrations by Alembic.

Tables are migrated in the sprint that first uses them, so each ships with tests. **Implemented** marks what exists today.

## Tenancy

Each transaction sets, using `set_config(..., is_local => true)`:

- `app.user_id`: the authenticated user
- `app.organization_id`: the active organization, set only after a membership check
- `app.invitation_token_hash`: only while accepting an invitation

Tenant tables have `ENABLE` and `FORCE ROW LEVEL SECURITY`. A missing setting evaluates to NULL and matches no rows. The runtime role `zovapex_app` is not the owner, a superuser or `BYPASSRLS`; the API refuses to start in production otherwise.

`users`, `auth_sessions` and `auth_tokens` are global identity tables without RLS, because they are read before a tenant is known. Only the `auth` and `team` modules query them. `places` and `place_datasets` are also global: public directory data, the same for everyone, which the runtime role can only read.

## ER diagram: implemented

```mermaid
erDiagram
  users ||--o{ memberships : has
  organizations ||--o{ memberships : has
  organizations ||--o{ invitations : issues
  organizations ||--o{ audit_logs : records
  users ||--o{ auth_sessions : opens
  users ||--o{ auth_tokens : receives
  organizations ||--o{ auth_sessions : "active in"
  organizations ||--o{ services : sells
  organizations ||--o{ leads : owns
  leads ||--|{ lead_sources : "found via"
  organizations ||--o{ automation_jobs : runs
  leads ||--o{ research_reports : has
  automation_jobs ||--o{ research_reports : produces
  research_reports ||--o{ research_pages : visited
  research_reports ||--o{ research_findings : concludes
  organizations ||--o{ integration_credentials : stores
```

| Table | Key points |
|---|---|
| `users` | Unique lower-cased email; Argon2id hash |
| `organizations` | Name, unique slug, country, time zone, postal address (needed for sender identification) |
| `memberships` | Unique `(organization_id, user_id)`; role check constraint |
| `invitations` | Token stored as SHA-256; partial unique index on pending email per organization |
| `auth_sessions` | Token stored as SHA-256; idle and absolute expiry; revocation |
| `auth_tokens` | Single-use email verification and password reset tokens |
| `audit_logs` | Runtime role has only SELECT and INSERT |
| `services` | Unique name per organization, ignoring case; archived, never deleted |
| `leads` | Unique `(organization_id, domain)` among live rows; `name_key` for duplicate checks; soft delete, remembered so automatic runs do not add it again |
| `lead_sources` | Provider, reference, URL, source date, confidence with reasons, original record. Runtime role has only SELECT and INSERT |
| `automation_jobs` | Position, counts and payload; payload removed when the job succeeds or is cancelled |
| `integration_credentials` | AES-256-GCM ciphertext, nonce, key id, masked hint; unique per provider |
| `research_reports` | One per website and request; status, reason when unreadable, how the website describes itself |
| `research_pages` | Each visited page, its measurements and picture keys. Runtime role has only SELECT and INSERT |
| `research_findings` | Outcome of each check; a claim without evidence and confidence is refused by a constraint. Runtime role has only SELECT and INSERT |
| `places` | Shared directory from Foursquare Open Source Places; loaded by the operator as table owner |
| `place_datasets` | Release date and size of each loaded country |

## ER diagram: planned

```mermaid
erDiagram
  leads ||--o{ lead_contacts : has
  research_reports ||--o{ lead_problems : yields
  research_findings }o--o{ lead_problems : proves
  services ||--o{ lead_problems : matches
  lead_contacts ||--o{ email_verifications : has
  lead_contacts ||--o{ consent_records : has
  campaigns ||--o{ campaign_steps : has
  campaigns ||--o{ campaign_leads : targets
  leads ||--o{ campaign_leads : in
  campaign_leads ||--o{ email_drafts : has
  email_drafts ||--o{ email_approvals : has
  email_drafts ||--o| email_messages : becomes
  email_messages ||--o{ email_events : receives
  email_messages ||--o{ inbox_threads : starts
  inbox_threads ||--o{ inbox_messages : contains
  inbox_messages ||--o{ reply_classifications : classified
  organizations ||--o{ suppressions : keeps
  organizations ||--|| subscriptions : pays
  organizations ||--o{ usage_records : accrues
```

| Table | Important constraints |
|---|---|
| `lead_contacts` | Unique `(org, lead, email_normalized)`; `recipient_type` (corporate, sole trader, unknown); address source URL |
| `lead_problems` | Requires at least one finding; confidence, rank, matched service |
| `email_verifications` | Append-only; provider, raw status, mapped status, response, checked at |
| `consent_records` | Append-only; legal basis, evidence, country, recorded by |
| `email_drafts` | Immutable versions; `content_hash` |
| `email_approvals` | References draft id **and** content hash, so an edit invalidates it |
| `email_messages` | Unique idempotency key; unique `(campaign_lead, step)` |
| `email_events` | Unique `(provider, provider_event_id)` against replay |
| `suppressions` | Unique `(org, email_hash)`; retained after contact deletion |
| `usage_records` | Append-only; unique idempotency key |

Foreign keys between tenant tables are composite on `(organization_id, id)`. Every tenant table is indexed with `organization_id` first.

## Retention

| Data | Default | Configurable |
|---|---|---|
| Expired sessions and tokens | 30 days after expiry (**implemented**, daily task) | No |
| Raw page content | 90 days | Yes, shorter |
| Leads never contacted | 12 months | Yes |
| Messages and events | 24 months | Yes |
| Consent records and suppressions | Kept while the organization exists; suppressions as hashes | No |
| Audit logs | 24 months | Yes, longer |

## Backups

Production: managed Postgres with point-in-time recovery of at least 7 days, plus a daily logical dump. A restore rehearsal is part of Sprint 11; a backup is not counted until it has been restored.
