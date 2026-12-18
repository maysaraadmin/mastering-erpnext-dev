# SAP ↔ ERPNext Integration Pattern

This page shows how an integration with an external ERP such as SAP S/4HANA fits into
Frappe. The Frappe side uses only standard framework features. The SAP side (service
paths, field names, authentication) is **illustrative**: every SAP system is configured
differently, so take those details from your SAP team, not from this page.

## Components

```
        SAP S/4HANA                                   ERPNext (Frappe)
 ┌──────────────────────┐                 ┌──────────────────────────────────────┐
 │ OData services       │◄── HTTPS ───────┤ RQ worker: push job                  │
 │ (create order, ...)  │     push        │   enqueued after commit from         │
 │                      │                 │   a doc_events handler               │
 │                      │                 │                                      │
 │ OData services       │─── HTTPS ──────►│ RQ worker: pull job                  │
 │ (read partners, ...) │     pull        │   started by scheduler_events        │
 └──────────────────────┘                 │                                      │
                                          │ Integration Request  (log per call)  │
                                          │ custom_sap_id        (link per doc)  │
                                          │ custom_sap_sync_status (Pending /    │
                                          │                      Synced / Failed)│
                                          └──────────────────────────────────────┘
```

```mermaid
sequenceDiagram
    participant U as User
    participant W as Web worker
    participant Q as redis_queue
    participant J as RQ worker
    participant S as SAP OData

    U->>W: submit Sales Order
    W->>W: on_submit: status = Pending
    W->>Q: enqueue push (after commit)
    W-->>U: response (no waiting for SAP)
    Q->>J: push job
    J->>J: create Integration Request
    J->>S: POST order
    alt success
        S-->>J: SAP document number
        J->>J: custom_sap_id, status = Synced
    else failure
        S-->>J: error / timeout
        J->>J: log failure, status = Failed
    end
    Note over J,S: hourly scheduler job re-queues Failed documents
```

There is no message broker in this design. Frappe already has a queue (Redis + RQ) and a
scheduler; add Kafka or RabbitMQ only if the other side requires it.

## Design Rules

1. **Never call the external system inside the user's request.** Enqueue with `enqueue_after_commit=True`, so the job cannot run for a document that was rolled back.
2. **Every document carries the other system's ID** in a custom field. That makes every operation an upsert and safe to repeat.
3. **Every call is logged** as an Integration Request, with the payload and the response.
4. **Failures are data, not exceptions.** Mark the document Failed and let a scheduled job retry. `frappe.enqueue` has no delayed execution, so retries come from the scheduler.
5. **Credentials** live in a settings DocType with a Password field (read with `get_password`) or in `site_config.json`, never in code.

## Outbound: Push a Sales Order

Prerequisite: custom fields `custom_sap_id` (Data, read only) and `custom_sap_sync_status`
(Select: Pending, Synced, Failed) on Sales Order, created with `create_custom_fields`.

```python
# hooks.py
doc_events = {
	"Sales Order": {"on_submit": "myapp.sap.outbound.queue_push"},
}
scheduler_events = {
	"hourly": ["myapp.sap.outbound.retry_failed"],
}
```

```python
# myapp/sap/outbound.py
import frappe
import requests
from frappe.integrations.utils import create_request_log


def queue_push(doc, method=None):
	doc.db_set("custom_sap_sync_status", "Pending", update_modified=False)
	frappe.enqueue(
		"myapp.sap.outbound.push_sales_order",
		queue="long",
		enqueue_after_commit=True,
		order_name=doc.name,
	)


def push_sales_order(order_name):
	doc = frappe.get_doc("Sales Order", order_name)
	if doc.custom_sap_id:
		return  # already in SAP: the job was queued twice

	payload = build_payload(doc)
	log = create_request_log(
		data=payload,
		service_name="SAP Sales Order",
		reference_doctype=doc.doctype,
		reference_docname=doc.name,
	)

	try:
		response = requests.post(
			frappe.conf.sap_base_url + frappe.conf.sap_sales_order_path,
			json=payload,
			auth=(frappe.conf.sap_user, frappe.conf.sap_password),
			timeout=60,
		)
		response.raise_for_status()
	except requests.RequestException as e:
		log.handle_failure({"error": str(e)})
		doc.db_set("custom_sap_sync_status", "Failed", update_modified=False)
		return

	result = response.json()
	log.handle_success(result)
	doc.db_set(
		{"custom_sap_id": extract_sap_id(result), "custom_sap_sync_status": "Synced"},
		update_modified=False,
	)


def retry_failed():
	names = frappe.get_all(
		"Sales Order",
		filters={"custom_sap_sync_status": "Failed", "docstatus": 1},
		pluck="name",
		limit=50,
	)
	for name in names:
		frappe.enqueue("myapp.sap.outbound.push_sales_order", queue="long", order_name=name)


def build_payload(doc):
	"""Map the Sales Order to the structure your SAP service expects (illustrative)."""
	return {
		"SoldToParty": frappe.db.get_value("Customer", doc.customer, "custom_sap_id"),
		"PurchaseOrderByCustomer": doc.po_no,
		"RequestedDeliveryDate": str(doc.delivery_date),
		"TransactionCurrency": doc.currency,
		"Items": [
			{"Material": d.item_code, "RequestedQuantity": d.qty, "RequestedQuantityUnit": d.uom}
			for d in doc.items
		],
	}


def extract_sap_id(result):
	"""Read the created document number from the response (depends on your service)."""
	return result["SalesOrder"]
```

A POST that timed out may still have created the order in SAP. Before retrying, a real
implementation asks SAP whether an order with this ERPNext reference already exists.

## Inbound: Pull Business Partners

```python
# myapp/sap/inbound.py
import frappe
import requests


def pull_customers():
	"""Scheduled job. Idempotent: running it twice changes nothing."""
	response = requests.get(
		frappe.conf.sap_base_url + frappe.conf.sap_business_partner_path,
		auth=(frappe.conf.sap_user, frappe.conf.sap_password),
		timeout=120,
	)
	response.raise_for_status()

	for partner in extract_partners(response.json()):
		try:
			upsert_customer(partner)
			frappe.db.commit()
		except Exception:
			frappe.db.rollback()
			frappe.log_error(title=f"SAP customer {partner.get('BusinessPartner')} failed")


def upsert_customer(partner):
	sap_id = partner["BusinessPartner"]
	name = frappe.db.get_value("Customer", {"custom_sap_id": sap_id})
	customer = frappe.get_doc("Customer", name) if name else frappe.new_doc("Customer")
	customer.custom_sap_id = sap_id
	customer.customer_name = partner["BusinessPartnerFullName"]
	customer.customer_type = "Company" if partner.get("BusinessPartnerCategory") == "2" else "Individual"
	customer.save()


def extract_partners(data):
	"""Return the list of partner records from the response (depends on your service)."""
	return data.get("value", [])
```

Notes:

- Address, phone and email are **not** Customer fields. They belong in `Address` and `Contact` documents linked to the customer; sync them as separate upserts.
- One bad record must not stop the run: each record is saved in its own transaction and failures go to the Error Log. A background job owns its transaction, so committing here is correct.
- For large volumes, page through the service and enqueue one job per page.

## Field Mapping Checklist

Agree on these with the SAP team before writing code:

| Topic | Decision to record |
|-------|--------------------|
| Master of each record | Which system may create and edit customers, items, prices |
| Keys | Which SAP number is stored in `custom_sap_id` for each DocType |
| Units and currencies | Conversion tables (SAP unit codes vs ERPNext UOM names) |
| Organisational data | How company codes, sales organisations and plants map to Company and Warehouse |
| Taxes | Which system calculates them |
| Deletions and cancellations | What a cancel in one system does in the other |
| Volume and timing | Records per day, acceptable delay, maintenance windows |

## Monitoring

- **Integration Request** list, filtered by status Failed.
- A list view or report on `custom_sap_sync_status = Failed`.
- **Error Log** for exceptions in the jobs; **RQ Job** for queue state.
