"""Request and response schemas of the Member Service API."""

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.domain.models import MemberStatus

_MEMBER_EXAMPLE = {
    "id": "6f1c1a52-5a53-4b0e-9a67-0c7f6c1d2b11",
    "keycloak_sub": "0b8f3c2e-9d1a-4c55-8a51-2f0c8f0f7a10",
    "first_name": "Žiga",
    "last_name": "Čuš",
    "email": "ziga.cus@example.com",
    "phone": "+386 40 123 456",
    "birth_date": "2008-05-17",
    "status": "PENDING",
    "needs_review": False,
    "review_note": None,
    "registered_at": "2026-11-14T18:30:00Z",
    "updated_at": "2026-11-14T18:30:00Z",
}


class MemberCreate(BaseModel):
    """Missing name and e-mail are taken from the access token."""

    model_config = ConfigDict(json_schema_extra={"examples": [{
        "first_name": "Žiga", "last_name": "Čuš", "phone": "+386 40 123 456", "birth_date": "2008-05-17"}]})

    first_name: str | None = Field(default=None, max_length=100)
    last_name: str | None = Field(default=None, max_length=100)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=40)
    birth_date: date | None = None


class MemberUpdate(BaseModel):
    model_config = ConfigDict(json_schema_extra={"examples": [{"phone": "+386 41 987 654"}]})

    first_name: str | None = Field(default=None, max_length=100)
    last_name: str | None = Field(default=None, max_length=100)
    phone: str | None = Field(default=None, max_length=40)
    birth_date: date | None = None


class MemberReview(BaseModel):
    model_config = ConfigDict(json_schema_extra={"examples": [{
        "needs_review": False, "review_note": "Preverjeno z vodnikom voda."}]})

    needs_review: bool | None = None
    review_note: str | None = Field(default=None, max_length=2000)


class MemberOut(BaseModel):
    model_config = ConfigDict(from_attributes=True, json_schema_extra={"examples": [_MEMBER_EXAMPLE]})

    id: UUID
    keycloak_sub: str
    first_name: str
    last_name: str
    email: str
    phone: str | None
    birth_date: date | None
    status: MemberStatus
    needs_review: bool
    review_note: str | None
    registered_at: datetime
    updated_at: datetime


class MemberPage(BaseModel):
    items: list[MemberOut]
    total: int = Field(examples=[1])
    limit: int = Field(examples=[50])
    offset: int = Field(examples=[0])


class MemberStatusOut(BaseModel):
    model_config = ConfigDict(json_schema_extra={"examples": [{
        "sub": "0b8f3c2e-9d1a-4c55-8a51-2f0c8f0f7a10", "status": "ACTIVE",
        "first_name": "Žiga", "last_name": "Čuš"}]})

    sub: str
    status: MemberStatus
    first_name: str
    last_name: str


class ExpectedMemberCreate(BaseModel):
    model_config = ConfigDict(json_schema_extra={"examples": [{
        "first_name": "Maja", "last_name": "Žagar", "note": "vod Volkovi"}]})

    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    note: str | None = Field(default=None, max_length=2000)


class ExpectedMemberOut(BaseModel):
    model_config = ConfigDict(from_attributes=True, json_schema_extra={"examples": [{
        "id": "c2a1f0de-0d0b-4a55-9f1c-6f7d7f0b1e22", "first_name": "Maja", "last_name": "Žagar",
        "note": "vod Volkovi", "created_at": "2026-11-01T09:00:00Z"}]})

    id: UUID
    first_name: str
    last_name: str
    note: str | None
    created_at: datetime


class ExpectedMemberPage(BaseModel):
    items: list[ExpectedMemberOut]
    total: int = Field(examples=[1])
    limit: int = Field(examples=[50])
    offset: int = Field(examples=[0])


class ImportResult(BaseModel):
    model_config = ConfigDict(json_schema_extra={"examples": [{"imported": 12, "skipped": 1}]})

    imported: int
    skipped: int
