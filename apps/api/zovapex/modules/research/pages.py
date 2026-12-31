"""Chooses which pages of a website are worth a visit."""

import re
from collections.abc import Iterable
from urllib.parse import unquote, urlsplit

from zovapex.modules.research.languages import LANGUAGES, Words, says, words_for
from zovapex.visitor.contract import Facts, Link

MAX_PAGES = 6
MAX_LINKS = 20
KINDS = ("contact", "booking", "services", "about", "pricing", "reviews")
_FILES = (
    ".pdf", ".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg", ".zip", ".doc", ".docx", ".xls",
    ".xlsx", ".mp4", ".mp3", ".ics", ".xml", ".css", ".js",
)  # fmt: skip
# Visiting one of these could change something or needs an account.
AVOID = re.compile(
    r"/((log|sign)-?(in|out|up)|wp-admin|cart|checkout|((my|create)-)?account|register|wishlist)"
    r"(?![\w-])|log-?out|sign-?out|add-to-cart",
    re.IGNORECASE,
)


def host(url: str) -> str:
    return (urlsplit(url).hostname or "").removeprefix("www.")


def key(url: str) -> str:
    """Addresses that differ only in www, scheme or a trailing slash are one page."""
    parts = urlsplit(url)
    return f"{host(url)}{parts.path.rstrip('/')}?{parts.query}"


def internal(facts: Facts, page_url: str) -> list[Link]:
    """Links to other pages of the same website, in page order, each address once."""
    found: dict[str, Link] = {}
    for link in facts.links:
        parts = urlsplit(link.url)
        path = parts.path.lower()
        if host(link.url) != host(page_url) or key(link.url) == key(page_url):
            continue
        if path.endswith(_FILES) or AVOID.search(f"{path}?{parts.query}"):
            continue
        known = found.get(key(link.url))
        if known is None or (not known.text and link.text):
            found[key(link.url)] = link
    return list(found.values())


def kind_of(link: Link, words: Words) -> str | None:
    path = unquote(urlsplit(link.url).path).replace("-", " ").replace("_", " ").replace("/", " ")
    for kind in KINDS:
        pattern = getattr(words, kind)
        if says(pattern, path) or (len(link.text) < 40 and says(pattern, link.text)):
            return kind
    return None


def choose(facts: Facts, page_url: str) -> list[tuple[str, str]]:
    """Up to MAX_PAGES - 1 further pages: one of each kind, then whatever the menu lists first."""
    words = words_for(facts.language) or LANGUAGES["en"]
    links = internal(facts, page_url)
    by_kind: dict[str, Link] = {}
    others: list[Link] = []
    for link in links:
        kind = kind_of(link, words)
        if kind and kind not in by_kind:
            by_kind[kind] = link
        elif not urlsplit(link.url).query:
            others.append(link)
    chosen = [(by_kind[kind].url, kind) for kind in KINDS if kind in by_kind]
    chosen += [(link.url, "other") for link in others]
    return chosen[: MAX_PAGES - 1]


def unvisited(pages: Iterable[tuple[str, Facts]], visited: Iterable[str]) -> list[str]:
    """Internal links that were seen but not opened, for the broken link check."""
    seen = {key(url) for url in visited}
    found: dict[str, str] = {}
    for page_url, facts in pages:
        for link in internal(facts, page_url):
            if key(link.url) not in seen:
                found.setdefault(key(link.url), link.url)
    return list(found.values())[:MAX_LINKS]
