"""End-to-end test: assigning a Tracked Asset and cancelling the assignment.

Needs a site with ERPNext set up (one Company). Everything is rolled back."""

import unittest

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, today

from asset_management_app.asset_management.doctype.asset_assignment.asset_assignment import get_employee_assets
from asset_management_app.asset_management.doctype.tracked_asset.tracked_asset import get_asset_utilization
from asset_management_app.tasks.daily import release_returned_assets


class TestAssignmentFlow(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.company = frappe.db.get_value("Company", {}, "name")
		if not cls.company:
			raise unittest.SkipTest("Needs a Company")
		cls.category = frappe.get_doc(
			{"doctype": "Tracked Asset Category", "category_name": "_Test Flow Category"}
		).insert()
		cls.employee = frappe.get_doc({
			"doctype": "Employee",
			"first_name": "_Test Flow Employee",
			"gender": frappe.db.get_value("Gender", {}, "name"),
			"date_of_birth": "1990-01-01",
			"date_of_joining": "2020-01-01",
			"company": cls.company,
		}).insert()

	def setUp(self):
		self.asset = frappe.get_doc({
			"doctype": "Tracked Asset",
			"asset_name": "_Test Flow Laptop",
			"asset_category": self.category.name,
			"company": self.company,
			"purchase_date": add_days(today(), -30),
			"purchase_amount": 5000,
		}).insert()
		self.asset.submit()

	def assign(self, from_date=None, to_date=None):
		return frappe.get_doc({
			"doctype": "Asset Assignment",
			"asset": self.asset.name,
			"employee": self.employee.name,
			"from_date": from_date or today(),
			"to_date": to_date,
		}).insert()

	def asset_state(self):
		return frappe.db.get_value("Tracked Asset", self.asset.name, ["status", "custodian"])

	def test_submit_marks_asset_in_use(self):
		self.assign().submit()
		self.assertEqual(self.asset_state(), ("In Use", self.employee.name))

	def test_asset_in_use_cannot_be_assigned_again(self):
		self.assign().submit()
		self.assertRaises(frappe.ValidationError, self.assign)

	def test_cancel_makes_asset_available(self):
		assignment = self.assign()
		assignment.submit()
		assignment.cancel()
		self.assertEqual(self.asset_state(), ("Available", None))

	def test_past_to_date_returns_the_asset(self):
		assignment = self.assign(from_date=add_days(today(), -5))
		assignment.submit()
		assignment.to_date = add_days(today(), -1)
		assignment.save()
		self.assertEqual(self.asset_state(), ("Available", None))
		self.assign().submit()  # and it can be assigned again
		self.assertEqual(self.asset_state(), ("In Use", self.employee.name))

	def test_to_date_cannot_be_extended_over_another_assignment(self):
		first = self.assign(from_date=add_days(today(), -5), to_date=add_days(today(), -1))
		first.submit()
		self.assign().submit()
		first.to_date = today()
		self.assertRaises(frappe.ValidationError, first.save)

	def test_daily_task_releases_assets_whose_assignment_ended(self):
		assignment = self.assign()
		assignment.submit()
		release_returned_assets()
		self.assertEqual(self.asset_state()[0], "In Use")

		# As if days had passed since submitting
		assignment.db_set({"from_date": add_days(today(), -5), "to_date": add_days(today(), -1)})
		release_returned_assets()
		self.assertEqual(self.asset_state(), ("Available", None))

	def test_cancelling_an_old_assignment_keeps_the_current_one(self):
		old = self.assign(from_date=add_days(today(), -5), to_date=add_days(today(), -1))
		old.submit()
		self.assign().submit()
		old.cancel()
		self.assertEqual(self.asset_state(), ("In Use", self.employee.name))

	def test_status_can_change_after_submit_but_only_as_allowed(self):
		self.asset.status = "Under Maintenance"
		self.asset.save()
		self.asset.status = "In Stock"
		self.asset.save()
		self.asset.status = "Scrapped"
		self.asset.save()
		self.asset.status = "Available"
		self.assertRaises(frappe.ValidationError, self.asset.save)

	def test_scrapped_asset_cannot_be_assigned_from_an_older_draft(self):
		draft = self.assign()
		self.asset.status = "Scrapped"
		self.asset.save()
		self.assertRaises(frappe.ValidationError, draft.submit)
		self.assertEqual(self.asset_state()[0], "Scrapped")

	def test_open_ended_assignment_is_reported_and_drafts_are_not(self):
		draft = self.assign()
		self.assertEqual(get_asset_utilization(self.asset.name, today(), today())["utilized_days"], 0)
		draft.submit()
		self.assertEqual(get_asset_utilization(self.asset.name, today(), today())["utilized_days"], 1)
		self.assertIn(self.asset.name, [a.asset for a in get_employee_assets(self.employee.name)])
