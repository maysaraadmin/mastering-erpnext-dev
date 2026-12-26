# Vendor Portal

A small REST API that lets a supplier's system read and acknowledge its own purchase orders, and receive a signed webhook when a new one is submitted. Requires ERPNext v15.

## Installation

```bash
# bench can only fetch an app that is its own Git repository, in a folder named after the app
cp -r /path/to/mastering-erpnext-dev/projects/vendor_portal ~/vendor_portal_app
cd ~/vendor_portal_app
git init && git add . && git commit -m "Initial commit"

cd ~/frappe-bench
bench get-app ~/vendor_portal_app
bench --site your-site.local install-app vendor_portal_app
```

## Setup

1. Create a **User** for the vendor's system and generate its keys under *Settings > API Access*.
2. Create a **Vendor** record linking that user to the **Supplier**. Optionally set a webhook URL and secret.

The user needs no ERPNext roles: every endpoint only returns purchase orders of the supplier linked to the calling user.

## Authentication

Frappe's built-in token authentication:

```
Authorization: token <api_key>:<api_secret>
```

## Endpoints

All paths are under `/api/method/vendor_portal_app.vendor_portal.api.`; results arrive in the `message` key. Each endpoint is limited to 100 calls per hour per IP.

| Method | Path | Parameters | Returns |
|---|---|---|---|
| GET | `vendor.get_purchase_orders` | `status` (optional) | Up to 100 submitted POs, newest first |
| GET | `purchase_order.get_purchase_order_details` | `purchase_order` | Header fields and item rows |
| POST | `purchase_order.acknowledge_purchase_order` | `purchase_order`, `acknowledgement_date`, `notes` (optional) | Adds a comment to the PO |

A PO that does not exist and a PO of another supplier give the same 403 response.

```bash
curl "http://localhost:8000/api/method/vendor_portal_app.vendor_portal.api.vendor.get_purchase_orders?status=To%20Receive" \
  -H "Authorization: token <api_key>:<api_secret>"
```

## Webhook

When a Purchase Order is submitted for a supplier with an active Vendor that has a webhook URL and secret, a background job posts:

```json
{
  "event": "purchase_order.submitted",
  "purchase_order": "PUR-ORD-2024-00001",
  "transaction_date": "2024-03-12",
  "schedule_date": "2024-03-20",
  "grand_total": 50000.0,
  "items": [{"item_code": "ITEM-001", "qty": 10.0, "rate": 5000.0}]
}
```

The `X-Webhook-Signature` header is the hex HMAC-SHA256 of the raw body, keyed with the webhook secret. Verify it before trusting the payload. Failed deliveries are written to Error Log and are not retried.

## License

MIT
