# Chapter 22: Patches and Migrations

## What is a Patch in Frappe?

A patch is a small Python script that:
1. Runs automatically during migrations (`bench migrate`)
2. Fixes or updates database schema or data
3. Gets recorded so it **only runs once** — even if you run `bench migrate` 1000 times

Frappe imports the module, runs its `execute()` function, and records it in the **Patch Log** DocType.

---

## When to Write a Patch

Patches are used when you change existing functionality and need to update sites that are already running. They are **never run twice** and **never run on a new site** (on a fresh install every patch is marked as done without being executed).

**Classic example**: Renaming the "School" module to "Education". On a new site, the DocType is already named "Education". On an older site, a patch renames it.

### Real-life use cases:
- Add a unique constraint to two fields in a DocType
- Update old customer names to match new rules
- Migrate values from an old field to a new one
- Clean up data before a field type changes

---

## What `bench migrate` Does

```
bench migrate
├── Run before_migrate hooks
├── Run [pre_model_sync] patches
├── Sync all DocTypes (automatic schema changes)
│   ├── Adds new columns
│   ├── Modifies column types
│   ├── Adds/drops indexes
│   └── Does NOT drop columns (safety)
├── Run [post_model_sync] patches
├── Sync fixtures and other app data
└── Run after_migrate hooks
```

The schema sync in the middle is the reason `patches.txt` has two sections. Deciding which section a patch belongs in is the most important decision you make when writing one.

---

## How to Write a Patch

### Step 1: Create the patch file

```python
# File: your_app/patches/v1_0/add_unique_booking_constraint.py
import frappe

def execute():
    frappe.db.add_unique("Booking", ["customer", "booking_date"])
```

**Rules:**
- The function **must** be named `execute`
- Use versioned folder names like `v1_0/` for clarity and maintenance

### Step 2: Register it in the right section of `patches.txt`

```text
# patches.txt
[pre_model_sync]
# Runs BEFORE DocType schema sync — the database still has the OLD schema.
# Use for: renaming DocTypes or fields, cleaning data before a column type changes
your_app.patches.v2_0.rename_old_doctype

[post_model_sync]
# Runs AFTER DocType schema sync — new columns and tables exist.
# Use for: filling new fields, adding constraints and indexes, fixing data
your_app.patches.v1_0.add_unique_booking_constraint
your_app.patches.v2_0.migrate_data_to_new_field
execute:frappe.reload_doc('stock', 'doctype', 'item')
```

- Within a section, patches run top to bottom.
- The `execute:` prefix runs a one-line statement directly from `patches.txt`.
- A `patches.txt` without section headers is the legacy format: every line is treated as `[pre_model_sync]`. A patch that reads or writes a newly added column will fail there because the column does not exist yet. Always use the sections in new apps.
- If a `[pre_model_sync]` patch needs the new definition of one DocType, call `frappe.reload_doc(module, "doctype", doctype_name)` at the top of `execute()`.

### Step 3: Run migration

```bash
bench --site yoursite migrate
```

This checks which patches are not yet in the **Patch Log** and executes them.

---

## Transactions, Failures and Re-running

- Frappe wraps each patch in a transaction: it **commits after a patch succeeds and rolls back if it raises**. Do not call `frappe.db.commit()` inside a patch — a commit halfway through means a later failure can no longer be rolled back, leaving the data half-migrated.
- A patch that fails is **not** written to the Patch Log. Fix the code and run `bench migrate` again; there is nothing to clear.
- A patch that succeeded is logged and skipped forever. To run one again deliberately:

```bash
bench --site yoursite run-patch your_app.patches.v2_0.migrate_data_to_new_field --force
```

- Schema statements (`ALTER TABLE`, adding an index) commit implicitly in MariaDB and cannot be rolled back. Keep schema changes and data changes in separate patches.

---

## More Patch Examples

### Data migration patch (`[post_model_sync]`)

```python
# your_app/patches/v2_0/migrate_customer_names.py
import frappe

def execute():
    # Prefix all customers that do not have the new prefix yet.
    # "_" is a single-character wildcard in LIKE, so it must be escaped.
    frappe.db.sql(r"""
        UPDATE `tabCustomer`
        SET customer_name = CONCAT('NEW_', customer_name)
        WHERE customer_name NOT LIKE 'NEW\_%%'
    """)
```

### Field value migration (`[post_model_sync]`)

```python
# your_app/patches/v2_1/move_field_values.py
import frappe

def execute():
    # new_field was added to the DocType JSON, so it exists only after model sync
    frappe.db.sql("""
        UPDATE `tabSales Invoice`
        SET new_field = old_field
        WHERE new_field IS NULL AND old_field IS NOT NULL
    """)
```

### Adding an index (`[post_model_sync]`)

```python
# your_app/patches/v3_0/add_index_to_sales_invoice.py
import frappe

def execute():
    # add_index() does nothing if an index with the same name already exists
    frappe.db.add_index("Sales Invoice", ["customer", "posting_date"])
```

### Idempotent patch (safe to re-run)

```python
# your_app/patches/v3_1/set_default_status.py
import frappe

def execute():
    frappe.db.sql("""
        UPDATE `tabAsset`
        SET status = 'Active'
        WHERE status IS NULL OR status = ''
    """)
```

### Changing a field type safely (`[pre_model_sync]`)

A common pitfall: changing a `Data` field to `Float` when existing rows contain empty strings. During model sync Frappe alters the column type, and MariaDB cannot convert `''` to a number — the migration can fail or the values can be coerced without warning.

```python
# your_app/patches/v3_2/clean_my_field_before_float.py
import frappe

def execute():
    """Runs before model sync, while the column is still text."""
    frappe.db.sql("""
        UPDATE `tabMyDocType`
        SET my_field = '0'
        WHERE my_field = '' OR my_field IS NULL
    """)
```

Order of work: write the patch, register it under `[pre_model_sync]`, change the field type in the DocType, commit all three together, then `bench migrate`.

---

## Patch File Organization

```
your_app/
├── patches/
│   ├── __init__.py
│   ├── v1_0/
│   │   ├── __init__.py
│   │   └── add_unique_booking_constraint.py
│   ├── v2_0/
│   │   ├── __init__.py
│   │   └── migrate_customer_names.py
│   └── v3_0/
│       ├── __init__.py
│       └── add_index_to_sales_invoice.py
└── patches.txt
```

---

## Importing Data from External Systems

Patches change data that is already in the site. Bringing data in from another system is a different job, done with one-off scripts rather than patches.

**1. Preparation**
- Map external fields to ERPNext DocTypes
- Identify dependencies (Customers before Sales Orders)
- Determine migration order: master data → transactions

**2. Methods**

**Data Import tool (UI)** — best for CSV files and non-technical users: open the DocType's list view → Menu → Import, download the template, fill it, upload.

**ORM script** — run with `bench --site yoursite execute your_app.migration.migrate_customers`:

```python
import csv
import frappe

def migrate_customers(path="customers.csv", batch_size=500):
    """One-off import. This is not a patch, so it commits its own batches."""
    with open(path) as file:
        for i, row in enumerate(csv.DictReader(file), start=1):
            # Check on the same field you write, so a re-run does not create duplicates
            if frappe.db.exists("Customer", {"customer_name": row["name"]}):
                continue
            frappe.get_doc({
                "doctype": "Customer",
                "customer_name": row["name"],
                "customer_type": row["type"],
                "territory": row["region"],
            }).insert()
            if i % batch_size == 0:
                frappe.db.commit()
    frappe.db.commit()
```

**Background jobs** (for large datasets):

```python
def enqueue_migration():
    total_records = get_total_count()
    chunk_size = 1000

    for offset in range(0, total_records, chunk_size):
        frappe.enqueue(
            "your_app.migration.migrate_chunk",
            queue="long",
            timeout=3600,
            offset=offset,
            limit=chunk_size,
        )
```

**3. Error handling pattern**

```python
def safe_migrate(source_data):
    failed_records = []
    success_count = 0

    for record in source_data:
        frappe.db.savepoint("migrate_record")
        try:
            create_document(record)
            success_count += 1
        except Exception as e:
            # Undo what the failed record had already written, and nothing else
            frappe.db.rollback(save_point="migrate_record")
            failed_records.append({"record": record, "error": str(e)})
            frappe.log_error(
                title=f"Migration failed for {record.get('id')}",
                message=frappe.get_traceback(),
            )

    print(f"Success: {success_count}, Failed: {len(failed_records)}")
    return failed_records
```

---

## Best Practices

1. **Always test on staging** before running on production
2. **Always back up** your database before production migrations
3. **Choose the section deliberately** — `[pre_model_sync]` sees the old schema, `[post_model_sync]` sees the new one
4. **Keep patches well-named** — `v1_0/fix_duplicate_emails.py` is better than `patch1.py`
5. **Do not commit inside a patch** — let Frappe commit on success and roll back on failure
6. **Make patches idempotent** — safe to run even if somehow triggered twice
7. **Never edit a patch that has already shipped** — sites that ran it will not run it again; write a new one

---

## Exercises

Try each exercise yourself first, then compare with the [solutions](SOLUTIONS.md).

**Exercise 22.1 — Pick the section.**
Starting state: a DocType with a `Data` field `old_code`; the next release adds a `Link` field `category` that must be filled from `old_code`, and a second DocType is being renamed.
Acceptance criteria:
- `patches.txt` uses both sections and each of the two patches is in the section where it can succeed.
- `bench migrate` on a copy of a site with existing data completes, and every row has `category` filled.
- Running `bench migrate` a second time executes neither patch.

**Exercise 22.2 — Recover from a failed patch.**
Starting state: a patch that updates two tables and raises an exception between the two statements.
Acceptance criteria:
- After the failed `bench migrate`, neither table is changed and the patch is absent from the Patch Log.
- After fixing the bug, `bench migrate` applies both updates without any manual clean-up.

**Exercise 22.3 — Text to number.**
Starting state: a `Data` field holding values such as `"12.5"`, `""` and `NULL` on a site with a few hundred rows.
Acceptance criteria:
- The field becomes `Float` and `bench migrate` completes without errors.
- Rows that held `""` or `NULL` now hold `0`; rows with numbers keep their value.

---

**Next Chapter**: JavaScript Asset Bundling — how `.bundle.js` files become what the browser loads.
