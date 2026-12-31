"""Matches detected problems with the services the user sells. Fixed rules that can be explained.

Computed when a report is read, so editing the service list takes effect at once. Services are only
suggested because of a problem that was found, and only when their own text covers it.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from uuid import UUID

from zovapex.models import ResearchFinding, Service
from zovapex.modules.research.checks import CHECKS

# A problem the user wrote down themselves says more than a word in a description.
PROBLEM_POINTS, NAME_POINTS, DESCRIPTION_POINTS = 60, 45, 20
MINIMUM = 40
MAX_SERVICES = 3
_TERMS = {check.code: check.terms for check in CHECKS}
# "Slow on phones" is about speed, although it mentions phones.
_SPEED = re.compile(r"(?<!\w)(slow|speed|load(s|ing)? time)", re.IGNORECASE)
# Things that contain a term but are about something else.
_UNRELATED = re.compile(
    r"mobile (app|application|phone repair)s?|phone (system|repair)s?|social media", re.IGNORECASE
)


@dataclass(frozen=True)
class Reason:
    finding_code: str
    text: str


@dataclass(frozen=True)
class Suggestion:
    service_id: UUID
    service_name: str
    relevance: int
    reasons: list[Reason]


def _term_in(text: str, terms: Iterable[str]) -> str | None:
    return next(
        (t for t in terms if re.search(rf"(?<!\w){re.escape(t)}", text, re.IGNORECASE)), None
    )


def _covers(service: Service, terms: tuple[str, ...]) -> tuple[int, str] | None:
    """Points and an explanation, or None when nothing in the service is about this problem."""

    def related(text: str) -> str:
        # "social media" is only unrelated to other terms, so keep it where it is the term.
        return text if "social media" in terms else _UNRELATED.sub(" ", text)

    listed = next(
        (
            p
            for p in service.problems
            if _term_in(related(p), terms) and ("slow" in terms or not _SPEED.search(p))
        ),
        None,
    )
    in_name = _term_in(related(service.name), terms)
    in_description = _term_in(related(service.description), terms)
    points = (
        (PROBLEM_POINTS if listed else 0)
        + (NAME_POINTS if in_name else 0)
        + (DESCRIPTION_POINTS if in_description else 0)
    )
    if points < MINIMUM:
        return None
    if listed:
        return points, f"You list “{listed}” as a problem it fixes"
    return points, f"Its name mentions “{in_name}”"


def suggest(findings: Iterable[ResearchFinding], services: Iterable[Service]) -> list[Suggestion]:
    problems = [f for f in findings if f.outcome == "problem"]
    scored = []
    for service in services:
        reasons, best = [], 0.0
        for finding in problems:
            match = _covers(service, _TERMS.get(finding.code, ()))
            if match is None:
                continue
            points, why = match
            reasons.append(Reason(finding.code, f"{finding.title}. {why}."))
            # A strong match with a shaky or minor problem is still a weak reason to call.
            weight = (0.7 + 0.1 * finding.importance) * (finding.confidence or 0) / 100
            best = max(best, min(points, 100) * weight)
        if reasons:
            relevance = min(100, round(best + 3 * (len(reasons) - 1)))
            scored.append(Suggestion(service.id, service.name, relevance, reasons))
    return sorted(scored, key=lambda s: (-s.relevance, s.service_name.lower()))[:MAX_SERVICES]
