# Chapter 4: Exercise Solutions

Try each [exercise](README.md) first. The app is called `myapp` here.

## Exercise 4.1: Create a Master DocType

Create the DocType with **Custom?** unticked and a module of your app. These are the parts that matter in the resulting `library_book.json`:

```json
{
  "doctype": "DocType",
  "name": "Library Book",
  "module": "My App",
  "autoname": "naming_series:",
  "naming_rule": "By \"Naming Series\" field",
  "title_field": "title",
  "fields": [
    {"fieldname": "naming_series", "fieldtype": "Select", "label": "Series", "options": "BOOK-.YYYY.-.#####", "default": "BOOK-.YYYY.-.#####", "reqd": 1},
    {"fieldname": "title", "fieldtype": "Data", "label": "Title", "reqd": 1, "in_list_view": 1},
    {"fieldname": "status", "fieldtype": "Select", "label": "Status", "options": "Available\nIssued\nLost", "default": "Available", "in_list_view": 1},
    {"fieldname": "price", "fieldtype": "Currency", "label": "Price"},
    {"fieldname": "supplier", "fieldtype": "Link", "label": "Supplier", "options": "Supplier"}
  ],
  "permissions": [
    {"role": "System Manager", "read": 1, "write": 1, "create": 1, "delete": 1}
  ]
}
```

```python
book = frappe.get_doc({"doctype": "Library Book", "title": "Dune"}).insert()
print(book.name)                                                             # BOOK-<year>-00001
print([df.fieldname for df in frappe.get_meta("Library Book").get_link_fields()])  # ['supplier']
```

If the name is a random hash, `autoname` is empty. If it is literally `BOOK-.YYYY.-.#####`, the series text was typed into the DocType's Auto Name as a fixed value.

## Exercise 4.2: Implement a Matrix Child Table

In the UI, tick **Is Child Table** on "Price Matrix" and add the three fields from section 4.6. Its JSON then has `"istable": 1` and `"permissions": []`: a child table takes its permissions from the parent.

Create a parent DocType "Price Plan" with a Table field `price_matrix` whose options are `Price Matrix`. Put `validate_matrix` from section 4.6 in `myapp/pricing.py` and call it from the parent:

```python
# myapp/my_app/doctype/price_plan/price_plan.py
from frappe.model.document import Document

from myapp.pricing import validate_matrix


class PricePlan(Document):
    def validate(self):
        validate_matrix(self)
```

Test it in `bench console`:

```python
row = {"item_group": "Products", "price_list": "Standard Selling", "price": 10}
frappe.get_doc({"doctype": "Price Plan", "price_matrix": [row, dict(row)]}).insert()
# ValidationError: Row 2: duplicate entry for Products in Standard Selling
```

The check belongs in the parent. The `validate` method of a child table's own controller is not called when the parent is saved.

## Exercise 4.3: Customize an Existing DocType

```python
# myapp/patches/v1_0/customize_sales_order.py
import frappe


def execute():
    frappe.make_property_setter(
        {
            "doctype": "Sales Order",
            "fieldname": "customer",
            "property": "label",
            "value": "Client Name",
            "property_type": "Data",
        }
    )
    frappe.make_property_setter(
        {
            "doctype": "Sales Order",
            "fieldname": "po_no",
            "property": "reqd",
            "value": 1,
            "property_type": "Check",
        }
    )
```

Register it under `[post_model_sync]` in `patches.txt` and run `bench --site <site> migrate`. Property Setters are named `<DocType>-<field>-<property>`, which makes a precise fixture filter easy:

```python
# hooks.py
fixtures = [
    {
        "dt": "Property Setter",
        "filters": [["name", "in", ["Sales Order-customer-label", "Sales Order-po_no-reqd"]]],
    },
]
```

```bash
bench --site <site> export-fixtures --app myapp
git -C apps/erpnext status --short     # prints nothing
```

Once the fixture file is committed, it creates both records on every site by itself. The patch and the fixture then do the same job, and in a real app you would keep only the fixture.
