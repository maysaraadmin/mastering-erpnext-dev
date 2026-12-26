# Chapter 7: Client-Side Mastery with JavaScript

## 🎯 Learning Objectives

By the end of this chapter, you will master:

- **Where** client code lives and how `frappe.ui.form.on` handlers receive the form (`frm`)
- **Which** form and field events exist and when each one fires
- **How** to call the server with `frappe.call` and read the result from `r.message`
- **How** to change the form dynamically: visibility, link filters, child tables, buttons, dialogs
- **How** to customise list views and insert HTML without opening XSS holes
- **Why** client-side checks and read-only fields are never a substitute for server-side rules

## 📚 Chapter Topics

### 7.1 Understanding the Frappe Client-Side Architecture

The Desk is a single-page application. When you open a document, the browser loads the DocType's metadata and the document's data once, builds the form from the metadata, and then runs your **client scripts** in response to events (form loaded, field changed, button clicked). Client scripts shape the user experience; they are not a security boundary. Anything that must hold (validation, permissions, calculations that matter) also has to be enforced on the server (Chapter 5).

#### Where Client Code Lives

| Location | Use for |
|----------|---------|
| `<doctype>.js` next to the DocType's JSON | Forms of DocTypes that belong to your app |
| `doctype_js = {"Sales Order": "public/js/sales_order.js"}` in `hooks.py` | Extending forms of DocTypes from other apps |
| `<doctype>_list.js` next to the JSON, or the `doctype_list_js` hook | List view settings (section 7.9) |
| **Client Script** DocType (in the UI) | Site-specific tweaks that are not shipped in an app |
| `app_include_js` in `hooks.py` | Code that must load on every Desk page |

#### The Objects You Work With

- **`frm`** — the form. Every event handler receives it. `frm.doc` is the document being edited (a plain object), `frm.doctype` and `frm.docname` identify it, `frm.fields_dict.<fieldname>` is the field's control, `frm.is_new()` tells you whether it has been saved.
- **`locals[doctype][name]`** — the client-side store of all loaded documents, including child rows.
- **`cur_frm`** — a global pointing at the form currently on screen. Avoid it in handlers (use the `frm` you are given): it is wrong as soon as two forms are involved, e.g. in a quick-entry dialog.
- **`frappe.call`, `frappe.db`, `frappe.model`, `frappe.ui`** — server calls, simple reads, document helpers and UI widgets.

#### `frappe.ui.form.on` vs the Legacy `cur_frm.cscript`

Register handlers with `frappe.ui.form.on(doctype, { event(frm) {} })`. You will still meet the legacy `cur_frm.cscript.xxx = function(doc, cdt, cdn)` style in old customisations; do not write new code that way.

```javascript
// ❌ Legacy — cur_frm.cscript pattern
cur_frm.cscript.customer = function(doc, cdt, cdn) {
    // handle customer field change
};

// ✅ frappe.ui.form.on pattern
frappe.ui.form.on('Sales Order', {
    customer(frm) {
        // handle customer field change
    },
    refresh(frm) {
        // handle refresh
    }
});
```

Key differences:
- Handlers receive `frm` (the form object) — not `doc, cdt, cdn`; `frm.doc` is the document
- Several scripts can register handlers for the same event and all of them run (the legacy style overwrites)
- Child table events are registered on the **child DocType**: `frappe.ui.form.on('Sales Order Item', { item_code(frm, cdt, cdn) {} })`

`frappe.provide('my_app.utils')` is unrelated to events: it only creates a namespace object (`window.my_app.utils`) to hang your own functions on.

### 7.2 Form Events

#### Event Lifecycle

| Event | Fires | Typical use |
|-------|-------|-------------|
| `setup` | Once, when the form for this DocType is first created | `frm.set_query(...)`, one-time setup |
| `onload` | When a document is loaded into the form | Defaults for new documents |
| `refresh` | Every time the form is (re)drawn: after load, save, submit, reload | Custom buttons, show/hide fields, intro messages |
| `onload_post_render` | After the first render of a loaded document | Things that need the rendered fields |
| `validate` | When the user saves, before the request is sent | Client-side checks; set `frappe.validated = false` to stop |
| `before_save` / `after_save` | Around the save request | Last-minute values / feedback |
| `before_submit` / `on_submit` | Around submit | Checks / feedback |
| `before_cancel` / `after_cancel` | Around cancel | Checks / feedback |

There is no client-side `on_cancel` event (that name is a server-side controller hook).

```javascript
frappe.ui.form.on('Sales Order', {
    setup(frm) {
        // Link field filters are set once
        frm.set_query('customer', () => ({ filters: { disabled: 0 } }));
    },

    onload(frm) {
        if (frm.is_new() && !frm.doc.delivery_date) {
            frm.set_value('delivery_date', frappe.datetime.add_days(frappe.datetime.get_today(), 7));
        }
    },

    refresh(frm) {
        // The toolbar is rebuilt on every refresh, so buttons are added here (not in setup)
        if (frm.doc.docstatus === 1) {
            frm.add_custom_button(__('Send Reminder'), () => send_reminder(frm));
        }
        frm.toggle_display('po_date', !!frm.doc.po_no);
    },

    validate(frm) {
        if (frm.doc.delivery_date && frm.doc.delivery_date < frm.doc.transaction_date) {
            frappe.msgprint(__('Delivery date cannot be before the order date'));
            frappe.validated = false;   // stops the save
        }
    },

    after_save(frm) {
        frappe.show_alert({ message: __('Saved'), indicator: 'green' });
    }
});
```

Frappe sets `frappe.validated = true` before it runs the `validate` handlers; your code only ever sets it to `false`.

#### Handlers and Asynchronous Work

Handlers for one event run one after another. After each handler Frappe waits for the Promise it returned or, if it returned nothing, for any server calls it started. A `frappe.call` inside `validate` therefore finishes before the save continues. Other asynchronous things (a `frappe.confirm` dialog, a `setTimeout`) are only waited for when the handler returns a Promise that resolves when they are done.

See `client_scripts/form_events.js` for a longer example.

### 7.3 Field Events

#### Field Change Events

A handler named after a field runs when that field's value changes, whether the user typed it or code called `frm.set_value`.

```javascript
frappe.ui.form.on('Sales Order', {
    transaction_date(frm) {
        if (frm.doc.transaction_date) {
            frm.set_value('delivery_date', frappe.datetime.add_days(frm.doc.transaction_date, 7));
        }
    },

    order_type(frm) {
        // Run another handler explicitly
        frm.trigger('refresh');
    }
});
```

- `frm.set_value(fieldname, value)` (or `frm.set_value({a: 1, b: 2})`) updates the document, redraws the field, triggers its change handler and returns a Promise.
- Assigning `frm.doc.fieldname = value` directly does none of that; if you do it, call `frm.refresh_field('fieldname')` yourself.

For simple "copy a value from the linked document" cases you need no script at all: set **Fetch From** on the field (Chapter 4).

#### Child Table Field Events

Child table scripting uses a three-argument pattern: `frm`, `cdt` (child doctype name), and `cdn` (child document name). The row data lives in `locals[cdt][cdn]`.

```javascript
// Register events on the child doctype, not the parent
frappe.ui.form.on("Sales Order Item", {
    item_code: function(frm, cdt, cdn) {
        let row = locals[cdt][cdn];  // Get the specific row
        if (!row.item_code) return;

        frappe.db.get_value("Item", row.item_code, ["item_name", "standard_rate", "stock_uom"], (r) => {
            // set_value on a row also refreshes the grid cell and triggers that field's handler
            frappe.model.set_value(cdt, cdn, "item_name", r.item_name);
            frappe.model.set_value(cdt, cdn, "rate", r.standard_rate || 0);
            frappe.model.set_value(cdt, cdn, "uom", r.stock_uom);
        });
    },

    qty: function(frm, cdt, cdn) {
        let row = locals[cdt][cdn];
        frappe.model.set_value(cdt, cdn, "amount", (row.qty || 0) * (row.rate || 0));
        calculate_total(frm);
    },

    // Without this handler the amount goes stale when only the rate changes
    rate: function(frm, cdt, cdn) {
        let row = locals[cdt][cdn];
        frappe.model.set_value(cdt, cdn, "amount", (row.qty || 0) * (row.rate || 0));
        calculate_total(frm);
    },

    // Row add/remove events use the table's fieldname + "_add" / "_remove"
    items_add: function(frm, cdt, cdn) {
        // Set defaults for new rows
        frappe.model.set_value(cdt, cdn, "warehouse", frm.doc.set_warehouse);
    },

    items_remove: function(frm) {
        calculate_total(frm);
    }
});

function calculate_total(frm) {
    let total = (frm.doc.items || []).reduce((sum, row) => sum + (row.amount || 0), 0);
    frm.set_value("total", total);
}
```

The examples in this chapter use Sales Order because its fields are familiar. ERPNext's own Sales Order script already fetches item details and calculates totals (and the server recalculates them on save), so apply these patterns to your own DocTypes rather than pasting them onto Sales Order.

See `client_scripts/field_validation.js` for validation patterns.

### 7.4 Server Communication with frappe.call

#### Basic frappe.call Usage

`frappe.call` sends a POST request to a whitelisted Python function. Whatever the function returns arrives in **`r.message`**.

```python
# my_app/api.py
import frappe

@frappe.whitelist()
def get_open_order_count(customer):
    # get_list applies the caller's permissions
    return len(frappe.get_list("Sales Order", filters={"customer": customer, "docstatus": 0}))
```

```javascript
frappe.call({
    method: 'my_app.api.get_open_order_count',
    args: { customer: frm.doc.customer },
    freeze: true,                               // block the UI while waiting
    freeze_message: __('Checking orders...'),
    callback(r) {
        frappe.msgprint(__('Open orders: {0}', [r.message]));
    },
    error() {
        // Runs when the request fails. Frappe has already shown the server's error message.
    }
});
```

#### Promises and Shortcuts

```javascript
// frappe.call returns a Promise that resolves with r
const r = await frappe.call({ method: 'my_app.api.get_open_order_count', args: { customer } });
console.log(r.message);

// frappe.xcall resolves with r.message directly
const count = await frappe.xcall('my_app.api.get_open_order_count', { customer });

// Call a whitelisted method of the document's controller (sends frm.doc)
frm.call('calculate_total', { multiplier: 1.5 }).then(r => frm.refresh());

// Simple reads without writing a server method (permissions apply)
frappe.db.get_value('Customer', frm.doc.customer, ['customer_group', 'territory'])
    .then(r => console.log(r.message.customer_group));

const orders = await frappe.db.get_list('Sales Order', {
    fields: ['name', 'grand_total'],
    filters: { customer: frm.doc.customer, docstatus: 1 },
    limit: 10
});

// frappe.db.exists returns a Promise, not a boolean
if (await frappe.db.exists('Customer', 'CUST-001')) { /* ... */ }
```

Fetch what you need in one call instead of one call per field or per row, and do the work that changes data in a single server method (one request, one transaction) rather than a chain of client-side `set_value` calls.

See `client_scripts/api_calls.js` for more patterns (error handling, sequences, batches, progress through realtime events).

### 7.5 Dynamic UI Manipulation

#### Field Visibility and Dependencies

Prefer the declarative field properties **Display Depends On**, **Mandatory Depends On** and **Read Only Depends On** (e.g. `eval:doc.customer_type=="Company"`): they need no script and are applied consistently. Use script when the rule cannot be expressed that way:

```javascript
frappe.ui.form.on('Customer', {
    refresh(frm) {
        toggle_company_fields(frm);
    },
    customer_type(frm) {
        toggle_company_fields(frm);
    }
});

function toggle_company_fields(frm) {
    const is_company = frm.doc.customer_type === 'Company';
    frm.toggle_display('tax_id', is_company);     // show / hide
    frm.toggle_reqd('tax_id', is_company);        // mandatory or not
    frm.toggle_enable('website', is_company);     // editable or read-only

    // Any other property of a field
    frm.set_df_property('tax_id', 'description', is_company ? __('Company tax number') : '');

    // A Section Break is hidden the same way, by its fieldname:
    // frm.toggle_display('my_section_break', is_company);
}
```

#### Filtering Link Fields

```javascript
frappe.ui.form.on("Sales Order", {
    setup: function(frm) {
        // Link field on the form
        frm.set_query("customer", () => ({ filters: { disabled: 0 } }));

        // Link field inside a child table: (fieldname, table fieldname, function)
        frm.set_query("item_code", "items", function() {
            return {
                filters: { is_sales_item: 1, disabled: 0 }
            };
        });

        // The function runs every time the dropdown opens, so it can use current values
        frm.set_query("contact_person", () => ({
            query: "frappe.contacts.doctype.contact.contact.contact_query",
            filters: { link_doctype: "Customer", link_name: frm.doc.customer }
        }));
    }
});
```

`setup` is the right place for your own DocTypes. On ERPNext's transaction forms (Sales Order, Purchase Order and so on), ERPNext sets its own filters for `customer`, `supplier`, `item_code` and other fields later, while a new form loads, and silently replaces yours. There, call `set_query` in `onload_post_render`. Your filter then replaces ERPNext's, so repeat the conditions you still need, such as `has_variants: 0` for items.

#### Child Table Manipulation

```javascript
// Add a row with data
frm.add_child("items", { item_code: "ITEM-001", qty: 5, rate: 100 });
frm.refresh_field("items");

// Remove all rows
frm.clear_table("items");
frm.refresh_field("items");

// Change a value in an existing row (refreshes the cell, triggers its handler)
frappe.model.set_value(row.doctype, row.name, "qty", 10);

// Show / hide a column of the grid
frm.fields_dict.items.grid.toggle_display("warehouse", show_warehouse);
```

**Duplicate check in child table:**

```javascript
frappe.ui.form.on("Sales Order Item", {
    item_code: function(frm, cdt, cdn) {
        let row = locals[cdt][cdn];
        if (!row.item_code) return;

        let duplicates = frm.doc.items.filter(r => r.item_code === row.item_code && r.name !== row.name);
        if (duplicates.length > 0) {
            frappe.msgprint(__("Item {0} is already in the table.", [row.item_code]));
            frappe.model.set_value(cdt, cdn, "item_code", "");
        }
    }
});
```

See `client_scripts/dynamic_ui.js` for more.

### 7.6 Custom Buttons and Actions

**`frm.add_custom_button(label, action, group)`** adds a button to the form toolbar. Buttons with the same group appear together in a dropdown. Add buttons in `refresh`: the toolbar is cleared and rebuilt on every refresh.

```javascript
frappe.ui.form.on("Sales Order", {
    refresh: function(frm) {
        if (frm.is_new()) return;

        // Simple button
        frm.add_custom_button(__("Send Reminder"), function() {
            frappe.call({
                method: "my_app.api.send_reminder",
                args: { sales_order: frm.doc.name },
                callback: () => frappe.show_alert(__("Reminder sent"))
            });
        });

        if (frm.doc.docstatus === 1) {
            // Grouped buttons (appear in a "Create" dropdown): third argument = group
            frm.add_custom_button(__("Sales Invoice"), function() {
                frappe.model.open_mapped_doc({
                    method: "erpnext.selling.doctype.sales_order.sales_order.make_sales_invoice",
                    frm: frm
                });
            }, __("Create"));

            // Highlight the group as the primary action
            frm.page.set_inner_btn_group_as_primary(__("Create"));
        }

        // add_custom_button returns the button as a jQuery object
        frm.add_custom_button(__("Approve"), function() {
            // action
        }).addClass("btn-success");
    }
});
```

The third argument is the **group label**; it is not a CSS class.

**Remove a custom button:**

```javascript
frm.remove_custom_button(__("Send Reminder"));
// Or remove from a group:
frm.remove_custom_button(__("Sales Invoice"), __("Create"));
```

**`frm.custom_make_buttons`** does not create buttons. It maps a DocType to the label of a button you added, so that the **+** next to that DocType in the form's Connections dashboard clicks your button instead of opening an empty new document:

```javascript
frappe.ui.form.on("Sales Order", {
    setup: function(frm) {
        frm.custom_make_buttons = {
            "Sales Invoice": "Sales Invoice"   // DocType: label of the custom button
        };
    }
});
```

Whether a button is shown is only a hint to the user. The server method it calls must check permissions and the document's state itself.

### 7.7 Dialogs and Modals

`frappe.ui.Dialog` creates modal dialogs with form fields. It's the standard way to collect user input before performing an action.

```javascript
frappe.ui.form.on("Sales Order", {
    refresh: function(frm) {
        frm.add_custom_button(__("Apply Discount"), function() {
            let d = new frappe.ui.Dialog({
                title: __("Apply Discount"),
                fields: [
                    {
                        label: __("Discount Type"),
                        fieldname: "discount_type",
                        fieldtype: "Select",
                        options: "Percentage\nFixed Amount",   // one string, newline-separated
                        default: "Percentage",
                        reqd: 1
                    },
                    {
                        label: __("Discount Value"),
                        fieldname: "discount_value",
                        fieldtype: "Float",
                        reqd: 1
                    },
                    {
                        label: __("Reason"),
                        fieldname: "reason",
                        fieldtype: "Small Text",
                        // depends_on works in dialogs too
                        depends_on: "eval:doc.discount_type=='Fixed Amount'"
                    }
                ],
                primary_action_label: __("Apply"),
                primary_action: function(values) {
                    // values contains the dialog field values (mandatory fields are checked first)
                    frappe.call({
                        method: "my_app.api.apply_discount",
                        args: {
                            sales_order: frm.doc.name,
                            discount_type: values.discount_type,
                            discount_value: values.discount_value,
                            reason: values.reason
                        },
                        callback: function() {
                            d.hide();
                            frm.reload_doc();
                        }
                    });
                }
            });
            d.show();
        });
    }
});
```

**Prompt (quick dialog for one or a few fields):**

```javascript
frappe.prompt(
    { label: __("Reason for Cancellation"), fieldname: "reason", fieldtype: "Small Text", reqd: 1 },
    function(values) {
        console.log(values.reason);
    },
    __("Cancel Order"),
    __("Confirm")
);
```

**Confirm dialog:**

```javascript
frappe.confirm(
    __("Are you sure you want to remove all items?"),
    function() {
        // on yes
        frm.clear_table("items");
        frm.refresh_field("items");
    },
    function() {
        // on no (optional)
    }
);
```

**Dialog with an editable table:**

```javascript
let d = new frappe.ui.Dialog({
    title: __("Select Items"),
    fields: [
        {
            fieldname: "items",
            fieldtype: "Table",
            label: __("Items"),
            in_place_edit: true,
            data: [],
            // A dialog table defines its columns itself (it has no DocType behind it)
            fields: [
                {
                    fieldname: "item_code", fieldtype: "Link", options: "Item", label: __("Item"),
                    in_list_view: 1, reqd: 1,
                    get_query: () => ({ filters: { disabled: 0, is_sales_item: 1 } })
                },
                { fieldname: "qty", fieldtype: "Float", label: __("Qty"), in_list_view: 1, default: 1 }
            ]
        }
    ],
    primary_action_label: __("Add Items"),
    primary_action: function(values) {
        (values.items || []).forEach(row => {
            if (row.item_code) frm.add_child("items", { item_code: row.item_code, qty: row.qty });
        });
        frm.refresh_field("items");
        d.hide();
    }
});
d.show();
```

**Showing HTML in a dialog — escape everything that came from data:**

```javascript
function show_order_summary(frm) {
    const esc = frappe.utils.escape_html;
    const rows = (frm.doc.items || []).map(item => `
        <tr>
            <td>${esc(item.item_code)}</td>
            <td>${esc(item.item_name)}</td>
            <td class="text-right">${esc(String(item.qty))}</td>
            <td class="text-right">${format_currency(item.amount, frm.doc.currency)}</td>
        </tr>`).join("");

    const d = new frappe.ui.Dialog({
        title: __("Order Summary"),
        size: "large",
        fields: [{ fieldtype: "HTML", fieldname: "summary_html" }]
    });

    d.get_field("summary_html").$wrapper.html(`
        <p><strong>${__("Customer")}:</strong> ${esc(frm.doc.customer_name)}</p>
        <table class="table table-bordered">
            <thead><tr>
                <th>${__("Item Code")}</th><th>${__("Item Name")}</th>
                <th class="text-right">${__("Qty")}</th><th class="text-right">${__("Amount")}</th>
            </tr></thead>
            <tbody>${rows}</tbody>
        </table>`);
    d.show();
}
```

Item names, customer names and any other user-entered text can contain `<script>` or `<img onerror=...>`. Interpolating them into `.html()` without `frappe.utils.escape_html()` is a stored XSS hole; alternatively build the elements with jQuery and set their content with `.text()`.

For progress of long operations use `frappe.show_progress(title, current, total, description)` and `frappe.hide_progress()` instead of building your own progress bar. See `client_scripts/custom_dialogs.js` for more dialog examples.

### 7.8 Form Field $wrapper (jQuery Manipulation)

Every field in a Frappe form has a `$wrapper` property — a jQuery object wrapping the field's DOM element. This lets you inject HTML, apply CSS, or attach custom behavior.

`refresh` runs many times for the same form, so anything you add to the DOM must first be removed (or checked for), otherwise it accumulates:

```javascript
frappe.ui.form.on("Customer", {
    refresh: function(frm) {
        let $wrapper = frm.fields_dict.customer_name.$wrapper;

        // Remove what an earlier refresh added, then add it again if it applies
        $wrapper.find(".my-app-note").remove();
        if (frm.doc.customer_group === "Commercial") {
            $wrapper.append(
                $('<div class="my-app-note text-muted small"></div>')
                    .text(__("This name appears on all invoices"))   // .text() escapes
            );
        }
    }
});
```

**Inject a custom button inside a field wrapper:**

```javascript
frappe.ui.form.on("Sales Order", {
    refresh: function(frm) {
        let $wrapper = frm.fields_dict.customer.$wrapper;
        $wrapper.find(".my-app-history").remove();
        $wrapper.append(
            $('<button class="btn btn-xs btn-default my-app-history"></button>')
                .text(__("View History"))
                .on("click", function() {
                    frappe.set_route("List", "Sales Order", { customer: frm.doc.customer });
                })
        );
    }
});
```

**Access the raw input element:**

```javascript
// In a Lead form. A read-only field has no input element
let input_el = frm.fields_dict.email_id.$wrapper.find("input")[0];
input_el.setAttribute("placeholder", __("Enter work email"));
```

The markup inside a control is internal and can change between versions, so keep selectors to a minimum. For a simple hint under a field prefer `frm.set_df_property(fieldname, "description", text)`.

### 7.9 ListView Customization (`<doctype>_list.js`)

For a DocType of your own app, put the settings in `<doctype>_list.js` in the DocType's folder (next to its `.json`); Frappe loads it automatically with the list view. For a DocType of another app, put the file anywhere under your app and register it with the `doctype_list_js` hook.

```javascript
// tracked_asset_list.js
frappe.listview_settings["Tracked Asset"] = {
    // Extra fields to fetch (not shown as columns, but available in JS)
    add_fields: ["status", "asset_category", "location"],

    // Tracked Asset is submittable. Without this, every draft shows a red "Draft"
    // and get_indicator is not called for it
    has_indicator_for_draft: 1,

    // Custom status indicator: [label, color, filter applied when it is clicked]
    get_indicator: function(doc) {
        let color_map = {
            "In Stock": "blue",
            "In Use": "green",
            "Under Maintenance": "orange",
            "Scrapped": "red"
        };
        return [__(doc.status), color_map[doc.status] || "grey", "status,=," + doc.status];
    },

    // Run code when list view loads
    onload: function(listview) {
        // Add a custom filter button
        listview.page.add_inner_button(__("Created by Me"), function() {
            listview.filter_area.add([[
                "Tracked Asset", "owner", "=", frappe.session.user
            ]]);
        });
    },

    // Format a cell value
    formatters: {
        purchase_amount: function(value, df, doc) {
            return format_currency(value);
        }
    }
};
```

**Add a bulk action to the list page:**

```javascript
frappe.listview_settings["Purchase Order"] = {
    onload: function(listview) {
        listview.page.add_action_item(__("Bulk Approve"), function() {
            let selected = listview.get_checked_items();
            if (!selected.length) {
                frappe.msgprint(__("Select at least one record."));
                return;
            }
            frappe.call({
                // your own whitelisted method; it must check permission for every name
                method: "my_app.api.bulk_approve",
                args: { names: selected.map(d => d.name) },
                callback: () => listview.refresh()
            });
        });
    }
};
```

### 7.10 Making Forms Read-Only

Several methods exist to restrict editing at different granularities.

**Disable the entire form (no editing, no save button):**

```javascript
frappe.ui.form.on("Sales Order", {
    refresh: function(frm) {
        // custom_locked_by_finance: a custom Check field
        if (frm.doc.custom_locked_by_finance) {
            frm.disable_form();
            frm.set_intro(__("This order is locked by Finance."), "orange");
        }
    }
});
```

**Disable save only (form is editable but can't be saved):**

```javascript
frm.disable_save();
```

**Make a specific field read-only dynamically:**

```javascript
frm.set_df_property("additional_discount_percentage", "read_only", 1);
// Reverse it:
frm.set_df_property("additional_discount_percentage", "read_only", 0);
// Shortcut for the same thing:
frm.toggle_enable("additional_discount_percentage", false);
```

**Make all fields read-only (but keep buttons):**

```javascript
frm.set_read_only();
```

**Read-only based on user role:**

```javascript
frappe.ui.form.on("Employee", {
    refresh: function(frm) {
        if (!frappe.user.has_role("HR Manager")) {
            frm.set_df_property("bank_name", "read_only", 1);
            frm.set_df_property("bank_ac_no", "read_only", 1);
        }
    }
});
```

> **This is not access control.** Client-side read-only and hidden fields only change what the form shows. The values are still in the browser and can still be written through the REST API. To really restrict fields by role, give them a **Perm Level** above 0 and grant that level to the role in the Role Permission Manager; to lock a document, validate on the server.


## 🛠️ Practical Exercises

Try each exercise yourself first, then compare with the [solutions](SOLUTIONS.md).

### Exercise 7.1: Form Event Handling

**Starting state:** a custom DocType "Service Request" (fields: `customer` Link, `request_type` Select "Repair/Installation", `visit_date` Date, `serial_no` Data) with an empty `service_request.js`.

Using `frappe.ui.form.on`: default `visit_date` to tomorrow for new documents, show `serial_no` only for "Repair", and block saving when `visit_date` is in the past.

**Done when:** all three behaviours work, there is no `cur_frm` in the file, and saving a past date through the REST API still fails because you added the same check to the controller.

### Exercise 7.2: Server Communication

**Starting state:** the DocType from Exercise 7.1 and an empty `api.py` in your app.

Write a whitelisted method that returns the number of open Service Requests of a customer, call it when `customer` changes, and show the result with `frm.set_intro`.

**Done when:** the count appears after choosing a customer, the method uses `frappe.get_list` (so a restricted user gets a restricted count), and the client reads the result from `r.message`.

### Exercise 7.3: Dynamic UI Manipulation

**Starting state:** the same DocType with a child table `parts` (item_code, qty, rate, amount) and a `total` field.

Add a "Close Request" button for saved documents that opens a dialog asking for a resolution note and sends it to a server method; keep `amount` and `total` up to date as rows change.

**Done when:** the button is added in `refresh` and appears exactly once after several refreshes, the dialog's value reaches the server, totals follow row edits and removals, and a note containing `<b>test</b>` is displayed as text, not as bold.

## 🚀 Best Practices

### JavaScript Code Organization

- **Use descriptive function names** for clarity
- **Organize code by functionality** in separate files
- **Handle errors gracefully** with user-friendly messages
- **Use proper event delegation** for dynamic content

### Performance Optimization

- **Minimize server calls** by caching data
- **Use debouncing** for frequently triggered events
- **Optimize DOM manipulation** with batch updates
- **Lazy load** non-critical features

### User Experience

- **Provide clear feedback** for all actions
- **Use loading indicators** for long operations
- **Implement proper validation** with helpful error messages
- **Ensure responsive design** for mobile devices

## 📖 Further Reading

- [Form Scripts](https://docs.frappe.io/framework/user/en/api/form)
- [JavaScript Best Practices](https://developer.mozilla.org/en-US/docs/Web/JavaScript/Guide)
- [Controls](https://docs.frappe.io/framework/user/en/api/controls)

## 🎯 Chapter Summary

Client-side mastery is crucial for creating responsive Frappe applications:

- **The `frm` object** gives handlers access to the form and its document
- **Form events** enable lifecycle management
- **Field events** handle user interactions
- **frappe.call** facilitates server communication
- **Dynamic UI manipulation** creates responsive interfaces
- **Custom buttons** enhance user workflows
- **Dialogs and modals** improve user experience

---

**Next Chapter**: Server script hooks and automation with schedulers.

