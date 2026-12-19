"""The UTC index: people, identities, subjects, rooms, items, their subjects and tags, and taking-in cursors.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-14
"""
import sqlalchemy as sa
from alembic import op

revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'utc_people',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('space', sa.String(32), nullable=False),
        sa.Column('name', sa.String(200), nullable=False),
        sa.Column('state', sa.String(16), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index('ix_utc_people_space', 'utc_people', ['space'])
    op.create_table(
        'utc_identities',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('space', sa.String(32), nullable=False),
        sa.Column('person_id', sa.Uuid(), sa.ForeignKey('utc_people.id', ondelete='CASCADE'), nullable=False),
        sa.Column('kind', sa.String(16), nullable=False),
        sa.Column('value', sa.String(320), nullable=False),
        sa.Column('display_name', sa.String(200), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('space', 'kind', 'value', name='uq_utc_identities_value'),
    )
    op.create_index('ix_utc_identities_person_id', 'utc_identities', ['person_id'])
    op.create_table(
        'utc_subjects',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('space', sa.String(32), nullable=False),
        sa.Column('name', sa.String(120), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('space', 'name', name='uq_utc_subjects_name'),
    )
    op.create_table(
        'utc_rooms',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('space', sa.String(32), nullable=False),
        sa.Column('room_id', sa.String(255), nullable=False),
        sa.Column('channel', sa.String(16), nullable=False),
        sa.Column('name', sa.String(200), nullable=False),
        sa.Column('encrypted', sa.Boolean(), nullable=False),
        sa.Column('joined', sa.Boolean(), nullable=False),
        sa.Column('partner_id', sa.Uuid(), sa.ForeignKey('utc_identities.id', ondelete='SET NULL'), nullable=True),
        sa.Column('members', sa.Integer(), nullable=False),
        sa.UniqueConstraint('space', 'room_id', name='uq_utc_rooms_room'),
    )
    op.create_table(
        'utc_items',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('space', sa.String(32), nullable=False),
        sa.Column('source', sa.String(16), nullable=False),
        sa.Column('source_id', sa.String(255), nullable=False),
        sa.Column('source_thread', sa.String(255), nullable=False),
        sa.Column('message_id', sa.String(998), nullable=False),
        sa.Column('channel', sa.String(16), nullable=False),
        sa.Column('kind', sa.String(16), nullable=False),
        sa.Column('direction', sa.String(4), nullable=False),
        sa.Column('identity_id', sa.Uuid(), sa.ForeignKey('utc_identities.id', ondelete='SET NULL'), nullable=True),
        sa.Column('sender_name', sa.String(200), nullable=False),
        sa.Column('title', sa.String(300), nullable=False),
        sa.Column('preview', sa.Text(), nullable=False),
        sa.Column('spam', sa.Boolean(), nullable=False),
        sa.Column('folder', sa.String(16), nullable=False),
        sa.Column('sent_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('space', 'source', 'source_id', name='uq_utc_items_source'),
    )
    op.create_index('ix_utc_items_identity_id', 'utc_items', ['identity_id'])
    op.create_index('ix_utc_items_space_folder_time', 'utc_items', ['space', 'folder', 'sent_at'])
    op.create_table(
        'utc_item_subjects',
        sa.Column('item_id', sa.Uuid(), sa.ForeignKey('utc_items.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('subject_id', sa.Uuid(), sa.ForeignKey('utc_subjects.id', ondelete='CASCADE'), primary_key=True),
    )
    op.create_index('ix_utc_item_subjects_subject_id', 'utc_item_subjects', ['subject_id'])
    op.create_table(
        'utc_item_tags',
        sa.Column('item_id', sa.Uuid(), sa.ForeignKey('utc_items.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('tag', sa.String(64), primary_key=True),
    )
    op.create_table(
        'utc_cursors',
        sa.Column('space', sa.String(32), primary_key=True),
        sa.Column('source', sa.String(32), primary_key=True),
        sa.Column('value', sa.Text(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    )


def downgrade():
    for table in ('utc_cursors', 'utc_item_tags', 'utc_item_subjects', 'utc_items', 'utc_rooms', 'utc_subjects',
                  'utc_identities', 'utc_people'):
        op.drop_table(table)
