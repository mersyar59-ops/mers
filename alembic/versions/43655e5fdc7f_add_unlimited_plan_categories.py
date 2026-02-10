"""add_unlimited_plan_categories

Revision ID: 43655e5fdc7f
Revises: 0c839d734d61
Create Date: 2026-02-10 18:21:57.702392

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '43655e5fdc7f'
down_revision: Union[str, None] = '0c839d734d61'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'unlimited_plan_categories',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('name', sa.String(100), nullable=False),
        sa.Column('icon', sa.String(10), nullable=True, server_default='💎'),
        sa.Column('display_order', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default='1'),
        sa.PrimaryKeyConstraint('id')
    )

    op.create_table(
        'unlimited_plan_category_link',
        sa.Column('plan_id', sa.Integer(), nullable=False),
        sa.Column('category_id', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(['plan_id'], ['unlimited_plans.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['category_id'], ['unlimited_plan_categories.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('plan_id', 'category_id')
    )


def downgrade() -> None:
    op.drop_table('unlimited_plan_category_link')
    op.drop_table('unlimited_plan_categories')