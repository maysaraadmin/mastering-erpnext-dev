# Chapter 39: Exercise Solutions

Try each [exercise](README.md) first. Use a test site: companies with transactions are hard to remove.

## Exercise 1: A Group with Two Subsidiaries

```python
# myapp/group_setup.py
import frappe


def make_company(name, abbr, parent=None):
    company = frappe.new_doc("Company")
    company.company_name = name
    company.abbr = abbr
    company.default_currency = "USD"
    company.country = "United States"
    if parent:
        company.parent_company = parent
        company.create_chart_of_accounts_based_on = "Existing Company"
        company.existing_company = parent
    else:
        company.is_group = 1
    return company.insert().name


def create_group():
    holding = make_company("Acme Holdings", "AH")
    make_company("Acme Manufacturing", "AM", parent=holding)
    make_company("Acme Retail", "AR", parent=holding)
```

```bash
bench --site <site> execute myapp.group_setup.create_group
```

```python
frappe.get_all("Company", filters={"parent_company": "Acme Holdings"}, pluck="name")
frappe.get_all("Account", filters={"name": ["like", "Debtors - %"]}, fields=["name", "company"])
```

Create the group first. Accounts that you add to the group's chart later are copied to its subsidiaries; accounts added to a subsidiary are not copied anywhere.

## Exercise 2: Restrict a User to One Company

```python
frappe.get_doc(
    {
        "doctype": "User Permission",
        "user": "<user>",
        "allow": "Company",
        "for_value": "Acme Retail",
        "is_default": 1,
    }
).insert()
```

To check it without logging in as that user:

```python
frappe.set_user("<user>")
set(frappe.get_list("Sales Invoice", pluck="company", limit=0))                 # {'Acme Retail'}
frappe.has_permission("Sales Invoice", "read", doc="<invoice of Manufacturing>")  # False
frappe.set_user("Administrator")
```

An attempt to save an invoice for Acme Manufacturing ends with a permission error. `is_default` fills in the company on new documents, so the user does not have to choose the only value that is allowed.

Reports based on raw SQL do not know about User Permissions. Test every report that this user can open.

## Exercise 3: Sell from One Subsidiary to the Other

Acme Manufacturing sells to Acme Retail.

```python
# myapp/group_setup.py
def create_internal_parties():
    price_list = frappe.new_doc("Price List")
    price_list.update({"price_list_name": "Group Internal", "currency": "USD", "buying": 1, "selling": 1})
    price_list.insert()

    customer = frappe.new_doc("Customer")
    customer.update(
        {
            "customer_name": "Acme Retail (internal)",
            "customer_type": "Company",
            "is_internal_customer": 1,
            "represents_company": "Acme Retail",
        }
    )
    customer.append("companies", {"company": "Acme Manufacturing"})
    customer.insert()

    supplier = frappe.new_doc("Supplier")
    supplier.update(
        {
            "supplier_name": "Acme Manufacturing (internal)",
            "supplier_group": frappe.db.get_value("Supplier Group", {"is_group": 0}),
            "is_internal_supplier": 1,
            "represents_company": "Acme Manufacturing",
        }
    )
    supplier.append("companies", {"company": "Acme Retail"})
    supplier.insert()


def sell_between_companies(item_code, qty, rate):
    from erpnext.selling.doctype.sales_order.sales_order import make_inter_company_purchase_order

    order = frappe.new_doc("Sales Order")
    order.update(
        {
            "company": "Acme Manufacturing",
            "customer": "Acme Retail (internal)",
            "selling_price_list": "Group Internal",
            "delivery_date": frappe.utils.add_days(frappe.utils.today(), 7),
        }
    )
    order.append("items", {"item_code": item_code, "qty": qty, "rate": rate})
    order.insert()
    order.submit()

    purchase = make_inter_company_purchase_order(order.name)
    purchase.schedule_date = order.delivery_date
    for row in purchase.items:
        row.schedule_date = order.delivery_date
    purchase.insert()
    purchase.submit()
    return order.name, purchase.name
```

In the UI, this is *Create → Inter Company Order → Purchase Order* on the submitted Sales Order.

Both documents now show the other one in `inter_company_order_reference`:

```python
frappe.db.get_value("Sales Order", "<order>", "inter_company_order_reference")
frappe.db.get_value("Purchase Order", "<purchase order>", "inter_company_order_reference")
```

| Message | Cause |
|---|---|
| "Selected Price List should have buying and selling fields checked" | The Sales Order uses another price list |
| No supplier found, or the wrong one | **Represents Company** is missing or belongs to the other company |
| Not allowed to transact with the company | The **Allowed To Transact With** table lacks the partner's company |
