
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_worklist_returns_success():
    response = client.get(
        "/v1/members/worklist",
        params={"care_manager": "Chandra P."},
    )

    assert response.status_code == 200
    data = response.json()

    assert data["care_manager"] == "Chandra P."
    assert "worklist" in data
    assert data["total"] >= len(data["worklist"])


def test_worklist_is_ranked_by_risk_score():
    response = client.get(
        "/v1/members/worklist",
        params={"care_manager": "Chandra P.", "page_size": 25},
    )

    assert response.status_code == 200
    members = response.json()["worklist"]

    scores = [member["risk_score"] for member in members]

    assert scores == sorted(scores, reverse=True)


def test_worklist_contains_only_supported_gaps():
    response = client.get(
        "/v1/members/worklist",
        params={"care_manager": "Chandra P."},
    )

    assert response.status_code == 200

    allowed_gaps = {"GSD", "COL-E", "BCS-E"}

    for member in response.json()["worklist"]:
        assert member["open_gaps"]
        assert set(member["open_gaps"]).issubset(allowed_gaps)


def test_worklist_pagination():
    first_page = client.get(
        "/v1/members/worklist",
        params={
            "care_manager": "Chandra P.",
            "page": 1,
            "page_size": 5,
        },
    )

    second_page = client.get(
        "/v1/members/worklist",
        params={
            "care_manager": "Chandra P.",
            "page": 2,
            "page_size": 5,
        },
    )

    assert first_page.status_code == 200
    assert second_page.status_code == 200

    first_members = first_page.json()["worklist"]
    second_members = second_page.json()["worklist"]

    first_ids = {member["member_id"] for member in first_members}
    second_ids = {member["member_id"] for member in second_members}

    assert first_ids.isdisjoint(second_ids)
    assert [m["rank"] for m in second_members] == list(
        range(6, 6 + len(second_members))
    )



def test_worklist_excludes_opted_out_and_unknown_members():
    response = client.get(
        "/v1/members/worklist",
        params={"care_manager": "Chandra P.", "page_size": 100},
    )

    assert response.status_code == 200

    for member in response.json()["worklist"]:
        assert member["member_id"]

        # Verify the returned member is explicitly eligible.
        # NULL and True must never qualify.
        from sqlalchemy import select
        from app.database import SessionLocal
        from app.models.entities import GoldenMember
        from uuid import UUID

        with SessionLocal() as db:
            record = db.scalar(
                select(GoldenMember).where(
                    GoldenMember.id == UUID(member["member_id"])
                )
            )

            assert record is not None
            assert record.outreach_opt_out is False
            assert record.deceased_date is None
