"""Users, passkeys, wrapped space keys, sessions and challenges.

Revision ID: 0001
Revises:
Create Date: 2026-12-14
"""
import sqlalchemy as sa
from alembic import op

revision = '0001'
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'users',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('username', sa.String(64), nullable=False, unique=True),
        sa.Column('display_name', sa.String(128), nullable=False),
        sa.Column('webauthn_user_id', sa.LargeBinary(64), nullable=False, unique=True),
        sa.Column('prf_salt', sa.LargeBinary(32), nullable=False),
        sa.Column('space_state', sa.String(32), nullable=False),
        sa.Column('duress_pin_hash', sa.LargeBinary(128), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        'credentials',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('user_id', sa.Uuid(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True),
        sa.Column('credential_id', sa.LargeBinary(1023), nullable=False, unique=True),
        sa.Column('public_key', sa.LargeBinary(2048), nullable=False),
        sa.Column('sign_count', sa.Integer(), nullable=False),
        sa.Column('transports', sa.String(128), nullable=False),
        sa.Column('label', sa.String(64), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('last_used_at', sa.DateTime(timezone=True), nullable=True),
    )
    op.create_table(
        'wrapped_keys',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('user_id', sa.Uuid(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True),
        sa.Column('credential_ref', sa.Uuid(), sa.ForeignKey('credentials.id', ondelete='CASCADE'), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('iv', sa.LargeBinary(12), nullable=False),
        sa.Column('ciphertext', sa.LargeBinary(64), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('credential_ref', name='uq_wrapped_keys_credential'),
    )
    op.create_table(
        'sessions',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('token_hash', sa.LargeBinary(32), nullable=False, unique=True),
        sa.Column('user_id', sa.Uuid(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True),
        sa.Column('kind', sa.String(16), nullable=False),
        sa.Column('proven', sa.String(1024), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('last_seen_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('ended_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('end_reason', sa.String(32), nullable=True),
    )
    op.create_table(
        'challenges',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('purpose', sa.String(16), nullable=False),
        sa.Column('challenge', sa.LargeBinary(64), nullable=False),
        sa.Column('user_id', sa.Uuid(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=True),
        sa.Column('username', sa.String(64), nullable=True),
        sa.Column('display_name', sa.String(128), nullable=True),
        sa.Column('webauthn_user_id', sa.LargeBinary(64), nullable=True),
        sa.Column('prf_salt', sa.LargeBinary(32), nullable=True),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    )


def downgrade():
    for table in ('challenges', 'sessions', 'wrapped_keys', 'credentials', 'users'):
        op.drop_table(table)
