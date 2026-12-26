"""End-to-end tests: maintenance cycle, category defaults, depreciation trend and CSV import.

Needs a site with ERPNext set up (one Company). Everything is rolled back."""

import os
import tempfile
import unittest
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, add_months, getdate, today

from asset_management_app.asset_management.dashboard.asset_dashboard import get_depreciation_trend
from asset_management_app.asset_management.data_migration.import_existing_assets import run
from asset_management_app.asset_management.doctype.tracked_asset_maintenance.tracked_asset_maintenance import (
	get_maintenance_due,
)


class TestMaintenanceAndImport(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		if not frappe.db.count("Company"):
			raise unittest.SkipTest("Needs a Company")
		cls.category = frappe.get_doc({
			"doctype": "Tracked Asset Category",
			"category_name": "_Test Maintained Category",
			"depreciation_method": "Straight Line",
			"useful_life": 5,
			"enable_maintenance": 1,
			"maintenance_frequency": "Monthly",
		}).insert().name

	def make_asset(self, **kwargs):
		return frappe.get_doc({
			"doctype": "Tracked Asset",
			"asset_name": "_Test Maintained Asset",
			"asset_category": self.category,
			"purchase_date": add_days(today(), -365),
			"purchase_amount": 1000,
			**kwargs,
		}).insert()

	def make_job(self, asset, date, status):
		return frappe.get_doc({
			"doctype": "Tracked Asset Maintenance",
			"asset": asset,
			"maintenance_type": "Preventive",
			"maintenance_date": date,
			"maintenance_status": status,
		}).insert()

	def test_completing_a_job_schedules_the_next_one(self):
		asset = self.make_asset().name
		done_on = add_days(today(), -28)
		job = self.make_job(asset, done_on, "Scheduled")
		job.maintenance_status = "Completed"
		job.save()
		job.save()  # saving again must not add a second job

		self.assertEqual(frappe.db.get_value("Tracked Asset", asset, "last_maintenance_date"), getdate(done_on))
		open_jobs = frappe.get_all(
			"Tracked Asset Maintenance",
			filters={"asset": asset, "maintenance_status": "Scheduled"},
			pluck="maintenance_date",
		)
		self.assertEqual(open_jobs, [getdate(add_months(done_on, 1))])
		self.assertIn(asset, [row.asset for row in get_maintenance_due()])

	def test_older_job_does_not_move_last_maintenance_back(self):
		asset = self.make_asset().name
		self.make_job(asset, add_days(today(), -10), "Completed")
		self.make_job(asset, add_days(today(), -100), "Completed")
		self.assertEqual(
			frappe.db.get_value("Tracked Asset", asset, "last_maintenance_date"), getdate(add_days(today(), -10))
		)

	def test_useful_life_comes_from_the_category(self):
		self.assertEqual(self.make_asset(depreciation_method="Straight Line").useful_life, 5)

	def test_depreciation_trend_grows_month_by_month(self):
		before = [m["depreciation"] for m in get_depreciation_trend()]
		self.make_asset(purchase_date=add_months(today(), -24), purchase_amount=365 * 5)  # 1 per day
		added = [m["depreciation"] - b for m, b in zip(get_depreciation_trend(), before, strict=True)]
		self.assertAlmostEqual(added[0], (getdate(add_months(today(), -12)) - getdate(add_months(today(), -24))).days)
		self.assertEqual(added, sorted(added))
		self.assertLess(added[0], added[-1])

	def test_bad_csv_row_does_not_drop_good_rows(self):
		rows = ["asset_name,asset_category,purchase_date,purchase_amount"]
		rows += [f"_Test Import {i},{self.category},2024-01-01,{'abc' if i == 2 else 100}" for i in range(4)]
		with tempfile.TemporaryDirectory() as folder:
			path = os.path.join(folder, "assets.csv")
			with open(path, "w") as f:
				f.write("\n".join(rows))
			with patch.object(frappe.db, "commit"):  # keep the test inside its transaction
				result = run(path)

		self.assertEqual((result["created"], len(result["errors"])), (3, 1))
		self.assertEqual(frappe.db.count("Tracked Asset", {"asset_name": ["like", "_Test Import%"]}), 3)
