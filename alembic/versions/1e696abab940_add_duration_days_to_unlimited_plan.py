"""add_duration_days_to_unlimited_plan

Revision ID: 1e696abab940
Revises: 486edeb0851c
Create Date: 2025-12-15 05:36:47.033582

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '1e696abab940'
down_revision: Union[str, None] = '486edeb0851c'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'unlimited_plans',
        sa.Column('duration_days', sa.Integer(), nullable=False, server_default='30')
    )


def downgrade() -> None:
    op.drop_column('unlimited_plans', 'duration_days')
