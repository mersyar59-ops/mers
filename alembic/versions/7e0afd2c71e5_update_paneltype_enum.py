"""update_paneltype_enum

Revision ID: 7e0afd2c71e5
Revises: 2dabcde58c4f
Create Date: 2025-12-10

"""
from alembic import op

revision = '7e0afd2c71e5'
down_revision = '2dabcde58c4f'
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE panel_credentials 
        MODIFY COLUMN panel_type ENUM('MARZBAN', 'ALIREZA', 'SANAEI', 'MARZNESHIN', 'PASARGUARD') 
        NOT NULL
    """)


def downgrade():
    op.execute("""
        ALTER TABLE panel_credentials 
        MODIFY COLUMN panel_type ENUM('MARZBAN', 'X-UI', 'MARZNESHIN', 'PASARGUARD') 
        NOT NULL
    """)
