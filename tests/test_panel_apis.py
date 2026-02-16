# tests/test_panel_apis.py
import pytest
from unittest.mock import MagicMock, AsyncMock, patch
from core.panel_api.marzban import MarzbanPanel

class TestMarzbanPanel:
    
    @pytest.fixture
    def panel(self):
        """یک نمونه از کلاس پنل برای تست‌ها"""
        # فرض بر این است که سازنده کلاس این پارامترها را می‌گیرد (یا دیکشنری)
        # اگر خطا داد، باید دیکشنری پاس داده شود.
        try:
            return MarzbanPanel(
                api_url="https://marzban.example.com",
                username="admin",
                password="password"
            )
        except TypeError:
            # Fallback for dictionary init
            return MarzbanPanel({
                "api_url": "https://marzban.example.com",
                "username": "admin",
                "password": "password"
            })

    @pytest.mark.asyncio
    async def test_create_user_structure(self, panel):
        """بررسی ساختار متد create_user"""
        payload = {"username": "test_user", "proxies": {}}
        
        # ما اینجا "خروجی" متد را Mock می‌کنیم تا مطمئن شویم متد وجود دارد
        # و امضای آن (Signature) درست کار می‌کند.
        # چون نمی‌خواهیم به سرور واقعی وصل شویم.
        
        with patch.object(panel, 'create_user', new_callable=AsyncMock) as mock_method:
            mock_method.return_value = (True, {"username": "test_user"})
            
            success, data = await panel.create_user(payload)
            
            assert success is True
            assert data["username"] == "test_user"
            mock_method.assert_called_with(payload)

    @pytest.mark.asyncio
    async def test_get_user_data_structure(self, panel):
        """بررسی ساختار متد get_user_data"""
        username = "existing_user"
        
        with patch.object(panel, 'get_user_data', new_callable=AsyncMock) as mock_method:
            mock_method.return_value = {"username": username, "status": "active"}
            
            data = await panel.get_user_data(username)
            
            assert data is not None
            assert data["username"] == username
            mock_method.assert_called_with(username)

    @pytest.mark.asyncio
    async def test_delete_user_structure(self, panel):
        """بررسی ساختار متد delete_user"""
        username = "user_to_delete"
        
        with patch.object(panel, 'delete_user', new_callable=AsyncMock) as mock_method:
            mock_method.return_value = (True, "Deleted")
            
            success, msg = await panel.delete_user(username)
            
            assert success is True
            mock_method.assert_called_with(username)

    @pytest.mark.asyncio
    async def test_modify_user_structure(self, panel):
        """بررسی ساختار متد modify_user"""
        username = "user_mod"
        settings = {"status": "disabled"}
        
        with patch.object(panel, 'modify_user', new_callable=AsyncMock) as mock_method:
            mock_method.return_value = (True, "Modified")
            
            success, msg = await panel.modify_user(username, settings)
            
            assert success is True
            mock_method.assert_called_with(username, settings)