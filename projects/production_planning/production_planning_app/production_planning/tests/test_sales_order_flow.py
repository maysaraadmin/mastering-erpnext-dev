"""End-to-end test: Sales Order -> draft Production Schedule -> Work Order.

Needs a site with ERPNext set up (one Company). Everything is rolled back."""

import unittest

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, today

from production_planning_app.production_planning.doctype.production_schedule.production_schedule import (
	explode_bom,
	get_items_for_production_plan,
	get_sales_orders,
)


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
			"quantity": 10,
			"is_active": 1,
			"is_default": 1,
			"items": [{"item_code": cls.raw, "qty": 20, "rate": 10}],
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

	def make_user(self, *roles, company=None):
		user = frappe.get_doc({
			"doctype": "User",
			"email": f"_test-flow-{frappe.generate_hash(length=6)}@example.com",
			"first_name": "_Test Flow",
			"send_welcome_email": 0,
			"roles": [{"role": role} for role in roles],
		}).insert().name
		if company:
			frappe.get_doc(
				{"doctype": "User Permission", "user": user, "allow": "Company", "for_value": company}
			).insert()
		return user

	def test_raw_materials_follow_the_bom_batch_size(self):
		# The BOM makes 10 from 20, so 5 need 10
		schedule = self.submit_sales_order(self.finished)
		self.assertEqual([(r["item_code"], r["required_qty"]) for r in explode_bom(schedule)], [(self.raw, 10)])

	def test_raw_materials_use_the_bom_of_the_row(self):
		other = frappe.copy_doc(self.bom)
		other.update({"is_default": 0, "quantity": 1})
		other.items[0].qty = 7
		other.insert().submit()
		schedule = frappe.get_doc("Production Schedule", self.submit_sales_order(self.finished))
		schedule.po_items[0].bom_no = other.name
		schedule.save()
		self.assertEqual(explode_bom(schedule.name)[0]["required_qty"], 35)

	def test_manager_cancels_schedule_with_draft_work_order(self):
		schedule = frappe.get_doc("Production Schedule", self.submit_sales_order(self.finished))
		with self.set_user(self.make_user("Manufacturing Manager", "Manufacturing User")):
			schedule.submit()
			work_order = schedule.po_items[0].work_order
			schedule.cancel()
		self.assertEqual(frappe.db.get_value("Production Schedule", schedule.name, "status"), "Cancelled")
		self.assertFalse(frappe.db.exists("Work Order", work_order))

	def test_cancelling_schedule_cancels_submitted_work_order(self):
		schedule = frappe.get_doc("Production Schedule", self.submit_sales_order(self.finished))
		schedule.submit()
		work_order = frappe.get_doc("Work Order", schedule.po_items[0].work_order)
		work_order.wip_warehouse = work_order.fg_warehouse = self.warehouse
		work_order.submit()
		schedule.reload()
		schedule.cancel()
		self.assertEqual(frappe.db.get_value("Work Order", work_order.name, "docstatus"), 2)

	def test_manufacturing_user_sees_only_schedules_of_own_company(self):
		schedule = frappe.get_doc("Production Schedule", self.submit_sales_order(self.finished))
		with self.set_user(self.make_user("Manufacturing User", company=self.company)):
			self.assertIn(schedule.name, frappe.get_list("Production Schedule", pluck="name"))
			self.assertTrue(schedule.has_permission("read"))
			self.assertFalse(schedule.has_permission("write"))
		with self.set_user(self.make_user("Manufacturing User")):  # no company assigned
			self.assertEqual(frappe.get_list("Production Schedule"), [])
			self.assertRaises(frappe.PermissionError, explode_bom, schedule.name)

	def test_sales_order_helpers_respect_user_permissions(self):
		schedule = self.submit_sales_order(self.finished)
		order = frappe.db.get_value("Production Schedule", schedule, "sales_order")
		args = (today(), today(), self.company)
		self.assertIn(order, [o.name for o in get_sales_orders(*args)])
		self.assertEqual(get_items_for_production_plan([order])[0].qty, 5)

		user = self.make_user("Sales User")
		other = frappe.copy_doc(frappe.get_doc("Customer", self.customer))
		other.customer_name = "_Test Flow Other Customer"
		frappe.get_doc({
			"doctype": "User Permission", "user": user, "allow": "Customer", "for_value": other.insert().name
		}).insert()
		with self.set_user(user):
			self.assertNotIn(order, [o.name for o in get_sales_orders(*args)])
			self.assertRaises(frappe.PermissionError, get_items_for_production_plan, [order])
