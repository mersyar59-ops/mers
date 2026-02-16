# tests/test_crud.py

import pytest
from unittest.mock import MagicMock, AsyncMock, patch, ANY
from decimal import Decimal

# ایمپورت ماژول‌های CRUD
from database.crud import user as user_crud
from database.crud import panel_credential as panel_crud
from database.models.user import User
from database.models.panel_credential import PanelCredential, PanelType



# ─────────────────────────────────────────────
# تست‌های User CRUD
# ─────────────────────────────────────────────

@pytest.mark.asyncio
async def test_add_new_user(mock_db_session, mock_session):
    """تست افزودن کاربر جدید (باید True برگرداند)"""
    tg_user = MagicMock()
    tg_user.id = 12345
    tg_user.first_name = "NewUser"
    tg_user.username = "new_user"

    # شبیه‌سازی: کاربر در دیتابیس نیست
    mock_session.get.return_value = None

    with patch("database.crud.user.get_session", return_value=mock_db_session):
        result = await user_crud.add_or_update_user(tg_user)

    # نتیجه باید True باشد (کاربر جدید)
    assert result is True
    
    # باید session.add صدا زده شود
    mock_session.add.assert_called_once()
    mock_session.commit.assert_called_once()
    
    # بررسی اینکه آبجکت درستی به add پاس داده شده
    args, _ = mock_session.add.call_args
    added_user = args[0]
    assert isinstance(added_user, User)
    assert added_user.user_id == 12345

@pytest.mark.asyncio
async def test_update_existing_user(mock_db_session, mock_session):
    """تست آپدیت کاربر موجود (باید False برگرداند)"""
    tg_user = MagicMock()
    tg_user.id = 67890
    tg_user.first_name = "UpdatedName"
    tg_user.username = "updated_user"

    # شبیه‌سازی: کاربر در دیتابیس هست
    existing_user = User(user_id=67890, first_name="OldName", username="old_user")
    mock_session.get.return_value = existing_user

    with patch("database.crud.user.get_session", return_value=mock_db_session):
        result = await user_crud.add_or_update_user(tg_user)

    # نتیجه باید False باشد (کاربر جدید نیست)
    assert result is False
    
    # باید session.add صدا زده شود (طبق سورس کد شما، حتی در آپدیت هم add صدا زده می‌شود)
    mock_session.add.assert_called_once_with(existing_user)
    mock_session.commit.assert_called_once()
    
    # بررسی تغییر مقادیر
    assert existing_user.first_name == "UpdatedName"
    assert existing_user.username == "updated_user"

@pytest.mark.asyncio
async def test_get_user_by_id(mock_db_session, mock_session):
    """تست دریافت کاربر با ID"""
    user_id = 12345
    expected_user = User(user_id=user_id, first_name="Existing")

    # تنظیم Mock برای session.get
    mock_session.get.return_value = expected_user
    
    # تنظیم Mock برای execute (جهت احتیاط، اگر کد عوض شد)
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = expected_user
    mock_session.execute.return_value = mock_result

    with patch("database.crud.user.get_session", return_value=mock_db_session):
        user = await user_crud.get_user_by_id(user_id)

    assert user == expected_user

@pytest.mark.asyncio
async def test_increase_wallet_balance(mock_db_session, mock_session):
    """تست افزایش موجودی کیف پول"""
    user_id = 12345
    amount = 50000

    current_user = User(user_id=user_id, wallet_balance=Decimal("10000"))
    mock_session.get.return_value = current_user
    
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = current_user
    mock_session.execute.return_value = mock_result

    with patch("database.crud.user.get_session", return_value=mock_db_session):
        new_balance = await user_crud.increase_wallet_balance(user_id, amount)

    assert new_balance == Decimal("60000")
    assert current_user.wallet_balance == Decimal("60000")
    mock_session.commit.assert_called_once()

# ─────────────────────────────────────────────
# تست‌های Panel Credential CRUD
# ─────────────────────────────────────────────

@pytest.mark.asyncio
async def test_add_panel(mock_db_session, mock_session):
    """تست افزودن پنل جدید"""
    panel_data = {
        "name": "New Panel",
        "panel_type": PanelType.MARZBAN,
        "api_url": "https://example.com",  # ✅ نام ستون صحیح طبق دیتابیس
        "username": "admin",
        "password": "123"
    }

    with patch("database.crud.panel_credential.get_session", return_value=mock_db_session):
        new_panel = await panel_crud.add_panel(panel_data)

    assert new_panel is not None
    assert new_panel.name == "New Panel"
    assert new_panel.api_url == "https://example.com"
    
    mock_session.add.assert_called_once()
    mock_session.commit.assert_called_once()

@pytest.mark.asyncio
async def test_get_all_panels(mock_db_session, mock_session):
    """تست دریافت لیست پنل‌ها"""
    fake_panels = [
        PanelCredential(id=1, name="P1", api_url="http://p1.com"),
        PanelCredential(id=2, name="P2", api_url="http://p2.com")
    ]
    
    mock_result = MagicMock()
    mock_result.scalars.return_value.all.return_value = fake_panels
    mock_session.execute.return_value = mock_result

    with patch("database.crud.panel_credential.get_session", return_value=mock_db_session):
        panels = await panel_crud.get_all_panels()

    assert len(panels) == 2
    assert panels[0].name == "P1"
