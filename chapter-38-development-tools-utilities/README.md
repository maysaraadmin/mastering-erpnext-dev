# Chapter 38: Development Tools and Utilities

## Learning Objectives

By the end of this chapter you will be able to:

- Pick the right built-in Frappe tool for inspecting data, permissions, queries and background jobs
- Run code against a site safely from the command line and from Desk
- Write a small diagnostic endpoint of your own without opening a security hole

Everything below ships with Frappe. Before you build a custom tool, check that one of these does not already do the job. Items marked **(v15+)** are not in v14.

## 38.1 Command-line tools

| Command | Use it to |
| --- | --- |
| `bench --site <site> console` | Open an IPython shell with `frappe` connected to the site. Nothing is committed until you call `frappe.db.commit()`. |
| `bench --site <site> execute <dotted.path> --kwargs "{...}"` | Run one function and print its return value. |
| `bench --site <site> mariadb` | Open a SQL shell on the site's database. |
| `bench --site <site> show-config` | Print the effective site configuration. |
| `bench doctor` | Show scheduler status and which background workers are online. |
| `bench --site <site> show-pending-jobs` | Count queued background jobs per queue. |
| `bench --site <site> run-patch <module.path>` | Re-run a single patch while developing it. |
| `bench --site <site> reload-doc <module> <doctype> <docname>` | Reload one document's schema from its JSON file, for example `reload-doc selling doctype sales_order`. |
| `bench --site <site> export-fixtures` | Write the records listed in the `fixtures` hook to your app. |
| `bench --site <site> describe-database-table --doctype <DocType>` | **(v15+)** Show columns, indexes and row count of a DocType's table. |

A typical console session:

```python
doc = frappe.get_doc("Sales Order", "SAL-ORD-2025-00001")
doc.as_dict()

frappe.get_all("Sales Order", filters={"docstatus": 1}, fields=["name", "grand_total"], limit=5)

frappe.set_user("test@example.com")
frappe.has_permission("Sales Order", "write", doc=doc)
```

## 38.2 Tools inside Desk

| Tool | Where | Use it to |
| --- | --- | --- |
| System Console | `/app/system-console` | Run Python or SQL against the live site. System Manager only, and Server Scripts must be enabled. Every run is saved as a Console Log. |
| Recorder | `/app/recorder` | Record every SQL query made by requests and background jobs, with duration, stack trace and `EXPLAIN` output. Administrator only. Start it, reproduce the slow action, stop it. |
| Permission Inspector | `/app/permission-inspector` | **(v15+)** Explain step by step why a user does or does not have a permission on a document. |
| Role Permissions Manager | `/app/permission-manager` | View and edit permission rules per DocType and role. Edits are stored as Custom DocPerm records, and once any exist for a DocType they replace that DocType's standard rules. |
| Error Log | Error Log list | Read tracebacks of failed requests and background jobs. |
| RQ Job / RQ Worker | RQ Job and RQ Worker lists | See queued, running and failed background jobs and the workers processing them. |
| Scheduled Job Type / Scheduled Job Log | their list views | See which scheduled jobs exist, when they last ran and whether they failed. |
| Customize Form | `/app/customize-form` | Change field properties of a standard DocType without touching its code (stored as Property Setters and Custom Fields). |

On v14, where the Permission Inspector is missing, check a permission from the console as shown in 38.1.

## 38.3 Debugging with a real debugger

Stop the web process that `bench start` runs, then run the web server in the foreground without the reloader so a breakpoint can take over the terminal:

```bash
bench --site mysite.localhost serve --port 8000 --noreload --nothreading
```

Put `breakpoint()` in your Python code, trigger the request, and you get a `pdb` prompt in that terminal. Chapter 42 covers this and the VS Code setup in more detail.

## 38.4 Writing your own diagnostic endpoint

Sometimes you do want a small helper, for example a button that shows support staff the state of a document. Three rules:

1. Check the caller's role or permission on the first line.
2. Never pass user input to `eval`, `exec`, or into an SQL string.
3. Return data; do not change anything.

```python
import frappe


@frappe.whitelist()
def document_summary(doctype: str, name: str):
    """Return who changed a document last, and how many versions it has."""
    frappe.only_for("System Manager")

    doc = frappe.get_doc(doctype, name)
    return {
        "owner": doc.owner,
        "modified_by": doc.modified_by,
        "modified": doc.modified,
        "docstatus": doc.docstatus,
        "versions": frappe.db.count("Version", {"ref_doctype": doctype, "docname": name}),
    }
```

`frappe.only_for` raises `frappe.PermissionError` unless the caller has one of the given roles. A tool that evaluates expressions typed by the user, or that edits permissions without this check, is a remote-code-execution or privilege-escalation bug, however convenient it looks in development.

## Summary

- Console, System Console, Recorder, Permission Inspector, Error Log and RQ Job cover most day-to-day diagnosis.
- Build your own tools only for gaps, keep them read-only, and guard them with `frappe.only_for` or `frappe.has_permission`.

## Exercises

Try each exercise yourself first, then compare with the [solutions](SOLUTIONS.md).

1. **Starting state:** a site with ERPNext and a user who has only the Accounts User role. **Task:** find out why that user cannot cancel a Sales Order, without logging in as them. **Done when:** you can name the missing permission rule, using the Permission Inspector (v15) or `frappe.has_permission` in the console (v14).
2. **Starting state:** any list view that feels slow. **Task:** record it with the Recorder. **Done when:** you can name the slowest query, the Python function that issued it, and whether it used an index.
3. **Starting state:** the `document_summary` function above in your own app. **Task:** call it as a user without System Manager, then as one with it. **Done when:** the first call returns HTTP 403 and the second returns the summary.
