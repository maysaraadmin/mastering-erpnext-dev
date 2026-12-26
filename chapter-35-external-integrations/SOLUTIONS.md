# Chapter 35: Exercise Solutions

Try each [exercise](README.md) first. The app is called `my_app`, as in the chapter.

## Exercise 1: Send a Signed Webhook

Create a **Webhook**:

| Field | Value |
|---|---|
| DocType, Doc Event | Sales Order, `on_submit` |
| Request URL | Your inspection URL |
| Request Structure | JSON |
| Enable Security, Webhook Secret | Ticked, `my-test-secret` |

JSON Request Body:

```jinja
{
    "event": "sales_order.submitted",
    "name": {{ doc.name | tojson }},
    "customer": {{ doc.customer | tojson }},
    "grand_total": {{ doc.grand_total }}
}
```

`tojson` adds the quotes itself. It also keeps the JSON valid when a customer name contains a quotation mark.

Submit a Sales Order. The request is sent by a background worker, so the bench must be running. Save the **raw** body from the inspection page as `body.json`, exactly as received, and calculate the signature:

```python
# check_signature.py
import base64
import hashlib
import hmac
import sys

secret, path, received = sys.argv[1:4]
with open(path, "rb") as f:
    body = f.read()

expected = base64.b64encode(hmac.new(secret.encode(), body, hashlib.sha256).digest()).decode()
print("valid" if hmac.compare_digest(expected, received) else f"INVALID, expected {expected}")
```

```bash
python3 check_signature.py my-test-secret body.json "<X-Frappe-Webhook-Signature>"
```

If it says INVALID, the file is almost always the reason. The page showed formatted JSON, or your editor added a line break at the end. The signature covers every byte.

Use only test data: whatever you send to a public inspection page can be seen by others.

## Exercise 2: Call the Receiver Three Ways

```bash
URL="http://<site>:8000/api/method/my_app.webhooks.receive"
SECRET="my-test-secret"      # the same value as in My Integration Settings
BODY='{"event":"payment.received","id":"evt-001","amount":100}'

sign() { printf '%s' "$1" | openssl dgst -sha256 -hmac "$SECRET" -binary | base64; }
send() {
  curl -s -w " HTTP %{http_code}\n" -X POST "$URL" -H "Content-Type: application/json" \
    -H "X-Frappe-Webhook-Signature: $2" --data-binary "$1"
}

SIG=$(sign "$BODY")
send "$BODY" "$SIG"               # {"message":{"status":"accepted"}} HTTP 200
send "${BODY/100/900}" "$SIG"     # HTTP 401: the body no longer matches the signature
send "$BODY" "$SIG"               # {"message":{"status":"duplicate"}} HTTP 200
```

```python
frappe.db.count("Integration Request", {"request_id": "evt-001"})     # 1
```

- **`printf '%s'`,** not `echo`: `echo` adds a line break, and the signature would be wrong.
- **`--data-binary`** sends the body unchanged. `-d` removes line breaks.
- **A duplicate gets HTTP 200, not an error.** The sender only wants to know that you have the event. An error would make it try again.

The check for an existing `request_id` is not completely safe when the same event arrives twice in the same moment. For payments, add a unique index on a field that holds the event id, so that the database refuses the second one.

## Exercise 3: Survive a Failing Service

Turn off the network, or use a wrong address in `NOMINATIM_URL`, and restart the bench. Workers do not reload changed code by themselves.

1. Change `address_text` on a Delivery Site and save. The save succeeds at once, because the external call is in a background job, not in the request.
2. The job catches `requests.RequestException` and writes "Geocoding failed for …" to the Error Log.
3. Correct the address, restart, change `address_text` again and save. The coordinates are filled in.

Step 3 needs a *change*: `on_update` queues the job only when `has_value_changed("address_text")` is true. Saving the same address again does nothing. If the users should be able to retry without editing, extend the condition:

```python
def on_update(self):
    if self.has_value_changed("address_text") or (self.address_text and not self.latitude):
        frappe.enqueue(
            "my_app.geocoding.geocode_delivery_site",
            queue="short",
            name=self.name,
            enqueue_after_commit=True,
        )
```

The exercise's last criterion ("filled after you fix the URL and save again") needs this second version.
