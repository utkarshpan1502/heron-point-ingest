
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, func, exists
from sqlalchemy.orm import Session


from app.database import get_db
from app.models.entities import (
    Tenant,
    GoldenMember,
    SourceMember,
    MemberGap,
)

router = APIRouter(prefix="/v1/members", tags=["Members"])

TENANT_SLUG = "heron-point"

@router.get("/search")
def search_members_by_care_manager(
    care_manager: str = Query(..., min_length=1),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    db: Session = Depends(get_db),
):
    tenant = db.scalar(
        select(Tenant).where(Tenant.slug == TENANT_SLUG)
    )

    if tenant is None:
        raise HTTPException(status_code=404, detail="Tenant not found")

    # Only members with a confirmed non-opt-out status
    # and no reported deceased date are outreach eligible.
    conditions = [
        GoldenMember.tenant_id == tenant.id,
        func.lower(GoldenMember.care_manager) == care_manager.strip().lower(),
        GoldenMember.outreach_opt_out.is_(False),
        GoldenMember.deceased_date.is_(None),
        GoldenMember.is_merged.is_(False)
    ]

    total = db.scalar(
        select(func.count())
        .select_from(GoldenMember)
        .where(*conditions)
    )

    members = db.scalars(
        select(GoldenMember)
        .where(*conditions)
        .order_by(GoldenMember.last_name, GoldenMember.first_name)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    return {
        "care_manager": care_manager,
        "page": page,
        "page_size": page_size,
        "total": total,
        "members": [
            {
                "member_id": str(member.id),
                "first_name": member.first_name,
                "last_name": member.last_name,
                "care_manager": member.care_manager,
                "risk_score": member.risk_score,
                "open_gaps": [
                    gap.measure_code
                    for gap in db.scalars(
                        select(MemberGap).where(
                            MemberGap.tenant_id == tenant.id,
                            MemberGap.golden_member_id == member.id,
                            MemberGap.status == "open",
                        )
                    ).all()
                ],
            }
            for member in members
        ],
    }


@router.get("/worklist")
def get_care_manager_worklist(
    care_manager: str = Query(..., min_length=1),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    db: Session = Depends(get_db),
):
    tenant = db.scalar(
        select(Tenant).where(Tenant.slug == TENANT_SLUG)
    )

    if tenant is None:
        raise HTTPException(status_code=404, detail="Tenant not found")

    eligible_conditions = [
        GoldenMember.tenant_id == tenant.id,
        func.lower(GoldenMember.care_manager) == care_manager.strip().lower(),
        GoldenMember.outreach_opt_out.is_(False),
        GoldenMember.deceased_date.is_(None),
        GoldenMember.is_merged.is_(False),
    ]

    # Include only members with at least one relevant open gap.
    open_gap_exists = exists(
        select(MemberGap.id).where(
            MemberGap.tenant_id == tenant.id,
            MemberGap.golden_member_id == GoldenMember.id,
            MemberGap.status == "open",
            MemberGap.measure_code.in_(["GSD", "COL-E", "BCS-E"]),
        )
    )

    conditions = eligible_conditions + [open_gap_exists]

    total = db.scalar(
        select(func.count())
        .select_from(GoldenMember)
        .where(*conditions)
    )

    members = db.scalars(
        select(GoldenMember)
        .where(*conditions)
        .order_by(
            GoldenMember.risk_score.desc().nullslast(),
            GoldenMember.id,
        )
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    member_ids = [member.id for member in members]

    gaps = db.scalars(
        select(MemberGap).where(
            MemberGap.tenant_id == tenant.id,
            MemberGap.golden_member_id.in_(member_ids),
            MemberGap.status == "open",
            MemberGap.measure_code.in_(["GSD", "COL-E", "BCS-E"]),
        )
    ).all() if member_ids else []

    gaps_by_member = {}

    for gap in gaps:
        gaps_by_member.setdefault(gap.golden_member_id, []).append(
            gap.measure_code
        )

    return {
        "care_manager": care_manager,
        "page": page,
        "page_size": page_size,
        "total": total,
        "worklist": [
            {
                "rank": (page - 1) * page_size + index + 1,
                "member_id": str(member.id),
                "first_name": member.first_name,
                "last_name": member.last_name,
                "risk_score": member.risk_score,
                "open_gaps": gaps_by_member.get(member.id, []),
            }
            for index, member in enumerate(members)
        ],
    }


@router.get("/{member_id}")
def get_member(
    member_id: UUID,
    db: Session = Depends(get_db),
):
    tenant = db.scalar(
        select(Tenant).where(Tenant.slug == TENANT_SLUG)
    )

    if tenant is None:
        raise HTTPException(status_code=404, detail="Tenant not found")

    member = db.scalar(
        select(GoldenMember).where(
            GoldenMember.id == member_id,
            GoldenMember.tenant_id == tenant.id,
            GoldenMember.is_merged.is_(False)
        )
    )

    if member is None:
        raise HTTPException(status_code=404, detail="Member not found")

    gaps = db.scalars(
        select(MemberGap).where(
            MemberGap.tenant_id == tenant.id,
            MemberGap.golden_member_id == member.id,
        )
    ).all()

    sources = db.scalars(
        select(SourceMember).where(
            SourceMember.tenant_id == tenant.id,
            SourceMember.golden_member_id == member.id,
        )
    ).all()

    return {
        "member_id": str(member.id),
        "first_name": member.first_name,
        "last_name": member.last_name,
        "birth_year": member.birth_year,
        "sex": member.sex,
        "preferred_language": member.preferred_language,
        "care_manager": member.care_manager,
        "risk_score": member.risk_score,
        "outreach_opt_out": member.outreach_opt_out,
        "deceased_date": (
            member.deceased_date.isoformat()
            if member.deceased_date else None
        ),
        "care_gaps": [
            {
                "measure_code": gap.measure_code,
                "status": gap.status,
            }
            for gap in gaps
        ],
        "source_identifiers": [
            {
                "source": source.source_name,
                "source_member_key": source.source_member_key,
            }
            for source in sources
        ],
    }


