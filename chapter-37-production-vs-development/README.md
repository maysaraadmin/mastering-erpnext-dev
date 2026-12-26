# Chapter 37: Production vs Development

## Learning Objectives

By the end of this chapter you will be able to:

- Say exactly what `developer_mode` changes, and what it does not
- Tell a development bench (`bench start`) from a production bench (supervisor + nginx)
- Set up a production bench with the supported `bench` commands
- Deploy a code change to a production site safely

Commands in this chapter were checked against Frappe `version-15` and the current `bench` CLI.

## 37.1 What `developer_mode` really does

`developer_mode` is a key in `site_config.json` (or `common_site_config.json`). It is not a separate "mode" of the server: caching, permissions, CSRF protection, background workers and the database all behave the same with it on or off.

What it changes:

- **Standard DocTypes become editable.** With `developer_mode` off, only custom DocTypes can be created or edited from the UI. With it on, you can edit standard (non-custom) DocTypes, and every save writes the DocType's JSON and boilerplate controller files into the app's module folder so they can be committed.
- **Other standard records are exported to files too:** standard Reports, Pages, Workspaces, Dashboards, Number Cards and similar records are written into the app when saved.
- **Form metadata is not cached**, so DocType changes show up without clearing the cache.
- **Assets are built unminified**, which makes `bench build` faster and the JavaScript readable.
- **Database programming errors print a stack trace** to the console.

Turn it on only on the bench where you write app code:

```bash
bench --site mysite.localhost set-config developer_mode 1
bench --site mysite.localhost clear-cache
```

Turn it off on production:

```bash
bench --site erp.example.com set-config developer_mode 0
```

Leaving it on in production is not a security hole by itself, but it lets a System Manager change standard DocTypes on the server, and those changes are lost or cause conflicts at the next update.

## 37.2 Development bench vs production bench

| | Development | Production |
|---|---|---|
| Started by | `bench start` (reads `Procfile`) | supervisor (or systemd) |
| Web server | Werkzeug development server on port 8000, auto-reload | gunicorn workers behind nginx |
| Static files | served by the development server | served by nginx from `sites/assets` |
| Redis, workers, scheduler, socketio | started by `bench start` | separate supervised processes |
| Logs | the terminal, plus `logs/` in the bench | `logs/web.log`, `logs/web.error.log`, `logs/worker.log`, `logs/schedule.log` in the bench |
| Restart after code change | automatic | `bench restart` |

The application code is the same in both. The difference is who runs the processes.

## 37.3 Setting up production

On a server where `bench init`, `bench new-site` and `bench install-app` have already been done (see Chapter 31):

```bash
# Run as the bench user; <user> is that same Linux user
sudo bench setup production <user>
```

This installs and configures supervisor and nginx (and fail2ban), generates their config files for this bench, and starts the processes.

Serve sites by host name and add TLS:

```bash
bench config dns_multitenant on
bench setup nginx
sudo service nginx reload

sudo bench setup lets-encrypt erp.example.com
```

Make sure background jobs run:

```bash
bench --site erp.example.com enable-scheduler
bench doctor
```

Schedule backups (adds a cron job that backs up all sites):

```bash
bench setup backups
```

Tuning lives in `sites/common_site_config.json`. The two keys you will touch first are `gunicorn_workers` (web workers) and `background_workers`. After changing them, regenerate and reload:

```bash
bench config set-common-config -c gunicorn_workers 5
bench setup supervisor
sudo supervisorctl reread
sudo supervisorctl update
```

## 37.4 Deploying a change

Develop and commit on your development bench. On the production server:

```bash
# 1. Back up first, including files
bench --site erp.example.com backup --with-files

# 2. Stop users and the scheduler touching the site
bench --site erp.example.com set-maintenance-mode on

# 3. Pull code, install requirements, build assets, run migrations
bench update --pull --requirements --build --patch

# 4. Open the site again
bench --site erp.example.com set-maintenance-mode off
bench restart
```

`bench update` with no flags does all of the above steps (pull, requirements, build, patch) and takes its own backup; the explicit flags are shown so you can see what happens.

If the migration fails, fix the cause and run `bench --site erp.example.com migrate` again. If you must go back, check out the previous commit of your app and restore the backup from step 1:

```bash
bench --site erp.example.com restore /path/to/backup.sql.gz \
    --with-public-files /path/to/files.tar \
    --with-private-files /path/to/private-files.tar
```

## 37.5 Production checklist

- [ ] `developer_mode` is 0 and the site is served by nginx, not `bench start`
- [ ] TLS is set up and the site name matches the DNS name
- [ ] Scheduler is enabled and `bench doctor` shows workers online
- [ ] Automatic backups run, and a restore has been tested on another machine
- [ ] The Administrator password and the database root password are not defaults
- [ ] Server Scripts are disabled unless you need them (`server_script_enabled` in `common_site_config.json`)
- [ ] You know where the logs are (`logs/` in the bench, and the Error Log list in Desk)

## Exercises

Try each exercise yourself first, then compare with the [solutions](SOLUTIONS.md).

1. **Starting state:** a development bench with one site and `developer_mode` off. **Task:** try to add a field to a standard DocType of your own app from the UI, then turn `developer_mode` on and repeat. **Done when:** you can explain the error in the first attempt and show the changed JSON file in `git status` after the second.
2. **Starting state:** a fresh Ubuntu VM with a working bench and site. **Task:** convert it to production. **Done when:** `sudo supervisorctl status` lists the web, worker and schedule processes as RUNNING and the site answers on port 80 without `bench start`.
3. **Starting state:** the production bench from exercise 2 and a small change committed in your app. **Task:** deploy the change using the steps in 37.4. **Done when:** the change is live, a backup taken before the deploy exists in `sites/<site>/private/backups/`, and maintenance mode is off.
