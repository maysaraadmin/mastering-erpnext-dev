# Chapter 11: Exercise Solutions

Try each [exercise](README.md) first.

## Exercise 11.1: Catalog Search

Change the start of `get_catalog`; the rest stays the same:

```python
@frappe.whitelist(allow_guest=True)
def get_catalog(item_group=None, page=1, page_size=20, search=None):
    """Published products, with price and an in-stock flag."""
    page = max(cint(page), 1)
    page_size = min(max(cint(page_size), 1), 100)

    filters = {"published": 1}
    if item_group:
        filters["item_group"] = item_group
    if search:
        filters["web_item_name"] = ["like", f"%{str(search)[:100]}%"]
```

- **A quote is safe** because the value goes through a filter, and Frappe escapes it. Never build a `LIKE` string into raw SQL.
- **A `%` typed by the visitor** acts as a wildcard. It matches more products, but only published ones, so it is harmless.
- **`page_size=5000`** is cut to 100 by the line that was already there.
- A `LIKE` that starts with `%` cannot use an index. This is fine for a few thousand products; beyond that, use a search engine.

## Exercise 11.2: Remove From Cart

```python
# myapp/shop/cart.py (continued)
@frappe.whitelist(methods=["POST"])
def remove_from_cart(item_code):
    cart = get_cart()
    row = cart and next((d for d in cart.items if d.item_code == item_code), None)
    if not row:
        frappe.throw(_("This item is not in your cart."))

    # get_cart() returned the caller's own cart; see as_system().
    if len(cart.items) == 1:
        with as_system():
            cart.delete()
        return {"cart": None, "lines": 0, "grand_total": 0}

    cart.remove(row)
    with as_system():
        cart.save()
    return {"cart": cart.name, "lines": len(cart.items), "grand_total": cart.grand_total}
```

- **The last item:** a Quotation without items is invalid, so the draft is deleted.
- **Another user's cart cannot be reached.** The method takes no cart name. `get_cart()` always starts from the session user.
- **GET is rejected** by `methods=["POST"]`. A GET that changes data could be triggered by a link or an image tag on another website.

## Exercise 11.3: Test the Ownership Check

```python
# myapp/tests/test_payment.py
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, today

from myapp.shop.payment import pay_order


class TestPayOrder(FrappeTestCase):
    def setUp(self):
        self.addCleanup(frappe.set_user, "Administrator")
        self.company = frappe.db.get_value("Company", {}, "name")
        self.customer_a = self.make_customer("Shop Customer A")
        self.customer_b = self.make_customer("Shop Customer B")
        self.user_b = self.make_portal_user("shop.b@example.com", self.customer_b)
        self.order = self.make_order(self.customer_a)

    def make_customer(self, name):
        return frappe.get_doc(
            {
                "doctype": "Customer",
                "customer_name": name,
                "customer_group": frappe.db.get_value("Customer Group", {"is_group": 0}),
                "territory": frappe.db.get_value("Territory", {"is_group": 0}),
            }
        ).insert().name

    def make_portal_user(self, email, customer):
        if not frappe.db.exists("User", email):
            frappe.get_doc(
                {
                    "doctype": "User",
                    "email": email,
                    "first_name": "Portal",
                    "user_type": "Website User",
                    "send_welcome_email": 0,
                }
            ).insert()
        frappe.db.delete("Contact", {"user": email})  # ERPNext may have created one
        frappe.get_doc(
            {
                "doctype": "Contact",
                "first_name": "Portal",
                "user": email,
                "links": [{"link_doctype": "Customer", "link_name": customer}],
            }
        ).insert()
        return email

    def make_order(self, customer):
        item = frappe.get_doc(
            {
                "doctype": "Item",
                "item_code": frappe.generate_hash(length=8),
                "item_group": frappe.db.get_value("Item Group", {"is_group": 0}),
                "stock_uom": "Nos",
                "is_stock_item": 0,
            }
        ).insert()
        order = frappe.get_doc(
            {
                "doctype": "Sales Order",
                "company": self.company,
                "customer": customer,
                "delivery_date": add_days(today(), 7),
                "items": [{"item_code": item.name, "qty": 1, "rate": 100}],
            }
        ).insert()
        order.submit()
        return order.name

    @patch("myapp.shop.payment.requests.post")
    def test_other_customers_order_is_refused(self, post):
        frappe.set_user(self.user_b)
        with self.assertRaises(frappe.PermissionError):
            pay_order(self.order, "token")
        post.assert_not_called()

    @patch("myapp.shop.payment.requests.post")
    def test_own_order_reaches_the_gateway(self, post):
        post.return_value.json.return_value = {"status": "paid"}
        user_a = self.make_portal_user("shop.a@example.com", self.customer_a)
        frappe.set_user(user_a)
        with patch.dict(
            frappe.conf,
            {"payment_gateway_url": "https://gateway.example", "payment_gateway_key": "k"},
        ):
            self.assertEqual(pay_order(self.order, "token")["status"], "paid")
        post.assert_called_once()
```

The second test is not in the criteria, but it proves something important: the first one fails for the right reason. A `pay_order` that refuses *everybody* would pass the first test alone.

`requests.post` is patched where it is used (`myapp.shop.payment.requests`), so no HTTP call leaves the machine.
