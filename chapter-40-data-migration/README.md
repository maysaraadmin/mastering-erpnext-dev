# Chapter 40: Data Migration

## Learning Objectives

By the end of this chapter you will be able to:

- Plan what to migrate from a legacy system and in which order
- Load master data with the Data Import tool and with a script
- Keep legacy identifiers so records can be traced and re-linked
- Bring in opening balances for receivables, payables, stock and the general ledger
- Verify the result and roll back if a load goes wrong

Commands and field names were checked against Frappe and ERPNext `version-15`.

## 40.1 The usual challenges

| Challenge | What it looks like | What to do |
| --- | --- | --- |
| Data quality | Duplicates, missing mandatory values, free-text where ERPNext expects a Link | Clean in the source or in a staging spreadsheet before loading; never "fix it later" in production |
| Structure mismatch | One legacy customer row holds name, address and phone; ERPNext splits these into Customer, Address and Contact | Map one source row to several target documents (40.5) |
| Identifiers | Legacy IDs are referenced by people, paperwork and other systems | Store the legacy ID on the new record (40.4) |
| History | Years of closed transactions | Migrate masters, open documents and opening balances; keep the old system read-only for look-ups |
| Volume | Hundreds of thousands of rows | Load in batches, in a background job or from the command line, never in a web request |
| Cut-over | Business keeps running while you migrate | Rehearse on a copy, freeze the legacy system at cut-over, load, reconcile, go live |

## 40.2 What to migrate, and in what order

Each record can only link to records that already exist, so load in dependency order:

1. Company and chart of accounts (Chapter 39), fiscal years, cost centers
2. Small masters: UOM, Item Group, Customer Group, Supplier Group, Territory, Warehouse
3. Item
4. Customer and Supplier
5. Address and Contact, linked to their customer or supplier
6. Price lists and Item Price
7. Opening stock
8. Opening receivables and payables
9. Opening general-ledger balances
10. Open orders (Sales Orders and Purchase Orders not yet fulfilled), if needed

Closed historical invoices and stock movements are normally **not** migrated: submitting them would post ledger entries dated in the past and their totals are already contained in the opening balances.

## 40.3 Loading with the Data Import tool

Data Import is the first choice. It validates every row through the DocType's controller, so naming, mandatory checks, links and hooks all behave as if a user had typed the record.

In Desk: open the **Data Import** list, create a new import, choose the DocType and **Insert New Records** (or **Update Existing Records**), download the template, fill it in, upload it, review the preview and warnings, then start the import. Failed rows are reported with their error and can be exported, fixed and re-imported.

Warnings are stricter than row errors. A value that does not exist in a linked DocType (an unknown customer group, for example) is a warning, and while one is left **nothing** is imported. Errors raised while saving a row, such as a duplicate, only skip that row.

From the command line, with the same engine:

```bash
bench --site erp.example.com data-import \
    --file /home/frappe/migration/customers.csv \
    --doctype Customer \
    --type Insert
```

Add `--submit-after-import` for submittable DocTypes. Emails are muted during the import by default.

Child tables (for example the items of a Sales Order) are imported by repeating the parent's columns only on the first row of each document; the downloaded template shows the layout.

## 40.4 Loading with a script

Use a script when one source row becomes several documents, when values need transformation, or when you want the load in version control.

Keep the legacy identifier. Add a Custom Field such as `legacy_id` (Data, unique) to each migrated DocType. It makes the load re-runnable and lets later steps find the new record from the old key.

```python
import csv

import frappe


def import_customers(path):
    """Run with:
    bench --site erp.example.com execute myapp.migration.import_customers --kwargs "{'path': '/home/frappe/migration/customers.csv'}"
    """
    frappe.flags.in_import = True
    frappe.flags.mute_emails = True
    created = skipped = failed = 0

    try:
        with open(path, newline="", encoding="utf-8") as f:
            for i, row in enumerate(csv.DictReader(f), start=1):
                if frappe.db.exists("Customer", {"legacy_id": row["id"]}):
                    skipped += 1
                    continue
                frappe.db.savepoint("row")
                try:
                    frappe.get_doc(
                        {
                            "doctype": "Customer",
                            "customer_name": row["name"].strip(),
                            "customer_type": "Company",
                            "customer_group": row["group"],
                            "territory": row["territory"],
                            "legacy_id": row["id"],
                        }
                    ).insert()
                    created += 1
                except Exception:
                    frappe.db.rollback(save_point="row")
                    frappe.log_error(title=f"Customer migration failed: {row['id']}")
                    failed += 1
                    continue

                if i % 500 == 0:
                    frappe.db.commit()

        frappe.db.commit()
    finally:
        frappe.flags.in_import = False
        frappe.flags.mute_emails = False

    print(f"created={created} skipped={skipped} failed={failed}")
```

Notes:

- `doc.insert()` runs the full controller: naming, validation, permissions of the current user (Administrator when run through `bench execute`).
- `frappe.flags.in_import` tells framework and app code that a bulk load is running; `frappe.flags.mute_emails` stops notifications going out.
- Committing every few hundred rows keeps transactions small. Each row runs inside a savepoint, so a failed row is rolled back on its own, logged to the Error Log and skipped without losing the rest of the batch.
- The script can be re-run: rows already loaded are skipped by `legacy_id`.
- For large files, call the same function with `frappe.enqueue(..., queue="long", timeout=...)` so it runs in a background worker.
- Do **not** use `frappe.db.bulk_insert` or raw SQL for ERPNext documents. They skip controllers, so no naming, no validation and no ledger entries.

If the legacy ID must become the document name itself, check the DocType's naming rule first (for Customer this is *Selling Settings > Customer Naming By*). A separate `legacy_id` field is usually the safer choice.

## 40.5 Addresses and contacts

Address and Contact are separate DocTypes attached to a party through a `links` child table of Dynamic Link rows:

```python
def add_address(customer_name, row):
    frappe.get_doc(
        {
            "doctype": "Address",
            "address_title": customer_name,
            "address_type": "Billing",
            "address_line1": row["street"],
            "city": row["city"],
            "country": row["country"],
            "pincode": row["postal_code"],
            "links": [{"link_doctype": "Customer", "link_name": customer_name}],
        }
    ).insert()
```

A Contact is linked the same way; its email addresses and phone numbers are child rows in `email_ids` and `phone_nos`.

## 40.6 Opening balances

Opening balances bring the legacy system's closing position into ERPNext on the cut-over date. All three kinds are booked against the **Temporary Opening** account, which exists in the standard chart of accounts for this purpose. When every opening entry has been made, the balance of Temporary Opening must be zero; if it is not, something is missing or duplicated.

**Receivables and payables: Opening Invoice Creation Tool.** Choose the company and **Sales** or **Purchase**, then enter one row per outstanding invoice: party, posting date, due date, outstanding amount. The tool creates invoices marked as opening entries, so each outstanding amount can later be paid and reconciled like any other invoice.

**Stock: Stock Reconciliation with purpose Opening Stock.** One row per item and warehouse with quantity and valuation rate. The difference account must be a balance-sheet account (use Temporary Opening), not a profit-and-loss account.

**Everything else in the general ledger: an opening Journal Entry.** Set **Entry Type** to `Opening Entry` (this sets **Is Opening** to Yes) and enter bank balances, fixed assets, loans, equity and so on, with Temporary Opening as the balancing account. Receivable, payable and stock accounts are left out because the two steps above already posted them.

## 40.7 Verifying and rolling back

Before the load, take a backup you can return to:

```bash
bench --site erp.example.com backup --with-files
```

After the load, reconcile with the legacy system:

- Record counts per DocType match the source (minus rows you deliberately excluded)
- Trial Balance on the cut-over date matches the legacy trial balance
- Accounts Receivable and Accounts Payable totals match, and a sample of parties matches invoice by invoice
- Stock Balance value and a sample of item quantities match
- Temporary Opening has a zero balance
- The Error Log has no unexplained migration errors

If the result is wrong, restore the backup rather than trying to delete what was loaded; submitted documents have ledger entries that cannot simply be removed:

```bash
bench --site erp.example.com restore /path/to/backup.sql.gz
```

## 40.8 Migration checklist

- [ ] Scope agreed: which masters, which open documents, which opening balances, which cut-over date
- [ ] Source data cleaned; duplicates resolved
- [ ] Field mapping written down per DocType, including how one source row splits into several documents
- [ ] `legacy_id` fields added
- [ ] Full trial migration on a copy of the site, with timings
- [ ] Reconciliation checks from 40.7 passed on the trial and signed off by finance
- [ ] Backup taken immediately before the real load
- [ ] Legacy system frozen (read-only) at cut-over
- [ ] Reconciliation repeated after the real load

## Exercises

Try each exercise yourself first, then compare with the [solutions](SOLUTIONS.md).

1. **Starting state:** a test site with ERPNext and a CSV of 20 customers containing two duplicates and one row with an unknown customer group. **Task:** import it with Data Import. **Done when:** you can show the warning about the customer group that stopped the first attempt and how you fixed that row; after the fix 18 customers exist and the two duplicates are listed as failed rows. (Customers with the same name are only rejected as duplicates if a unique field such as `legacy_id` is filled in; otherwise ERPNext adds a number to the name.)
2. **Starting state:** the `import_customers` function above and the same CSV. **Task:** run it twice. **Done when:** the second run prints `created=0`, and the Error Log contains exactly the rows that failed.
3. **Starting state:** a new company with no transactions, plus these legacy closing figures: one unpaid customer invoice, 10 units of one item in stock, a bank balance, and equity. **Task:** enter the opening balances. **Done when:** Accounts Receivable shows the invoice, Stock Balance shows the 10 units, and Temporary Opening has a zero balance.
