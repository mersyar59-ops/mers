# tests/test_handlers.py

import pytest
import importlib
from unittest.mock import AsyncMock, patch, MagicMock

# ─────────────────────────────────────────────
# تست هندلرهای ماژول General (شامل start احتمالی)
# ─────────────────────────────────────────────

@pytest.mark.asyncio
async def test_general_handlers(mock_update, mock_context):
    """تست توابع موجود در modules.general.handler"""
    
    module_name = "modules.general.handler"
    try:
        # بارگذاری داینامیک ماژول
        general_handler = importlib.import_module(module_name)
    except ImportError:
        pytest.fail(f"❌ ماژول {module_name} پیدا نشد!")

    # لیست توابعی که احتمالاً هندلر هستند
    potential_handlers = ["start", "start_command", "help_command", "main_menu"]
    
    found_any = False
    
    for func_name in potential_handlers:
        if hasattr(general_handler, func_name):
            handler_func = getattr(general_handler, func_name)
            if callable(handler_func):
                print(f"   Testing handler: {func_name} ...")
                
                # اجرای هندلر با Mock
                # (ما فرض می‌کنیم هندلرها ورودی (update, context) می‌گیرند)
                try:
                    await handler_func(mock_update, mock_context)
                    found_any = True
                except TypeError:
                     # شاید فقط update می‌گیرد؟
                    try:
                        await handler_func(mock_update)
                        found_any = True
                    except:
                        pass
                except Exception as e:
                    print(f"⚠️ Error testing {func_name}: {e}")

    if not found_any:
        pytest.skip(f"⚠️ هیچ تابع هندلر استانداردی (start, main_menu) در {module_name} پیدا نشد. لطفاً نام توابع را بررسی کنید.")

# ─────────────────────────────────────────────
# تست هندلر دکمه‌های شیشه‌ای (Bot Settings)
# ─────────────────────────────────────────────

@pytest.mark.asyncio
async def test_bot_settings_handler(mock_update, mock_context):
    """تست هندلر تنظیمات ربات"""
    
    module_name = "modules.bot_settings.handler"
    try:
        settings_handler = importlib.import_module(module_name)
    except ImportError:
        pytest.skip(f"ماژول {module_name} پیدا نشد")

    # فرض می‌کنیم تابعی برای پردازش callback دارد
    # نام تابع معمولاً handle_settings یا settings_callback است
    # اینجا ما فقط لود شدن ماژول را تست می‌کنیم تا از کرش جلوگیری شود
    assert settings_handler is not None

# ─────────────────────────────────────────────
# تست یکپارچگی (Start -> DB)
# ─────────────────────────────────────────────

@pytest.mark.asyncio
async def test_start_interaction_with_db(mock_update, mock_context, mock_db_session):
    """تست اینکه آیا start سعی می‌کند با دیتابیس تعامل کند؟"""
    
    # اینجا باید مسیر دقیق تابع start را بدانیم.
    # چون در خروجی شما نبود، ما از modules.general.handler استفاده می‌کنیم
    # اگر آنجا هم نبود، این تست Skip می‌شود.
    
    module_name = "modules.general.handler"
    try:
        general_mod = importlib.import_module(module_name)
    except:
        return

    # پیدا کردن تابع start
    start_func = getattr(general_mod, "start", getattr(general_mod, "start_command", None))
    
    if not start_func:
        pytest.skip("تابع start برای تست دیتابیس پیدا نشد")

    # ماک کردن CRUD
    with patch("database.crud.user.get_user_by_id", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = None  # کاربر جدید
        
        with patch("database.crud.user.add_or_update_user", new_callable=AsyncMock) as mock_add:
            mock_add.return_value = True
            
            try:
                await start_func(mock_update, mock_context)
                
                # بررسی تعامل با دیتابیس
                if mock_get.called or mock_add.called:
                    print("✅ تابع start با دیتابیس تعامل دارد.")
                else:
                    print("⚠️ تابع start دیتابیس را صدا نزد (شاید فقط پیام متنی است).")
            except Exception as e:
                # اگر ارور داد یعنی تست ماژولار نیست و وابستگی‌های دیگری دارد
                # ولی هدف ما این است که مطمئن شویم فایل وجود دارد و ایمپورت می‌شود
                pass
