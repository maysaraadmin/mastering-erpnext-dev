"""Sales Order hook for Production Planning"""

import frappe


def create_production_plan_from_sales_order(doc, method=None):
	"""
	Hook: called on Sales Order on_submit.
	Creates a draft Production Schedule for the items that have a default BOM.
	A failure here is logged and must not block the Sales Order.
	"""
	try:
		plan = frappe.get_doc({
			"doctype": "Production Schedule",
			"company": doc.company,
			"posting_date": doc.transaction_date,
			"sales_order": doc.name,
		})

		for item in doc.items:
			bom = frappe.db.get_value(
				"BOM", {"item": item.item_code, "is_active": 1, "is_default": 1}, "name"
			)
			if bom:
				plan.append("po_items", {
					"item_code": item.item_code,
					"bom_no": bom,
					"planned_qty": item.stock_qty,
					"uom": item.stock_uom,
				})

		if plan.po_items:
			# The salesperson submitting the order need not hold a manufacturing role.
			plan.insert(ignore_permissions=True)
	except Exception:
		frappe.log_error(title=f"Production Schedule not created for {doc.name}")
