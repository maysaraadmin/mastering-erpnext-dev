"""
Vendor Portal REST API

Vendors authenticate with Frappe's built-in API keys: each Vendor record is linked
to a User, and that user's key pair (User > Settings > API Access) is sent as

    Authorization: token <api_key>:<api_secret>

Frappe resolves the header to frappe.session.user before these functions run, so
there is no custom token store to maintain.
"""

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit

PO_STATUSES = ("To Receive and Bill", "To Bill", "To Receive", "Completed", "Closed")


def get_current_vendor():
	"""Return the active Vendor linked to the calling user, or refuse."""
	vendor = frappe.db.get_value(
		"Vendor",
		{"user": frappe.session.user, "status": "Active"},
		["name", "supplier"],
		as_dict=True,
	)
	if not vendor:
		frappe.throw(_("No active vendor is linked to this user"), frappe.PermissionError)
	return vendor


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=100, seconds=60 * 60)
def get_purchase_orders(status=None):
	"""Submitted purchase orders of the calling vendor, newest first (max 100)."""
	vendor = get_current_vendor()

	filters = {"supplier": vendor.supplier, "docstatus": 1}
	if status:
		if status not in PO_STATUSES:
			frappe.throw(_("Invalid status value"))
		filters["status"] = status

	# get_all skips role permissions on purpose: the supplier filter above is the access rule.
	return frappe.get_all(
		"Purchase Order",
		filters=filters,
		fields=["name", "transaction_date", "schedule_date", "grand_total", "currency", "status"],
		order_by="transaction_date desc",
		limit=100,
	)
