# Chapter 26: Exercise Solutions

Try each [exercise](README.md) first. The app is called `myapp` here.

## Exercise 26.1: Close the Hole

```python
# myapp/api.py
import frappe
from frappe import _


@frappe.whitelist()
def my_todos(owner=None):
    owner = owner or frappe.session.user
    if owner != frappe.session.user and frappe.session.user != "Administrator":
        frappe.throw(_("You can only read your own ToDos"), frappe.PermissionError)
    return frappe.get_all("ToDo", filters={"owner": owner}, fields=["name", "description"])
```

```python
# myapp/tests/test_my_todos.py
import frappe
from frappe.tests.utils import FrappeTestCase

from myapp.api import my_todos


class TestMyTodos(FrappeTestCase):
    def setUp(self):
        self.addCleanup(frappe.set_user, "Administrator")
        self.jane, self.john = (self.make_user(name) for name in ("jane", "john"))
        frappe.set_user(self.jane)
        self.todo = frappe.get_doc({"doctype": "ToDo", "description": "Jane's secret"}).insert().name

    def make_user(self, name):
        email = f"{name}.todo@example.com"
        if not frappe.db.exists("User", email):
            frappe.get_doc(
                {"doctype": "User", "email": email, "first_name": name, "send_welcome_email": 0}
            ).insert()
        return email

    def test_other_users_todos_are_refused(self):
        frappe.set_user(self.john)
        with self.assertRaises(frappe.PermissionError):
            my_todos(self.jane)
        self.assertNotIn(self.todo, [t.name for t in my_todos()])

    def test_owner_and_administrator_can_read(self):
        for user in (self.jane, "Administrator"):
            frappe.set_user(user)
            self.assertIn(self.todo, [t.name for t in my_todos(self.jane)])
```

The two faults in the original were trusting `owner` from the request *and* using `get_all`, which skips all permissions.

`frappe.get_list` instead of the check is also a good answer. ToDo has its own permission rules, so it would additionally return ToDos *assigned to* the user when they ask for a colleague's list.

## Exercise 26.2: A Write Endpoint That Cannot Half-Succeed

```python
# myapp/api.py
@frappe.whitelist(methods=["POST"])
def create_customer_with_contact(customer_name, email):
    customer = frappe.get_doc(
        {"doctype": "Customer", "customer_name": customer_name, "customer_type": "Company"}
    ).insert()

    frappe.get_doc(
        {
            "doctype": "Contact",
            "first_name": customer_name,
            "email_ids": [{"email_id": email, "is_primary": 1}],
            "links": [{"link_doctype": "Customer", "link_name": customer.name}],
        }
    ).insert()

    return {"customer": customer.name}
```

What is *not* in the code matters most: there is no `commit()` and no `try/except`.

- Call it with the email `not-an-email`. The Contact raises a validation error, Frappe rolls back the whole request, and the Customer is gone too.
- The client receives HTTP 417 with the message in `_server_messages`. A traceback (`exc`) is included only when the site allows it (System Settings → **Allow Error Traceback**). Turn that off in production.
- `GET` is refused with HTTP 403, because of `methods=["POST"]`.

```bash
curl -s -X POST "http://<site>:8000/api/method/myapp.api.create_customer_with_contact" \
  -H "Authorization: token <key>:<secret>" -H "Accept: application/json" \
  -d "customer_name=Half Done" -d "email=not-an-email"
```

An `except` that returns `{"error": …}` would be the classic mistake: the request then ends normally, Frappe commits, and the Customer stays without a Contact.

## Exercise 26.3: Works on v14 and v15

`/api/v2/` does not exist in v14. `/api/resource/` works in both versions:

```python
import requests

FIELDS = '["name", "customer_name", "territory"]'
PAGE_SIZE = 20


def get_customers(base_url, api_key, api_secret, page=1):
    response = requests.get(
        f"{base_url}/api/resource/Customer",
        params={
            "fields": FIELDS,
            "order_by": "modified desc",
            "limit_start": (page - 1) * PAGE_SIZE,
            "limit_page_length": PAGE_SIZE,
        },
        headers={"Authorization": f"token {api_key}:{api_secret}"},
        timeout=10,
    )
    response.raise_for_status()
    return response.json()["data"]
```

- **`fields` is a JSON string.** `requests` would send a Python list as repeated parameters, which Frappe does not understand.
- **The last page** is the first one with fewer than 20 rows.
- **Changing data:** when a customer is saved while you read the pages, the order changes and a row can be skipped or appear twice. For a complete export, sort by `name` or `creation asc` instead.
