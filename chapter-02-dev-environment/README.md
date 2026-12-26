# Chapter 2: The Professional Dev Environment

## 🎯 Learning Objectives

By the end of this chapter, you will master:

- **Why** Bench uses a multi-site architecture for development workflow
- **How** Bench commands work internally and when to use each
- **Professional Git workflow** for Frappe app development
- **Debugging and troubleshooting** techniques for complex issues
- **Performance optimization** of development environment
- **Production-ready** setup practices for team collaboration

## 📚 Chapter Topics

### 2.1 Understanding Bench Architecture

**Why Bench Uses Multi-Site Architecture**

A bench holds one copy of each app's code and any number of sites. Every site has its own database, files and `site_config.json`, so the same code can serve several isolated environments:

**The Professional Development Workflow:**

| Environment | Purpose | Database | Configuration |
|-------------|---------|----------|---------------|
| **dev.local** | Active development | Separate | Developer mode enabled |
| **test.local** | Feature testing | Separate | Test data fixtures |
| **staging.local** | Pre-production | Separate | Production-like config |
| **production** | Live system | Separate | A **separate bench/server** with developer mode off (see Chapter 17) |

**Why This Architecture Works:**

1. **Isolation**: Each site has its own database and configuration
2. **Consistency**: Same codebase runs across all environments
3. **Safety**: Development doesn't affect testing or production
4. **Portability**: Easy to move between environments

### 2.2 Bench Commands Deep Dive

#### Understanding Command Categories

**Architecture Commands:**
```bash
# These commands modify the bench structure
bench init <bench-name>              # Initialize new bench
bench new-app <app-name>             # Create new app
bench get-app <app-url>              # Install app from repository
bench remove-app <app-name>          # Remove app from bench
```

**Site Management Commands:**
```bash
# These commands operate on specific sites
bench new-site <site-name>           # Create new site
bench use <site-name>                # Switch active site
bench --site <site-name> <command>    # Run command on specific site
bench drop-site <site-name>          # Delete site
```

**Development Commands:**
```bash
# These commands manage the development server
bench start                          # Start all development processes (Ctrl+C stops them)
bench restart                        # Production only: restart supervisor/systemd processes
bench watch                          # Rebuild assets when files change
```

#### Frequently Used Options

```bash
# Get an app on a specific branch, also fetching the apps it requires
bench get-app https://github.com/frappe/erpnext --branch version-15 --resolve-deps

# Run only the migration step of an update (no pull, no build)
bench update --patch

# Migrate one site and continue past a failing patch (development only)
bench --site dev.local migrate --skip-failing

# Create a site. --db-root-password is the EXISTING MariaDB root password,
# not a new one. Omit the password options to be prompted instead.
bench new-site dev.local \
    --db-root-password '<mariadb-root-password>' \
    --admin-password '<choose-a-password>'

# Compressed backup, including files, to a chosen folder
bench --site dev.local backup --with-files --compress \
    --backup-path /backups/$(date +%Y%m%d)

# Restore a database backup together with its files, then migrate
bench --site dev.local restore /backups/20240110/database.sql.gz \
    --with-public-files /backups/20240110/files.tar \
    --with-private-files /backups/20240110/private-files.tar
bench --site dev.local migrate
```

#### Troubleshooting with Bench Commands

```bash
# List every available command, or the options of one command
bench --help
bench new-site --help

# Verbose output
bench --verbose start
bench --site dev.local --verbose migrate

# Scheduler and background-worker status for a site
bench --site dev.local doctor
bench --site dev.local show-pending-jobs

# Time a command
time bench --site dev.local migrate
```

#### Custom Bench Commands

An app can add its own `bench` commands. Bench imports `<app>.commands` and reads a module-level list named `commands` that contains click commands:

```python
# my_custom_app/commands/__init__.py
import click

import frappe
from frappe.commands import get_site, pass_context


@click.command("count-users")
@pass_context
def count_users(context):
    """Print the number of enabled users on the site."""
    frappe.init(site=get_site(context))
    frappe.connect()
    try:
        print(frappe.db.count("User", {"enabled": 1}))
    finally:
        frappe.destroy()


commands = [count_users]
```

```bash
bench --site dev.local count-users
```

For one-off automation a plain shell script around existing commands is often enough:


```bash
# Create custom bench script
cat > custom_bench.sh << 'EOF'
#!/bin/bash
# Custom bench operations

case "$1" in
    "setup-dev")
        bench new-site dev.local --admin-password admin
        bench --site dev.local install-app erpnext
        bench --site dev.local set-config developer_mode 1
        ;;
    "setup-test")
        bench new-site test.local --admin-password admin
        bench --site test.local install-app erpnext
        bench --site test.local set-config developer_mode 0
        ;;
    *)
        echo "Usage: $0 {setup-dev|setup-test}"
        exit 1
        ;;
esac
EOF

chmod +x custom_bench.sh
./custom_bench.sh setup-dev
```

### 2.3 Understanding Bench Directory Structure

```
frappe-bench/
├── apps/                    # Source code of every app on this bench
│   ├── frappe/             # Frappe framework
│   ├── erpnext/            # ERPNext application
│   └── my_custom_app/      # Your custom apps
├── sites/
│   ├── apps.txt            # Apps available on this bench
│   ├── common_site_config.json   # Settings shared by all sites
│   ├── assets/             # Built JS/CSS, shared by all sites
│   └── site1.local/
│       ├── site_config.json     # Settings for this site only
│       ├── private/        # Private files and backups
│       └── public/         # Public files
├── config/                 # redis_cache.conf, redis_queue.conf; nginx.conf and
│                           # supervisor.conf appear after `bench setup production`
├── logs/                   # Application logs
├── env/                    # Python virtual environment
└── Procfile                # Processes started by `bench start`
```

#### Key Files Explained

**`sites/common_site_config.json`** — bench-wide settings (ports, Redis URLs, worker counts):
```json
{
    "background_workers": 1,
    "file_watcher_port": 6787,
    "frappe_user": "frappe",
    "gunicorn_workers": 5,
    "redis_cache": "redis://127.0.0.1:13000",
    "redis_queue": "redis://127.0.0.1:11000",
    "serve_default_site": true,
    "socketio_port": 9000,
    "webserver_port": 8000
}
```

**`sites/site1.local/site_config.json`** — per-site settings. It holds the site's database credentials, so never commit it:
```json
{
    "db_name": "_1bd2e3294da19198",
    "db_password": "<generated>",
    "db_type": "mariadb",
    "developer_mode": 1
}
```


### 2.4 Git Integration

#### Setting Up Version Control

`bench new-app` already runs `git init` inside the new app folder, so you only need to add a remote:

```bash
cd apps/my_custom_app
git add .
git commit -m "Initial commit"
git remote add origin https://github.com/your-username/my_custom_app.git
git push -u origin HEAD
```

**Best Practices:**
```bash
# .gitignore inside the app
echo "*.pyc" >> .gitignore
echo "__pycache__/" >> .gitignore
echo "node_modules/" >> .gitignore

# Branch strategy
git checkout -b feature/new-doctype
git commit -am "Add new doctype"
git checkout main
git merge feature/new-doctype
```

### 2.5 Multiple Site Management

#### Development Workflow

**Create Development Sites:**
```bash
# Development site
bench new-site dev.local
bench --site dev.local install-app erpnext

# Testing site
bench new-site test.local
bench --site test.local install-app erpnext

# Staging site
bench new-site staging.local
bench --site staging.local install-app erpnext
```

**Site-Specific Configuration:**
```bash
# Switch between sites
bench use dev.local
bench use test.local

# Run commands on specific site
bench --site dev.local console
bench --site test.local migrate
```

#### Database Management

**Database Connections:**
```python
# In bench console
frappe.db.get_value('User', 'Administrator', 'email')
frappe.get_all('DocType', filters={'module': 'Core'})
```

**Backup and Restore:**
```bash
# Backup site
bench --site dev.local backup --with-files

# Restore from backup
bench --site dev.local restore /path/to/backup.sql
```

### 2.6 VS Code Configuration

#### Recommended Extensions

```json
{
    "recommendations": [
        "ms-python.python",
        "ms-python.debugpy",
        "ms-python.black-formatter",
        "redhat.vscode-yaml"
    ]
}
```

#### Workspace Settings

Open the bench folder (`frappe-bench/`) as the workspace.

**`.vscode/settings.json`:**
```json
{
    "python.defaultInterpreterPath": "${workspaceFolder}/env/bin/python",
    "[python]": {
        "editor.defaultFormatter": "ms-python.black-formatter",
        "editor.formatOnSave": true
    },
    "files.exclude": {
        "**/__pycache__": true,
        "**/node_modules": true
    },
    "search.exclude": {
        "**/env": true,
        "**/node_modules": true,
        "sites/assets": true
    }
}
```

**`.vscode/launch.json`** — runs the web server under the debugger. Comment out the `web:` line in `Procfile` first so `bench start` does not also bind port 8000:
```json
{
    "version": "0.2.0",
    "configurations": [
        {
            "name": "Bench Web",
            "type": "debugpy",
            "request": "launch",
            "program": "${workspaceFolder}/apps/frappe/frappe/utils/bench_helper.py",
            "args": ["frappe", "serve", "--port", "8000", "--noreload", "--nothreading"],
            "python": "${workspaceFolder}/env/bin/python",
            "cwd": "${workspaceFolder}/sites",
            "env": {"DEV_SERVER": "1"}
        }
    ]
}
```

#### Debugging Setup

**Python Debugging:**
```python
# In your custom app code
import frappe

frappe.logger().debug("Debug message")

# breakpoint() needs an interactive terminal. `bench start` does not give the
# web process one, so run `bench serve` in its own terminal (or use the
# launch.json above) while debugging.
breakpoint()
```

**JavaScript Debugging:**
```javascript
// In client scripts
console.log("Debug:", frm.doc);
debugger; // Browser breakpoint
```

### 2.7 Testing the Book's Code with frappe_docker

If you already have ERPNext running via [frappe_docker](https://github.com/frappe/frappe_docker), use the scripts in `environment/` to install and test all three project apps without touching your bench setup.

#### Step 1 — Find your container and site name

```bash
# List running containers — look for the 'backend' service
docker ps --format "table {{.Names}}\t{{.Status}}"

# Find your site name (usually 'frontend' in frappe_docker)
docker exec backend bash -c \
    "ls /home/frappe/frappe-bench/sites | grep -v assets | grep -v apps.txt"
```

#### Step 2 — Install all three apps

```bash
# From the repo root:
bash environment/install-book-apps.sh frontend backend
```

This copies the app source, pip-installs it, registers it in bench, runs `install-app`, and migrates.

#### Step 3 — Run the test suite

```bash
# All apps:
bash environment/run-tests.sh frontend backend

# One app only:
bash environment/run-tests.sh frontend backend asset_management_app
```

#### Step 4 — Interactive testing via bench console

```bash
bash environment/console.sh frontend backend
```

Inside the console you can test any chapter's code directly:

```python
# Chapter 6 — ORM examples
frappe.get_all('Asset', filters={'status': 'In Stock'}, fields=['name', 'asset_name'])
```

#### Sync code changes without reinstalling

After editing any Python file locally, sync it into the container and restart workers:

```bash
# Sync one app
docker cp projects/asset_management/. \
    backend:/home/frappe/frappe-bench/apps/asset_management_app/

# Restart the container to pick up changes (there is no supervisor inside
# frappe_docker containers, so `bench restart` does not apply)
docker restart backend
```

### 2.8 First 10 Commands Every Frappe Developer Should Know

```bash
# 1. Start the development server (foreground, all services)
bench start

# 2. Serve only the web process on a specific port (no workers/scheduler)
#    Use this when you only need HTTP responses and want a lighter process.
bench serve --port 8000

# bench start  vs  bench serve
# ─────────────────────────────
# bench start   → runs everything in the Procfile: web server, Redis,
#                 workers, scheduler, socket.io and the asset watcher
#                 Use for full local development (background jobs, real-time)
# bench serve   → runs only the development web server
#                 Use for quick API testing or when workers are not needed

# 3. Open an interactive Python console with full Frappe context loaded
bench --site dev.local console
# Inside the console:
# >>> frappe.get_doc('Customer', 'CUST-00001')
# >>> frappe.db.count('Sales Order')

# 4. Run all pending database migrations (after pulling new code or adding fields)
bench --site dev.local migrate

# 5. Clear all caches (Redis + file-based)
bench --site dev.local clear-cache

# 6. Clear website cache only (useful after template changes)
bench --site dev.local clear-website-cache

# 7. Production only: restart the supervisor/systemd-managed processes
bench restart

# 8. Rebuild JS/CSS assets (required after editing public/ files)
bench build --app my_custom_app

# 9. Run the test suite for a specific app
bench --site dev.local run-tests --app my_custom_app

# 10. Execute a one-off Python function (useful for data fixes)
bench --site dev.local execute my_custom_app.utils.fix_data
```

#### Key Concepts

- `bench start` is your daily driver — it wires up all services via `Procfile`.
- `bench serve` is a lightweight alternative when you only need HTTP (no background jobs).
- Always run `bench migrate` after pulling upstream changes that include schema updates.
- `bench clear-cache` is the first thing to try when you see stale data or unexpected UI behaviour.
- `bench restart` applies to production (supervisor/systemd). In development `bench start` reloads the web process when Python files change; restart it yourself after editing `hooks.py` if a change is not picked up.


### 2.9 Frappe Installation: Step-by-Step

The complete installation sequence for Ubuntu/Debian:

```bash
# 1. Update system
sudo apt-get update -y && sudo apt-get upgrade -y

# 2. Install Git
sudo apt-get install git

# 3. Install Python (v15 needs Python 3.10 or newer)
sudo apt-get install python3-dev python3-venv python3-pip python3-setuptools
sudo apt-get install software-properties-common

# 4. Install MariaDB
sudo apt install mariadb-server mariadb-client
sudo mysql_secure_installation
# Prompts: unix_socket=Y, change root password=Y, remove anonymous=Y,
#          disallow remote root=Y, remove test db=Y, reload privileges=Y

# 5. Configure MariaDB for utf8mb4
sudo nano /etc/mysql/my.cnf
# Add at end of file:
# [mysqld]
# character-set-client-handshake = FALSE
# character-set-server = utf8mb4
# collation-server = utf8mb4_unicode_ci
# [mysql]
# default-character-set = utf8mb4
sudo service mysql restart

# 6. Install Redis
sudo apt-get install redis-server

# 7. Install wkhtmltopdf and other packages. Ubuntu's own wkhtmltopdf package lacks the
#    patched Qt and drops headers and footers from PDFs, so use the upstream build.
sudo apt-get install xvfb libfontconfig wget
wget https://github.com/wkhtmltopdf/packaging/releases/download/0.12.6.1-3/wkhtmltox_0.12.6.1-3.jammy_amd64.deb
sudo apt-get install ./wkhtmltox_0.12.6.1-3.jammy_amd64.deb
sudo apt-get install libmysqlclient-dev

# 8. Install Node.js 18 via nvm, then yarn
curl -o- https://raw.githubusercontent.com/nvm-sh/nvm/v0.39.7/install.sh | bash
source ~/.nvm/nvm.sh
nvm install 18
npm install -g yarn

# 9. Install Frappe Bench (pipx keeps it out of the system Python,
#    which newer Ubuntu/Debian releases protect against `sudo pip`)
sudo apt-get install pipx
pipx ensurepath
pipx install frappe-bench

# 10. Initialize bench
bench init --frappe-branch version-15 frappe-bench
cd frappe-bench

# 11. Create a site
bench new-site mysite.local
bench --site mysite.local enable-scheduler
bench --site mysite.local set-maintenance-mode off
# Only if you need Server Scripts: they let System Managers run Python from the browser.
# The key is read from common_site_config.json, so -g is required.
bench set-config -g server_script_enabled true

# 12. Enable developer mode (dev machines only)
bench set-config -g developer_mode true

# 13. Add site to hosts and start
bench --site mysite.local add-to-hosts
bench start
```

### 2.10 Bench Command Reference

Bench is Frappe's CLI tool — a wrapper around multiple services that power the ecosystem. It runs exclusively on Unix-like systems (Linux, macOS) due to process forking, symbolic links, and shell environment requirements.

**Site Management:**
```bash
bench new-site mysite.local                    # Create new site
bench new-site mysite.local --install-app erpnext  # Create + install app
bench use mysite.local                         # Set default site
bench drop-site mysite.local --no-backup       # Remove site
bench reinstall --admin-password newpass       # Wipe and reinstall
bench migrate                                  # Run DB migrations + patches
bench --site mysite.local add-to-hosts         # Add to /etc/hosts
```

**App Management:**
```bash
bench get-app https://github.com/frappe/erpnext  # Download app
bench get-app erpnext --branch version-15        # Specific branch
bench install-app erpnext                        # Install to current site
bench uninstall-app myapp --yes                  # Remove from site
bench list-apps                                  # List installed apps
```

**Development:**
```bash
bench start          # Start all services (dev)
bench serve          # Start web server only
bench watch          # Watch + compile assets
bench build          # Compile JS/CSS assets
bench build --app myapp --production  # Production build
bench console        # Interactive Python console
bench execute "frappe.get_doc('User', 'Administrator')"  # Run Python
```

**Database:**
```bash
bench mariadb                                    # MariaDB console
bench db-console                                 # Auto-detect DB type
bench add-database-index --doctype "User" --column "email"
bench describe-database-table --doctype "User"
```

**Cache & Users:**
```bash
bench clear-cache                                # Clear all caches
bench clear-website-cache                        # Website cache only
bench destroy-all-sessions --reason "Maintenance"
bench set-admin-password newpass --logout-all-sessions
bench add-user user@example.com --add-role "System Manager"
```

**Backup & Restore:**
```bash
bench backup --with-files --compress
bench restore backup.sql --with-public-files public.tar
bench restore backup.sql --admin-password newpass --force
```

**Testing:**
```bash
bench run-tests --app myapp
bench run-tests --doctype "Sales Invoice" --coverage
bench run-ui-tests myapp --headless
```

**Production Setup:**
```bash
bench setup production    # Configure nginx + supervisor
bench setup nginx         # Nginx config only
bench setup supervisor    # Supervisor config only
bench setup redis         # Redis config
bench doctor              # System health check
bench version             # Show all versions
bench update --apps erpnext # Update specific app
```

**Configuration:**
```bash
bench set-config db_host localhost
bench set-config redis_cache redis://localhost:13000
bench set-config --global developer_mode true
bench show-config --format json
```

**Quick reference cheat sheet:**
```bash
# Daily dev workflow
bench start                    # Start everything
bench clear-cache              # Fix stale data/UI
bench migrate                  # After schema changes
# After hooks.py changes: stop and rerun `bench start` (`bench restart` is for production)

# Troubleshooting
bench doctor                   # Check system health
bench clear-cache              # First thing to try
tail -f logs/frappe.log        # Watch logs
bench mariadb                  # Direct DB access
```

### 2.11 What Happens When You Run `bench start`

`bench start` uses **Honcho** (a Python process manager inspired by Heroku's Foreman) to read the `Procfile` and start all services simultaneously.

**The Procfile defines these processes** (exact lines vary slightly between bench versions):

```
redis_cache: redis-server config/redis_cache.conf
redis_queue: redis-server config/redis_queue.conf
web:         bench serve --port 8000
socketio:    node apps/frappe/socketio.js
watch:       bench watch
schedule:    bench schedule
worker:      bench worker
```

**What each process does:**

| Process | Purpose | Notes |
|---------|---------|-------|
| `web` | HTTP server — `bench serve` runs the Werkzeug development server | Port 8000 |
| `redis_cache` | Sessions, page cache, API response cache | Port 13000 |
| `redis_queue` | Background job queues, inter-process comms | Port 11000 |
| `socketio` | WebSocket real-time updates (Node.js) | Notifications, progress |
| `schedule` | Enqueues cron jobs into Redis queue | Does NOT execute jobs |
| `worker` | Executes jobs from Redis queue | RQ (Redis Queue) workers |
| `watch` | Watches files, rebuilds assets on change | Dev only |

**Key architecture insight — the database is NOT in the Procfile:**
```
MariaDB runs as its own independent system service.
Bench connects to it; it doesn't manage it.
Each site gets its own database.
```

**How SocketIO works (real-time is served by a separate Node.js process):**
```
Client ←→ SocketIO Server (Node.js) ←→ Redis Queue ←→ Python Web Server
```
The Python server publishes events to Redis. The Node.js SocketIO server subscribes to Redis and pushes events to connected clients.

**Scheduler vs Worker distinction:**
```python
# Scheduler: only enqueues jobs at the right time
# Worker: actually executes the jobs

# Scheduler puts job in queue:
frappe.enqueue("myapp.tasks.send_report", queue="long")

# Worker picks it up and runs it:
# bench worker --queue long
```

**Production vs Development:**
- Dev: Werkzeug (one process, threaded, auto-reload, debugger)
- Prod: Gunicorn (multi-process, no debugger)

`bench setup production` writes the supervisor and nginx configuration for this. The number of Gunicorn workers comes from `gunicorn_workers` in `common_site_config.json`, which bench initialises to (2 × CPU cores) + 1.

## 🛠️ Practical Exercises

Try each exercise yourself first, then compare with the [solutions](SOLUTIONS.md).

### Exercise 2.1: Complete Bench Setup

**Starting state:** a fresh Ubuntu 22.04 machine (or WSL) with nothing installed.

Follow section 2.9, then get ERPNext and install it on a new site.

**Done when:** `bench --site dev.local list-apps` prints `frappe` and `erpnext`, `bench start` runs without errors, and you can log in at `http://dev.local:8000` as Administrator.

### Exercise 2.2: App Development Workflow

**Starting state:** the bench from Exercise 2.1 with developer mode enabled and two sites (`dev.local`, `test.local`).

Create an app with `bench new-app`, install it on `dev.local`, add one DocType through the Desk UI, commit, then install the app on `test.local`.

**Done when:** `git log` in the app shows a commit containing the DocType's `.json` file, and after `bench --site test.local install-app <app>` the DocType's list view opens on `test.local` too.

### Exercise 2.3: VS Code Configuration

**Starting state:** the bench folder opened in VS Code with the settings from section 2.6.

Start the "Bench Web" launch configuration and set a breakpoint in a controller's `validate` method.

**Done when:** saving a document in the browser stops at your breakpoint and you can inspect `self` in the debugger; a `debugger;` statement in a client script stops in the browser dev tools.

## 🚀 Common Issues & Solutions

**Problem:** `pip install frappe-bench` fails with "externally-managed-environment"
```bash
# Solution: install bench with pipx instead of the system pip
pipx install frappe-bench
```

**Problem:** Redis connection refused when running bench commands
```bash
# Solution: bench's own Redis instances are started by `bench start`.
# Keep it running in another terminal, then retry.
bench start
```

**Problem:** Stale data or assets in the browser
```bash
bench --site dev.local clear-cache
bench build --app my_custom_app
```

**Problem:** Migration failures
```bash
# Read the traceback printed by migrate; it names the failing patch or DocType
bench --site dev.local migrate
# Background-job errors are in the worker log
tail -n 100 logs/worker.error.log
```

## 📖 Further Reading

- [Bench Documentation](https://docs.frappe.io/framework/user/en/bench)
- [Installation](https://docs.frappe.io/framework/user/en/installation)
- [Debugging](https://docs.frappe.io/framework/user/en/debugging)

## 🎯 Chapter Summary

A professional development environment is crucial for productive ERPNext development. Key takeaways:

- **Bench** is the command-line tool for managing Frappe applications
- **Multiple sites** allow proper development workflow
- **Git integration** ensures version control and collaboration
- **VS Code setup** provides optimal development experience
- **Understanding directory structure** helps in troubleshooting

---

**Next Chapter**: Understanding the anatomy of a Frappe application.

