# Chapter 21: Exercise Solutions

Try each [exercise](README.md) first. The app is called `myapp` here.

## Exercise 21.1: Make the List View Honest

The list view sends its filters and sort order in `args`. The controller has to apply them itself. Replace `get_list` and `get_count` in `ProductCatalog`:

```python
# in the ProductCatalog controller; _read() is unchanged
from frappe.utils import cint
from frappe.utils.data import compare


def _filtered(args):
    """All rows that match the list view's filters."""
    filters = frappe.parse_json(args.get("filters")) or []
    if isinstance(filters, dict):
        filters = [
            [field, *(value if isinstance(value, (list, tuple)) else ("=", value))]
            for field, value in filters.items()
        ]

    rows = list(_read().values())
    for condition in filters:
        # [doctype, field, operator, value] from the list view, or [field, operator, value]
        field, operator, value = condition[-3:] if len(condition) == 3 else condition[1:4]
        rows = [row for row in rows if _matches(row.get(field), operator, value)]
    return rows


def _matches(actual, operator, expected):
    if actual is None and operator != "is":
        return False  # as in SQL: a missing value matches no comparison
    if operator == "like":
        return str(expected).strip("%").lower() in str(actual or "").lower()
    if isinstance(actual, (int, float)) and not isinstance(expected, (list, tuple)):
        expected = float(expected)
    return compare(actual, operator, expected)


class ProductCatalog(Document):
    @staticmethod
    def get_list(args):
        rows = _filtered(args)

        # "`tabProduct Catalog`.`price` desc" -> field "price", direction "desc"
        order_by = (args.get("order_by") or "").split(",")[0].split()
        if order_by:
            field = order_by[0].replace("`", "").split(".")[-1]
            # rows without a value go last when ascending
            rows.sort(
                key=lambda row: (row.get(field) is None, row.get(field)),
                reverse=order_by[-1].lower() == "desc",
            )

        start = cint(args.get("start") or args.get("limit_start"))
        page_length = cint(args.get("page_length") or args.get("limit_page_length")) or 20
        return [frappe._dict(row) for row in rows[start : start + page_length]]

    @staticmethod
    def get_count(args):
        return len(_filtered(args))
```

- **The order of the steps matters:** filter, then sort, then cut out the page. If you page first, you sort only 20 rows.
- **`get_count` uses the same filter function,** so the number in the list always matches the rows.
- Mark `product_name` as **In Standard Filter** or **In List View** to get a filter box for it.
- `like` is treated as "contains", which is what the filter boxes send (`%text%`).
- This reads the whole file for each request. With a real external API, pass the filters on to it.

## Exercise 21.2: A Read-Only Virtual DocType

The example lists the site's log files. Create a DocType "Log File" with **Is Virtual** ticked, the fields `file_name` (Data), `size` (Int) and `modified_on` (Datetime), and only *read* permission for System Manager.

```python
# myapp/my_app/doctype/log_file/log_file.py
import os
from datetime import datetime

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint


def _read_files():
    """{name: values} for the regular files in the site's log folder."""
    folder = frappe.get_site_path("logs")
    files = {}
    for entry in os.scandir(folder):
        if entry.is_file():
            stat = entry.stat()
            modified = datetime.fromtimestamp(stat.st_mtime)
            files[entry.name] = frappe._dict(
                name=entry.name,
                file_name=entry.name,
                size=stat.st_size,
                modified_on=modified,
                modified=modified,
                creation=modified,
                owner="Administrator",
                modified_by="Administrator",
                docstatus=0,
            )
    return files


class LogFile(Document):
    @staticmethod
    def get_list(args):
        start = cint(args.get("start") or args.get("limit_start"))
        page_length = cint(args.get("page_length") or args.get("limit_page_length")) or 20
        files = sorted(_read_files().values(), key=lambda f: f.name)
        return files[start : start + page_length]

    @staticmethod
    def get_count(args):
        return len(_read_files())

    @staticmethod
    def get_stats(args):
        return {}

    def load_from_db(self):
        # Look the name up in the listing. Joining it to a path would allow "../../site_config.json"
        values = _read_files().get(self.name)
        if not values:
            raise frappe.DoesNotExistError(_("File {0} not found").format(self.name))
        super(Document, self).__init__(values)

    def _refuse(self, *args, **kwargs):
        frappe.throw(_("Log files are read-only"), frappe.PermissionError)

    db_insert = db_update = delete = _refuse
```

```bash
bench --site <site> mariadb -e "SHOW TABLES LIKE 'tabLog File'"     # prints nothing
```

There are two layers of protection. Without *create*, *write* and *delete* permission, the desk does not offer the buttons. The controller also refuses Administrator, who skips permission checks.

## Exercise 21.3: A Virtual Field on a Core DocType

```python
# myapp/install.py
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def after_install():
    create_custom_fields(
        {
            "Sales Order": [
                {
                    "fieldname": "days_until_delivery",
                    "label": "Days Until Delivery",
                    "fieldtype": "Int",
                    "is_virtual": 1,
                    "read_only": 1,
                    "insert_after": "delivery_date",
                    "options": "frappe.utils.date_diff(doc.delivery_date, frappe.utils.nowdate()) if doc.delivery_date else None",
                }
            ]
        }
    )
```

```python
# hooks.py
after_install = "myapp.install.after_install"
```

```bash
bench --site <site> mariadb -e "SHOW COLUMNS FROM \`tabSales Order\` LIKE 'days_until_delivery'"   # nothing
```

`after_install` runs only when the app is installed. For sites that already have the app, call the same function from a patch as well.

The value is calculated every time the document is loaded, so it is never out of date. The price is that you cannot filter or sort by it, because it has no column.
