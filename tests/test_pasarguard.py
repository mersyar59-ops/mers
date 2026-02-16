# FILE: tests/test_pasarguard.py
import pytest
from core.panel_api.pasarguard import PasarGuardPanel


class TestPasarGuardNormalize:
    """تست‌های normalize داده‌های پاسارگاد"""
    
    def setup_method(self):
        self.api = PasarGuardPanel({
            'api_url': 'http://test.com',
            'username': 'test',
            'password': 'test'
        })
    
    def test_keeps_proxy_settings(self):
        """proxy_settings باید حفظ شود"""
        raw = {"username": "test", "proxy_settings": {"vmess": {"id": "123"}}}
        result = self.api._normalize_user_data(raw)
        assert "proxy_settings" in result
        assert result["proxy_settings"] == {"vmess": {"id": "123"}}
    
    def test_keeps_group_ids(self):
        """group_ids باید حفظ شود"""
        raw = {"username": "test", "group_ids": [1, 2]}
        result = self.api._normalize_user_data(raw)
        assert "group_ids" in result
        assert result["group_ids"] == [1, 2]
    
    def test_parses_iso_expire(self):
        """تاریخ ISO باید درست parse شود"""
        raw = {"username": "test", "expire": "2025-12-12T09:40:53Z"}
        result = self.api._normalize_user_data(raw)
        assert result["expire"] is not None
        assert result["expire"] > 1700000000
    
    def test_handles_empty(self):
        """داده خالی نباید خطا بدهد"""
        assert self.api._normalize_user_data({}) == {}
        assert self.api._normalize_user_data(None) == {}
    
    def test_all_required_fields(self):
        """همه فیلدهای ضروری باید برگردند"""
        raw = {
            "username": "test",
            "status": "active",
            "used_traffic": 1000,
            "data_limit": 5368709120,
            "expire": "2025-12-12T09:40:53Z",
            "subscription_url": "/sub/abc",
            "proxy_settings": {"vmess": {}},
            "group_ids": [1],
        }
        result = self.api._normalize_user_data(raw)
        
        for field in ["username", "status", "expire", "proxy_settings", "group_ids"]:
            assert field in result, f"{field} missing!"