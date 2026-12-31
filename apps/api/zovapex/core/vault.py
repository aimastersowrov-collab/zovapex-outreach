"""Encryption of customers' provider credentials (AES-256-GCM).

The organization and provider are authenticated with the ciphertext, so a row copied to another
organization does not decrypt.
"""

import base64
import binascii
import secrets
from uuid import UUID

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import select
from sqlalchemy.orm import Session

from zovapex.core.config import get_settings
from zovapex.models import IntegrationCredential, User


class VaultError(RuntimeError):
    pass


def _keys() -> dict[str, AESGCM]:
    keys = {}
    for entry in filter(None, (e.strip() for e in get_settings().credential_keys.split(","))):
        name, _, encoded = entry.partition(":")
        try:
            raw = base64.b64decode(encoded, validate=True)
        except binascii.Error:
            raw = b""
        # Never include the value: it is the key.
        if not name or len(raw) != 32:
            raise VaultError("ZOVAPEX_CREDENTIAL_KEYS entries must be name:base64 of 32 bytes.")
        keys[name] = AESGCM(raw)
    if not keys:
        raise VaultError("ZOVAPEX_CREDENTIAL_KEYS is not set, so credentials cannot be stored.")
    return keys


def _bound_to(organization_id: UUID, provider: str) -> bytes:
    return f"{organization_id}:{provider}".encode()


def _find(db: Session, organization_id: UUID, provider: str) -> IntegrationCredential | None:
    return db.scalar(
        select(IntegrationCredential).where(
            IntegrationCredential.organization_id == organization_id,
            IntegrationCredential.provider == provider,
        )
    )


def store(
    db: Session, *, organization_id: UUID, provider: str, secret: str, actor: User
) -> IntegrationCredential:
    """Save or replace a credential. The caller records the audit entry and commits."""
    key_id, key = next(iter(_keys().items()))
    nonce = secrets.token_bytes(12)
    credential = _find(db, organization_id, provider) or IntegrationCredential(
        organization_id=organization_id, provider=provider
    )
    credential.key_id = key_id
    credential.nonce = nonce
    credential.ciphertext = key.encrypt(
        nonce, secret.encode(), _bound_to(organization_id, provider)
    )
    # Too short to hint at safely.
    credential.hint = f"…{secret[-4:]}" if len(secret) >= 16 else "…"
    credential.created_by_user_id = actor.id
    db.add(credential)
    db.flush()
    return credential


def reveal(db: Session, *, organization_id: UUID, provider: str) -> str | None:
    """The secret, for calling the provider. Must never be returned by the API or logged."""
    credential = _find(db, organization_id, provider)
    if credential is None:
        return None
    key = _keys().get(credential.key_id)
    if key is None:
        raise VaultError(f"Encryption key {credential.key_id!r} is no longer configured.")
    try:
        plain = key.decrypt(
            credential.nonce, credential.ciphertext, _bound_to(organization_id, provider)
        )
    except InvalidTag:
        raise VaultError("A stored credential failed its integrity check.") from None
    return plain.decode()
