"""SQLAlchemy implementations of the repository ports."""

from dataclasses import asdict
from uuid import UUID

from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import ExpectedMember, Member, MemberStatus
from app.infrastructure.orm import ExpectedMemberRow, MemberRow


def _member(row: MemberRow) -> Member:
    return Member(
        id=row.id, keycloak_sub=row.keycloak_sub, first_name=row.first_name, last_name=row.last_name,
        email=row.email, phone=row.phone, birth_date=row.birth_date, status=MemberStatus(row.status),
        needs_review=row.needs_review, review_note=row.review_note,
        registered_at=row.registered_at, updated_at=row.updated_at,
    )


def _member_values(member: Member) -> dict[str, object]:
    values = asdict(member)
    values["status"] = member.status.value
    return values


class SqlMemberRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, member: Member) -> None:
        self._session.add(MemberRow(**_member_values(member)))

    async def save(self, member: Member) -> None:
        await self._session.merge(MemberRow(**_member_values(member)))

    async def get(self, member_id: UUID) -> Member | None:
        row = await self._session.get(MemberRow, member_id)
        return _member(row) if row else None

    async def get_by_sub(self, sub: str) -> Member | None:
        row = await self._session.scalar(select(MemberRow).where(MemberRow.keycloak_sub == sub))
        return _member(row) if row else None

    async def list(
        self,
        *,
        status: MemberStatus | None,
        needs_review: bool | None,
        q: str | None,
        limit: int | None,
        offset: int,
    ) -> tuple[list[Member], int]:
        conditions = []
        if status is not None:
            conditions.append(MemberRow.status == status.value)
        if needs_review is not None:
            conditions.append(MemberRow.needs_review == needs_review)
        if q:
            like = f"%{q.strip()}%"
            conditions.append(
                or_(MemberRow.first_name.ilike(like), MemberRow.last_name.ilike(like),
                    MemberRow.email.ilike(like))
            )
        total = await self._session.scalar(select(func.count()).select_from(MemberRow).where(*conditions))
        stmt = (
            select(MemberRow).where(*conditions)
            .order_by(MemberRow.registered_at.desc(), MemberRow.id).offset(offset)
        )
        if limit is not None:
            stmt = stmt.limit(limit)
        rows = (await self._session.scalars(stmt)).all()
        return [_member(r) for r in rows], int(total or 0)

    async def commit(self) -> None:
        await self._session.commit()


class SqlExpectedMemberRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, expected: ExpectedMember) -> None:
        self._session.add(ExpectedMemberRow(**asdict(expected)))

    async def delete(self, expected_id: UUID) -> bool:
        result = await self._session.execute(
            delete(ExpectedMemberRow).where(ExpectedMemberRow.id == expected_id)
        )
        return bool(result.rowcount)

    async def list(self, *, limit: int | None, offset: int) -> tuple[list[ExpectedMember], int]:
        total = await self._session.scalar(select(func.count()).select_from(ExpectedMemberRow))
        stmt = (
            select(ExpectedMemberRow)
            .order_by(ExpectedMemberRow.last_name, ExpectedMemberRow.first_name, ExpectedMemberRow.id)
            .offset(offset)
        )
        if limit is not None:
            stmt = stmt.limit(limit)
        rows = (await self._session.scalars(stmt)).all()
        items = [
            ExpectedMember(id=r.id, first_name=r.first_name, last_name=r.last_name, note=r.note,
                           created_at=r.created_at)
            for r in rows
        ]
        return items, int(total or 0)

    async def commit(self) -> None:
        await self._session.commit()
