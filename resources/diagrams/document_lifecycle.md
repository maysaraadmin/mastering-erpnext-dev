# Document Lifecycle in Frappe

Verified against `frappe/model/document.py` and `frappe/model/delete_doc.py` (version-15;
the order is the same in version-14).

## docstatus

Every document has a `docstatus`. It can only move forward:

```
                insert()                submit()                 cancel()
   (new) ───────────────► 0 Draft ───────────────► 1 Submitted ───────────────► 2 Cancelled
                           │  ▲                     │                             │
                           └──┘ save()              └─ save() of "Allow on        └─ amend: a NEW draft
                           │                           Submit" fields only           (name-1) with
                           ▼                                                         amended_from set
                        delete()
```

- Only DocTypes with **Is Submittable** can reach 1 and 2. Other DocTypes stay at 0.
- A submitted document cannot be edited, except fields marked **Allow on Submit**.
- A cancelled document cannot be edited or re-submitted. *Amend* copies it into a new draft.
- Only drafts and cancelled documents can be deleted; a submitted document must be cancelled first.
- A **Workflow** adds its own state field on top of this; it does not replace docstatus.

```mermaid
stateDiagram-v2
    [*] --> Draft: insert()
    Draft --> Draft: save()
    Draft --> Submitted: submit()
    Submitted --> Submitted: save() (Allow on Submit fields)
    Submitted --> Cancelled: cancel()
    Cancelled --> Draft: amend (new document)
    Draft --> [*]: delete()
    Cancelled --> [*]: delete()

    note right of Draft: docstatus = 0
    note right of Submitted: docstatus = 1
    note right of Cancelled: docstatus = 2
```

## Hook Order per Action

The same names work as controller methods and as `doc_events` keys in `hooks.py`.

| Action | Hooks, in order |
|--------|-----------------|
| **Insert** (`doc.insert()`) | `before_insert` → `before_naming` → `autoname` → `before_validate` → `validate` → `before_save` → *row written* → `after_insert` → `on_update` → `on_change` |
| **Save** an existing draft (`doc.save()`) | `before_validate` → `validate` → `before_save` → *row written* → `on_update` → `on_change` |
| **Submit** (`doc.submit()`) | `before_validate` → `validate` → `before_submit` → *row written* → `on_update` → `on_submit` → `on_change` |
| **Save after submit** | `before_update_after_submit` → *row written* → `on_update_after_submit` → `on_change` |
| **Cancel** (`doc.cancel()`) | `before_cancel` → *row written* → `on_cancel` → `on_change` |
| **Delete** (`frappe.delete_doc`) | `on_trash` → `on_change` → *link check, rows deleted* → `after_delete` |

```mermaid
flowchart TD
    subgraph Insert
        A1[before_insert] --> A2[before_naming / autoname] --> A3[before_validate] --> A4[validate] --> A5[before_save]
        A5 --> A6[(INSERT)] --> A7[after_insert] --> A8[on_update] --> A9[on_change]
    end
    subgraph Save
        B1[before_validate] --> B2[validate] --> B3[before_save] --> B4[(UPDATE)] --> B5[on_update] --> B6[on_change]
    end
    subgraph Submit
        C1[before_validate] --> C2[validate] --> C3[before_submit] --> C4[(UPDATE docstatus=1)] --> C5[on_update] --> C6[on_submit] --> C7[on_change]
    end
    subgraph Cancel
        D1[before_cancel] --> D2[(UPDATE docstatus=2)] --> D3[on_cancel] --> D4[on_change]
    end
    subgraph Delete
        E1[on_trash] --> E2[on_change] --> E3[(DELETE)] --> E4[after_delete]
    end
```

Things that follow from this order:

- `validate` runs on insert, save **and** submit. Put rules there that must always hold.
- `before_save` does **not** run on submit; `before_submit` does.
- `on_update` runs on insert and on submit as well as on save. There is no `after_save`.
- `before_insert` runs before the document has a name. `after_insert` runs once, after the row exists.
- Hooks that do not exist: `after_save`, `before_update`, `after_update`, `before_delete`. A method with such a name is never called.
- With `doc.flags.ignore_validate = True`, `validate`, `before_save` and `before_submit` are skipped; `before_validate` still runs.
- `frappe.db.set_value` writes directly to the database and runs **none** of these hooks. `doc.db_set` skips validation and all save hooks too; it runs only `before_change` and `on_change`. Use `doc.save()` when your hooks must run.

## Where to Put What

| Goal | Hook |
|------|------|
| Set defaults that depend on other fields | `before_validate` or `validate` |
| Reject invalid data | `validate` (raise with `frappe.throw`) |
| Compute a custom name | `autoname` |
| Create related records once | `after_insert` |
| React to any saved change | `on_update` |
| Post ledger or stock entries | `on_submit`, and reverse them in `on_cancel` |
| Block cancellation | `before_cancel` |
| Block or clean up on deletion | `on_trash` |

## Example

```python
import frappe
from frappe import _
from frappe.model.document import Document


class EquipmentLoan(Document):
	def validate(self):
		if self.return_date and self.return_date < self.loan_date:
			frappe.throw(_("Return Date cannot be before Loan Date"))

	def before_submit(self):
		if not self.approved_by:
			frappe.throw(_("An approver is required before submitting"))

	def on_submit(self):
		frappe.db.set_value("Equipment", self.equipment, "status", "On Loan")

	def on_cancel(self):
		frappe.db.set_value("Equipment", self.equipment, "status", "Available")
```

Everything in one request runs in a single database transaction. If any hook raises, all
writes of that request are rolled back, including those made by earlier hooks. Do not
call `frappe.db.commit()` inside a hook.

## Debugging

- `doc.get_doc_before_save()` returns the previous version in `validate` and `on_update`; `doc.has_value_changed("field")` compares against it.
- To see which hooks fire, add `frappe.logger().error(...)` lines (`info` lines are dropped at the default log level) or set a breakpoint (Chapter 14).
- The **Recorder** (Chapter 16) shows the SQL each save produces.
