# FILE: modules/jobs/config.py

from dataclasses import dataclass, field


@dataclass
class QuickCheckConfig:
    """تنظیمات چک سریع"""
    enabled: bool = True
    interval_minutes: int = 120
    data_warning_gb: float = 1.0
    time_warning_hours: int = 24
    cache_ttl_minutes: int = 60


@dataclass
class DailyJobConfig:
    """تنظیمات جاب روزانه"""
    enabled: bool = True
    default_time: str = "09:00"
    days_threshold: int = 3
    data_gb_threshold: float = 1.0


@dataclass
class AutoRenewConfig:
    """تنظیمات تمدید خودکار"""
    enabled: bool = True
    max_retries: int = 3
    retry_delay_seconds: int = 5
    notify_on_success: bool = True
    notify_on_failure: bool = True


@dataclass
class AutoDeleteConfig:
    """تنظیمات حذف خودکار"""
    enabled: bool = True
    grace_days: int = 7
    delete_test_accounts: bool = True


@dataclass
class JobsConfig:
    """تنظیمات کلی جاب‌ها"""
    quick_check: QuickCheckConfig = field(default_factory=QuickCheckConfig)
    daily_job: DailyJobConfig = field(default_factory=DailyJobConfig)
    auto_renew: AutoRenewConfig = field(default_factory=AutoRenewConfig)
    auto_delete: AutoDeleteConfig = field(default_factory=AutoDeleteConfig)


async def load_jobs_config() -> JobsConfig:
    """بارگذاری تنظیمات از دیتابیس"""
    from database.crud import bot_setting as crud_bot_setting
    
    settings = await crud_bot_setting.load_bot_settings()
    
    return JobsConfig(
        quick_check=QuickCheckConfig(
            enabled=settings.get('quick_check_enabled', True),
            interval_minutes=settings.get('quick_check_interval', 5),
            data_warning_gb=settings.get('reminder_data_gb', 1.0),
            time_warning_hours=settings.get('time_warning_hours', 24),
        ),
        daily_job=DailyJobConfig(
            enabled=True,
            default_time=settings.get('reminder_time', '09:00'),
            days_threshold=settings.get('reminder_days', 3),
            data_gb_threshold=settings.get('reminder_data_gb', 1.0),
        ),
        auto_renew=AutoRenewConfig(
            enabled=settings.get('auto_renew_enabled', True),
        ),
        auto_delete=AutoDeleteConfig(
            enabled=settings.get('auto_delete_enabled', True),
            grace_days=settings.get('auto_delete_grace_days', 7),
        ),
    )
