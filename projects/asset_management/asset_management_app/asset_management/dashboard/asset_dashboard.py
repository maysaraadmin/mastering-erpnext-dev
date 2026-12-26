# -*- coding: utf-8 -*-
"""
Asset Management Dashboard
Real-time asset tracking dashboard (Asset Management project)
"""

import frappe
from frappe.utils import flt, getdate, today

from asset_management_app.asset_management.doctype.tracked_asset.tracked_asset import (
	get_accumulated_depreciation,
)

@frappe.whitelist()
def get_dashboard_data():
	"""Get comprehensive dashboard data"""
	frappe.only_for(("Asset Manager", "System Manager"))
	return {
		'summary': get_asset_summary(),
		'by_category': get_assets_by_category(),
		'by_status': get_assets_by_status(),
		'utilization': get_utilization_data(),
		'maintenance_due': get_maintenance_due_count(),
		'depreciation_trend': get_depreciation_trend()
	}

def get_asset_summary():
	"""Get overall asset summary"""
	summary = frappe.db.sql("""
		SELECT 
			COUNT(*) as total_assets,
			SUM(purchase_amount) as total_purchase_value,
			SUM(current_value) as total_current_value,
			SUM(accumulated_depreciation) as total_depreciation
		FROM `tabTracked Asset`
		WHERE docstatus < 2
	""", as_dict=1)[0]
	
	return summary

def get_assets_by_category():
	"""Get asset distribution by category"""
	return frappe.db.sql("""
		SELECT 
			asset_category,
			COUNT(*) as count,
			SUM(current_value) as total_value
		FROM `tabTracked Asset`
		WHERE docstatus < 2
		GROUP BY asset_category
		ORDER BY count DESC
		LIMIT 10
	""", as_dict=1)

def get_assets_by_status():
	"""Get asset distribution by status"""
	return frappe.db.sql("""
		SELECT 
			status,
			COUNT(*) as count
		FROM `tabTracked Asset`
		WHERE docstatus < 2
		GROUP BY status
	""", as_dict=1)

def get_utilization_data():
	"""Get asset utilization statistics"""
	total_assets = frappe.db.count('Tracked Asset', {'status': ['in', ['Available', 'In Use']]})
	assigned_assets = frappe.db.count('Tracked Asset', {'status': 'In Use'})
	
	utilization_rate = (assigned_assets / total_assets * 100) if total_assets > 0 else 0
	
	return {
		'total_assets': total_assets,
		'assigned_assets': assigned_assets,
		'available_assets': total_assets - assigned_assets,
		'utilization_rate': utilization_rate
	}

def get_maintenance_due_count():
	"""Get count of assets with maintenance due"""
	from frappe.utils import add_days
	
	count = frappe.db.sql("""
		SELECT COUNT(DISTINCT asset)
		FROM `tabTracked Asset Maintenance`
		WHERE maintenance_date <= %s
		AND maintenance_status IN ('Scheduled', 'In Progress')
	""", add_days(today(), 7))[0][0]
	
	return count or 0

def get_depreciation_trend():
	"""Get depreciation trend for last 12 months"""
	from frappe.utils import add_months

	assets = frappe.get_all('Tracked Asset',
		filters={'docstatus': ['<', 2]},
		fields=['purchase_amount', 'purchase_date', 'salvage_value', 'depreciation_method',
			'useful_life', 'depreciation_rate', 'accumulated_depreciation']
	)
	data = []
	for i in range(12, 0, -1):
		month_date = getdate(add_months(today(), -i))
		
		total_depreciation = sum(
			flt(get_accumulated_depreciation(asset, month_date))
			for asset in assets if asset.purchase_date <= month_date
		)
		
		data.append({
			'month': month_date.strftime('%b %Y'),
			'depreciation': flt(total_depreciation)
		})
	
	return data
