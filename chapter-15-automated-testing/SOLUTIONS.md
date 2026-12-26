# Chapter 15: Exercise Solutions

Try each [exercise](README.md) first.

## Exercise 15.1: Test an Untested Rule

Add this method to `TestTrackedAsset` in `test_tracked_asset.py`. It uses the `make_asset` helper from the same file:

```python
def test_commissioning_before_purchase_is_rejected(self):
    asset = make_asset(do_not_save=True, purchase_date="2024-01-10", commissioning_date="2024-01-09")
    with self.assertRaisesRegex(frappe.ValidationError, "Commissioning date"):
        asset.insert()

    # Same document with a valid date: proves that nothing else was wrong with it
    asset.commissioning_date = "2024-01-10"
    asset.insert()
```

Now delete the check from `validate_dates` and run the test: it must fail. Put it back: it must pass. A test that you have never seen fail may be testing nothing.

`assertRaisesRegex` checks *which* rule stopped the save. `ValidationError` alone would also accept a missing mandatory field, and `Exception` would even accept a typing mistake in the test.

## Exercise 15.2: Test a Submit Workflow

```python
# asset_management_app/asset_management/tests/test_assignment_workflow.py
import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, today


class TestAssignmentWorkflow(FrappeTestCase):
    def setUp(self):
        self.company = frappe.db.get_value("Company", {}, "name")
        self.employee = frappe.get_doc(
            {
                "doctype": "Employee",
                "first_name": "Assignment Test",
                "company": self.company,
                "gender": frappe.db.get_value("Gender", {}, "name"),
                "date_of_birth": "1990-01-01",
                "date_of_joining": "2020-01-01",
            }
        ).insert()
        category = frappe.get_doc(
            {
                "doctype": "Tracked Asset Category",
                "category_name": f"Assignment {frappe.generate_hash(length=6)}",
            }
        ).insert()
        self.asset = frappe.get_doc(
            {
                "doctype": "Tracked Asset",
                "asset_name": "Test Laptop",
                "asset_category": category.name,
                "company": self.company,
                "purchase_date": "2024-01-01",
                "purchase_amount": 1000,
            }
        ).insert()
        self.asset.submit()

    def assign(self, from_date, to_date):
        assignment = frappe.get_doc(
            {
                "doctype": "Asset Assignment",
                "asset": self.asset.name,
                "employee": self.employee.name,
                "from_date": from_date,
                "to_date": to_date,
            }
        ).insert()
        assignment.submit()
        return assignment

    def asset_state(self):
        return frappe.db.get_value("Tracked Asset", self.asset.name, ["status", "custodian"])

    def test_submit_assigns_the_asset(self):
        self.assign(today(), add_days(today(), 10))
        self.assertEqual(self.asset_state(), ("In Use", self.employee.name))

    def test_cancel_releases_the_asset(self):
        self.assign(today(), add_days(today(), 10)).cancel()
        status, custodian = self.asset_state()
        self.assertEqual(status, "Available")
        self.assertFalse(custodian)

    def test_overlap_is_rejected(self):
        self.assign(today(), add_days(today(), 10))
        with self.assertRaises(frappe.ValidationError):
            self.assign(add_days(today(), 5), add_days(today(), 15))
```

- **Read the state from the database.** `on_submit` changes the asset through another object, so `self.asset` in memory is out of date.
- **No commit, no clean-up code.** `FrappeTestCase` rolls everything back when the class finishes, which is why a second run passes too. Between the tests of one class the data stays, so every test builds its own asset in `setUp`.

The project app already contains these tests and more; compare with `test_assignment_flow.py`.

## Exercise 15.3: Run the Tests in CI

1. Copy [ci_cd/github_actions.yml](../chapter-17-production-pipeline/ci_cd/github_actions.yml) to `.github/workflows/ci.yml` in the app's own repository. Set the app name, and delete the `deploy` job if you do not need it.
2. Make the test step write a report, and upload it even when a test fails:

```yaml
      - name: Run tests
        working-directory: frappe-bench
        run: bench --site test_site run-tests --app my_app --junit-xml-output "$GITHUB_WORKSPACE/junit.xml"

      - name: Upload test report
        if: always()
        uses: actions/upload-artifact@v4
        with:
          name: junit
          path: junit.xml
```

3. Push. Then change one assertion on a branch so that it fails, push again and check that the job is red. Revert it.

Without `if: always()`, the report is missing in exactly the runs where you need it. For coverage, add `--coverage` to `run-tests` and upload the file `coverage.xml` that it writes to `sites/`.

This book's own [ci.yml](../.github/workflows/ci.yml) is a complete, working example that tests three apps.
