"""Add (conversation_id, sequence_num) index on messages.

Revision ID: v6e8g2j5k039
Revises: u5d7f9h1i234
Create Date: 2026-08-13

every turn runs history-load / MAX(sequence_num) queries scoped
to one conversation; without this index they are full table scans on the
largest, unbounded table (SQL Server does not index FKs automatically).
"""
from alembic import op

revision = "v6e8g2j5k039"
down_revision = "u5d7f9h1i234"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "ix_messages_conversation_sequence",
        "messages",
        ["conversation_id", "sequence_num"],
    )


def downgrade() -> None:
    op.drop_index("ix_messages_conversation_sequence", table_name="messages")
