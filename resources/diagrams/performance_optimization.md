# Performance: Where the Time Goes

This diagram follows one request through a production bench and marks where each
technique from Chapter 16 applies. It contains no target numbers: acceptable response
times and resource limits depend on your workload, so set them from your own measurements.

## Request Path

```
 Browser
   │  ① client script: one call instead of many, debounce, ask only for needed fields
   ▼
 nginx ────────────► static assets served from disk (no Python involved)
   │  ② http_timeout: requests longer than this are cut off
   ▼
 gunicorn worker     ③ one request per worker at a time → gunicorn_workers, limited by RAM
   │
   ├──► redis_cache  ④ get_cached_doc / get_cached_value / @redis_cache / cache().set_value
   │                    cache_maxmemory, eviction policy allkeys-lru (cache instance only)
   │
   ├──► MariaDB      ⑤ fewer queries (no N+1) → right indexes → innodb_buffer_pool_size
   │                    measure with the Recorder and the slow query log
   │
   └──► redis_queue  ⑥ frappe.enqueue: slow work leaves the request
            │           never an eviction policy here: evicted key = lost job
            ▼
        RQ workers   ⑦ batch + commit per batch; background_workers per queue
            │
            └──► MariaDB / redis_cache
```

```mermaid
flowchart TD
    B[Browser] -->|1 fewer, smaller calls| N[nginx]
    N -->|static assets| D[(disk)]
    N -->|2 http_timeout| G[gunicorn workers]
    G -->|3 limited by gunicorn_workers and RAM| G
    G -->|4 cached reads| RC[(redis_cache)]
    G -->|5 queries| DB[(MariaDB)]
    G -->|6 frappe.enqueue| RQ[(redis_queue)]
    RQ --> W[RQ workers]
    W -->|7 batches| DB
    W --> RC

    REC[Recorder] -.records.-> G
    REC -.records.-> W
    SLOW[slow query log] -.records.-> DB
```

## Order of Work

| Step | Question | Tool | Fix |
|------|----------|------|-----|
| 1 | Is something down? | `bench doctor`, `supervisorctl status` | Start workers / scheduler |
| 2 | Which request is slow? | Recorder, `logs/web.log` | — |
| 3 | How many queries does it make? | Recorder: query count, normalised copies | Remove N+1: `get_all` with fields, one lookup query, `frappe.qb` aggregation |
| 4 | Which query is slow? | Recorder `EXPLAIN`, slow query log | Index via `search_index`, `on_doctype_update` or `frappe.db.add_index` |
| 5 | Is the same result computed repeatedly? | Recorder across requests | `get_cached_doc`, `@redis_cache` with correct key and invalidation |
| 6 | Does the work have to finish inside the request? | — | `frappe.enqueue`, batches, commit per batch |
| 7 | Is the server itself short of resources? | `free -m`, `Innodb_buffer_pool_reads` vs `read_requests` | Workers, buffer pool, cache memory (one change at a time) |

Steps 3 and 4 solve most problems. Step 7 comes last because configuration cannot fix
a request that makes thousands of queries.

## What Is Not in the Picture

- **A cache layer of your own.** Frappe's cache API already prefixes keys per site and clears cached documents on save.
- **A database query cache.** The MariaDB query cache is deprecated; leave it off.
- **Connection pooling.** Frappe opens one database connection per request or job and closes it at the end.
- **CDN, load balancers, read replicas.** These exist for large deployments, but they are infrastructure projects, not tuning steps. Reach for them after the steps above, with measurements that show the single server is the limit.
