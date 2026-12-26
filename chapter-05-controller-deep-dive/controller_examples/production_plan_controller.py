"""
Production Schedule Controller Example
Chapter 5: The Controller - Document Class Deep Dive

A controller with cross-document logic for a submittable custom DocType,
for Frappe/ERPNext v15.

The DocType is called "Production Schedule" (not "Production Plan") because
ERPNext already ships a "Production Plan" DocType. The fields used here are the
ones defined in projects/production_planning/:

- Production Schedule       company, from_date, to_date, sales_order, status,
                            total_planned_qty, po_items (Table)
- Production Schedule Item  item_code, bom_no, planned_qty, work_order

ERPNext DocTypes used: Item, BOM, BOM Item, Bin, Sales Order, Work Order.

Patterns shown: validation of dates and child rows, totals computed in
validate(), a BOM explosion with two queries instead of one per row,
creating linked documents in on_submit() and cancelling them in on_cancel().
"""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, getdate

MAX_PLANNING_DAYS = 90


class ProductionSchedule(Document):
    def validate(self):
        """Runs on every save and on submit."""
        self.validate_dates()
        self.validate_sales_order()
        self.validate_items()
        self.calculate_totals()
        self.warn_about_material_shortages()

    def validate_dates(self):
        if not (self.from_date and self.to_date):
            frappe.throw(_("From Date and To Date are required"))

        if getdate(self.from_date) > getdate(self.to_date):
            frappe.throw(_("From Date cannot be after To Date"))

        planning_days = (getdate(self.to_date) - getdate(self.from_date)).days
        if planning_days > MAX_PLANNING_DAYS:
            frappe.throw(_("Planning period cannot exceed {0} days").format(MAX_PLANNING_DAYS))

    def validate_sales_order(self):
        # Frappe has already checked that the linked Sales Order exists
        if self.sales_order and frappe.db.get_value("Sales Order", self.sales_order, "docstatus") != 1:
            frappe.throw(_("Sales Order {0} must be submitted").format(self.sales_order))

    def validate_items(self):
        if not self.po_items:
            frappe.throw(_("At least one item is required"))

        for row in self.po_items:
            if flt(row.planned_qty) <= 0:
                frappe.throw(_("Row {0}: Planned Qty must be greater than zero").format(row.idx))

            if not row.bom_no:
                row.bom_no = frappe.db.get_value(
                    "BOM", {"item": row.item_code, "is_active": 1, "is_default": 1, "docstatus": 1}
                )
            if not row.bom_no:
                frappe.throw(_("Row {0}: no active default BOM found for item {1}").format(row.idx, row.item_code))

    def calculate_totals(self):
        self.total_planned_qty = sum(flt(row.planned_qty) for row in self.po_items)

    # ------------------------------------------------------------------
    # BOM explosion without N+1 queries
    # ------------------------------------------------------------------

    def get_material_requirements(self):
        """Return {item_code: {"required_qty", "projected_qty", "shortage_qty"}}.

        Two queries in total, however many rows the schedule has:
        one for all BOM items, one for all stock levels.
        """
        planned_qty_by_bom = {}
        for row in self.po_items:
            planned_qty_by_bom[row.bom_no] = planned_qty_by_bom.get(row.bom_no, 0) + flt(row.planned_qty)

        if not planned_qty_by_bom:
            return {}

        # Query 1: the raw materials of every BOM in the schedule.
        # BOM Item.stock_qty is the quantity needed for BOM.quantity finished units.
        bom_quantity = dict(
            frappe.get_all(
                "BOM", filters={"name": ["in", list(planned_qty_by_bom)]}, fields=["name", "quantity"], as_list=True
            )
        )
        bom_items = frappe.get_all(
            "BOM Item",
            filters={"parent": ["in", list(planned_qty_by_bom)], "parenttype": "BOM"},
            fields=["parent", "item_code", "stock_qty"],
        )

        requirements = {}
        for bom_item in bom_items:
            per_unit = flt(bom_item.stock_qty) / (flt(bom_quantity.get(bom_item.parent)) or 1)
            entry = requirements.setdefault(bom_item.item_code, {"required_qty": 0.0})
            entry["required_qty"] += per_unit * planned_qty_by_bom[bom_item.parent]

        if not requirements:
            return {}

        # Query 2: projected stock of all raw materials, summed over warehouses
        projected = dict(
            frappe.get_all(
                "Bin",
                filters={"item_code": ["in", list(requirements)]},
                fields=["item_code", "sum(projected_qty)"],
                group_by="item_code",
                as_list=True,
            )
        )

        for item_code, entry in requirements.items():
            entry["projected_qty"] = flt(projected.get(item_code))
            entry["shortage_qty"] = max(0.0, entry["required_qty"] - entry["projected_qty"])

        return requirements

    def warn_about_material_shortages(self):
        # The values are dicts: use entry["shortage_qty"], not entry.shortage_qty
        shortages = [
            _("{0}: short by {1}").format(item_code, frappe.format_value(entry["shortage_qty"], {"fieldtype": "Float"}))
            for item_code, entry in self.get_material_requirements().items()
            if entry["shortage_qty"] > 0
        ]
        if shortages:
            frappe.msgprint("<br>".join(shortages), title=_("Material Shortage"), indicator="orange")

    # ------------------------------------------------------------------
    # Submit / cancel
    # ------------------------------------------------------------------

    def on_submit(self):
        """Runs after docstatus has become 1."""
        self.create_work_orders()
        self.db_set("status", "Submitted")

    def create_work_orders(self):
        """Create one draft Work Order per row for the planner to review and submit."""
        for row in self.po_items:
            if row.work_order:
                continue

            work_order = frappe.get_doc(
                {
                    "doctype": "Work Order",
                    "company": self.company,
                    "production_item": row.item_code,
                    "bom_no": row.bom_no,
                    "qty": row.planned_qty,
                    "planned_start_date": self.from_date,
                    "sales_order": self.sales_order,
                }
            )
            # insert() checks the current user's permission to create Work Orders
            work_order.insert()

            # The schedule's own row has already been written at this point, so
            # assigning row.work_order would not be saved. db_set writes the
            # column directly (and updates the in-memory row).
            row.db_set("work_order", work_order.name)

    def on_cancel(self):
        """Runs after docstatus has become 2."""
        for row in self.po_items:
            if not row.work_order:
                continue

            work_order = frappe.get_doc("Work Order", row.work_order)
            # Unlink first: Frappe refuses to delete a document that is still linked
            row.db_set("work_order", None)
            if work_order.docstatus == 1:
                work_order.cancel()
            elif work_order.docstatus == 0:
                work_order.delete()

        self.db_set("status", "Cancelled")
