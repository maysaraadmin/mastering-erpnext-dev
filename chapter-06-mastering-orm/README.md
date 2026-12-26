# Chapter 6: Mastering the Frappe ORM

## 🎯 Learning Objectives

By the end of this chapter, you will master:

- **How** the Frappe ORM internally manages database connections and query optimization
- **Why** different query methods have specific performance characteristics
- **When** to use raw SQL vs ORM methods for optimal performance
- **How** database transactions work within the ORM layer
- **Advanced patterns** for bulk operations and batch processing
- **Performance optimization** techniques for high-volume data operations

## 📚 Chapter Topics

### 6.1 Understanding the Frappe ORM Architecture

Frappe provides multiple layers for database access:
- **Document ORM** — high-level object-oriented interface with hooks and validations
- **Database Facade (`frappe.db`)** — convenience methods for common operations
- **Query Builder (`frappe.qb`)** — type-safe, parameterized query construction
- **Raw SQL** — direct SQL execution for advanced cases


#### Mental Model: How the ORM Maps to SQL

- Every DocType becomes either a `tab<DocType>` table (standard) or rows in `tabSingles` (Single DocTypes)
- The `Document` class wraps a row (plus its child rows) and coordinates validations and hooks
- `frappe.db` is the database connection of the current request or job (`frappe.local.db`)
- A request runs in one transaction: Frappe commits when it succeeds and rolls back when it raises (section 6.6)

### 6.2 Creating and Writing Documents

#### `frappe.new_doc()` — Create a new Document object

```python
# Basic creation
customer = frappe.new_doc("Customer")
customer.customer_name = "Acme Corporation"
customer.customer_type = "Company"
customer.insert()

# Create with initial values (keyword arguments: v15+)
customer = frappe.new_doc(
    "Customer",
    customer_name="Acme Corporation",
    customer_type="Company",
    territory="All Territories"
)
customer.insert()

# Add child table rows with append()
sales_order = frappe.new_doc("Sales Order")
sales_order.customer = "CUST-001"
sales_order.delivery_date = "2024-01-31"
sales_order.append("items", {"item_code": "ITEM-001", "qty": 10, "rate": 100})
sales_order.insert()

# Create from dictionary
sales_order = frappe.get_doc({
    "doctype": "Sales Order",
    "customer": "CUST-001",
    "transaction_date": "2024-01-15",
    "items": [
        {"item_code": "ITEM-001", "qty": 10, "rate": 100},
        {"item_code": "ITEM-002", "qty": 5, "rate": 200}
    ]
})
sales_order.insert()
```

#### `Document.insert()` — Insert with full validation and hooks

```python
# Insert with custom name
customer.insert(set_name="CUST-CUSTOM-001")

# Insert ignoring permissions (use carefully — background jobs, migrations)
customer.insert(ignore_permissions=True)

# Insert ignoring link validation
task.insert(ignore_links=True)

# Insert ignoring mandatory fields
customer.insert(ignore_mandatory=True)

# Do not raise an error if a document with this name already exists
customer.insert(ignore_if_duplicate=True)
```

#### When to Use Which Method

| Method | Use When | Hooks/Validations | Performance |
|--------|----------|-------------------|-------------|
| `frappe.new_doc().insert()` | Recommended for most cases | ✅ Full | Good |
| `frappe.get_doc(dict).insert()` | Creating from API data | ✅ Full | Good |
| Query Builder Insert | Programmatic query building | ❌ None | Excellent |
| Raw SQL Insert | Migrations, system operations | ❌ None | Excellent |
| `bulk_insert()` | Inserting thousands of rows | ❌ None | Best |

#### Updating and Deleting

```python
# Through the document: validations and hooks run
task = frappe.get_doc("Task", task_id)
task.status = "Completed"
task.save()

# set_value — write columns directly (no validations, no hooks)
frappe.db.set_value("Task", task_id, "status", "Completed")
frappe.db.set_value("Task", task_id, {"status": "Completed", "progress": 100}, update_modified=False)

# From inside a controller: the same for the current document
self.db_set("status", "Completed")

# set_single_value — update a Single DocType field
frappe.db.set_single_value("System Settings", "date_format", "dd-mm-yyyy")

# Delete one document (runs on_trash, checks links)
frappe.delete_doc("Task", task_id)

# delete — delete rows by filter (no hooks, no link checks)
frappe.db.delete("Task", {"status": "Cancelled"})
```

### 6.3 Reading Data

#### `frappe.db.get_value()` — Fetch a single value or row

```python
# Get a single field
customer_name = frappe.db.get_value("Customer", "CUST-001", "customer_name")

# Get multiple fields as tuple
name, email = frappe.db.get_value("User", "admin@example.com", ["full_name", "email"])

# Get as dictionary
user_data = frappe.db.get_value("User", "admin@example.com", "*", as_dict=True)

# Get with filters instead of a name
task_name = frappe.db.get_value(
    "Task",
    {"status": "Open", "priority": "High"},
    "name",
    order_by="creation desc"
)

# Get with operators
customer = frappe.db.get_value(
    "Customer",
    {"creation": (">", "2024-01-01")},
    "name",
    as_dict=True
)
# Operators: ">", "<", ">=", "<=", "!=", "like", "not like", "in", "not in", "between"

# Lock row for update (SELECT ... FOR UPDATE)
actual_qty = frappe.db.get_value(
    "Bin", {"item_code": "ITEM-001", "warehouse": "Stores - C"}, "actual_qty", for_update=True
)

# Skip locked rows
task = frappe.db.get_value(
    "Task", {"status": "Open"}, "name",
    for_update=True, skip_locked=True, order_by="creation asc"
)

# Get from Single DocType
date_format = frappe.db.get_value("System Settings", None, "date_format")

# Cache result within request
company = frappe.db.get_value("Company", "Main Company", "name", cache=True)
```

#### `frappe.db.get_values()` — Fetch multiple rows

```python
# Get multiple rows as list of tuples
customers = frappe.db.get_values("Customer", {"disabled": 0}, ["name", "customer_name"])

# Get as list of dicts
tasks = frappe.db.get_values("Task", {"status": "Open"}, "*", as_dict=True, limit=10)

# Pluck single column from multiple rows
customer_names = frappe.db.get_values("Customer", {"disabled": 0}, "name", pluck=True)

# Get distinct values
statuses = frappe.db.get_values("Task", None, "status", distinct=True, pluck=True)
```

#### `frappe.get_all()` vs `frappe.get_list()`

```python
# get_all() — bypasses permissions (use with caution)
customers = frappe.get_all("Customer", fields=["name", "customer_name"])

# With pagination
customers = frappe.get_all(
    "Customer",
    fields=["name", "customer_name"],
    limit_start=20,
    limit_page_length=20,
    order_by="creation desc"
)

# With OR filters (combined with `filters` using AND)
customers = frappe.get_all(
    "Customer",
    filters={"disabled": 0},
    or_filters={
        "customer_name": ("like", "%Corp%"),
        "territory": "North"
    }
)

# Pluck single field
names = frappe.get_all("Customer", pluck="name")
# Returns: ["CUST-001", "CUST-002", ...]
# Note: fields=["name"] returns [{"name": "CUST-001"}, ...] — different!

# get_list() — respects permissions (use in user-facing code)
tasks = frappe.get_list(
    "Task",
    fields=["name", "subject", "status"],
    filters={"status": "Open"},
    limit_page_length=20
)
```

**Key difference**: `get_all()` returns all matching records regardless of who is asking. `get_list()` adds the current user's permissions to the query (role permissions, User Permissions, `permission_query_conditions`) and raises a permission error if the user may not read the DocType at all. Use `get_list()` in whitelisted methods and anything else that returns data to a user; use `get_all()` in background jobs and internal logic.

`frappe.db.get_all()` and `frappe.db.get_list()` are aliases of `frappe.get_all()` and `frappe.get_list()`; they are not a faster or lower-level variant.

#### Choosing the Right Method

| Method | Returns | Best for | Watch out for |
|--------|---------|----------|---------------|
| `frappe.db.get_value(doctype, name, fieldname)` | Single scalar or tuple | One field / a few fields from one known document | Returns `None` silently if doc doesn't exist |
| `frappe.get_all(doctype, filters, fields)` | List of dicts | Filtered lists in internal code | Does **not** load child tables; **ignores** permissions |
| `frappe.get_list(doctype, filters, fields)` | List of dicts | Lists returned to a user | Does **not** load child tables; applies permissions |
| `frappe.get_doc(doctype, name)` | Full Document object | When you need to call methods, access child tables, or run hooks | Loads **all** fields + child tables — expensive in loops |
| `frappe.db.sql(query, values)` | Tuples or dicts | Joins and aggregations the ORM cannot express | No permission checks; always pass values as parameters |

#### The N+1 Problem in Frappe

The classic N+1 pattern looks like this:

```python
# ❌ BAD — 1 query to get orders + N queries inside the loop
orders = frappe.get_all('Sales Order', filters={'docstatus': 1}, fields=['name', 'customer'])
for order in orders:
    # This fires a separate SQL query for EVERY order
    customer_group = frappe.db.get_value('Customer', order.customer, 'customer_group')
    process(order, customer_group)
```

Fix it with a single batch query:

```python
# ✅ GOOD — 2 queries total regardless of list size
orders = frappe.get_all('Sales Order', filters={'docstatus': 1}, fields=['name', 'customer'])

# Collect unique customers, fetch all at once
customer_names = list({o.customer for o in orders})
customers = frappe.get_all(
    'Customer',
    filters={'name': ['in', customer_names]},
    fields=['name', 'customer_group']
)
group_map = {c.name: c.customer_group for c in customers}

for order in orders:
    process(order, group_map.get(order.customer))
```

### 6.4 Advanced Query Writing

#### Complex Filters

```python
# Multiple conditions (combined with AND)
orders = frappe.get_all('Sales Order',
    filters={
        'customer': 'CUST-00001',
        'status': ['!=', 'Closed'],
        'transaction_date': ['>=', '2023-01-01']
    }
)

# OR conditions: use or_filters (there is no ['or', ...] filter syntax)
orders = frappe.get_all('Sales Order',
    filters={'customer': 'CUST-00001'},
    or_filters={'status': ['in', ['To Deliver and Bill', 'To Bill']], 'per_billed': ['<', 100]}
)

# "IN (another query)": fetch the names first, then filter with 'in'
individual_customers = frappe.get_all('Customer',
    filters={'customer_group': 'Individual'}, pluck='name')
orders = frappe.get_all('Sales Order',
    filters={
        'customer': ['in', individual_customers],
        'status': ['!=', 'Closed']
    }
)
```

#### Joins and Relationships

```python
# get_all reads one table and does not join. This works because Sales Order
# stores its own copy of customer_name (fetched from the Customer when saved).
orders = frappe.get_all('Sales Order',
    fields=['name', 'customer', 'customer_name'],
    filters={'customer': 'CUST-00001'}
)

# Manual joins with frappe.db.sql
orders_with_details = frappe.db.sql("""
    SELECT 
        so.name as order_name,
        so.customer,
        c.customer_name,
        so.grand_total
    FROM `tabSales Order` so
    JOIN `tabCustomer` c ON so.customer = c.name
    WHERE so.status != 'Closed'
    ORDER BY so.transaction_date DESC
    LIMIT 100
""", as_dict=True)

# Subquery example
customers_with_orders = frappe.db.sql("""
    SELECT DISTINCT c.name, c.customer_name
    FROM `tabCustomer` c
    WHERE EXISTS (
        SELECT 1 FROM `tabSales Order` so 
        WHERE so.customer = c.name 
        AND so.docstatus = 1
    )
""", as_dict=True)
```

#### Aggregations and Grouping

```python
# Simple aggregations (submitted documents have docstatus = 1;
# "Submitted" is not a Sales Order status)
total_sales = frappe.get_all('Sales Order',
    filters={'docstatus': 1},
    fields=['sum(grand_total) as total']
)[0].total

# Group by operations
sales_by_customer = frappe.db.sql("""
    SELECT 
        customer,
        customer_name,
        COUNT(*) as order_count,
        SUM(grand_total) as total_sales
    FROM `tabSales Order`
    WHERE docstatus = 1
    GROUP BY customer, customer_name
    ORDER BY total_sales DESC
    LIMIT 10
""", as_dict=True)

# With HAVING clause
top_customers = frappe.db.sql("""
    SELECT 
        customer,
        customer_name,
        SUM(grand_total) as total_sales
    FROM `tabSales Order`
    WHERE docstatus = 1
    GROUP BY customer, customer_name
    HAVING SUM(grand_total) > 10000
    ORDER BY total_sales DESC
""", as_dict=True)
```

### 6.5 Bulk Operations

#### Bulk Insert

`frappe.db.bulk_insert(doctype, fields, values, ignore_duplicates=False)` writes many rows with a few `INSERT` statements. It bypasses the Document layer completely: no naming, no defaults, no validation, no hooks. You pass the column names and one tuple per row, **including** `name` and the standard columns. Use it for logs and data imports into your own DocTypes, not for business documents such as Customer or Sales Order.

```python
from frappe.utils import now

# "Sensor Reading" stands for a custom log-style DocType of your own
fields = ["name", "creation", "modified", "owner", "modified_by", "docstatus", "sensor", "reading"]
timestamp = now()
user = frappe.session.user

values = [
    (frappe.generate_hash(length=10), timestamp, timestamp, user, user, 0, "SENSOR-01", i * 0.5)
    for i in range(10000)
]

frappe.db.bulk_insert("Sensor Reading", fields, values)

# Skip rows whose name already exists instead of failing
frappe.db.bulk_insert("Sensor Reading", fields, values, ignore_duplicates=True)
```

#### Bulk Update

```python
# One UPDATE for all rows that match a filter (no hooks)
frappe.db.set_value("Customer", {"territory": "North"}, "customer_group", "Commercial")

# The same in SQL, with parameters
frappe.db.sql("""
    UPDATE `tabCustomer`
    SET customer_group = %(group)s
    WHERE territory = %(territory)s
""", {"group": "Commercial", "territory": "North"})

# Different values per row
updates = {
    "CUST-001": {"email_id": "new1@example.com"},
    "CUST-002": {"email_id": "new2@example.com"},
}
for name, values in updates.items():
    frappe.db.set_value("Customer", name, values)

# v15+: the same in batched statements
frappe.db.bulk_update("Customer", updates)
```

#### Performance Considerations

```python
# Method 1: one document at a time - slow, but validations and hooks run.
# This is the correct choice for business documents.
def insert_documents():
    for i in range(1000):
        customer = frappe.new_doc("Customer")
        customer.customer_name = f"Customer {i}"
        customer.insert()

# Method 2: bulk_insert - fast, but nothing runs (see above)
def insert_rows(fields, values):
    frappe.db.bulk_insert("Sensor Reading", fields, values)
```

Never build an `INSERT` by formatting values into the SQL string: it is an SQL-injection hole and breaks on the first quote character. `bulk_insert` and parameterised `frappe.db.sql` are just as fast.


### 6.6 Database Transaction Management

#### The Request Transaction

You rarely start or commit a transaction yourself. Frappe opens one at the start of every web request, background job and `bench execute` call, commits it when the code returns normally, and rolls it back when an exception escapes. Several documents created in one request are therefore already atomic:

```python
@frappe.whitelist()
def create_customer_with_order():
    customer = frappe.new_doc("Customer")
    customer.customer_name = "John Doe"
    customer.insert()

    sales_order = frappe.new_doc("Sales Order")
    sales_order.customer = customer.name
    sales_order.delivery_date = frappe.utils.add_days(frappe.utils.today(), 7)
    sales_order.append("items", {"item_code": "ITEM-001", "qty": 10, "rate": 100})
    sales_order.insert()   # if this raises, the customer is rolled back as well

    return sales_order.name
    # no frappe.db.commit(): Frappe commits when the request succeeds
```

Calling `frappe.db.commit()` in the middle of a request (or in a controller hook) splits that transaction: everything before the commit stays even if a later step fails. Commit explicitly only in long-running scripts, patches and background jobs that work in batches.

#### Savepoints

A savepoint lets you undo part of the current transaction and continue:

```python
def import_rows(rows):
    failed = []
    for i, row in enumerate(rows):
        save_point = f"import_row_{i}"
        frappe.db.savepoint(save_point)
        try:
            frappe.get_doc({"doctype": "ToDo", **row}).insert()
        except frappe.ValidationError:
            # Undo only this row; rows inserted earlier stay in the transaction
            frappe.db.rollback(save_point=save_point)
            failed.append(row)
    return failed
```

The method is `frappe.db.rollback(save_point=...)`; there is no `rollback_to_savepoint`. Do not commit before rolling back to a savepoint: a commit ends the transaction and discards its savepoints.

#### Batches and Large Result Sets

```python
# Chunked background migration: commit after every batch so that locks and
# the transaction stay small. `custom_migrated` is a custom Check field.
while names := frappe.get_all("Sales Invoice", filters={"custom_migrated": 0}, pluck="name", limit=500):
    frappe.db.set_value("Sales Invoice", {"name": ("in", names)}, "custom_migrated", 1)
    frappe.db.commit()

# Iterate over a large result without loading it all into memory. as_iterator alone is not
# enough: the normal cursor still buffers the whole result in the client. Process everything
# inside the `with` block; process() must not run queries on this connection.
with frappe.db.unbuffered_cursor():
    for row in frappe.db.sql(
        "select name from `tabEmail Queue` where status = %s",
        "Sent", as_dict=True, as_iterator=True
    ):
        process(row.name)
```

### 6.7 Query Optimization

#### Using EXPLAIN

```python
# Analyze query performance
def analyze_query():
    # Get query execution plan
    explain_result = frappe.db.sql("""
        EXPLAIN SELECT name, customer_name 
        FROM `tabCustomer` 
        WHERE customer_group = 'Individual'
    """)
    
    for row in explain_result:
        print(f"Query Plan: {row}")
    
    # Analyze slow query
    slow_query = """
        SELECT so.name, so.grand_total, c.customer_name
        FROM `tabSales Order` so
        JOIN `tabCustomer` c ON so.customer = c.name
        WHERE so.docstatus = 1
        ORDER BY so.transaction_date DESC
        LIMIT 100
    """
    
    explain_slow = frappe.db.sql(f"EXPLAIN {slow_query}")
    for row in explain_slow:
        print(f"Slow Query Plan: {row}")

# Check for missing indexes
def check_indexes():
    # Each row describes one indexed column; with as_dict=True the
    # column name is in "Column_name"
    indexes = frappe.db.sql("SHOW INDEX FROM `tabCustomer`", as_dict=True)

    if not any(idx["Column_name"] == "customer_group" for idx in indexes):
        print("Missing index on customer_group field")
        # Create the index (idempotent)
        frappe.db.add_index("Customer", ["customer_group"])
```

For your own DocTypes, tick **Index** on the field (`search_index: 1`) so the index is part of the DocType definition. `frappe.db.add_index` is for existing DocTypes of other apps, typically called from a patch.

#### Query Optimization Strategies

```python
# Strategy 1: Use specific fields instead of *
def optimized_query_1():
    # Bad: Selects all fields
    customers = frappe.db.sql("SELECT * FROM `tabCustomer` WHERE customer_group = %s", 
                             ('Individual',), as_dict=True)
    
    # Good: Selects only needed fields
    customers = frappe.db.sql("""
        SELECT name, customer_name, email_id 
        FROM `tabCustomer` 
        WHERE customer_group = %s
    """, ('Individual',), as_dict=True)

# Strategy 2: Use LIMIT for large result sets
def optimized_query_2():
    # Bad: May return thousands of records
    all_orders = frappe.get_all('Sales Order', filters={'docstatus': 1})
    
    # Good: Use pagination
    orders = frappe.get_all('Sales Order', 
                           filters={'docstatus': 1},
                           order_by='creation desc',
                           limit_page_length=100,
                           limit_start=0)

# Strategy 3: Batch processing for large operations
def optimized_query_3():
    # Bad: Processes all records at once
    all_customers = frappe.get_all('Customer')
    for customer in all_customers:
        # Process customer
        pass
    
    # Good: Process in batches
    batch_size = 100
    offset = 0
    
    while True:
        customers = frappe.get_all('Customer', 
                                   order_by='name asc',   # stable order between pages
                                   limit_page_length=batch_size,
                                   limit_start=offset)
        if not customers:
            break
            
        for customer in customers:
            # Process customer
            pass
            
        offset += batch_size
```

#### Caching Strategies

```python
# frappe.cache() works on v14 and v15 (on v15 `frappe.cache` can also be used
# without the call). Use get_value / set_value / delete_value: they prefix
# the key with the site and serialise Python objects for you.
def get_customer_summary(customer_id):
    cache_key = f"customer_summary::{customer_id}"

    cached_data = frappe.cache().get_value(cache_key, expires=True)
    if cached_data is not None:
        return cached_data

    customer_data = frappe.db.get_value(
        "Customer", customer_id, ["customer_name", "customer_group", "territory"], as_dict=True
    )

    # Cache for 1 hour
    frappe.cache().set_value(cache_key, customer_data, expires_in_sec=3600)
    return customer_data


def invalidate_customer_cache(customer_id):
    frappe.cache().delete_value(f"customer_summary::{customer_id}")


# hooks.py - invalidate when the customer changes
# doc_events = {"Customer": {"on_update": "my_app.cache.on_customer_update"}}
def on_customer_update(doc, method=None):
    invalidate_customer_cache(doc.name)
```

A cached value is shared by all users: cache only data that every caller may see, or include the user in the key.

#### Performance Tips

- **Value cache**: `frappe.db.get_value(..., cache=True)` and `get_single_value` remember the result for the rest of the request
- **Indexing**: add indexes on frequently filtered columns via the field's **Index** setting or `frappe.db.add_index`
- **Streaming**: `frappe.db.sql(..., as_iterator=True)` inside `with frappe.db.unbuffered_cursor():` reads large result sets without holding them in memory
- **Explain plan**: `frappe.db.sql(..., explain=True)` prints the EXPLAIN output of the query

### 6.8 Query Builder (`frappe.qb`)

`frappe.qb` builds parameterised SQL from Python objects (it is based on PyPika). Use it when a query needs joins, grouping or expressions that `get_all` cannot express, in preference to raw SQL strings. Like raw SQL it applies no permission checks.

```python
from frappe.query_builder import Order

Lead = frappe.qb.DocType("Lead")

# Basic query
query = (
    frappe.qb.from_(Lead)
    .select(Lead.name, Lead.company_name)
    .where((Lead.status == "Open") & (Lead.modified >= "2024-01-01"))
    .orderby(Lead.modified, order=Order.desc)
    .limit(50)
)
rows = query.run(as_dict=True)

# Aggregations
from frappe.query_builder.functions import Count, Sum

SalesOrder = frappe.qb.DocType("Sales Order")
totals = (
    frappe.qb.from_(SalesOrder)
    .select(SalesOrder.customer, Count(SalesOrder.name).as_("orders"), Sum(SalesOrder.grand_total).as_("total"))
    .where((SalesOrder.docstatus == 1) & (SalesOrder.transaction_date >= "2024-01-01"))
    .groupby(SalesOrder.customer)
    .orderby(Sum(SalesOrder.grand_total), order=Order.desc)
    .limit(100)
).run(as_dict=True)

# Joins
Customer = frappe.qb.DocType("Customer")
rows = (
    frappe.qb.from_(SalesOrder)
    .join(Customer).on(SalesOrder.customer == Customer.name)
    .select(SalesOrder.name, Customer.customer_group, SalesOrder.grand_total)
    .where(SalesOrder.docstatus == 1)
).run(as_dict=True)

# Locking
query = (
    frappe.qb.from_(Lead)
    .select(Lead.name)
    .where(Lead.status == "Open")
    .for_update(skip_locked=True)
)
```

### 6.9 Schema Operations

```python
# Reload a DocType's definition from its JSON file (typically in a patch,
# before the patch uses a newly added field)
frappe.reload_doc("selling", "doctype", "sales_order")

# Schema introspection (both take the DocType name, without the "tab" prefix)
frappe.db.has_table("Customer")
frappe.db.has_column("Customer", "custom_field")
frappe.db.describe("Customer")
```


## 🛠️ Practical Exercises

Try each exercise yourself first, then compare with the [solutions](SOLUTIONS.md).

### Exercise 6.1: ORM Methods Comparison

**Starting state:** a development site with ERPNext, a user who has the Sales User role and a User Permission restricting them to one Territory, and `orm_examples.py` copied into your app.

Run the same Customer query with `frappe.get_all()`, `frappe.get_list()` and `frappe.db.sql()` as Administrator and as that user (`frappe.set_user(...)` in the console). Then time 200 `doc.insert()` calls against one `bulk_insert` using `run_orm_examples`.

**Done when:** you can show that only `get_list` returns fewer rows for the restricted user, and you have the two timings from `bulk_operations` side by side.

### Exercise 6.2: Complex Query Writing

**Starting state:** a site with at least 20 submitted Sales Orders for several customers.

Write "top 10 customers by submitted order value this year, with order count" three ways: `frappe.get_all` with `group_by`, `frappe.qb`, and parameterised `frappe.db.sql`.

**Done when:** all three return the same rows, no query contains a value formatted into the SQL string, and `EXPLAIN` on the SQL version shows which index (if any) is used.

### Exercise 6.3: Transaction Management

**Starting state:** a list of 10 ToDo dicts of which 2 have an invalid `priority`.

Write a function that inserts the valid rows and skips the invalid ones using one savepoint per row, and call it with `bench execute`.

**Done when:** 8 ToDos exist afterwards, the function returns the 2 failed rows, and raising an exception after the loop leaves 0 ToDos (the whole request transaction is rolled back).

### Learning Check

1. When should you favor `frappe.qb` over raw SQL?
2. What is the difference between `get_value` and `get_single_value`?
3. How do `for_update` and `skip_locked` change locking behavior?
4. How would you update 100k rows without exhausting memory or holding one huge transaction?
5. What is the difference between `frappe.get_all()` and `frappe.get_list()`?

## 🚀 Best Practices

### Query Optimization

- **Use specific fields** instead of SELECT *
- **Add appropriate indexes** for frequently queried fields
- **Use LIMIT** for large result sets
- **Cache frequently accessed data**
- **Analyze slow queries** with EXPLAIN

### Transaction Management

- **Let the request transaction do the work**; commit explicitly only in batch jobs and patches
- **Use savepoints** to undo part of a transaction
- **Keep transactions short** in batch jobs to avoid long-held locks

### Performance Considerations

- **Use bulk operations** for log-style data and imports
- **Batch processing** for large datasets
- **Monitor query performance** (Chapter 16)

## 📖 Further Reading

- [Frappe Database API](https://docs.frappe.io/framework/user/en/api/database)
- [MySQL Performance Optimization](https://dev.mysql.com/doc/refman/8.0/en/optimization.html)

## 🎯 Chapter Summary

Mastering the Frappe ORM is essential for efficient database operations:

- **Document operations** provide intuitive data manipulation
- **Query methods** offer flexibility with different performance characteristics
- **Bulk operations** significantly improve performance for multiple records
- **Transaction management** ensures data integrity
- **Query optimization** maintains application performance

---

**Next Chapter**: Client-side mastery with JavaScript and form scripting.

