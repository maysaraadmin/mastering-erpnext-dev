# Chapter 33: Interview Preparation Guide

## 🎯 Learning Objectives

By the end of this chapter, you will be prepared for:

- **Junior Developer** positions (1-2 years experience)
- **Senior Developer** positions (3+ years experience)  
- **Technical Lead** roles requiring Frappe expertise
- **ERPNext Consultant** interviews
- **Framework Architecture** discussions

## 📚 Chapter Topics

### 33.1 Junior Developer Questions (1-14)

**1. What is the Frappe Framework, and how is it different from traditional web frameworks?**

**Answer:** Frappe is a metadata-driven, full-stack framework that uses DocTypes to define both data structure and behavior. Unlike traditional frameworks that separate database models, API endpoints, and UI components, Frappe generates all three from a single DocType definition.

**Key Differences:**
- **Traditional**: Separate models.py, views.py, urls.py, serializers.py
- **Frappe**: Single DocType definition generates database table, REST API, and UI
- **Metadata-driven**: Configuration over code for common operations
- **Built-in features**: Permissions, workflows, audit trails included

**2. What are DocTypes in Frappe? How do you create one?**

**Answer:** A DocType is a metadata definition that describes a document type in Frappe. It defines fields, permissions, relationships, and behavior.

**Creating a DocType:**

1. Enable `developer_mode` on a development site.
2. Open **DocType > New** in Desk, choose the module of your app, add fields and permissions, save.
3. Frappe writes `<app>/<module>/doctype/<name>/<name>.json` plus a boilerplate `.py` controller, `.js` form script and test file. Commit them.
4. Other sites get the DocType with `bench --site <site> migrate`.

With `developer_mode` off you can still create a DocType, but it is a *custom* DocType that lives only in that site's database. There is no bench command that creates a DocType.

**3. What is the difference between a DocType and a Document in Frappe?**

**Answer:** 
- **DocType**: The blueprint/template that defines structure and behavior
- **Document**: An actual instance/record of that DocType

**Analogy:** DocType is like a class in OOP, Document is like an object instance.

**4. What is the difference between a DocType and a Custom Field in Frappe?**

**Answer:**
- **DocType**: Complete document definition with full lifecycle
- **Custom Field**: Additional field added to existing DocType without modifying core

**Use Cases:**
- Custom Field: Add extra field to standard ERPNext DocType
- DocType: Create entirely new document type

**5. What is a Frappe Hook, and why is it used?**

**Answer:** Hooks are extension points that allow apps to execute code at specific events or integrate with Frappe's core functionality.

**Types of Hooks:**
```python
# hooks.py
doc_events = {
    "Sales Order": {
        "validate": "my_app.utils.validate_sales_order",
        "on_submit": "my_app.utils.create_delivery"
    }
}

app_include_js = "/assets/my_app/js/custom.js"
app_include_css = "/assets/my_app/css/custom.css"
```

**6. How would you implement a custom API in Frappe?**

**Answer:** Use the `@frappe.whitelist()` decorator. The function becomes callable at `/api/method/<dotted.path>`:

```python
# my_app/api.py
import frappe


@frappe.whitelist()
def get_customer_orders(customer_id):
    """Get the orders of a customer that the current user may read."""
    # get_list applies role permissions, User Permissions and sharing.
    # get_all would return every row regardless of who is asking.
    return frappe.get_list(
        "Sales Order",
        filters={"customer": customer_id},
        fields=["name", "transaction_date", "grand_total", "status"],
    )
```

```javascript
// Call from client
frappe.call({
    method: "my_app.api.get_customer_orders",
    args: {customer_id: "CUST-001"},
    callback: function(r) {
        console.log(r.message);
    }
});
```

**7. How does Role-Based Permission work in Frappe?**

**Answer:** Permissions are rules stored per DocType. Each rule is a combination of a **role**, a **permission level** and a set of **rights**.

- **Role**: assigned to users (e.g. "Sales Manager", "System Manager"). A user's rights are the union of the rules of all their roles.
- **Rights**: read, write, create, delete, submit, cancel, amend, report, export, import, share, print, email, select.
- **Permission level (permlevel)**: an integer 0-9 that groups *fields*. Level 0 controls access to the document itself; fields with a higher `permlevel` are only readable/writable by roles that have a rule at that level. It is not a list of actions.
- **If Owner**: the rule applies only to documents the user created.
- **User Permissions**: restrict a user to documents linked to specific values (e.g. one Company or Territory).
- **Sharing**: grants access to a single document to a single user.

**Example:**
```json
{
    "permissions": [
        {"role": "Sales Manager", "permlevel": 0, "read": 1, "write": 1, "create": 1, "submit": 1},
        {"role": "Accounts Manager", "permlevel": 1, "read": 1, "write": 1}
    ]
}
```

**8. Explain the concept of workflow in Frappe.**

**Answer:** Workflows define state transitions and business rules for documents:

**Key Components:**
- **States**: each state has a name, the `docstatus` (0, 1 or 2) the document has in that state, and the role that may edit the document while it is in that state.
- **Transitions**: from a state, an action (e.g. "Approve") leads to a next state; each transition names the role allowed to perform it and optionally a Python condition.
- **Workflow State field**: a field (default `workflow_state`) added to the DocType to store the current state.

**Example (fieldnames of the Workflow DocType):**
```python
workflow = {
    "doctype": "Workflow",
    "workflow_name": "Leave Approval",
    "document_type": "Leave Application",
    "is_active": 1,
    "workflow_state_field": "workflow_state",
    "states": [
        {"state": "Draft", "doc_status": "0", "allow_edit": "Employee"},
        {"state": "Pending Approval", "doc_status": "0", "allow_edit": "Leave Approver"},
        {"state": "Approved", "doc_status": "1", "allow_edit": "Leave Approver"},
        {"state": "Rejected", "doc_status": "0", "allow_edit": "Leave Approver"},
    ],
    "transitions": [
        {"state": "Draft", "action": "Submit for Approval", "next_state": "Pending Approval", "allowed": "Employee"},
        {"state": "Pending Approval", "action": "Approve", "next_state": "Approved", "allowed": "Leave Approver"},
        {"state": "Pending Approval", "action": "Reject", "next_state": "Rejected", "allowed": "Leave Approver"},
    ],
}
```

The state and action names must exist as Workflow State and Workflow Action Master records. Transitions can only move docstatus forward (0 → 1 → 2).

**9. What is the purpose of the `bench` command in Frappe?**

**Answer:** Bench is Frappe's command-line tool for managing apps, sites, and development workflows:

**Key Commands:**
```bash
# Site Management
bench new-site mysite.localhost
bench --site mysite.localhost migrate
bench --site mysite.localhost backup

# App Management  
bench new-app my_custom_app
bench get-app erpnext --branch version-15
bench --site mysite.localhost install-app my_custom_app

# Development
bench start
bench build
bench watch

# Database
bench --site mysite.localhost console
bench --site mysite.localhost mariadb
```

**10. How does Frappe manage database migrations?**

**Answer:** `bench --site <site> migrate` does two different things:

1. **Schema sync (automatic)**: Frappe compares each DocType JSON in the installed apps with the database and adds or alters columns to match. You never write `ALTER TABLE` to add a field. Columns of removed fields are left in place (use `trim-tables` to drop them).
2. **Patches (written by you)**: Python functions listed in the app's `patches.txt`, used to migrate *data*. Each patch runs once per site; executed patches are recorded in the Patch Log DocType.

`patches.txt` has two sections: `[pre_model_sync]` patches run before the schema sync (when you still need the old columns), `[post_model_sync]` patches run after it.

**Example Patch:**
```python
# my_app/patches/v1_0/set_default_customer_group.py
import frappe


def execute():
    """Fill customer_group on old records. Safe to run twice."""
    frappe.db.sql(
        """
        UPDATE `tabCustomer`
        SET customer_group = %s
        WHERE customer_group IS NULL OR customer_group = ''
        """,
        ("Commercial",),
    )
```

`migrate` also syncs fixtures, dashboards and translations, and rebuilds the search index.

**11. What is a patch in Frappe?**

**Answer:** A patch is a Python module with an `execute()` function, listed in `patches.txt`, that `bench migrate` runs exactly once per site. Patches are for data changes that the schema sync cannot do: back-filling a new field, renaming a field while keeping its values (`frappe.model.utils.rename_field.rename_field`), moving data between DocTypes, deleting obsolete records. Write them so that running them a second time does no harm.

**12. How would you handle data migration in Frappe from an external system to ERPNext?**

**Answer:** Use a combination of tools and approaches:

**Migration Strategy:**
1. **Data Import tool** (or `bench data-import`) for masters that map cleanly to one DocType
2. **Scripts** using the document API when data needs transformation, so validations and hooks still run
3. **Load order**: masters before transactions; opening balances instead of full history where possible
4. **Reconcile**: compare counts and totals with the legacy system before go-live

**Example Migration Script:**
```python
import frappe


def migrate_customers(rows):
    """rows: list of dicts read from the legacy export."""
    frappe.flags.in_import = True
    for row in rows:
        if frappe.db.exists("Customer", {"customer_name": row["name"]}):
            continue
        try:
            frappe.get_doc({
                "doctype": "Customer",
                "customer_name": row["name"],
                "customer_type": "Company",
                "customer_group": "Commercial",
                "territory": "All Territories",
            }).insert()
        except Exception:
            frappe.log_error(title=f"Customer migration failed: {row['name']}")
    frappe.flags.in_import = False
    frappe.db.commit()
```

Email addresses and phone numbers belong in linked Contact and Address documents, not on the Customer. Chapter 40 covers this in detail.

**13. What do you know about Fixtures?**

**Answer:** Fixtures are database records that an app exports to JSON files so they can be version-controlled and loaded into other sites.

**Typical fixtures:** Custom Field, Property Setter, Role, Workflow, Print Format, Client Script. (Standard DocTypes are not fixtures; they are already files in the app.)

**Usage:**
```python
# hooks.py
fixtures = [
    "Workflow",
    {"dt": "Custom Field", "filters": [["module", "=", "My App"]]},
]
```

```bash
# Export: writes <app>/<app>/fixtures/*.json
bench --site mysite.localhost export-fixtures

# Import: there is no separate command; fixtures are loaded on install and on every migrate
bench --site mysite.localhost migrate
```

**14. What do you know about Property Setter?**

**Answer:** A Property Setter is a record that overrides one property of a standard DocType or one of its fields (label, hidden, reqd, default, options, ...) for a single site, without touching the app's files. Customize Form creates them for you. They are applied when the DocType's metadata is loaded, so they affect every user; they are static values, not conditions, so they cannot hide a field "for one role" (use `permlevel` for that) or "when X" (use `depends_on`).

**Example:**
```python
from frappe.custom.doctype.property_setter.property_setter import make_property_setter

# make_property_setter(doctype, fieldname, property, value, property_type)
make_property_setter("Sales Order", "delivery_date", "reqd", 0, "Check")
```

To ship Property Setters with an app, export them as fixtures.

### 33.2 Senior Developer Questions (15-26)

**15. What is the difference between Redis cache and local cache in Frappe?**

**Answer:**
- **Redis cache** (`frappe.cache`): shared by all web and worker processes of the bench, survives across requests, must be invalidated explicitly or with an expiry.
- **Local cache** (`frappe.local.cache`, and `frappe.local` in general): a per-request dictionary inside one process. It is discarded when the request ends. Frappe uses it as a first-level cache in front of Redis so the same key is not fetched twice in one request.

Both are used in development and production alike. The database is the source of truth; anything in either cache must be rebuildable from it.

**16. What is the difference between Frappe and ERPNext?**

**Answer:**
- **Frappe**: The underlying framework for building applications
- **ERPNext**: The ERP application built on Frappe framework

**Relationship:**
- Frappe provides: ORM, UI framework, permissions, workflows
- ERPNext provides: Accounting, Inventory, HR, CRM modules
- Other Frappe apps: HRMS, Healthcare, Education, Webshop (separate apps since v14/v15)

**17. What do you know about bench commands? What commands do you know about?**

**Answer:** Comprehensive command suite for Frappe development:

**Essential Commands:**
```bash
# Development
bench start              # Start development server
bench build             # Build assets
bench watch             # Watch for changes

# Database
bench --site site migrate                 # Sync schema, run patches
bench --site site backup --with-files     # Backup database and files
bench --site site restore /path/to/backup.sql.gz

# Apps
bench new-app app_name                     # Create new app
bench get-app <git-url> --branch <branch>  # Download an app into the bench
bench --site site install-app app_name     # Install app on site

# Utilities
bench doctor            # Check system health
bench --site site console       # Python console
bench --site site mariadb       # Database shell
```

**18. What is the architecture of Frappe and bench?**

**Answer:** Multi-layered architecture:

**Frappe Framework Architecture:**
- **Core**: Database layer, ORM, permissions
- **API**: REST endpoints, real-time updates
- **UI**: Desk interface, form builder
- **Apps**: Modular application system

**Bench Architecture:**
- **Multi-site**: Single codebase, multiple sites
- **App isolation**: Each app in separate folder
- **Shared resources**: Common libraries, frameworks
- **Environment management**: Virtual environment per bench

**19. How does Frappe handle database transactions? Explain commit and rollback.**

**Answer:** Each request (and each background job) runs in one database transaction.

- If the request finishes without an exception, Frappe commits. (GET requests are not committed; they are expected to be read-only.)
- If an exception propagates, Frappe rolls back everything the request wrote.
- So inside controllers and whitelisted methods you normally never call `frappe.db.commit()`. Committing by hand breaks this all-or-nothing guarantee.

```python
# Manual control: only in scripts, patches and long background jobs
frappe.db.commit()
frappe.db.rollback()

# Savepoints: undo part of a transaction
frappe.db.savepoint("sp1")
try:
    risky_step()
except Exception:
    frappe.db.rollback(save_point="sp1")
```

**Good to know:**
- MariaDB DDL statements (`ALTER TABLE`, `CREATE INDEX`) commit implicitly.
- A transaction that performs too many writes is aborted with `TooManyWritesError` (the limit is 200,000 on v15 and can be changed with `max_writes_per_transaction`); commit in batches in bulk jobs.
- `frappe.enqueue(..., enqueue_after_commit=True)` queues the job only if the current transaction commits.

**20. What are the different types of hooks in Frappe?**

**Answer:** Comprehensive hook system for extensibility:

**Hook Categories:**
```python
# Document Events
doc_events = {
    "Sales Order": {
        "validate": "my_app.validate_so",
        "on_submit": "my_app.submit_so"
    }
}

# UI Hooks
app_include_js = "/assets/my_app/js/custom.js"
app_include_css = "/assets/my_app/css/custom.css"
doctype_js = {"Sales Order": "public/js/sales_order.js"}
extend_bootinfo = "my_app.boot.extend_bootinfo"

# Scheduler Events
scheduler_events = {
    "daily": ["my_app.tasks.daily_task"],
    "cron": {"*/15 * * * *": ["my_app.tasks.every_15_minutes"]},
}

# Install / migrate hooks
after_install = "my_app.install.after_install"
after_migrate = "my_app.install.after_migrate"

# Permission Hooks (keyed by DocType)
has_permission = {"Sales Order": "my_app.permissions.has_permission"}
permission_query_conditions = {"Sales Order": "my_app.permissions.get_query_conditions"}

# Overrides
override_doctype_class = {"ToDo": "my_app.overrides.CustomToDo"}
override_whitelisted_methods = {"frappe.client.get_count": "my_app.api.get_count"}
```

There are no top-level `before_insert` / `after_insert` hooks; document events always go inside `doc_events` (use `"*"` as the DocType to hook every DocType).

**21. How do you optimize performance in Frappe applications?**

**Answer:** Multi-level optimization approach:

**Measure first:** turn on the Recorder (`/app/recorder`), repeat the slow action, and look at the number and duration of queries.

**Database:**
```python
# Fetch only the fields you need, in one query instead of get_doc in a loop
orders = frappe.get_all("Sales Order", filters={"docstatus": 1}, fields=["name", "grand_total"])

# Add an index for a column you filter on often
# (or tick "Index" on the field / Search Index in Customize Form)
frappe.db.add_index("Sales Order", ["customer", "transaction_date"])

# Insert many rows without creating documents (no validations, no hooks)
frappe.db.bulk_insert(
    "My Log",
    fields=["name", "message"],
    values=[("LOG-1", "a"), ("LOG-2", "b")],
)
```

**Cache:**
```python
def get_customer_rates():
    cache_key = "my_app:customer_rates"
    rates = frappe.cache().get_value(cache_key, expires=True)
    if rates is None:
        rates = compute_customer_rates()
        frappe.cache().set_value(cache_key, rates, expires_in_sec=3600)
    return rates
```

**Other levers:** move slow work to background jobs (`frappe.enqueue`), use `frappe.get_cached_doc` / `frappe.db.get_value(..., cache=True)` for settings and masters, and read query plans with `frappe.db.sql(query, explain=True)`.

**22. What is the purpose of the `frappe.local` object?**

**Answer:** `frappe.local` is a Werkzeug `Local`: storage that is private to the current request (or job). It is what lets one process serve several sites safely. Most `frappe.*` shortcuts are proxies to it.

**Common attributes:**
```python
frappe.local.site        # current site name
frappe.local.conf        # merged common_site_config.json + site_config.json  (frappe.conf)
frappe.local.db          # database connection                                (frappe.db)
frappe.local.session     # session data; frappe.session.user is the current user
frappe.local.form_dict   # request parameters                                 (frappe.form_dict)
frappe.local.request_ip  # client IP
frappe.local.flags       # per-request flags such as in_import, in_test       (frappe.flags)
frappe.local.lang        # language of the current user
frappe.local.response    # the response being built                           (frappe.response)
frappe.local.cache       # per-request cache dictionary
```

**23. How does Frappe handle real-time updates?**

**Answer:** Real-time updates via WebSockets and Redis:

**Architecture:**
1. **WebSocket Server**: Handles real-time connections
2. **Redis Pub/Sub**: Message broadcasting
3. **Client-side**: Socket.IO integration
4. **Event System**: Document change notifications

**Implementation:**
```python
# Server side. Pass after_commit=True to send only once the transaction commits.
frappe.publish_realtime("event_name", {"progress": 50}, user="user@example.com")
```

```javascript
// Client side
frappe.realtime.on("event_name", function (data) {
    console.log("Received:", data);
});
```

**24. What are the different types of fields available in Frappe?**

**Answer:** Field types fall into four groups (Chapter 36 has the full list):

- **Data fields**: Data, Int, Float, Currency, Percent, Check, Select, Date, Datetime, Time, Duration, Small Text, Text, Long Text, Text Editor, Markdown Editor, HTML Editor, Code, JSON, Password, Phone, Rating, Color, Barcode, Signature, Geolocation, Autocomplete, Icon, Read Only
- **Relationships**: Link (one document), Dynamic Link (DocType chosen by another field), Table (child table), Table MultiSelect
- **Files**: Attach, Attach Image
- **Layout / display only (no database column)**: Section Break, Column Break, Tab Break, Heading, HTML, Image, Button, Fold

Points interviewers look for: Password values are stored encrypted in a separate table and read with `doc.get_password()`; "hidden" and "read only" are field *properties*, not types; there is no QR Code type; Table fields store their rows in the child DocType's own table.

**25. How do you create custom reports in Frappe?**

**Answer:** Multiple approaches for custom reports:

**Script Reports:**
```python
# report.py
import frappe

def execute(filters=None):
    columns = [
        {"label": "Customer", "fieldname": "customer", "fieldtype": "Link", "options": "Customer"},
        {"label": "Total Sales", "fieldname": "total_sales", "fieldtype": "Currency"}
    ]
    
    data = frappe.db.sql("""
        SELECT customer, SUM(grand_total) as total_sales
        FROM `tabSales Order`
        WHERE docstatus = 1
        GROUP BY customer
    """, as_dict=True)
    
    return columns, data
```

**Query Reports:** a Report document with Report Type "Query Report" and a single SQL `SELECT` in its Query field. Writing one on a site needs the Script Manager role. User Permissions filter the result only on the Link columns it contains, so a restricted user can still see rows if the linked column is missing: restrict the report by role.

**Report Builder:** created by users from the list view of a DocType (Report view); no code, respects permissions.

**26. What is the difference between `frappe.get_doc` and `frappe.get_all`?**

**Answer:** Different data retrieval methods:

**frappe.get_doc():**
- Returns a single Document object, including child tables
- Has the controller methods; can be modified and saved
- Does not check permissions on load (call `doc.check_permission("read")`)
- Higher cost: one query per child table

```python
doc = frappe.get_doc("Sales Order", "SO-001")
doc.customer = "New Customer"
doc.save()
```

**frappe.get_all():**
- Returns a list of dictionaries (only `name` unless you pass `fields`)
- One SQL query; no controller, no child tables
- Does **not** check permissions; `frappe.get_list` is the same call with permission checks
- Lower memory usage

```python
orders = frappe.get_all("Sales Order", 
    fields=["name", "customer", "grand_total"],
    filters={"docstatus": 1}
)
```

### 33.3 Expert Level Questions (27+)

**27. How does Frappe handle multi-tenancy?**

**Answer:** Site-based multi-tenancy architecture:

**Multi-tenancy Features:**
- **Site Isolation**: Each site has separate database
- **Shared Code**: Single Frappe installation serves multiple sites
- **Resource Sharing**: Apps shared across sites
- **Configuration**: Site-specific settings

**Implementation:**
```bash
# Create multiple sites
bench new-site site1.localhost
bench new-site site2.localhost
bench new-site site3.localhost

# Sites share the code of the apps in the bench, but each chooses what to install
bench --site site1.localhost install-app erpnext
bench --site site2.localhost install-app erpnext
```

In production the site is chosen from the request's `Host` header (`bench config dns_multitenant on`). Each site has its own database, `site_config.json`, files and backups; Redis and the worker processes are shared.

**28. What is `frappe.conf`?**

**Answer:** `frappe.conf` is not a file. It is a dictionary built for each request by merging `sites/common_site_config.json` (bench-wide) with `sites/<site>/site_config.json` (site-specific; the site file wins).

**Typical keys:**
```json
{
    "db_name": "_1a2b3c4d5e6f7a8b",
    "db_password": "********",
    "db_type": "mariadb",
    "developer_mode": 1,
    "maintenance_mode": 0,
    "pause_scheduler": 0,
    "mute_emails": 1,
    "encryption_key": "********"
}
```

```python
if frappe.conf.developer_mode:
    ...
api_key = frappe.conf.get("my_app_api_key")
```

Set values with `bench --site <site> set-config key value` (add `-g` for the common file). Secrets for integrations are better kept in a settings DocType with Password fields than in the config file.

**29. How does Frappe handle background jobs?**

**Answer:** Redis-based job queue system:

**Pieces:**
- **Queues**: `short`, `default` and `long`, each with its own default timeout, stored in Redis (RQ)
- **Workers**: `bench worker` processes that pick jobs from the queues
- **Scheduler**: `bench schedule` enqueues the `scheduler_events` when they are due
- **Monitoring**: the RQ Job and Scheduled Job Log DocTypes, `bench doctor`

**Implementation:**
```python
# Enqueue background job; extra keyword arguments are passed to the function
frappe.enqueue(
    "my_app.tasks.long_running_task",
    queue="long",
    timeout=1500,
    job_id="process-orders",
    deduplicate=True,
    customer="CUST-001",
)

# Scheduled job in hooks.py
scheduler_events = {
    "daily": ["my_app.tasks.daily_sync"],
    "hourly": ["my_app.tasks.hourly_cleanup"]
}
```

A job runs in its own transaction as the user who enqueued it; pass names, not Document objects, and reload inside the job.

**30. What are the different types of DocTypes in Frappe?**

**Answer:** By the checkboxes on the DocType:

- **Regular DocType**: many records, own table `tab<Name>`.
- **Submittable** (`is_submittable`): adds the Draft → Submitted → Cancelled life cycle (`docstatus` 0, 1, 2).
- **Single** (`issingle`): exactly one record, stored as key/value rows in `tabSingles`; used for settings.
- **Child Table** (`istable`): rows that belong to a parent document through `parent`, `parenttype`, `parentfield`; no permissions or list view of their own.
- **Tree** (`is_tree`): hierarchical records using nested set (`lft`, `rgt`, a parent field).
- **Virtual** (`is_virtual`): no table; the controller supplies the data from another source.

Separately, a DocType is either **standard** (defined in an app's files) or **custom** (created on one site, stored only in its database).

**31. How does Frappe handle permissions at the row level?**

**Answer:** Row-level permission system:

**Without code:** User Permissions (restrict a user to documents linked to given values), the *If Owner* option on a permission rule, and document sharing.

**With code:** two hooks, usually used together.

```python
# hooks.py
permission_query_conditions = {"Sales Order": "my_app.permissions.get_query_conditions"}
has_permission = {"Sales Order": "my_app.permissions.has_permission"}
```

```python
# my_app/permissions.py
import frappe


def get_query_conditions(user=None, doctype=None):
    """Extra WHERE clause for list views and get_list()."""
    user = user or frappe.session.user
    if "Sales Manager" in frappe.get_roles(user):
        return ""
    return f"`tabSales Order`.owner = {frappe.db.escape(user)}"


def has_permission(doc, ptype=None, user=None, debug=False):
    """Check for a single document. Can only deny: return False to block."""
    user = user or frappe.session.user
    if "Sales Manager" in frappe.get_roles(user):
        return True
    return doc.owner == user
```

`permission_query_conditions` only filters lists (`get_list`, list view, reports). It does not stop someone opening a document by name, which is why the `has_permission` hook is needed too. Neither applies to `frappe.get_all` or raw SQL.

**32. What is the difference between `doc.save()`, `frappe.db.set_value` and `frappe.db.sql`?**

**Answer:** They differ in how much of the framework runs.

| | `doc.save()` | `frappe.db.set_value()` | `frappe.db.sql()` |
|---|---|---|---|
| Permission check | Yes (unless `ignore_permissions`) | No | No |
| `validate` / `on_update` / `doc_events` | Yes | No | No |
| Updates `modified`, `modified_by` | Yes | Yes (unless `update_modified=False`) | No |
| Version (audit trail) | Yes, if Track Changes is on | No | No |

```python
# Full life cycle
doc = frappe.get_doc("Customer", "CUST-001")
doc.customer_group = "Commercial"
doc.save()

# Direct column update: fast, but skips validation and hooks
frappe.db.set_value("Customer", "CUST-001", "customer_group", "Commercial")

# Raw SQL: always pass values as parameters
frappe.db.sql(
    "UPDATE `tabCustomer` SET customer_group = %s WHERE name = %s",
    ("Commercial", "CUST-001"),
)
```

Use `doc.save()` by default. Use `set_value` for fields with no business rules attached (flags, counters, timestamps), and SQL for bulk updates in patches.

---

## 🎯 **Interview Preparation Tips**

### **Technical Preparation**
1. **Study the Source Code**: Understand core Frappe files
2. **Practice Examples**: Build small apps demonstrating concepts
3. **Know Version Differences**: what changed between v14 and v15 (see the Upgrade Guide)
4. **Performance Knowledge**: Optimization techniques

### **Practical Assessment**
1. **Live Coding**: Be prepared to write DocType definitions
2. **Problem Solving**: Debug common Frappe issues
3. **Architecture Design**: Design solutions for business requirements
4. **Best Practices**: Follow Frappe coding standards

### **Questions to Ask Interviewer**
1. What Frappe version are you using?
2. How many sites/apps in your environment?
3. What are your biggest technical challenges?
4. What's your deployment strategy?

---

## 📚 **Additional Study Resources**

### **Core Documentation**
- Frappe Framework Documentation
- ERPNext User Guide
- API Reference Guide

### **Practice Projects**
- Build a custom CRM app
- Create integration with external APIs
- Implement complex workflows
- Optimize existing applications

### **Community Resources**
- Frappe Community Forum
- GitHub Discussions
- Stack Overflow Questions

---

**💡 Pro Tip**: Focus on understanding *why* Frappe works the way it does, not just *how* to use it. Interviewers value architectural understanding over memorized commands.
