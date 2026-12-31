# Zovapex Outreach AI

Cold outreach written from evidence on each prospect's own website. Multi-tenant SaaS.

**Status:** Sprints 01 (foundation), 02 (services, leads, CSV import, business directory search, background jobs) and 03 (website research) are built. How far research is proven on real websites is recorded in [docs/RESEARCH_TESTING.md](docs/RESEARCH_TESTING.md). Drafting and sending are not built yet; see [docs/ROADMAP.md](docs/ROADMAP.md).

## Run it

```bash
cp .env.example .env
```

```bash
docker compose up --build
```

The first start builds everything and takes a while. To check that the whole app works, run `infra/smoke.sh`, or `infra/smoke.sh https://example.com` to include a visit to a real website.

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

Imports, searches and account emails need the worker, `uv run celery -A zovapex.worker.app worker -Q celery,research`. The scheduler, `uv run celery -A zovapex.worker.app beat`, restarts jobs whose worker died. Account emails are printed in the worker log unless `ZOVAPEX_MAIL_BACKEND=smtp`.

Website research also needs the visitor, a separate service that opens other people's websites. Run its container, because Chromium's sandbox does not start as root:

```bash
docker compose up -d --build visitor
```

With the apps outside containers, publish its port 8200 and set `ZOVAPEX_VISITOR_URL=http://localhost:8200` for the API and the worker. Without that setting the app says that research is not available. Screenshots go to `ZOVAPEX_STORAGE_FOLDER`, or to an S3-compatible bucket when `ZOVAPEX_STORAGE_BUCKET` is set.

## Load the business directory

"Find businesses" searches a local copy of [Foursquare Open Source Places](https://docs.foursquare.com/data-products/docs/access-fsq-os-places). It stays empty, and says so, until you load at least one country:

1. Create a free account on the Foursquare Places Portal and generate an access token.
2. Use the connection snippet shown in the portal to export the places of your country as Parquet files.
3. Load them. Running it again with a newer release replaces that country in one step.

```bash
cd apps/api && ZOVAPEX_MIGRATION_DATABASE_URL=postgresql+psycopg://zovapex_owner:zovapex_owner@localhost:5432/zovapex uv run --extra directory python -m zovapex.modules.discovery.directory --country AU --release 2026-12-01 '/path/to/places/*.parquet'
```

`--release` is the date of the Foursquare release you exported. Closed and disputed places are skipped, and email addresses in the dataset are never read.

## Test

Tests use real Postgres and Redis, in databases whose names start with `zovapex_test` or `zovapex_e2e` that they drop and recreate.

```bash
export TEST_ADMIN_DATABASE_URL=postgresql://postgres:postgres@localhost:5432/postgres
```

```bash
cd apps/api && uv run ruff check . && uv run mypy && uv run pytest
```

Research tests need Chromium once: `uv run playwright install chromium`. To try research on real websites, see [docs/RESEARCH_TESTING.md](docs/RESEARCH_TESTING.md).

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

In production the visitor needs `ZOVAPEX_VISITOR_CONTACT_URL`, a public page about your robot such as [docs/ROBOT.md](docs/ROBOT.md), and must be run with `infra/chromium-seccomp.json`, as in `docker-compose.yml`. Block its access to your internal network as well.

## Documentation

[Product](docs/PRD.md) · [Architecture](docs/ARCHITECTURE.md) · [Database](docs/DATABASE.md) · [AI design](docs/AI_AGENT_DESIGN.md) · [API](docs/API_SPECIFICATION.md) · [Research testing](docs/RESEARCH_TESTING.md) · [Security](docs/SECURITY.md) · [Compliance](docs/COMPLIANCE.md) · [Roadmap](docs/ROADMAP.md)
