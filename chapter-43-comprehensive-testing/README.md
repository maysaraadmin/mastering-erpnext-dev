# Chapter 43: Advanced Testing

Chapter 15 introduces automated testing and contains the book's worked test suites. This chapter is the reference for the parts of Frappe's test tooling that Chapter 15 only touches: the test case base class, the runner's options, test data, mocking and running in CI.

## Learning Objectives

By the end of this chapter you will be able to:

- Use `FrappeTestCase` and its helpers correctly
- Run exactly the tests you want with `bench run-tests`
- Provide test data with `test_records.json` and `test_dependencies`
- Replace external calls and settings in tests with `unittest.mock` and `change_settings`
- Split a suite across CI jobs with `bench run-parallel-tests`

Commands and APIs were checked against Frappe `version-15`. (v16 introduces new base classes, `IntegrationTestCase` and `UnitTestCase`; `FrappeTestCase` is the one to use on v14 and v15.)

## 43.1 Where tests run

Frappe tests run **against a real site and its database**, through the bench. There is no separate in-memory database, and plain `pytest` in the app folder does not work because nothing has connected to a site.

Use a dedicated site for tests and allow tests on it once:

```bash
bench new-site test_site --install-app erpnext --install-app myapp
bench --site test_site set-config allow_tests true
```

Never run tests on a site whose data you care about: tests create and delete records.

## 43.2 `FrappeTestCase`

Test files live next to the code they test and are named `test_*.py`. Derive test classes from `FrappeTestCase`:

```python
import frappe
from frappe.tests.utils import FrappeTestCase


class TestToDo(FrappeTestCase):
    def test_new_todo_is_open(self):
        todo = frappe.get_doc({"doctype": "ToDo", "description": "Call the supplier"}).insert()

        self.assertEqual(todo.status, "Open")

    def test_description_is_mandatory(self):
        todo = frappe.get_doc({"doctype": "ToDo"})

        self.assertRaises(frappe.MandatoryError, todo.insert)

    def test_unknown_user_is_rejected(self):
        todo = frappe.get_doc(
            {"doctype": "ToDo", "description": "x", "allocated_to": "nobody@example.com"}
        )

        self.assertRaises(frappe.LinkValidationError, todo.insert)
```

What the base class does for you:

- **Rolls back the database when the class finishes**, so records created in tests do not pile up. This only works if your code under test does not call `frappe.db.commit()`. If you override `setUpClass`, call `super().setUpClass()`.
- **`self.set_user(user)`** is a context manager that switches the session user and switches back, for permission tests.
- **`self.assertDocumentEqual(expected, actual)`** compares a dict of expected values (including child rows) with a document.
- **`self.assertQueryCount(n)`** is a context manager that fails if the block runs more than `n` queries; useful to pin down an N+1 fix.
- **`self.freeze_time(...)`** is a context manager that fixes "now" for date-dependent logic.

A permission test:

```python
class TestToDoPermissions(FrappeTestCase):
    def test_guest_cannot_read(self):
        todo = frappe.get_doc({"doctype": "ToDo", "description": "Private"}).insert()

        with self.set_user("Guest"):
            self.assertFalse(frappe.has_permission("ToDo", "read", doc=todo))
```

Exception classes to assert on: `frappe.ValidationError` (and its subclasses `frappe.MandatoryError`, `frappe.LinkValidationError`, `frappe.UpdateAfterSubmitError`), `frappe.PermissionError`, `frappe.DoesNotExistError`, `frappe.DuplicateEntryError`.

## 43.3 Running tests

```bash
# Everything in one app
bench --site test_site run-tests --app myapp

# One DocType's test file
bench --site test_site run-tests --doctype "Sales Order"

# One module (dotted path to the test file)
bench --site test_site run-tests --module myapp.myapp.doctype.site_visit.test_site_visit

# One test method (combine with --module or --doctype)
bench --site test_site run-tests --module myapp.myapp.doctype.site_visit.test_site_visit --test test_visit_requires_customer
```

Useful options:

| Option | Effect |
| --- | --- |
| `--failfast` | Stop at the first failure |
| `--coverage` | Write a coverage report for the app |
| `--profile` | Profile the run and print the slowest calls |
| `--junit-xml-output <file>` | Write results in JUnit XML for CI |
| `--skip-test-records` | Do not create records from `test_records.json` |
| `--skip-before-tests` | Do not run the `before_tests` hook |

## 43.4 Test data

Three mechanisms, from most to least automatic:

- **`test_records.json`** in a DocType's folder: a list of documents the runner inserts before that DocType's tests. ERPNext uses this for records such as `_Test Customer` and `_Test Company`.
- **`test_dependencies`** at the top of a test module: a list of DocTypes whose test records must exist first.

  ```python
  test_dependencies = ["Customer", "Item"]
  ```

- **Factory functions** in your test module that build a valid document with defaults and let each test override what matters:

  ```python
  def make_site_visit(**args):
      args = frappe._dict(args)
      return frappe.get_doc(
          {
              "doctype": "Site Visit",
              "customer": args.customer or "_Test Customer",
              "visit_date": args.visit_date or frappe.utils.today(),
          }
      ).insert()
  ```

  `Site Visit` is an example custom DocType. ERPNext's own test modules expose many such factories (for example `make_sales_order` in `erpnext/selling/doctype/sales_order/test_sales_order.py`) which you can import in your tests.

The `before_tests` hook in `hooks.py` names a function that runs once before the suite, for site-wide setup such as completing the setup wizard.

## 43.5 Mocking and settings

Tests must not call real external services. Patch the call where your code looks it up, using the standard library:

```python
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from myapp.integrations import partner


class TestPartnerSync(FrappeTestCase):
    @patch("myapp.integrations.partner.requests.post")
    def test_order_is_pushed_once(self, mock_post):
        mock_post.return_value.status_code = 200
        mock_post.return_value.json.return_value = {"id": "P-1"}

        partner.push_order("SAL-ORD-0001")

        mock_post.assert_called_once()
        self.assertEqual(mock_post.call_args.kwargs["json"]["order"], "SAL-ORD-0001")
```

`myapp.integrations.partner` stands for your own module that does `import requests` and calls `requests.post(url, json={...})`.

To change a Settings DocType for the duration of one test and have it restored afterwards, use `change_settings`:

```python
from frappe.tests.utils import FrappeTestCase, change_settings


class TestWithSettings(FrappeTestCase):
    @change_settings("System Settings", {"allow_guests_to_upload_files": 1})
    def test_guest_upload_path(self):
        ...
```

Background jobs: `frappe.enqueue` still queues the job during tests, and no worker may be running. To assert on a job's effects, call the job function directly in the test, or patch `frappe.enqueue` and assert that it was called with the expected arguments.

## 43.6 Tests in CI

`bench new-app` offers to create a GitHub Actions workflow for the new app. Accept it, and read the generated file under `.github/workflows/` in your app: it starts MariaDB and Redis as services, installs bench, creates a site, installs your app and runs `bench --site test_site run-tests --app <your app>`. Use it as your starting point instead of writing a pipeline from scratch.

For a large suite, split the test files across parallel CI jobs. Each job runs the same command with its own build number:

```bash
bench --site test_site run-parallel-tests --app myapp --total-builds 3 --build-number 1
```

Add `--with-coverage` to produce a coverage file per job.

## 43.7 What to test

- **Controller rules:** every `frappe.throw` in `validate`, `on_submit` and `on_cancel` deserves a test that triggers it and one that does not.
- **Permissions:** for each role your app defines, one test that the role can do what it should and one that it cannot do what it should not.
- **Whitelisted methods:** call the Python function directly as different users; check both the result and the permission error.
- **Patches:** run the patch function against prepared old-style data and assert the new state.
- **Reports:** call the report's `execute(filters)` and assert on a few known rows.

Load testing and security scanning are separate activities with their own tools, run against a staging site; they are not unit tests and are outside this chapter.

## Exercises

Try each exercise yourself first, then compare with the [solutions](SOLUTIONS.md).

1. **Starting state:** a custom DocType in your app with one `frappe.throw` in `validate`, and no tests. **Task:** write a `FrappeTestCase` with one passing-path and one failing-path test. **Done when:** `bench --site test_site run-tests --doctype "<Your DocType>"` reports 2 tests, 0 failures, and deleting the `frappe.throw` makes exactly one of them fail.
2. **Starting state:** a function in your app that calls an external HTTP API with `requests`. **Task:** test it without network access. **Done when:** the test passes with the network disconnected and asserts on the payload that would have been sent.
3. **Starting state:** the test from exercise 1. **Task:** add a permission test using `self.set_user`. **Done when:** the test proves that a user without your app's role gets `frappe.PermissionError` (or `False` from `frappe.has_permission`) and a user with the role does not.
