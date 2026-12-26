# Chapter 32: Snippets & Quick Reference

## Overview

This chapter is your go-to reference for Frappe/ERPNext development — server-side Python patterns, client-side JavaScript patterns, API usage, database utilities, keyboard shortcuts, and useful tools. Examples use ERPNext v15 DocTypes and fieldnames; anything that only works on v15+ is marked.

---

## 1. Server-Side Python Snippets

### Reading Data

```python
import frappe
from frappe import _

# Get single field value
value = frappe.db.get_value("Customer", "CUST-001", "customer_name")

# Get multiple fields as tuple
name, group, territory = frappe.db.get_value(
    "Customer", "CUST-001",
    ["customer_name", "customer_group", "territory"]
)

# Get multiple fields as dict
customer = frappe.db.get_value(
    "Customer", "CUST-001",
    ["customer_name", "customer_group", "territory"],
    as_dict=True
)
print(customer.customer_name)

# Get full document
doc = frappe.get_doc("Sales Order", "SO-0001")
print(doc.customer, doc.grand_total)

# Get document as dict
doc_dict = frappe.get_doc("Sales Order", "SO-0001").as_dict()

# Get single DocType value
setting = frappe.db.get_single_value("System Settings", "enable_scheduler")

# Check existence
exists = frappe.db.exists("Customer", {"customer_name": "ABC Corp"})

# Count documents
count = frappe.db.count("Sales Order", {"customer": "CUST-001", "docstatus": 1})
```

### Writing Data

```python
# Create new document
doc = frappe.new_doc("Customer")
doc.update({
    "customer_name": "ABC Corp",
    "customer_group": "Commercial",
    "territory": "All Territories",
})
doc.insert(ignore_permissions=True)
print(doc.name)  # e.g., "CUST-0001"

# Update single field directly in the database
# (no validate(), no on_update(), no permission check)
# Never do this to a field ERPNext calculates, such as the status of a Sales Order.
doc = frappe.get_doc("Customer", "CUST-001")
doc.db_set("customer_group", "Commercial")

# Update multiple fields the same way
doc.db_set({
    "customer_group": "Commercial",
    "territory": "India",
})

# Same thing without loading the document. This also skips controller
# validations and hooks; it only updates `modified` and `modified_by`.
frappe.db.set_value("Customer", "CUST-001", {"customer_group": "Commercial"})

# Load, update, save (full validation)
doc = frappe.get_doc("Customer", "CUST-001")
doc.customer_group = "Commercial"
doc.save(ignore_permissions=True)

# Delete document
frappe.delete_doc("Customer", "CUST-001", ignore_permissions=True)
```

### Querying Data

```python
# SQL query
data = frappe.db.sql("""
    SELECT customer, SUM(grand_total) as total
    FROM `tabSales Order`
    WHERE docstatus = 1
        AND transaction_date BETWEEN %(from_date)s AND %(to_date)s
    GROUP BY customer
    ORDER BY total DESC
""", {"from_date": "2024-01-01", "to_date": "2024-12-31"}, as_dict=True)

# get_all with filters (does NOT check user permissions)
orders = frappe.get_all(
    "Sales Order",
    filters={
        "customer": "CUST-001",
        "status": ["in", ["Draft", "To Deliver"]],
        "docstatus": ["!=", 2],
    },
    fields=["name", "transaction_date", "grand_total"],
    order_by="transaction_date desc",
    limit=10,
)

# get_list (respects permissions)
orders = frappe.get_list(
    "Sales Order",
    filters={"docstatus": 1},
    fields=["name", "customer", "grand_total"],
    page_length=20,
    start=0,
)

# pluck (get single field as list)
customer_names = frappe.get_all("Customer", pluck="name")
```

### Child Tables

```python
# Get child table data without loading parent
items = frappe.get_all(
    "Sales Order Item",
    filters={"parent": "SO-0001", "parenttype": "Sales Order"},
    fields=["item_code", "qty", "rate", "amount"],
    order_by="idx",
)

# Loop through child table
doc = frappe.get_doc("Sales Order", "SO-0001")
for row in doc.get("items"):
    print(row.item_code, row.qty, row.rate)
    row.qty = row.qty * 2  # Modify
doc.save()

# Append new row
doc = frappe.get_doc("Sales Order", "SO-0001")
doc.append("items", {
    "item_code": "ITEM-001",
    "qty": 10,
    "rate": 100,
})
doc.save()

# Remove rows
doc = frappe.get_doc("Sales Order", "SO-0001")
to_remove = [row for row in doc.items if row.qty == 0]
for row in to_remove:
    doc.remove(row)
doc.save()
```

### Messages and Logging

```python
# Show message to user
frappe.msgprint(_("Order created successfully"))
frappe.msgprint(_("Warning!"), indicator="orange", title=_("Warning"))
frappe.msgprint(_("Error!"), indicator="red", title=_("Error"))

# Throw error (stops execution + rollback)
frappe.throw(_("Customer is required"))
frappe.throw(_("Credit limit exceeded for {0}").format(customer), title=_("Credit Error"))

# Log error
try:
    risky_operation()
except Exception:
    frappe.log_error(title="Operation Failed", message=frappe.get_traceback())

# Open a message dialog in the user's browser, e.g. from a background job
frappe.publish_realtime("msgprint", {"message": "Background job done"}, user=frappe.session.user)
```

### Document Lifecycle Hooks

```python
class SalesOrder(Document):
    def before_insert(self):
        if not self.delivery_date:
            self.delivery_date = frappe.utils.add_days(frappe.utils.today(), 7)

    def validate(self):
        old_doc = self.get_doc_before_save()
        if old_doc and self.customer != old_doc.customer:
            frappe.msgprint(_("Customer changed: check the prices"))

    def before_update_after_submit(self):
        # validate() does not run here. Only "Allow on Submit" fields can change at all.
        if not self.delivery_date:
            frappe.throw(_("Delivery Date cannot be removed after submission"))

    def on_submit(self):
        self.notify_warehouse()

    def on_cancel(self):
        self.reverse_stock_entries()

    def after_insert(self):
        frappe.sendmail(
            recipients=["manager@company.com"],
            subject=f"New Order: {self.name}",
            message=f"Order {self.name} created for {self.customer}",
        )
```

### Configuration

```python
# Get site config
developer_mode = frappe.get_site_config().get("developer_mode", 0)

# Get/set defaults
default_currency = frappe.defaults.get_global_default("currency")
frappe.defaults.set_global_default("currency", "USD")
company = frappe.defaults.get_user_default("company")

# User context
frappe.session.user          # Current user email
frappe.utils.get_fullname()  # Current user full name
frappe.get_roles()           # Current user roles
frappe.get_roles("user@example.com")  # Specific user roles

# Switch user context (use carefully)
original_user = frappe.session.user
frappe.set_user("Administrator")
# ... do admin operations ...
frappe.set_user(original_user)

# Field precision
doc = frappe.get_doc("Sales Order", "SO-0001")
precision = doc.precision("grand_total") or 2
rounded = frappe.utils.flt(123.456, precision)
```

### Background Jobs

```python
# Enqueue a background job
frappe.enqueue(
    "myapp.tasks.process_orders",
    queue="long",
    timeout=3600,
    customer="CUST-001",
    from_date="2024-01-01",
)

# Enqueue with deduplication
frappe.enqueue(
    "myapp.tasks.sync_inventory",
    queue="short",
    job_id="sync_inventory_daily",
    deduplicate=True,  # skip if a job with this job_id is already queued or running
    enqueue_after_commit=True,
)

# The task function
def process_orders(customer, from_date):
    orders = frappe.get_all("Sales Order", filters={"customer": customer})
    for order in orders:
        # process each order
        pass
    frappe.db.commit()
```

### Caching

```python
# Redis cache (shared across workers)
# v15+: frappe.cache is an attribute. On v14 write frappe.cache().set_value(...);
# the call form frappe.cache() still works on v15.
frappe.cache.set_value("my_key", {"data": "value"}, expires_in_sec=300)
cached = frappe.cache.get_value("my_key", expires=True)
frappe.cache.delete_value("my_key")

# Hash keyed by user
frappe.cache.hset("user_data", frappe.session.user, {"pref": "dark_mode"})
user_data = frappe.cache.hget("user_data", frappe.session.user)
frappe.cache.hdel("user_data", frappe.session.user)

# Clear all cache
frappe.clear_cache()
```

---

## 2. Client-Side JavaScript Snippets

### Form Operations

```javascript
// Get/set field values
let customer = frm.doc.customer;
frm.set_value("customer", "CUST-001");
frm.set_value({ customer: "CUST-001", delivery_date: "2024-12-31" });

// Show/hide fields
frm.toggle_display("discount_amount", true);
frm.toggle_display(["field1", "field2"], false);

// Enable/disable fields
frm.toggle_enable("customer", frm.doc.docstatus === 0);

// Make mandatory
frm.toggle_reqd("delivery_date", true);

// Set field property
frm.set_df_property("customer", "read_only", 1);
frm.set_df_property("items", "cannot_add_rows", 1);

// Refresh fields
frm.refresh_field("items");
frm.refresh_fields(["items", "grand_total"]);

// Trigger field event
frm.trigger("customer");

// Reload document
frm.reload_doc();

// Save
frm.save();
frm.save("Submit");
frm.save("Cancel");

// Add custom button
frm.add_custom_button(__("My Action"), function() {
    // action
}, __("Group Name"));

// Remove custom button
frm.remove_custom_button(__("My Action"), __("Group Name"));

// Disable save button
frm.disable_save();
frm.enable_save();

// Make every field read-only (also disables Save)
frm.set_read_only();
```

### API Calls

```javascript
// Standard call
frappe.call({
    method: "myapp.api.my_function",
    args: { param1: "value1" },
    freeze: true,
    freeze_message: __("Processing..."),
    callback: function(r) {
        if (r.message) {
            console.log(r.message);
        }
    },
    error: function(r) {
        frappe.msgprint(__("Error occurred"));
    },
});

// Promise-based
const result = await frappe.xcall("myapp.api.my_function", { param1: "value1" });

// DB shortcuts
frappe.db.get_value("Customer", "CUST-001", "customer_group", (r) => {
    console.log(r.customer_group);
});

frappe.db.get_doc("Customer", "CUST-001").then((doc) => {
    console.log(doc.customer_name);
});

frappe.db.get_list("Sales Order", {
    filters: { customer: "CUST-001", docstatus: 1 },
    fields: ["name", "grand_total"],
    limit: 10,
}).then((list) => console.log(list));

frappe.db.exists("Customer", "CUST-001").then((exists) => {
    if (!exists) frappe.throw(__("Customer not found"));
});

frappe.db.count("Sales Order", { customer: "CUST-001" }).then((count) => {
    console.log(`${count} orders`);
});
```

### Dialogs

```javascript
// Confirm
frappe.confirm(__("Are you sure?"), () => { /* yes */ }, () => { /* no */ });

// Prompt
frappe.prompt(
    { label: __("Reason"), fieldtype: "Small Text", reqd: 1 },
    (values) => console.log(values.value),
    __("Enter Reason")
);

// Full dialog
let d = new frappe.ui.Dialog({
    title: __("My Dialog"),
    fields: [
        { label: __("Name"), fieldname: "name", fieldtype: "Data", reqd: 1 },
        { label: __("Date"), fieldname: "date", fieldtype: "Date" },
        { fieldtype: "Column Break" },
        { label: __("Notes"), fieldname: "notes", fieldtype: "Small Text" },
    ],
    primary_action_label: __("Submit"),
    primary_action: function(values) {
        console.log(values);
        d.hide();
    },
});
d.show();

// Get/set dialog values
d.set_value("name", "John");
let name = d.get_value("name");
```

### Notifications

```javascript
// Message popup
frappe.msgprint(__("Operation completed"));
frappe.msgprint({ message: __("Success"), indicator: "green", title: __("Done") });

// Toast notification
frappe.show_alert({ message: __("Saved"), indicator: "green" });
frappe.show_alert({ message: __("Warning"), indicator: "orange" }, 5); // 5 seconds

// Throw error
frappe.throw(__("This field is required"));

// Progress indicator
frappe.show_progress(__("Processing"), 50, 100, __("Half done"));
frappe.hide_progress();
```

### Utilities

```javascript
// Date utilities
frappe.datetime.get_today()                    // "2024-01-15"
frappe.datetime.now_datetime()                 // "2024-01-15 10:30:00"
frappe.datetime.add_days("2024-01-15", 7)      // "2024-01-22"
frappe.datetime.add_months("2024-01-15", 1)    // "2024-02-15"
frappe.datetime.str_to_obj("2024-01-15")       // Date object
frappe.datetime.obj_to_str(new Date())         // "2024-01-15"

// Number formatting
format_currency(1500, "USD")                   // "$ 1,500.00" (depends on number format)
frappe.format(1500, { fieldtype: "Currency" })

// String utilities
frappe.utils.to_title_case("hello world")      // "Hello World"
strip_html("<b>Hello</b>")                     // "Hello" (global function)
frappe.utils.escape_html("<b>Hello</b>")       // "&lt;b&gt;Hello&lt;/b&gt;"

// URL utilities
frappe.urllib.get_base_url()                   // Current site URL
frappe.utils.get_form_link("Customer", "CUST-001")

// Copy to clipboard
frappe.utils.copy_to_clipboard("text to copy");

// Open URL
window.open(frappe.utils.get_form_link("Sales Order", "SO-0001"), "_blank");
```

---

## 3. API Reference

### REST API Endpoints

```bash
# Authentication
POST /api/method/login
  body: { usr: "user@example.com", pwd: "password" }

# RPC calls
POST /api/method/{dotted.path.to.function}
  body: { param1: "value1" }

# Resource CRUD
GET    /api/resource/{DocType}                    # List
POST   /api/resource/{DocType}                    # Create
GET    /api/resource/{DocType}/{name}             # Read
PUT    /api/resource/{DocType}/{name}             # Update
DELETE /api/resource/{DocType}/{name}             # Delete

# Run a whitelisted controller method on a document
POST /api/method/run_doc_method
  body: { dt: "Sales Order", dn: "SO-0001", method: "my_whitelisted_method" }
```

### Token Authentication

```bash
# Generate API keys in UI: User → Settings tab → API Access → Generate Keys

# Use in requests
curl -X GET "https://erp.example.com/api/resource/Customer" \
  -H "Authorization: token api_key:api_secret"
```

```python
import requests

headers = {"Authorization": "token api_key:api_secret"}
response = requests.get("https://erp.example.com/api/resource/Customer", headers=headers)
data = response.json()
```

### Rate Limiting

```python
from frappe.rate_limiter import rate_limit

@frappe.whitelist(allow_guest=True)
@rate_limit(limit=5, seconds=60)
def send_otp(mobile):
    """Limited to 5 requests per minute"""
    pass

@frappe.whitelist()
@rate_limit(key="email", limit=10, seconds=3600, ip_based=False)
def create_account(email):
    """10 per hour per email (with the default ip_based=True: per email and IP address)"""
    pass
```

### Version-Compatible Import

```python
# frappe.api became a package in v15; this helper lives in frappe.api.v1 there
try:
    from frappe.api.v1 import get_request_form_data  # v15+
except ImportError:
    from frappe.api import get_request_form_data  # v14

@frappe.whitelist()
def my_endpoint():
    data = get_request_form_data()
    return data
```

---

## 4. Database Utilities

### Table Trimming

```bash
# Preview orphan columns (dry run)
bench --site mysite trim-tables --dry-run

# Execute trimming (with auto-backup)
bench --site mysite trim-tables

# Skip backup (not recommended)
bench --site mysite trim-tables --no-backup
```

```python
from frappe.model.meta import trim_table, trim_tables

# Check orphans for one DocType
orphans = trim_table("Customer", dry_run=True)
print(f"Orphan columns: {orphans}")

# Remove orphans
trim_table("Customer", dry_run=False)

# Trim all tables
result = trim_tables(dry_run=False)

# Check row size
row_size = frappe.db.get_row_size("Customer")
print(f"Row size: {row_size} bytes / 65535 max")

# Check utilization %
from frappe.core.doctype.doctype.doctype import get_row_size_utilization
pct = get_row_size_utilization("Customer")
print(f"Row size utilization: {pct}%")
```

### Row Size Management

MariaDB limits a row to 65,535 bytes, and every VARCHAR column (Data, Link, Select fields) counts in full against it. TEXT columns are stored off-row and only cost about 10 bytes each.

```python
# Change Data field to Text to save row space
from frappe.custom.doctype.property_setter.property_setter import make_property_setter

# make_property_setter(doctype, fieldname, property, value, property_type)
make_property_setter("Customer", "my_data_field", "fieldtype", "Small Text", "Select")
frappe.db.updatedb("Customer")  # sync the column type with the new meta
```

**Field type row size impact:**
| Field Type | MariaDB Type | Counts against the row limit |
|---|---|---|
| Data, Link, Select | VARCHAR(140) | up to 4 bytes per character with utf8mb4, so up to about 560 bytes |
| Text, Small Text | TEXT | about 10 bytes |
| Long Text, Text Editor, Code | LONGTEXT | about 12 bytes |
| Int | INT(11) | 4 bytes |
| Check | INT(1) | 4 bytes |

### Useful SQL Queries

```python
# Get all custom fields for a DocType
frappe.db.sql("""
    SELECT fieldname, label, fieldtype
    FROM `tabCustom Field`
    WHERE dt = 'Customer'
    ORDER BY idx
""", as_dict=True)

# Find documents modified today
frappe.db.sql("""
    SELECT name, modified_by
    FROM `tabSales Order`
    WHERE DATE(modified) = CURDATE()
    ORDER BY modified DESC
""", as_dict=True)

# Get Singles table value
frappe.db.sql("""
    SELECT value FROM `tabSingles`
    WHERE doctype = 'System Settings' AND field = 'country'
""")

# Bulk update with parameters (skips validations and hooks)
frappe.db.sql("""
    UPDATE `tabCustomer`
    SET customer_group = %(new)s
    WHERE customer_group = %(old)s
        AND disabled = 0
""", {"new": "Commercial", "old": "Old Group"})
```

---

## 5. Bench Commands Reference

Commands that act on a site take `--site` before the command name (or use the default site set with `bench use`).

```bash
# Site management
bench new-site mysite.localhost
bench drop-site mysite.localhost
bench use mysite.localhost
bench --site mysite.localhost backup --with-files
bench backup-all-sites
bench --site mysite.localhost restore /path/to/backup.sql.gz

# App management
bench get-app erpnext --branch version-15
bench get-app https://github.com/user/app.git
bench --site mysite.localhost install-app appname
bench --site mysite.localhost uninstall-app appname
bench --site mysite.localhost list-apps
bench remove-app appname

# Development
bench start
bench --site mysite.localhost migrate
bench --site mysite.localhost migrate --skip-failing
bench --site mysite.localhost clear-cache
bench --site mysite.localhost clear-website-cache
bench build
bench build --app myapp
bench watch  # Watch for JS/CSS changes
bench new-app myapp

# Database
bench --site mysite.localhost console
bench --site mysite.localhost mariadb
bench --site mysite.localhost execute frappe.db.get_database_size
bench --site mysite.localhost run-patch myapp.patches.v1_0.my_patch

# Production
sudo bench setup production frappe-user
bench setup nginx
bench setup supervisor
bench restart
bench update
bench update --reset --apps myapp   # --reset discards local changes in the app

# Utilities
bench version
bench doctor
bench --site mysite.localhost set-config key value
bench set-config -g developer_mode 1
bench --site mysite.localhost enable-scheduler
bench --site mysite.localhost disable-scheduler
bench --site mysite.localhost trim-tables --dry-run
bench --site mysite.localhost export-fixtures
bench --site mysite.localhost export-doc "DocType" "docname"
bench --site mysite.localhost import-doc /path/to/file.json
```

---

## 6. Keyboard Shortcuts

### Frappe Desk Shortcuts

Press `Shift+/` (that is, `?`) on any Desk page to see the shortcuts available on that page. The global ones:

| Shortcut | Action |
|---|---|
| `Ctrl+S` | Trigger the primary action (Save / Submit) |
| `Ctrl+G` | Open the Awesomebar (search) |
| `Ctrl+H` | Navigate home |
| `Alt+S` | Open Settings |
| `Alt+H` | Open Help |
| `Shift+/` | Show keyboard shortcuts |
| `Ctrl+Z` / `Ctrl+Y` | Undo / redo the last change in a form |
| `Ctrl+J` | Toggle the sidebar in list view |

### Custom Shortcuts

```javascript
// Register custom shortcut
frappe.ui.keys.add_shortcut({
    shortcut: "ctrl+shift+a",
    action: function() {
        // Your action
        frappe.msgprint(__("Custom shortcut triggered"));
    },
    description: __("My Custom Action"),
    // page: frm.page,   // optional: only on this page; a page object, not a string
    ignore_inputs: false,
});

// Show the shortcuts dialog
frappe.ui.keys.show_keyboard_shortcut_dialog();
```

---

## 7. Useful Frappe Tools

### frappe.utils

```python
# Date/time
frappe.utils.today()                    # "2024-01-15"
frappe.utils.now()                      # "2024-01-15 10:30:00"
frappe.utils.now_datetime()             # datetime object
frappe.utils.getdate("2024-01-15")      # date object
frappe.utils.add_days("2024-01-15", 7)  # "2024-01-22"
frappe.utils.add_months("2024-01-15", 1)
frappe.utils.date_diff("2024-01-31", "2024-01-01")  # 30
frappe.utils.get_first_day("2024-01-15")  # date object: 2024-01-01
frappe.utils.get_last_day("2024-01-15")   # date object: 2024-01-31

# Numbers
frappe.utils.flt(123.456, 2)            # 123.46
frappe.utils.cint("123")               # 123
frappe.utils.cstr(123)                 # "123"
frappe.utils.money_in_words(1500)      # "USD One Thousand, Five Hundred only."

# Strings
frappe.utils.strip_html("<b>Hello</b>")  # "Hello"
frappe.utils.escape_html("<b>Hello</b>") # "&lt;b&gt;Hello&lt;/b&gt;"
frappe.utils.to_markdown("<b>Hello</b>") # "**Hello**"

# Validation
frappe.utils.validate_email_address("user@example.com")  # the address, or "" if invalid
frappe.utils.validate_url("https://example.com")         # True/False

# File/path
frappe.utils.get_site_path()
frappe.utils.get_files_path()
```

### frappe.logger

```python
from frappe.utils.logger import set_log_level

# By default only errors are written (warnings too under `bench start`).
# Lower the level before creating the logger, or debug and info lines are dropped.
set_log_level("INFO")

# Get logger
logger = frappe.logger("myapp", allow_site=True, file_count=50)

# Log levels
logger.debug("Debug message")
logger.info("Info message")
logger.warning("Warning message")
logger.error("Error message")
logger.critical("Critical message")

# With context
logger.info(f"Processing order {order_name} for {customer}")
```

### Email

```python
# Send email
frappe.sendmail(
    recipients=["user@example.com"],
    subject="Subject",
    message="<p>HTML message</p>",
    attachments=[{
        "fname": "report.pdf",
        "fcontent": pdf_content,
    }],
    now=True,  # Send immediately instead of queueing
)

# Send using template
frappe.sendmail(
    recipients=["user@example.com"],
    template="my_email_template",
    args={"name": "John", "order": "SO-0001"},
)
```

### Real-time Events

```python
# Server → Client
frappe.publish_realtime(
    event="my_event",
    message={"data": "value"},
    user=frappe.session.user,
    # room="all"  # Broadcast to all
)
```

```javascript
// Client listener
frappe.realtime.on("my_event", function(data) {
    console.log(data);
    frappe.show_alert({ message: data.message, indicator: "green" });
});

// Unsubscribe
frappe.realtime.off("my_event");
```

---

## 8. Common Patterns

### Idempotent Patch

```python
# patches/v2_0/add_default_values.py
import frappe

def execute():
    """Add default values to existing records — safe to run multiple times"""
    # No commit needed: the patch runner commits after each patch
    frappe.db.sql("""
        UPDATE `tabCustomer`
        SET customer_group = 'Commercial'
        WHERE customer_group IS NULL OR customer_group = ''
    """)
```

### Bulk Operation with Progress

```python
def bulk_update_customers():
    customers = frappe.get_all("Customer", pluck="name")
    total = len(customers)

    # Run from bench execute or a background job, not from a web request
    for i, name in enumerate(customers, start=1):
        frappe.db.savepoint("row")
        try:
            doc = frappe.get_doc("Customer", name)
            doc.custom_field = compute_value(doc)
            doc.save(ignore_permissions=True)
        except Exception:
            frappe.db.rollback(save_point="row")  # undo only this row
            frappe.log_error(title=f"Failed: {name}", message=frappe.get_traceback())

        if i % 100 == 0:
            frappe.db.commit()
            print(f"Progress: {i}/{total}")

    frappe.db.commit()
    print(f"Done: {total} customers updated")
```

### Safe Document Creation

```python
def create_or_update_customer(customer_name, customer_group):
    existing = frappe.db.exists("Customer", {"customer_name": customer_name})

    if existing:
        doc = frappe.get_doc("Customer", existing)
        doc.customer_group = customer_group
        doc.save()
    else:
        doc = frappe.new_doc("Customer")
        doc.customer_name = customer_name
        doc.customer_group = customer_group
        doc.insert()
    return doc.name
```

### Consistent API Response

```python
@frappe.whitelist()
def my_api_endpoint(param1, param2=None):
    frappe.has_permission("Sales Order", "read", throw=True)
    try:
        result = do_something(param1, param2)
    except frappe.ValidationError:
        raise  # let Frappe return HTTP 417 with the message
    except Exception:
        frappe.log_error(title="API Error", message=frappe.get_traceback())
        frappe.throw(_("An unexpected error occurred"))
    return {"data": result}
```

---

## 9. Debugging Tips

```python
# Print to bench console
print("Debug:", frappe.as_json(data))

# Log to error log
frappe.log_error(title="Debug Info", message=frappe.as_json(data))

# Check what's in frappe.local
print(dir(frappe.local))

# Inspect document
doc = frappe.get_doc("Sales Order", "SO-0001")
print(frappe.as_json(doc.as_dict()))

# Check permissions
print(frappe.has_permission("Sales Order", "read", "SO-0001"))
print(frappe.get_roles())

# Check hooks
print(frappe.get_hooks("doc_events"))

# Reload DocType meta
frappe.clear_cache(doctype="Sales Order")
meta = frappe.get_meta("Sales Order", cached=False)
```

```javascript
// Browser console debugging
console.log(frm.doc);
console.log(frappe.boot);
console.log(frappe.session);
console.log(frappe.defaults.get_defaults());

// Check form state
console.log(frm.is_new());
console.log(frm.is_dirty());
console.log(frm.doc.docstatus);

// Inspect field
console.log(frm.get_field("customer"));
console.log(frm.fields_dict["customer"]);
```


---

## 10. Developer Mode vs Production Mode

### What `developer_mode` Controls

`developer_mode` is a setting in `sites/common_site_config.json` or `sites/[site]/site_config.json`. It has nothing to do with how you run Frappe (`bench start` vs nginx/supervisor) — it only controls behavior.

```json
{ "developer_mode": 1 }
```

| Feature | `developer_mode: 1` | `developer_mode: 0` |
|---|---|---|
| Create and edit standard DocTypes from the UI | Allowed | Blocked (custom DocTypes and Customize Form only) |
| DocType changes exported to JSON files in the app | Yes | No |

With `developer_mode` on, `bench build` also skips minification unless you pass `--production`. See Chapter 37 for the full list.

### Enable/Disable

```bash
# Enable for all sites
bench set-config developer_mode 1 -g

# Enable for specific site
bench --site mysite set-config developer_mode 1

# Disable (production)
bench --site mysite set-config developer_mode 0
```

### Running Frappe: Two Ways

- `bench start` — for local development. Auto-reloads Python on change and runs the asset watcher.
- `nginx + supervisor` — for production. Runs 24/7, handles real traffic.

You can run `developer_mode = 1` with nginx/supervisor on a dev server, but never do this on a live public site.

**Simple rule:**
- Develop locally → `bench start` + `developer_mode = 1`
- Deploy to production → nginx/supervisor + `developer_mode = 0`

---

## 11. Standard vs Custom in Frappe

### The Core Distinction

- **Standard** = lives in source code (app files). Visible to all sites that install the app.
- **Custom** = lives in the database of a specific site. Only that site sees it.

### From the Apps Perspective

Frappe is the standard core. When you run `bench new-app`, you create a custom app. ERPNext is "standard" from your custom app's perspective (if you depend on it), but "custom" from Frappe's perspective.

### From the Sites Perspective

Each site is a separate client with its own database. Anything you create on a site (DocType, Report, Web Form, Custom Field) is **custom** by default — stored only in that site's database.

### Making Something Standard (Source Code)

To make a customization visible to all sites:

1. Enable **Developer Mode**
2. Log in as **Administrator**
3. Depending on the object:
   - **DocType** → uncheck the "Custom?" checkbox
   - **Report** → set "Is Standard?" to Yes
   - **Web Form** → set "Is Standard?" to Yes
   - **Web Pages / Custom Fields** → export as **Fixtures** (JSON files), applied via `bench migrate`

### Quick Reference

```
Standard → Source code → All sites see it
Custom   → Database    → Only that site sees it
```

---

## 12. Quick Testing Tips

### Test Translations

```bash
bench --site mysite console
```

```python
frappe.local.lang = "ar"
frappe._("hello")  # Returns Arabic translation if it exists
```

### Test Patches

```bash
bench --site mysite execute myapp.patches.v1_0.my_patch.execute
```

The path is what you'd put in `patches.txt`, plus `.execute`.

### Test Scheduled Events

```bash
bench --site mysite trigger-scheduler-event myapp.tasks.daily_cleanup
```

### Test Notifications

```python
# In bench console
from frappe.email.doctype.notification.notification import trigger_daily_alerts
trigger_daily_alerts()
```

### Run Tests for a DocType

```bash
bench --site mysite run-tests --doctype "Sales Order" --skip-test-records
bench --site mysite run-tests --doctype "Sales Order" --test test_submit --skip-test-records
```

### View Background Worker Output

```bash
bench worker --queue long
bench worker --queue short
bench worker --queue default
```

### Render Email Queue Message

```python
# In bench console
import email
from email import policy

raw = frappe.db.get_value("Email Queue", "your-email-queue-name", "message")
msg = email.message_from_string(raw, policy=policy.default)
print("Subject:", msg["subject"])
for part in msg.walk():
    if part.get_content_type() == "text/html":
        print(part.get_content())
```

---

## 13. Useful Built-in Tools

### Permission Inspector (v15+)

URL: `/app/permission-inspector`

Debug why a user has or doesn't have a specific permission. Shows all roles, all matching rules, and why access was granted or denied.

### Role Permission Manager

URL: `/app/permission-manager`

Review and manage permissions for a role on a DocType. Add, modify, or remove permission rules.

### System Console

URL: `/app/system-console`

Run Python code or SQL queries directly from the browser. Check the "Commit" checkbox to persist database changes; otherwise changes are rolled back.

### Impersonate User (v15+)

URL: `/app/user/<user-name>` → click "Impersonate"

Lets the Administrator log in as another user without knowing their password, after entering a reason. Useful for testing permissions. The impersonated user is notified.

### Permitted Documents For User

Report → "Permitted Documents For User"

Shows only the documents a specific user can access. Useful for testing User Permissions configuration.
