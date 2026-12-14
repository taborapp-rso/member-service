"""Idempotent seed data. Runs after migrations when SEED_DATA=true: `python -m app.seed`."""

import asyncio
from uuid import uuid4

from sqlalchemy import func, select

from app.core.config import get_settings
from app.domain.models import utcnow
from app.infrastructure.db import get_engine, get_sessionmaker
from app.infrastructure.orm import ExpectedMemberRow, MemberRow

EXPECTED = [
    ("Ana", "Novak", "vod Lisice"),
    ("Žiga", "Čuš", "vod Volkovi"),
    ("Maja", "Žagar", "vod Volkovi"),
    ("Luka", "Šket", "vod Sove"),
    ("Clan", "Testni", "testni uporabnik clan@taborapp.test"),
    ("Novi", "Testni", "testni uporabnik novi@taborapp.test"),
]

# Profile of the test user clan@taborapp.test (fixed id in taborapp-infra/keycloak/realm-taborapp.json).
TEST_MEMBER_SUB = "00000000-0000-4000-a000-000000000002"


async def seed() -> None:
    if not get_settings().seed_data:
        print("SEED_DATA is not enabled, skipping seed")
        return
    async with get_sessionmaker()() as session:
        if await session.scalar(select(func.count()).select_from(ExpectedMemberRow)):
            print("seed data already present")
        else:
            for first, last, note in EXPECTED:
                session.add(ExpectedMemberRow(id=uuid4(), first_name=first, last_name=last, note=note,
                                              created_at=utcnow()))
            now = utcnow()
            session.add(MemberRow(
                id=uuid4(), keycloak_sub=TEST_MEMBER_SUB, first_name="Clan", last_name="Testni",
                email="clan@taborapp.test", phone=None, birth_date=None, status="ACTIVE",
                needs_review=False, review_note="testni član (seed)", registered_at=now, updated_at=now,
            ))
            await session.commit()
            print(f"seeded {len(EXPECTED)} expected members and the test member")
    await get_engine().dispose()


if __name__ == "__main__":
    asyncio.run(seed())
