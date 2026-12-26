# Chapter 14: Debugging Like a Pro - Tools & Techniques

## 🎯 Learning Objectives

By the end of this chapter, you will master:
- **Using Developer Mode** and knowing what it does (and does not) change
- **Mastering bench console** for live environment introspection
- **Stepping through code** with `pdb` / `ipdb`
- **Choosing between** `frappe.logger()` and `frappe.log_error()`
- **Leveraging browser DevTools** for client-side debugging
- **Understanding permission** debugging techniques

## 📚 Chapter Topics

### 14.1 Developer Mode - The Debugging Foundation

**Enabling Developer Mode**

```bash
bench --site dev.local set-config developer_mode 1
bench --site dev.local clear-cache
```

This writes the key into the site's `site_config.json`:

```json
{
    "developer_mode": 1
}
```

**What Developer Mode Enables**

- You can create and edit **standard** (non-custom) DocTypes, Reports, Print Formats and similar documents from the Desk, and Frappe writes them as JSON/Python files into your app so they can be committed.
- Assets are built without minification, which makes client-side code readable in the browser.

Developer mode is a development setting: never enable it on a production site.

Two other real site config keys are useful while developing:

| Key | Effect |
|-----|--------|
| `allow_tests` | Allows `bench run-tests` on the site (`bench --site dev.local set-config allow_tests true`) |
| `logging` | When set to `2`, every SQL query is added to the request's debug log |

```python
# Conditional code based on developer mode
import frappe
from frappe.utils.logger import set_log_level

if frappe.conf.developer_mode:
    set_log_level("DEBUG")   # level used by loggers created via frappe.logger()
```

**Seeing What a Save Will Change**

Inside `validate` / `before_save` / `on_update`, the document as it was loaded from the database is available, so you can inspect exactly what changed:

```python
def validate(self):
    before = self.get_doc_before_save()   # None for a new document
    if before and self.has_value_changed("status"):
        frappe.logger().debug(f"{self.name}: status {before.status} -> {self.status}")
```

### 14.2 Bench Console - Live Environment Introspection

**Mastering the Bench Console**

```bash
bench --site dev.local console
# reload edited modules automatically:
bench --site dev.local console --autoreload
```

```python
# 1. Basic document operations
frappe.get_doc('Customer', 'CUST-00001')
frappe.get_all('Customer', limit=5)
frappe.db.count('Sales Order')

# 2. Querying
frappe.db.sql("SELECT name FROM `tabCustomer` WHERE customer_group = %s", ('Commercial',), as_dict=True)
frappe.get_list('Sales Order', filters={'docstatus': 1}, fields=['name', 'grand_total'])

# 3. Document manipulation
doc = frappe.get_doc('Customer', 'CUST-00001')
doc.customer_name = 'New Name'
doc.save()
frappe.db.commit()   # the console does not commit for you

# 4. Permission testing (the console runs as Administrator; switch user first)
frappe.set_user('user@example.com')
frappe.has_permission('Customer', 'write', 'CUST-00001')
frappe.get_roles()
frappe.permissions.get_user_permissions(frappe.session.user)
frappe.set_user('Administrator')

# 5. System information
frappe.get_system_settings('time_zone')
frappe.conf.developer_mode
frappe.get_hooks('doc_events')
```

**Console Helpers**

`debugging_scripts/debug_utils.py` contains ready-made helpers for the console: `doc`, `sql`, `perms`, `inspect_doctype`, `debug_user`, `profile_query`, `trace_hooks` and `try_run`. Copy the file into your app (for example `your_app/debug_utils.py`) and import it:

```python
from your_app.debug_utils import inspect_doctype, debug_user, profile_query, trace_hooks

inspect_doctype('Sales Order')
debug_user('user@example.com')
profile_query("SELECT COUNT(*) FROM `tabSales Order` WHERE docstatus = 1")
trace_hooks('Sales Order')
```

**Debugging SQL**

```python
# Log the query that was actually sent; explain=True adds the EXPLAIN output
frappe.db.sql(
    "SELECT name FROM `tabSales Order` WHERE customer = %s",
    ("CUST-00001",),
    debug=True,
    explain=True,
)
```

In the console the query is printed (on v14, only when the `logging` site config key is set). For a plain SQL prompt on the site's database use `bench --site dev.local mariadb`.

**Frappe Recorder**

The Recorder captures every request together with its SQL queries, their duration and stack traces — the quickest way to find N+1 queries and slow statements. Open `/app/recorder` in the Desk and press **Start**, or use `bench --site dev.local start-recording` / `stop-recording`, reproduce the slow action, then inspect the captured requests.

**Background jobs and the scheduler**

```bash
bench doctor                                   # scheduler status and workers online
bench --site dev.local show-pending-jobs       # jobs waiting in the queues
bench --site dev.local execute your_app.tasks.daily_job   # run one function directly
```

### 14.3 Using `pdb` / `ipdb` with Bench

Standard Python debuggers work inside Frappe's processes. The key is to run the process in the **foreground** so that its terminal is attached, not as a daemonised supervisor worker.

**Step 1 — run bench in the foreground**

```bash
# Terminal 1: start the web server without supervisor so stdout is visible
bench serve --port 8000
# or for background workers:
bench worker --queue default
```

**Step 2 — insert a breakpoint in your code**

```python
# any controller or hook in your app
def validate(self):
    # Standard library — no extra install needed (Python 3.7+)
    breakpoint()          # equivalent to import pdb; pdb.set_trace()
    self.validate_amounts()
```

For a richer REPL (syntax highlighting, tab completion) install `ipdb`:

```bash
bench pip install ipdb
```

```python
import ipdb; ipdb.set_trace()
```

**Step 3 — trigger the code path** (save the document, call the API, etc.) and the debugger prompt appears in Terminal 1.

Common pdb commands:

| Command | Action |
|---------|--------|
| `n` | next line (step over) |
| `s` | step into function |
| `c` | continue execution |
| `p expr` | print expression |
| `pp expr` | pretty-print expression |
| `l` | list surrounding source |
| `bt` | print call stack |
| `q` | quit debugger |

> **Note:** Never leave `breakpoint()` calls in committed code. Use a pre-commit hook or `grep -r "breakpoint()" apps/your_app` in CI to catch them.

### 14.4 Error Logging Best Practices

**`frappe.logger()` vs `frappe.log_error()` — When to Use Which**

| | `frappe.logger()` | `frappe.log_error()` |
|---|---|---|
| **What it does** | Returns a Python `logging.Logger`; writes to `logs/<module>.log` in the bench and in the site's `logs/` folder (`frappe.log` when no module name is given) | Creates an **Error Log** document in the database |
| **Severity levels** | DEBUG, INFO, WARNING, ERROR, CRITICAL | Always stored as an error; no severity levels |
| **Visible in UI** | No (file only) | Yes — Desk → Error Log list |
| **Performance** | Very low overhead | Writes a DB row; avoid in hot paths |
| **Best for** | Diagnostic traces, INFO/DEBUG messages, performance timings | Unexpected exceptions that need human review |
| **Retention** | Rotating files (`max_size`, `file_count`) | Cleared automatically after the retention period configured in **Log Settings** |

```python
import frappe

# --- Use frappe.logger() for routine diagnostics ---
logger = frappe.logger("asset_management", allow_site=True, file_count=50)

def sync_assets():
    logger.info("Starting asset sync")
    try:
        count = _do_sync()
        logger.info("Sync complete: %d assets processed", count)
    except Exception:
        # Log full traceback to file at ERROR level
        logger.exception("Asset sync failed")
        raise

# --- Use frappe.log_error() for exceptions that need a ticket ---
def submit_asset(asset_name: str):
    try:
        doc = frappe.get_doc("Asset", asset_name)
        doc.submit()
    except Exception as exc:
        # Creates an Error Log row visible in the Desk
        frappe.log_error(
            title=f"Failed to submit Asset {asset_name}",
            message=frappe.get_traceback(),
            reference_doctype="Asset",
            reference_name=asset_name,
        )
        frappe.throw(f"Could not submit asset: {exc}")
```

`frappe.log_error` accepts `title`, `message`, `reference_doctype` and `reference_name` only. When `message` is omitted inside an `except` block, the current traceback is stored.

Rule of thumb: use `frappe.logger()` for everything you would normally `print()` during development, and `frappe.log_error()` only when you need the error to surface in the Desk for an admin to act on.

**What Not to Log**

Error Log rows and log files are readable by administrators and often end up in support tickets. Never write these into them:

- Request headers or cookies — `Cookie` carries the session id and `Authorization` carries API keys and secrets
- Passwords, tokens, or full request bodies of authentication and payment endpoints
- Personal data that is not needed to diagnose the problem

Log the method, the path and the user (`frappe.request.method`, `frappe.request.path`, `frappe.session.user`) — that is almost always enough.

**A Small Logging Decorator**

```python
import functools

import frappe


def log_errors(title):
    """Log unexpected exceptions to Error Log, then re-raise them."""

    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            try:
                return func(*args, **kwargs)
            except frappe.ValidationError:
                raise  # expected, user-facing errors are not logged
            except Exception:
                frappe.log_error(title=f"{title}: {func.__name__}")
                raise

        return wrapper

    return decorator


@log_errors("Shipping integration")
def push_shipment(delivery_note):
    ...
```

Always re-raise: swallowing the exception hides the failure from the caller and lets the surrounding transaction commit half-finished work.

### 14.5 Browser DevTools for Client-Side Debugging

**What Frappe gives you in the console**

Open DevTools (F12) on any Desk page. These globals are always available:

| Expression | Shows |
|------------|-------|
| `cur_frm` | The form currently open |
| `cur_frm.doc` | The document as the client holds it (including unsaved changes) |
| `cur_frm.fields_dict.customer` | One field's control; `.df` is its definition |
| `cur_frm.perm` | Permissions per permlevel (`cur_frm.perm[0].write`) |
| `frappe.boot` | Everything sent at page load (user, system settings, `developer_mode`) |
| `frappe.session.user` | The logged-in user |
| `locals["Sales Order"]` | Documents loaded in the client-side cache |

The **Network** tab is the place to debug server calls: filter by `api/method`, open a request and look at *Payload* (what the client sent) and *Response* (`message` on success; `exc` and `_server_messages` on failure).

**Optional helpers**

```javascript
// public/js/debug_tools.js - client-side debugging helpers (developer mode only)

if (frappe.boot.developer_mode) {
    window.FrappeDebug = {
        // Summarise the current form: fields, values and permissions
        inspectForm: function () {
            if (!cur_frm) {
                console.error('No current form found');
                return;
            }

            const frm = cur_frm;
            console.group(`Form Inspection: ${frm.doctype} ${frm.docname}`);
            console.log('Document:', frm.doc);

            const fields = {};
            Object.keys(frm.fields_dict).forEach(function (fieldname) {
                const field = frm.fields_dict[fieldname];
                fields[fieldname] = {
                    type: field.df.fieldtype,
                    value: frm.doc[fieldname],
                    hidden: field.df.hidden,
                    read_only: field.df.read_only,
                    permlevel: field.df.permlevel
                };
            });
            console.table(fields);

            // frm.perm is indexed by permlevel
            console.log('Permissions (permlevel 0):', frm.perm[0]);
            console.groupEnd();
        },

        // Fetch a document from the server and print it
        inspectDocument: function (doctype, name) {
            frappe.call({
                method: 'frappe.client.get',
                args: { doctype: doctype, name: name },
                callback: function (r) {
                    console.log(`${doctype} ${name}:`, r.message);
                }
            });
        },

        // Time a whitelisted method call
        debugAPICall: function (method, args = {}) {
            const startTime = performance.now();

            frappe.call({
                method: method,
                args: args,
                callback: function (r) {
                    console.log(`${method}: ${(performance.now() - startTime).toFixed(2)}ms`, r.message);
                },
                error: function (r) {
                    console.error(`${method} failed after ${(performance.now() - startTime).toFixed(2)}ms`, r);
                }
            });
        }
    };
}
```

Load it through `app_include_js` in `hooks.py`. Because the helpers are defined only when `frappe.boot.developer_mode` is set, they do nothing on a production site.

### 14.6 Permission Debugging

**Start with the built-in tools**

- **Role Permissions Manager** (`/app/permission-manager`) — which role has which rights on a DocType, per permlevel.
- **Permitted Documents For User** report — which documents of a DocType a given user can see.
- **User Permission** list — the row-level restrictions applied to a user.
- **Permission Inspector** (v15+) — pick a user, DocType, document and permission type and see why access is granted or denied.

In v15+ the same explanation is available in code:

```python
frappe.has_permission("Sales Order", "write", "SAL-ORD-2025-00001", user="user@example.com", debug=True)
```

**A console helper**

```python
# your_app/permission_debug.py - Permission debugging tools

import frappe
from frappe.permissions import get_doc_permissions, get_role_permissions, get_user_permissions

PTYPES = ['read', 'write', 'create', 'delete', 'submit', 'cancel', 'amend']


def debug_document_permission(doctype, name, user=None):
    """Explain why a user has / does not have permission on a document"""
    user = user or frappe.session.user
    doc = frappe.get_doc(doctype, name)

    print(f"\n=== Permission Debug: {user} on {doctype} {name} ===\n")

    # 1. Final answer per permission type
    print("--- Effective permissions ---")
    for ptype in PTYPES:
        allowed = frappe.has_permission(doctype, ptype, doc, user)
        print(f"{ptype}: {'✓' if allowed else '✗'}")

    # 2. What the user's roles grant on the DocType (before row-level rules)
    print("\n--- Role permissions on the DocType ---")
    print(f"Roles: {', '.join(frappe.get_roles(user))}")
    role_perms = get_role_permissions(frappe.get_meta(doctype), user=user)
    print({ptype: role_perms.get(ptype, 0) for ptype in PTYPES})

    # 3. What is left for this particular document
    print("\n--- Permissions on this document ---")
    print(get_doc_permissions(doc, user=user))
    print(f"Owner: {doc.owner} (is owner: {doc.owner == user})")
    print(f"DocStatus: {doc.docstatus}")

    # 4. User permissions (row-level)
    print("\n--- User Permissions ---")
    debug_user_permissions(user)

    # 5. permission_query_conditions hooks (affect list views / frappe.get_list)
    print("\n--- Permission Query Conditions ---")
    hooks = frappe.get_hooks("permission_query_conditions")
    for path in hooks.get(doctype, []):
        condition = frappe.get_attr(path)(user)
        print(f"{path}: {condition!r}")
    if not hooks.get(doctype):
        print("No permission_query_conditions hooks for this DocType")

    # 6. Custom DocPerm rows (these replace the standard permissions of the DocType)
    print("\n--- Custom DocPerm ---")
    custom_perms = frappe.get_all(
        'Custom DocPerm',
        filters={'parent': doctype},
        fields=['role', 'permlevel', 'if_owner'] + PTYPES[:6],
    )
    for perm in custom_perms:
        granted = [p for p in PTYPES[:6] if perm.get(p)]
        print(f"{perm.role} (level {perm.permlevel}, if_owner={perm.if_owner}): {', '.join(granted)}")
    if not custom_perms:
        print("No Custom DocPerm rows (standard permissions apply)")


def debug_user_permissions(user=None):
    """Print all User Permissions of a user"""
    user = user or frappe.session.user

    # {doctype: [{"doc": ..., "applicable_for": ..., "is_default": ...}, ...]}
    user_perms = get_user_permissions(user)

    if not user_perms:
        print("No user permissions found")
        return

    for allow_doctype, rows in user_perms.items():
        print(f"{allow_doctype}:")
        for row in rows:
            scope = row.get("applicable_for") or "all DocTypes"
            print(f"  {row.get('doc')} (applies to: {scope})")
```

If a permission change does not seem to take effect, clear the user's cache — permissions and user permissions are cached:

```python
frappe.clear_cache(user="user@example.com")
```

Remember that `frappe.get_all` and `frappe.get_doc` do **not** check permissions; only `frappe.get_list`, `doc.check_permission()` / `frappe.has_permission()` and the REST/Desk endpoints do. "The user can see data they should not" is very often a whitelisted method that uses `get_all`.

## 🛠️ Practical Exercises

Try each exercise yourself first, then compare with the [solutions](SOLUTIONS.md).

### Exercise 14.1: Developer Mode and SQL Debugging

**Start from:** a development site with ERPNext and at least 100 Sales Orders.

Enable developer mode, then use `frappe.db.sql(..., debug=True, explain=True)` and the Recorder to analyse the Sales Order list view filtered by customer.

**Done when:** you can state how many SQL queries the list request runs, which one is slowest, and which index (if any) the filter on `customer` uses according to EXPLAIN.

### Exercise 14.2: Console Mastery

**Start from:** `debugging_scripts/debug_utils.py` copied into your app.

Add a helper `changed_fields(doc)` that, for an unsaved in-memory document, returns the fields whose values differ from the database.

**Done when:** in `bench console`, loading a Customer, changing `customer_name` and calling `changed_fields(doc)` returns exactly `{'customer_name': (old, new)}`, and returns `{}` for an unmodified document.

### Exercise 14.3: Error Logging

**Start from:** a whitelisted method in your app that calls an external HTTP API.

Make failures of the external call produce one Error Log entry linked to the document being processed, and a clear message for the user.

**Done when:** a simulated timeout creates exactly one Error Log row with `reference_doctype`/`reference_name` set and a traceback as message; the row contains no request headers or credentials; the user sees a translated message, not a traceback.

## 🤔 Thought Questions

1. How do you balance debugging features with production performance?
2. What are the security implications of detailed error logging?
3. How do you debug intermittent issues that are hard to reproduce?
4. What tools and techniques work best for client-side vs server-side debugging?

## 📖 Further Reading

- [Frappe Debugging Guide](https://docs.frappe.io/framework/user/en/debugging)
- [Frappe Logging](https://docs.frappe.io/framework/user/en/logging)
- [Frappe Profiling and Recorder](https://docs.frappe.io/framework/user/en/profiling)
- [Chrome DevTools Documentation](https://developer.chrome.com/docs/devtools)
- [Python Logging](https://docs.python.org/3/library/logging.html)

## 🎯 Chapter Summary

Professional debugging requires a systematic approach:

- **Developer Mode** lets you edit standard documents and serves readable assets
- **Bench Console** enables live environment introspection
- **pdb / ipdb** let you step through server code in a foreground process
- **Logging** — `frappe.logger()` for diagnostics, `frappe.log_error()` for errors someone must act on, and never secrets
- **Browser DevTools** are essential for client-side debugging
- **Permission Debugging** starts with the built-in tools and `frappe.permissions`
- **The Recorder** shows the SQL behind every request
