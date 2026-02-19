# tests/test_auth.py

import pytest
from unittest.mock import AsyncMock, patch, MagicMock
from shared.auth import is_admin, check_user_blocked


# ─────────────────────────────────────────────
# Test: is_admin
# ─────────────────────────────────────────────
class TestIsAdmin:

    @pytest.mark.asyncio(loop_scope="session")
    async def test_super_admin(self):
        """Super admin (in .env) → True."""
        with patch("shared.auth.config") as mock_config, \
             patch("shared.auth.is_support_admin", new_callable=AsyncMock) as mock_support:
            mock_config.AUTHORIZED_USER_IDS = [111, 222]
            result = await is_admin(111)
            assert result == True
            mock_support.assert_not_called()

    @pytest.mark.asyncio(loop_scope="session")
    async def test_support_admin(self):
        """Support admin (in DB) → True."""
        with patch("shared.auth.config") as mock_config, \
             patch("shared.auth.is_support_admin", new_callable=AsyncMock, return_value=True):
            mock_config.AUTHORIZED_USER_IDS = [111, 222]
            result = await is_admin(333)
            assert result == True

    @pytest.mark.asyncio(loop_scope="session")
    async def test_normal_user(self):
        """Normal user (not in .env, not in DB) → False."""
        with patch("shared.auth.config") as mock_config, \
             patch("shared.auth.is_support_admin", new_callable=AsyncMock, return_value=False):
            mock_config.AUTHORIZED_USER_IDS = [111, 222]
            result = await is_admin(999)
            assert result == False

    @pytest.mark.asyncio(loop_scope="session")
    async def test_db_error_falls_back_to_false(self):
        """DB error when checking support admin → False."""
        with patch("shared.auth.config") as mock_config, \
             patch("shared.auth.is_support_admin", new_callable=AsyncMock, side_effect=Exception("DB error")):
            mock_config.AUTHORIZED_USER_IDS = [111, 222]
            result = await is_admin(333)
            assert result == False


# ─────────────────────────────────────────────
# Test: check_user_blocked
# ─────────────────────────────────────────────
class TestCheckUserBlocked:

    @pytest.mark.asyncio(loop_scope="session")
    async def test_user_blocked(self):
        """Blocked user → True."""
        with patch("database.crud.user.is_user_blocked", new_callable=AsyncMock, return_value=True):
            result = await check_user_blocked(123)
            assert result == True

    @pytest.mark.asyncio(loop_scope="session")
    async def test_user_not_blocked(self):
        """Not blocked user → False."""
        with patch("database.crud.user.is_user_blocked", new_callable=AsyncMock, return_value=False):
            result = await check_user_blocked(123)
            assert result == False

    @pytest.mark.asyncio(loop_scope="session")
    async def test_db_error_returns_false(self):
        """DB error → False (safe default)."""
        with patch("database.crud.user.is_user_blocked", new_callable=AsyncMock, side_effect=Exception("DB error")):
            result = await check_user_blocked(123)
            assert result == False

# ─────────────────────────────────────────────
# Test: admin_only decorator
# ─────────────────────────────────────────────
class TestAdminOnlyDecorator:

    @pytest.mark.asyncio(loop_scope="session")
    async def test_admin_allowed(self):
        """Admin user → function executes."""
        from shared.auth import admin_only

        @admin_only
        async def dummy_func(update, context):
            return "executed"

        mock_update = MagicMock()
        mock_update.effective_user = MagicMock()
        mock_update.effective_user.id = 111
        mock_context = MagicMock()

        with patch("shared.auth.is_admin", new_callable=AsyncMock, return_value=True):
            result = await dummy_func(mock_update, mock_context)
            assert result == "executed"

    @pytest.mark.asyncio(loop_scope="session")
    async def test_non_admin_blocked_message(self):
        """Non-admin with message → reply_text called."""
        from shared.auth import admin_only

        @admin_only
        async def dummy_func(update, context):
            return "executed"

        mock_update = MagicMock()
        mock_update.effective_user = MagicMock()
        mock_update.effective_user.id = 999
        mock_update.message = MagicMock()
        mock_update.message.reply_text = AsyncMock()
        mock_update.callback_query = None
        mock_context = MagicMock()

        with patch("shared.auth.is_admin", new_callable=AsyncMock, return_value=False):
            result = await dummy_func(mock_update, mock_context)
            assert result is None
            mock_update.message.reply_text.assert_called_once()

    @pytest.mark.asyncio(loop_scope="session")
    async def test_non_admin_blocked_callback(self):
        """Non-admin with callback → answer called."""
        from shared.auth import admin_only

        @admin_only
        async def dummy_func(update, context):
            return "executed"

        mock_update = MagicMock()
        mock_update.effective_user = MagicMock()
        mock_update.effective_user.id = 999
        mock_update.message = None
        mock_update.callback_query = MagicMock()
        mock_update.callback_query.answer = AsyncMock()
        mock_context = MagicMock()

        with patch("shared.auth.is_admin", new_callable=AsyncMock, return_value=False):
            result = await dummy_func(mock_update, mock_context)
            assert result is None
            mock_update.callback_query.answer.assert_called_once()


# ─────────────────────────────────────────────
# Test: block_check decorator
# ─────────────────────────────────────────────
class TestBlockCheckDecorator:

    @pytest.mark.asyncio(loop_scope="session")
    async def test_admin_bypasses_block(self):
        """Admin is never blocked."""
        from shared.auth import block_check

        @block_check
        async def dummy_func(update, context):
            return "executed"

        mock_update = MagicMock()
        mock_update.effective_user = MagicMock()
        mock_update.effective_user.id = 111
        mock_context = MagicMock()

        with patch("shared.auth.is_admin", new_callable=AsyncMock, return_value=True):
            result = await dummy_func(mock_update, mock_context)
            assert result == "executed"

    @pytest.mark.asyncio(loop_scope="session")
    async def test_blocked_user_rejected(self):
        """Blocked user → reply_text with blocked message."""
        from shared.auth import block_check

        @block_check
        async def dummy_func(update, context):
            return "executed"

        mock_update = MagicMock()
        mock_update.effective_user = MagicMock()
        mock_update.effective_user.id = 999
        mock_update.message = MagicMock()
        mock_update.message.reply_text = AsyncMock()
        mock_update.callback_query = None
        mock_context = MagicMock()

        with patch("shared.auth.is_admin", new_callable=AsyncMock, return_value=False), \
             patch("shared.auth.check_user_blocked", new_callable=AsyncMock, return_value=True):
            result = await dummy_func(mock_update, mock_context)
            assert result is None
            mock_update.message.reply_text.assert_called_once()

    @pytest.mark.asyncio(loop_scope="session")
    async def test_normal_user_allowed(self):
        """Normal non-blocked user → function executes."""
        from shared.auth import block_check

        @block_check
        async def dummy_func(update, context):
            return "executed"

        mock_update = MagicMock()
        mock_update.effective_user = MagicMock()
        mock_update.effective_user.id = 999
        mock_context = MagicMock()

        with patch("shared.auth.is_admin", new_callable=AsyncMock, return_value=False), \
             patch("shared.auth.check_user_blocked", new_callable=AsyncMock, return_value=False):
            result = await dummy_func(mock_update, mock_context)
            assert result == "executed"