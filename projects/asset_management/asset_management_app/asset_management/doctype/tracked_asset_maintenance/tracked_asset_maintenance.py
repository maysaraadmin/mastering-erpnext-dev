# -*- coding: utf-8 -*-
"""
Asset Maintenance DocType Controller
"""

import frappe
from frappe.model.document import Document
from frappe.utils import getdate, add_months, add_days
from frappe import _

class TrackedAssetMaintenance(Document):
	"""Asset maintenance tracking"""
	
	def validate(self):
		"""Validate maintenance record"""
		self.validate_dates()
		self.calculate_next_maintenance()
	
	def validate_dates(self):
		"""Validate date fields"""
		if self.next_maintenance_date and self.maintenance_date:
			if getdate(self.next_maintenance_date) <= getdate(self.maintenance_date):
				frappe.throw(_("Next maintenance date must be after maintenance date"))
	
	def calculate_next_maintenance(self):
		"""Calculate next maintenance date based on frequency"""
		if self.maintenance_status == "Completed" and not self.next_maintenance_date:
			asset = frappe.get_doc('Tracked Asset', self.asset)
			if asset.asset_category:
				category = frappe.get_doc('Tracked Asset Category', asset.asset_category)
				
				if category.enable_maintenance and category.maintenance_frequency:
					frequency_map = {
						'Monthly': 1,
						'Quarterly': 3,
						'Half-Yearly': 6,
						'Yearly': 12
					}
					
					months = frequency_map.get(category.maintenance_frequency, 3)
					self.next_maintenance_date = getdate(add_months(self.maintenance_date, months))
	
	def on_update(self):
		"""After save operations"""
		if self.maintenance_status == "Completed":
			self.update_asset_maintenance_date()
			if self.has_value_changed("maintenance_status"):
				self.schedule_next_maintenance()

	def schedule_next_maintenance(self):
		"""Create the next job, unless one of the same type is already open"""
		if not self.next_maintenance_date or frappe.db.exists('Tracked Asset Maintenance', {
			'asset': self.asset,
			'maintenance_type': self.maintenance_type,
			'maintenance_status': ['in', ['Scheduled', 'In Progress']],
		}):
			return

		frappe.get_doc({
			'doctype': 'Tracked Asset Maintenance',
			'asset': self.asset,
			'maintenance_type': self.maintenance_type,
			'maintenance_status': 'Scheduled',
			'maintenance_date': self.next_maintenance_date,
		}).insert()

	def update_asset_maintenance_date(self):
		"""Update last maintenance date on asset"""
		# max(): saving an older job again must not move the date back
		frappe.db.set_value('Tracked Asset', self.asset, 'last_maintenance_date', frappe.db.get_value(
			'Tracked Asset Maintenance',
			{'asset': self.asset, 'maintenance_status': 'Completed'},
			'max(maintenance_date)',
		))

@frappe.whitelist()
def get_maintenance_due():
	"""Get assets with maintenance due"""
	frappe.has_permission('Tracked Asset Maintenance', 'read', throw=True)
	from frappe.utils import today, add_days
	
	return frappe.db.sql("""
		SELECT 
			a.name as asset,
			a.asset_name,
			a.asset_category,
			am.maintenance_date
		FROM `tabTracked Asset` a
		INNER JOIN `tabTracked Asset Maintenance` am ON am.asset = a.name
		WHERE am.maintenance_date <= %s
		AND am.maintenance_status IN ('Scheduled', 'In Progress')
		ORDER BY am.maintenance_date
	""", add_days(today(), 7), as_dict=1)
