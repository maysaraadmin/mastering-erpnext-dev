"""Tests for the Tracked Asset DocType of the Asset Management project.

Copy this file next to the controller so that `bench run-tests` discovers it:

    asset_management_app/asset_management/doctype/tracked_asset/test_tracked_asset.py

    bench --site dev.local set-config allow_tests true
    bench --site dev.local run-tests --doctype "Tracked Asset"

The site needs ERPNext installed with at least one Company (the controller
defaults `company` from it). Everything created here is rolled back when the
class finishes.
"""

import unittest

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, today

from asset_management_app.asset_management.doctype.tracked_asset.tracked_asset import (
    get_asset_utilization,
    get_available_assets,
)
from asset_management_app.asset_management.report.asset_utilization_report.asset_utilization_report import (
    execute,
)

CATEGORY = "_Test Tracked Category"


def make_asset(do_not_save=False, **kwargs):
    """Factory: a valid Tracked Asset bought one year ago; override any field."""
    values = {
        "doctype": "Tracked Asset",
        "asset_name": "_Test Laptop",
        "asset_category": CATEGORY,
        "status": "Available",
        "purchase_date": add_days(today(), -365),
        "purchase_amount": 1000,
        "depreciation_method": "Straight Line",
        "useful_life": 5,
    }
    values.update(kwargs)
    doc = frappe.get_doc(values)
    if not do_not_save:
        doc.insert()
    return doc


class TestTrackedAsset(FrappeTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()  # commits, then registers the class-level rollback
        if not frappe.db.count("Company"):
            raise unittest.SkipTest("Tracked Asset tests need a Company")
        if not frappe.db.exists("Tracked Asset Category", CATEGORY):
            frappe.get_doc(
                {"doctype": "Tracked Asset Category", "category_name": CATEGORY}
            ).insert()

    # --- naming and defaults -------------------------------------------------

    def test_name_and_asset_id_are_generated(self):
        asset = make_asset()
        self.assertTrue(asset.name.startswith("ASSET-GEN-"))
        self.assertEqual(len(asset.asset_id), 8)
        self.assertTrue(asset.company)

    def test_category_asset_count_is_updated(self):
        make_asset()
        self.assertGreaterEqual(
            frappe.db.get_value("Tracked Asset Category", CATEGORY, "total_assets"), 1
        )

    # --- depreciation --------------------------------------------------------

    def test_straight_line_depreciation_after_one_year(self):
        asset = make_asset(salvage_value=100)
        # (1000 - 100) / 5 years = 180 per year
        self.assertAlmostEqual(asset.accumulated_depreciation, 180, places=2)
        self.assertAlmostEqual(asset.current_value, 820, places=2)

    def test_written_down_value_depreciation_after_one_year(self):
        asset = make_asset(depreciation_method="Written Down Value", depreciation_rate=20)
        # 1000 * (1 - 0.20) ** 1 = 800
        self.assertAlmostEqual(asset.accumulated_depreciation, 200, places=2)
        self.assertAlmostEqual(asset.current_value, 800, places=2)

    def test_depreciation_stops_at_salvage_value(self):
        asset = make_asset(purchase_date=add_days(today(), -3650), salvage_value=100)
        self.assertAlmostEqual(asset.accumulated_depreciation, 900, places=2)
        self.assertAlmostEqual(asset.current_value, 100, places=2)

    # --- validation ----------------------------------------------------------

    def test_validation_errors(self):
        invalid = {
            "future purchase date": {"purchase_date": add_days(today(), 1)},
            "negative amount": {"purchase_amount": -1},
            "salvage above cost": {"salvage_value": 2000},
            "zero useful life": {"useful_life": 0},
        }
        for label, values in invalid.items():
            with self.subTest(label):
                with self.assertRaises(frappe.ValidationError):
                    make_asset(**values)

    def test_duplicate_serial_number_is_rejected(self):
        make_asset(serial_number="_TEST-SN-001")
        with self.assertRaises(frappe.ValidationError):
            make_asset(serial_number="_TEST-SN-001")

    def test_scrapped_is_a_terminal_status(self):
        asset = make_asset()
        asset.status = "Scrapped"
        asset.save()
        asset.status = "Available"
        with self.assertRaises(frappe.ValidationError):
            asset.save()

    def test_asset_in_use_cannot_be_deleted(self):
        asset = make_asset(status="In Use")
        with self.assertRaises(frappe.ValidationError):
            frappe.delete_doc("Tracked Asset", asset.name)

    # --- whitelisted methods and report --------------------------------------

    def test_get_available_assets_lists_only_available(self):
        available = make_asset()
        scrapped = make_asset(status="Scrapped")
        names = [row.name for row in get_available_assets(asset_category=CATEGORY)]
        self.assertIn(available.name, names)
        self.assertNotIn(scrapped.name, names)

    def test_get_available_assets_checks_permission(self):
        with self.set_user("Guest"):
            with self.assertRaises(frappe.PermissionError):
                get_available_assets()

    def test_utilization_is_zero_without_assignments(self):
        asset = make_asset()
        result = get_asset_utilization(asset.name, "2024-01-01", "2024-01-10")
        self.assertEqual(result["total_days"], 10)
        self.assertEqual(result["utilized_days"], 0)
        self.assertEqual(result["utilization_percentage"], 0)

    def test_utilization_report_rows_match_columns(self):
        asset = make_asset()
        columns, data = execute(
            frappe._dict(from_date="2024-01-01", to_date="2024-01-31", asset_category=CATEGORY)
        )
        row = next(r for r in data if r["asset"] == asset.name)
        for column in columns:
            self.assertIn(column["fieldname"], row)
        self.assertEqual(row["total_days"], 31)
        self.assertEqual(row["assigned_days"], 0)
