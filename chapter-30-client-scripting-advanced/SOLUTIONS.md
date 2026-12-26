# Chapter 30: Exercise Solutions

Try each [exercise](README.md) first. The app is called `myapp` here.

## Exercise 30.1: Confirmation That Really Blocks

`frappe.confirm` does not return a promise. The handler therefore returns at once, and Frappe continues to submit. Wrap the dialog in a promise and say "no" with `frappe.validated`:

```javascript
frappe.ui.form.on("Demo Order", {
    before_submit(frm) {
        return new Promise((resolve) => {
            frappe.confirm(
                __("This order is above 10,000. Submit it?"),
                () => {
                    frm.doc.confirmed = 1;
                    resolve();
                },
                () => {
                    frappe.validated = false;
                    resolve();
                }
            );
        });
    },
});
```

```python
# in the Demo Order controller
def before_submit(self):
    if flt(self.total) > 10000 and not self.confirmed:
        frappe.throw(_("Orders above 10,000 must be confirmed before they are submitted"))
```

`confirmed` is a hidden Check field on the DocType with **No Copy** ticked, so that an amended order has to be confirmed again. An API client has to set it on purpose, which is the same decision as clicking "Yes", and the document keeps a record of it.

- **Resolve in both cases.** If the promise is never settled, the form stays frozen after "No".
- Frappe itself also asks "Permanently Submit …?" before this event. The user therefore sees two questions, so show yours only when it matters: `if (flt(frm.doc.total) <= 10000) return;` as the first line.

## Exercise 30.2: Child Table Totals

```javascript
// The child DocType is "Demo Order Item", the table field is "items"
frappe.ui.form.on("Demo Order Item", {
    qty: update_row,
    rate: update_row,
    items_remove: update_total,
});

function update_row(frm, cdt, cdn) {
    const row = locals[cdt][cdn];
    frappe.model.set_value(cdt, cdn, "amount", flt(row.qty) * flt(row.rate));
    update_total(frm);
}

function update_total(frm) {
    const total = (frm.doc.items || []).reduce((sum, row) => sum + flt(row.amount), 0);
    frm.set_value("total", total);
}
```

- **Do not calculate in `refresh`.** `set_value` with a different result, for example because of rounding, marks an untouched document as "Not Saved".
- **`items_remove`** fires after the row is gone, so the sum is already right.
- **Calculate again on the server** in `validate`. Rows created by an import or the API never run this script.

## Exercise 30.3: Quick Entry with a Dependent Filter

The DocType is "Rental Item", with the Link fields `category` and `sub_category`. Both must be visible in the dialog: mandatory, or with **Allow in Quick Entry** ticked.

```javascript
// myapp/public/js/rental_item_quick_entry.js, imported by myapp.bundle.js
frappe.provide("frappe.ui.form");

frappe.ui.form.RentalItemQuickEntryForm = class RentalItemQuickEntryForm extends (
    frappe.ui.form.QuickEntryForm
) {
    render_dialog() {
        super.render_dialog();

        const { category, sub_category } = this.dialog.fields_dict;
        sub_category.get_query = () => ({
            filters: { parent_category: this.dialog.get_value("category") || "" },
        });
        category.df.onchange = () => this.dialog.set_value("sub_category", "");
    }
};
```

```bash
bench build --app myapp
bench --site <site> clear-cache
```

- **The class name** is the DocType's name without spaces, plus `QuickEntryForm`. With a typing mistake you get the standard dialog and no error message.
- **Why the bundle?** The form script of Rental Item is loaded only with its own full form. The dialog opens from other forms.
- **Check it on the server too:** a filter in a dialog is a help for the user, not a rule. In `validate`, make sure that the sub-category belongs to the category.
