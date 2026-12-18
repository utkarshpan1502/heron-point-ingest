
from sqlalchemy import select, func

from app.database import SessionLocal
from app.models.entities import Claim
from app.services.claim_ingestion import ingest_claims


def test_claim_ingestion_is_idempotent():
    with SessionLocal() as db:
        before = db.scalar(
            select(func.count()).select_from(Claim)
        )

    ingest_claims()

    with SessionLocal() as db:
        after = db.scalar(
            select(func.count()).select_from(Claim)
        )

    assert before == 8
    assert after == before
