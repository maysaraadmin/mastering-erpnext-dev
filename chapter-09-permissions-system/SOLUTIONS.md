# Chapter 9: Exercise Solutions

Try each [exercise](README.md) first. The first two solutions use the `asset_management_app` project from this book.

## Exercise 9.1: Create Role-Based Permission System

**Roles and DocType rules** are the ones in `permission_rules/asset_permissions.json`. Put its `permissions` list into `tracked_asset.json` and run `bench --site <site> migrate`.

**The restricted field.** Give `purchase_amount` permlevel 1 in the DocType, and add one rule for the manager at that level:

```json
{"role": "Asset Manager", "permlevel": 1, "read": 1, "write": 1}
```

Asset User gets no rule at level 1. The field then disappears from the form, from list views and from the REST response.

**The trap: a mandatory field that the user cannot write.** Frappe first removes values the user may not set, then checks mandatory fields. An Asset User can therefore never create an asset while `purchase_amount` is mandatory, even if the request contains an amount. So untick **Mandatory** on the field and move the rule to the step that only a manager can take:

```python
# asset_management_app/permissions.py
import frappe
from frappe import _


def require_purchase_amount(doc, method=None):
    if not doc.purchase_amount:
        frappe.throw(_("Enter the purchase amount before submitting."), frappe.MandatoryError)
```

```python
# hooks.py
doc_events = {
    "Tracked Asset": {"before_submit": "asset_management_app.permissions.require_purchase_amount"},
}
```

The project's controller also refuses an amount of zero. An empty Currency field is stored as `0`, so in `validate_amounts` change that check to reject only negative values.

**Row-level access.** Register the two hooks from `permission_rules/row_level_permissions.py`, as described at the top of that file. The `if_owner` rule lets the user edit their own assets, and the hooks hide the others.

To check the result, use the API as each user. The form may hide what the API still returns:

```bash
curl -s "http://<site>:8000/api/resource/Tracked%20Asset/<name>" \
  -H "Authorization: token <api_key>:<api_secret>"
```

For the Asset User, their own asset comes back without `purchase_amount`, and the manager's asset returns HTTP 403.

## Exercise 9.2: Implement Match Conditions

1. **Custodian** is what `row_level_permissions.py` already does.
2. **Company:** the rule in this solution is "a user with the role Asset Auditor may *read* all assets of their own company".

```python
# asset_management_app/permissions.py
import frappe

MANAGER_ROLES = {"System Manager", "Asset Manager"}
AUDITOR_ROLE = "Asset Auditor"
READ_ONLY_PTYPES = ("read", "select", "print", "email", "report")


def _get_employee(user):
    return frappe.db.get_value("Employee", {"user_id": user}, ["name", "company"], as_dict=True)


def get_permission_query_conditions(user=None):
    user = user or frappe.session.user
    roles = set(frappe.get_roles(user))
    if roles & MANAGER_ROLES:
        return ""

    conditions = [f"`tabTracked Asset`.`owner` = {frappe.db.escape(user)}"]
    employee = _get_employee(user)
    if employee:
        conditions.append(f"`tabTracked Asset`.`custodian` = {frappe.db.escape(employee.name)}")
        if AUDITOR_ROLE in roles:
            conditions.append(f"`tabTracked Asset`.`company` = {frappe.db.escape(employee.company)}")
    return "(" + " or ".join(conditions) + ")"


def has_permission(doc, ptype="read", user=None):
    user = user or frappe.session.user
    roles = set(frappe.get_roles(user))
    if roles & MANAGER_ROLES or doc.owner == user:
        return None

    employee = _get_employee(user)
    if employee and ptype in READ_ONLY_PTYPES:
        if doc.custodian == employee.name:
            return None
        if AUDITOR_ROLE in roles and doc.company == employee.company:
            return None
    return False
```

Give Asset Auditor a `read` rule on Tracked Asset as well. A hook can only take rights away; it cannot grant them.

3. **Customer-specific Sales Orders** need no code:

```python
frappe.get_doc(
    {
        "doctype": "User Permission",
        "user": "rep@example.com",
        "allow": "Customer",
        "for_value": "<customer>",
        "apply_to_all_doctypes": 0,
        "applicable_for": "Sales Order",
    }
).insert()
```

**Why does `get_all` still return all three assets?** It calls `get_list` with `ignore_permissions=True`, which skips role rules, User Permissions and the query condition alike. It is meant for code that has already decided what the user may see.

**Why does a quote not break the query?** Every value passes through `frappe.db.escape()`, which adds the surrounding quotes and escapes those inside. To test it, use a user like `o'brien@example.com`.

## Exercise 9.3: Optimize Permission Queries

The condition is `owner = … OR custodian = …`, and that `OR` decides everything. An index on `custodian` alone is not enough, because the database would still have to read the whole table for the `owner` part. Both columns need an index:

```python
# asset_management_app/patches/add_permission_indexes.py
import frappe


def execute():
    frappe.db.add_index("Tracked Asset", ["custodian"])
    frappe.db.add_index("Tracked Asset", ["owner"])
```

Register it under `[post_model_sync]`. `owner` is a standard field, so it has no **Index** checkbox in the DocType.

```sql
EXPLAIN SELECT name FROM `tabTracked Asset`
WHERE (owner = 'user@example.com' OR custodian = 'HR-EMP-00001')
ORDER BY modified DESC LIMIT 20;
```

One measurement with 10,000 rows, five of them visible to the user, on MariaDB 10.6:

| Indexes | `type` | `key` | Time per query |
|---|---|---|---|
| None | `ALL` | `NULL` | 4.5 ms |
| `custodian` only | `index` | `modified` | 23 ms |
| `custodian` and `owner` | `index_merge` | `owner_index,custodian_index` | 0.9 ms |

Your numbers will differ. The middle row is the lesson: with only one index the query got *slower*. The optimizer chose to walk the `modified` index and test each row, which takes long when few rows match. Always measure again after adding an index.

**Per-row lookups.** `get_permission_query_conditions` runs once per list request, so its single Employee query does not grow with the number of rows. Keep it that way: put the user's values into the condition, and never build a list of permitted document names in Python. `has_permission` runs only when one document is opened, not for the rows of a list.
