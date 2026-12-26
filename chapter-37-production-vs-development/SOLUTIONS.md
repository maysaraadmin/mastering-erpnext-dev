# Chapter 37: Exercise Solutions

Try each [exercise](README.md) first.

## Exercise 1: What Developer Mode Changes

With `developer_mode` off, open a standard DocType of your app, add a field and save. Frappe refuses, because a standard DocType can only be edited in developer mode.

**Why:** the definition of a standard DocType lives in a JSON file inside the app. Without developer mode Frappe does not write that file. A change made only in the database would be lost at the next `bench migrate`, which reads the file again.

```bash
bench set-config -g developer_mode 1
bench --site <site> clear-cache
# restart `bench start`, add the field again and save
git -C apps/<app> status --short       # M <app>/<module>/doctype/<name>/<name>.json
```

On a production site the right tools are **Customize Form** and Custom Fields, or a new release of the app.

## Exercise 2: Convert to Production

```bash
cd ~/frappe-bench
bench set-config -g developer_mode 0
sudo env "PATH=$PATH" bench setup production <user>
sudo supervisorctl status
curl -s -H "Host: <site>" http://localhost/api/method/ping      # {"message":"pong"}
```

If a process shows `FATAL` or `BACKOFF`, read its log in the `logs/` folder. A `bench start` that is still running is the most common reason, because it occupies the same ports.

## Exercise 3: Deploy a Change

```bash
# 1. Back up first
bench --site <site> backup --with-files
ls -1t sites/<site>/private/backups | head -4

# 2. Maintenance mode on
bench --site <site> set-maintenance-mode on

# 3. Fetch the code, install requirements, build, migrate
bench update --pull --requirements --build --patch

# 4. Maintenance mode off
bench --site <site> set-maintenance-mode off
bench restart
```

Check the three criteria:

```bash
git -C apps/<app> log -1 --oneline                               # your commit
ls -l sites/<site>/private/backups | tail -4                     # files older than the deploy
grep maintenance_mode sites/<site>/site_config.json              # 0, or no line
```

`bench update --pull` needs a clean working copy. If it stops because of local changes in `apps/`, somebody has edited code on the server. Find out why before you throw the change away.
