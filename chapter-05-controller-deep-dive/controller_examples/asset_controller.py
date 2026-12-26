"""
Tracked Asset Controller Example
Chapter 5: The Controller - Document Class Deep Dive

A complete controller for a submittable custom DocType, for Frappe/ERPNext v15.

The DocType is called "Tracked Asset" (not "Asset") because ERPNext already ships
an "Asset" DocType with its own controller. The DocTypes used here are the ones
defined in projects/asset_management/:

- Tracked Asset              (this controller)
- Tracked Asset Category     (depreciation_method, useful_life, enable_maintenance,
                              maintenance_frequency, total_assets, total_value)
- Tracked Asset Maintenance  (asset, maintenance_date, maintenance_type, maintenance_status)
- Asset Assignment           (asset)

Lifecycle hooks used: autoname, before_insert, before_validate, validate,
on_update, on_submit, on_cancel, on_trash.
"""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.model.naming import make_autoname
from frappe.utils import add_months, flt, getdate, today

MAINTENANCE_INTERVAL_MONTHS = {"Monthly": 1, "Quarterly": 3, "Half-Yearly": 6, "Yearly": 12}

VALID_STATUS_TRANSITIONS = {
    "Available": ["In Stock", "In Use", "Under Maintenance", "Scrapped"],  # the default
    "In Stock": ["Available", "In Use", "Under Maintenance", "Scrapped"],
    "In Use": ["Available", "Under Maintenance", "In Stock", "Scrapped"],
    "Under Maintenance": ["Available", "In Use", "In Stock", "Scrapped"],
    "Scrapped": [],  # Terminal state
}


class TrackedAsset(Document):
    # ------------------------------------------------------------------
    # Naming
    # ------------------------------------------------------------------

    def autoname(self):
        """Name the asset ASSET-<CATEGORY CODE>-000001.

        make_autoname() reads and increments the counter atomically; never
        read and write the series counter yourself.
        """
        category_code = (self.asset_category or "GEN")[:3].upper()
        self.name = make_autoname(f"ASSET-{category_code}-.######")

    # ------------------------------------------------------------------
    # Insert / validate
    # ------------------------------------------------------------------

    def before_insert(self):
        """Runs once, before the first save of a new document."""
        if not self.purchase_date:
            self.purchase_date = today()
        if not self.status:
            self.status = "In Stock"

    def before_validate(self):
        """Fill in defaults before validation looks at them."""
        if not self.asset_name and self.item_code:
            self.asset_name = frappe.db.get_value("Item", self.item_code, "item_name")
        if self.asset_name:
            self.asset_name = self.asset_name.strip()

    def validate(self):
        """Runs on every save and on submit. Throw to stop the save."""
        self.validate_required_fields()
        self.set_category_defaults()
        self.validate_purchase_details()
        self.validate_depreciation_settings()
        self.validate_status_transition()
        # Derived values are computed here (not in before_save) because the
        # checks below depend on them: validate runs before before_save.
        self.calculate_depreciation()
        self.calculate_current_value()

    def validate_required_fields(self):
        for fieldname in ("asset_category", "asset_name"):
            if not self.get(fieldname):
                frappe.throw(_("{0} is required").format(_(self.meta.get_label(fieldname))))

    def set_category_defaults(self):
        category = frappe.get_cached_doc("Tracked Asset Category", self.asset_category)
        if not self.depreciation_method:
            self.depreciation_method = category.depreciation_method
        if not self.useful_life:
            self.useful_life = category.useful_life

    def validate_purchase_details(self):
        if self.purchase_date and getdate(self.purchase_date) > getdate(today()):
            frappe.throw(_("Purchase date cannot be in the future"))

        if flt(self.purchase_amount) < 0:
            frappe.throw(_("Purchase amount cannot be negative"))

        if self.commissioning_date and self.purchase_date:
            if getdate(self.commissioning_date) < getdate(self.purchase_date):
                frappe.throw(_("Commissioning date cannot be before purchase date"))

    def validate_depreciation_settings(self):
        if self.depreciation_method == "Straight Line" and flt(self.useful_life) <= 0:
            frappe.throw(_("Useful life is required for Straight Line depreciation"))

        if self.depreciation_method == "Written Down Value" and flt(self.depreciation_rate) <= 0:
            frappe.throw(_("Depreciation rate is required for Written Down Value depreciation"))

        if self.salvage_value and flt(self.salvage_value) >= flt(self.purchase_amount):
            frappe.throw(_("Salvage value must be less than the purchase amount"))

    def validate_status_transition(self):
        """Compare with the saved version of the document.

        get_doc_before_save() returns the document as it is in the database
        (None for a new document). Do not query for old values in __init__.
        """
        previous = self.get_doc_before_save()
        if not previous or previous.status == self.status:
            return

        if self.status not in VALID_STATUS_TRANSITIONS.get(previous.status, []):
            frappe.throw(_("Cannot change status from {0} to {1}").format(previous.status, self.status))

    # ------------------------------------------------------------------
    # Calculations
    # ------------------------------------------------------------------

    def calculate_depreciation(self):
        if not self.purchase_amount or not self.purchase_date:
            return

        depreciable_amount = flt(self.purchase_amount) - flt(self.salvage_value)
        days_owned = (getdate(today()) - getdate(self.purchase_date)).days

        if self.depreciation_method == "Straight Line" and self.useful_life:
            annual_depreciation = depreciable_amount / self.useful_life
            depreciation = annual_depreciation * days_owned / 365
        elif self.depreciation_method == "Written Down Value" and self.depreciation_rate:
            years_owned = days_owned / 365.25
            remaining = flt(self.purchase_amount) * ((1 - flt(self.depreciation_rate) / 100) ** years_owned)
            depreciation = flt(self.purchase_amount) - remaining
        else:
            return

        self.accumulated_depreciation = min(depreciation, depreciable_amount)

    def calculate_current_value(self):
        self.current_value = flt(self.purchase_amount) - flt(self.accumulated_depreciation)

    # ------------------------------------------------------------------
    # After the row is written
    # ------------------------------------------------------------------

    def on_update(self):
        """Runs after every save (insert, save and submit). The transaction is still open."""
        self.update_category_statistics()

        if self.has_value_changed("status"):
            previous = self.get_doc_before_save()
            self.notify_asset_managers(
                _("Asset {0}: status changed from {1} to {2}").format(
                    self.name, previous.status if previous else _("New"), self.status
                )
            )

    def on_submit(self):
        """Runs after docstatus has become 1."""
        self.schedule_maintenance()
        self.notify_asset_managers(_("Asset {0} has been submitted").format(self.name))

    def on_cancel(self):
        """Runs after docstatus has become 2."""
        self.cancel_scheduled_maintenance()
        self.notify_asset_managers(_("Asset {0} has been cancelled").format(self.name))

    def on_trash(self):
        """Runs BEFORE the row is deleted; throw here to block the deletion.

        (There is no before_trash hook. after_delete runs once the row is gone.)
        """
        if self.status == "In Use":
            frappe.throw(_("Cannot delete an asset that is currently in use"))

        if frappe.db.exists("Asset Assignment", {"asset": self.name, "docstatus": 1}):
            frappe.throw(_("Cannot delete an asset that has submitted assignments"))

        frappe.db.delete("Tracked Asset Maintenance", {"asset": self.name, "docstatus": 0})

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def update_category_statistics(self):
        """Keep the totals on the category in step (parameterised SQL)."""
        totals = frappe.db.sql(
            """
            SELECT COUNT(*), COALESCE(SUM(current_value), 0)
            FROM `tabTracked Asset`
            WHERE asset_category = %(category)s AND docstatus != 2
            """,
            {"category": self.asset_category},
        )[0]

        frappe.db.set_value(
            "Tracked Asset Category",
            self.asset_category,
            {"total_assets": totals[0], "total_value": totals[1]},
        )

    def schedule_maintenance(self):
        category = frappe.get_cached_doc("Tracked Asset Category", self.asset_category)
        months = MAINTENANCE_INTERVAL_MONTHS.get(category.maintenance_frequency)
        if not category.enable_maintenance or not months:
            return

        start = self.commissioning_date or self.purchase_date or today()
        frappe.get_doc(
            {
                "doctype": "Tracked Asset Maintenance",
                "asset": self.name,
                "maintenance_date": add_months(start, months),
                "maintenance_type": "Preventive",
                "maintenance_status": "Scheduled",
            }
        ).insert()

    def cancel_scheduled_maintenance(self):
        for name in frappe.get_all(
            "Tracked Asset Maintenance",
            filters={"asset": self.name, "maintenance_status": "Scheduled", "docstatus": 0},
            pluck="name",
        ):
            frappe.db.set_value("Tracked Asset Maintenance", name, "maintenance_status", "Cancelled")

    def notify_asset_managers(self, subject):
        recipients = frappe.get_all(
            "Has Role",
            filters={"role": "Asset Manager", "parenttype": "User"},
            pluck="parent",
        )
        recipients = [user for user in set(recipients) if user not in ("Administrator", "Guest")]
        if recipients:
            # Queued in the Email Queue; sent only if the transaction commits
            frappe.sendmail(recipients=recipients, subject=subject, message=subject)
