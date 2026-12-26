# -*- coding: utf-8 -*-
"""
Production Schedule DocType Controller (Production Planning project)
"""

import frappe
from frappe.model.document import Document
from frappe.utils import flt, getdate, today
from frappe import _

class ProductionSchedule(Document):
	"""Production planning controller with BOM explosion"""
	
	def validate(self):
		"""Validate production plan"""
		self.validate_dates()
		self.calculate_totals()
		self.set_status()
	
	def validate_dates(self):
		"""Validate date fields"""
		if self.from_date and self.to_date:
			if getdate(self.to_date) < getdate(self.from_date):
				frappe.throw(_("To Date cannot be before From Date"))
	
	def calculate_totals(self):
		"""Calculate total quantities"""
		self.total_planned_qty = sum([flt(d.planned_qty) for d in self.po_items])
		self.total_produced_qty = sum([flt(d.produced_qty) for d in self.po_items])
		
		self.completion_percentage = (
			self.total_produced_qty / self.total_planned_qty * 100 if self.total_planned_qty else 0
		)
	
	def set_status(self):
		"""Set document status"""
		if self.docstatus == 0:
			self.status = "Draft"
		elif self.docstatus == 1:
			if flt(self.completion_percentage) >= 100:
				self.status = "Completed"
			elif flt(self.completion_percentage) > 0:
				self.status = "In Process"
			else:
				self.status = "Submitted"
		elif self.docstatus == 2:
			self.status = "Cancelled"

	def on_submit(self):
		"""Create work orders on submit"""
		self.create_work_orders()

	def on_cancel(self):
		"""Delete draft Work Orders and cancel submitted ones"""
		for item in self.po_items:
			if not item.work_order:
				continue

			work_order = frappe.get_doc('Work Order', item.work_order)
			if work_order.docstatus == 0:
				# Unlink first: a linked document cannot be deleted
				item.db_set('work_order', None)
				work_order.delete()
			elif work_order.docstatus == 1:
				work_order.cancel()

		self.db_set('status', 'Cancelled')

	def create_work_orders(self):
		"""Create one draft Work Order per row that has an active default BOM."""
		# ERPNext's own helper fills in default warehouses and operations.
		from erpnext.manufacturing.doctype.work_order.work_order import make_work_order

		items_without_bom = []
		for item in self.po_items:
			if flt(item.planned_qty) <= 0 or item.work_order:
				continue

			bom = item.bom_no or frappe.db.get_value(
				'BOM', {'item': item.item_code, 'is_active': 1, 'is_default': 1}, 'name'
			)
			if not bom:
				items_without_bom.append(item.item_code)
				continue

			work_order = make_work_order(bom, item.item_code, item.planned_qty)
			work_order.company = self.company
			work_order.insert()
			item.db_set({'bom_no': bom, 'work_order': work_order.name})

		if items_without_bom:
			frappe.msgprint(
				_("No Work Order was created for items without a default BOM: {0}").format(
					', '.join(items_without_bom)
				),
				indicator='orange',
				title=_('Missing BOM')
			)

	def update_progress(self):
		"""Pull produced quantities from the linked Work Orders (called by the daily task)."""
		for item in self.po_items:
			if item.work_order:
				item.db_set('produced_qty', frappe.db.get_value('Work Order', item.work_order, 'produced_qty'))
		self.calculate_totals()
		self.set_status()
		self.db_set({
			'total_produced_qty': self.total_produced_qty,
			'completion_percentage': self.completion_percentage,
			'status': self.status,
		})

@frappe.whitelist()
def get_sales_orders(from_date, to_date, company):
	"""Get pending sales orders for production planning"""
	frappe.has_permission('Sales Order', 'read', throw=True)
	# get_list applies the user's permissions; the SQL below does not
	orders = frappe.get_list('Sales Order', filters={
		'docstatus': 1,
		'status': ['!=', 'Closed'],
		'company': company,
		'transaction_date': ['between', [from_date, to_date]],
	}, pluck='name')
	if not orders:
		return []

	return frappe.db.sql("""
		SELECT 
			so.name,
			so.customer,
			so.transaction_date,
			so.delivery_date,
			SUM(soi.qty - soi.delivered_qty) as pending_qty
		FROM `tabSales Order` so
		INNER JOIN `tabSales Order Item` soi ON soi.parent = so.name
		WHERE so.name IN %(orders)s
		AND soi.delivered_qty < soi.qty
		GROUP BY so.name
		ORDER BY so.delivery_date
	""", {'orders': orders}, as_dict=1)

@frappe.whitelist()
def get_items_for_production_plan(sales_orders):
	"""Get items from selected sales orders"""
	import json
	if isinstance(sales_orders, str):
		sales_orders = json.loads(sales_orders)
	
	items = []
	for so in sales_orders:
		frappe.has_permission('Sales Order', 'read', doc=so, throw=True)
		so_items = frappe.db.sql("""
			SELECT 
				item_code,
				item_name,
				SUM(qty - delivered_qty) as qty,
				uom,
				warehouse
			FROM `tabSales Order Item`
			WHERE parent = %(sales_order)s
			AND docstatus = 1
			AND qty > delivered_qty
			GROUP BY item_code
		""", {'sales_order': so}, as_dict=1)
		
		items.extend(so_items)
	
	return items


@frappe.whitelist()
def explode_bom(production_plan):
	"""Explode BOM to get raw material requirements - Optimized version"""
	doc = frappe.get_doc('Production Schedule', production_plan)
	doc.check_permission('read')
	raw_materials = {}
	
	# Rows without a BOM of their own use the item's default BOM
	item_codes = [item.item_code for item in doc.po_items if not item.bom_no]

	# Get all default BOMs in one query
	boms = frappe.db.sql("""
		SELECT DISTINCT 
			b.name as bom_name,
			b.item as item_code
		FROM `tabBOM` b
		WHERE b.item IN %(item_codes)s
		AND b.is_active = 1
		AND b.is_default = 1
	""", {'item_codes': item_codes}, as_dict=1) if item_codes else []

	# Create mapping of item_code -> bom_name
	bom_map = {bom.item_code: bom.bom_name for bom in boms}
	bom_names = {item.bom_no or bom_map.get(item.item_code) for item in doc.po_items} - {None, ''}

	if not bom_names:
		return []

	# Get all BOM items in one query, as the quantity needed for one unit of the finished good
	bom_items = frappe.db.sql("""
		SELECT 
			bi.parent as bom_name,
			bi.item_code,
			bi.item_name,
			bi.qty / b.quantity as qty,
			bi.uom,
			bi.stock_uom
		FROM `tabBOM Item` bi
		INNER JOIN `tabBOM` b ON b.name = bi.parent
		WHERE bi.parent IN %(bom_names)s
	""", {'bom_names': list(bom_names)}, as_dict=1)
	
	# Create mapping of bom_name -> bom_items
	bom_items_map = {}
	for bom_item in bom_items:
		if bom_item.bom_name not in bom_items_map:
			bom_items_map[bom_item.bom_name] = []
		bom_items_map[bom_item.bom_name].append(bom_item)
	
	# Calculate raw material requirements
	for item in doc.po_items:
		bom_name = item.bom_no or bom_map.get(item.item_code)
		if not bom_name:
			continue
		
		item_bom_items = bom_items_map.get(bom_name, [])
		
		for bom_item in item_bom_items:
			required_qty = flt(bom_item.qty) * flt(item.planned_qty)
			
			# Quantities in different units cannot be added up
			key = (bom_item.item_code, bom_item.uom)
			if key in raw_materials:
				raw_materials[key]['required_qty'] += required_qty
			else:
				raw_materials[key] = {
					'item_code': bom_item.item_code,
					'item_name': bom_item.item_name,
					'required_qty': required_qty,
					'uom': bom_item.uom,
					'stock_uom': bom_item.stock_uom
				}
	
	return list(raw_materials.values())

def get_user_companies(user):
	"""Companies the user is restricted to through User Permission; None means all."""
	if "Manufacturing Manager" in frappe.get_roles(user):
		return None

	return frappe.db.get_all(
		'User Permission',
		filters={'user': user, 'allow': 'Company'},
		pluck='for_value'
	)

def has_permission(doc, ptype=None, user=None):
	"""Same rule as the list filter below, for opening a single schedule"""
	companies = get_user_companies(user or frappe.session.user)
	if companies is not None and doc.company not in companies:
		return False

def get_permission_query_conditions(user):
	"""Permission query conditions"""
	user_companies = get_user_companies(user or frappe.session.user)
	if user_companies is None:
		return None

	if not user_companies:
		return "1=0"  # No access if no company permissions defined
	
	companies = ", ".join([frappe.db.escape(c) for c in user_companies])
	return f"`tabProduction Schedule`.company in ({companies})"
