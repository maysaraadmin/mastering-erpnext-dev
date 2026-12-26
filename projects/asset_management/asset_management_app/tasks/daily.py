# -*- coding: utf-8 -*-
"""
Daily scheduled tasks for Asset Management
"""

import frappe
from frappe.utils import today, add_days, getdate

from asset_management_app.asset_management.doctype.asset_assignment.asset_assignment import (
	update_asset_from_assignments,
)

def check_maintenance_due():
	"""Check for assets with maintenance due and send notifications"""
	from frappe.utils import add_days
	
	# Get assets with maintenance due in next 7 days
	maintenance_due = frappe.db.sql("""
		SELECT 
			am.name,
			am.asset,
			a.asset_name,
			am.maintenance_date,
			am.maintenance_type
		FROM `tabTracked Asset Maintenance` am
		INNER JOIN `tabTracked Asset` a ON a.name = am.asset
		WHERE am.maintenance_date <= %s
		AND am.maintenance_date >= %s
		AND am.maintenance_status IN ('Scheduled', 'In Progress')
	""", (add_days(today(), 7), today()), as_dict=1)
	
	if maintenance_due:
		# Send notification to Asset Managers
		users = frappe.get_all('Has Role', 
			filters={'role': 'Asset Manager', 'parenttype': 'User'},
			fields=['parent']
		)
		
		for user in users:
			frappe.sendmail(
				recipients=[user.parent],
				subject='Asset Maintenance Due',
				message=get_maintenance_notification_html(maintenance_due)
			)

def release_returned_assets():
	"""Make assets available again once their assignment has ended"""
	assets = frappe.db.sql_list("""
		SELECT DISTINCT a.name
		FROM `tabTracked Asset` a
		INNER JOIN `tabAsset Assignment` aa ON aa.asset = a.name AND aa.employee = a.custodian
		WHERE a.status = 'In Use'
		AND aa.docstatus = 1
		AND aa.to_date < %s
	""", today())

	for asset in assets:
		update_asset_from_assignments(asset)

def update_asset_values():
	"""Update current values for all assets based on depreciation"""
	assets = frappe.get_all('Tracked Asset',
		filters={'docstatus': 1},
		fields=['name']
	)
	
	for asset in assets:
		doc = frappe.get_doc('Tracked Asset', asset.name)
		doc._compute_depreciation()
		doc._compute_current_value()
		doc.db_update()
	
	frappe.db.commit()

def get_maintenance_notification_html(maintenance_list):
	"""Generate HTML for maintenance notification"""
	html = """
	<h3>Assets Requiring Maintenance</h3>
	<table border="1" cellpadding="5" cellspacing="0">
		<tr>
			<th>Asset</th>
			<th>Asset Name</th>
			<th>Maintenance Type</th>
			<th>Due Date</th>
		</tr>
	"""
	
	for item in maintenance_list:
		html += f"""
		<tr>
			<td>{item.asset}</td>
			<td>{item.asset_name}</td>
			<td>{item.maintenance_type}</td>
			<td>{item.maintenance_date}</td>
		</tr>
		"""
	
	html += "</table>"
	return html
