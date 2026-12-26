# Chapter 44: Container and Cloud Deployment

## Learning Objectives

By the end of this chapter you will be able to:

- Name the processes a Frappe deployment consists of and what each needs
- Run ERPNext in containers with `frappe_docker`, including your own apps
- Describe what the official Helm chart deploys on Kubernetes and what your cluster must provide
- Judge a cloud architecture for ERPNext: what can scale out, what is shared state

This chapter deliberately contains no hand-written CloudFormation, ARM or Kubernetes manifests. The Frappe project maintains working container images, compose files and a Helm chart; use those, and use your cloud provider's own documentation for the virtual machines, managed database and load balancer around them.

`frappe_docker` is vendored in this repository under `frappe_docker/`; file names below refer to it. The copy in this repository pins ERPNext v16 in `example.env` and `pwd.yml`. To follow the book on v15, set `ERPNEXT_VERSION` to a `v15.*` tag of the `frappe/erpnext` image.

> Architecture diagram: `resources/diagrams/erpnext_architecture.md`.

## 44.1 What has to run

Every Frappe deployment, on a VM or in containers, runs the same set of processes. These are the service names used by `frappe_docker/compose.yaml`:

| Service | What it runs | Notes |
| --- | --- | --- |
| `backend` | gunicorn serving the Python application on port 8000 | Stateless; can be scaled out |
| `frontend` | nginx: serves static assets, proxies to `backend:8000` and `websocket:9000` | The only service exposed to users (port 8080 in the container) |
| `websocket` | Node.js socketio server on port 9000 | Realtime updates |
| `queue-short` | `bench worker --queue short,default` | Background jobs |
| `queue-long` | `bench worker --queue long,default,short` | Long background jobs |
| `scheduler` | `bench schedule` | Enqueues scheduled jobs; run exactly one |
| `configurator` | Runs once at start-up | Writes database and Redis hosts into `common_site_config.json` |
| MariaDB | The database | Stateful |
| Redis (cache) and Redis (queue) | Cache, and job queue plus pub/sub | The queue instance must not lose data on restart |

Shared state lives in three places: the database, Redis, and the **`sites` volume** (site configs, uploaded files, backups, built assets). Every application container mounts the same `sites` volume. Configuration is read from `sites/common_site_config.json` and each site's `site_config.json`, not from per-container environment variables.

This is what makes or breaks a cloud design: you can run several `backend` and worker containers on several machines only if all of them see the same `sites` volume, database and Redis.

## 44.2 Try it: the single compose file

`frappe_docker/pwd.yml` starts everything, including MariaDB and Redis, and creates one site. It is meant for evaluation:

```bash
cd frappe_docker
docker compose -f pwd.yml up -d
```

When the `create-site` container has finished, open `http://localhost:8080`. Do not use this file for production: its passwords are hard-coded.

## 44.3 A production-style compose setup

The real setup combines `compose.yaml` with override files from `frappe_docker/overrides/` and an env file.

1. Create the env file from the example and edit it (database password, site names, version):

```bash
cd frappe_docker
cp example.env custom.env
```

2. Render one compose file from the base and the overrides you need. This example adds MariaDB and Redis containers and publishes the site without a TLS proxy:

```bash
docker compose --env-file custom.env \
    -f compose.yaml \
    -f overrides/compose.mariadb.yaml \
    -f overrides/compose.redis.yaml \
    -f overrides/compose.noproxy.yaml \
    config > compose.custom.yaml
```

3. Start it, then create a site and install ERPNext:

```bash
docker compose -p frappe -f compose.custom.yaml up -d

docker compose -p frappe exec backend bench new-site erp.example.com \
    --mariadb-user-host-login-scope='%' \
    --db-root-password <db-password> \
    --admin-password <admin-password> \
    --install-app erpnext
```

Other overrides in the same folder cover HTTPS (`compose.https.yaml`, Traefik and nginx-proxy variants), an external database or Redis, PostgreSQL, multiple benches on one host, and scheduled backups (`compose.backup-cron.yaml`). `frappe_docker/docs/02-setup/` and `frappe_docker/docs/03-production/` describe each one.

## 44.4 Your own apps in the image

Containers are immutable: you do not `bench get-app` inside a running container. You build an image that contains your apps.

List the apps in `apps.json`:

```json
[
  { "url": "https://github.com/frappe/erpnext", "branch": "version-15" },
  { "url": "https://github.com/your-org/your_app", "branch": "main" }
]
```

Build the image:

```bash
export APPS_JSON_BASE64=$(base64 -w 0 apps.json)

docker build \
    --build-arg=FRAPPE_PATH=https://github.com/frappe/frappe \
    --build-arg=FRAPPE_BRANCH=version-15 \
    --build-arg=APPS_JSON_BASE64=$APPS_JSON_BASE64 \
    --tag=custom:15 \
    --file=images/layered/Containerfile .
```

Point the compose setup at it by setting `CUSTOM_IMAGE=custom`, `CUSTOM_TAG=15` and `PULL_POLICY=missing` in `custom.env`, then render and start as in 44.3. For a private repository, see the build documentation in `frappe_docker/docs/02-setup/02-build-setup.md`.

Deploying a new version of your app means: build a new image tag, update `CUSTOM_TAG`, `docker compose up -d`, then run `bench --site <site> migrate` in the `backend` container.

## 44.5 Kubernetes: the official Helm chart

The Frappe project publishes a Helm chart (`https://helm.erpnext.com`, source at `github.com/frappe/helm`). It creates:

- **Deployments:** `gunicorn`, `nginx`, `socketio`, `scheduler`, and workers `worker-d` (default), `worker-s` (short), `worker-l` (long), each with an optional HorizontalPodAutoscaler except the scheduler
- **Jobs:** configure the bench, create a site, migrate a site, back up a site, drop a site, fix volume permissions
- **PersistentVolumeClaims:** one for `sites`, one for logs
- An **Ingress** (or Gateway API HTTPRoute) generated from your values

What your cluster must provide:

- A storage class with **ReadWriteMany** access for the `sites` volume, because several pods mount it at once (NFS, or your cloud's shared file service)
- A MariaDB database, either the chart's bundled one or an external managed instance
- Redis, bundled or external
- An ingress controller and TLS certificates

The chart's README gives this evaluation install, assuming an `nfs` storage class with ReadWriteMany exists:

```bash
kubectl create namespace erpnext
helm repo add frappe https://helm.erpnext.com
helm upgrade --install frappe-bench --namespace erpnext frappe/erpnext \
    --set persistence.worker.storageClass=nfs \
    --set mariadb-sts.enabled=true
```

For anything beyond evaluation, write a values file (image repository and tag of your custom image, external database host, site name for the create-site job, ingress hosts) and keep it in version control. Read the chart's `values.yaml` for the available keys; they change between chart versions.

## 44.6 Mapping this onto a cloud provider

The provider-specific parts are ordinary infrastructure, and their own documentation is the reference. What matters for ERPNext:

- **Database.** Frappe supports MariaDB (10.6 or later for v15) and PostgreSQL. It does not run on MySQL 8. Check that your provider's managed service offers MariaDB, and that the user Frappe is given can create databases and users, which `bench new-site` needs.
- **Files.** The `sites` volume must be a shared file system if more than one machine or pod runs the application. Object storage is not a drop-in replacement for it.
- **Redis.** A managed Redis works. Use separate instances or databases for cache and queue, and do not let the queue instance evict keys.
- **Load balancer.** Terminate TLS there or at the ingress and forward to `frontend`/nginx. Websocket upgrades to `/socket.io` must be allowed.
- **Scaling.** Scale `backend`/`gunicorn` for more concurrent users and the workers for more background jobs. Keep one scheduler. The database is usually the first bottleneck; measure with the Recorder and `monitor` (Chapter 42) before adding application servers.
- **Backups.** `bench --site <site> backup --with-files` produces the database dump and both file archives. Copy them off the cluster, and test a restore.
- **Secrets.** Database and admin passwords come from your secret store or env file, never from files committed to the repository. Do not expose SSH or the database port to the internet.

If you would rather not operate any of this, Frappe Cloud is the managed hosting offered by the makers of the framework.

## Summary

- A deployment is nginx, gunicorn, socketio, workers and one scheduler, sharing a database, Redis and the `sites` volume.
- Use `frappe_docker` for compose-based deployments and the official Helm chart on Kubernetes; build a custom image to add your apps.
- Cloud design questions reduce to: where is the shared state, and who backs it up.

## Exercises

Try each exercise yourself first, then compare with the [solutions](SOLUTIONS.md).

1. **Starting state:** Docker installed, this repository checked out. **Task:** start ERPNext with `pwd.yml` and log in. **Done when:** `docker compose -f pwd.yml ps` shows the backend, frontend, websocket, queue and scheduler containers running, and you can name which of them would have to be stopped to stop scheduled jobs only.
2. **Starting state:** the setup from 44.3 running and a small custom app in a Git repository. **Task:** build an image containing your app and switch the deployment to it. **Done when:** `docker compose -p frappe exec backend bench --site <site> list-apps` lists your app.
3. **Starting state:** the service table in 44.1. **Task:** for a deployment on two application servers, write down where the database, Redis and the `sites` volume live and what happens to each if one server is lost. **Done when:** no single server failure loses uploaded files or queued jobs in your design.
