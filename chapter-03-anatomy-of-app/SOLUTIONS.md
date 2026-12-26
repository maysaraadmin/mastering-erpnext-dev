# Chapter 3: Exercise Solutions

Try each [exercise](README.md) first. The app is called `myapp` here; use your own name.

## Exercise 3.1: Create a Complete App Structure

```bash
bench new-app myapp
echo "My Reports" >> apps/myapp/myapp/modules.txt
mkdir apps/myapp/myapp/my_reports
touch apps/myapp/myapp/my_reports/__init__.py
bench --site dev.local install-app myapp
```

Check that `modules.txt` has one module per line. If the file did not end with a newline, `echo` joins the two names.

The folder name is the module name in lower case with underscores. Without its `__init__.py`, Python cannot import anything you later put in the module.

```python
# hooks.py
fixtures = [
    {"dt": "Custom Field", "filters": [["module", "=", "My App"]]},
]
```

Create a Custom Field in the desk and set its **Module** to `My App`, then export:

```bash
bench --site dev.local export-fixtures --app myapp
cat apps/myapp/myapp/fixtures/custom_field.json
```

Never write `fixtures = ["Custom Field"]` without a filter: that exports the custom fields of every app on the site.

## Exercise 3.2: Implement Hooks

```python
# hooks.py
doc_events = {
    "ToDo": {"validate": "myapp.events.validate_todo"},
}

scheduler_events = {
    "daily": ["myapp.tasks.log_open_todos"],
}

doctype_js = {"ToDo": "public/js/todo.js"}
```

```python
# myapp/events.py
import frappe
from frappe import _
from frappe.utils import strip_html


def validate_todo(doc, method=None):
    if len(strip_html(doc.description or "").strip()) < 10:
        frappe.throw(_("Please describe the task in at least 10 characters."))
```

```python
# myapp/tasks.py
import frappe


def log_open_todos():
    logger = frappe.logger("myapp")
    logger.setLevel("INFO")  # info lines are dropped at the default level
    logger.info(f"Open ToDos: {frappe.db.count('ToDo', {'status': 'Open'})}")
```

```javascript
// myapp/public/js/todo.js
frappe.ui.form.on("ToDo", {
    refresh(frm) {
        console.log("myapp: ToDo form loaded", frm.doc.name);
    },
});
```

```bash
bench --site dev.local migrate          # registers the scheduled job
bench --site dev.local clear-cache      # hooks are cached
bench --site dev.local execute myapp.tasks.log_open_todos
tail -1 logs/myapp.log
```

`frappe.logger("myapp")` writes to `logs/myapp.log` in the bench and to `sites/dev.local/logs/myapp.log`.

## Exercise 3.3: Manage Database Changes

```python
# myapp/patches/v1_0/add_custom_priority.py
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def execute():
    create_custom_fields(
        {
            "Sales Order": [
                {
                    "fieldname": "custom_priority",
                    "label": "Priority",
                    "fieldtype": "Select",
                    "options": "Low\nMedium\nHigh",
                    "default": "Medium",
                    "insert_after": "delivery_date",
                    "module": "My App",
                }
            ]
        }
    )
```

Create an empty `__init__.py` in both `patches/` and `patches/v1_0/`. Then register the patch:

```text
[pre_model_sync]

[post_model_sync]
myapp.patches.v1_0.add_custom_priority
```

```bash
bench --site dev.local migrate
bench --site dev.local migrate     # the second run does not mention the patch
```

Find the record in the **Patch Log** list by searching for `add_custom_priority`.

A site that installs the app later does **not** run old patches: `install-app` marks them all as done. If new sites need the field too, call the same function from `after_install`, or ship the field as a fixture (Exercise 3.1).
