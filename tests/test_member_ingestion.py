
from sqlalchemy import select, func

from app.database import SessionLocal
from app.models.entities import GoldenMember, SourceMember
from app.services.member_ingestion import ingest_members


def test_member_ingestion_is_idempotent():
    with SessionLocal() as db:
        members_before = db.scalar(
            select(func.count()).select_from(GoldenMember)
        )
        sources_before = db.scalar(
            select(func.count()).select_from(SourceMember)
        )

    ingest_members()

    with SessionLocal() as db:
        members_after = db.scalar(
            select(func.count()).select_from(GoldenMember)
        )
        sources_after = db.scalar(
            select(func.count()).select_from(SourceMember)
        )

    assert members_before == 115
    assert sources_before == 115

    assert members_after == members_before
    assert sources_after == sources_before
