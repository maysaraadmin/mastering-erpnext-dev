# Chapter 44: Exercise Solutions

Try each [exercise](README.md) first.

## Exercise 1: Start the Evaluation Setup

```bash
cd frappe_docker
docker compose -f pwd.yml up -d
docker compose -f pwd.yml logs -f create-site      # wait until it has finished
docker compose -f pwd.yml ps
```

Log in at `http://localhost:8080` as `Administrator`. The password is in the `create-site` command in `pwd.yml`.

**Which container stops scheduled jobs only?** The `scheduler`:

```bash
docker compose -f pwd.yml stop scheduler
```

The site keeps working, and jobs started by users still run, because the two queue containers process them. Stopping a queue container would stop user jobs as well.

`configurator` and `create-site` are not in the list of running containers. They do one task and exit, so `Exited (0)` is correct for them.

`docker compose -f pwd.yml down` removes the containers. Add `-v` only if you also want to delete the database and all files.

## Exercise 2: An Image with Your App

```bash
cat > apps.json <<'JSON'
[
  {"url": "https://github.com/frappe/erpnext", "branch": "version-15"},
  {"url": "https://github.com/<you>/<your_app>", "branch": "main"}
]
JSON

export APPS_JSON_BASE64=$(base64 -w 0 apps.json)
docker build \
    --build-arg=FRAPPE_PATH=https://github.com/frappe/frappe \
    --build-arg=FRAPPE_BRANCH=version-15 \
    --build-arg=APPS_JSON_BASE64=$APPS_JSON_BASE64 \
    --tag=custom:15 \
    --file=images/layered/Containerfile .
```

Set the image in `custom.env`:

```ini
CUSTOM_IMAGE=custom
CUSTOM_TAG=15
PULL_POLICY=missing
```

Render the file again, restart and install the app on the site:

```bash
docker compose --env-file custom.env \
    -f compose.yaml \
    -f overrides/compose.mariadb.yaml \
    -f overrides/compose.redis.yaml \
    -f overrides/compose.noproxy.yaml \
    config > compose.custom.yaml

docker compose -p frappe -f compose.custom.yaml up -d
docker compose -p frappe exec backend bench --site <site> install-app <your_app>
docker compose -p frappe exec backend bench --site <site> list-apps
```

| Symptom | Cause |
|---|---|
| The app is not found by `install-app` | The old image is still running. Compare `docker compose -p frappe images` with your tag |
| The build uses an old version of your app | Docker cached the step. Build with `--no-cache`, or better, put a new tag into `apps.json` for each release |
| "not a valid Frappe app" | `hooks.py`, `modules.txt` or `patches.txt` is missing |

"In the image" and "installed on the site" are two different things. A new image does not install anything on existing sites.

## Exercise 3: Two Application Servers

One possible design:

| Part | Where it lives | If application server 1 is lost |
|---|---|---|
| nginx, gunicorn, socketio, workers | On both application servers, behind a load balancer | Server 2 continues alone. A job that was running on server 1 is interrupted |
| Scheduler | One instance; the orchestrator starts it again on server 2 | Scheduled jobs pause for a few minutes |
| Database | Managed MariaDB with a standby and point-in-time recovery | Not affected |
| Redis (queue) | Managed Redis with a replica, persistence on, no eviction | Not affected: waiting jobs are kept |
| Redis (cache) | A small separate instance | Not affected. Its content may be lost at any time |
| `sites` volume | A shared, replicated file service (NFS or the provider's equivalent), mounted by both servers | Not affected: the files are not on the application server |
| Backups | Object storage in another region, daily, with a tested restore | Not affected |

**Loss of the other parts:** the database and Redis fail over to their replicas, and the file service is replicated by its provider. That is why no *single* failure loses files or queued jobs.

Common mistakes in this exercise:

- The `sites` folder is on the local disk of each server. Half of the uploaded files then seem to be missing, depending on which server answers.
- Redis runs on application server 1. The loss of that server is then also the loss of all queued jobs.
- Replication is treated as a backup. An accidental `DELETE` is replicated within a second.
