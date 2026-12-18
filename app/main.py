
from fastapi import FastAPI, Depends, HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session
from app.api.members import router as members_router
from app.database import get_db

app = FastAPI(
    title="Heron Point Member Ingestion API",
    description="Member identity, care-gap and claims management service",
    version="1.0.0",
)

app.include_router(members_router)
@app.get("/health")
def health():
    """Basic application health check."""
    return {
        "status": "healthy",
        "service": "heron-point-ingestion",
    }


@app.get("/ready")
def readiness(db: Session = Depends(get_db)):
    """Check whether the application can reach its database."""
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
