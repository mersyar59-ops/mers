"""add_admin_message_ids_to_pending_invoices

Revision ID: 5acd62ade493
Revises: b51e14cfa68b
Create Date: 2026-02-12 05:55:41.530821

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '5acd62ade493'
down_revision: Union[str, None] = 'b51e14cfa68b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('pending_invoices',
        sa.Column('admin_message_ids', sa.JSON(), nullable=True)
    )


def downgrade() -> None:
    op.drop_column('pending_invoices', 'admin_message_ids')