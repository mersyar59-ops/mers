#9162b2a1953b_add_gift_and_discount_tracking_to_user.py
"""add_gift_and_discount_tracking_to_user

Revision ID: 9162b2a1953b
Revises: d23f434c3d99
Create Date: 2026-01-02 04:54:31.512825

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '9162b2a1953b'
down_revision: Union[str, None] = 'd23f434c3d99'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('users', sa.Column('welcome_gifts_received', sa.Integer(), nullable=False, server_default='0'))
    op.add_column('users', sa.Column('discount_codes_used', sa.Integer(), nullable=False, server_default='0'))


def downgrade() -> None:
    op.drop_column('users', 'discount_codes_used')
    op.drop_column('users', 'welcome_gifts_received')