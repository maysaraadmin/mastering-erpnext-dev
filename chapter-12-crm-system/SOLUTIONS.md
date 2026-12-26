# Chapter 12: Exercise Solutions

Try each [exercise](README.md) first.

## Exercise 12.1: Harden the Capture Endpoint

```python
# myapp/crm/api.py
import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.utils import validate_email_address


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=10, seconds=60)
def capture_lead(first_name, email, phone=None, company=None, website=None):
    """Create a Lead from the public contact form."""
    if website:
        # Honeypot: people never see this field. Answer as usual, so a bot learns nothing.
        return {"status": "received"}

    email = validate_email_address(email, throw=True)
    if not (first_name or "").strip():
        frappe.throw(_("Name is required."))

    # Existing lead: do nothing, and answer exactly as for a new one.
    if not frappe.db.exists("Lead", {"email_id": email}):
        lead = frappe.new_doc("Lead")
        lead.first_name = first_name.strip()[:140]
        lead.email_id = email
        lead.mobile_no = phone
        lead.company_name = company
        if frappe.db.exists("Lead Source", "Website"):
            lead.source = "Website"
        lead.insert(ignore_permissions=True)

    return {"status": "received"}
```

In the form, hide the field with CSS instead of `type="hidden"`, which many bots skip:

```html
<div style="position: absolute; left: -9999px" aria-hidden="true">
    <label>Website <input name="website" tabindex="-1" autocomplete="off"></label>
</div>
```

`aria-hidden` and `tabindex="-1"` keep people who use a screen reader or the keyboard out of the trap.

To check the rate limit, send 11 requests. The eleventh returns HTTP 429:

```bash
for i in $(seq 11); do
  curl -s -o /dev/null -w "%{http_code}\n" -X POST \
    http://<site>:8000/api/method/myapp.crm.api.capture_lead \
    -d "first_name=Bot&email=bot@example.com&website=x"
done
```

The honeypot check is inside the function, so trapped requests count towards the limit too.

## Exercise 12.2: Score Recent Activity

```python
# myapp/crm/scoring.py
import frappe
from frappe.utils import add_days, now_datetime

SOURCE_POINTS = {"Reference": 30, "Website": 20, "Advertisement": 15, "Cold Calling": 10}


def set_lead_score(doc, method=None):
    """Profile completeness, source quality and recent activity."""
    score = 0
    score += 10 if doc.email_id else 0
    score += 10 if doc.mobile_no else 0
    score += 15 if doc.company_name else 0
    score += SOURCE_POINTS.get(doc.source, 5)
    score += get_activity_points(doc)
    doc.custom_lead_score = score


def get_activity_points(doc):
    if doc.is_new():
        return 0  # nothing can be linked to it yet, so save the query
    recent = frappe.db.count(
        "Communication",
        {
            "reference_doctype": "Lead",
            "reference_name": doc.name,
            "communication_type": "Communication",
            "communication_date": [">=", add_days(now_datetime(), -30)],
        },
    )
    return min(recent * 5, 20)
```

```python
# myapp/tests/test_lead_score.py
import frappe
from frappe.tests.utils import FrappeTestCase


class TestLeadScore(FrappeTestCase):
    def add_communications(self, lead, count):
        for i in range(count):
            frappe.get_doc(
                {
                    "doctype": "Communication",
                    "communication_type": "Communication",
                    "communication_medium": "Phone",
                    "subject": f"Call {i}",
                    "content": "Called",
                    "reference_doctype": "Lead",
                    "reference_name": lead.name,
                }
            ).insert()

    def score_after(self, count):
        lead = frappe.get_doc({"doctype": "Lead", "first_name": "Score Test"}).insert()
        base = lead.custom_lead_score
        self.add_communications(lead, count)
        lead.reload()
        lead.save()
        return lead.custom_lead_score - base

    def test_activity_points(self):
        for count, points in ((0, 0), (1, 5), (5, 20)):
            with self.subTest(communications=count):
                self.assertEqual(self.score_after(count), points)
```

The score changes only when the Lead is saved. It also does not *fall* by itself when a communication gets older than 30 days. If the sales team sorts by score, recalculate the open leads in a daily job.

## Exercise 12.3: Replace Code with Configuration

1. Delete `on_opportunity_update` and its `doc_events` entry, then run `bench --site <site> clear-cache`.
2. Create a **Notification** with these values:

| Field | Value |
|---|---|
| Subject | `Opportunity {{ doc.name }} reached Proposal stage` |
| Document Type | Opportunity |
| Send Alert On | Value Change |
| Value Changed | `sales_stage` |
| Condition | `doc.sales_stage == "Proposal/Price Quote"` |
| Channel | Email |
| Recipients | Receiver By Role: Sales Manager |
| Message | `{{ (doc.customer_name or doc.party_name) \| e }}: {{ doc.get_formatted("opportunity_amount") }}` |

- **Value Change** compares with the saved document, just as `has_value_changed` did, so saving again without a new stage sends nothing.
- **The condition** limits it to one stage. Without it, every stage change sends an email.
- **One email, not one per manager:** Email Queue gets one row, with a recipient line for each manager.
- An outgoing Email Account must exist.

To ship the rule with your app, export it as a fixture:

```python
# hooks.py
fixtures = [
    {"dt": "Notification", "filters": [["name", "=", "Opportunity reached Proposal stage"]]},
]
```
