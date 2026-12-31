"""Loads Foursquare Open Source Places into the shared directory.

    uv run --extra directory python -m zovapex.modules.discovery.directory \\
        --country US --release 2026-12-09 places/*.parquet

The operator downloads the Parquet files from the Foursquare Places Portal with their own
account. This runs as the table owner (ZOVAPEX_MIGRATION_DATABASE_URL): the application itself can
only read the directory.

Email addresses and social profiles in the dataset are deliberately never read. Whether an address
may be contacted depends on the country and on how it was obtained, which is not decided here.
"""

import argparse
import contextlib
import glob
import sys
from collections.abc import Iterable, Iterator
from datetime import date, datetime
from typing import Any

import psycopg

from zovapex.core.config import get_settings
from zovapex.modules.leads.normalize import clean_text, normalize_website

# Names from https://docs.foursquare.com/data-products/docs/places-os-data-schema
SOURCE_COLUMNS = [
    "fsq_place_id", "name", "address", "locality", "region", "postcode", "country",
    "date_refreshed", "date_closed", "tel", "website", "fsq_category_labels", "unresolved_flags",
]  # fmt: skip
TARGET_COLUMNS = (
    "id, name, address, locality, region, postcode, country_code, phone, website, domain, "
    "categories, refreshed_on"
)
Row = tuple[Any, ...]


class LoadError(Exception):
    pass


def _as_date(value: object) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def to_row(place: dict[str, Any], country: str) -> Row | None:
    """One directory row, or None for a place that is closed, disputed or unusable."""
    if place["country"] != country or place["date_closed"] or place["unresolved_flags"]:
        return None
    identifier, name = clean_text(place["fsq_place_id"], 65), clean_text(place["name"], 200)
    if not identifier or len(identifier) > 64 or not name:
        return None
    website = domain = None
    if place["website"]:
        with contextlib.suppress(ValueError):
            website, domain = normalize_website(place["website"])
    return (
        identifier,
        name,
        clean_text(place["address"], 300),
        clean_text(place["locality"], 120),
        clean_text(place["region"], 120),
        clean_text(place["postcode"], 20),
        country,
        clean_text(place["tel"], 50),
        website,
        domain,
        clean_text("; ".join(place["fsq_category_labels"] or []), 1000) or "",
        _as_date(place["date_refreshed"]),
    )


def read_files(paths: Iterable[str], country: str) -> Iterator[Row]:
    import pyarrow.parquet as parquet

    for path in paths:
        file = parquet.ParquetFile(path)
        missing = set(SOURCE_COLUMNS) - set(file.schema_arrow.names)
        if missing:
            raise LoadError(f"{path} is missing the columns {', '.join(sorted(missing))}.")
        for batch in file.iter_batches(columns=SOURCE_COLUMNS):
            for place in batch.to_pylist():
                row = to_row(place, country)
                if row:
                    yield row


def load(
    connection: psycopg.Connection[Any], rows: Iterable[Row], country: str, release: date
) -> int:
    """Replace one country in a single transaction. Searches see the old data until it commits."""
    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute("CREATE TEMP TABLE incoming (LIKE places) ON COMMIT DROP")
        with cursor.copy(f"COPY incoming ({TARGET_COLUMNS}) FROM STDIN") as copy:
            for row in rows:
                copy.write_row(row)
        cursor.execute("DELETE FROM places WHERE country_code = %s", (country,))
        cursor.execute(
            f"INSERT INTO places ({TARGET_COLUMNS}) "  # noqa: S608
            f"SELECT DISTINCT ON (id) {TARGET_COLUMNS} FROM incoming ORDER BY id"
        )
        count = cursor.rowcount
        if count == 0:
            # Rolls back, so a wrong file or country cannot empty a working directory.
            raise LoadError(f"These files contain no open businesses for {country}.")
        cursor.execute(
            "INSERT INTO place_datasets (country_code, release, place_count, loaded_at) "
            "VALUES (%s, %s, %s, now()) ON CONFLICT (country_code) DO UPDATE SET "
            "release = excluded.release, place_count = excluded.place_count, loaded_at = now()",
            (country, release, count),
        )
    return count


def main(arguments: list[str]) -> None:
    parser = argparse.ArgumentParser(description="Load Foursquare Open Source Places.")
    parser.add_argument("--country", required=True, help="two-letter country code, e.g. US")
    parser.add_argument("--release", required=True, type=date.fromisoformat, help="YYYY-MM-DD")
    parser.add_argument("files", nargs="+", help="Parquet files of the places dataset")
    options = parser.parse_args(arguments)
    country = options.country.upper()
    paths = sorted(path for pattern in options.files for path in glob.glob(pattern))
    if not paths:
        raise SystemExit("No files match.")
    url = get_settings().migration_database_url.replace("postgresql+psycopg://", "postgresql://")
    if not url:
        raise SystemExit("Set ZOVAPEX_MIGRATION_DATABASE_URL to the table owner's connection.")
    try:
        with psycopg.connect(url) as connection:
            count = load(connection, read_files(paths, country), country, options.release)
    except LoadError as error:
        raise SystemExit(str(error)) from None
    print(f"Loaded {count:,} businesses for {country}.")


if __name__ == "__main__":
    main(sys.argv[1:])
