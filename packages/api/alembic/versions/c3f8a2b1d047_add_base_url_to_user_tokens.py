"""add base_url to user_tokens

Revision ID: c3f8a2b1d047
Revises: a7d2e1f4c893
Create Date: 2026-06-21
"""
from alembic import op
import sqlalchemy as sa

revision = 'c3f8a2b1d047'
down_revision = 'a7d2e1f4c893'
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    cols = [r[0] for r in bind.execute(sa.text(
        "SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS "
        "WHERE TABLE_NAME='user_tokens' AND COLUMN_NAME='base_url'"
    ))]
    if not cols:
        op.add_column('user_tokens', sa.Column('base_url', sa.String(500), nullable=True))


def downgrade() -> None:
    op.drop_column('user_tokens', 'base_url')
