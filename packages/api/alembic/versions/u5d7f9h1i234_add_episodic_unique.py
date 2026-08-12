"""Enforce one episodic summary per conversation.

Revision ID: u5d7f9h1i234
Revises: t3a5c7d9f042
"""
from alembic import op
from sqlalchemy import text

revision = "u5d7f9h1i234"
down_revision = "t3a5c7d9f042"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Dedupe legacy rows first — a unique constraint cannot be created while
    # two summaries exist for the same conversation. Keep the newest row per
    # conversation (tie-broken by episode_id, which is a UUID string).
    conn = op.get_bind()
    # Correlated DELETE without a target alias — T-SQL rejects
    # `DELETE FROM episodic_memories e` ("Incorrect syntax near 'e'"), so the
    # outer row is referenced by table name instead (valid on SQL Server and
    # SQLite alike).
    conn.execute(text(
        "DELETE FROM episodic_memories WHERE EXISTS ("
        "  SELECT 1 FROM episodic_memories e2"
        "  WHERE e2.conversation_id = episodic_memories.conversation_id"
        "    AND (e2.created_at > episodic_memories.created_at"
        "         OR (e2.created_at = episodic_memories.created_at"
        "             AND e2.episode_id > episodic_memories.episode_id))"
        ")"
    ))
    op.create_unique_constraint("uq_episodic_memories_conversation_id", "episodic_memories", ["conversation_id"])


def downgrade() -> None:
    op.drop_constraint("uq_episodic_memories_conversation_id", "episodic_memories", type_="unique")
