# FILE: modules/jobs/scheduler.py

import datetime
import logging
from typing import Optional
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.jobstores.memory import MemoryJobStore
from apscheduler.executors.asyncio import AsyncIOExecutor
from telegram.ext import Application

from .config import load_jobs_config, JobsConfig
from .tasks import QuickCheckTask, DailyReportTask, AutoRenewTask, AutoDeleteTask, CleanupTestAccountsTask

LOGGER = logging.getLogger(__name__)

_scheduler: Optional['JobScheduler'] = None


class JobScheduler:
    """مدیریت زمان‌بندی جاب‌ها"""
    
    def __init__(self, application: Application):
        self.application = application
        self.config: Optional[JobsConfig] = None
        
        self.scheduler = AsyncIOScheduler(
            jobstores={'default': MemoryJobStore()},
            executors={'default': AsyncIOExecutor()},
            job_defaults={'coalesce': True, 'max_instances': 1, 'misfire_grace_time': 3600},
            timezone='Asia/Tehran'
        )
    
    async def start(self):
        LOGGER.info("Starting JobScheduler...")
        self.config = await load_jobs_config()
        await self._setup_jobs()
        self.scheduler.start()
        LOGGER.info("JobScheduler started")
    
    async def stop(self):
        LOGGER.info("Stopping JobScheduler...")
        self.scheduler.shutdown(wait=False)
    
    async def _setup_jobs(self):
        # Quick Check - هر ۵ دقیقه
        if self.config.quick_check.enabled:
            self.scheduler.add_job(
                self._run_quick_check, trigger='interval',
                minutes=self.config.quick_check.interval_minutes,
                id='quick_check', replace_existing=True,
                next_run_time=datetime.datetime.now() + datetime.timedelta(minutes=1)
            )
            LOGGER.info(f"Quick Check: every {self.config.quick_check.interval_minutes} min")
        
        # Daily Report
        if self.config.daily_job.enabled:
            hour, minute = map(int, self.config.daily_job.default_time.split(':'))
            self.scheduler.add_job(
                self._run_daily_report, trigger='cron',
                hour=hour, minute=minute,
                id='daily_report', replace_existing=True
            )
            LOGGER.info(f"Daily Report: at {self.config.daily_job.default_time}")
        
        # Cleanup Test - هر ساعت
        self.scheduler.add_job(
            self._run_cleanup_test, trigger='interval', hours=1,
            id='cleanup_test', replace_existing=True,
            next_run_time=datetime.datetime.now() + datetime.timedelta(minutes=10)
        )
    
    async def _run_quick_check(self):
        try:
            task = QuickCheckTask(self.application, self.config.quick_check)
            await task.execute()
        except Exception as e:
            LOGGER.error(f"Quick Check failed: {e}")
    
    async def _run_daily_report(self):
        try:
            task = DailyReportTask(self.application, self.config.daily_job)
            await task.execute()
        except Exception as e:
            LOGGER.error(f"Daily Report failed: {e}")
    
    async def _run_cleanup_test(self):
        try:
            task = CleanupTestAccountsTask(self.application)
            await task.execute()
        except Exception as e:
            LOGGER.error(f"Cleanup Test failed: {e}")
    async def reschedule_daily_jobs(self, new_time: datetime.time):
        """تغییر زمان اجرای Daily Report"""
        try:
            self.scheduler.remove_job('daily_report')
            self.scheduler.add_job(
                self._run_daily_report, trigger='cron',
                hour=new_time.hour, minute=new_time.minute,
                id='daily_report', replace_existing=True
            )
            LOGGER.info(f"Daily Report rescheduled to {new_time.strftime('%H:%M')}")
        except Exception as e:
            LOGGER.error(f"Failed to reschedule daily jobs: {e}")

async def init_scheduler(application: Application) -> JobScheduler:
    global _scheduler
    _scheduler = JobScheduler(application)
    await _scheduler.start()
    return _scheduler


def get_scheduler() -> Optional[JobScheduler]:
    return _scheduler
