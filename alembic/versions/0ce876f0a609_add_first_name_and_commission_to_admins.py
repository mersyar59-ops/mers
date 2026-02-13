"""add_first_name_and_commission_to_admins

Revision ID: 0ce876f0a609
Revises: 5acd62ade493
Create Date: 2026-02-12 10:36:05.188351

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0ce876f0a609'
down_revision: Union[str, None] = '5acd62ade493'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('admins',
        sa.Column('first_name', sa.String(100), nullable=True)
    )
    op.add_column('admins',
        sa.Column('commission_rate', sa.Integer(), nullable=True, server_default='20')
    )


def downgrade() -> None:
    op.drop_column('admins', 'commission_rate')
    op.drop_column('admins', 'first_name')