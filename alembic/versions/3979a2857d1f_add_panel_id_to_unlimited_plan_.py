"""add_panel_id_to_unlimited_plan_categories

Revision ID: 3979a2857d1f
Revises: a80232139492
Create Date: 2026-02-17 09:19:15.934680

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '3979a2857d1f'
down_revision: Union[str, None] = 'a80232139492'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Add panel_id column
    op.add_column(
        'unlimited_plan_categories',
        sa.Column('panel_id', sa.Integer(), sa.ForeignKey('panel_credentials.id', ondelete='SET NULL'), nullable=True)
    )

    # 2. Set panel_id for existing categories -> Panel 13 (مولتی لوکیشن)
    op.execute("UPDATE unlimited_plan_categories SET panel_id = 13")


def downgrade() -> None:
    op.drop_column('unlimited_plan_categories', 'panel_id')