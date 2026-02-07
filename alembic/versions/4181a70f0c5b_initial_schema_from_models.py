"""initial_schema_from_models

Revision ID: 4181a70f0c5b
Revises: 1f404c4b9838
Create Date: 2026-02-05 06:30:13.028612

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql

# revision identifiers, used by Alembic.
revision: str = '4181a70f0c5b'
down_revision: Union[str, None] = '1f404c4b9838'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)

    def has_table(name: str) -> bool:
        return insp.has_table(name)

    def has_column(table: str, col: str) -> bool:
        return any(c["name"] == col for c in insp.get_columns(table))

    # ### tables ###
    if not has_table("admin_daily_notes"):
        op.create_table(
            "admin_daily_notes",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("title", sa.String(length=255), nullable=False),
            sa.Column("text", sa.Text(), nullable=True),
            sa.Column("created_at", sa.TIMESTAMP(), server_default=sa.text("now()"), nullable=False),
            sa.PrimaryKeyConstraint("id"),
        )

    if not has_table("admins"):
        op.create_table(
            "admins",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("user_id", sa.BigInteger(), nullable=False),
            sa.Column("username", sa.String(length=100), nullable=True),
            sa.Column("promoted_by", sa.String(length=100), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=True),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("user_id"),
        )

    if not has_table("bot_managed_users"):
        op.create_table(
            "bot_managed_users",
            sa.Column("marzban_username", sa.String(length=255), nullable=False),
            sa.Column("created_by_admin_id", sa.BigInteger(), nullable=True),
            sa.PrimaryKeyConstraint("marzban_username"),
        )

    if not has_table("bot_settings"):
        op.create_table(
            "bot_settings",
            sa.Column("setting_key", sa.String(length=255), nullable=False),
            sa.Column("setting_value", sa.Text(), nullable=True),
            sa.PrimaryKeyConstraint("setting_key"),
        )

    if not has_table("discount_codes"):
        op.create_table(
            "discount_codes",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("code", sa.String(length=50), nullable=False),
            sa.Column("discount_type", sa.Enum("PERCENT", "FIXED", name="discounttype"), nullable=False),
            sa.Column("discount_value", sa.Integer(), nullable=False),
            sa.Column("max_uses", sa.Integer(), nullable=True),
            sa.Column("used_count", sa.Integer(), nullable=False),
            sa.Column("expires_at", sa.DateTime(), nullable=True),
            sa.Column("specific_user_id", sa.BigInteger(), nullable=True),
            sa.Column("is_active", sa.Boolean(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("code"),
        )

    if not has_table("duration_pricing_tiers"):
        op.create_table(
            "duration_pricing_tiers",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("tier_name", sa.String(length=100), nullable=False),
            sa.Column("day_limit", sa.Integer(), nullable=False),
            sa.Column("price_per_day", sa.Integer(), nullable=False),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("day_limit"),
        )

    if not has_table("financial_settings"):
        op.create_table(
            "financial_settings",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("card_number", sa.String(length=255), nullable=True),
            sa.Column("card_holder", sa.String(length=255), nullable=True),
            sa.Column("price_per_gb", sa.Integer(), nullable=True),
            sa.Column("price_per_day", sa.Integer(), nullable=True),
            sa.Column("base_daily_price", sa.Integer(), nullable=True),
            sa.PrimaryKeyConstraint("id"),
        )

    if not has_table("guides"):
        op.create_table(
            "guides",
            sa.Column("guide_key", sa.String(length=50), nullable=False),
            sa.Column("title", sa.String(length=100), nullable=False),
            sa.Column("content", sa.Text(), nullable=True),
            sa.Column("photo_file_id", sa.Text(), nullable=True),
            sa.Column("buttons", sa.JSON(), nullable=True),
            sa.PrimaryKeyConstraint("guide_key"),
        )

    if not has_table("non_renewal_users"):
        op.create_table(
            "non_renewal_users",
            sa.Column("marzban_username", sa.String(length=255), nullable=False),
            sa.PrimaryKeyConstraint("marzban_username"),
        )

    if not has_table("preset_plans"):
        op.create_table(
            "preset_plans",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("name", sa.String(length=100), nullable=False),
            sa.Column("volume_gb", sa.Integer(), nullable=False),
            sa.Column("duration_days", sa.Integer(), nullable=False),
            sa.Column("price", sa.Integer(), nullable=False),
            sa.Column("is_active", sa.Boolean(), nullable=False),
            sa.Column("display_order", sa.Integer(), nullable=False),
            sa.PrimaryKeyConstraint("id"),
        )

    if not has_table("unlimited_plans"):
        op.create_table(
            "unlimited_plans",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("plan_name", sa.String(length=100), nullable=False),
            sa.Column("price", sa.Integer(), nullable=False),
            sa.Column("max_ips", sa.Integer(), nullable=False),
            sa.Column("duration_days", sa.Integer(), nullable=False),
            sa.Column("is_active", sa.Boolean(), nullable=False),
            sa.Column("sort_order", sa.Integer(), nullable=False),
            sa.PrimaryKeyConstraint("id"),
        )

    if not has_table("user_alerts"):
        op.create_table(
            "user_alerts",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("telegram_id", sa.BigInteger(), nullable=False),
            sa.Column("panel_username", sa.String(length=255), nullable=False),
            sa.Column("panel_id", sa.Integer(), nullable=False),
            sa.Column(
                "alert_type",
                sa.Enum(
                    "VOLUME_LOW",
                    "VOLUME_CRITICAL",
                    "VOLUME_FINISHED",
                    "TIME_LOW",
                    "TIME_CRITICAL",
                    "TIME_EXPIRED",
                    name="alerttype",
                ),
                nullable=False,
            ),
            sa.Column("sent_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
            sa.Column("value_at_alert", sa.String(length=50), nullable=True),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_user_alerts_lookup", "user_alerts", ["telegram_id", "panel_username", "panel_id", "alert_type"], unique=False)
        op.create_index(op.f("ix_user_alerts_telegram_id"), "user_alerts", ["telegram_id"], unique=False)

    if not has_table("user_notes"):
        op.create_table(
            "user_notes",
            sa.Column("username", sa.String(length=255), nullable=False),
            sa.Column("note", sa.Text(), nullable=True),
            sa.Column("subscription_duration", sa.Integer(), nullable=True),
            sa.Column("subscription_data_limit_gb", sa.Integer(), nullable=True),
            sa.Column("subscription_price", sa.Integer(), nullable=True),
            sa.Column("is_test_account", sa.Boolean(), nullable=False),
            sa.PrimaryKeyConstraint("username"),
        )

    if not has_table("users"):
        op.create_table(
            "users",
            sa.Column("user_id", sa.BigInteger(), nullable=False),
            sa.Column("first_name", sa.String(length=255), nullable=False),
            sa.Column("username", sa.String(length=255), nullable=True),
            sa.Column("is_admin", sa.Boolean(), nullable=False),
            sa.Column("join_date", sa.TIMESTAMP(), server_default=sa.text("now()"), nullable=False),
            sa.Column("wallet_balance", sa.DECIMAL(precision=15, scale=2), nullable=False),
            sa.Column("test_accounts_received", sa.Integer(), nullable=False),
            sa.Column("welcome_gifts_received", sa.Integer(), nullable=False),
            sa.Column("discount_codes_used", sa.Integer(), nullable=False),
            sa.Column("admin_note", sa.Text(), nullable=True),
            sa.Column("last_activity", sa.TIMESTAMP(), nullable=True),
            sa.Column("is_blocked", sa.Boolean(), nullable=False),
            sa.PrimaryKeyConstraint("user_id"),
        )

    if not has_table("volumetric_pricing_tiers"):
        op.create_table(
            "volumetric_pricing_tiers",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("tier_name", sa.String(length=100), nullable=False),
            sa.Column("volume_limit_gb", sa.Integer(), nullable=False),
            sa.Column("price_per_gb", sa.Integer(), nullable=False),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("volume_limit_gb"),
        )

    if not has_table("broadcasts"):
        op.create_table(
            "broadcasts",
            sa.Column("broadcast_id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("admin_id", sa.BigInteger(), nullable=False),
            sa.Column("message_content", sa.JSON(), nullable=False),
            sa.Column("sent_at", sa.TIMESTAMP(), server_default=sa.text("now()"), nullable=False),
            sa.Column("success_count", sa.Integer(), nullable=False),
            sa.Column("failure_count", sa.Integer(), nullable=False),
            sa.ForeignKeyConstraint(["admin_id"], ["users.user_id"]),
            sa.PrimaryKeyConstraint("broadcast_id"),
        )

    if not has_table("marzban_telegram_links"):
        op.create_table(
            "marzban_telegram_links",
            sa.Column("marzban_username", sa.String(length=255), nullable=False),
            sa.Column("panel_id", sa.Integer(), nullable=False),
            sa.Column("telegram_user_id", sa.BigInteger(), nullable=False),
            sa.Column("auto_renew", sa.Boolean(), nullable=False),
            sa.ForeignKeyConstraint(["panel_id"], ["panel_credentials.id"]),
            sa.ForeignKeyConstraint(["telegram_user_id"], ["users.user_id"]),
            sa.PrimaryKeyConstraint("marzban_username"),
        )
        op.create_index(op.f("ix_marzban_telegram_links_telegram_user_id"), "marzban_telegram_links", ["telegram_user_id"], unique=False)

    if not has_table("pending_invoices"):
        op.create_table(
            "pending_invoices",
            sa.Column("invoice_id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("user_id", sa.BigInteger(), nullable=False),
            sa.Column("plan_details", sa.JSON(), nullable=False),
            sa.Column("price", sa.Integer(), nullable=False),
            sa.Column("from_wallet_amount", sa.Integer(), server_default="0", nullable=False),
            sa.Column("status", sa.String(length=20), nullable=False),
            sa.Column("created_at", sa.TIMESTAMP(), server_default=sa.text("now()"), nullable=False),
            sa.ForeignKeyConstraint(["user_id"], ["users.user_id"]),
            sa.PrimaryKeyConstraint("invoice_id"),
        )
        op.create_index(op.f("ix_pending_invoices_user_id"), "pending_invoices", ["user_id"], unique=False)

    if not has_table("template_config"):
        op.create_table(
            "template_config",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("panel_id", sa.Integer(), nullable=False),
            sa.Column("template_username", sa.String(length=255), nullable=False),
            sa.Column("proxies", sa.JSON(), nullable=True),
            sa.Column("inbounds", sa.JSON(), nullable=True),
            sa.Column("xui_inbound_id", sa.Integer(), nullable=True),
            sa.ForeignKeyConstraint(["panel_id"], ["panel_credentials.id"]),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("panel_id"),
        )

    # ### panel_credentials columns ###
    if has_table("panel_credentials"):
        if not has_column("panel_credentials", "sub_port"):
            op.add_column("panel_credentials", sa.Column("sub_port", sa.Integer(), nullable=True))
        if not has_column("panel_credentials", "sub_path"):
            op.add_column("panel_credentials", sa.Column("sub_path", sa.String(length=100), nullable=True))
        if not has_column("panel_credentials", "sub_domain"):
            op.add_column("panel_credentials", sa.Column("sub_domain", sa.String(length=255), nullable=True))
        if not has_column("panel_credentials", "is_visible"):
            op.add_column("panel_credentials", sa.Column("is_visible", sa.Boolean(), server_default="1", nullable=False))

        op.alter_column("panel_credentials", "name", existing_type=mysql.VARCHAR(length=100), nullable=False)

        op.alter_column(
            "panel_credentials",
            "panel_type",
            existing_type=mysql.ENUM("MARZBAN", "XUI", "SANAEI", "PASARGUARD"),
            type_=sa.Enum("MARZBAN", "ALIREZA", "SANAEI", "MARZNESHIN", "PASARGUARD", name="paneltype", native_enum=False),
            nullable=False,
        )


def downgrade() -> None:
    # ### commands auto generated by Alembic - please adjust! ###
    op.alter_column('panel_credentials', 'panel_type',
               existing_type=sa.Enum('MARZBAN', 'ALIREZA', 'SANAEI', 'MARZNESHIN', 'PASARGUARD', name='paneltype', native_enum=False),
               type_=mysql.ENUM('MARZBAN', 'XUI', 'SANAEI', 'PASARGUARD'),
               nullable=True)
    op.alter_column('panel_credentials', 'name',
               existing_type=mysql.VARCHAR(length=100),
               nullable=True)
    op.drop_column('panel_credentials', 'is_visible')
    op.drop_column('panel_credentials', 'sub_domain')
    op.drop_column('panel_credentials', 'sub_path')
    op.drop_column('panel_credentials', 'sub_port')
    op.drop_table('template_config')
    op.drop_index(op.f('ix_pending_invoices_user_id'), table_name='pending_invoices')
    op.drop_table('pending_invoices')
    op.drop_index(op.f('ix_marzban_telegram_links_telegram_user_id'), table_name='marzban_telegram_links')
    op.drop_table('marzban_telegram_links')
    op.drop_table('broadcasts')
    op.drop_table('volumetric_pricing_tiers')
    op.drop_table('users')
    op.drop_table('user_notes')
    op.drop_index(op.f('ix_user_alerts_telegram_id'), table_name='user_alerts')
    op.drop_index('ix_user_alerts_lookup', table_name='user_alerts')
    op.drop_table('user_alerts')
    op.drop_table('unlimited_plans')
    op.drop_table('preset_plans')
    op.drop_table('non_renewal_users')
    op.drop_table('guides')
    op.drop_table('financial_settings')
    op.drop_table('duration_pricing_tiers')
    op.drop_table('discount_codes')
    op.drop_table('bot_settings')
    op.drop_table('bot_managed_users')
    op.drop_table('admins')
    op.drop_table('admin_daily_notes')
    # ### end Alembic commands ###
