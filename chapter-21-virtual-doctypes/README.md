# Chapter 21: Virtual DocTypes and Virtual Fields

## Learning Objectives

By the end of this chapter you will understand:
- What Virtual DocTypes are and when to use them
- The 7 required methods every Virtual DocType must implement
- How to build a Virtual DocType backed by an external API or file
- What Virtual Fields are and the two ways to implement them
- The difference between `@property` and the `options` expression approach

---

## 21.1 Virtual DocTypes

### What is a Virtual DocType?

A Virtual DocType is a DocType with `is_virtual = 1`. It has **no database table**. Instead, you implement 7 methods that tell Frappe how to read and write data from whatever backend you choose — an external API, a JSON file, Redis, another database, anything.

From the user's perspective it looks much like a regular DocType: the list view and form view work, and role permissions apply. What does **not** work is listed in §21.10 — read it before choosing a Virtual DocType.

### When to use them

- Data lives in an external system (REST API, legacy DB, file system)
- Data is read-only and always fetched fresh (system metrics, RQ workers)
- You want Frappe's UI without Frappe's database
- Temporary or in-memory data that doesn't need persistence

### Real example from Frappe core

Frappe uses a Virtual DocType to display background job workers (`RQ Worker`). The data comes from Redis Queue, not the database. The form and list view work normally — but no `tabRQ Worker` table exists.

---

## 21.2 The 7 Required Methods

In v15 Frappe validates that all 7 are implemented (and that the three list methods are static) when you save the DocType. In v14 the same 7 methods are required but nothing checks them — a missing method only fails at runtime.

### Static methods (list view)

```python
@staticmethod
def get_list(args) -> list[frappe._dict]:
    """Called for list view. Return a list of dicts."""
    ...

@staticmethod
def get_count(args) -> int:
    """Called for list view pagination. Return total count."""
    ...

@staticmethod
def get_stats(args):
    """Called for sidebar stats. Return {} if not needed."""
    ...
```

### Instance methods (CRUD)

```python
def db_insert(self, *args, **kwargs) -> None:
    """Called on doc.insert(). Save self to your backend."""
    ...

def load_from_db(self) -> None:
    """Called on frappe.get_doc(). Populate self from your backend."""
    ...

def db_update(self, *args, **kwargs) -> None:
    """Called on doc.save(). Update your backend."""
    ...

def delete(self, *args, **kwargs) -> None:
    """Called on doc.delete(). Remove from your backend."""
    ...
```

---

## 21.3 Step-by-Step: JSON File Backend

This is the canonical example from Frappe's own test suite.

### Step 1: Create the DocType

1. Go to **DocType List → New**
2. Add your fields
3. Check **Is Virtual**
4. Save

### Step 2: Create the controller

```python
# my_app/my_app/doctype/product_catalog/product_catalog.py

import json
import os
import frappe
from frappe.model.document import Document

DATA_FILE = "/tmp/product_catalog.json"

def _read() -> dict:
    if not os.path.exists(DATA_FILE):
        return {}
    with open(DATA_FILE) as f:
        return json.load(f)

def _write(data: dict) -> None:
    with open(DATA_FILE, "w") as f:
        json.dump(data, f, indent=2)


class ProductCatalog(Document):

    # ── Static methods (list view) ──────────────────────────────────────

    @staticmethod
    def get_list(args):
        data = _read()
        # Desk sends start/page_length; frappe.get_list and the REST API send limit_*
        start = int(args.get("start") or args.get("limit_start") or 0)
        page_length = int(args.get("page_length") or args.get("limit_page_length") or 20)
        items = list(data.values())
        return [frappe._dict(item) for item in items[start : start + page_length]]

    @staticmethod
    def get_count(args):
        return len(_read())

    @staticmethod
    def get_stats(args):
        return {}

    # ── Instance methods (CRUD) ─────────────────────────────────────────

    def db_insert(self, *args, **kwargs):
        data = _read()
        data[self.name] = self.get_valid_dict(convert_dates_to_str=True)
        _write(data)

    def load_from_db(self):
        data = _read()
        record = data.get(self.name)
        if not record:
            raise frappe.DoesNotExistError(f"ProductCatalog {self.name} not found")
        super(Document, self).__init__(record)

    def db_update(self, *args, **kwargs):
        # For this backend, insert and update are the same operation
        self.db_insert()

    def delete(self, *args, **kwargs):
        data = _read()
        data.pop(self.name, None)
        _write(data)
```

### Step 3: Use it

```python
# Create
doc = frappe.new_doc("Product Catalog")
doc.product_name = "Widget Pro"
doc.price = 99.99
doc.insert()

# Read (without a naming rule on the DocType, the name is a random hash)
doc = frappe.get_doc("Product Catalog", doc.name)
print(doc.price)

# Update
doc.price = 89.99
doc.save()

# List
products = frappe.get_list("Product Catalog", fields=["name", "product_name", "price"])

# Delete
doc.delete()
```

---

## 21.4 External API Backend

```python
# my_app/my_app/doctype/weather_reading/weather_reading.py

import frappe
import requests
from frappe.model.document import Document

API_BASE = "https://api.example.com/weather"
TIMEOUT = 10  # seconds — never call an external service without one

class WeatherReading(Document):

    @staticmethod
    def get_list(args):
        resp = requests.get(f"{API_BASE}/readings", params={
            "start": args.get("start") or args.get("limit_start") or 0,
            "limit": args.get("page_length") or args.get("limit_page_length") or 20,
        }, timeout=TIMEOUT)
        resp.raise_for_status()
        return [frappe._dict(r) for r in resp.json()["data"]]

    @staticmethod
    def get_count(args):
        resp = requests.get(f"{API_BASE}/readings/count", timeout=TIMEOUT)
        resp.raise_for_status()
        return resp.json()["count"]

    @staticmethod
    def get_stats(args):
        return {}

    def load_from_db(self):
        resp = requests.get(f"{API_BASE}/readings/{self.name}", timeout=TIMEOUT)
        if resp.status_code == 404:
            raise frappe.DoesNotExistError
        resp.raise_for_status()
        super(Document, self).__init__(resp.json())

    # Writes must raise on failure, otherwise the user sees "Saved" for data that was never stored
    def db_insert(self, *args, **kwargs):
        resp = requests.post(
            f"{API_BASE}/readings",
            json=self.get_valid_dict(convert_dates_to_str=True),
            timeout=TIMEOUT,
        )
        resp.raise_for_status()

    def db_update(self, *args, **kwargs):
        resp = requests.put(
            f"{API_BASE}/readings/{self.name}",
            json=self.get_valid_dict(convert_dates_to_str=True),
            timeout=TIMEOUT,
        )
        resp.raise_for_status()

    def delete(self, *args, **kwargs):
        resp = requests.delete(f"{API_BASE}/readings/{self.name}", timeout=TIMEOUT)
        resp.raise_for_status()
```

---

## 21.5 Read-Only Virtual DocType (e.g. system metrics)

When data is managed externally and Frappe should never write to it, make the write methods refuse. A silent no-op would tell the user the save succeeded:

```python
class SystemMetric(Document):

    @staticmethod
    def get_list(args):
        return get_current_metrics()  # from /proc, psutil, etc.

    @staticmethod
    def get_count(args):
        return len(get_current_metrics())

    @staticmethod
    def get_stats(args):
        return {}

    def load_from_db(self):
        metrics = {m["name"]: m for m in get_current_metrics()}
        record = metrics.get(self.name)
        if not record:
            raise frappe.DoesNotExistError
        super(Document, self).__init__(record)

    # Read-only — refuse writes explicitly
    def db_insert(self, *args, **kwargs):
        frappe.throw("System Metric is read-only")

    def db_update(self, *args, **kwargs):
        frappe.throw("System Metric is read-only")

    def delete(self, *args, **kwargs):
        frappe.throw("System Metric is read-only")
```

---

## 21.6 Virtual Fields

A Virtual Field is a field within a regular DocType that has **no database column**. Its value is computed on the fly.

Set `is_virtual = 1` on the field in the DocType editor.

### Method 1: `@property` decorator (recommended for complex logic)

The property name must be the virtual field's fieldname. For your own DocType, add the property to its controller. For an ERPNext DocType, do not edit ERPNext — subclass the controller and register it with `override_doctype_class` (Chapter 18):

```python
# my_app/overrides.py
import frappe
from frappe.utils import getdate, nowdate
from erpnext.selling.doctype.sales_order.sales_order import SalesOrder

class CustomSalesOrder(SalesOrder):

    @property
    def total_weight(self):
        """Sum of item weights — computed, not stored."""
        return sum(
            (item.qty or 0) * (item.weight_per_unit or 0)
            for item in self.items
        )

    @property
    def is_overdue(self):
        """True if delivery date has passed and order is not delivered."""
        if self.delivery_date and self.status != "Delivered":
            return getdate(self.delivery_date) < getdate(nowdate())
        return False

    @property
    def customer_email(self):
        """Looked up from Customer each time the document is loaded."""
        if self.customer:
            return frappe.db.get_value("Customer", self.customer, "email_id")
        return None
```

```python
# hooks.py
override_doctype_class = {"Sales Order": "my_app.overrides.CustomSalesOrder"}
```

Access in code (no parentheses — it's a property):

```python
order = frappe.get_doc("Sales Order", "SO-0001")
print(order.total_weight)   # computed
print(order.is_overdue)     # computed
print(order.customer_email) # fetched
```

### Method 2: `options` expression (for simple one-liners)

In the DocType field definition, set the **Options** field to a Python expression. The variable `doc` is available.

```python
# Full name from two fields
doc.first_name + " " + doc.last_name

# Age from date of birth
frappe.utils.date_diff(frappe.utils.nowdate(), doc.date_of_birth) // 365

# Boolean flag
doc.status == "Active"
```

Frappe evaluates this with `frappe.safe_eval()` — a sandboxed Python evaluator. Only `doc`, `frappe.utils` functions and `int`, `float` and `round` are available. Other builtins such as `sum`, `len` and `any` raise a `NameError` every time the document is loaded, so use a `@property` (Method 1) for totals over a child table.

---

## 21.7 Virtual Fields in Forms

Virtual fields appear in forms but are **read-only**: the value is computed on the server when the document is loaded, and is not recalculated in the browser while the user edits.

```javascript
frappe.ui.form.on("Sales Order", {
    refresh(frm) {
        // Virtual field value is available
        console.log("Total weight:", frm.doc.total_weight);
        console.log("Is overdue:", frm.doc.is_overdue);

        // Highlight overdue orders
        if (frm.doc.is_overdue) {
            frm.dashboard.set_headline_alert(
                __("This order is overdue"),
                "red"
            );
        }
    },
});
```

---

## 21.8 Adding Virtual Fields via Custom Field

You can add virtual fields to **any DocType** — including ERPNext core DocTypes — without modifying the DocType definition:

```python
# In after_install or a patch
custom_field = frappe.get_doc({
    "doctype": "Custom Field",
    "dt": "Sales Order",
    "fieldname": "average_unit_weight",
    "label": "Average Weight per Unit",
    "fieldtype": "Float",
    "is_virtual": 1,
    "insert_after": "items",
    "options": "(doc.total_net_weight or 0) / doc.total_qty if doc.total_qty else 0",
})
custom_field.insert()
```

---

## 21.9 Comparison

### Virtual DocType vs Regular DocType

| | Regular DocType | Virtual DocType |
|--|----------------|-----------------|
| Database table | Yes | No |
| Data storage | MariaDB | Your backend |
| CRUD | Automatic | You implement 7 methods |
| List view | Yes | Yes (via `get_list`) |
| Permissions | Yes | Role permissions; your `get_list` must apply any row-level rules itself |
| Workflows | Yes | Only if your backend stores `docstatus` and `workflow_state` |
| Search/filter/sort | Yes | Only what your `get_list` implements |
| Direct SQL, `frappe.db.*`, `frappe.qb` | Yes | No — there is no table |

### `@property` vs `options` expression

| | `@property` | `options` expression |
|--|------------|---------------------|
| Complexity | Any Python | Simple one-liners |
| Debugging | Easy | Harder |
| Caching | Use `@cached_property` | No caching |
| Best for | Complex logic | Quick computed values |

---

## 21.10 What Does Not Work

**Virtual DocTypes**

- Anything that reads the table directly: `frappe.db.sql`, `frappe.db.get_value`, `frappe.db.set_value`, `frappe.db.exists`, `frappe.qb`, Query Reports. There is no `tab<DocType>` table.
- Filtering, sorting, paging and counting are not automatic. `args` carries what the list view asked for; if your `get_list` ignores it (as the JSON example ignores filters), the UI controls silently do nothing.
- Transactions: your backend is not part of the MariaDB transaction. If a later step of the request fails and Frappe rolls back, the write to your backend has already happened.
- Speed: every list refresh and form load calls your backend. Cache where the data allows it.

**Virtual fields**

- They cannot be used in filters, `order_by`, `group_by`, report queries or `frappe.db.get_value` — there is no column.
- A property that queries the database runs for every document loaded. In a loop over many documents this becomes one query per document.

---

## Summary

Virtual DocTypes let you use Frappe's forms, list views and role permissions for data that lives somewhere else. You implement 7 methods; filtering, sorting and consistency with your backend are your responsibility.

Virtual Fields let you add computed, derived, or fetched values to any DocType without adding a database column. Use `@property` for logic, use `options` for simple expressions.

---

## Exercises

Try each exercise yourself first, then compare with the [solutions](SOLUTIONS.md).

**Exercise 21.1 — Make the list view honest.**
Starting state: the `ProductCatalog` controller from §21.3, where typing in the list view's filter or changing the sort order has no effect.
Acceptance criteria:
- Filtering by `product_name` and sorting by `price` in the list view change the rows shown.
- The count shown in the list matches the filtered rows.
- Paging still works with more than 20 records.

**Exercise 21.2 — A read-only virtual DocType.**
Starting state: a Python function that returns a list of dicts (for example, files in a directory with name, size and modified time).
Acceptance criteria:
- The data is browsable in a list view and each row opens in a form.
- Trying to create, edit or delete a record from the UI shows an error and changes nothing.
- No `tab...` table exists for the DocType.

**Exercise 21.3 — A virtual field on a core DocType.**
Starting state: a site with ERPNext and your custom app; no changes to ERPNext files allowed.
Acceptance criteria:
- A read-only "Days Until Delivery" value appears on the Sales Order form.
- No new column exists in `tabSales Order`.
- The field definition is created by your app on install, not by hand.

---

**Next Chapter**: Patches and Migrations — changing schema and data on sites that are already live.
