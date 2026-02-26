"""add_user_sessions_table

Revision ID: 64f9c724fed0
Revises: 450178f1f7ae
Create Date: 2026-02-26 08:19:52.199324

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '64f9c724fed0'
down_revision: Union[str, None] = '450178f1f7ae'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'user_sessions',
        sa.Column('user_id', sa.BigInteger(), nullable=False),
        sa.Column('current_module', sa.String(50), nullable=True),
        sa.Column('current_state', sa.String(50), nullable=True),
        sa.Column('selected_panel_id', sa.Integer(), nullable=True),
        sa.Column('selected_panel_name', sa.String(100), nullable=True),
        sa.Column('selected_username', sa.String(255), nullable=True),
        sa.Column('extra_data', sa.JSON(), nullable=True),
        sa.Column('updated_at', sa.TIMESTAMP(), server_default=sa.text('CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP')),
        sa.PrimaryKeyConstraint('user_id')
    )


def downgrade() -> None:
    op.drop_table('user_sessions')