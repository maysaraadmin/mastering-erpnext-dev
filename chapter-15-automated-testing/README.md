# Chapter 15: Automated Testing in Frappe - Quality Assurance

## 🎯 Learning Objectives

By the end of this chapter, you will be able to:

- **Explain** how Frappe's test runner discovers tests, builds test records and rolls data back
- **Write** DocType controller tests with `FrappeTestCase`
- **Test** whitelisted methods, permissions and Script Reports
- **Isolate** code from the database and from external services with mocks
- **Run** tests selectively from the bench CLI and collect coverage
- **Automate** the test run in a CI pipeline

Everything here was checked against Frappe v15. (Frappe v16 replaces `FrappeTestCase` with `UnitTestCase` / `IntegrationTestCase` in `frappe.tests`; that is outside the scope of this book.)

## 📚 Chapter Topics

### 15.1 How Frappe Testing Works

Frappe uses Python's built-in `unittest`. The framework adds a test runner (`bench run-tests`), a base class (`frappe.tests.utils.FrappeTestCase`) and a mechanism for creating test records.

**Enable tests on the site first.** `run-tests` refuses to run until the site allows it:

```bash
bench --site dev.local set-config allow_tests true

# Install the app's development dependencies
bench setup requirements --dev
```

Use a development site only. Test records are committed to the site's database (there is no separate test database), so never run tests against production data.

**Where test files live.** Tests sit next to the code they test, inside the app:

```
your_app/
└── your_app/
    ├── module/
    │   └── doctype/
    │       └── my_doctype/
    │           ├── my_doctype.py
    │           ├── test_my_doctype.py    # DocType tests
    │           └── test_records.json     # Test data (optional)
    └── tests/
        └── test_utils.py                 # Tests not tied to a DocType
```

**Discovery rules:**

1. Test files must be named `test_*.py`
2. A DocType's test file is named after the DocType (`test_item.py` for `Item`)
3. Test methods must start with `test_`
4. The directories `locals/`, `.git/`, `public/` and `__pycache__/` are skipped

**`FrappeTestCase` vs plain `unittest.TestCase`:**

| Feature | `unittest.TestCase` | `FrappeTestCase` |
|---------|--------------------|--------------------|
| Database rollback | ✗ manual | ✓ once, after the last test of the class |
| `set_user()`, `freeze_time()` context managers | ✗ | ✓ |
| `assertDocumentEqual()`, `assertQueryCount()` | ✗ | ✓ |
| Works with `bench run-tests` | ✓ | ✓ |

The rollback is **per class, not per test**: `setUpClass` commits whatever is pending and registers a rollback that runs when the class finishes. Two consequences:

- Tests in one class see each other's records. Give records unique values, or call `frappe.db.rollback()` in `tearDown` if every test must start clean.
- Never call `frappe.db.commit()` in a test. Committed records survive the rollback and pollute the next run.

Inherit from `FrappeTestCase` for anything that touches Frappe. Use plain `unittest.TestCase` only for pure-Python helpers.

### 15.2 Writing DocType Tests

```python
import frappe
from frappe.tests.utils import FrappeTestCase


class TestMyDocType(FrappeTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()  # ALWAYS call super()
        # Expensive setup done once for all tests in the class

    def test_create_document(self):
        doc = frappe.get_doc({"doctype": "MyDocType", "field1": "value1"})
        doc.insert()

        self.assertTrue(frappe.db.exists("MyDocType", doc.name))

    def test_required_field_validation(self):
        doc = frappe.get_doc({"doctype": "MyDocType"})  # Missing required field

        with self.assertRaises(frappe.ValidationError):
            doc.insert()

    def test_update_document(self):
        doc = frappe.get_doc({"doctype": "MyDocType", "field1": "old_value"})
        doc.insert()

        doc.field1 = "new_value"
        doc.save()

        doc.reload()
        self.assertEqual(doc.field1, "new_value")
```

**Assert on the specific exception.** `assertRaises(Exception)` passes for a typo in your test as readily as for the rule you meant to check. The common Frappe exceptions:

```python
frappe.ValidationError      # HTTP 417 - default for frappe.throw()
frappe.MandatoryError       # Missing required field (a ValidationError)
frappe.PermissionError      # HTTP 403
frappe.DoesNotExistError    # HTTP 404
frappe.DuplicateEntryError  # Duplicate record
frappe.LinkValidationError  # Invalid link reference
```

**Test one rule per case.** If a document is invalid for two reasons, the test passes whichever rule fires. Start from a valid document and break exactly one thing. A factory function makes that cheap:

```python
def make_asset(do_not_save=False, **kwargs):
    """A valid Tracked Asset; override any field."""
    values = {
        "doctype": "Tracked Asset",
        "asset_name": "_Test Laptop",
        "asset_category": "_Test Tracked Category",
        "purchase_date": "2024-01-01",
        "purchase_amount": 1000,
    }
    values.update(kwargs)
    doc = frappe.get_doc(values)
    if not do_not_save:
        doc.insert()
    return doc


# Usage: valid except for the one field under test
with self.assertRaises(frappe.ValidationError):
    make_asset(purchase_amount=-1)
```

**Testing logic without the database.** Controller methods are ordinary Python. When a rule depends only on the document's own fields, build the document in memory and call the method; no fixtures are needed:

```python
def test_to_date_before_from_date_is_rejected(self):
    doc = frappe.get_doc({
        "doctype": "Production Schedule",
        "from_date": "2024-02-01",
        "to_date": "2024-01-01",
    })
    with self.assertRaises(frappe.ValidationError):
        doc.validate()
```

**The chapter's test files.** `tests/` contains tests for the three project apps under `projects/`. Each file's docstring says where to copy it inside the app and how to run it:

| File | Covers |
|------|--------|
| `tests/test_tracked_asset.py` | Tracked Asset naming, depreciation, validation, status rules, whitelisted methods, utilization report |
| `tests/test_production_schedule.py` | Production Schedule totals and status; `explode_bom` with a mocked database |
| `tests/test_vendor_portal_api.py` | Vendor Portal access rules |

### 15.3 Test Records and Dependencies

Before running a DocType's tests, the runner creates test records for it and, recursively, for every DocType its Link fields point to. Records come from `test_records.json` in the DocType folder:

```json
[
  {
    "doctype": "MyDocType",
    "field1": "_Test Value 1",
    "field2": "value2"
  },
  {
    "doctype": "MyDocType",
    "field1": "_Test Value 2",
    "docstatus": 1
  }
]
```

The convention is to prefix test data with `_Test` so it is recognisable on a development site.

These records are **committed**, and the DocTypes already processed are remembered in `sites/<site>/.test_log` so they are not recreated on the next run. They are shared, long-lived data: tests must not modify or delete them.

A test module can adjust the dependency list with two module-level variables:

```python
# test_my_doctype.py
test_dependencies = ["Company", "Customer", "Item"]  # also create records for these
test_ignore = ["Account"]                            # do not follow this link


class TestMyDocType(FrappeTestCase):
    pass
```

Pass `--skip-test-records` to `run-tests` when your tests build all their own data.

### 15.4 Context Managers and Assertions

`FrappeTestCase` provides helpers that undo themselves when the block ends:

```python
class TestMyDocType(FrappeTestCase):
    def test_user_context(self):
        with self.set_user("test@example.com"):
            # Runs as this user; the previous user is restored afterwards
            self.assertEqual(frappe.session.user, "test@example.com")

    def test_frozen_time(self):
        with self.freeze_time("2024-01-15 10:00:00"):
            self.assertEqual(frappe.utils.today(), "2024-01-15")

    def test_query_count(self):
        with self.assertQueryCount(5):
            # Fails if more than 5 SQL queries are executed
            frappe.get_list("MyDocType", limit=10)

    def test_document_equal(self):
        expected = {
            "field1": "value1",
            "items": [{"item_code": "ITEM-001", "qty": 10}],
        }
        actual = frappe.get_doc("MyDocType", "test-doc")
        # Compares only the keys in `expected`; handles floats, dates and child tables
        self.assertDocumentEqual(expected, actual)

    def test_subset(self):
        self.assertSequenceSubset(["Employee", "Manager", "Admin"], ["Employee", "Manager"])
```

`assertQueryCount` is the reliable way to write a performance test. A wall-clock assertion ("under 100 ms") fails on a busy CI machine and passes on a fast laptop; a query count is the same everywhere and catches the usual regression, a query inside a loop.

**Permission tests.** Three facts decide what a permission test can prove:

- `frappe.get_doc()` and `frappe.get_all()` do **not** check permissions. A test that expects `frappe.get_doc(...)` to raise `PermissionError` for a restricted user will fail.
- `doc.has_permission(ptype)`, `doc.check_permission(ptype)`, `frappe.has_permission(..., throw=True)` and `frappe.get_list()` do check them.
- `frappe.only_for()` returns immediately while tests run (it checks `frappe.flags.in_test`), so a role gate written with it cannot be tested this way.

```python
def test_permissions(self):
    doc = frappe.get_doc({"doctype": "MyDocType", "field1": "value1"}).insert()

    with self.set_user("test@example.com"):
        doc = frappe.get_doc("MyDocType", doc.name)
        self.assertTrue(doc.has_permission("read"))
        self.assertFalse(doc.has_permission("write"))
```

`set_user()` takes a user ID (an email address), not a role name. The user must exist and hold the roles the test assumes.

### 15.5 Mocking

Use `unittest.mock` to replace what a test should not really do: send email, call an external API, or query data that is expensive to set up.

```python
from unittest.mock import patch


class TestWithMocks(FrappeTestCase):
    @patch("frappe.sendmail")
    def test_notification_is_sent_once(self, mock_sendmail):
        trigger_notification()  # the code under test
        mock_sendmail.assert_called_once()

    @patch.dict(frappe.conf, {"developer_mode": 0})
    def test_production_mode(self):
        self.assertEqual(frappe.conf.developer_mode, 0)
```

Patch the name **where it is used**. `explode_bom` in the Production Planning project reads a document and runs two SQL queries. Replacing `frappe` inside that one module lets the test supply canned rows, with no Item or BOM records:

```python
from types import SimpleNamespace

MODULE = "production_planning_app.production_planning.doctype.production_schedule.production_schedule"


def test_quantities_are_summed(self):
    row = frappe._dict
    with patch(f"{MODULE}.frappe") as mock_frappe:
        mock_frappe.get_doc.return_value = SimpleNamespace(
            po_items=[row(item_code="FG-A", planned_qty=2)],
            check_permission=lambda ptype: None,
        )
        mock_frappe.db.sql.side_effect = [
            [row(bom_name="BOM-A", item_code="FG-A")],
            [row(bom_name="BOM-A", item_code="RM-1", item_name="Steel", qty=5, uom="Kg", stock_uom="Kg")],
        ]
        result = explode_bom("MFG-PP-TEST")

    self.assertEqual(result[0]["required_qty"], 10)
    self.assertEqual(mock_frappe.db.sql.call_count, 2)  # no query per row
```

A mocked test checks your logic, not your SQL. Keep at least one test that runs the real query against real records.

**External HTTP calls (v15+).** `MockedRequestTestCase` wraps the `responses` library, so code that uses `requests` never leaves the machine:

```python
import responses
from frappe.tests.utils import MockedRequestTestCase


class TestExternalAPI(MockedRequestTestCase):
    def test_external_call(self):
        self.responses.add(
            responses.GET,
            "https://api.example.com/data",
            json={"status": "ok"},
            status=200,
        )
        result = call_external_api()  # the code under test
        self.assertEqual(result["status"], "ok")
```

On v14, use `responses` or `unittest.mock.patch("requests.get")` directly.

### 15.6 Testing Whitelisted Methods and Reports

A whitelisted method is a Python function. Import it and call it; use `set_user()` to check that it enforces permissions:

```python
from asset_management_app.asset_management.doctype.tracked_asset.tracked_asset import (
    get_available_assets,
)


class TestAssetAPI(FrappeTestCase):
    def test_lists_only_available_assets(self):
        available = make_asset()
        scrapped = make_asset(status="Scrapped")

        names = [row.name for row in get_available_assets()]

        self.assertIn(available.name, names)
        self.assertNotIn(scrapped.name, names)

    def test_guest_is_refused(self):
        with self.set_user("Guest"):
            with self.assertRaises(frappe.PermissionError):
                get_available_assets()
```

Called this way, arguments arrive as Python objects. Over HTTP they arrive as strings, so a method that accepts a list or dict must call `frappe.parse_json()`; test it with a JSON string as well.

`frappe.call` in Python is not the JavaScript `frappe.call`. It takes a function (or dotted path) and keyword arguments and returns the function's result: `frappe.call(get_available_assets, asset_category="Laptops")`. There is no `{"method": ..., "args": ...}` form and no `.status` on the result.

**Through the HTTP layer.** Frappe's own test suite has a helper, `FrappeAPITestCase`, that sends requests through a test client without a running server. It lives in Frappe's test module (`frappe.tests.test_api`), not in a public API, so treat it as a convenience that may change between versions:

```python
from frappe.tests.test_api import FrappeAPITestCase


class TestMyAPI(FrappeAPITestCase):
    def test_method(self):
        response = self.get(self.method("frappe.ping"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["message"], "pong")
```

`response.json` is an attribute here, not a method. The request runs in a separate thread, so it only sees committed data.

**Script Reports** are functions too:

```python
from asset_management_app.asset_management.report.asset_utilization_report.asset_utilization_report import (
    execute,
)


class TestAssetUtilizationReport(FrappeTestCase):
    def test_rows_match_columns(self):
        asset = make_asset()
        filters = frappe._dict(from_date="2024-01-01", to_date="2024-01-31")

        columns, data = execute(filters)

        row = next(r for r in data if r["asset"] == asset.name)
        for column in columns:
            self.assertIn(column["fieldname"], row)
        self.assertEqual(row["total_days"], 31)
```

### 15.7 Running Tests and Coverage

```bash
# All tests of an app
bench --site dev.local run-tests --app asset_management_app

# One DocType
bench --site dev.local run-tests --doctype "Tracked Asset"

# One test module (dotted Python path)
bench --site dev.local run-tests --module asset_management_app.asset_management.doctype.tracked_asset.test_tracked_asset

# One TestCase class, or one test method, within a module or DocType
bench --site dev.local run-tests --doctype "Tracked Asset" --case TestTrackedAsset
bench --site dev.local run-tests --doctype "Tracked Asset" --test test_duplicate_serial_number_is_rejected

# Stop on the first failure
bench --site dev.local run-tests --app asset_management_app --failfast

# Do not create test records
bench --site dev.local run-tests --doctype "Tracked Asset" --skip-test-records

# JUnit XML for CI systems
bench --site dev.local run-tests --app asset_management_app --junit-xml-output report.xml

# Split a large suite over several CI jobs (run once per job with its own build number)
bench --site dev.local run-parallel-tests --app asset_management_app --build-number 1 --total-builds 4
```

`--case` and `--test` only take effect together with `--module` or `--doctype`; a full-app run ignores them.

**Coverage.** Add `--coverage` to `run-tests` (or `--with-coverage` to `run-parallel-tests`):

```bash
bench --site dev.local run-tests --app asset_management_app --coverage
```

Frappe measures the app's `*.py` files, leaves out test files (`*/test_*`), patches and `*_dashboard.py` files, and writes a Cobertura-style `coverage.xml` to the directory the command runs in (normally `sites/`). DocType controllers are included, as they should be: they are the code most worth covering.

Coverage tells you which lines ran, not whether anything was asserted. A test that calls a function inside `try/except: pass` raises coverage and proves nothing.

### 15.8 Continuous Integration

A CI job does what you do locally: create a bench, install the app on a fresh site, allow tests, run them. The essential commands:

```bash
pip install frappe-bench
# Without --frappe-branch you get the development branch, which does not match ERPNext v15
bench init --frappe-branch version-15 --skip-redis-config-generation --skip-assets --python "$(which python)" ~/frappe-bench
cd ~/frappe-bench

bench get-app erpnext --branch version-15      # only if your app requires ERPNext
bench get-app asset_management_app "$GITHUB_WORKSPACE"
bench setup requirements --dev

bench new-site --db-root-password root --admin-password admin test_site
bench --site test_site install-app erpnext     # only if your app requires ERPNext
bench --site test_site install-app asset_management_app

bench --site test_site set-config allow_tests true
bench --site test_site run-tests --app asset_management_app
```

The job also needs MariaDB and two Redis instances as services. You do not have to write that part by hand: on v15, `bench new-app` asks "Create GitHub Workflow action for unittests" and, if you answer yes, generates `.github/workflows/ci.yml` with the services (MariaDB 10.6, Redis cache on port 13000, Redis queue on port 11000) and the steps above for a Frappe-only app. Add the two ERPNext lines if your app depends on it, and match `--branch` to the version you support.

Keep linting (`flake8`, `black --check`) as a separate CI step; it needs no bench and fails fast.

## 🛠️ Practical Exercises

Try each exercise yourself first, then compare with the [solutions](SOLUTIONS.md).

### Exercise 15.1: Test an Untested Rule

**Start from:** `tests/test_tracked_asset.py` copied into the Asset Management app and passing. The controller's `validate_dates` rejects a `commissioning_date` earlier than `purchase_date`, and nothing tests it.

**Done when:** a new test fails if you delete that check from the controller and passes when you restore it; the document it builds is valid in every other respect; it asserts `frappe.ValidationError`, not `Exception`.

### Exercise 15.2: Test a Submit Workflow

**Start from:** the Asset Management app on a site with ERPNext and one active Employee. Asset Assignment is submittable and its `on_submit` / `on_cancel` update the Tracked Asset.

**Done when:** one test submits an assignment and asserts the asset's `status` is `In Use` and its `custodian` is the employee; a second cancels it and asserts `Available` and no custodian; a third asserts that an overlapping assignment for the same asset raises `frappe.ValidationError`. The tests commit nothing and pass twice in a row on the same site.

### Exercise 15.3: Run the Tests in CI

**Start from:** one of the project apps in its own Git repository, with the tests from this chapter copied in and passing locally.

**Done when:** a push triggers a workflow that installs ERPNext and the app on a new site and runs `bench run-tests --app <app>`; a deliberately broken assertion turns the job red; the run publishes `coverage.xml` or the JUnit report as an artifact.

## 🤔 Thought Questions

1. How do you balance test coverage with development velocity?
2. What's the right level of testing for different types of applications?
3. How do you handle testing of external integrations?
4. What strategies do you use for maintaining test data?

## 📖 Further Reading

- [Frappe Testing Documentation](https://docs.frappe.io/framework/user/en/testing)
- [Python unittest Framework](https://docs.python.org/3/library/unittest.html)
- [unittest.mock](https://docs.python.org/3/library/unittest.mock.html)
- Source: `frappe/tests/utils.py` (`FrappeTestCase`), `frappe/test_runner.py`, `frappe/commands/utils.py` (`run-tests`)

## 🎯 Chapter Summary

Automated testing ensures code quality and reliability:

- **`FrappeTestCase`** gives you a class-level rollback, `set_user`, `freeze_time` and query-count assertions
- **Test records** in `test_records.json` are created for a DocType and its Link dependencies, and are committed
- **Permission tests** must use permission-aware calls; `get_doc` and `get_all` check nothing
- **Mocks** isolate logic from the database and from external services
- **`bench run-tests`** selects by app, DocType, module, class or method, and reports coverage
- **CI** repeats the same commands on a fresh site for every push
