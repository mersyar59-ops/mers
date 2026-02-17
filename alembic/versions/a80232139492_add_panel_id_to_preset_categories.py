"""add_panel_id_to_preset_categories

Revision ID: a80232139492
Revises: 5391e972c648
Create Date: 2026-02-17 04:57:04.066862

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a80232139492'
down_revision: Union[str, None] = '5391e972c648'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Add panel_id column (nullable so existing data won't break)
    op.add_column(
        'preset_categories',
        sa.Column('panel_id', sa.Integer(), sa.ForeignKey('panel_credentials.id', ondelete='SET NULL'), nullable=True)
    )

    # 2. Set panel_id for existing categories
    # Categories 1,2,3 -> Panel 13 (مولتی لوکیشن)
    # Category 5 -> Panel 14 (تانل)
    op.execute("UPDATE preset_categories SET panel_id = 13 WHERE id IN (1, 2, 3)")
    op.execute("UPDATE preset_categories SET panel_id = 14 WHERE id = 5")


def downgrade() -> None:
    op.drop_column('preset_categories', 'panel_id')