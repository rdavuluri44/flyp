"""UTC tasks from messages: the link between an item and the task made from it in the space's Vikunja.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-16
"""
import sqlalchemy as sa
from alembic import op

revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'utc_item_tasks',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('space', sa.String(32), nullable=False),
        sa.Column('item_id', sa.Uuid(), sa.ForeignKey('utc_items.id', ondelete='CASCADE'), nullable=False),
        sa.Column('task_id', sa.Integer(), nullable=False),
        sa.Column('project_id', sa.Integer(), nullable=False),
        sa.Column('title', sa.String(250), nullable=False),
        sa.Column('due_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('done', sa.Boolean(), nullable=False),
        sa.Column('gone', sa.Boolean(), nullable=False),
        sa.Column('link', sa.Text(), nullable=False),
        sa.Column('created_by', sa.String(64), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('checked_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('space', 'task_id', name='uq_utc_item_tasks_task'),
    )
    op.create_index('ix_utc_item_tasks_item_id', 'utc_item_tasks', ['item_id'])


def downgrade():
    op.drop_table('utc_item_tasks')
