#!/bin/bash

# Mastering ERPNext Development - Chapter 2
# Professional Bench Setup Script
# Supports Ubuntu/Debian (including WSL) and macOS
#
# Optional environment variables:
#   DB_ROOT_PASSWORD  MariaDB root password to set (prompted for if unset)
#   ADMIN_PASSWORD    Administrator password for the site (default: admin, development only)

set -e

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Configuration
BENCH_NAME="frappe-bench"
FRAPPE_BRANCH="version-15"
ERPNEXT_BRANCH="version-15"
NODE_VERSION="18"
SITE_NAME="dev.local"
ADMIN_PASSWORD="${ADMIN_PASSWORD:-admin}"
DB_ROOT_PASSWORD="${DB_ROOT_PASSWORD:-}"

# Logging functions
log_info() {
    echo -e "${BLUE}[INFO]${NC} $1"
}

log_success() {
    echo -e "${GREEN}[SUCCESS]${NC} $1"
}

log_warning() {
    echo -e "${YELLOW}[WARNING]${NC} $1"
}

log_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

# Detect operating system
detect_os() {
    if [[ "$OSTYPE" == "linux-gnu"* ]]; then
        if [ -f /etc/debian_version ]; then
            OS="debian"
        else
            OS="unknown"
        fi
    elif [[ "$OSTYPE" == "darwin"* ]]; then
        OS="macos"
    else
        OS="unknown"
    fi
    
    log_info "Detected OS: $OS"
}

# Check system requirements
check_requirements() {
    log_info "Checking system requirements..."
    
    # Check RAM
    if [ "$OS" = "macos" ]; then
        RAM=$(sysctl -n hw.memsize | awk '{printf "%.0f", $1/1024/1024/1024}')
    else
        RAM=$(free -m | awk 'NR==2{printf "%.0f", $2/1024}')
    fi
    if [ "${RAM:-0}" -lt 4 ]; then
        log_warning "Less than 4GB RAM detected. Performance may be slow."
    else
        log_success "RAM: ${RAM}GB (OK)"
    fi
    
    # Check disk space (POSIX output, kilobytes -> GB)
    DISK_SPACE=$(df -Pk . | awk 'NR==2 {print int($4/1024/1024)}')
    if [ "$DISK_SPACE" -lt 20 ]; then
        log_warning "Less than 20GB free disk space. You may run out of space."
    else
        log_success "Disk space: ${DISK_SPACE}GB available (OK)"
    fi
}

# Install system dependencies
install_system_deps() {
    log_info "Installing system dependencies..."
    
    case "$OS" in
        "debian")
            sudo apt-get update
            sudo apt-get install -y \
                python3-dev python3-pip python3-venv pipx \
                python3-setuptools python3-wheel \
                git redis-server \
                build-essential libssl-dev libffi-dev \
                libjpeg-dev libpng-dev libwebp-dev \
                xvfb libfontconfig1 libxrender1 wkhtmltopdf \
                curl wget gnupg2 software-properties-common \
                mariadb-server mariadb-client
            ;;
        "macos")
            # Check if Homebrew is installed
            if ! command -v brew &> /dev/null; then
                log_info "Installing Homebrew..."
                /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
            fi
            
            brew update
            brew install python@3.10 pipx git redis mariadb
            brew install --cask wkhtmltopdf || log_warning "wkhtmltopdf not installed; PDF generation will not work"
            ;;
        *)
            log_error "Unsupported OS: $OS"
            exit 1
            ;;
    esac
    
    log_success "System dependencies installed"
}

# Configure MariaDB
configure_mariadb() {
    log_info "Configuring MariaDB..."
    
    # Start MariaDB service
    case "$OS" in
        "debian")
            # `service` also works on WSL installations without systemd
            sudo service mariadb start
            ;;
        "macos")
            brew services start mariadb
            ;;
    esac
    
    # Secure installation (non-interactive)
    sudo mysql -e "
        DELETE FROM mysql.user WHERE User='';
        DELETE FROM mysql.user WHERE User='root' AND Host NOT IN ('localhost', '127.0.0.1', '::1');
        DROP DATABASE IF EXISTS test;
        DELETE FROM mysql.db WHERE Db='test' OR Db='test\\_%';
        FLUSH PRIVILEGES;
    "
    
    # bench new-site connects as root with a password, so set one.
    # (bench creates a separate database user for every site by itself.)
    if [ -z "$DB_ROOT_PASSWORD" ]; then
        read -r -s -p "Choose a MariaDB root password: " DB_ROOT_PASSWORD
        echo
    fi
    if [ -z "$DB_ROOT_PASSWORD" ] || [[ "$DB_ROOT_PASSWORD" == *"'"* ]] || [[ "$DB_ROOT_PASSWORD" == *"\\"* ]]; then
        log_error "The MariaDB root password must not be empty or contain quotes or backslashes"
        exit 1
    fi
    sudo mysql -e "ALTER USER 'root'@'localhost' IDENTIFIED BY '$DB_ROOT_PASSWORD'; FLUSH PRIVILEGES;"
    
    log_success "MariaDB configured"
}

# Install Node.js dependencies
install_node_deps() {
    log_info "Installing Node.js dependencies..."
    
    # Distribution packages ship a Node.js that is too old for Frappe v15,
    # so install Node $NODE_VERSION with nvm
    export NVM_DIR="$HOME/.nvm"
    if [ ! -s "$NVM_DIR/nvm.sh" ]; then
        curl -o- https://raw.githubusercontent.com/nvm-sh/nvm/v0.39.7/install.sh | bash
    fi
    # nvm's own script is not written for `set -e`
    set +e
    . "$NVM_DIR/nvm.sh"
    nvm install "$NODE_VERSION"
    set -e
    
    # Install yarn globally (into the nvm-managed Node, no sudo needed)
    npm install -g yarn
    
    log_success "Node.js dependencies installed"
}

# Install Python dependencies
install_python_deps() {
    log_info "Installing the bench CLI..."
    
    # pipx keeps bench out of the system Python and puts it in ~/.local/bin,
    # so it is still available in new terminals
    pipx install frappe-bench
    pipx ensurepath
    export PATH="$HOME/.local/bin:$PATH"
    
    log_success "bench CLI installed"
}

# Create bench
create_bench() {
    log_info "Creating Frappe bench: $BENCH_NAME"
    
    # Check if bench already exists
    if [ -d "$BENCH_NAME" ]; then
        log_error "Directory '$BENCH_NAME' already exists. Move or remove it yourself, then re-run."
        exit 1
    fi
    
    # Initialize bench
    bench init "$BENCH_NAME" \
        --frappe-path https://github.com/frappe/frappe \
        --frappe-branch "$FRAPPE_BRANCH" \
        --python "$(which python3)"
    
    cd "$BENCH_NAME"
    
    # Change to bench directory for subsequent commands
    log_success "Bench created successfully"
}

# Install ERPNext
install_erpnext() {
    log_info "Installing ERPNext..."
    
    # Get ERPNext
    bench get-app https://github.com/frappe/erpnext --branch "$ERPNEXT_BRANCH"
    
    log_success "ERPNext installed"
}

# Create new site
create_site() {
    log_info "Creating new site..."
    
    # Create site
    bench new-site "$SITE_NAME" \
        --db-root-password "$DB_ROOT_PASSWORD" \
        --admin-password "$ADMIN_PASSWORD" \
        --install-app erpnext
    
    # Set as default site
    bench use "$SITE_NAME"
    
    log_success "Site created: $SITE_NAME"
    log_info "Access your site at: http://localhost:8000 (it is the bench's default site)"
}

# Setup development environment
setup_dev_env() {
    log_info "Setting up development environment..."
    
    # Enable developer mode
    bench --site "$SITE_NAME" set-config developer_mode 1
    
    log_success "Development environment configured"
}

# Create startup script
create_startup_script() {
    log_info "Creating startup script..."
    
    cat > start-bench.sh << 'EOF'
#!/bin/bash

# Frappe Bench Startup Script

cd "$(dirname "$0")"

echo "Starting Frappe development server at http://localhost:8000"
echo "Press Ctrl+C to stop"
bench start
EOF
    
    chmod +x start-bench.sh
    
    log_success "Startup script created: start-bench.sh"
}

# Create utility scripts
create_utility_scripts() {
    log_info "Creating utility scripts..."
    
    # Backup script
    cat > backup-site.sh << 'EOF'
#!/bin/bash

# Backup all sites in bench
cd "$(dirname "$0")"

BACKUP_DIR="backups/$(date +%Y%m%d_%H%M%S)"
mkdir -p "$BACKUP_DIR"

for config in sites/*/site_config.json; do
    site=$(basename "$(dirname "$config")")
    echo "Backing up $site..."
    bench --site "$site" backup --with-files --backup-path "$BACKUP_DIR"
done

echo "Backup completed: $BACKUP_DIR"
EOF
    
    chmod +x backup-site.sh
    
    # Update script
    cat > update-bench.sh << 'EOF'
#!/bin/bash

# Update bench and all apps
cd "$(dirname "$0")"

# bench update pulls every app, installs requirements, migrates all sites
# and rebuilds assets
echo "Updating bench..."
bench update

echo "Update completed!"
EOF
    
    chmod +x update-bench.sh
    
    log_success "Utility scripts created"
}

# Print next steps
print_next_steps() {
    echo
    log_success "Bench setup completed successfully!"
    echo
    echo "Next steps:"
    echo "1. cd $BENCH_NAME"
    echo "2. ./start-bench.sh"
    echo "3. Open http://localhost:8000 in your browser"
    echo "4. Login as Administrator with the admin password you chose"
    echo "   (open a new terminal first so that 'bench' and 'node' are on your PATH)"
    echo
    echo "Useful commands:"
    echo "- bench --site $SITE_NAME console   # Python console"
    echo "- bench --site $SITE_NAME doctor    # Scheduler and worker status"
    echo
    echo "For development:"
    echo "- bench new-app my_app         # Create new app"
    echo "- bench --site $SITE_NAME install-app my_app  # Install app"
    echo
}

# Main execution
main() {
    log_info "Starting Frappe Bench setup..."
    
    detect_os
    check_requirements
    
    if [ "$OS" == "unknown" ]; then
        log_error "Unsupported operating system"
        exit 1
    fi
    
    install_system_deps
    configure_mariadb
    install_node_deps
    install_python_deps
    create_bench
    install_erpnext
    create_site
    setup_dev_env
    create_startup_script
    create_utility_scripts
    print_next_steps
    
    log_success "Setup completed successfully!"
}

# Run main function
main "$@"
