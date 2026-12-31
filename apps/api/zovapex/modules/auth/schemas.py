from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, BaseModel, EmailStr, Field, StringConstraints

from zovapex.core.permissions import Permission, Role

Email = Annotated[EmailStr, AfterValidator(lambda value: value.strip().lower())]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Password = Annotated[str, Field(min_length=12, max_length=128)]
Token = Annotated[str, Field(min_length=20, max_length=200)]


class RegisterIn(BaseModel):
    email: Email
    full_name: Name
    password: Password
    organization_name: Name | None = None
    invitation_token: Token | None = None


class LoginIn(BaseModel):
    email: Email
    password: str = Field(max_length=128)


class TokenIn(BaseModel):
    token: Token


class ForgotPasswordIn(BaseModel):
    email: Email


class ResetPasswordIn(BaseModel):
    token: Token
    password: Password


class ChangePasswordIn(BaseModel):
    current_password: str = Field(max_length=128)
    new_password: Password


class UpdateProfileIn(BaseModel):
    full_name: Name


class UserOut(BaseModel):
    id: UUID
    email: str
    full_name: str
    email_verified: bool


class MembershipOut(BaseModel):
    organization_id: UUID
    name: str
    role: Role


class MeOut(BaseModel):
    user: UserOut
    organizations: list[MembershipOut]
    active_organization_id: UUID | None
    role: Role | None
    permissions: list[Permission]


class SessionOut(BaseModel):
    id: UUID
    current: bool
    ip_address: str | None
    user_agent: str | None
    created_at: datetime
    last_seen_at: datetime
