# tests/test_models.py

"""تست مدل‌های دیتابیس"""

import pytest
from decimal import Decimal
from database.models.panel_credential import PanelCredential, PanelType
from database.models.user import User
from database.models.admin import Admin

# ─────────────────────────────────────────────
# تست PanelType Enum
# ─────────────────────────────────────────────

class TestPanelTypeEnum:
    """تست Enum نوع پنل"""

    def test_all_panel_types_exist(self):
        """همه انواع پنل باید تعریف شده باشند"""
        # طبق بررسی دیتابیس، همه این‌ها وجود دارند
        expected = {"MARZBAN", "ALIREZA", "SANAEI", "MARZNESHIN", "PASARGUARD"}
        actual = {e.value for e in PanelType}
        assert actual == expected

    def test_enum_values_are_uppercase(self):
        """مقادیر Enum باید uppercase باشند"""
        for panel_type in PanelType:
            assert panel_type.value == panel_type.value.upper()

    def test_enum_is_string(self):
        """PanelType باید از str ارث‌بری کرده باشد"""
        assert issubclass(PanelType, str)

    def test_enum_access_by_name(self):
        """دسترسی به Enum با نام"""
        assert PanelType.MARZBAN.value == "MARZBAN"
        assert PanelType.PASARGUARD.value == "PASARGUARD"

# ─────────────────────────────────────────────
# تست PanelCredential Model
# ─────────────────────────────────────────────

class TestPanelCredentialModel:
    """تست مدل PanelCredential"""

    def test_table_name(self):
        """نام جدول باید درست باشد"""
        assert PanelCredential.__tablename__ == "panel_credentials"

    def test_required_columns_exist(self):
        """ستون‌های ضروری باید وجود داشته باشند"""
        columns = {c.name for c in PanelCredential.__table__.columns}
        
        # ✅ تایید شده با check_schema.py: نام ستون api_url است
        required = {"id", "name", "panel_type", "api_url", "username", "password"}
        assert required.issubset(columns)

    def test_optional_columns_exist(self):
        """ستون‌های اختیاری باید وجود داشته باشند"""
        columns = {c.name for c in PanelCredential.__table__.columns}
        optional = {"is_test_panel", "sub_port", "sub_path"}
        assert optional.issubset(columns)

    def test_id_is_primary_key(self):
        """id باید primary key باشد"""
        id_col = PanelCredential.__table__.c.id
        assert id_col.primary_key

    def test_name_is_unique(self):
        """name باید unique باشد"""
        name_col = PanelCredential.__table__.c.name
        assert name_col.unique

    def test_repr(self):
        """__repr__ باید درست کار کند"""
        panel = PanelCredential(
            id=1,
            name="test_panel",
            panel_type=PanelType.MARZBAN,
            api_url="https://test.com",
            username="admin",
            password="pass"
        )
        repr_str = repr(panel)
        assert "test_panel" in repr_str
        assert "MARZBAN" in repr_str

# ─────────────────────────────────────────────
# تست User Model
# ─────────────────────────────────────────────

class TestUserModel:
    """تست مدل User"""

    def test_table_name(self):
        """نام جدول باید درست باشد"""
        assert User.__tablename__ == "users"

    def test_primary_key_is_user_id(self):
        """user_id باید primary key باشد"""
        pk_col = User.__table__.c.user_id
        assert pk_col.primary_key

    def test_required_columns_exist(self):
        """ستون‌های ضروری باید وجود داشته باشند"""
        columns = {c.name for c in User.__table__.columns}
        required = {"user_id", "first_name", "is_admin", "join_date", "wallet_balance"}
        assert required.issubset(columns)

    def test_optional_columns_exist(self):
        """ستون‌های اختیاری باید وجود داشته باشند"""
        columns = {c.name for c in User.__table__.columns}
        optional = {"username", "admin_note", "last_activity", "test_accounts_received"}
        assert optional.issubset(columns)

    def test_wallet_balance_default(self):
        """wallet_balance باید در تعریف ستون، پیش‌فرض 0 داشته باشد"""
        # بررسی متادیتا به جای نمونه کلاس
        default_val = User.__table__.c.wallet_balance.default.arg
        assert default_val == Decimal("0.00")

    def test_is_admin_default(self):
        """is_admin باید در تعریف ستون، پیش‌فرض False داشته باشد"""
        # بررسی متادیتا به جای نمونه کلاس
        default_val = User.__table__.c.is_admin.default.arg
        assert default_val is False

    def test_repr(self):
        """__repr__ باید درست کار کند"""
        user = User(user_id=123456, first_name="Ali", username="ali123")
        repr_str = repr(user)
        assert "123456" in repr_str
        assert "ali123" in repr_str
