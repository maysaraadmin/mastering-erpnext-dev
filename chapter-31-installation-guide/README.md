# Chapter 31: Installation Guide

## Learning Objectives

By the end of this chapter you will be able to:

- Install a Frappe v15 development bench on Ubuntu, on Windows through WSL2, or in a dev container on any platform
- Create a site, install ERPNext and your own app
- Turn a bench into a production setup with nginx, supervisor and TLS
- Recognise and fix the most common installation errors

There is one path per platform. Chapter 2 gives the short version for getting started; Chapter 44 covers container-based production deployment.

## 31.1 Versions

This book targets Frappe and ERPNext v15 (the `version-15` branches). Always use the same branch for every app on a bench.

| Component | v14 | v15 |
| --- | --- | --- |
| Python | 3.10 | 3.10 or newer at release; the current `version-15` branch requires 3.11 or newer |
| Node.js | 16 | 18 or newer |
| MariaDB | 10.6 | 10.6 or newer (10.6 to 10.8 are the tested range) |
| Redis | 6 or newer | 6 or newer |
| wkhtmltopdf | 0.12.6 with patched Qt | 0.12.6 with patched Qt |

The authoritative values are `requires-python` in `apps/frappe/pyproject.toml` and `engines.node` in `apps/frappe/package.json` on the branch you install. Check them if an install fails on a version error.

Which platform path to use:

| Your machine | Use |
| --- | --- |
| Ubuntu 22.04 (desktop, VM or server) | 31.2 |
| Windows 10/11 | 31.3 (WSL2, then 31.2), or 31.4 |
| macOS, or any machine where you prefer not to install services locally | 31.4 (dev container) |

## 31.2 Ubuntu 22.04

Run these as a normal user with `sudo` rights, not as `root`.

### System packages

```bash
sudo apt update && sudo apt upgrade -y

sudo apt install -y git curl cron build-essential pkg-config \
    python3.11 python3.11-dev python3.11-venv pipx \
    mariadb-server mariadb-client redis-server \
    xvfb libfontconfig fontconfig xfonts-75dpi xfonts-base
```

### wkhtmltopdf with patched Qt

The `wkhtmltopdf` package in Ubuntu's repository is built without the patched Qt and produces PDFs without headers and footers. Install the upstream build instead:

```bash
wget https://github.com/wkhtmltopdf/packaging/releases/download/0.12.6.1-3/wkhtmltox_0.12.6.1-3.jammy_amd64.deb
sudo apt install -y ./wkhtmltox_0.12.6.1-3.jammy_amd64.deb
wkhtmltopdf --version   # must say "with patched qt"
```

### MariaDB

Set a root password and remove the test database. On a server, also disallow remote root login:

```bash
sudo mariadb-secure-installation
```

Frappe needs `utf8mb4`. Create `/etc/mysql/mariadb.conf.d/99-frappe.cnf` with:

```ini
[mysqld]
character-set-client-handshake = FALSE
character-set-server = utf8mb4
collation-server = utf8mb4_unicode_ci

[mysql]
default-character-set = utf8mb4
```

Then restart MariaDB:

```bash
sudo systemctl restart mariadb
```

### Node.js 18 and yarn

```bash
curl -o- https://raw.githubusercontent.com/nvm-sh/nvm/v0.39.7/install.sh | bash
source ~/.bashrc
nvm install 18
npm install -g yarn
```

Do not also install `nodejs` or `npm` from apt; two Node installations on one machine cause confusing build errors.

### Bench

Install the `bench` command with pipx. (`sudo pip3 install frappe-bench` fails on current Ubuntu releases because the system Python is externally managed.)

```bash
pipx ensurepath
source ~/.bashrc
pipx install frappe-bench
bench --version
```

### Create the bench, a site and install ERPNext

```bash
bench init --frappe-branch version-15 --python python3.11 frappe-bench
cd frappe-bench

bench new-site mysite.localhost
bench get-app --branch version-15 erpnext
bench --site mysite.localhost install-app erpnext

bench use mysite.localhost
bench start
```

`bench new-site` asks for the MariaDB root password and for a new Administrator password. Open `http://mysite.localhost:8000` and log in as `Administrator`. Names ending in `.localhost` resolve to your own machine in current browsers; for any other name run `bench --site <site> add-to-hosts`.

For app development, also turn on developer mode (Chapter 37 explains what it does):

```bash
bench --site mysite.localhost set-config developer_mode 1
```

## 31.3 Windows: WSL2

Frappe does not run natively on Windows. Install Ubuntu inside WSL2 and follow 31.2 inside it.

In PowerShell as Administrator:

```powershell
wsl --install -d Ubuntu-22.04
```

Restart if asked, then open the Ubuntu terminal, create your Linux user, and follow section 31.2 from the top. Notes for WSL2:

- Keep the bench inside the Linux file system (for example `~/frappe-bench`), not under `/mnt/c/`. File access across the Windows boundary is slow enough to make `bench build` and the file watcher unusable.
- Edit code with VS Code and its WSL extension: run `code .` from the bench folder in the Ubuntu terminal.
- If services did not start automatically, start them with `sudo service mariadb start` and `sudo service redis-server start`.
- The site is reachable from Windows at `http://mysite.localhost:8000`.

## 31.4 Any platform: dev container

This path needs only Docker and VS Code. MariaDB and Redis run in containers, and the bench lives in a container with the right Python and Node versions already installed. `frappe_docker` is vendored in this repository under `frappe_docker/`; its `docs/05-development/01-development.md` is the full reference.

```bash
cd frappe_docker
cp -R devcontainer-example .devcontainer
cp -R development/vscode-example development/.vscode
code .
```

In VS Code, install the **Dev Containers** extension and run *Dev Containers: Reopen in Container* from the Command Palette. Then, in a terminal inside the container (as user `frappe`):

```bash
cd development
bench init --skip-redis-config-generation --frappe-branch version-15 frappe-bench
cd frappe-bench

# use the database and Redis containers instead of localhost
bench set-config -g db_host mariadb
bench set-config -g redis_cache redis://redis-cache:6379
bench set-config -g redis_queue redis://redis-queue:6379
bench set-config -g redis_socketio redis://redis-queue:6379

bench new-site --mariadb-user-host-login-scope=% development.localhost
bench get-app --branch version-15 erpnext
bench --site development.localhost install-app erpnext
bench --site development.localhost set-config developer_mode 1
bench use development.localhost
bench start
```

The MariaDB root password of the dev container is `123`. Open `http://development.localhost:8000`.

Everything under `frappe_docker/development/` is mounted from your machine and survives container rebuilds; it is ignored by `frappe_docker`'s own Git repository, so your apps keep their own repositories under `development/frappe-bench/apps/`.

If `bench init` picks a Python or Node version that does not match section 31.1, select one first with `nvm use <version>` and `PYENV_VERSION=<version>`, as described in the development document.

## 31.5 Your own app

```bash
bench new-app my_app
bench --site mysite.localhost install-app my_app
```

`bench new-app` asks for a title, publisher and licence, and offers to create a GitHub Actions workflow that runs your tests (Chapter 43). The app is a normal Git repository in `apps/my_app`.

To install an existing app from Git:

```bash
bench get-app --branch main https://github.com/your-org/my_app
bench --site mysite.localhost install-app my_app
```

## 31.6 Production setup

A production bench runs under supervisor behind nginx instead of `bench start`. On a server prepared as in 31.2, with the site created under its real DNS name:

```bash
cd ~/frappe-bench
bench --site erp.example.com set-config developer_mode 0
bench --site erp.example.com enable-scheduler

sudo bench setup production $USER

bench config dns_multitenant on
bench setup nginx
sudo service nginx reload

sudo bench setup lets-encrypt erp.example.com
```

`bench setup production` installs and configures nginx and supervisor for this bench and starts all processes. `bench setup lets-encrypt` obtains a certificate and schedules its renewal. Chapter 37 covers the deployment routine, backups and the production checklist.

If `sudo bench` reports "command not found", pipx installed `bench` in your user's path only. Run it with the full path: `sudo $(which bench) setup production $USER`.

## 31.7 Common errors

| Symptom | Cause and fix |
| --- | --- |
| `error: externally-managed-environment` when installing bench | Installing with system `pip`. Use `pipx install frappe-bench`. |
| `bench init` fails with a Python version error | The Python found does not satisfy the branch. Pass `--python python3.11` (or the version the branch requires). |
| `bench init` or `bench build` fails with a Node or yarn error | Wrong Node version or yarn missing. `node --version` must match 31.1; run `npm install -g yarn`. |
| `bench new-site` fails with "Access denied for user 'root'" | Wrong MariaDB root password, or root can only log in through the unix socket. Set a root password with `sudo mariadb-secure-installation`. |
| Browser shows "site does not exist" or the wrong site | No default site. `bench use <site>`, or open the site by its exact name. |
| Blank page or missing styles after pulling new code | Assets are stale. `bench build`, then `bench --site <site> clear-cache`. |
| `Cannot find module ...` during build | Node dependencies missing. `bench setup requirements`. |
| `No process manager found` on `bench start` | `honcho` is missing from bench's environment. `pipx inject frappe-bench honcho`. |
| PDFs have no header or footer | Unpatched wkhtmltopdf. Install the build from 31.2. |
| In the dev container: cannot connect to database or Redis | The `bench set-config -g` lines in 31.4 were skipped. |

When a migration or update fails, read the first traceback, fix that cause and run `bench --site <site> migrate` again. Do not reach for `bench update --reset`: it discards local commits in every app.

## 31.8 Everyday commands

| Task | Command |
| --- | --- |
| Start development processes | `bench start` |
| Create a site | `bench new-site <site>` |
| Install an app on a site | `bench --site <site> install-app <app>` |
| List apps on a site | `bench --site <site> list-apps` |
| Apply schema changes and patches | `bench --site <site> migrate` |
| Clear cache | `bench --site <site> clear-cache` |
| Build assets | `bench build` (one app: `bench build --app <app>`) |
| Python console | `bench --site <site> console` |
| Run tests | `bench --site <site> run-tests --app <app>` |
| Back up | `bench --site <site> backup --with-files` |
| Set a site config value | `bench --site <site> set-config <key> <value>` |
| Set a bench-wide config value | `bench set-config -g <key> <value>` |
| Update all apps | `bench update` |
| Remove a site | `bench drop-site <site>` |

## Exercises

Try each exercise yourself first, then compare with the [solutions](SOLUTIONS.md).

1. **Starting state:** a clean Ubuntu 22.04 machine, WSL2 distribution or dev container. **Task:** install a v15 bench with ERPNext. **Done when:** you can log in at port 8000, `bench version` lists `frappe` and `erpnext` both on `version-15`, and `wkhtmltopdf --version` says "with patched qt" (native install only).
2. **Starting state:** the bench from exercise 1. **Task:** create an app with `bench new-app`, install it on your site and add one DocType with developer mode on. **Done when:** the DocType's JSON file appears under `apps/<your_app>/` in `git status`.
3. **Starting state:** a server or VM with the bench from exercise 1 and a DNS name (or a hosts-file entry) pointing at it. **Task:** switch it to production mode. **Done when:** the site answers on port 80 after a reboot without anyone running `bench start`.
