import re
import secrets
from uuid import uuid4

from sqlalchemy.orm import Session

from zovapex.core import audit
from zovapex.core.db import set_context
from zovapex.core.permissions import Role
from zovapex.models import Membership, Organization, User


def create_organization(db: Session, *, name: str, owner: User, ip: str) -> Organization:
    """Create a workspace owned by ``owner`` and move the session's context into it."""
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:60] or "workspace"
    organization = Organization(id=uuid4(), name=name, slug=f"{base}-{secrets.token_hex(4)}")
    set_context(db, user_id=owner.id, organization_id=organization.id)
    db.add(organization)
    db.flush()
    db.add(Membership(organization_id=organization.id, user_id=owner.id, role=Role.OWNER))
    audit.record(
        db,
        organization_id=organization.id,
        actor=owner,
        action="organization.created",
        ip=ip,
        target_type="organization",
        target_id=organization.id,
        details={"name": name},
    )
    db.flush()
    return organization
