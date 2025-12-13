"""add_is_visible_to_panel_credential

Revision ID: 2eb98eefcc65
Revises: 0f34a3c664e0
Create Date: 2025-12-13 06:39:57.245078

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '2eb98eefcc65'
down_revision: Union[str, None] = '0f34a3c664e0'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'panel_credentials',
        sa.Column('is_visible', sa.Boolean(), nullable=False, server_default='1')
    )


def downgrade() -> None:
    op.drop_column('panel_credentials', 'is_visible')