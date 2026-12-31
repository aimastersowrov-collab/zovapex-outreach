"""Internal HTTP service. Reachable only from the workers; never publish its port."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from zovapex.core.logging import configure_logging
from zovapex.visitor import browser, web
from zovapex.visitor.contract import LinkOut, LinksIn, PageIn, PageOut, SiteIn, SiteOut
from zovapex.visitor.guard import Blocked, Guard
from zovapex.visitor.settings import get_settings

# Everything one request may download. Larger pages are cut off, and reported as unfinished.
MAX_BYTES = 80_000_000

settings = get_settings()
configure_logging("INFO", json=settings.environment == "production")
app = FastAPI(title="Zovapex website visitor", docs_url=None, redoc_url=None, openapi_url=None)
slots = asyncio.Semaphore(settings.visitor_concurrency)


@asynccontextmanager
async def guarded() -> AsyncIterator[Guard]:
    async with slots, Guard(max_bytes=MAX_BYTES, test_hosts=settings.test_hosts) as guard:
        yield guard


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/site")
async def site(data: SiteIn) -> SiteOut:
    async with guarded() as guard:
        try:
            return await web.open_site(guard, data.url)
        except Blocked as error:
            return SiteOut(url=data.url, problem=web.problem(error.code, str(error)))


@app.post("/page")
async def page(data: PageIn) -> PageOut:
    async with guarded() as guard:
        try:
            return await browser.visit(guard, data.url, first=data.first)
        except Blocked as error:
            problem = web.problem(error.code, str(error))
            return PageOut(url=data.url, final_url=data.url, problem=problem)


@app.post("/links")
async def links(data: LinksIn) -> list[LinkOut]:
    async with guarded() as guard:
        return await web.check_links(guard, data.urls, data.delay)
