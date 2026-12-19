
import uuid
from datetime import datetime, timezone

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models.entities import (
    GoldenMember,
    SourceMember,
    MemberGap,
    Claim,
    MergeAudit,
)


def utc_now():
    return datetime.now(timezone.utc)


def member_snapshot(member):
    return {
        "id": str(member.id),
        "is_merged": member.is_merged,
        "merged_into_member_id": (
            str(member.merged_into_member_id)
            if member.merged_into_member_id else None
        ),
    }


def related_snapshot(db, tenant_id, member_ids):
    """Capture source mappings, claims and care gaps."""

    sources = db.scalars(
        select(SourceMember).where(
            SourceMember.tenant_id == tenant_id,
            SourceMember.golden_member_id.in_(member_ids),
        ).order_by(SourceMember.id)
    ).all()

    claims = db.scalars(
        select(Claim).where(
            Claim.tenant_id == tenant_id,
            Claim.golden_member_id.in_(member_ids),
        ).order_by(Claim.id)
    ).all()

    gaps = db.scalars(
        select(MemberGap).where(
            MemberGap.tenant_id == tenant_id,
            MemberGap.golden_member_id.in_(member_ids),
        ).order_by(MemberGap.id)
    ).all()

    return {
        "sources": [
            {
                "id": str(row.id),
                "golden_member_id": str(row.golden_member_id),
            }
            for row in sources
        ],
        "claims": [
            {
                "id": str(row.id),
                "golden_member_id": (
                    str(row.golden_member_id)
                    if row.golden_member_id else None
                ),
            }
            for row in claims
        ],
        "gaps": [
            {
                "id": str(row.id),
                "golden_member_id": str(row.golden_member_id),
                "measure_code": row.measure_code,
                "status": row.status,
                "closed_by_claim_key": row.closed_by_claim_key,
                "updated_at": (
                    row.updated_at.isoformat()
                    if row.updated_at else None
                ),
            }
            for row in gaps
        ],
    }


def merge_members(
    db: Session,
    tenant_id: uuid.UUID,
    surviving_member_id: uuid.UUID,
    merged_member_id: uuid.UUID,
    reason: str,
    verified_identity: bool = False,
):
    """
    Merge two members within the caller's transaction.

    verified_identity is an explicit approval assertion.
    This function does not independently verify identity.
    """

    if not verified_identity:
        raise ValueError("Verified identity approval is required")

    if surviving_member_id == merged_member_id:
        raise ValueError("A member cannot be merged into itself")

    if not reason or not reason.strip():
        raise ValueError("A merge reason is required")

    member_ids = [surviving_member_id, merged_member_id]

    members = db.scalars(
        select(GoldenMember)
        .where(
            GoldenMember.tenant_id == tenant_id,
            GoldenMember.id.in_(member_ids),
        )
        .order_by(GoldenMember.id)
        .with_for_update()
    ).all()

    if len(members) != 2:
        raise ValueError("Both members must belong to this tenant")

    member_map = {member.id: member for member in members}
    survivor = member_map[surviving_member_id]
    merged = member_map[merged_member_id]

    if survivor.is_merged or merged.is_merged:
        raise ValueError("Already merged members cannot be merged again")

    db.flush()
    db.expire_all()

    snapshot = {
        "surviving_member": member_snapshot(survivor),
        "merged_member": member_snapshot(merged),
        "relationships": related_snapshot(db, tenant_id, member_ids),
    }

    audit = MergeAudit(
        tenant_id=tenant_id,
        surviving_member_id=surviving_member_id,
        merged_member_id=merged_member_id,
        reason=reason.strip(),
        before_snapshot=snapshot,
    )
    db.add(audit)
    db.flush()

    # Move source identifiers without changing their source keys.
    db.query(SourceMember).filter(
        SourceMember.tenant_id == tenant_id,
        SourceMember.golden_member_id == merged_member_id,
    ).update(
        {SourceMember.golden_member_id: surviving_member_id},
        synchronize_session=False,
    )

    # Preserve claims and their original idempotency keys.
    db.query(Claim).filter(
        Claim.tenant_id == tenant_id,
        Claim.golden_member_id == merged_member_id,
    ).update(
        {Claim.golden_member_id: surviving_member_id},
        synchronize_session=False,
    )

    survivor_gaps = db.scalars(
        select(MemberGap).where(
            MemberGap.tenant_id == tenant_id,
            MemberGap.golden_member_id == surviving_member_id,
        )
    ).all()

    survivor_by_code = {
        gap.measure_code: gap for gap in survivor_gaps
    }

    merged_gaps = db.scalars(
        select(MemberGap).where(
            MemberGap.tenant_id == tenant_id,
            MemberGap.golden_member_id == merged_member_id,
        )
    ).all()

    for gap in merged_gaps:
        existing = survivor_by_code.get(gap.measure_code)

        if existing is None:
            gap.golden_member_id = surviving_member_id
            survivor_by_code[gap.measure_code] = gap
        else:
            # If either record has an open gap, the consolidated gap
            # must remain open.
            if gap.status == "open":
                existing.status = "open"
                existing.closed_by_claim_key = None

            # Its original row is preserved in the audit snapshot.
            db.delete(gap)

    merged.is_merged = True
    merged.merged_into_member_id = surviving_member_id

    db.flush()
    db.expire_all()

    # Store the expected post-merge relationship state.
    snapshot["after_state"] = related_snapshot(
        db, tenant_id, member_ids
    )
    audit.before_snapshot = snapshot

    db.flush()

    return {
        "status": "merged",
        "audit_id": str(audit.id),
        "surviving_member_id": str(surviving_member_id),
        "merged_member_id": str(merged_member_id),
    }


def reverse_merge(
    db: Session,
    tenant_id: uuid.UUID,
    audit_id: uuid.UUID,
):
    """Reverse a merge only if its relationships have not changed."""

    audit = db.scalar(
        select(MergeAudit)
        .where(
            MergeAudit.id == audit_id,
            MergeAudit.tenant_id == tenant_id,
        )
        .with_for_update()
    )

    if audit is None:
        raise ValueError("Merge audit not found")

    if audit.reversed_at is not None:
        raise ValueError("This merge has already been reversed")

    survivor_id = audit.surviving_member_id
    merged_id = audit.merged_member_id
    member_ids = [survivor_id, merged_id]

    members = db.scalars(
        select(GoldenMember)
        .where(
            GoldenMember.tenant_id == tenant_id,
            GoldenMember.id.in_(member_ids),
        )
        .order_by(GoldenMember.id)
        .with_for_update()
    ).all()

    if len(members) != 2:
        raise ValueError("Merge members could not be found")

    member_map = {member.id: member for member in members}
    merged = member_map[merged_id]

    if (
        not merged.is_merged
        or merged.merged_into_member_id != survivor_id
    ):
        raise ValueError("Member merge state has changed")

    snapshot = audit.before_snapshot

    db.flush()
    db.expire_all()

    current_state = related_snapshot(db, tenant_id, member_ids)

    if current_state != snapshot.get("after_state"):
        raise ValueError(
            "Cannot reverse merge: related records changed after merge"
        )

    relationships = snapshot["relationships"]

    # Restore source-member ownership.
    for item in relationships["sources"]:
        source = db.get(SourceMember, uuid.UUID(item["id"]))

        if source is None or source.tenant_id != tenant_id:
            raise ValueError("Original source mapping is missing")

        source.golden_member_id = uuid.UUID(item["golden_member_id"])

    # Restore claim ownership without changing claim IDs or keys.
    for item in relationships["claims"]:
        claim = db.get(Claim, uuid.UUID(item["id"]))

        if claim is None or claim.tenant_id != tenant_id:
            raise ValueError("Original claim is missing")

        claim.golden_member_id = (
            uuid.UUID(item["golden_member_id"])
            if item["golden_member_id"] else None
        )

    # Restore the original care-gap rows exactly.
    current_gaps = db.scalars(
        select(MemberGap).where(
            MemberGap.tenant_id == tenant_id,
            MemberGap.golden_member_id.in_(member_ids),
        )
    ).all()

    current_by_id = {str(gap.id): gap for gap in current_gaps}
    original_gap_ids = {
        item["id"] for item in relationships["gaps"]
    }

    # Remove rows that were not present before the merge.
    for gap in current_gaps:
        if str(gap.id) not in original_gap_ids:
            db.delete(gap)

    db.flush()

    # Restore every original gap, including its original owner.
        
    # Restore the original care-gap rows exactly.
    current_gaps = db.scalars(
        select(MemberGap).where(
            MemberGap.tenant_id == tenant_id,
            MemberGap.golden_member_id.in_(member_ids),
        )
    ).all()

    current_by_id = {str(gap.id): gap for gap in current_gaps}
    original_gap_ids = {
        item["id"] for item in relationships["gaps"]
    }

    # Remove rows that were not present before the merge.
    for gap in current_gaps:
        if str(gap.id) not in original_gap_ids:
            db.delete(gap)

    db.flush()

    # Restore every original gap, including its original owner.
    for item in relationships["gaps"]:
        gap_id = uuid.UUID(item["id"])
        original_owner_id = uuid.UUID(item["golden_member_id"])
        original_updated_at = (
            datetime.fromisoformat(item["updated_at"])
            if item["updated_at"]
            else utc_now()
        )

        existing_gap = current_by_id.get(item["id"])

        if existing_gap is not None:
            db.execute(
                update(MemberGap)
                .where(
                    MemberGap.id == gap_id,
                    MemberGap.tenant_id == tenant_id,
                )
                .values(
                    golden_member_id=original_owner_id,
                    measure_code=item["measure_code"],
                    status=item["status"],
                    closed_by_claim_key=item["closed_by_claim_key"],
                    updated_at=original_updated_at,
                )
            )
        else:
            db.add(
                MemberGap(
                    id=gap_id,
                    tenant_id=tenant_id,
                    golden_member_id=original_owner_id,
                    measure_code=item["measure_code"],
                    status=item["status"],
                    closed_by_claim_key=item["closed_by_claim_key"],
                    updated_at=original_updated_at,
                )
            )

    db.flush()
    db.expire_all()

    # Restore the merged member's original state.
    merged.is_merged = snapshot["merged_member"]["is_merged"]

    original_target = snapshot["merged_member"]["merged_into_member_id"]
    merged.merged_into_member_id = (
        uuid.UUID(original_target) if original_target else None
    )

    # Record that this merge has been reversed.
    audit.reversed_at = utc_now()

    db.flush()

    return {
        "status": "reversed",
        "audit_id": str(audit.id),
        "surviving_member_id": str(survivor_id),
        "merged_member_id": str(merged_id),
    }
