# ERPNext System Architecture

ERPNext is an **app** installed on the Frappe Framework. Frappe is a single (monolithic)
Python web application with a JavaScript single-page front end; it is not a set of
microservices. This page shows the processes of a production bench and how a request
moves through them.

## Runtime Components

```
                         Browser (Desk SPA / website / portal)      API clients
                                │  HTTPS                                │
                                ▼                                       ▼
┌────────────────────────────────────────────────────────────────────────────────┐
│ nginx        TLS · static files (assets, public files) · routes host → site     │
└───────────────┬───────────────────────────────────────────┬────────────────────┘
                │ /socket.io                                │ everything else
                ▼                                           ▼
     ┌─────────────────────┐                   ┌──────────────────────────────┐
     │ node socketio :9000 │                   │ gunicorn :8000               │
     │ realtime to browser │                   │ Frappe web workers (Python)  │
     └──────────▲──────────┘                   │ apps: frappe, erpnext, yours │
                │ pub/sub                      └───┬───────────┬──────────┬───┘
                │                                  │           │          │
     ┌──────────┴──────────┐   enqueue             │           │          │
     │ redis_queue         │◄──────────────────────┘           │          │
     │ job queues, events  │                                   ▼          ▼
     └───▲─────────────┬───┘                       ┌──────────────┐ ┌───────────┐
 enqueue │             │ fetch jobs                │ redis_cache  │ │  MariaDB  │
┌────────┴────────┐  ┌─▼────────────────────────┐  │ cache,       │ │ one DB    │
│ scheduler       │  │ RQ workers               │  │ session cache│ │ per site  │
│ bench schedule  │  │ short / default / long   │  └──────▲───────┘ └─────▲─────┘
└─────────────────┘  │ same Python code as web  ├─────────┴───────────────┘
                     └──────────────────────────┘
        gunicorn, socketio, redis, workers and scheduler are kept running by supervisor
```

```mermaid
graph TB
    Browser[Browser: Desk, website, portal]
    API[API clients]

    Browser --> Nginx
    API --> Nginx

    Nginx[nginx<br/>TLS, static files, host to site routing]
    Nginx -->|/socket.io| SocketIO[node socketio :9000]
    Nginx -->|other requests| Gunicorn[gunicorn :8000<br/>Frappe web workers]

    Gunicorn --> MariaDB[(MariaDB<br/>one database per site)]
    Gunicorn --> RedisCache[(redis_cache<br/>cache)]
    Gunicorn -->|enqueue| RedisQueue[(redis_queue<br/>job queues, realtime events)]

    Scheduler[scheduler<br/>bench schedule] -->|enqueue| RedisQueue
    RedisQueue -->|jobs| Workers[RQ workers<br/>short, default, long]
    Workers --> MariaDB
    Workers --> RedisCache
    RedisQueue -->|pub/sub| SocketIO
    SocketIO --> Browser
```

## What Each Component Does

| Component | Role |
|-----------|------|
| **nginx** | Terminates TLS, serves `sites/assets` and each site's public files directly, selects the site from the host name, proxies the rest |
| **gunicorn** | Runs the Frappe WSGI application. Each worker process handles one request at a time |
| **node socketio** | Holds the browsers' websocket connections and forwards realtime events (progress bars, list refresh, notifications) |
| **redis_cache** | Cache for metadata, documents, session data and your own cached values |
| **redis_queue** | Background job queues (RQ) and the publish/subscribe channel for realtime events |
| **RQ workers** | Run background jobs. They import the same apps as the web workers |
| **scheduler** | Enqueues the jobs declared in `scheduler_events` when they are due |
| **MariaDB** | One database per site. PostgreSQL is supported by Frappe, but ERPNext requires MariaDB |
| **supervisor** | Starts and restarts the processes above (systemd can be used instead) |

In development, `bench start` runs the same roles from the `Procfile`, with the
Werkzeug development server in place of gunicorn and no nginx.

## Inside the Web Worker

```
HTTP request
   │
   ▼
frappe.app            pick the site from the host name, connect to its database
   │
   ├─ /api/method/<path>        → whitelisted Python function
   ├─ /api/resource/<DocType>   → REST CRUD on documents
   ├─ /app/...                  → Desk single-page app (then talks to /api)
   └─ anything else             → website router (web pages, web forms, portal)
   │
   ▼
Permission checks → Document (controller + hooks from every installed app) → database
   │
   ▼
Commit on success, roll back on exception (one transaction per request)
```

- **Metadata-driven:** a DocType definition (JSON) generates the table, the form, the list view and the REST API.
- **Apps extend each other through hooks**, not by editing another app's code: `doc_events`, `override_doctype_class`, `scheduler_events`, fixtures (Chapter 18).
- **Multi-tenancy** is by site: many sites share one bench and one set of apps, each with its own database and files.

## Scaling Notes

- More concurrent users: more gunicorn workers, limited by RAM (Chapter 16).
- Slow requests: move the work to background jobs; add workers for the queue that backs up.
- Database load is usually the limit. Fix queries and indexes before adding hardware.
- Frappe can read from a replica for selected queries, and the components can be placed on separate hosts. Both add operational cost; measure first.
