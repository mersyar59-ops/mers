"""add_panel_id_to_volumetric_tier

Revision ID: 450178f1f7ae
Revises: 6dd723ee6d4f
Create Date: 2026-02-18 23:52:15.576986

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '450178f1f7ae'
down_revision: Union[str, None] = '6dd723ee6d4f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Remove old unique constraint on volume_limit_gb
    try:
        op.drop_constraint('volume_limit_gb', 'volumetric_pricing_tiers', type_='unique')
    except Exception:
        pass  # Constraint may not exist or have different name

    # Add panel_id column
    op.add_column(
        'volumetric_pricing_tiers',
        sa.Column('panel_id', sa.Integer(), sa.ForeignKey('panel_credentials.id', ondelete='CASCADE'), nullable=True)
    )

    # Assign existing tiers to panel 13 (economic panel)
    op.execute("UPDATE volumetric_pricing_tiers SET panel_id = 13")


def downgrade() -> None:
    op.drop_column('volumetric_pricing_tiers', 'panel_id')
    op.create_unique_constraint('volume_limit_gb', 'volumetric_pricing_tiers', ['volume_limit_gb'])