"""Tests for the Production Schedule DocType of the Production Planning project.

Copy this file next to the controller:

    production_planning_app/production_planning/doctype/production_schedule/test_production_schedule.py

    bench --site dev.local run-tests --doctype "Production Schedule"

Nothing is written to the database: the controller tests call `validate()` on
an unsaved document, and the `explode_bom` tests replace `frappe` inside the
controller module with a mock, so no Item or BOM records are needed.
"""

from types import SimpleNamespace
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from production_planning_app.production_planning.doctype.production_schedule.production_schedule import (
    explode_bom,
)

MODULE = "production_planning_app.production_planning.doctype.production_schedule.production_schedule"


def make_schedule(**kwargs):
    """An unsaved Production Schedule with two rows (planned 40, produced 10)."""
    values = {
        "doctype": "Production Schedule",
        "po_items": [
            {"item_code": "_Test FG A", "planned_qty": 10, "produced_qty": 4},
            {"item_code": "_Test FG B", "planned_qty": 30, "produced_qty": 6},
        ],
    }
    values.update(kwargs)
    return frappe.get_doc(values)


class TestProductionSchedule(FrappeTestCase):
    def test_totals_and_completion(self):
        doc = make_schedule()
        doc.validate()
        self.assertEqual(doc.total_planned_qty, 40)
        self.assertEqual(doc.total_produced_qty, 10)
        self.assertEqual(doc.completion_percentage, 25)
        self.assertEqual(doc.status, "Draft")

    def test_to_date_before_from_date_is_rejected(self):
        doc = make_schedule(from_date="2024-02-01", to_date="2024-01-01")
        with self.assertRaises(frappe.ValidationError):
            doc.validate()

    def test_status_follows_completion_once_submitted(self):
        expected = {0: "Submitted", 5: "In Process", 10: "Completed"}
        for produced, status in expected.items():
            with self.subTest(produced=produced):
                doc = make_schedule(
                    po_items=[{"item_code": "_Test FG A", "planned_qty": 10, "produced_qty": produced}]
                )
                doc.docstatus = 1
                doc.validate()
                self.assertEqual(doc.status, status)


class TestExplodeBom(FrappeTestCase):
    def explode(self, po_items, boms=(), bom_items=()):
        """Run explode_bom against canned query results; return (result, mock)."""
        with patch(f"{MODULE}.frappe") as mock_frappe:
            mock_frappe.get_doc.return_value = SimpleNamespace(
                po_items=po_items, check_permission=lambda ptype: None
            )
            mock_frappe.db.sql.side_effect = [list(boms), list(bom_items)]
            return explode_bom("MFG-PP-TEST"), mock_frappe

    def test_quantities_are_summed_across_finished_goods(self):
        row = frappe._dict
        result, mock_frappe = self.explode(
            po_items=[
                row(item_code="FG-A", planned_qty=2),
                row(item_code="FG-B", planned_qty=3),
            ],
            boms=[
                row(bom_name="BOM-A", item_code="FG-A"),
                row(bom_name="BOM-B", item_code="FG-B"),
            ],
            bom_items=[
                row(bom_name="BOM-A", item_code="RM-1", item_name="Steel", qty=5, uom="Kg", stock_uom="Kg"),
                row(bom_name="BOM-B", item_code="RM-1", item_name="Steel", qty=1, uom="Kg", stock_uom="Kg"),
                row(bom_name="BOM-B", item_code="RM-2", item_name="Paint", qty=4, uom="Litre", stock_uom="Litre"),
            ],
        )
        required = {r["item_code"]: r["required_qty"] for r in result}
        self.assertEqual(required, {"RM-1": 5 * 2 + 1 * 3, "RM-2": 4 * 3})
        # Guard against an N+1 regression: two queries however many rows there are.
        self.assertEqual(mock_frappe.db.sql.call_count, 2)

    def test_items_without_a_default_bom_are_skipped(self):
        result, mock_frappe = self.explode(
            po_items=[frappe._dict(item_code="FG-A", planned_qty=2)]
        )
        self.assertEqual(result, [])
        self.assertEqual(mock_frappe.db.sql.call_count, 1)

    def test_empty_schedule_runs_no_query(self):
        result, mock_frappe = self.explode(po_items=[])
        self.assertEqual(result, [])
        mock_frappe.db.sql.assert_not_called()
