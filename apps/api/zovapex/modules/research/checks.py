"""The checks. Fixed rules over what the visitor measured: no AI, no guessing.

Every check gives exactly one of three outcomes for a website: a problem, passed, or not tested
with the reason. Problems and passes always carry the page address and what was seen there. To add
a check, write a function and register it with ``@check``.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Literal
from urllib.parse import urlsplit

from zovapex.modules.research.languages import ACCOUNT, Words, says, words_for
from zovapex.modules.research.pages import AVOID, key, kind_of
from zovapex.visitor.contract import Facts, LinkOut, Timing

Category = Literal["speed", "mobile", "links", "seo", "usability", "security", "enquiries"]

SLOW_MS = 4000
FAST_MS = 2500
HEAVY_BYTES = 8_000_000
FIRST_SCREEN = 844
PHONE_WIDTH = 390
STALE_YEARS = 2


@dataclass(frozen=True)
class SeenPage:
    url: str
    kind: str
    facts: Facts
    timing: Timing | None = None


@dataclass(frozen=True)
class MissingPage:
    """A page that a visited page links to, and that does not exist."""

    url: str
    linked_from: str
    link_text: str
    status: int


@dataclass(frozen=True)
class Site:
    """Everything the checks may look at. ``pages[0]`` is the lead's own address."""

    pages: list[SeenPage]
    today: date
    https_error: str | None = None
    sitemap_url: str | None = None
    robots_url: str | None = None
    missing: list[MissingPage] = field(default_factory=list)
    # Links that gave a clear answer, including pages that were opened.
    links_tested: int = 0
    links_found: int = 0
    phone: str | None = None

    @property
    def home(self) -> SeenPage:
        return self.pages[0]

    @property
    def words(self) -> Words | None:
        return words_for(self.home.facts.language)


@dataclass(frozen=True)
class Evidence:
    url: str
    observed: str


@dataclass(frozen=True)
class Claim:
    title: str
    evidence: list[Evidence]
    confidence: int
    reason: str


class Found(Claim):
    """A problem."""


class Passed(Claim):
    pass


@dataclass(frozen=True)
class NotTested:
    reason: str


Outcome = Found | Passed | NotTested


@dataclass(frozen=True)
class Check:
    code: str
    label: str
    category: Category
    importance: int
    # Why a problem here matters. Says what can happen, never what did happen.
    why: str
    # Words in a service that show it addresses this. See matching.py.
    terms: tuple[str, ...]
    run: Callable[[Site], Outcome]


@dataclass(frozen=True)
class Result:
    check: Check
    outcome: Outcome


CHECKS: list[Check] = []

MEASURED = "Read directly from the page."
NO_WORDS = "The website does not say it is in a language whose wording we know."


def check(
    code: str, label: str, category: Category, importance: int, why: str, *terms: str
) -> Callable[[Callable[[Site], Outcome]], Callable[[Site], Outcome]]:
    def register(run: Callable[[Site], Outcome]) -> Callable[[Site], Outcome]:
        CHECKS.append(Check(code, label, category, importance, why, terms, run))
        return run

    return register


def run_checks(site: Site) -> list[Result]:
    return [Result(c, c.run(site)) for c in CHECKS]


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}{'' if number == 1 else 's'}"


def _absence(site: Site) -> str:
    return (
        f"Looked for on the {_count(len(site.pages), 'page')} we opened. "
        "It may exist on a page we did not open."
    )


def _unproven(site: Site, sign: str | None = None) -> str | None:
    """Why something we did not see may still exist. Then its absence must not be claimed."""
    if any(p.facts.links_cut for p in site.pages):
        return "A page has more links than we read, so this one may exist."
    if sum(p.facts.text_length for p in site.pages) < 300:
        return "The website showed us almost no text, so it may not have loaded completely."
    if any(sign in p.facts.signs for p in site.pages):
        return "The code of the website hints at it, but we did not see it. Please look yourself."
    return None


def _everywhere(site: Site, observed: str) -> list[Evidence]:
    return [Evidence(page.url, observed) for page in site.pages]


WEB = (
    "web design",
    "website design",
    "web development",
    "website development",
    "redesign",
    "website build",
    "new website",
    "web developer",
    "web designer",
)
SEO = ("seo", "search engine", "google ranking", "organic search", "local search")


@check(
    "speed",
    "Loading speed on a phone",
    "speed",
    3,
    "People on phones often leave a page that takes long to show its main content, "
    "and Google recommends showing it within 2.5 seconds.",
    "speed",
    "slow",
    "fast",
    "loading",
    "load time",
    "performance",
    "core web vitals",
    *WEB,
)
def _speed(site: Site) -> Outcome:
    timing = site.home.timing
    if timing is None or timing.largest_paint_ms is None:
        return NotTested("The browser did not report when the main content appeared.")
    seconds = timing.largest_paint_ms / 1000
    megabytes = timing.received_bytes / 1_000_000
    evidence = [
        Evidence(
            site.home.url,
            f"The main content appeared after {seconds:.1f} seconds. The page loaded "
            f"{megabytes:.1f} MB in {timing.request_count} requests.",
        )
    ]
    how = "in a test from our server on a simulated 4G connection. Real visitors will differ."
    if timing.largest_paint_ms > SLOW_MS:
        times = "Slow in two loads" if timing.runs > 1 else "Slow in one load"
        confidence = 75 if timing.runs > 1 else 60
        title = f"The page takes {seconds:.1f} seconds to show its main content on a phone"
        return Found(title, evidence, confidence, f"{times} {how}")
    if timing.largest_paint_ms <= FAST_MS:
        return Passed(
            "The page shows its main content quickly on a phone", evidence, 70, f"Measured {how}"
        )
    return Passed("Loading speed on a phone is acceptable", evidence, 60, f"Measured {how}")


@check(
    "weight",
    "Page size",
    "speed",
    2,
    "A heavy page is slow and uses up mobile data for people away from Wi-Fi.",
    "speed",
    "slow",
    "loading",
    "load time",
    "performance",
    "image optimi",
    *WEB,
)
def _weight(site: Site) -> Outcome:
    timing = site.home.timing
    if timing is None:
        return NotTested("The size of the page was not measured.")
    if not timing.finished and timing.received_bytes <= HEAVY_BYTES:
        return NotTested("The page did not finish loading, so its full size is unknown.")
    megabytes = timing.received_bytes / 1_000_000
    evidence = [Evidence(site.home.url, f"{megabytes:.1f} MB downloaded to show this page.")]
    if timing.received_bytes > HEAVY_BYTES:
        return Found(
            f"The page downloads {megabytes:.0f} MB on a phone",
            evidence,
            90,
            "Counted while the page loaded.",
        )
    return Passed("The page has a reasonable size", evidence, 90, "Counted while the page loaded.")


MOBILE = ("mobile", "responsive", "phone", "smartphone", *WEB)


@check(
    "mobile_setup",
    "Set up for phones",
    "mobile",
    3,
    "Phones show such a page as a tiny copy of the desktop version, so visitors must zoom to read "
    "it. Google also uses the phone version of a page for its results.",
    *MOBILE,
)
def _mobile_setup(site: Site) -> Outcome:
    bad = [p for p in site.pages if not p.facts.has_viewport]
    if bad:
        evidence = [Evidence(p.url, "The page has no viewport setting for phones.") for p in bad]
        where = "The website is" if len(bad) == len(site.pages) else f"{_count(len(bad), 'page')} "
        verb = "" if len(bad) == len(site.pages) else ("is" if len(bad) == 1 else "are")
        return Found(f"{where}{verb} not set up for phones", evidence, 95, MEASURED)
    return Passed(
        "Set up for phones", _everywhere(site, "Has a viewport setting for phones."), 95, MEASURED
    )


@check(
    "mobile_width",
    "Fits a phone screen",
    "mobile",
    3,
    "Visitors have to scroll sideways to read, and buttons can end up off the screen.",
    *MOBILE,
)
def _mobile_width(site: Site) -> Outcome:
    pages = [p for p in site.pages if p.facts.has_viewport and p.facts.screen_width]
    if not pages:
        return NotTested(
            "The website is not set up for phones, so its phone layout was not judged."
        )
    wide = [p for p in pages if p.facts.content_width - p.facts.screen_width > 20]
    if wide:
        evidence = [
            Evidence(
                p.url,
                f"The content is {p.facts.content_width} pixels wide on a screen of "
                f"{p.facts.screen_width}.",
            )
            for p in wide
        ]
        title = f"{_count(len(wide), 'page')} wider than a phone screen"
        return Found(title, evidence, 90, f"Measured on a {PHONE_WIDTH} pixel wide phone screen.")
    return Passed(
        "Pages fit a phone screen",
        [Evidence(p.url, "Fits without scrolling sideways.") for p in pages],
        90,
        f"Measured on a {PHONE_WIDTH} pixel wide phone screen.",
    )


@check(
    "small_text",
    "Readable text on a phone",
    "mobile",
    2,
    "Small text is hard to read on a phone, and visitors who have to zoom may give up.",
    *MOBILE,
    "readab",
    "accessib",
)
def _small_text(site: Site) -> Outcome:
    pages = [p for p in site.pages if p.facts.has_viewport and p.facts.text_length >= 300]
    if not pages:
        return NotTested("There was too little text on phone-ready pages to judge.")
    shares = [(p, p.facts.small_text_length / p.facts.text_length) for p in pages]
    small = [(p, share) for p, share in shares if share > 0.4]
    if small:
        evidence = [
            Evidence(p.url, f"{share:.0%} of the text is smaller than 12 pixels.")
            for p, share in small
        ]
        return Found("Much of the text is very small on a phone", evidence, 85, MEASURED)
    return Passed(
        "Text is large enough to read on a phone",
        [
            Evidence(p.url, f"{share:.0%} of the text is smaller than 12 pixels.")
            for p, share in shares
        ],
        85,
        MEASURED,
    )


@check(
    "broken_links",
    "Broken links",
    "links",
    3,
    "Visitors who follow the link land on an error page and may leave.",
    "broken link",
    "website maintenance",
    "web maintenance",
    "website care",
    "website support",
    "technical seo",
    "site audit",
    *WEB,
)
def _broken_links(site: Site) -> Outcome:
    if site.missing:
        evidence = [
            Evidence(
                m.linked_from,
                f"The link “{m.link_text or 'without text'}” goes to {m.url}, "
                f"which answered “not found” ({m.status}).",
            )
            for m in site.missing
        ]
        title = f"{_count(len(site.missing), 'link')} to pages that do not exist"
        return Found(title, evidence, 95, "Each address was asked for twice.")
    if not site.links_tested:
        return NotTested("No links within the website could be tested.")
    observed = (
        f"{_count(site.links_tested, 'link')} within the website tested, of "
        f"{site.links_found} found. None led to a missing page."
    )
    return Passed(
        "No broken links among those tested",
        [Evidence(site.home.url, observed)],
        80,
        "Links to other websites were not tested.",
    )


@check(
    "broken_images",
    "Broken images",
    "links",
    2,
    "Missing images make a business look neglected.",
    "website maintenance",
    "web maintenance",
    "website care",
    "website support",
    *WEB,
)
def _broken_images(site: Site) -> Outcome:
    evidence = [
        Evidence(p.url, f"This image does not load: {image}")
        for p in site.pages
        for image in p.facts.broken_images
    ]
    if evidence:
        return Found(
            f"{_count(len(evidence), 'image')} not loading",
            evidence,
            80,
            "Seen in one visit. A short outage could also cause it.",
        )
    pages = [p for p in site.pages if p.facts.image_count]
    if not pages:
        return NotTested("The pages we opened have no images.")
    return Passed(
        "All images load",
        [Evidence(p.url, f"{_count(p.facts.image_count, 'image')} checked.") for p in pages],
        85,
        "Seen in one visit.",
    )


@check(
    "hidden_from_search",
    "May appear in search results",
    "seo",
    3,
    "Search engines are told to leave this page out, so people searching will not find it there.",
    *SEO,
    "technical seo",
    "indexing",
)
def _hidden(site: Site) -> Outcome:
    robots = site.home.facts.robots or ""
    if re.search(r"\b(noindex|none)\b", robots, re.IGNORECASE):
        return Found(
            "The page asks search engines not to list it",
            [Evidence(site.home.url, f"The page contains the robots setting “{robots}”.")],
            95,
            MEASURED,
        )
    observed = f"Robots setting: “{robots}”." if robots else "No setting that hides the page."
    return Passed(
        "Search engines may list the page",
        [Evidence(site.home.url, observed)],
        85,
        "The page's own setting was read. Server settings were not.",
    )


@check(
    "titles",
    "Page titles",
    "seo",
    3,
    "The title is usually the headline in search results. Without a specific one, people cannot "
    "tell what the page offers.",
    *SEO,
    "on-page",
    "metadata",
    "meta tags",
    "content",
)
def _titles(site: Site) -> Outcome:
    evidence = []
    seen: dict[str, SeenPage] = {}
    for page in site.pages:
        title = page.facts.title
        if not title:
            evidence.append(Evidence(page.url, "The page has no title."))
        elif title.casefold().strip(" -|") in (
            "home",
            "homepage",
            "home page",
            "untitled",
            "index",
            "new page",
            "welcome",
        ):
            evidence.append(Evidence(page.url, f"The title is only “{title}”."))
        elif title.casefold() in seen:
            other = seen[title.casefold()].url
            evidence.append(Evidence(page.url, f"Has the same title as {other}: “{title}”."))
        else:
            seen[title.casefold()] = page
    if evidence:
        return Found(
            f"{_count(len(evidence), 'page')} without a title of its own"
            if len(evidence) == 1
            else f"{len(evidence)} pages without a title of their own",
            evidence,
            95,
            MEASURED,
        )
    return Passed(
        "Every page has its own title",
        [Evidence(p.url, f"Title: “{p.facts.title}”.") for p in site.pages],
        95,
        MEASURED,
    )


@check(
    "descriptions",
    "Search descriptions",
    "seo",
    2,
    "Search engines often show this text under the title. Without it they pick a piece of the page "
    "themselves, which may not say why to visit.",
    *SEO,
    "on-page",
    "metadata",
    "meta tags",
    "meta description",
    "content",
)
def _descriptions(site: Site) -> Outcome:
    bad = [p for p in site.pages if not p.facts.description]
    if bad:
        evidence = [Evidence(p.url, "The page has no description for search engines.") for p in bad]
        title = f"{_count(len(bad), 'page')} without a search description"
        return Found(title, evidence, 95, MEASURED)
    return Passed(
        "Every page has a search description",
        [
            Evidence(p.url, f"Description: “{(p.facts.description or '')[:160]}”.")
            for p in site.pages
        ],
        95,
        MEASURED,
    )


@check(
    "headings",
    "Main heading",
    "seo",
    2,
    "The main heading tells visitors and search engines what the page is about.",
    *SEO,
    "on-page",
    "content",
)
def _headings(site: Site) -> Outcome:
    all_mains = {p.url: [h.text for h in p.facts.headings if h.level == 1] for p in site.pages}
    hidden = {p.url for p in site.pages if p.facts.hidden_main_heading}
    # A hidden one is there for search engines, so its page is neither good nor bad.
    mains = {url: texts for url, texts in all_mains.items() if texts or url not in hidden}
    if not mains:
        return NotTested("There is a main heading, but a phone does not show it.")
    bad = [url for url, texts in mains.items() if not texts]
    if bad:
        evidence = [Evidence(url, "No main heading (H1).") for url in bad]
        return Found(
            f"{_count(len(bad), 'page')} without a main heading",
            evidence,
            85,
            "Read on a phone screen. A heading shown as a picture is not counted.",
        )
    return Passed(
        "Every page has a main heading",
        [Evidence(url, f"Main heading: “{texts[0]}”.") for url, texts in mains.items()],
        95,
        MEASURED,
    )


@check(
    "sitemap",
    "Sitemap",
    "seo",
    1,
    "A sitemap helps search engines find every page, mainly on larger websites.",
    *SEO,
    "technical seo",
    "indexing",
)
def _sitemap(site: Site) -> Outcome:
    if site.sitemap_url:
        return Passed(
            "Has a sitemap", [Evidence(site.sitemap_url, "The sitemap can be read.")], 95, MEASURED
        )
    if site.robots_url is None:
        return NotTested("The website's robots.txt was not looked at.")
    return Found(
        "No sitemap found",
        [
            Evidence(
                site.robots_url,
                "Names no sitemap we could read, and there is none at /sitemap.xml.",
            )
        ],
        75,
        "It may be at another address known only to search engines.",
    )


# Kinds that describe a page or its content. Every other kind, such as "AutoRepair", describes the
# business: there are hundreds, so an unknown one must not lead to "no business details".
_CONTENT_TYPE = re.compile(
    r"^(https?://schema\.org/)?(web|.*page$|.*action$|.*list$|.*object$|.*article$|.*posting$"
    r"|listitem|entrypoint|blog|person|question|answer|propertyvalue|sitenavigation|wp|product"
    r"|offer|brand|service$|review|rating|comment|howto|event|thing$|speakable|creativework)",
    re.IGNORECASE,
)


@check(
    "business_details",
    "Business details for search engines",
    "seo",
    1,
    "Structured business details help search engines show opening hours, address and phone number.",
    *SEO,
    "local seo",
    "schema",
    "structured data",
    "google business",
)
def _business_details(site: Site) -> Outcome:
    named = [
        (p, [t for t in p.facts.structured_types if not _CONTENT_TYPE.search(t)])
        for p in site.pages
    ]
    evidence = [Evidence(p.url, f"Marked up as {', '.join(t[:3])}.") for p, t in named if t]
    if evidence:
        return Passed("Gives search engines its business details", evidence, 90, MEASURED)
    if reason := _unproven(site, "business"):
        return NotTested(reason)
    return Found(
        "No business details for search engines",
        _everywhere(site, "No structured data (JSON-LD) that describes the business."),
        70,
        _absence(site) + " Only the JSON-LD format was looked for.",
    )


@check(
    "image_descriptions",
    "Image descriptions",
    "usability",
    1,
    "People who use a screen reader cannot tell what these images show, and neither can search "
    "engines.",
    "accessib",
    "alt text",
    "image seo",
    "wcag",
    *SEO,
)
def _alt(site: Site) -> Outcome:
    images = sum(p.facts.image_count for p in site.pages)
    if images < 5:
        return NotTested("There were too few images to judge.")
    missing = sum(p.facts.images_without_alt for p in site.pages)
    evidence = [
        Evidence(
            p.url,
            f"{p.facts.images_without_alt} of {_count(p.facts.image_count, 'image')} "
            "have no description.",
        )
        for p in site.pages
        if p.facts.image_count
    ]
    if missing / images > 0.3:
        return Found(f"{missing} of {images} images have no description", evidence, 95, MEASURED)
    return Passed("Most images have a description", evidence, 95, MEASURED)


SECURE = (
    "https",
    "ssl",
    "security",
    "secure",
    "certificate",
    "hosting",
    "website maintenance",
    "web maintenance",
    "website care",
    *WEB,
)


@check(
    "https",
    "Secure connection",
    "security",
    3,
    "Browsers label such a website “Not secure”, which can put visitors off sending an enquiry.",
    *SECURE,
)
def _https(site: Site) -> Outcome:
    url = site.home.url
    if url.startswith("https://"):
        return Passed(
            "Uses a secure connection",
            [Evidence(url, "The page opens over https without a warning.")],
            98,
            MEASURED,
        )
    return Found(
        "The website has no secure connection",
        [Evidence(url, f"The page only opens over http. {site.https_error or ''}".strip())],
        90,
        "https was tried first and did not work.",
    )


ENQUIRY = (
    "lead generation",
    "enquir",
    "inquir",
    "conversion",
    "contact form",
    "landing page",
    "call to action",
    "calls to action",
    *WEB,
)


@check(
    "contact",
    "Ways to get in touch",
    "enquiries",
    3,
    "Someone ready to buy has no obvious way to reach the business from the website.",
    *ENQUIRY,
)
def _contact(site: Site) -> Outcome:
    found = []
    for page in site.pages:
        ways = []
        if page.facts.has_phone_link:
            ways.append("a phone link")
        if page.facts.has_email_link:
            ways.append("an email link")
        if _enquiry_form(page):
            ways.append("a form")
        if ways:
            found.append(Evidence(page.url, f"Has {' and '.join(ways)}."))
    if found:
        return Passed("Visitors can get in touch from the website", found, 90, MEASURED)
    if reason := _unproven(site, "form"):
        return NotTested(reason)
    return Found(
        "No phone link, email link or form found",
        _everywhere(site, "No phone link, email link or enquiry form."),
        70,
        _absence(site),
    )


def _enquiry_form(page: SeenPage) -> bool:
    """A form with a field for a message or contact details, unlike a search box or a login."""
    if AVOID.search(urlsplit(page.url).path):
        return False
    return any(
        "password" not in form.fields
        and (
            "textarea" in form.fields
            or "tel" in form.fields
            or ("email" in form.fields and len(form.fields) > 1)
        )
        for form in page.facts.forms
    )


CART = re.compile(r"/(cart|checkout|basket|warenkorb|panier|carrito|carrello|winkelwagen)\b", re.I)
_BOOKING_HOSTS = re.compile(
    r"calendly|acuityscheduling|squareup|fresha|setmore|simplybook|timely|cliniko|hotdoc"
    r"|healthengine|opentable|resdiary|sevenrooms|nookal|gettimely|mindbody|booksy|typeform"
    r"|jotform|hsforms|hubspot|docs\.google|bookings",
    re.IGNORECASE,
)


@check(
    "online_enquiry",
    "Enquire or book online",
    "enquiries",
    2,
    "People who look outside opening hours, or prefer not to call, cannot make an enquiry "
    "straight away.",
    "booking",
    "appointment",
    "reservation",
    *ENQUIRY,
)
def _online_enquiry(site: Site) -> Outcome:
    if site.words is None:
        return NotTested(NO_WORDS)
    found = []
    for page in site.pages:
        frame = next((h for h in page.facts.frame_hosts if _BOOKING_HOSTS.search(h)), None)
        link = next(
            (
                x
                for x in [*page.facts.links, *page.facts.buttons]
                if x.text and len(x.text) < 60 and says(site.words.booking, x.text)
            ),
            None,
        )
        if _enquiry_form(page):
            found.append(Evidence(page.url, "Has an enquiry form."))
        elif frame:
            found.append(Evidence(page.url, f"Has a form or booking tool from {frame}."))
        elif link:
            found.append(Evidence(page.url, f"Has a “{link.text}” button or link."))
    if found:
        return Passed("Visitors can enquire or book online", found, 80, MEASURED)
    if any(CART.search(urlsplit(x.url).path) for p in site.pages for x in p.facts.links):
        return NotTested("The website is an online shop, where visitors buy instead of enquiring.")
    if reason := _unproven(site, "form"):
        return NotTested(reason)
    return Found(
        "No online enquiry form or booking found",
        _everywhere(site, "No enquiry form, booking link or booking tool."),
        65,
        _absence(site),
    )


@check(
    "first_screen_action",
    "Clear next step",
    "enquiries",
    2,
    "Visitors see no obvious next step when the page opens on a phone, so some may not look "
    "further.",
    "user experience",
    "ux",
    *ENQUIRY,
)
def _first_screen(site: Site) -> Outcome:
    facts, words = site.home.facts, site.words
    if words is None:
        return NotTested(NO_WORDS)
    if not facts.has_viewport:
        return NotTested(
            "The website is not set up for phones, so its first screen was not judged."
        )
    if facts.contact_link_top is not None and facts.contact_link_top < FIRST_SCREEN:
        return Passed(
            "The first screen offers a clear next step",
            [Evidence(site.home.url, "A phone or email link is visible without scrolling.")],
            85,
            MEASURED,
        )
    visible = [
        x
        for x in [*facts.links, *facts.buttons]
        if x.top is not None and x.top < FIRST_SCREEN and x.text
    ]
    action = next(
        (
            x
            for x in visible
            if len(x.text) < 60 and says(words.action, x.text) and not says(ACCOUNT, x.text)
        ),
        None,
    )
    if action:
        return Passed(
            "The first screen offers a clear next step",
            [Evidence(site.home.url, f"“{action.text}” is visible without scrolling.")],
            80,
            MEASURED,
        )
    if len(visible) < len(
        [x for x in [*facts.links, *facts.buttons] if x.top is not None and x.top < FIRST_SCREEN]
    ):
        return NotTested("The first screen has buttons without text, whose purpose is unclear.")
    if reason := _unproven(site):
        return NotTested(reason)
    return Found(
        "No clear next step on the first screen of a phone",
        [
            Evidence(
                site.home.url,
                "No button or link to contact, call, book, buy or ask for a quote "
                "is visible without scrolling.",
            )
        ],
        60,
        "Judged by the wording of buttons and links. Unusual wording would be missed.",
    )


@check(
    "tap_to_call",
    "Tap to call",
    "enquiries",
    2,
    "People on a phone cannot tap the number to call. They have to copy or remember it.",
    *MOBILE,
    *ENQUIRY,
)
def _tap_to_call(site: Site) -> Outcome:
    linked = [p for p in site.pages if p.facts.has_phone_link]
    if linked:
        return Passed(
            "The phone number can be tapped to call",
            [Evidence(p.url, "Has a phone link.") for p in linked],
            95,
            MEASURED,
        )
    digits = re.sub(r"\D", "", site.phone or "")[-8:]
    if len(digits) < 8:
        return NotTested("The lead has no phone number to look for on the website.")
    shown = [p for p in site.pages if digits in re.sub(r"[\s().\-\u2013/]", "", p.facts.text)]
    if not shown:
        return NotTested("The lead's phone number does not appear on the pages we opened.")
    return Found(
        "The phone number cannot be tapped to call",
        [Evidence(p.url, f"Shows the number {site.phone} as plain text.") for p in shown],
        90,
        "The lead's phone number was found in the text of the page, with no phone link on "
        "any page we opened.",
    )


@check(
    "long_form",
    "Form length",
    "enquiries",
    1,
    "The more fields a form has, the more people tend to abandon it.",
    "user experience",
    "ux",
    *ENQUIRY,
)
def _long_form(site: Site) -> Outcome:
    forms = [(p, max(len(f.fields) for f in p.facts.forms)) for p in site.pages if _enquiry_form(p)]
    if not forms:
        return NotTested("No enquiry form was found on the pages we opened.")
    evidence = [Evidence(p.url, f"The form has {_count(n, 'visible field')}.") for p, n in forms]
    longest = max(n for _, n in forms)
    if longest > 10:
        return Found(f"The enquiry form asks for {longest} things", evidence, 85, MEASURED)
    return Passed("The enquiry form is reasonably short", evidence, 85, MEASURED)


@check(
    "services_page",
    "Page about services",
    "usability",
    2,
    "Visitors and search engines cannot see in detail what the business offers.",
    "content",
    "copywriting",
    *SEO,
    *WEB,
)
def _services_page(site: Site) -> Outcome:
    if site.words is None:
        return NotTested(NO_WORDS)
    for page in site.pages:
        if page.kind == "services":
            return Passed(
                "Describes its services on a page of their own",
                [Evidence(page.url, "Opened as the services page.")],
                80,
                MEASURED,
            )
        for link in page.facts.links:
            if kind_of(link, site.words) == "services":
                observed = f"Links to “{link.text}” at {link.url}."
                return Passed(
                    "Describes its services on a page of their own",
                    [Evidence(page.url, observed)],
                    70,
                    MEASURED,
                )
    for page in site.pages:
        # Often one long page, or a page with a name of its own such as "How we help".
        titles = [h.text for h in page.facts.headings]
        titles += [page.facts.title] if page is not site.home else []
        if title := next((t for t in titles if says(site.words.services, t)), None):
            observed = f"A title or heading says “{title}”."
            return Passed("Describes its services", [Evidence(page.url, observed)], 60, MEASURED)
    if reason := _unproven(site):
        return NotTested(reason)
    return Found(
        "No page about services or products found",
        _everywhere(site, "No link that names services, products or similar."),
        55,
        _absence(site) + " Unusual wording would be missed.",
    )


@check(
    "reviews",
    "Reviews or testimonials",
    "usability",
    1,
    "New visitors see nothing from other customers that would help them trust the business.",
    "review",
    "reputation",
    "testimonial",
    "case stud",
)
def _reviews(site: Site) -> Outcome:
    if site.words is None:
        return NotTested(NO_WORDS)
    for page in site.pages:
        places = [h.text for h in page.facts.headings] + [x.text for x in page.facts.links]
        for text in places:
            if text and len(text) < 100 and says(site.words.reviews, text):
                return Passed(
                    "Shows reviews or testimonials", [Evidence(page.url, f"“{text}”")], 75, MEASURED
                )
        if any("review" in t.lower() or "rating" in t.lower() for t in page.facts.structured_types):
            return Passed(
                "Shows reviews or testimonials",
                [Evidence(page.url, "Contains review data for search engines.")],
                75,
                MEASURED,
            )
    if reason := _unproven(site, "reviews"):
        return NotTested(reason)
    return Found(
        "No reviews or testimonials found",
        _everywhere(site, "No heading or link about reviews, testimonials or case studies."),
        55,
        _absence(site) + " Reviews without a heading would be missed.",
    )


SOCIAL = {
    "facebook.com": "Facebook",
    "instagram.com": "Instagram",
    "linkedin.com": "LinkedIn",
    "tiktok.com": "TikTok",
    "youtube.com": "YouTube",
    "x.com": "X",
    "twitter.com": "X",
    "pinterest.com": "Pinterest",
}


def social_links(pages: list[SeenPage]) -> dict[str, tuple[str, str]]:
    """Profile address and the page linking to it, by network. Profiles are never opened."""
    found: dict[str, tuple[str, str]] = {}
    for page in pages:
        for link in page.facts.links:
            bare = key(link.url)
            for domain, name in SOCIAL.items():
                on_network = bare.startswith(f"{domain}/")
                shares = re.search(r"/(share|sharer|intent|sharearticle|pin/create)", bare, re.I)
                if on_network and not shares and len(bare.split("?")[0]) > len(domain) + 1:
                    found.setdefault(name, (link.url, page.url))
    return found


@check(
    "social",
    "Links to social profiles",
    "usability",
    1,
    "Visitors who want to see recent work or follow the business find no way to do so.",
    "social media",
    "social marketing",
    "facebook",
    "instagram",
)
def _social(site: Site) -> Outcome:
    found = social_links(site.pages)
    if found:
        return Passed(
            "Links to its social profiles",
            [Evidence(page, f"Links to {name}: {url}") for name, (url, page) in found.items()],
            95,
            MEASURED,
        )
    if reason := _unproven(site, "social"):
        return NotTested(reason)
    return Found(
        "No social profile is linked from the website",
        _everywhere(site, "No link to a social profile."),
        75,
        _absence(site) + " The business may still have profiles.",
    )


# Copyright of the map on a page, not of the website.
MAP_NOTICE = re.compile(r"map data|google|openstreetmap|mapbox|leaflet|tomtom", re.IGNORECASE)


@check(
    "copyright_year",
    "Signs of being up to date",
    "usability",
    1,
    "An old year in the footer can make visitors wonder whether the business is still active.",
    "website maintenance",
    "web maintenance",
    "website care",
    "website support",
    *WEB,
)
def _copyright(site: Site) -> Outcome:
    years: dict[str, tuple[int, str]] = {}
    for page in site.pages:
        for line in page.facts.text.split("\n"):
            if re.search(r"©|\(c\)|copyright", line, re.IGNORECASE) and not MAP_NOTICE.search(line):
                stated = [int(y) for y in re.findall(r"\b(?:19|20)\d\d\b", line)]
                if stated and page.url not in years:
                    years[page.url] = (max(stated), line.strip()[:120])
    if not years:
        return NotTested("No copyright year is shown on the pages we opened.")
    evidence = [Evidence(url, f"“{line}”") for url, (_, line) in years.items()]
    newest = max(year for year, _ in years.values())
    if site.today.year - newest >= STALE_YEARS:
        return Found(f"The footer still says {newest}", evidence, 90, MEASURED)
    return Passed("The footer shows a recent year", evidence, 90, MEASURED)


def missing_pages(links: list[LinkOut], pages: list[SeenPage]) -> list[MissingPage]:
    """Turns link answers into broken links, with the page that contains each one."""
    sources: dict[str, tuple[str, str]] = {}
    for page in pages:
        for link in page.facts.links:
            sources.setdefault(key(link.url), (page.url, link.text))
    return [
        MissingPage(answer.url, *sources[key(answer.url)], answer.status)
        for answer in links
        if answer.status in (404, 410) and key(answer.url) in sources
    ]
