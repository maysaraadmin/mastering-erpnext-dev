"""End-to-end test: Sales Order -> draft Production Schedule -> Work Order.

Needs a site with ERPNext set up (one Company). Everything is rolled back."""

import unittest

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, today


class TestSalesOrderFlow(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.company = frappe.db.get_value("Company", {}, "name")
		if not cls.company:
			raise unittest.SkipTest("Needs a Company")
		cls.warehouse = frappe.db.get_value("Warehouse", {"company": cls.company, "is_group": 0}, "name")
		cls.finished, cls.raw = (
			frappe.get_doc({
				"doctype": "Item",
				"item_code": code,
				"item_group": frappe.db.get_value("Item Group", {"is_group": 0}, "name"),
				"stock_uom": "Nos",
				"is_stock_item": 1,
				"valuation_rate": 10,
			}).insert().name
			for code in ("_Test Flow FG", "_Test Flow RM")
		)
		cls.bom = frappe.get_doc({
			"doctype": "BOM",
			"item": cls.finished,
			"company": cls.company,
			"quantity": 1,
			"is_active": 1,
			"is_default": 1,
			"items": [{"item_code": cls.raw, "qty": 2, "rate": 10}],
		}).insert()
		cls.bom.submit()
		cls.customer = frappe.get_doc({
			"doctype": "Customer",
			"customer_name": "_Test Flow Customer",
			"customer_group": frappe.db.get_value("Customer Group", {"is_group": 0}, "name"),
			"territory": frappe.db.get_value("Territory", {"is_group": 0}, "name"),
		}).insert().name

	def submit_sales_order(self, item_code):
		order = frappe.get_doc({
			"doctype": "Sales Order",
			"customer": self.customer,
			"company": self.company,
			"delivery_date": add_days(today(), 7),
			"items": [{"item_code": item_code, "qty": 5, "rate": 100, "warehouse": self.warehouse}],
		}).insert()
		order.submit()
		return frappe.db.get_value("Production Schedule", {"sales_order": order.name}, "name")

	def test_sales_order_creates_draft_schedule(self):
		schedule = frappe.get_doc("Production Schedule", self.submit_sales_order(self.finished))
		self.assertEqual(schedule.docstatus, 0)
		self.assertEqual(schedule.po_items[0].planned_qty, 5)
		self.assertEqual(schedule.po_items[0].bom_no, self.bom.name)

	def test_item_without_bom_creates_no_schedule(self):
		self.assertIsNone(self.submit_sales_order(self.raw))

	def test_submitting_schedule_creates_linked_work_order(self):
		schedule = frappe.get_doc("Production Schedule", self.submit_sales_order(self.finished))
		schedule.submit()
		schedule.reload()
		self.assertEqual(schedule.status, "Submitted")

		work_order = frappe.get_doc("Work Order", schedule.po_items[0].work_order)
		self.assertEqual(
			(work_order.production_item, work_order.qty, work_order.company, work_order.docstatus),
			(self.finished, 5, self.company, 0),
		)
