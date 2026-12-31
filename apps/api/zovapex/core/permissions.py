"""The only place that says what each role may do."""

from enum import StrEnum


class Role(StrEnum):
    OWNER = "owner"
    ADMIN = "admin"
    MANAGER = "manager"
    MEMBER = "member"
    VIEWER = "viewer"


class Permission(StrEnum):
    ORGANIZATION_READ = "organization:read"
    ORGANIZATION_UPDATE = "organization:update"
    MEMBERS_READ = "members:read"
    MEMBERS_MANAGE = "members:manage"
    AUDIT_READ = "audit:read"
    SERVICES_READ = "services:read"
    SERVICES_MANAGE = "services:manage"
    LEADS_READ = "leads:read"
    LEADS_WRITE = "leads:write"


_READ = frozenset(
    {
        Permission.ORGANIZATION_READ,
        Permission.MEMBERS_READ,
        Permission.SERVICES_READ,
        Permission.LEADS_READ,
    }
)
_ALL = frozenset(Permission)

ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    Role.OWNER: _ALL,
    Role.ADMIN: _ALL,
    Role.MANAGER: _READ | {Permission.LEADS_WRITE, Permission.SERVICES_MANAGE},
    Role.MEMBER: _READ | {Permission.LEADS_WRITE},
    Role.VIEWER: _READ,
}

_RANK = {Role.VIEWER: 1, Role.MEMBER: 2, Role.MANAGER: 3, Role.ADMIN: 4, Role.OWNER: 5}


def outranks_or_equals(actor: Role, other: Role) -> bool:
    """Nobody may grant, change or remove a role above their own."""
    return _RANK[actor] >= _RANK[other]
