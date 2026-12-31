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


_READ = frozenset({Permission.ORGANIZATION_READ, Permission.MEMBERS_READ})
_ALL = frozenset(Permission)

ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    Role.OWNER: _ALL,
    Role.ADMIN: _ALL,
    Role.MANAGER: _READ,
    Role.MEMBER: _READ,
    Role.VIEWER: _READ,
}

_RANK = {Role.VIEWER: 1, Role.MEMBER: 2, Role.MANAGER: 3, Role.ADMIN: 4, Role.OWNER: 5}


def outranks_or_equals(actor: Role, other: Role) -> bool:
    """Nobody may grant, change or remove a role above their own."""
    return _RANK[actor] >= _RANK[other]
