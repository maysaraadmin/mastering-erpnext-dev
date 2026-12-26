# -*- coding: utf-8 -*-
"""
Document Event Hooks Examples
Chapter 8: Server Script Hooks & Schedulers
"""

import frappe
from frappe import _

def validate_sales_order(doc, method):
	"""Validate sales order before saving (doc_events: validate)"""
	# Check credit limit
	if doc.customer and doc.grand_total:
		check_customer_credit_limit(doc)
	
	# Validate delivery date
	if doc.delivery_date and doc.transaction_date:
		from frappe.utils import getdate
		if getdate(doc.delivery_date) < getdate(doc.transaction_date):
			frappe.throw(_("Delivery date cannot be before transaction date"))

def check_customer_credit_limit(doc):
	"""Check if customer has exceeded credit limit"""
	# Credit limits are stored per company in the Customer's
	# "Customer Credit Limit" child table; ERPNext provides the lookup.
	from erpnext.selling.doctype.customer.customer import get_credit_limit

	credit_limit = get_credit_limit(doc.customer, doc.company)

	if credit_limit:
		outstanding = get_customer_outstanding(doc.customer)

		if outstanding + doc.grand_total > credit_limit:
			frappe.msgprint(
				_("Warning: This order will exceed customer's credit limit"),
				indicator='orange',
				alert=True
			)

def get_customer_outstanding(customer):
	"""Get customer outstanding amount"""
	outstanding = frappe.db.sql("""
		SELECT SUM(outstanding_amount)
		FROM `tabSales Invoice`
		WHERE customer = %s AND docstatus = 1
	""", customer)
	
	return outstanding[0][0] if outstanding and outstanding[0][0] else 0

def on_sales_order_submit(doc, method):
	"""Actions after sales order is submitted"""
	# Send notification to warehouse
	send_warehouse_notification(doc)
	
	# Create activity log
	create_activity_log(doc)

def send_warehouse_notification(doc):
	"""Send notification to the stock team"""
	from frappe.utils.user import get_users_with_role

	stock_managers = get_users_with_role('Stock Manager')

	if stock_managers:
		frappe.sendmail(
			recipients=stock_managers,
			subject=_('New Sales Order: {0}').format(doc.name),
			message=_('A new sales order has been created. Please prepare items for delivery.'),
			reference_doctype=doc.doctype,
			reference_name=doc.name
		)

def create_activity_log(doc):
	"""Create activity log entry"""
	activity = frappe.get_doc({
		'doctype': 'Activity Log',
		'subject': _('Sales Order {0} submitted').format(doc.name),
		'content': _('Sales Order for customer {0} with value {1}').format(
			doc.customer_name, doc.grand_total
		),
		'reference_doctype': doc.doctype,
		'reference_name': doc.name,
		'user': frappe.session.user
	})
	activity.insert(ignore_permissions=True)

def on_payment_entry_submit(doc, method):
	"""Actions after payment entry is submitted"""
	# Send payment confirmation
	if doc.party_type == 'Customer' and doc.party:
		send_payment_confirmation(doc)

def send_payment_confirmation(doc):
	"""Send payment confirmation email"""
	customer_email = frappe.db.get_value('Customer', doc.party, 'email_id')
	
	if customer_email:
		frappe.sendmail(
			recipients=[customer_email],
			subject=_('Payment Received - {0}').format(doc.name),
			message=_('We have received your payment of {0}. Thank you!').format(
				frappe.format_value(doc.paid_amount, {'fieldtype': 'Currency'})
			),
			reference_doctype=doc.doctype,
			reference_name=doc.name
		)


# ─────────────────────────────────────────────────────────────────────────────
# on_trash / after_delete hooks
# ─────────────────────────────────────────────────────────────────────────────

def on_sales_order_trash(doc, method):
	"""
	Called just before a document is permanently deleted (after cancel).
	Use this to clean up related records or log the deletion.
	Note: doc.name is still available here.
	"""
	# Frappe already keeps the full document in Deleted Document. This adds a line to the
	# activity feed; its reference fields are cleared after the deletion, so the subject
	# must name the document.
	frappe.get_doc({
		'doctype': 'Activity Log',
		'subject': _('Sales Order {0} deleted').format(doc.name),
		'content': _('Deleted by {0}').format(frappe.session.user),
		'reference_doctype': doc.doctype,
		'reference_name': doc.name,
		'user': frappe.session.user
	}).insert(ignore_permissions=True)


def after_sales_order_delete(doc, method):
	"""
	Called after the document has been deleted from the database.
	doc.name is still accessible but the record no longer exists in DB.
	Use this for post-deletion side effects (e.g. clearing caches).
	"""
	# frappe.cache() works on both v14 and v15
	frappe.cache().delete_key(f"sales_order_summary_{doc.name}")


# Register these in hooks.py:
# doc_events = {
#     "Sales Order": {
#         "validate": "your_app.events.validate_sales_order",
#         "on_submit": "your_app.events.on_sales_order_submit",
#         "on_trash": "your_app.events.on_sales_order_trash",
#         "after_delete": "your_app.events.after_sales_order_delete",
#     }
# }


# ─────────────────────────────────────────────────────────────────────────────
# frappe.flags.in_import — Skip validation during data import
# ─────────────────────────────────────────────────────────────────────────────

def validate_sales_order_strict(doc, method):
	"""
	Validation hook that is intentionally skipped during data import.

	When importing data via the Data Import tool,
	frappe.flags.in_import is set to True. Use this flag to bypass
	expensive or context-sensitive validations that would otherwise
	block a clean import.
	"""
	# Skip heavy validation during bulk data import
	if frappe.flags.in_import:
		return

	# Normal validation logic below
	if doc.customer and doc.grand_total:
		check_customer_credit_limit(doc)

	if doc.delivery_date and doc.transaction_date:
		from frappe.utils import getdate
		if getdate(doc.delivery_date) < getdate(doc.transaction_date):
			frappe.throw(_("Delivery date cannot be before transaction date"))
