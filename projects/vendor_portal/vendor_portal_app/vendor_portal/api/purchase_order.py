"""Purchase Order endpoints for vendors"""

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.utils import escape_html, getdate

from vendor_portal_app.vendor_portal.api.vendor import get_current_vendor


def get_vendor_purchase_order(purchase_order):
	"""Load a submitted PO only if it belongs to the calling vendor."""
	vendor = get_current_vendor()
	# Same error for "missing" and "not yours", so PO names cannot be probed.
	if not frappe.db.exists(
		"Purchase Order", {"name": purchase_order, "supplier": vendor.supplier, "docstatus": 1}
	):
		frappe.throw(_("Purchase Order not found"), frappe.PermissionError)
	return frappe.get_doc("Purchase Order", purchase_order)


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=100, seconds=60 * 60)
def get_purchase_order_details(purchase_order):
	doc = get_vendor_purchase_order(purchase_order)
	return {
		"name": doc.name,
		"transaction_date": doc.transaction_date,
		"schedule_date": doc.schedule_date,
		"grand_total": doc.grand_total,
		"currency": doc.currency,
		"status": doc.status,
		"items": [
			{
				"item_code": item.item_code,
				"item_name": item.item_name,
				"qty": item.qty,
				"rate": item.rate,
				"amount": item.amount,
				"received_qty": item.received_qty,
			}
			for item in doc.items
		],
	}


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=100, seconds=60 * 60)
def acknowledge_purchase_order(purchase_order, acknowledgement_date, notes=None):
	"""Record the vendor's acknowledgement as a comment on the PO."""
	doc = get_vendor_purchase_order(purchase_order)
	doc.add_comment(
		"Comment",
		_("Acknowledged by vendor on {0}. Notes: {1}").format(
			getdate(acknowledgement_date), escape_html(notes or "-")
		),
	)
	return {"name": doc.name, "acknowledged": True}
