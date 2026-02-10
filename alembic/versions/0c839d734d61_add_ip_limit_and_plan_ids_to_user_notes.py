"""add_ip_limit_and_plan_ids_to_user_notes

Revision ID: 0c839d734d61
Revises: b9d930cfe728
Create Date: 2026-02-10 08:26:44.418020

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0c839d734d61'
down_revision: Union[str, None] = 'b9d930cfe728'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('user_notes', sa.Column('ip_limit', sa.Integer(), nullable=True))
    op.add_column('user_notes', sa.Column('unlimited_plan_id', sa.Integer(), nullable=True))
    op.add_column('user_notes', sa.Column('preset_plan_id', sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column('user_notes', 'ip_limit')
    op.drop_column('user_notes', 'unlimited_plan_id')
    op.drop_column('user_notes', 'preset_plan_id')