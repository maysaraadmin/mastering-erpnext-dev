# Chapter 26: API Patterns — Requests, Responses, and Error Handling

## How `frappe.call()` Works Behind the Scenes

`frappe.call()` is the bridge between JavaScript and Python in Frappe: it sends the `args` you pass to a whitelisted function and returns the result. It does not send the form.

`frm.call('method_name')` is built on it and runs a method of the document's controller, through the `run_doc_method` endpoint. Frappe:
1. Takes your current document data
2. Creates a Document object from that data on the server using `frappe.get_doc()`
3. Executes your whitelisted method on that object
4. Returns the result

This is why Postman gives "Method not found" when calling a DocType method directly — Postman needs to use the `run_doc_method` endpoint with the complete document data structure.

### The Flow

```
Client JavaScript → frappe.call() → HTTP Request
    → run_doc_method() creates document object
    → doc.run_method() executes your method
    → Response → Client
```

### Client-Side Syntax

```javascript
// Basic call
frappe.call({
    method: "your_app.module.function",
    args: { param1: "value1" },
    callback: function(response) {
        console.log(response.message);
    }
});

// Form method call
frm.call('calculate_total', { multiplier: 1.5 })
    .then(function(response) {
        frm.set_value('field_name', response.message);
    });

// Promise-based (modern)
async function executeMethod() {
    const response = await frappe.xcall('method_path', { param1: 'value1' });
    console.log(response);
}
```

### Server-Side: Whitelisting

All methods callable from the client **must** be whitelisted:

```python
class YourDocType(Document):
    @frappe.whitelist()
    def calculate_total(self, multiplier=1):
        """Called from JavaScript via frm.call()"""
        result = self.base_amount * frappe.utils.flt(multiplier)
        self.total = result
        return result

    def private_method(self):
        # This CANNOT be called from client
        pass
```

### Standalone Whitelisted Functions

```python
# your_app/utils.py
import frappe

@frappe.whitelist()
def get_exchange_rate(from_currency, to_currency, date=None):
    """Callable from JavaScript via frappe.call()"""
    filters = {"from_currency": from_currency, "to_currency": to_currency}
    if date:
        filters["date"] = ["<=", date]
    # get_list applies the caller's permissions; get_all would not
    rows = frappe.get_list(
        "Currency Exchange", filters=filters, fields=["exchange_rate"],
        order_by="date desc", limit_page_length=1,
    )
    return rows[0].exchange_rate if rows else None
```

### Whitelisting Is Not Authorisation

`@frappe.whitelist()` answers one question: *may this function be called over HTTP by a logged-in user?* It does **not** check what that user is allowed to see or change. Every whitelisted function is reachable by every logged-in user, including website (portal) users, with any arguments they choose. Authorisation is your code's job:

| Need | Use |
|------|-----|
| Read a list on behalf of the user | `frappe.get_list(...)` — applies role permissions, user permissions and `permission_query_conditions` |
| Read without permission checks (system code only) | `frappe.get_all(...)` — never return its result straight from a whitelisted function |
| Check one document | `doc.check_permission("write")` or `frappe.has_permission(doctype, "write", doc=name, throw=True)` |
| Restrict to roles | `frappe.only_for("System Manager")` |
| Restrict the HTTP verb | `@frappe.whitelist(methods=["POST"])` |
| Allow callers who are not logged in | `@frappe.whitelist(allow_guest=True)` — treat every argument as hostile and add `@rate_limit` |

```python
@frappe.whitelist(methods=["POST"])
def close_ticket(name):
    doc = frappe.get_doc("Support Ticket", name)   # get_doc does NOT check permissions
    doc.check_permission("write")                  # so check explicitly
    doc.status = "Closed"
    doc.save()
    return doc.status
```

Three rules that prevent most API security bugs:

1. **Arguments arrive as strings** (or parsed JSON). Convert and validate them — `frappe.utils.cint`, `flt`, `frappe.parse_json` — before use, and never interpolate them into SQL.
2. **Whitelisted document methods only require *read* permission.** `run_doc_method` checks that the caller can read the document, nothing more. A method that changes data must call `self.check_permission("write")` itself.
3. **Anything that changes data should be POST-only**: `@frappe.whitelist(methods=["POST"])`.

### Calling via Postman

#### Call a DocType method
```http
POST /api/method/run_doc_method
Content-Type: application/json
Authorization: token api_key:api_secret

{
    "method": "calculate_tax",
    "dt": "Sales Invoice",
    "dn": "SI-2024-00001",
    "args": { "tax_rate": 0.1 }
}
```

#### Call a module function
```http
POST /api/method/your_app.utils.get_exchange_rate
Content-Type: application/json
Authorization: token api_key:api_secret

{
    "from_currency": "USD",
    "to_currency": "EUR"
}
```

---

## Controlling the API Response Body

By default, Frappe wraps return values in a `message` field:
```python
def my_api():
    return "Hello World"
# Response: {"message": "Hello World"}
```

To control the response structure fully, use `frappe.local.response`:

```python
@frappe.whitelist()
def custom_api():
    data = {"status": "success", "items": [...]}
    
    frappe.local.response["http_status_code"] = 200
    frappe.local.response["data"] = data
    frappe.local.response.pop("message", None)  # Remove default wrapper
```

### `frappe.local.response` vs `frappe.response`

- `frappe.local.response` — the actual response dictionary (thread-local, per-request)
- `frappe.response` — a `LocalProxy` shortcut that points to `frappe.local.response`

Both work identically:
```python
frappe.response["message"] = "Hello"
frappe.local.response["message"] = "Hello"  # Same thing
```

### Response Types

```python
# JSON (default)
frappe.local.response["type"] = "json"

# File download
frappe.local.response["type"] = "download"
frappe.local.response["filename"] = "report.pdf"
frappe.local.response["filecontent"] = pdf_content

# Redirect
frappe.local.response["type"] = "redirect"
frappe.local.response["location"] = "/app/success-page"
```

### HTTP Status Codes

```python
frappe.local.response["http_status_code"] = 200  # Success
frappe.local.response["http_status_code"] = 400  # Bad Request
frappe.local.response["http_status_code"] = 401  # Unauthorized
frappe.local.response["http_status_code"] = 403  # Forbidden
frappe.local.response["http_status_code"] = 404  # Not Found
frappe.local.response["http_status_code"] = 500  # Server Error
```

---

## `frappe.msgprint` vs `frappe.throw`

### `frappe.msgprint`

Frappe's core message display system. Works across web browser, API calls, and CLI.

```python
frappe.msgprint("Operation completed successfully", indicator="green")
frappe.msgprint("Warning: check your data", indicator="orange")
frappe.msgprint("Error occurred", indicator="red")
```

### `frappe.throw`

A convenience wrapper around `msgprint` specifically for raising exceptions with user-friendly messages:

```python
frappe.throw("Username is required")                          # Raises ValidationError (HTTP 417)
frappe.throw("Access denied", frappe.PermissionError)         # HTTP 403
frappe.throw("User not found", frappe.DoesNotExistError)      # HTTP 404
frappe.throw("Invalid data", frappe.ValidationError, title="Validation Failed")
```

### The Complete Flow

When you call `frappe.throw("User not found", DoesNotExistError)`:
1. `frappe.throw` calls `frappe.msgprint` with `raise_exception=DoesNotExistError`
2. `msgprint` creates a message object and stores it in the global message log
3. `msgprint` creates a `DoesNotExistError` instance with the message
4. `msgprint` raises the exception
5. Frappe's global handler catches it, determines it's a 404, formats the response
6. Response includes both error details and the user message

### Frappe's Exception Hierarchy

```python
ValidationError      # HTTP 417 — default for frappe.throw()
AuthenticationError  # HTTP 401
PermissionError      # HTTP 403
DoesNotExistError    # HTTP 404 (inherits ValidationError)
NameError            # HTTP 409
SessionStopped       # HTTP 503
```

---

## Global Exception Handling System

Frappe's WSGI application wraps every request in a global try-catch:

```python
@Request.application
def application(request):
    try:
        # All request processing
        init_request(request)
        validate_auth()
        # Route to handler...
    except HTTPException as e:
        return e  # Let Werkzeug handle HTTP exceptions
    except Exception as e:
        response = handle_exception(e)  # Global handler
    finally:
        if rollback:
            frappe.db.rollback()  # Always rollback on errors
```

### Context-Aware Error Responses

- **API/AJAX requests** → JSON error response
- **Web requests** → HTML error page
- **401 errors** → "Session Expired" page
- **403 errors** → "Not Permitted" page
- **404 errors** → "Not Found" page
- **500 errors** → Server error with traceback (dev) or generic message (prod)

### Who Sees the Traceback

Whether a traceback is sent to the client is controlled by the **System Settings** field `allow_error_traceback` (see `is_traceback_allowed()` in `frappe/utils/response.py`), not by `developer_mode`; in v15 it is additionally limited to System Users. On a production site, switch that setting off. The traceback is always written to the Error Log and the server logs.

---

## Unified API Response System

For consistent API responses across all endpoints, use a decorator pattern:

### Exception Classes

```python
# exceptions.py
import frappe

class APIException(Exception):
    http_status_code = 500
    error_code = "INTERNAL_SERVER_ERROR"
    message = "An unexpected error occurred"
    
    def __init__(self, message=None, **kwargs):
        if not message:
            try:
                self.message = self.__class__.message.format(**kwargs)
            except (KeyError, IndexError):
                self.message = self.__class__.message
        else:
            self.message = message
        super().__init__(self.message)
    
    def to_dict(self):
        response = {
            "success": False,
            "http_status": self.http_status_code,
            "error_code": self.error_code,
            "message": self.message
        }
        if frappe.conf.developer_mode:
            import traceback
            response["traceback"] = traceback.format_exc()
        return response
    
    def respond(self):
        frappe.local.response.update(self.to_dict())
        frappe.local.response['http_status_code'] = self.http_status_code


class MissingFieldError(APIException):
    http_status_code = 400
    error_code = "400-001"
    message = "Field {placeholder} is required"


class MethodNotAllowedError(APIException):
    http_status_code = 405
    error_code = "405-001"
    message = "Method not allowed. Expected {expected_method} but received {actual_method}"


class UserNotFoundError(APIException):
    http_status_code = 404
    error_code = "404-001"
    message = "User with ID {user_id} not found"
```

### The `api_response` Decorator

Two things matter more than the response shape:

- Frappe commits the database transaction at the end of a successful write request and rolls back when an exception escapes. A decorator that **catches** an exception makes the request look successful, so it must roll back itself.
- Only catch your own `APIException`. Frappe's exceptions (`PermissionError`, `ValidationError`, `DoesNotExistError`, …) already map to the right HTTP status; let them, and anything unexpected, propagate to Frappe's handler.

```python
# api.py
from functools import wraps

import frappe
from .exceptions import APIException, MissingFieldError

def api_response(success_message=None):
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            try:
                # frappe.call passes only the keyword arguments func declares
                result = frappe.call(func, *args, **kwargs)
            except APIException as e:
                frappe.db.rollback()          # undo partial writes
                frappe.local.response.update(e.to_dict())
                frappe.local.response["http_status_code"] = e.http_status_code
                return None
            # Any other exception propagates: Frappe rolls back and sets the status

            frappe.local.response.update({
                "success": True,
                "message": success_message or "Request completed successfully",
                "data": result,
            })
            return None

        return wrapper
    return decorator
```

### Usage Examples

The HTTP verb is enforced by `frappe.whitelist(methods=[...])`, which must be the outermost decorator:

```python
@frappe.whitelist(methods=["POST"])
@api_response(success_message="Contact created")
def create_contact(first_name=None, email=None):
    if not first_name:
        raise MissingFieldError(placeholder="first_name")
    if not email:
        raise MissingFieldError(placeholder="email")

    contact = frappe.new_doc("Contact")
    contact.first_name = first_name
    contact.append("email_ids", {"email_id": email, "is_primary": 1})
    contact.insert()   # insert() checks the caller's create permission

    return {"name": contact.name}
```

**Success response:**
```json
{
    "success": true,
    "message": "Contact created",
    "data": {"name": "Jane"}
}
```

**Error response (missing field):**
```json
{
    "success": false,
    "http_status": 400,
    "error_code": "400-001",
    "message": "Field first_name is required"
}
```

A request with the wrong HTTP verb is rejected by Frappe before your function runs.

### Custom Exception with Additional Data

```python
class InvalidPayloadError(APIException):
    http_status_code = 422
    error_code = "422-001"
    message = "Validation failed"
    
    def __init__(self, message=None, errors=None, **kwargs):
        super().__init__(message, **kwargs)
        self.errors = errors or []
    
    def to_dict(self):
        response = super().to_dict()
        if self.errors:
            response['errors'] = self.errors
        return response

# Usage
raise InvalidPayloadError(
    errors=[
        {"field": "email", "message": "Invalid email format"},
        {"field": "password", "message": "Password too short"}
    ]
)
```

---

## Best Practices

1. **Whitelist deliberately** — and check permissions inside every whitelisted function
2. **Use `frappe.get_list`, not `frappe.get_all`**, for data returned to the caller
3. **Restrict verbs** with `@frappe.whitelist(methods=[...])`; make writes POST-only
4. **Use `frappe.throw` with a specific exception type** for user-facing errors — `DoesNotExistError` for 404, `PermissionError` for 403
5. **If you use custom exceptions and a response decorator, roll back** when you swallow an exception, and never catch Frappe's own
6. **Control response structure** with `frappe.local.response` only when a client needs a fixed contract
7. **Switch off `allow_error_traceback`** in System Settings on production sites

---

## REST vs RPC, Authentication, and Query Parameters

### REST vs RPC: The Core Distinction

Frappe supports two primary API styles:

| API Style | Mindset | URL Pattern | Use When |
|-----------|---------|-------------|----------|
| REST | Working with "things" (nouns) | `/api/resource/DocType` | Standard CRUD on DocTypes |
| RPC | Performing "actions" (verbs) | `/api/method/function_name` | Custom business logic |

**Decision tree:**
```
Do you need real-time updates?
├─ YES → WebSocket (frappe.publish_realtime)
└─ NO → Continue...
    Are you doing CRUD on a DocType?
    ├─ YES → REST (/api/resource/DocType)
    └─ NO → RPC (/api/method/function_name)
```

### API Versioning

**`/api/...` (v14 and v15)** — the API every Frappe version supports:
```
GET    /api/resource/<DocType>              # List
POST   /api/resource/<DocType>              # Create
GET    /api/resource/<DocType>/<name>       # Read
PUT    /api/resource/<DocType>/<name>       # Update
DELETE /api/resource/<DocType>/<name>       # Delete
GET    /api/method/<method_path>            # Call function
POST   /api/method/<method_path>            # Call function
```

**`/api/v2/...` (v15 and later only)** — defined in `frappe/api/v2.py`, which does not exist in v14:
```
GET    /api/v2/document/<DocType>                        # List
POST   /api/v2/document/<DocType>                        # Create
GET    /api/v2/document/<DocType>/<name>/                # Read
PATCH  /api/v2/document/<DocType>/<name>/                # Update (PUT also accepted)
DELETE /api/v2/document/<DocType>/<name>/                # Delete
GET    /api/v2/document/<DocType>/<name>/copy            # Copy
GET    /api/v2/doctype/<DocType>/meta                    # Get metadata
GET    /api/v2/doctype/<DocType>/count                   # Count
GET    /api/v2/method/<method_path>                      # Call function
```

If your integration must run on both v14 and v15, use the `/api/resource` and `/api/method` routes.

### Authentication Methods

**1. Session (Cookie-based)** — automatic for web requests:
```bash
curl -X POST "http://localhost:8000/api/method/login" \
  -d "usr=Administrator&pwd=admin" -c cookies.txt
curl -X GET "http://localhost:8000/api/resource/User" -b cookies.txt
```

**2. API Key (Token-based)** — generate from User document:
```bash
curl -X GET "http://localhost:8000/api/resource/User" \
  -H "Authorization: token api_key:api_secret"
```

**3. OAuth Bearer Token:**
```bash
curl -X GET "http://localhost:8000/api/resource/User" \
  -H "Authorization: Bearer <access_token>"
```

**4. Custom auth hooks:**
```python
# hooks.py
auth_hooks = ["my_app.auth.validate_custom_auth"]
```

### Filter Syntax

```bash
# Simple filter
?filters=[["User", "enabled", "=", 1]]

# Multiple filters (AND)
?filters=[["User", "enabled", "=", 1], ["User", "user_type", "=", "System User"]]

# JSON shorthand
?filters={"enabled": 1}
?filters={"enabled": ["!=", 0]}
```

Operators: `=`, `!=`, `>`, `<`, `>=`, `<=`, `like`, `not like`, `in`, `not in`, `is`, `between`. `is` takes the value `"set"` or `"not set"`: `["email", "is", "not set"]`.

### Pagination and Sorting

```bash
?fields=["name", "email", "full_name"]
?order_by=creation desc
?limit_start=0          # Offset
?limit_page_length=20   # Page size
?group_by=customer
```

### Real-time

For pushing events from the server to the browser (`frappe.publish_realtime`, `frappe.realtime.on`), see Chapter 27.

### Clean API Architecture

For maintainable APIs, separate concerns:

```
my_app/
├── api/
│   ├── v1/
│   │   ├── customers.py    # HTTP layer (request/response)
│   │   └── orders.py
│   └── v2/
│       └── orders.py
├── services/
│   ├── customer_service.py # Business logic (reusable)
│   └── order_service.py
├── utils/
│   └── validators.py       # Validation helpers
└── exceptions/
    └── api_exceptions.py   # Custom exceptions
```

Benefits: business logic in `services/` can be called from APIs, background jobs, and scheduled tasks without duplication.

### Rate Limiting

```python
from frappe.rate_limiter import rate_limit

@frappe.whitelist(allow_guest=True)
@rate_limit(limit=5, seconds=60)
def send_otp(mobile):
    """Limited to 5 requests per minute"""
    pass

@frappe.whitelist()
@rate_limit(key="email", limit=10, seconds=3600, ip_based=False)
def create_account(email):
    """10 per hour per unique email. By default the IP address is part of the key,
    so changing the address would get around the limit."""
    pass
```

### What Frappe Does NOT Support Natively

| Protocol | Support |
|----------|---------|
| REST (HTTP/JSON) | Native |
| RPC (HTTP/JSON) | Native |
| WebSocket (Socket.IO) | Native |
| GraphQL | Not supported (requires custom app) |
| gRPC | Not supported (requires custom app) |


---

## Web Form Client API

### What is `frappe.web_form`?

The `frappe.web_form` object is the main tool for controlling web forms (public-facing forms). It's built from three classes: `Layout → FieldGroup → WebForm`.

### Key Difference from Desk Forms

Web Forms use `frappe.ui.FieldGroup` instead of `frappe.ui.form.Form`. This means:
- Custom scripts from DocType **do not run** in Web Forms
- `get_query` filters defined in form scripts **don't apply**
- `fetch_from` functionality **doesn't work** for guest users (no API access)

### Core Methods

```javascript
// Field access
frappe.web_form.get_field("customer")          // Field object
frappe.web_form.get_input("customer")          // jQuery input element
frappe.web_form.has_field("customer")          // Boolean

// Values
frappe.web_form.get_value("customer")          // Single field value
frappe.web_form.set_value("customer", "CUST-001")  // Set value (returns Promise)
frappe.web_form.get_values()                   // All values as object
frappe.web_form.set_values({ customer: "CUST-001", date: "2024-01-01" })
frappe.web_form.clear()                        // Clear all fields

// Field properties
frappe.web_form.set_df_property("customer", "hidden", 1)
frappe.web_form.set_df_property("customer", "reqd", 1)
frappe.web_form.set_df_property("customer", "read_only", 1)

// Form actions
frappe.web_form.save()
frappe.web_form.delete_form()
frappe.web_form.discard_form()

// Events
frappe.web_form.on("customer", function(field, value) {
    // Runs when customer field changes
});
frappe.web_form.events.on("after_load", function() { });
frappe.web_form.events.on("after_save", function() { });
```

### Form State Properties

```javascript
frappe.web_form.is_new          // Creating new vs editing existing
frappe.web_form.in_edit_mode    // Edit mode
frappe.web_form.in_view_mode    // View-only mode
frappe.web_form.doc             // Current document data
frappe.web_form.doc_type        // Target DocType
frappe.web_form.name            // Web form name
frappe.web_form.fields_dict     // All fields by name
frappe.web_form.fields_list     // All fields in order
```

### Multi-Step Forms

```javascript
frappe.web_form.is_multi_step_form          // Boolean
frappe.web_form.current_section             // Current section index
frappe.web_form.page_breaks                 // jQuery page break elements
frappe.web_form.toggle_section()            // Redraw for current_section; change that first to move
frappe.web_form.validate_section()          // Validate current section
frappe.web_form.is_next_section_empty(n)    // Check if section n is empty
```

### Common Patterns

```javascript
// Dynamic field visibility
frappe.web_form.on("status", function(field, value) {
    frappe.web_form.set_df_property("notes", "hidden", value !== "Rejected");
    frappe.web_form.set_df_property("notes", "reqd", value === "Rejected");
});

// Auto-fill from server. frappe.client.get_value checks permissions, so this needs a logged-in
// user who may read the Customer; it does not work for guests.
frappe.web_form.on("customer", function(field, value) {
    if (value) {
        frappe.call({
            method: "frappe.client.get_value",
            args: { doctype: "Customer", filters: { name: value }, fieldname: ["email_id", "mobile_no"] },
            callback: (r) => {
                if (r.message) {
                    frappe.web_form.set_values({
                        email: r.message.email_id,
                        phone: r.message.mobile_no
                    });
                }
            }
        });
    }
});

// Validation before save: return false to stop the submission
frappe.web_form.validate = () => {
    const email = frappe.web_form.get_value("email");
    if (email && !frappe.utils.validate_type(email, "email")) {
        frappe.msgprint(__("Invalid email"));
        return false;
    }
    return true;
};
```

`frappe.web_form.on(fieldname, handler)` only listens to field changes; there is no `"submit"` event on it. Use `frappe.web_form.validate` for pre-submit checks, and repeat every check on the server — client-side validation can be bypassed.

---

## Exercises

Try each exercise yourself first, then compare with the [solutions](SOLUTIONS.md).

**Exercise 26.1 — Close the hole.**
Starting state: this endpoint, on a site with two users who each own some ToDo records:
```python
@frappe.whitelist()
def my_todos(owner):
    return frappe.get_all("ToDo", filters={"owner": owner}, fields=["name", "description"])
```
Acceptance criteria:
- A logged-in user can no longer read another user's ToDos by passing a different `owner`.
- An Administrator still can.
- A test calls the function as each user (`frappe.set_user`) and asserts both results.

**Exercise 26.2 — A write endpoint that cannot half-succeed.**
Starting state: a whitelisted function that inserts a parent document and then a second, related document; the second insert can fail validation.
Acceptance criteria:
- A `GET` request to the endpoint is rejected.
- When the second insert fails, the first document does not exist afterwards.
- The client receives a 4xx status and a message it can show to the user, and no traceback.

**Exercise 26.3 — Works on v14 and v15.**
Starting state: a small script that reads a list of Customers through `/api/v2/document/Customer` with token authentication.
Acceptance criteria:
- The script returns the same data against a v14 site and a v15 site.
- It requests only three fields, 20 rows per page, sorted by `modified` descending, and can fetch the second page.

---

**Next Chapter**: Real-Time Updates, UI Patterns, and Form Interactions.
