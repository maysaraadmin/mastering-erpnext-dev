# Chapter 12: CRM System Development

## 🎯 Learning Objectives

By the end of this chapter, you will be able to:

- **Map** CRM requirements onto the standard `Lead`, `Opportunity`, `Customer` and `Communication` DocTypes
- **Capture** leads from a public form without leaking data or creating duplicates
- **Extend** `Lead` with a custom field and keep it up to date from a document event
- **Convert** leads with ERPNext's own mappers instead of copying fields by hand
- **Automate** assignment and notifications with built-in tools before writing code
- **Report** on the pipeline while respecting permissions

> **Scope.** This chapter is a worked example on standard ERPNext CRM DocTypes. It is not
> one of the three installable project apps; those live under `projects/`. The code
> belongs in your own app, shown here as `myapp/crm/`.

## 📚 Chapter Topics

### 12.1 The CRM Data Model You Already Have

| Concept | DocType | Key fields (v14/v15) |
|---------|---------|----------------------|
| Unqualified contact | `Lead` | `first_name`, `lead_name`, `email_id`, `mobile_no`, `company_name`, `source` (Link: Lead Source), `status`, `qualification_status`, `lead_owner` |
| Potential deal | `Opportunity` | `opportunity_from` ("Lead" or "Customer"), `party_name`, `sales_stage` (Link: Sales Stage), `expected_closing`, `opportunity_amount`, `probability`, `status` |
| Buyer | `Customer` | `customer_name`, `customer_type`, `customer_group`, `territory`, `lead_name` |
| Call, email, meeting | `Communication` | `communication_medium`, `sent_or_received`, `reference_doctype`, `reference_name` |
| Who works on it | `ToDo` | Created by assignment, not a field on the document |

Values that are often guessed wrong:

- `Lead.status` is one of: Lead, Open, Replied, Opportunity, Quotation, Lost Quotation, Interested, Converted, Do Not Contact.
- `Opportunity.status` is one of: Open, Quotation, Converted, Lost, Replied, Closed. The pipeline stage is the separate `sales_stage` field.
- There is no `lead_score`, `lead_stage` or `last_contact_date` field. If you need one, add a Custom Field (12.3).

### 12.2 Public Lead Capture

A web form that creates leads is a guest endpoint, so the rules from Chapter 11 apply:
rate limit, validate, and choose every stored value on the server.

One more rule is specific to this case: the response must not reveal whether an email is
already in your CRM, and a guest must not be able to change an existing lead.

```python
# myapp/crm/api.py
import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.utils import validate_email_address


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=10, seconds=60)
def capture_lead(first_name, email, phone=None, company=None):
	"""Create a Lead from the public contact form."""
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

`ignore_permissions=True` is correct here because a guest has no role that can create a
Lead, and the function controls every field that is written. `source` and `status` are
never taken from the request.

For a form with no custom logic, the built-in **Web Form** on `Lead` needs no code at all.

### 12.3 Lead Scoring with a Custom Field

`Lead` has no score field, so the app adds one. Create it when the app is installed:

```python
# myapp/install.py  (hooks.py: after_install = "myapp.install.after_install")
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def after_install():
	create_custom_fields(
		{
			"Lead": [
				{
					"fieldname": "custom_lead_score",
					"label": "Lead Score",
					"fieldtype": "Int",
					"insert_after": "qualification_status",
					"read_only": 1,
				}
			]
		}
	)
```

Compute the score in `validate`, so it is saved with the document and costs no extra
query or write:

```python
# hooks.py
doc_events = {
	"Lead": {"validate": "myapp.crm.scoring.set_lead_score"},
}
```

```python
# myapp/crm/scoring.py
SOURCE_POINTS = {"Reference": 30, "Website": 20, "Advertisement": 15, "Cold Calling": 10}


def set_lead_score(doc, method=None):
	"""Profile completeness plus source quality. The weights are a business decision."""
	score = 0
	score += 10 if doc.email_id else 0
	score += 10 if doc.mobile_no else 0
	score += 15 if doc.company_name else 0
	score += SOURCE_POINTS.get(doc.source, 5)
	doc.custom_lead_score = score
```

The keys of `SOURCE_POINTS` must be names of **Lead Source** records on your site; check
them under *CRM > Lead Source* and adjust.

### 12.4 Converting Leads: Use the Mappers

ERPNext already knows how to turn a Lead into an Opportunity or a Customer, including the
field mapping and the back-links. The buttons on the Lead form call these functions:

- `erpnext.crm.doctype.lead.lead.make_opportunity`
- `erpnext.crm.doctype.lead.lead.make_customer`
- `erpnext.crm.doctype.lead.lead.make_quotation`

Each returns an **unsaved** mapped document. Call them from your own code when you need
conversion in an API or a background job:

```python
# myapp/crm/api.py (continued)
from erpnext.crm.doctype.lead.lead import make_opportunity


@frappe.whitelist(methods=["POST"])
def convert_lead(lead, opportunity_amount=None, expected_closing=None):
	"""Create an Opportunity from a Lead."""
	frappe.has_permission("Lead", "write", doc=lead, throw=True)

	opportunity = make_opportunity(lead)  # opportunity_from = "Lead", party_name = lead
	opportunity.opportunity_amount = frappe.utils.flt(opportunity_amount)
	opportunity.expected_closing = expected_closing or frappe.utils.add_days(frappe.utils.nowdate(), 30)
	opportunity.insert()  # the caller needs create permission on Opportunity
	return opportunity.name
```

Do not set `lead.status = "Converted"` yourself. ERPNext updates the Lead's status when
the Opportunity, Quotation or Customer is saved.

### 12.5 Automation: Configuration First

Before writing a hook, check whether a built-in tool already does the job:

| Requirement | Built-in tool |
|-------------|---------------|
| Distribute new leads among the sales team | **Assignment Rule** (Round Robin, Load Balancing or Based on Field) |
| Email the manager when an opportunity reaches a stage | **Notification** on Opportunity, event "Value Change" on `sales_stage` |
| Require approval for large discounts | **Workflow** |
| Push data to another system on save | **Webhook** |

Write code only for what these cannot express. Two patterns that come up often:

**Assign a follow-up from code.** Assignment in Frappe is a `ToDo` created through
`assign_to.add`; there is no `assigned_to` field to set.

```python
# myapp/crm/automation.py
import frappe
from frappe.desk.form import assign_to


def assign_follow_up(lead_name, user):
	assign_to.add(
		{
			"assign_to": [user],
			"doctype": "Lead",
			"name": lead_name,
			"description": "Call the new lead within one working day",
		}
	)
```

**React to a stage change.** `has_value_changed` compares against the value loaded from
the database, so the handler only acts on a real transition:

```python
# hooks.py
doc_events = {
	"Opportunity": {"on_update": "myapp.crm.automation.on_opportunity_update"},
}
```

```python
# myapp/crm/automation.py (continued)
from frappe.utils.user import get_users_with_role


def on_opportunity_update(doc, method=None):
	if not doc.has_value_changed("sales_stage") or doc.sales_stage != "Proposal/Price Quote":
		return
	managers = get_users_with_role("Sales Manager")
	if managers:
		frappe.sendmail(
			recipients=managers,
			subject=f"Opportunity {doc.name} reached Proposal stage",
			message=frappe.utils.escape_html(f"{doc.customer_name or doc.party_name}: {doc.opportunity_amount}"),
		)
```

`frappe.sendmail` queues the email, so this does not slow the save down. Add a comment to
the timeline with `doc.add_comment("Comment", "text")`: the first argument is the comment
type, the second is the text.

### 12.6 Logging a Call or Meeting

Calls and meetings are `Communication` records linked to the Lead. The medium goes in
`communication_medium`; `communication_type` stays "Communication".

```python
# myapp/crm/api.py (continued)
@frappe.whitelist(methods=["POST"])
def log_communication(lead, medium, subject, content, direction="Sent"):
	"""Log a phone call, meeting or visit against a Lead."""
	frappe.has_permission("Lead", "write", doc=lead, throw=True)

	comm = frappe.new_doc("Communication")
	comm.communication_type = "Communication"
	comm.communication_medium = medium   # Email, Chat, Phone, SMS, Event, Meeting, Visit, Other
	comm.sent_or_received = direction    # Sent or Received
	comm.subject = subject
	comm.content = content
	comm.reference_doctype = "Lead"
	comm.reference_name = lead
	comm.insert()  # Select fields are validated; an invalid medium is rejected
	return comm.name
```

`content` is a Text Editor field. Frappe sanitises HTML in it on save, and the desk
timeline renders it; if you show lead data on a page of your own, insert it with
`textContent`, not `innerHTML` (see 11.6). Lead names and messages come from a public form.

### 12.7 A Pipeline Summary That Respects Permissions

`frappe.get_all` and `frappe.db.sql` ignore permissions. A whitelisted method that uses
them shows the whole pipeline to any logged-in user, including portal users. Use
`frappe.get_list`, which applies role and user permissions and raises if the user cannot
read the DocType at all:

```python
# myapp/crm/dashboard.py
import frappe
from frappe.utils import get_first_day, get_last_day, nowdate


@frappe.whitelist()
def get_pipeline_summary(from_date=None, to_date=None):
	from_date = from_date or get_first_day(nowdate())
	to_date = to_date or get_last_day(nowdate())
	period = ["between", [from_date, to_date]]

	return {
		"leads_by_source": frappe.get_list(
			"Lead",
			filters={"creation": period},
			fields=["source", "count(name) as count"],
			group_by="source",
			order_by="count desc",
		),
		"open_by_stage": frappe.get_list(
			"Opportunity",
			filters={"status": "Open"},
			fields=["sales_stage", "count(name) as count", "sum(opportunity_amount) as value"],
			group_by="sales_stage",
			order_by="value desc",
		),
	}
```

For a report that users open from the desk, build a Script Report or Query Report
(Chapter 46) instead: reports get role permissions, filters, export and charts for free.
ERPNext also ships *Sales Pipeline Analytics*, *Lead Details* and *Lost Opportunity*
reports; check them before building your own.

## 🛠️ Practical Exercises

Try each exercise yourself first, then compare with the [solutions](SOLUTIONS.md).

### Exercise 12.1: Harden the Capture Endpoint

Add a honeypot field to `capture_lead`: a `website` argument that real users leave empty.

- **Starting state:** `capture_lead` from 12.2 in your app; a site with ERPNext installed.
- **Acceptance criteria:** a POST with `website` filled creates no Lead and still returns `{"status": "received"}`; posting the same email twice creates one Lead and both responses are identical; the eleventh request within a minute from one IP is rejected by the rate limiter.

### Exercise 12.2: Score Recent Activity

Extend the lead score with up to 20 points for communications in the last 30 days.

- **Starting state:** the custom field and `set_lead_score` from 12.3.
- **Acceptance criteria:** the score rises by 5 per Communication linked to the Lead (maximum 20) after the Lead is saved; saving a Lead runs at most one extra query (check with the Recorder, Chapter 16); a test covers 0, 1 and 5 communications.

### Exercise 12.3: Replace Code with Configuration

Remove `on_opportunity_update` and get the same result with a **Notification**.

- **Starting state:** the hook from 12.5 working on your site.
- **Acceptance criteria:** the hook and its `doc_events` entry are deleted; changing `sales_stage` to "Proposal/Price Quote" queues exactly one email to users with the Sales Manager role; saving the Opportunity again without changing the stage queues none.

## 🚀 Best Practices

- **Use the standard DocTypes and field names.** Check the DocType in the desk (*Customize Form*) before writing a field name in code.
- **Use the mappers** (`make_opportunity`, `make_customer`, `make_quotation`) for conversions.
- **Configuration before code:** Assignment Rule, Notification, Workflow, Webhook.
- **Guest endpoints** return a constant response, write only server-chosen values, and are rate limited.
- **Every whitelisted method checks permission** on the document it touches, or uses `frappe.get_list`.
- **Custom fields** are created in code (`create_custom_fields`) or shipped as fixtures, never by hand on production.

## 📖 Further Reading

- [Frappe Framework documentation](https://docs.frappe.io/framework)
- [ERPNext documentation](https://docs.frappe.io/erpnext)
- ERPNext source: `erpnext/crm/doctype/lead/lead.py` and `erpnext/crm/doctype/opportunity/opportunity.py`

## 🎯 Chapter Summary

- ERPNext's CRM module already models leads, opportunities and communications; a CRM project is mostly extension, not construction.
- Public lead capture is a security boundary: constant responses, no updates, rate limits.
- Conversions go through ERPNext's mappers so links and statuses stay consistent.
- Assignment, notifications and approvals are configuration; hooks are for the remainder.

---

**Next Chapter**: Project management with tasks, dependencies and timesheets.
