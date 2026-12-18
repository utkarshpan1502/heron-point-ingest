
import hashlib
import json
from datetime import date
from pathlib import Path

from sqlalchemy import select

from app.database import SessionLocal
from app.models.entities import Tenant, SourceMember, MemberGap, Claim


DATA_FILE = Path("data/recent_claims.json")

TENANT_SLUG = "heron-point"
MEMBER_SOURCE = "atlaslyn_health"
CLAIM_SOURCE = "atlaslyn_claims"


def generate_idempotency_key(claim):
    """Generate a stable key so replaying a claim does not duplicate it."""
    canonical_data = json.dumps(
        {
            "member_key": claim["member_key"],
            "code": claim["code"],
            "service_date": claim["service_date"],
            "received_date": claim.get("received_date"),
            "note": claim.get("note"),
        },
        sort_keys=True,
        separators=(",", ":"),
    )

    return hashlib.sha256(canonical_data.encode("utf-8")).hexdigest()


def ingest_claims():
    inserted = 0
    skipped = 0
    gaps_closed = 0
    unresolved = 0

    with DATA_FILE.open(encoding="utf-8") as file:
        claims_data = json.load(file)

    with SessionLocal() as db:
        with db.begin():

            tenant = db.scalar(
                select(Tenant).where(Tenant.slug == TENANT_SLUG)
            )

            if tenant is None:
                raise ValueError("Tenant not found")

            for item in claims_data["data"]:

                idempotency_key = generate_idempotency_key(item)

                # Check whether this claim was already processed.
                existing_claim = db.scalar(
                    select(Claim).where(
                        Claim.tenant_id == tenant.id,
                        Claim.source_name == CLAIM_SOURCE,
                        Claim.idempotency_key == idempotency_key,
                    )
                )

                if existing_claim:
                    skipped += 1
                    continue

                # Resolve the source member to its golden member.
                source_member = db.scalar(
                    select(SourceMember).where(
                        SourceMember.tenant_id == tenant.id,
                        SourceMember.source_name == MEMBER_SOURCE,
                        SourceMember.source_member_key == item["member_key"],
                    )
                )

                if source_member is None:
                    unresolved += 1
                    continue

                golden_member_id = source_member.golden_member_id

                claim = Claim(
                    tenant_id=tenant.id,
                    golden_member_id=golden_member_id,
                    source_name=CLAIM_SOURCE,
                    source_member_key=item["member_key"],
                    idempotency_key=idempotency_key,
                    code=item["code"],
                    service_date=date.fromisoformat(item["service_date"]),
                    received_date=(
                        date.fromisoformat(item["received_date"])
                        if item.get("received_date")
                        else None
                    ),
                    claim_type="medical",
                    note=item.get("note"),
                )

                db.add(claim)
                db.flush()

                inserted += 1

                # Only claims explicitly marked closes_gap can close a gap.
                if item.get("note") == "closes_gap":

                    gap = db.scalar(
                        select(MemberGap).where(
                            MemberGap.tenant_id == tenant.id,
                            MemberGap.golden_member_id == golden_member_id,
                            MemberGap.measure_code == item["code"],
                            MemberGap.status == "open",
                        )
                    )

                    if gap is not None:
                        gap.status = "closed"
                        gap.closed_by_claim_key = idempotency_key
                        gaps_closed += 1

    print("Claim ingestion completed")
    print(f"Claims inserted: {inserted}")
    print(f"Claims skipped: {skipped}")
    print(f"Care gaps closed: {gaps_closed}")
    print(f"Unresolved claims: {unresolved}")


if __name__ == "__main__":
    ingest_claims()
