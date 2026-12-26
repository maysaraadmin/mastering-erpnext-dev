# Chapter 47: Exercise Solutions

Try each [exercise](README.md) first. Exercises 1 and 3 are design tasks, so your answer can differ from these examples and still be right. Use the "Done when" list to judge it.

## Exercise 1: Onboarding a New Customer

> **Onboarding design: one site per customer**
>
> **Input:** company name, domain, the customer's administrator, the apps they ordered.
>
> **Steps**, run by one script, so every customer gets the same setup:
>
> ```bash
> SITE=customer-a.example.com
> bench new-site "$SITE" --admin-password "$ADMIN_PASSWORD" --db-root-password "$DB_ROOT_PASSWORD"
> bench --site "$SITE" install-app erpnext our_app
> bench --site "$SITE" set-config max_users 25
> bench --site "$SITE" enable-scheduler
> bench setup nginx --yes && sudo service nginx reload
> sudo env "PATH=$PATH" bench setup lets-encrypt "$SITE"
> bench --site "$SITE" backup --with-files
> ```
>
> Both passwords come from the secret store and are never written into the script.
>
> **Where settings live**
>
> | Setting | Place |
> |---|---|
> | Limits, API keys, feature switches | `sites/<site>/site_config.json` |
> | Business settings | Settings DocTypes in the customer's own database |
> | Code | The same for all customers on the bench. No branch per customer |
>
> **Backup:** every six hours for each site, copied to object storage under a prefix for that customer. The `encryption_key` of every site is kept in the secret store.
>
> **Restoring one customer:**
>
> ```bash
> bench --site "$SITE" set-maintenance-mode on
> bench --site "$SITE" restore <database.sql.gz> --with-public-files <files.tar> --with-private-files <private-files.tar>
> bench --site "$SITE" migrate
> bench --site "$SITE" set-maintenance-mode off
> ```
>
> Every command names one site, and each site has its own database and folder. The other customers are not touched and stay online.
>
> **Upgrades:** all sites of a bench are migrated together. Customers who need a different version go to another bench.

`max_users` is an example of a key that your own app reads with `frappe.conf`; Frappe itself does not enforce it. On Kubernetes, the Helm chart's jobs for creating a site and for backups replace the first and the last commands of the script.

## Exercise 2: Prove Who Changed What

1. Open the DocType, tick **Track Changes** and save.
2. Change a document as one user, then change it again as another user.
3. Look at the timeline of the form, or read the records:

```python
import json

for version in frappe.get_all(
    "Version",
    filters={"ref_doctype": "<DocType>", "docname": "<name>"},
    fields=["owner", "creation", "data"],
    order_by="creation",
):
    for field, old, new in json.loads(version.data).get("changed", []):
        print(version.creation, version.owner, field, old, "->", new)
```

`owner` of the Version record is the user who made the change.

Know the limits before you promise something to an auditor:

- Changes with `frappe.db.set_value`, `db_set` or raw SQL write **no** Version record.
- The setting works from the moment you turn it on. Earlier changes cannot be shown.
- Changes in child tables are in the keys `added`, `removed` and `row_changed` of the same JSON.
- An administrator with access to the database can change Version records. If that matters, copy them regularly to a system that this person cannot write to.

## Exercise 3: Measure Before Changing

| Question | Measurement | Tool |
|---|---|---|
| Is saving a sale slow, and why? | Number and duration of the queries when one POS Invoice is submitted | **Recorder**, on a copy with production data |
| Is background work keeping up? | Waiting jobs per queue, and the age of the oldest one, at the busiest hour | **RQ Job** list, `bench --site <site> show-pending-jobs` |
| Which queries cost the most over a whole day? | All statements slower than one second, grouped | MariaDB **slow query log** |

Two more that are often useful: response times per method from `logs/monitor.json.log`, and CPU, memory and disk usage of the server at the same time.

Write down the numbers *before* the change, change one thing, and measure again under the same load. Adding workers when the database is the bottleneck, for example, makes everything slower. Without the first measurement you would not know which of the two you have.
