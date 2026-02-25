#!/bin/bash
set -e

GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m'

echo -e "${YELLOW}--- ⏳ Waiting for Database Connection... ---${NC}"

python -c "
import socket, os, time, sys
host = os.environ.get('DB_HOST', 'db')
port = 3306
max_retries = 30
for i in range(max_retries):
    try:
        with socket.create_connection((host, port), timeout=2):
            print('✅ Database is ready!')
            sys.exit(0)
    except (OSError, ConnectionRefusedError):
        print(f'⚠️  Database not ready ({i+1}/{max_retries})...')
        time.sleep(2)
print('❌ Database connection failed!')
sys.exit(1)
"

echo -e "${GREEN}--- 🔄 Checking Database State... ---${NC}"

# Check if this is a fresh install (no tables exist)
FRESH_INSTALL=$(python -c "
import os
import pymysql

conn = pymysql.connect(
    host=os.environ.get('DB_HOST', 'db'),
    user=os.environ.get('DB_USER', 'root'),
    password=os.environ.get('DB_PASSWORD', ''),
    database=os.environ.get('DB_NAME', 'mersyar_bot_db')
)
cursor = conn.cursor()
cursor.execute('SHOW TABLES')
tables = cursor.fetchall()
conn.close()

# If no tables or only alembic_version exists, it's fresh
if len(tables) == 0:
    print('fresh')
elif len(tables) == 1 and tables[0][0] == 'alembic_version':
    print('fresh')
else:
    print('existing')
")

if [ "$FRESH_INSTALL" = "fresh" ]; then
    echo -e "${YELLOW}--- 🆕 Fresh Installation Detected ---${NC}"
    echo -e "${GREEN}--- 📦 Creating Tables from Models... ---${NC}"
    
    # Create all tables directly from SQLAlchemy models
    python -c "
import asyncio
from database.models import Base
from database.db_config import get_database_url
from sqlalchemy.ext.asyncio import create_async_engine

async def create_tables():
    engine = create_async_engine(get_database_url())
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    await engine.dispose()
    print('✅ All tables created successfully!')

asyncio.run(create_tables())
"
    
    # Stamp the latest migration as applied (skip running them)
    echo -e "${GREEN}--- 🏷️ Stamping Migration Head... ---${NC}"
    alembic stamp head
    
    echo -e "${GREEN}--- ✅ Fresh Install Complete ---${NC}"
else
    echo -e "${GREEN}--- 📦 Existing Database - Running Migrations... ---${NC}"
    
    if alembic upgrade head; then
        echo -e "${GREEN}--- ✅ Migration Successful ---${NC}"
    else
        echo -e "${RED}--- ❌ Migration Failed! Check logs and fix manually. ---${NC}"
        exit 1
    fi
fi

echo -e "${GREEN}--- 🚀 Starting Bot ---${NC}"
exec "$@"