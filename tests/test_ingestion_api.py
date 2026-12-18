
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_ingestion_endpoint_is_replay_safe():
    response = client.post("/v1/ingest")

    assert response.status_code == 200

    data = response.json()

    assert data["status"] == "completed"
    assert data["members"]["new_members"] == 0
    assert data["members"]["updated_members"] == 115
    assert data["claims"]["claims_inserted"] == 0
    assert data["claims"]["claims_skipped"] == 8
    assert data["claims"]["care_gaps_closed"] == 0
    assert data["claims"]["unresolved_claims"] == 0
