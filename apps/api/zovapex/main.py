import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from uuid import uuid4

import sentry_sdk
import structlog
from fastapi import APIRouter, FastAPI, Request, Response
from fastapi.responses import JSONResponse
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from zovapex.core.bodylimit import BodyLimit
from zovapex.core.config import get_settings
from zovapex.core.db import assert_runtime_role_is_restricted, get_engine
from zovapex.core.errors import error_response, install_error_handlers
from zovapex.core.logging import configure_logging
from zovapex.core.ratelimit import get_redis
from zovapex.modules.audit.routes import router as audit_router
from zovapex.modules.auth.routes import router as auth_router
from zovapex.modules.discovery.routes import router as discovery_router
from zovapex.modules.jobs.routes import router as jobs_router
from zovapex.modules.leads.routes import router as leads_router
from zovapex.modules.organizations.routes import router as organizations_router
from zovapex.modules.overview.routes import router as overview_router
from zovapex.modules.research.routes import router as research_router
from zovapex.modules.services.routes import router as services_router
from zovapex.modules.team.routes import router as team_router

log = structlog.get_logger()

# The largest legitimate request is a CSV file of 4 million characters, escaped as JSON.
MAX_BODY_BYTES = 9_000_000
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    with get_engine().connect() as connection:
        assert_runtime_role_is_restricted(connection)
    yield
    get_engine().dispose()


def _install_tracing(app: FastAPI, endpoint: str) -> None:
    from opentelemetry import trace
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    provider = TracerProvider(resource=Resource.create({"service.name": "zovapex-api"}))
    exporter = OTLPSpanExporter(endpoint=f"{endpoint.rstrip('/')}/v1/traces")
    provider.add_span_processor(BatchSpanProcessor(exporter))
    trace.set_tracer_provider(provider)
    FastAPIInstrumentor.instrument_app(app)


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level, json=settings.is_production)
    if settings.sentry_dsn:
        sentry_sdk.init(
            dsn=settings.sentry_dsn,
            environment=settings.environment,
            # Request bodies and local variables can hold passwords and account links.
            data_collection={
                "user_info": False,
                "http_bodies": [],
                "stack_frame_variables": False,
            },
        )

    app = FastAPI(
        title="Zovapex Outreach AI",
        version="0.1.0",
        lifespan=lifespan,
        docs_url=None if settings.is_production else "/docs",
        redoc_url=None,
        openapi_url=None if settings.is_production else "/openapi.json",
    )
    install_error_handlers(app)
    app.add_middleware(BodyLimit, max_bytes=MAX_BODY_BYTES)

    @app.middleware("http")
    async def request_context(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request_id = str(uuid4())
        request.state.request_id = request_id
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(request_id=request_id)
        started = time.perf_counter()

        blocked = request.method not in SAFE_METHODS and (
            request.headers.get("origin", settings.web_origin) != settings.web_origin
            or "x-zovapex-client" not in request.headers
        )
        response: Response
        if blocked:
            response = error_response(
                request, 403, "cross_site_request", "This request did not come from the app."
            )
        else:
            try:
                response = await call_next(request)
            except Exception as exc:
                log.error("unhandled_error", path=request.url.path, exc_info=True)
                sentry_sdk.capture_exception(exc)
                response = error_response(
                    request, 500, "internal_error", "Something went wrong on our side. Try again."
                )
        response.headers["X-Request-Id"] = request_id
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        if not request.url.path.startswith("/health"):
            log.info(
                "request",
                method=request.method,
                path=request.url.path,
                status=response.status_code,
                duration_ms=round((time.perf_counter() - started) * 1000, 1),
            )
        return response

    v1 = APIRouter(prefix="/v1")
    for router in (
        auth_router,
        organizations_router,
        team_router,
        audit_router,
        overview_router,
        services_router,
        leads_router,
        discovery_router,
        jobs_router,
        research_router,
    ):
        v1.include_router(router)
    app.include_router(v1)

    @app.get("/health/live", tags=["health"])
    def live() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/health/ready", tags=["health"])
    def ready() -> JSONResponse:
        checks = {"database": True, "redis": True}
        try:
            with get_engine().connect() as connection:
                connection.execute(text("SELECT 1"))
        except SQLAlchemyError:
            checks["database"] = False
        try:
            get_redis().ping()
        except RedisError:
            checks["redis"] = False
        return JSONResponse(checks, status_code=200 if all(checks.values()) else 503)

    if settings.otel_exporter_otlp_endpoint:
        _install_tracing(app, settings.otel_exporter_otlp_endpoint)
    return app


app = create_app()
