# Chapter 36: Field Type Reference

This chapter lists every field type you can pick in the DocType editor, how each one is stored, and the DocField properties that matter in day-to-day work.

The list is taken from the `fieldtype` options in `frappe/core/doctype/docfield/docfield.json` and the storage types from `frappe/database/mariadb/database.py` (`type_map`), both on the `version-15` branch. If a type is not in this chapter, it does not exist in v15.

## 36.1 How fields become columns

- Every field whose type stores a value becomes one column in the DocType's table (`tab<DocType Name>`), named after the `fieldname`.
- `Data`, `Link`, `Select` and similar short types are `varchar(140)` by default. Set the **Length** property to change it.
- Layout and display types (`Section Break`, `HTML`, `Button`, …) create no column.
- `Table` and `Table MultiSelect` create no column either: their rows live in the child DocType's own table and point back with `parent`, `parenttype` and `parentfield`.
- Too many `varchar` columns can exceed MariaDB's row-size limit. Prefer `Small Text` or `Text` for values that are not filtered or indexed (see `bench trim-tables` in Chapter 32).

## 36.2 Types that store a value

| Field type | MariaDB column | Notes |
|---|---|---|
| Data | varchar(140) | Single line of text. `options` may be `Email`, `Name`, `Phone`, `URL`, `Barcode` or `IBAN` to enable validation. |
| Small Text | text | Short multi-line text. |
| Text | text | Multi-line text. |
| Long Text | longtext | Large multi-line text. |
| Text Editor | longtext | Rich text (HTML) editor. |
| Markdown Editor | longtext | Markdown with preview. |
| HTML Editor | longtext | Raw HTML source editor. |
| Code | longtext | Code editor. `options` sets the language, for example `Python` or `JSON`. |
| JSON | json | JSON value with a code editor. |
| Int | int(11) | Whole number. |
| Float | decimal(21,9) | Decimal number. `precision` controls displayed decimals. |
| Currency | decimal(21,9) | Amount. `options` names the Currency field or expression that supplies the currency. |
| Percent | decimal(21,9) | Percentage. |
| Check | int(1) | 0 or 1. |
| Rating | decimal(3,2) | Star rating stored as a fraction between 0 and 1. |
| Duration | decimal(21,9) | Stored in seconds, edited as days/hours/minutes/seconds. |
| Date | date | |
| Datetime | datetime(6) | Stored in the site's system time zone. |
| Time | time(6) | |
| Select | varchar(140) | `options` is one choice per line. |
| Autocomplete | varchar(140) | Free text with suggestions from `options`. |
| Link | varchar(140) | Stores the `name` of a document of the DocType given in `options`. |
| Dynamic Link | varchar(140) | Like Link, but `options` names another field on the form that holds the target DocType. |
| Read Only | varchar(140) | A stored value the user cannot edit in the form; usually filled with `fetch_from`. |
| Password | text | The column holds only a placeholder; the real value is stored encrypted in the `__Auth` table. Read it with `doc.get_password("fieldname")`. |
| Attach | text | Stores the file URL of an uploaded File. |
| Attach Image | text | Same as Attach, restricted to images, with a preview. |
| Signature | longtext | Drawn signature saved as image data. |
| Color | varchar(140) | Colour picker; stores the colour string. |
| Barcode | longtext | Renders the entered value as a barcode. |
| Geolocation | longtext | Map control; stores GeoJSON. |
| Icon | varchar(140) | Icon picker. |
| Phone | varchar(140) | Phone number with country-code picker. |

## 36.3 Types that store nothing

| Field type | Purpose |
|---|---|
| Section Break | Starts a new section. `collapsible` makes it foldable. |
| Column Break | Starts a new column inside a section. |
| Tab Break | Starts a new tab. |
| Fold | Everything after it is hidden behind "show more". |
| Heading | A heading inside the form. |
| HTML | Displays the static HTML written in `options`, or whatever a client script renders into the field's wrapper. It is not an editor. |
| Image | Displays the image held in another field; `options` is the fieldname of an `Attach Image` field. It is not an upload control. |
| Button | Fires a client script event named after the fieldname. |
| Attachment Gallery | Shows the document's attachments as a gallery. |
| Table | Editable grid of child rows; `options` is the child DocType. |
| Table MultiSelect | Tag-style multi-select; `options` is a child DocType whose first Link field is the thing being selected. Stored as child rows, not as text. |

There is no `MultiSelect`, `Radio` or `Hidden` field type. Use `Table MultiSelect` for multiple choice, `Select` for single choice, and the `hidden` property to hide any field.

## 36.4 DocField properties you will use

| Property | Meaning |
|---|---|
| `reqd` | Mandatory. |
| `default` | Default value. |
| `options` | Meaning depends on the type (see the tables above). |
| `length` | Column length for varchar types. |
| `precision` | Displayed decimals for Float, Currency and Percent. |
| `non_negative` | Rejects negative numbers. |
| `unique` | Adds a unique index. |
| `search_index` | Adds a database index. |
| `read_only`, `hidden` | Form behaviour only; they are not access control. |
| `permlevel` | Permission level of the field. Roles need a permission rule at that level to read or write it. This is the server-enforced way to restrict a field. |
| `depends_on` | Show the field only when the expression is true, for example `eval:doc.status=="Open"`. |
| `mandatory_depends_on`, `read_only_depends_on` | Conditional mandatory / read-only. |
| `fetch_from` | Copy a value from a linked document, for example `customer.customer_name`. |
| `fetch_if_empty` | Only fetch when the field is empty. |
| `in_list_view`, `in_standard_filter`, `in_global_search` | List view column, list filter, global search. |
| `allow_on_submit` | Field stays editable after submit. |
| `no_copy` | Not copied when a document is duplicated or amended. |
| `set_only_once` | Cannot be changed after the first save. |
| `ignore_user_permissions` | Link field is not restricted by User Permissions. |
| `is_virtual` | Value is computed by a controller property and not stored. |
| `link_filters` | (v15+) Static filters for a Link field, set in the DocType editor. |

## 36.5 Filtering a Link field

In v14 and v15 the usual way is a client script:

```javascript
frappe.ui.form.on("Sales Order", {
	setup(frm) {
		frm.set_query("customer", () => {
			return { filters: { disabled: 0 } };
		});
	},
});
```

A query set on the client only filters the dropdown. If the restriction matters, also check it in the controller's `validate`.

## 36.6 Child tables

A child DocType has **Is Child Table** checked. Its rows are saved and validated as part of the parent document:

- The framework does not call `validate`, `on_update` or other document events on child row controllers. Put the logic in the parent.
- Access rows through the parent: `for row in doc.items:`.
- Add rows with `doc.append("items", {...})`.

```python
import frappe
from frappe import _
from frappe.model.document import Document


class ProjectBudget(Document):
	def validate(self):
		self.total_amount = 0
		for row in self.lines:
			if row.amount < 0:
				frappe.throw(_("Row {0}: Amount cannot be negative").format(row.idx))
			self.total_amount += row.amount
```

`Project Budget` with a `lines` table and a `total_amount` field is an example DocType, not part of ERPNext.

## 36.7 Tree DocTypes

For hierarchical data (Item Group, Territory, Account), check **Is Tree** on the DocType and derive the controller from `NestedSet`:

```python
from frappe.utils.nestedset import NestedSet


class Department(NestedSet):
	nsm_parent_field = "parent_department"
```

The framework maintains the `lft` and `rgt` columns, which makes "all descendants of X" a single range query.

## 36.8 Choosing a type

- Text you will filter or link on: `Data` (or `Link` if it refers to another document).
- Text you only display: `Small Text` / `Text`; rich content: `Text Editor`.
- Money: `Currency`, never `Float`.
- A fixed short list: `Select`. A list users maintain: a master DocType plus `Link`.
- Many values: `Table MultiSelect` or a child `Table`.
- Secrets: `Password`, read with `get_password`.
- A value copied from a linked record: any stored type plus `fetch_from`.
