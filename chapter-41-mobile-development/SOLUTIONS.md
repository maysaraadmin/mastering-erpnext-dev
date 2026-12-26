# Chapter 41: Exercise Solutions

Try each [exercise](README.md) first. The app is called `myapp` here.

## Exercise 1: List Orders with an API Key

Create the keys in the User form: **Settings → API Access → Generate Keys**. The secret is shown only once.

```bash
curl -s -w "\nHTTP %{http_code}\n" -G "http://<site>:8000/api/resource/Sales%20Order" \
  -H "Authorization: token $API_KEY:$API_SECRET" \
  --data-urlencode 'fields=["name","customer","grand_total"]' \
  --data-urlencode 'order_by=creation desc' \
  --data-urlencode 'limit_page_length=5'
```

With a wrong secret, the same request returns HTTP 401.

`--data-urlencode` with `-G` encodes the brackets, quotes and spaces. Writing them directly into the URL works in some shells and fails in others.

A 401 means "I do not know who you are". A 403 means "I know you, but you may not do this". An app should react differently: ask for a new login after a 401, and show a message after a 403.

## Exercise 2: One Method, Two Users

Create a User Permission on Company for each user:

```python
for user, company in (("<user a>", "<company a>"), ("<user b>", "<company b>")):
    frappe.get_doc(
        {"doctype": "User Permission", "user": user, "allow": "Company", "for_value": company}
    ).insert()
```

```python
from myapp.api import my_open_orders

for user in ("<user a>", "<user b>"):
    frappe.set_user(user)
    print(user, [order.name for order in my_open_orders()])
frappe.set_user("Administrator")
```

Each user gets a different list from the same code, because `frappe.get_list` adds the user's permissions to the query. Both users need a role that may read Sales Orders, or the call raises `PermissionError`.

Try it once with `get_all` instead: both users then see everything. This is the most common security mistake in custom mobile APIs.

## Exercise 3: An Idempotent Upload

A phone loses the connection after sending, does not know whether the server received the visit, and sends it again. The app therefore creates a `client_id` (a UUID) *when the user fills in the form*, and sends the same one every time.

```python
# myapp/visits.py
import frappe


@frappe.whitelist(methods=["POST"])
def submit_visit(client_id, customer, notes=None):
    existing = find_visit(client_id)
    if existing:
        return existing

    visit = frappe.get_doc(
        {"doctype": "Site Visit", "client_id": client_id, "customer": customer, "notes": notes}
    )
    frappe.db.savepoint("submit_visit")
    try:
        visit.insert()
    except frappe.UniqueValidationError:
        # The same request arrived twice at the same moment, and the other one was faster
        frappe.db.rollback(save_point="submit_visit")
        frappe.clear_messages()
        return find_visit(client_id, for_update=True)
    return visit.name


def find_visit(client_id, for_update=False):
    return frappe.db.get_value(
        "Site Visit", {"client_id": client_id, "owner": frappe.session.user}, "name", for_update=for_update
    )
```

- **The unique index is the real guarantee.** The check at the start only avoids the error in the normal case. Two parallel requests can both pass it.
- **`for_update=True`** reads the newest committed row. A normal read inside a running transaction may still see the older state, without the other request's visit.
- **The `owner` filter** prevents a user from finding out the names of visits that belong to somebody else by guessing a `client_id`.
- `visit.insert()` checks the caller's *create* permission, so no extra check is needed.
