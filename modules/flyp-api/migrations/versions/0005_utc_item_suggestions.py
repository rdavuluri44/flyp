"""UTC task suggestions: one per incoming item that looks like a task (suggested, made or dismissed).

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-16
"""
import sqlalchemy as sa
from alembic import op

revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'utc_item_suggestions',
        sa.Column('item_id', sa.Uuid(), sa.ForeignKey('utc_items.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('space', sa.String(32), nullable=False),
        sa.Column('state', sa.String(16), nullable=False),
        sa.Column('kind', sa.String(16), nullable=False),
        sa.Column('reason', sa.Text(), nullable=False),
        sa.Column('title', sa.String(250), nullable=False),
        sa.Column('due', sa.Date(), nullable=True),
        sa.Column('task_id', sa.Uuid(), sa.ForeignKey('utc_item_tasks.id', ondelete='SET NULL'), nullable=True),
        sa.Column('decided_by', sa.String(64), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('decided_at', sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index('ix_utc_item_suggestions_space_state', 'utc_item_suggestions', ['space', 'state'])


def downgrade():
    op.drop_table('utc_item_suggestions')
