# Chapter 24: Exercise Solutions

Try each [exercise](README.md) first. The app is called `myapp` here.

## Exercise 24.1: Find the Hook

```python
# hooks.py
doc_events = {
    "Customer": {"validate": "myapp.customer.require_tax_id"},
}

override_whitelisted_methods = {
    "frappe.desk.doctype.event.event.get_events": "myapp.overrides.get_events",
}

override_doctype_class = {
    "Sales Invoice": "myapp.overrides.CustomSalesInvoice",
}
```

```python
# myapp/customer.py
import frappe
from frappe import _


def require_tax_id(doc, method=None):
    if not doc.tax_id:
        frappe.throw(_("Tax ID is required"), frappe.MandatoryError)
```

```python
# myapp/overrides.py
import json

import frappe
from erpnext.accounts.doctype.sales_invoice.sales_invoice import SalesInvoice
from frappe.desk.doctype.event.event import get_events as core_get_events


@frappe.whitelist()
def get_events(start, end, user=None, for_reminder=False, filters=None):
    events = core_get_events(start, end, user=user, for_reminder=for_reminder, filters=filters)
    for event in events:
        event["title"] = event.get("subject")
    return events


class CustomSalesInvoice(SalesInvoice):
    def total_quantity_by_uom(self):
        totals = {}
        for row in self.items:
            totals[row.uom] = totals.get(row.uom, 0) + row.qty
        return totals
```

```jinja
{% for uom, qty in doc.total_quantity_by_uom().items() %}
    {{ qty }} {{ uom | e }}<br>
{% endfor %}
```

| Requirement | Hook | Why a monkey patch is worse |
|---|---|---|
| (a) Customer without tax ID | `doc_events` | A patch exists only in processes that have imported your app. A worker without it would save the customer |
| (b) Result of a standard method | `override_whitelisted_methods` | A patch would also change every Python caller. The hook changes only calls from the browser or the API |
| (c) New controller method | `override_doctype_class` | A method attached to the class would appear on every site of the bench, even where your app is not installed |

- **In (b), keep the original's arguments and call the original.** Its own checks then still apply; here, only a System Manager may ask for another user's events.
- **For (a), configuration is even simpler:** make `tax_id` mandatory with Customize Form or a Property Setter. Use the hook when the rule depends on something, such as the country.
- **For (c), a `jinja` method** in `hooks.py` also works, if only print formats need it.

## Exercise 24.2: Make a Patch Idempotent

```python
# myapp/monkey.py
import functools


def patch(owner, name, make_wrapper):
    """Replace owner.<name> with make_wrapper(original), at most once per process."""
    current = getattr(owner, name)
    if getattr(current, "_patched_by", None) == "myapp":
        return
    wrapper = functools.wraps(current)(make_wrapper(current))
    wrapper._patched_by = "myapp"
    wrapper._original = current
    setattr(owner, name, wrapper)
```

```python
# myapp/tests/test_monkey.py
import types

from frappe.tests.utils import FrappeTestCase

from myapp.monkey import patch


def add_one(original):
    return lambda x: original(x) + 1


class TestPatch(FrappeTestCase):
    def test_ten_calls_leave_one_wrapper(self):
        module = types.SimpleNamespace(double=lambda x: x * 2)
        original = module.double

        for _ in range(10):
            patch(module, "double", add_one)

        self.assertIs(module.double._original, original)
        self.assertEqual(module.double(5), 11)  # 5 * 2 + 1, and no RecursionError
```

The result 11 proves both points at once. Ten nested wrappers would return 20. The version without a guard stores the wrapper as the "original" on the second call, and the wrapper then calls itself forever.

## Exercise 24.3: Show the Import-Binding Problem

```python
# myapp/tests/test_import_binding.py
import sys
import types
from unittest.mock import patch

from frappe.tests.utils import FrappeTestCase


def make_module(name, source):
    module = types.ModuleType(name)
    sys.modules[name] = module
    exec(source, module.__dict__)
    return module


class TestImportBinding(FrappeTestCase):
    def setUp(self):
        self.a = make_module("binding_a", "def f(): return 'old'")
        self.b = make_module("binding_b", "from binding_a import f\ndef call(): return f()")
        self.c = make_module("binding_c", "import binding_a\ndef call(): return binding_a.f()")
        for name in ("binding_a", "binding_b", "binding_c"):
            self.addCleanup(sys.modules.pop, name)

    def test_patching_the_name_misses_direct_imports(self):
        with patch.object(self.a, "f", lambda: "new"):
            self.assertEqual(self.c.call(), "new")
            self.assertEqual(self.b.call(), "old")

    def test_patching_both_names_reaches_every_caller(self):
        def new():
            return "new"

        with patch.object(self.a, "f", new), patch.object(self.b, "f", new):
            self.assertEqual(self.c.call(), "new")
            self.assertEqual(self.b.call(), "new")
```

**Why it works, in one sentence:** `from A import f` creates a second name in B that points to the original function, so that name must be replaced as well.

In real code this means searching for `import f` in all apps before you patch, and again after every upgrade. That is one more reason to look for a hook first.
