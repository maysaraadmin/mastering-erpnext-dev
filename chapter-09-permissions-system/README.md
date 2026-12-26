# Chapter 9: The Permissions System for Developers

## 🎯 Learning Objectives

By the end of this chapter, you will master:
- **How to design** role-based access control for custom apps
- **Implementing** DocType-level and field-level permissions
- **Understanding** row-level permissions with User Permissions and query conditions
- **Creating** custom permission checks in code
- **Debugging** why a user can or cannot see a document

The examples use the `Tracked Asset` DocType from the Asset Management project (`projects/asset_management`). The code shown in 9.2 and 9.5 is also in `permission_rules/`.

## 📚 Chapter Topics

### 9.1 Role-Based Access Control Architecture

**Core concepts**

**Permission** — a specific right to perform an action on a DocType. Stored as `DocPerm` rows on the DocType (or `Custom DocPerm` rows when customised on a site).

**Role** — a named group that permission rules are granted to. Users inherit all permissions from all their roles — **permissions are additive across roles**.

**Role Profile** — a collection of roles assigned as a group (simplifies user management).

**User Permission** — restricts a user to specific records (see 9.4).

Frappe's access control operates at three levels:

1. **DocType level** — can the user access this DocType at all? (role permissions at permlevel 0)
2. **Field level** — which fields can the user see/edit? (controlled by `permlevel`)
3. **Document level** — which specific records can the user access? (If Owner, User Permissions, sharing, permission hooks)

**Permission types**

| Permission | Description |
|-----------|-------------|
| **Read** | View documents and fields |
| **Write** | Modify documents and fields |
| **Create** | Create new documents |
| **Delete** | Remove documents |
| **Submit** | Submit documents (submittable DocTypes) |
| **Cancel** | Cancel submitted documents |
| **Amend** | Create amended versions of cancelled documents |
| **Report** | Access reports |
| **Export** | Export data |
| **Import** | Import data |
| **Print** | Print documents |
| **Email** | Email documents |
| **Share** | Share documents with other users |

**Creating roles**

Create roles once, in your app's `after_install` hook, or export them as fixtures (`fixtures = [{"dt": "Role", "filters": [["name", "in", ["Asset Manager", "Asset User"]]]}]`).

```python
# your_app/setup.py
import frappe

def create_custom_roles():
    """Create the roles used by the app (idempotent)."""
    for role_name in ("Asset Manager", "Asset User"):
        if not frappe.db.exists("Role", role_name):
            frappe.get_doc({
                "doctype": "Role",
                "role_name": role_name,
                "desk_access": 1,
            }).insert(ignore_permissions=True)
```

### 9.2 DocType-Level Permissions

**Ship permissions in the DocType JSON**

For a DocType your app owns, permission rules belong in the `permissions` list of the DocType's `.json` file (edit them in the DocType form in developer mode). `permission_rules/asset_permissions.json` shows that section for `Tracked Asset`. It is the variant this chapter builds on, not the one shipped in the project, where Asset User can only read:

```json
{
  "doctype": "Tracked Asset",
  "permissions": [
    {"role": "Asset Manager", "permlevel": 0, "read": 1, "write": 1, "create": 1, "delete": 1,
     "submit": 1, "cancel": 1, "amend": 1, "report": 1, "export": 1,
     "print": 1, "email": 1, "share": 1},
    {"role": "Asset User", "permlevel": 0, "read": 1, "report": 1, "print": 1, "email": 1},
    {"role": "Asset User", "permlevel": 0, "read": 1, "write": 1, "create": 1,
     "report": 1, "export": 1, "print": 1, "email": 1, "if_owner": 1}
  ]
}
```

**"If Owner"**

When `if_owner` is set on a rule, its rights apply only to documents where `doc.owner == user` — the user who **created** the document. It does not mean "own department" or "assigned to me". `create` is never owner-dependent (a new document has no owner yet).

That is why Asset User has two rules above. The first lets the role read assets in general; the hooks in 9.5 then narrow that down to assets the user created or holds. With the `if_owner` rule alone a custodian could never open an asset someone else created, because hooks can only take rights away.

**Changing permissions on an existing site**

Do **not** insert `Custom DocPerm` rows yourself. As soon as one `Custom DocPerm` exists for a DocType, Frappe ignores all of that DocType's standard `DocPerm` rows, so every other role silently loses access. The helpers in `frappe.permissions` copy the standard rules first and then apply your change — the same thing the Role Permission Manager does:

```python
from frappe.permissions import add_permission, update_permission_property

# Add a rule for a role (grants "read" at permlevel 0 unless ptype is given)
add_permission("Tracked Asset", "Asset User", permlevel=0)

# Then switch individual rights on or off
update_permission_property("Tracked Asset", "Asset User", 0, "write", 1)
update_permission_property("Tracked Asset", "Asset User", 0, "export", 0)
```

`frappe.permissions.reset_perms("Tracked Asset")` deletes the customisations and restores the standard rules.

**Checking permissions in code**

```python
import frappe

# DocType-level: may the current user read Sales Orders at all?
frappe.has_permission("Sales Order", "read")

# Document-level: pass a document (or its name) as doc
frappe.has_permission("Sales Order", "write", doc="SO-0001")

# Raise frappe.PermissionError instead of returning False
frappe.has_permission("Sales Order", "write", doc="SO-0001", throw=True)

# On a loaded document
doc = frappe.get_doc("Sales Order", "SO-0001")   # get_doc itself does NOT check permissions
doc.check_permission("write")                      # raises frappe.PermissionError

# Restrict a whitelisted method to certain roles
frappe.only_for(("Asset Manager", "System Manager"))

# Evaluated role permissions for a user on a DocType
perms = frappe.permissions.get_role_permissions(
    frappe.get_meta("Sales Order"),
    frappe.session.user
)
# e.g. {"read": 1, "write": 1, "create": 0, ...}

# Roles of the current user
"Sales Manager" in frappe.get_roles()
```

> **`frappe.get_doc`, `frappe.get_all` and `frappe.db.*` never check permissions.** Inside a `@frappe.whitelist()` method, either use the permission-aware API (`frappe.get_list`, `doc.check_permission`, `frappe.has_permission(..., throw=True)`) or check explicitly before returning data.

### 9.3 Field-Level Permissions

Field-level access is controlled by **permission levels**. Each field has a `permlevel` property (0–9), and each permission rule is granted at one permlevel. Permlevel has nothing to do with child tables — it groups fields of the same DocType.

**Critical rules:**
- Level 0 is mandatory for document access — without it, users cannot access the document at all
- Permission levels are NOT cumulative — having level 2 does NOT grant access to level 0 or 1
- You must explicitly grant permissions at each level you want users to access
- Only `read` and `write` are meaningful above level 0

**Example setup:**

```
Fields:
- customer (permlevel: 0)
- order_date (permlevel: 0)
- discount_percentage (permlevel: 1)
- profit_margin (permlevel: 2)

Role: Sales User
  - Level 0: Read, Write, Create
  - Level 1: Read, Write
  - Level 2: Read only

Role: Sales Manager
  - Level 0: Read, Write, Create, Delete
  - Level 1: Read, Write
  - Level 2: Read, Write   ← can edit sensitive fields

Result: Sales User can read/write customer and order_date,
        read/write discount_percentage, but only read profit_margin
```

**Typical permlevel scheme:**
- Level 0: Basic fields everyone needs (customer, date, total)
- Level 1: Standard editable fields (discount, notes)
- Level 2: Sensitive fields (profit margin, cost)
- Level 3+: Admin-only fields

To put a field of a standard DocType on a higher level without touching core, set its `permlevel` with Customize Form (stored as a Property Setter), then grant the level to the roles that need it with `add_permission("Sales Order", "Sales Manager", permlevel=2)`.

**Permlevel is enforced on the server.** When a document is sent to the browser or returned by `frappe.get_list` / the REST API, values at a permlevel the user cannot read are removed (`Document.apply_fieldlevel_read_permissions`). On save, values at a permlevel the user cannot write are reset to the stored value. The field check is an exact match, not a range: `doc.has_permlevel_access_to("profit_margin", permission_type="read")`.

> Hiding a field in a Client Script (`frm.set_df_property("cost", "hidden", 1)`) is a UI convenience, **not** security: the value has already been sent to the browser and is still returned by the API. Use permlevel for anything confidential.

### 9.4 Row-Level Permissions with User Permissions

**Role permissions** control *what DocTypes* a role can access. **User Permissions** control *which specific records* a user can see within those DocTypes.

A User Permission entry says: *"User X may only access documents that link to value Z of DocType Y."*

```python
from frappe.permissions import add_user_permission

# alice may only work with documents linked to the company "Acme Corp"
add_user_permission("Company", "Acme Corp", "alice@example.com")

# john may only see Sales Orders of customer "ABC Corp";
# other DocTypes linking to Customer are not restricted
add_user_permission("Customer", "ABC Corp", "john@example.com", applicable_for="Sales Order")
```

**Key rules:**
- If a user has *no* User Permission for a DocType, they see *all* records (subject to role permissions).
- Once *any* User Permission exists for a user + DocType, it acts as an allow-list — only matching records are accessible.
- `applicable_for` scopes the restriction to a single DocType; without it the restriction applies everywhere the allowed DocType appears as a Link field.
- A Link field with **Ignore User Permissions** checked is skipped.

**How it works at query time**

When John opens the Sales Order list, or code calls `frappe.get_list("Sales Order")` as John, Frappe adds a condition equivalent to:

```sql
WHERE `tabSales Order`.`customer` = 'ABC Corp'
```

> **`frappe.get_all()` does not do this.** `get_all` is `get_list` with `ignore_permissions=True`: it applies neither role permissions, nor User Permissions, nor `permission_query_conditions`. Row-level restrictions are applied by `frappe.get_list()`, the List/Report views, link-field search and the REST API (`/api/resource/...`). A whitelisted method that returns `frappe.get_all(...)` results to the client bypasses everything in this chapter.

```python
# Inspect a user's User Permissions
user_perms = frappe.permissions.get_user_permissions("john@example.com")
# {"Customer": [{"doc": "ABC Corp", "applicable_for": "Sales Order", "is_default": 0, ...}]}
```

### 9.5 Custom Permission Checks with Hooks

User Permissions cover "restrict by linked value". For rules they cannot express, use two hooks. The most secure pattern uses both: `permission_query_conditions` filters lists, `has_permission` guards individual documents.

| | `permission_query_conditions` | `has_permission` |
|---|---|---|
| Level | DocType (list queries) | Single document |
| Returns | SQL WHERE string | `False` / `None` |
| Runs | In the database query | In Python, per document |
| Use case | Filter lists/reports | Guard open/save/submit/delete |

**`permission_query_conditions`**

Adds a SQL condition to permission-aware list queries (`frappe.get_list`, List View, Report View, link search). It is **not** applied by `frappe.get_all` or `frappe.db.*`.

**Important rules:**
- Return a SQL condition string **without** the `WHERE` keyword
- Always pass values through `frappe.db.escape()` — never interpolate them into the string directly
- Return `""` or `None` for no filtering
- Use backtick-quoted table names: `` `tabDocType`.`fieldname` ``

**`has_permission`**

Called when permission is checked for a **specific document** (`frappe.has_permission(..., doc=...)`, `doc.check_permission()`, opening or saving a form, REST calls).

**Key behavior:**
- Return `False` to deny access (even if the user has role-based permission)
- Return `None` to defer to the next hook and the default permission checks
- A hook can only **deny**: returning `True` does not grant anything the user's roles do not already allow
- Hooks are called in **reverse order** (last registered hook runs first); the first one that returns a non-`None` value decides
- Always look at `ptype` — a hook that ignores it gives the same answer for read, write, submit and delete
- The hook is not called for Administrator

**Example: custodians may view their assets, managers see everything**

```python
# asset_management_app/permissions.py  (permission_rules/row_level_permissions.py)
import frappe

MANAGER_ROLES = {"System Manager", "Asset Manager"}
READ_ONLY_PTYPES = ("read", "select", "print", "email", "report")


def _get_employee(user):
    return frappe.db.get_value("Employee", {"user_id": user}, "name")


def get_permission_query_conditions(user=None):
    user = user or frappe.session.user

    if MANAGER_ROLES.intersection(frappe.get_roles(user)):
        return ""  # no restriction

    # Everyone else: assets they created or hold as custodian
    conditions = [f"`tabTracked Asset`.`owner` = {frappe.db.escape(user)}"]

    employee = _get_employee(user)
    if employee:
        conditions.append(f"`tabTracked Asset`.`custodian` = {frappe.db.escape(employee)}")

    return "(" + " or ".join(conditions) + ")"


def has_permission(doc, ptype="read", user=None):
    user = user or frappe.session.user

    if MANAGER_ROLES.intersection(frappe.get_roles(user)):
        return None

    if doc.owner == user:
        return None

    # A custodian may look at the asset but not change, submit or delete it
    if doc.custodian and doc.custodian == _get_employee(user):
        return None if ptype in READ_ONLY_PTYPES else False

    return False
```

```python
# hooks.py
permission_query_conditions = {
    "Tracked Asset": "asset_management_app.permissions.get_permission_query_conditions"
}
has_permission = {
    "Tracked Asset": "asset_management_app.permissions.has_permission"
}
```

**Approval limits are not permissions.** Rules such as "orders above 100,000 need a manager" are better built with a **Workflow** (states, transitions and the role allowed to perform each transition) or ERPNext's **Authorization Rule**, both configurable without code. Use a `before_submit` controller check only for rules those tools cannot express.

### 9.6 Permission Flow, Debugging and Performance

**Permissions decision flowchart**

This is the flow for permission-aware access (desk, REST API, `frappe.get_list`, `frappe.has_permission`). Administrator bypasses all checks. Lists and single documents take different paths:

```
        LIST (get_list, List View)              ONE DOCUMENT (open, save, submit, API)
                   │                                          │
                   ▼                                          ▼
  Role with READ on the DocType?           Role with the right (read, write, ...)
                   │                       on the DocType? With "If Owner": is the
        No ────────┤                       user the owner?
        │          │ Yes                                      │
        │          ▼                              No ─────────┤
        │   Add WHERE conditions:                 │           │ Yes
        │   • "If Owner" rules                    │           ▼
        │   • User Permissions                    │   Do the User Permissions match?
        │   • permission_query_conditions         │   Does no has_permission hook
        │          │                              │   return False?
        │          ▼                              │           │
        │   ✅ matching rows                       │◄── No ────┤
        │   + rows shared with the user           │           │ Yes
        ▼                                         ▼           ▼
  Only documents shared              Shared with the user   ✅ ALLOWED
  with the user (if any)             for this right?
                                       Yes → ✅ ALLOWED
                                       No  → ❌ DENIED

  In both cases fields with a permlevel the user's roles do not cover are hidden or read-only.
```

**Permission management tools**

1. **Role Permission Manager** (`/app/permission-manager`) — review and edit the rules for a role on a DocType
2. **Role Permission for Page and Report** (`/app/role-permission-for-page-and-report`) — control access to pages and reports
3. **User Permissions** (`/app/user-permission`) — restrict users to specific document records
4. **Permission Inspector** (`/app/permission-inspector`, **v15+**) — explains step by step why a user has or does not have a permission on a document

**Debugging in `bench console`**

```python
# Trace why a user cannot see a document
frappe.set_user("alice@example.com")
print(frappe.has_permission("Sales Order", "read", doc="SO-0001"))
print(frappe.permissions.get_user_permissions("alice@example.com"))

# v15+: print every step of the evaluation
frappe.has_permission("Sales Order", "read", doc="SO-0001", debug=True)

# Compare what the user sees with what exists
len(frappe.get_list("Sales Order", limit_page_length=0))   # permission-aware
len(frappe.get_all("Sales Order"))                         # ignores permissions

# DocTypes the current user can read
frappe.permissions.get_doctypes_with_read()
```

**Keeping permission queries fast**

`permission_query_conditions` runs on every list query for the DocType, so keep it cheap:
- Resolve lookups (the user's employee, department, …) once in Python and return a simple column comparison; avoid correlated subqueries in the condition.
- Index the column you filter on: set **Index** (`"search_index": 1`) on the field in the DocType.
- Check the result with `EXPLAIN` in `bench --site <site> mariadb` on the query the List View produces.

## 🛠️ Practical Exercises

Try each exercise yourself first, then compare with the [solutions](SOLUTIONS.md).

### Exercise 9.1: Create Role-Based Permission System

Create a complete permission system for an asset management app:
1. Define custom roles (Asset Manager, Asset User)
2. Configure DocType permissions
3. Set up field-level restrictions
4. Implement row-level access control

**Starting state:** a site with the Asset Management project app installed, the `Tracked Asset` permissions from `permission_rules/asset_permissions.json`, and two test users — one with `Asset Manager`, one with only `Asset User`. `purchase_amount` is mandatory; decide what that means for a user who may not write it.
**Done when:** the Asset User can create an asset and edit their own, but gets a permission error opening an asset created by the manager; `purchase_amount` is on permlevel 1 and is missing from `/api/resource/Tracked Asset/<name>` for the Asset User; the manager still sees and edits everything.

### Exercise 9.2: Implement Match Conditions

Create dynamic match conditions for:
1. Custodian-based asset access
2. Company-based asset access
3. Customer-specific Sales Order access

**Starting state:** `permission_rules/row_level_permissions.py` registered in `hooks.py`; three submitted `Tracked Asset` records with different custodians and companies; no User Permissions.
**Done when:** for a non-manager, `frappe.get_list("Tracked Asset")` returns only the allowed records while `frappe.get_all` still returns all three (explain why); a custodian can read but not save their asset; a user name containing a quote character does not break the query; item 3 is solved with a User Permission, not code.

### Exercise 9.3: Optimize Permission Queries

Measure and improve a permission-filtered list:
1. Add a database index for each field used in the condition
2. Analyze the list query with `EXPLAIN`
3. Remove per-row lookups from the hook

**Starting state:** the hooks from Exercise 9.2 and at least 10,000 `Tracked Asset` rows (generate them in `bench console`); `custodian` and `owner` have no index.
**Done when:** you can show the `EXPLAIN` output for the List View query before and after (full scan → `index_merge` over `owner` and `custodian`), and the hook runs a fixed number of queries regardless of how many rows are listed.

## 🤔 Thought Questions

1. How do you balance security with usability in permission design?
2. When should you use row-level permissions vs DocType-level permissions?
3. How do you handle permission inheritance in hierarchical structures?
4. What are the performance implications of complex permission rules?

## 📖 Further Reading

- [Frappe Framework — Users and Permissions](https://docs.frappe.io/framework/user/en/basics/users-and-permissions)
- [ERPNext — Role Based Permissions](https://docs.frappe.io/erpnext/role-based-permissions)
- [ERPNext — User Permissions](https://docs.frappe.io/erpnext/user-permissions)

## 🎯 Chapter Summary

The permissions system provides comprehensive access control:

- **Role-based access** provides scalable permission management; permissions are additive across roles
- **DocType permissions** live in the DocType JSON; customise them with `frappe.permissions` helpers, never by inserting `Custom DocPerm` rows
- **Field permissions** use `permlevel` and are enforced on the server
- **Row-level permissions** use User Permissions and `permission_query_conditions` — applied by `frappe.get_list`, not `frappe.get_all`
- **`has_permission` hooks** can only deny, and must respect `ptype`
- **Values in SQL conditions** always go through `frappe.db.escape()`
