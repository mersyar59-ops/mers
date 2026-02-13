"""add_price_and_details_to_bot_managed_users

Revision ID: 5391e972c648
Revises: 0ce876f0a609
Create Date: 2026-02-13 10:09:07.446856

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '5391e972c648'
down_revision: Union[str, None] = '0ce876f0a609'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('bot_managed_users',
        sa.Column('volume_gb', sa.Integer(), nullable=True)
    )
    op.add_column('bot_managed_users',
        sa.Column('duration_days', sa.Integer(), nullable=True)
    )
    op.add_column('bot_managed_users',
        sa.Column('price', sa.Integer(), nullable=True, server_default='0')
    )
    op.add_column('bot_managed_users',
        sa.Column('is_settled', sa.Integer(), nullable=True, server_default='0')
    )
    op.add_column('bot_managed_users',
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True)
    )


def downgrade() -> None:
    op.drop_column('bot_managed_users', 'created_at')
    op.drop_column('bot_managed_users', 'is_settled')
    op.drop_column('bot_managed_users', 'price')
    op.drop_column('bot_managed_users', 'duration_days')
    op.drop_column('bot_managed_users', 'volume_gb')