# Chapter 18: Exercise Solutions

Try each [exercise](README.md) first. The app is called `myapp` here.

## Exercise 18.1: Trace the Lifecycle

"Demo Order" is a submittable DocType with one Data field, `title`.

```python
# hooks.py
LIFECYCLE_EVENTS = (
    "before_insert", "after_insert", "before_validate", "validate", "before_save",
    "on_update", "before_submit", "on_submit", "before_cancel", "on_cancel",
    "before_update_after_submit", "on_update_after_submit", "on_change",
    "on_trash", "after_delete",
)

doc_events = {
    "Demo Order": {event: "myapp.events.record_event" for event in LIFECYCLE_EVENTS},
}
```

```python
# myapp/events.py
import frappe


def record_event(doc, method=None):
    if frappe.flags.lifecycle is not None:
        frappe.flags.lifecycle.append(method)
```

```python
# myapp/tests/test_lifecycle.py
import frappe
from frappe.tests.utils import FrappeTestCase


class TestLifecycle(FrappeTestCase):
    def setUp(self):
        self.addCleanup(frappe.flags.pop, "lifecycle", None)

    def record(self, operation):
        frappe.flags.lifecycle = []
        operation()
        return frappe.flags.lifecycle

    def test_event_order(self):
        doc = frappe.get_doc({"doctype": "Demo Order", "title": "First"})

        self.assertEqual(
            self.record(doc.insert),
            ["before_insert", "before_validate", "validate", "before_save",
             "after_insert", "on_update", "on_change"],
        )

        doc.title = "Second"
        self.assertEqual(
            self.record(doc.save),
            ["before_validate", "validate", "before_save", "on_update", "on_change"],
        )
        self.assertEqual(
            self.record(doc.submit),
            ["before_validate", "validate", "before_submit", "on_update", "on_submit", "on_change"],
        )
        self.assertEqual(self.record(doc.cancel), ["before_cancel", "on_cancel", "on_change"])
```

One handler is enough, because Frappe passes the event name as the second argument.

## Exercise 18.2: Scoped List Access

"Site Visit" has a Link field `technician` to **User**. Technicians see their own visits; Visit Managers see everything.

```python
# hooks.py
has_permission = {"Site Visit": "myapp.permissions.has_visit_permission"}
permission_query_conditions = {"Site Visit": "myapp.permissions.get_visit_conditions"}
```

```python
# myapp/permissions.py
import frappe


def _is_manager(user):
    return "Visit Manager" in frappe.get_roles(user)


def has_visit_permission(doc, ptype=None, user=None):
    user = user or frappe.session.user
    if _is_manager(user) or ptype == "create":
        return None
    return None if doc.technician == user else False


def get_visit_conditions(user=None):
    user = user or frappe.session.user
    if _is_manager(user):
        return ""
    return f"`tabSite Visit`.`technician` = {frappe.db.escape(user)}"
```

- **You need both hooks.** With only the query condition, a visit can still be opened by its URL. With only `has_permission`, the list still shows it.
- **Record names never enter this query,** so a quote in a name cannot break it. When the assignment is in another DocType, as in §18.6, names do go into an `IN (…)` list, and each one must be escaped.
- `None` means "no objection": the role permissions decide. Both roles still need normal permission rules on Site Visit.

## Exercise 18.3: A Custom Hook Type

```python
# hooks.py
my_data_processors = ["myapp.processing.trim_name"]
```

```python
# myapp/processing.py
import frappe


def trim_name(data):
    data["name"] = data["name"].strip()


def process(data):
    """Run every processor registered by any installed app."""
    for path in frappe.get_hooks("my_data_processors"):
        frappe.get_attr(path)(data)
    return data
```

In the second app:

```python
# hooks.py (second app)
my_data_processors = ["second_app.processing.add_source"]
```

```python
# second_app/processing.py
def add_source(data):
    data["source"] = "second_app"
```

```bash
bench --site <site> clear-cache
bench --site <site> execute myapp.processing.process --kwargs "{'data': {'name': ' Test '}}"
# {"name": "Test", "source": "second_app"}
```

`frappe.get_hooks()` accepts any name. It collects the values from all installed apps, in the order of `bench --site <site> list-apps`. The first app never imports the second, so removing the line from the second app's `hooks.py` and clearing the cache is all it takes to stop its processor.
