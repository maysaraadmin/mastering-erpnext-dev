# Chapter 25: Advanced Bench — Commands, Architecture, and Process Management

## What is Bench?

**Bench** is Frappe's CLI tool that provides a unified way to manage Frappe applications, sites, and development workflows. It wraps multiple tools and services that power the Frappe ecosystem.

Key capabilities:
- Site management (create, backup, restore, manage multiple sites)
- App management (install, update, manage Frappe applications)
- Development tools (build assets, watch files, run servers)
- Database operations
- Testing framework
- Deployment

---

## Why Bench is Unix-Only

Bench is designed exclusively for Unix-like systems (Linux, macOS, FreeBSD) because:

- **Process forking**: Unix's efficient process creation model
- **Symbolic links**: Used for asset management
- **File permissions**: Proper security model
- **Shell environment**: Bash/Zsh scripting, environment variables
- **Package managers**: apt, brew, yum — Windows uses different systems

---

## What Happens When You Run `bench start`

When you run `bench start`, Frappe uses **Honcho** (a Python process manager inspired by Heroku's Foreman) to read the `Procfile` and start all services simultaneously.

### The Processes

#### 1. Redis Cache (`redis_cache`)
```bash
redis_cache: redis-server config/redis_cache.conf
```
- Port: 13000 (configurable)
- Stores: user sessions, page cache, API response cache, rate limiting counters

#### 2. Redis Queue (`redis_queue`)
```bash
redis_queue: redis-server config/redis_queue.conf
```
- Port: 11000 (configurable)
- Manages: background job queues, scheduled task data, inter-process communication, job status tracking

#### 3. Web Server
```bash
web: bench serve --port 8000
```
- **Development**: Werkzeug's built-in server (auto-reload, debugger, multi-threaded by default)
- **Production**: Gunicorn with multiple worker processes

Frappe is a **WSGI app** — it follows the WSGI protocol (Web Server Gateway Interface), the standard bridge between Python web apps and web servers.

```python
# Simplified from frappe/app.py
from werkzeug.serving import run_simple

def serve(port=8000, no_reload=False, no_threading=False, ...):
    run_simple(
        "0.0.0.0",
        int(port),
        application,                 # WSGI application
        use_reloader=not no_reload,  # restart on Python file changes
        use_debugger=True,
        threaded=not no_threading,   # threaded unless you pass --nothreading
    )
```

`bench serve --noreload --nothreading` turns the reloader and threading off, which is useful when attaching a debugger.

#### 4. SocketIO (Real-time)
```bash
socketio: node apps/frappe/socketio.js
```
- Provides WebSocket-based live updates
- Used for notifications, chats, progress indicators
- Architecture (v15): `Client ↔ SocketIO Server ↔ Redis Queue ↔ Web Server`. v14 uses a third Redis instance, `redis_socketio`, for this channel
- The Python web server publishes events to Redis; the Node.js SocketIO server subscribes and pushes to clients

#### 5. Task Scheduler
```bash
schedule: bench schedule
```
- Checks: "Is it time to run this task?"
- When scheduled time comes, puts the job into Redis Queue
- Workers then execute the job
- The scheduler only **enqueues** — it does not execute

#### 6. Asset Watcher (Development Only)
```bash
watch: bench watch
```
- Watches the JS/Vue/CSS/SCSS sources of every app and rebuilds the affected bundles (Chapter 23)
- It does **not** reload Python: that is done by the web server's own reloader
- Not part of a production setup — there you run `bench build` and restart after deploying

#### 7. Background Workers
```bash
worker: bench worker 1>> logs/worker.log 2>> logs/error.log
```
- Processes jobs from Redis queues using **RQ (Redis Queue)**
- Standard queues: `short`, `default`, `long` (additional queues can be defined under `workers` in `common_site_config.json`)
- Multiple workers can run in parallel

```bash
# One worker per queue
worker-short: bench worker --queue short
worker-default: bench worker --queue default
worker-long: bench worker --queue long
```

There is no `email` queue: outgoing email is sent by scheduled jobs that run on the standard queues.

### Where is the Database?

There is **no database process** in the Procfile. MariaDB/MySQL runs as its own independent service — Bench only connects to it. Each site gets its own database.

### Why Honcho?

Without Honcho, you'd need to open multiple terminal windows and run each service manually. Honcho gives you:
- **Centralized management**: one command starts everything
- **Unified logging**: all logs in one terminal with color-coded prefixes (`[web]`, `[redis_cache]`, etc.)
- **One Procfile**: the list of what runs lives in a single file
- **Graceful shutdown**: stopping `bench start` shuts down all processes together

---

## Custom Bench Commands

### What Are They?

Custom bench commands are your own CLI tools built on top of Frappe's bench. Instead of only using built-in commands, you can create new ones — like clearing a specific cache, generating reports, or listing all sites.

They're great for:
- Automating repetitive tasks
- Simplifying long console queries
- Giving your team handy shortcuts
- Sharing tools — anyone who installs your app gets the commands automatically

### How Command Discovery Works

Frappe automatically scans installed apps for a `commands.py` file:

```python
# From frappe/utils/bench_helper.py
def get_app_commands(app: str) -> dict:
    ret = {}
    try:
        app_command_module = importlib.import_module(f"{app}.commands")
    except ModuleNotFoundError:
        return ret
    
    for command in getattr(app_command_module, "commands", []):
        ret[command.name] = command
    return ret
```

### File Structure

```
apps/your_app/
├── your_app/
│   ├── __init__.py
│   └── commands.py    ← Commands go here
└── pyproject.toml
```

**NOT** in `apps/your_app/your_app/frappe/commands/commands.py`.

### Creating Your First Command

```python
# apps/my_app/my_app/commands.py
import click
from frappe.commands import pass_context

@click.command('hello')
@pass_context
def hello(context):
    """Say hello from My App"""
    click.echo("Hello from My Custom App!")

# This list is the discovery mechanism — Frappe reads it automatically
commands = [hello]
```

```bash
bench hello
# Output: Hello from My Custom App!
```

> Bench discovers commands from every app in the bench's `apps` folder (listed in `sites/apps.txt`). No restart is needed: each `bench` invocation is a new process.

### Command with Options and Site Context

`@pass_context` only hands you the parsed global options (which `--site` was given, `--verbose`, and so on). It does **not** connect to a site. A command that touches the database must initialise the site itself and clean up afterwards:

```python
import click
import frappe
from frappe.commands import get_site, pass_context

@click.command('user-info')
@click.option('--user', '-u', default='Administrator', help='Username to get info for')
@pass_context
def user_info(context, user):
    """Get user information"""
    site = get_site(context)      # raises a clear error if no site was given
    frappe.init(site=site)
    frappe.connect()
    try:
        user_doc = frappe.get_doc('User', user)
        click.echo(f"User: {user_doc.full_name}")
        click.echo(f"Email: {user_doc.email}")
        click.echo(f"Enabled: {user_doc.enabled}")
    except frappe.DoesNotExistError:
        click.echo(f"User '{user}' not found", err=True)
        raise click.Abort()
    finally:
        frappe.destroy()

commands = [user_info]
```

```bash
bench --site mysite.local user-info --user jane@example.com
```

### A Command That Writes Data

Commands run outside a web request, so nothing commits for you:

```python
@click.command("sync-data")
@click.option("--dry-run", is_flag=True, help="Preview without changes")
@click.option("--limit", default=100, help="Max records to process")
@pass_context
def sync_data(context, dry_run, limit):
    """Sync data from external source"""
    site = get_site(context)
    frappe.init(site=site)
    frappe.connect()
    try:
        records = frappe.get_all("MyDocType", limit=limit)
        for record in records:
            if not dry_run:
                process_record(record)
            click.echo(f"Processed: {record.name}")

        if dry_run:
            click.echo(f"Dry run: would sync {len(records)} records")
        else:
            frappe.db.commit()
            click.echo(f"Synced {len(records)} records")
    finally:
        frappe.destroy()

commands = [sync_data]
```

```bash
bench --site mysite.local sync-data --limit 500 --dry-run
```

### Command Groups (Subcommands)

```python
@click.group()
def my_app():
    """My App management commands"""
    pass

@my_app.command('create')
@click.option('--name', required=True)
def create(name):
    """Create something"""
    click.echo(f"Creating {name}")

@my_app.command('list')
def list_items():
    """List items"""
    click.echo("Listing items")

commands = [my_app]
```

```bash
bench my-app create --name test
bench my-app list
```

### Organizing Commands Across Files

When one file gets too long, turn `commands.py` into a package. Use either `commands.py` or a `commands/` directory — a module and a package of the same name cannot coexist.

```
apps/my_app/my_app/commands/
├── __init__.py
├── db_commands.py
└── file_commands.py
```

```python
# commands/db_commands.py
db_commands = [backup_db, restore_db]

# commands/file_commands.py
file_commands = [process_files, cleanup_files]

# commands/__init__.py
from .db_commands import db_commands
from .file_commands import file_commands

commands = db_commands + file_commands
```

There is no hook to register commands. Discovery is exactly what `get_app_commands()` above shows: Frappe imports `<app>.commands` and reads its `commands` list.

### Exit Codes

Scripts and CI rely on the exit code. Report failures on stderr and abort, so the command exits non-zero:

```python
    try:
        result = frappe.get_all("User", pluck="name")
        click.echo(f"Success: {len(result)} users found")
    except Exception as e:
        click.echo(f"Error: {e}", err=True)
        raise click.Abort()
    finally:
        frappe.destroy()
```

---

## Bench Command Reference

### Site Management
```bash
bench new-site mysite.local                    # Create new site
bench new-site mysite.local --install-app erpnext
bench use mysite.local                         # Set default site
bench drop-site oldsite.local --no-backup --force
bench reinstall --admin-password newpass123
bench migrate                                  # Run patches + schema updates
bench migrate --skip-failing
```

### App Management
```bash
bench get-app https://github.com/frappe/erpnext
bench get-app erpnext --branch version-15
bench install-app erpnext
bench uninstall-app custom-app --yes
bench list-apps
bench list-apps --format json
```

### Development
```bash
bench start                    # Start all services
bench serve --port 8001        # Start web server only
bench watch                    # Watch and compile assets
bench build                    # Compile JS/CSS assets
bench build --app erpnext --production
bench console                  # Interactive Python console
bench console --autoreload
```

### Database
```bash
bench mariadb                  # MariaDB console
bench db-console               # Auto-detect DB type
bench add-database-index --doctype "User" --column "email"
bench describe-database-table --doctype "User"
```

### Cache & Sessions
```bash
bench clear-cache
bench clear-website-cache
bench destroy-all-sessions --reason "Maintenance"
```

### User Management
```bash
bench add-user user@example.com --first-name "John" --add-role "System Manager"
bench set-password user@example.com newpassword123
bench set-admin-password newadminpass --logout-all-sessions
bench disable-user user@example.com
```

### Backup & Restore
```bash
bench backup
bench backup --with-files --compress
bench restore backup.sql
bench restore backup.sql --with-public-files public.tar --with-private-files private.tar
bench restore backup.sql --admin-password newpass --force
```

### Testing
```bash
bench run-tests
bench run-tests --app erpnext
bench run-tests --doctype "User" --coverage
bench run-tests --test "test_user_creation" --failfast
bench run-ui-tests erpnext --headless
```

### Utilities
```bash
bench execute frappe.get_doc --args "['User', 'Administrator']"
bench execute "myapp.utils.process_data" --kwargs "{'param1': 'value1'}"
bench browse --user Administrator
bench make-app /path/to/apps myapp
bench create-patch
```

### Configuration
```bash
bench set-config -g db_host localhost             # -g writes common_site_config.json
bench --site mysite.local set-config -p mute_emails 1   # -p parses the value (1 → integer)
bench show-config
bench show-config --format json
```

### Production & System
```bash
bench setup production
bench setup supervisor
bench setup nginx
bench setup redis
bench setup procfile
bench doctor                   # Show scheduler and background worker status
bench version                  # Show versions
bench update                   # Update all apps
bench update --apps erpnext    # Update selected apps
bench switch-to-branch version-15 frappe erpnext   # Change branch
```

---

## Backup and Restore Guide

### Creating Backups

```bash
# Basic backup (database only)
bench backup

# Full backup with files
bench backup --with-files --compress

# Backup specific DocTypes
bench backup --include "User,Sales Invoice"

# Backup to custom path
bench backup --backup-path /backups/
```

### Restoring Backups

```bash
# Restore database only
bench restore /path/to/backup.sql

# Restore with files
bench restore backup.sql \
  --with-public-files public.tar \
  --with-private-files private.tar

# Force restore (overwrite existing)
bench restore backup.sql --admin-password newpass --force
```

### Best Practices

1. **Always backup before** `bench migrate`, `bench update`, or any major change
2. **Test restores** on a staging server — a backup you've never tested is not a backup
3. **Automate backups** using the scheduler or cron
4. **Store backups offsite** — S3, Google Drive, etc.
5. **Encrypt backups** before they leave the server

---

## Production Setup with Gunicorn

By default, `bench start` uses Werkzeug's development server. For production:

```bash
# Configure workers in common_site_config.json (-g = bench-wide, -p = store as a number)
bench set-config -g -p gunicorn_workers 4
bench set-config -g -p webserver_port 8000

# Set up production (configures Gunicorn + Supervisor + Nginx)
sudo bench setup production [frappe-user]
```

Recommended workers: `2 × CPU cores + 1`

Chapter 28 covers the full production and Docker setup.

---

## Quick Reference Cheat Sheet

```bash
# Most used commands
bench start                    # Start everything
bench migrate                  # Apply patches + schema
bench build                    # Rebuild JS/CSS
bench clear-cache              # Clear all caches
bench backup                   # Create backup
bench console                  # Python REPL with Frappe context
bench doctor                   # Scheduler and worker status
bench version                  # Show versions
```

---

## Exercises

Try each exercise yourself first, then compare with the [solutions](SOLUTIONS.md).

**Exercise 25.1 — Read the Procfile.**
Starting state: a development bench started with `bench start`.
Acceptance criteria:
- For every line in your `Procfile` you can state what breaks, visibly, when that one process is stopped (verify by commenting each out in turn).
- You can show a background job sitting in a queue while the worker is stopped and being executed once it is started again.

**Exercise 25.2 — A site-aware command.**
Starting state: an app with no `commands.py`.
Acceptance criteria:
- `bench --site <site> count-docs --doctype "ToDo"` prints the number of records.
- Running it without a site, on a bench with no default site, prints a clear error and exits non-zero.
- An unknown DocType name prints an error on stderr and exits non-zero.
- The command leaves no open database connection (it calls `frappe.destroy()` on every path).

**Exercise 25.3 — Backup and restore drill.**
Starting state: a site with a few documents and at least one private file attachment.
Acceptance criteria:
- A full backup (database and files) is restored into a **second, new** site on the same bench.
- The documents, the attachment and a stored password field (for example an email account password) all work on the restored site.
- You can say which single value from `site_config.json` had to be carried over for the last point, and why (see Chapter 28).

---

**Next Chapter**: API Patterns — requests, responses, and error handling.
