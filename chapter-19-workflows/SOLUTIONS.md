# Chapter 19: Exercise Solutions

Try each [exercise](README.md) first.

## Exercise 19.1: Two-Level Approval

The example uses a submittable DocType "Expense Request" with a Currency field `amount`, a threshold of 10,000 and the roles Requester, Reviewer and Director. You can build the same workflow in the UI; the script shows every setting:

```python
# myapp/setup_workflow.py
import frappe

STATES = [
    # state, docstatus, role that may edit
    ("Draft", 0, "Requester"),
    ("Pending Review", 0, "Reviewer"),
    ("Pending Director", 0, "Director"),
    ("Approved", 1, "Director"),
]

TRANSITIONS = [
    # from, action, to, role, self approval, condition
    ("Draft", "Submit for Review", "Pending Review", "Requester", 1, None),
    ("Pending Review", "Approve", "Approved", "Reviewer", 0, "doc.amount < 10000"),
    ("Pending Review", "Approve", "Pending Director", "Reviewer", 0, "doc.amount >= 10000"),
    ("Pending Director", "Approve", "Approved", "Director", 0, None),
]


def create_workflow():
    for state in STATES:
        if not frappe.db.exists("Workflow State", state[0]):
            frappe.get_doc({"doctype": "Workflow State", "workflow_state_name": state[0]}).insert()
    for transition in TRANSITIONS:
        if not frappe.db.exists("Workflow Action Master", transition[1]):
            frappe.get_doc(
                {"doctype": "Workflow Action Master", "workflow_action_name": transition[1]}
            ).insert()

    frappe.get_doc(
        {
            "doctype": "Workflow",
            "workflow_name": "Expense Request Approval",
            "document_type": "Expense Request",
            "workflow_state_field": "workflow_state",
            "is_active": 1,
            "send_email_alert": 0,
            "states": [
                {"state": state, "doc_status": str(docstatus), "allow_edit": role}
                for state, docstatus, role in STATES
            ],
            "transitions": [
                {
                    "state": state,
                    "action": action,
                    "next_state": next_state,
                    "allowed": role,
                    "allow_self_approval": self_approval,
                    "condition": condition,
                }
                for state, action, next_state, role, self_approval, condition in TRANSITIONS
            ],
        }
    ).insert()
```

- **The two conditions must not overlap and must leave no gap.** `<` and `>=` cover an amount of exactly 10,000 once.
- **Self approval:** with **Allow Self Approval** off, the document's *owner* does not get the action. The first transition keeps it on, because the requester sends in their own request.
- **DocType permissions still apply.** All three roles need read and write. The two approving roles also need submit, because the last transition submits the document.

To see what a role is offered, ask the server:

```python
from frappe.model.workflow import get_transitions

frappe.set_user("reviewer@example.com")
[t.action for t in get_transitions(frappe.get_doc("Expense Request", "<name>"))]
```

## Exercise 19.2: Fix a Failing Condition

`getdate` and `nowdate` are not among the names available in a condition (§19.5). Use the ones that are:

```python
frappe.utils.get_datetime(doc.schedule_date) > frappe.utils.add_to_date(frappe.utils.now_datetime(), days=-1)
```

Why not simply `>= frappe.utils.now_datetime()`? A date becomes *midnight* of that day, and by the time anybody looks at the document, midnight today is already in the past. The action would be missing for documents dated today. Going back one day fixes that: today passes and yesterday does not.

If the rule matters to the business, also check it in the DocType's `validate`. A workflow condition only hides an action.

## Exercise 19.3: Bulk Approve from Code

```python
import json

import frappe
from frappe.model.workflow import bulk_workflow_approval

names = frappe.get_list(
    "Expense Request",
    filters={"workflow_state": "Pending Review", "amount": ["<", 10000]},
    pluck="name",
    limit=25,
)
bulk_workflow_approval(docnames=json.dumps(names), doctype="Expense Request", action="Approve")
frappe.db.commit()
```

- **From the console,** set the user first: `frappe.set_user("reviewer@example.com")`. The job runs as the user who queued it.
- **Proof that a worker did it:** 25 is above the limit of 19, so Frappe queues the call. The **RQ Job** list shows a job named `frappe.model.workflow._bulk_workflow_action` in the `short` queue. Stop the worker first, and you will see the job wait there while the documents stay pending.
- **A user without the role** can also queue the job, but every document fails in it. The job rolls each one back and writes an Error Log entry, so none is approved. The permission check happens per document, not when the job is queued.
