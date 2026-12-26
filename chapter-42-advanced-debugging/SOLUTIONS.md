# Chapter 42: Exercise Solutions

Try each [exercise](README.md) first.

## Exercise 1: Stop Inside `validate`

1. Add `breakpoint()` as the first line of `validate`.
2. Stop the web process: comment out the `web:` line in the `Procfile` and start `bench start` again for the other processes.
3. In a second terminal, run the web server in the foreground:

```bash
bench --site <site> serve --port 8000 --noreload --nothreading
```

4. Save a document in the browser. The page waits, and the terminal shows the prompt:

```text
(Pdb) self.name
(Pdb) p self.as_dict()
(Pdb) self.has_value_changed("status")
(Pdb) w          # where am I: the call stack
(Pdb) n          # next line
(Pdb) c          # continue; the browser gets its answer
```

Without `--nothreading`, a second request, such as a background call of the desk, can stop at the same breakpoint and mix two sessions in one terminal.

Remove `breakpoint()` before you commit. On a production server it makes requests fail or hang.

## Exercise 2: Record One Load

1. `/app/recorder` → **Start**. Load the report once in another tab, then **Stop**.
2. Open the request. For a Script Report it is `frappe.desk.query_report.run`; for a list view it is `frappe.desk.reportview.get`.
3. Write down three things: the number of queries, the slowest query with its duration, and the queries with more than one copy.

An example answer:

```text
Request:     frappe.desk.query_report.run, 412 queries, 1.9 s
Slowest:     SELECT ... FROM `tabSales Order` WHERE docstatus = 1 (310 ms, no index used)
Duplicates:  SELECT territory FROM `tabCustomer` WHERE name = '...'  (400 copies)
```

Here the 400 small queries matter more than the slowest one. Each takes only a few milliseconds, but together they are most of the time, and their number grows with the data. Fix them first ([Exercise 16.1](../chapter-16-performance-tuning/SOLUTIONS.md)).

## Exercise 3: Find a Failed Job

```python
# myapp/tasks.py
def rebuild_summary(company):
    raise ValueError(f"No summary for {company}")
```

```python
frappe.enqueue("myapp.tasks.rebuild_summary", queue="short", company="Acme Retail")
```

1. **Find it:** open the **RQ Job** list and filter by status *failed*. The job shows its arguments and the traceback. Error Log has the traceback too.
2. **Reproduce it:** put `breakpoint()` before the line that fails and run the job in the console, with the arguments from the RQ Job:

```python
frappe.enqueue("myapp.tasks.rebuild_summary", company="Acme Retail", now=True)
```

You get the `(Pdb)` prompt, because `now=True` runs the function in the current process.

If the job works here but fails in the worker, the two differ in something: the user, data that was not committed yet, or old code. Workers do not load changed code by themselves, so restart them after every change.
