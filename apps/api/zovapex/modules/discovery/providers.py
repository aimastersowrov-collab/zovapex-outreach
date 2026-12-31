"""Sources of new businesses. A provider only has to implement ``DiscoveryProvider``."""

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Protocol

from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.orm import Session

from zovapex.models import Place, PlaceDataset
from zovapex.modules.leads.service import Candidate, Source


@dataclass(frozen=True)
class Criteria:
    country_code: str
    keyword: str
    locality: str | None = None
    region: str | None = None
    website_required: bool = True


@dataclass(frozen=True)
class Coverage:
    country_code: str
    # Date of the data itself, not of the search.
    as_of: date
    business_count: int


@dataclass(frozen=True)
class Found:
    """``position`` lets a later call continue after this business."""

    position: str
    candidate: Candidate


class DiscoveryProvider(Protocol):
    name: str
    label: str
    licence: str

    def coverage(self, db: Session) -> list[Coverage]: ...

    def count(self, db: Session, criteria: Criteria, *, limit: int) -> int: ...

    def search(
        self, db: Session, criteria: Criteria, *, after: str | None, limit: int
    ) -> list[Found]: ...


class FoursquareOpenPlaces:
    """Foursquare Open Source Places, searched in our own copy (see ``directory.py``)."""

    name = "foursquare_os"
    label = "Foursquare Open Source Places"
    licence = "Apache 2.0, © 2024 Foursquare Labs, Inc."

    def coverage(self, db: Session) -> list[Coverage]:
        rows = db.scalars(select(PlaceDataset).order_by(PlaceDataset.country_code))
        return [Coverage(r.country_code, r.release, r.place_count) for r in rows]

    def _where(self, criteria: Criteria) -> list[ColumnElement[bool]]:
        keyword = criteria.keyword.lower()
        where = [
            Place.country_code == criteria.country_code,
            or_(
                func.lower(Place.categories).contains(keyword, autoescape=True),
                func.lower(Place.name).contains(keyword, autoescape=True),
            ),
        ]
        if criteria.locality:
            where.append(func.lower(Place.locality) == criteria.locality.lower())
        if criteria.region:
            where.append(func.lower(Place.region) == criteria.region.lower())
        if criteria.website_required:
            where.append(Place.domain.is_not(None))
        return where

    def count(self, db: Session, criteria: Criteria, *, limit: int) -> int:
        matching = select(Place.id).where(*self._where(criteria)).limit(limit).subquery()
        return db.scalar(select(func.count()).select_from(matching)) or 0

    def search(
        self, db: Session, criteria: Criteria, *, after: str | None, limit: int
    ) -> list[Found]:
        query = select(Place).where(*self._where(criteria))
        if after is not None:
            query = query.where(Place.id > after)
        places = db.scalars(query.order_by(Place.id).limit(limit))
        today = date.today()
        return [Found(place.id, self._candidate(place, today)) for place in places]

    def _candidate(self, place: Place, today: date) -> Candidate:
        confidence, reasons = rate(place, today)
        record: dict[str, Any] = {
            "name": place.name,
            "website": place.website,
            "phone": place.phone,
            "address": place.address,
            "locality": place.locality,
            "region": place.region,
            "postcode": place.postcode,
            "country": place.country_code,
            "categories": place.categories,
        }
        return Candidate(
            name=place.name,
            website_url=place.website,
            domain=place.domain,
            phone=place.phone,
            address=place.address,
            locality=place.locality,
            region=place.region,
            postcode=place.postcode,
            country_code=place.country_code,
            category=place.categories.split(";")[0].split(">")[-1].strip()[:200] or None,
            source=Source(
                provider=self.name,
                reference=place.id,
                record={key: value for key, value in record.items() if value},
                source_url=f"https://foursquare.com/placemakers/review-place/{place.id}",
                source_date=place.refreshed_on,
                confidence=confidence,
                confidence_reasons=reasons,
            ),
        )


def rate(place: Place, today: date) -> tuple[str, list[str]]:
    """How far to trust that this listing describes a business trading today. Fixed rules, no AI."""
    reasons = []
    points = 0
    age = today - place.refreshed_on if place.refreshed_on else None
    if age is None:
        reasons.append("The listing has no confirmation date")
    elif age <= timedelta(days=365):
        points += 2
        reasons.append("Listing confirmed in the last year")
    elif age <= timedelta(days=3 * 365):
        points += 1
        reasons.append("Listing last confirmed one to three years ago")
    else:
        reasons.append("Listing last confirmed over three years ago")
    if place.domain:
        points += 1
        reasons.append("Has its own website")
    else:
        reasons.append("No website of its own listed")
    return ("high" if points == 3 else "medium" if points == 2 else "low"), reasons


PROVIDERS: dict[str, DiscoveryProvider] = {
    provider.name: provider for provider in (FoursquareOpenPlaces(),)
}
