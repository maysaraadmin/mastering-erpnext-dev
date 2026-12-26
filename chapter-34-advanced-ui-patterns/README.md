# Chapter 34: Advanced UI Patterns

## Learning Objectives

By the end of this chapter you will be able to:

- Add custom buttons and dialogs to a form, with the real work done on the server
- Customise a list view with `frappe.listview_settings`
- Extend the Quick Entry dialog of a DocType
- Decide who may edit which field with `permlevel` and server-side checks, and use client scripts only for presentation
- Escape user data before putting it into HTML
- Choose the right refresh call, and use shortcuts, Awesomplete and custom icons

All client code in this chapter goes in a DocType's `.js` file, in a file registered with `doctype_js` / `doctype_list_js` in `hooks.py`, or in a Client Script.

**One rule for the whole chapter:** anything done in the browser is presentation. A user can open the console and call `frm.set_value()` or `frappe.call()` directly, so hiding a button or making a field read-only in JavaScript is never a permission check. Every rule that matters must also be enforced on the server.

---

## 34.1 Custom Buttons and Dialogs

Add buttons in the `refresh` event. The form toolbar is rebuilt on every refresh, so buttons added anywhere else disappear.

```javascript
frappe.ui.form.on("Sales Order", {
    refresh(frm) {
        if (frm.doc.docstatus !== 1) return;

        frm.add_custom_button(
            __("Put on Hold"),
            () => ask_hold_reason(frm),
            __("Actions")  // optional: group the button under a dropdown
        );
    },
});

function ask_hold_reason(frm) {
    const dialog = new frappe.ui.Dialog({
        title: __("Put on Hold"),
        fields: [
            { fieldname: "reason", fieldtype: "Small Text", label: __("Reason"), reqd: 1 },
        ],
        primary_action_label: __("Confirm"),
        primary_action(values) {
            frappe.call({
                method: "my_app.api.hold_order",
                args: { name: frm.doc.name, reason: values.reason },
                freeze: true,
                callback() {
                    dialog.hide();
                    frm.reload_doc();
                },
            });
        },
    });
    dialog.show();
}
```

The button is only a shortcut to a whitelisted method. The method checks permission itself, because it can be called by anyone who is logged in:

```python
# my_app/api.py
import frappe
from frappe import _


@frappe.whitelist(methods=["POST"])
def hold_order(name: str, reason: str):
    doc = frappe.get_doc("Sales Order", name)
    doc.check_permission("submit")  # what ERPNext itself asks for here
    if doc.docstatus != 1:
        frappe.throw(_("Only submitted orders can be put on hold"))
    doc.add_comment("Comment", _("Put on hold: {0}").format(frappe.utils.escape_html(reason)))
    doc.update_status("On Hold")  # ERPNext's method also updates reserved quantities
```

Related calls: `frm.remove_custom_button(label, group)`, `frm.change_custom_button_type(label, group, "primary")`, `frm.page.set_primary_action(label, handler)`.

For a one-field question use `frappe.prompt`; for yes/no use `frappe.confirm`.

---

## 34.2 List View Customisation

A list view is configured with a `frappe.listview_settings` entry in `<doctype>_list.js`:

```javascript
frappe.listview_settings["Maintenance Request"] = {
    // extra fields to fetch for each row (needed by the functions below)
    add_fields: ["priority", "status"],

    // default filters when the user has none saved
    filters: [["status", "=", "Open"]],

    // [label, colour, filter applied when the indicator is clicked]
    get_indicator(doc) {
        if (doc.status === "Open") {
            return [__("Open"), "orange", "status,=,Open"];
        }
        return [__("Closed"), "green", "status,=,Closed"];
    },

    // change how one column is rendered; the return value is inserted as HTML
    formatters: {
        priority(value) {
            return value === "High" ? `<b>${frappe.utils.escape_html(value)}</b>` : frappe.utils.escape_html(value || "");
        },
    },

    onload(listview) {
        listview.page.add_inner_button(__("Close Selected"), () => {
            const names = listview.get_checked_items(true);
            if (!names.length) return;
            frappe.call({
                method: "my_app.api.close_requests",
                args: { names },
                callback: () => listview.refresh(),
            });
        });
    },
};
```

`Maintenance Request` and `my_app.api.close_requests` are placeholders for your own DocType and method. As in 34.1, the method must check permission on each document it changes.

---

## 34.3 Quick Entry

When a DocType has **Quick Entry** ticked, creating a record from a Link field or the list view opens a small dialog instead of the full form. The dialog contains the mandatory fields plus every field that has **Allow in Quick Entry** ticked. Frappe falls back to the full form when the DocType has a mandatory child table.

To change the dialog, define a class named `<DocType without spaces>QuickEntryForm` that extends `frappe.ui.form.QuickEntryForm`. Frappe looks it up by name. ERPNext does this for Customer, Supplier and Item.

```javascript
// my_app/public/js/maintenance_request_quick_entry.js
// loaded on every Desk page through app_include_js in hooks.py
frappe.provide("frappe.ui.form");

frappe.ui.form.MaintenanceRequestQuickEntryForm = class MaintenanceRequestQuickEntryForm extends (
    frappe.ui.form.QuickEntryForm
) {
    render_dialog() {
        // this.mandatory is the list of fields shown in the dialog
        this.mandatory = this.mandatory.concat([
            { fieldtype: "Section Break", label: __("Details") },
            { fieldname: "description", fieldtype: "Small Text", label: __("Description") },
        ]);
        super.render_dialog();
    }
};
```

Extra fields must be real fields of the DocType (or be mapped to real fields before `insert()`), because the dialog's values become the new document.

---

## 34.4 Controlling Who Can Edit What

Pick the lowest layer that expresses the rule:

| Requirement | Where to put it |
|---|---|
| Only some roles may see or change a field | Set a **permlevel** (1-9) on the field and give those roles a permission rule at that level. Enforced by the server on read and write. |
| A field is read-only or mandatory depending on other values | `read_only_depends_on` / `mandatory_depends_on` on the field, e.g. `eval:doc.status=="Closed"`. Evaluated in the form; back it with a `validate` check if the rule matters. |
| A field may not change after a certain point | A check in the controller's `validate()` (below). |
| A whole document is frozen | Submit it (`docstatus` 1); only fields with **Allow on Submit** stay editable. |
| Cosmetic: hide clutter, guide the user | Client script: `frm.set_df_property`, `frm.toggle_display`. |

The server-side check for "may not change after approval":

```python
# in the DocType controller
def validate(self):
    before = self.get_doc_before_save()
    if before and before.status == "Approved" and self.amount != before.amount:
        if "Accounts Manager" not in frappe.get_roles():
            frappe.throw(_("Amount cannot be changed after approval"))
```

The matching client script only improves the experience; it is not the control:

```javascript
frappe.ui.form.on("Expense Request", {
    refresh(frm) {
        const locked = frm.doc.status === "Approved" && !frappe.user.has_role("Accounts Manager");
        frm.set_df_property("amount", "read_only", locked ? 1 : 0);
    },
});
```

Do not build your own role checks in JavaScript to "protect" data: `frappe.user.has_role()` reads a list the browser was sent, and the user controls the browser.

---

## 34.5 Escaping HTML

`frappe.msgprint`, HTML fields, list formatters and jQuery's `.html()` all interpret their input as HTML. If a value typed by a user (a customer name, a comment) is inserted unescaped, a script in it runs in the session of whoever views the page.

```javascript
// Wrong: customer_name is inserted as markup
frm.fields_dict.summary_html.$wrapper.html(`<p>Customer: ${frm.doc.customer_name}</p>`);

// Right
const name = frappe.utils.escape_html(frm.doc.customer_name || "");
frm.fields_dict.summary_html.$wrapper.html(`<p>Customer: ${name}</p>`);

// Also right: let jQuery set text, not HTML
$("<p>").text(frm.doc.customer_name).appendTo(frm.fields_dict.summary_html.$wrapper.empty());
```

On the server use `frappe.utils.escape_html()` for plain text and `frappe.utils.html_utils.sanitize_html()` when some markup must be allowed. Jinja templates in print formats and web pages do **not** escape by themselves: write `{{ value | e }}` for anything a user can type.

---

## 34.6 Refresh Operations

Understanding which refresh method to use prevents unnecessary server calls and UI glitches.

**Quick comparison:**

| Method | Server Call | Scope | Use When |
|---|---|---|---|
| `frm.refresh()` | No | Entire form | Switch documents, permission changes |
| `frm.reload_doc()` | **Yes** | Entire form | Need fresh data from server |
| `frm.refresh_field(name)` | No | Single field | After changing one field |
| `frm.refresh_fields()` | No | All fields | After bulk changes |

**`frm.refresh()`** — reads from `locals` (client-side cache), re-renders the form, triggers the `refresh` event. No server call.

**`frm.reload_doc()`** — removes the document from `locals`, fetches fresh data from server via `frappe.model.with_doc()`, then calls `frm.refresh()`. Only works for saved documents.

**`frm.refresh_field(fieldname)`** — calls `field.refresh()` which recalculates field status (Read/Write/None), shows/hides the field, and refreshes dependencies.

**`frm.refresh_fields()`** — calls `layout.refresh(doc)` which loops through all fields, refreshes dependencies (`depends_on` logic), and manages section visibility.

**Common patterns:**

```javascript
// After set_value (usually auto-refreshes, but explicit is safe)
frm.set_value("territory", "Default");
frm.refresh_field("territory");

// After bulk changes
frm.doc.field1 = value1;
frm.doc.field2 = value2;
frm.refresh_fields();

// After server-side changes
frappe.call({
    method: "myapp.api.process",
    args: { name: frm.doc.name },
    callback: (r) => { if (!r.exc) frm.reload_doc(); }
});

// After adding child rows
let row = frm.add_child("items");
row.item_code = "ITEM-001";
frm.refresh_field("items");
```

**Avoiding infinite loops:**

```javascript
// BAD: each handler gives the other field a new value, so they never settle.
// (set_value does nothing when the value is unchanged, which ends most such loops.)
frappe.ui.form.on("My DocType", {
    width: (frm) => frm.set_value("height", frm.doc.width + 1),
    height: (frm) => frm.set_value("width", frm.doc.height + 1),  // Loop!
});

// GOOD: a flag that both handlers respect. set_value is asynchronous: without `await`
// the flag would be cleared before the other handler runs.
async function set_quietly(frm, field, value) {
    if (frm._updating) return;
    frm._updating = true;
    try {
        await frm.set_value(field, value);
    } finally {
        frm._updating = false;
    }
}

frappe.ui.form.on("My DocType", {
    width: (frm) => set_quietly(frm, "height", frm.doc.width + 1),
    height: (frm) => set_quietly(frm, "width", frm.doc.height + 1),
});
```

**Serial execution in `render_form()`:**

When a form renders, Frappe executes these steps serially:
1. `refresh_header()` — toolbar, buttons, title
2. `$(document).trigger("form-refresh")` — global event
3. `refresh_fields()` — all fields
4. `script_manager.trigger("refresh")` — your custom `refresh` handler
5. `onload_post_render()` — first load only
6. `focus_on_first_input()` — new documents
7. `dashboard.after_refresh()`

This is why custom buttons added in `refresh` are recreated on every refresh — that's intentional.

---

## 34.7 Awesomplete

Frappe uses [Awesomplete](https://github.com/nudeui/awesomplete), a small autocomplete library, for Link fields, Autocomplete fields, Table MultiSelect fields and the search bar.

The Link control creates it like this (abridged from `frappe/public/js/frappe/form/controls/link.js`); the list starts empty and is filled with the results of a server search as the user types:

```javascript
this.awesomplete = new Awesomplete(me.input, {
    tabSelect: true,
    minChars: 0,
    maxItems: 99,
    autoFirst: true,
    list: [],
    replace: function (item) {
        this.input.value = me.get_translated(item.label || item.value);
    },
});
```

You rarely need to call Awesomplete yourself. To get a field with suggestions, use the `Autocomplete` field type, which accepts a list of options:

```javascript
const d = new frappe.ui.Dialog({
    title: __("Pick a colour"),
    fields: [
        {
            fieldname: "colour",
            fieldtype: "Autocomplete",
            label: __("Colour"),
            options: ["Red", "Green", "Blue"],
        },
    ],
    primary_action(values) {
        frappe.show_alert(values.colour);
        d.hide();
    },
});
d.show();
```

To change what a Link field suggests, do not touch Awesomplete; filter the query with `frm.set_query` (Chapter 36).

---

## 34.8 Keyboard Shortcuts

Frappe registers shortcuts via `frappe.ui.keys.add_shortcut()`. Press `Shift+/` to see all shortcuts in the current context.

**Global shortcuts:**

| Shortcut | Action |
|---|---|
| `Ctrl+S` | Save / trigger primary action |
| `Ctrl+G` | Open Awesomebar (search) |
| `Ctrl+H` | Navigate home |
| `Alt+S` | Open settings dropdown |
| `Alt+H` | Open help dropdown |
| `Shift+/` | Show all keyboard shortcuts |
| `Shift+Ctrl+R` | Clear cache and reload |
| `Shift+Ctrl+G` | Switch theme |
| `Escape` | Close dialogs |

**Form shortcuts:**

| Shortcut | Action |
|---|---|
| `Shift+Ctrl+>` | Next record |
| `Shift+Ctrl+<` | Previous record |
| `Ctrl+P` | Print document |
| `Ctrl+Z` | Undo |
| `Ctrl+Y` | Redo |
| `Ctrl+E` | Email document |
| `Ctrl+J` | Jump to field |
| `Shift+D` | Duplicate document |
| `Shift+Ctrl+D` | Delete document |
| `Ctrl+B` | New document (same DocType) |
| `Alt+Hover` | Show fieldname (click to copy) |

**Child table shortcuts:**

| Shortcut | Action |
|---|---|
| `Up/Down Arrow` | Navigate rows |
| `Tab / Shift+Tab` | Next/previous column |
| `Ctrl+Down` | Add row below |
| `Ctrl+Up` | Add row above |
| `Shift+Alt+Down` | Duplicate current row |

**List view shortcuts:**

| Shortcut | Action |
|---|---|
| `Up/Down Arrow` | Navigate list |
| `Shift+Up/Down` | Select multiple |
| `Enter` | Open focused item |
| `Space` | Toggle checkbox |

**Register custom shortcuts:**

```javascript
frappe.ui.keys.add_shortcut({
    shortcut: "ctrl+shift+a",
    action: function() {
        frappe.msgprint(__("Custom shortcut triggered"));
    },
    description: __("My Custom Action"),
    // page: frm.page,   // optional: a page object, not a string
    ignore_inputs: false,
    condition: function() { return !!cur_frm; }
});
```

---

## 34.9 Custom Icons

Frappe uses an SVG sprite system for icons. You can add your own icons and use them in Workspace shortcuts, DocType icons, and anywhere Frappe renders icons.

**Step 1: Create the SVG sprite file**

```
apps/your_app/your_app/public/icons/my_icons.svg
```

```xml
<?xml version="1.0" encoding="utf-8"?>
<svg id="frappe-symbols" aria-hidden="true"
     style="position: absolute; width: 0; height: 0; overflow: hidden;"
     class="d-block" xmlns="http://www.w3.org/2000/svg">

    <symbol id="icon-invoice" viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg">
        <!-- Paste SVG path content here (no outer <svg> tag) -->
        <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/>
        <polyline points="14 2 14 8 20 8"/>
    </symbol>

    <symbol id="icon-delivery" viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg">
        <rect x="1" y="3" width="15" height="13"/>
        <polygon points="16 8 20 8 23 11 23 16 16 16 16 8"/>
        <circle cx="5.5" cy="18.5" r="2.5"/>
        <circle cx="18.5" cy="18.5" r="2.5"/>
    </symbol>

</svg>
```

The name after `icon-` in the `id` attribute is the icon name (`invoice`, `delivery`).

**Step 2: Register in `hooks.py`**

```python
app_include_icons = [
    "your_app/icons/my_icons.svg"
]
```

**Step 3: Build and clear cache**

```bash
bench build --app your_app
bench --site mysite clear-cache
```

After this the symbols are part of every Desk page and can be used wherever Frappe renders an icon by name, for example `frappe.utils.icon("invoice", "md")`.

**Where to find free SVG icons:**
- https://tabler.io/icons
- https://feathericons.com/
- https://heroicons.com/

**What is an SVG sprite?** A single SVG file containing multiple icons as `<symbol>` elements. Frappe injects this file into the page DOM, then references individual icons with `<use href="#icon-name">`. This is more performant than loading separate icon files.

---

## 34.10 Console Logging in Production

Do not leave `console.log` calls that print documents or API responses in shipped client code: anyone can read the console. If you want debug output only while developing, guard it with the flag Frappe sends to Desk:

```javascript
function debug_log(...args) {
    if (frappe.boot && frappe.boot.developer_mode) {
        console.log(...args);
    }
}
```

This is tidiness, not security: whatever the server sent is still visible in the browser's network tab. Never send data to the client that the user is not allowed to see.

---

## Exercises

Try each exercise yourself first, then compare with the [solutions](SOLUTIONS.md).

1. **Starting state:** a custom submittable DocType with a `status` Select field. **Task:** add a "Reopen" button that appears only on cancelled documents and calls a whitelisted method. **Done when:** the button works for a user with write permission, and calling the method from the browser console as a user *without* write permission returns a permission error.
2. **Starting state:** the same DocType with a Currency field `amount`. **Task:** make `amount` visible to everyone but editable only by one role, without any client script. **Done when:** a user without that role sees the field read-only in the form *and* a `PUT /api/resource/...` request from that user that changes `amount` leaves the value unchanged.
3. **Starting state:** a DocType with Quick Entry enabled and one optional field you want in the dialog. **Task:** show the field in the Quick Entry dialog in two ways: with the **Allow in Quick Entry** checkbox, then (after unticking it) with a `QuickEntryForm` subclass. **Done when:** both versions create a document with the field filled, and you can state when you would need the subclass.
