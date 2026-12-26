"""
ORM Examples - Chapter 6: Mastering the Frappe ORM

Runnable examples for Frappe v15. Everything writes to the ToDo
DocType (part of Frappe itself) and marks its records with a prefix, so the
examples can be run on any development site and cleaned up afterwards.

How to run: copy this file into an installed app (e.g. my_app/orm_examples.py),
then

    bench --site dev.local execute my_app.orm_examples.run_orm_examples

It cannot be run with `python orm_examples.py`: the ORM needs a site
connection, which `bench execute` (or `bench console`) sets up.

Do not run it on a production site.
"""

import time

import frappe
from frappe.query_builder.functions import Count
from frappe.utils import now

PREFIX = "ORM-EXAMPLE"


class ORMExamples:
    # ------------------------------------------------------------------
    # 1. Document operations (hooks and validations run)
    # ------------------------------------------------------------------

    def document_operations(self):
        # Create
        todo = frappe.new_doc("ToDo")
        todo.description = f"{PREFIX} document operations"
        todo.priority = "Medium"
        todo.insert()

        # Read: full document, including child tables
        loaded = frappe.get_doc("ToDo", todo.name)

        # Update through the document: validate/on_update hooks run
        loaded.priority = "High"
        loaded.save()

        # Update one column directly: no hooks, no validation
        frappe.db.set_value("ToDo", todo.name, "status", "Closed")

        # A loaded document does not see direct writes until it is reloaded
        loaded.reload()
        result = {"name": loaded.name, "priority": loaded.priority, "status": loaded.status}

        # Delete (runs on_trash)
        frappe.delete_doc("ToDo", todo.name)
        return result

    # ------------------------------------------------------------------
    # 2. Reading lists
    # ------------------------------------------------------------------

    def query_methods(self):
        filters = {"description": ["like", f"{PREFIX}%"]}

        # get_all: ignores the current user's permissions (internal logic, jobs)
        all_rows = frappe.get_all("ToDo", filters=filters, fields=["name", "status"], limit=20)

        # get_list: applies the current user's permissions (data shown to users)
        permitted_rows = frappe.get_list("ToDo", filters=filters, fields=["name", "status"], limit=20)

        # frappe.db.get_all / frappe.db.get_list are aliases of the two above

        # pluck: a flat list of one column
        names = frappe.get_all("ToDo", filters=filters, pluck="name")

        # get_value: one value (or a tuple / dict) from one row
        first_status = frappe.db.get_value("ToDo", filters, "status", order_by="creation asc")

        # Raw SQL: always pass values as parameters, never format them into the string
        sql_rows = frappe.db.sql(
            """
            SELECT name, status
            FROM `tabToDo`
            WHERE description LIKE %(pattern)s
            ORDER BY creation DESC
            LIMIT 20
            """,
            {"pattern": f"{PREFIX}%"},
            as_dict=True,
        )

        return {
            "get_all": len(all_rows),
            "get_list": len(permitted_rows),
            "pluck": len(names),
            "first_status": first_status,
            "sql": len(sql_rows),
        }

    # ------------------------------------------------------------------
    # 3. Filters, OR conditions, aggregation, query builder
    # ------------------------------------------------------------------

    def advanced_queries(self):
        # AND conditions with operators
        open_high = frappe.get_all(
            "ToDo",
            filters={
                "description": ["like", f"{PREFIX}%"],
                "status": "Open",
                "priority": ["in", ["High", "Medium"]],
            },
            pluck="name",
        )

        # OR conditions go in or_filters (combined with filters using AND)
        high_or_closed = frappe.get_all(
            "ToDo",
            filters={"description": ["like", f"{PREFIX}%"]},
            or_filters={"priority": "High", "status": "Closed"},
            pluck="name",
        )

        # Aggregation with the query builder (parameterised, portable)
        ToDo = frappe.qb.DocType("ToDo")
        by_status = (
            frappe.qb.from_(ToDo)
            .select(ToDo.status, Count(ToDo.name).as_("count"))
            .where(ToDo.description.like(f"{PREFIX}%"))
            .groupby(ToDo.status)
        ).run(as_dict=True)

        return {
            "open_high_or_medium": len(open_high),
            "high_or_closed": len(high_or_closed),
            "by_status": {row.status: row["count"] for row in by_status},
        }

    # ------------------------------------------------------------------
    # 4. Bulk operations
    # ------------------------------------------------------------------

    def bulk_operations(self, count=200):
        # Slow: one INSERT plus validations and hooks per document.
        # This is still the right way for business documents.
        start = time.perf_counter()
        for i in range(count):
            frappe.get_doc({"doctype": "ToDo", "description": f"{PREFIX} doc {i}"}).insert()
        doc_time = time.perf_counter() - start

        # Fast: frappe.db.bulk_insert(doctype, fields, values).
        # No naming, defaults, validation or hooks: you supply every column,
        # including name and the standard columns. Suitable for logs and imports.
        fields = ["name", "creation", "modified", "owner", "modified_by", "docstatus", "status", "priority", "description"]
        timestamp = now()
        user = frappe.session.user
        values = [
            (frappe.generate_hash(length=10), timestamp, timestamp, user, user, 0, "Open", "Low", f"{PREFIX} bulk {i}")
            for i in range(count)
        ]
        start = time.perf_counter()
        frappe.db.bulk_insert("ToDo", fields, values)
        bulk_time = time.perf_counter() - start

        # One UPDATE for many rows: set_value accepts filters instead of a name
        frappe.db.set_value("ToDo", {"description": ["like", f"{PREFIX} bulk%"]}, "priority", "Medium")

        return {"documents_sec": round(doc_time, 3), "bulk_insert_sec": round(bulk_time, 3)}

    # ------------------------------------------------------------------
    # 5. Transactions and savepoints
    # ------------------------------------------------------------------

    def transactions(self):
        """`bench execute` and web requests already run inside one transaction
        that Frappe commits at the end (or rolls back on an exception).

        A savepoint lets you undo part of that transaction and carry on.
        """
        created, failed = [], []
        rows = [
            {"description": f"{PREFIX} savepoint ok"},
            {"description": f"{PREFIX} savepoint bad", "priority": "Not A Priority"},  # fails validation
            {"description": f"{PREFIX} savepoint ok 2"},
        ]

        for i, row in enumerate(rows):
            save_point = f"orm_example_{i}"
            frappe.db.savepoint(save_point)
            try:
                created.append(frappe.get_doc({"doctype": "ToDo", **row}).insert().name)
            except frappe.ValidationError:
                # Undo only this row's writes; earlier rows stay in the transaction
                frappe.db.rollback(save_point=save_point)
                frappe.clear_last_message()
                failed.append(row["description"])

        return {"created": len(created), "failed": len(failed)}

    # ------------------------------------------------------------------
    # 6. Caching
    # ------------------------------------------------------------------

    def caching(self):
        """frappe.cache() works on v14 and v15 (on v15 `frappe.cache` is also
        usable without the call). Use get_value / set_value / delete_value:
        they prefix keys per site and serialise Python objects."""
        key = "orm_example_open_todo_count"
        cache = frappe.cache()

        def open_todo_count():
            cached = cache.get_value(key, expires=True)
            if cached is not None:
                return cached, True
            value = frappe.db.count("ToDo", {"status": "Open"})
            cache.set_value(key, value, expires_in_sec=300)
            return value, False

        cache.delete_value(key)
        first, first_from_cache = open_todo_count()
        second, second_from_cache = open_todo_count()

        # Invalidate whenever the underlying data changes (e.g. in on_update)
        cache.delete_value(key)

        return {"value": first, "first_from_cache": first_from_cache, "second_from_cache": second_from_cache}

    # ------------------------------------------------------------------
    # Cleanup
    # ------------------------------------------------------------------

    def cleanup(self):
        """Delete only the records these examples created."""
        frappe.db.delete("ToDo", {"description": ["like", f"{PREFIX}%"]})


def run_orm_examples():
    """Run every example and print the results. See the module docstring."""
    examples = ORMExamples()
    results = {}
    try:
        results["document_operations"] = examples.document_operations()
        results["bulk_operations"] = examples.bulk_operations()
        results["query_methods"] = examples.query_methods()
        results["advanced_queries"] = examples.advanced_queries()
        results["transactions"] = examples.transactions()
        results["caching"] = examples.caching()
    finally:
        examples.cleanup()

    for name, result in results.items():
        print(f"{name}: {result}")
    return results
