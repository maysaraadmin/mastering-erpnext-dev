# Upgrade Guide: v14 to v15

This guide covers upgrading a bench and your custom apps from Frappe/ERPNext v14 to v15. Facts below were checked against the `version-15` branches of `frappe`, `erpnext` and the current `bench` CLI. For anything not listed here, read the official release notes of the version you are moving to; this guide does not try to list every change.

## 1. What changes around your code

### Runtime requirements

| Component | v14 | v15 |
| --- | --- | --- |
| Python | 3.10 | 3.10 or newer at release; the current `version-15` branch of Frappe requires 3.11 or newer |
| Node.js | 16 | 18 or newer |
| MariaDB | 10.6 | 10.6 or newer |

Check `requires-python` in `apps/frappe/pyproject.toml` and `engines.node` in `apps/frappe/package.json` on the exact branch you install. Upgrade Python and Node on the server **before** switching branches. A bench's virtual environment is tied to one Python version, so moving to a newer Python means recreating the environment (`bench setup env --python python3.11` followed by `bench setup requirements`) or building a new bench and restoring the site into it.

### Modules that left ERPNext in v15

The ERPNext v15 migration removes these modules' DocTypes, in most cases only if the replacement app is not already installed on the site. If you use one of them, get and install its app before migrating.

| Feature in v14 | App in v15 |
| --- | --- |
| E-commerce (Website Item, shopping cart, wishlist) | `webshop` |
| Loan Management | `lending` |
| GoCardless and M-Pesa payment integrations | `payments` |
| TaxJar integration | `taxjar_integration` |
| Exotel integration | `exotel_integration` |
| Saudi Arabia (KSA) regional features | `ksa` (community app) |

The patches that do this are in `erpnext/patches/v15_0/` (`delete_ecommerce_doctypes.py`, `remove_loan_management_module.py` and others); most of them print the replacement app when they run.

(HR and Payroll, Education, Healthcare, Agriculture, Non Profit and Hospitality had already moved to separate apps in v14.)

## 2. What changes in your code

There is no automatic way to list every API your app uses that changed. The reliable method is: run your test suite on v15 and fix what fails. Two things worth knowing:

- **Cache access.** v15 exposes the cache as an attribute, `frappe.cache.get_value(key)`. The v14 form `frappe.cache().get_value(key)` still works on v15 for backward compatibility, so this is not a breaking change. Code that must run on both versions should keep the call form.
- **Server Scripts** are disabled by default on v15. If your site relies on them, enable them bench-wide with `bench set-config -g server_script_enabled 1` after reviewing who can edit them.

Search your app for code that overrides or monkey-patches core methods, copies of core templates, and `override_doctype_class` / `override_whitelisted_methods` hooks. These are the places where an upgrade most often changes behaviour without raising an error, because the code you replaced has moved on.

## 3. Upgrade procedure

Do the whole procedure on a copy first.

1. **Restore production onto a staging bench** that still runs v14:

   ```bash
   bench --site staging.example.com restore /path/to/backup.sql.gz \
       --with-public-files /path/to/files.tar \
       --with-private-files /path/to/private-files.tar
   bench --site staging.example.com migrate
   ```

2. **Install the new Python and Node versions** on that machine.

3. **Make your custom apps v15-compatible** on a branch: update their dependencies and `required_apps`, then keep that branch ready.

4. **Install the replacement apps** for any modules from section 1 that you use.

5. **Switch branches and migrate:**

   ```bash
   bench --site staging.example.com backup --with-files
   bench switch-to-branch version-15 frappe erpnext --upgrade
   bench --site staging.example.com migrate
   ```

   Switch your own apps to their v15 branch in the same step by listing them after `erpnext`, or with `git checkout` in each app folder followed by `bench setup requirements` and `bench build`.

6. **Test:**

   ```bash
   bench --site staging.example.com run-tests --app your_app
   ```

   Then walk through your critical business flows by hand, and check the Error Log and the Scheduled Job Log after the scheduler has run for a while.

7. **Repeat on production** in a maintenance window, starting with a fresh backup. Keep the backup and the old bench until the business has signed off.

## 4. If the migration fails

- Read the **first** traceback. It names the patch that failed.
- Fix the cause (usually data that the patch did not expect, or a custom field or script that conflicts with a new standard field) and run `bench --site <site> migrate` again. Patches that already succeeded are not run twice.
- Do not skip failing patches on production. A skipped patch leaves data in a state later patches do not expect.
- To go back, restore the backup taken in step 5 onto a v14 bench. A database migrated to v15 cannot be used by v14 code.

## 5. Checklist

- [ ] Staging copy upgraded and tested end to end
- [ ] Python and Node at the versions v15 requires
- [ ] Replacement apps installed for moved modules in use
- [ ] Custom apps have a v15 branch, and their tests pass on v15
- [ ] Fresh backup with files, plus a copy of `site_config.json` (it holds the `encryption_key`)
- [ ] Maintenance window agreed; rollback plan written down
