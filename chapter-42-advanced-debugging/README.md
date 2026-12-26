# Chapter 42: Advanced Debugging

Chapter 14 covers everyday debugging: reading tracebacks, the Error Log, `frappe.log_error`, the browser console. This chapter adds the tools you reach for when those are not enough.

## Learning Objectives

By the end of this chapter you will be able to:

- Step through server code with `pdb` or the VS Code debugger
- See exactly which SQL a piece of code runs, and why it is slow, with the Recorder
- Debug background jobs
- Write log files you can search later, and turn on request monitoring

Commands and APIs were checked against Frappe `version-15`. Items marked **(v15+)** are not in v14.

> Related diagram: `resources/diagrams/performance_optimization.md`.

## 42.1 Stepping through server code

`bench start` runs the web server with an auto-reloader and several other processes sharing one terminal, so a breakpoint has nowhere to prompt. Run the web server on its own instead:

1. In the bench's `Procfile`, comment out the line that starts with `web:` and run `bench start` (this keeps Redis, workers and socketio running).
2. In a second terminal, run the web server in the foreground:

```bash
bench --site mysite.localhost serve --port 8000 --noreload --nothreading
```

3. Add `breakpoint()` where you want to stop, then trigger the request from the browser. The second terminal shows a `(Pdb)` prompt.

Useful `pdb` commands: `n` (next line), `s` (step into), `c` (continue), `p expr` (print), `w` (where am I), `u` / `d` (move up / down the stack), `q` (quit).

Remove the `breakpoint()` before committing; in production it would hang the worker.

### VS Code

The repository's `frappe_docker/development/vscode-example/launch.json` contains ready-made launch configurations ("Bench Web", worker configurations, and "Honcho + Web debug"). Copy it to `.vscode/launch.json` in your development container, adjust the site name, and set breakpoints in the editor. `frappe_docker/docs/05-development/02-debugging.md` adds a configuration for debugging inside `bench console`.

### In the console

For logic that does not need a web request, call it from `bench --site mysite.localhost console`. IPython's `%debug` drops you into the debugger at the point of the last exception.

## 42.2 Seeing the SQL

### One query

`frappe.db.sql` and the query methods built on it accept `debug=True`, which prints the final SQL with values filled in:

```python
frappe.db.sql(
    "select name from `tabSales Order` where customer = %s and docstatus = 1",
    ("CUST-0001",),
    debug=True,
)

frappe.get_all("Sales Order", filters={"customer": "CUST-0001"}, debug=True)
```

Add `explain=True` to `frappe.db.sql` to print the `EXPLAIN` plan of a select as well.

### Everything a request does: the Recorder

Open `/app/recorder` as Administrator, press **Start**, perform the slow action in another tab, then **Stop**. For each recorded request or background job you get:

- every SQL query with its duration and the Python stack that issued it
- the `EXPLAIN` output of each query
- duplicate queries flagged, which is how you spot an N+1 loop

Read the result from the top down: sort by duration, open the slowest request, sort its queries by time and by count. The usual findings are a query repeated once per row (fix: fetch in one query before the loop) and a filter on a column without an index (fix: add **Index** to the field, or `frappe.db.add_index` in a patch).

The Recorder slows the site while it runs. Use it on a development or staging copy with production-like data, and stop it when you are done.

### The slow query log

For problems that only show up in production, enable MariaDB's slow query log in the MariaDB configuration (`slow_query_log = 1`, `long_query_time = 1`) and read the log file it writes. It costs little and records every statement slower than the threshold, whichever request or job ran it.

## 42.3 Background jobs

A function passed to `frappe.enqueue` runs in a separate worker process, so its errors do not appear in the browser.

- **RQ Job** list in Desk: status (queued, started, finished, failed), arguments, time taken and the exception of every recent job. Start here.
- **Error Log**: the traceback of a failed job is also logged here.
- **RQ Worker** list: which workers are alive and what they are doing.
- `bench doctor` and `bench --site <site> show-pending-jobs`: is anything processing the queue at all?
- **Scheduled Job Log**: results of scheduler events.

To step through a job, run it in the foreground instead of queueing it. Either call the function directly from `bench console`, or pass `now=True`:

```python
frappe.enqueue("myapp.tasks.rebuild_summary", company="Acme Retail", now=True)
```

With `now=True` the function executes immediately in the current process, so `breakpoint()` works.

A job that works when called directly but fails in the worker usually depends on something the worker does not have: the request (`frappe.local.request`, `frappe.form_dict`), the logged-in user's session, or uncommitted data. For the last case, enqueue with `enqueue_after_commit=True` so the job starts only after the transaction that created its data has been committed.

## 42.4 Logs you can search

`frappe.log_error` is for errors someone should look at. For a trail of what your code did, use a named logger:

```python
import frappe
from frappe.utils.logger import set_log_level

# By default only errors are written (warnings too under `bench start`).
# Set the level before creating the logger, or the info lines below are dropped.
set_log_level("INFO")
logger = frappe.logger("order_sync", allow_site=True, file_count=10)


def sync_order(name):
    logger.info(f"sync started: {name}")
    try:
        push_to_partner(name)
    except Exception:
        logger.exception(f"sync failed: {name}")
        raise
    logger.info(f"sync finished: {name}")
```

This writes rotating files named `order_sync.log` in the bench's `logs/` folder and in the site's own `logs/` folder. `push_to_partner` stands for your own function. Do not log passwords, tokens or whole request headers.

### Request monitoring

Setting `monitor` to 1 in the site config makes Frappe record one JSON line per web request and background job (method, duration, and for jobs the time spent waiting in the queue) into `logs/monitor.json.log` in the bench:

```bash
bench --site erp.example.com set-config monitor 1
```

It is light enough for production and gives you the data to answer "what is slow, and since when" before you start recording queries.

## 42.5 A method for production problems

1. **Reproduce or locate.** Get the document name, user and time from the reporter. Find the matching Error Log, RQ Job or `monitor.json.log` entry.
2. **Copy, do not poke.** Restore last night's backup to a staging site and reproduce there.
3. **Measure.** Recorder for queries, `pdb` for logic, RQ Job for background work.
4. **Fix the cause in code or data,** with a test that fails before the fix (Chapter 43).
5. **Deploy through the normal process** (Chapter 37). Avoid editing code or running ad-hoc SQL on the production server.

## Exercises

Try each exercise yourself first, then compare with the [solutions](SOLUTIONS.md).

1. **Starting state:** a development bench and a `validate` method in your own DocType. **Task:** stop inside `validate` when saving from the browser and inspect `self.as_dict()`. **Done when:** you get a `(Pdb)` prompt for a browser save and can print a field value.
2. **Starting state:** a Script Report or list view with at least a few hundred rows. **Task:** record one load with the Recorder. **Done when:** you can state the number of queries, the slowest one, and whether any query was flagged as a duplicate.
3. **Starting state:** a function enqueued with `frappe.enqueue` that raises an exception. **Task:** find the failure without looking at the terminal. **Done when:** you can show the failed RQ Job and its traceback in Desk, and then reproduce it under `pdb` using `now=True`.
