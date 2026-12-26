# Chapter 34: Exercise Solutions

Try each [exercise](README.md) first. The app is called `myapp`, and the DocType is "Demo Order" with a `status` Select field (Open, Cancelled, Reopened).

## Exercise 1: A Protected "Reopen" Button

A cancelled document cannot be edited in Frappe. "Reopen" therefore means creating a new draft from it, as **Amend** does, and marking the old one:

```python
# myapp/api.py
import frappe
from frappe import _


@frappe.whitelist(methods=["POST"])
def reopen(name):
    doc = frappe.get_doc("Demo Order", name)
    doc.check_permission("write")
    if doc.docstatus != 2:
        frappe.throw(_("Only a cancelled document can be reopened"))
    if frappe.db.exists("Demo Order", {"amended_from": doc.name}):
        frappe.throw(_("This document has already been reopened"))

    new = frappe.copy_doc(doc)
    new.amended_from = doc.name
    new.status = "Open"
    new.insert()

    doc.db_set("status", "Reopened")
    return new.name
```

```javascript
frappe.ui.form.on("Demo Order", {
    refresh(frm) {
        if (frm.doc.docstatus !== 2 || frm.doc.status === "Reopened") return;

        frm.add_custom_button(__("Reopen"), () => {
            frappe
                .xcall("myapp.api.reopen", { name: frm.doc.name })
                .then((name) => {
                    // forget the old copy in the browser, which still has the old status
                    frappe.model.clear_doc("Demo Order", frm.doc.name);
                    frappe.set_route("Form", "Demo Order", name);
                });
        });
    },
});
```

To test the permission, log in as a user with only read access and run this in the browser console. It must answer with a permission error:

```javascript
frappe.xcall("myapp.api.reopen", { name: "<name>" });
```

Hiding the button is only for convenience. `doc.check_permission("write")` is the protection, because anybody who is logged in can call a whitelisted method.

`frappe.get_doc` does not check permissions by itself, so leaving that line out would be a security hole that no error message points to.

## Exercise 2: Read-Only for All but One Role

No code is needed:

1. In the DocType, set the **Perm Level** of `amount` to 1.
2. In the permission rules, add these rows at level 1:

| Role | Level | Read | Write |
|---|---|---|---|
| Employee (everybody who uses the DocType) | 1 | ✓ | |
| Price Manager | 1 | ✓ | ✓ |

The same as JSON, for the `permissions` list of the DocType:

```json
[
  {"role": "Employee", "permlevel": 1, "read": 1, "write": 0},
  {"role": "Price Manager", "permlevel": 1, "read": 1, "write": 1}
]
```

```bash
curl -s -X PUT "http://<site>:8000/api/resource/Demo%20Order/<name>" \
  -H "Authorization: token <key>:<secret>" -H "Content-Type: application/json" \
  -d '{"amount": 999}'
```

The request returns HTTP 200, but `amount` in the answer has the old value. Frappe puts it back without an error. If the caller should be told, add a check in `validate`.

- **Untick *Write* for Employee.** A new permission row has *Read* and *Write* ticked by default. The JSON says `"write": 0` for the same reason.
- Price Manager also needs normal rules at level 0. A level 1 rule alone gives no access to the document.
- Without the *read* row for Employee, the field would disappear completely instead of being read-only.
- Do not make such a field mandatory: users without write access could then no longer create documents (Exercise 9.1).

## Exercise 3: Two Ways into the Quick Entry Dialog

**With the checkbox:** tick **Allow in Quick Entry** on the field `description`, save the DocType and reload the page. That is all.

**With a class,** after unticking it again:

```javascript
// myapp/public/js/maintenance_request_quick_entry.js, imported by myapp.bundle.js
frappe.provide("frappe.ui.form");

frappe.ui.form.MaintenanceRequestQuickEntryForm = class extends frappe.ui.form.QuickEntryForm {
    render_dialog() {
        this.mandatory = this.mandatory.concat([
            { fieldname: "description", fieldtype: "Small Text", label: __("Description") },
        ]);
        super.render_dialog();
    }
};
```

Run `bench build --app myapp` and reload. The field has the DocType's real field name, so its value is saved with the document.

**When do you need the class?** When a checkbox cannot say what you want: a filter that depends on another field, a value calculated while typing, fields shown only in some cases, or input that is not a field of the DocType and has to be converted before saving. To only *show* a field, always use the checkbox.
