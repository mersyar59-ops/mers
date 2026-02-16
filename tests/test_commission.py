# tests/test_commission.py

import pytest
from database.crud.admin import (
    add_admin, get_admin_by_user_id,
    update_admin_commission, remove_admin,
)

TEST_USER_ID = 999999


@pytest.mark.asyncio(loop_scope="session")
async def test_add_admin():
    """Test adding a new admin"""
    await remove_admin(TEST_USER_ID)

    result = await add_admin(TEST_USER_ID, "test_user", "System", "Test", 20)
    assert result == True

    admin = await get_admin_by_user_id(TEST_USER_ID)
    assert admin is not None
    assert admin.commission_rate == 20


@pytest.mark.asyncio(loop_scope="session")
async def test_commission_rate():
    """Test updating commission rate"""
    admin = await get_admin_by_user_id(TEST_USER_ID)
    if not admin:
        await add_admin(TEST_USER_ID, "test_user", "System", "Test", 20)

    result = await update_admin_commission(TEST_USER_ID, 30)
    assert result == True

    admin = await get_admin_by_user_id(TEST_USER_ID)
    assert admin is not None
    assert admin.commission_rate == 30

    await remove_admin(TEST_USER_ID)

# ─────────────────────────────────────────────
# Test: Commission Calculation Logic
# ─────────────────────────────────────────────
from unittest.mock import AsyncMock, patch, MagicMock


def make_invoice(price, username="test_user", user_id=111):
    """Build a fake invoice object."""
    invoice = MagicMock()
    invoice.price = price
    invoice.invoice_id = 1001
    invoice.user_id = user_id
    invoice.plan_details = {"username": username}
    return invoice


# ─────────────────────────────────────────────
# Test: Commission Calculation Logic
# ─────────────────────────────────────────────
from unittest.mock import AsyncMock, patch, MagicMock


def make_invoice(price, username="test_user", user_id=111):
    """Build a fake invoice object."""
    invoice = MagicMock()
    invoice.price = price
    invoice.invoice_id = 1001
    invoice.user_id = user_id
    invoice.plan_details = {"username": username}
    return invoice


@pytest.mark.asyncio(loop_scope="session")
async def test_commission_20_percent():
    """20% commission on 100,000 → admin gets 20,000."""
    invoice = make_invoice(price=100000, username="buyer1", user_id=111)
    mock_context = MagicMock()
    mock_context.bot.send_message = AsyncMock()

    with patch("database.crud.bot_managed_user.get_owner_of_user",
               new_callable=AsyncMock, return_value=222), \
         patch("database.crud.admin.get_admin_by_user_id",
               new_callable=AsyncMock) as mock_admin, \
         patch("database.crud.user.increase_wallet_balance",
               new_callable=AsyncMock) as mock_wallet, \
         patch("config.config") as mock_config:

        mock_config.AUTHORIZED_USER_IDS = [999]
        admin_obj = MagicMock()
        admin_obj.commission_rate = 20
        mock_admin.return_value = admin_obj

        from modules.payment.actions.approval import _process_commission
        await _process_commission(mock_context, invoice)

        mock_wallet.assert_called_once()
        amount = mock_wallet.call_args[0][1]
        assert int(amount) == 20000


@pytest.mark.asyncio(loop_scope="session")
async def test_commission_zero_percent():
    """0% commission → no wallet update."""
    invoice = make_invoice(price=100000, username="buyer1", user_id=111)
    mock_context = MagicMock()

    with patch("database.crud.bot_managed_user.get_owner_of_user",
               new_callable=AsyncMock, return_value=222), \
         patch("database.crud.admin.get_admin_by_user_id",
               new_callable=AsyncMock) as mock_admin, \
         patch("database.crud.user.increase_wallet_balance",
               new_callable=AsyncMock) as mock_wallet, \
         patch("config.config") as mock_config:

        mock_config.AUTHORIZED_USER_IDS = [999]
        admin_obj = MagicMock()
        admin_obj.commission_rate = 0
        mock_admin.return_value = admin_obj

        from modules.payment.actions.approval import _process_commission
        await _process_commission(mock_context, invoice)

        mock_wallet.assert_not_called()


@pytest.mark.asyncio(loop_scope="session")
async def test_commission_skip_super_admin():
    """Super admin should not receive commission."""
    invoice = make_invoice(price=100000, username="buyer1", user_id=111)
    mock_context = MagicMock()

    with patch("database.crud.bot_managed_user.get_owner_of_user",
               new_callable=AsyncMock, return_value=222), \
         patch("database.crud.user.increase_wallet_balance",
               new_callable=AsyncMock) as mock_wallet, \
         patch("config.config") as mock_config:

        mock_config.AUTHORIZED_USER_IDS = [222]

        from modules.payment.actions.approval import _process_commission
        await _process_commission(mock_context, invoice)

        mock_wallet.assert_not_called()


@pytest.mark.asyncio(loop_scope="session")
async def test_commission_skip_self_purchase():
    """Admin buying for themselves → no commission."""
    invoice = make_invoice(price=100000, username="buyer1", user_id=222)
    mock_context = MagicMock()

    with patch("database.crud.bot_managed_user.get_owner_of_user",
               new_callable=AsyncMock, return_value=222), \
         patch("database.crud.user.increase_wallet_balance",
               new_callable=AsyncMock) as mock_wallet, \
         patch("config.config") as mock_config:

        mock_config.AUTHORIZED_USER_IDS = [999]

        from modules.payment.actions.approval import _process_commission
        await _process_commission(mock_context, invoice)

        mock_wallet.assert_not_called()


@pytest.mark.asyncio(loop_scope="session")
async def test_commission_no_username():
    """No username in invoice → skip."""
    invoice = make_invoice(price=100000, username=None, user_id=111)
    mock_context = MagicMock()

    with patch("database.crud.bot_managed_user.get_owner_of_user",
               new_callable=AsyncMock) as mock_owner, \
         patch("database.crud.user.increase_wallet_balance",
               new_callable=AsyncMock) as mock_wallet:

        from modules.payment.actions.approval import _process_commission
        await _process_commission(mock_context, invoice)

        mock_owner.assert_not_called()
        mock_wallet.assert_not_called()

@pytest.mark.asyncio(loop_scope="session")
async def test_commission_no_username():
    """No username in invoice → skip."""
    invoice = make_invoice(price=100000, username=None, user_id=111)
    mock_context = MagicMock()

    with patch("modules.payment.actions.approval.crud_bot_managed_user.get_owner_of_user",
               new_callable=AsyncMock) as mock_owner, \
         patch("modules.payment.actions.approval.crud_user.increase_wallet_balance",
               new_callable=AsyncMock) as mock_wallet:

        from modules.payment.actions.approval import _process_commission
        await _process_commission(mock_context, invoice)

        mock_owner.assert_not_called()
        mock_wallet.assert_not_called()