"""Tests for the Vendor Portal API access rules.

Copy this file into the app, for example:

    vendor_portal_app/vendor_portal/api/test_vendor_portal_api.py

    bench --site dev.local run-tests --module vendor_portal_app.vendor_portal.api.test_vendor_portal_api

These call the Python functions directly; they are not HTTP tests. Called
without a request, the `rate_limit` decorator passes straight through
(checked against Frappe version-15), so only the access rules are exercised.
`get_current_vendor` is patched where a vendor is needed, which avoids
creating Supplier, User and Vendor records.
"""

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from vendor_portal_app.vendor_portal.api.purchase_order import get_vendor_purchase_order
from vendor_portal_app.vendor_portal.api.vendor import get_current_vendor, get_purchase_orders

VENDOR_MODULE = "vendor_portal_app.vendor_portal.api.vendor"
PO_MODULE = "vendor_portal_app.vendor_portal.api.purchase_order"

# A vendor whose supplier has no purchase orders.
FAKE_VENDOR = frappe._dict(name="_Test Vendor", supplier="_Test Supplier Without Orders")


class TestVendorPortalAPI(FrappeTestCase):
    def test_user_without_vendor_is_refused(self):
        with self.set_user("Guest"):
            with self.assertRaises(frappe.PermissionError):
                get_current_vendor()

    def test_unknown_status_filter_is_rejected(self):
        with patch(f"{VENDOR_MODULE}.get_current_vendor", return_value=FAKE_VENDOR):
            with self.assertRaises(frappe.ValidationError):
                get_purchase_orders(status="Not A Status")

    def test_vendor_sees_only_own_purchase_orders(self):
        with patch(f"{VENDOR_MODULE}.get_current_vendor", return_value=FAKE_VENDOR):
            self.assertEqual(get_purchase_orders(), [])

    def test_missing_or_foreign_purchase_order_is_refused(self):
        with patch(f"{PO_MODULE}.get_current_vendor", return_value=FAKE_VENDOR):
            with self.assertRaises(frappe.PermissionError):
                get_vendor_purchase_order("PUR-ORD-DOES-NOT-EXIST")
