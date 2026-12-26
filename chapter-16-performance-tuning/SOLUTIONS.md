# Chapter 16: Exercise Solutions

Try each [exercise](README.md) first. The app is called `myapp` here.

## Exercise 16.1: Find and Fix an N+1

In the Recorder, an N+1 shows up as the same query many times, each with a different value. The stack trace of any one of them names the line.

```python
# myapp/order_report.py
import frappe


def get_data_slow(filters):
    rows = frappe.get_all(
        "Sales Order",
        filters={"docstatus": 1},
        fields=["name", "customer", "grand_total"],
        order_by="name",
    )
    for row in rows:
        # one query for every row
        row.territory = frappe.db.get_value("Customer", row.customer, "territory")
    return rows


def get_data(filters):
    return frappe.db.sql(
        """
        SELECT so.name, so.customer, so.grand_total, c.territory
        FROM `tabSales Order` so
        LEFT JOIN `tabCustomer` c ON c.name = so.customer
        WHERE so.docstatus = 1
        ORDER BY so.name
        """,
        as_dict=True,
    )
```

```python
assert get_data_slow({}) == get_data({})     # the output is identical
```

200 rows need 201 queries in the first version and 1 in the second.

When a join is awkward, for example because the values come from a function, use two queries and a dict:

```python
customers = {row.customer for row in rows}
territories = dict(
    frappe.get_all(
        "Customer", filters={"name": ["in", customers]}, fields=["name", "territory"], as_list=True
    )
)
for row in rows:
    row.territory = territories.get(row.customer)
```

`frappe.get_cached_value` in the loop also hides the problem on the second run, but it still makes one Redis call per row.

## Exercise 16.2: Cache with Correct Invalidation

The example uses the "Library Book" DocType from Chapter 4.

```python
# myapp/library.py
import frappe
from frappe.utils.caching import redis_cache


@redis_cache(ttl=3600)
def get_supplier_summary(supplier):
    return frappe.get_all(
        "Library Book",
        filters={"supplier": supplier},
        fields=["count(name) as books", "sum(price) as value"],
    )[0]


def clear_supplier_summary(doc, method=None):
    get_supplier_summary.clear_cache()
    # Another request can read, and cache again, the old value before this one commits
    frappe.db.after_commit.add(get_supplier_summary.clear_cache)
```

```python
# hooks.py
doc_events = {
    "Library Book": {
        "on_update": "myapp.library.clear_supplier_summary",
        "after_delete": "myapp.library.clear_supplier_summary",
    },
}
```

```python
# myapp/tests/test_supplier_summary.py
import frappe
from frappe.tests.utils import FrappeTestCase

from myapp.library import get_supplier_summary


class TestSupplierSummary(FrappeTestCase):
    def setUp(self):
        get_supplier_summary.clear_cache()
        self.addCleanup(get_supplier_summary.clear_cache)
        self.supplier = frappe.get_doc(
            {
                "doctype": "Supplier",
                "supplier_name": frappe.generate_hash(length=8),
                "supplier_group": frappe.db.get_value("Supplier Group", {"is_group": 0}),
            }
        ).insert().name

    def add_book(self, price):
        return frappe.get_doc(
            {"doctype": "Library Book", "title": "Cached", "price": price, "supplier": self.supplier}
        ).insert()

    def test_second_call_runs_no_query(self):
        self.add_book(10)
        get_supplier_summary(self.supplier)
        with self.assertQueryCount(0):
            self.assertEqual(get_supplier_summary(self.supplier).value, 10)

    def test_changes_are_visible_at_once(self):
        book = self.add_book(10)
        self.assertEqual(get_supplier_summary(self.supplier).value, 10)
        book.price = 25
        book.save()
        self.assertEqual(get_supplier_summary(self.supplier).value, 25)
        book.delete()
        self.assertEqual(get_supplier_summary(self.supplier).books, 0)
```

- **`addCleanup` matters.** The test's rows are rolled back, but Redis is not. Without the clean-up, the next run could see values of rows that no longer exist.
- **`frappe.db.set_value` runs no hooks,** so it leaves the cache out of date. The TTL is the safety net.

## Exercise 16.3: Move Work to the Background

```python
# myapp/bulk.py
import frappe

BATCH = 100


@frappe.whitelist(methods=["POST"])
def close_old_todos(before):
    frappe.only_for("System Manager")
    job = frappe.enqueue(
        "myapp.bulk.close_old_todos_job",
        queue="long",
        timeout=1800,
        job_id="close_old_todos",
        deduplicate=True,
        before=before,
    )
    return {"status": "queued" if job else "already running"}


def close_old_todos_job(before):
    names = frappe.get_all(
        "ToDo", filters={"status": "Open", "date": ["<", before]}, pluck="name"
    )
    for i, name in enumerate(names, start=1):
        todo = frappe.get_doc("ToDo", name)
        todo.status = "Closed"
        todo.save()
        if i % BATCH == 0:
            frappe.db.commit()
    # the worker commits the last, incomplete batch
```

- With `deduplicate=True`, `frappe.enqueue` returns nothing when a job with the same `job_id` is already queued or running.
- **The job is safe to run again.** It selects only *open* ToDos, so after a crash the next run continues with the rest.
- Stop the worker for a moment, call the endpoint twice, and check that `bench --site <site> show-pending-jobs` shows one job.
