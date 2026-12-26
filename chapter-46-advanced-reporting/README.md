# Chapter 46: Advanced Reporting and Data Visualization

## 🎯 Learning Objectives

By the end of this chapter, you will master:

- **Which** report type (Report Builder, Query Report, Script Report) fits which problem
- **How** a Script Report's `execute()` returns columns, data, a chart and summary cards
- **How** to build filters, dynamic columns and a custom print layout for a report
- **Why** reports become slow or run out of memory, and how to fix them at the query level
- **When** to switch a report to a background Prepared Report

## 📚 Chapter Topics

### 46.1 Report Types and File Structure

| Type | Language | Use Case | Files |
|------|----------|----------|-------|
| Script Report | Python | Complex logic, calculations, dynamic columns | `.py`, `.js`, `.json` |
| Query Report | SQL | Straightforward data extraction | `.json`, `.js` |
| Report Builder | GUI | Simple list-style reports, no code | `.json` |

Every standard report lives in a predictable location:

```
apps/your_app/your_app/your_module/report/your_report_name/
├── __init__.py
├── your_report_name.json    # metadata (auto-generated)
├── your_report_name.py      # Python logic (Script Reports)
├── your_report_name.js      # filters (optional)
└── your_report_name.html    # custom print layout (optional)
```

**Creating the report**

1. Enable Developer Mode
2. Go to Report List → New Report
3. Set Report Type = "Script Report", Is Standard = Yes, and pick your module
4. Add the roles that may run the report in the Roles table
5. Save — Frappe creates the folder with boilerplate `.py` and `.js` files

### 46.2 Script Reports

#### Minimal Working Example

```python
# your_report.py
import frappe
from frappe import _

def execute(filters=None):
    filters = frappe._dict(filters or {})
    return get_columns(), get_data(filters)

def get_columns():
    return [
        {"label": _("Order"), "fieldtype": "Link", "fieldname": "name",
         "options": "Sales Order", "width": 150},
        {"label": _("Customer"), "fieldtype": "Link", "fieldname": "customer",
         "options": "Customer", "width": 200},
        {"label": _("Date"), "fieldtype": "Date", "fieldname": "transaction_date", "width": 100},
        {"label": _("Total"), "fieldtype": "Currency", "fieldname": "grand_total", "width": 120},
    ]

def get_data(filters):
    conditions = build_conditions(filters)
    return frappe.db.sql(f"""
        SELECT name, customer, transaction_date, grand_total
        FROM `tabSales Order`
        WHERE docstatus = 1 {conditions}
        ORDER BY transaction_date DESC
        LIMIT 10000
    """, filters, as_dict=True)

def build_conditions(filters):
    # Only fixed SQL fragments are concatenated; values always go through %(name)s
    conditions = []
    if filters.get("from_date"):
        conditions.append("AND transaction_date >= %(from_date)s")
    if filters.get("to_date"):
        conditions.append("AND transaction_date <= %(to_date)s")
    if filters.get("customer"):
        conditions.append("AND customer = %(customer)s")
    return " ".join(conditions)
```

> Sales Order stores its date in `transaction_date`. `posting_date` exists on Sales Invoice, Delivery Note and the ledger tables, not on Sales Order.

> **Permissions:** the Roles table on the Report controls who may *open* the report. Raw `frappe.db.sql` (and `frappe.get_all`) inside `execute()` do not apply User Permissions, so every allowed user sees every row. Where row-level restrictions matter, fetch with `frappe.get_list`, which applies them.

```javascript
// your_report.js
frappe.query_reports["Your Report"] = {
    filters: [
        {
            fieldname: "from_date",
            label: __("From Date"),
            fieldtype: "Date",
            default: frappe.datetime.month_start(),
            reqd: 1
        },
        {
            fieldname: "to_date",
            label: __("To Date"),
            fieldtype: "Date",
            default: frappe.datetime.month_end(),
            reqd: 1
        },
        {
            fieldname: "customer",
            label: __("Customer"),
            fieldtype: "Link",
            options: "Customer"
        }
    ]
};
```

#### What `execute()` Returns: Chart and Summary

`execute()` returns up to six values, in this order: `columns, data, message, chart, report_summary, skip_total_row`. Only the first two are required.

```python
def execute(filters=None):
    filters = frappe._dict(filters or {})
    columns = get_columns()
    data = get_data(filters)
    return columns, data, None, get_chart(filters), get_summary(filters)

def get_chart(filters):
    # Report charts use the frappe-charts format
    top = frappe.db.sql(f"""
        SELECT customer, SUM(grand_total) AS total
        FROM `tabSales Order`
        WHERE docstatus = 1 {build_conditions(filters)}
        GROUP BY customer
        ORDER BY total DESC
        LIMIT 10
    """, filters, as_dict=True)
    return {
        "data": {
            "labels": [row.customer for row in top],
            "datasets": [{"name": _("Order Value"), "values": [row.total for row in top]}],
        },
        "type": "bar",
    }

def get_summary(filters):
    totals = frappe.db.sql(f"""
        SELECT COUNT(*) AS orders, SUM(grand_total) AS value
        FROM `tabSales Order`
        WHERE docstatus = 1 {build_conditions(filters)}
    """, filters, as_dict=True)[0]
    return [
        {"label": _("Orders"), "value": totals.orders, "datatype": "Int"},
        {"label": _("Order Value"), "value": totals.value or 0,
         "datatype": "Currency", "indicator": "Green"},
    ]
```

The chart and the summary run their own queries on purpose. `get_data` stops at 10,000 rows, so totals added up from its rows would be wrong, without any warning, as soon as there are more orders than that. (If orders are in several currencies, use `base_grand_total`.)

To append a totals row, tick **Add Total Row** on the Report record; no code is needed. It adds up the rows shown, so it has the same limit.

#### Column Formats

```python
# Dictionary format (recommended)
{"label": _("Amount"), "fieldtype": "Currency", "fieldname": "amount", "width": 120}
{"label": _("Item"), "fieldtype": "Link", "fieldname": "item_code", "options": "Item", "width": 150}
{"label": _("Date"), "fieldtype": "Date", "fieldname": "transaction_date", "width": 100}
{"label": _("Status"), "fieldtype": "Data", "fieldname": "status", "width": 80}

# Shorthand string format
"Amount:Currency:120"
"Item:Link/Item:150"
"Date:Date:100"
```

#### Dynamic Columns

When the columns depend on data (one column per project type, warehouse, month…), build them in Python and generate a matching pivot query:

```python
import frappe
from frappe import _

def execute(filters=None):
    filters = frappe._dict(filters or {})

    # The dynamic dimension: one column per Project Type
    project_types = frappe.get_all("Project Type", pluck="name")

    return get_columns(project_types), get_data(filters, project_types)

def get_columns(project_types):
    cols = [
        {"label": _("Customer"), "fieldtype": "Link", "fieldname": "customer",
         "options": "Customer", "width": 200}
    ]
    for i, project_type in enumerate(project_types):
        cols.append({
            "label": _(project_type),
            "fieldtype": "Int",
            "fieldname": f"type_{i}",
            "width": 100
        })
    cols.append({"label": _("Total"), "fieldtype": "Int", "fieldname": "total", "width": 100})
    return cols

def get_data(filters, project_types):
    # CASE-based pivot: column aliases are generated by us, values are parameters
    case_clauses = "".join(
        f"SUM(CASE WHEN project_type = %(val_{i})s THEN 1 ELSE 0 END) AS type_{i},\n"
        for i in range(len(project_types))
    )
    for i, project_type in enumerate(project_types):
        filters[f"val_{i}"] = project_type

    return frappe.db.sql(f"""
        SELECT
            customer,
            {case_clauses}
            COUNT(*) AS total
        FROM `tabProject`
        WHERE expected_start_date BETWEEN %(from_date)s AND %(to_date)s
        GROUP BY customer
        ORDER BY total DESC
    """, filters, as_dict=True)
```

#### Advanced Filter Patterns

These objects go inside the `filters` array of the report's `.js` file:

```javascript
frappe.query_reports["Your Report"] = {
    filters: [
        // Filter with dependency
        {
            fieldname: "warehouse",
            label: __("Warehouse"),
            fieldtype: "Link",
            options: "Warehouse",
            get_query() {
                return {
                    filters: { company: frappe.query_report.get_filter_value("company") }
                };
            }
        },

        // Auto-update date range on select
        {
            fieldname: "period",
            label: __("Period"),
            fieldtype: "Select",
            options: ["Monthly", "Quarterly", "Annual"],
            on_change(report) {
                const v = this.get_value();
                if (v === "Annual") {
                    report.set_filter_value("from_date", frappe.datetime.year_start());
                    report.set_filter_value("to_date", frappe.datetime.year_end());
                } else if (v === "Monthly") {
                    report.set_filter_value("from_date", frappe.datetime.month_start());
                    report.set_filter_value("to_date", frappe.datetime.month_end());
                }
                report.refresh();
            }
        },

        // Multi-select
        {
            fieldname: "item_codes",
            label: __("Items"),
            fieldtype: "MultiSelectList",
            options: "Item",
            get_data(txt) {
                return frappe.db.get_link_options("Item", txt);
            }
        }
    ]
};
```

### 46.3 Query Reports

Select "Query Report" as Report Type and enter the SQL in the "Query" field. Filters are declared in the `.js` file exactly as for Script Reports:

```javascript
frappe.query_reports["Stock Summary"] = {
    filters: [
        { fieldname: "item_group", label: __("Item Group"), fieldtype: "Link",
          options: "Item Group", reqd: 1 }
    ]
};
```

```sql
SELECT
    i.name AS "Item:Link/Item:200",
    i.stock_uom AS "UOM:Data:80",
    IFNULL(SUM(b.actual_qty), 0) AS "Stock:Float:100"
FROM `tabItem` i
LEFT JOIN `tabBin` b ON b.item_code = i.name
WHERE i.disabled = 0
    AND i.item_group = %(item_group)s
GROUP BY i.name, i.stock_uom
ORDER BY i.name
```

Rules for Query Report SQL:

- Filter values are injected with `%(filter_name)s`. The query is passed straight to `frappe.db.sql(query, filters)` — it is **not** rendered through Jinja, so `{% if %}` blocks do not work. Mark every filter the query references as `reqd`, or move to a Script Report when you need optional conditions.
- Qualify every column with its table alias once you join (`i.name`, not `name`); both `tabItem` and `tabBin` have `name` and `stock_uom`.
- Only read-only statements are accepted.

### 46.4 Report Performance

#### Why Reports Crash or Consume 100% RAM

The single biggest cause of slow or crashing reports is loading too much data into Python memory. The most common causes:

1. **No filters/limits** — `SELECT * FROM tabGL Entry` with no WHERE clause loads millions of rows
2. **N+1 queries** — fetching related data inside a loop (1 query + N queries)
3. **`SELECT *`** — loading 50+ columns when you need 5
4. **Python aggregation** — doing `SUM`/`GROUP BY` in Python instead of SQL
5. **`frappe.get_doc()` in a loop** — loads the full document plus all child tables for every row

#### Fix 1: Mandatory Filters + LIMIT

```python
def execute(filters=None):
    filters = frappe._dict(filters or {})
    if not filters.get("from_date") or not filters.get("to_date"):
        frappe.throw(_("From Date and To Date are required"))

    conditions = "transaction_date BETWEEN %(from_date)s AND %(to_date)s"
    if filters.get("customer"):
        conditions += " AND customer = %(customer)s"

    data = frappe.db.sql(f"""
        SELECT name, customer, transaction_date, grand_total, status
        FROM `tabSales Order`
        WHERE docstatus = 1 AND {conditions}
        ORDER BY transaction_date DESC
        LIMIT 10000
    """, filters, as_dict=True)

    # Never cut a report short silently
    message = _("Only the latest 10,000 orders are shown.") if len(data) == 10000 else None
    return get_columns(), data, message
```

#### Fix 2: Eliminate N+1 with a JOIN

```python
# BAD: 10,000 orders = 10,001 queries
for order in orders:
    customer_name = frappe.db.get_value("Customer", order.customer, "customer_name")

# GOOD: single JOIN query
data = frappe.db.sql("""
    SELECT
        so.name,
        c.customer_name,
        so.grand_total
    FROM `tabSales Order` so
    INNER JOIN `tabCustomer` c ON so.customer = c.name
    WHERE so.transaction_date BETWEEN %(from_date)s AND %(to_date)s
    LIMIT 10000
""", filters, as_dict=True)
```

#### Fix 3: Aggregate in SQL, Not Python

```python
# BAD: load all rows, aggregate in Python
items = frappe.db.sql("SELECT * FROM `tabSales Order Item`", as_dict=True)
totals = {}
for item in items:
    totals[item.item_code] = totals.get(item.item_code, 0) + item.amount

# GOOD: let the database aggregate
data = frappe.db.sql("""
    SELECT
        soi.item_code,
        i.item_name,
        SUM(soi.qty) AS total_qty,
        SUM(soi.amount) AS total_amount
    FROM `tabSales Order Item` soi
    INNER JOIN `tabItem` i ON soi.item_code = i.name
    INNER JOIN `tabSales Order` so ON soi.parent = so.name
    WHERE so.transaction_date BETWEEN %(from_date)s AND %(to_date)s
        AND so.docstatus = 1
    GROUP BY soi.item_code, i.item_name
    ORDER BY total_amount DESC
    LIMIT 1000
""", filters, as_dict=True)
```

#### Fix 4: Stream Very Large Result Sets

`frappe.db.sql(..., as_iterator=True)` inside `frappe.db.unbuffered_cursor()` yields rows in batches instead of fetching the whole result set at once. `as_iterator` requires `as_dict=True` or `as_list=True`. Memory stays flat only if you reduce the rows as you go — appending every row to a list gives the saving straight back.

```python
def get_customer_totals(filters):
    totals = {}
    with frappe.db.unbuffered_cursor():
        rows = frappe.db.sql("""
            SELECT customer, grand_total
            FROM `tabSales Order`
            WHERE transaction_date BETWEEN %(from_date)s AND %(to_date)s
        """, filters, as_dict=True, as_iterator=True)

        for row in rows:
            totals[row.customer] = totals.get(row.customer, 0) + row.grand_total
    return totals
```

Do not run other queries on `frappe.db` while the iterator is still open; finish reading it first.

#### Fix 5: Pre-fetch Repeated Lookups

```python
def get_data(filters):
    orders = frappe.get_all("Sales Order",
        filters={"transaction_date": ["between", [filters.from_date, filters.to_date]]},
        fields=["name", "customer"])

    # Pre-fetch all customer lifetime values in one query instead of one per order
    ltv_map = {
        row.customer: row.ltv
        for row in frappe.db.sql("""
            SELECT customer, SUM(grand_total) AS ltv
            FROM `tabSales Order`
            WHERE docstatus = 1
            GROUP BY customer
        """, as_dict=True)
    }

    return [
        {"name": o.name, "customer": o.customer, "ltv": ltv_map.get(o.customer, 0)}
        for o in orders
    ]
```

#### Fix 6: Indexes and EXPLAIN

Check how the database executes the query:

```python
result = frappe.db.sql("""
    EXPLAIN SELECT name, customer, grand_total
    FROM `tabSales Order`
    WHERE transaction_date BETWEEN '2024-01-01' AND '2024-12-31'
    AND docstatus = 1
""", as_dict=True)

# Look for: type = "range" or "ref" (good), not "ALL" (full table scan, bad)
for row in result:
    print(f"Table: {row.table}, Type: {row.type}, Rows scanned: {row.rows}")
```

Add a missing index in a patch. `frappe.db.add_index` takes the DocType name and skips the index if it already exists:

```python
# your_app/patches/add_sales_order_report_index.py
import frappe

def execute():
    frappe.db.add_index(
        "Sales Order",
        ["transaction_date", "docstatus", "company"],
        "idx_so_date_status",
    )
```

For a single field on your own DocType, set `search_index: 1` on the field instead.

#### Quick Reference

| Problem | Fix |
|---|---|
| No filters | Add mandatory date range + LIMIT |
| N+1 queries | Use JOIN in single query |
| `SELECT *` | Select only needed columns |
| Python aggregation | Use SQL `GROUP BY` / `SUM` |
| Large dataset in memory | Use `as_iterator=True` + unbuffered cursor and reduce as you read |
| Repeated lookups | Pre-fetch into a dict before the loop |
| Full table scan in EXPLAIN | Add an index on the filtered columns |
| Report > 15 seconds | Enable Prepared Report |
| > 100k rows | Use Prepared Report + export |

### 46.5 Prepared Reports — For Heavy Operations

A Prepared Report runs the same `execute()` function in a background job and stores the result, so the web request never times out.

**How it works:**
```
User clicks "Generate" → Background job created → Report runs
→ Results compressed (gzip) → Saved as attachment → User notified via realtime
```

**Enable it:**
1. Open the Report record
2. Check "Prepared Report"
3. No code changes needed — the same `execute()` function runs in the background

In v15 the Report record also has a "Timeout (In Seconds)" field; when it is empty the job is allowed 25 minutes.

**Automatic switch:** when a Script Report that is not yet prepared runs for more than 15 seconds, Frappe ticks "Prepared Report" on it for subsequent runs.

**Frontend limit:** the report view refuses to render more than 100,000 rows by default (v15: System Settings → Max Report Rows). For larger datasets, use a Prepared Report and export.

**When to use:** the report takes more than 15 seconds, processes 100k+ rows, or is run frequently with the same filters.

### 46.6 Printing a Script Report

Create a `.html` file matching the report name in the same directory. It is rendered in the browser with Frappe's JavaScript microtemplate engine (John Resig's MicroTemplate), **not** Jinja2 — the code between `{% %}` is JavaScript:

```html
<!-- your_report.html: JavaScript microtemplate, NOT Jinja2 -->
<h2>{%= __(report.report_name) %}</h2>
<p>{%= frappe.datetime.now_datetime() %}</p>

<table class="table table-bordered table-condensed">
    <thead>
        <tr>
            {% for (let col of columns) { %}
            <th>{%= col.label %}</th>
            {% } %}
        </tr>
    </thead>
    <tbody>
        {% for (let row of data) { %}
        <tr>
            {% for (let col of columns) { %}
            <td>{%= col.fieldtype && col.fieldtype !== "Data"
                ? frappe.format(row[col.fieldname], col, null, row)
                : frappe.utils.escape_html(row[col.fieldname] ?? "") %}</td>
            {% } %}
        </tr>
        {% } %}
    </tbody>
</table>
```

`{%= %}` inserts raw HTML. `frappe.format` formats dates, amounts and links; plain text must be escaped, as above.

The template receives `title`, `filters`, `data`, `columns`, `report` and `print_settings`. Jinja2 is only used for server-side templates (Print Formats, Email Templates, Web Pages).

Access via: Report → top-right menu (⋮) → Print.

## 🛠️ Practical Exercises

Try each exercise yourself first, then compare with the [solutions](SOLUTIONS.md).

### Exercise 46.1: Build a Script Report

**Start from:** a site with ERPNext and at least 20 submitted Sales Orders across 3+ customers; a new Script Report "Customer Order Summary" created in your app (Is Standard = Yes).

**Done when:** the report shows one row per customer (order count, total `grand_total`) for a mandatory `from_date`/`to_date` range with an optional Customer filter; all values reach SQL through `%(name)s` parameters; the totals match a manual check in the Sales Order list view for one customer.

### Exercise 46.2: Optimize Report Performance

**Start from:** a deliberately slow version of the Exercise 46.1 report that loads all Sales Orders with `frappe.get_all` and calls `frappe.db.get_value("Customer", ...)` once per row.

**Done when:** the report runs a constant number of queries regardless of row count (verify in `/app/recorder` or with `frappe.db.sql(..., debug=True)`); aggregation happens in SQL; `EXPLAIN` on the main query no longer shows `type = ALL` for `tabSales Order`.

### Exercise 46.3: Add a Chart and Summary

**Start from:** the optimized report from Exercise 46.2, returning only `columns, data`.

**Done when:** `execute()` also returns a frappe-charts bar chart of the top 10 customers by order value and a `report_summary` with total orders and total value; "Add Total Row" is enabled; the report prints through a custom `.html` microtemplate.

## 🚀 Best Practices

### Report Design

- **Implement proper filtering** for user flexibility, with sensible defaults
- **Provide clear labels** and translate them with `_()` / `__()`
- **Use consistent formatting** across reports (correct `fieldtype` per column)
- **Include summary statistics** (`report_summary`) for quick insights
- **Set role permissions** on the Report record

### Performance Optimization

- **Use parameterized queries** — never interpolate filter values into SQL
- **Require a date range and add a LIMIT** on transactional tables
- **Aggregate in SQL**, not in Python
- **Index the columns you filter on** and verify with `EXPLAIN`
- **Use Prepared Reports** for anything that takes longer than a few seconds

### Data Visualization

- **Choose the right chart type** for your data (`bar`, `line`, `pie`, `percentage`…)
- **Keep charts simple** — top N rather than every row
- **Use consistent colours** across related reports

## 📖 Further Reading

- [Frappe Script Report Documentation](https://docs.frappe.io/framework/user/en/desk/reports/script-report)
- [Frappe Charts Documentation](https://frappe.io/charts/docs)
- [Data Visualization Best Practices](https://www.data-to-viz.com/)
- [MariaDB Query Optimization](https://mariadb.com/kb/en/query-optimizations/)

## 🎯 Chapter Summary

Mastering reporting is essential for data-driven decisions:

- **Report types** — Report Builder for lists, Query Report for plain SQL, Script Report for everything else
- **Script Reports** return `columns, data` and optionally `message, chart, report_summary`
- **Performance** is won in the query: filters, JOINs, SQL aggregation and indexes
- **Prepared Reports** move heavy reports to a background job
- **Charts and print layouts** use frappe-charts and JavaScript microtemplates, not Chart.js or Jinja
