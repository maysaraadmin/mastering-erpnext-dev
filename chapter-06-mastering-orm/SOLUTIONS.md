# Chapter 6: Exercise Solutions

Try each [exercise](README.md) first. The app is called `myapp` here.

## Exercise 6.1: ORM Methods Comparison

```python
# myapp/orm_compare.py
import frappe


def compare(user):
    """Number of customers each method returns for one user."""
    previous = frappe.session.user
    frappe.set_user(user)
    try:
        return {
            "get_all": len(frappe.get_all("Customer", limit=0)),
            "get_list": len(frappe.get_list("Customer", limit=0)),
            "sql": frappe.db.sql("SELECT COUNT(*) FROM `tabCustomer`")[0][0],
        }
    finally:
        frappe.set_user(previous)
```

```python
from myapp.orm_compare import compare
from myapp.orm_examples import run_orm_examples

compare("Administrator")          # three equal numbers
compare("sales@example.com")      # get_list is smaller
run_orm_examples()["bulk_operations"]
```

Only `get_list` applies role permissions and User Permissions. `get_all` is `get_list` with `ignore_permissions=True`, and raw SQL never knew about permissions. In a whitelisted method, `get_list` is therefore the default choice.

If all three numbers are equal for the restricted user, check that the User Permission is on Territory, that it applies to Customer, and that at least one customer has a *different* territory. Customers with an empty territory are also visible unless **Apply Strict User Permissions** is on in System Settings.

`bulk_insert` is many times faster because it sends one statement for all rows. It also skips naming, validation, permissions and every hook, so use it only for data that needs none of them.

## Exercise 6.2: Complex Query Writing

```python
# myapp/top_customers.py
import frappe
from frappe.query_builder.functions import Count, Sum
from frappe.utils import get_year_start, today


def with_get_all(limit=10):
    return frappe.get_all(
        "Sales Order",
        filters={"docstatus": 1, "transaction_date": [">=", get_year_start(today())]},
        fields=["customer", "count(name) as orders", "sum(base_grand_total) as value"],
        group_by="customer",
        order_by="value desc, customer asc",
        limit=limit,
    )


def with_query_builder(limit=10):
    so = frappe.qb.DocType("Sales Order")
    value = Sum(so.base_grand_total)
    return (
        frappe.qb.from_(so)
        .select(so.customer, Count(so.name).as_("orders"), value.as_("value"))
        .where(so.docstatus == 1)
        .where(so.transaction_date >= get_year_start(today()))
        .groupby(so.customer)
        .orderby(value, order=frappe.qb.desc)
        .orderby(so.customer)
        .limit(limit)
        .run(as_dict=True)
    )


SQL = """
    SELECT customer, COUNT(name) AS orders, SUM(base_grand_total) AS value
    FROM `tabSales Order`
    WHERE docstatus = 1 AND transaction_date >= %(start)s
    GROUP BY customer
    ORDER BY value DESC, customer ASC
    LIMIT %(limit)s
"""


def with_sql(limit=10, explain=False):
    query = "EXPLAIN " + SQL if explain else SQL
    return frappe.db.sql(query, {"start": get_year_start(today()), "limit": limit}, as_dict=True)
```

```python
assert with_get_all() == with_query_builder() == with_sql()
with_sql(explain=True)
```

- `base_grand_total` is in the company currency. Adding up `grand_total` would mix currencies.
- The second sort key, `customer`, makes the order fixed when two customers have the same total. Without it, the three results can differ in the order of ties.
- In the `EXPLAIN` output, read `key` (the index used, `NULL` for none), `type` (`ALL` is a full table scan) and `rows`. MariaDB may list an index under `possible_keys` and still not use it: when most orders are from this year, reading the whole table is cheaper.

## Exercise 6.3: Transaction Management

```python
# myapp/transactions.py
import frappe


def insert_todos(rows, fail_afterwards=False):
    """Insert the valid rows, return the rejected ones."""
    failed = []
    for row in rows:
        frappe.db.savepoint("todo_row")
        try:
            frappe.get_doc({"doctype": "ToDo", **row}).insert()
        except frappe.ValidationError as e:
            frappe.db.rollback(save_point="todo_row")
            failed.append({"row": row, "error": str(e)})
    if fail_afterwards:
        raise RuntimeError("Simulated failure after the loop")
    return failed


def demo(fail_afterwards=False):
    rows = [{"description": f"Savepoint demo {i}", "priority": "Medium"} for i in range(10)]
    rows[3]["priority"] = rows[7]["priority"] = "Extreme"
    return insert_todos(rows, fail_afterwards)
```

```bash
bench --site <site> execute myapp.transactions.demo
bench --site <site> execute myapp.transactions.demo --kwargs "{'fail_afterwards': True}"
```

The first command prints the two rejected rows and leaves 8 ToDos. Delete them, then run the second: it leaves none.

- `bench execute` commits when the function returns and does not commit when it raises. A web request behaves the same way.
- There is no `frappe.db.commit()` in the function. A commit would make the 8 rows permanent before the later failure.
- Only `ValidationError` is caught. A database or programming error should stop the run instead of being reported as a bad row.
