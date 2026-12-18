"""End-to-end test: assigning a Tracked Asset and cancelling the assignment.

Needs a site with ERPNext set up (one Company). Everything is rolled back."""

import unittest

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import today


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
			"purchase_date": today(),
			"purchase_amount": 5000,
		}).insert()
		self.asset.submit()

	def assign(self):
		return frappe.get_doc({
			"doctype": "Asset Assignment",
			"asset": self.asset.name,
			"employee": self.employee.name,
			"from_date": today(),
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
