# Asset Management

Tracks company assets through registration, assignment to employees, maintenance and depreciation. Requires ERPNext v15, because assets link to Company, Item, Supplier, Location and Employee.

ERPNext already ships DocTypes named Asset, Asset Category and Asset Maintenance, and DocType names are global to a site. This app therefore uses the names below.

## Installation

```bash
# bench can only fetch an app that is its own Git repository, in a folder named after the app
cp -r /path/to/mastering-erpnext-dev/projects/asset_management ~/asset_management_app
cd ~/asset_management_app
git init && git add . && git commit -m "Initial commit"

cd ~/frappe-bench
bench get-app ~/asset_management_app
bench --site your-site.local install-app asset_management_app
```

The roles Asset Manager and Asset User are created on install from the DocType permissions. Assign them to users under *User > Roles*.

## DocTypes

| DocType | Submittable | Purpose |
|---|---|---|
| Tracked Asset Category | No | Defaults for depreciation method, useful life and maintenance frequency; keeps asset count and value |
| Tracked Asset | Yes | The asset: purchase details, status, custodian, depreciation |
| Asset Assignment | Yes | Assigns an asset to an employee for a date range |
| Tracked Asset Maintenance | No | A maintenance job and the next due date |

**Tracked Asset** statuses are Available, In Stock, In Use, Under Maintenance and Scrapped. The allowed transitions are in `VALID_STATUS_TRANSITIONS`; Scrapped is final. The status can still be changed after submitting. An asset that is In Use cannot be deleted.

**Depreciation** is recalculated on every save and by the scheduler:

- Straight Line: `(purchase amount - salvage value) / useful life`, pro-rated by days since purchase
- Written Down Value: `purchase amount x (1 - rate)^years`
- Manual: left to the user

Current value never falls below salvage value. The figures are kept on the asset only; the app does not post accounting entries.

**Asset Assignment** refuses overlapping date ranges for the same asset. Submitting sets the asset to In Use and records the custodian. To return an asset, set *To Date* on the submitted assignment: a past date frees the asset at once, otherwise the daily task frees it the day after. Cancelling also frees it.

**Tracked Asset Maintenance**: an open job is due on its *Maintenance Date*. Completing one records *Last Maintenance Date* on the asset and, if the category has maintenance enabled or *Next Maintenance Date* is filled in, creates the next Scheduled job.

## Whitelisted methods

- `asset_management_app.asset_management.doctype.tracked_asset.tracked_asset.get_available_assets(asset_category=None)`
- `asset_management_app.asset_management.doctype.tracked_asset.tracked_asset.get_asset_utilization(asset_name, from_date, to_date)`
- `asset_management_app.asset_management.doctype.asset_assignment.asset_assignment.get_employee_assets(employee)`
- `asset_management_app.asset_management.doctype.tracked_asset_maintenance.tracked_asset_maintenance.get_maintenance_due()`
- `asset_management_app.asset_management.dashboard.asset_dashboard.get_dashboard_data()` (Asset Manager only)

## Report

**Asset Utilization Report** (script report): days assigned and utilization percentage per asset between two dates, optionally filtered by category.

## Scheduled tasks

| Frequency | Task |
|---|---|
| Daily | Email Asset Managers the maintenance due in the next 7 days; free assets whose assignment has ended; recalculate asset values |
| Weekly | Email a utilization summary by category |
| Monthly | Recalculate depreciation and email a summary to Asset and Accounts Managers |

Emails need an outgoing Email Account on the site and the scheduler enabled (`bench --site your-site.local enable-scheduler`).

## Importing existing assets

```bash
bench --site your-site.local execute \
  asset_management_app.asset_management.data_migration.import_existing_assets.run \
  --kwargs '{"csv_path": "/path/to/assets.csv"}'
```

Required columns: `asset_name`, `asset_category`, `purchase_date`, `purchase_amount`. Rows whose serial number or asset name already exists are skipped, so the import can be re-run. A bad row is reported in Error Log and does not affect the others.

## License

MIT
