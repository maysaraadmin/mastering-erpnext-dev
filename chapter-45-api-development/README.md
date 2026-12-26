# Chapter 45: API Development and Integration Mastery

## 🎯 Learning Objectives

By the end of this chapter, you will master:

- **How** Frappe routes REST and RPC requests, and which style to use when
- **How** API authentication works (token, session, OAuth)
- **How** to write whitelisted methods that check permissions and validate input
- **How** to consume Frappe APIs from JavaScript and from external Python code
- **How** to log outbound and inbound calls with Integration Request
- **How** to receive and send webhooks securely
- **How** to keep API code maintainable, paginated, cached and rate-limited

## 📚 Chapter Topics

### 45.1 Understanding Frappe's API Architecture

Every HTTP request enters through `frappe/app.py`. Requests under `/api/` are routed by `frappe/api`; calls to `/api/method/<dotted.path>` end up in `frappe/handler.py`, which refuses any function that is not decorated with `@frappe.whitelist()` and enforces the HTTP methods the decorator allows. On unsafe HTTP methods (POST, PUT, PATCH, DELETE) Frappe commits the database transaction when the request succeeds and rolls it back when an exception escapes, so you do not call `frappe.db.commit()` or `frappe.db.rollback()` yourself inside an API method.

#### REST vs RPC — The Core Decision

Frappe exposes two primary API styles. Choosing the right one matters:

| Style | URL Pattern | Use When |
|-------|-------------|----------|
| REST | `/api/resource/<DocType>` | Standard CRUD on a single DocType |
| RPC | `/api/method/<function>` | Custom logic, calculations, multi-step workflows |

**Quick decision tree:**
```
Need real-time updates? → WebSocket (frappe.publish_realtime)
Working with a DocType (CRUD)? → REST (/api/resource/DocType)
Custom logic / calculations? → RPC (/api/method/function_name)
```

The REST endpoints apply the DocType's role permissions and User Permissions for the calling user. RPC methods apply **nothing** automatically: a whitelisted function is callable by every logged-in user, and any permission check is your job (see 45.3).

#### API Versioning

```
/api/resource/<DocType>        # V1 (v14 and v15)
/api/v2/document/<DocType>     # V2 (v15+ only: PATCH support, structured errors)
```

V1 returns REST results under `data` and RPC results under `message`. V2 (v15+) returns both under `data`, and reports failures as an `errors` list. On v14 only V1 exists.

### 45.2 Authentication

```bash
# API Key (recommended for integrations)
# Generate the key and secret on the User document (Settings → API Access)
curl -H "Authorization: token api_key:api_secret" \
  https://erp.example.com/api/resource/Customer

# Session (browser-based)
curl -X POST https://erp.example.com/api/method/login \
  -d "usr=admin&pwd=password" -c cookies.txt

curl -b cookies.txt https://erp.example.com/api/resource/Customer

# OAuth Bearer
curl -H "Authorization: Bearer <access_token>" \
  https://erp.example.com/api/resource/Customer
```

API keys belong to a User, so a token request runs with exactly that user's roles and User Permissions. Create a dedicated user with the narrowest roles for each integration.

### 45.3 Building Whitelisted Methods

```python
import frappe
from frappe.rate_limiter import rate_limit

# Basic whitelisted method
@frappe.whitelist()
def get_customer_summary(customer):
    # A whitelisted method is open to every logged-in user: check permission first.
    # Raises frappe.PermissionError (HTTP 403) if the user may not read this customer.
    frappe.has_permission("Customer", "read", doc=customer, throw=True)

    return {
        "customer": customer,
        "total_orders": frappe.db.count("Sales Order", {"customer": customer, "docstatus": 1}),
    }

# Restrict to POST only
@frappe.whitelist(methods=["POST"])
def create_order(customer, items, delivery_date):
    # Arguments sent as form data arrive as JSON strings; parse_json accepts both
    items = frappe.parse_json(items)

    order = frappe.get_doc({
        "doctype": "Sales Order",
        "customer": customer,
        "delivery_date": delivery_date,  # mandatory for a normal Sales Order
        "items": items
    })
    order.insert()  # insert() checks the user's create permission
    return {"order_id": order.name}

# Allow guest access (public endpoints)
@frappe.whitelist(allow_guest=True)
@rate_limit(limit=60, seconds=60)
def get_public_catalog():
    # frappe.get_all ignores permissions. That is intended here (public data),
    # so expose only the fields a guest is allowed to see.
    return frappe.get_all("Item",
        filters={"is_sales_item": 1, "disabled": 0},
        fields=["name", "item_name", "standard_rate"],
        limit=100
    )

# Rate-limited endpoint
@frappe.whitelist(allow_guest=True)
@rate_limit(limit=5, seconds=60)
def send_otp(mobile):
    # Limited to 5 requests per minute
    return {"status": "OTP sent"}
```

**Rules for every whitelisted method:**

- `frappe.get_all`, `frappe.get_doc`, `frappe.db.get_value`, `frappe.db.set_value` and `frappe.db.sql` do **not** check permissions. Use `frappe.get_list` (permission-aware), `frappe.has_permission(..., throw=True)` or `doc.check_permission("read")`.
- Never accept a DocType name, field name or function path from the client and pass it straight to the ORM. A "generic" `get_data(doctype, filters)` or `update_records(doctype, ...)` endpoint hands every user read or write access to every table, including `User`.
- Never use `ignore_permissions=True` on data that came from the request.
- Report errors with `frappe.throw()`. The exception rolls the transaction back and sets the HTTP status: `frappe.ValidationError` → 417, `frappe.PermissionError` → 403, `frappe.DoesNotExistError` → 404.

### 45.4 Consuming APIs

#### From JavaScript

```javascript
// frappe.call — standard approach
frappe.call({
    method: 'myapp.api.get_customer_summary',
    args: { customer: 'CUST-001' },
    freeze: true,
    freeze_message: __('Loading...'),
    callback(r) {
        if (!r.exc) {
            console.log(r.message);
        }
    }
});

// frappe.xcall — async/await
async function loadSummary(customer) {
    try {
        const data = await frappe.xcall('myapp.api.get_customer_summary', { customer });
        return data;
    } catch (err) {
        frappe.msgprint(__('Failed to load summary'));
    }
}

// Fetch with CSRF token
async function createOrder() {
    const response = await fetch('/api/method/myapp.api.create_order', {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json',
            'X-Frappe-CSRF-Token': frappe.csrf_token
        },
        body: JSON.stringify({ customer: 'CUST-001', items: [] })
    });
    return response.json();
}
```

#### From Python (External)

```python
import json

import requests

class FrappeClient:
    def __init__(self, base_url, api_key, api_secret):
        self.base_url = base_url
        self.session = requests.Session()
        self.session.headers.update({
            "Authorization": f"token {api_key}:{api_secret}"
        })

    def get_list(self, doctype, filters=None, fields=None, limit=20):
        params = {"limit_page_length": limit}
        if filters:
            params["filters"] = json.dumps(filters)
        if fields:
            params["fields"] = json.dumps(fields)

        r = self.session.get(f"{self.base_url}/api/resource/{doctype}", params=params, timeout=30)
        r.raise_for_status()
        return r.json()["data"]  # /api/resource returns "data"

    def call_method(self, method, **kwargs):
        r = self.session.post(f"{self.base_url}/api/method/{method}", json=kwargs, timeout=30)
        r.raise_for_status()
        return r.json().get("message")  # /api/method returns "message"

# Usage
client = FrappeClient("https://erp.example.com", "api_key", "api_secret")
customers = client.get_list("Customer", filters={"disabled": 0}, fields=["name", "customer_name"])
```

### 45.5 Integration Request — Logging External API Calls

`Integration Request` is a core DocType for logging outbound and inbound API calls. Its status moves from `Queued` to `Completed` or `Failed`, and it can link to the document that triggered the call, which gives you an audit trail for payment gateways, messaging services and webhooks.

```python
import frappe
import requests
from frappe.integrations.utils import create_request_log

def call_payment_gateway(payload, invoice_name):
    """Make external API call with full logging"""
    settings = frappe.get_single("Payment Gateway Settings")  # your own settings DocType

    integration_request = create_request_log(
        data=payload,
        service_name="Payment Gateway",
        # Never log credentials: this field is readable by anyone who can open the log
        request_headers={"Content-Type": "application/json"},
        reference_doctype="Sales Invoice",
        reference_docname=invoice_name
    )

    try:
        response = requests.post(
            "https://api.example.com/charge",
            json=payload,
            # Keep secrets in a Password field and read them with get_password()
            headers={"Authorization": f"Bearer {settings.get_password('api_key')}"},
            timeout=30
        )
        response.raise_for_status()
        integration_request.handle_success(response.json())
        return response.json()

    except requests.exceptions.Timeout:
        integration_request.handle_failure({"error": "Request timeout"})
        raise
    except requests.exceptions.HTTPError as e:
        integration_request.handle_failure({
            "error": f"HTTP {e.response.status_code}: {e.response.text}"
        })
        raise
    except Exception as e:
        integration_request.handle_failure({"error": str(e)})
        raise
```

Call a function like this from a background job (`frappe.enqueue`), not from inside a web request: if the exception propagates out of a request, the request's transaction is rolled back and the failure log goes with it.

**Query failed integrations** (from a console, patch or scheduled job):
```python
# Find all failed calls for a service
failed = frappe.get_all(
    "Integration Request",
    filters={"integration_request_service": "Payment Gateway", "status": "Failed"},
    fields=["name", "error", "reference_docname", "creation"]
)

# Clean up old logs for one service
from frappe.query_builder.functions import Now
from frappe.query_builder import Interval

table = frappe.qb.DocType("Integration Request")
frappe.db.delete(table, filters=(
    (table.integration_request_service == "Payment Gateway") &
    (table.modified < (Now() - Interval(days=30)))
))
```

### 45.6 Webhooks — Push vs Pull

Webhooks are the push counterpart to REST APIs. Instead of polling for changes, the sender POSTs data to your endpoint when an event occurs.

```
API (pull):     Your app → requests data → External service responds
Webhook (push): External service → POSTs data → Your endpoint
```

**Receiving a webhook in Frappe:**

The endpoint must allow guests (the sender has no session), so the signature is the only thing that authenticates the caller. Verify it **before** you parse, log or act on the payload.

```python
import hashlib
import hmac
import json

import frappe
from frappe.integrations.utils import create_request_log

@frappe.whitelist(allow_guest=True, methods=["POST"])
def receive_webhook():
    """Endpoint that receives incoming webhooks"""
    payload = frappe.request.get_data()

    # 1. Authenticate first
    signature = frappe.request.headers.get("X-Hub-Signature-256")
    if not validate_webhook_signature(payload, signature):
        frappe.throw("Invalid signature", frappe.AuthenticationError)

    # 2. Only now parse and log
    data = json.loads(frappe.safe_decode(payload))
    integration_request = create_request_log(
        data=data,
        service_name="GitHub Webhook",
        is_remote_request=0  # incoming, not outgoing
    )

    # 3. Process inside a savepoint so a failure undoes the processing
    #    but keeps the log entry
    frappe.db.savepoint("webhook")
    try:
        event_type = frappe.request.headers.get("X-GitHub-Event")
        process_github_event(event_type, data)  # your own handler
    except Exception:
        frappe.db.rollback(save_point="webhook")
        integration_request.handle_failure({"error": frappe.get_traceback()})
        frappe.local.response.http_status_code = 500
        return {"status": "failed"}

    integration_request.handle_success({"processed": True})
    return {"status": "ok"}

def validate_webhook_signature(payload, signature):
    secret = frappe.conf.get("github_webhook_secret")
    if not secret:
        # An empty secret would let anyone compute a valid signature
        frappe.throw("Webhook secret is not configured", frappe.AuthenticationError)

    expected = "sha256=" + hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature or "")
```

**Sending a webhook from Frappe:**

For simple cases use the built-in **Webhook** DocType (Integrations → Webhook), which needs no code. When you need custom logic, send from a background job so a slow or failing remote server cannot block or break the user's submit:

```python
# hooks.py — trigger on document events
doc_events = {
    "Sales Order": {
        "on_submit": "myapp.webhooks.notify_erp_system"
    }
}
```

```python
# myapp/webhooks.py
import frappe
import requests
from frappe.integrations.utils import create_request_log

def notify_erp_system(doc, method):
    # Runs after the submit is committed, on a worker — not in the web request
    frappe.enqueue(
        "myapp.webhooks.send_order_webhook",
        queue="short",
        enqueue_after_commit=True,
        order_name=doc.name,
    )

def send_order_webhook(order_name):
    webhook_url = frappe.conf.get("erp_webhook_url")
    if not webhook_url:
        return

    doc = frappe.get_doc("Sales Order", order_name)
    payload = {
        "event": "sales_order_submitted",
        "order_id": doc.name,
        "customer": doc.customer,
        "total": doc.grand_total
    }

    integration_request = create_request_log(
        data=payload,
        service_name="ERP Webhook",
        reference_doctype=doc.doctype,
        reference_docname=doc.name
    )

    try:
        r = requests.post(webhook_url, json=payload, timeout=10)
        r.raise_for_status()
        integration_request.handle_success({"status_code": r.status_code})
    except Exception as e:
        integration_request.handle_failure({"error": str(e)})
        frappe.log_error(title="ERP Webhook failed", message=frappe.get_traceback())
```

### 45.7 Clean Architecture for APIs

Separate HTTP handling from business logic so your services can be reused from background jobs, scheduled tasks, and other APIs.

```
myapp/
├── api/
│   └── orders.py        # HTTP layer — request/response only
└── services/
    └── order_service.py # Business logic — reusable
```

```python
# api/orders.py — thin HTTP layer
import frappe

@frappe.whitelist(methods=["POST"])
def create_order(customer, items, delivery_date=None):
    from myapp.services.order_service import OrderService

    order = OrderService().create_order(customer, frappe.parse_json(items), delivery_date)
    return {"success": True, "order_id": order.name}
```

```python
# services/order_service.py — reusable business logic
import frappe
from frappe.utils import add_days, nowdate

class OrderService:
    def create_order(self, customer, items, delivery_date=None):
        if not delivery_date:
            delivery_date = add_days(nowdate(), 7)

        self._validate_stock(items)

        order = frappe.get_doc({
            "doctype": "Sales Order",
            "customer": customer,
            "delivery_date": delivery_date,
            "items": items
        })
        order.insert()   # checks create permission and validates links
        order.submit()   # checks submit permission
        return order

    def _validate_stock(self, items):
        # Each item row carries item_code, qty and warehouse
        for item in items:
            available = frappe.db.get_value("Bin",
                {"item_code": item["item_code"], "warehouse": item["warehouse"]},
                "actual_qty") or 0
            if available < item["qty"]:
                frappe.throw(
                    f"Insufficient stock for {item['item_code']} in {item['warehouse']}. "
                    f"Available: {available}, Required: {item['qty']}"
                )
```

### 45.8 Responses, Pagination and Caching

```python
import frappe

# Single record
@frappe.whitelist()
def get_customer(customer_id):
    # get_doc does not check permissions; check_permission does.
    # A missing customer raises DoesNotExistError (HTTP 404) by itself.
    doc = frappe.get_doc("Customer", customer_id)
    doc.check_permission("read")
    # as_dict() returns every field; first drop those above the user's permlevel
    doc.apply_fieldlevel_read_permissions()
    return doc.as_dict()

# Pagination
@frappe.whitelist()
def list_customers(page=1, page_size=20):
    page, page_size = max(int(page), 1), min(max(int(page_size), 1), 100)
    start = (page - 1) * page_size

    # get_list applies role permissions and User Permissions; get_all would not.
    # Fetch one extra row to know whether another page exists.
    rows = frappe.get_list("Customer",
        fields=["name", "customer_name", "email_id"],
        order_by="name",
        start=start, page_length=page_size + 1)

    return {
        "data": rows[:page_size],
        "page": page,
        "page_size": page_size,
        "has_more": len(rows) > page_size
    }

# Caching expensive responses
@frappe.whitelist()
def get_dashboard_stats():
    # frappe.db.count ignores permissions, so restrict who may see the totals
    frappe.only_for("Sales Manager")

    cache_key = "sales_dashboard_stats"
    # expires=True: do not remember a miss for the rest of this request or console session
    cached = frappe.cache().get_value(cache_key, expires=True)
    if cached:
        return cached

    stats = {
        "total_customers": frappe.db.count("Customer"),
        "open_orders": frappe.db.count("Sales Order", {"status": "To Deliver and Bill"}),
    }
    frappe.cache().set_value(cache_key, stats, expires_in_sec=300)
    return stats
```

Use the `get_value` / `set_value` / `delete_value` methods of `frappe.cache()`: they prefix keys with the site name, so two sites on one bench do not read each other's cache. Only cache data that is the same for everyone allowed to call the method, or put the user in the key.

To return a non-default HTTP status without raising, set `frappe.local.response.http_status_code = <code>` before returning.

### 45.9 CORS and Rate Limiting

Allow browser calls from other origins in `site_config.json`:

```json
{
    "allow_cors": ["https://app.example.com", "https://admin.example.com"]
}
```

Rate-limit individual endpoints with the built-in decorator:

```python
import frappe
from frappe.rate_limiter import rate_limit

# Simple limit: 10 requests per hour (per client IP)
@frappe.whitelist()
@rate_limit(limit=10, seconds=3600)
def sensitive_endpoint():
    pass

# Key-based: limit per IP and per value of the "email" parameter
@frappe.whitelist(allow_guest=True)
@rate_limit(key="email", limit=5, seconds=60)
def request_password_reset(email):
    pass
```

When the limit is exceeded, the decorator raises `frappe.RateLimitExceededError` and the client receives HTTP `429`.

## 🛠️ Practical Exercises

Try each exercise yourself first, then compare with the [solutions](SOLUTIONS.md).

### Exercise 45.1: Build a Complete API Endpoint

**Start from:** an app `myapp` with an empty `myapp/api.py`, and two users: one with the Sales User role, one with no sales roles.
**Build:** a POST-only whitelisted method `create_quotation(party_name, items)` that creates a Quotation for a Customer.
**Done when:** the Sales User gets a Quotation name back; the other user gets HTTP 403; an empty `items` list gets HTTP 417 with a readable message; `items` works both as a JSON string and as a list; the code contains no `ignore_permissions` and no manual commit.

### Exercise 45.2: Implement Caching Strategy

**Start from:** the `get_dashboard_stats` method in 45.8.
**Build:** invalidation, so the cached value is dropped when a Sales Order is submitted or cancelled (a `doc_events` entry in `hooks.py` that calls `frappe.cache().delete_value`).
**Done when:** two calls in a row run the count queries once (check with `bench --site <site> console` or the Recorder); submitting a Sales Order makes the next call return the new count without waiting 300 seconds.

### Exercise 45.3: Batch Operations

**Start from:** a CSV-like list of 200 `{customer_name, customer_group, territory}` rows, 5 of them invalid.
**Build:** a POST-only method `import_customers(rows)` that enqueues a background job on the `long` queue; the job inserts each row with `frappe.get_doc(...).insert()` and collects per-row errors.
**Done when:** the request returns immediately; 195 customers exist afterwards; the 5 failures are reported with row number and message (for example in an Error Log or a result document); a user without create permission on Customer is rejected before anything is enqueued.

## 🚀 Best Practices

### API Design

- **Use REST** for plain CRUD and **RPC** for business operations
- **Check permissions** in every whitelisted method
- **Validate and parse all inputs** before processing
- **Raise with `frappe.throw`** so status codes and rollback are handled for you
- **Restrict HTTP methods** with `@frappe.whitelist(methods=[...])`

### Performance Optimization

- **Move slow work to background jobs** with `frappe.enqueue`
- **Implement pagination** for large result sets
- **Cache expensive operations** and invalidate them from `doc_events`
- **Select only the fields you need** instead of `fields=["*"]`

### Security

- **Never expose generic endpoints** that take a DocType or field name from the client
- **Verify webhook signatures** before touching the payload
- **Keep secrets in Password fields** or `site_config.json`, never in logs
- **Use HTTPS** for all API communications
- **Implement rate limiting** on guest and expensive endpoints
- **Give each integration its own user** with minimal roles, and rotate its API secret

## 📖 Further Reading

- [Frappe REST API Documentation](https://docs.frappe.io/framework/user/en/api/rest)
- [API Security Best Practices](https://owasp.org/www-project-api-security/)
- [REST API Design Guidelines](https://restfulapi.net/)

## 🎯 Chapter Summary

Mastering API development is essential for building integrations:

- **REST and RPC** cover CRUD and custom logic respectively
- **Whitelisted methods** are public to every logged-in user, so permission checks are your responsibility
- **Integration Request** gives every external call an audit trail
- **Webhooks** must be authenticated by signature and sent from background jobs
- **Service-layer separation, pagination, caching and rate limiting** keep APIs maintainable and responsive
