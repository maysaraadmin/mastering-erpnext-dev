# -*- coding: utf-8 -*-
"""
Asset Assignment DocType Controller (Asset Management project)
"""

import frappe
from frappe.model.document import Document
from frappe.utils import getdate, today
from frappe import _

class AssetAssignment(Document):
	"""Asset assignment controller"""
	
	def validate(self):
		"""Validate assignment"""
		self.validate_dates()
		self.validate_asset_availability()
		self.validate_overlap()
		self.validate_employee()

	def before_update_after_submit(self):
		"""To Date can still change after submit, when validate() does not run"""
		self.validate_dates()
		self.validate_overlap()

	def validate_dates(self):
		"""Validate date fields"""
		if self.from_date and getdate(self.from_date) > getdate(today()):
			frappe.throw(_("From date cannot be in the future"))
		
		if self.to_date and self.from_date:
			if getdate(self.to_date) < getdate(self.from_date):
				frappe.throw(_("To date cannot be before from date"))
	
	def validate_asset_availability(self):
		"""Check that the asset is available, both when drafting and when submitting"""
		if self.asset:
			asset_status = frappe.db.get_value('Tracked Asset', self.asset, 'status')

			if asset_status != 'Available' and (self.is_new() or self.docstatus == 1):
				frappe.throw(_("Asset {0} is not available for assignment").format(self.asset))

	def validate_overlap(self):
		"""Prevent simultaneous assignments of one asset"""
		if self.asset:
			# An overlap exists when another active assignment's date range intersects ours.
			# Condition: existing.from_date <= our.to_date  AND  existing.to_date >= our.from_date
			to_date = self.to_date or '2099-12-31'
			overlapping = frappe.db.sql("""
				SELECT name, employee, from_date, to_date
				FROM `tabAsset Assignment`
				WHERE asset = %(asset)s
				  AND docstatus = 1
				  AND name != %(name)s
				  AND from_date <= %(to_date)s
				  AND COALESCE(to_date, '2099-12-31') >= %(from_date)s
				LIMIT 1
			""", {
				'asset': self.asset,
				'name': self.name or '',
				'from_date': self.from_date,
				'to_date': to_date
			}, as_dict=True)

			if overlapping:
				conflict = overlapping[0]
				frappe.throw(_(
					"Asset {0} is already assigned to {1} from {2} to {3}. "
					"Simultaneous assignments are not allowed."
				).format(
					self.asset,
					conflict.employee,
					conflict.from_date,
					conflict.to_date or _('open-ended')
				))
	
	def validate_employee(self):
		"""Validate employee exists and is active"""
		if self.employee:
			employee_status = frappe.db.get_value('Employee', self.employee, 'status')
			if employee_status != 'Active':
				frappe.throw(_("Employee {0} is not active").format(self.employee))
	
	def on_submit(self):
		"""Update asset status on assignment"""
		update_asset_from_assignments(self.asset)

	def on_update_after_submit(self):
		"""Free the asset if To Date was set to a past date"""
		update_asset_from_assignments(self.asset)

	def on_cancel(self):
		"""Revert asset status on cancellation"""
		update_asset_from_assignments(self.asset)


def update_asset_from_assignments(asset):
	"""Set status and custodian of an asset from the assignment that is active today, if any."""
	employee = frappe.db.get_value(
		'Asset Assignment',
		{'asset': asset, 'docstatus': 1, 'from_date': ['<=', today()], 'to_date': ['is', 'not set']},
		'employee',
	) or frappe.db.get_value(
		'Asset Assignment',
		{'asset': asset, 'docstatus': 1, 'from_date': ['<=', today()], 'to_date': ['>=', today()]},
		'employee',
	)
	values = {'custodian': employee}

	# Under Maintenance and Scrapped are set by hand and must survive
	status = frappe.db.get_value('Tracked Asset', asset, 'status')
	if employee and status in ('Available', 'In Stock'):
		values['status'] = 'In Use'
	elif not employee and status == 'In Use':
		values['status'] = 'Available'

	frappe.db.set_value('Tracked Asset', asset, values)


@frappe.whitelist()
def get_employee_assets(employee):
	"""Get all assets assigned to an employee"""
	frappe.has_permission('Asset Assignment', 'read', throw=True)
	return frappe.get_all('Asset Assignment',
		filters={
			'employee': employee,
			'docstatus': 1
		},
		# no end date means the assignment is still open
		or_filters=[['to_date', 'is', 'not set'], ['to_date', '>=', today()]],
		fields=['asset', 'asset_name', 'from_date', 'to_date']
	)
