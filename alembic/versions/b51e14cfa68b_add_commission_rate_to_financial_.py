"""add_commission_rate_to_financial_settings

Revision ID: b51e14cfa68b
Revises: 43655e5fdc7f
Create Date: 2026-02-12 04:55:54.560331

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b51e14cfa68b'
down_revision: Union[str, None] = '43655e5fdc7f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('financial_settings',
        sa.Column('commission_rate', sa.Integer(), nullable=True, server_default='20')
    )


def downgrade() -> None:
    op.drop_column('financial_settings', 'commission_rate')