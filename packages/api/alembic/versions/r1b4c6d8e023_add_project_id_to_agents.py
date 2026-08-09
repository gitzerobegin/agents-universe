"""add project_id to agents

Revision ID: r1b4c6d8e023
Revises: q9a3b5c7d012
Create Date: 2026-08-09
"""
from alembic import op
import sqlalchemy as sa

revision = 'r1b4c6d8e023'
down_revision = 'q9a3b5c7d012'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        'agents',
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.project_id'), nullable=True),
    )
    op.create_index('ix_agents_project_id', 'agents', ['project_id'])


def downgrade() -> None:
    op.drop_index('ix_agents_project_id', table_name='agents')
    op.drop_column('agents', 'project_id')
