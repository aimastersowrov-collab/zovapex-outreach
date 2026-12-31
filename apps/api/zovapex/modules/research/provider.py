"""How research reaches a website. Another service only has to implement ``SiteVisitor``."""

from functools import lru_cache
from typing import Protocol, TypeVar

import httpx2
from pydantic import BaseModel, TypeAdapter, ValidationError

from zovapex.core.config import get_settings
from zovapex.visitor.contract import LinkOut, LinksIn, PageIn, PageOut, SiteIn, SiteOut

# Longer than the visitor's own limit, shorter than the time after which a job counts as lost.
TIMEOUT = httpx2.Timeout(140, connect=5)
T = TypeVar("T")


class VisitorUnavailable(RuntimeError):
    """The visitor service did not answer properly. Says nothing about the website."""


class SiteVisitor(Protocol):
    def open_site(self, url: str) -> SiteOut: ...

    def open_page(self, url: str, *, first: bool) -> PageOut: ...

    def check_links(self, urls: list[str], *, delay: float) -> list[LinkOut]: ...

    def healthy(self) -> bool: ...


class BrowserVisitor:
    """The visitor service in ``zovapex/visitor``."""

    def __init__(self, base_url: str) -> None:
        # Internal address, so proxy settings meant for the internet do not apply.
        self._http = httpx2.Client(base_url=base_url, timeout=TIMEOUT, trust_env=False)

    def _post(self, path: str, body: BaseModel, answer: type[T]) -> T:
        try:
            response = self._http.post(path, json=body.model_dump())
            response.raise_for_status()
            return TypeAdapter(answer).validate_json(response.content)
        except (httpx2.HTTPError, ValidationError) as error:
            raise VisitorUnavailable(f"{path}: {type(error).__name__}") from error

    def open_site(self, url: str) -> SiteOut:
        return self._post("/site", SiteIn(url=url), SiteOut)

    def open_page(self, url: str, *, first: bool) -> PageOut:
        return self._post("/page", PageIn(url=url, first=first), PageOut)

    def check_links(self, urls: list[str], *, delay: float) -> list[LinkOut]:
        return self._post("/links", LinksIn(urls=urls, delay=delay), list[LinkOut])

    def healthy(self) -> bool:
        try:
            return self._http.get("/health", timeout=5).status_code == 200
        except httpx2.HTTPError:
            return False


@lru_cache
def get_visitor() -> SiteVisitor | None:
    """None when this installation has no visitor."""
    url = get_settings().visitor_url
    return BrowserVisitor(url) if url else None
