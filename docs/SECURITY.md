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
| SSRF | See below | Sprint 03 |
| Prompt injection | Tool-less steps, evidence gate, human approval | Sprints 03–06 |
| Webhook spoofing and replay | Signature check on raw body, timestamp window, unique event id | Sprint 07 |

## Research fetcher design (Sprint 03)

- `http` and `https` on ports 80 and 443 only; no credentials in URLs.
- Resolve DNS, reject any non-global address (private, loopback, link-local, metadata, CGNAT, IPv4-mapped IPv6), then connect to that same resolved IP so rebinding cannot switch it.
- Re-validate at every redirect, at most 5. Limits on size, time and pages.
- Browser runs in a separate container with no database credentials and no route to internal networks; every subrequest passes the same filter.
- Identifies itself honestly, honours robots.txt, and does not evade blocks, logins or CAPTCHAs.

## Secrets

Only from environment variables or a secret manager. `.env` is ignored by git. Nothing prefixed `NEXT_PUBLIC_` may be secret.

## Known gaps

- The job sweeper reads unfinished jobs of every organization through a read-only policy enabled by a transaction setting. It selects identifiers only.
- A failed job keeps its uploaded file until someone retries or cancels it.
- No two-factor authentication or SSO yet. TOTP should land before paid launch.
- Rate limiting fails open if Redis is down, so that a cache outage does not lock everyone out; it is logged as an error.
- Client IP is trusted from `X-Forwarded-For` only when `TRUSTED_PROXY_HOPS` is set correctly for the deployment.
- No external penetration test.
