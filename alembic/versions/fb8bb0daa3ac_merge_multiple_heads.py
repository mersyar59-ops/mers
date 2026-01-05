"""merge_multiple_heads

Revision ID: fb8bb0daa3ac
Revises: 9162b2a1953b
Create Date: 2026-01-05 06:01:18.316725

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'fb8bb0daa3ac'
down_revision: Union[str, None] = '9162b2a1953b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
