# Chapter 30: Advanced Client-Side Scripting

## Overview

Client scripts in Frappe run in the browser and control form behavior, UI interactions, and user experience. This chapter covers advanced patterns including child table scripting, dynamic UI, custom dialogs, form overrides, and the full client-side API.

---

## 1. Form Events Reference

```javascript
// All standard form events
frappe.ui.form.on("Sales Order", {
    // Triggered when form is first loaded
    onload: function(frm) {
        frm.set_query("customer", function() {
            return { filters: { disabled: 0 } };
        });
    },

    // Triggered when form is refreshed (after save, load, etc.)
    refresh: function(frm) {
        if (frm.doc.docstatus === 1) {
            frm.add_custom_button(__("Create Invoice"), function() {
                frappe.model.open_mapped_doc({
                    method: "erpnext.selling.doctype.sales_order.sales_order.make_sales_invoice",
                    frm: frm,
                });
            }, __("Create"));
        }
    },

    // Field change events
    customer: function(frm) {
        if (frm.doc.customer) {
            frappe.db.get_value("Customer", frm.doc.customer, "payment_terms", (r) => {
                if (r && r.payment_terms) {
                    frm.set_value("payment_terms_template", r.payment_terms);
                }
            });
        }
    },

    // Before save
    before_save: function(frm) {
        if (!frm.doc.delivery_date) {
            frappe.throw(__("Delivery date is required"));
        }
    },

    // After save
    after_save: function(frm) {
        frappe.show_alert({ message: __("Saved"), indicator: "green" });
    },

    // Before submit: return a Promise to make the form wait.
    // Resolve to continue, reject to stop.
    // (frappe.confirm() itself returns a dialog, not a Promise, so returning it would not block anything.)
    before_submit: function(frm) {
        if (frm.doc.grand_total < 100000) return;
        return new Promise((resolve, reject) => {
            frappe.confirm(
                __("This order is above 100,000. Submit anyway?"),
                () => resolve(),
                () => reject()
            );
        });
    },

    // On submit
    on_submit: function(frm) {
        frappe.show_alert({ message: __("Order submitted"), indicator: "green" });
    },

    // Before cancel: same pattern
    before_cancel: function(frm) {
        return new Promise((resolve, reject) => {
            frappe.confirm(__("Cancel this order?"), () => resolve(), () => reject());
        });
    },

    // Timeline refresh
    timeline_refresh: function(frm) {
        // Custom timeline actions
    },
});
```

---

## 2. Dynamic UI Control

```javascript
frappe.ui.form.on("Sales Order", {
    // Defaults for a new document belong in onload, guarded by is_new().
    // Never call frm.set_value() unconditionally in refresh: refresh runs after
    // every load and save, so it would overwrite data and mark every form as unsaved.
    onload: function(frm) {
        if (frm.is_new() && !frm.doc.delivery_date) {
            frm.set_value(
                "delivery_date",
                frappe.datetime.add_days(frappe.datetime.get_today(), 7)
            );
        }
    },
    refresh: function(frm) {
        // Show/hide fields
        frm.toggle_display("discount_amount", frm.doc.apply_discount_on === "Grand Total");

        // Enable/disable fields
        frm.toggle_enable("customer", frm.doc.docstatus === 0);

        // Make field mandatory dynamically
        frm.toggle_reqd("delivery_date", frm.doc.order_type === "Sales");

        // Scroll to field
        frm.scroll_to_field("grand_total");

        // Focus on field. The input does not exist while the field is read-only.
        if (frm.is_new()) {
            frm.get_field("customer").input?.focus();
        }
    },

    order_type: function(frm) {
        // Conditional field visibility
        const is_maintenance = frm.doc.order_type === "Maintenance";
        frm.toggle_display("delivery_date", !is_maintenance);
        frm.toggle_reqd("delivery_date", !is_maintenance);
    },
});
```

---

## 3. Field Validation

```javascript
frappe.ui.form.on("Sales Order", {
    grand_total: function(frm) {
        if (frm.doc.grand_total < 0) {
            frappe.msgprint({
                title: __("Invalid Amount"),
                message: __("Grand total cannot be negative"),
                indicator: "red",
            });
            frm.set_value("grand_total", 0);
        }
    },

    delivery_date: function(frm) {
        if (frm.doc.delivery_date < frm.doc.transaction_date) {
            frappe.msgprint(__("Delivery date cannot be before order date"));
            frm.set_value("delivery_date", frm.doc.transaction_date);
        }
    },

    customer: function(frm) {
        if (!frm.doc.customer) return;

        // Async validation
        frappe.call({
            method: "frappe.client.get_value",
            args: {
                doctype: "Customer",
                filters: { name: frm.doc.customer },
                fieldname: ["disabled"],
            },
            callback: function(r) {
                if (r.message && r.message.disabled) {
                    frappe.msgprint(__("This customer is disabled"));
                    frm.set_value("customer", "");
                }
            },
        });
    },
});
```

---

## 4. API Calls from Client Scripts

```javascript
// Standard frappe.call
frappe.call({
    method: "myapp.api.get_customer_data",
    args: { customer: frm.doc.customer },
    freeze: true,
    freeze_message: __("Loading..."),
    callback: function(r) {
        if (r.message) {
            frm.set_value("payment_terms_template", r.message.payment_terms);
        }
    },
    error: function(r) {
        frappe.msgprint(__("Failed to load customer data"));
    },
});

// Promise-based with frappe.xcall
async function loadCustomerData(customer) {
    try {
        const data = await frappe.xcall("myapp.api.get_customer_data", { customer });
        return data;
    } catch (err) {
        frappe.msgprint(__("Error: {0}", [err.message]));
    }
}

// frappe.db shortcuts
frappe.db.get_value("Customer", frm.doc.customer, "customer_group", (r) => {
    console.log(r.customer_group);
});

frappe.db.get_doc("Customer", frm.doc.customer).then((doc) => {
    console.log(doc.customer_name);
});

frappe.db.get_list("Sales Order", {
    filters: { customer: frm.doc.customer, docstatus: 1 },
    fields: ["name", "grand_total"],
    limit: 10,
}).then((orders) => {
    console.log(orders);
});

frappe.db.exists("Customer", frm.doc.customer).then((exists) => {
    if (!exists) frappe.throw(__("Customer not found"));
});
```

---

## 5. Custom Dialogs

```javascript
// Simple confirm dialog
frappe.confirm(
    __("Are you sure you want to proceed?"),
    function() {
        // On Yes
        frappe.msgprint(__("Confirmed!"));
    },
    function() {
        // On No (optional)
        frappe.msgprint(__("Cancelled"));
    }
);

// Prompt dialog (single input)
frappe.prompt(
    { label: __("Reason"), fieldtype: "Small Text", reqd: 1 },
    function(values) {
        console.log(values.value);
    },
    __("Enter Reason"),
    __("Submit")
);

// Full dialog with multiple fields
let d = new frappe.ui.Dialog({
    title: __("Create Delivery"),
    fields: [
        {
            label: __("Delivery Date"),
            fieldname: "delivery_date",
            fieldtype: "Date",
            reqd: 1,
            default: frappe.datetime.add_days(frappe.datetime.get_today(), 3),
        },
        {
            label: __("Warehouse"),
            fieldname: "warehouse",
            fieldtype: "Link",
            options: "Warehouse",
            reqd: 1,
        },
        { fieldtype: "Column Break" },
        {
            label: __("Notes"),
            fieldname: "notes",
            fieldtype: "Small Text",
        },
    ],
    primary_action_label: __("Create"),
    primary_action: function(values) {
        frappe.call({
            method: "myapp.api.create_delivery",
            args: {
                sales_order: frm.doc.name,
                delivery_date: values.delivery_date,
                warehouse: values.warehouse,
                notes: values.notes,
            },
            callback: function(r) {
                if (r.message) {
                    frappe.msgprint(__("Delivery {0} created", [r.message]));
                    d.hide();
                    frm.reload_doc();
                }
            },
        });
    },
});

d.show();

// Access dialog fields
d.set_value("warehouse", "Main Warehouse");
let warehouse = d.get_value("warehouse");
```

---

## 6. Child Table (Child DocType) Scripting

### Python/JS Interaction

```javascript
// A plain helper function: call it directly from the handlers below
function update_total_qty(frm) {
    const total = (frm.doc.items || []).reduce((sum, row) => sum + (row.qty || 0), 0);
    frm.set_value("total_qty", total);
}
// Listen to child table events
frappe.ui.form.on("Sales Order Item", {
    // When a row is added
    items_add: function(frm, cdt, cdn) {
        let row = locals[cdt][cdn];
        row.warehouse = frm.doc.set_warehouse;
        frm.refresh_field("items");
    },

    // When a row is removed
    items_remove: function(frm, cdt, cdn) {
        update_total_qty(frm);
    },

    // Field change in child row
    item_code: function(frm, cdt, cdn) {
        let row = locals[cdt][cdn];
        if (!row.item_code) return;

        frappe.db.get_value("Item", row.item_code, ["item_name", "description", "stock_uom"], (r) => {
            frappe.model.set_value(cdt, cdn, {
                item_name: r.item_name,
                description: r.description,
                uom: r.stock_uom,
            });
        });
    },

    qty: function(frm, cdt, cdn) {
        let row = locals[cdt][cdn];
        frappe.model.set_value(cdt, cdn, "amount", row.qty * row.rate);
        update_total_qty(frm);
    },

    rate: function(frm, cdt, cdn) {
        let row = locals[cdt][cdn];
        frappe.model.set_value(cdt, cdn, "amount", row.qty * row.rate);
    },
});
```

### Child Table Philosophy

```javascript
// CDT = Child DocType name (e.g., "Sales Order Item")
// CDN = Child Document Name (unique row identifier)

// Get row data
let row = locals[cdt][cdn];

// Set value in child row
frappe.model.set_value(cdt, cdn, "fieldname", value);

// Set multiple values
frappe.model.set_value(cdt, cdn, {
    qty: 10,
    rate: 100,
    amount: 1000,
});

// Add a new row
let new_row = frm.add_child("items");
new_row.item_code = "ITEM-001";
new_row.qty = 5;
frm.refresh_field("items");

// Remove a row
frm.get_field("items").grid.get_row(cdn).remove();

// Get all rows
let all_rows = frm.doc.items;

// Loop through rows
frm.doc.items.forEach((row) => {
    console.log(row.item_code, row.qty);
});

// Filter rows
let filtered = frm.doc.items.filter((row) => row.qty > 0);
```

---

## 7. List View Customization

```javascript
// myapp/public/js/sales_order_list.js
// ERPNext has already defined settings for this list. Extend that object: assigning a new
// one would drop ERPNext's add_fields and menu actions.
const so_list = (frappe.listview_settings["Sales Order"] ||= {});
const erpnext_onload = so_list.onload;

Object.assign(so_list, {
    // Add indicator colors (this one does replace ERPNext's)
    get_indicator: function(doc) {
        if (doc.status === "Completed") return [__("Completed"), "green", "status,=,Completed"];
        if (doc.status === "Cancelled") return [__("Cancelled"), "red", "status,=,Cancelled"];
        if (doc.status === "Draft") return [__("Draft"), "orange", "status,=,Draft"];
        return [__(doc.status), "blue"];
    },

    // Add custom buttons to list
    onload: function(listview) {
        erpnext_onload?.(listview);
        listview.page.add_action_item(__("Bulk Approve"), function() {
            let selected = listview.get_checked_items();
            if (!selected.length) {
                frappe.msgprint(__("Please select at least one order"));
                return;
            }
            frappe.call({
                method: "myapp.api.bulk_approve_orders",
                args: { orders: selected.map((d) => d.name) },
                callback: function() {
                    listview.refresh();
                },
            });
        });
    },

    // Format columns
    formatters: {
        grand_total: function(value, df, doc) {
            return `<b>${format_currency(value, doc.currency)}</b>`;
        },
    },

    // Add row buttons
    button: {
        show: function(doc) {
            return doc.docstatus === 1 && doc.status !== "Completed";
        },
        get_label: function() {
            return __("Complete");
        },
        get_description: function(doc) {
            return __("Mark {0} as completed", [doc.name]);
        },
        action: function(doc) {
            frappe.call({
                method: "myapp.api.complete_order",
                args: { order: doc.name },
                callback: function() {
                    cur_list.refresh();
                },
            });
        },
    },
});
```

---

## 8. Make Form Read-Only

```javascript
frappe.ui.form.on("Sales Order", {
    refresh: function(frm) {
        // Make entire form read-only based on condition
        if (frm.doc.status === "Completed") {
            frm.set_read_only();
            frm.disable_save();
        }

        // Make specific fields read-only
        if (frm.doc.docstatus === 1) {
            frm.set_df_property("customer", "read_only", 1);
            frm.set_df_property("delivery_date", "read_only", 1);
        }

        // Make child table read-only
        frm.set_df_property("items", "read_only", frm.doc.docstatus !== 0);
    },
});
```

---

## 9. Adding to an Existing Form Script

`frappe.ui.form.on()` **adds** a handler; it never replaces the ones already registered. ERPNext's own `refresh` logic for Sales Order still runs. So there is nothing to "save and call" — just register your handler:

```javascript
// In a file registered through doctype_js in hooks.py
frappe.ui.form.on("Sales Order", {
    refresh: function(frm) {
        // Runs in addition to ERPNext's refresh handlers
        frm.add_custom_button(__("My Custom Action"), function() {
            // custom action
        });
    },
});
```

Do not try to wrap the existing handlers by reading `frappe.ui.form.handlers["Sales Order"]["refresh"]` and calling them from your own handler: your handler is appended to that same array, so it would call itself without end.

Order matters if you want to undo something core did: handlers registered with `frappe.ui.form.on()` run in registration order, and methods of ERPNext's controller classes (`frm.cscript.refresh`) run **after** all of them. A button added by such a class therefore cannot be removed from your `refresh` handler; hide the feature through permissions or settings instead.

---

## 10. Creating Related Documents

```javascript
// Create a related document from a form button
frappe.ui.form.on("Sales Order", {
    refresh: function(frm) {
        if (frm.doc.docstatus === 1) {
            frm.add_custom_button(__("Create Purchase Order"), function() {
                frappe.model.open_mapped_doc({
                    method: "myapp.api.make_purchase_order",
                    frm: frm,
                });
            }, __("Create"));
        }
    },
});
```

```python
# myapp/api.py
import frappe
from frappe.model.mapper import get_mapped_doc

@frappe.whitelist()
def make_purchase_order(source_name, target_doc=None):
    # get_mapped_doc checks that the caller may read the source document
    def set_missing_values(source, target):
        target.run_method("set_missing_values")

    return get_mapped_doc(
        "Sales Order",
        source_name,
        {
            "Sales Order": {
                "doctype": "Purchase Order",
                "field_no_map": ["customer", "customer_name"],
                "validation": {"docstatus": ["=", 1]},
            },
            "Sales Order Item": {
                "doctype": "Purchase Order Item",
                "field_map": {
                    "name": "sales_order_item",
                    "parent": "sales_order",
                    "delivery_date": "schedule_date",
                },
                # The selling price and discounts must not become the buying price
                "field_no_map": [
                    "rate", "price_list_rate", "discount_percentage", "discount_amount",
                    "pricing_rules", "margin_type", "margin_rate_or_amount", "item_tax_template",
                ],
            },
        },
        target_doc,
        set_missing_values,
    )
```

Fields with the same name in source and target (`item_code`, `qty`, `uom`, …) are copied automatically; `field_map` is only for fields whose names differ, and `field_no_map` lists the ones that must not be copied. The user picks the supplier on the new Purchase Order.

---

## 11. Form Field `$wrapper` and Custom HTML

```javascript
frappe.ui.form.on("Sales Order", {
    refresh: function(frm) {
        // refresh runs many times: remove what a previous refresh added
        let field = frm.get_field("customer");
        let $wrapper = field.$wrapper;
        $wrapper.find(".custom-info").remove();

        // Escape document values before putting them into HTML
        const since = frappe.utils.escape_html(frm.doc.custom_customer_since || __("N/A"));
        $wrapper.append(
            `<div class="custom-info text-muted small">${__("Customer since")}: ${since}</div>`
        );

        // Render custom HTML in a HTML field
        frm.get_field("custom_html_field").$wrapper.html(`
            <div class="frappe-card">
                <h5>Summary</h5>
                <p>Total Items: ${frm.doc.items ? frm.doc.items.length : 0}</p>
                <p>Grand Total: ${format_currency(frm.doc.grand_total)}</p>
            </div>
        `);
    },
});
```

---

## 12. Quick Entry Dialog Customization

The Quick Entry dialog (the small form shown when you create a record from a Link field) is **not** a `frappe.ui.form.Form`. Form scripts registered with `frappe.ui.form.on()` — `onload`, `refresh`, `set_query` — do not run in it.

Frappe looks for a class named `frappe.ui.form.<DocTypeWithoutSpaces>QuickEntryForm` and uses it instead of the default. Define one in your **app bundle** (not in the DocType's form script — Quick Entry can open from any page):

```javascript
// part of myapp.bundle.js
frappe.provide("frappe.ui.form");

frappe.ui.form.RentalItemQuickEntryForm = class RentalItemQuickEntryForm extends (
    frappe.ui.form.QuickEntryForm
) {
    render_dialog() {
        super.render_dialog();

        // Defaults
        this.dialog.set_value("status", "Available");

        // Link filter that depends on another field of the dialog
        this.dialog.fields_dict.sub_category.get_query = () => ({
            filters: { parent_category: this.dialog.get_value("category") },
        });

        // Clear the dependent field when its parent changes
        this.dialog.fields_dict.category.df.onchange = () => {
            this.dialog.set_value("sub_category", "");
        };
    }
};
```

ERPNext does the same for its own DocTypes (for example `frappe.ui.form.CustomerQuickEntryForm`).

```javascript
// Open a new document with preset values (Quick Entry if the DocType allows it)
frappe.new_doc("Customer", {
    customer_name: "New Customer",
    customer_group: "Commercial",
});
```

---

## 13. Refresh Operations

```javascript
// Reload the current document
frm.reload_doc();

// Refresh a specific field
frm.refresh_field("items");
frm.refresh_field("grand_total");

// Refresh multiple fields
["items", "taxes", "grand_total"].forEach((f) => frm.refresh_field(f));

// Refresh entire form
frm.refresh();

// Run the handlers registered for a field or event
frm.trigger("customer");

// Refresh list view
if (cur_list) cur_list.refresh();
```

---

## 14. Custom Jinja Filters (Server-Side)

Not client scripting, but frequently needed alongside it for print formats and web templates.

```python
# myapp/jinja_filters.py
def format_phone(value):
    """Format phone number: 1234567890 → (123) 456-7890"""
    if not value:
        return ""
    digits = "".join(filter(str.isdigit, str(value)))
    if len(digits) == 10:
        return f"({digits[:3]}) {digits[3:6]}-{digits[6:]}"
    return value

def currency_words(value, currency="USD"):
    """Convert number to words: 1500 → One Thousand Five Hundred"""
    # Implementation
    pass

def truncate_text(value, length=50):
    """Truncate text to given length"""
    if not value:
        return ""
    return value[:length] + "..." if len(value) > length else value
```

```python
# hooks.py
jinja = {
    "filters": [
        "myapp.jinja_filters.format_phone",
        "myapp.jinja_filters.currency_words",
        "myapp.jinja_filters.truncate_text",
    ]
}
```

```html
<!-- Use in print format or web template -->
{{ doc.phone | format_phone }}
{{ doc.grand_total | currency_words }}
{{ doc.description | truncate_text(100) }}
```

---

## 15. Language Toggle in Navbar

```python
# hooks.py
app_include_js = ["/assets/myapp/js/language_toggle.js"]
```

```javascript
// myapp/public/js/language_toggle.js
$(document).on("toolbar_setup", function() {
    const languages = [
        { code: "en", label: "English" },
        { code: "ar", label: "العربية" },
    ];

    const current_lang = frappe.boot.lang || "en";

    let dropdown_items = languages.map((lang) => `
        <li>
            <a class="dropdown-item" href="#" data-lang="${lang.code}">
                ${lang.label} ${current_lang === lang.code ? "✓" : ""}
            </a>
        </li>
    `).join("");

    $(".navbar-nav").append(`
        <li class="nav-item dropdown">
            <a class="nav-link dropdown-toggle" data-toggle="dropdown" href="#">
                🌐 ${current_lang.toUpperCase()}
            </a>
            <ul class="dropdown-menu">${dropdown_items}</ul>
        </li>
    `);

    $(document).on("click", "[data-lang]", function(e) {
        e.preventDefault();
        const lang = $(this).data("lang");
        frappe.call({
            method: "frappe.client.set_value",
            args: {
                doctype: "User",
                name: frappe.session.user,
                fieldname: "language",
                value: lang,
            },
            callback: function() {
                window.location.reload();
            },
        });
    });
});
```

---

## 16. Keyboard Shortcuts

```javascript
// Register a custom keyboard shortcut (in your app bundle)
frappe.ui.keys.add_shortcut({
    shortcut: "alt+shift+d",
    action: function() {
        // cur_frm is acceptable here: this code runs outside any form handler
        if (!cur_frm || cur_frm.is_new()) return;
        cur_frm.copy_doc();
    },
    description: __("Duplicate current document"),
    ignore_inputs: true,
});
```

- Leave out `page` to make the shortcut global, or pass a page **object** (for example `frm.page`) to limit it to that page. A string such as `"Form"` does not work.
- Registered shortcuts with a description are listed in the keyboard shortcuts dialog (Help → Keyboard Shortcuts).

---

## 17. Removing the "New" / "Add" Button from List View

To prevent users from creating records directly from a DocType's list view (e.g., when records should only be created from another DocType):

**Create `your_doctype_list.js`** in the DocType's folder:

```javascript
// apps/your_app/your_app/your_module/doctype/your_doctype/your_doctype_list.js

frappe.listview_settings["Your Doctype"] = {
    onload(listview) {
        listview.can_create = false;              // keeps it away on later refreshes
        listview.page.clear_primary_action();     // removes the button already drawn
    }
};
```

- This is UI-only — it does **not** restrict creation through the API or from scripts
- To really prevent creation, remove the Create permission in Role Permissions, or reject it in the controller's `validate()`

---

## 18. Preventing Auto-Save After File Attachment

By default, Frappe saves the document as soon as a file is uploaded into an `Attach` field (see `on_upload_complete` in `frappe/public/js/frappe/form/controls/attach.js`). With several attach fields this causes several saves.

This is a JavaScript monkey patch (Chapter 24 explains the trade-offs). Patch the one method on the prototype instead of redefining the class: subclasses such as `ControlAttachImage` then inherit the change, and you do not have to copy any other core code.

**Step 1:** Add this to a file that is part of your app bundle:

```javascript
// Replaces ControlAttach.on_upload_complete (checked against Frappe v14 and v15).
// The only difference from core: the document is not saved automatically.
frappe.ui.form.ControlAttach.prototype.on_upload_complete = async function (attachment) {
    if (this.frm) {
        await this.parse_validate_and_set_in_model(attachment.file_url);
        this.frm.attachments.update_attachment(attachment);
    }
    this.set_value(attachment.file_url);
};
```

**Step 2:** `bench build --app your_app`, then reload.

The form now shows "Not Saved" after an upload and the user saves once. This patch applies to every Attach field on the site. Because it replaces a core method, compare it with `attach.js` after every Frappe upgrade.

---

## Best Practices

1. **Call shared logic as plain functions** — `frm.trigger("x")` only runs handlers registered under the name `x`; triggering a name nobody registered silently does nothing
2. **Always check `frm.doc.docstatus`** before showing action buttons
3. **Use `frappe.xcall()` for async/await** instead of nested callbacks
4. **Never call `frm.set_value()` unconditionally in `refresh`**
5. **Use `locals[cdt][cdn]`** to access child row data in child table events
6. **Never use `cur_frm` inside form event handlers** — use the `frm` parameter
7. **Make `refresh` code repeatable** — remove what you added last time before adding it again
8. **Escape document values** (`frappe.utils.escape_html`) before inserting them into HTML
9. **Client-side checks are for convenience only** — repeat every rule on the server

---

## Exercises

Try each exercise yourself first, then compare with the [solutions](SOLUTIONS.md).

**Exercise 30.1 — Confirmation that really blocks.**
Starting state: a submittable DocType whose form script has `before_submit(frm) { return frappe.confirm("Sure?"); }`; the document is submitted whatever the user answers.
Acceptance criteria:
- Answering "No" leaves the document in Draft.
- Answering "Yes" submits it.
- The same rule is also enforced on the server, so submitting through the API without the confirmation still applies whatever condition you chose.

**Exercise 30.2 — Child table totals.**
Starting state: a parent DocType with a child table (`qty`, `rate`, `amount`) and a read-only `total` field; no client script.
Acceptance criteria:
- Changing `qty` or `rate` updates the row's `amount` and the parent's `total` immediately.
- Deleting a row updates `total`.
- Opening an existing document does not mark it as "Not Saved".

**Exercise 30.3 — Quick Entry with a dependent filter.**
Starting state: a DocType with Quick Entry enabled and two Link fields where the second should be filtered by the first; in the full form this already works through `set_query`.
Acceptance criteria:
- The filter also works in the Quick Entry dialog opened from a Link field on a different DocType's form.
- Changing the first field clears the second.
- No code was added to the DocType's own form script to achieve this.
