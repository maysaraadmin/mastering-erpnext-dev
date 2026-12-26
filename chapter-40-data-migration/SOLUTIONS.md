# Chapter 40: Exercise Solutions

Try each [exercise](README.md) first. Take a backup before each one, so you can repeat it:

```bash
bench --site <site> backup
```

## Exercise 1: Import with Data Import

First add the field that recognises duplicates: with **Customize Form**, add `legacy_id` (Data, **Unique**) to Customer.

```csv
Customer Name,Customer Type,Customer Group,Territory,Legacy ID
Alpha Ltd,Company,Commercial,All Territories,C001
Beta Ltd,Company,Commercial,All Territories,C002
Alpha Ltd,Company,Commercial,All Territories,C001
Gamma Ltd,Company,Comercial,All Territories,C003
```

1. Create a **Data Import** for Customer with *Insert New Records*, and attach the file.
2. The preview shows a warning for the unknown group ("Comercial"). The import does not start while a value of a Link field does not exist.
3. Correct the spelling in the file, attach it again and start the import.
4. The status is *Partial Success*: 18 rows were imported. The import log lists the two duplicates with the error about the unique value.

**Export Errored Rows** gives you a file with only the failed rows. That is the way to correct a few rows out of thousands.

Without a value in `legacy_id`, the duplicates would *not* fail. ERPNext would create "Alpha Ltd - 1", and you would find out months later.

## Exercise 2: A Repeatable Script

```bash
bench --site <site> execute myapp.migration.import_customers --kwargs "{'path': '/home/frappe/migration/customers.csv'}"
bench --site <site> execute myapp.migration.import_customers --kwargs "{'path': '/home/frappe/migration/customers.csv'}"
```

The script reads the columns `id`, `name`, `group` and `territory`, so change the header line of the file from exercise 1.

| Run | Output with the unknown group still in the file |
|---|---|
| First | `created=17 skipped=2 failed=1` |
| Second | `created=0 skipped=19 failed=1` |

- The two duplicates are *skipped*, not failed: the script finds their `legacy_id`. That is also why the second run creates nothing.
- The row with the unknown group fails in both runs, so it has one Error Log entry per run. To compare the log with one run, delete the old entries first.
- After you correct the group, a third run prints `created=1`. This is the point of a repeatable script: correct and run again, without cleaning up.

## Exercise 3: Opening Balances

The example figures, on the last day before the cut-over:

| What | Debit | Credit |
|---|---|---|
| Unpaid customer invoice | 500 | |
| 10 units at 20 each | 200 | |
| Bank | 1,300 | |
| Equity | | 2,000 |

Debit and credit must be equal *before* you begin: 500 + 200 + 1,300 = 2,000.

1. **Opening Invoice Creation Tool:** company, type *Sales*, one row with the customer, posting date, due date and an outstanding amount of 500. Submit the invoice if the tool leaves it as a draft.
   Books: Debtors 500 Dr, Temporary Opening 500 Cr.
2. **Stock Reconciliation:** purpose *Opening Stock*, difference account *Temporary Opening*, one row with the item, warehouse, quantity 10 and valuation rate 20.
   Books: Stock In Hand 200 Dr, Temporary Opening 200 Cr.
3. **Journal Entry:** entry type *Opening Entry*, three rows:
   Bank 1,300 Dr, Temporary Opening 700 Dr, Equity 2,000 Cr.

After the three steps, Temporary Opening is 700 Dr − 500 Cr − 200 Cr = 0.

Check it:

- **Accounts Receivable** shows the invoice with 500 outstanding.
- **Stock Balance** shows 10 units worth 200.
- **General Ledger**, filtered by the account *Temporary Opening*, ends with a balance of 0.

If the balance is not zero, it tells you what is wrong. The amount that remains is usually exactly one of your figures: entered twice, on the wrong side, or missing.

Use the same date for all three steps. An invoice dated one day later makes the trial balance of the cut-over date wrong, although today's balance looks right.
