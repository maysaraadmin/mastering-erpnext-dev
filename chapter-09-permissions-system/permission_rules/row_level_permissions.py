# -*- coding: utf-8 -*-
"""
Row-Level Permission Examples
Chapter 9: Permissions System

Hooks for the "Tracked Asset" DocType of the asset_management project app.
Register them in hooks.py:

	permission_query_conditions = {
		"Tracked Asset": "asset_management_app.permissions.get_permission_query_conditions"
	}
	has_permission = {
		"Tracked Asset": "asset_management_app.permissions.has_permission"
	}
"""

import frappe

MANAGER_ROLES = {"System Manager", "Asset Manager"}
READ_ONLY_PTYPES = ("read", "select", "print", "email", "report")


def _get_employee(user):
	return frappe.db.get_value("Employee", {"user_id": user}, "name")


def get_permission_query_conditions(user=None):
	"""
	Return a SQL condition (without WHERE) that filters list queries.
	Applied by frappe.get_list / List View / reports; NOT by frappe.get_all.
	"""
	user = user or frappe.session.user

	if MANAGER_ROLES.intersection(frappe.get_roles(user)):
		return ""  # no restriction

	# Everyone else: assets they created or hold as custodian
	conditions = [f"`tabTracked Asset`.`owner` = {frappe.db.escape(user)}"]

	employee = _get_employee(user)
	if employee:
		conditions.append(f"`tabTracked Asset`.`custodian` = {frappe.db.escape(employee)}")

	return "(" + " or ".join(conditions) + ")"


def has_permission(doc, ptype="read", user=None):
	"""
	Document-level check. A has_permission hook can only DENY:
	return False to deny, None to defer to the role permissions.
	"""
	user = user or frappe.session.user

	if MANAGER_ROLES.intersection(frappe.get_roles(user)):
		return None

	if doc.owner == user:
		return None

	# A custodian may look at the asset but not change, submit or delete it
	if doc.custodian and doc.custodian == _get_employee(user):
		return None if ptype in READ_ONLY_PTYPES else False

	return False
