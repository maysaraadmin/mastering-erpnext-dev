# Chapter 39: Multi-Company Setup

## Learning Objectives

By the end of this chapter you will be able to:

- Explain which ERPNext records are shared between companies and which belong to one company
- Create a company tree, each company with its own chart of accounts
- Restrict users to their company with User Permissions
- Set up internal customers and suppliers for inter-company transactions
- Produce consolidated financial statements for a group

Field names and behaviour were checked against ERPNext `version-15`.

> For an architecture overview see `resources/diagrams/erpnext_architecture.md`.

## 39.1 The model: one site, many companies

All companies of a group live in **one site** and therefore one database. ERPNext separates them with a `company` field on the records that need it.

| Shared by all companies | Belongs to one company |
| --- | --- |
| Customer, Supplier | Account (the chart of accounts) |
| Item, Item Group, UOM | Cost Center |
| Customer Group, Supplier Group, Territory | Warehouse |
| Price List | Every transaction: Sales Order, Purchase Invoice, Journal Entry, Stock Entry, … |
| Address, Contact | Tax templates |
| | Employee |

Consequences worth remembering:

- **Customer, Supplier and Item have no `company` field.** You do not create them once per company and you cannot filter them by company.
- **Each company has its own chart of accounts.** Account, Cost Center and Warehouse names end with the company abbreviation, for example `Debtors - AR`.
- **Company-specific settings of a shared master sit in child tables.** A Customer's receivable account per company is in its `accounts` table (rows of `company`, `account`), its credit limit per company is in `credit_limits` (rows of `company`, `credit_limit`), and an Item's default warehouse per company is in `item_defaults`.

If two businesses must not share customers, items or users at all, they are not a multi-company setup; give each its own site.

## 39.2 Creating a company tree

A group company has **Is Group** checked; subsidiaries point to it with **Parent Company**. Creating a Company also creates its chart of accounts, default cost centers and default warehouses.

From the UI: create a new record in the Company list. From code (for setup scripts and tests):

```python
import frappe

holding = frappe.get_doc(
    {
        "doctype": "Company",
        "company_name": "Acme Holdings",
        "abbr": "AH",
        "default_currency": "USD",
        "country": "United States",
        "is_group": 1,
    }
).insert()

retail = frappe.get_doc(
    {
        "doctype": "Company",
        "company_name": "Acme Retail",
        "abbr": "AR",
        "default_currency": "USD",
        "country": "United States",
        "parent_company": holding.name,
        # copy the parent's chart so consolidation lines up account by account
        "create_chart_of_accounts_based_on": "Existing Company",
        "existing_company": holding.name,
    }
).insert()
```

Basing a subsidiary's chart on the parent's keeps account names aligned, which is what the consolidated reports match on. Subsidiaries may use a different currency; the consolidated report converts to the presentation currency you choose.

## 39.3 Restricting users to a company

Do not create a set of roles per company. Roles say *what* a user may do; **User Permissions** say *on which records*.

A User Permission on Company restricts the user to documents whose `company` field (or any other Link to Company) has that value:

```python
frappe.get_doc(
    {
        "doctype": "User Permission",
        "user": "accountant@acme-retail.example",
        "allow": "Company",
        "for_value": "Acme Retail",
    }
).insert()
```

Or create it from the User Permission list in Desk. Things to know:

- It applies to every DocType with a Link to Company unless you untick **Apply To All Document Types** and choose one.
- A user with no User Permission on Company sees all companies (subject to their roles).
- Shared masters such as Customer are not restricted by this, because they have no link to Company.
- A Link field with **Ignore User Permissions** set is exempt.

## 39.4 Inter-company transactions

When one group company sells to another, both sides must be booked. ERPNext links the two documents through **internal** parties.

Setup, for "Acme Retail buys from Acme Manufacturing":

1. Create a **Customer** that stands for the buyer: check **Is Internal Customer**, set **Represents Company** to `Acme Retail`, and in **Allowed To Transact With** add `Acme Manufacturing`.
2. Create a **Supplier** that stands for the seller: check **Is Internal Supplier**, set **Represents Company** to `Acme Manufacturing`, and in **Allowed To Transact With** add `Acme Retail`.
3. Create a **Price List** with both **Buying** and **Selling** ticked, and select it on the first document. With any other price list ERPNext refuses to create the counterpart: "Selected Price List should have buying and selling fields checked."

Then:

- In `Acme Manufacturing`, create and submit a Sales Order (or Sales Invoice) for the internal customer.
- On the submitted document use *Create > Inter Company Purchase Order* (or *Inter Company Purchase Invoice*). ERPNext creates the matching document in `Acme Retail` with the internal supplier and links the two (`inter_company_order_reference` on the orders).

For transfers of money or balances without goods, use a Journal Entry with **Entry Type** `Inter Company Journal Entry` in one company, then create the linked entry in the other from it.

Do not write code that switches the session user or copies documents between companies by hand; the standard buttons call whitelisted functions (for example `erpnext.selling.doctype.sales_order.sales_order.make_inter_company_purchase_order`) that you can call from your own automation.

## 39.5 Consolidated reporting

Open the **Consolidated Financial Statement** report:

- **Company**: choose the group company.
- **Report**: Profit and Loss Statement, Balance Sheet or Cash Flow.
- **Presentation Currency**: the currency to convert all companies into.

The report shows one column per company in the tree plus the group total, matching accounts by name across the charts.

If you need your own cross-company report, query GL Entry and always exclude cancelled entries with `is_cancelled = 0`:

```python
import frappe


def totals_by_company(from_date, to_date):
    return frappe.get_all(
        "GL Entry",
        filters={"is_cancelled": 0, "posting_date": ["between", [from_date, to_date]]},
        fields=["company", "sum(debit) as debit", "sum(credit) as credit"],
        group_by="company",
    )
```

## 39.6 Checklist

- [ ] One site; one Company record per legal entity; group companies marked **Is Group**
- [ ] Subsidiary charts based on the parent's chart
- [ ] User Permissions on Company for every user who must not see the whole group
- [ ] Internal Customer and Supplier created for every pair of companies that trade
- [ ] Per-company receivable/payable accounts and credit limits set on shared customers and suppliers where they differ
- [ ] Consolidated Financial Statement reviewed with the finance team before go-live

## Exercises

Try each exercise yourself first, then compare with the [solutions](SOLUTIONS.md).

1. **Starting state:** a fresh site with ERPNext and the setup wizard completed. **Task:** create a group company and two subsidiaries whose charts are based on the group's. **Done when:** the Company tree shows both subsidiaries under the group, and each has its own `Debtors - <abbr>` account.
2. **Starting state:** the three companies from exercise 1 and a user with the Accounts User role. **Task:** restrict the user to one subsidiary. **Done when:** logged in as that user, the Sales Invoice list shows only that company's invoices and creating one for the other company is refused.
3. **Starting state:** the two subsidiaries from exercise 1. **Task:** set up internal parties and a shared price list, and sell one item from the first to the second. **Done when:** a submitted Sales Order in the first company and a Purchase Order in the second reference each other.
