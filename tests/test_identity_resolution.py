
import uuid

import pytest

from app.database import SessionLocal
from app.models.entities import Tenant, GoldenMember, SourceMember
from app.services.identity_resolution import find_identity_candidates


@pytest.fixture
def db():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


def create_member(db, tenant_id, source_name, source_key,
                  first_name="John", last_name="Smith",
                  birth_year=1980, sex="M"):
    member = GoldenMember(
        tenant_id=tenant_id,
        first_name=first_name,
        last_name=last_name,
        birth_year=birth_year,
        sex=sex,
        risk_score=1.0,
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

    return member


def create_tenant(db):
    tenant = Tenant(
        name="Identity Test Tenant",
        slug=f"identity-test-{uuid.uuid4().hex}",
    )
    db.add(tenant)
    db.flush()
    return tenant


def test_matching_candidate_requires_manual_review(db):
    tenant = create_tenant(db)

    create_member(
        db, tenant.id, "source_a", "MEM-001"
    )
    create_member(
        db, tenant.id, "source_b", "MEM-002"
    )

    result = find_identity_candidates(
        db, tenant.id, "source_a", "MEM-001"
    )

    assert result["status"] == "manual_review"
    assert result["candidate_count"] == 1
    assert result["automatic_merge"] is False


def test_insufficient_identity_data_returns_no_candidates(db):
    tenant = create_tenant(db)

    create_member(
        db,
        tenant.id,
        "source_a",
        "MEM-003",
        first_name=None,
    )

    result = find_identity_candidates(
        db, tenant.id, "source_a", "MEM-003"
    )

    assert result["status"] == "insufficient_identity_data"
    assert result["candidate_count"] == 0
    assert result["automatic_merge"] is False


def test_unknown_source_member_raises_error(db):
    tenant = create_tenant(db)

    with pytest.raises(ValueError, match="Source member mapping not found"):
        find_identity_candidates(
            db, tenant.id, "source_a", "UNKNOWN"
        )


def test_candidates_are_isolated_by_tenant(db):
    tenant_a = create_tenant(db)
    tenant_b = create_tenant(db)

    create_member(
        db, tenant_a.id, "source_a", "MEM-004"
    )

    create_member(
        db, tenant_b.id, "source_b", "MEM-005"
    )

    result = find_identity_candidates(
        db, tenant_a.id, "source_a", "MEM-004"
    )

    assert result["status"] == "no_match"
    assert result["candidate_count"] == 0
