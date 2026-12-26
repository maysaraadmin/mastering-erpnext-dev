# Chapter 27: Real-Time Updates, UI Patterns, and Form Interactions

## Real-Time Updates with SocketIO

Frappe uses SocketIO (WebSocket protocol) to push updates from the server to all connected clients without requiring a page refresh.

### Architecture

```
Client ↔ SocketIO Server ↔ Redis ↔ Web Server / Workers
```

Python publishes events to Redis. The Node.js SocketIO server subscribes to Redis and pushes each event to the browsers in the event's **room**.

### Rooms: Who Receives an Event

`frappe.publish_realtime()` chooses the room from its arguments:

| Argument | Who receives it |
|----------|-----------------|
| `user="jane@example.com"` | Only that user's browser sessions |
| `doctype=..., docname=...` | Only clients that have this document open (the form subscribes automatically, and the subscription is permission-checked) |
| `room="..."` | An explicit room |
| *(none of these)* | Every connected Desk (System) user; portal users and guests receive nothing |

Always pass `user` or `doctype`/`docname` unless the message is genuinely for everybody. A site-wide event tells every Desk user that something happened and exposes whatever you put in the message.

### Server-Side: Publishing Events

Publish from server code that already runs with the right permissions — a document event, a background job — not from a whitelisted function that lets any caller broadcast arbitrary events.

```python
# hooks.py
doc_events = {
    "Sales Invoice": {
        "on_submit": "your_app.events.notify_invoice_submitted",
    }
}
```

```python
# your_app/events.py
import frappe

def notify_invoice_submitted(doc, method):
    # 1. Tell everyone who has this invoice open
    frappe.publish_realtime(
        event="invoice_submitted",
        message={"name": doc.name},
        doctype=doc.doctype,
        docname=doc.name,
        after_commit=True,   # do not announce a change that may still be rolled back
    )

    # 2. Tell the person who created it, wherever they are in the desk
    frappe.publish_realtime(
        event="invoice_submitted_for_owner",
        message={"name": doc.name, "customer": doc.customer},
        user=doc.owner,
        after_commit=True,
    )
```

### Client-Side: Listening for Events

The event name is an exact string: the client must listen for precisely what the server publishes.

```javascript
frappe.ui.form.on("Sales Invoice", {
    refresh(frm) {
        // refresh runs many times; remove the previous listener before adding one
        frappe.realtime.off("invoice_submitted");
        frappe.realtime.on("invoice_submitted", (data) => {
            if (data.name === frm.doc.name && !frm.is_dirty()) {
                frm.reload_doc();
            }
        });
    },
});
```

A listener that should work on every page goes in your app bundle (Chapter 23):

```javascript
frappe.realtime.on("invoice_submitted_for_owner", (data) => {
    frappe.show_alert({
        message: __("Invoice {0} for {1} was submitted", [data.name, data.customer]),
        indicator: "green",
    });
});
```

Use the `frm` passed to the handler. The global `cur_frm` is `null` when no form is open and may point at a different form than the one your event is about.

### Progress of a Long-Running Job

```python
for i, row in enumerate(rows, start=1):
    process(row)
    frappe.publish_progress(i * 100 / len(rows), title="Importing", description=row.name)
```

`frappe.publish_progress` shows a progress dialog in the browser of the user who started the job.

### Common Real-Time Use Cases

- **Collaborative workflows**: Notify team members about updates to shared tasks
- **Status tracking**: Automatically update UI when document status changes
- **Notifications**: Alert users about new messages, approvals, or system events
- **Progress indicators**: Show background job progress in real time

---

## Unsaved Changes and Reacting to Every Form

### Unsaved-changes warning

You do not need to write a "form guard". The standard form already registers a `beforeunload` listener while a document has unsaved changes, so the browser asks for confirmation before the tab is closed or reloaded. (Browsers show their own generic text; custom messages are ignored.)

### Running code for every DocType

`frappe.ui.form.on()` takes an exact DocType name. There is no `"*"` wildcard — a handler registered under `"*"` is simply never called. To react to every form, listen to the events the form triggers on `document`:

```javascript
// in your app bundle
$(document).on("form-refresh", (e, frm) => {
    // runs after every refresh of any form
    if (frm.doc.docstatus === 2) {
        frm.dashboard.set_headline_alert(__("This document is cancelled"), "red");
    }
});
```

Handlers registered with `frappe.ui.form.on("Sales Order", {...})` are **added** to the ones already registered for that DocType; they do not replace them.

---

## Custom Buttons

### Basic Syntax

```javascript
frm.add_custom_button(label, callback, group);
```

### Examples

```javascript
frappe.ui.form.on("Lead", {
    refresh: function(frm) {
        // Simple button
        if (!frm.is_new() && !frm.doc.is_customer) {
            frm.add_custom_button(__("Create Customer"), function() {
                frappe.model.open_mapped_doc({
                    method: "your_app.crm.lead.make_customer",
                    frm: frm
                });
            }, __("Create"));
        }
        
        // Multiple buttons in groups
        frm.add_custom_button(__("Customer"), () => frm.trigger("make_customer"), __("Create"));
        frm.add_custom_button(__("Opportunity"), () => frm.trigger("make_opportunity"), __("Create"));
        frm.add_custom_button(__("Gantt Chart"), () => frappe.set_route("List", "Task", "Gantt"), __("View"));
        
        // Button with confirmation
        frm.add_custom_button(__("Delete"), function() {
            frappe.confirm(__("Are you sure?"), function() {
                // Delete logic
            });
        });
    }
});
```

### `frm.custom_make_buttons`

Maps DocType names to custom button labels for the "Make" button:

```javascript
frappe.ui.form.on("Material Request", {
    setup: function(frm) {
        frm.custom_make_buttons = {
            "Stock Entry": "Issue Material",
            "Purchase Order": "Purchase Order",
            "Work Order": "Work Order",
        };
    },
    
    refresh: function(frm) {
        if (frm.doc.docstatus === 1) {
            frm.add_custom_button(__("Issue Material"), function() {
                frm.events.make_stock_entry(frm);
            }, __("Create"));
        }
    }
});
```

Priority order when `make_new()` is called:
1. `frm.make_methods[doctype]` (highest)
2. `frm.custom_make_buttons[doctype]` (medium)
3. Default behavior (lowest)

---

## Dialogs

### Basic Dialog

```javascript
const dialog = new frappe.ui.Dialog({
    title: __("Select Customer"),
    fields: [
        {
            fieldtype: "Link",
            label: __("Customer"),
            options: "Customer",
            fieldname: "customer",
            reqd: 1
        }
    ],
    primary_action: function({ customer }) {
        // Use customer value
        dialog.hide();
    },
    primary_action_label: __("Select")
});

dialog.show();
```

### Dialog with Multiple Fields

```javascript
const dialog = new frappe.ui.Dialog({
    title: __("Create Link"),
    fields: [
        {
            fieldtype: "Link",
            label: __("Customer"),
            options: "Customer",
            fieldname: "customer",
            reqd: 1
        },
        { fieldtype: "Column Break" },
        {
            fieldtype: "Date",
            label: __("Date"),
            fieldname: "date",
            default: frappe.datetime.get_today()
        }
    ],
    primary_action: function(values) {
        frappe.call({
            method: "your_app.api.create_link",
            args: values,
            callback: function() { dialog.hide(); }
        });
    }
});

dialog.show();
```

### Dialog with Table

```javascript
const dialog = new frappe.ui.Dialog({
    title: __("Select Items"),
    fields: [
        {
            fieldname: "items",
            fieldtype: "Table",
            fields: [
                { fieldtype: "Check", fieldname: "select", in_list_view: 1 },
                { fieldtype: "Link", fieldname: "item_code", options: "Item", in_list_view: 1 },
                { fieldtype: "Float", fieldname: "qty", in_list_view: 1 }
            ],
            data: items_data
        }
    ],
    primary_action: function(values) {
        const selected = values.items.filter(item => item.select);
        // Process selected items
        dialog.hide();
    }
});

dialog.show();
```

### `frappe.prompt` (Quick Input Dialog)

```javascript
frappe.prompt([
    {
        fieldname: "new_name",
        label: __("New Name"),
        fieldtype: "Data",
        reqd: 1
    }
], function(values) {
    frappe.call({
        method: "your_app.api.rename_document",
        args: { old_name: frm.doc.name, new_name: values.new_name },
        callback: function() { frm.reload_doc(); }
    });
}, __("Rename Document"), __("Rename"));
```

### Dialog Best Practices

- Mark required fields with `reqd: 1`
- Provide default values where sensible
- Always call `dialog.hide()` after successful action
- Handle errors in the callback
- Use `__()` for all user-facing strings (translation)

---

## Notifications

Frappe Notifications are automated messaging rules that send emails, SMS, Slack messages, or system notifications when document events occur.

### Creating a Notification

Open the **Notification** list (type "Notification" in the search bar) → New

Required fields:
- Document Type
- Event (New, Save, Submit, Cancel, Value Change, Days Before, Days After, Method)
- Channel (Email, SMS, Slack, System Notification)
- Subject
- Message (Jinja2 template)
- Recipients

### Events

| Event | Trigger | Use Case |
|-------|---------|----------|
| New | after_insert | Welcome emails, confirmations |
| Save | on_update | General updates |
| Submit | on_submit | Submission confirmations |
| Cancel | on_cancel | Cancellation notices |
| Value Change | on_change | Status change alerts |
| Days Before | Scheduler (daily) | Reminders |
| Days After | Scheduler (daily) | Follow-ups |
| Method | Method execution | Custom triggers |

### Conditions

```python
# Simple field comparison
doc.status == "Open"

# Multiple conditions
doc.status == "Open" and doc.priority == "High"

# List check
doc.status in ["Open", "Pending", "In Progress"]

# Child table check (len() and sum() are not available here, and doc.items is a dict method)
doc.get("items")
```

### Jinja Templates

```jinja
{# Subject #}
Order {{ doc.name }} - {{ doc.status }}

{# Message body #}
<h3>Order Notification</h3>
<p>Dear Customer,</p>
<p>Your order <strong>{{ doc.name }}</strong> has been {{ doc.status }}.</p>

<h4>Order Details:</h4>
<ul>
    <li>Customer: {{ doc.customer }}</li>
    <li>Total: {{ doc.grand_total }}</li>
    <li>Date: {{ doc.transaction_date }}</li>
</ul>

{% if doc.status == "Open" and doc.priority == "High" %}
    <p style="color: red;">URGENT: High priority order!</p>
{% endif %}

{% for item in doc.items %}
    <li>{{ item.item_code }} - {{ item.qty }} x {{ item.rate }}</li>
{% endfor %}

{% if comments %}
    <p>Last comment: {{ comments[-1].comment }} by {{ comments[-1].by }}</p>
{% endif %}
```

### Notification Lifecycle

Notifications are **skipped** when:
- `frappe.flags.in_import` is True and `frappe.flags.mute_emails` is True
- `frappe.flags.in_patch` is True
- `frappe.flags.in_install` is True
- Notification is disabled
- Condition evaluates to False
- For Value Change: value didn't actually change
- Notification already executed in this transaction

### Set Property After Alert

You can update a field after the notification is sent:

```
Set Property After Alert: notification_sent
Value: 1
```

This sets `doc.notification_sent = 1` after the notification fires, preventing duplicate sends.

---

## Common UI Patterns

### Reload document after action

```javascript
frappe.call({
    method: "your_app.module.do_something",
    args: { name: frm.doc.name },
    callback: function(r) {
        frm.reload_doc();
    }
});
```

### Show alert after action

```javascript
frappe.show_alert({
    message: __("Action completed successfully"),
    indicator: "green"
}, 5);
```

### Navigate to another form

```javascript
frappe.set_route("Form", "Customer", "CUST-001");
frappe.set_route("List", "User");
```

### Refresh a specific field

```javascript
frm.set_value("status", "Active");
frm.refresh_field("status");
```

### Disable/enable a field

```javascript
frm.set_df_property("field_name", "read_only", 1);
frm.set_df_property("field_name", "read_only", 0);
```


---

## Adding Comments Programmatically

### `doc.add_comment()`

```python
doc = frappe.get_doc("Sales Order", "SO-0001")
comment = doc.add_comment("Comment", "Order reviewed and approved")
```

### Comment Types

| Type | Use Case |
|---|---|
| `Comment` | User notes, discussions |
| `Info` | System/integration logs |
| `Workflow` | Workflow state changes |
| `Assigned` | Task assignments |
| `Assignment Completed` | Assignment completion |
| `Attachment` | File uploads |
| `Attachment Removed` | File deletions |
| `Shared` / `Unshared` | Document sharing |
| `Bot` | Automated messages |
| `Edit` | Manual edit logs |
| `Created` / `Updated` / `Submitted` / `Cancelled` | Lifecycle events |

### Full Signature

```python
doc.add_comment(
    comment_type="Comment",   # Default
    text=None,                # Comment content (defaults to comment_type)
    comment_email=None,       # Defaults to frappe.session.user
    comment_by=None           # Display name
)
```

### Mentioning Users

```python
comment_text = '''
<span class="mention" data-id="john@example.com" data-value="John Doe" data-denotation-char="@">@John Doe</span>
Please review this order.
'''
doc.add_comment("Comment", comment_text)
```

Mentioned users receive a notification automatically.

### Practical Examples

```python
# Log integration activity
def sync_with_external_system(self):
    try:
        response = make_api_call(self.name)
        self.add_comment("Info", f"Synced successfully. Ref: {response.get('id')}")
    except Exception as e:
        self.add_comment("Info", f"Sync failed: {str(e)}")

# Log workflow change
def on_update(self):
    before = self.get_doc_before_save()   # None when the document is being inserted
    if before and before.workflow_state != self.workflow_state:
        self.add_comment("Workflow", f"State changed: {before.workflow_state} → {self.workflow_state}")

# Add comment as system user
doc.add_comment(
    comment_type="Info",
    text="Processed by background job",
    comment_email="system@example.com",
    comment_by="System"
)
```

### Retrieving Comments

```python
# Get all comments for a document
comments = frappe.get_all(
    "Comment",
    filters={"reference_doctype": "Sales Order", "reference_name": "SO-0001"},
    fields=["content", "comment_type", "comment_email", "creation"],
    order_by="creation desc"
)
```

### From Client Side

```javascript
frappe.call({
    method: "frappe.desk.form.utils.add_comment",
    args: {
        reference_doctype: frm.doctype,
        reference_name: frm.docname,
        content: "Order reviewed",
        comment_email: frappe.session.user,
        comment_by: frappe.session.user_fullname,
    },
    callback: () => frm.reload_doc()
});
```

### Storage

Comments are stored in the `Comment` DocType. The parent document's `_comments` column only holds the names of the last 100 comments, for the counter in the list view; read the text from `Comment`. Real-time updates are pushed via Socket.IO.

---

## Exercises

Try each exercise yourself first, then compare with the [solutions](SOLUTIONS.md).

**Exercise 27.1 — Targeted realtime.**
Starting state: a DocType of your own and two logged-in users in two browsers; no realtime code.
Acceptance criteria:
- When user A submits a document, user B — who has the same document open — sees it reload without touching the page.
- A third session that is on a different document or page receives nothing (check the browser's WebSocket frames).
- Rolling back the submission (make `on_submit` raise after publishing) sends no event.

**Exercise 27.2 — Dialog with a server call.**
Starting state: a form with a custom button that currently does nothing.
Acceptance criteria:
- The button opens a dialog with one mandatory Link field and one Date field defaulting to today.
- The primary action calls a whitelisted method with a full dotted path, closes the dialog only on success, and reloads the form.
- If the server raises a validation error, the dialog stays open and the message is shown.

**Exercise 27.3 — All forms, no wildcard.**
Starting state: a requirement to show a small "Cancelled" banner on every cancelled document of every DocType.
Acceptance criteria:
- The banner appears on cancelled documents of at least two unrelated DocTypes and on no draft or submitted document.
- No DocType name appears in your code.
- Navigating between forms does not stack more than one banner.

---

**Next Chapter**: DevOps and Deployment — taking a site to production.
