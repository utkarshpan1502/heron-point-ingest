
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.entities import GoldenMember, SourceMember


def find_identity_candidates(
    db: Session,
    tenant_id,
    source_name: str,
    source_member_key: str,
):
    """Find cross-source candidates for manual identity review."""

    source_record = db.scalar(
        select(SourceMember).where(
            SourceMember.tenant_id == tenant_id,
            SourceMember.source_name == source_name,
            SourceMember.source_member_key == source_member_key,
        )
    )

    if source_record is None:
        raise ValueError("Source member mapping not found")

    member = db.scalar(
        select(GoldenMember).where(
            GoldenMember.id == source_record.golden_member_id,
            GoldenMember.tenant_id == tenant_id,
        )
    )

    if member is None:
        raise ValueError("Golden member not found")

    identity_fields = [
        member.first_name,
        member.last_name,
        member.birth_year,
        member.sex,
    ]

    if not all(identity_fields):
        return {
            "source_member_key": source_member_key,
            "status": "insufficient_identity_data",
            "automatic_merge": False,
            "candidate_count": 0,
            "candidate_member_ids": [],
        }

    candidates = db.scalars(
        select(GoldenMember)
        .join(
            SourceMember,
            SourceMember.golden_member_id == GoldenMember.id,
        )
        .where(
            GoldenMember.tenant_id == tenant_id,
            GoldenMember.id != member.id,
            SourceMember.tenant_id == tenant_id,
            SourceMember.source_name != source_name,
            GoldenMember.first_name.ilike(member.first_name),
            GoldenMember.last_name.ilike(member.last_name),
            GoldenMember.birth_year == member.birth_year,
            GoldenMember.sex == member.sex,
        )
        .distinct()
    ).all()

    return {
        "source_member_key": source_member_key,
        "status": "manual_review" if candidates else "no_match",
        "automatic_merge": False,
        "candidate_count": len(candidates),
        "candidate_member_ids": [
            str(candidate.id) for candidate in candidates
        ],
    }
