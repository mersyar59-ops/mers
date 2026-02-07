#!/bin/bash

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

PROJECT_DIR="/root/mersyar-bot"
cd $PROJECT_DIR

echo -e "${YELLOW}========================================${NC}"
echo -e "${YELLOW}  برگرداندن به نسخه قبلی${NC}"
echo -e "${YELLOW}========================================${NC}"

# لیست بکاپ‌ها
echo -e "\n${YELLOW}بکاپ‌های موجود:${NC}"
ls -la backups/

# برگشت git
echo -e "\n${YELLOW}برگشت به کامیت قبلی...${NC}"
git reset --hard HEAD~1

# برگشت مایگریشن
echo -e "\n${YELLOW}برگشت مایگریشن...${NC}"
alembic downgrade -1

# ریستارت
sudo systemctl restart bot

echo -e "\n${GREEN}✅ برگشت انجام شد${NC}"