"""Outbound webhook: tell the vendor when a Purchase Order is submitted"""

import hashlib
import hmac
import json

import frappe
import requests
from frappe.utils.password import get_decrypted_password


def notify_vendor(doc, method=None):
	"""Purchase Order on_submit: queue a webhook if the supplier has a portal vendor."""
	vendor = frappe.db.get_value(
		"Vendor", {"supplier": doc.supplier, "status": "Active"}, ["name", "webhook_url"], as_dict=True
	)
	if not vendor or not vendor.webhook_url:
		return

	payload = {
		"event": "purchase_order.submitted",
		"purchase_order": doc.name,
		"transaction_date": str(doc.transaction_date),
		"schedule_date": str(doc.schedule_date),
		"grand_total": doc.grand_total,
		"items": [{"item_code": i.item_code, "qty": i.qty, "rate": i.rate} for i in doc.items],
	}
	# Never call a third party inside the submit transaction: send after commit, in a worker.
	frappe.enqueue(
		send_webhook,
		queue="short",
		enqueue_after_commit=True,
		vendor=vendor.name,
		url=vendor.webhook_url,
		payload=payload,
	)


def send_webhook(vendor, url, payload):
	"""
	POST the payload with an X-Webhook-Signature header: the hex HMAC-SHA256 of the
	raw body, keyed with the vendor's webhook secret. Receivers verify with:

	    expected = hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()
	    hmac.compare_digest(expected, request.headers["X-Webhook-Signature"])
	"""
	secret = get_decrypted_password("Vendor", vendor, "webhook_secret", raise_exception=False)
	if not secret:
		frappe.log_error(title=f"Vendor {vendor} has a webhook URL but no secret; not sent")
		return

	body = json.dumps(payload, separators=(",", ":")).encode()
	signature = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
	try:
		requests.post(
			url,
			data=body,
			headers={"Content-Type": "application/json", "X-Webhook-Signature": signature},
			timeout=10,
		).raise_for_status()
	except requests.RequestException:
		# shortcut: failures are only logged; add a retry queue if delivery must be guaranteed.
		frappe.log_error(title=f"Webhook delivery failed for vendor {vendor}")
