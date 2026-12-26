# Chapter 28: DevOps and Deployment

## Learning Objectives

By the end of this chapter you will be able to:
- Tell `developer_mode` apart from a production setup
- Put a bench into production with nginx and supervisor, with a domain and TLS
- Protect and migrate a site's encryption key
- Build a custom Docker image and run it with Docker Compose
- Back up, restore and monitor a site
- Run your app's tests in CI and deploy the result

All commands target Frappe/ERPNext **v15** (`version-15`); differences for v14 are noted where they exist.

---

## 28.1 Developer Mode vs Production Setup

These are two independent things that are often confused.

### `developer_mode` — a site setting

A key in `site_config.json` or `common_site_config.json`:

```json
{ "developer_mode": 1 }
```

It changes what the framework lets you do, not how it is run:

| Behaviour | `developer_mode: 1` | `developer_mode: 0` (default) |
|-----------|---------------------|-------------------------------|
| Edit standard DocTypes, reports, pages from the UI | Allowed, and written to the app's files | Not allowed |
| New DocTypes created in the UI | Standard (exported as JSON into your app) | Custom (stored in the database only) |
| `bench build` without `--production` | Not minified (faster builds) | Minified |

```bash
bench --site site1.local set-config -p developer_mode 1   # enable
bench --site site1.local set-config -p developer_mode 0   # disable
```

Whether error tracebacks reach the browser is **not** controlled by `developer_mode`; it is the System Settings field `allow_error_traceback` (Chapter 26).

> Never enable `developer_mode` on a live site: any System Manager could then change standard DocTypes and write files into your apps.

### How the processes are run

1. **`bench start`** — development
   - Starts everything in your terminal from the `Procfile` (Chapter 25)
   - Werkzeug development server, asset watcher, auto-reload
   - Stops with Ctrl+C

2. **nginx + supervisor** — production
   - nginx terminates HTTP(S), serves static assets and proxies to Gunicorn and Socket.IO
   - supervisor keeps Gunicorn, the workers, the scheduler and Socket.IO running and restarts them if they die

3. **Containers** — production with Docker (§28.4): the same processes, one per container

---

## 28.2 Production Setup with Bench

### Prerequisites

- A working bench with your site and apps installed
- A user with sudo privileges
- A domain name pointing to the server (for TLS)
- Ubuntu/Debian

### Step 1: Enable production

```bash
# Installs and configures nginx + supervisor for this bench
sudo bench setup production [frappe-user]

# Let nginx (www-data) read the bench's files
sudo usermod -aG [frappe-user] www-data
sudo systemctl restart nginx

# Verify all processes are running
sudo supervisorctl status
```

`bench setup production` generates `config/nginx.conf` and `config/supervisor.conf` and links them into the system configuration. When you later add a site, a domain or an app, regenerate and reload:

```bash
bench setup nginx
bench setup supervisor
sudo supervisorctl reread && sudo supervisorctl update
sudo systemctl reload nginx
```

### Step 2: Add a domain and TLS

```bash
# Route requests by host name (needed when sites are addressed by domain)
bench config dns_multitenant on

# Associate the domain with the site
bench setup add-domain --site mysite.local example.com
bench setup nginx
sudo systemctl reload nginx

# Install Certbot (Let's Encrypt)
sudo snap install --classic certbot
sudo ln -sf /snap/bin/certbot /usr/bin/certbot

# Obtain a certificate without letting certbot edit the nginx config
sudo certbot certonly --nginx -d example.com
```

`bench setup nginx` rewrites `config/nginx.conf` from scratch every time, so anything another tool edits into that file is lost on the next regeneration. Record the certificate in the site's `site_config.json` instead, and let bench generate the TLS configuration:

```json
{
    "domains": [
        {
            "domain": "example.com",
            "ssl_certificate": "/etc/letsencrypt/live/example.com/fullchain.pem",
            "ssl_certificate_key": "/etc/letsencrypt/live/example.com/privkey.pem"
        }
    ]
}
```

```bash
bench setup nginx
sudo systemctl reload nginx

# Check that renewal works
sudo certbot renew --dry-run
```

### Recommended bench configuration

```json
{
    "developer_mode": 0,
    "live_reload": false,
    "restart_supervisor_on_update": true,
    "serve_default_site": true
}
```

### Deploying new code

```bash
cd ~/frappe-bench
bench --site all backup
bench update --pull --patch --build     # pull apps, run migrations, build assets
# or, step by step:
#   git -C apps/my_app pull
#   bench setup requirements
#   bench --site all migrate
#   bench build --production
#   bench restart
```

### Switching back to development

```bash
bench disable-production
bench setup procfile
bench start
```

### Firewall

Only SSH and the web ports need to be reachable. MariaDB, Redis, Gunicorn (8000) and Socket.IO (9000) must not be exposed to the internet.

```bash
sudo ufw default deny incoming
sudo ufw default allow outgoing
sudo ufw allow ssh
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw enable
```

---

## 28.3 The Encryption Key

### What it is

A key stored in each site's `site_config.json` that Frappe uses to encrypt and decrypt secrets kept in the database:

- API secrets
- Email account passwords
- Payment gateway and other integration credentials

```json
{
    "encryption_key": "<generated — never commit or share this value>"
}
```

### User passwords vs stored credentials

| Aspect | User login passwords | Service credentials (`Password` fields) |
|--------|----------------------|------------------------------------------|
| Storage | One-way hash (passlib: `pbkdf2_sha256` / `argon2`) | Encrypted with `encryption_key` |
| Retrieval | Cannot be recovered | Decrypted with `get_password()` |
| Depends on `encryption_key` | No | Yes |

### Why it matters for backups and migrations

A database backup contains the **encrypted** values but not the key. Restore that backup on a site with a different key and everything else works, until something needs a stored credential:

- `bench migrate` succeeds
- Sending email or calling an integration fails with "Encryption key is invalid!"

When moving a site, carry over the key — and only the key. Copying the whole `site_config.json` would also overwrite the new site's database name and password.

```bash
# On the old server: read the key
bench --site old-site show-config | grep encryption_key   # or open sites/old-site/site_config.json

# On the new server, after restoring the database
bench --site new-site set-config encryption_key "<value from the old site>"
bench restart
```

### Rules

1. **Back up `site_config.json` together with every database backup**, stored at least as securely as the database
2. **Never regenerate or change `encryption_key`** on a site that has data
3. **If the key is lost, encrypted values cannot be recovered** — every stored credential must be entered again
4. **User logins are unaffected** — they are hashes, not encrypted values

---

## 28.4 Docker Deployment

### Why Docker for Frappe?

- **Consistency**: the same image runs in staging and production
- **Isolation**: different Frappe versions on one machine
- **Rollback**: redeploying the previous image tag restores the previous code

An **image** is a read-only template; a **container** is a running instance of it. A Frappe deployment uses one image and starts it several times with different commands: web server, workers, scheduler, Socket.IO.

Do not write a Frappe Dockerfile from scratch. The official [`frappe_docker`](https://github.com/frappe/frappe_docker) repository maintains images that already contain the right Python, Node, wkhtmltopdf, nginx and Gunicorn setup; you only tell it which apps to include.

### Building a custom image with your app

```bash
# 1. List the apps to include (frappe itself is always included)
cat > apps.json << 'EOF'
[
  {"url": "https://github.com/frappe/erpnext", "branch": "version-15"},
  {"url": "https://github.com/myorg/my-custom-app", "branch": "main"}
]
EOF

# 2. Encode to base64
export APPS_JSON_BASE64=$(base64 -w 0 apps.json)

# 3. Clone frappe_docker
git clone https://github.com/frappe/frappe_docker
cd frappe_docker

# 4. Build the image
docker build \
  --build-arg FRAPPE_BRANCH=version-15 \
  --build-arg APPS_JSON_BASE64=$APPS_JSON_BASE64 \
  --file images/layered/Containerfile \
  --tag myorg/my-frappe-app:1.0.0 \
  .

# 5. Push to your registry
docker login
docker push myorg/my-frappe-app:1.0.0
```

Tag images with a version, not only `latest`: you cannot roll back to "the previous latest".

For a private app repository, put a token in the URL inside `apps.json` and keep that file out of version control.

### Running with Docker Compose

Secrets come from an `.env` file next to `compose.yaml`. It is read by Docker Compose and must not be committed:

```bash
# .env
DB_PASSWORD=<long random value>
```

```yaml
# compose.yaml
x-app: &app
  image: myorg/my-frappe-app:1.0.0
  restart: unless-stopped
  volumes:
    - sites:/home/frappe/frappe-bench/sites

services:
  # Writes connection settings into common_site_config.json, then exits
  configurator:
    <<: *app
    restart: on-failure
    entrypoint: ["bash", "-c"]
    # The volume is filled from the image only once, so refresh apps.txt for newer images
    command: >
      ls -1 apps > sites/apps.txt;
      bench set-config -g db_host db;
      bench set-config -gp db_port 3306;
      bench set-config -g redis_cache "redis://redis-cache:6379";
      bench set-config -g redis_queue "redis://redis-queue:6379";
      bench set-config -g redis_socketio "redis://redis-queue:6379";
      bench set-config -gp socketio_port 9000;
    depends_on:
      db:
        condition: service_healthy

  # Gunicorn (the image's default command)
  backend:
    <<: *app
    depends_on:
      configurator:
        condition: service_completed_successfully

  # nginx: static assets, proxy to backend and websocket. The only published port.
  frontend:
    <<: *app
    command: nginx-entrypoint.sh
    environment:
      BACKEND: backend:8000
      SOCKETIO: websocket:9000
      FRAPPE_SITE_NAME_HEADER: $$host
    ports:
      - "8080:8080"
    depends_on:
      - backend
      - websocket

  websocket:
    <<: *app
    command: node /home/frappe/frappe-bench/apps/frappe/socketio.js
    depends_on:
      configurator:
        condition: service_completed_successfully

  queue-short:
    <<: *app
    command: bench worker --queue short,default
    depends_on:
      configurator:
        condition: service_completed_successfully

  queue-long:
    <<: *app
    command: bench worker --queue long,default,short
    depends_on:
      configurator:
        condition: service_completed_successfully

  scheduler:
    <<: *app
    command: bench schedule
    depends_on:
      configurator:
        condition: service_completed_successfully

  db:
    image: mariadb:10.6
    restart: unless-stopped
    command:
      - --character-set-server=utf8mb4
      - --collation-server=utf8mb4_unicode_ci
      - --skip-character-set-client-handshake
    environment:
      MYSQL_ROOT_PASSWORD: ${DB_PASSWORD:?set DB_PASSWORD in .env}
    healthcheck:
      test: mysqladmin ping -h localhost --password=$$MYSQL_ROOT_PASSWORD
      interval: 2s
      retries: 30
    volumes:
      - db-data:/var/lib/mysql

  redis-cache:
    image: redis:6.2-alpine
    restart: unless-stopped

  redis-queue:
    image: redis:6.2-alpine
    restart: unless-stopped
    volumes:
      - redis-queue-data:/data

volumes:
  sites:
  db-data:
  redis-queue-data:
```

What to notice:

- **Every Frappe process is present**: web, Socket.IO, two workers covering all three queues, and the scheduler. Leave one out and that part of the system silently stops — no `long` worker means long jobs queue forever; no scheduler means no scheduled jobs or email.
- **Only `frontend` publishes a port.** The database, Redis and Gunicorn are reachable only inside the Compose network.
- **All app containers share the `sites` volume** (site config and uploaded files; the built assets in `sites/assets` come from each container's image). Do not bind-mount an empty host directory over `sites` or `apps`: it would hide what the image contains.
- **MariaDB is started with utf8mb4**, which Frappe requires.
- **The queue Redis must never evict keys.** If you set `maxmemory` on Redis, use an eviction policy such as `allkeys-lru` only on `redis-cache`. Evicting from `redis-queue` deletes queued jobs.
- **No password appears in the file.** `${DB_PASSWORD:?...}` makes Compose refuse to start if `.env` does not define it.
- The `multi-queue` form of `bench worker --queue a,b` and the `--mariadb-user-host-login-scope` option below are v15. For v14, use the `version-14` branch of `frappe_docker` and its compose files.

### Start and create the site

```bash
docker compose up -d
docker compose ps        # configurator should show "exited (0)", everything else "running"

# One-off: create the site and install the apps
docker compose exec backend bench new-site erp.example.com \
  --mariadb-user-host-login-scope='%' \
  --db-root-password "<value of DB_PASSWORD from .env>" \
  --admin-password "<choose one>" \
  --install-app erpnext \
  --install-app my_custom_app
```

The site name must match the host name users will type, because `FRAPPE_SITE_NAME_HEADER: $$host` selects the site from the request's `Host` header. Put a TLS-terminating reverse proxy (or the Traefik/Let's Encrypt override from `frappe_docker`) in front of port 8080.

### Deploying a new version

```bash
# after building and pushing myorg/my-frappe-app:1.1.0 and updating the tag in compose.yaml
docker compose exec backend bench --site all backup
docker compose pull
docker compose up -d
docker compose exec backend bench --site all migrate
```

`migrate` is not optional: new code against an un-migrated database is the most common cause of errors after a container deploy.

### Dev Container for local development

Dev Containers give every developer the same environment without installing the stack locally.

```bash
# One-time setup
git clone https://github.com/frappe/frappe_docker.git
cd frappe_docker
cp -R devcontainer-example .devcontainer
cp -R development/vscode-example development/.vscode
code .
# Ctrl+Shift+P → "Dev Containers: Reopen in Container"
```

**Inside the container** (development only — these are throwaway passwords):

```bash
bench init --skip-redis-config-generation --frappe-branch version-15 frappe-bench
cd frappe-bench

bench set-config -g db_host mariadb
bench set-config -g redis_cache redis://redis-cache:6379
bench set-config -g redis_queue redis://redis-queue:6379
bench set-config -g redis_socketio redis://redis-queue:6379

bench new-site \
  --db-root-password 123 \
  --admin-password admin \
  --mariadb-user-host-login-scope=% \
  development.localhost

bench start
# Access at http://development.localhost:8000
```

---

## 28.5 Backup and Restore

### Backup script (bench on the host)

```bash
#!/bin/bash
# backup.sh
set -euo pipefail

BENCH_DIR="/home/frappe/frappe-bench"
BACKUP_DIR="/home/frappe/backups"
SITE_NAME="site1.local"
RETENTION_DAYS=30

mkdir -p "$BACKUP_DIR"
cd "$BENCH_DIR"

# Database + public and private files. The database dump is already gzipped.
bench --site "$SITE_NAME" backup --with-files --backup-path "$BACKUP_DIR"

# Remove backup files (not directories) older than the retention period
find "$BACKUP_DIR" -type f -mtime +"$RETENTION_DAYS" -delete

# Copy offsite
if command -v aws &> /dev/null; then
    aws s3 sync "$BACKUP_DIR" "s3://my-frappe-backups/$SITE_NAME/"
fi

echo "Backup completed: $(date +%Y%m%d_%H%M%S)"
```

The backup includes a copy of `site_config.json` (the `*-site_config_backup.json` file). It contains the encryption key and the database password: protect the backup location accordingly.

With Docker, run the same command inside the `backend` container; the files land in the `sites` volume under `<site>/private/backups`:

```bash
docker compose exec backend bench --site all backup --with-files
```

### Scheduling

Edit the frappe user's crontab with `crontab -e` and add a line. (Piping a single line into `crontab -` would replace the whole crontab, including the entries bench may have installed.)

```bash
# Daily backup at 2 AM
0 2 * * * /home/frappe/backup.sh >> /home/frappe/backup.log 2>&1
```

### Restore

The database server must be **running** to restore — do not stop the stack first.

```bash
bench --site site1.local restore /path/to/database.sql.gz \
  --with-public-files /path/to/files.tar \
  --with-private-files /path/to/private-files.tar

bench --site site1.local migrate
```

If you restored onto a different site or server, set the original `encryption_key` (§28.3) before users log in.

### Practice

1. **Back up before** `bench migrate`, `bench update`, or any deploy
2. **Test restores** on a staging server on a schedule — a backup you have never restored is not a backup
3. **Store copies offsite**
4. **Encrypt backups** before they leave the server

---

## 28.6 Monitoring and Logs

### Is it up?

```bash
# Returns {"message":"pong"} when the web process and the site are reachable
curl -fsS -H "Host: erp.example.com" http://localhost:8000/api/method/ping
```

Point your uptime monitor at `https://erp.example.com/api/method/ping`. In Docker you can use the same request as a container health check.

### Are background jobs running?

```bash
bench doctor                    # scheduler status and workers per queue
sudo supervisorctl status       # bench production setup
docker compose ps               # Docker
```

In the desk, the **RQ Job** and **RQ Worker** lists show queued, running and failed jobs, and **Scheduled Job Log** shows what the scheduler ran.

### Where the logs are

| What | Where |
|------|-------|
| Unhandled exceptions, with traceback and user | **Error Log** DocType in the desk |
| Web, worker and scheduler process output | `logs/` in the bench directory (bench setup), or `docker compose logs <service>` |
| Per-site application log | `sites/<site>/logs/` |
| nginx access and error logs | `/var/log/nginx/` |

For Docker, limit the size of container logs so they cannot fill the disk:

```yaml
# add to the x-app block in compose.yaml
  logging:
    driver: json-file
    options:
      max-size: "10m"
      max-file: "3"
```

---

## 28.7 Caching Expensive Results

Chapter 16 covers performance in depth. One pattern belongs here because it depends on Redis being deployed correctly: caching the result of an expensive function across all web workers.

```python
import frappe
from frappe.utils.caching import redis_cache

@redis_cache(ttl=1800)   # seconds
def get_sales_summary(customer):
    """Cached in Redis for 30 minutes, shared by all worker processes."""
    return frappe.get_all(
        "Sales Order",
        filters={"customer": customer, "docstatus": 1},
        fields=["count(name) as orders", "sum(grand_total) as total"],
    )[0]
```

If you need manual control, use the wrapper's own methods, which serialise values and prefix keys with the site name:

```python
key = f"sales_summary::{customer}"
summary = frappe.cache().get_value(key, expires=True)
if summary is None:
    summary = compute_summary(customer)
    frappe.cache().set_value(key, summary, expires_in_sec=1800)
```

Two things to keep in mind:

- Build cache keys from the actual argument values. Python's built-in `hash()` gives different results in different processes, so a key based on it is never shared between workers.
- The cached function above uses `frappe.get_all`, which ignores permissions. Cache it only for callers who are allowed to see the result, or include the user in the key (`@redis_cache(ttl=1800, user=True)`).

---

## 28.8 CI/CD

### Running your app's tests in CI

Tests need a real bench: MariaDB, Redis, Frappe, your app and a site. `bench new-app` (v15) generates a GitHub Actions workflow in `.github/workflows/ci.yml` that does this; use it as the starting point. Its steps are:

```yaml
# .github/workflows/ci.yml (outline)
name: CI
on:
  pull_request:
  push:
    branches: [main]

jobs:
  tests:
    runs-on: ubuntu-latest
    services:
      redis-cache:
        image: redis:alpine
        ports: ["13000:6379"]
      redis-queue:
        image: redis:alpine
        ports: ["11000:6379"]
      mariadb:
        image: mariadb:10.6
        env:
          MYSQL_ROOT_PASSWORD: root
        ports: ["3306:3306"]
        options: --health-cmd="mysqladmin ping" --health-interval=5s --health-timeout=2s --health-retries=5

    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.11"
      - uses: actions/setup-node@v4
        with:
          node-version: 18

      - name: Install bench and create a bench
        run: |
          sudo apt-get update && sudo apt-get install -y mariadb-client
          printf '[client]\nskip-ssl\n' > ~/.my.cnf   # newer clients insist on TLS, the service has none
          pip install frappe-bench
          bench init --skip-redis-config-generation --skip-assets --frappe-branch version-15 ~/frappe-bench
          mysql --host 127.0.0.1 --port 3306 -u root -proot -e "SET GLOBAL character_set_server = 'utf8mb4'"
          mysql --host 127.0.0.1 --port 3306 -u root -proot -e "SET GLOBAL collation_server = 'utf8mb4_unicode_ci'"

      - name: Install the app and create a test site
        working-directory: /home/runner/frappe-bench
        run: |
          bench get-app my_custom_app $GITHUB_WORKSPACE
          bench setup requirements --dev
          bench new-site --db-root-password root --admin-password admin test_site
          bench --site test_site install-app my_custom_app
          bench build

      - name: Run tests
        working-directory: /home/runner/frappe-bench
        run: |
          bench --site test_site set-config allow_tests true
          bench --site test_site run-tests --app my_custom_app
```

The password `root` here belongs to a database that exists for the duration of one CI job; it is not a secret. Anything that is — registry tokens, SSH keys — goes in the repository's encrypted secrets.

### Building and deploying

A deploy job that runs only on `main`, after the tests pass:

1. Build the image as in §28.4 and tag it with the commit SHA or release version
2. Push it to the registry
3. On the server: update the tag, `docker compose pull`, `docker compose up -d`, then `docker compose exec -T backend bench --site all migrate`

Take a backup before step 3, and keep the previous image tag so you can roll the code back. A database that has been migrated forward cannot be "un-migrated": rolling back past a schema change means restoring the backup.

---

## 28.9 Common Issues and Fixes

### `bench start` fails — port already in use

```bash
# Error: TCP listening socket on 127.0.0.1:11000 is already in use
sudo lsof -i :11000
sudo lsof -i :13000
```

Usually another bench or a previous `bench start` is still running. Stop that one (or kill the listed PIDs if it is a leftover) and start again.

### Missing Node module error during build

```bash
bench setup requirements --node
```

### "Encryption key is invalid!" after a restore

The site is using a different key than the one the data was encrypted with. Set the original key (§28.3):

```bash
bench --site your-site set-config encryption_key "<original value>"
bench restart
```

### A change in code is not visible

In production nothing reloads by itself. Python changes need `bench restart`; JS/CSS changes need `bench build` (Chapter 23); DocType changes need `bench migrate`.

### An error that looks like a Frappe bug

Update to the latest patch release of your version branch first. Do not edit files under `apps/frappe` or `apps/erpnext` on a server: the change is lost on the next update and makes that update fail.

---

## 28.10 Exposing a Local Site with ngrok (Development)

ngrok tunnels external traffic to your local Frappe instance — useful for testing webhooks and payment gateway callbacks.

```bash
cd frappe-bench/
bench pip install pyngrok

# Store authtoken (from https://dashboard.ngrok.com/authtokens)
bench --site mysite set-config ngrok_authtoken YOUR_TOKEN
bench --site mysite set-config -p http_port 8000

# Start bench first
bench start

# In another terminal, start the tunnel
bench --site mysite ngrok --bind-tls
```

Or run ngrok directly:

```bash
ngrok http 8000
```

Because Frappe selects the site by host name, tell the site about the public URL:

```bash
bench --site mysite set-config host_name "https://<your-subdomain>.ngrok.io"
```

The free plan gives a new random subdomain on each start.

---

## 28.11 Webhooks

A Frappe **Webhook** is an *outgoing* HTTP request: when a document event happens in your site, Frappe calls a URL on another system. (To let another system call *you*, write a whitelisted method — Chapter 26.)

### Creating a Webhook

Open the **Webhook** list → New and set:

- DocType
- Document Event (after insert, on update, on submit, …)
- Request URL (the external endpoint)
- Request Method
- Webhook Data: the fields to send, or a JSON template

### Example payload

```json
{
    "doctype": "Sales Order",
    "name": "SO-2024-00001",
    "customer": "CUST-001",
    "grand_total": 5000
}
```

### Verifying the signature (on the receiving system)

If you enable **Webhook Security** and set a secret, Frappe adds the header `X-Frappe-Webhook-Signature`. Its value is the **base64-encoded** HMAC-SHA256 of the request body, keyed with the secret:

```python
import base64
import hashlib
import hmac

def verify_webhook(raw_body: bytes, signature_header: str, secret: str) -> bool:
    expected = base64.b64encode(
        hmac.new(secret.encode("utf8"), raw_body, hashlib.sha256).digest()
    ).decode()
    return hmac.compare_digest(expected, signature_header)
```

Compute it over the raw bytes received, before any JSON parsing.

---

## Best Practices Summary

- **Separate concerns**: `developer_mode` off, production process manager on, tracebacks off
- **Expose only the web ports**; keep the database and Redis private
- **No secrets in images, compose files or repositories** — use `.env`/secret stores
- **Treat the encryption key as part of every backup**
- **Run every Frappe process**: web, Socket.IO, workers for all queues, scheduler
- **Migrate on every deploy**, after a backup
- **Rehearse restores**

---

## Exercises

Try each exercise yourself first, then compare with the [solutions](SOLUTIONS.md).

**Exercise 28.1 — Move a site.**
Starting state: site A with at least one Email Account (or any document with a `Password` field) and one private file; an empty site B on another bench or in Docker.
Acceptance criteria:
- B contains A's documents and the private file opens.
- The stored password on B decrypts (the email account or integration works, or `get_password()` returns the value).
- B's `site_config.json` still has B's own `db_name` and `db_password`.

**Exercise 28.2 — Find the missing process.**
Starting state: the Compose file from §28.4 with one of `scheduler`, `queue-long` or `websocket` removed by someone else (have a colleague pick).
Acceptance criteria:
- Without reading the Compose file, you identify which process is missing from observable symptoms and the tools in §28.6.
- You write down the symptom, the check that confirmed it, and restore the service.

**Exercise 28.3 — A deploy that includes a schema change.**
Starting state: version 1.0.0 of your image running with data; version 1.1.0 adds a mandatory field to a DocType and a patch that fills it.
Acceptance criteria:
- After the deploy, existing documents have the new field filled and the site serves requests without errors.
- You can show the backup taken before the deploy and describe, step by step, how you would return to 1.0.0.

---

**Next Chapter**: ERPNext Customization — custom fields, property setters, fixtures and overrides.
