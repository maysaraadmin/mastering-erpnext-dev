# Production Planning

Turns submitted Sales Orders into a draft **Production Schedule**, explodes default BOMs into raw-material requirements, and creates ERPNext Work Orders on submit. Requires ERPNext (v14 or v15) with the Manufacturing module set up.

The DocType is called Production Schedule because ERPNext already ships one named Production Plan, and DocType names are global to a site.

## Installation

```bash
cd ~/frappe-bench
bench get-app /path/to/mastering-erpnext-dev/projects/production_planning
bench --site your-site.local install-app production_planning_app
```

## How it works

1. Submitting a Sales Order creates a draft Production Schedule containing the order's items that have an active default BOM (`utils/sales_order.py`). A failure is written to Error Log and does not block the order.
2. Submitting the schedule creates one draft Work Order per row, using ERPNext's `make_work_order`, and stores its name on the row.
3. A daily task copies `produced_qty` back from the Work Orders and moves the status through Submitted, In Process and Completed.

Users restricted to companies through User Permission only see schedules of those companies; Manufacturing Managers see all.

## Whitelisted methods

In `production_planning_app.production_planning.doctype.production_schedule.production_schedule`:

- `get_sales_orders(from_date, to_date, company)`: submitted orders with undelivered quantity
- `get_items_for_production_plan(sales_orders)`: undelivered items of the given orders
- `explode_bom(production_plan)`: single-level raw-material requirements for a schedule

## Tests

```bash
bench --site your-site.local set-config allow_tests true
bench --site your-site.local run-tests --app production_planning_app
```

## License

MIT
