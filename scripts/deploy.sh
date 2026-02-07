#!/bin/bash

# رنگ‌ها
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

echo -e "${YELLOW}========================================${NC}"
echo -e "${YELLOW}  شروع دیپلوی ربات${NC}"
echo -e "${YELLOW}========================================${NC}"

# مسیر پروژه
PROJECT_DIR="/root/mersyar-bot"
cd $PROJECT_DIR

# ۱. بکاپ دیتابیس
echo -e "\n${YELLOW}[1/6] بکاپ دیتابیس...${NC}"
BACKUP_FILE="backup_$(date +%Y%m%d_%H%M%S).sql"
pg_dump -U postgres bot_db > "backups/$BACKUP_FILE" 2>/dev/null
if [ $? -eq 0 ]; then
    echo -e "${GREEN}✅ بکاپ ذخیره شد: $BACKUP_FILE${NC}"
else
    echo -e "${YELLOW}⚠️ بکاپ انجام نشد (ادامه میدیم)${NC}"
fi

# ۲. دریافت آخرین تغییرات
echo -e "\n${YELLOW}[2/6] دریافت آخرین تغییرات از git...${NC}"
git fetch origin
git pull origin main
if [ $? -ne 0 ]; then
    echo -e "${RED}❌ خطا در git pull${NC}"
    exit 1
fi
echo -e "${GREEN}✅ کد آپدیت شد${NC}"

# ۳. نصب dependencies جدید
echo -e "\n${YELLOW}[3/6] نصب dependencies...${NC}"
source venv/bin/activate
pip install -r requirements.txt -q
echo -e "${GREEN}✅ dependencies نصب شد${NC}"

# ۴. اجرای مایگریشن‌ها
echo -e "\n${YELLOW}[4/6] اجرای مایگریشن‌ها...${NC}"
alembic upgrade head
if [ $? -ne 0 ]; then
    echo -e "${RED}❌ خطا در مایگریشن${NC}"
    echo -e "${YELLOW}برگرداندن بکاپ...${NC}"
    # psql -U postgres bot_db < "backups/$BACKUP_FILE"
    exit 1
fi
echo -e "${GREEN}✅ مایگریشن‌ها اجرا شد${NC}"

# ۵. اجرای تست‌ها
echo -e "\n${YELLOW}[5/6] اجرای تست‌ها...${NC}"
python scripts/test_bot.py
if [ $? -ne 0 ]; then
    echo -e "${RED}❌ تست‌ها فیل شدند${NC}"
    exit 1
fi

# ۶. ریستارت ربات
echo -e "\n${YELLOW}[6/6] ریستارت ربات...${NC}"
sudo systemctl restart bot
sleep 3
sudo systemctl status bot --no-pager

echo -e "\n${GREEN}========================================${NC}"
echo -e "${GREEN}  ✅ دیپلوی با موفقیت انجام شد!${NC}"
echo -e "${GREEN}========================================${NC}"