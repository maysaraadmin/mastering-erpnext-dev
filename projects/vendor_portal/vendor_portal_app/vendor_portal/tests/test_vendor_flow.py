"""End-to-end test: a vendor reads its own Purchase Orders and receives a signed webhook.

The API functions are called as the vendor's user rather than over HTTP: token
authentication is Frappe's own. Needs a site with ERPNext set up (one Company).
Everything is rolled back."""

import hashlib
import hmac
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, today

from vendor_portal_app.vendor_portal.api.purchase_order import (
	acknowledge_purchase_order,
	get_purchase_order_details,
)
from vendor_portal_app.vendor_portal.api.vendor import get_purchase_orders
from vendor_portal_app.vendor_portal.webhooks.purchase_order import send_webhook

SECRET = "_test-webhook-secret"


class TestVendorFlow(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.company = frappe.db.get_value("Company", {}, "name")
		if not cls.company:
			raise unittest.SkipTest("Needs a Company")
		cls.item = frappe.get_doc({
			"doctype": "Item",
			"item_code": "_Test Flow Purchased Item",
			"item_group": frappe.db.get_value("Item Group", {"is_group": 0}, "name"),
			"stock_uom": "Nos",
			"is_stock_item": 1,
		}).insert().name
		cls.supplier, cls.other_supplier = (
			frappe.get_doc({
				"doctype": "Supplier",
				"supplier_name": name,
				"supplier_group": frappe.db.get_value("Supplier Group", {"is_group": 0}, "name"),
			}).insert().name
			for name in ("_Test Flow Supplier", "_Test Flow Other Supplier")
		)
		cls.user = frappe.get_doc({
			"doctype": "User",
			"email": "_test-flow-vendor@example.com",
			"first_name": "_Test Flow Vendor",
			"send_welcome_email": 0,
		}).insert().name
		cls.vendor = frappe.get_doc({
			"doctype": "Vendor",
			"vendor_name": "_Test Flow Vendor",
			"supplier": cls.supplier,
			"user": cls.user,
			"webhook_url": "http://127.0.0.1:1/hook",
			"webhook_secret": SECRET,
		}).insert().name

		# Submitting queues the webhook; capture the job instead of running it.
		with patch("frappe.enqueue") as enqueue:
			cls.own_po = cls.submit_purchase_order(cls.supplier)
			cls.webhook_jobs = [c for c in enqueue.call_args_list if c.args[:1] == (send_webhook,)]
			cls.other_po = cls.submit_purchase_order(cls.other_supplier)
			cls.jobs_after_other_po = [c for c in enqueue.call_args_list if c.args[:1] == (send_webhook,)]

	@classmethod
	def submit_purchase_order(cls, supplier):
		schedule_date = add_days(today(), 7)
		order = frappe.get_doc({
			"doctype": "Purchase Order",
			"supplier": supplier,
			"company": cls.company,
			"schedule_date": schedule_date,
			"items": [{
				"item_code": cls.item,
				"qty": 3,
				"rate": 10,
				"schedule_date": schedule_date,
				"warehouse": frappe.db.get_value("Warehouse", {"company": cls.company, "is_group": 0}, "name"),
			}],
		}).insert()
		order.submit()
		return order.name

	def test_vendor_lists_only_own_purchase_orders(self):
		with self.set_user(self.user):
			self.assertEqual([po.name for po in get_purchase_orders()], [self.own_po])

	def test_vendor_reads_own_purchase_order(self):
		with self.set_user(self.user):
			self.assertEqual(get_purchase_order_details(self.own_po)["items"][0]["qty"], 3)

	def test_other_suppliers_purchase_order_is_refused(self):
		with self.set_user(self.user):
			self.assertRaises(frappe.PermissionError, get_purchase_order_details, self.other_po)

	def test_acknowledgement_is_stored_escaped(self):
		with self.set_user(self.user):
			acknowledge_purchase_order(self.own_po, today(), notes="<script>x</script>")
		comment = frappe.db.get_value(
			"Comment",
			{"reference_doctype": "Purchase Order", "reference_name": self.own_po, "comment_type": "Comment"},
			"content",
		)
		self.assertIn("&lt;script&gt;", comment)
		self.assertNotIn("<script>", comment)

	def test_webhook_is_queued_only_for_the_vendors_supplier(self):
		self.assertEqual(len(self.webhook_jobs), 1)
		self.assertEqual(len(self.jobs_after_other_po), 1)
		job = self.webhook_jobs[0].kwargs
		self.assertTrue(job["enqueue_after_commit"])
		self.assertEqual(job["payload"]["purchase_order"], self.own_po)

	def test_webhook_body_is_signed_with_the_vendor_secret(self):
		received = {}

		class Receiver(BaseHTTPRequestHandler):
			def do_POST(self):
				received["body"] = self.rfile.read(int(self.headers["Content-Length"]))
				received["signature"] = self.headers["X-Webhook-Signature"]
				self.send_response(200)
				self.end_headers()

			def log_message(self, *args):
				pass

		server = HTTPServer(("127.0.0.1", 0), Receiver)
		threading.Thread(target=server.handle_request, daemon=True).start()
		self.addCleanup(server.server_close)

		payload = self.webhook_jobs[0].kwargs["payload"]
		send_webhook(self.vendor, f"http://127.0.0.1:{server.server_port}/hook", payload)

		self.assertEqual(json.loads(received["body"]), json.loads(json.dumps(payload)))
		expected = hmac.new(SECRET.encode(), received["body"], hashlib.sha256).hexdigest()
		self.assertTrue(hmac.compare_digest(expected, received["signature"]))
