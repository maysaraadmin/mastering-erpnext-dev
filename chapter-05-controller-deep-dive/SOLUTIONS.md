# Chapter 5: Exercise Solutions

Try each [exercise](README.md) first. The three exercises build one controller, so the complete class is shown once, after the explanations.

## Exercise 5.1: Complete Controller Implementation

- **Checks go in `validate`.** It runs on insert, on save and on submit, and for the desk, the REST API and scripts alike.
- **`current_value` is also computed in `validate`.** The value is then written by the same save. Setting it in `on_update` would be too late: the row has already been written.
- **Deletion is blocked in `on_trash`,** which runs while the record still exists. `after_delete` is too late.

With a `print()` in every hook, inserting and then submitting a document prints:

```text
before_insert, before_validate, validate, before_save, after_insert, on_update
before_validate, validate, before_submit, on_update, on_submit
```

`on_update` runs on submit as well. That is easy to miss, and it matters in the next exercise.

## Exercise 5.2: Loop Prevention

`self.save()` inside `on_update` starts the whole lifecycle again, which calls `on_update` again, until Python raises `RecursionError`. Write the single column instead:

```python
def on_update(self):
    self.db_set("last_checked_on", now_datetime(), update_modified=False)
```

`db_set` runs one `UPDATE` and calls neither `validate` nor `on_update`. With `update_modified=False`, the browser's copy of the document stays valid, so the user does not get "Document has been modified after you have opened it" on the next save.

If the value does not have to be written *after* the save, setting `self.last_checked_on` in `validate` is simpler still.

## Exercise 5.3: State Management

- **Follow-up:** `on_submit` creates a ToDo that points back to the asset. `on_cancel` finds it by that reference and closes it.
- **`notes` after submit:** `validate` does not run when a submitted document is updated. The hook for that is `before_update_after_submit`.

A client script that makes `notes` read-only would not be enough: the REST API never runs it.

## The Complete Controller

Add a Datetime field `last_checked_on` and a Small Text field `notes` (**Allow on Submit**) to the DocType first.

```python
# myapp/my_app/doctype/tracked_asset/tracked_asset.py
import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import date_diff, flt, getdate, now_datetime, today


class TrackedAsset(Document):
    def validate(self):
        if self.purchase_date and getdate(self.purchase_date) > getdate(today()):
            frappe.throw(_("Purchase date cannot be in the future"))
        if flt(self.purchase_amount) < 0:
            frappe.throw(_("Purchase amount cannot be negative"))
        self.set_current_value()

    def set_current_value(self):
        """Straight line over useful_life years, never below the salvage value."""
        cost, salvage, life = flt(self.purchase_amount), flt(self.salvage_value), flt(self.useful_life)
        if not life:
            self.current_value = cost
            return
        age = date_diff(today(), self.purchase_date) / 365
        self.current_value = max(cost - (cost - salvage) * age / life, salvage)

    def on_update(self):
        self.db_set("last_checked_on", now_datetime(), update_modified=False)

    def on_submit(self):
        frappe.get_doc(
            {
                "doctype": "ToDo",
                "description": _("Label asset {0}").format(self.name),
                "reference_type": self.doctype,
                "reference_name": self.name,
            }
        ).insert(ignore_permissions=True)

    def on_cancel(self):
        for name in frappe.get_all(
            "ToDo",
            filters={"reference_type": self.doctype, "reference_name": self.name, "status": "Open"},
            pluck="name",
        ):
            todo = frappe.get_doc("ToDo", name)
            todo.status = "Cancelled"
            todo.save(ignore_permissions=True)

    def before_update_after_submit(self):
        if self.has_value_changed("notes") and "Asset Manager" not in frappe.get_roles():
            frappe.throw(
                _("Only an Asset Manager can change the notes of a submitted asset"),
                frappe.PermissionError,
            )

    def on_trash(self):
        if self.status == "In Use":
            frappe.throw(_("Cannot delete an asset that is in use"))
```

`ignore_permissions` is used only for the ToDo, which is a side effect the code controls completely. The user's own right to submit the asset was already checked.
