"""Turns what people and datasets write into comparable values. Pure functions, no I/O."""

import ipaddress
import re
import unicodedata
from urllib.parse import urlsplit, urlunsplit

# A page on one of these belongs to the platform, so its host says nothing about the business.
SHARED_HOSTS = frozenset(
    [
        "facebook.com",
        "fb.com",
        "fb.me",
        "instagram.com",
        "linkedin.com",
        "x.com",
        "twitter.com",
        "tiktok.com",
        "youtube.com",
        "youtu.be",
        "pinterest.com",
        "threads.net",
        "wa.me",
        "whatsapp.com",
        "t.me",
        "linktr.ee",
        "google.com",
        "goo.gl",
        "g.page",
        "yelp.com",
        "tripadvisor.com",
        "foursquare.com",
        "apple.com",
        "bit.ly",
        "tinyurl.com",
        "booking.com",
        "airbnb.com",
        "ubereats.com",
        "doordash.com",
        "grubhub.com",
        "opentable.com",
        "etsy.com",
        "ebay.com",
        "amazon.com",
        # Business directories and booking marketplaces, by country.
        "yellowpages.com.au",
        "truelocal.com.au",
        "hotfrog.com.au",
        "whitepages.com.au",
        "localsearch.com.au",
        "healthengine.com.au",
        "hotdoc.com.au",
        "yellowpages.com",
        "bbb.org",
        "yell.com",
        "checkatrade.com",
        "yellowpages.ca",
        "yellow.co.nz",
        "fresha.com",
    ]
)
_LEGAL_SUFFIXES = frozenset(
    [
        "ltd",
        "limited",
        "llc",
        "llp",
        "lp",
        "inc",
        "incorporated",
        "corp",
        "corporation",
        "co",
        "company",
        "plc",
        "pty",
        "gmbh",
        "ug",
        "ag",
        "kg",
        "sarl",
        "sas",
        "bv",
        "nv",
        "oy",
        "ab",
        "aps",
        "srl",
        "spa",
    ]
)
_LABEL = re.compile(r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?")


def clean_text(value: str | None, limit: int) -> str | None:
    """Collapse whitespace and drop control characters. NULL bytes would be rejected by Postgres."""
    if value is None:
        return None
    visible = "".join(c if unicodedata.category(c)[0] != "C" else " " for c in value)
    return " ".join(visible.split())[:limit].strip() or None


def normalize_website(raw: str) -> tuple[str, str | None]:
    """Return a clean URL and the host identifying the business. Raises ValueError if unusable."""
    value = raw.strip()
    if not re.match(r"[a-z][a-z0-9+.-]*://", value, re.IGNORECASE):
        value = f"https://{value}"
    try:
        parts = urlsplit(value)
        host, port = parts.hostname or "", parts.port
    except ValueError:
        raise ValueError("This is not a valid website address.") from None
    if parts.scheme.lower() not in ("http", "https"):
        raise ValueError("Use a website address starting with http or https.")
    if parts.username is not None or parts.password is not None or port not in (None, 80, 443):
        raise ValueError("Use a plain website address without a login or port number.")
    try:
        ascii_host = host.rstrip(".").encode("idna").decode().lower()
    except UnicodeError:
        raise ValueError("This is not a valid website address.") from None
    labels = ascii_host.split(".")
    if len(labels) < 2 or len(ascii_host) > 253 or not all(_LABEL.fullmatch(x) for x in labels):
        raise ValueError("This is not a valid website address.")
    try:
        ipaddress.ip_address(ascii_host)
    except ValueError:
        pass
    else:
        raise ValueError("Use a domain name, not an IP address.")
    url = urlunsplit((parts.scheme.lower(), ascii_host, parts.path or "/", parts.query, ""))
    if len(url) > 500:
        raise ValueError("Use a website address under 500 characters.")
    if any(ascii_host == shared or ascii_host.endswith(f".{shared}") for shared in SHARED_HOSTS):
        return url, None
    return url, ascii_host.removeprefix("www.")


def name_key(name: str) -> str:
    """'Café Luna Pty. Ltd.' and 'CAFE LUNA' compare equal."""
    decomposed = unicodedata.normalize("NFKD", name.casefold())
    plain = "".join(c for c in decomposed if not unicodedata.combining(c))
    words = re.sub(r"[^\w\s]", "", plain.replace("&", " and ").replace("-", " ")).split()
    while len(words) > 1 and words[-1] in _LEGAL_SUFFIXES:
        words.pop()
    # A name made only of symbols still needs a distinct, non-empty key.
    return (" ".join(words) or name.casefold().strip())[:200]
