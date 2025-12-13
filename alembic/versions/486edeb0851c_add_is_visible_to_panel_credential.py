"""add_is_visible_to_panel_credential

Revision ID: 486edeb0851c
Revises: 2eb98eefcc65
Create Date: 2025-12-13 06:52:07.891754

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '486edeb0851c'
down_revision: Union[str, None] = '2eb98eefcc65'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
