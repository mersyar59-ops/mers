# FILE: core/panel_api/pasarguard.py

import httpx
import logging
import asyncio
from typing import Tuple, Dict, Any, Optional, List
from .base import PanelAPI

LOGGER = logging.getLogger(__name__)

_client = httpx.AsyncClient(timeout=20.0, http2=True)


class PasarGuardPanel(PanelAPI):
    """Implementation of the PanelAPI interface for PasarGuard panels."""

    async def _get_token(self) -> Optional[str]:
        """Gets an authentication token from the PasarGuard API."""
        url = f"{self.api_url.rstrip('/')}/api/admin/token"
        payload = {'username': self.username, 'password': self.password}
        
        for attempt in range(3):
            try:
                response = await _client.post(url, data=payload)
                response.raise_for_status()
                return response.json().get("access_token")
            except (httpx.RequestError, httpx.HTTPStatusError) as e:
                LOGGER.warning(f"Attempt {attempt + 1}/3 to get PasarGuard token for {self.api_url} failed: {e}.")
                await asyncio.sleep(1)
        return None

    async def _api_request(self, method: str, endpoint: str, **kwargs) -> Dict[str, Any]:
        """Performs a generic API request to the PasarGuard panel."""
        token = await self._get_token()
        if not token:
            LOGGER.error(f"API Request Failed: Could not authenticate with panel {self.api_url}")
            return {"error": "Authentication failed"}

        url = f"{self.api_url.rstrip('/')}{endpoint}"
        headers = {"Authorization": f"Bearer {token}", **kwargs.pop('headers', {})}
        
        for attempt in range(3):
            try:
                response = await _client.request(method, url, headers=headers, **kwargs)
                response.raise_for_status()
                
                if response.status_code == 204 or not response.content:
                    return {"success": True}
                try:
                    return response.json()
                except Exception:
                    return {"success": True}
                    
            except httpx.HTTPStatusError as e:
                if 500 <= e.response.status_code < 600:
                    await asyncio.sleep(attempt + 1)
                    continue
                try:
                    error_detail = e.response.json().get("detail", "Client error")
                except Exception:
                    error_detail = e.response.text
                LOGGER.warning(f"API Error {e.response.status_code} on {method} {url}: {error_detail}")
                return {"error": error_detail, "status_code": e.response.status_code}
            except httpx.RequestError as e:
                LOGGER.warning(f"Network error on attempt {attempt + 1} for {url}: {e}")
                await asyncio.sleep(attempt + 1)
        
        return {"error": "Network error or persistent server issue"}

    def _normalize_user_data(self, raw_data: Dict[str, Any]) -> Dict[str, Any]:
        if not raw_data:
            return {}
        
        # ═══════════════════════════════════════════════════════════
        # 🕐 استخراج expire و تبدیل به timestamp ثانیه‌ای
        # ═══════════════════════════════════════════════════════════
        expire_raw = raw_data.get('expire')
        expire_timestamp = None
        
        if expire_raw:
            if isinstance(expire_raw, (int, float)):
                if expire_raw > 9999999999:
                    expire_timestamp = int(expire_raw / 1000)
                else:
                    expire_timestamp = int(expire_raw)
            elif isinstance(expire_raw, str):
                # ✅ اصلاح: پشتیبانی از فرمت‌های مختلف
                from datetime import datetime
                
                # حذف Z و تبدیل به +00:00
                expire_str = expire_raw.replace('Z', '+00:00').replace('z', '+00:00')
                
                # فرمت‌های مختلف
                formats = [
                    "%Y-%m-%dT%H:%M:%S%z",      # 2025-12-12T09:40:53+00:00
                    "%Y-%m-%dT%H:%M:%S.%f%z",   # 2025-12-12T09:40:53.123+00:00
                    "%Y-%m-%dT%H:%M:%S",        # 2025-12-12T09:40:53
                    "%Y-%m-%dT%H:%M:%S.%f",     # 2025-12-12T09:40:53.123
                    "%Y-%m-%d %H:%M:%S",        # 2025-12-12 09:40:53
                    "%Y-%m-%d",                 # 2025-12-12
                ]
                
                for fmt in formats:
                    try:
                        dt = datetime.strptime(expire_str, fmt)
                        expire_timestamp = int(dt.timestamp())
                        break
                    except ValueError:
                        continue
                
                # اگر هنوز parse نشد، بدون timezone امتحان کن
                if expire_timestamp is None:
                    clean_str = expire_raw.split('+')[0].split('Z')[0].split('z')[0]
                    for fmt in ["%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M:%S.%f", "%Y-%m-%d"]:
                        try:
                            dt = datetime.strptime(clean_str.split('.')[0], fmt)
                            expire_timestamp = int(dt.timestamp())
                            break
                        except ValueError:
                            continue
        
        # بقیه کد بدون تغییر...
        # ═══════════════════════════════════════════════════════════
        # 📊 استخراج data_limit
        # ═══════════════════════════════════════════════════════════
        data_limit_raw = raw_data.get('data_limit') or raw_data.get('data_limit_bytes') or 0
        
        if isinstance(data_limit_raw, (int, float)):
            if 0 < data_limit_raw < 10000:
                data_limit_bytes = int(data_limit_raw * 1024 * 1024 * 1024)
            else:
                data_limit_bytes = int(data_limit_raw)
        else:
            data_limit_bytes = 0
        
        # ═══════════════════════════════════════════════════════════
        # 📈 استخراج used_traffic
        # ═══════════════════════════════════════════════════════════
        used_traffic = raw_data.get('used_traffic') or raw_data.get('used_traffic_bytes') or 0
        
        usages = raw_data.get('usages', [])
        if usages and isinstance(usages, list):
            total_usage = sum(u.get('used_traffic', 0) for u in usages if isinstance(u, dict))
            if total_usage > used_traffic:
                used_traffic = total_usage
        
        # ═══════════════════════════════════════════════════════════
        # 🔄 استخراج status
        # ═══════════════════════════════════════════════════════════
        status_raw = raw_data.get('status', 'active')
        status = status_raw.lower() if isinstance(status_raw, str) else 'active'
        
        # ═══════════════════════════════════════════════════════════
        # 🔗 ساخت subscription_url
        # ═══════════════════════════════════════════════════════════
        sub_url = raw_data.get('subscription_url', '')
        if not sub_url:
            sub_token = raw_data.get('sub_token') or raw_data.get('subscription_token')
            if sub_token:
                sub_url = f"{self.api_url.rstrip('/')}/sub/{sub_token}"
        
        return {
            "username": raw_data.get('username', ''),
            "status": status,
            "used_traffic": used_traffic,
            "data_limit": data_limit_bytes,
            "expire": expire_timestamp,
            "subscription_url": sub_url,
            "note": raw_data.get('note', ''),
            "online_at": raw_data.get('online_at'),
            "created_at": raw_data.get('created_at'),
            "proxy_settings": raw_data.get('proxy_settings', {}),
            "group_ids": raw_data.get('group_ids', []),
        }

    async def get_all_users(self) -> Optional[List[Dict[str, Any]]]:
        response = await self._api_request("GET", "/api/users", timeout=40.0)
        if "error" in response:
            return None
        
        raw_users = response.get("users", [])
        return [self._normalize_user_data(u) for u in raw_users]

    async def get_user_data(self, username: str) -> Optional[Dict[str, Any]]:
        if not username:
            return None
        response = await self._api_request("GET", f"/api/user/{username}")
        if "error" in response:
            return None
        
        # ✅ استانداردسازی داده‌ها
        return self._normalize_user_data(response)

    async def create_user(self, payload: dict) -> Tuple[bool, Any]:
        response = await self._api_request("POST", "/api/user", json=payload)
        if "error" not in response:
            return True, response
        return False, response.get("error", "Unknown error")

    async def delete_user(self, username: str) -> Tuple[bool, str]:
        response = await self._api_request("DELETE", f"/api/user/{username}")
        if "error" not in response:
            return True, "User deleted successfully."
        return False, response.get("error", "Unknown error")

    async def modify_user(self, username: str, settings: dict) -> Tuple[bool, str]:
        current_data = await self._api_request("GET", f"/api/user/{username}")
        if "error" in current_data:
            return False, f"User '{username}' not found."
        
        for key in ['online_at', 'created_at', 'subscription_url', 'usages']:
            current_data.pop(key, None)
        
        updated_payload = {**current_data, **settings}
        
        if 'status' in updated_payload:
            raw_status = str(updated_payload['status']).lower().strip()
            if raw_status in ['active', 'disabled', 'on_hold']:
                updated_payload['status'] = raw_status
            else:
                LOGGER.warning(f"Invalid status '{updated_payload['status']}' provided for user {username}. Ignoring status update.")
                updated_payload.pop('status')
        
        response = await self._api_request("PUT", f"/api/user/{username}", json=updated_payload)
        if "error" not in response:
            return True, "User updated successfully."
        return False, response.get("error", "Unknown error")

    async def reset_user_traffic(self, username: str) -> Tuple[bool, str]:
        response = await self._api_request("POST", f"/api/user/{username}/reset")
        if "error" not in response:
            return True, "Traffic reset successfully."
        return False, response.get("error", "Unknown error")

    async def revoke_subscription(self, username: str) -> Tuple[bool, Any]:
        """Revokes and regenerates the subscription link for a user."""
        response = await self._api_request("POST", f"/api/user/{username}/revoke_sub")
        if "error" not in response:
            # ✅ برگرداندن URL جدید
            normalized = self._normalize_user_data(response)
            return True, {"subscription_url": normalized.get("subscription_url", "")}
        return False, response.get("error", "Unknown error")


async def close_pasarguard_client():
    """Closes the shared httpx client for PasarGuard."""
    if not _client.is_closed:
        await _client.aclose()
        LOGGER.info("PasarGuard HTTPX client has been closed.")