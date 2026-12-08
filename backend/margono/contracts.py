"""Public API request and response models."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, StrictBool, StringConstraints, field_validator, model_validator


GRAVATAR_NOTICE_VERSION = "public-research-v2"
NOTICE_VERSION = GRAVATAR_NOTICE_VERSION
PREVIOUS_NOTICE_VERSION = "public-research-v1"
SCOPE = "public_profiles_and_posts"
Purpose = Literal["login", "grant", "withdraw"]
Role = Literal["ADMIN", "USER"]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


def normalize_email(value: str) -> str:
    return value.strip().lower()


class LoginInput(Input):
    email: EmailStr

    @field_validator("email")
    @classmethod
    def cap_email(cls, value: str) -> str:
        if len(value) > 320:
            raise ValueError("Email maksimal 320 karakter.")
        return normalize_email(value)


class SubjectInput(Input):
    full_name: Annotated[str, StringConstraints(min_length=2, max_length=120)]
    email: Annotated[str, StringConstraints(min_length=3, max_length=320)]
    handle: Annotated[str, StringConstraints(max_length=255, pattern=r"^@?[a-zA-Z0-9_.-]+$")] | None = None

    @field_validator("email")
    @classmethod
    def trim_email(cls, value: str) -> str:
        return normalize_email(value)


class ProofInput(Input):
    token: Annotated[str, StringConstraints(min_length=43, max_length=43, pattern=r"^[a-zA-Z0-9_-]+$")]
    purpose: Purpose


class ConfirmInput(ProofInput):
    accepted: StrictBool = False
    gravatar_opt_in: StrictBool = False
    notice_version: str | None = None

    @model_validator(mode="after")
    def require_explicit_consent(self):
        if self.purpose == "grant" and (not self.accepted or not self.notice_version):
            raise ValueError("Persetujuan eksplisit dan versi pemberitahuan wajib untuk konfirmasi.")
        if self.gravatar_opt_in and (self.purpose != "grant" or self.notice_version != GRAVATAR_NOTICE_VERSION):
            raise ValueError("Pilihan Gravatar memerlukan pemberitahuan consent yang mendukungnya.")
        return self


class Operator(BaseModel):
    id: UUID
    email: str
    role: Role


class SessionState(BaseModel):
    is_demo: bool
    user: Operator | None


class ConsentStatus(BaseModel):
    status: Literal["PENDING", "GRANTED", "REVOKED"]
    notice_version: str | None = None
    scope: str | None = None
    granted_at: datetime | None = None
    revoked_at: datetime | None = None


class SubjectView(BaseModel):
    id: UUID
    full_name: str
    email: str
    handle: str | None
    is_demo: bool
    consent: ConsentStatus


class Delivery(BaseModel):
    demo_link: str | None = None


class ProofView(BaseModel):
    purpose: Purpose
    subject_name: str | None = None
    subject_handle: str | None = None
    operator_email: str | None = None
    notice_version: str | None = None
    scope: str | None = None
    gravatar_available: bool = False


class Confirmation(BaseModel):
    purpose: Purpose
    status: Literal["SIGNED_IN", "GRANTED", "REVOKED"]
    withdrawal_link: str | None = None
