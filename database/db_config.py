# FILE: database/db_config.py (FINAL, CLEANED & CORRECTED VERSION)

import os
from dotenv import load_dotenv

def _load_env():
    """
    Helper function to load the .env file from the project root.
    It's designed to be run once when the module is imported.
    """
    project_root = os.path.realpath(os.path.join(os.path.dirname(__file__), '..'))
    dotenv_path = os.path.join(project_root, '.env')
    if os.path.exists(dotenv_path):
        # override=True ensures that .env values are always preferred over system variables.
        load_dotenv(dotenv_path=dotenv_path, override=True)
    else:
        # This helps in debugging if the .env file is missing.
        print(f"Warning: .env file not found at {dotenv_path}")

# Load environment variables as soon as this module is imported.
_load_env()


def get_database_url() -> str:
    """
    Returns the ASYNCHRONOUS database URL for the main application (using aiomysql).
    حالا پورت رو هم می‌خونه!
    """
    db_user = os.getenv("DB_USER")
    db_pass = os.getenv("DB_PASSWORD", "")
    db_host = os.getenv("DB_HOST", "127.0.0.1")
    db_port = os.getenv("DB_PORT", "3306")  # ← این خط جدید اضافه شد
    db_name = os.getenv("DB_NAME")

    missing_vars = [var for var, val in {
        "DB_USER": db_user,
        "DB_NAME": db_name
    }.items() if not val]

    if missing_vars:
        raise ValueError(f"Database env variables not set for application: {', '.join(missing_vars)}")

    # پورت رو به URL اضافه می‌کنیم
    return f"mysql+aiomysql://{db_user}:{db_pass}@{db_host}:{db_port}/{db_name}"


def get_sync_database_url() -> str:
    db_user = os.getenv("DB_USER")
    db_pass = os.getenv("DB_PASSWORD", "")
    db_host = os.getenv("DB_HOST", "127.0.0.1")
    db_port = os.getenv("DB_PORT", "3306")  # ← این خط جدید
    db_name = os.getenv("DB_NAME")

    missing_vars = [var for var, val in {
        "DB_USER": db_user,
        "DB_NAME": db_name
    }.items() if not val]

    if missing_vars:
        raise ValueError(f"Database env variables not set for Alembic: {', '.join(missing_vars)}")

    return f"mysql+pymysql://{db_user}:{db_pass}@{db_host}:{db_port}/{db_name}"
