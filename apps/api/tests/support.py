"""Creates disposable databases. ``python -m tests.support NAME`` prepares one for e2e runs."""

import os
import sys

import psycopg
from alembic import command
from alembic.config import Config

ADMIN_URL = os.environ.get(
    "TEST_ADMIN_DATABASE_URL", "postgresql://postgres@localhost:5432/postgres"
)
SERVER = ADMIN_URL.rsplit("@", 1)[1].split("/")[0]
DISPOSABLE = {"zovapex_test", "zovapex_e2e"}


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


if __name__ == "__main__":
    database = sys.argv[1]
    os.environ["ZOVAPEX_MIGRATION_DATABASE_URL"] = (
        f"postgresql+psycopg://zovapex_owner:zovapex_owner@{SERVER}/{database}"
    )
    recreate_database(database)
