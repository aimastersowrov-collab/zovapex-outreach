"""CSV import. The preview and the job parse the file with the same code."""

import csv
import io
import re
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from zovapex.models import AutomationJob
from zovapex.modules.jobs.service import JobError
from zovapex.modules.leads.normalize import clean_text, normalize_website
from zovapex.modules.leads.service import Candidate, Source, add_leads

PROVIDER = "csv_import"
MAX_ROWS = 10_000
STEP_ROWS = 200
MAX_REPORTED_PROBLEMS = 200

# Field name -> header spellings recognised when suggesting a mapping.
FIELDS: dict[str, tuple[str, ...]] = {
    "name": ("name", "business name", "company", "company name", "business", "organisation",
             "organization", "account name"),
    "website_url": ("website", "website url", "url", "domain", "web", "site", "company website"),
    "phone": ("phone", "phone number", "telephone", "tel", "mobile"),
    "address": ("address", "street", "street address", "address line 1"),
    "locality": ("city", "town", "suburb", "locality"),
    "region": ("state", "region", "province", "county"),
    "postcode": ("postcode", "post code", "zip", "zip code", "postal code"),
    "country_code": ("country", "country code"),
    "category": ("category", "industry", "type", "business type"),
}  # fmt: skip
_LIMITS = {
    "name": 200, "phone": 50, "address": 300, "locality": 120, "region": 120, "postcode": 20,
    "category": 200,
}  # fmt: skip
_COUNTRY_NAMES = {
    "united states": "US", "united states of america": "US", "usa": "US", "united kingdom": "GB",
    "uk": "GB", "great britain": "GB", "england": "GB", "scotland": "GB", "wales": "GB",
    "northern ireland": "GB", "australia": "AU", "canada": "CA", "new zealand": "NZ",
    "ireland": "IE", "germany": "DE", "france": "FR", "netherlands": "NL", "spain": "ES",
    "italy": "IT", "singapore": "SG", "india": "IN", "bangladesh": "BD",
}  # fmt: skip


class CsvError(ValueError):
    """The file cannot be read. The message is shown to the user."""


@dataclass(frozen=True)
class Table:
    headers: list[str]
    # Row number as a spreadsheet shows it, then the cells.
    rows: list[tuple[int, list[str]]]


def parse(content: str) -> Table:
    content = content.removeprefix("\ufeff")
    first_line = content.split("\n", 1)[0]
    delimiter = max(",;\t|", key=first_line.count)
    try:
        parsed = list(csv.reader(io.StringIO(content, newline=""), delimiter=delimiter))
    except csv.Error:
        raise CsvError("This file could not be read as CSV. Export it again as CSV.") from None
    if not parsed or not any(cell.strip() for cell in parsed[0]):
        raise CsvError("The first row must contain column names.")
    headers = [clean_text(cell, 100) or f"Column {i + 1}" for i, cell in enumerate(parsed[0])]
    rows = [
        (number, row)
        for number, row in enumerate(parsed[1:], start=2)
        if any(cell.strip() for cell in row)
    ]
    if not rows:
        raise CsvError("This file has column names but no rows.")
    if len(rows) > MAX_ROWS:
        raise CsvError(f"This file has {len(rows):,} rows. Import up to {MAX_ROWS:,} at a time.")
    return Table(headers, rows)


def suggest_mapping(headers: list[str]) -> dict[str, int]:
    names = [re.sub(r"[\s_-]+", " ", header).strip().casefold() for header in headers]
    mapping: dict[str, int] = {}
    for field, spellings in FIELDS.items():
        for spelling in spellings:
            if spelling in names and names.index(spelling) not in mapping.values():
                mapping[field] = names.index(spelling)
                break
    return mapping


def read_row(
    cells: list[str], mapping: dict[str, int], default_country: str | None, source: tuple[str, int]
) -> tuple[Candidate | None, list[str]]:
    """Turn one row into a candidate, with anything the user should know about it."""
    filename, number = source
    raw = {
        field: cells[column].strip()
        for field, column in mapping.items()
        if column < len(cells) and cells[column].strip()
    }
    values: dict[str, Any] = {
        field: clean_text(raw.get(field), limit) for field, limit in _LIMITS.items()
    }
    if not values["name"]:
        return None, ["No business name, so this row was skipped."]
    problems = []
    website = domain = None
    if "website_url" in raw:
        try:
            website, domain = normalize_website(raw["website_url"])
        except ValueError:
            problems.append("The website address is not valid, so it was left empty.")
    country = default_country
    if "country_code" in raw:
        value = raw["country_code"]
        if re.fullmatch(r"[A-Za-z]{2}", value) and value.casefold() != "uk":
            country = value.upper()
        elif value.casefold() in _COUNTRY_NAMES:
            country = _COUNTRY_NAMES[value.casefold()]
        else:
            country = None
            problems.append("The country was not recognised, so it was left empty.")
    record = {field: clean_text(value, 500) for field, value in raw.items()}
    return (
        Candidate(
            **values,
            website_url=website,
            domain=domain,
            country_code=country,
            source=Source(
                provider=PROVIDER, reference=f"{filename[:200]}, row {number}", record=record
            ),
        ),
        problems,
    )


def import_step(db: Session, job: AutomationJob) -> bool:
    payload = job.payload
    if not payload:
        raise JobError("The uploaded file is no longer available. Import it again.")
    rows = parse(payload["content"]).rows[job.done : job.done + STEP_ROWS]
    result = dict(job.result) or {
        "created": 0, "duplicate": 0, "removed_before": 0, "skipped": 0, "problem_count": 0,
        "problems": [],
    }  # fmt: skip
    candidates, found = [], []
    for number, cells in rows:
        candidate, problems = read_row(
            cells, payload["mapping"], payload["default_country"], (payload["filename"], number)
        )
        if candidate is None:
            result["skipped"] += 1
        else:
            candidates.append(candidate)
        found += [{"row": number, "message": message} for message in problems]
    result["problem_count"] += len(found)
    result["problems"] = (result["problems"] + found)[:MAX_REPORTED_PROBLEMS]
    for outcome, _ in add_leads(db, job.organization_id, candidates, respect_deleted=True):
        result[outcome.value] += 1
    job.done += len(rows)
    job.result = result
    return job.done >= job.total
