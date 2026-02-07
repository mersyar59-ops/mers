"""add_preset_plans_table

Revision ID: 1f404c4b9838
Revises: cdb2e5f9db9a
Create Date: 2026-02-04 11:25:46.860799

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = '1f404c4b9838'
down_revision: Union[str, None] = 'cdb2e5f9db9a'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('preset_plans',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('name', sa.String(length=100), nullable=False),
        sa.Column('volume_gb', sa.Integer(), nullable=False),
        sa.Column('duration_days', sa.Integer(), nullable=False),
        sa.Column('price', sa.Integer(), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False),
        sa.Column('display_order', sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint('id')
    )


def downgrade() -> None:
    op.drop_table('preset_plans')