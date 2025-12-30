"""fix_discount_type_to_uppercase

Revision ID: d23f434c3d99
Revises: 1353c0b37bf4
Create Date: 2025-12-30 22:14:09.002693

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd23f434c3d99'
down_revision: Union[str, None] = '1353c0b37bf4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Fix existing data: convert lowercase to uppercase
    op.execute("UPDATE discount_codes SET discount_type = 'PERCENT' WHERE discount_type = 'percent'")
    op.execute("UPDATE discount_codes SET discount_type = 'FIXED' WHERE discount_type = 'fixed'")
    
    # Alter enum to use uppercase values
    op.execute("ALTER TABLE discount_codes MODIFY COLUMN discount_type ENUM('PERCENT', 'FIXED') NOT NULL")


def downgrade() -> None:
    # Revert to lowercase
    op.execute("UPDATE discount_codes SET discount_type = 'percent' WHERE discount_type = 'PERCENT'")
    op.execute("UPDATE discount_codes SET discount_type = 'fixed' WHERE discount_type = 'FIXED'")
    
    op.execute("ALTER TABLE discount_codes MODIFY COLUMN discount_type ENUM('percent', 'fixed') NOT NULL")