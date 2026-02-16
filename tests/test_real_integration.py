# FILE: tests/test_real_integration.py
"""
Real integration tests with live panels.
⚠️ Requires active panel connection.
"""

import pytest
from database.crud import panel_credential as crud_panel
from database.crud import template_config as crud_template
from core.panel_api.pasarguard import PasarGuardPanel
from core.panel_api.xui import XUIPanel
from core.panel_api.marzban import MarzbanPanel
from database.models.panel_credential import PanelType


# ─────────────────────────────────────────────
# Helper: get API object for panel
# ─────────────────────────────────────────────
async def get_api_for_panel(panel):
    """Build API object for a panel."""
    credentials = {
        'api_url': panel.api_url,
        'username': panel.username,
        'password': panel.password,
        'sub_port': getattr(panel, 'sub_port', None),
        'sub_path': getattr(panel, 'sub_path', None),
    }

    ptype = panel.panel_type.value.upper()

    if ptype == "MARZBAN":
        return MarzbanPanel(credentials)
    elif ptype == "PASARGUARD":
        return PasarGuardPanel(credentials)
    elif ptype in ["ALIREZA", "SANAEI", "XUI"]:
        return XUIPanel(credentials)

    return None


def get_panel_type(panel):
    """Safely get panel type string."""
    if panel.panel_type is None:
        return None
    return panel.panel_type.value.upper()


# ─────────────────────────────────────────────
# Test: Panel Connection
# ─────────────────────────────────────────────
@pytest.mark.asyncio(loop_scope="session")
async def test_all_panels_are_accessible():
    """All panels should be connectable."""
    import database.engine as eng
    await eng._engine.dispose()
    eng._engine = None
    eng._async_session_maker = None
    await eng.init_db()

    panels = await crud_panel.get_all_panels()
    assert len(panels) > 0, "No panels in database!"

    for panel in panels:
        ptype = get_panel_type(panel)
        assert ptype is not None, f"Panel {panel.name} has no panel_type!"

        api = await get_api_for_panel(panel)
        assert api is not None, f"Cannot build API for {panel.name}"

        if ptype == "MARZBAN":
            token = await api._get_token()
            assert token is not None, f"❌ Panel {panel.name}: token failed"

        elif ptype == "PASARGUARD":
            token = await api._get_token()
            assert token is not None, f"❌ Panel {panel.name}: token failed"

        elif ptype in ["ALIREZA", "SANAEI", "XUI"]:
            logged_in = await api._login()
            assert logged_in, f"❌ Panel {panel.name}: login failed"


# ─────────────────────────────────────────────
# Test: Get Users
# ─────────────────────────────────────────────
@pytest.mark.asyncio(loop_scope="session")
async def test_get_all_users_from_all_panels():
    """Should be able to get users from all panels."""
    panels = await crud_panel.get_all_panels()

    for panel in panels:
        api = await get_api_for_panel(panel)
        if not api:
            continue

        users = await api.get_all_users()
        assert users is not None, f"❌ Panel {panel.name}: error getting users"


@pytest.mark.asyncio(loop_scope="session")
async def test_user_data_has_required_fields():
    """User data should have required fields."""
    panels = await crud_panel.get_all_panels()
    required_fields = ["username", "status"]

    for panel in panels:
        api = await get_api_for_panel(panel)
        if not api:
            continue

        users = await api.get_all_users()
        if not users or len(users) == 0:
            continue

        user = users[0]
        for field in required_fields:
            assert field in user, f"❌ Panel {panel.name}: field {field} missing"


# ─────────────────────────────────────────────
# Test: Create & Delete User
# ─────────────────────────────────────────────
@pytest.mark.skip(reason="⚠️ Dangerous: creates/deletes real users on live panel")
@pytest.mark.asyncio(loop_scope="session")
async def test_create_and_delete_user():
    """Test creating and deleting a user on the first available panel."""
    panels = await crud_panel.get_all_panels()
    assert len(panels) > 0, "No panels!"

    panel = panels[0]
    ptype = get_panel_type(panel)
    api = await get_api_for_panel(panel)
    assert api is not None

    test_username = "pytest_test_user_001"

    # Build payload based on panel type
    if ptype == "MARZBAN":
        payload = {
            "username": test_username,
            "data_limit": 1073741824,
            "expire": 0,
            "status": "on_hold",
            "on_hold_expire_duration": 86400,
        }
    elif ptype == "PASARGUARD":
        payload = {
            "username": test_username,
            "data_limit": 1073741824,
            "expire": 0,
            "status": "on_hold",
            "on_hold_expire_duration": 86400,
        }
    else:
        pytest.skip(f"Create/delete test not implemented for {ptype}")

    # 0. Cleanup: delete if exists from previous runs
    existing = await api.get_user_data(test_username)
    if existing:
        await api.delete_user(test_username)

    # 1. Create
    success, result = await api.create_user(payload)
    assert success, f"❌ Create failed: {result}"

    # 2. Verify
    user_data = await api.get_user_data(test_username)
    assert user_data is not None, "❌ User not found after create"
    assert user_data.get("username") == test_username

    # 3. Delete
    del_success, del_msg = await api.delete_user(test_username)
    assert del_success, f"❌ Delete failed: {del_msg}"

    # 4. Verify deletion
    deleted_user = await api.get_user_data(test_username)
    assert deleted_user is None, "❌ User still exists after delete"


# ─────────────────────────────────────────────
# Test: Template Config
# ─────────────────────────────────────────────
@pytest.mark.asyncio(loop_scope="session")
async def test_template_config_exists():
    """Template config should exist for panels that need it."""
    panels = await crud_panel.get_all_panels()

    for panel in panels:
        ptype = get_panel_type(panel)
        if ptype not in ["PASARGUARD", "MARZBAN"]:
            continue

        template = await crud_template.load_template_config(panel.id)
        # Template is optional, just log
        if template:
            assert template.template_username, f"❌ Panel {panel.name}: template_username is empty"


# ─────────────────────────────────────────────
# Test: Purchase Flow
# ─────────────────────────────────────────────
@pytest.mark.skip(reason="⚠️ Dangerous: creates/deletes real users on live panel")
@pytest.mark.asyncio(loop_scope="session")
async def test_full_purchase_creates_user():
    """Test that purchase flow creates a user."""
    from modules.marzban.actions.add_user import add_user_to_panel_from_template

    panels = await crud_panel.get_all_panels()
    assert len(panels) > 0

    panel = panels[0]
    ptype = get_panel_type(panel)

    template = await crud_template.load_template_config(panel.id)
    if not template:
        pytest.skip("Template not configured")

    api = await get_api_for_panel(panel)
    purchase_username = "pytest_purchase_001"

    result = await add_user_to_panel_from_template(
        api=api,
        panel_id=panel.id,
        data_limit_gb=10,
        expire_days=30,
        username=purchase_username,
    )

    assert result is not None, "❌ Purchase create failed"

    # Verify
    user_data = await api.get_user_data(result.get('username'))
    assert user_data is not None

    expected_limit = 10 * 1024 * 1024 * 1024
    actual_limit = user_data.get('data_limit', 0)
    assert actual_limit == expected_limit, f"❌ Wrong limit: {actual_limit} != {expected_limit}"

    # Cleanup
    await api.delete_user(result.get('username'))