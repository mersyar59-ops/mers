#!/bin/bash
# ==============================================================================
#  MERSYAR BOT - PROFESSIONAL DOCKER INSTALLER
#  Compatible with existing Marzban Panel
#  Version: 2.0.0
# ==============================================================================

set -euo pipefail

# --- Colors & Logging ---
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
CYAN='\033[0;36m'
NC='\033[0m'

log_info()    { echo -e "${BLUE}[INFO]${NC} $1"; }
log_success() { echo -e "${GREEN}[✓]${NC} $1"; }
log_warning() { echo -e "${YELLOW}[⚠]${NC} $1"; }
log_error()   { echo -e "${RED}[✗]${NC} $1"; }

# --- Static Config ---
PROJECT_DIR="/root/mersyar-docker"
CLI_PATH="/usr/local/bin/mersyar"
GITHUB_USER="mersyar59-ops"
GITHUB_REPO="mers"
BOT_PORT=8081


# --- Cleanup on Error ---
cleanup_on_error() {
    log_error "Installation failed! Rolling back..."
    cd /root
    if docker compose -f "$PROJECT_DIR/docker-compose.yml" ps &>/dev/null; then
        docker compose -f "$PROJECT_DIR/docker-compose.yml" down --remove-orphans 2>/dev/null || true
    fi
    if [[ -f "/etc/nginx/sites-enabled/mersyar" ]]; then
        rm -f /etc/nginx/sites-enabled/mersyar
        rm -f /etc/nginx/sites-available/mersyar
        systemctl reload nginx 2>/dev/null || true
    fi
    log_warning "Rollback complete. Fix the issue and try again."
    exit 1
}

# ==============================================================================
#                         VALIDATION FUNCTIONS
# ==============================================================================

validate_telegram_token() {
    local token="$1"
    if [[ ! "$token" =~ ^[0-9]+:[a-zA-Z0-9_-]+$ ]]; then
        return 1
    fi
    # Test token with Telegram API
    local response
    response=$(curl -s --max-time 10 "https://api.telegram.org/bot${token}/getMe" 2>/dev/null)
    if echo "$response" | grep -q '"ok":true'; then
        return 0
    fi
    return 1
}

validate_user_id() {
    local id="$1"
    if [[ "$id" =~ ^[0-9]+$ ]] && [[ "$id" -gt 0 ]]; then
        return 0
    fi
    return 1
}

validate_domain() {
    local domain="$1"
    if [[ "$domain" =~ ^[a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?(\.[a-zA-Z]{2,})+$ ]]; then
        return 0
    fi
    return 1
}

check_dns() {
    local domain="$1"
    local server_ip
    server_ip=$(curl -s --max-time 5 ifconfig.me 2>/dev/null || curl -s --max-time 5 icanhazip.com 2>/dev/null)
    local dns_ip
    dns_ip=$(dig +short "$domain" 2>/dev/null | head -1)
    
    if [[ "$server_ip" == "$dns_ip" ]]; then
        return 0
    fi
    return 1
}

check_port_available() {
    local port="$1"
    if ss -tlnp | grep -q ":${port} "; then
        return 1
    fi
    return 0
}

# ==============================================================================
#                         PRE-FLIGHT CHECKS
# ==============================================================================

preflight_checks() {
    log_info "Running pre-flight checks..."
    
    local errors=0
    
    # Check root
    if [[ $EUID -ne 0 ]]; then
        log_error "This script must be run as root"
        ((errors++))
    fi
    
    # Check OS
    if [[ ! -f /etc/os-release ]] || ! grep -qi "ubuntu\|debian" /etc/os-release; then
        log_warning "This script is optimized for Ubuntu/Debian"
    fi
    
    # Check Docker
    if ! command -v docker &>/dev/null; then
        log_warning "Docker not found - will be installed"
    else
        log_success "Docker is installed"
    fi
    
    # Check Nginx
    if ! command -v nginx &>/dev/null; then
        log_warning "Nginx not found - will be installed"
    else
        log_success "Nginx is installed"
    fi
    
    # Check port 8081
    if ! check_port_available $BOT_PORT; then
        log_error "Port $BOT_PORT is already in use"
        ss -tlnp | grep ":${BOT_PORT} "
        ((errors++))
    else
        log_success "Port $BOT_PORT is available"
    fi

    
    if [[ $errors -gt 0 ]]; then
        log_error "Pre-flight checks failed with $errors error(s)"
        exit 1
    fi
    
    log_success "All pre-flight checks passed!"
}

# ==============================================================================
#                         INSTALLATION
# ==============================================================================

install_dependencies() {
    log_info "Installing dependencies..."
    
    apt-get update -qq
    
    # Docker
    if ! command -v docker &>/dev/null; then
        log_info "Installing Docker..."
        curl -fsSL https://get.docker.com | sh
        systemctl enable docker
        systemctl start docker
    fi
    
    # Docker Compose Plugin
    if ! docker compose version &>/dev/null; then
        apt-get install -y docker-compose-plugin
    fi
    
    # Nginx (if not exists)
    if ! command -v nginx &>/dev/null; then
        apt-get install -y nginx
        systemctl enable nginx
    fi
    
    # Required tools
    apt-get install -y curl wget git dnsutils jq -qq
    
    log_success "Dependencies installed"
}

gather_information() {
    echo ""
    echo -e "${CYAN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
    echo -e "${CYAN}           MERSYAR BOT - CONFIGURATION${NC}"
    echo -e "${CYAN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
    echo ""
    
    # Bot Domain
    while true; do
        read -p "🌐 Enter bot subdomain (e.g., bot.yourdomain.com): " BOT_DOMAIN
        if validate_domain "$BOT_DOMAIN"; then
            if check_dns "$BOT_DOMAIN"; then
                log_success "Domain $BOT_DOMAIN points to this server"
                break
            else
                log_warning "Domain $BOT_DOMAIN does NOT point to this server"
                read -p "   Continue anyway? (y/n): " confirm
                [[ "$confirm" == "y" ]] && break
            fi
        else
            log_error "Invalid domain format"
        fi
    done
    
    # Telegram Bot Token
    while true; do
        read -p "🤖 Enter Telegram Bot Token: " TELEGRAM_BOT_TOKEN
        log_info "Validating token with Telegram API..."
        if validate_telegram_token "$TELEGRAM_BOT_TOKEN"; then
            log_success "Token is valid!"
            break
        else
            log_error "Invalid token or cannot connect to Telegram API"
        fi
    done
    
    # Admin User ID
    while true; do
        read -p "👤 Enter Admin Telegram User ID: " ADMIN_USER_ID
        if validate_user_id "$ADMIN_USER_ID"; then
            log_success "User ID format is valid"
            break
        else
            log_error "Invalid User ID (must be a positive number)"
        fi
    done
    
    # Support Username (optional)
    read -p "💬 Enter Support Username (optional, without @): " SUPPORT_USERNAME
    SUPPORT_USERNAME="${SUPPORT_USERNAME#@}"  # Remove @ if provided
    
    # Admin Email
    read -p "📧 Enter Admin Email (for notifications): " ADMIN_EMAIL
    
    echo ""
    log_info "Configuration Summary:"
    echo "  • Domain: $BOT_DOMAIN"
    echo "  • Admin ID: $ADMIN_USER_ID"
    echo "  • Support: ${SUPPORT_USERNAME:-Not set}"
    echo ""
    read -p "Continue with installation? (y/n): " confirm
    if [[ "$confirm" != "y" ]]; then
        log_info "Installation cancelled."
        exit 0
    fi
    return 0 
}

download_source() {
    log_info "Downloading source code..."
    
    mkdir -p "$PROJECT_DIR"
    cd "$PROJECT_DIR"
    
    # Get latest release tag
    local latest_tag
    latest_tag=$(curl -s "https://api.github.com/repos/${GITHUB_USER}/${GITHUB_REPO}/releases/latest" | jq -r '.tag_name // empty')
    
    if [[ -n "$latest_tag" ]]; then
        log_info "Downloading version $latest_tag..."
        export INSTALLED_VERSION="$latest_tag" 
        wget -q "https://github.com/${GITHUB_USER}/${GITHUB_REPO}/archive/refs/tags/${latest_tag}.tar.gz" -O latest.tar.gz
        tar -xzf latest.tar.gz --strip-components=1
        rm -f latest.tar.gz
        echo "$latest_tag" > VERSION
    else
        log_warning "No release found, cloning main branch..."
        export INSTALLED_VERSION="dev" 
        if [[ -d ".git" ]]; then
            git pull origin main
        else
            git clone "https://github.com/${GITHUB_USER}/${GITHUB_REPO}.git" .
        fi
        echo "dev" > VERSION
    fi
    
    # Make scripts executable
    chmod +x entrypoint.sh 2>/dev/null || true
    chmod +x mersyar 2>/dev/null || true
    
    log_success "Source code downloaded"
}

create_env_file() {
    log_info "Creating environment file..."
    
    cd "$PROJECT_DIR"
    
    # Preserve existing passwords if .env exists
    if [[ -f .env ]]; then
        DB_ROOT_PASSWORD=$(grep -oP 'DB_ROOT_PASSWORD="\K[^"]+' .env 2>/dev/null || true)
        DB_PASSWORD=$(grep -oP 'DB_PASSWORD="\K[^"]+' .env 2>/dev/null || true)
    fi
    
    # Generate new passwords if not existing
    DB_ROOT_PASSWORD="${DB_ROOT_PASSWORD:-$(openssl rand -base64 24 | tr -dc 'a-zA-Z0-9' | head -c 20)}"
    DB_PASSWORD="${DB_PASSWORD:-$(openssl rand -base64 24 | tr -dc 'a-zA-Z0-9' | head -c 20)}"
    WEBHOOK_SECRET=$(openssl rand -hex 32)
    
    cat > .env << EOF
# ===== Telegram Bot Settings =====
TELEGRAM_BOT_TOKEN="${TELEGRAM_BOT_TOKEN}"
AUTHORIZED_USER_IDS="${ADMIN_USER_ID}"
SUPPORT_USERNAME="${SUPPORT_USERNAME}"

# ===== Webhook Settings =====
BOT_DOMAIN="${BOT_DOMAIN}"
WEBHOOK_SECRET_TOKEN="${WEBHOOK_SECRET}"
BOT_PORT=${BOT_PORT}
WEBHOOK_PORT=${BOT_PORT}
WEBHOOK_LISTEN="0.0.0.0"

# ===== Database Settings =====
DB_HOST="db"
DB_NAME="mersyar_bot_db"
DB_USER="mersyar"
DB_PASSWORD="${DB_PASSWORD}"
DB_ROOT_PASSWORD="${DB_ROOT_PASSWORD}"

# ===== Admin =====
ADMIN_EMAIL="${ADMIN_EMAIL}"
EOF
    
    chmod 600 .env
    log_success "Environment file created"
}

create_docker_compose() {
    log_info "Creating docker-compose.yml..."
    
    cat > "$PROJECT_DIR/docker-compose.yml" << 'EOF'
services:
  bot:
    build: .
    container_name: mersyar
    restart: unless-stopped
    ports:
      - "127.0.0.1:8081:8081"
      - "127.0.0.1:8083:8083"
    env_file:
      - .env
    networks:
      - mersyar-net
    depends_on:
      db:
        condition: service_healthy
    healthcheck:
      test: ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:8081/health', timeout=5)"]
      interval: 30s
      timeout: 10s
      retries: 3
      start_period: 40s

  db:
    image: mysql:8.0
    container_name: mersyar-db
    restart: unless-stopped
    environment:
      MYSQL_ROOT_PASSWORD: ${DB_ROOT_PASSWORD}
      MYSQL_DATABASE: ${DB_NAME}
      MYSQL_USER: ${DB_USER}
      MYSQL_PASSWORD: ${DB_PASSWORD}
    volumes:
      - mysql_data:/var/lib/mysql
    networks:
      - mersyar-net
    healthcheck:
      test: ["CMD", "mysqladmin", "ping", "-h", "localhost", "-u", "root", "-p${DB_ROOT_PASSWORD}"]
      interval: 10s
      timeout: 5s
      retries: 5
      start_period: 30s

  phpmyadmin:
    image: phpmyadmin/phpmyadmin
    container_name: mersyar-pma
    restart: unless-stopped
    environment:
      PMA_HOST: db
      PMA_PORT: 3306
      MYSQL_ROOT_PASSWORD: ${DB_ROOT_PASSWORD}
    ports:
      - "127.0.0.1:8082:80"
    networks:
      - mersyar-net
    depends_on:
      db:
        condition: service_healthy

networks:
  mersyar-net:
    driver: bridge

volumes:
  mysql_data:
EOF
    
    log_success "docker-compose.yml created"
}
# ==============================================================================
#                         SSL CERTIFICATE MANAGEMENT
# ==============================================================================

get_ssl_certificate() {
    log_info "Obtaining SSL certificate for $BOT_DOMAIN..."
    
    # Install certbot if needed
    if ! command -v certbot &>/dev/null; then
        apt-get update -qq && apt-get install -y certbot
    fi
    
    # Stop nginx temporarily to free port 80
    systemctl stop nginx 2>/dev/null || true
    
    # Get certificate
    if certbot certonly --standalone -d "$BOT_DOMAIN" --email "$ADMIN_EMAIL" --agree-tos --non-interactive; then
        export SSL_CERT_PATH="/etc/letsencrypt/live/${BOT_DOMAIN}/fullchain.pem"
        export SSL_KEY_PATH="/etc/letsencrypt/live/${BOT_DOMAIN}/privkey.pem"
        log_success "SSL certificate obtained!"
        systemctl start nginx 2>/dev/null || true
        return 0
    else
        log_error "Failed to obtain SSL certificate!"
        systemctl start nginx 2>/dev/null || true
        return 1
    fi
}
configure_nginx() {
    log_info "Configuring Nginx..."
    
    local nginx_conf="/etc/nginx/sites-available/mersyar"
    
    cat > "$nginx_conf" << EOF
# Mersyar Bot - Nginx Configuration

server {
    listen 80;
    server_name ${BOT_DOMAIN};
    
    # Redirect HTTP to HTTPS
    location / {
        return 301 https://\$host\$request_uri;
    }
}

server {
    listen 443 ssl http2;
    server_name ${BOT_DOMAIN};
    
    # SSL Configuration
    ssl_certificate ${SSL_CERT_PATH};
    ssl_certificate_key ${SSL_KEY_PATH};
    
    # SSL Security Settings
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_ciphers ECDHE-ECDSA-AES128-GCM-SHA256:ECDHE-RSA-AES128-GCM-SHA256:ECDHE-ECDSA-AES256-GCM-SHA384:ECDHE-RSA-AES256-GCM-SHA384;
    ssl_prefer_server_ciphers off;
    ssl_session_cache shared:SSL:10m;
    ssl_session_timeout 1d;
    
    # phpMyAdmin with password protection
    location /phpmyadmin/ {
        auth_basic "phpMyAdmin - Login Required";
        auth_basic_user_file /etc/nginx/.htpasswd_pma;
        
        proxy_pass http://127.0.0.1:8082/;
        proxy_http_version 1.1;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;
        proxy_redirect / /phpmyadmin/;
    }
    
    # Panel Webhooks (Marzban, Pasargad)
    location /webhook/ {
        proxy_pass http://127.0.0.1:8083;
        proxy_http_version 1.1;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;
    }
    
    # Bot Webhook
    location / {
        proxy_pass http://127.0.0.1:${BOT_PORT};
        proxy_http_version 1.1;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;
        proxy_read_timeout 90;
        proxy_connect_timeout 90;
        proxy_send_timeout 90;
    }
}
EOF
    
    # Enable site
    ln -sf "$nginx_conf" /etc/nginx/sites-enabled/
    
    # Test configuration
    if nginx -t 2>&1; then
        systemctl reload nginx
        log_success "Nginx configured and reloaded"
    else
        log_error "Nginx configuration test failed!"
        rm -f /etc/nginx/sites-enabled/mersyar
        cleanup_on_error
    fi
}
# ==============================================================================
#                         PHPMYADMIN SECURE ACCESS
# ==============================================================================

configure_phpmyadmin_access() {
    log_info "Configuring secure phpMyAdmin access..."
    
    # نصب ابزار ساخت پسورد
    if ! command -v htpasswd &>/dev/null; then
        apt-get install -y apache2-utils -qq
    fi
    
    # ساخت یوزر و پسورد تصادفی
    local PMA_USER="admin"
    local PMA_PASS=$(openssl rand -base64 12 | tr -dc 'a-zA-Z0-9' | head -c 10)
    
    # ساخت فایل پسورد
    htpasswd -cb /etc/nginx/.htpasswd_pma "$PMA_USER" "$PMA_PASS"
    chmod 644 /etc/nginx/.htpasswd_pma
    chown root:www-data /etc/nginx/.htpasswd_pma
    
    # ذخیره در .env
    echo "" >> "$PROJECT_DIR/.env"
    echo "# ===== phpMyAdmin Access =====" >> "$PROJECT_DIR/.env"
    echo "PMA_USER=\"$PMA_USER\"" >> "$PROJECT_DIR/.env"
    echo "PMA_PASS=\"$PMA_PASS\"" >> "$PROJECT_DIR/.env"
    
    # ذخیره برای نمایش در show_completion
    export PMA_USER="$PMA_USER"
    export PMA_PASS="$PMA_PASS"
    
    log_success "phpMyAdmin secure access configured"
}
start_services() {
    log_info "Starting Docker services..."
    
    cd "$PROJECT_DIR"
    
    # Build and start
    if ! docker compose up -d --build; then
        log_error "Failed to start Docker services"
        cleanup_on_error
    fi
    
    log_info "Waiting for services to be ready..."
    sleep 15
    
    # Run migrations
    log_info "Running database migrations..."
    if ! docker compose exec -T bot alembic upgrade head 2>/dev/null; then
        log_warning "Migration failed, attempting auto-repair..."
        local latest_rev
        latest_rev=$(docker compose exec -T bot alembic heads 2>/dev/null | awk '{print $1}' | head -1)
        if [[ -n "$latest_rev" ]]; then
            docker compose exec -T bot alembic stamp "$latest_rev" 2>/dev/null || true
            docker compose exec -T bot alembic upgrade head 2>/dev/null || true
        fi
    fi
    
    log_success "Services started"
}

install_cli() {
    log_info "Installing CLI command..."
    
    # Always copy the install script itself as CLI
    cp -f "$PROJECT_DIR/docker-install.sh" "$CLI_PATH"
    chmod +x "$CLI_PATH"
    
    # Update PROJECT_DIR path in CLI
    sed -i "s|^PROJECT_DIR=.*|PROJECT_DIR=\"${PROJECT_DIR}\"|" "$CLI_PATH"
    
    hash -r 2>/dev/null || true
    
    log_success "CLI installed: Run 'mersyar' to manage"
}

health_check() {
    log_info "Running health checks..."
    
    local errors=0
    
    if docker ps --format '{{.Names}}' | grep -qx "mersyar"; then
        log_success "Bot container is running"
    else
        log_warning "Bot container is NOT running"
        ((errors++))
    fi
    
    if docker ps --format '{{.Names}}' | grep -qx "mersyar-db"; then
        log_success "Database container is running"
    else
        log_warning "Database container is NOT running"
        ((errors++))
    fi
    
    # Check Telegram webhook
    local webhook_info
    webhook_info=$(curl -s "https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/getWebhookInfo" 2>/dev/null)
    
    if echo "$webhook_info" | grep -q "\"url\":\"https://${BOT_DOMAIN}"; then
        log_success "Telegram webhook is configured"
    else
        log_warning "Telegram webhook may need manual setup"
    fi
    
    return $errors
}

show_completion() {
    echo ""
    echo -e "${GREEN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
    echo -e "${GREEN}        ✅ INSTALLATION COMPLETE!${NC}"
    echo -e "${GREEN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
    echo ""
    echo -e "  📦 Version:      ${CYAN}${INSTALLED_VERSION}${NC}"
    echo -e "  🌐 Bot URL:      ${CYAN}https://${BOT_DOMAIN}${NC}"
    echo -e "  📁 Project:      ${CYAN}${PROJECT_DIR}${NC}"
    echo ""
    echo -e "  ${YELLOW}━━━ phpMyAdmin Access ━━━${NC}"
    echo -e "  🗄️  URL:          ${CYAN}https://${BOT_DOMAIN}/phpmyadmin/${NC}"
    echo -e "  👤 Username:     ${CYAN}${PMA_USER}${NC}"
    echo -e "  🔑 Password:     ${CYAN}${PMA_PASS}${NC}"
    echo ""
    echo -e "  ${YELLOW}━━━ Database Credentials ━━━${NC}"
    echo -e "  Stored in .env file"
    echo -e "  View with: ${CYAN}cat ${PROJECT_DIR}/.env | grep PASSWORD${NC}"
    echo ""
    echo -e "  ${YELLOW}━━━ Management Commands ━━━${NC}"
    echo -e "    mersyar          - Open management menu"
    echo -e "    mersyar logs     - View bot logs"
    echo -e "    mersyar restart  - Restart bot"
    echo ""
    echo -e "${GREEN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
}

# ==============================================================================
#                         BACKUP & RESTORE
# ==============================================================================

setup_backup_job() {
    cd "$PROJECT_DIR"
    
    echo ""
    log_info "━━━ Automated Backup Setup ━━━"
    
    read -p "Enter backup interval in minutes (e.g., 1440 for daily): " INTERVAL
    read -p "Enter Telegram Bot Token for backups: " BACKUP_BOT_TOKEN
    read -p "Enter Telegram Chat ID for backups: " BACKUP_CHAT_ID
    
    if ! [[ "$INTERVAL" =~ ^[0-9]+$ ]] || [[ "$INTERVAL" -eq 0 ]]; then
        log_error "Invalid interval"
        return 1
    fi
    
    # Calculate cron schedule
    local cron_schedule
    if (( INTERVAL >= 1440 )); then
        cron_schedule="0 0 * * *"  # Daily at midnight
    elif (( INTERVAL >= 60 )); then
        local hours=$((INTERVAL / 60))
        cron_schedule="0 */${hours} * * *"
    else
        cron_schedule="*/${INTERVAL} * * * *"
    fi
    
    # Create backup script
    cat > "${PROJECT_DIR}/backup_script.sh" << EOF
#!/bin/bash
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin

BOT_TOKEN="${BACKUP_BOT_TOKEN}"
CHAT_ID="${BACKUP_CHAT_ID}"
PROJECT_DIR="${PROJECT_DIR}"

cd "\$PROJECT_DIR" || exit 1

TIMESTAMP=\$(date +%Y-%m-%d_%H-%M-%S)
BACKUP_FILE="mersyar_backup_\${TIMESTAMP}.tar.gz"

# Dump database
DB_PASS=\$(docker exec mersyar-db printenv MYSQL_ROOT_PASSWORD | tr -d '\r')
docker exec mersyar-db mysqldump -u root -p"\$DB_PASS" mersyar_bot_db > mersyar_db.sql

# Create archive
tar -czf "\$BACKUP_FILE" mersyar_db.sql .env

# Send to Telegram
curl -s -F "chat_id=\$CHAT_ID" -F "document=@\$BACKUP_FILE" -F "caption=📦 Mersyar Backup - \$TIMESTAMP" "https://api.telegram.org/bot\$BOT_TOKEN/sendDocument"

# Cleanup
rm -f mersyar_db.sql "\$BACKUP_FILE"
EOF
    
    chmod +x "${PROJECT_DIR}/backup_script.sh"
    
    # Add to cron
    (crontab -l 2>/dev/null | grep -v "mersyar_backup"; echo "${cron_schedule} ${PROJECT_DIR}/backup_script.sh # mersyar_backup") | crontab -
    
    log_success "Backup job scheduled!"
    
    read -p "Run test backup now? (y/n): " run_test
    [[ "$run_test" == "y" ]] && bash "${PROJECT_DIR}/backup_script.sh"
}

restore_backup() {
    echo ""
    log_info "━━━ Restore from Backup ━━━"
    
    read -p "Enter path to backup file (.tar.gz): " BACKUP_PATH
    
    if [[ ! -f "$BACKUP_PATH" ]]; then
        log_error "Backup file not found: $BACKUP_PATH"
        return 1
    fi
    
    cd "$PROJECT_DIR"
    
    log_info "Extracting backup..."
    tar -xzf "$BACKUP_PATH"
    
    if [[ -f "mersyar_db.sql" ]]; then
        log_info "Restoring database..."
        local db_pass
        db_pass=$(docker exec mersyar-db printenv MYSQL_ROOT_PASSWORD | tr -d '\r')
        docker exec -i mersyar-db mysql -u root -p"$db_pass" mersyar_bot_db < mersyar_db.sql
        rm -f mersyar_db.sql
        log_success "Database restored!"
    fi
    
    log_info "Restarting services..."
    docker compose restart bot
    
    log_success "Restore complete!"
}

# ==============================================================================
#                         MANAGEMENT MENU
# ==============================================================================

manage_bot() {
    while true; do
        echo ""
        echo -e "${CYAN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
        echo -e "${CYAN}           MERSYAR BOT - MANAGEMENT MENU${NC}"
        echo -e "${CYAN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
        echo ""
        echo "  1) 📋 View Bot Logs (Live)"
        echo "  2) 🔄 Restart Bot"
        echo "  3) ⏹️  Stop All Services"
        echo "  4) ▶️  Start All Services"
        echo "  5) ⬆️  Update Bot"
        echo "  6) 💾 Configure Automated Backups"
        echo "  7) 📥 Restore from Backup"
        echo "  8) 🔧 Re-run Installation"
        echo "  9) 🩺 Health Check"
        echo "  10) 🗑️  Uninstall (Complete Remove)"
        echo "  0) 🚪 Exit"
        echo ""
        read -p "Select option [0-10]: " choice
        
        cd "$PROJECT_DIR" 2>/dev/null || true
        
        case $choice in
            1)
                log_info "Showing logs (Ctrl+C to exit)..."
                docker compose logs -f bot
                ;;
            2)
                log_info "Restarting bot..."
                docker compose restart bot && log_success "Bot restarted"
                ;;
            3)
                log_info "Stopping all services..."
                docker compose down && log_success "Services stopped"
                ;;
            4)
                log_info "Starting all services..."
                docker compose up -d && log_success "Services started"
                ;;
            5)
                update_bot
                ;;
            6)
                setup_backup_job
                ;;
            7)
                restore_backup
                ;;
            8)
                read -p "Re-run installation? (y/n): " confirm
                [[ "$confirm" == "y" ]] && install_bot
                ;;
            9)
                health_check
                ;;
            
            10)
                uninstall_bot
                ;;
            0)
                echo "Goodbye!"
                exit 0
                ;;
            *)
                log_error "Invalid option"
                ;;
        esac
    done
}

update_bot() {
    log_info "Updating bot..."
    
    cd "$PROJECT_DIR"
    
    # Stop services
    docker compose down
    
    # Backup current .env
    cp .env .env.backup
    
    # Download latest
    download_source
    
    # Restore .env
    mv .env.backup .env
    
    # Rebuild and start
    docker compose up -d --build
    
    sleep 10
    
    # Run migrations
    docker compose exec -T bot alembic upgrade head 2>/dev/null || true
    
    log_success "Update complete!"
}

# ==============================================================================
#                         UNINSTALL / REMOVE BOT
# ==============================================================================

uninstall_bot() {
    echo ""
    log_warning "━━━ COMPLETE UNINSTALL ━━━"
    log_warning "This will permanently delete:"
    echo "  • All Docker containers (mersyar, mersyar-db, mersyar-pma)"
    echo "  • All Docker images and volumes"
    echo "  • Project folder ($PROJECT_DIR)"
    echo "  • Nginx configuration"
    echo "  • CLI command (mersyar)"
    echo "  • Backup cron jobs"
    echo ""
    log_info "Marzban files will NOT be touched."
    echo ""
    
    read -p "Are you sure you want to completely remove Mersyar Bot? (y/n): " confirm
    if [[ "$confirm" != "y" ]]; then
        log_info "Uninstall cancelled."
        return 0
    fi
    
    log_info "Stopping and removing Docker containers..."
    cd "$PROJECT_DIR" 2>/dev/null && docker compose down --volumes --remove-orphans 2>/dev/null || true
    
    log_info "Removing Docker images..."
    docker rmi $(docker images -q "mersyar*" 2>/dev/null) 2>/dev/null || true
    docker rmi $(docker images -q "*mersyar*" 2>/dev/null) 2>/dev/null || true
    
    log_info "Removing Nginx configuration..."
    rm -f /etc/nginx/sites-enabled/mersyar
    rm -f /etc/nginx/sites-available/mersyar
    systemctl reload nginx 2>/dev/null || true
    
    log_info "Removing cron jobs..."
    crontab -l 2>/dev/null | grep -v "mersyar_backup" | crontab - 2>/dev/null || true
    
    log_info "Removing CLI command..."
    rm -f "$CLI_PATH"
    hash -r 2>/dev/null || true
    
    log_info "Removing project folder..."
    rm -rf "$PROJECT_DIR"
    
    echo ""
    log_success "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    log_success "  Mersyar Bot completely removed!"
    log_success "  Marzban panel is safe and untouched."
    log_success "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    
    exit 0
}

# ==============================================================================
#                         MAIN INSTALLATION FLOW
# ==============================================================================

install_bot() {
    trap cleanup_on_error ERR
    
    echo ""
    echo -e "${CYAN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
    echo -e "${CYAN}     MERSYAR BOT - PROFESSIONAL DOCKER INSTALLER${NC}"
    echo -e "${CYAN}        Compatible with Marzban Panel${NC}"
    echo -e "${CYAN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
    echo ""
    
    preflight_checks
    install_dependencies
    gather_information
    download_source
    create_env_file
    create_docker_compose
    start_services
    get_ssl_certificate
    configure_phpmyadmin_access
    configure_nginx
    install_cli
    health_check || true
    show_completion
    
    trap - ERR
}

# ==============================================================================
#                              MAIN ENTRY
# ==============================================================================

main() {
    case "${1:-}" in
        --force-install)
            install_bot
            ;;
        logs)
            cd "$PROJECT_DIR" && docker compose logs -f bot
            ;;
        restart)
            cd "$PROJECT_DIR" && docker compose restart bot
            ;;
        stop)
            cd "$PROJECT_DIR" && docker compose down
            ;;
        start)
            cd "$PROJECT_DIR" && docker compose up -d
            ;;
        update)
            cd "$PROJECT_DIR" && update_bot
            ;;
        health)
            cd "$PROJECT_DIR" && health_check
            ;;
        uninstall|remove)
            uninstall_bot
            ;;
        *)
            if [[ -f "$PROJECT_DIR/docker-compose.yml" ]]; then
                manage_bot
            else
                install_bot
            fi
            ;;
    esac
}

main "$@"