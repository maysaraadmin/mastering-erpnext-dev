# Chapter 1: Exercise Solutions

Try each [exercise](README.md) first. There is usually more than one correct answer; check yours against the "Done when" list.

## Exercise 1.1: Analyze a Simple DocType

Run the code from the exercise, then look at each result.

**The table.** `bench --site <site> mariadb`, then ``DESCRIBE `tabBook`;``:

| Columns | Where they come from |
|---|---|
| `title`, `author`, `price` | Your fields. Data becomes `varchar(140)`, Currency becomes `decimal(21,9)` |
| `name` | The primary key |
| `creation`, `modified`, `modified_by`, `owner` | Who and when, filled by the framework |
| `docstatus`, `idx` | Submission state and row order |
| `_user_tags`, `_comments`, `_assign`, `_liked_by` | Desk features: tags, comments, assignments, likes |

**The API.** Log in to the desk in your browser, then open `/api/resource/Book`. An empty table returns `{"data":[]}`. A 403 means that you are not logged in, or that your user is not a System Manager.

**The form.** `/app/book/new` shows the three fields, and Title has a red asterisk because of `reqd`.

You wrote no SQL, no route and no HTML: all three come from the DocType record. Because of `"custom": 1`, the definition exists only in this site's database. No file is written to an app.

Clean up when you are done:

```python
frappe.delete_doc("DocType", "Book")
frappe.db.commit()
```

This removes the definition. In v15 the table `tabBook` stays behind until you run `bench --site <site> trim-tables`.

## Exercise 1.2: Explore Framework vs Application

| | User | Sales Order |
|---|---|---|
| DocType definition | `user.json` | `sales_order.json` |
| Controller class | `User` in `user.py` | `SalesOrder` in `sales_order.py` |
| Base class | `Document` | `SellingController` |
| Hook that only Sales Order has | – | `on_submit` (also `on_cancel`) |

`SellingController` inherits, through `StockController` and `AccountsController`, from `Document`. So both classes use the same framework base; ERPNext adds layers with business rules on top.

User has no `on_submit` because it is not submittable: `user.json` has no `"is_submittable": 1`.

To check the class chain yourself in `bench console`:

```python
from frappe.model.base_document import get_controller

[c.__name__ for c in get_controller("Sales Order").__mro__]
```
