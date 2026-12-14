"""Member use cases."""

import csv
import io
from dataclasses import dataclass
from datetime import date
from uuid import UUID, uuid4

from app.application.ports import ExpectedMemberRepository, IdentityProvider, MemberRepository
from app.domain.errors import BadRequestError, ConflictError, NotFoundError, RuleViolationError
from app.domain.models import ExpectedMember, Member, MemberStatus, is_expected, utcnow

CLAN_ROLE = "clan"


@dataclass
class ProfileInput:
    first_name: str | None = None
    last_name: str | None = None
    email: str | None = None
    phone: str | None = None
    birth_date: date | None = None


class MemberService:
    def __init__(
        self,
        members: MemberRepository,
        expected: ExpectedMemberRepository,
        identity: IdentityProvider,
    ) -> None:
        self._members = members
        self._expected = expected
        self._identity = identity

    # --- own profile -------------------------------------------------------------------

    async def create_profile(
        self,
        *,
        sub: str,
        token_first_name: str | None,
        token_last_name: str | None,
        token_email: str | None,
        data: ProfileInput,
    ) -> Member:
        if await self._members.get_by_sub(sub):
            raise ConflictError("Profil za tega uporabnika že obstaja.", "profile_exists")
        first_name = (data.first_name or token_first_name or "").strip()
        last_name = (data.last_name or token_last_name or "").strip()
        email = (token_email or data.email or "").strip()
        if not first_name or not last_name or not email:
            raise RuleViolationError("Ime, priimek in e-pošta so obvezni.", "missing_profile_data")
        expected, _ = await self._expected.list(limit=None, offset=0)
        now = utcnow()
        member = Member(
            id=uuid4(),
            keycloak_sub=sub,
            first_name=first_name,
            last_name=last_name,
            email=email,
            phone=data.phone,
            birth_date=data.birth_date,
            status=MemberStatus.PENDING,
            needs_review=not is_expected(first_name, last_name, expected),
            review_note=None,
            registered_at=now,
            updated_at=now,
        )
        await self._members.add(member)
        await self._members.commit()
        return member

    async def get_by_sub(self, sub: str) -> Member:
        member = await self._members.get_by_sub(sub)
        if not member:
            raise NotFoundError("Profil še ne obstaja.", "profile_not_found")
        return member

    async def update_profile(self, sub: str, changes: dict[str, object]) -> Member:
        member = await self.get_by_sub(sub)
        for field in ("first_name", "last_name", "phone", "birth_date"):
            if field in changes:
                value = changes[field]
                if field in ("first_name", "last_name") and not (isinstance(value, str) and value.strip()):
                    raise RuleViolationError("Ime in priimek ne smeta biti prazna.", "missing_profile_data")
                setattr(member, field, value.strip() if isinstance(value, str) else value)
        member.updated_at = utcnow()
        await self._members.save(member)
        await self._members.commit()
        return member

    # --- administration ----------------------------------------------------------------

    async def list_members(
        self,
        *,
        status: MemberStatus | None,
        needs_review: bool | None,
        q: str | None,
        limit: int,
        offset: int,
    ) -> tuple[list[Member], int]:
        return await self._members.list(
            status=status, needs_review=needs_review, q=q, limit=limit, offset=offset
        )

    async def _get(self, member_id: UUID) -> Member:
        member = await self._members.get(member_id)
        if not member:
            raise NotFoundError("Član ne obstaja.", "member_not_found")
        return member

    async def approve(self, member_id: UUID) -> Member:
        member = await self._get(member_id)
        member.approve()
        # Role first: if Keycloak is unavailable the member stays PENDING and the admin can retry.
        await self._identity.assign_realm_role(member.keycloak_sub, CLAN_ROLE)
        await self._members.save(member)
        await self._members.commit()
        return member

    async def reject(self, member_id: UUID) -> Member:
        member = await self._get(member_id)
        member.reject()
        await self._members.save(member)
        await self._members.commit()
        return member

    async def review(self, member_id: UUID, changes: dict[str, object]) -> Member:
        member = await self._get(member_id)
        if "needs_review" in changes and changes["needs_review"] is not None:
            member.needs_review = bool(changes["needs_review"])
        if "review_note" in changes:
            note = changes["review_note"]
            member.review_note = str(note) if note else None
        member.updated_at = utcnow()
        await self._members.save(member)
        await self._members.commit()
        return member

    async def export_csv(self) -> str:
        members, _ = await self._members.list(status=None, needs_review=None, q=None, limit=None, offset=0)
        out = io.StringIO()
        writer = csv.writer(out, delimiter=";")
        writer.writerow(["ime", "priimek", "e-posta", "telefon", "datum_rojstva", "status",
                         "potreben_pregled", "opomba", "registriran"])
        for m in members:
            writer.writerow([
                m.first_name, m.last_name, m.email, m.phone or "",
                m.birth_date.isoformat() if m.birth_date else "", m.status.value,
                "da" if m.needs_review else "ne", m.review_note or "", m.registered_at.isoformat(),
            ])
        return out.getvalue()

    # --- expected members --------------------------------------------------------------

    async def list_expected(self, *, limit: int, offset: int) -> tuple[list[ExpectedMember], int]:
        return await self._expected.list(limit=limit, offset=offset)

    async def add_expected(self, first_name: str, last_name: str, note: str | None) -> ExpectedMember:
        expected = ExpectedMember(
            id=uuid4(), first_name=first_name.strip(), last_name=last_name.strip(),
            note=note or None, created_at=utcnow(),
        )
        await self._expected.add(expected)
        await self._expected.commit()
        return expected

    async def delete_expected(self, expected_id: UUID) -> None:
        if not await self._expected.delete(expected_id):
            raise NotFoundError("Pričakovani član ne obstaja.", "expected_member_not_found")
        await self._expected.commit()

    async def import_expected(self, content: str) -> tuple[int, int]:
        """Imports CSV (`,` or `;`) with columns first_name/ime, last_name/priimek, note/opomba.

        Returns (imported, skipped); rows already on the list are skipped.
        """
        text = content.lstrip("﻿")
        first_line = text.splitlines()[0] if text.strip() else ""
        delimiter = ";" if first_line.count(";") > first_line.count(",") else ","
        reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
        aliases = {"ime": "first_name", "priimek": "last_name", "opomba": "note"}
        fields = [aliases.get((f or "").strip().lower(), (f or "").strip().lower())
                  for f in (reader.fieldnames or [])]
        if "first_name" not in fields or "last_name" not in fields:
            raise BadRequestError(
                "CSV mora imeti stolpca first_name in last_name (ali ime in priimek).", "invalid_csv"
            )
        reader.fieldnames = fields
        existing, _ = await self._expected.list(limit=None, offset=0)
        imported = skipped = 0
        for row in reader:
            first = (row.get("first_name") or "").strip()
            last = (row.get("last_name") or "").strip()
            if not first or not last or is_expected(first, last, existing):
                skipped += 1
                continue
            item = ExpectedMember(id=uuid4(), first_name=first, last_name=last,
                                  note=(row.get("note") or "").strip() or None, created_at=utcnow())
            await self._expected.add(item)
            existing.append(item)
            imported += 1
        await self._expected.commit()
        return imported, skipped
