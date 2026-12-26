# Chapter 11: E-commerce Platform Development

## 🎯 Learning Objectives

By the end of this chapter, you will be able to:

- **Decide** what to reuse from ERPNext (items, prices, stock, quotations, orders) and what to write yourself
- **Expose** a guest-safe, rate-limited product catalog API
- **Model** a shopping cart as a draft `Quotation` instead of inventing new DocTypes
- **Convert** a cart into a `Sales Order` with an ownership check
- **Collect** payment without risking a double charge
- **Notify** an external system after an order is committed

> **Scope.** This chapter is a worked example built only on standard ERPNext DocTypes and
> fields. It is not one of the three installable project apps; those live under
> `projects/` (Asset Management, Production Planning, Vendor Portal). The code below is
> meant to be placed in your own app, shown here as `myapp/shop/`.

## 📚 Chapter Topics

### 11.1 What ERPNext Already Gives You

Do not build a parallel data model for a shop. ERPNext already has the records:

| Need | Standard DocType | Notes |
|------|------------------|-------|
| Product master | `Item` | Stock, UOM, variants |
| What is visible online | `Website Item` | `published`, `web_item_name`, `website_image`, `route`, `website_warehouse` |
| Price | `Item Price` | One row per item and `Price List` |
| Stock | `Bin` | `actual_qty` per item and warehouse |
| Cart | `Quotation` | `order_type = "Shopping Cart"`, `docstatus = 0` |
| Order | `Sales Order` | Created from the quotation |
| Payment | `Payment Request` → `Payment Entry` | Gateway integrations live in the `payments` app |

> **Version note.** In v14 the `Website Item` DocType and the shopping cart ship inside
> ERPNext (`erpnext/e_commerce`). In **v15** they were moved to the separate
> [`webshop`](https://github.com/frappe/webshop) app, so the code in this chapter needs
> `webshop` installed on v15. The field names used here are the same in both. The old
> `Item.show_in_website` field no longer exists in either version.

If the standard shop pages are enough for your client, install `webshop` and stop here.
Write the endpoints below only when you need a custom storefront (a mobile app, a
headless front end) talking to ERPNext.

### 11.2 A Guest-Safe Catalog API

Three rules for any endpoint with `allow_guest=True`: rate-limit it, cap the page size,
and return only fields you have chosen. The example also loads prices and stock with one
query each instead of one query per product.

```python
# myapp/shop/catalog.py
import frappe
from frappe.rate_limiter import rate_limit
from frappe.utils import cint


@frappe.whitelist(allow_guest=True)
@rate_limit(limit=60, seconds=60)
def get_catalog(item_group=None, page=1, page_size=20):
	"""Published products, with price and an in-stock flag."""
	page = max(cint(page), 1)
	page_size = min(max(cint(page_size), 1), 100)

	filters = {"published": 1}
	if item_group:
		filters["item_group"] = item_group

	items = frappe.get_all(
		"Website Item",
		filters=filters,
		fields=["item_code", "web_item_name", "item_group", "website_image", "route", "website_warehouse"],
		order_by="ranking desc, web_item_name asc",
		start=(page - 1) * page_size,
		page_length=page_size,
	)
	if not items:
		return {"items": [], "page": page}

	codes = [d.item_code for d in items]
	prices = get_prices(codes)
	stocked = get_stocked(codes)

	for d in items:
		warehouse = d.pop("website_warehouse")  # internal detail, not for guests
		d.price = prices.get(d.item_code)
		# A flag, not the quantity: exact stock levels are business data.
		d.in_stock = (d.item_code, warehouse) in stocked if warehouse else None

	return {"items": items, "page": page}


def get_prices(item_codes):
	"""One query for all prices.

	shortcut: ignores valid_from/valid_upto and customer-specific prices;
	use erpnext.stock.get_item_details.get_item_details when you need those.
	"""
	price_list = frappe.db.get_single_value("Selling Settings", "selling_price_list")
	rows = frappe.get_all(
		"Item Price",
		filters={"item_code": ["in", item_codes], "price_list": price_list, "selling": 1},
		fields=["item_code", "price_list_rate"],
	)
	return {r.item_code: r.price_list_rate for r in rows}


def get_stocked(item_codes):
	"""One query for stock: the set of (item_code, warehouse) pairs with stock."""
	rows = frappe.get_all(
		"Bin",
		filters={"item_code": ["in", item_codes], "actual_qty": [">", 0]},
		fields=["item_code", "warehouse"],
	)
	return {(r.item_code, r.warehouse) for r in rows}
```

`frappe.get_all` skips permission checks. That is deliberate here: guests have no read
permission on `Website Item`, and the function itself decides what is public
(`published = 1` and a fixed field list). Never pass client-supplied `fields` or
`filters` straight into `get_all` from a guest endpoint.

### 11.3 The Cart Is a Draft Quotation

A draft `Quotation` with `order_type = "Shopping Cart"` already has line items, pricing
rules, taxes and totals. No new DocType is needed.

The cart must belong to the logged-in user's customer. The link between a portal user
and a `Customer` is the user's `Contact`:

```python
# myapp/shop/cart.py
from contextlib import contextmanager

import frappe
from frappe import _
from frappe.utils import flt


@contextmanager
def as_system():
	"""Run a block with system rights, then switch back to the caller.

	ERPNext prices every line through get_item_details, which checks read permission
	on Item. A portal user has none, and the document's ignore_permissions flag does
	not reach that check. Use this only after the code has established that the
	document belongs to the caller.

	Documents created in the block are owned by Administrator. set_user() also replaces
	the session id and data and empties form_dict, so those are put back as well.
	"""
	session, form_dict = frappe.local.session, frappe.local.form_dict
	user, sid, data = session.user, session.sid, session.data
	frappe.set_user("Administrator")
	try:
		yield
	finally:
		frappe.set_user(user)
		session.sid, session.data = sid, data
		frappe.local.form_dict = form_dict


def get_customer():
	"""Customer linked to the session user through their Contact."""
	contact = frappe.db.get_value("Contact", {"user": frappe.session.user})
	customer = contact and frappe.db.get_value(
		"Dynamic Link",
		{"parenttype": "Contact", "parent": contact, "link_doctype": "Customer"},
		"link_name",
	)
	if not customer:
		frappe.throw(_("No customer is linked to your user."), frappe.PermissionError)
	return customer


def get_cart(create=False):
	"""The open cart of the session user's customer, or a new unsaved one.

	The cart belongs to the customer: two contacts of the same customer share it. Add
	`contact_person` to the filters and to the new cart if each contact needs their own.
	"""
	customer = get_customer()
	name = frappe.db.get_value(
		"Quotation",
		{
			"quotation_to": "Customer",
			"party_name": customer,
			"order_type": "Shopping Cart",
			"docstatus": 0,
		},
	)
	if name:
		return frappe.get_doc("Quotation", name)
	if not create:
		return None

	cart = frappe.new_doc("Quotation")
	cart.quotation_to = "Customer"
	cart.party_name = customer
	cart.order_type = "Shopping Cart"
	return cart  # not inserted yet: a Quotation needs at least one item


@frappe.whitelist(methods=["POST"])
def add_to_cart(item_code, qty=1):
	qty = flt(qty)
	if qty <= 0:
		frappe.throw(_("Quantity must be greater than zero."))
	if not frappe.db.exists("Website Item", {"item_code": item_code, "published": 1}):
		frappe.throw(_("This item is not available."))

	cart = get_cart(create=True)
	row = next((d for d in cart.items if d.item_code == item_code), None)
	if row:
		row.qty += qty
	else:
		# No rate is passed. Quotation validation fetches it from the price list,
		# so the browser cannot choose its own price.
		cart.append("items", {"item_code": item_code, "qty": qty})

	# The portal user has no write permission on Quotation; get_cart() has already
	# restricted the document to their own cart.
	with as_system():
		cart.save()
	return {"cart": cart.name, "lines": len(cart.items), "grand_total": cart.grand_total}
```

Two things to notice:

- `as_system()` is entered only *after* the code has established that the document
  belongs to the caller. It is never a substitute for that check. Keep the block as
  small as the save itself.
- Money comes from the server. The client sends an item code and a quantity, nothing else.

### 11.4 Checkout: Order First, Then Payment

The endpoint takes no cart id from the client, so there is nothing to tamper with: it
loads the caller's own cart. ERPNext's own mapper creates the order, so taxes, price
rules and the quotation's status are handled the standard way.

```python
# myapp/shop/checkout.py
import frappe
from frappe import _
from erpnext.selling.doctype.quotation.quotation import _make_sales_order

from myapp.shop.cart import as_system, get_cart


@frappe.whitelist(methods=["POST"])
def place_order():
	cart = get_cart()
	if not cart or not cart.items:
		frappe.throw(_("Your cart is empty."))

	# get_cart() returned the caller's own cart; see as_system() in cart.py.
	with as_system():
		cart.submit()
		order = _make_sales_order(cart.name, ignore_permissions=True)
		order.delivery_date = frappe.utils.add_days(frappe.utils.nowdate(), 7)
		order.insert()
		order.submit()
	return {"order": order.name, "grand_total": order.grand_total}
```

If you do accept a document name from the client in any endpoint, check it before use:

```python
order = frappe.get_doc("Sales Order", order_name)
if order.customer != get_customer():
	frappe.throw(_("Not permitted"), frappe.PermissionError)
```

**Payment.** The supported route is a `Payment Request` against the Sales Order
(`erpnext.accounts.doctype.payment_request.payment_request.make_payment_request`), with
the gateway configured through the `payments` app. The gateway's callback then creates
the `Payment Entry`. Use that unless you have a gateway the `payments` app does not cover.

If you must call a gateway yourself, keep these rules:

1. **The order already exists** before you charge. Never create the order inside the same
   `try` block as the charge: if the charge succeeds and order creation fails, a blanket
   `except` tells the customer "try again" and they pay twice.
2. **Send an idempotency key** (the order name), so a retry cannot create a second charge.
3. **Catch only transport errors** around the HTTP call, and log the request and response.
4. **Amounts in minor units** are computed with rounding, never by truncating a float.

```python
# myapp/shop/payment.py
import frappe
import requests
from frappe import _
from frappe.integrations.utils import create_request_log
from frappe.utils import flt

from myapp.shop.cart import get_customer


@frappe.whitelist(methods=["POST"])
def pay_order(order_name, payment_token):
	order = frappe.get_doc("Sales Order", order_name)
	if order.customer != get_customer() or order.docstatus != 1:
		frappe.throw(_("Not permitted"), frappe.PermissionError)

	payload = {
		# shortcut: assumes a 2-decimal currency; zero-decimal currencies (JPY) need no * 100.
		"amount": int(round(flt(order.grand_total) * 100)),
		"currency": order.currency,
		"reference": order.name,
		"token": payment_token,
	}
	log = create_request_log(
		# The card token is a secret: it is sent to the gateway but not stored in the log.
		data={k: v for k, v in payload.items() if k != "token"},
		service_name="Payment Gateway",
		reference_doctype=order.doctype,
		reference_docname=order.name,
	)

	try:
		response = requests.post(
			frappe.conf.payment_gateway_url,
			json=payload,
			headers={
				"Authorization": f"Bearer {frappe.conf.payment_gateway_key}",
				"Idempotency-Key": order.name,
			},
			timeout=30,
		)
		response.raise_for_status()
	except requests.RequestException as e:
		log.handle_failure({"error": str(e)})
		# We do not know whether the charge went through. Do not say "try again".
		return {"status": "pending", "order": order.name}

	result = response.json()
	log.handle_success(result)
	return {"status": result.get("status"), "order": order.name}
```

`payment_gateway_url` and `payment_gateway_key` are keys you add to `site_config.json`;
the request and response shape depends on your gateway. Treat the endpoint's return value
as advisory only: the order is marked paid when the gateway's signed webhook arrives and
you create the `Payment Entry`, not when the browser says so.

### 11.5 Telling Another System About an Order

A `doc_events` handler runs inside the database transaction of the save. Calling an
external HTTP API there slows down every submit and can announce an order that is later
rolled back. Enqueue the call so it runs after the commit:

```python
# hooks.py
doc_events = {
	"Sales Order": {
		"on_submit": "myapp.shop.webhooks.queue_fulfilment_notice",
	}
}
```

```python
# myapp/shop/webhooks.py
import frappe
import requests
from frappe.integrations.utils import create_request_log


def queue_fulfilment_notice(doc, method=None):
	if not frappe.conf.get("fulfilment_webhook_url"):
		return
	frappe.enqueue(
		"myapp.shop.webhooks.send_fulfilment_notice",
		queue="short",
		enqueue_after_commit=True,
		order_name=doc.name,
	)


def send_fulfilment_notice(order_name):
	doc = frappe.get_doc("Sales Order", order_name)
	payload = {
		"event": "order_submitted",
		"order": doc.name,
		"customer": doc.customer,
		"items": [{"item_code": d.item_code, "qty": d.qty} for d in doc.items],
		"total": doc.grand_total,
	}
	log = create_request_log(
		data=payload,
		service_name="Fulfilment Webhook",
		reference_doctype=doc.doctype,
		reference_docname=doc.name,
	)
	try:
		r = requests.post(frappe.conf.fulfilment_webhook_url, json=payload, timeout=10)
		r.raise_for_status()
	except requests.RequestException as e:
		# A webhook failure must not undo the order. Log it; retry from the log.
		log.handle_failure({"error": str(e)})
		return
	log.handle_success({"status_code": r.status_code})
```

For simple cases, the built-in **Webhook** DocType does the same job with no code.

### 11.6 Rendering Product Data Safely

Product names, descriptions and review text are data typed by someone else. Putting them
into the page with `innerHTML` or a template literal is stored XSS:

```javascript
// Wrong: runs any <script> or onerror= that is in the product name
card.innerHTML = `<h3>${item.web_item_name}</h3>`;

// Right: the browser treats the value as text
const title = document.createElement("h3");
title.textContent = item.web_item_name;
card.appendChild(title);
```

Jinja portal templates do **not** escape values: autoescaping is off in Frappe. Write
`{{ item.web_item_name | e }}` for every value a user can type.

## 🛠️ Practical Exercises

Try each exercise yourself first, then compare with the [solutions](SOLUTIONS.md).

### Exercise 11.1: Catalog Search

Add an optional `search` argument to `get_catalog` that matches `web_item_name`.

- **Starting state:** the `catalog.py` from 11.2 in your app; a site with at least five published Website Items.
- **Acceptance criteria:** `GET /api/method/myapp.shop.catalog.get_catalog?search=chair` as Guest returns only matching items; a `search` value containing `%` or `'` returns a normal (possibly empty) result, not an error; `page_size=5000` still returns at most 100 rows.

### Exercise 11.2: Remove From Cart

Write `remove_from_cart(item_code)`.

- **Starting state:** `cart.py` from 11.3; a portal user linked to a Customer through a Contact, with two items in their cart.
- **Acceptance criteria:** removing one item leaves the other and updates `grand_total`; removing the last item deletes the draft Quotation; a second portal user calling the method never changes the first user's cart; the method rejects GET requests.

### Exercise 11.3: Test the Ownership Check

Write a test for `pay_order`.

- **Starting state:** `payment.py` from 11.4; the test setup from Chapter 15.
- **Acceptance criteria:** a test that submits a Sales Order for customer A, calls `pay_order` as a user linked to customer B, and asserts `frappe.PermissionError`; the test passes with `bench --site <site> run-tests --module <your test module>` and makes no real HTTP call.

## 🚀 Best Practices

- **Reuse the standard DocTypes.** Item, Website Item, Item Price, Bin, Quotation, Sales Order, Payment Request.
- **Guest endpoints:** rate limit, page-size cap, fixed field list, no exact stock numbers.
- **Never trust client-supplied prices, totals or document names.** Recompute on the server and check ownership.
- **Charge once.** Order before charge, idempotency key, narrow `except`, webhook as the source of truth.
- **External calls go in background jobs** enqueued after commit, with an Integration Request log.
- **Escape on output.** `textContent` in JavaScript, `| e` in Jinja.

## 📖 Further Reading

- [Frappe Framework documentation](https://docs.frappe.io/framework)
- [`webshop` app source](https://github.com/frappe/webshop)
- [`payments` app source](https://github.com/frappe/payments)

## 🎯 Chapter Summary

- An ERPNext shop is mostly configuration of existing DocTypes; custom code is a thin API layer.
- The cart is a draft Quotation; the server sets every price.
- Every endpoint either serves fixed public data or proves the caller owns the document.
- Payment and outbound notifications are designed around failure: nothing is charged twice and nothing external runs inside the transaction.

---

**Next Chapter**: CRM system development.
