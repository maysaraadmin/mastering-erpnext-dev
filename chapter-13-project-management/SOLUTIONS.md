# Chapter 13: Exercise Solutions

Try each [exercise](README.md) first.

## Exercise 13.1: Parallel Tasks

```python
# myapp/pm/api.py
import frappe
from frappe import _
from frappe.utils import add_days, getdate, nowdate


@frappe.whitelist(methods=["POST"])
def create_project(project_name, tasks, start_date=None, customer=None):
    """Create a project with dependent tasks.

    tasks: list of {"subject": str, "days": int, "after": [subjects]}.
    Without "after", a task follows the previous row. "after": [] starts with the project.
    """
    tasks = frappe.parse_json(tasks)
    if not tasks:
        frappe.throw(_("At least one task is required."))
    predecessors = get_predecessors(tasks)

    start = getdate(start_date or nowdate())

    project = frappe.new_doc("Project")
    project.project_name = project_name
    project.company = frappe.defaults.get_user_default("Company")
    project.customer = customer
    project.expected_start_date = start
    project.insert()

    created = {}
    for row in tasks:
        depends_on = [created[subject] for subject in predecessors[row["subject"]]]
        task_start = max((add_days(t.exp_end_date, 1) for t in depends_on), default=start)
        days = max(int(row.get("days") or 1), 1)

        task = frappe.new_doc("Task")
        task.subject = row["subject"]
        task.project = project.name
        task.exp_start_date = task_start
        task.exp_end_date = add_days(task_start, days - 1)
        for predecessor in depends_on:
            task.append("depends_on", {"task": predecessor.name})
        task.insert()
        created[task.subject] = task

    return project.name


def get_predecessors(tasks):
    """Map each subject to its predecessors. Raises before anything is created."""
    result = {}
    previous = None
    for row in tasks:
        subject = row["subject"]
        if subject in result:
            frappe.throw(_("Task {0} is listed twice.").format(subject))
        after = row.get("after")
        if after is None:
            after = [previous] if previous else []
        for name in after:
            if name not in result:
                frappe.throw(
                    _("Task {0}: predecessor {1} must be listed before it.").format(subject, name)
                )
        result[subject] = after
        previous = subject
    return result
```

```python
create_project(
    "Office move",
    [
        {"subject": "A", "days": 2},
        {"subject": "B", "days": 3, "after": ["A"]},
        {"subject": "C", "days": 5, "after": ["A"]},
        {"subject": "D", "days": 1, "after": ["B", "C"]},
    ],
    start_date="2030-01-01",
)
# A: 1-2 Jan, B: 3-5 Jan, C: 3-7 Jan, D: 8 Jan
```

- **All checks run before the first insert,** so no half-built project can exist. Even if a later insert fails, the request's transaction is rolled back, because the code never commits.
- **A predecessor must appear earlier in the list.** This one rule also makes circular dependencies impossible, without any graph code.

## Exercise 13.2: Test the Built-in Dependency Rule

```python
# myapp/tests/test_task_dependency.py
import frappe
from frappe.tests.utils import FrappeTestCase


class TestTaskDependency(FrappeTestCase):
    def make_task(self, subject, depends_on=None):
        task = frappe.new_doc("Task")
        task.subject = subject
        if depends_on:
            task.append("depends_on", {"task": depends_on})
        return task.insert()

    def complete(self, name):
        task = frappe.get_doc("Task", name)
        task.status = "Completed"
        task.save()
        return task

    def test_task_waits_for_its_dependency(self):
        a = self.make_task("Dependency A")
        b = self.make_task("Dependency B", depends_on=a.name)

        with self.assertRaises(frappe.ValidationError):
            self.complete(b.name)
        self.assertEqual(frappe.db.get_value("Task", b.name, "status"), "Open")

        self.complete(a.name)
        self.assertEqual(self.complete(b.name).progress, 100)
```

`complete` loads the task again each time. Reusing the `b` object after the failed save would test a document with a leftover status, not what is in the database.

## Exercise 13.3: Hours per Employee

Create a Script Report "Project Hours by Employee" in your app, with Reference DocType *Timesheet* and only the roles that may see everybody's hours.

```python
# myapp/pm/report/project_hours_by_employee/project_hours_by_employee.py
import frappe
from frappe import _


def execute(filters=None):
    filters = frappe._dict(filters or {})
    if not filters.project:
        frappe.throw(_("Please select a project."))
    return get_columns(), get_data(filters)


def get_columns():
    return [
        {"label": _("Employee"), "fieldname": "employee", "fieldtype": "Link", "options": "Employee", "width": 150},
        {"label": _("Name"), "fieldname": "employee_name", "fieldtype": "Data", "width": 200},
        {"label": _("Hours"), "fieldname": "hours", "fieldtype": "Float", "width": 100},
    ]


def get_data(filters):
    return frappe.db.sql(
        """
        SELECT t.employee, t.employee_name, SUM(d.hours) AS hours
        FROM `tabTimesheet Detail` d
        INNER JOIN `tabTimesheet` t ON t.name = d.parent
        WHERE t.docstatus = 1 AND d.project = %(project)s
        GROUP BY t.employee, t.employee_name
        ORDER BY hours DESC
        """,
        filters,
        as_dict=True,
    )
```

```javascript
// project_hours_by_employee.js
frappe.query_reports["Project Hours by Employee"] = {
    filters: [
        { fieldname: "project", label: __("Project"), fieldtype: "Link", options: "Project", reqd: 1 },
    ],
};
```

- **Read the project from the row (`d.project`),** not from the Timesheet header. One timesheet can hold work for several projects.
- `docstatus = 1` leaves out drafts (0) and cancelled timesheets (2).
- `reqd` in the filter works only in the browser. The check in `execute` also covers API calls and scheduled emails.
