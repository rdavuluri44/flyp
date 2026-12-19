"""UTC search and attachments: the search text of each item (with a full-text index on PostgreSQL) and the
attachments table.

On PostgreSQL `utc_items.search_vector` is a generated tsvector over the title, the sender's name, the preview and
the search text, with the `simple` configuration (no language stemming: names, addresses and mixed languages are
matched as written), indexed with GIN. SQLite (tests) has no such column; the search there reads the text columns.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-15
"""
import sqlalchemy as sa
from alembic import op

revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('utc_items', sa.Column('body', sa.Text(), nullable=False, server_default=''))
    if op.get_bind().dialect.name == 'postgresql':
        op.execute(
            "ALTER TABLE utc_items ADD COLUMN search_vector tsvector GENERATED ALWAYS AS (to_tsvector('simple', "
            "coalesce(title, '') || ' ' || coalesce(sender_name, '') || ' ' || coalesce(preview, '') || ' ' || "
            "coalesce(body, ''))) STORED")
        op.execute('CREATE INDEX ix_utc_items_search ON utc_items USING GIN (search_vector)')
    op.create_table(
        'utc_attachments',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('space', sa.String(32), nullable=False),
        sa.Column('item_id', sa.Uuid(), sa.ForeignKey('utc_items.id', ondelete='CASCADE'), nullable=False),
        sa.Column('part', sa.String(255), nullable=False),
        sa.Column('name', sa.String(255), nullable=False),
        sa.Column('media_type', sa.String(128), nullable=False),
        sa.Column('size', sa.Integer(), nullable=False),
        sa.Column('kind', sa.String(16), nullable=False),
        sa.Column('state', sa.String(16), nullable=False),
        sa.Column('target', sa.String(16), nullable=False),
        sa.Column('link', sa.Text(), nullable=False),
        sa.Column('reason', sa.String(64), nullable=False),
        sa.Column('task', sa.String(64), nullable=False),
        sa.Column('source_ref', sa.Text(), nullable=False),
        sa.Column('attempts', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('filed_at', sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint('space', 'item_id', 'part', name='uq_utc_attachments_part'),
    )
    op.create_index('ix_utc_attachments_item_id', 'utc_attachments', ['item_id'])
    op.create_index('ix_utc_attachments_space_state', 'utc_attachments', ['space', 'state'])


def downgrade():
    op.drop_table('utc_attachments')
    if op.get_bind().dialect.name == 'postgresql':
        op.execute('DROP INDEX IF EXISTS ix_utc_items_search')
        op.execute('ALTER TABLE utc_items DROP COLUMN IF EXISTS search_vector')
    with op.batch_alter_table('utc_items') as batch:
        batch.drop_column('body')
