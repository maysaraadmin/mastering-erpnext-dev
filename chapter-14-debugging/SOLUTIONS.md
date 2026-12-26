# Chapter 14: Exercise Solutions

Try each [exercise](README.md) first. The app is called `myapp` here.

## Exercise 14.1: Developer Mode and SQL Debugging

```bash
bench set-config -g developer_mode 1
bench --site <site> clear-cache
```

1. Open `/app/recorder`, click **Start**, open the Sales Order list, filter by one customer, then stop the Recorder.
2. Open the request `frappe.desk.reportview.get`. It loads the rows; a separate request, `get_count`, loads the number of records. The detail page shows the number of queries, the time of each, its stack trace and its `EXPLAIN` result.
3. Sort by duration to find the slowest one.

Then look at the same filter in the console:

```python
frappe.db.sql(
    "SELECT name FROM `tabSales Order` WHERE customer = %s ORDER BY modified DESC LIMIT 20",
    ("<customer>",),
    debug=True,
    explain=True,
)
```

Read three columns of the output:

| Column | Good | Bad |
|---|---|---|
| `key` | `customer` or another index | `NULL`: no index is used |
| `type` | `ref`, `range` | `ALL`: reads the whole table |
| `Extra` | | `Using filesort`: sorts the rows after reading them |

`customer` is indexed in standard ERPNext. MariaDB may still walk the `modified` index instead, because the list is sorted by it and needs only 20 rows. On a small table it may also choose a full scan. Neither is a mistake: the choice depends on the data, so measure with realistic data.

Your exact query count depends on the version, your installed apps and what is cached. Load the page twice and use the second recording.

## Exercise 14.2: Console Mastery

```python
# myapp/debug_utils.py
import frappe
from frappe.model import no_value_fields, table_fields
from frappe.utils.data import cast


def changed_fields(doc):
    """{fieldname: (old, new)} for fields that differ from the database.

    Child tables are not compared.
    """
    saved = frappe.get_doc(doc.doctype, doc.name)
    changes = {}
    for df in doc.meta.fields:
        if df.fieldtype in no_value_fields or df.fieldtype in table_fields or df.get("is_virtual"):
            continue
        old, new = saved.get(df.fieldname), doc.get(df.fieldname)
        # cast() makes "2024-01-01" and a date object, or None and "", compare as equal
        if cast(df.fieldtype, old) != cast(df.fieldtype, new):
            changes[df.fieldname] = (old, new)
    return changes
```

```python
from myapp.debug_utils import changed_fields

doc = frappe.get_doc("Customer", "<customer>")
changed_fields(doc)                     # {}
doc.customer_name = "New name"
changed_fields(doc)                     # {'customer_name': ('Old name', 'New name')}
```

Use `frappe.get_doc` for the comparison, not `frappe.get_cached_doc`: the cache can be the very thing you are debugging.

Inside a controller you do not need this helper. `doc.get_doc_before_save()` and `doc.has_value_changed("field")` are already there.

## Exercise 14.3: Error Logging

```python
# myapp/credit.py
import frappe
import requests
from frappe import _


@frappe.whitelist(methods=["POST"])
def refresh_credit_rating(customer):
    doc = frappe.get_doc("Customer", customer)
    doc.check_permission("write")

    try:
        response = requests.get(
            "https://credit.example.com/v1/rating",
            params={"tax_id": doc.tax_id},
            headers={"Authorization": f"Bearer {frappe.conf.credit_api_key}"},
            timeout=10,
        )
        response.raise_for_status()
    except requests.RequestException:
        frappe.log_error(
            title="Credit rating request failed",
            message=frappe.get_traceback(),
            reference_doctype="Customer",
            reference_name=doc.name,
        )
        frappe.throw(_("The credit rating service is not available. Please try again later."))

    return response.json()
```

To simulate a timeout in the console:

```python
from unittest.mock import patch

import requests

from myapp.credit import refresh_credit_rating

with patch("myapp.credit.requests.get", side_effect=requests.Timeout("timed out")):
    refresh_credit_rating("<customer>")
```

- **Pass `message` yourself.** Without it, `log_error` stores a traceback *with the local variables of every function*, and those can include request headers.
- **The key is sent as a header,** not in the URL. The text of a `requests` exception often contains the URL.
- **The log survives the rollback** that `frappe.throw` causes, because Error Log is stored in a table type (MyISAM) without transactions. Any other document you insert before a `throw` disappears.
- **One entry:** the user's message is a `ValidationError`, which Frappe does not log again.
