# FILE: modules/jobs/base.py

import logging
from abc import ABC, abstractmethod
from typing import Optional, Dict, Any
from telegram.ext import Application

LOGGER = logging.getLogger(__name__)


class BaseJob(ABC):
    """کلاس پایه برای همه جاب‌ها"""
    
    name: str = "base_job"
    
    def __init__(self, application: Application):
        self.application = application
        self.bot = application.bot
        self.logger = logging.getLogger(self.__class__.__name__)
    
    @abstractmethod
    async def run(self) -> Dict[str, Any]:
        """اجرای جاب"""
        raise NotImplementedError
    
    async def execute(self) -> Dict[str, Any]:
        """اجرای جاب با error handling"""
        self.logger.info(f"[{self.name}] Starting...")
        
        try:
            result = await self.run()
            self.logger.info(f"[{self.name}] Completed successfully")
            return result
        except Exception as e:
            self.logger.error(f"[{self.name}] Failed: {e}", exc_info=True)
            await self.on_error(e)
            return {'status': 'failed', 'error': str(e)}
    
    async def on_error(self, error: Exception):
        """هندلر خطا"""
        pass
    
    def get_admin_id(self) -> Optional[int]:
        """دریافت آیدی ادمین"""
        return self.application.bot_data.get('admin_id_for_jobs')
