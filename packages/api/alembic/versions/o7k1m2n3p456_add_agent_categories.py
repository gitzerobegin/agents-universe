"""add agent categories

Revision ID: o7k1m2n3p456
Revises: n6j0k7g9h128
"""
from alembic import op
import sqlalchemy as sa

revision = "o7k1m2n3p456"
down_revision = "n6j0k7g9h128"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("agents", sa.Column("category", sa.String(100), nullable=True))
    op.execute("UPDATE agents SET category = 'agile-development' WHERE category IS NULL")
    op.execute("ALTER TABLE agents ALTER COLUMN category VARCHAR(100) NOT NULL")
    op.execute(
        "ALTER TABLE agents ADD CONSTRAINT DF_agents_category DEFAULT 'agile-development' FOR category"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE agents DROP CONSTRAINT DF_agents_category")
    op.drop_column("agents", "category")
