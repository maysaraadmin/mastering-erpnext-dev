# Chapter 35: External Integrations

## Learning Objectives

By the end of this chapter you will be able to:

- Call an external HTTP API from Frappe safely (secrets, timeouts, background jobs, logging)
- Send webhooks with the built-in Webhook DocType
- Receive webhooks in a guest endpoint that verifies a signature
- Test inbound calls on a development machine with ngrok
- Log integration traffic with Integration Request
- Scaffold a single-page front end on top of Frappe

Authentication for clients that call Frappe (API keys, OAuth 2) is covered in Chapter 41 and in the Security Guide.

---

## 35.1 Calling an External API

Four habits cover most outbound integrations:

1. **Keep secrets out of code.** Put API keys in a Single "settings" DocType in a **Password** field and read them with `get_password()`. Password fields are stored encrypted and are not returned by the REST API.
2. **Always set a timeout.** `requests` waits forever by default, and a hung call holds a web worker.
3. **Do slow calls in a background job**, not in `validate()` or a button handler.
4. **Do not let the external service break the save.** Log the failure and retry later.

The example geocodes an address with OpenStreetMap's Nominatim service. Its public instance requires an identifying `User-Agent` and allows at most one request per second, so it is only suitable for low volumes.

```python
# my_app/geocoding.py
import frappe
import requests

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"


def geocode(address: str) -> dict | None:
    """Return {"latitude": ..., "longitude": ...} or None if nothing was found."""
    response = requests.get(
        NOMINATIM_URL,
        params={"q": address, "format": "json", "limit": 1},
        headers={"User-Agent": "my_app/1.0 (admin@example.com)"},
        timeout=10,
    )
    response.raise_for_status()
    results = response.json()
    if not results:
        return None
    return {"latitude": float(results[0]["lat"]), "longitude": float(results[0]["lon"])}


def geocode_delivery_site(name: str):
    """Background job: fill the coordinates of one Delivery Site."""
    doc = frappe.get_doc("Delivery Site", name)
    try:
        location = geocode(doc.address_text)
    except requests.RequestException:
        frappe.log_error(title=f"Geocoding failed for {name}")
        return
    if location:
        doc.db_set(location)
```

```python
# in the Delivery Site controller
def on_update(self):
    if self.has_value_changed("address_text"):
        frappe.enqueue(
            "my_app.geocoding.geocode_delivery_site",
            queue="short",
            name=self.name,
            enqueue_after_commit=True,
        )
```

`Delivery Site` with the fields `address_text`, `latitude` and `longitude` is a placeholder for your own DocType.

For a service that needs a key, read it inside the server-side function and never return it from a whitelisted method:

```python
settings = frappe.get_single("My Integration Settings")
api_key = settings.get_password("api_key")
```

---

## 35.2 Sending Webhooks

**API vs webhook:**

| | API | Webhook |
|---|---|---|
| Direction | Pull (client requests) | Push (server sends) |
| Trigger | The client decides when | An event occurs |
| Use case | "Give me data now" | "Notify me when X happens" |

Frappe can send webhooks without any code. Create a **Webhook** document (search for "Webhook" in the Awesomebar) and set:

| Field | Meaning |
|---|---|
| DocType (`webhook_doctype`) | The DocType to watch |
| Doc Event (`webhook_docevent`) | `after_insert`, `on_update`, `on_submit`, `on_cancel`, `on_trash`, `on_update_after_submit` or `on_change` |
| Condition (`condition`) | Optional Python expression, e.g. `doc.grand_total > 1000` |
| Request URL, Request Method | Where and how to send |
| Headers (`webhook_headers`) | Extra HTTP headers |
| Request Structure | *Form URL-Encoded* with a field/key table (`webhook_data`), or *JSON* with a Jinja template (`webhook_json`) |
| Enable Security + Webhook Secret | Adds a signature header (below) |

A JSON body template:

```jinja
{
    "event": "sales_order.submitted",
    "name": "{{ doc.name }}",
    "customer": "{{ doc.customer }}",
    "grand_total": {{ doc.grand_total }}
}
```

How it behaves:

- The request is sent from a background job after the transaction commits, so a slow receiver does not slow the user down.
- Frappe makes up to three attempts.
- Each attempt is recorded in **Webhook Request Log**.
- With *Enable Security* on, Frappe adds the header `X-Frappe-Webhook-Signature`: the base64-encoded HMAC-SHA256 of the request body, keyed with the Webhook Secret. The receiver recomputes it to prove the request came from your site and was not altered.

---

## 35.3 Receiving Webhooks

An inbound webhook endpoint is a guest method: the caller has no Frappe login. That makes the signature the only thing standing between the internet and your database, so the endpoint must:

1. accept only POST,
2. verify an HMAC signature computed over the **raw request body** (not over re-serialised JSON, which may differ byte for byte),
3. compare signatures with `hmac.compare_digest` (constant time),
4. act only on an explicit allow-list of event types, never on a DocType or method name taken from the payload,
5. be rate limited,
6. be idempotent, because senders retry.

```python
# my_app/webhooks.py
import base64
import hashlib
import hmac
import json

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit

SIGNATURE_HEADER = "X-Frappe-Webhook-Signature"

# event name -> function that handles it. Nothing else is accepted.
HANDLERS = {
    "payment.received": "my_app.webhooks.handle_payment_received",
}


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=60, seconds=60)
def receive():
    raw_body = frappe.request.get_data()  # bytes, exactly as sent
    verify_signature(raw_body)

    try:
        payload = json.loads(raw_body)
    except ValueError:
        frappe.throw(_("Body must be JSON"), frappe.ValidationError)

    event = payload.get("event")
    event_id = payload.get("id")
    if event not in HANDLERS or not event_id:
        frappe.throw(_("Unsupported event"), frappe.ValidationError)

    # Idempotency: a retried delivery has the same id
    if frappe.db.exists("Integration Request", {"request_id": event_id}):
        return {"status": "duplicate"}

    log = frappe.get_doc({
        "doctype": "Integration Request",
        "integration_request_service": "Payment Provider",
        "request_id": event_id,
        "request_description": event,
        "data": frappe.as_json(payload),
        "status": "Queued",
    }).insert(ignore_permissions=True)  # the caller is Guest; the signature is the authorisation

    frappe.enqueue(HANDLERS[event], queue="short", log_name=log.name, enqueue_after_commit=True)
    return {"status": "accepted"}


def verify_signature(raw_body: bytes):
    secret = frappe.get_single("My Integration Settings").get_password("webhook_secret")
    expected = base64.b64encode(
        hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).digest()
    ).decode()
    received = frappe.get_request_header(SIGNATURE_HEADER) or ""
    if not hmac.compare_digest(expected, received):
        frappe.throw(_("Invalid signature"), frappe.AuthenticationError)


def handle_payment_received(log_name: str):
    log = frappe.get_doc("Integration Request", log_name)
    payload = json.loads(log.data)
    try:
        # ... create or update documents from the payload here ...
        log.handle_success({"processed": payload["id"]})
    except Exception:
        error = frappe.get_traceback()
        frappe.db.rollback()  # undo the half-finished work
        log.handle_failure({"error": error})
        frappe.db.commit()  # the worker rolls back after an exception; keep the Failed status
        raise
```

The endpoint is reachable at `/api/method/my_app.webhooks.receive`. The signature scheme above matches what Frappe's own Webhook DocType sends (35.2), so one Frappe site can call another. A third-party provider will have its own header name and encoding (often hex instead of base64, sometimes with a timestamp to stop replays); follow its documentation, but keep the six rules.

`My Integration Settings` is a placeholder for a Single DocType of your app with a Password field `webhook_secret`.

---

## 35.4 Exposing a Local Site with ngrok

ngrok creates a secure tunnel from a public URL to your local Frappe instance. Useful for testing webhooks, sharing dev sites, and OAuth callbacks.

**Setup:**

```bash
cd frappe-bench
bench pip install pyngrok

# Set your ngrok authtoken (from dashboard.ngrok.com)
bench --site mysite set-config ngrok_authtoken YOUR_TOKEN
bench --site mysite set-config http_port 8000

# Start bench first
bench start

# In another terminal, start ngrok tunnel
bench --site mysite ngrok --bind-tls
```

**Manual ngrok (alternative):**

```bash
ngrok config add-authtoken YOUR_TOKEN  # One-time setup (ngrok v3)
ngrok http 8000 --host-header=mysite   # the header selects the Frappe site
```

ngrok prints a public HTTPS URL that forwards to your local port 8000.

**Alternatives:** Cloudflare Tunnel (`cloudflared`), localtunnel, pagekite.

**Important:** ngrok is for development/testing only. Never use it as a permanent production solution.

---

## 35.5 Integration Request: Logging External Calls

`Integration Request` is a core DocType for recording inbound and outbound integration calls. Status values: `Queued`, `Authorized`, `Completed`, `Cancelled`, `Failed`.

```python
import frappe
import requests
from frappe.integrations.utils import create_request_log


def push_invoice(invoice_name: str, payload: dict):
    log = create_request_log(
        data=payload,
        service_name="My Accounting API",
        reference_doctype="Sales Invoice",
        reference_docname=invoice_name,
    )
    try:
        response = requests.post("https://api.example.com/invoices", json=payload, timeout=15)
        response.raise_for_status()
    except requests.RequestException as e:
        log.handle_failure({"error": str(e)})
        frappe.db.commit()  # raising rolls back; without this the log would stay "Queued"
        raise
    log.handle_success(response.json())
    return response.json()
```

Run `push_invoice` in a background job (`frappe.enqueue(..., enqueue_after_commit=True)`), never inside a document event: `create_request_log` and the code above commit, which would make a half-finished save permanent.

Do not pass secrets (an `Authorization` header, tokens in the payload) to `create_request_log`: the log is readable by anyone with access to Integration Request.

**Find failures:**

```python
failed = frappe.get_all(
    "Integration Request",
    filters={"status": "Failed"},
    fields=["name", "integration_request_service", "error", "reference_doctype", "reference_docname"],
)
```

Old entries are removed by the retention rules in **Log Settings**.

---

## 35.6 Building SPAs with Frappe and Doppio

**Doppio** is a third-party Frappe app that scaffolds a Single Page Application (Vue or React) inside your custom app. The SPA is served by Frappe and talks to it through the same REST API and session cookie as Desk. The steps below follow Doppio's README at the time of writing; check it for the current options.

**Install:**

```bash
bench get-app https://github.com/NagariaHussain/doppio
bench new-app myapp
bench --site mysite install-app myapp
bench add-spa --app myapp --tailwindcss --typescript
```

**Project structure after scaffolding:**

```
myapp/
├── dashboard/              # SPA source (Vue/React)
│   ├── src/
│   ├── vite.config.js
│   └── proxyOptions.js
├── public/dashboard/       # Built assets (auto-created)
└── www/dashboard.html      # HTML entry point (auto-created)
```

**Configure proxy (`dashboard/proxyOptions.js`):**

```javascript
const frappeTargetPort = 8000;
const router = (req) => {
    const siteName = (req.headers.host || "").split(":")[0];
    return `http://${siteName}:${frappeTargetPort}`;
};

export default {
    "^/(app|api|assets|files|private)": {
        target: `http://127.0.0.1:${frappeTargetPort}`,
        ws: true,
        changeOrigin: true,
        router
    }
};
```

**Configure build (`dashboard/vite.config.js`):**

```javascript
import { defineConfig } from "vite";
import vue from "@vitejs/plugin-vue";
import proxyOptions from "./proxyOptions";

export default defineConfig({
    plugins: [vue()],
    server: { port: 8080, proxy: proxyOptions },
    build: {
        outDir: "../myapp/public/dashboard",
        emptyOutDir: true,
    }
});
```

**Register routes in `hooks.py`:**

```python
website_route_rules = [
    {"from_route": "/dashboard/<path:app_path>", "to_route": "dashboard"},
    {"from_route": "/dashboard", "to_route": "dashboard"},
]
```

**Build for production:**

```bash
cd apps/myapp/dashboard
yarn build
```

**Development:**

```bash
yarn dev  # Runs on port 8080, proxies API to Frappe on 8000
```

---

## Exercises

Try each exercise yourself first, then compare with the [solutions](SOLUTIONS.md).

1. **Starting state:** a site with ERPNext and a public request-inspection URL (or a second local site reached through ngrok). **Task:** configure a Webhook that fires when a Sales Order is submitted, with a JSON body and *Enable Security* on. **Done when:** the receiver shows the request with the `X-Frappe-Webhook-Signature` header, a Webhook Request Log entry exists, and a short script of yours recomputes the same signature from the received body and the secret.
2. **Starting state:** the `receive` endpoint from 35.3 installed in a custom app. **Task:** call it with `curl` three ways: correctly signed, with one byte of the body changed, and correctly signed twice with the same `id`. **Done when:** the responses are accepted, HTTP 401, and accepted then duplicate, and exactly one Integration Request exists.
3. **Starting state:** a DocType with an address field and the geocoding job from 35.1. **Task:** make the external call fail (wrong URL or no network). **Done when:** saving the document still succeeds, an Error Log entry is created by the job, and the coordinates are filled after you fix the URL and save again.
