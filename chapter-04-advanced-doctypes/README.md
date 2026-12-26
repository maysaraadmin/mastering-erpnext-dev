# Chapter 4: Advanced DocType Design

## 🎯 Learning Objectives

By the end of this chapter, you will master:

- **How** DocType metadata drives database schema and UI generation
- **Why** different DocType types have specific performance characteristics
- **When** to use advanced field types for optimal data modeling
- **How** the Meta system manages metadata caching and validation
- **Advanced property setter patterns** for runtime customization
- **Performance optimization** of complex DocType structures

## 📚 Chapter Topics

### 4.1 Understanding DocType Architecture

A DocType is more than a database table — it is a metadata-driven definition that tells Frappe how to store, validate, expose (REST API) and render (form, list) one type of document.

#### The Meta-System

DocType definitions are themselves stored as DocType records. When you add a field to Customer via the UI, Frappe inserts a row into `tabDocField`. When you create a new DocType, Frappe creates a record in `tabDocType`. The system manages its own schema as data.

```sql
-- DocType definition stored as data
INSERT INTO tabDocType (name, module, custom, ...) VALUES ('Customer', 'Selling', 0, ...);

-- Field definitions stored as data
INSERT INTO tabDocField (parent, fieldname, fieldtype, label, ...)
VALUES ('Customer', 'customer_name', 'Data', 'Customer Name', ...);
```

**Schema sync:** When you save a DocType, Frappe automatically creates or alters the backing SQL table:
```sql
-- Frappe generates this from DocType metadata (abridged)
CREATE TABLE `tabCustomer` (
    `name` varchar(140) NOT NULL,
    `creation` datetime(6) DEFAULT NULL,
    `modified` datetime(6) DEFAULT NULL,
    `modified_by` varchar(140) DEFAULT NULL,
    `owner` varchar(140) DEFAULT NULL,
    `docstatus` int(1) NOT NULL DEFAULT 0,
    `idx` int(8) NOT NULL DEFAULT 0,
    `customer_name` varchar(140) DEFAULT NULL,
    PRIMARY KEY (`name`),
    KEY `modified` (`modified`)
);
```

Schema sync happens automatically when you save a DocType in the UI, or via `bench migrate` when pulling code changes.

#### How DocTypes Are Created

In developer mode (`bench --site dev.local set-config developer_mode 1`), create the DocType in the Desk UI (**DocType > New**) and choose one of your app's modules. On save, Frappe writes the definition into your app so that it can be committed to Git:

```
my_custom_app/asset_management/doctype/tracked_asset/
├── tracked_asset.json        # The definition (what you edited in the UI)
├── tracked_asset.py          # Controller class (Chapter 5)
├── tracked_asset.js          # Form script (Chapter 7)
└── test_tracked_asset.py     # Tests
```

Do not hand-write these JSON files from scratch; let the UI generate them and review the diff. Two generated-style examples are in this chapter's `doctype_designs/` folder (`asset.json`, a master DocType, and `asset_assignment.json`, a child table).

#### DocType Types

| Type | Setting | Storage | Use Case |
|------|---------|---------|----------|
| Regular | (default) | `tab{DocType}` | Masters and transactions (Customer, Sales Order) |
| Submittable | `is_submittable: 1` | `tab{DocType}`, uses `docstatus` 0/1/2 | Transactions that are submitted and cancelled |
| Child Table | `istable: 1` | `tab{DocType}` with parent/parenttype/parentfield | Line items (Sales Order Item) |
| Single | `issingle: 1` | `tabSingles` key-value store | Global settings (System Settings) |

```python
# Single DocType access
date_format = frappe.db.get_single_value("System Settings", "date_format")
settings = frappe.get_single("System Settings")

# Standard DocType access
customer = frappe.get_doc("Customer", "CUST-001")

# Child table access (always through parent)
order = frappe.get_doc("Sales Order", "SAL-001")
for item in order.items:
    print(item.item_code, item.qty)
```

#### DocType Design Rules

- **Index what you filter on.** `search_index: 1` adds a database index to a field; `unique: 1` adds a unique index. Add them to fields used in list filters and reports, not to every field (each index slows down writes).
- **Use `permlevel` for sensitive fields.** Fields with `permlevel: 1` are visible/editable only to roles that have a permission row at level 1.
- **Child tables have no permissions of their own.** The parent's permissions apply. Do not define `parent`, `parenttype` or `parentfield` as fields either: Frappe adds these columns itself and rejects the fieldnames as restricted.
- **Mark grid columns with `in_list_view: 1`** in child tables.
- **Keep `autoname` and `naming_rule` consistent**: `"autoname": "field:customer_name"` goes with `"naming_rule": "By fieldname"`; a series goes with `"naming_series:"` and `By "Naming Series" field`.
- **Computed fields are still stored.** A `read_only` total is a normal column that your controller fills in; `depends_on` only controls visibility in the form.


### 4.2 Advanced Naming Series

#### Autoname Patterns

```python
# `autoname` values and an example of the name each one produces.
# In a series the dots separate the parts; they are not part of the name.
patterns = {
    "Series": "INV-.#####",                            # INV-00001
    "Year-based": "INV-.YYYY.-.#####",                 # INV-2023-00001
    "Month-based": "EXP-.YYYY..MM.-.####",             # EXP-202301-0001
    "Date-based": "DOC-.DD..MM..YYYY.-.####",          # DOC-10032026-0001
    "Field-based": "field:customer_name",              # Uses the field value
    "Expression": "format:PO-{supplier}-{####}",       # PO-SupplierName-0001
    "Naming series field": "naming_series:",           # User picks a series on the form
    "Random": "hash",                                  # Random 10-character string
    "Prompt": "prompt",                                # User types the name
}
```

#### Custom Naming Logic

```python
# Custom naming function in controller
def autoname(self):
    if self.customer_type == "Government":
        self.name = f"GOV-{self.customer_name[:3].upper()}-{frappe.utils.random_string(4)}"
    else:
        self.name = f"COM-{self.customer_name[:3].upper()}-{frappe.utils.random_string(4)}"
```

#### Naming Series Management

Series counters are rows in the `tabSeries` table (`name` = prefix, `current` = last number). It is a plain table, not a DocType, so do not try to `frappe.get_doc("Series", ...)`. Use the naming API instead:

```python
from frappe.model.naming import make_autoname

# Returns the next name and increments the counter for the prefix "INV-2024-"
name = make_autoname("INV-.YYYY.-.#####")   # INV-2024-00001
```

To change a counter, use **Document Naming Settings > Update Series Counter** in the UI.

### 4.3 Field Types In Depth

#### Field Types and Their Columns

| Field Type | MariaDB column | Notes |
|------------|----------------|-------|
| Data, Link, Dynamic Link, Select, Read Only | `varchar(140)` | Stored in the row; can be indexed |
| Small Text, Text, Attach, Attach Image, Password | `text` | Stored off-row |
| Long Text, Text Editor, Code, HTML Editor, Markdown Editor | `longtext` | Stored off-row |
| Int | `int(11)` | Integer |
| Check | `int(1)` | 0 or 1 |
| Float, Currency, Percent | `decimal(21,9)` | `precision` only affects rounding/formatting |
| Date | `date` | |
| Datetime | `datetime(6)` | |
| Time | `time(6)` | |
| Table, Table MultiSelect | — | Rows live in the child DocType's table |
| Section Break, Column Break, Tab Break, HTML, Button, Heading | — | Layout only, no column |

Points that are easy to get wrong:

- **Select** options are separated by newlines: `"options": "Low\nMedium\nHigh"`.
- **Table** `options` is the child DocType: `{"fieldtype": "Table", "options": "Sales Order Item"}`.
- **Table MultiSelect** `options` is also a *child* DocType, one whose first Link field points at the DocType to pick from (not the target DocType itself).
- **Dynamic Link** `options` is the *fieldname* of a Link-to-DocType field that says which DocType the value refers to:
  `{"fieldname": "reference_name", "fieldtype": "Dynamic Link", "options": "reference_doctype"}`.
- **Currency** `options` names the field (or `Company:company:default_currency` style path) that holds the currency used for formatting.
- **HTML** shows static markup from `options` in the form; nothing is stored. For rich text that users edit, use **Text Editor**.
- **Image** displays the image whose URL is in the Attach/Attach Image field named in `options`.
- **Percent** is not limited to 0–100 by the framework; validate the range in your controller if you need it.

**The 65KB row size limit:** MySQL/MariaDB limits each row to 65,535 bytes. TEXT/BLOB fields store data separately and only use a 10-byte pointer in the row. VARCHAR fields store data inline.

```python
# Check row size utilization
row_size = frappe.db.get_row_size("Customer")
print(f"Row size: {row_size} bytes / 65535 bytes")

# Fix: change Data fields to Small Text where an index isn't needed.
# A varchar(140) column counts fully against the limit (up to 4 bytes per
# character with utf8mb4); a text column only counts a few bytes.
```

**Table trimming** — remove orphan database columns left behind when fields are deleted:
```bash
# Preview what will be removed
bench --site mysite.local trim-tables --dry-run

# Execute (takes a backup first unless --no-backup is given)
bench --site mysite.local trim-tables
```

```python
# Python API
from frappe.model.meta import trim_table, trim_tables

orphans = trim_table("Customer", dry_run=True)   # Preview
trim_table("Customer", dry_run=False)             # Execute
trim_tables(dry_run=False)                        # All tables
```


### 4.4 The Meta System

#### How Metadata is Stored

| DocType | Table | Holds |
|---------|-------|-------|
| DocType | `tabDocType` | One row per DocType (`name`, `module`, `custom`, `istable`, ...) |
| DocField | `tabDocField` | One row per field (`parent` = DocType name, `fieldname`, `fieldtype`, `label`, `options`, ...) |
| DocPerm | `tabDocPerm` | Standard permission rows (`tabCustom DocPerm` holds site-specific overrides) |
| DocType Action / DocType Link | `tabDocType Action`, `tabDocType Link` | Buttons and dashboard connections |
| Custom Field, Property Setter | `tabCustom Field`, `tabProperty Setter` | Site-specific customizations merged in at load time |

#### Loading Metadata

`frappe.get_meta()` returns the merged, cached definition (standard fields + Custom Fields + Property Setters). Always read metadata through it rather than querying `tabDocField`:

```python
meta = frappe.get_meta("Sales Order")

meta.get_field("customer").label         # "Customer" (or the Property Setter value)
meta.has_field("custom_priority")        # True if the (custom) field exists
[df.fieldname for df in meta.get_link_fields()]    # all Link fields
[df.options for df in meta.get_table_fields()]     # child DocTypes
meta.is_submittable, meta.istable, meta.autoname   # DocType-level properties
```


### 4.5 Property Setters

#### Overriding Field Properties

A Property Setter overrides one property of a standard DocType or field on one site, without touching the app's JSON. **Customize Form** creates them for you; in code (for example in a patch or `after_install`) use `frappe.make_property_setter`:

```python
import frappe


def customize_sales_order():
    # Relabel a field
    frappe.make_property_setter({
        "doctype": "Sales Order",
        "fieldname": "customer",
        "property": "label",
        "value": "Client Name",
        "property_type": "Data",
    })

    # Make a field mandatory
    frappe.make_property_setter({
        "doctype": "Sales Order",
        "fieldname": "po_no",
        "property": "reqd",
        "value": "1",
        "property_type": "Check",
    })

    # A DocType-level property
    frappe.make_property_setter({
        "doctype": "Sales Order",
        "doctype_or_field": "DocType",
        "property": "track_changes",
        "value": "1",
        "property_type": "Check",
    })
```

`doctype_or_field` defaults to `"DocField"`. To ship Property Setters with your app, export them as fixtures (Chapter 3); see `doctype_designs/property_setters.json` for the record format.


### 4.6 Child Table Pattern: A Price Matrix

A "matrix" is an ordinary child table in which two Link columns together identify a cell. There is no special matrix field type.

#### Defining the Child Table

```python
# Child DocType definition (the keys you would see in its .json file)
matrix_config = {
    "doctype": "DocType",
    "name": "Price Matrix",
    "module": "My Custom App",
    "istable": 1,
    "fields": [
        {
            "fieldname": "item_group",
            "fieldtype": "Link",
            "options": "Item Group",
            "in_list_view": 1,
            "reqd": 1
        },
        {
            "fieldname": "price_list",
            "fieldtype": "Link",
            "options": "Price List",
            "in_list_view": 1,
            "reqd": 1
        },
        {
            "fieldname": "price",
            "fieldtype": "Currency",
            "in_list_view": 1,
            "reqd": 1
        }
    ]
}
```

#### Generating the Rows

```python
# Build one row per item group / price list combination
import frappe
from frappe import _


def generate_price_matrix():
    item_groups = frappe.get_all("Item Group", pluck="name")
    price_lists = frappe.get_all("Price List", pluck="name")
    
    matrix = []
    for group in item_groups:
        for price_list in price_lists:
            matrix.append({
                "item_group": group,
                "price_list": price_list,
                "price": 0
            })
    
    return matrix

# In the parent's controller: doc.set("price_matrix", generate_price_matrix())
```

#### Matrix Validation

```python
# Validate matrix data
def validate_matrix(doc):
    matrix_data = doc.get("price_matrix", [])
    
    # Check for duplicates
    seen = set()
    for row in matrix_data:
        key = (row.item_group, row.price_list)
        if key in seen:
            frappe.throw(_("Row {0}: duplicate entry for {1} in {2}").format(row.idx, row.item_group, row.price_list))
        seen.add(key)
    
    # Validate prices
    for row in matrix_data:
        if (row.price or 0) < 0:
            frappe.throw(_("Row {0}: price cannot be negative").format(row.idx))
```

### 4.7 fetch_from: Auto-populate Fields from Linked Documents

`fetch_from` lets a field automatically copy a value from a linked (Link) field's target document.  This avoids a round-trip `frappe.call` in client scripts for simple lookups.

```json
{
  "fieldname": "customer_group",
  "fieldtype": "Data",
  "label": "Customer Group",
  "fetch_from": "customer.customer_group",
  "read_only": 1,
  "in_list_view": 0
}
```

- `fetch_from` format: `<link_fieldname>.<target_fieldname>`
- The field is populated automatically when the Link field changes (client-side) and on `validate` (server-side).
- Mark the field `read_only: 1` so users cannot override the fetched value.

You do not need to call anything for this in your controller: Frappe fills `fetch_from` fields while it validates the document's Link fields on every save. If you need the value earlier (for example in `before_validate`), read it yourself:

```python
def before_validate(self):
    if self.customer and not self.customer_group:
        self.customer_group = frappe.db.get_value("Customer", self.customer, "customer_group")
```

### 4.8 Working with Child Tables

A **Child DocType** (`istable: 1`) represents a one-to-many relationship — the rows of a child table belong to a single parent document.

**Key design rules:**
- Set `istable: 1` in the DocType definition.
- The child table must have `parent`, `parenttype`, and `parentfield` system fields (added automatically by Frappe).
- Reference the child DocType from the parent using a `Table` field: `"fieldtype": "Table", "options": "My Child DocType"`.
- Child DocType permissions are inherited from the parent — you do not set separate permissions on child tables.
- Use `permlevel` on child fields to restrict access to sensitive columns (e.g. cost fields visible only to managers).

Child DocTypes implement the **Aggregate Pattern** from Domain-Driven Design. They represent **part-of** relationships (not has-a), maintain lifecycle dependency on their parent, and are saved in the parent's transaction.

**The three mandatory fields in every child record:**
```python
parent      = "SAL-001"        # Parent document name
parenttype  = "Sales Order"    # Parent DocType name
parentfield = "items"          # Field name in parent
```

**Database schema (abridged):**
```sql
CREATE TABLE `tabSales Order Item` (
    `name` varchar(140) NOT NULL,
    `parent` varchar(140) DEFAULT NULL,
    `parentfield` varchar(140) DEFAULT NULL,
    `parenttype` varchar(140) DEFAULT NULL,
    `idx` int(8) NOT NULL DEFAULT 0,
    `item_code` varchar(140) DEFAULT NULL,
    `qty` decimal(21,9) NOT NULL DEFAULT 0,
    `rate` decimal(21,9) NOT NULL DEFAULT 0,
    PRIMARY KEY (`name`),
    KEY `parent` (`parent`)
);
```

**Working with child tables:**
```python
# Add child row
doc = frappe.get_doc("Sales Order", "SAL-001")
doc.append("items", {
    "item_code": "ITEM-001",
    "qty": 10,
    "rate": 100
})
doc.save()

# Iterate children and validate/compute in the parent's controller
for item in doc.items:
    if item.qty <= 0:
        frappe.throw(_("Row {0}: quantity must be greater than 0").format(item.idx))
    item.amount = item.qty * item.rate
doc.save()   # one save for all rows; never save inside the loop

# Remove child
doc.remove(doc.items[0])
doc.save()

# Query children directly
items = frappe.get_all("Sales Order Item",
    filters={"parent": "SAL-001", "parenttype": "Sales Order"},
    fields=["item_code", "qty", "rate"]
)
```

**Avoid the N+1 problem:**
```python
# Bad: N+1 queries
for item in parent.items:
    item_details = frappe.get_doc("Item", item.item_code)  # N queries!

# Good: batch query
item_codes = [item.item_code for item in parent.items]
items_data = {i.name: i for i in frappe.get_all("Item",
    filters={"name": ["in", item_codes]},
    fields=["name", "item_name", "standard_rate"]
)}
for item in parent.items:
    details = items_data.get(item.item_code)
```

**CDT (Child DocType) vs CDN (Child DocName):**
- CDT = the DocType name of the child table (e.g., `"Sales Order Item"`)
- CDN = the unique name of a specific child record (a generated hash such as `"a1b2c3d4e5"`, or a temporary `new-sales-order-item-…` name before the first save)

In client scripts, `cdt` and `cdn` are passed to child table event handlers:
```javascript
frappe.ui.form.on('Sales Order Item', {
    qty: function(frm, cdt, cdn) {
        let row = locals[cdt][cdn];  // Access the specific row
        row.amount = row.qty * row.rate;
        frm.refresh_field('items');
    }
});
```

## 🛠️ Practical Exercises

Try each exercise yourself first, then compare with the [solutions](SOLUTIONS.md).

### Exercise 4.1: Create a Master DocType

**Starting state:** a custom app installed on a developer-mode site, with no DocTypes.

Create a DocType "Library Book" in the UI with a Data title, a Select status, a Currency price, a Link to Supplier, and a naming series `BOOK-.YYYY.-.#####`.

**Done when:** `library_book.json` appears in your app folder, a new record is named like `BOOK-2024-00001`, and `frappe.get_meta("Library Book").get_link_fields()` lists the Supplier field.

### Exercise 4.2: Implement a Matrix Child Table

**Starting state:** the app from Exercise 4.1.

Create the "Price Matrix" child DocType from section 4.6, add it as a Table field to a parent DocType, and call the duplicate/negative-price validation from the parent's `validate`.

**Done when:** saving a parent with two rows for the same item group and price list is rejected with your message, and the child DocType's JSON has `"istable": 1` and no permissions.

### Exercise 4.3: Customize an Existing DocType

**Starting state:** a site with ERPNext installed; Sales Order's `customer` field is labelled "Customer".

Relabel it to "Client Name" and make `po_no` mandatory using `frappe.make_property_setter` in a patch, then export the Property Setters as fixtures.

**Done when:** the form shows the new label, saving without a PO number fails, `fixtures/property_setter.json` contains both records, and no file under `apps/erpnext` was modified (`git status` there is clean).

## 🚀 Best Practices

### DocType Design

- **Choose the right DocType type** based on use case
- **Use consistent naming conventions** across your app
- **Implement proper validation** at the field level
- **Design for scalability** with future requirements in mind

### Field Management

- **Use appropriate field types** for data validation
- **Implement field dependencies** for dynamic forms
- **Add helpful descriptions** and placeholders
- **Consider mobile responsiveness** in field layout

### Performance Optimization

- **Minimize custom fields** in high-traffic DocTypes
- **Use efficient indexing** for frequently queried fields
- **Cache metadata** for faster loading
- **Optimize child table queries** with proper filters

## 📖 Further Reading

- [Understanding DocTypes](https://docs.frappe.io/framework/user/en/basics/doctypes)
- [Field Types](https://docs.frappe.io/framework/user/en/basics/doctypes/fieldtypes)
- [Customizing DocTypes](https://docs.frappe.io/framework/user/en/basics/doctypes/customize)

## 🎯 Chapter Summary

Advanced DocType design is fundamental to building robust ERPNext applications:

- **DocType types** define behavior and lifecycle
- **Naming series** provide flexible document identification
- **Field types** ensure data integrity and user experience
- **Meta system** manages all DocType metadata efficiently
- **Property setters** enable customization without core modifications
- **Child tables** hold line items and matrix-style data inside a parent document

---

**Next Chapter**: Deep dive into controller methods and document lifecycle.

