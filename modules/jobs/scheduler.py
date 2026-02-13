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

        # Auto Renew - همراه با Daily Report
        if self.config.auto_renew.enabled:
            hour, minute = map(int, self.config.daily_job.default_time.split(':'))
            self.scheduler.add_job(
                self._run_auto_renew, trigger='cron',
                hour=hour, minute=minute - 5 if minute >= 5 else 59,  # ۵ دقیقه قبل از Daily Report
                id='auto_renew', replace_existing=True
            )
            LOGGER.info(f"Auto Renew: at {hour}:{minute - 5 if minute >= 5 else 59}")

        # Cleanup Test - هر ۵ دقیقه
        self.scheduler.add_job(
            self._run_cleanup_test, trigger='interval',
            minutes=5,
            id='cleanup_test', replace_existing=True,
            next_run_time=datetime.datetime.now() + datetime.timedelta(minutes=2)
        )
        LOGGER.info("Cleanup Test: every 5 minutes")
                # Cleanup old bot_managed_users - monthly
        self.scheduler.add_job(
            self._run_cleanup_managed_users, trigger='cron',
            day=1, hour=3, minute=0,
            id='cleanup_managed_users', replace_existing=True
        )
        LOGGER.info("Cleanup Managed Users: monthly on 1st at 03:00")

        # Auto Delete - همراه با Daily Report
        if self.config.auto_delete.enabled:
            hour, minute = map(int, self.config.daily_job.default_time.split(':'))
            self.scheduler.add_job(
                self._run_auto_delete, trigger='cron',
                hour=hour, minute=minute + 10 if minute < 50 else 0,
                id='auto_delete', replace_existing=True
            )
            LOGGER.info(f"Auto Delete: at {hour}:{minute + 10 if minute < 50 else 0}")
    async def _run_auto_delete(self):
        try:
            task = AutoDeleteTask(self.application, self.config.auto_delete)
            await task.execute()
        except Exception as e:
            LOGGER.error(f"Auto Delete failed: {e}")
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

    async def _run_auto_renew(self):
        try:
            task = AutoRenewTask(self.application, self.config.auto_renew)
            await task.execute()
        except Exception as e:
            LOGGER.error(f"Auto Renew failed: {e}")

    async def _run_cleanup_managed_users(self):
        try:
            from database.crud import bot_managed_user as crud_bot_managed_user
            count = await crud_bot_managed_user.cleanup_old_records(days=30)
            LOGGER.info(f"Cleanup Managed Users completed: {count} records removed.")
        except Exception as e:
            LOGGER.error(f"Cleanup Managed Users failed: {e}")
            
    async def reschedule_daily_jobs(self, new_time: datetime.time):
        """تغییر زمان اجرای Daily Report و Auto Renew"""
        try:
            # Reschedule Daily Report
            self.scheduler.remove_job('daily_report')
            self.scheduler.add_job(
                self._run_daily_report, trigger='cron',
                hour=new_time.hour, minute=new_time.minute,
                id='daily_report', replace_existing=True
            )
            LOGGER.info(f"Daily Report rescheduled to {new_time.strftime('%H:%M')}")
            
            # Reschedule Auto Renew (۵ دقیقه قبل از Daily Report)
            if self.config.auto_renew.enabled:
                auto_renew_minute = new_time.minute - 5 if new_time.minute >= 5 else 59
                auto_renew_hour = new_time.hour if new_time.minute >= 5 else (new_time.hour - 1 if new_time.hour > 0 else 23)
                
                try:
                    self.scheduler.remove_job('auto_renew')
                except:
                    pass
                    
                self.scheduler.add_job(
                    self._run_auto_renew, trigger='cron',
                    hour=auto_renew_hour, minute=auto_renew_minute,
                    id='auto_renew', replace_existing=True
                )
                LOGGER.info(f"Auto Renew rescheduled to {auto_renew_hour}:{auto_renew_minute:02d}")
                
        except Exception as e:
            LOGGER.error(f"Failed to reschedule daily jobs: {e}")

async def init_scheduler(application: Application) -> JobScheduler:
    global _scheduler
    _scheduler = JobScheduler(application)
    await _scheduler.start()
    return _scheduler


def get_scheduler() -> Optional[JobScheduler]:
    return _scheduler
