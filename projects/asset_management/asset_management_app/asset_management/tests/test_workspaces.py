"""A Workspace without a title makes the whole desk sidebar fail to draw, for every user."""

import frappe
from frappe.tests.utils import FrappeTestCase


class TestWorkspaces(FrappeTestCase):
	def test_every_workspace_has_a_title(self):
		self.assertEqual(frappe.get_all("Workspace", filters={"title": ["is", "not set"]}, pluck="name"), [])

	def test_every_shortcut_tile_has_a_shortcut(self):
		for name in frappe.get_all("Workspace", filters={"module": "Asset Management"}, pluck="name"):
			doc = frappe.get_doc("Workspace", name)
			tiles = {b["data"]["shortcut_name"] for b in frappe.parse_json(doc.content) if b["type"] == "shortcut"}
			self.assertEqual(tiles, {s.label for s in doc.shortcuts})
