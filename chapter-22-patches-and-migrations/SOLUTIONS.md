# Chapter 22: Exercise Solutions

Try each [exercise](README.md) first. The app is called `myapp` here.

## Exercise 22.1: Pick the Section

The DocType "Spare Part" gets the new Link field `category`. The second DocType is renamed from "Part Kind" to "Part Category".

```text
[pre_model_sync]
myapp.patches.v2_0.rename_part_kind

[post_model_sync]
myapp.patches.v2_0.fill_category
```

```python
# myapp/patches/v2_0/rename_part_kind.py
import frappe


def execute():
    if frappe.db.table_exists("Part Kind") and not frappe.db.table_exists("Part Category"):
        frappe.rename_doc("DocType", "Part Kind", "Part Category", force=True)
```

```python
# myapp/patches/v2_0/fill_category.py
import frappe

PREFIXES = {"EL": "Electrical", "ME": "Mechanical"}


def execute():
    for category in {*PREFIXES.values(), "Other"}:
        if not frappe.db.exists("Part Category", category):
            frappe.get_doc({"doctype": "Part Category", "category_name": category}).insert()

    for part in frappe.get_all(
        "Spare Part", filters={"category": ["is", "not set"]}, fields=["name", "old_code"]
    ):
        category = PREFIXES.get((part.old_code or "")[:2].upper(), "Other")
        frappe.db.set_value("Spare Part", part.name, "category", category, update_modified=False)
```

- **The rename runs before the sync.** In the new version of the app, the JSON file is already called `part_category.json`. If the sync ran first, it would create an empty new table next to the old one, and the data would stay behind.
- **The fill runs after the sync,** because the column `category` does not exist before.
- **Every row gets a value.** Decide what happens with codes you do not recognise; here they become "Other".

Rename the DocType's folder, files and controller class in the same commit.

## Exercise 22.2: Recover from a Failed Patch

```python
# myapp/patches/v2_1/update_two_tables.py
import frappe


def execute():
    frappe.db.sql("UPDATE `tabSpare Part` SET old_code = UPPER(old_code)")
    raise Exception("bug")  # remove this line to "fix" the patch
    frappe.db.sql("UPDATE `tabPart Category` SET description = category_name")
```

Run `bench migrate`; it stops with the error. Then check:

```python
frappe.db.exists("Patch Log", {"patch": "myapp.patches.v2_1.update_two_tables"})   # None
frappe.get_all("Spare Part", pluck="old_code", limit=5)                               # unchanged
```

Remove the `raise` line and run `bench migrate` again. Both updates are applied, and nothing has to be cleaned up.

This works because Frappe runs each patch in one transaction. Two things break it:

- `frappe.db.commit()` inside the patch: the first update then stays, even though the patch failed.
- A schema change (`ALTER TABLE`, `add_index`) between the two updates: MariaDB commits automatically at that point. Put it in a patch of its own.

## Exercise 22.3: Text to Number

```python
# myapp/patches/v2_2/clean_weight.py
import frappe


def execute():
    """[pre_model_sync]: the column is still text."""
    bad = frappe.db.sql(
        r"""
        SELECT name, weight FROM `tabSpare Part`
        WHERE TRIM(IFNULL(weight, '')) != ''
          AND TRIM(weight) NOT REGEXP '^-?[0-9]+(\\.[0-9]+)?$'
        LIMIT 20
        """
    )
    if bad:
        frappe.throw(f"Not a number, please correct these first: {bad}")

    frappe.db.sql(
        """
        UPDATE `tabSpare Part`
        SET weight = IF(TRIM(IFNULL(weight, '')) = '', '0', TRIM(weight))
        """
    )
```

Register it under `[pre_model_sync]`, change the field type of `weight` to Float in the DocType, commit both together and run `bench migrate`.

The check at the start is not part of the exercise, but you want it on real data. A value such as `12,5` or `about 10` would otherwise either stop the migration halfway or silently become a wrong number.
