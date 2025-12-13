"""add xui_inbound_id to template_config

Revision ID: 2dabcde58c4f
Revises: c789f3e6af07
Create Date: 2025-12-05 22:04:29.252851

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '2dabcde58c4f'
down_revision: Union[str, None] = 'c789f3e6af07'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # اضافه کردن ستون xui_inbound_id به template_config
    op.add_column('template_config', sa.Column('xui_inbound_id', sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column('template_config', 'xui_inbound_id')