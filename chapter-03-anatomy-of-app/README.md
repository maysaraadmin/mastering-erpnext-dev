# Chapter 3: Anatomy of an App

## 🎯 Learning Objectives

By the end of this chapter, you will master:

- **How** Frappe's app architecture enables modular development
- **Why** hooks are the central integration point for framework functionality
- **When** to use different hook types for optimal performance
- **How** the patch system manages database schema evolution
- **Advanced fixture patterns** for configuration management
- **Performance optimization** of app structure and asset loading

## 📚 Chapter Topics

### 3.1 Understanding Frappe's App Architecture

**The Modular Design Philosophy**

Frappe's app architecture is built around the principle of **loose coupling, high cohesion**. Each app is a self-contained unit that can:

1. **Define its own data models** through DocTypes
2. **Implement business logic** through controllers and hooks
3. **Provide user interfaces** through templates and assets
4. **Integrate with other apps** through well-defined interfaces

**How Frappe finds apps and their hooks:**

- `sites/apps.txt` lists the apps that are available on the bench (one per line).
- Which of those apps are *installed on a site* is stored in that site's database. `frappe.get_installed_apps()` returns the list and `bench --site dev.local list-apps` prints it.
- Each app has one `hooks.py`. `frappe.get_hooks("doc_events")` merges the values of that hook from every installed app, in installation order, and caches the result. `bench --site dev.local clear-cache` (or restarting the bench) makes Frappe read edited hooks again.

```python
# In `bench --site dev.local console`
frappe.get_installed_apps()                       # ['frappe', 'erpnext', 'my_custom_app']
frappe.get_hooks("app_include_js")                # merged from all installed apps
frappe.get_hooks("doc_events", app_name="erpnext")  # one app only
```


#### Multi-App Layout

```
frappe-bench/
├── apps/
│   ├── frappe/                    # Core framework (git repository)
│   │   └── frappe/                # Python package
│   │       ├── model/             # ORM, Document classes
│   │       ├── utils/             # Utilities
│   │       ├── public/            # Frontend assets
│   │       └── www/               # Website pages
│   ├── erpnext/                   # Business application
│   │   └── erpnext/
│   │       ├── selling/           # Sales module
│   │       ├── stock/             # Inventory module
│   │       ├── accounts/          # Accounting module
│   │       └── public/
│   └── my_custom_app/             # Your custom app
│       └── my_custom_app/
```

HR and Payroll are not part of ERPNext in v14/v15; they live in the separate `hrms` app.

#### Standard App Layout

```
apps/
└── my_custom_app/               # Git repository root
    ├── pyproject.toml           # Package metadata (v15; v14 apps use setup.py)
    ├── README.md
    ├── license.txt
    └── my_custom_app/           # Python package
        ├── __init__.py          # __version__
        ├── hooks.py             # App metadata and hooks
        ├── modules.txt          # Module names, one per line
        ├── patches.txt          # Patches to run on migrate
        ├── api.py               # Your whitelisted API methods (optional)
        ├── my_custom_app/       # Default module (same name as the app)
        │   ├── __init__.py
        │   ├── doctype/         # DocType definitions
        │   ├── page/            # Desk pages
        │   ├── report/          # Reports
        │   └── workspace/       # Workspaces
        ├── fixtures/            # Exported fixture JSON files
        ├── patches/             # Patch modules
        ├── public/              # Static assets
        │   ├── js/
        │   ├── css/
        │   └── images/
        ├── templates/           # Jinja templates
        │   ├── emails/
        │   └── includes/
        └── www/                 # Website pages
```

Only add `package.json` when the app has its own Node dependencies.


#### Key Files Explained

**`__init__.py` (package root)** holds only the version:
```python
__version__ = "1.0.0"
```

**`hooks.py`** starts with the app metadata that `bench new-app` asked for:
```python
app_name = "my_custom_app"
app_title = "My Custom App"
app_publisher = "Your Company"
app_description = "A custom application for ERPNext"
app_email = "you@example.com"
app_license = "MIT"

# Apps that must be installed before this one
required_apps = ["erpnext"]
```

### 3.2 Mastering hooks.py: The Central Integration Point

**Why Hooks Are Critical for Frappe Development**

Hooks are the **primary mechanism** for integrating your custom app with the Frappe framework. They allow you to:

1. **Intercept framework events** at specific points in the request lifecycle
2. **Extend functionality** without modifying core code
3. **Implement cross-app communication** through well-defined interfaces
4. **Optimize performance** by choosing the right hook for the job

#### Understanding Hook Execution Order

For a document event such as `validate`:

1. The controller's own method (`SalesOrder.validate`) runs first.
2. Then every `doc_events` handler registered for that DocType and event runs, app by app in installation order. Handlers registered under `"*"` apply to every DocType.

The event names are the controller method names from Chapter 5 (`before_insert`, `validate`, `before_save`, `on_update`, `before_submit`, `on_submit`, `before_cancel`, `on_cancel`, `on_trash`, ...). There is no `after_save`, `after_submit` or `after_cancel` server-side event; use `on_update`, `on_submit` and `on_cancel`.

**Cost of each hook type:**

| Hook | Runs | Keep in mind |
|------|------|--------------|
| `doc_events` | On every save/submit of that DocType | Keep handlers small; they run inside the user's request |
| `scheduler_events` | In a background worker at the given interval | Can touch a lot of data; batch the work and handle errors |
| `app_include_js` / `app_include_css` | Loaded on every Desk page | Keep the bundle small; prefer `doctype_js` for form-specific code |


#### Advanced Hook Patterns

**1. Document Event Hooks**

```python
# In hooks.py
doc_events = {
    "Sales Order": {
        "validate": "my_app.sales_order.validate_sales_order",
        "before_save": "my_app.sales_order.calculate_totals",
        "on_update": "my_app.sales_order.update_customer_tier",
        "on_submit": "my_app.sales_order.create_deliveries",
        "on_cancel": "my_app.sales_order.cancel_deliveries"
    }
}

# In my_app/sales_order.py - handlers receive the document and the event name
import frappe
from frappe import _


def validate_sales_order(doc, method=None):
    if not doc.items:
        frappe.throw(_("Add at least one item"))
```

**2. Scheduler Hooks for Background Processing**

```python
# In hooks.py - Background job management
scheduler_events = {
    "daily": [
        "my_app.reports.generate_daily_sales_report",
        "my_app.maintenance.archive_old_records",
        "my_app.notifications.send_daily_digest"
    ],
    "hourly": [
        "my_app.inventory.check_stock_levels",
        "my_app.sync.process_pending_orders"
    ],
    "cron": {
        "0 2 * * *": ["my_app.tasks.nightly_backup"],
        "0 */6 * * *": ["my_app.tasks.sync_external_data"],
        "30 9 * * 1": ["my_app.tasks.weekly_reporting"]  # Mondays 09:30
    }
}

# In my_app/reports.py - scheduled job with a lock and error logging
import frappe

LOCK_KEY = "daily_report_running"


def generate_daily_sales_report():
    cache = frappe.cache()
    if cache.get_value(LOCK_KEY, expires=True):
        frappe.logger().info("Daily report already running, skipping")
        return

    # The lock expires by itself after 5 minutes if the worker dies
    cache.set_value(LOCK_KEY, True, expires_in_sec=300)
    try:
        report_file = create_report_file(collect_sales_data())  # your own functions
        frappe.logger().info(f"Daily report generated: {report_file}")
    except Exception:
        # Stores the traceback in the Error Log DocType
        frappe.log_error(title="Daily report generation failed")
    finally:
        cache.delete_value(LOCK_KEY)
```

**3. UI Hooks for Client-Side Integration**

```python
# In hooks.py - assets loaded on every Desk page
app_include_js = "/assets/my_app/js/app.js"
app_include_css = "/assets/my_app/css/app.css"

# Extra form script for an existing DocType (path relative to the app package)
doctype_js = {
    "Sales Order": "public/js/sales_order.js",
    "Customer": "public/js/customer.js",
}
```

#### Conditional Logic in Hooks

```python
import frappe

# In hooks.py
# IMPORTANT: hooks.py is imported at startup, before the database is available
# (e.g. during bench migrate on a fresh site). Never call frappe.db inside
# module-level code in hooks.py — it will crash on fresh installs.
#
# The correct pattern is to put conditional logic inside the hook handler
# functions themselves, not at module load time.

# WRONG — will crash during bench migrate on a fresh site:
# def register_hooks():
#     if frappe.db.get_single_value("System Settings", "enable_scheduler"):
#         ...
# register_hooks()

# CORRECT — check the condition inside the handler at runtime:
def daily_maintenance(doc=None, method=None):
    """Only run maintenance if scheduler is enabled in settings."""
    if not frappe.db.get_single_value("System Settings", "enable_scheduler"):
        return
    # ... maintenance logic

# For dev-only assets, use frappe.conf (reads site_config.json, safe at import):
if frappe.conf.get("developer_mode"):
    app_include_js = "/assets/my_app/js/dev.js"
```

### 3.3 modules.txt Organization

The `modules.txt` file defines the modules within your app and their organization.

> **Note:** `modules.txt` uses a simple one-module-per-line plain text format. The comma-separated format with icons and colors shown in some older guides is **not** the correct format and will not work.

```txt
My Custom App
Asset Management
Reports
Settings
```

Each line is the exact module name as it appears in the `module` field of your DocType JSON files.

#### Module Structure

Each module creates its own directory structure:

```
my_custom_app/
├── my_custom_app/
│   ├── __init__.py
│   ├── doctype/
│   ├── page/
│   └── report/
├── asset_management/
│   ├── __init__.py
│   ├── doctype/
│   ├── page/
│   └── report/
├── reports/
│   ├── __init__.py
│   └── report/
└── settings/
    ├── __init__.py
    └── page/
```

### 3.4 patches.txt and the Patch System

Patches are one-off Python functions that `bench migrate` runs once per site, for example to move data after a schema change. Each line of `patches.txt` is the dotted path of a module that has an `execute()` function. Frappe records executed lines in the `Patch Log` DocType and skips them on later migrations.

```txt
[pre_model_sync]
# Run BEFORE DocType JSON changes are applied to the database
my_custom_app.patches.v1_0.rename_old_field

[post_model_sync]
# Run AFTER the schema has been synced (most patches belong here)
my_custom_app.patches.v1_0.add_custom_fields
my_custom_app.patches.v1_1.update_customer_data
```

To make a patch run again, change its line, e.g. append a comment: `my_custom_app.patches.v1_0.add_custom_fields #2`.

#### Creating Patches

```python
# my_custom_app/patches/v1_0/add_custom_fields.py
# (patches/ and patches/v1_0/ each need an __init__.py)

from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def execute():
    """Add custom fields to Sales Order"""

    custom_fields = {
        "Sales Order": [
            {
                "fieldname": "custom_priority",
                "label": "Priority",
                "fieldtype": "Select",
                "options": "Low\nMedium\nHigh",
                "insert_after": "customer",
            },
            {
                "fieldname": "custom_notes",
                "label": "Custom Notes",
                "fieldtype": "Small Text",
                "insert_after": "custom_priority",
            },
        ]
    }

    # No frappe.db.commit() needed: migrate commits after each patch
    create_custom_fields(custom_fields)
```

### 3.5 Fixtures Folder

Fixtures allow you to export and import configuration data.

#### Common Fixture Types

Exported files are named after the DocType, e.g. `fixtures/custom_field.json`:

```json
[
    {
        "doctype": "Custom Field",
        "name": "Sales Order-custom_priority",
        "dt": "Sales Order",
        "fieldname": "custom_priority",
        "label": "Priority",
        "fieldtype": "Select",
        "options": "Low\nMedium\nHigh",
        "insert_after": "customer"
    }
]
```

`fixtures/role_profile.json`:

```json
[
    {
        "doctype": "Role Profile",
        "name": "Custom Manager",
        "role_profile": "Custom Manager",
        "roles": [
            {"role": "Sales Manager"},
            {"role": "Sales User"}
        ]
    }
]
```

`fixtures/property_setter.json`:

```json
[
    {
        "doctype": "Property Setter",
        "name": "Sales Order-customer-label",
        "doctype_or_field": "DocField",
        "doc_type": "Sales Order",
        "field_name": "customer",
        "property": "label",
        "property_type": "Data",
        "value": "Client"
    }
]
```

#### Exporting Fixtures

```bash
# Export the fixtures declared in the `fixtures` hook of every installed app
bench --site dev.local export-fixtures

# Only for one app
bench --site dev.local export-fixtures --app my_custom_app

# Export a single document into its module folder (developer mode)
bench --site dev.local export-doc "Role Profile" "Custom Manager"
```

Fixtures are imported again on every `bench migrate`, so a fixture always overwrites manual changes made to the same record on the site.


### 3.6 Public Directory

The `public` directory contains static assets served to the browser.

#### JavaScript Organization

```
public/
├── js/
│   ├── app.js              # App-wide JavaScript
│   ├── desk.js             # Desk-specific scripts
│   ├── forms/              # Form-specific scripts
│   │   ├── sales_order.js
│   │   └── customer.js
│   ├── utils/              # Utility functions
│   │   ├── helpers.js
│   │   └── validators.js
│   └── components/         # Reusable components
│       ├── custom_dialog.js
│       └── data_table.js
```

#### CSS Organization

```
public/
├── css/
│   ├── app.css             # App-wide styles
│   ├── desk.css            # Desk-specific styles
│   ├── forms/              # Form-specific styles
│   │   ├── sales_order.css
│   │   └── customer.css
│   ├── components/         # Component styles
│   └── print/              # Print format styles
```

### 3.7 Templates Directory

The `templates` directory contains Jinja templates for various purposes.

#### Email Templates

```html
<!-- templates/emails/custom_notification.html -->
<div style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto;">
    <h2 style="color: #333;">{{ subject }}</h2>
    
    <p>Hello {{ recipient_name }},</p>
    
    <p>{{ message }}</p>
    
    {% if doc %}
    <div style="background: #f5f5f5; padding: 15px; margin: 15px 0;">
        <h3>Document Details</h3>
        <p><strong>Document Type:</strong> {{ doc.doctype }}</p>
        <p><strong>Name:</strong> {{ doc.name }}</p>
        <p><strong>Status:</strong> {{ doc.status }}</p>
    </div>
    {% endif %}
    
    <p>Best regards,<br>{{ sender_name }}</p>
</div>
```

#### Web Templates

```html
<!-- templates/includes/custom_header.html -->
<header class="custom-header">
    <div class="container">
        <div class="logo">
            <img src="{{ app_logo }}" alt="{{ app_name }}">
        </div>
        <nav class="main-nav">
            <ul>
                <li><a href="/home">Home</a></li>
                <li><a href="/about">About</a></li>
                <li><a href="/contact">Contact</a></li>
            </ul>
        </nav>
    </div>
</header>
```

### 3.8 Packaging: pyproject.toml and `__init__.py`

#### pyproject.toml Transition (Frappe v15)

Apps created with `bench new-app` on v15 are described by a `pyproject.toml`; v14 created a `setup.py` and `requirements.txt` instead.

```toml
# pyproject.toml (as generated on v15)
[project]
name = "my_custom_app"
authors = [
    { name = "Your Company", email = "you@example.com" },
]
description = "A custom ERPNext application"
requires-python = ">=3.10"
readme = "README.md"
dynamic = ["version"]          # read from __version__ in my_custom_app/__init__.py
dependencies = [
    # frappe is installed and managed by bench; list only extra PyPI packages
]

[build-system]
requires = ["flit_core >=3.4,<4"]
build-backend = "flit_core.buildapi"
```

A complete example is in `my_custom_app/pyproject.toml` in this chapter's folder. Do not list `frappe` or `erpnext` under `dependencies`; declare app dependencies with `required_apps` in `hooks.py`.

#### __init__.py is Required in Every Package Directory

Every directory that Python needs to treat as a package **must** contain an `__init__.py` file, even if it is empty.  Missing `__init__.py` files are a common source of `ModuleNotFoundError` in Frappe apps.

```
my_custom_app/
├── my_custom_app/
│   ├── __init__.py          ← required
│   ├── hooks.py
│   ├── my_custom_app/       ← module directory
│   │   ├── __init__.py      ← required
│   │   └── doctype/
│   │       ├── __init__.py  ← required
│   │       └── my_doctype/
│   │           ├── __init__.py   ← required
│   │           ├── my_doctype.py
│   │           └── my_doctype.json
│   └── data_migration/
│       ├── __init__.py      ← required (even if empty)
│       └── import_data.py
```

`bench new-app` and the "New DocType" form (in developer mode) create these files for you. When you add a package folder by hand (`patches/v1_0/`, `utils/`, `api/`), create its `__init__.py` yourself. Do not create them blindly in every directory: `public/`, `templates/`, `node_modules/` and `.git/` are not Python packages.

### 3.9 Professional App Boilerplate Setup

When you run `bench new-app your-app-name`, Frappe creates a skeleton. Here's the professional setup process to make it production-ready.

**Step 1: Create the app**
```bash
bench new-app your_app_name
# App Title: Your App Name
# App Description: Comprehensive description
# App Publisher: Your Organization
# App Email: contact@yourorg.com
# App License: MIT
```

**Step 2: Check `pyproject.toml`**

`bench new-app` generated it (section 3.8). It is the identity card of your app: fill in the description and authors, and add any PyPI packages you need to `dependencies`.

**Step 3: Version and constants**

Start at `0.1.0` not `0.0.1` — `0.0.x` signals "barely started", `0.1.0` signals "early but usable":

```python
# your_app/__init__.py
from .constants import *

__version__ = "0.1.0"
```

```python
# your_app/constants.py
APP_NAME = "Your App Name"
APP_VERSION = "0.1.0"

ERRORS = {
    "no_permission": "Insufficient permissions"
}

DEFAULT_PAGE_SIZE = 20
MAX_UPLOAD_SIZE = 10485760  # 10MB
API_VERSION = "v1"
DEFAULT_TIMEOUT = 30
```

Import via `__init__.py` so you can call constants directly:
```python
import frappe
from frappe import _

import my_app

frappe.throw(_(my_app.ERRORS.get("no_permission")))
```

**Step 4: Python dependencies**

On v15 list extra PyPI packages in `pyproject.toml`; on v14 in `requirements.txt`:
```toml
dependencies = [
    "requests>=2.28.0",
]
```

**Step 5: Branding in `hooks.py`**
```python
# hooks.py
app_logo_url = "/assets/your_app/images/branding/logo.png"

website_context = {
    "favicon": "/assets/your_app/images/branding/favicon.png",
    "splash_image": "/assets/your_app/images/branding/logo.png"
}

# Installation hooks
after_install = "your_app.utils.install.after_install"
after_migrate = "your_app.utils.install.after_migrate"
```

**Step 6: Installation automation**
```python
# your_app/utils/install.py
import frappe

def after_install():
    set_app_logo()
    set_system_settings()
    set_website_settings()

def after_migrate():
    set_app_logo()

def set_app_logo():
    # after_migrate runs on every update: do not overwrite a logo the customer has chosen
    if not frappe.db.get_single_value("Navbar Settings", "app_logo"):
        app_logo = frappe.get_hooks("app_logo_url")[-1]
        frappe.db.set_single_value("Navbar Settings", "app_logo", app_logo)

def set_system_settings():
    settings = frappe.get_doc("System Settings")
    settings.session_expiry = "12:00"
    settings.link_field_results_limit = 10
    settings.save()

def set_website_settings():
    settings = frappe.get_doc("Website Settings")
    settings.app_name = "Your App Name"
    settings.home_page = "login"
    settings.hide_footer_signup = True
    settings.save()
```

**Step 7: Directory structure**
```
your_app/
├── __init__.py              # Package init + version
├── hooks.py                 # Frappe hooks
├── constants.py             # App constants
├── modules.txt              # Module definitions
├── patches.txt              # Database patches
├── api/
│   ├── __init__.py
│   └── v1/
│       ├── __init__.py
│       ├── auth.py
│       └── main.py
├── public/
│   └── images/
│       └── branding/
│           ├── favicon.png
│           └── logo.png
├── translations/
│   └── ar.csv               # Arabic translations
├── utils/
│   ├── __init__.py
│   └── install.py           # Installation utilities
└── www/                     # Web pages
```

**Step 8: Git branching strategy**
```bash
# Initial push to dev branch
git add .
git commit -m "feat: initial project setup"
git branch -M dev
git remote add upstream <your-repo-url>
git push upstream dev

# Create staging branch
git checkout -b staging
git push upstream staging
```

Branch workflow: `dev → staging → main`
- `dev`: active development
- `staging`: QA/UAT testing
- `main`: production-ready code

Use `upstream` (not `origin`) to point to the central shared repository — `origin` is typically your personal fork.

### 3.10 DocType Namespacing in Frappe

Frappe deliberately avoids traditional namespacing (like `hr.Employee`) in favor of short, clear names (`Employee`). This is a conscious design choice prioritizing simplicity.

**Why no traditional namespacing?**
```python
# Frappe's approach (simple)
frappe.get_doc("Employee", "EMP-001")
frappe.get_doc("Department", self.department)

# Traditional namespacing (more complex)
frappe.get_doc("hr.Employee", "EMP-001")
frappe.get_doc("hr.Department", self.department)
```

**How Frappe prevents conflicts without namespacing:**

1. **App isolation** — each app keeps its DocTypes in its own folders:
```
apps/
  app_a/app_a/hr/doctype/employee/employee.json                  # DocType "Employee"
  app_b/app_b/payroll/doctype/payroll_employee/payroll_employee.json   # DocType "Payroll Employee"
```

2. **Database-level uniqueness** — the table name is `tab` + the DocType name, so DocType names must be unique on a site:
```sql
CREATE TABLE `tabEmployee` (...);           -- DocType "Employee"
CREATE TABLE `tabPayroll Employee` (...);   -- DocType "Payroll Employee"
```

3. **Site-level app registry** — only apps installed on the site contribute DocTypes. The list is stored in the site's database (not in `site_config.json`):
```bash
bench --site dev.local list-apps
```

**Critical rules:**
- You **cannot** have two DocTypes with the same name in two different apps installed on the **same site** — they'd both try to create `tabEmployee` and conflict
- You **can** have the same DocType name across different apps if they're installed on **different sites** — each site has its own isolated database
- Same rule applies to **module names** — module names must be unique per site

```python
# Runtime resolution: when you call frappe.get_doc("Employee", "EMP-001") Frappe
# 1. loads the DocType's metadata (cached; stored in tabDocType / tabDocField)
# 2. imports the controller class from the module folder of the owning app
# 3. reads the row from tabEmployee
```

**Best practice for naming custom DocTypes:**
```python
# Prefix with app/domain context to avoid future conflicts
"HR Employee"        # Instead of just "Employee"
"Custom Task"        # Instead of just "Task"
"Project Customer"   # Instead of just "Customer"
```

**Multi-site architecture:**
```
site1.local → installed: [frappe, hr]      → has tabEmployee (HR schema)
site2.local → installed: [frappe, payroll] → has tabEmployee (Payroll schema)
# No conflict — completely isolated databases
```


### 3.11 How to Rename a Module

Renaming a module requires changes in both the UI and the source code. Do all five steps — skipping any one causes "Module not found" errors.

#### Step 1: Rename via Module Def (UI)

1. Go to **Module Def** from the Desk
2. Open the module you want to rename
3. Click **Rename**
4. If a module with the new name already exists, select **"Merge with existing"**
5. Confirm

#### Step 2: Rename the Folder in Source Code

```
apps/your_app/your_app/old_module_name/
                          ↓
apps/your_app/your_app/new_module_name/
```

Use `snake_case` for the folder name.

#### Step 3: Update DocType JSON Files

For every DocType under the renamed module, open its `.json` file and update the `"module"` field:

```
apps/your_app/your_app/new_module_name/doctype/your_doctype/your_doctype.json
```

```json
{
    "module": "New Module Name"
}
```

The `"module"` value must be **Title Case** (e.g., `"Parent Attachments"`), while the folder name is `snake_case` (e.g., `parent_attachments`).

Reports, pages, workspaces, print formats, dashboards, notifications and web forms in the module carry the same `"module"` field in their own `.json` files. Find what is left with `grep -rn '"module": "Old Module Name"' apps/your_app`.

#### Step 4: Update `modules.txt`

```
apps/your_app/your_app/modules.txt
```

Add the new module name and remove the old one:

```txt
New Module Name
Other Module
```

#### Step 5: Rebuild and Migrate

```bash
bench --site dev.local migrate
bench --site dev.local clear-cache
bench build --app your_app
```

Then restart `bench start` (development) or run `bench restart` (production).

#### Common Mistakes

| Mistake | Result |
|---|---|
| Folder name doesn't match `modules.txt` | "Module not found" error |
| `"module"` field in JSON not updated | DocTypes appear under wrong module |
| Old module name left in `modules.txt` | Duplicate module entries |
| Skipping `bench migrate` | Database not synced with new module name |

#### When a Patch Is Also Needed

If the module rename affects an **existing production site** (not a fresh install), write a patch to handle the rename for sites already running the old module name. See chapter 22 for the patch pattern.

## 🛠️ Practical Exercises

Try each exercise yourself first, then compare with the [solutions](SOLUTIONS.md).

### Exercise 3.1: Create a Complete App Structure

**Starting state:** a bench with a site `dev.local` in developer mode and no custom app.

Create an app with `bench new-app`, add a second module to `modules.txt`, install the app, and declare Custom Field fixtures in `hooks.py`.

**Done when:** `bench --site dev.local list-apps` shows the app, both modules appear in the Module Def list, and `bench --site dev.local export-fixtures --app <app>` writes `fixtures/custom_field.json`.

### Exercise 3.2: Implement Hooks

**Starting state:** the app from Exercise 3.1 with an empty `doc_events` and `scheduler_events`.

Add a `validate` handler for ToDo that rejects a description shorter than 10 characters (`frappe.utils.strip_html` removes the editor's markup; an *empty* description is already stopped by the mandatory check, before your code runs), a `daily` scheduler job that logs the number of open ToDos, and a `doctype_js` script for ToDo.

**Done when:** saving a ToDo with the description "short" shows your error message, `bench --site dev.local execute <app>.tasks.<job>` writes a line to the log (`info` lines are dropped at the default log level; see `set_log_level` in Chapter 14), and the browser console shows your script running on the ToDo form.

### Exercise 3.3: Manage Database Changes

**Starting state:** the app from Exercise 3.2; Sales Order has no `custom_priority` field.

Write a patch that adds the field, register it under `[post_model_sync]` in `patches.txt`, and run `bench --site dev.local migrate`.

**Done when:** the field appears on the Sales Order form, a Patch Log record exists for your patch, and a second `migrate` does not run it again.

## 🚀 Best Practices

### File Organization

- **Keep related files together** in module directories
- **Use descriptive naming** for files and functions
- **Separate concerns** between UI, business logic, and data access
- **Document your hooks** with comments explaining their purpose

### Hook Management

- **Minimize hook usage** to only necessary integrations
- **Use descriptive function names** for hook handlers
- **Handle errors gracefully** in hook functions
- **Test hooks thoroughly** in different scenarios

### Patch Management

- **Group patches in versioned folders** (`patches/v1_0/`, `patches/v1_1/`)
- **Write backward-compatible patches** when possible
- **Test patches on staging** before production
- **Document patch dependencies** and execution order

## 📖 Further Reading

- [Apps](https://docs.frappe.io/framework/user/en/basics/apps)
- [Hooks Reference](https://docs.frappe.io/framework/user/en/python-api/hooks)
- [Database Migrations](https://docs.frappe.io/framework/user/en/database-migrations)

## 🎯 Chapter Summary

Understanding app anatomy is crucial for effective Frappe development:

- **Structure matters** - Organize files logically within modules
- **Hooks are powerful** - Use them to integrate with the framework
- **Patches manage change** - Keep database schema evolution under control
- **Fixtures enable configuration** - Export and import settings easily
- **Assets complete the experience** - JavaScript, CSS, and templates enhance UX

---

**Next Chapter**: Advanced DocType design and metadata management.

