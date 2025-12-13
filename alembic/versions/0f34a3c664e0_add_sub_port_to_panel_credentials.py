"""add_sub_port_to_panel_credentials

Revision ID: 0f34a3c664e0
Revises: 7e0afd2c71e5
Create Date: 2025-12-10 08:10:38.669405

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0f34a3c664e0'
down_revision: Union[str, None] = '7e0afd2c71e5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade():
    op.add_column('panel_credentials', sa.Column('sub_port', sa.Integer(), nullable=True))
    op.add_column('panel_credentials', sa.Column('sub_path', sa.String(100), nullable=True))


def downgrade():
    op.drop_column('panel_credentials', 'sub_path')
    op.drop_column('panel_credentials', 'sub_port')