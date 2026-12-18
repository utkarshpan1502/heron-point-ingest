
from app.database import Base, engine
from app.models.entities import (
    Tenant,
    GoldenMember,
    SourceMember,
    MemberGap,
    Claim,
    MergeAudit,
)

Base.metadata.create_all(bind=engine)

print("Database tables created successfully!")

