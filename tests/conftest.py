# tests/conftest.py

import pytest
import asyncio
import sys
from unittest.mock import AsyncMock, MagicMock


# ─────────────────────────────────────────────
# Windows event loop fix (must be before everything)
# ─────────────────────────────────────────────
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())


# ─────────────────────────────────────────────
# DB Engine: re-create on test loop
# ─────────────────────────────────────────────
@pytest.fixture(scope="session", autouse=True)
async def db_setup():
    """Re-create DB engine on the test event loop."""
    import database.engine as eng

    # Kill any engine created on a different loop
    eng._engine = None
    eng._async_session_maker = None

    # Now init on THIS loop
    await eng.init_db()
    yield
    await eng.close_db()


# ─────────────────────────────────────────────
# Clear panel cache between tests
# ─────────────────────────────────────────────
@pytest.fixture(autouse=True)
def clear_panel_cache():
    import database.crud.panel_credential as pc
    pc._panel_cache = None
    pc._cache_timestamp = 0
    yield


# ─────────────────────────────────────────────
# Mock Telegram Update & Context
# ─────────────────────────────────────────────
@pytest.fixture
def mock_session():
    session = AsyncMock()
    session.add = MagicMock()
    session.merge = MagicMock()
    session.execute = AsyncMock()
    session.commit = AsyncMock()
    session.rollback = AsyncMock()
    session.close = AsyncMock()
    session.get = AsyncMock()
    session.refresh = AsyncMock()
    return session


@pytest.fixture
def mock_db_session(mock_session):
    mock_cm = AsyncMock()
    mock_cm.__aenter__.return_value = mock_session
    mock_cm.__aexit__.return_value = None
    return mock_cm


@pytest.fixture
def mock_update():
    update = MagicMock()
    update.effective_user = MagicMock()
    update.effective_user.id = 123456789
    update.effective_user.first_name = "Test"
    update.effective_user.username = "testuser"
    update.effective_chat = MagicMock()
    update.effective_chat.id = 123456789
    update.message = MagicMock()
    update.message.reply_text = AsyncMock()
    update.callback_query = MagicMock()
    update.callback_query.answer = AsyncMock()
    update.callback_query.edit_message_text = AsyncMock()
    update.callback_query.message = MagicMock()
    update.callback_query.message.reply_text = AsyncMock()
    return update


@pytest.fixture
def mock_context():
    context = MagicMock()
    context.user_data = {}
    context.chat_data = {}
    context.bot_data = {}
    context.bot = MagicMock()
    context.bot.send_message = AsyncMock()
    return context