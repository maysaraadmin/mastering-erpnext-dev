# Security Guide

Frappe already implements authentication, sessions, CSRF protection, password hashing, role-based permissions and rate limiting. Secure app code is mostly a matter of **using those controls and not bypassing them**. This guide lists the controls and the mistakes that bypass them.

APIs were checked against Frappe `version-15`.

## 1. Every whitelisted method is a public endpoint

`@frappe.whitelist()` exposes a function at `/api/method/<dotted.path>` to **every logged-in user**, whatever their roles. The decorator checks nothing else. The first lines of the function must decide who may call it.

```python
import frappe
from frappe import _


@frappe.whitelist(methods=["POST"])
def close_ticket(name: str, resolution: str):
    doc = frappe.get_doc("Support Ticket", name)
    doc.check_permission("write")  # raises frappe.PermissionError

    doc.status = "Closed"
    doc.resolution = resolution
    doc.save()
    return doc.name
```

`Support Ticket` is an example DocType.

- Check permission on the **document** (`doc.check_permission("write")` or `frappe.has_permission(doctype, "write", doc=doc, throw=True)`), not only on the DocType, so User Permissions and sharing are respected.
- For actions that are not tied to one document, restrict by role: `frappe.only_for("System Manager")` or `frappe.only_for(["Accounts Manager", "System Manager"])`.
- Restrict HTTP verbs with `methods=[...]`. State-changing endpoints should accept `POST` only.
- Never trust the DocType name, field names or filters sent by the client. If a parameter selects a DocType, check it against a fixed allow-list.
- Do not return `str(e)` or tracebacks to the caller; raise with `frappe.throw(_("..."))` and let the framework log the details.

### Guest endpoints

`allow_guest=True` makes the function callable by anyone on the internet without logging in.

- Use it only when necessary (public forms, incoming webhooks).
- Validate every argument, and rate-limit the endpoint (section 6).
- Authenticate machine callers with a signature over the raw request body (Chapter 35).
- Never combine a guest endpoint with `ignore_permissions=True` on a document chosen by the caller.

## 2. Reading data: `get_list` vs `get_all`

| Call | Applies the user's permissions? |
| --- | --- |
| `frappe.get_list(...)` | Yes: role permissions, User Permissions, `permission_query_conditions` |
| `frappe.get_all(...)` | **No** |
| `frappe.db.get_value`, `frappe.db.get_all`, `frappe.db.sql`, `frappe.qb` | **No** |
| `frappe.get_doc(...)` | **No** (loading does not check; call `doc.check_permission()`) |

In code that runs on behalf of a user (whitelisted methods, report scripts, portal pages), use `frappe.get_list`, or check permission explicitly before using the others. Calling `frappe.has_permission("Sales Order")` and then `frappe.get_all("Sales Order")` is still a leak: the first checks that the user may read *some* Sales Orders, the second returns *all* of them.

`ignore_permissions=True` on `insert`, `save` or `delete` is for system actions your code is responsible for (for example creating a log record). Do not use it to make a permission error go away.

## 3. Row-level and field-level access

**Role permissions** (the Permissions table on the DocType, or Role Permissions Manager) say which roles may read, write, create, submit and so on.

**User Permissions** restrict a user to documents linked to specific values, for example one Company or one Territory.

**`permlevel`** restricts individual fields. Give sensitive fields a level above 0; only roles with a permission rule at that level can read or write them. This is enforced on the server for forms, lists, reports and the API. Hiding a field with a client script is not access control.

**`if_owner`** on a permission rule limits it to documents the user created.

For rules that cannot be expressed that way, add hooks in `hooks.py`:

```python
permission_query_conditions = {
    "Support Ticket": "myapp.permissions.ticket_query_conditions",
}
has_permission = {
    "Support Ticket": "myapp.permissions.ticket_has_permission",
}
```

```python
import frappe


def ticket_query_conditions(user):
    """Extra SQL condition for list queries made with frappe.get_list."""
    user = user or frappe.session.user
    if "Support Manager" in frappe.get_roles(user):
        return ""
    return f"(`tabSupport Ticket`.assigned_agent = {frappe.db.escape(user)})"


def ticket_has_permission(doc, ptype=None, user=None):
    """Per-document check. Return False to deny; None to leave the decision to the standard rules."""
    user = user or frappe.session.user
    if "Support Manager" in frappe.get_roles(user):
        return None
    if doc.assigned_agent != user:
        return False
    return None
```

- The query-conditions function returns an SQL fragment. Always pass values through `frappe.db.escape`.
- Implement **both** hooks. The first filters lists; the second protects direct access to a document.
- A `has_permission` hook can only deny. It cannot grant access that role permissions do not already give.

## 4. SQL injection

Never build SQL with f-strings, `%` formatting or concatenation of request data.

```python
# Wrong: injectable
frappe.db.sql(f"select name from `tabCustomer` where customer_group = '{group}'")

# Right: parameterised
frappe.db.sql(
    "select name from `tabCustomer` where customer_group = %s",
    (group,),
)

# Right: named parameters
frappe.db.sql(
    "select name from `tabCustomer` where customer_group = %(group)s and disabled = %(disabled)s",
    {"group": group, "disabled": 0},
)
```

Better still, avoid raw SQL. The ORM and the query builder parameterise for you:

```python
frappe.get_list("Customer", filters={"customer_group": group}, fields=["name"])

customer = frappe.qb.DocType("Customer")
rows = (
    frappe.qb.from_(customer)
    .select(customer.name)
    .where(customer.customer_group == group)
    .run(as_dict=True)
)
```

Values can be parameterised; **identifiers cannot**. If a column name, table name or sort order comes from the client, check it against a fixed list before using it:

```python
ALLOWED_SORT = {"creation", "modified", "grand_total"}


def safe_order_by(fieldname: str, direction: str) -> str:
    if fieldname not in ALLOWED_SORT:
        frappe.throw("Invalid sort field")
    return f"{fieldname} {'desc' if direction == 'desc' else 'asc'}"
```

Keyword blacklists ("reject input containing `select` or `drop`") do not prevent injection and reject legitimate data. Do not write them.

## 5. Cross-site scripting (XSS)

- **Jinja templates** (print formats, web pages, email templates) do **not** escape `{{ value }}`: autoescaping is off in Frappe. Write `{{ value | e }}` for anything a user can type, and never add `| safe` to it.
- **Client scripts:** when you build HTML from data, escape it:

  ```javascript
  const html = `<div class="note">${frappe.utils.escape_html(row.subject)}</div>`;
  ```

  Do not put data into inline event handlers such as `onclick="..."`; attach handlers with JavaScript.
- **Server side:** `frappe.utils.escape_html(text)` escapes, and `frappe.utils.html_utils.sanitize_html(html)` strips dangerous tags from rich text.
- Do not strip characters such as `<`, `>` or `&` from input before saving. That corrupts data and is not a defence; escape on output instead.

## 6. Rate limiting

```python
import frappe
from frappe.rate_limiter import rate_limit


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=5, seconds=60 * 60)
def request_callback(phone: str):
    ...
```

This allows 5 calls per hour per IP address. Pass `key="<argument name>"` to count per IP address **and** value of that request argument. Add `ip_based=False` to count per value alone, for example per phone number; otherwise changing the IP address gets around the limit. Use it on every guest endpoint and on anything expensive.

Login attempts are limited by System Settings (**Allow Consecutive Login Attempts**, **Allow Login After Fail**); you do not implement this yourself.

## 7. Secrets

- Store credentials for external services in **Password** fields. The value is encrypted with the site's `encryption_key`; read it with `doc.get_password("fieldname")`.
- Never return a decrypted secret from a whitelisted method, and never send API secrets to the browser. Make the external call on the server.
- Site-level secrets that are not tied to a document go in `site_config.json` and are read with `frappe.conf.get("key")`. Do not give them a default value in code, and do not commit `site_config.json`.
- Back up `site_config.json` together with the database: without the `encryption_key`, Password fields cannot be decrypted after a restore.
- Do not log request headers, cookies, tokens or passwords.

## 8. What the framework already does

Do not re-implement these; configure them.

| Concern | Provided by Frappe |
| --- | --- |
| Password hashing and policy | Built in; policy in System Settings (**Enable Password Policy**, **Minimum Password Score**) |
| Two-factor authentication | System Settings (**Enable Two Factor Auth**) |
| Sessions | Server-side sessions; **Session Expiry** and simultaneous-session settings in System Settings |
| CSRF | Token checked on every state-changing request made with a session cookie. Requests authenticated by API key or OAuth token carry no cookie and need none. |
| API authentication | API key and secret per user, or OAuth 2 bearer tokens |
| IP restriction | **Restrict IP** on the User |
| Audit trail | Version records (Track Changes), Access Log, Activity Log |
| File uploads | Uploads create File documents; **Is Private** files are served only to permitted users |

## 9. Server Scripts and the console

Server Scripts and the System Console run Python typed into the browser. On v15 they are disabled unless `server_script_enabled` is set in `common_site_config.json`; on v14 check the same key and turn it off if you do not use them. Enable them only where you need them, and treat the System Manager role on such a site as equivalent to shell access.

Never add your own endpoint that calls `eval`, `exec` or `frappe.safe_eval` on text supplied by the caller.

## 10. Review checklist

For every pull request that adds or changes server code:

- [ ] Each `@frappe.whitelist()` function checks a permission or role before doing anything
- [ ] `allow_guest=True` is justified, validated and rate-limited
- [ ] State-changing endpoints declare `methods=["POST"]`
- [ ] No `frappe.get_all` / `frappe.db.*` result is returned to a user without a permission check
- [ ] No `ignore_permissions=True` on documents selected by request data
- [ ] No SQL built from strings; identifiers from the client are checked against an allow-list
- [ ] HTML built in JavaScript or Python escapes its data
- [ ] Secrets are in Password fields or site config, and are not logged or returned
- [ ] Field restrictions use `permlevel`, not client-side hiding
- [ ] There is a test that the endpoint refuses a user without the right role (Chapter 43)
