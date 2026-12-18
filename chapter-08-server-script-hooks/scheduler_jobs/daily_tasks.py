# -*- coding: utf-8 -*-
"""
Daily Scheduled Tasks
Chapter 8: Server Script Hooks & Schedulers
"""

import frappe
from frappe.utils import today, add_days, getdate
from frappe import _

def send_payment_reminders():
	"""Send payment reminders for overdue invoices"""
	overdue_invoices = frappe.get_all('Sales Invoice',
		filters={
			'docstatus': 1,
			'status': 'Overdue',
			'outstanding_amount': ['>', 0]
		},
		fields=['name', 'customer', 'customer_name', 'due_date', 'outstanding_amount']
	)
	
	for invoice in overdue_invoices:
		days_overdue = (getdate(today()) - getdate(invoice.due_date)).days
		
		# Send reminder based on overdue days
		if days_overdue in [1, 7, 14, 30]:
			send_payment_reminder_email(invoice, days_overdue)

def send_payment_reminder_email(invoice, days_overdue):
	"""Send payment reminder email"""
	customer_email = frappe.db.get_value('Customer', invoice.customer, 'email_id')
	
	if customer_email:
		frappe.sendmail(
			recipients=[customer_email],
			subject=_('Payment Reminder: Invoice {0}').format(invoice.name),
			message=_('Dear {0}, invoice {1} was due on {2} ({3} days ago). Outstanding amount: {4}.').format(
				invoice.customer_name,
				invoice.name,
				frappe.format_value(invoice.due_date, {'fieldtype': 'Date'}),
				days_overdue,
				frappe.format_value(invoice.outstanding_amount, {'fieldtype': 'Currency'})
			),
			reference_doctype='Sales Invoice',
			reference_name=invoice.name
		)

def check_low_stock_items():
	"""Check for low stock items and send alerts"""
	# Reorder levels are set per warehouse in the Item's "Item Reorder" child table
	low_stock_items = frappe.db.sql("""
		SELECT
			item.name,
			item.item_name,
			bin.actual_qty,
			reorder.warehouse_reorder_level,
			bin.warehouse
		FROM `tabItem` item
		JOIN `tabItem Reorder` reorder ON reorder.parent = item.name
		JOIN `tabBin` bin ON bin.item_code = item.name AND bin.warehouse = reorder.warehouse
		WHERE bin.actual_qty <= reorder.warehouse_reorder_level
		AND item.is_stock_item = 1
		AND item.disabled = 0
	""", as_dict=True)
	
	if low_stock_items:
		send_low_stock_alert(low_stock_items)

def send_low_stock_alert(items):
	"""Send low stock alert to inventory managers"""
	# Roles are stored in the 'Has Role' DocType, not directly on User.
	inventory_managers = frappe.db.get_all(
		'Has Role',
		filters={'role': 'Stock Manager', 'parenttype': 'User'},
		pluck='parent'
	)
	
	# Filter to enabled users only and get their emails
	if inventory_managers:
		emails = frappe.db.get_all(
			'User',
			filters={'name': ['in', inventory_managers], 'enabled': 1},
			pluck='email'
		)
		
		if emails:
			frappe.sendmail(
				recipients=emails,
				subject=_('Low Stock Alert: {0} items').format(len(items)),
				message='<br>'.join(
					_('{0} ({1}): {2} in {3}, reorder level {4}').format(
						i.name, i.item_name, i.actual_qty, i.warehouse, i.warehouse_reorder_level
					) for i in items
				)
			)

def cleanup_old_logs():
	"""Clean up old log entries"""
	# Delete error logs older than 90 days
	old_date = add_days(today(), -90)
	
	frappe.db.delete('Error Log', {
		'creation': ['<', old_date]
	})
	
	# Delete activity logs older than 180 days
	old_date = add_days(today(), -180)
	
	frappe.db.delete('Activity Log', {
		'creation': ['<', old_date]
	})
	
	frappe.db.commit()
