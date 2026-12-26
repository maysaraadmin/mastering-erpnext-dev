# Chapter 18: Hooks Deep Dive — The Extension Architecture

## Learning Objectives

By the end of this chapter you will understand:
- The philosophy and theory behind Frappe's hook system
- How Frappe discovers, loads, and caches hooks at runtime
- Every built-in hook type and when to use each one
- How to create custom hook types for your own apps
- Advanced patterns: conditional hooks, error handling, composition

---

## 18.1 What Are Hooks?

Think of hooks as **pre-wired connection points** in the framework. Instead of modifying Frappe's core code to add behaviour, you declare what you want to happen and Frappe calls your code at the right moment.

This is the **inversion of control** principle: the framework drives execution, your app registers interest.

```python
# Without hooks — you'd have to edit Frappe's core Customer code
# With hooks — you declare intent in your own app
doc_events = {
    "Customer": {
        "after_insert": "my_app.events.send_welcome_email"
    }
}
```

When a Customer is created, Frappe finds your function and calls it automatically. No core modification needed.

### Key benefits

- Your code won't break Frappe's core functionality
- Multiple apps can hook the same event without conflict
- Easy to enable/disable by commenting out the registration
- Frappe caches all hooks for performance

---

## 18.2 How Frappe Discovers Hooks

When Frappe initialises, it runs `_load_app_hooks()` which iterates every installed app and imports its `hooks.py`:

```python
# Simplified from frappe/__init__.py
def _load_app_hooks(app_name=None):
    hooks = {}
    apps = [app_name] if app_name else get_installed_apps()

    for app in apps:
        try:
            app_hooks = get_module(f"{app}.hooks")
        except ImportError as e:
            # An installed app without an importable hooks.py is an error
            print(f'Could not find app "{app}": \n{e}')
            raise

        def _is_valid_hook(obj):
            # Exclude modules, functions, and classes — only data
            return not isinstance(obj, (types.ModuleType, types.FunctionType, type))

        for key, value in inspect.getmembers(app_hooks, predicate=_is_valid_hook):
            if not key.startswith("_"):
                append_hook(hooks, key, value)

    return hooks
```

**Key insight**: Frappe loads **any non-private variable** from `hooks.py`. There is no hardcoded list of valid hook names. This means you can create your own hook types too (see §18.10).

The merged hooks are cached under the `app_hooks` cache key. Clear with `bench --site mysite clear-cache` or `frappe.clear_cache()` if a change to `hooks.py` is not picked up.

---

## 18.3 Document Event Hooks

The most commonly used hook type. Fires at specific points in the document lifecycle.

```python
# hooks.py
doc_events = {
    "Sales Order": {
        "before_insert":   "my_app.events.so_before_insert",
        "after_insert":    "my_app.events.so_after_insert",
        "before_validate": "my_app.events.so_before_validate",
        "validate":        "my_app.events.so_validate",
        "before_save":     "my_app.events.so_before_save",
        "on_update":       "my_app.events.so_on_update",
        "before_submit":   "my_app.events.so_before_submit",
        "on_submit":       "my_app.events.so_on_submit",
        "before_cancel":   "my_app.events.so_before_cancel",
        "on_cancel":       "my_app.events.so_on_cancel",
        "before_update_after_submit": "my_app.events.so_before_update_after_submit",
        "on_update_after_submit":     "my_app.events.so_on_update_after_submit",
        "on_change":       "my_app.events.so_on_change",
        "on_trash":        "my_app.events.so_on_trash",
        "after_delete":    "my_app.events.so_after_delete",
    },
    # Apply to ALL doctypes
    "*": {
        "after_insert": "my_app.events.log_all_creates"
    }
}
```

### Document lifecycle order

This is the order implemented in `frappe/model/document.py` (v14 and v15):

```
insert()
  → before_insert
  → before_validate
  → validate
  → before_save
  → db_insert          ← actual DB write
  → after_insert
  → on_update
  → on_change

save()                 (existing draft)
  → before_validate
  → validate
  → before_save
  → db_update          ← actual DB write
  → on_update
  → on_change

submit()
  → before_validate
  → validate
  → before_submit
  → db_update (docstatus=1)
  → on_update
  → on_submit
  → on_change

cancel()
  → before_cancel
  → db_update (docstatus=2)
  → on_cancel
  → on_change

save() on a submitted document (allow_on_submit fields)
  → before_update_after_submit
  → db_update
  → on_update_after_submit
  → on_change

delete()
  → on_trash           ← DB record still exists
  → on_change
  → [deletion happens]
  → after_delete       ← DB record gone
```

Two points that are easy to get wrong: `before_save` runs **after** `validate`, and `cancel()` does **not** fire `on_update`.

### Hook function signature

```python
# events.py
import frappe

def so_on_submit(doc, method):
    """
    doc    — the Document instance
    method — the event name string, e.g. "on_submit"
    """
    frappe.db.savepoint("so_on_submit")
    try:
        notify_warehouse_team(doc)
        create_delivery_schedule(doc)
    except Exception:
        # Log but don't block submission. The request will still commit, so first
        # undo what this handler had already written.
        frappe.db.rollback(save_point="so_on_submit")
        frappe.log_error(
            title=f"so_on_submit failed for {doc.name}",
            message=frappe.get_traceback(),
        )
```

### Useful flags inside hooks

```python
def validate(doc, method):
    # Skip expensive checks during bulk data import
    if frappe.flags.in_import:
        return

    # Skip during test runs if needed
    if frappe.flags.in_test:
        return

    # Skip during bench migrate patches
    if frappe.flags.in_patch:
        return

    run_expensive_validation(doc)
```

| Flag | Set by |
|------|--------|
| `frappe.flags.in_import` | Data Import tool |
| `frappe.flags.in_test` | Test runner |
| `frappe.flags.in_patch` | `bench migrate` |
| `frappe.flags.in_install` | App installation |

---

## 18.4 Scheduler Event Hooks

Run Python functions on a time-based schedule via Frappe's background job system.

```python
# hooks.py
scheduler_events = {
    "all":     ["my_app.tasks.run_every_few_minutes"],   # every 4 minutes by default, not every minute
    "hourly":  ["my_app.tasks.sync_external_data"],
    "daily":   ["my_app.tasks.send_expiry_notifications",
                "my_app.tasks.cleanup_old_logs"],
    "weekly":  ["my_app.tasks.generate_weekly_report"],
    "monthly": ["my_app.tasks.archive_old_records"],
    # Cron syntax for precise timing
    "cron": {
        "0 2 * * *": ["my_app.tasks.nightly_processing"],    # 2 AM daily
        "*/15 * * * *": ["my_app.tasks.every_15_minutes"],   # every 15 min
    }
}
```

### Example scheduled task

```python
# tasks.py
import frappe
from frappe.utils import nowdate, add_to_date

def send_expiry_notifications():
    """Daily: notify customers whose contracts expire within 30 days."""
    try:
        # ERPNext's Contract links its party through party_type / party_name
        expiring = frappe.get_all(
            "Contract",
            filters={
                "party_type": "Customer",
                "end_date": ["between", [nowdate(), add_to_date(nowdate(), days=30)]],
                "status": "Active",
            },
            fields=["name", "party_name", "end_date"],
        )

        sent = 0
        for contract in expiring:
            email = frappe.db.get_value("Customer", contract.party_name, "email_id")
            if not email:
                continue
            frappe.sendmail(
                recipients=[email],
                subject=f"Contract {contract.name} expiring soon",
                message=f"Your contract expires on {contract.end_date}.",
            )
            sent += 1

        frappe.logger().info(f"Sent {sent} expiry notifications")

    except Exception:
        frappe.log_error(
            title="send_expiry_notifications failed",
            message=frappe.get_traceback(),
        )
```

---

## 18.5 Request and Session Lifecycle Hooks

Frappe calls these hooks from `frappe/app.py` and `frappe/auth.py`:

| Hook | When it runs | Called with |
|------|--------------|-------------|
| `before_request` | Start of every HTTP request, after the site is initialised | no arguments |
| `after_request` | End of every HTTP request | `response`, `request` |
| `auth_hooks` | During request authentication | no arguments |
| `on_login` | After a successful login | `login_manager` |
| `on_session_creation` | After the session is created | `login_manager` |
| `on_logout` | On logout | `login_manager` |

```python
# hooks.py
before_request = ["my_app.middleware.before_request"]
after_request = ["my_app.middleware.after_request"]
auth_hooks = ["my_app.middleware.validate_token"]
on_login = "my_app.middleware.on_login"
on_session_creation = "my_app.middleware.on_session_creation"
on_logout = "my_app.middleware.on_logout"
```

```python
# middleware.py
import frappe

def before_request():
    """Runs on every request — keep it cheap."""
    frappe.local.my_app_request_started = frappe.utils.now_datetime()

def after_request(response, request):
    response.headers["X-My-App"] = "1"

def validate_token():
    """Runs during request authentication. Validate custom headers here."""
    pass

def on_session_creation(login_manager):
    frappe.logger().debug(f"Session created for {login_manager.user}")
```

`before_request` and `after_request` run for every request to every endpoint, so anything slow here slows the whole site.

---

## 18.6 Permission Hooks

Extend Frappe's permission system with custom logic.

```python
# hooks.py
has_permission = {
    "Asset": "my_app.permissions.has_asset_permission"
}

permission_query_conditions = {
    "Asset": "my_app.permissions.get_asset_conditions"
}
```

```python
# permissions.py
import frappe

def has_asset_permission(doc, ptype=None, user=None):
    """Document-level check. Return False to deny, None to leave the decision to role permissions."""
    user = user or frappe.session.user
    if "Asset Manager" in frappe.get_roles(user):
        return None
    # Employees can only access assets assigned to them
    assigned = frappe.db.exists(
        "Asset Assignment", {"asset": doc.name, "assigned_to": user, "docstatus": 1}
    )
    return None if assigned else False

def get_asset_conditions(user):
    """Return a SQL WHERE clause fragment for list queries."""
    user = user or frappe.session.user
    if "Asset Manager" in frappe.get_roles(user):
        return ""  # No restriction
    assigned = frappe.get_all("Asset Assignment",
        filters={"assigned_to": user, "docstatus": 1}, pluck="asset")
    if not assigned:
        return "1=0"
    # Always escape values that go into the fragment
    names = ", ".join(frappe.db.escape(name) for name in assigned)
    return f"`tabAsset`.name IN ({names})"
```

Two rules:

- A `has_permission` hook can only **restrict**. It cannot grant access that role permissions do not already give (in v15 this is enforced explicitly in `frappe/permissions.py`).
- `permission_query_conditions` returns raw SQL. Every value interpolated into it must go through `frappe.db.escape()`. An unescaped `f"... = '{user}'"` is a SQL injection.

`has_permission` covers single-document access and `permission_query_conditions` covers list queries; implement both or users will see in the list what they cannot open (or the reverse).

---

## 18.7 UI and Asset Hooks

Include custom JavaScript and CSS in the Frappe desk.

```python
# hooks.py

# Included on every desk page (bundle names, see Chapter 23)
app_include_js  = ["my_app.bundle.js"]
app_include_css = ["my_app.bundle.css"]

# Extra form script for a specific DocType (path relative to the app package)
doctype_js = {"Sales Order": "public/js/sales_order.js"}
doctype_list_js = {"Sales Order": "public/js/sales_order_list.js"}

# Included on website pages (not desk)
web_include_js  = ["/assets/my_app/js/website.js"]
web_include_css = ["/assets/my_app/css/website.css"]
```

There is no `doctype_css` hook. The per-DocType hooks are `doctype_js`, `doctype_list_js`, `doctype_tree_js` and `doctype_calendar_js`; for DocType-specific styling put the rules in a CSS file loaded through `app_include_css`.

---

## 18.8 Override Hooks

Replace Frappe's default classes and API methods.

```python
# hooks.py

# Replace the Document class for a specific DocType
override_doctype_class = {
    "Customer": "my_app.overrides.CustomCustomer"
}

# Replace a whitelisted API method
override_whitelisted_methods = {
    "frappe.desk.query_report.run": "my_app.overrides.custom_report_run"
}
```

```python
# overrides.py
import frappe
from erpnext.selling.doctype.customer.customer import Customer

class CustomCustomer(Customer):
    def validate(self):
        super().validate()
        self.custom_validation()

    def custom_validation(self):
        if not self.custom_field:
            frappe.throw("Custom field is required")
```

---

## 18.9 Application Lifecycle Hooks

Run code during app installation and migration.

```python
# hooks.py
before_install = "my_app.setup.before_install"
after_install  = "my_app.setup.after_install"
before_migrate = "my_app.setup.before_migrate"
after_migrate  = "my_app.setup.after_migrate"
```

```python
# setup.py
import frappe

def after_install():
    """Create initial roles and data after app install."""
    create_roles()
    create_default_settings()

def create_roles():
    for role_name in ["My App Manager", "My App User"]:
        if not frappe.db.exists("Role", role_name):
            frappe.get_doc({"doctype": "Role", "role_name": role_name}).insert()
```

---

## 18.10 Custom Hook Types

Because Frappe loads **any variable** from `hooks.py`, you can invent your own hook types and call them from your own code.

```python
# hooks.py — define a custom hook type
my_data_processors = [
    "my_app.processors.validate_customer_data",
    "my_app.processors.enrich_customer_data",
]
```

```python
# In your business logic — call the custom hooks
import frappe

def process_customer(doc):
    for fn_path in frappe.get_hooks("my_data_processors"):
        frappe.get_attr(fn_path)(doc)
```

This is exactly how Frappe itself uses hooks like `extend_bootinfo` and `get_changelog_feed` — they are just variables in `frappe/hooks.py` that Frappe reads with `frappe.get_hooks()`.

### Real example from Frappe core

```python
# frappe/hooks.py
extend_bootinfo = [
    "frappe.utils.telemetry.add_bootinfo",
    "frappe.core.doctype.user_permission.user_permission.send_user_permissions",
]

# frappe/sessions.py — calling the custom hook
for hook in frappe.get_hooks("extend_bootinfo"):
    frappe.get_attr(hook)(bootinfo=bootinfo)
```

---

## 18.11 Hook Execution Patterns

### Multiple apps, same event

When multiple apps register the same event, all functions run in app installation order:

```python
# app1/hooks.py
doc_events = {"Customer": {"after_insert": "app1.events.send_email"}}

# app2/hooks.py
doc_events = {"Customer": {"after_insert": "app2.events.create_task"}}

# Both run — app1's function first, then app2's
```

### Error isolation

```python
def robust_hook(doc, method):
    frappe.db.savepoint("robust_hook")
    try:
        do_something(doc)
    except Exception:
        # Log but don't block the main document operation; undo only this hook's writes
        frappe.db.rollback(save_point="robust_hook")
        frappe.log_error(title=f"robust_hook failed: {doc.name}", message=frappe.get_traceback())
```

### Conditional execution

```python
def conditional_hook(doc, method):
    # Only run for specific conditions
    if doc.customer_type != "Company":
        return
    if frappe.flags.in_import:
        return
    process_company_customer(doc)
```

---

## Summary

Frappe's hook system is built on a single principle: **declare intent, let the framework execute**. Every variable in `hooks.py` is a potential hook. The framework discovers them at startup, merges them across all installed apps, caches the result, and calls your functions at the right moment.

The most important hook types:

| Hook | Purpose |
|------|---------|
| `doc_events` | React to document lifecycle events |
| `scheduler_events` | Time-based background tasks |
| `before_request` / `after_request` | Run code around every HTTP request |
| `auth_hooks` | HTTP request authentication |
| `on_login` / `on_session_creation` / `on_logout` | Session lifecycle |
| `has_permission` / `permission_query_conditions` | Custom access control |
| `app_include_js` / `doctype_js` | Custom UI assets |
| `override_doctype_class` | Replace document classes |
| `after_install` / `after_migrate` | App setup and migration |
| *(any name)* | Your own custom hook types |

---

## Exercises

Try each exercise yourself first, then compare with the [solutions](SOLUTIONS.md).

**Exercise 18.1 — Trace the lifecycle.**
Starting state: a custom app with an empty `events.py` and a submittable DocType of your own.
Acceptance criteria:
- A single handler registered for every event listed in §18.3 appends the event name to a list stored on `frappe.flags`.
- A test inserts, saves, submits and cancels one document and asserts the recorded order matches the lifecycle listing in §18.3 for each of the four operations.

**Exercise 18.2 — Scoped list access.**
Starting state: the `has_permission` and `permission_query_conditions` hooks from §18.6 are not registered; a user without the manager role can see every record.
Acceptance criteria:
- That user sees only their assigned records in the list view and gets a permission error when opening another record by URL.
- A record whose name contains a single quote does not break the list query.
- A user with the manager role is unaffected.

**Exercise 18.3 — A custom hook type.**
Starting state: two apps installed on one site, neither defining `my_data_processors`.
Acceptance criteria:
- Each app registers one function under the same custom hook name.
- A function in the first app calls every registered processor through `frappe.get_hooks()` and both run, in app installation order.
- Removing one app's registration and clearing the cache stops that processor from running without any other code change.

---

**Next Chapter**: Workflows — managing document approval processes with states and transitions.
