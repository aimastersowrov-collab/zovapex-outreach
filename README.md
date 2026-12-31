# Zovapex Outreach AI

Cold outreach written from evidence on each prospect's own website. Multi-tenant SaaS.

**Status:** Sprint 01 (foundation) is complete. Lead discovery, research, drafting and sending are not built yet; see [docs/ROADMAP.md](docs/ROADMAP.md).

## Run it

```bash
cp .env.example .env
```

```bash
docker compose up --build
```

- App: http://localhost:3000
- Account emails (verification, invitations): http://localhost:8025
- API docs: http://localhost:8000/docs

## Develop without containers for the apps

Needs Python 3.13, [uv](https://docs.astral.sh/uv/), Node 22 and pnpm. Start only the services with `docker compose up -d postgres redis mailpit`, then:

```bash
cd apps/api && uv sync && ZOVAPEX_MIGRATION_DATABASE_URL=postgresql+psycopg://zovapex_owner:zovapex_owner@localhost:5432/zovapex uv run alembic upgrade head && uv run uvicorn zovapex.main:app --reload --no-proxy-headers
```

```bash
cd apps/web && pnpm install && pnpm dev
```

Account emails are printed in the worker log (`uv run celery -A zovapex.worker.app worker`) unless `ZOVAPEX_MAIL_BACKEND=smtp`.

## Test

Tests use real Postgres and Redis, in databases named `zovapex_test` and `zovapex_e2e` that they drop and recreate.

```bash
export TEST_ADMIN_DATABASE_URL=postgresql://postgres:postgres@localhost:5432/postgres
```

```bash
cd apps/api && uv run ruff check . && uv run mypy && uv run pytest
```

```bash
cd apps/web && pnpm lint && pnpm typecheck && pnpm test && pnpm build && pnpm e2e
```

## Rules for contributors

- A new tenant table needs forced row level security in its migration. `tests/test_tenancy.py` fails otherwise.
- Never give the API or workers the migration database URL.
- Record an audit entry in the same transaction as any change to people, permissions, settings or sending.
- Unfinished features stay out of the navigation. No sample data in place of real data.

## Production configuration

Settings are environment variables prefixed `ZOVAPEX_`, listed in `apps/api/zovapex/core/config.py`. With `ZOVAPEX_ENVIRONMENT=production` the API refuses to start on unsafe values. Set `ZOVAPEX_TRUSTED_PROXY_HOPS` to the number of proxies that append to `X-Forwarded-For` in front of the API, or every visitor shares one rate limit and one logged address. Expose the web app only through such a proxy, never directly.

## Documentation

[Product](docs/PRD.md) · [Architecture](docs/ARCHITECTURE.md) · [Database](docs/DATABASE.md) · [AI design](docs/AI_AGENT_DESIGN.md) · [API](docs/API_SPECIFICATION.md) · [Security](docs/SECURITY.md) · [Compliance](docs/COMPLIANCE.md) · [Roadmap](docs/ROADMAP.md)
