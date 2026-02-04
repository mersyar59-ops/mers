"""add_duration_pricing_tiers

Revision ID: cdb2e5f9db9a
Revises: fb8bb0daa3ac
Create Date: 2025-06-28

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'cdb2e5f9db9a'
down_revision: Union[str, None] = 'fb8bb0daa3ac'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Check if table already exists
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    
    if 'duration_pricing_tiers' not in inspector.get_table_names():
        op.create_table(
            'duration_pricing_tiers',
            sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
            sa.Column('tier_name', sa.String(100), nullable=False),
            sa.Column('day_limit', sa.Integer(), nullable=False),
            sa.Column('price_per_day', sa.Integer(), nullable=False),
            sa.PrimaryKeyConstraint('id'),
            sa.UniqueConstraint('day_limit')
        )

        # Insert default tiers
        op.execute("""
            INSERT INTO duration_pricing_tiers (tier_name, day_limit, price_per_day) VALUES
            ('کوتاه‌مدت', 30, 1000),
            ('میان‌مدت', 90, 800),
            ('بلندمدت', 180, 600)
        """)


def downgrade() -> None:
    op.drop_table('duration_pricing_tiers')