# Chapter 38: Exercise Solutions

Try each [exercise](README.md) first.

## Exercise 1: Why Can This User Not Cancel?

**v15:** open `/app/permission-inspector`, choose the DocType *Sales Order*, a submitted order, the user and the permission type *cancel*. The output lists each check. It ends with the answer: no role of the user has the *cancel* right.

**v14, or without the UI:**

```python
doc = frappe.get_doc("Sales Order", "<submitted order>")
frappe.has_permission("Sales Order", "cancel", doc=doc, user="<user>")      # False

frappe.get_all(
    "DocPerm",
    filters={"parent": "Sales Order", "permlevel": 0},
    fields=["role", "read", "write", "submit", "cancel"],
)
```

**The missing rule:** in standard ERPNext, Accounts User has only *read* on Sales Order. *Cancel* belongs to Sales User, Sales Manager and Maintenance User.

If a Custom DocPerm exists for Sales Order, look there instead (`frappe.get_all("Custom DocPerm", …)`). Those records replace the standard rules completely.

Do not answer the question by giving the user more rights until it works. First ask whether an accountant *should* cancel sales orders.

## Exercise 2: Record a Slow List View

1. Open `/app/recorder` and click **Start**.
2. Load the list view in another tab, then click **Stop**.
3. Open the request `frappe.desk.reportview.get` and sort the queries by duration.

An example of a complete answer:

```text
Slowest query:  SELECT ... FROM `tabToDo` WHERE description LIKE '%call%' ORDER BY modified DESC LIMIT 20
Issued by:      frappe/desk/reportview.py, execute()
Index:          none. EXPLAIN: type = ALL, key = NULL
Reason:         a LIKE that starts with % cannot use an index
```

The function that matters is the last one in the stack trace that belongs to *your* code. For a plain list view, that is Frappe's `reportview`. If your app has a `permission_query_conditions` hook, its condition is part of the query, and it is often the reason for a slow list.

## Exercise 3: The Diagnostic Endpoint

Put `document_summary` into `my_app/diagnostics.py` and call it with the API keys of two users:

```bash
for AUTH in "$PLAIN_USER_KEY:$PLAIN_USER_SECRET" "$ADMIN_KEY:$ADMIN_SECRET"; do
  curl -s -w "\nHTTP %{http_code}\n" -G "http://<site>:8000/api/method/my_app.diagnostics.document_summary" \
    -H "Authorization: token $AUTH" \
    --data-urlencode "doctype=User" --data-urlencode "name=Administrator"
done
```

The first call returns HTTP 403, and the second returns the summary with HTTP 200.

`frappe.only_for` is the first line of the function on purpose. If the document were loaded first, a user without the role could find out which document names exist, by comparing "not found" with "not permitted".
