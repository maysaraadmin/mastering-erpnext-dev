# Appendix A: Quick Fixes

Short answers to problems Frappe developers and administrators meet often. Each entry gives the symptom, what to check, and the fix.

Commands were checked against Frappe `version-15` and the current `bench` CLI. Replace `<site>` with your site name. Two rules before you start:

- **Back up before any fix that changes data:** `bench --site <site> backup --with-files`.
- **Do not repair data with ad-hoc SQL `DELETE` or `UPDATE` statements.** Deleting rows behind the framework's back leaves links and ledgers inconsistent. Fix documents through the UI, the console (`frappe.get_doc(...)`, `frappe.delete_doc(...)`) or a patch.

## A.1 Sites and migration

### "Site does not exist" / wrong site opens

- List the folders in `sites/`: each site is a folder with a `site_config.json`.
- In development, set the default site: `bench use <site>`.
- In production, the host name in the browser must equal the site's folder name (with `dns_multitenant` on), then `bench setup nginx` and reload nginx.

### Migration failed

```bash
bench --site <site> migrate
```

Read the **first** traceback; it names the failing patch or DocType. Fix that cause and run `migrate` again; patches that succeeded are not repeated. To re-run one patch while fixing it:

```bash
bench --site <site> run-patch <dotted.path.of.patch>
```

### Restore a backup

```bash
bench --site <site> restore /path/to/database.sql.gz \
    --with-public-files /path/to/files.tar \
    --with-private-files /path/to/private-files.tar
```

Restoring replaces the site's database. Copy the `encryption_key` from the original `site_config.json` into the restored site's config, otherwise saved passwords (email accounts, integrations) cannot be decrypted.

## A.2 Background jobs and scheduler

### Scheduled tasks or queued jobs are not running

```bash
bench doctor                              # workers online? scheduler status per site
bench --site <site> scheduler status
bench --site <site> show-pending-jobs
```

- Scheduler disabled: `bench --site <site> enable-scheduler`.
- Site in maintenance mode (the scheduler skips it): `bench --site <site> set-maintenance-mode off`.
- No workers: in development, `bench start` must be running; in production, `sudo supervisorctl status` and `bench restart`.
- A job fails every time: open the **RQ Job** list and the **Error Log** in Desk for the traceback.

To discard queued jobs for a site (they are lost, not postponed):

```bash
bench --site <site> purge-jobs
```

## A.3 Cache and Redis

### Stale data, old form layout, odd behaviour after an update

```bash
bench --site <site> clear-cache
```

This is the safe way to clear the cache. A bench's Redis instances do not listen on the default Redis port: by default the cache is on port 13000 and the job queue on 11000 (see `redis_cache` and `redis_queue` in `sites/common_site_config.json`). Avoid `redis-cli flushall`: against the queue instance it deletes every queued job.

### Redis connection refused

In development, Redis is started by `bench start`; check that it is running and that nothing else occupies the ports. In production, check `sudo supervisorctl status` for the Redis processes of the bench.

## A.4 Database

### "Too many connections"

```bash
bench --site <site> mariadb
```

```sql
SHOW PROCESSLIST;
SHOW STATUS LIKE 'Threads_connected';
```

Look for long-running statements and find out which report or job issues them before killing anything. Raising `max_connections` hides the cause; too many gunicorn or background workers for the database's limit is the usual one.

### Slow reports and lists

Find the slow query with the Recorder (Chapter 42), then add an index for it. In the DocType (or Customize Form) tick **Index** on the field, or in a patch:

```python
frappe.db.add_index("Sales Order", ["customer", "transaction_date"])
```

Do not create indexes with raw `CREATE INDEX`: the next migration does not know about them.

### Suspected corruption

Frappe tables are InnoDB; `REPAIR TABLE` does not apply to them. Stop writing to the site, take a backup if the database still allows it, and restore the last good backup (A.1). Then find out what happened to the server (disk full, unclean shutdown) before returning to normal operation.

## A.5 Frontend

### Blank page or missing styles after login

1. Open the browser's developer tools and read the first error in the Console and failed requests in the Network tab.
2. Rebuild assets and clear the cache:

```bash
bench build
bench --site <site> clear-cache
```

3. In production, `bench restart`.

### Changes to a DocType or client script do not appear

```bash
bench --site <site> clear-cache
```

For a standard DocType changed in code, run `bench --site <site> migrate` so the JSON file is loaded into the database.

### PDF or print problems

- No header or footer, or broken layout: `wkhtmltopdf --version` must say "with patched qt" (Chapter 31).
- Test a print format from the console to see the real error:

```python
frappe.get_print("Sales Invoice", "ACC-SINV-2025-00001", print_format="Standard")
```

## A.6 Performance and memory

### Site is slow

```bash
free -h
top
bench doctor
bench --site <site> show-pending-jobs
```

Decide first what is slow: one report, every page, or background jobs. Then measure with the Recorder and `monitor` (Chapter 42). Restarting (`bench restart`) clears the symptom, not the cause.

### Out of memory

Each gunicorn worker and each background worker is a separate process with its own memory. On a small server, reduce their number in `sites/common_site_config.json` and regenerate the supervisor config:

```bash
bench config set-common-config -c gunicorn_workers 3
bench config set-common-config -c background_workers 1
bench setup supervisor
sudo supervisorctl reread
sudo supervisorctl update
```

## A.7 Files and backups

### File upload fails

- Disk full: `df -h`.
- File larger than the limit: the default is 25 MB. Raise **Max File Size** in System Settings (in MB; it takes precedence) or the site config value below (in bytes), and check nginx's `client_max_body_size` in the generated config:

```bash
bench --site <site> set-config max_file_size 52428800
```

- Permission denied: everything under `sites/` must belong to the user that runs the bench.

### Backup fails or is incomplete

```bash
df -h
bench --site <site> backup --with-files
ls -la sites/<site>/private/backups/
```

A complete backup has a database dump (`*-database.sql.gz`), a site config copy, and two archives for public and private files.

## A.8 Email

### Emails are not going out

- Open the **Email Queue** list in Desk. Status `Not Sent` means the queue is not being processed (see A.2); status `Error` shows the SMTP error on the record.
- Check the outgoing **Email Account** (server, port, credentials, **Enable Outgoing**).
- Email sending is a scheduled job: the scheduler must be enabled and workers must be running.

## A.9 API and permissions

### API call returns 401 or 403

- 401: the credentials are wrong. Check the `Authorization: token <api_key>:<api_secret>` header. Keys are generated on the User form under API Access.
- 403: the user is authenticated but not permitted. Check as that user:

```python
frappe.set_user("api-user@example.com")
frappe.get_roles()
frappe.has_permission("Sales Order", "read")
```

On v15 the **Permission Inspector** in Desk explains the result step by step.

### A user cannot see or edit something

Check, in this order: the user's roles; the DocType's permission rules for those roles (Role Permissions Manager); User Permissions restricting the user to certain records; the field's permission level. To see a user's roles:

```python
frappe.get_roles("user@example.com")
```

### Locked out

```bash
bench --site <site> set-admin-password <new-password>
bench --site <site> set-password user@example.com <new-password>
bench --site <site> destroy-all-sessions      # logs everyone out
```

## A.10 Development bench

### `bench start` fails with "address already in use"

Another bench or process holds the port.

```bash
sudo ss -tlnp | grep -E ':8000|:9000|:11000|:13000'
```

Stop the other process, or give this bench different ports in `sites/common_site_config.json`.

### App will not install

```bash
bench get-app --branch version-15 <git-url>
bench setup requirements
bench --site <site> install-app <app>
```

The app's branch must match the Frappe version of the bench, and apps named in its `required_apps` must be present first.

## A.11 Containers (frappe_docker)

Service names are those of `frappe_docker/compose.yaml` (Chapter 44). With the project name `frappe`:

```bash
docker compose -p frappe ps
docker compose -p frappe logs --tail 100 backend
docker compose -p frappe logs --tail 100 configurator
docker compose -p frappe exec backend bench --site <site> migrate
docker compose -p frappe restart backend queue-short queue-long scheduler
```

- "Cannot connect to database" right after start: the database container was not ready when the site was created. Wait for it and retry.
- Your app is missing after a restart: apps must be built into the image; anything installed by hand in a running container is lost when the container is recreated.

## A.12 Health check script

```bash
#!/bin/bash
# health_check.sh - run from the bench directory
SITE="$1"

echo "=== $(date) ==="
bench doctor
bench --site "$SITE" show-pending-jobs
free -h
df -h
curl -fsS "http://localhost:8000/api/method/ping" -H "Host: $SITE" || echo "web process not answering"
```

`/api/method/ping` answers `{"message": "pong"}` without logging in, which makes it a suitable target for load balancer and uptime checks. Port 8000 is the web process of a default bench; behind nginx, check the public URL instead.
