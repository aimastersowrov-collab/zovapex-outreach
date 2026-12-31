"""Database access and tenant context.

Row level security policies read three transaction-local settings. They are held in
``Session.info`` and re-applied at the start of every transaction, so a commit in the middle
of a request cannot silently drop the tenant context, and pooled connections never carry one
tenant's context into another request.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, Engine, create_engine, event, text
from sqlalchemy.orm import Session, SessionTransaction, sessionmaker

from zovapex.core.config import get_settings

_CONTEXT_KEY = "tenant_context"
_SETTINGS = ("app.user_id", "app.organization_id", "app.invitation_token_hash")


@lru_cache
def get_engine() -> Engine:
    settings = get_settings()
    return create_engine(
        settings.database_url,
        pool_size=settings.database_pool_size,
        max_overflow=settings.database_pool_size,
        pool_pre_ping=True,
        connect_args={"options": "-c statement_timeout=15000 -c lock_timeout=5000"},
    )


@lru_cache
def get_sessionmaker() -> sessionmaker[Session]:
    return sessionmaker(get_engine(), expire_on_commit=False)


def _apply(connection: Connection, context: dict[str, str]) -> None:
    for name, value in context.items():
        connection.execute(
            text("SELECT set_config(:name, :value, true)"), {"name": name, "value": value}
        )


@event.listens_for(Session, "after_begin")
def _restore_context(
    session: Session, _transaction: SessionTransaction, connection: Connection
) -> None:
    _apply(connection, session.info.get(_CONTEXT_KEY, {}))


def set_context(
    db: Session,
    *,
    user_id: UUID | None = None,
    organization_id: UUID | None = None,
    invitation_token_hash: str | None = None,
) -> None:
    """Add to the row level security context of this session.

    Callers must have established that the user may act in ``organization_id``.
    """
    context: dict[str, str] = db.info.setdefault(_CONTEXT_KEY, {})
    values: dict[str, Any] = dict(
        zip(_SETTINGS, (user_id, organization_id, invitation_token_hash), strict=True)
    )
    changed = {name: str(value) for name, value in values.items() if value is not None}
    context.update(changed)
    if db.in_transaction():
        _apply(db.connection(), changed)


@contextmanager
def session_scope() -> Iterator[Session]:
    with get_sessionmaker()() as db:
        yield db


def get_db() -> Iterator[Session]:
    """Request-scoped session. Routes commit explicitly; anything uncommitted rolls back."""
    with session_scope() as db:
        yield db


def assert_runtime_role_is_restricted(connection: Connection) -> None:
    """Refuse to run as a role for which row level security would not be enforced."""
    row = connection.execute(
        text(
            """
            SELECT r.rolsuper, r.rolbypassrls,
                   EXISTS (SELECT 1 FROM pg_tables t
                           WHERE t.schemaname = 'public'
                             AND pg_has_role(current_user, t.tableowner, 'MEMBER')) AS owns_tables
            FROM pg_roles r WHERE r.rolname = current_user
            """
        )
    ).one()
    if row.rolsuper or row.rolbypassrls or row.owns_tables:
        raise RuntimeError(
            "The runtime database role must not be a superuser, have BYPASSRLS, or own tables: "
            "tenant isolation would not be enforced."
        )
