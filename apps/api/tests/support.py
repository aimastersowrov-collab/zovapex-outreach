"""Creates disposable databases. ``python -m tests.support NAME`` prepares one for e2e runs."""

import os
import sys
import tempfile
from datetime import date
from pathlib import Path

import psycopg
import pyarrow as pa
import pyarrow.parquet as pq
from alembic import command
from alembic.config import Config

from zovapex.modules.discovery import directory

ADMIN_URL = os.environ.get(
    "TEST_ADMIN_DATABASE_URL", "postgresql://postgres@localhost:5432/postgres"
)
SERVER = ADMIN_URL.rsplit("@", 1)[1].split("/")[0]
# Test processes that run at the same time each need their own: TEST_SHARD=2 pytest tests/test_x.py
DISPOSABLE = {"zovapex_test", "zovapex_test2", "zovapex_test3", "zovapex_e2e"}


def recreate_database(name: str) -> None:
    if name not in DISPOSABLE:
        raise SystemExit(f"Refusing to drop {name!r}: only {sorted(DISPOSABLE)} are disposable.")
    with psycopg.connect(ADMIN_URL, autocommit=True) as admin:
        for role in ("zovapex_owner", "zovapex_app"):
            exists = admin.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,)).fetchone()
            if not exists:
                admin.execute(f"CREATE ROLE {role} LOGIN PASSWORD '{role}'")
        admin.execute(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")
        admin.execute(f"CREATE DATABASE {name} OWNER zovapex_owner")
    command.upgrade(Config("alembic.ini"), "head")


# Invented businesses in the documented format of Foursquare Open Source Places.
def place(identifier: str, name: str, **values: object) -> dict[str, object]:
    return {
        "fsq_place_id": identifier,
        "name": name,
        "address": "1 Main St",
        "locality": "Sydney",
        "region": "NSW",
        "postcode": "2000",
        "country": "AU",
        "date_refreshed": date.today().isoformat(),
        "date_closed": None,
        "tel": "(02) 5550 0100",
        "website": f"http://www.{identifier}.example",
        "email": "owner@private.example",
        "fsq_category_labels": ["Health and Medicine > Dentist"],
        "unresolved_flags": None,
    } | values


PLACES = [
    place("p1", "Bright Dental"),
    place("p2", "Old Dental", date_refreshed="2019-01-01"),
    place("p3", "Social Dental", website="https://facebook.com/social"),
    place("p4", "Closed Dental", date_closed="2024-01-01"),
    place("p5", "Disputed Dental", unresolved_flags=["doesnt_exist"]),
    place("p6", "Melbourne Dental", locality="Melbourne", region="VIC"),
    place("p7", "Corner Cafe", fsq_category_labels=["Dining and Drinking > Cafe"]),
    place("p8", "London Dental", country="GB"),
    place("p9", "Third Dental", website=None),
]


def load_places(places: list[dict[str, object]], path: Path) -> Path:
    pq.write_table(pa.Table.from_pylist(places), path)
    directory.main(["--country", "au", "--release", "2026-12-01", str(path)])
    return path


if __name__ == "__main__":
    database = sys.argv[1]
    os.environ["ZOVAPEX_MIGRATION_DATABASE_URL"] = (
        f"postgresql+psycopg://zovapex_owner:zovapex_owner@{SERVER}/{database}"
    )
    recreate_database(database)
    if database == "zovapex_e2e":
        with tempfile.TemporaryDirectory() as folder:
            load_places(PLACES, Path(folder) / "places.parquet")
