
from fastapi import APIRouter, HTTPException

from app.services.member_ingestion import ingest_members
from app.services.claim_ingestion import ingest_claims

router = APIRouter(prefix="/v1", tags=["Ingestion"])


@router.post("/ingest")
def trigger_ingestion():
    try:
        member_result = ingest_members()
        claim_result = ingest_claims()

        return {
            "status": "completed",
            "members": member_result,
            "claims": claim_result,
        }

    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail="Ingestion failed. Check application logs.",
        ) from exc
