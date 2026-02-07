#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
اسکریپت تست کامل ربات قبل از دیپلوی
"""

import asyncio
import sys
import os

# اضافه کردن مسیر پروژه
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# غیرفعال کردن هشدارهای PTB
import warnings
warnings.filterwarnings("ignore", category=UserWarning, module="telegram")

from colorama import init, Fore, Style
init()

def print_ok(msg):
    print(f"{Fore.GREEN}✅ {msg}{Style.RESET_ALL}")

def print_error(msg):
    print(f"{Fore.RED}❌ {msg}{Style.RESET_ALL}")

def print_warning(msg):
    print(f"{Fore.YELLOW}⚠️ {msg}{Style.RESET_ALL}")

def print_header(msg):
    print(f"\n{Fore.CYAN}{'='*50}")
    print(f"  {msg}")
    print(f"{'='*50}{Style.RESET_ALL}\n")


async def test_imports():
    """تست import ماژول‌ها"""
    print_header("تست Import ماژول‌ها")
    
    modules = [
        ("config", "Config"),
        ("database.engine", "get_session"),
        ("database.models", "User"),
        ("database.crud.user", "get_user_by_id"),
        ("database.crud.preset_plan", "get_all_preset_plans"),
        ("database.crud.preset_category", "get_all_categories"),
        ("modules.customer.actions.panel", "show_preset_plans"),
        ("modules.customer.actions.preset_purchase", "start_preset_purchase"),
        ("modules.customer.actions.custom_purchase", "generate_invoice"),
        ("modules.customer.actions.receipt", "handle_receipt_photo"),
        ("modules.financials.actions.preset_plans_admin", "add_preset_plan_conv"),
        ("shared.keyboards", "get_customer_shop_keyboard"),
        ("shared.translator", "_"),
    ]
    
    errors = []
    for module_name, attr in modules:
        try:
            module = __import__(module_name, fromlist=[attr])
            if hasattr(module, attr):
                print_ok(f"{module_name}.{attr}")
            else:
                print_error(f"{module_name}.{attr} - attribute not found")
                errors.append(f"{module_name}.{attr}")
        except Exception as e:
            print_error(f"{module_name} - {str(e)}")
            errors.append(module_name)
    
    return len(errors) == 0


async def test_database_connection():
    """تست اتصال به دیتابیس"""
    print_header("تست اتصال دیتابیس")
    
    try:
        from database.engine import get_session
        from sqlalchemy import text
        
        async with get_session() as session:
            result = await session.execute(text("SELECT 1"))
            result.scalar()
        
        print_ok("اتصال به دیتابیس برقرار است")
        return True
    except Exception as e:
        print_error(f"خطا در اتصال به دیتابیس: {e}")
        return False


async def test_database_tables():
    """تست وجود جداول دیتابیس"""
    print_header("تست جداول دیتابیس")
    
    try:
        from database.engine import get_session
        from sqlalchemy import text
        
        tables = [
            "users",
            "preset_plans",
            "preset_categories",
            "preset_plan_categories",
            "pending_invoices",
            "panel_credentials",
        ]
        
        errors = []
        async with get_session() as session:
            for table in tables:
                try:
                    await session.execute(text(f"SELECT 1 FROM {table} LIMIT 1"))
                    print_ok(f"جدول {table} وجود دارد")
                except Exception as e:
                    print_error(f"جدول {table} وجود ندارد")
                    errors.append(table)
        
        return len(errors) == 0
    except Exception as e:
        print_error(f"خطا: {e}")
        return False


async def test_crud_operations():
    """تست عملیات CRUD"""
    print_header("تست عملیات CRUD")
    
    try:
        from database.crud import preset_category as crud_category
        from database.crud import preset_plan as crud_preset
        
        # تست دریافت دسته‌ها
        categories = await crud_category.get_all_categories()
        print_ok(f"دریافت دسته‌ها: {len(categories)} دسته")
        
        # تست دریافت پلن‌ها
        plans = await crud_preset.get_all_preset_plans()
        print_ok(f"دریافت پلن‌ها: {len(plans)} پلن")
        
        # تست دسته‌های با پلن فعال
        active_cats = await crud_category.get_categories_with_plans()
        print_ok(f"دسته‌های با پلن فعال: {len(active_cats)} دسته")
        
        return True
    except Exception as e:
        print_error(f"خطا در CRUD: {e}")
        return False


async def test_translations():
    """تست فایل‌های ترجمه"""
    print_header("تست ترجمه‌ها")
    
    try:
        from shared.translator import _
        
        keys = [
            "keyboards.customer_shop.preset_plans",
            "keyboards.customer_main_menu.shop",
            "keyboards.general.back_to_main_menu",
        ]
        
        errors = []
        for key in keys:
            value = _(key)
            if value == key or not value:
                print_warning(f"ترجمه نیست: {key}")
                errors.append(key)
            else:
                print_ok(f"{key} = {value}")
        
        return len(errors) == 0
    except Exception as e:
        print_error(f"خطا در ترجمه: {e}")
        return False


async def test_config():
    """تست تنظیمات"""
    print_header("تست تنظیمات")
    
    try:
        from config import Config
        
        checks = [
            ("TELEGRAM_BOT_TOKEN", bool(Config.TELEGRAM_BOT_TOKEN)),
            ("ADMIN_IDS", bool(Config.ADMIN_IDS) if hasattr(Config, 'ADMIN_IDS') else True),
        ]
        
        errors = []
        for name, valid in checks:
            if valid:
                print_ok(f"{name} تنظیم شده")
            else:
                print_error(f"{name} تنظیم نشده")
                errors.append(name)
        
        return len(errors) == 0
    except Exception as e:
        print_error(f"خطا در config: {e}")
        return False


async def test_migrations():
    """تست مایگریشن‌ها"""
    print_header("تست مایگریشن‌ها")
    
    try:
        import subprocess
        project_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        
        # ۱. چک کردن نسخه فعلی
        result = subprocess.run(
            ["alembic", "current"],
            capture_output=True,
            text=True,
            cwd=project_dir
        )
        
        if result.returncode != 0:
            print_error(f"خطا در alembic current: {result.stderr.strip()}")
            return False
        
        current = result.stdout.strip()
        if "(head)" in current:
            print_ok(f"مایگریشن فعلی: {current}")
        else:
            print_error(f"مایگریشن به‌روز نیست: {current}")
            print_warning("دستور بزن: alembic upgrade head")
            return False
        
        # ۲. چک کردن مایگریشن‌های pending
        result = subprocess.run(
            ["alembic", "check"],
            capture_output=True,
            text=True,
            cwd=project_dir
        )
        
        if "No new upgrade operations" in result.stdout or "PASSED" in result.stdout:
            print_ok("مایگریشن‌های pending نداریم")
        elif "FAILED" in result.stdout:
            print_warning("مایگریشن‌های pending وجود دارد (نیاز به بررسی)")
        
        # ۳. چک کردن head یکی باشه
        result = subprocess.run(
            ["alembic", "heads"],
            capture_output=True,
            text=True,
            cwd=project_dir
        )
        
        heads = [line.strip() for line in result.stdout.strip().split('\n') if line.strip()]
        if len(heads) == 1:
            print_ok("فقط یک head داریم (خوبه)")
        elif len(heads) > 1:
            print_error(f"چند head داریم! باید merge بشن: {heads}")
            return False
        
        return True
            
    except FileNotFoundError:
        print_warning("alembic نصب نیست")
        return True
    except Exception as e:
        print_error(f"خطا در چک مایگریشن: {e}")
        return False


async def run_all_tests():
    """اجرای همه تست‌ها"""
    print(f"\n{Fore.MAGENTA}{'#'*60}")
    print(f"#{'تست کامل ربات قبل از دیپلوی':^56}#")
    print(f"{'#'*60}{Style.RESET_ALL}\n")
    
    results = {}
    
    results['imports'] = await test_imports()
    results['config'] = await test_config()
    results['database'] = await test_database_connection()
    results['tables'] = await test_database_tables()
    results['crud'] = await test_crud_operations()
    results['translations'] = await test_translations()
    results['migrations'] = await test_migrations()
    
    # نتیجه نهایی
    print_header("نتیجه نهایی")
    
    all_passed = all(results.values())
    
    for name, passed in results.items():
        if passed:
            print_ok(f"{name}")
        else:
            print_error(f"{name}")
    
    print()
    if all_passed:
        print(f"{Fore.GREEN}{'='*50}")
        print(f"  ✅ همه تست‌ها پاس شدند! آماده دیپلوی")
        print(f"{'='*50}{Style.RESET_ALL}")
        return 0
    else:
        print(f"{Fore.RED}{'='*50}")
        print(f"  ❌ بعضی تست‌ها فیل شدند! دیپلوی نکن")
        print(f"{'='*50}{Style.RESET_ALL}")
        return 1


if __name__ == "__main__":
    try:
        exit_code = asyncio.run(run_all_tests())
    except KeyboardInterrupt:
        print("\n\nلغو شد.")
        exit_code = 1
    except Exception as e:
        print(f"\nخطای غیرمنتظره: {e}")
        exit_code = 1
    
    sys.exit(exit_code)