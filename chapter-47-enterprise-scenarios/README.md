# Chapter 47: Enterprise Scenarios

> **These are hypothetical scenarios, not reports of real deployments.** The organisations are invented and no performance or business figures are claimed. Each scenario describes a situation you are likely to meet, the approach that fits how Frappe and ERPNext actually work, and the mistakes to avoid. Use them as design exercises.

## Learning Objectives

By the end of this chapter you will be able to:

- Recognise which requirements ERPNext covers with configuration and which need custom code
- Choose between one site and several sites for a group of legal entities or customers
- Plan for load using the mechanisms Frappe provides, instead of designs it does not support

## A few facts that shape every design

- **One site, one database.** A Frappe site owns exactly one database. A bench can serve many sites, each with its own database and its own `site_config.json`. Sites do not share tables.
- **Scale by adding processes, not by splitting the application.** Web requests are handled by gunicorn workers, background work by RQ workers on the `short`, `default` and `long` queues. Both can be increased, and can run on more than one machine if they share the same `sites` directory, database and Redis.
- **A site can read from a database replica.** Setting `read_from_replica` and `replica_host` in the site config lets code that opts in read from a replica. Writes always go to the primary.
- **Ledgers are written by the application.** GL Entries and Stock Ledger Entries are created by ERPNext controllers when documents are submitted. Anything that bypasses the controllers (raw SQL, `frappe.db.bulk_insert`) bypasses the ledgers too.

## Scenario 1: A manufacturer with three plants

**Situation.** One legal entity, three plants, shared item master, plant-specific stock and production planning.

**Approach.**

- One site, one Company, one Warehouse tree with a group warehouse per plant.
- Restrict plant users with User Permissions on Warehouse.
- Use standard BOM, Work Order and Material Request; add custom fields for plant-specific data instead of copying DocTypes.
- Put long planning runs in a background job on the `long` queue.

**Avoid.** A separate site per plant: the item master, BOMs and stock transfers between plants would all need integrations that a single site gives you for free.

## Scenario 2: A regulated business that must prove who changed what

**Situation.** Auditors want to see every change to financial documents and every approval.

**Approach.**

- Keep **Track Changes** on for the relevant DocTypes; each save then writes a Version record with the old and new values.
- Model approvals with the Workflow DocType so each transition is tied to a role and logged.
- Use submittable documents and amendments instead of editing after the fact; cancelled documents and their ledger entries remain in the system.
- Restrict sensitive fields with `permlevel`, and restrict reports and exports with the `report` and `export` permissions.
- **(v15+)** The Audit Trail page compares amended versions of a submitted document.

**Avoid.** Custom "audit log" tables written from client scripts. They can be bypassed through the API; Version records are written on the server.

## Scenario 3: A software company offering ERPNext to many customers

**Situation.** Each customer must be isolated from the others, with its own data, users and backups.

**Approach.**

- One site per customer on a shared bench, routed by host name (`bench config dns_multitenant on`).
- All sites on a bench run the same app code, so plan upgrades per bench, and use more than one bench if customers need different versions.
- Automate `bench new-site`, `install-app`, `backup` and `restore`. On Kubernetes the official Helm chart has jobs for these (Chapter 44).
- Per-customer settings go in that site's `site_config.json` or in Settings DocTypes, not in code branches.

**Avoid.** One site with a "tenant" field on every DocType. Permission rules, naming series, reports and every custom query would have to enforce the tenant, and one mistake leaks data between customers.

## Scenario 4: A retailer with a high volume of small sales

**Situation.** Many point-of-sale transactions per day across many stores; stock must stay correct.

**Approach.**

- Use POS Invoices with POS Opening and Closing Entries, so sales are consolidated into Sales Invoices at closing instead of each sale posting to the general ledger separately.
- Keep heavy reports off peak hours, or run them as prepared reports in the background.
- Measure before tuning: use the Recorder (Chapter 42) on a copy of production data to find the slow queries, then add indexes for those.
- Add gunicorn and RQ workers as load grows; add a read replica if reporting competes with transactions.

**Avoid.** Writing stock or GL entries from an external system directly into the database, or "last write wins" synchronisation of stock quantities. Stock balances are derived from the Stock Ledger; submit Stock Entries, Delivery Notes or POS Invoices through the API and let ERPNext post the ledger.

## Scenario 5: A group replacing a legacy ERP

**Situation.** Several companies in one group move from an older system with years of history.

**Approach.**

- One site with a Company tree (Chapter 39) if the companies share customers, suppliers and items.
- Migrate masters and opening balances, not the full transaction history (Chapter 40). Keep the old system read-only for look-ups.
- Run at least one full trial migration on a copy, and reconcile trial balance, receivables, payables and stock value with the legacy system before the real cut-over.
- Integrate remaining external systems through the REST API or webhooks (Chapter 35), with an Integration Request log for every call.

**Avoid.** Loading documents with raw SQL to "save time". The time is lost again reconciling ledgers that were never posted.

## Exercises

Try each exercise yourself first, then compare with the [solutions](SOLUTIONS.md).

1. **Starting state:** the description of Scenario 3. **Task:** write a one-page design for onboarding a new customer. **Done when:** it lists every `bench` command (or Helm job) involved, where the customer's settings live, and how you would restore that one customer from backup without touching the others.
2. **Starting state:** a test site with ERPNext. **Task:** turn on Track Changes for one custom DocType, change a document twice, and find the evidence. **Done when:** you can show the two Version records and say which user made each change.
3. **Starting state:** the description of Scenario 4. **Task:** list three measurements you would take before changing any configuration. **Done when:** each measurement names the tool that produces it (for example the Recorder, the RQ Job list, the MariaDB slow query log).
