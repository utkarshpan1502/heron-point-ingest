
from fastapi import FastAPI, Depends, HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.members import router as members_router
from app.api.ingestion import router as ingestion_router
from app.database import get_db

app = FastAPI(
    title="Heron Point Member Ingestion API",
    description="Member identity, care-gap and claims management service",
    version="1.0.0",
)

app.include_router(members_router)
app.include_router(ingestion_router)

def check_database(db: Session):
    try:
        db.execute(text("SELECT 1"))
        return {
            "status": "ready",
            "database": "connected",
        }
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail="Database is unavailable",
        ) from exc


@app.get("/health")
@app.get("/healthz")
def health():
    return {
        "status": "healthy",
        "service": "heron-point-ingestion",
    }


@app.get("/ready")
@app.get("/readyz")
def readiness(db: Session = Depends(get_db)):
    return check_database(db)
