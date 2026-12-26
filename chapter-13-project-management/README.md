# Chapter 13: Project Management System Development

## 🎯 Learning Objectives

By the end of this chapter, you will be able to:

- **Use** the standard `Project`, `Task`, `Task Depends On` and `Timesheet` DocTypes with their real fields and statuses
- **Recognise** what ERPNext already enforces for tasks, so you do not rewrite it
- **Create** a project with dependent tasks from code
- **Log** time through `Timesheet` with correct permissions
- **Send** a daily overdue digest from a scheduled job
- **Write** a project summary report whose joins do not inflate the numbers

> **Scope.** This chapter is a worked example on standard ERPNext Projects DocTypes. It is
> not one of the three installable project apps; those live under `projects/`. The code
> belongs in your own app, shown here as `myapp/pm/`.

## 📚 Chapter Topics

### 13.1 The Projects Data Model

| Concept | DocType | Key fields (v14/v15) |
|---------|---------|----------------------|
| Project | `Project` | `project_name`, `company` (mandatory), `status`, `percent_complete`, `percent_complete_method`, `expected_start_date`, `expected_end_date`, `estimated_costing`, `customer`, `users` (child table: Project User) |
| Task | `Task` | `subject`, `project`, `status`, `priority`, `exp_start_date`, `exp_end_date`, `expected_time`, `progress`, `type` (Link: Task Type), `parent_task`, `depends_on` (child table) |
| Dependency | `Task Depends On` | `task` (the task that must finish first) |
| Time | `Timesheet` + `Timesheet Detail` | `employee`; rows in `time_logs` with `activity_type`, `from_time`, `to_time`, `hours`, `project`, `task` |
| Assignment | `ToDo` | Created with `assign_to.add`; the assignees are also stored as a JSON list in the document's `_assign` column |

Values that are often guessed wrong:

- `Task.status`: Open, Working, Pending Review, Overdue, Template, Completed, Cancelled. There is no "In Progress".
- `Project.status`: Open, Completed, Cancelled (v15 also has "On hold").
- `Task.priority`: Low, Medium, High, Urgent.
- There is no `assigned_to` field on Task, no `project_manager` field on Project, and no `Time Log` DocType (time is logged with Timesheet).
- The cost estimate is `estimated_costing`; progress is `percent_complete`.

### 13.2 What ERPNext Already Does

Read `erpnext/projects/doctype/task/task.py` before adding logic. The Task controller already:

- **Blocks completion** of a task while any task in `depends_on` is not Completed or Cancelled.
- **Rejects circular dependencies** when a task is saved.
- **Reschedules dependent tasks** when a predecessor's end date moves past their start date.
- **Closes assignments** when a task is completed.
- **Updates the project**: saving a task recalculates `Project.percent_complete` according to `percent_complete_method` (Manual, Task Completion, Task Progress, Task Weight).

A daily scheduled job (`set_tasks_as_overdue`) also sets the status of late tasks to
"Overdue". Project templates, the Gantt and Kanban views, and the *Project Summary* and
*Delayed Tasks Summary* reports are built in as well.

So a "task status API with dependency validation" or a "progress recalculation" function
is not needed. Set `task.status` and save; the controller does the rest.

### 13.3 Creating a Project with Dependent Tasks

`insert()` checks the caller's permissions, so this endpoint needs no extra check: a user
without create permission on Project gets a `PermissionError`.

```python
# myapp/pm/api.py
import frappe
from frappe import _
from frappe.utils import add_days, flt, getdate, nowdate


@frappe.whitelist(methods=["POST"])
def create_project(project_name, tasks, customer=None, start_date=None):
	"""Create a project and a chain of tasks.

	tasks: list of {"subject": str, "days": int}; each task depends on the one before it.
	"""
	tasks = frappe.parse_json(tasks)
	if not tasks:
		frappe.throw(_("At least one task is required."))

	start = getdate(start_date or nowdate())

	project = frappe.new_doc("Project")
	project.project_name = project_name
	project.company = frappe.defaults.get_user_default("Company")
	project.customer = customer
	project.expected_start_date = start
	project.insert()

	previous = None
	for row in tasks:
		days = max(int(row.get("days") or 1), 1)
		task = frappe.new_doc("Task")
		task.subject = row["subject"]
		task.project = project.name
		task.exp_start_date = start
		task.exp_end_date = add_days(start, days - 1)
		if previous:
			task.append("depends_on", {"task": previous})
		task.insert()

		previous = task.name
		start = add_days(task.exp_end_date, 1)

	return project.name
```

`getdate()` turns a string into a `datetime.date`. `nowdate()` and `today()` return
**strings**, so comparing them with a date field, or subtracting them, raises `TypeError`.
Convert first, or use `date_diff(a, b)`.

To assign a task, use the assignment API (it creates the ToDo and the notification):

```python
from frappe.desk.form import assign_to

assign_to.add({"assign_to": ["user@example.com"], "doctype": "Task", "name": task.name})
```

### 13.4 Logging Time

Time belongs in a Timesheet. The example appends to the employee's open draft timesheet
instead of creating and submitting one document per entry; the employee (or their
manager) submits it at the end of the week.

```python
# myapp/pm/api.py (continued)
@frappe.whitelist(methods=["POST"])
def log_time(task, from_time, hours, activity_type, description=None):
	"""Add a time log for the session user's employee record.

	The caller says when the work started. Assuming "it ended now" fails for the second
	entry of a day: ERPNext rejects time logs of one employee that overlap.
	"""
	hours = flt(hours)
	if not 0 < hours <= 24:
		frappe.throw(_("Hours must be between 0 and 24."))

	frappe.has_permission("Task", "read", doc=task, throw=True)

	employee = frappe.db.get_value("Employee", {"user_id": frappe.session.user})
	if not employee:
		frappe.throw(_("No Employee record is linked to your user."))

	draft = frappe.db.get_value("Timesheet", {"employee": employee, "docstatus": 0})
	timesheet = frappe.get_doc("Timesheet", draft) if draft else frappe.new_doc("Timesheet")
	timesheet.employee = employee

	from_time = frappe.utils.get_datetime(from_time)
	timesheet.append(
		"time_logs",
		{
			"activity_type": activity_type,
			"task": task,
			"project": frappe.db.get_value("Task", task, "project"),
			"from_time": from_time,
			"to_time": frappe.utils.add_to_date(from_time, hours=hours),
			"description": description,
		},
	)
	timesheet.save()  # permission-checked; hours are computed from the two times
	return {"timesheet": timesheet.name, "total_hours": timesheet.total_hours}
```

When the timesheet is submitted, ERPNext updates `actual_time` on the task and the
costing fields on the project. Only submitted timesheets (`docstatus = 1`) count.

### 13.5 A Daily Overdue Digest

One email per assignee is better than one per task. The assignees are read from `_assign`.

```python
# hooks.py
scheduler_events = {
	"daily": ["myapp.pm.notifications.send_overdue_digest"],
}
```

```python
# myapp/pm/notifications.py
import frappe
from frappe.utils import escape_html, nowdate


def send_overdue_digest():
	tasks = frappe.get_all(
		"Task",
		filters={
			"status": ["not in", ["Completed", "Cancelled", "Template"]],
			"exp_end_date": ["<", nowdate()],
		},
		fields=["name", "subject", "project", "exp_end_date", "_assign"],
		order_by="exp_end_date asc",
	)

	by_user = {}
	for task in tasks:
		for user in frappe.parse_json(task._assign or "[]"):
			by_user.setdefault(user, []).append(task)

	for user, user_tasks in by_user.items():
		rows = "".join(
			f"<li>{escape_html(t.subject)} (due {t.exp_end_date}, {escape_html(t.project or '-')})</li>"
			for t in user_tasks
		)
		frappe.sendmail(
			recipients=[user],
			subject=f"You have {len(user_tasks)} overdue task(s)",
			message=f"<ul>{rows}</ul>",
		)
```

In a filter, Frappe compares the date column with the string from `nowdate()` in SQL, so
no conversion is needed there. The subject is user-entered text going into an HTML email,
so it is escaped.

For a notification on a single event (a task is completed, a project's end date
changes), configure a **Notification** instead of writing a hook.

### 13.6 A Project Summary Report

A common mistake is to join projects to tasks **and** to timesheet rows in one query.
A project with 10 tasks and 20 time logs then produces 200 rows, and every count and sum
is wrong. Aggregate each child table in its own subquery first, then join the results:

```python
# myapp/pm/report/project_hours/project_hours.py  (Script Report)
import frappe
from frappe import _


def execute(filters=None):
	filters = frappe._dict(filters or {})
	return get_columns(), get_data(filters)


def get_columns():
	return [
		{"label": _("Project"), "fieldname": "project", "fieldtype": "Link", "options": "Project", "width": 200},
		{"label": _("Status"), "fieldname": "status", "fieldtype": "Data", "width": 100},
		{"label": _("% Complete"), "fieldname": "percent_complete", "fieldtype": "Percent", "width": 100},
		{"label": _("Total Tasks"), "fieldname": "total_tasks", "fieldtype": "Int", "width": 100},
		{"label": _("Completed"), "fieldname": "completed_tasks", "fieldtype": "Int", "width": 100},
		{"label": _("Overdue"), "fieldname": "overdue_tasks", "fieldtype": "Int", "width": 100},
		{"label": _("Hours Logged"), "fieldname": "hours_logged", "fieldtype": "Float", "width": 120},
	]


def get_data(filters):
	# The condition text is a constant; the value is passed as a parameter.
	condition = "AND p.status = %(status)s" if filters.get("status") else ""

	return frappe.db.sql(
		f"""
		SELECT
			p.name AS project,
			p.status,
			p.percent_complete,
			COALESCE(t.total_tasks, 0) AS total_tasks,
			COALESCE(t.completed_tasks, 0) AS completed_tasks,
			COALESCE(t.overdue_tasks, 0) AS overdue_tasks,
			COALESCE(ts.hours_logged, 0) AS hours_logged
		FROM `tabProject` p
		LEFT JOIN (
			SELECT
				project,
				COUNT(*) AS total_tasks,
				SUM(status = 'Completed') AS completed_tasks,
				SUM(status NOT IN ('Completed', 'Cancelled', 'Template')
					AND exp_end_date < CURDATE()) AS overdue_tasks
			FROM `tabTask`
			WHERE project IS NOT NULL
			GROUP BY project
		) t ON t.project = p.name
		LEFT JOIN (
			SELECT project, SUM(hours) AS hours_logged
			FROM `tabTimesheet Detail`
			WHERE docstatus = 1 AND project IS NOT NULL
			GROUP BY project
		) ts ON ts.project = p.name
		WHERE p.status != 'Cancelled' {condition}
		ORDER BY p.expected_end_date
		""",
		filters,
		as_dict=True,
	)
```

Notes:

- `SUM(condition)` counts matching rows; this is MariaDB syntax (the default database for ERPNext).
- Raw SQL in a report does not apply user permissions. Access is controlled by the roles on the Report document, so restrict it to roles that may see all projects (for example Projects Manager).
- ERPNext ships a *Project Summary* report. Build your own only when it does not cover the requirement.

## 🛠️ Practical Exercises

Try each exercise yourself first, then compare with the [solutions](SOLUTIONS.md).

### Exercise 13.1: Parallel Tasks

Extend `create_project` so a task can name its predecessors instead of always depending on the previous one.

- **Starting state:** `create_project` from 13.3; each input row gains an optional `after` list of subjects.
- **Acceptance criteria:** tasks B and C can both depend only on A, and D on both B and C; D's start date is the day after the later of B and C ends; an `after` entry that names an unknown subject raises a clear validation error and creates no project (the transaction is rolled back).

### Exercise 13.2: Test the Built-in Dependency Rule

Prove to yourself that no custom transition code is needed.

- **Starting state:** a site with ERPNext; the test setup from Chapter 15.
- **Acceptance criteria:** a test creates task A and task B depending on A, sets B to "Completed" and asserts that saving raises `frappe.ValidationError`; after A is completed, completing B succeeds and B's `progress` is 100.

### Exercise 13.3: Hours per Employee

Add a second report that shows submitted hours per employee for one project.

- **Starting state:** the report from 13.6 and at least two submitted timesheets from different employees.
- **Acceptance criteria:** the report has a mandatory `project` filter; totals match the sum of `hours` on submitted Timesheet Detail rows for that project; draft and cancelled timesheets are excluded; the project value is passed as a query parameter, not formatted into the SQL string.

## 🚀 Best Practices

- **Read the standard controller first.** Much of "project management logic" already exists in `task.py`, `project.py` and `timesheet.py`.
- **Use real statuses and field names.** An invalid Select value is rejected on save.
- **Assignment is a ToDo**, created through `frappe.desk.form.assign_to`.
- **Dates:** convert with `getdate()` before comparing or subtracting in Python.
- **Aggregate before joining** when a report combines two child tables of the same parent.
- **Only submitted timesheets count** towards hours and cost.

## 📖 Further Reading

- [Frappe Framework documentation](https://docs.frappe.io/framework)
- [ERPNext documentation](https://docs.frappe.io/erpnext)
- ERPNext source: `erpnext/projects/doctype/task/task.py`, `erpnext/projects/doctype/project/project.py`, `erpnext/projects/doctype/timesheet/timesheet.py`

## 🎯 Chapter Summary

- ERPNext's Projects module already provides projects, dependent tasks, progress calculation, overdue handling and timesheets.
- Custom code is a thin layer: creating records in bulk, logging time from another interface, digests and reports.
- Correct field names, correct statuses and date handling prevent most runtime errors in this area.
- Reports that combine tasks and time logs must aggregate each side separately.

---

**Next Chapter**: Debugging techniques.
