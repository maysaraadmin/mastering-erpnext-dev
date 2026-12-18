"""Daily tasks for production planning"""

import frappe


def update_production_status():
	"""Refresh produced quantities and status of open schedules from their Work Orders"""
	for name in frappe.get_all(
		'Production Schedule',
		filters={'docstatus': 1, 'status': ['in', ['Submitted', 'In Process']]},
		pluck='name',
	):
		frappe.get_doc('Production Schedule', name).update_progress()
