# Chapter 17: The Production Pipeline - Deployment & Monitoring

## 🎯 Learning Objectives

By the end of this chapter, you will be able to:

- **Describe** the processes that make up a production bench and what each one does
- **Set up** production with `bench setup production` and TLS with `bench setup lets-encrypt`
- **Secure** a server in the right order, without locking yourself out
- **Back up and restore** a site with the bench tools, and prove the restore works
- **Deploy** an update with a tested rollback path
- **Monitor** a site with a health endpoint and the standard logs
- **Test** an app in CI before it reaches production

**Files in this chapter**

| File | Purpose |
|------|---------|
| `deployment/production_setup.sh` | Reference script for the supported single-server setup, plus backup and rollback helpers |
| `monitoring/health_check.py` | Health endpoints to copy into your app |
| `ci_cd/github_actions.yml` | CI workflow template for a Frappe app |

## 📚 Chapter Topics

### 17.1 What Runs in Production

In development, `bench start` runs everything in one terminal with the Werkzeug
development server. In production the same roles are separate, supervised processes:

```
Browser
   │  HTTPS
   ▼
nginx ──────────────► static files  (sites/assets, sites/<site>/public/files)
   │
   ├─ /socket.io ───► node socketio (port 9000)      realtime updates
   │
   └─ everything else► gunicorn (127.0.0.1:8000)     Frappe web workers
                           │
        ┌──────────────────┼──────────────────┐
        ▼                  ▼                  ▼
     MariaDB          redis_cache        redis_queue ◄── scheduler (bench schedule)
                                              │
                                              ▼
                                     RQ workers (short / default / long)
```

| Process | Managed by | Role |
|---------|-----------|------|
| nginx | systemd | TLS, static files, reverse proxy, routes each hostname to a site |
| gunicorn | supervisor | Runs the Frappe web application |
| node socketio | supervisor | Pushes realtime events to browsers |
| redis_cache, redis_queue | supervisor | The bench's own Redis instances (not the system Redis) |
| RQ workers | supervisor | Run background jobs from the short, default and long queues |
| scheduler | supervisor | Enqueues scheduled jobs |
| MariaDB | systemd | The database |

The configuration files for nginx, supervisor and Redis are **generated** by bench into
`frappe-bench/config/`. Do not edit them by hand: the next `bench setup nginx` or
`bench setup supervisor` overwrites your change. Change the inputs instead
(`common_site_config.json`, `site_config.json`) and regenerate.

### 17.2 Setting Up Production

Start from a working bench with your site and apps installed (Chapter 2), on a server
used only for this purpose. Do not run production setup on a development machine.

```bash
cd ~/frappe-bench

# Generates the supervisor and nginx configuration, links them into /etc,
# fixes permissions and reloads both services. Needs root.
sudo bench setup production <bench-user>

# Check the result
sudo supervisorctl status
bench doctor
```

`<bench-user>` is the Linux user that owns the bench. If `sudo` cannot find `bench`
(installed with pipx in `~/.local/bin`), run `sudo env "PATH=$PATH" bench setup production <bench-user>`.

If nginx returns 403 for assets, the nginx user cannot traverse the bench user's home
directory. Either `chmod o+x /home/<bench-user>` or add `www-data` to the bench user's
group (`sudo usermod -aG <bench-user> www-data`) and restart nginx.

After any change to `common_site_config.json` that affects processes or ports:

```bash
bench setup supervisor
bench setup nginx
sudo supervisorctl reread && sudo supervisorctl update
sudo service nginx reload
```

`deployment/production_setup.sh install <site>` in this chapter performs the full flow
on a fresh Ubuntu server: packages, MariaDB character set, bench, site, production
setup, backups and firewall.

#### Domains and TLS

```bash
# Serve each site by its hostname instead of by port
bench config dns_multitenant on

# Optional: an additional domain for the site
bench setup add-domain --site <site-name> <your-domain.com>

bench setup nginx
sudo service nginx reload

# Let's Encrypt certificate. Needs certbot installed, DNS pointing at this server,
# and root. nginx stops briefly while the certificate is issued.
sudo bench setup lets-encrypt <site-name>
# for a custom domain: sudo bench setup lets-encrypt <site-name> --custom-domain <your-domain.com>
```

`bench setup lets-encrypt` writes the certificate paths into the site configuration,
regenerates the nginx configuration and sets up renewal. Avoid `certbot --nginx`: it
edits the generated nginx file directly, and the next `bench setup nginx` removes those edits.

### 17.3 Securing the Server

Frappe provides CSRF protection, session handling, permissions and password hashing.
Server hardening is your job. The order of the steps matters, because several of them
can cut off your own access.

**1. SSH keys before disabling passwords.**

```bash
# From your workstation: install your key, then open a NEW session to confirm it works
ssh-copy-id <user>@<server>
ssh <user>@<server>
```

Only after a key login has worked, set `PasswordAuthentication no` and
`PermitRootLogin no` in a file under `/etc/ssh/sshd_config.d/`, then:

```bash
sudo sshd -t                    # validate the configuration first
sudo systemctl reload ssh       # reload, and keep your current session open
```

Test a new login before you close the existing session.

**2. Firewall: allow, then enable.**

```bash
sudo ufw allow 22/tcp     # your SSH port
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw enable
sudo ufw status
```

Enabling the firewall before the SSH rule exists ends your session permanently. No other
port needs to be open: gunicorn, socketio, Redis and MariaDB listen on 127.0.0.1.

**3. Keep secrets in `site_config.json`.** It contains the database password and the
`encryption_key`. It must be readable only by the bench user (`chmod 600`), must never
be committed, and must be part of your backups: without the `encryption_key`, stored
passwords and API secrets in a restored database cannot be decrypted. Do not change the
database password by hand in MariaDB; the site stops as soon as it no longer matches
`site_config.json`.

**4. Application settings** (*System Settings*): enable the password policy, enable
two-factor authentication for privileged users, set a session expiry, and limit
consecutive login attempts. Change the Administrator password from the one used at
installation, and give people their own users instead of sharing Administrator.

**5. Updates.** Enable unattended security updates for the operating system, and plan
regular Frappe/ERPNext updates (17.5). `bench setup production` installs fail2ban.

Do not `chmod -R 755` the bench: that makes private files, backups and
`site_config.json` readable by every user on the server.

### 17.4 Backup and Restore

Use the bench commands. They know where a site's database, files and configuration are.

```bash
# Database + public files + private files + site_config copy
bench --site <site-name> backup --with-files --compress

# All sites, every 6 hours, from the bench user's crontab
bench setup backups
```

Backups are written to `sites/<site-name>/private/backups/`. Each backup run deletes
backup files in that folder that are older than about a day; set `keep_backups_for_hours`
in `site_config.json` to keep them longer on the server.

A backup on the same disk protects against a bad migration, not against losing the
server. Copy every backup elsewhere: `rsync` to another machine, or the built-in
**S3 Backup Settings** / **Google Drive** / **Dropbox Settings** integrations.

**Encryption (v15):** enable *Encrypt Backups* in System Settings. The key is stored as
`backup_encryption_key` in `site_config.json`; keep a copy of it somewhere other than
the backups, or they cannot be restored. Restore with `--encryption-key`.

**Restore:**

```bash
bench --site <site-name> restore /path/to/database.sql.gz \
    --with-public-files /path/to/files.tgz \
    --with-private-files /path/to/private-files.tgz    # .tar if made without --compress
bench --site <site-name> migrate
```

Restoring into a new site on another server also needs the original `encryption_key`
copied into the new `site_config.json`.

**A backup you have not restored is a hope, not a backup.** Schedule a restore test:
restore last night's backup into a staging site, log in, open a few documents with
attachments. That staging site is also where you rehearse updates.

### 17.5 Deploying Updates

`bench update` is the supported way to update. It:

1. puts the sites in maintenance mode and pauses the scheduler,
2. backs up every site,
3. pulls every app,
4. installs Python and Node requirements,
5. runs `migrate` on every site (schema sync and patches, see Chapter 22),
6. builds assets,
7. restarts the processes.

Users see a maintenance page while this runs. A single bench sharing one database
cannot offer zero-downtime deployment for a release that contains schema changes: old
code cannot safely run against the new schema, and the reverse. Plan a short maintenance
window instead of building blue/green machinery around a shared database.

A safe update routine:

```bash
# 1. Rehearse on staging with a copy of production data. Fix what breaks.

# 2. On production, in the maintenance window:
cd ~/frappe-bench
bench update                              # all apps
bench update --apps myapp                 # or: pull only your app

# 3. Verify
bench doctor
bench --site <site-name> list-apps
```

The individual steps exist as flags (`--pull`, `--requirements`, `--build`, `--patch`)
when you need to run them separately. Stay on one major version branch; a major version
upgrade is a project of its own.

**Rollback.** Migrations are not reversible, so rollback means going back to the backup:

1. `bench --site <site-name> set-maintenance-mode on`
2. Check out the previous version of each app that changed (`git -C apps/<app> checkout <previous-tag>`), then `bench setup requirements` and `bench build`.
3. Restore the backup taken at the start of the update (17.4).
4. `bench restart`, then `set-maintenance-mode off`.

Data entered between the update and the rollback is lost, which is why the verification
in step 3 above happens before users are let back in. `deployment/production_setup.sh
rollback` wraps the restore steps.

**Releasing your own app.** Tag what you deploy:

```bash
# on the release branch, with a clean working tree
# bump __version__ in myapp/__init__.py and update the changelog, commit, then:
git tag -a v1.4.0 -m "Release 1.4.0"
git push origin main --tags
```

Merge feature branches into the shared branch; do not rebase branches other people have
pulled. Deploy tags, so "the previous version" in a rollback is unambiguous.

### 17.6 Monitoring

**Health endpoints.** Frappe answers `GET /api/method/ping` with `pong` when a web
worker is alive. `monitoring/health_check.py` adds two endpoints to your app:

- `health_check` (guest): the web worker answers and the database is reachable. It returns no version or system details. Point your load balancer or uptime monitor at it.
- `detailed_health_check` (System Manager only): database round trip, Redis, registered RQ workers, disk, memory and scheduler state.

**Command line.**

```bash
bench doctor                               # scheduler status, workers online
bench --site <site-name> show-pending-jobs # queue lengths
sudo supervisorctl status                  # every process and its uptime
```

**Logs** are in `frappe-bench/logs/`:

| File | Content |
|------|---------|
| `web.error.log` | gunicorn errors and tracebacks |
| `worker.error.log` | background job failures |
| `schedule.error.log` | scheduler errors |
| `node-socketio.error.log` | realtime server |
| `backup.log` | output of the backup cron job |

In the desk, **Error Log** records exceptions with tracebacks, **RQ Job** lists
background jobs and their state, and **Scheduled Job Log** shows scheduler runs.

Alert on a small number of things first: the health endpoint failing, disk above 80%,
the newest backup being older than expected, and a queue that keeps growing.

### 17.7 Continuous Integration

`ci_cd/github_actions.yml` is a workflow template with three jobs:

- **lint:** syntax errors and undefined names in the app.
- **test:** starts MariaDB, creates a bench, installs ERPNext and the app, creates a test site and runs `bench --site test_site run-tests --app <app>`.
- **deploy:** manual (`workflow_dispatch`), gated by a GitHub Environment with required reviewers. It verifies the server's host key and runs `bench update --apps <app>` over SSH.

GitHub runs workflows only from `.github/workflows/`, so copy the file there. This
repository runs a variant of it for the three project apps:
[.github/workflows/ci.yml](../.github/workflows/ci.yml). Two points
worth copying into any pipeline:

- Tests need `allow_tests` set on the site (`bench --site <site> set-config allow_tests true`), and must never run against a production site: test runs create and delete data.
- Never disable SSH host key checking in a deploy job. Store the verified host key as a secret.

### 17.8 Containers and Local Tunnels

#### frappe_docker

The official container setup is [frappe_docker](https://github.com/frappe/frappe_docker).
Use its images and compose files rather than writing a Dockerfile from scratch: a
production Frappe image is not `bench start` in a container (that is the development
server), and the repository already separates the web, worker, scheduler and socketio
services.

Building an image that includes your app:

```bash
# 1. List the apps
cat > apps.json << 'EOF'
[
  {"url": "https://github.com/frappe/erpnext", "branch": "version-15"},
  {"url": "https://github.com/myorg/my-app", "branch": "main"}
]
EOF

# 2. Encode it
export APPS_JSON_BASE64=$(base64 -w 0 apps.json)

# 3. Build
git clone https://github.com/frappe/frappe_docker
cd frappe_docker
docker build \
  --build-arg FRAPPE_BRANCH=version-15 \
  --build-arg APPS_JSON_BASE64=$APPS_JSON_BASE64 \
  --file images/layered/Containerfile \
  --tag myorg/my-frappe-app:1.4.0 \
  .
```

**Do not put an access token in `apps.json`.** Build arguments and the decoded file are
stored in the image, so anyone who can pull the image can read the token. For private
repositories, follow the current frappe_docker documentation, keep the resulting image
in a private registry, and use a short-lived, read-only token that you revoke after the build.

#### Dev containers

```bash
git clone https://github.com/frappe/frappe_docker.git
cd frappe_docker
cp -R devcontainer-example .devcontainer
cp -R development/vscode-example development/.vscode
code .
# Ctrl+Shift+P → "Dev Containers: Reopen in Container"
```

Inside the container:

```bash
bench init --skip-redis-config-generation frappe-bench
cd frappe-bench

# The services are other containers, not localhost
bench set-config -g db_host mariadb
bench set-config -g redis_cache redis://redis-cache:6379
bench set-config -g redis_queue redis://redis-queue:6379
bench set-config -g redis_socketio redis://redis-queue:6379

bench new-site \
  --db-root-password 123 \
  --admin-password admin \
  --mariadb-user-host-login-scope=% \
  mysite.localhost

bench start
```

These passwords are the development defaults of that compose file. Never reuse them
outside a local container.

#### Exposing a local site with ngrok

For testing webhooks from an external service against your development site:

```bash
bench pip install pyngrok
bench --site <site-name> set-config ngrok_authtoken <your-token>
bench --site <site-name> set-config http_port 8000

bench start                               # terminal 1
bench --site <site-name> ngrok --bind-tls # terminal 2, prints the public URL
```

The tunnel makes your development site reachable from the internet. Stop it when you
are done, and do not use it with real customer data.

## 🛠️ Practical Exercises

Try each exercise yourself first, then compare with the [solutions](SOLUTIONS.md).

### Exercise 17.1: Production Environment Setup

Bring a bench into production mode with TLS.

- **Starting state:** a fresh Ubuntu virtual machine you can reach by SSH key, a bench with one site, and a DNS name (or hosts-file entry for the non-TLS part) pointing at it.
- **Acceptance criteria:** `sudo supervisorctl status` shows web, socketio, redis, worker and schedule processes RUNNING; `bench doctor` reports workers online; the site loads over HTTPS with a valid certificate; `curl https://<site>/api/method/ping` returns `pong`; realtime works (a second browser sees a list update without reloading).

### Exercise 17.2: Security Hardening

Harden the server without losing access.

- **Starting state:** the server from 17.1, with password SSH login still enabled.
- **Acceptance criteria:** password login is refused and key login works (tested from a second session before closing the first); `sudo ufw status` shows only your SSH port, 80 and 443; from another machine, ports 8000, 9000, 3306 and the Redis ports are closed; `site_config.json` has mode 600; `detailed_health_check` returns a permission error for a non-System-Manager user.

### Exercise 17.3: Backup and Recovery

Prove that you can restore.

- **Starting state:** the production site with some documents and at least one private attachment; a second, empty site on another bench or server.
- **Acceptance criteria:** a backup taken with `--with-files` is copied off the server; restoring it into the second site (with the `encryption_key` copied) lets you log in, open a document and download the private attachment; you have written down how long the restore took and the steps, in order.

## 🤔 Thought Questions

1. Why can a single bench not do a zero-downtime deployment of a release with schema changes? What would have to be true of every migration to make it possible?
2. Your update failed halfway through `migrate`. What state is the site in, and what are your options?
3. Which is the bigger risk for your site: an attacker, or a failed disk with untested backups? How does your answer change where you spend time?
4. Which four signals would you alert on first, and who gets woken up by each?

## 📖 Further Reading

- [Frappe Framework documentation](https://docs.frappe.io/framework)
- [bench source and documentation](https://github.com/frappe/bench)
- [frappe_docker](https://github.com/frappe/frappe_docker)
- Chapter 22 (patches and migrations), Chapter 28 (DevOps and deployment), Chapter 44 (cloud deployment)

## 🎯 Chapter Summary

- A production bench is nginx, gunicorn, socketio, two Redis instances, RQ workers and the scheduler, with generated configuration.
- `bench setup production`, `bench setup lets-encrypt` and `bench setup backups` are the supported setup route; hand-written equivalents drift and break on the next regeneration.
- Hardening is mostly about order: keys before disabling passwords, allow rules before enabling the firewall.
- Backups count only once a restore has been tested, including files and the `encryption_key`.
- Updates need a maintenance window, a staging rehearsal and a rollback that has been practised.

---

**Next Chapter**: Hooks deep dive.
