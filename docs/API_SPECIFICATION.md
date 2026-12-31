# API specification

The running API publishes its exact schema at `/openapi.json` and `/docs` (disabled in production). Browsers reach it through the web app at `/api/v1/...`.

## Conventions

- JSON, UTC timestamps in ISO 8601, UUID identifiers.
- Authentication: HttpOnly session cookie.
- State-changing requests must carry `X-Zovapex-Client` and, if an `Origin` is present, it must be the app's own.
- `X-Organization-Id` is optional. If it differs from the session's active workspace the API answers `409 workspace_changed`.
- Lists that can grow use `limit` and `cursor`, returning `next_cursor`.
- Another tenant's identifier returns the same `404` as one that does not exist.

```json
{"error": {"code": "weak_password", "message": "…", "fields": {"password": "…"}, "request_id": "…"}}
```

## Implemented

| Method | Path | Access |
|---|---|---|
| POST | `/v1/auth/register` | Public |
| POST | `/v1/auth/login` | Public |
| POST | `/v1/auth/logout` | Signed in |
| POST | `/v1/auth/verify-email` | Public |
| POST | `/v1/auth/resend-verification` | Signed in |
| POST | `/v1/auth/forgot-password` | Public |
| POST | `/v1/auth/reset-password` | Public |
| GET | `/v1/me` | Signed in |
| PATCH | `/v1/me` | Signed in |
| POST | `/v1/me/password` | Signed in |
| GET | `/v1/me/sessions` | Signed in |
| DELETE | `/v1/me/sessions/{session_id}` | Signed in |
| POST | `/v1/organizations` | Signed in |
| POST | `/v1/organizations/switch` | Signed in |
| GET | `/v1/organizations/current` | Any member |
| PATCH | `/v1/organizations/current` | Owner, Admin |
| GET | `/v1/members` | Any member |
| PATCH | `/v1/members/{membership_id}` | Owner, Admin |
| DELETE | `/v1/members/{membership_id}` | Owner, Admin; anyone for themselves |
| GET | `/v1/invitations` | Owner, Admin |
| POST | `/v1/invitations` | Owner, Admin |
| DELETE | `/v1/invitations/{invitation_id}` | Owner, Admin |
| POST | `/v1/invitations/preview` | Public |
| POST | `/v1/invitations/accept` | Signed in |
| GET | `/v1/audit-logs` | Owner, Admin |
| GET | `/v1/overview` | Any member |
| GET | `/health/live` | Public |
| GET | `/health/ready` | Public |

## Planned resource groups

`services`, `leads`, `imports`, `discovery-runs`, `research-reports`, `verifications`, `consent-records`, `suppressions`, `drafts`, `approvals`, `sending-accounts`, `campaigns`, `threads`, `analytics`, `integrations`, `billing`, `jobs`, and `/webhooks/{provider}` (signature-verified, no session). Long work returns `202` with a job id. Requests that start paid or irreversible work require an `Idempotency-Key`.
