
import uuid
from datetime import date

import pytest
from sqlalchemy import select

from app.database import SessionLocal
from app.models.entities import (
    Tenant,
    GoldenMember,
    SourceMember,
    MemberGap,
    Claim,
    MergeAudit,
)
from app.services.member_merge import merge_members, reverse_merge


@pytest.fixture
def db():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


def create_tenant(db):
    tenant = Tenant(
        name="Merge Test Tenant",
        slug=f"merge-test-{uuid.uuid4().hex}",
    )
    db.add(tenant)
    db.flush()
    return tenant


def create_member(db, tenant_id, source_name, source_key):
    member = GoldenMember(
        tenant_id=tenant_id,
        first_name="Test",
        last_name="Member",
        birth_year=1980,
        sex="M",
        risk_score=1.0,
        outreach_opt_out=False,
        is_merged=False,
    )
    db.add(member)
    db.flush()

    source = SourceMember(
        tenant_id=tenant_id,
        golden_member_id=member.id,
        source_name=source_name,
        source_member_key=source_key,
        raw_payload={"member_key": source_key},
    )
    db.add(source)
    db.flush()

    return member, source


def create_claim(db, tenant_id, member_id, key):
    claim = Claim(
        tenant_id=tenant_id,
        golden_member_id=member_id,
        source_name="test_claims",
        source_member_key=key,
        idempotency_key=f"hash-{key}",
        code="GSD",
        service_date=date(2026, 12, 1),
        claim_type="medical",
        note="informational",
    )
    db.add(claim)
    db.flush()
    return claim


def create_gap(db, tenant_id, member_id, code, status="open"):
    gap = MemberGap(
        tenant_id=tenant_id,
        golden_member_id=member_id,
        measure_code=code,
        status=status,
    )
    db.add(gap)
    db.flush()
    return gap


def test_merge_requires_approval(db):
    tenant = create_tenant(db)
    first, _ = create_member(db, tenant.id, "source_a", "A-1")
    second, _ = create_member(db, tenant.id, "source_b", "B-1")

    with pytest.raises(ValueError, match="Verified identity approval"):
        merge_members(
            db,
            tenant.id,
            first.id,
            second.id,
            "Test merge",
        )


def test_merge_rejects_cross_tenant_members(db):
    tenant_a = create_tenant(db)
    tenant_b = create_tenant(db)

    first, _ = create_member(db, tenant_a.id, "source_a", "A-2")
    second, _ = create_member(db, tenant_b.id, "source_b", "B-2")

    with pytest.raises(ValueError, match="Both members"):
        merge_members(
            db,
            tenant_a.id,
            first.id,
            second.id,
            "Test merge",
            verified_identity=True,
        )


def test_successful_merge_moves_relationships_and_consolidates_gaps(db):
    tenant = create_tenant(db)

    survivor, _ = create_member(
        db, tenant.id, "source_a", "A-3"
    )
    merged, merged_source = create_member(
        db, tenant.id, "source_b", "B-3"
    )

    claim = create_claim(db, tenant.id, merged.id, "B-3")

    create_gap(db, tenant.id, survivor.id, "GSD", "closed")
    create_gap(db, tenant.id, merged.id, "GSD", "open")
    create_gap(db, tenant.id, merged.id, "COL-E", "open")

    result = merge_members(
        db,
        tenant.id,
        survivor.id,
        merged.id,
        "Verified identity approval for test",
        verified_identity=True,
    )

    db.flush()

    assert result["status"] == "merged"

    db.refresh(merged)
    assert merged.is_merged is True
    assert merged.merged_into_member_id == survivor.id

    db.refresh(merged_source)
    assert merged_source.golden_member_id == survivor.id

    db.refresh(claim)
    assert claim.golden_member_id == survivor.id
    assert claim.idempotency_key == "hash-B-3"

    gaps = db.scalars(
        select(MemberGap).where(
            MemberGap.tenant_id == tenant.id,
            MemberGap.golden_member_id == survivor.id,
        )
    ).all()

    gap_statuses = {gap.measure_code: gap.status for gap in gaps}

    assert gap_statuses == {
        "GSD": "open",
        "COL-E": "open",
    }

    audit = db.get(MergeAudit, uuid.UUID(result["audit_id"]))
    assert audit is not None
    assert "relationships" in audit.before_snapshot
    assert "after_state" in audit.before_snapshot


def test_merge_can_be_reversed(db):
    tenant = create_tenant(db)

    survivor, survivor_source = create_member(
        db, tenant.id, "source_a", "A-4"
    )
    merged, merged_source = create_member(
        db, tenant.id, "source_b", "B-4"
    )

    claim = create_claim(db, tenant.id, merged.id, "B-4")
    original_gap = create_gap(
        db, tenant.id, merged.id, "COL-E", "closed"
    )

    result = merge_members(
        db,
        tenant.id,
        survivor.id,
        merged.id,
        "Verified test identity",
        verified_identity=True,
    )

    db.flush()

    reversal = reverse_merge(
        db,
        tenant.id,
        uuid.UUID(result["audit_id"]),
    )

    db.flush()

    assert reversal["status"] == "reversed"

    db.refresh(merged)
    db.refresh(merged_source)
    db.refresh(claim)

    assert merged.is_merged is False
    assert merged.merged_into_member_id is None
    assert merged_source.golden_member_id == merged.id
    assert claim.golden_member_id == merged.id

    restored_gap = db.get(MemberGap, original_gap.id)
    assert restored_gap is not None
    assert restored_gap.golden_member_id == merged.id
    assert restored_gap.status == "closed"

    audit = db.get(MergeAudit, uuid.UUID(result["audit_id"]))
    assert audit.reversed_at is not None


def test_merge_cannot_be_reversed_twice(db):
    tenant = create_tenant(db)

    survivor, _ = create_member(
        db, tenant.id, "source_a", "A-5"
    )
    merged, _ = create_member(
        db, tenant.id, "source_b", "B-5"
    )

    result = merge_members(
        db,
        tenant.id,
        survivor.id,
        merged.id,
        "Verified test identity",
        verified_identity=True,
    )

    audit_id = uuid.UUID(result["audit_id"])

    reverse_merge(db, tenant.id, audit_id)

    with pytest.raises(ValueError, match="already been reversed"):
        reverse_merge(db, tenant.id, audit_id)


def test_reversal_rejects_post_merge_claim_changes(db):
    tenant = create_tenant(db)

    survivor, _ = create_member(
        db, tenant.id, "source_a", "A-6"
    )
    merged, _ = create_member(
        db, tenant.id, "source_b", "B-6"
    )

    result = merge_members(
        db,
        tenant.id,
        survivor.id,
        merged.id,
        "Verified test identity",
        verified_identity=True,
    )

    # Simulate a new claim arriving after the merge.
    create_claim(db, tenant.id, survivor.id, "NEW-CLAIM")

    with pytest.raises(
        ValueError,
        match="related records changed after merge",
    ):
        reverse_merge(
            db,
            tenant.id,
            uuid.UUID(result["audit_id"]),
        )
