"""add_data_topup_price_to_panel_credentials

Revision ID: 6dd723ee6d4f
Revises: 3979a2857d1f
Create Date: 2026-02-18 13:55:03.511702

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '6dd723ee6d4f'
down_revision: Union[str, None] = '3979a2857d1f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'panel_credentials',
        sa.Column('data_topup_price_per_gb', sa.Integer(), nullable=True)
    )

    # مولتی لوکیشن (13): گیگی 2500
    op.execute("UPDATE panel_credentials SET data_topup_price_per_gb = 2500 WHERE id = 13")
    # تانل (14): گیگی 4000
    op.execute("UPDATE panel_credentials SET data_topup_price_per_gb = 4000 WHERE id = 14")


def downgrade() -> None:
    op.drop_column('panel_credentials', 'data_topup_price_per_gb')