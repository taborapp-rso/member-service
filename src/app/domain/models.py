"""Member domain entities and business rules."""

import unicodedata
from dataclasses import dataclass
from datetime import UTC, date, datetime
from enum import StrEnum
from uuid import UUID

from app.domain.errors import ConflictError


class MemberStatus(StrEnum):
    PENDING = "PENDING"
    ACTIVE = "ACTIVE"
    REJECTED = "REJECTED"
    SUSPENDED = "SUSPENDED"


def utcnow() -> datetime:
    return datetime.now(UTC)


def normalize_name(value: str) -> str:
    """Case- and diacritics-insensitive key: 'Žiga  ČUŠ' -> 'ziga cus'."""
    decomposed = unicodedata.normalize("NFKD", value.replace("đ", "d").replace("Đ", "D"))
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return " ".join(stripped.casefold().split())


@dataclass
class ExpectedMember:
    id: UUID
    first_name: str
    last_name: str
    note: str | None
    created_at: datetime

    def matches(self, first_name: str, last_name: str) -> bool:
        return normalize_name(self.first_name) == normalize_name(first_name) and normalize_name(
            self.last_name
        ) == normalize_name(last_name)


@dataclass
class Member:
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

    def approve(self) -> None:
        if self.status == MemberStatus.ACTIVE:
            raise ConflictError("Član je že potrjen.", "already_active")
        self.status = MemberStatus.ACTIVE
        self.updated_at = utcnow()

    def reject(self) -> None:
        if self.status == MemberStatus.REJECTED:
            raise ConflictError("Registracija je že zavrnjena.", "already_rejected")
        if self.status == MemberStatus.ACTIVE:
            raise ConflictError("Potrjenega člana ni mogoče zavrniti.", "already_active")
        self.status = MemberStatus.REJECTED
        self.updated_at = utcnow()


def is_expected(first_name: str, last_name: str, expected: list[ExpectedMember]) -> bool:
    return any(e.matches(first_name, last_name) for e in expected)
