
import uuid
from datetime import date, datetime, timezone

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


def utc_now():
    return datetime.now(timezone.utc)


class Tenant(Base):
    __tablename__ = "tenants"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    slug: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class GoldenMember(Base):
    __tablename__ = "golden_members"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id"), nullable=False, index=True
    )

    first_name: Mapped[str | None] = mapped_column(String(100))
    last_name: Mapped[str | None] = mapped_column(String(100))
    birth_year: Mapped[int | None] = mapped_column(Integer)
    sex: Mapped[str | None] = mapped_column(String(30))
    preferred_language: Mapped[str | None] = mapped_column(String(50))
    phone: Mapped[str | None] = mapped_column(String(30))

    risk_score: Mapped[float | None]
    outreach_opt_out: Mapped[bool | None] = mapped_column(Boolean)
    deceased_date: Mapped[date | None] = mapped_column(Date)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )
    care_manager: Mapped[str | None] = mapped_column(String(100))
    last_contact_outcome: Mapped[str | None] = mapped_column(String(50))
    snapshot_date: Mapped[date | None] = mapped_column(Date)
    last_contact_at: Mapped[datetime | None] = mapped_column(
    DateTime(timezone=True)
    )
    is_merged: Mapped[bool] = mapped_column(
    Boolean, default=False, nullable=False
)

    merged_into_member_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("golden_members.id"), nullable=True
    )


class SourceMember(Base):
    __tablename__ = "source_members"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "source_name", "source_member_key",
            name="uq_source_member_identity",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id"), nullable=False, index=True
    )
    golden_member_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("golden_members.id"), nullable=False, index=True
    )

    source_name: Mapped[str] = mapped_column(String(100), nullable=False)
    source_member_key: Mapped[str] = mapped_column(String(150), nullable=False)
    raw_payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class MemberGap(Base):
    __tablename__ = "member_gaps"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "golden_member_id", "measure_code",
            name="uq_member_measure_gap",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id"), nullable=False, index=True
    )
    golden_member_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("golden_members.id"), nullable=False, index=True
    )

    measure_code: Mapped[str] = mapped_column(String(30), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="open", nullable=False)
    closed_by_claim_key: Mapped[str | None] = mapped_column(String(200))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )


class Claim(Base):
    __tablename__ = "claims"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "source_name", "idempotency_key",
            name="uq_claim_idempotency",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id"), nullable=False, index=True
    )
    golden_member_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("golden_members.id"), index=True
    )

    source_name: Mapped[str] = mapped_column(String(100), nullable=False)
    source_member_key: Mapped[str] = mapped_column(String(150), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(200), nullable=False)
    code: Mapped[str] = mapped_column(String(50), nullable=False)
    service_date: Mapped[date] = mapped_column(Date, nullable=False)
    received_date: Mapped[date | None] = mapped_column(Date)
    claim_type: Mapped[str] = mapped_column(String(30), nullable=False)
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class MergeAudit(Base):
    __tablename__ = "merge_audits"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id"), nullable=False, index=True
    )
    surviving_member_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("golden_members.id"), nullable=False
    )
    merged_member_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("golden_members.id"), nullable=False
    )
    reversed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    before_snapshot: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
