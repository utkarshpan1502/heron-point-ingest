# Heron Point Member Ingestion & Care Gap Worklist API

A FastAPI-based backend service for ingesting healthcare member and claims data, maintaining source-to-member mappings, tracking care gaps, and generating care-manager worklists.

## 1. Technology Stack

- Python 3.12+
- FastAPI
- PostgreSQL 16
- SQLAlchemy
- Docker and Docker Compose
- Pytest

## 2. Architecture

The service consists of the following components:

- **Member ingestion:** Imports member records from Atlaslyn Health exports and maintains source-member mappings.
- **Claims ingestion:** Processes recent claims and closes matching care gaps only when the claim is marked `closes_gap`.
- **Golden member records:** Maintains an internal member identifier while preserving original source identifiers.
- **Care gap management:** Tracks open and closed gaps for GSD, COL-E and BCS-E.
- **Worklist API:** Returns eligible members for a specified care manager, ranked by descending risk score.
- **Health checks:** Provides application health and database readiness endpoints.

## 3. Project Structure

```text
heron-point-ingest/
├── app/
│   ├── api/
│   │   └── members.py
│   ├── core/
│   ├── models/
│   │   └── entities.py
│   ├── schemas/
│   ├── services/
│   │   ├── member_ingestion.py
│   │   └── claim_ingestion.py
│   ├── database.py
│   └── main.py
├── data/
│   ├── members_page_1.json
│   ├── members_page_2.json
│   ├── members_page_3.json
│   ├── members_page_4.json
│   ├── members_page_5.json
│   └── recent_claims.json
├── tests/
├── Dockerfile
├── docker-compose.yml
├── create_tables.py
├── requirements.txt
├── .env.example
└── README.md
```

## 4. Local Setup

Clone the repository:

```bash
git clone https://github.com/utkarshpan1502/heron-point-ingest.git
cd heron-point-ingest
```

Create and activate a virtual environment:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Install dependencies:

```bash
pip install -r requirements.txt
```

Create the environment file:

```bash
cp .env.example .env
```

Configure the PostgreSQL connection in `.env`:

```env
DATABASE_URL=postgresql+psycopg://heron:your_password@localhost:5432/heron_db
```

Start PostgreSQL:

```bash
docker compose up -d db
```

Initialize the database:

```bash
python create_tables.py
```

Run member ingestion:

```bash
python -m app.services.member_ingestion
```

Run claims ingestion:

```bash
python -m app.services.claim_ingestion
```

Start the API:

```bash
uvicorn app.main:app --reload
```

API documentation:

`http://localhost:8000/docs`

## 5. Docker Deployment

Build and start the services:

```bash
docker compose up -d --build
```

The Compose configuration starts PostgreSQL and the FastAPI application.

For a fresh database, initialize the schema and ingest the supplied synthetic data using the local setup instructions before using the member APIs.

## 6. API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| GET | `/health` | Application health |
| GET | `/ready` | Database readiness |
| GET | `/v1/members/search` | Search members by care manager |
| GET | `/v1/members/{member_id}` | Retrieve member profile |
| GET | `/v1/members/worklist` | Retrieve ranked care-manager worklist |

### Worklist example

```http
GET /v1/members/worklist?care_manager=Chandra%20P.&page=1&page_size=10
```

The response includes member identifiers, risk scores, rank and relevant open care gaps.

### Eligibility rules

- Only members with an explicitly confirmed non-opt-out status are eligible.
- Members with a deceased date are excluded.
- Only open GSD, COL-E and BCS-E gaps are included in the worklist.
- Results are scoped to the requested care manager and tenant.

## 7. Idempotency and Data Integrity

- Source member mappings use tenant, source and source-member identifiers.
- Reprocessing member records updates existing records instead of creating duplicates.
- Claims use deterministic idempotency keys.
- Claims marked `closes_gap` close matching open gaps.
- Informational claims do not close care gaps.
- Reprocessing previously ingested claims does not create duplicate records or repeat gap closures.
- Source identifiers are preserved separately from internal golden member identifiers.

## 8. Running Tests

Run the complete test suite:

```bash
pytest -v
```

Current automated coverage includes:

- Member ingestion replay safety.
- Claims ingestion replay safety.
- Worklist response validation.
- Risk-score ordering.
- Supported care-gap filtering.
- Pagination.
- Outreach eligibility.

## 9. Snapshot and Data Notes

The repository contains synthetic assessment data only.

The supplied metadata identifies a December 10, 2026 source snapshot, while the Stage 2 scenario references December 16, 2026. The source snapshot date is preserved rather than silently overwritten.

No real patient information or production credentials should be committed to this repository.

## 10. Security Considerations

- Database credentials are supplied through environment variables.
- `.env` is excluded from Git.
- `.env.example` contains placeholders only.
- Internal member identifiers are used for profile lookup.
- Tenant and member relationships are enforced in database queries.
- Outreach eligibility is checked before returning worklist records.

## 11. Repository

GitHub: https://github.com/utkarshpan1502/heron-point-ingest
