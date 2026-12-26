# Chapter 29: ERPNext Customization — The Complete Guide

## Overview

Customization in ERPNext means modifying the system to meet specific business requirements — from simple field additions to complex behavioral overrides. The golden rule: **never touch the core**. Always create a new app to hold your customizations.

**Customization vs. Configuration vs. Development:**
- **Configuration**: Setting up existing features (e.g., setting tax rates)
- **Customization**: Modifying existing behavior (e.g., adding fields, changing workflows)
- **Development**: Building new features from scratch (e.g., new DocTypes, new apps)

---

## 1. Custom Fields

Custom Fields add new fields to existing DocTypes without modifying core code. They are stored in `tabCustom Field` and merged with DocType metadata at runtime.

### Creating via UI

Navigate to **Customize Form** → Select DocType → Add Field

### Creating Programmatically

Use `create_custom_fields`. It creates the fields that are missing and updates the ones that exist, so it is safe to call from `after_install` and `after_migrate`:

```python
# myapp/setup.py
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

def create_fields():
    create_custom_fields({
        "Customer": [
            {
                "fieldname": "custom_tax_id",
                "label": "Tax ID",
                "fieldtype": "Data",
                "insert_after": "customer_name",
                "in_list_view": 1,
                "module": "My App",   # marks the field as belonging to your app
            },
        ],
    })
```

### Exporting as Fixtures

Always filter. An unfiltered `"Custom Field"` entry exports **every** custom field on the site — including those created by other apps and by users — and your app would then overwrite them on every site it is installed on.

```python
# In hooks.py
fixtures = [
    {"dt": "Custom Field", "filters": [["module", "=", "My App"]]},
    {"dt": "Property Setter", "filters": [["module", "=", "My App"]]},
]
```

```bash
bench --site mysite export-fixtures --app myapp
# Creates: apps/myapp/myapp/fixtures/custom_field.json
```

---

## 2. Property Setters

Property Setters override properties of standard DocTypes and fields without modifying core code. Changes survive framework updates.

```python
from frappe.custom.doctype.property_setter.property_setter import make_property_setter

# Make a field mandatory
make_property_setter(
    doctype="Customer",
    fieldname="customer_name",
    property="reqd",
    value="1",
    property_type="Check"
)

# Hide a field
make_property_setter(
    doctype="Sales Order",
    fieldname="tc_name",
    property="hidden",
    value="1",
    property_type="Check"
)

# Change field label
make_property_setter(
    doctype="Customer",
    fieldname="customer_name",
    property="label",
    value="Company Name",
    property_type="Data"
)
```

`make_property_setter` does not set a module, so the fixture filter `["module", "=", "My App"]` from section 1 would skip these records. Set it on the returned document:

```python
ps = make_property_setter("Customer", "customer_name", "reqd", "1", "Check")
ps.db_set("module", "My App")
```

**Common Properties:**
- `reqd` — Make field mandatory
- `hidden` — Hide field
- `read_only` — Make field read-only
- `label` — Change field label
- `default` — Set default value
- `options` — Change select options
- `allow_on_submit` — Allow editing after submit

---

## 3. Fixtures

Fixtures are predefined data records bundled with an app for consistent setup across environments.

```python
# hooks.py
fixtures = [
    {"dt": "Custom Field", "filters": [["module", "=", "My App"]]},
    {"dt": "Property Setter", "filters": [["module", "=", "My App"]]},
    {"dt": "Client Script", "filters": [["module", "=", "My App"]]},
    {"dt": "Role", "filters": [["name", "in", ["Custom Role 1", "Custom Role 2"]]]},
    {"dt": "Print Format", "filters": [["module", "=", "My App"]]},
    {"dt": "Workflow", "filters": [["document_type", "=", "Leave Application"]]},
]
```

```bash
# Export fixtures
bench --site mysite export-fixtures --app myapp

# Fixtures are imported when the app is installed and on every migrate
bench --site mysite install-app myapp
bench --site mysite migrate
```

**Example fixture file** (`fixtures/custom_field.json`):
```json
[
    {
        "doctype": "Custom Field",
        "dt": "Customer",
        "fieldname": "custom_loyalty_tier",
        "label": "Loyalty Tier",
        "fieldtype": "Select",
        "options": "Bronze\nSilver\nGold\nPlatinum",
        "insert_after": "customer_name"
    }
]
```

---

## 4. Hooks Used for Customization

`hooks.py` is the contract between your app and the framework. Chapter 18 covers every hook in detail; these are the ones customization work relies on:

| Hook | Purpose |
|------|---------|
| `doc_events` | React to document lifecycle events (`validate`, `on_submit`, …) of DocTypes you do not own |
| `override_doctype_class` | Replace a DocType's controller class (§5) |
| `override_whitelisted_methods` | Replace a built-in API method |
| `has_permission` / `permission_query_conditions` | Restrict access with custom logic (§6) |
| `doctype_js` / `doctype_list_js` | Add form and list scripts to existing DocTypes |
| `app_include_js` / `app_include_css` | Load your bundles on every desk page (Chapter 23) |
| `fixtures` | Ship Custom Fields, Property Setters and other records with the app (§3) |
| `boot_session` / `extend_bootinfo` | Add data to `frappe.boot` when the desk loads |
| `after_install` / `after_migrate` | Create custom fields and defaults |

```python
# hooks.py — a typical customization app
doc_events = {
    "Sales Order": {
        "validate": "myapp.custom.validate_sales_order",
        "on_submit": "myapp.custom.notify_warehouse",
    },
}

override_doctype_class = {
    "Sales Order": "myapp.overrides.CustomSalesOrder",
}

has_permission = {
    "Sales Order": "myapp.permissions.sales_order_permission",
}

permission_query_conditions = {
    "Sales Order": "myapp.permissions.get_permission_query_conditions",
}

doctype_js = {
    "Sales Order": "public/js/sales_order.js",
}

app_include_js = ["myapp.bundle.js"]

after_install = "myapp.setup.create_fields"
after_migrate = "myapp.setup.create_fields"
```

Overriding a widely used method such as `frappe.client.get` through `override_whitelisted_methods` changes behaviour for the whole desk; override only the specific method you need.

---

## 5. Override DocType Classes

```python
# myapp/overrides.py
import frappe
from frappe import _
from erpnext.selling.doctype.sales_order.sales_order import SalesOrder

class CustomSalesOrder(SalesOrder):
    def validate(self):
        super().validate()
        self.custom_validation()

    def custom_validation(self):
        if self.grand_total > 1000000:
            frappe.throw(_("Orders above 1M require special approval"))

    def on_submit(self):
        super().on_submit()
        self.notify_warehouse()

    def notify_warehouse(self):
        frappe.sendmail(
            recipients=["warehouse@company.com"],
            subject=f"New Order: {self.name}",
            message=f"Order {self.name} submitted for {self.customer}"
        )
```

```python
# hooks.py
override_doctype_class = {
    "Sales Order": "myapp.overrides.CustomSalesOrder",
}
```

---

## 6. Permission Hooks

The example restricts Sales Managers to Sales Orders of their own territory. `custom_territory` is a Custom Field (Link → Territory) added to **User**; stock ERPNext has no territory field on User.

```python
# myapp/permissions.py
import frappe

def _restricted_territory(user):
    """Territory the user is limited to, or None for no restriction."""
    if "Sales Manager" not in frappe.get_roles(user):
        return None
    return frappe.db.get_value("User", user, "custom_territory")

def sales_order_permission(doc, ptype=None, user=None):
    """Document-level check: return False to deny, None to leave it to role permissions."""
    user = user or frappe.session.user
    territory = _restricted_territory(user)
    if territory and doc.territory != territory:
        return False
    return None

def get_permission_query_conditions(user):
    """SQL fragment added to every list query on Sales Order."""
    user = user or frappe.session.user
    territory = _restricted_territory(user)
    if not territory:
        return ""
    # Never interpolate a value into SQL without escaping it.
    # Territory names are user data and may contain quotes.
    return f"`tabSales Order`.territory = {frappe.db.escape(territory)}"
```

```python
# hooks.py
has_permission = {
    "Sales Order": "myapp.permissions.sales_order_permission",
}

permission_query_conditions = {
    "Sales Order": "myapp.permissions.get_permission_query_conditions",
}
```

For a plain "user X may only see records linked to value Y" rule you do not need code at all: create a **User Permission** (§12). Use these hooks when the rule cannot be expressed that way.

---

## 7. Script Reports (Frappe Script Report Boilerplate)

Script Reports give you full Python control over report data.

```python
# myapp/report/my_report/my_report.py

import frappe
from frappe import _

def execute(filters=None):
    """Main entry point for script report"""
    filters = frappe._dict(filters or {})
    columns = get_columns()
    data = get_data(filters)
    return columns, data

def get_columns():
    return [
        {
            "label": _("Customer"),
            "fieldname": "customer",
            "fieldtype": "Link",
            "options": "Customer",
            "width": 200,
        },
        {
            "label": _("Total Orders"),
            "fieldname": "total_orders",
            "fieldtype": "Int",
            "width": 120,
        },
        {
            "label": _("Total Amount"),
            "fieldname": "total_amount",
            "fieldtype": "Currency",
            "width": 150,
        },
    ]

def get_data(filters):
    conditions = get_conditions(filters)
    return frappe.db.sql(f"""
        SELECT
            customer,
            COUNT(*) as total_orders,
            SUM(grand_total) as total_amount
        FROM `tabSales Order`
        WHERE docstatus = 1
            {conditions}
        GROUP BY customer
        ORDER BY total_amount DESC
    """, filters, as_dict=True)

def get_conditions(filters):
    # Only fixed SQL text is added here; the values themselves are passed
    # separately as query parameters (%(name)s), never formatted into the string.
    conditions = ""
    if filters.get("from_date"):
        conditions += " AND transaction_date >= %(from_date)s"
    if filters.get("to_date"):
        conditions += " AND transaction_date <= %(to_date)s"
    if filters.get("customer"):
        conditions += " AND customer = %(customer)s"
    return conditions
```

---

## 8. Frappe Field Types Reference

| Field Type | DB Type | Use Case |
|---|---|---|
| Data | VARCHAR(140) | Short text, names, codes |
| Text | TEXT | Medium text, descriptions |
| Long Text | LONGTEXT | Long content, HTML |
| Small Text | TEXT | Short paragraphs |
| Int | INT | Whole numbers |
| Float | DECIMAL | Decimal numbers |
| Currency | DECIMAL | Money values |
| Percent | DECIMAL | Percentages |
| Check | INT(1) | Boolean yes/no |
| Date | DATE | Date only |
| Datetime | DATETIME | Date and time |
| Time | TIME | Time only |
| Link | VARCHAR(140) | Reference to another DocType |
| Dynamic Link | VARCHAR(140) | Reference to any DocType |
| Select | VARCHAR(140) | Dropdown options |
| Table | — | Child table |
| Table MultiSelect | — | Multi-select child table |
| Attach | TEXT | File attachment |
| Attach Image | TEXT | Image attachment |
| HTML | — | Display-only HTML in the form (no column) |
| Code | LONGTEXT | Code editor |
| Markdown Editor | LONGTEXT | Markdown content |
| Color | VARCHAR(140) | Color picker |
| Rating | DECIMAL | Star rating |
| Geolocation | LONGTEXT | Map coordinates |
| Signature | LONGTEXT | Signature pad |
| Password | TEXT | Encrypted password |
| Read Only | VARCHAR(140) | Display only |
| Section Break | — | UI section divider |
| Column Break | — | UI column divider |
| Tab Break | — | UI tab divider |
| Fold | — | Collapsible section |
| Heading | — | Section heading |
| Text Editor | LONGTEXT | Rich text editor |
| HTML Editor | LONGTEXT | HTML source editor |
| JSON | LONGTEXT | JSON data |
| Autocomplete | VARCHAR(140) | Autocomplete input |

**Important:** `Data` fields use VARCHAR(140) which counts toward the 65KB MySQL row size limit. Use `Text` for descriptions and notes to save row space (TEXT only uses 10 bytes in-row vs 140+ for VARCHAR).

---

## 9. DocType Naming

DocType names are global to a site: two apps cannot both define "Order". The controller class name and the table name are derived from the DocType name, so choose names that will not collide with ERPNext or other apps.

| Avoid | Prefer |
|-------|--------|
| `Item` | `Rental Item` |
| `Order` | `Catering Order` |
| `Settings` | `Rental Settings` |

**Naming conventions:**
- DocType names: Title Case with spaces, specific to your domain → `"Asset Maintenance Log"`
- Module names: Title Case in the UI, stored as lowercase with underscores on disk → `asset_management`
- App names: lowercase with underscores → `my_custom_app`

---

## 10. Custom vs Standard DocTypes

| Aspect | Standard DocType | Custom DocType |
|---|---|---|
| Location | Core app (frappe/erpnext) | Your custom app |
| Modification | Via Property Setter, Custom Fields | Direct editing |
| Upgrade safety | Preserved on upgrade | Preserved (it's yours) |
| Best for | Extending existing entities | New business entities |

**When to use Custom Fields vs new DocType:**
- **Custom Fields**: Adding data to existing entities (Customer, Sales Order)
- **New DocType**: Entirely new business entity (Asset, Training Record, Vendor Rating)

---

## 11. Key Concepts Recap

### What is the difference between a DocType and a Document?
- **DocType**: The schema/blueprint (like a class definition)
- **Document**: An instance of a DocType (like an object instance)

### What is the Singles table?
Single DocTypes (like System Settings) store their data in `tabSingles` as key-value pairs instead of having their own table. Access with `frappe.db.get_single_value("System Settings", "field_name")`.

### What is the architecture of Frappe?
Frappe follows an **MVT-like** (Model-View-Template) pattern but is more accurately described as **meta-driven MVC**:
- **Model**: DocType definitions + Python controllers
- **View**: Auto-generated forms/lists + Jinja templates
- **Controller**: Python controller classes + hooks

### How to move customizations between sites?
Use **Fixtures**:
```bash
# Export from source site
bench export-fixtures

# Install on target site
bench --site target-site install-app myapp
# or
bench --site target-site migrate
```

---

## 12. Frappe's Built-in Tools for Customization Work

Use the low-code tools before writing code, and use these to check your work.

### Permission Inspector (`/app/permission-inspector`) — v15+
Debugs why a user has or doesn't have a specific permission. Tests a combination of DocType + Document + User + Permission Type and shows detailed logs explaining the decision.

Use when: debugging permission issues, verifying configurations, troubleshooting access problems.

### Role Permissions Manager (`/app/permission-manager`)
Reviews and manages permissions for a specific role on a specific DocType. Shows all permission rules, allows adding/modifying/removing rules.

Use when: managing permissions for core/system DocTypes, bulk permission management.

### User Permissions (`/app/user-permission`)
Restricts users to specific document records based on linked document values. Example: a Sales Manager can only see orders from their territory.

How it works:
1. Create a User Permission record
2. Select the User
3. Select the "Allow" DocType (what to restrict)
4. Select the "For Value" (specific record to allow)
5. Optionally select "Apply To" DocTypes

### Permitted Documents For User (Report)
Shows only the documents a specific user can access. Useful for testing and verifying permission configurations.

### Impersonate User — v15+
Allows an administrator to log in as another user without knowing their password — for testing purposes only. Available from the User document. A reason must be given, and the user is notified.

### System Console (`/app/system-console`)
Run Python code or SQL queries directly from the browser. Has a "Commit" checkbox — if unchecked, changes are rolled back. Useful for testing code without creating files.

### Commit App (Third-party)
A Frappe app that provides:
1. Lists every API in your system with documentation and testing capability
2. Draws ERD (Entity Relationship Diagram) for your database
3. Lists all bench commands as a cheat sheet

```bash
bench get-app --branch main The-commit-company/commit
bench --site {site_name} install-app commit
# Access at: http://localhost:8000/commit
```

### Customization Considerations

| Concern | Notes |
|---------|-------|
| Performance | High-code customizations can slow the system — always test |
| Maintenance | Document everything — customizations make maintenance harder |
| Security | Custom code can introduce vulnerabilities — follow best practices |
| Upgradeability | Test customizations after every Frappe/ERPNext upgrade |
| Support | Heavy customizations make community support harder |

---

## Best Practices

1. **Never touch the core** — always create a custom app
2. **Use hooks** for extending behavior, not monkey patching directly
3. **Use fixtures** for configuration that needs to be version-controlled
4. **Use Property Setters** for UI customizations that survive upgrades
5. **Test on staging** before applying to production
6. **Document everything** — future you will thank present you
7. **Use `ignore_permissions=True`** only in background jobs and migrations, never in user-facing code
8. **Do not commit inside document events or patches** — Frappe manages those transactions; commit in batches only in standalone scripts and long background jobs


---

## Exercises

Try each exercise yourself first, then compare with the [solutions](SOLUTIONS.md).

**Exercise 29.1 — Ship a customization.**
Starting state: on a development site, by hand, one Custom Field and one Property Setter on Customer; an empty custom app.
Acceptance criteria:
- Installing your app on a **fresh** site creates both, with no manual steps.
- The fixtures file contains only your two records, not the other custom fields of the development site.
- Running `bench migrate` twice produces no duplicates and no errors.

**Exercise 29.2 — Territory restriction that survives a quote.**
Starting state: the hooks from §6 not yet registered; a Territory named `Côte d'Ivoire`; a Sales Manager assigned to it.
Acceptance criteria:
- That user's Sales Order list shows only that territory and loads without a SQL error.
- Opening an order from another territory by URL is refused.
- A user without the Sales Manager role is unaffected.

**Exercise 29.3 — Extend a core controller.**
Starting state: a requirement that Sales Orders above a configurable amount cannot be submitted without a value in a custom "Approval Reference" field.
Acceptance criteria:
- Implemented without modifying any file under `apps/erpnext`.
- ERPNext's own Sales Order validation still runs (prove it with a case that core rejects).
- The threshold is read from a Single DocType of your app, not hard-coded.

---

**Next Chapter**: Advanced Client-Side Scripting.
