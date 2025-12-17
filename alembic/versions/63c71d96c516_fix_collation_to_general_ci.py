"""fix_collation_to_general_ci

Revision ID: 63c71d96c516
Revises: 05ab2ad83b73
Create Date: 2025-12-17 06:41:03.567433

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '63c71d96c516'
down_revision: Union[str, None] = '05ab2ad83b73'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("ALTER TABLE admin_daily_notes CONVERT TO CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;")
    op.execute("ALTER TABLE bot_managed_users CONVERT TO CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;")


def downgrade() -> None:
    pass