# Chapter 43: Exercise Solutions

Try each [exercise](README.md) first. The app is called `myapp` here. The DocType is "Site Visit" with the fields `customer` (Link, mandatory) and `rating` (Int); its rule is that a rating is between 1 and 5.

```python
# myapp/my_app/doctype/site_visit/site_visit.py
import frappe
from frappe import _
from frappe.model.document import Document


class SiteVisit(Document):
    def validate(self):
        if self.rating and not 1 <= self.rating <= 5:
            frappe.throw(_("Rating must be between 1 and 5"))
```

## Exercises 1 and 3: Rule and Permission Tests

```python
# myapp/my_app/doctype/site_visit/test_site_visit.py
import frappe
from frappe.tests.utils import FrappeTestCase


class TestSiteVisit(FrappeTestCase):
    def make_visit(self, rating):
        customer = frappe.get_doc(
            {
                "doctype": "Customer",
                "customer_name": frappe.generate_hash(length=8),
                "customer_type": "Company",
                "customer_group": frappe.db.get_value("Customer Group", {"is_group": 0}),
            }
        ).insert()
        return frappe.get_doc({"doctype": "Site Visit", "customer": customer.name, "rating": rating})

    def make_user(self, role):
        return frappe.get_doc(
            {
                "doctype": "User",
                "email": f"{frappe.generate_hash(length=8)}@example.com",
                "first_name": "Test",
                "send_welcome_email": 0,
                "roles": [{"role": role}],
            }
        ).insert().name

    def test_valid_rating_is_saved(self):
        visit = self.make_visit(rating=5).insert()
        self.assertEqual(frappe.db.get_value("Site Visit", visit.name, "rating"), 5)

    def test_rating_out_of_range_is_rejected(self):
        with self.assertRaisesRegex(frappe.ValidationError, "between 1 and 5"):
            self.make_visit(rating=6).insert()

    # Exercise 3
    def test_only_technicians_can_read(self):
        visit = self.make_visit(rating=5).insert()

        with self.set_user(self.make_user("Technician")):
            visit.check_permission("read")

        with self.set_user(self.make_user("Accounts User")):
            with self.assertRaises(frappe.PermissionError):
                visit.check_permission("read")
```

```bash
bench --site test_site run-tests --doctype "Site Visit"
```

With only exercise 1 in the file, this reports 2 tests. Delete the `frappe.throw`, run again, and exactly `test_rating_out_of_range_is_rejected` fails.

- **Test both directions.** A test that only shows that a stranger is refused also passes when *everybody* is refused.
- **Administrator skips all permission checks.** A permission test without `set_user` proves nothing.
- **The customer group is set on purpose.** ERPNext's test setup makes "All Customer Groups" the default, and a group node is not allowed in a customer.
- **Test data and permissions:** the documents are created as Administrator, before the user is switched.

## Exercise 2: Test an External Call without Network

```python
# myapp/sms.py
import frappe
import requests


def send_sms(number, text):
    response = requests.post(
        "https://sms.example.com/v1/messages",
        json={"to": number, "text": text[:160]},
        headers={"Authorization": f"Bearer {frappe.conf.sms_api_key}"},
        timeout=10,
    )
    response.raise_for_status()
    return response.json()["id"]
```

```python
# myapp/tests/test_sms.py
from unittest.mock import patch

import requests
from frappe.tests.utils import FrappeTestCase

from myapp.sms import send_sms


class TestSendSms(FrappeTestCase):
    @patch("myapp.sms.requests.post")
    def test_payload(self, post):
        post.return_value.json.return_value = {"id": "msg-1"}

        self.assertEqual(send_sms("+491234", "x" * 200), "msg-1")

        payload = post.call_args.kwargs["json"]
        self.assertEqual(payload["to"], "+491234")
        self.assertEqual(len(payload["text"]), 160)

    @patch("myapp.sms.requests.post", side_effect=requests.ConnectionError)
    def test_network_error_reaches_the_caller(self, post):
        with self.assertRaises(requests.ConnectionError):
            send_sms("+491234", "Hello")
```

Patch the name where your module *uses* it (`myapp.sms.requests.post`). Check the payload, not only the return value: the return value comes from your own mock, so testing it alone would test the mock.

To be sure that no real call is possible, run the test with the network off.
