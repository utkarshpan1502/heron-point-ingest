
import json
from datetime import date, datetime
from pathlib import Path

from sqlalchemy import select

from app.database import SessionLocal
from app.models.entities import (
    Tenant,
    GoldenMember,
    SourceMember,
    MemberGap,
)

DATA_DIR = Path("data")
SOURCE_NAME = "atlaslyn_health"
TENANT_NAME = "Heron Point Health Alliance"
TENANT_SLUG = "heron-point"


def normalize_opt_out(value):
    """Return True, False, or None for unknown values."""
    if value is None:
        return None

    normalized = str(value).strip().lower()

    if normalized in {"y", "yes", "1", "true"}:
        return True

    if normalized in {"n", "no", "0", "false"}:
        return False

    return None

def parse_contact_date(value):
    if not value:
        return None

    return datetime.fromisoformat(value.replace("Z", "+00:00"))

def ingest_members():
    inserted = 0
    updated = 0
    gaps_created = 0

    with SessionLocal() as db:
        with db.begin():
            tenant = db.scalar(
                select(Tenant).where(Tenant.slug == TENANT_SLUG)
            )

            if tenant is None:
                tenant = Tenant(
                    name=TENANT_NAME,
                    slug=TENANT_SLUG,
                )
                db.add(tenant)
                db.flush()

            for page_number in range(1, 6):
                file_path = DATA_DIR / f"members_page_{page_number}.json"

                with file_path.open(encoding="utf-8") as file:
                    page_data = json.load(file)

                snapshot_date = date.fromisoformat(
                    page_data["snapshot_date"]
                )

                for member in page_data["data"]:
                    source_key = member["member_key"]

                    source_record = db.scalar(
                        select(SourceMember).where(
                            SourceMember.tenant_id == tenant.id,
                            SourceMember.source_name == SOURCE_NAME,
                            SourceMember.source_member_key == source_key,
                        )
                    )

                    if source_record is None:
                        golden_member = GoldenMember(
                            tenant_id=tenant.id,
                            first_name=member.get("first_name"),
                            last_name=member.get("last_name"),
                            birth_year=member.get("birth_year"),
                            sex=member.get("sex"),
                            preferred_language=member.get("preferred_language"),
                            phone=member.get("phone"),
                            risk_score=member.get("risk_score"),
                            outreach_opt_out=normalize_opt_out(
                                member.get("outreach_opt_out")
                            ),
                            deceased_date=(
                                date.fromisoformat(member["deceased_date"])
                                if member.get("deceased_date")
                                else None
                            ),
                            care_manager=member.get("care_manager"),
                            last_contact_outcome=member.get(
                                "last_contact_outcome"
                            ),
                            snapshot_date=snapshot_date,
                            last_contact_at=parse_contact_date(member.get("last_contact_at")),
                        )

                        db.add(golden_member)
                        db.flush()

                        source_record = SourceMember(
                            tenant_id=tenant.id,
                            golden_member_id=golden_member.id,
                            source_name=SOURCE_NAME,
                            source_member_key=source_key,
                            raw_payload=member,
                        )

                        db.add(source_record)
                        inserted += 1

                    else:
                        golden_member = db.scalar(
                                        select(GoldenMember).where(
                                            GoldenMember.id == source_record.golden_member_id,
                                            GoldenMember.tenant_id == tenant.id,
                                        )
                                    )

                        if golden_member is None:
                            raise ValueError(
                                f"Missing golden member for {source_key}"
                            )

                        golden_member.first_name = member.get("first_name")
                        golden_member.last_name = member.get("last_name")
                        golden_member.birth_year = member.get("birth_year")
                        golden_member.sex = member.get("sex")
                        golden_member.preferred_language = member.get(
                            "preferred_language"
                        )
                        golden_member.phone = member.get("phone")
                        golden_member.risk_score = member.get("risk_score")
                        golden_member.outreach_opt_out = normalize_opt_out(
                            member.get("outreach_opt_out")
                        )
                        golden_member.deceased_date = (
                            date.fromisoformat(member["deceased_date"])
                            if member.get("deceased_date")
                            else None
                        )
                        golden_member.care_manager = member.get("care_manager")
                        golden_member.last_contact_outcome = member.get(
                            "last_contact_outcome"
                        )
                        golden_member.last_contact_at = parse_contact_date(member.get("last_contact_at"))
                        golden_member.snapshot_date = snapshot_date

                        source_record.raw_payload = member
                        updated += 1

                    # Add gaps from the snapshot without reopening
                    # gaps that may already have been closed by claims.
                    for measure_code in member.get("open_gaps", []):
                        existing_gap = db.scalar(
                            select(MemberGap).where(
                                MemberGap.tenant_id == tenant.id,
                                MemberGap.golden_member_id == golden_member.id,
                                MemberGap.measure_code == measure_code,
                            )
                        )

                        if existing_gap is None:
                            db.add(
                                MemberGap(
                                    tenant_id=tenant.id,
                                    golden_member_id=golden_member.id,
                                    measure_code=measure_code,
                                    status="open",
                                )
                            )
                            gaps_created += 1

    return {
        "new_members": inserted,
        "updated_members": updated,
        "care_gaps_created": gaps_created,
    }

if __name__ == "__main__":
    ingest_members()
