"""What the visitor answers. Shared by the service and its client, which validates against it."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

ProblemCode = Literal[
    "address",  # the domain does not exist
    "unreachable",  # nothing answers
    "certificate",  # browsers show a security warning
    "timeout",
    "refused",  # the site does not want automated visitors
    "robots",  # robots.txt asks robots to stay away
    "http_error",
    "not_a_page",
    "platform",  # leads to a page on somebody else's platform
    "unsafe",  # not a public internet address
    "crashed",
]
Line = Annotated[str, StringConstraints(max_length=300)]
Url = Annotated[str, StringConstraints(max_length=2000)]
Count = Annotated[int, Field(ge=0, le=10_000_000_000)]


class Problem(BaseModel):
    code: ProblemCode
    message: Line
    status: int | None = None


class Heading(BaseModel):
    level: int = Field(ge=1, le=6)
    text: Line


class Link(BaseModel):
    url: Url
    text: Line
    # Distance from the top of the page, in phone pixels. None when it is not visible.
    top: int | None


class Form(BaseModel):
    # Visible fields a person fills in: the input type, or "textarea" or "select".
    fields: list[Line] = Field(max_length=100)
    top: int | None


class Facts(BaseModel):
    """What a phone-sized browser saw after the page had loaded."""

    title: Line
    description: Annotated[str, StringConstraints(max_length=1000)] | None
    robots: Line | None
    language: Line | None
    has_viewport: bool
    headings: list[Heading] = Field(max_length=60)
    # There is a main heading (H1), but not one a phone shows. Search engines can still read it.
    hidden_main_heading: bool = False
    links: list[Link] = Field(max_length=400)
    # The page has more links than these, so a link that is not here may still exist.
    links_cut: bool = False
    buttons: list[Link] = Field(max_length=100)
    forms: list[Form] = Field(max_length=20)
    frame_hosts: list[Line] = Field(max_length=30)
    structured_types: list[Line] = Field(max_length=50)
    has_phone_link: bool
    has_email_link: bool
    # Distance of the first visible phone or email link from the top of the page.
    contact_link_top: int | None = None
    # Things the code of the page hints at, whether or not they were visible.
    signs: list[Literal["reviews", "social", "form", "business"]] = Field(default=[], max_length=4)
    image_count: Count
    images_without_alt: Count
    broken_images: list[Url] = Field(max_length=10)
    # Width the content needs, and width of the phone screen, in the same unit.
    content_width: Count
    screen_width: Count
    text_length: Count
    small_text_length: Count
    text: Annotated[str, StringConstraints(max_length=20_000)]


class Timing(BaseModel):
    """Lab measurement on a simulated phone connection. Not what real visitors experienced."""

    largest_paint_ms: Count | None
    layout_shift: float | None = Field(ge=0)
    received_bytes: Count
    request_count: Count
    finished: bool
    # How many separate loads were measured. The fastest is reported.
    runs: int


class SiteIn(BaseModel):
    url: Url


class SiteOut(BaseModel):
    """Where an address leads, before any page is opened in a browser."""

    url: Url
    problem: Problem | None = None
    # Why https could not be used, when only http answers.
    https_error: Line | None = None
    redirects: list[Url] = Field(default_factory=list, max_length=10)
    robots_url: Url | None = None
    has_robots: bool = False
    crawl_delay: float = Field(default=0, ge=0)
    sitemap_url: Url | None = None


class PageIn(BaseModel):
    url: Url
    # The first page is also shown on a desktop screen, and measured twice when it seems slow.
    first: bool = False


class PageOut(BaseModel):
    url: Url
    final_url: Url
    status: int | None = None
    problem: Problem | None = None
    facts: Facts | None = None
    timing: Timing | None = None
    # JPEG images, base64.
    phone_image: Annotated[str, StringConstraints(max_length=3_000_000)] | None = None
    desktop_image: Annotated[str, StringConstraints(max_length=3_000_000)] | None = None


class LinksIn(BaseModel):
    urls: list[Url] = Field(min_length=1, max_length=10)
    delay: float = Field(ge=0, le=30)


class LinkOut(BaseModel):
    url: Url
    # None when it was not requested, or gave no clear answer.
    status: int | None
