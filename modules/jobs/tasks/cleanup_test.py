# FILE: modules/jobs/tasks/cleanup_test.py

import logging
import datetime
from typing import Dict, Any, Optional

from telegram.constants import ParseMode

from ..base import BaseJob
from database.crud import (
    user_note as crud_user_note,
    marzban_link as crud_marzban_link,
    bot_managed_user as crud_bot_managed_user,
)
from database.models.panel_credential import PanelType
from core.panel_api.base import PanelAPI
from core.panel_api.marzban import MarzbanPanel
from core.panel_api.sanaei import SanaeiPanel
from core.panel_api.pasarguard import PasarGuardPanel
from core.panel_api.xui import XUIPanel
from shared.translator import translator
from shared.keyboards import get_connection_guide_keyboard

LOGGER = logging.getLogger(__name__)


class CleanupTestAccountsTask(BaseJob):
    """پاکسازی اکانت‌های تست منقضی - از دیتابیس می‌خواند (مقاوم به ریستارت)"""

    name = "cleanup_test_accounts"

    async def _get_api_for_panel(self, panel) -> Optional[PanelAPI]:
        """Factory function to create API object for panel."""
        try:
            credentials = {
                'api_url': panel.api_url,
                'username': panel.username,
                'password': panel.password,
                'sub_port': getattr(panel, "sub_port", None),
                'sub_path': getattr(panel, "sub_path", None),
            }

            if panel.panel_type == PanelType.MARZBAN:
                return MarzbanPanel(credentials)
            elif panel.panel_type == PanelType.PASARGUARD:
                return PasarGuardPanel(credentials)
            elif panel.panel_type == PanelType.ALIREZA:
                return XUIPanel(credentials)
            elif panel.panel_type == PanelType.SANAEI:
                return SanaeiPanel(credentials)
            else:
                LOGGER.warning(f"Unsupported panel type: {panel.panel_type}")
                return None

        except Exception as e:
            LOGGER.error(f"Error creating API for panel {panel.name}: {e}")
            return None

    async def _should_delete_account(self, api: PanelAPI, username: str, user_note) -> tuple:
        """Check if test account should be deleted. Returns (should_delete, reason)."""
        try:
            user_data = await api.get_user_data(username)
            
            if not user_data:
                return True, "اکانت در پنل یافت نشد"
            
            status = user_data.get('status', '')
            expire_ts = user_data.get('expire')
            
            # Check 1: Status is expired, limited, or disabled
            if status in ['expired', 'limited', 'disabled']:
                return True, f"وضعیت: {status}"
            
            # Check 2: Expire timestamp passed
            if expire_ts and expire_ts > 0:
                if datetime.datetime.now().timestamp() >= expire_ts:
                    return True, "زمان اکانت به پایان رسیده"
            
            # Check 3: on_hold account
            if status == 'on_hold':
                on_hold_duration = user_data.get('on_hold_expire_duration', 0)
                created_at_str = user_data.get('created_at')
                
                if on_hold_duration > 0 and created_at_str:
                    try:
                        if isinstance(created_at_str, (int, float)):
                            created_at = datetime.datetime.fromtimestamp(
                                created_at_str, tz=datetime.timezone.utc
                            )
                        else:
                            created_at = datetime.datetime.fromisoformat(
                                created_at_str.replace('Z', '+00:00')
                            )
                            if created_at.tzinfo is None:
                                created_at = created_at.replace(tzinfo=datetime.timezone.utc)
                        
                        expire_time = created_at + datetime.timedelta(seconds=on_hold_duration)
                        now_utc = datetime.datetime.now(datetime.timezone.utc)
                        
                        if now_utc >= expire_time:
                            return True, "زمان اکانت تست (on_hold) به پایان رسیده"
                    except Exception as e:
                        LOGGER.warning(f"Could not parse created_at for {username}: {e}")
            
            # Check 4: Data limit reached
            data_limit = user_data.get('data_limit', 0)
            used_traffic = user_data.get('used_traffic', 0)
            if data_limit > 0 and used_traffic >= data_limit:
                return True, "حجم اکانت به پایان رسیده"
            
            # Check 5: Max age based on subscription_duration (even if not used)
            if user_note and user_note.subscription_duration:
                created_at_str = user_data.get('created_at')
                if created_at_str:
                    try:
                        if isinstance(created_at_str, (int, float)):
                            created_at = datetime.datetime.fromtimestamp(
                                created_at_str, tz=datetime.timezone.utc
                            )
                        else:
                            created_at = datetime.datetime.fromisoformat(
                                created_at_str.replace('Z', '+00:00')
                            )
                            if created_at.tzinfo is None:
                                created_at = created_at.replace(tzinfo=datetime.timezone.utc)
                        
                        # subscription_duration is in days
                        max_age = datetime.timedelta(days=user_note.subscription_duration)
                        now_utc = datetime.datetime.now(datetime.timezone.utc)
                        
                        if now_utc - created_at >= max_age:
                            return True, "زمان اکانت تست به پایان رسیده (استفاده نشده)"
                    except Exception as e:
                        LOGGER.warning(f"Could not check max age for {username}: {e}")
            
            return False, ""
            
        except Exception as e:
            LOGGER.error(f"Error checking account {username}: {e}")
            return False, ""

    async def _delete_test_account(
        self, api: PanelAPI, username: str, chat_id: int, reason: str
    ) -> bool:
        """Delete test account from panel and database, notify user."""
        try:
            # Delete from panel
            success, message = await api.delete_user(username)
            
            if not success and "not found" not in str(message).lower():
                LOGGER.error(f"Failed to delete {username} from panel: {message}")
                return False
            
            # Delete from database
            await crud_marzban_link.delete_marzban_link(username)
            await crud_user_note.delete_user_note(username)
            await crud_bot_managed_user.remove_from_managed_list(username)
            
            # Notify user
            if chat_id:
                try:
                    keyboard = get_connection_guide_keyboard(is_for_test_account_expired=True)
                    message_text = translator.get(
                        "customer.test_account.account_expired_notification",
                        username=f"<code>{username}</code>",
                        reason=reason
                    )
                    await self.application.bot.send_message(
                        chat_id=chat_id,
                        text=message_text,
                        parse_mode=ParseMode.HTML,
                        reply_markup=keyboard
                    )
                except Exception as e:
                    LOGGER.warning(f"Could not notify user {chat_id}: {e}")
            
            LOGGER.info(f"✅ Deleted test account '{username}'. Reason: {reason}")
            return True
            
        except Exception as e:
            LOGGER.error(f"Error deleting test account {username}: {e}")
            return False

    async def run(self) -> Dict[str, Any]:
        """Main task: check all test accounts and delete expired ones."""
        stats = {'checked': 0, 'deleted': 0, 'errors': 0}
        
        # Get all test accounts from database
        test_accounts = await crud_user_note.get_all_test_accounts()
        
        if not test_accounts:
            self.logger.debug("No test accounts found")
            return stats
        
        self.logger.info(f"🔍 Checking {len(test_accounts)} test accounts...")
        
        for user_note in test_accounts:
            username = user_note.username
            stats['checked'] += 1
            
            try:
                # Get link with panel info
                link = await crud_marzban_link.get_link_with_panel_by_username(username)
                
                if not link:
                    # Orphan record - delete it
                    await crud_user_note.delete_user_note(username)
                    await crud_bot_managed_user.remove_from_managed_list(username)
                    LOGGER.warning(f"Deleted orphan test account note: {username}")
                    stats['deleted'] += 1
                    continue
                
                panel = link.panel
                chat_id = link.telegram_user_id
                
                if not panel:
                    LOGGER.error(f"Panel not found for {username}")
                    stats['errors'] += 1
                    continue
                
                # Create API
                api = await self._get_api_for_panel(panel)
                if not api:
                    LOGGER.error(f"Could not create API for panel {panel.name}")
                    stats['errors'] += 1
                    continue
                
                # Check if should delete
                should_delete, reason = await self._should_delete_account(api, username, user_note)
                
                if should_delete:
                    success = await self._delete_test_account(api, username, chat_id, reason)
                    if success:
                        stats['deleted'] += 1
                    else:
                        stats['errors'] += 1
                        
            except Exception as e:
                LOGGER.error(f"Error processing {username}: {e}", exc_info=True)
                stats['errors'] += 1
        
        self.logger.info(f"✅ Cleanup complete: {stats}")
        return stats