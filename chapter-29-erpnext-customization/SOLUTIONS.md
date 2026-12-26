# Chapter 29: Exercise Solutions

Try each [exercise](README.md) first. The app is called `myapp` here.

## Exercise 29.1: Ship a Customization

Suppose the Custom Field is `custom_loyalty_number`, and the Property Setter makes `territory` mandatory.

```python
# hooks.py
fixtures = [
    {
        "dt": "Custom Field",
        "filters": [["name", "in", ["Customer-custom_loyalty_number"]]],
    },
    {
        "dt": "Property Setter",
        "filters": [["name", "in", ["Customer-territory-reqd"]]],
    },
]
```

```bash
bench --site dev.local export-fixtures --app myapp
git -C apps/myapp diff --stat          # fixtures/custom_field.json, fixtures/property_setter.json

bench new-site fresh.local
bench --site fresh.local install-app erpnext myapp
bench --site fresh.local migrate
bench --site fresh.local migrate
```

- **Filter by name** when you have a few records. With many, set the **Module** field of each customization to your app's module and filter by `module`.
- **No duplicates:** fixtures are matched by `name`, so an existing record is updated instead of inserted again.
- **The other side of that:** every `migrate` overwrites the two records with the version from your app. A change made by hand on the customer's site is lost.

## Exercise 29.2: Territory Restriction That Survives a Quote

Add the Link field `custom_territory` to User, copy `permissions.py` from section 6 and register both hooks:

```python
# hooks.py
has_permission = {
    "Sales Order": "myapp.permissions.sales_order_permission",
}

permission_query_conditions = {
    "Sales Order": "myapp.permissions.get_permission_query_conditions",
}
```

```python
# myapp/tests/test_territory_permission.py
import frappe
from frappe.tests.utils import FrappeTestCase

from myapp.permissions import get_permission_query_conditions, sales_order_permission

TERRITORY = "Côte d'Ivoire"


class TestTerritoryPermission(FrappeTestCase):
    def setUp(self):
        if not frappe.db.exists("Territory", TERRITORY):
            frappe.get_doc({"doctype": "Territory", "territory_name": TERRITORY}).insert()
        self.manager = self.make_user("manager.ci@example.com", "Sales Manager")
        self.clerk = self.make_user("clerk.ci@example.com", "Sales User")
        frappe.db.set_value("User", self.manager, "custom_territory", TERRITORY)

    def make_user(self, email, role):
        if not frappe.db.exists("User", email):
            frappe.get_doc(
                {
                    "doctype": "User",
                    "email": email,
                    "first_name": role,
                    "send_welcome_email": 0,
                    "roles": [{"role": role}],
                }
            ).insert()
        return email

    def test_condition_is_valid_sql(self):
        condition = get_permission_query_conditions(self.manager)
        frappe.db.sql(f"SELECT name FROM `tabSales Order` WHERE {condition} LIMIT 1")

    def test_other_territory_is_refused(self):
        own = frappe._dict(territory=TERRITORY)
        other = frappe._dict(territory="Rest Of The World")
        self.assertIsNone(sales_order_permission(own, "read", self.manager))
        self.assertIs(sales_order_permission(other, "read", self.manager), False)

    def test_user_without_the_role_is_unaffected(self):
        self.assertEqual(get_permission_query_conditions(self.clerk), "")
        self.assertIsNone(sales_order_permission(frappe._dict(territory="X"), "read", self.clerk))
```

`assertIs(…, False)` is stricter than `assertFalse`, which also accepts `None`. For this hook, `None` means the opposite of `False`: "no objection".

To see the original problem, replace `frappe.db.escape(territory)` with `f"'{territory}'"`: the first test then fails with a SQL syntax error. A territory name chosen on purpose could do worse than that.

## Exercise 29.3: Extend a Core Controller

Create a Single DocType "Sales Control Settings" with a Currency field `approval_limit`, and a Custom Field `custom_approval_reference` (Data) on Sales Order.

```python
# hooks.py
override_doctype_class = {
    "Sales Order": "myapp.overrides.CustomSalesOrder",
}
```

```python
# myapp/overrides.py
import frappe
from erpnext.selling.doctype.sales_order.sales_order import SalesOrder
from frappe import _
from frappe.utils import flt


class CustomSalesOrder(SalesOrder):
    def before_submit(self):
        parent = getattr(super(), "before_submit", None)
        if parent:
            parent()
        self.require_approval_reference()

    def require_approval_reference(self):
        limit = flt(frappe.db.get_single_value("Sales Control Settings", "approval_limit"))
        if limit and flt(self.base_grand_total) > limit and not self.custom_approval_reference:
            frappe.throw(
                _("Orders above {0} need an Approval Reference").format(frappe.format_value(limit, "Currency"))
            )
```

- **`before_submit`, not `validate`:** drafts may still be saved without a reference while people wait for the approval.
- **`base_grand_total`** is in the company currency, like the limit. `grand_total` could be in any currency.
- **An empty limit** means that the rule is off. Otherwise every order would be blocked until somebody fills in the settings.
- **Proof that core validation still runs:** submit an order with a delivery date before the order date. ERPNext still refuses it.

Because the rule only *adds* a check, `doc_events` with `before_submit` does the same with less risk: only one app can override a class, but any number of apps can add events. Choose the class override when you need to change what an existing method does.
