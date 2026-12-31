# Security

## Controls

| Threat | Control | Status |
|---|---|---|
| Cross-tenant access | Forced RLS, non-owner runtime role, membership check per request, isolation tests | Implemented |
| SQL injection | SQLAlchemy bound parameters only | Implemented |
| XSS | React escaping, no raw HTML rendering, CSP, HttpOnly cookies | Implemented |
| CSRF | SameSite=Lax cookie, Origin check, and a required custom header on every state-changing request | Implemented |
| Password attacks | Argon2id, 12-character minimum, limits per IP and per account | Implemented |
| Session theft | 256-bit random tokens stored hashed, idle and absolute expiry, revocation, revoked on password change | Implemented |
| Account enumeration | Uniform login and reset responses with equalised hashing time. Registration does reveal an existing email; it is rate limited | Implemented, accepted risk |
| Privilege escalation | One permission matrix; nobody can grant or alter a role above their own; last owner protected under a row lock | Implemented |
| Audit tampering | Runtime role cannot update or delete audit rows | Implemented |
| Unsafe production config | Startup fails on default secrets, insecure cookies, or an over-privileged database role | Implemented |
| Credential leakage | AES-256-GCM at rest, bound to its organization and provider, rotatable keys (`ZOVAPEX_CREDENTIAL_KEYS`); redacted in logs | Implemented in `core/vault.py`; no screen or API uses it until the first integration |
| Oversized requests | Body limit enforced while reading; row, size and job limits on imports | Implemented |
| Hostile import files | Parsed as text only; website links limited to http and https; shown escaped | Implemented |
| Provenance tampering | Runtime role cannot update or delete `lead_sources` | Implemented |
| SSRF | See Website visitor | Implemented |
| Prompt injection | Tool-less steps, evidence gate, human approval | Sprints 03–06 |
| Webhook spoofing and replay | Signature check on raw body, timestamp window, unique event id | Sprint 07 |

## Website visitor

A separate service without database access, credentials or tenant data (`zovapex/visitor`).

- `http` and `https` on ports 80 and 443 only; no credentials in addresses.
- Everything Chromium asks for goes through a local filter that resolves the name, refuses any non-public address (private, loopback, link-local, metadata, CGNAT, and IPv4 inside IPv6), and connects to exactly the address it checked, so rebinding cannot switch it. Redirects and subrequests pass the same filter.
- Limits on size, time, pages and redirects.
- Chromium's own sandbox is on, and production refuses to start without it. The container is read-only, without capabilities except `SYS_CHROOT`, which that sandbox needs, and on a network without the database.
- Identifies itself honestly, obeys `robots.txt`, and does not evade blocks, logins or CAPTCHAs.
- Answers are validated again by the worker. Page text is stored and shown as text only; links are limited to http and https.

The visitor has no sign-in of its own, so it must never be reachable from outside. In production also block its access to internal addresses at the network level, as a second barrier.

## Secrets

Only from environment variables or a secret manager. `.env` is ignored by git. Nothing prefixed `NEXT_PUBLIC_` may be secret.

## Known gaps

- The job sweeper reads unfinished jobs of every organization through a read-only policy enabled by a transaction setting. It selects identifiers only.
- A failed job keeps its uploaded file until someone retries or cancels it.
- No two-factor authentication or SSO yet. TOTP should land before paid launch.
- Rate limiting fails open if Redis is down, so that a cache outage does not lock everyone out; it is logged as an error.
- Client IP is trusted from `X-Forwarded-For` only when `TRUSTED_PROXY_HOPS` is set correctly for the deployment.
- No external penetration test.
