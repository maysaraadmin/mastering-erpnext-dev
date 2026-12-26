# Chapter 46: Exercise Solutions

Try each [exercise](README.md) first. The three exercises build one report, so its complete code is shown at the end.

## Exercise 46.1: Build a Script Report

1. With developer mode on, create a **Report**: name "Customer Order Summary", type *Script Report*, Ref DocType *Sales Order*, **Is Standard** = Yes, and a module of your app.
2. Fill in the generated `.py` and `.js` files.
3. Compare one customer with the Sales Order list: filter by that customer, *Submitted* and the same dates, and add up the totals.

- **The dates are checked in Python as well.** `reqd` in the `.js` file works only in the browser.
- **If orders are in several currencies,** use `base_grand_total`. Adding up `grand_total` would mix them.

## Exercise 46.2: Optimize Report Performance

The slow version, for comparison:

```python
def get_data_slow(filters):
    totals = {}
    for order in frappe.get_all(
        "Sales Order",
        filters={"docstatus": 1, "transaction_date": ["between", [filters.from_date, filters.to_date]]},
        fields=["customer", "grand_total"],
    ):
        # one query per order
        name = frappe.db.get_value("Customer", order.customer, "customer_name")
        row = totals.setdefault(
            order.customer, {"customer": order.customer, "customer_name": name, "orders": 0, "total": 0}
        )
        row["orders"] += 1
        row["total"] += order.grand_total
    return sorted(totals.values(), key=lambda row: (-row["total"], row["customer"]))
```

It runs one query per order and does the database's work in Python. `get_data` below needs one query for any number of orders.

Now look at the plan:

```python
frappe.db.sql(
    """
    SELECT customer, COUNT(*), SUM(grand_total) FROM `tabSales Order`
    WHERE docstatus = 1 AND transaction_date BETWEEN %s AND %s GROUP BY customer
    """,
    ("2024-01-01", "2024-01-31"),
    explain=True,
)
```

`transaction_date` and `customer` already have an index in ERPNext. With a short period, MariaDB reads a range of the date index (`type = range`).

If you see `ALL`, look at the data before you add an index. On a small test site, or for a period that contains most of the orders, reading the whole table is the *right* choice. Test with many orders and a short period. For a very large table, an index over both columns helps:

```python
frappe.db.add_index("Sales Order", ["transaction_date", "customer"])   # in a patch
```

## Exercise 46.3: Add a Chart and Summary

Add the chart and the summary to the return value of `execute` (the third value is the message, here `None`). Tick **Add Total Row** in the Report document.

The chart takes the first 10 rows, because the rows are already sorted by total. The summary adds up the same rows. Both are correct here because this report has no row limit. With a `LIMIT`, they would need their own queries, as the chapter explains.

## The Complete Report

```python
# myapp/my_app/report/customer_order_summary/customer_order_summary.py
import frappe
from frappe import _


def execute(filters=None):
    filters = frappe._dict(filters or {})
    if not (filters.from_date and filters.to_date):
        frappe.throw(_("Please select From Date and To Date."))
    data = get_data(filters)
    return get_columns(), data, None, get_chart(data), get_summary(data)


def get_columns():
    return [
        {"label": _("Customer"), "fieldname": "customer", "fieldtype": "Link", "options": "Customer", "width": 180},
        {"label": _("Customer Name"), "fieldname": "customer_name", "fieldtype": "Data", "width": 200},
        {"label": _("Orders"), "fieldname": "orders", "fieldtype": "Int", "width": 100},
        {"label": _("Total"), "fieldname": "total", "fieldtype": "Currency", "width": 150},
    ]


def get_data(filters):
    customer_condition = "AND so.customer = %(customer)s" if filters.customer else ""
    return frappe.db.sql(
        f"""
        SELECT so.customer, c.customer_name, COUNT(*) AS orders, SUM(so.grand_total) AS total
        FROM `tabSales Order` so
        INNER JOIN `tabCustomer` c ON c.name = so.customer
        WHERE so.docstatus = 1
          AND so.transaction_date BETWEEN %(from_date)s AND %(to_date)s
          {customer_condition}
        GROUP BY so.customer, c.customer_name
        ORDER BY total DESC, so.customer
        """,
        filters,
        as_dict=True,
    )


def get_chart(data):
    top = data[:10]
    return {
        "data": {
            "labels": [row.customer_name for row in top],
            "datasets": [{"name": _("Order Value"), "values": [row.total for row in top]}],
        },
        "type": "bar",
    }


def get_summary(data):
    return [
        {"label": _("Orders"), "value": sum(row.orders for row in data), "datatype": "Int"},
        {"label": _("Order Value"), "value": sum(row.total for row in data), "datatype": "Currency"},
    ]
```

```javascript
// customer_order_summary.js
frappe.query_reports["Customer Order Summary"] = {
    filters: [
        { fieldname: "from_date", label: __("From Date"), fieldtype: "Date", default: frappe.datetime.month_start(), reqd: 1 },
        { fieldname: "to_date", label: __("To Date"), fieldtype: "Date", default: frappe.datetime.month_end(), reqd: 1 },
        { fieldname: "customer", label: __("Customer"), fieldtype: "Link", options: "Customer" },
    ],
};
```

```html
<!-- customer_order_summary.html: a JavaScript microtemplate, not Jinja -->
<h2>{%= __("Customer Order Summary") %}</h2>
<p>{%= frappe.datetime.str_to_user(filters.from_date) %} – {%= frappe.datetime.str_to_user(filters.to_date) %}</p>

<table class="table table-bordered">
    <thead>
        <tr>
            <th>{%= __("Customer") %}</th>
            <th class="text-right">{%= __("Orders") %}</th>
            <th class="text-right">{%= __("Total") %}</th>
        </tr>
    </thead>
    <tbody>
        {% for (let row of data) { %}
        <tr>
            <td>{%= frappe.utils.escape_html(row.customer_name || row.customer || "") %}</td>
            <td class="text-right">{%= row.orders %}</td>
            <td class="text-right">{%= format_currency(row.total) %}</td>
        </tr>
        {% } %}
    </tbody>
</table>
```

The `.html` file has the same name as the report and is in the same folder. Customer names are escaped, because `{%= %}` prints raw HTML.

This report uses raw SQL, so it does not apply User Permissions. Allow only roles that may see all customers in the Report's **Roles** table.
