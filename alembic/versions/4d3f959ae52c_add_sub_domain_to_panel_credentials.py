"""add_sub_domain_to_panel_credentials

Revision ID: 4d3f959ae52c
Revises: 63c71d96c516
Create Date: 2025-12-20 04:46:50.328553

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '4d3f959ae52c'
down_revision: Union[str, None] = '63c71d96c516'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "panel_credentials",
        sa.Column("sub_domain", sa.String(length=255), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("panel_credentials", "sub_domain")
