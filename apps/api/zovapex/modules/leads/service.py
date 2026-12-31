"""Creating leads without duplicates. Every way of adding a lead goes through ``add_leads``."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from zovapex.models import Lead, LeadSource
from zovapex.modules.leads.normalize import name_key

DETAIL_FIELDS = ("phone", "address", "locality", "region", "postcode", "country_code", "category")


@dataclass(frozen=True)
class Source:
    provider: str
    reference: str
    record: dict[str, Any]
    source_url: str | None = None
    source_date: date | None = None
    confidence: str | None = None
    confidence_reasons: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Candidate:
    """A business that may become a lead. Values are already normalized."""

    name: str
    source: Source
    website_url: str | None = None
    domain: str | None = None
    phone: str | None = None
    address: str | None = None
    locality: str | None = None
    region: str | None = None
    postcode: str | None = None
    country_code: str | None = None
    category: str | None = None

    @property
    def name_key(self) -> str:
        return name_key(self.name)


class Outcome(StrEnum):
    CREATED = "created"
    DUPLICATE = "duplicate"
    # Someone deleted this business before. An automatic run must not bring it back.
    REMOVED_BEFORE = "removed_before"


def _same(a: str | None, b: str | None) -> bool:
    return a is not None and b is not None and a.casefold() == b.casefold()


def _is_same_business(lead: Lead, candidate: Candidate) -> bool:
    if lead.domain and candidate.domain:
        return lead.domain == candidate.domain
    if lead.name_key != candidate.name_key:
        return False
    if lead.country_code and candidate.country_code and lead.country_code != candidate.country_code:
        return False
    if _same(lead.postcode, candidate.postcode) or _same(lead.locality, candidate.locality):
        return True
    # The same name with no location on either side. With one on only one side we cannot tell.
    return not any((lead.postcode, lead.locality, candidate.postcode, candidate.locality))


def lock_leads(db: Session, organization_id: UUID) -> None:
    """Serialize lead creation in one organization until commit, so checks cannot race."""
    db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(str(organization_id), 1))))


def find_matches(
    db: Session, organization_id: UUID, candidates: Iterable[Candidate], *, deleted: bool
) -> dict[int, Lead]:
    """Existing lead for each candidate position. Live leads win over deleted ones."""
    items = list(candidates)
    query = select(Lead).where(
        Lead.organization_id == organization_id,
        or_(
            Lead.domain.in_({c.domain for c in items if c.domain}),
            Lead.name_key.in_({c.name_key for c in items}),
        ),
    )
    if not deleted:
        query = query.where(Lead.deleted_at.is_(None))
    known = db.scalars(query.order_by(Lead.deleted_at.is_not(None), Lead.created_at, Lead.id)).all()
    return {
        index: match
        for index, candidate in enumerate(items)
        if (match := _match(known, candidate)) is not None
    }


def _match(known: Sequence[Lead], candidate: Candidate) -> Lead | None:
    same = [lead for lead in known if _is_same_business(lead, candidate)]
    # A shared website is stronger evidence than a shared name.
    by_domain = (lead for lead in same if lead.domain and lead.domain == candidate.domain)
    return next(by_domain, None) or next(iter(same), None)


def _add_source(db: Session, lead: Lead, source: Source) -> None:
    db.execute(
        insert(LeadSource)
        .values(
            id=uuid4(),
            organization_id=lead.organization_id,
            lead_id=lead.id,
            provider=source.provider,
            reference=source.reference,
            source_url=source.source_url,
            source_date=source.source_date,
            confidence=source.confidence,
            confidence_reasons=source.confidence_reasons,
            record=source.record,
        )
        .on_conflict_do_nothing()
    )


def add_leads(
    db: Session, organization_id: UUID, candidates: Sequence[Candidate], *, respect_deleted: bool
) -> list[tuple[Outcome, Lead]]:
    """Add candidates in order. A duplicate only fills in blanks: it never overwrites a value."""
    lock_leads(db, organization_id)
    matches = find_matches(db, organization_id, candidates, deleted=respect_deleted)
    added: list[Lead] = []
    outcomes = []
    for index, candidate in enumerate(candidates):
        lead = matches.get(index)
        if lead is None or lead.deleted_at is not None:
            lead = _match(added, candidate) or lead
        if lead is not None and lead.deleted_at is not None:
            outcomes.append((Outcome.REMOVED_BEFORE, lead))
            continue
        if lead is None:
            lead = Lead(
                id=uuid4(),
                organization_id=organization_id,
                name=candidate.name,
                name_key=candidate.name_key,
                website_url=candidate.website_url,
                domain=candidate.domain,
                **{name: getattr(candidate, name) for name in DETAIL_FIELDS},
            )
            db.add(lead)
            db.flush()
            added.append(lead)
            outcomes.append((Outcome.CREATED, lead))
        else:
            _fill_blanks(db, lead, candidate)
            outcomes.append((Outcome.DUPLICATE, lead))
        _add_source(db, lead, candidate.source)
    return outcomes


def _fill_blanks(db: Session, lead: Lead, candidate: Candidate) -> None:
    for name in DETAIL_FIELDS:
        if getattr(lead, name) is None:
            setattr(lead, name, getattr(candidate, name))
    if lead.domain is None and candidate.domain is not None:
        taken = db.scalar(
            select(Lead.id).where(
                Lead.organization_id == lead.organization_id,
                Lead.domain == candidate.domain,
                Lead.deleted_at.is_(None),
            )
        )
        if taken is None:
            lead.website_url, lead.domain = candidate.website_url, candidate.domain
    elif lead.website_url is None:
        lead.website_url = candidate.website_url
    db.flush()
