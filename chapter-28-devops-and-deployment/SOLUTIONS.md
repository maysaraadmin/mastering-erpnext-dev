# Chapter 28: Exercise Solutions

Try each [exercise](README.md) first. Work on copies, never on a production site.

## Exercise 28.1: Move a Site

```bash
# On A
bench --site site-a backup --with-files
bench --site site-a show-config | grep encryption_key

# On B: copy the backup files over, note B's own credentials, then restore
grep -E 'db_name|db_password' sites/site-b/site_config.json
bench --site site-b restore <timestamp>-site_a-database.sql.gz \
    --with-public-files <timestamp>-site_a-files.tar \
    --with-private-files <timestamp>-site_a-private-files.tar
bench --site site-b set-config encryption_key "<value from A>"
bench --site site-b migrate
bench --site site-b clear-cache
grep -E 'db_name|db_password' sites/site-b/site_config.json     # unchanged
```

With Docker, copy the files into the `backend` container and prefix the commands:

```bash
docker compose cp ./backup backend:/tmp/backup
docker compose exec backend bench --site site-b restore /tmp/backup/<file> ...
```

To prove that the stored password is readable:

```python
frappe.get_doc("Email Account", "<name>").get_password()
```

| Symptom | Cause |
|---|---|
| "Encryption key is invalid" | A's `encryption_key` was not copied |
| Access denied for the database user | A's whole `site_config.json` was copied over B's. Put B's `db_name` and `db_password` back |
| An app is missing during `migrate` | B's bench does not have all of A's apps, in the same major version |

## Exercise 28.2: Find the Missing Process

| Missing service | Symptom | Check that confirms it |
|---|---|---|
| `scheduler` | Nothing scheduled happens, but jobs started by users work | `bench doctor` shows the workers. The newest entry in **Scheduled Job Log** is old |
| `queue-long` | Long jobs, such as large data imports, stay in *Queued*; short ones run | **RQ Worker** lists no worker for `long`. **RQ Job** shows the waiting jobs |
| `websocket` | No live updates and no progress bars. Everything appears after a page refresh | The network tab shows failing `/socket.io` requests |

An example of the report to write:

```text
Symptom:  Data Import has been "Pending" for 20 minutes.
Check:    RQ Job, filter "queued": 3 jobs in "long". RQ Worker: only "short" and "default".
Cause:    No worker for the long queue.
Fix:      docker compose up -d queue-long. The 3 jobs finished within a minute.
```

Start with "do jobs run at all?", then "which queue?", and only then look at logs. Commands such as `docker compose ps` are allowed too. They show what is running, but you have to know what *should* be running.

## Exercise 28.3: A Deploy That Includes a Schema Change

In version 1.1.0, the DocType gets a mandatory field `region`, and `patches.txt` gets a patch in the `[post_model_sync]` section:

```python
# my_app/patches/v1_1/fill_region.py
import frappe


def execute():
    frappe.db.sql(
        "UPDATE `tabDelivery Site` SET region = 'Unassigned' WHERE IFNULL(region, '') = ''"
    )
```

"Mandatory" is checked by Frappe when a document is saved, not by the database. Old rows without a value do not stop the migration, but nobody could save such a document again. That is what the patch prevents.

```bash
# 1. Back up, and copy the files off the server
docker compose exec backend bench --site <site> backup --with-files
docker compose cp backend:/home/frappe/frappe-bench/sites/<site>/private/backups ./backup-1.0.0

# 2. Stop users from working on the old version
docker compose exec backend bench --site <site> set-maintenance-mode on

# 3. Set the image tag to 1.1.0 in compose.yaml, then
docker compose pull
docker compose up -d
docker compose exec backend bench --site <site> migrate

# 4. Check, then let the users in
docker compose exec backend bench --site <site> set-maintenance-mode off
curl -fsS https://<site>/api/method/ping
```

**Going back to 1.0.0:**

1. Turn maintenance mode on.
2. Set the image tag back to 1.0.0 and run `docker compose up -d`.
3. Restore the backup from step 1 with `bench restore`. Changing the tag alone is not enough: the database already has the new schema, and the Patch Log says the patch has run.
4. Turn maintenance mode off.

Everything entered after the backup is lost. So check the new version *before* you turn maintenance mode off.
