# Chapter 8: Exercise Solutions

Try each [exercise](README.md) first. The app is called `myapp` here.

## Exercise 8.1: Customer Welcome Hook

```python
# hooks.py
doc_events = {
    "Customer": {"after_insert": "myapp.events.welcome_customer"},
}
```

```python
# myapp/events.py
import frappe
from frappe import _
from frappe.utils import escape_html


def welcome_customer(doc, method=None):
    if frappe.flags.in_import:
        return

    frappe.get_doc(
        {
            "doctype": "ToDo",
            "description": _("Welcome call for {0}").format(escape_html(doc.customer_name)),
            "allocated_to": frappe.session.user,
            "reference_type": "Customer",
            "reference_name": doc.name,
        }
    ).insert(ignore_permissions=True)

    if doc.email_id:
        frappe.enqueue(
            "myapp.events.send_welcome_email",
            queue="short",
            enqueue_after_commit=True,
            customer=doc.name,
        )


def send_welcome_email(customer):
    doc = frappe.get_doc("Customer", customer)
    frappe.sendmail(
        recipients=[doc.email_id],
        subject=_("Welcome, {0}").format(doc.customer_name),
        message=_("Dear {0}, thank you for choosing us.").format(escape_html(doc.customer_name)),
        reference_doctype="Customer",
        reference_name=doc.name,
    )
```

`frappe.sendmail` only writes a row to Email Queue, so why the extra job? Without a default outgoing Email Account it raises `OutgoingEmailError`. Called directly in the hook, that would stop the customer from being saved. In the job, only the email fails, and the failure is visible in the RQ Job list.

`after_insert` runs once per document. With `on_update`, every later save would create another ToDo.

## Exercise 8.2: Scheduled Sales Summary

```python
# hooks.py
scheduler_events = {
    "cron": {
        "0 6 * * *": ["myapp.tasks.email_sales_summary"],
    },
}
```

```python
# myapp/tasks.py
import frappe
from frappe.utils import add_days, fmt_money, nowdate
from frappe.utils.user import get_users_with_role


def email_sales_summary():
    recipients = get_users_with_role("System Manager")
    if not recipients:
        return

    day = add_days(nowdate(), -1)
    summary = frappe.get_all(
        "Sales Order",
        filters={"docstatus": 1, "transaction_date": day},
        fields=["count(name) as orders", "sum(base_grand_total) as total"],
    )[0]

    frappe.sendmail(
        recipients=recipients,
        subject=f"Sales summary for {day}",
        message=f"Orders: {summary.orders}<br>Total: {fmt_money(summary.total or 0)}",
    )
```

- **Which day?** ERPNext does not store the moment of submission. `transaction_date` is the order date, which is what most managers mean. An order dated yesterday but submitted today is missed by this report.
- **Currency:** `base_grand_total` is in the company currency. With several companies that use different currencies, group by `company`.
- **Not whitelisted:** the function has no decorator, so it cannot be called over HTTP.
- **Time zone:** the cron time is the site's time zone from System Settings.

To check it:

```bash
bench --site <site> migrate      # creates the Scheduled Job Type
bench --site <site> execute myapp.tasks.email_sales_summary
```

To see a failure, add `raise Exception("test")` as the first line, open the Scheduled Job Type and click **Execute**. The Scheduled Job Log shows *Failed*, and Error Log has the traceback. `bench execute` does not write those logs, because it calls the function directly.

## Exercise 8.3: Background Import with Progress

```python
# myapp/price_import.py
import csv
import io

import frappe
from frappe import _
from frappe.utils import flt

BATCH = 500


@frappe.whitelist(methods=["POST"])
def start_price_import(file_name):
    """file_name: name of a File document with the columns item_code, price_list, rate."""
    frappe.only_for("Item Manager")
    frappe.get_doc("File", file_name).check_permission("read")

    frappe.enqueue(
        "myapp.price_import.import_prices",
        queue="long",
        timeout=3600,
        job_id=f"price_import::{file_name}",
        deduplicate=True,
        file_name=file_name,
        user=frappe.session.user,
    )
    return {"status": "queued"}


def import_prices(file_name, user):
    content = frappe.get_doc("File", file_name).get_content()
    if isinstance(content, bytes):
        content = content.decode("utf-8-sig")
    rows = list(csv.DictReader(io.StringIO(content)))

    updated = failed = 0
    for i, row in enumerate(rows, start=1):
        frappe.db.savepoint("price_row")
        try:
            update_price(row)
            updated += 1
        except Exception:
            frappe.db.rollback(save_point="price_row")
            frappe.log_error(title=f"Price import: row {i} failed")
            failed += 1

        if i % BATCH == 0 or i == len(rows):
            frappe.db.commit()
            frappe.publish_realtime(
                "price_import_progress", {"done": i, "total": len(rows)}, user=user
            )
    return {"updated": updated, "failed": failed}


def update_price(row):
    rate = flt(row["rate"])
    if rate <= 0:
        frappe.throw(_("Invalid rate: {0}").format(row["rate"]))

    name = frappe.db.get_value(
        "Item Price", {"item_code": row["item_code"], "price_list": row["price_list"]}
    )
    if not name:
        frappe.throw(_("No price for item {0} in {1}").format(row["item_code"], row["price_list"]))
    doc = frappe.get_doc("Item Price", name)
    doc.price_list_rate = rate
    doc.save()
```

To show the progress in the browser:

```javascript
frappe.realtime.on("price_import_progress", ({ done, total }) => {
    frappe.show_progress(__("Importing prices"), done, total);
});
```

- **Role and file are checked in the request,** before anything is queued. The user then sees the error immediately.
- **The savepoint** undoes only the failed row. **The commit per batch** keeps finished work if the worker is stopped.
- **After a commit the job cannot be undone as a whole.** That is acceptable here, because running the same file again only sets the same prices.
- `job_id` with `deduplicate=True` (v15) stops a double click from starting the import twice.
