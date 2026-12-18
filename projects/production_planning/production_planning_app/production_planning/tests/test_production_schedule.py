"""Unit tests for the Production Schedule controller logic (no fixtures needed).

Kept outside the doctype folder on purpose: a test file there makes the runner create
ERPNext test records for every linked DocType first, which fails on a normal site."""

import frappe
from frappe.tests.utils import FrappeTestCase


def make_schedule(**kwargs):
	doc = frappe.new_doc("Production Schedule")
	doc.update(kwargs)
	return doc


class TestProductionSchedule(FrappeTestCase):
	def test_to_date_before_from_date_is_rejected(self):
		doc = make_schedule(from_date="2024-02-01", to_date="2024-01-01")
		self.assertRaises(frappe.ValidationError, doc.validate_dates)

	def test_totals_and_completion(self):
		doc = make_schedule()
		doc.append("po_items", {"item_code": "A", "planned_qty": 10, "produced_qty": 5})
		doc.append("po_items", {"item_code": "B", "planned_qty": 30, "produced_qty": 5})
		doc.calculate_totals()
		self.assertEqual(doc.total_planned_qty, 40)
		self.assertEqual(doc.total_produced_qty, 10)
		self.assertEqual(doc.completion_percentage, 25)

	def test_status_follows_docstatus_and_completion(self):
		doc = make_schedule()
		doc.set_status()
		self.assertEqual(doc.status, "Draft")

		doc.docstatus = 1
		for pct, status in ((0, "Submitted"), (40, "In Process"), (100, "Completed")):
			doc.completion_percentage = pct
			doc.set_status()
			self.assertEqual(doc.status, status)
