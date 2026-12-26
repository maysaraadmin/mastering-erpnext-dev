# Chapter 27: Exercise Solutions

Try each [exercise](README.md) first. The app is called `myapp` here, and "Demo Order" is a submittable DocType of your own.

## Exercise 27.1: Targeted Realtime

```python
# in the Demo Order controller
def on_submit(self):
    frappe.publish_realtime(
        "demo_order_submitted",
        {"name": self.name},
        doctype=self.doctype,
        docname=self.name,
        after_commit=True,
    )
```

```javascript
// demo_order.js
frappe.ui.form.on("Demo Order", {
    onload(frm) {
        // onload runs for every document opened, so remove the previous handler first
        frappe.realtime.off("demo_order_submitted");
        frappe.realtime.on("demo_order_submitted", ({ name }) => {
            if (cur_frm?.doc.name === name && !cur_frm.is_dirty()) {
                cur_frm.reload_doc();
            }
        });
    },
});
```

- **Only open documents get the event.** `doctype` and `docname` select the room of that document. A user joins it by opening the form, and only with read permission.
- **`after_commit=True`** covers the third criterion. If `on_submit` raises later, there is no commit, and the event is never sent.
- **`is_dirty()`** protects user B's unsaved typing from being thrown away by the reload.
- `cur_frm` is correct here, although form scripts normally avoid it. The handler lives longer than the `frm` it was created with, and it must look at the form that is open *now*.

To watch the traffic, open the network tab, filter by **WS** and look at the messages. Without `bench start`'s `socketio` process there is no WebSocket at all.

## Exercise 27.2: Dialog with a Server Call

```python
# myapp/api.py
import frappe
from frappe import _
from frappe.utils import getdate, today


@frappe.whitelist(methods=["POST"])
def schedule_visit(order, technician, visit_date):
    doc = frappe.get_doc("Demo Order", order)
    doc.check_permission("write")
    if getdate(visit_date) < getdate(today()):
        frappe.throw(_("The visit date cannot be in the past"))
    doc.add_comment("Comment", _("Visit by {0} on {1}").format(technician, visit_date))
```

```javascript
// demo_order.js
frappe.ui.form.on("Demo Order", {
    refresh(frm) {
        if (frm.is_new()) return;
        frm.add_custom_button(__("Schedule Visit"), () => {
            const dialog = new frappe.ui.Dialog({
                title: __("Schedule Visit"),
                fields: [
                    { fieldname: "technician", fieldtype: "Link", options: "User", label: __("Technician"), reqd: 1 },
                    { fieldname: "visit_date", fieldtype: "Date", label: __("Date"), default: "Today" },
                ],
                primary_action_label: __("Schedule"),
                primary_action(values) {
                    frappe.call({
                        method: "myapp.api.schedule_visit",
                        args: { order: frm.doc.name, ...values },
                        btn: dialog.get_primary_btn(),
                        callback() {
                            dialog.hide();
                            frm.reload_doc();
                        },
                    });
                },
            });
            dialog.show();
        });
    },
});
```

- **`callback` runs only on success.** When the server throws, Frappe shows the message and the dialog stays open with the user's input. `always` would close it in both cases.
- **`btn`** disables the button during the call, so a double click does not schedule two visits.
- **`reqd`** is checked by the dialog before `primary_action` runs.

## Exercise 27.3: All Forms, No Wildcard

```javascript
// myapp/public/js/cancelled_banner.js, imported by myapp.bundle.js
$(document).on("form-refresh", (event, frm) => {
    frm.layout.wrapper.find(".cancelled-banner").remove();
    if (frm.doc.docstatus === 2) {
        $('<div class="cancelled-banner alert alert-danger"></div>')
            .text(__("This document is cancelled"))
            .prependTo(frm.layout.wrapper);
    }
});
```

- **`frappe.ui.form.on("*", …)` does not exist.** The `form-refresh` event is what Frappe triggers for every form.
- **Remove first, then add.** The form object of a DocType is reused when you go from one document to the next, so a banner that is only ever added stays or stacks up.
- The code must be in a bundle that is loaded on every page (`app_include_js`), because there is no single DocType it belongs to.
