# Chapter 25: Exercise Solutions

Try each [exercise](README.md) first.

## Exercise 25.1: Read the Procfile

Comment out one line at a time and restart `bench start`:

| Line | What breaks |
|---|---|
| `redis_cache` | Most pages fail or are very slow, because sessions and metadata cannot be cached |
| `redis_queue` | Everything that queues a job fails, and realtime events are not delivered |
| `web` | The browser cannot connect to port 8000 |
| `socketio` | Pages work, but nothing updates by itself: no progress bars and no live list updates |
| `watch` | Changes to bundled JavaScript or CSS do not appear until you run `bench build` |
| `schedule` | Scheduled jobs are never queued. Jobs that you queue yourself still run |
| `worker` | Jobs are queued but never run. Emails stay on *Not Sent* |

To show a waiting job, comment out the `worker` line, start the bench and run this in the console:

```python
frappe.enqueue("frappe.utils.now", queue="short")
```

```bash
bench --site <site> show-pending-jobs      # short: 1
bench worker --queue short                 # in a second terminal; it runs the job
bench --site <site> show-pending-jobs      # short: 0
```

`worker` and `schedule` look alike when they are missing, because "the nightly job did not run" is the symptom for both. Check the queue: if jobs are waiting, the worker is missing. If it is empty, the scheduler is.

## Exercise 25.2: A Site-Aware Command

```python
# myapp/commands.py
import click
import frappe
from frappe.commands import get_site, pass_context


@click.command("count-docs")
@click.option("--doctype", required=True, help="DocType to count")
@pass_context
def count_docs(context, doctype):
    """Print the number of records of a DocType"""
    site = get_site(context, raise_err=False)
    if not site:
        raise click.ClickException("No site given. Use: bench --site <site> count-docs --doctype <name>")

    frappe.init(site=site)
    try:
        frappe.connect()
        if not frappe.db.exists("DocType", doctype):
            raise click.ClickException(f"DocType '{doctype}' does not exist on {site}")
        click.echo(frappe.db.count(doctype))
    finally:
        frappe.destroy()


commands = [count_docs]
```

```bash
bench --site <site> count-docs --doctype "ToDo"
bench --site <site> count-docs --doctype "Nope"; echo "exit code $?"
```

- **`ClickException`** prints the message on stderr and exits with code 1. A plain `print` followed by `return` would exit with 0, and a script that calls your command would think it worked.
- **`frappe.destroy()` is in `finally`,** so the connection is closed on every path, including the error.
- Table names cannot be passed as SQL parameters. Checking that the DocType exists also protects the query behind `frappe.db.count`.

## Exercise 25.3: Backup and Restore Drill

```bash
bench --site source.local backup --with-files
ls -1t sites/source.local/private/backups | head -4

bench new-site copy.local
bench --site copy.local restore sites/source.local/private/backups/<timestamp>-source_local-database.sql.gz \
    --with-public-files sites/source.local/private/backups/<timestamp>-source_local-files.tar \
    --with-private-files sites/source.local/private/backups/<timestamp>-source_local-private-files.tar

# The one value to carry over
bench --site copy.local set-config encryption_key \
    "$(python3 -c "import json; print(json.load(open('sites/source.local/site_config.json'))['encryption_key'])")"

bench --site copy.local migrate
bench --site copy.local clear-cache
```

To check the stored password:

```python
frappe.get_doc("Email Account", "<name>").get_password()
```

**Which value, and why:** the `encryption_key`. Password *fields* are encrypted with it, so another key cannot read them and Frappe reports "Encryption key is invalid". User login passwords are not affected. They are one-way hashes and do not need the key.

If the source site has no `encryption_key` in its configuration, it has never stored a password field. Create an email account first.

The copy has the same email accounts and scheduled jobs as the original. Run `bench --site copy.local disable-scheduler` before you start the bench.
