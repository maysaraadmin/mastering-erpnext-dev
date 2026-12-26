# Chapter 16: Performance Tuning for Developers

## 🎯 Learning Objectives

By the end of this chapter, you will be able to:

- **Measure** where a slow request spends its time, using Frappe's Recorder and the MariaDB slow query log
- **Reduce** the number of queries a request makes (N+1 patterns)
- **Add** indexes the supported way, and know when an index does not help
- **Use** Frappe's own caching APIs correctly, including invalidation and per-user data
- **Move** slow work into background jobs
- **Tune** the production settings that matter: HTTP timeout, Gunicorn workers, MariaDB buffer pool, Redis cache memory
- **Manage** row size and orphan columns with `trim-tables`

> **📊 Visual Reference**: `resources/diagrams/performance_optimization.md` shows the path of a request through a Frappe production setup and where each technique in this chapter applies.

**One rule for the whole chapter: measure before and after.** This chapter contains no
benchmark numbers, because the effect of every technique depends on your data and your
hardware. Record a request, change one thing, record again, and compare.

## 📚 Chapter Topics

### 16.1 Measure First

#### The Recorder

Frappe ships a request recorder. Open **Recorder** from the awesomebar (`/app/recorder`),
press **Start**, reproduce the slow action, press **Stop**. For every request and
background job it captured you get:

- total duration, number of queries and time spent in queries
- each SQL statement with its duration, its `EXPLAIN` output and the Python stack that issued it
- duplicate counts per statement: *exact copies* (the identical query again) and *normalised copies* (the same statement with different values), which is how N+1 patterns show up

It can also be driven from the command line:

```bash
bench --site mysite start-recording
# reproduce the problem
bench --site mysite stop-recording
```

The Recorder adds overhead to every request while it is running. Use it for a few
minutes, then stop it.

Read a recording in this order:

1. **Query count.** A form or report that issues hundreds of queries has an N+1 problem (16.2).
2. **Time in queries vs. total time.** If queries are a small part of the total, the time is in Python; an index will not help.
3. **The slowest single queries.** Look at their `EXPLAIN`: `type = ALL` with a large `rows` value is a full table scan (16.3).

#### The MariaDB slow query log

The Recorder shows what you reproduce. The slow query log shows what happens in
production while you are not looking. Enable it in the MariaDB server configuration
(for example `/etc/mysql/mariadb.conf.d/50-server.cnf`) and restart MariaDB:

```ini
[mysqld]
slow_query_log      = 1
slow_query_log_file = /var/log/mysql/mariadb-slow.log
long_query_time     = 1
```

`long_query_time` is in seconds. Summarise the log with `mariadb-dumpslow` (called
`mysqldumpslow` in older packages).

#### Is the system healthy at all?

Before tuning anything, check that workers and the scheduler are running:

```bash
bench doctor                          # scheduler status and workers online
bench --site mysite show-pending-jobs # queued background jobs per queue
```

A site that "hangs" because no worker is consuming the queue is not a performance problem.

### 16.2 Make Fewer Queries

The most common cause of a slow report or hook is a query inside a loop.

```python
# Bad: one query for the list, then several queries per document
for order in frappe.get_all("Sales Order", filters={"docstatus": 1}):
	doc = frappe.get_doc("Sales Order", order.name)  # loads the parent and every child table
	process(doc.customer, doc.grand_total)

# Good: one query that fetches only the columns you use
orders = frappe.get_all(
	"Sales Order",
	filters={"docstatus": 1},
	fields=["name", "customer", "grand_total"],
)
for order in orders:
	process(order.customer, order.grand_total)
```

When each row needs something from another table, fetch that table once and look it up
in a dictionary:

```python
customers = {o.customer for o in orders}
groups = dict(
	frappe.get_all(
		"Customer",
		filters={"name": ["in", list(customers)]},
		fields=["name", "customer_group"],
		as_list=True,
	)
)
for order in orders:
	order.customer_group = groups.get(order.customer)
```

For aggregation, let the database do the work with the query builder:

```python
from frappe.query_builder.functions import Sum

SalesOrder = frappe.qb.DocType("Sales Order")
totals = (
	frappe.qb.from_(SalesOrder)
	.select(SalesOrder.customer, Sum(SalesOrder.grand_total).as_("total"))
	.where(SalesOrder.docstatus == 1)
	.groupby(SalesOrder.customer)
).run(as_dict=True)
```

Other habits that cut queries:

- `frappe.db.get_value(doctype, name, ["a", "b"], as_dict=True)` reads several fields in one query. Do not call it once per field.
- `frappe.get_all(..., pluck="name")` returns a flat list.
- `frappe.db.exists()` is cheaper than `get_doc` when you only need to know whether a record exists.
- Use `frappe.get_list` (permission-aware) for data shown to the user and `frappe.get_all` for internal logic. They cost about the same; the difference is correctness, not speed.

### 16.3 Indexes

An index helps when a query filters or sorts on a column and the filter selects a small
part of the table. It costs disk space and makes every insert and update on the table
slower, so add indexes for queries you have measured, not in advance.

**What is already indexed.** Every DocType table has a primary key on `name` and indexes
on `modified` and (for child tables) `parent`. Do not add an index on `name`.

**When an index will not help:**

- Low-cardinality columns on their own, such as `docstatus` (three values) or a status with a few options. The optimiser will usually scan the table anyway.
- A composite index whose first column is not in the `WHERE` clause. An index on `(customer, transaction_date)` serves filters on `customer` and on `customer` + `transaction_date`, but not on `transaction_date` alone (leftmost-prefix rule).
- `LIKE '%text%'` with a leading wildcard.

**How to add one.** Three supported routes, in order of preference:

1. **Your own DocType, single column:** tick **Index** on the field (`"search_index": 1` in the DocType JSON). `bench migrate` creates it.

2. **Your own DocType, several columns:** define `on_doctype_update` in the controller module. Frappe calls it on migrate.

   ```python
   # myapp/myapp/doctype/delivery_log/delivery_log.py
   def on_doctype_update():
   	frappe.db.add_index("Delivery Log", ["customer", "posting_date"])
   ```

3. **A DocType you do not own** (ERPNext or Frappe): add the index from a patch in your app.

   ```python
   # myapp/patches/add_sales_order_customer_date_index.py
   import frappe


   def execute():
   	frappe.db.add_index("Sales Order", ["customer", "transaction_date"])
   ```

`frappe.db.add_index` does nothing if the index already exists, so the patch is safe to
re-run. Do not write raw `CREATE INDEX` statements, and check field names against the
DocType first: Sales Order has `transaction_date`, not `posting_date`, and a patch that
names a missing column fails the migration.

From the command line, for a one-off on a live site:

```bash
bench --site mysite add-database-index --doctype "Sales Order" --column customer --column transaction_date
bench --site mysite describe-database-table --doctype "Sales Order"   # size, row count, existing indexes
```

**Verify.** Run the query's `EXPLAIN` before and after (the Recorder shows it), and
confirm that `key` names your index and `rows` dropped. If it did not, remove the index.

**Never drop indexes automatically.** "Unused index" statistics come from
`performance_schema`, which is off by default in MariaDB and resets on restart; an index
that looks unused may serve a month-end report. Dropping is a manual, reviewed decision.

### 16.4 Caching with Frappe's Own APIs

Frappe already has a Redis cache with site-prefixed keys. Use its API instead of writing
a cache layer.

#### Cached documents

For records that are read often and changed rarely (settings, masters):

```python
settings = frappe.get_cached_doc("Selling Settings")
group = frappe.get_cached_value("Customer", customer, "customer_group")
```

The cache entry is cleared automatically when the document is saved or deleted through
the ORM. The returned document is shared; treat it as read-only. A change made with raw
SQL does not clear it; call `frappe.clear_document_cache(doctype, name)` afterwards.

#### Your own keys

```python
cache = frappe.cache()

rates = cache.get_value("myapp:exchange_rates", expires=True)
if rates is None:
	rates = fetch_rates()
	cache.set_value("myapp:exchange_rates", rates, expires_in_sec=3600)

cache.delete_value("myapp:exchange_rates")
```

Use `set_value` / `get_value` / `delete_value`. They add the site prefix and serialise
the value. The lower-level `set` / `get` are raw Redis commands: no site prefix, no
`expires_in_sec` argument.

Read a key that has an expiry with `expires=True`. Without it, Frappe also keeps the result
of `get_value`, even "nothing found", in memory until the request, job or console session
ends. A second read in the same session would then return `None` although Redis has the value.

#### Caching a function

```python
from frappe.utils.caching import redis_cache


@redis_cache(ttl=600)
def get_price_list_summary(price_list):
	return frappe.get_all(
		"Item Price",
		filters={"price_list": price_list},
		fields=["count(name) as items", "avg(price_list_rate) as average"],
	)[0]


get_price_list_summary.clear_cache()  # invalidate every cached result of this function
```

The cache key is built from the function and its arguments. For a small value that is
needed many times in one worker process, `frappe.utils.caching.site_cache` keeps it in
process memory instead; each worker then has its own copy, so use it only with a `ttl`
and only for data where a short period of staleness is acceptable.

#### Three rules

1. **Everything that changes the result must be in the key.** If the result depends on the user (anything from `frappe.get_list`, anything filtered by permissions), pass the user as an argument of the function (`def get_summary(company, user)`), or do not cache it. A shared key for permission-filtered data shows one user's records to another.
2. **Decide how the entry is invalidated before you add it.** Either a TTL that the business accepts, or an explicit `clear_cache()` / `delete_value()` in the `on_update` of the specific DocType that feeds it. Do not register a `"*"` doc event that scans keys on every save. `@redis_cache(user=True)` also keeps a copy per user, but on v15 `clear_cache()` does not remove those copies: use it only where expiry by TTL is enough.
3. **Cache results, not requests.** Cache the expensive computation; keep permission checks outside the cached function.

### 16.5 Background Jobs

A web request should answer quickly. Work that takes more than a few seconds belongs in
a background job:

```python
frappe.enqueue(
	"myapp.tasks.rebuild_price_summary",  # dotted path, importable by the worker
	queue="long",                         # short, default or long
	timeout=1500,                         # seconds
	enqueue_after_commit=True,            # do not start before the current transaction commits
	price_list="Standard Selling",        # keyword arguments are passed to the function
)
```

- The method must be a module-level function, passed as a dotted path or the function object. A nested function or lambda cannot be sent to a worker.
- Arguments for your function are passed by keyword. `queue`, `timeout`, `job_id` and the other parameters of `frappe.enqueue` are reserved names.
- **v15:** `job_id="..."` with `deduplicate=True` skips the call when the same job is already queued or running.
- Recurring work is declared in `scheduler_events` in `hooks.py`; `frappe.enqueue` has no repeat option.

Inside a long job, work in batches and commit after each one, so a failure does not roll
back everything and locks are released:

```python
def close_stale_tasks():
	names = frappe.get_all("ToDo", filters={"status": "Open", "date": ["<", "2020-01-01"]}, pluck="name")
	for i in range(0, len(names), 500):
		for name in names[i : i + 500]:
			frappe.db.set_value("ToDo", name, "status", "Closed")
		frappe.db.commit()  # a background job owns its transaction; never do this in a doc event
```

To insert many rows of a simple log-like DocType, `frappe.db.bulk_insert(doctype, fields, values)`
writes them in one statement. It bypasses controllers and validation, so use it only
where that is acceptable.

### 16.6 The Client Side

Most "slow form" problems are server calls made from client scripts:

- **One call instead of many.** Do not call the server once per child row; send the list and return a dictionary.
- **Ask for the fields you need.** `frappe.db.get_value("Customer", name, ["customer_group", "territory"])` instead of `frappe.db.get_doc`.
- **Do not call the server on every keystroke.** Wrap the handler once, when the form is set up:

  ```javascript
  frappe.ui.form.on("Sales Order", {
  	setup(frm) {
  		frm.check_stock = frappe.utils.debounce(() => {
  			frappe.call({
  				method: "myapp.api.check_stock",
  				args: { items: frm.doc.items.map((d) => d.item_code) },
  			}).then((r) => frm.dashboard.set_headline(r.message));
  		}, 500);
  	},
  	delivery_date(frm) {
  		frm.check_stock();
  	},
  });
  ```

  Creating the debounced function inside the event handler would make a new one on every event and debounce nothing.

- **Do not override framework functions** such as `frappe.call` or `Form.prototype.refresh` to add caching. Updates to the framework will break the override, and stale form data is worse than a slow form.

The browser's network tab shows the calls a form makes; the Recorder shows what each one costs.

### 16.7 Production Settings That Matter

Each setting appears once here. Change one at a time and measure.

#### HTTP timeout

A request that runs longer than the timeout is killed and the user sees a gateway error.
The default is 120 seconds.

```bash
bench config http_timeout 300
bench setup supervisor
bench setup nginx
sudo supervisorctl reread && sudo supervisorctl update
sudo service nginx reload
```

Raising the timeout hides the problem. A request that needs minutes should be a
background job (16.5).

#### Gunicorn workers

Each worker handles one request at a time. `bench` sets `gunicorn_workers` to
`2 × CPU cores + 1` when the bench is created. To change it, edit
`sites/common_site_config.json`:

```json
{
  "gunicorn_workers": 9
}
```

then regenerate and reload the supervisor configuration as above. Each worker is a full
Python process holding the app in memory. More workers than the RAM allows pushes the
server into swap, which is far slower than queueing requests. Check free memory
(`free -m`) under normal load before raising the number.

`background_workers` in the same file sets the number of processes per job queue
(default 1). Raise it when `show-pending-jobs` shows queues that stay long.

#### MariaDB buffer pool

`innodb_buffer_pool_size` is the memory InnoDB uses to cache data and indexes, and the
most important MariaDB setting. Set it in the server configuration and restart MariaDB:

```ini
[mysqld]
innodb_buffer_pool_size = 4G
```

How large?

- On a **dedicated database server**, the usual starting point is 50–70% of RAM.
- On a **single server** that also runs Gunicorn, the workers and Redis (the common ERPNext setup), the database must share. Add up what the Python processes use under load first, leave headroom for the operating system, and give the database what remains. Half the RAM is often already too much on a small server.

Check whether the pool is large enough instead of guessing:

```sql
SHOW GLOBAL STATUS LIKE 'Innodb_buffer_pool_read%';
```

`Innodb_buffer_pool_reads` (reads that had to go to disk) should be a very small fraction
of `Innodb_buffer_pool_read_requests` once the server has been running for a while.

Leave durability settings (`innodb_flush_log_at_trx_commit`, `sync_binlog`) at their
defaults. Relaxing them trades committed transactions for speed, which is not acceptable
for accounting data. The MariaDB query cache is deprecated; leave it off.

#### Redis

A bench runs its **own** Redis instances from `config/redis_cache.conf` and
`config/redis_queue.conf`. Editing `/etc/redis/redis.conf` changes a different server and
has no effect on Frappe.

- The **cache** instance is generated with `maxmemory-policy allkeys-lru` and a `maxmemory` of 5% of RAM (minimum 50 MB). To change the limit, set `cache_maxmemory` (in MB) in `common_site_config.json`, run `bench setup redis` and restart.
- The **queue** instance holds background jobs. It must never have an eviction policy: evicting a key there deletes a job. Do not copy cache settings to it.
- Clear the cache with `bench --site mysite clear-cache`. Do not run `redis-cli flushall`; against the queue instance it deletes every pending job.

### 16.8 Row Size and Orphan Columns

#### The row size limit

MariaDB limits the declared size of a row to 65,535 bytes. The limit applies to the
**maximum possible** size of the columns, not to the data stored. A DocType with very
many fields can hit it, and the error is "Row size too large".

| Frappe field | Column type | Bytes counted |
|---|---|---|
| Data, Link, Select | `VARCHAR(140)` | up to 562 with `utf8mb4` (4 bytes per character + length) |
| Small Text, Text | `TEXT` | about 10 (a pointer) |
| Long Text, Text Editor, Code | `LONGTEXT` | about 12 |
| Int | `INT` | 4 |
| Date | `DATE` | 3 |

So roughly 115 Data-type fields fill a row, while Text fields barely count. Use `Data`
for short values you filter on; use `Small Text` for free text.

#### Orphan columns

When a Custom Field (or a field of a DocType) is deleted, Frappe removes the field
definition but **keeps the database column**, so no data is lost by accident. These
leftover columns still count toward the row size.

```bash
# Always preview first
bench --site mysite trim-tables --dry-run

# Remove the orphan columns (takes a backup first)
bench --site mysite trim-tables

# Other options
bench --site mysite trim-tables --dry-run --format json
bench --site mysite trim-tables --no-backup     # not recommended
```

For one DocType, use **Customize Form → Actions → Trim Table**, or the Python API:

```python
from frappe.model.meta import trim_table

orphans = trim_table("Customer", dry_run=True)   # list of column names, nothing removed

# Check whether they still hold data before removing them
for column in orphans:
	print(column, frappe.db.count("Customer", {column: ["is", "set"]}))

trim_table("Customer", dry_run=False)
```

**v15:** `frappe.db.get_row_size("Customer")` returns the estimated maximum row size in bytes.

Dropping a column is not reversible without a backup. Dry-run, check for data, back up,
then trim.

#### When the row is still too large

1. Trim orphan columns (above).
2. Remove custom fields nobody uses.
3. Change long free-text `Data` fields to `Small Text` in Customize Form.
4. Move a group of fields into a child table or a linked DocType.

## 🛠️ Practical Exercises

Try each exercise yourself first, then compare with the [solutions](SOLUTIONS.md).

### Exercise 16.1: Find and Fix an N+1

1. Record a slow list or report with the Recorder.
2. Identify the repeated query and the code that issues it.
3. Rewrite the code to fetch the data in one query.

- **Starting state:** a Script Report (yours, or one from Chapter 46) that calls `frappe.get_doc` or `frappe.db.get_value` inside its row loop, on a site with at least 200 matching rows.
- **Acceptance criteria:** two recordings, before and after; the query count of the report request no longer grows with the number of rows; the report output is identical.

### Exercise 16.2: Cache with Correct Invalidation

1. Wrap an expensive read-only function with `@redis_cache`.
2. Invalidate it when its source data changes.

- **Starting state:** a function that aggregates over a DocType you own and takes at least one argument.
- **Acceptance criteria:** the second call with the same argument issues no SQL (check in the Recorder or with `frappe.db.sql` debug output); saving a source document makes the next call return the new value; a test covers both; if the result depends on the user, the user is an argument of the function (`clear_cache()` does not clear `user=True` entries).

### Exercise 16.3: Move Work to the Background

1. Take an endpoint that loops over many documents.
2. Enqueue the work and return immediately.

- **Starting state:** a whitelisted method that updates several hundred documents in one request.
- **Acceptance criteria:** the endpoint returns in well under a second and the job appears in `bench --site <site> show-pending-jobs` or the RQ Job list; the job commits in batches; calling the endpoint twice in a row does not run two overlapping jobs (v15: `job_id` + `deduplicate`; v14: check `frappe.utils.background_jobs` for a queued job first).

## 🤔 Thought Questions

1. A report takes 20 seconds and issues 12 queries. Where do you look first, and why is an index unlikely to be the whole answer?
2. Your cached function returns data filtered by user permissions. What are your options?
3. An index made a report faster. What might it have made slower, and how would you check?
4. When is raising `http_timeout` the right decision?

## 📖 Further Reading

- [Frappe Framework documentation](https://docs.frappe.io/framework)
- [MariaDB Knowledge Base: Optimization and Tuning](https://mariadb.com/kb/en/optimization-and-tuning/)
- [MariaDB Knowledge Base: EXPLAIN](https://mariadb.com/kb/en/explain/)
- Frappe source: `frappe/recorder.py`, `frappe/utils/caching.py`, `frappe/utils/background_jobs.py`

## 🎯 Chapter Summary

- **Measure first.** The Recorder and the slow query log tell you where the time goes.
- **Fewer queries** beats faster queries: fix N+1 patterns before touching the database.
- **Indexes** are added for measured queries, through `search_index`, `on_doctype_update` or `frappe.db.add_index`, and verified with `EXPLAIN`.
- **Caching** uses `get_cached_doc`, `frappe.cache().set_value` and `@redis_cache`, with the user in the key when results are permission-dependent.
- **Slow work** goes to background jobs that commit in batches.
- **Production tuning** is a short list: timeout, workers, buffer pool, cache memory. Change one thing at a time.

---

**Next Chapter**: Building production deployment pipelines.
