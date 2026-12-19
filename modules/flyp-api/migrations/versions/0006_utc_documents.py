"""UTC documents: documents in a space's Paperless-ngx shown as items (paper mail and other documents).

Items from Paperless are rows of `utc_items` (source `paperless`); this table keeps their link and the Paperless
facts they are sorted by. Going back: `alembic downgrade 0005` drops this table; the document items stay in
`utc_items` and should be removed first (`DELETE FROM utc_items WHERE source = 'paperless'`), or an older image shows
them as plain items without a link.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-16
"""
import sqlalchemy as sa
from alembic import op

revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'utc_documents',
        sa.Column('item_id', sa.Uuid(), sa.ForeignKey('utc_items.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('space', sa.String(32), nullable=False),
        sa.Column('document_id', sa.Integer(), nullable=False),
        sa.Column('link', sa.Text(), nullable=False),
        sa.Column('file_name', sa.String(255), nullable=False),
        sa.Column('media_type', sa.String(128), nullable=False),
        sa.Column('document_date', sa.Date(), nullable=True),
        sa.Column('correspondent_id', sa.Integer(), nullable=True),
        sa.Column('correspondent', sa.String(128), nullable=False),
        sa.Column('document_type', sa.String(128), nullable=False),
        sa.Column('paperless_tags', sa.Text(), nullable=False),
        sa.Column('modified', sa.String(64), nullable=False),
        sa.Column('by_hand', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('space', 'document_id', name='uq_utc_documents_document'),
    )


def downgrade():
    op.drop_table('utc_documents')
