# Chapter 8: Server Script Hooks & Schedulers - Automation Engine

## 🎯 Learning Objectives

By the end of this chapter, you will master:
- **How to use** `hooks.py` for cross-application event handling
- **Building robust** scheduled jobs with error handling
- **Managing background** jobs and long-running tasks
- **Monitoring** job queues and worker processes
- **Sending email** through the email queue

## 📚 Chapter Topics

### 8.1 `hooks.py` Deep Dive - The Event System

Hooks are Frappe's inversion-of-control mechanism. Instead of modifying core code, you declare what your app wants to do in `hooks.py` and the framework calls your functions at the right time. This is the open-closed principle in practice: the framework is open for extension, closed for modification.

The key insight: **hooks are declarative, not imperative**. You don't call Frappe — Frappe calls you.

**Understanding Hook Categories**

```python
# your_app/hooks.py - the contract between your app and the framework
app_name = "your_app"
app_title = "Your App"

# ==============
# Document Events
# ==============
doc_events = {
    "Sales Order": {
        "validate": "your_app.events.validate_sales_order",
        "on_submit": "your_app.events.on_sales_order_submit",
        "on_trash": "your_app.events.on_sales_order_trash",
        "after_delete": "your_app.events.after_sales_order_delete",
    },
    "*": {  # Applies to ALL doctypes
        "after_insert": "your_app.events.log_all_creates"
    },
}

# =================
# Scheduler Events
# =================
scheduler_events = {
    "daily": ["your_app.tasks.send_payment_reminders"],
    "hourly": ["your_app.tasks.hourly_sync"],
    "cron": {
        "0 2 * * *": ["your_app.tasks.nightly_report"]  # 02:00 every day
    },
}

# ==============
# Permission Hooks
# ==============
has_permission = {
    "Sales Order": "your_app.permissions.has_sales_order_permission"
}
permission_query_conditions = {
    "Sales Order": "your_app.permissions.get_sales_order_conditions"
}

# ==============
# Fixtures (exported with `bench export-fixtures`)
# ==============
fixtures = [
    {"dt": "Custom Field", "filters": [["fieldname", "like", "custom_%"]]},
    {"dt": "Role", "filters": [["name", "in", ["Custom Manager", "Custom User"]]]},
]

# ==============
# Override an existing whitelisted method
# ==============
# The hook key is `override_whitelisted_methods` (there is no `whitelisted_methods` hook).
override_whitelisted_methods = {
    "frappe.desk.doctype.event.event.get_events": "your_app.overrides.custom_get_events"
}

# ==============
# UI Hooks
# ==============
app_include_js = "/assets/your_app/js/custom.js"
app_include_css = "/assets/your_app/css/custom.css"

# Path is relative to the app's module folder (your_app/your_app/)
doctype_js = {
    "Sales Order": "public/js/sales_order.js"
}
```

**How Frappe Discovers and Loads Hooks**

Frappe iterates all installed apps, imports each `hooks.py`, and merges all hook definitions into a single dictionary. The result is cached, so run `bench --site <site> clear-cache` (or restart) after editing `hooks.py`.

```python
# Simplified version of Frappe's hook loading
def _load_app_hooks(app_name=None):
    hooks = {}
    apps = [app_name] if app_name else get_installed_apps()

    for app in apps:
        try:
            app_hooks = get_module(f"{app}.hooks")
        except ImportError:
            continue

        for key, value in inspect.getmembers(app_hooks):
            if not key.startswith("_") and not isinstance(value, (types.ModuleType, types.FunctionType, type)):
                append_hook(hooks, key, value)

    return hooks
```

**Multiple apps can hook the same event** — all registered functions run in sequence:

```python
# App A hooks.py
doc_events = {"Customer": {"after_insert": "app_a.events.send_email"}}

# App B hooks.py
doc_events = {"Customer": {"after_insert": "app_b.events.create_task"}}

# Result: both run when a Customer is inserted
# Frappe merges them: ["app_a.events.send_email", "app_b.events.create_task"]
```

Because of this merging, `frappe.get_hooks("some_key")` always returns a **list** (or a dict whose values are lists), never a single string.

**Document Events Execution Order**

The order below is taken from `frappe/model/document.py` (`insert`, `run_before_save_methods`, `run_post_save_methods`). Controller methods and `doc_events` handlers with the same name run at the same point.

| Action | Events, in order |
|--------|------------------|
| Insert (`doc.insert()`) | `before_insert` → `before_validate` → `validate` → `before_save` → *row written* → `after_insert` → `on_update` → `on_change` |
| Save (`doc.save()`, docstatus 0) | `before_validate` → `validate` → `before_save` → *row written* → `on_update` → `on_change` |
| Submit (`doc.submit()`) | `before_validate` → `validate` → `before_submit` → *row written, docstatus = 1* → `on_update` → `on_submit` → `on_change` |
| Cancel (`doc.cancel()`) | `before_cancel` → *row written, docstatus = 2* → `on_cancel` → `on_change` |
| Update after submit | `before_update_after_submit` → *row written* → `on_update_after_submit` → `on_change` |
| Delete (`frappe.delete_doc`) | `on_trash` → `on_change` → *link check* → *row deleted* → `after_delete` |

Everything in one action runs in a single database transaction: an exception raised in any event (for example by `frappe.throw`) rolls the whole action back.

**on_trash and after_delete**

| Hook | When it fires | doc.name available? | DB record exists? |
|------|--------------|--------------------|--------------------|
| `on_trash` | Just **before** the document is deleted | ✅ Yes | ✅ Yes |
| `after_delete` | Just **after** the document is deleted | ✅ Yes | ❌ No |

Use `on_trash` to clean up related records or create audit entries. Use `after_delete` for post-deletion side effects like cache invalidation. See `hooks_examples/document_events.py` for complete implementations.

**Writing Hook Functions**

All document event hook functions receive `(doc, method=None)`. The `method` parameter contains the event name (e.g. `"on_submit"`).

```python
# your_app/events.py

import frappe
from frappe import _
from frappe.utils import getdate


def validate_sales_order(doc, method=None):
    """Validation hook: raise to block the save. Do NOT catch the exception."""
    if doc.delivery_date and getdate(doc.delivery_date) < getdate(doc.transaction_date):
        frappe.throw(_("Delivery date cannot be before transaction date"))


def on_sales_order_submit(doc, method=None):
    """Runs after the Sales Order is submitted (same transaction as the submit)."""
    if not doc.project:
        create_project_from_sales_order(doc)

    # Slow or failure-prone side effects go to a background job, queued only
    # once the submit has actually been committed.
    frappe.enqueue(
        "your_app.events.send_sales_order_notification",
        sales_order=doc.name,
        enqueue_after_commit=True,
    )


def create_project_from_sales_order(doc):
    """Create a project linked to the sales order"""
    project = frappe.get_doc({
        "doctype": "Project",
        "project_name": f"{doc.name} - {doc.customer}",
        "customer": doc.customer,
        "sales_order": doc.name,
        "expected_start_date": doc.transaction_date,
        "expected_end_date": doc.delivery_date,
    })
    project.insert()

    # Link back without re-running the Sales Order's own hooks
    doc.db_set("project", project.name)


def send_sales_order_notification(sales_order):
    """Background job: tell the document owner the order was submitted"""
    doc = frappe.get_doc("Sales Order", sales_order)
    frappe.sendmail(
        recipients=[doc.owner],
        subject=_("Sales Order {0} submitted").format(doc.name),
        message=_("Sales Order {0} for {1} has been submitted.").format(doc.name, doc.customer_name),
        reference_doctype=doc.doctype,
        reference_name=doc.name,
    )


def log_all_creates(doc, method=None):
    """Runs after ANY doctype is inserted."""
    frappe.logger().info(f"New {doc.doctype} created: {doc.name} by {frappe.session.user}")
```

**frappe.flags — Knowing the Context You Run In**

When importing data via the **Data Import** tool, Frappe sets `frappe.flags.in_import = True`. Use this flag to bypass checks that are context-sensitive or would block a clean bulk import:

```python
def validate(doc, method=None):
    # Skip expensive or context-sensitive checks during bulk import
    if frappe.flags.in_import:
        return

    # Normal validation
    check_customer_credit_limit(doc)
```

Common flags to be aware of:

| Flag | Set by | Meaning |
|------|--------|---------|
| `frappe.flags.in_import` | Data Import tool | A data import is running |
| `frappe.flags.in_test` | Test runner | Code is running under tests |
| `frappe.flags.in_migrate` | `bench migrate` | A migration is running |
| `frappe.flags.in_install` | App installation | An app is being installed |

### 8.2 Scheduled Events - Time-Based Automation

Scheduler hooks run background tasks at defined intervals via Frappe's job queue (Redis + RQ). The scheduler must be enabled for the site (`bench --site <site> enable-scheduler`).

```python
# hooks.py
scheduler_events = {
    "all": ["your_app.tasks.frequent_check"],   # every few minutes (4 by default)
    "hourly": ["your_app.tasks.hourly_sync"],
    "daily": ["your_app.tasks.send_expiry_notifications"],
    "weekly": ["your_app.tasks.weekly_report"],
    "monthly": ["your_app.tasks.monthly_cleanup"],
    "cron": {
        "0 2 * * *": ["your_app.tasks.nightly_report"],        # 02:00 every day
        "15 * * * *": ["your_app.tasks.sync_external_data"],   # minute 15 of every hour
        "*/15 * * * *": ["your_app.tasks.every_15_minutes"],   # every 15 minutes
    },
}
```

`daily`, `weekly` and `monthly` do **not** let you pick the time of day. When a job must run at a specific time, use a `cron` entry — never an `hourly` job that checks the clock and returns early.

Scheduled functions take no arguments and must **not** be decorated with `@frappe.whitelist()`: whitelisting would let any logged-in user trigger them through `/api/method/...`.

```python
# your_app/tasks.py

import frappe
from frappe.utils import add_days, nowdate


def send_expiry_notifications():
    """Daily job: notify customers whose contracts expire in the next 30 days"""
    expiring_contracts = frappe.get_all(
        "Contract",
        filters={
            "party_type": "Customer",
            "status": "Active",
            "end_date": ["between", [nowdate(), add_days(nowdate(), 30)]],
        },
        fields=["name", "party_name", "end_date"],
    )

    # Group by customer for one email per customer
    customer_contracts = {}
    for contract in expiring_contracts:
        customer_contracts.setdefault(contract.party_name, []).append(contract)

    for customer, contracts in customer_contracts.items():
        try:
            send_contract_expiry_notification(customer, contracts)
        except Exception:
            # One bad customer record must not stop the others
            frappe.log_error(title=f"Contract expiry notification failed for {customer}")


def send_contract_expiry_notification(customer, contracts):
    customer_email = frappe.db.get_value("Customer", customer, "email_id")
    if not customer_email:
        return

    lines = "".join(f"<li>{c.name} (ends {c.end_date})</li>" for c in contracts)
    frappe.sendmail(
        recipients=[customer_email],
        subject="Your contracts are expiring soon",
        message=f"<p>The following contracts expire within 30 days:</p><ul>{lines}</ul>",
        reference_doctype="Customer",
        reference_name=customer,
    )


def hourly_sync():
    """Sync data with an external system."""
    try:
        # Your sync logic
        pass
    except Exception:
        frappe.log_error(title="Hourly Sync Failed")
        raise  # re-raise so the Scheduled Job Log records the failure
```

`frappe.log_error(title=...)` called inside an `except` block stores the current traceback as the message.

To run a scheduled function by hand while developing:

```bash
bench --site dev.local execute your_app.tasks.send_expiry_notifications
```

Each run is recorded in the **Scheduled Job Log** list; the **Scheduled Job Type** list shows every registered job and when it last ran.

See `scheduler_jobs/daily_tasks.py` for more scheduled-job examples.

### 8.3 Background Jobs - Long-Running Tasks

A web request should return quickly. Anything slow (bulk updates, large reports, calls to external systems) belongs in a background job.

```python
# your_app/background_jobs.py

import frappe
from frappe.utils import flt


def enqueue_price_update(price_list, percentage_change):
    """Queue the job and return immediately"""
    frappe.enqueue(
        "your_app.background_jobs.update_prices",
        queue="long",      # "short", "default" or "long"
        timeout=3600,      # seconds
        price_list=price_list,
        percentage_change=flt(percentage_change),
    )


def update_prices(price_list, percentage_change):
    """Runs in a worker process"""
    prices = frappe.get_all(
        "Item Price",
        filters={"price_list": price_list},
        fields=["name", "price_list_rate"],
    )

    # One transaction on purpose. A percentage change is not repeatable: with a commit per
    # batch, a job that fails halfway and is run again would raise the first prices twice.
    for i, price in enumerate(prices, start=1):
        new_rate = price.price_list_rate * (1 + percentage_change / 100)
        frappe.db.set_value("Item Price", price.name, "price_list_rate", new_rate)

        if i % 100 == 0:
            frappe.publish_progress(i * 100 / len(prices), title="Updating prices")
```

Important `frappe.enqueue` arguments:

| Argument | Meaning |
|----------|---------|
| `queue` | `short`, `default` or `long` — each has its own default timeout |
| `timeout` | Maximum run time in seconds before the worker kills the job |
| `enqueue_after_commit=True` | Queue the job only if the current transaction commits |
| `now=True` | Do **not** queue: run the function immediately, synchronously, in the current process. Useful in tests and the console; in a web request it blocks the request |

Any other keyword arguments are passed to the function. The job runs as the user who enqueued it.

A complete example, including a safely exposed endpoint, is in `background_jobs/bulk_operations.py`.

**Monitoring Jobs and Workers**

- The **RQ Job** and **RQ Worker** lists in the Desk show queued, running, finished and failed jobs and the workers processing them.
- `bench --site dev.local show-pending-jobs` lists queued jobs for a site.
- `bench doctor` reports scheduler status and the workers that are online.
- `bench purge-jobs --site dev.local` removes pending jobs.

**Workers**

Workers are ordinary processes started by `bench worker`. In development the `Procfile` starts them when you run `bench start`; in production they are managed by supervisor (`bench setup supervisor`). To run a dedicated worker for one queue in the foreground:

```bash
bench worker --queue long
```

The number of worker processes in production is controlled by the `background_workers` key in `common_site_config.json`.

### 8.4 Email Queue

`frappe.sendmail` does not send immediately by default: it creates an **Email Queue** record and a background job sends it. That gives you retries, a visible status per email, and a web request that does not wait on SMTP.

```python
frappe.sendmail(
    recipients=["customer@example.com"],
    subject="Payment received",
    message="<p>Thank you for your payment.</p>",
    reference_doctype="Payment Entry",
    reference_name="ACC-PAY-2025-00001",
)
```

- You do not create Email Queue documents yourself — `frappe.sendmail` does it.
- Pass `now=True` only when the mail must go out before the function returns (it then blocks on SMTP).
- For many recipients, loop inside a background job and call `frappe.sendmail` once per recipient.
- Never expose a whitelisted method that accepts arbitrary recipients, subject or template from the client: it turns your site into a mail relay for every logged-in user.
- Failed and pending mails are visible in the **Email Queue** list.

### 8.5 Error Handling and Logging

The rule for hooks: **decide whether a failure should block the user's action.**

- Validation (`validate`, `before_submit`, `before_cancel`, …): let the exception propagate. `frappe.throw` rolls the transaction back and shows the message to the user. Wrapping validation in `try/except` silently saves invalid data.
- Non-essential side effects (notifications, syncing to another system): move them to a background job (`frappe.enqueue(..., enqueue_after_commit=True)`) so that a failure cannot break the save, and log it there.

```python
import frappe
from frappe import _


def validate_with_external_system(doc, method=None):
    """A check that must block the save when it fails."""
    try:
        result = call_external_api(doc)
    except Exception:
        # Record the technical details for the admin...
        frappe.log_error(
            title="External validation API error",
            message=frappe.get_traceback(),
            reference_doctype=doc.doctype,
            reference_name=doc.name,
        )
        # ...and stop the save with a message the user can act on
        frappe.throw(_("Could not validate with the external system. Please try again."))

    if not result.get("ok"):
        frappe.throw(_("External validation failed: {0}").format(result.get("message")))
```

`frappe.log_error` accepts `title`, `message`, `reference_doctype` and `reference_name` — nothing else. Put extra context into `message`.

To notify administrators, look users up by role through the `Has Role` table (roles are not a column on `User`); Frappe ships a helper for that:

```python
from frappe.utils.user import get_users_with_role


def notify_admins(subject, message):
    recipients = get_users_with_role("System Manager")  # enabled users only
    if recipients:
        frappe.sendmail(recipients=recipients, subject=subject, message=message)
```

### 8.6 Request, Session, Override and Custom Hooks

**Request and session lifecycle**

```python
# hooks.py

# Run at the start / end of every HTTP request
before_request = ["your_app.request.before_request"]
after_request = ["your_app.request.after_request"]

# Custom request authentication
auth_hooks = ["your_app.auth.validate_custom_token"]

# Session lifecycle
on_login = "your_app.auth.on_login"
on_session_creation = "your_app.auth.on_session_creation"
on_logout = "your_app.auth.on_logout"
```

```python
# your_app/request.py
import frappe


def before_request():
    """Called with no arguments before the request is handled."""
    pass


def after_request(response, request):
    """Called after the request has been handled."""
    response.headers["X-App-Version"] = "1.0"
```

```python
# your_app/auth.py
import frappe


def validate_custom_token():
    """Runs during request authentication. Use to validate custom headers/tokens."""
    # Validate the credential from frappe.request.headers,
    # then call frappe.set_user(user) to map the request to a user
    pass


def on_session_creation(login_manager):
    """Runs after a user session is created (after login)."""
    frappe.logger().info(f"Session created for {frappe.session.user}")
```

Keep `before_request` / `after_request` handlers very cheap: they run on every request.

**Override hooks**

Replace core behavior without touching core files.

```python
# hooks.py

# Replace a whitelisted API method
override_whitelisted_methods = {
    "frappe.desk.doctype.event.event.get_events": "your_app.overrides.custom_get_events"
}

# Replace a DocType's controller class
override_doctype_class = {
    "User": "your_app.overrides.CustomUser"
}
```

```python
# your_app/overrides.py
import frappe
from frappe import _
from frappe.core.doctype.user.user import User


class CustomUser(User):
    def validate(self):
        super().validate()
        # Administrator and Guest have @example.com addresses and must stay saveable
        if self.name in frappe.STANDARD_USERS:
            return
        if self.email and not self.email.endswith("@company.com"):
            frappe.throw(_("Only company email addresses are allowed."))
```

**UI and asset hooks**

```python
# hooks.py

# Include in all Desk pages
app_include_js = ["your_app.bundle.js"]
app_include_css = ["your_app.bundle.css"]

# Include for specific doctypes
doctype_js = {
    "Customer": "public/js/customer.js",
    "Sales Order": "public/js/sales_order.js"
}

# Include in website (portal) pages
web_include_js = ["your_app_web.bundle.js"]
web_include_css = ["your_app_web.bundle.css"]
```

**Custom hook types**

Frappe's hook system is fully dynamic — any variable in `hooks.py` becomes a hook type. You can create your own hook types and call them from your code.

```python
# App A hooks.py — defines a custom hook type
data_validation_hooks = {
    "Customer": "app_a.validators.validate_customer",
    "Item": "app_a.validators.validate_item"
}

# App B hooks.py — another app can also register the same hook type
data_validation_hooks = {
    "Sales Order": "app_b.validators.validate_sales_order"
}
```

```python
# Calling your custom hook from anywhere in your code
def run_custom_validation(doc):
    validation_hooks = frappe.get_hooks("data_validation_hooks")
    # Values are lists: several apps may register a handler for the same doctype
    for path in validation_hooks.get(doc.doctype, []):
        frappe.get_attr(path)(doc)
```

**A real example from Frappe core:**

```python
# frappe/hooks.py
extend_bootinfo = [
    "frappe.utils.telemetry.add_bootinfo",
    "frappe.core.doctype.user_permission.user_permission.send_user_permissions",
]

# frappe/sessions.py — calling the hook
for hook in frappe.get_hooks("extend_bootinfo"):
    frappe.get_attr(hook)(bootinfo=bootinfo)
```

## 🛠️ Practical Exercises

Try each exercise yourself first, then compare with the [solutions](SOLUTIONS.md).

### Exercise 8.1: Customer Welcome Hook

**Start from:** a custom app installed on a site with ERPNext, with an empty `your_app/events.py`.

Register an `after_insert` handler for Customer that creates a ToDo "Welcome call for <customer>" assigned to the creating user, and queues a welcome email when the customer has an `email_id`.

**Done when:** inserting a Customer from the Desk creates exactly one ToDo; a Customer without email still saves; a row appears in Email Queue for a Customer with email; a Data Import of customers creates no ToDos (`frappe.flags.in_import`).

### Exercise 8.2: Scheduled Sales Summary

**Start from:** the app from 8.1 and a site with a few submitted Sales Orders.

Add a job that runs at 06:00 every day and emails all System Managers the count and total of Sales Orders submitted the previous day.

**Done when:** the job is registered under `cron` (not `daily`) and appears in the Scheduled Job Type list after `bench migrate`; `bench --site <site> execute your_app.tasks.<fn>` queues one email; the function is not whitelisted; a forced exception shows up in Error Log and in Scheduled Job Log as failed.

### Exercise 8.3: Background Import with Progress

**Start from:** a CSV of 5,000 item prices attached to a File document.

Write a whitelisted method, restricted to one role, that enqueues a `long`-queue job to update Item Price records from the file.

**Done when:** the HTTP call returns in under a second; the job is visible in the RQ Job list; progress is published at least every 500 rows; a user without the role gets a permission error; a bad row is logged and does not stop the remaining rows.

## 🤔 Thought Questions

1. Which hook failures should block a document operation, and which should not?
2. When should you use background jobs vs synchronous processing?
3. How do you monitor and maintain scheduled jobs?
4. What are the security considerations for whitelisted methods?

## 📖 Further Reading

- [Frappe Hooks Documentation](https://docs.frappe.io/framework/user/en/python-api/hooks)
- [Background Jobs Guide](https://docs.frappe.io/framework/user/en/api/background_jobs)

## 🎯 Chapter Summary

Server hooks and schedulers provide powerful automation capabilities:

- **Hooks** enable cross-application event handling without touching core code
- **Document events** run in a fixed order inside one transaction
- **Schedulers** provide time-based automation; use `cron` for exact times
- **Background jobs** handle long-running tasks outside the web request
- **The email queue** makes sending reliable and non-blocking
- **Error handling** must distinguish failures that block the user from those that are only logged
