# Chapter 7: Exercise Solutions

Try each [exercise](README.md) first. The app is called `myapp` here. The three exercises build one form script, `service_request.js`; each part below adds to it.

For exercises 7.2 and 7.3, add these fields to Service Request: `status` (Select: Open, Closed; default Open), `resolution_note` (Small Text, read-only), `parts` (Table) and `total` (Currency, read-only).

## Exercise 7.1: Form Event Handling

```javascript
// service_request.js
frappe.ui.form.on("Service Request", {
    onload(frm) {
        if (frm.is_new() && !frm.doc.visit_date) {
            frm.set_value("visit_date", frappe.datetime.add_days(frappe.datetime.get_today(), 1));
        }
    },

    refresh(frm) {
        frm.trigger("request_type");
    },

    request_type(frm) {
        frm.toggle_display("serial_no", frm.doc.request_type === "Repair");
    },

    validate(frm) {
        if (frm.doc.visit_date && frm.doc.visit_date < frappe.datetime.get_today()) {
            frappe.throw(__("Visit Date cannot be in the past"));
        }
    },
});
```

```python
# myapp/my_app/doctype/service_request/service_request.py
import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, getdate, today


class ServiceRequest(Document):
    def validate(self):
        # Only when the date changes: an old request must stay editable after its visit
        if self.visit_date and self.has_value_changed("visit_date") and getdate(self.visit_date) < getdate(today()):
            frappe.throw(_("Visit Date cannot be in the past"))

        for row in self.parts:
            row.amount = flt(row.qty) * flt(row.rate)
        self.total = sum(row.amount for row in self.parts)
```

- `request_type` runs from `refresh` too. Otherwise the field would have the wrong visibility when an existing document is opened.
- Dates in `frm.doc` are `YYYY-MM-DD` strings, so comparing them as strings is correct.
- The browser check blocks *every* save of a past request, while the controller blocks only a changed date. If users must edit old requests, limit the client check in the same way, or remove it and rely on the server's message.
- For a simple show/hide rule you need no script: set **Depends On** of `serial_no` to `eval:doc.request_type=="Repair"`.

## Exercise 7.2: Server Communication

```python
# myapp/api.py
import frappe


@frappe.whitelist()
def open_request_count(customer):
    # get_list applies the caller's permissions; get_all and db.count do not
    return frappe.get_list(
        "Service Request",
        filters={"customer": customer, "status": "Open"},
        fields=["count(name) as total"],
    )[0].total
```

```javascript
// service_request.js
frappe.ui.form.on("Service Request", {
    customer(frm) {
        frm.set_intro("");
        if (!frm.doc.customer) return;

        const customer = frm.doc.customer;
        frappe.call({
            method: "myapp.api.open_request_count",
            args: { customer },
            callback(r) {
                // The user may have picked another customer while this call was running
                if (frm.doc.customer !== customer) return;
                frm.set_intro(__("Open requests for this customer: {0}", [r.message]), "blue");
            },
        });
    },
});
```

## Exercise 7.3: Dynamic UI Manipulation

```python
# myapp/api.py
from frappe import _


@frappe.whitelist(methods=["POST"])
def close_request(name, note):
    doc = frappe.get_doc("Service Request", name)
    doc.check_permission("write")
    if doc.status == "Closed":
        frappe.throw(_("This request is already closed"))
    doc.status = "Closed"
    doc.resolution_note = note
    doc.save()
```

```javascript
// service_request.js
frappe.ui.form.on("Service Request", {
    refresh(frm) {
        if (frm.doc.status === "Closed" && frm.doc.resolution_note) {
            // set_intro renders HTML, so text typed by a user must be escaped
            frm.set_intro(frappe.utils.escape_html(frm.doc.resolution_note), "green");
        }
        if (frm.is_new() || frm.doc.status === "Closed") return;

        frm.add_custom_button(__("Close Request"), () => {
            frappe.prompt(
                { fieldname: "note", fieldtype: "Small Text", label: __("Resolution Note"), reqd: 1 },
                ({ note }) => {
                    frappe
                        .call({
                            method: "myapp.api.close_request",
                            args: { name: frm.doc.name, note },
                            freeze: true,
                        })
                        .then(() => frm.reload_doc());
                },
                __("Close Request")
            );
        });
    },
});

frappe.ui.form.on("Service Request Part", {
    qty: set_amount,
    rate: set_amount,
    parts_remove: set_total,
});

function set_amount(frm, cdt, cdn) {
    const row = locals[cdt][cdn];
    frappe.model.set_value(cdt, cdn, "amount", flt(row.qty) * flt(row.rate));
    set_total(frm);
}

function set_total(frm) {
    frm.set_value("total", (frm.doc.parts || []).reduce((sum, row) => sum + flt(row.amount), 0));
}
```

- **The button appears once** because Frappe clears custom buttons before each `refresh`. Adding it in `onload` would make it disappear after the first save.
- **`parts_remove`** is named after the table field, but it must be registered on the *child* DocType. Registered on Service Request, it never runs, and the total keeps the removed row until the next save.
- **The controller calculates the totals again** (Exercise 7.1). The client's sums are only for display while typing.
- **The `<b>test</b>` check** fails without `escape_html`: the note would be bold in the intro. The read-only Small Text field already shows it as text.
