from sqlalchemy import text
from app.database import engine

statements = [
    """
    ALTER TABLE golden_members
    ADD COLUMN IF NOT EXISTS is_merged
    BOOLEAN NOT NULL DEFAULT FALSE
    """,
    """
    ALTER TABLE golden_members
    ADD COLUMN IF NOT EXISTS merged_into_member_id UUID
    REFERENCES golden_members(id)
    """,
    """
    ALTER TABLE merge_audits
    ADD COLUMN IF NOT EXISTS reversed_at TIMESTAMPTZ
    """,
]

with engine.begin() as connection:
    for statement in statements:
        connection.execute(text(statement))

print("Merge schema migration completed successfully.")