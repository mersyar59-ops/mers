"""add user_alerts table

Revision ID: 20250624_user_alerts
Revises: 4d3f959ae52c
Create Date: 2025-06-24
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import text

revision = '20250624_user_alerts'
down_revision = '4d3f959ae52c'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'user_alerts',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('telegram_id', sa.BigInteger(), nullable=False),
        sa.Column('panel_username', sa.String(255), nullable=False),
        sa.Column('panel_id', sa.Integer(), nullable=False),
        sa.Column('alert_type', sa.Enum(
            'volume_low', 'volume_critical', 'volume_finished',
            'time_low', 'time_critical', 'time_expired',
            name='alerttype'
        ), nullable=False),
        sa.Column('sent_at', sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column('value_at_alert', sa.String(50), nullable=True),
        sa.PrimaryKeyConstraint('id')
    )
    
    op.create_index('ix_user_alerts_telegram_id', 'user_alerts', ['telegram_id'])
    op.create_index(
        'ix_user_alerts_lookup',
        'user_alerts',
        ['telegram_id', 'panel_username', 'panel_id', 'alert_type']
    )


def downgrade():
    conn = op.get_bind()
    exists = conn.execute(text(
        "SELECT COUNT(*) FROM information_schema.tables "
        "WHERE table_schema=DATABASE() AND table_name='user_alerts'"
    )).scalar()

    if exists:
        op.drop_index('ix_user_alerts_lookup', table_name='user_alerts')
        op.drop_index('ix_user_alerts_telegram_id', table_name='user_alerts')
        op.drop_table('user_alerts')

 
