"""add_preset_categories

Revision ID: b9d930cfe728
Revises: 4181a70f0c5b
Create Date: 2026-02-05 07:57:18.091843

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'b9d930cfe728'
down_revision: Union[str, None] = '4181a70f0c5b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # جدول دسته‌ها
    op.create_table(
        'preset_categories',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('name', sa.String(100), nullable=False),
        sa.Column('icon', sa.String(10), nullable=True),
        sa.Column('display_order', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default='1'),
        sa.PrimaryKeyConstraint('id')
    )
    
    # جدول واسط Many-to-Many
    op.create_table(
        'preset_plan_categories',
        sa.Column('plan_id', sa.Integer(), nullable=False),
        sa.Column('category_id', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(['plan_id'], ['preset_plans.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['category_id'], ['preset_categories.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('plan_id', 'category_id')
    )


def downgrade() -> None:
    op.drop_table('preset_plan_categories')
    op.drop_table('preset_categories')