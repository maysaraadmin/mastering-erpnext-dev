# Production Planning

Turns submitted Sales Orders into a draft **Production Schedule**, explodes default BOMs into raw-material requirements, and creates ERPNext Work Orders on submit. Requires ERPNext v15 with the Manufacturing module set up.

The DocType is called Production Schedule because ERPNext already ships one named Production Plan, and DocType names are global to a site.

## Installation

```bash
# bench can only fetch an app that is its own Git repository, in a folder named after the app
cp -r /path/to/mastering-erpnext-dev/projects/production_planning ~/production_planning_app
cd ~/production_planning_app
git init && git add . && git commit -m "Initial commit"

cd ~/frappe-bench
bench get-app ~/production_planning_app
bench --site your-site.local install-app production_planning_app
```

## How it works

1. Submitting a Sales Order creates a draft Production Schedule containing the order's items that have an active default BOM (`utils/sales_order.py`). A failure is written to Error Log and does not block the order.
2. Submitting the schedule creates one draft Work Order per row, using ERPNext's `make_work_order`, and stores its name on the row.
3. A daily task copies `produced_qty` back from the Work Orders and moves the status through Submitted, In Process and Completed.
4. Cancelling the schedule deletes its draft Work Orders and cancels the submitted ones.

Manufacturing Managers manage schedules; Manufacturing Users can read them. Submitting or cancelling also touches Work Orders, which ERPNext reserves for the Manufacturing User role, so give managers both roles.

Manufacturing Users only see schedules of the companies assigned to them through User Permission, and none without one. Managers are not limited by this rule.

## Whitelisted methods

In `production_planning_app.production_planning.doctype.production_schedule.production_schedule`:

- `get_sales_orders(from_date, to_date, company)`: submitted orders with undelivered quantity
- `get_items_for_production_plan(sales_orders)`: undelivered items of the given orders
- `explode_bom(production_plan)`: single-level raw-material requirements for a schedule, from each row's BOM

## Tests

```bash
bench --site your-site.local set-config allow_tests true
bench --site your-site.local run-tests --app production_planning_app
```

## License

MIT
