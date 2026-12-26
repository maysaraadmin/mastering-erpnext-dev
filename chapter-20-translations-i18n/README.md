# Chapter 20: Translations and Internationalization (i18n)

## Learning Objectives

By the end of this chapter you will understand:
- How Frappe's translation system works at runtime
- How to add translations to your custom app
- Using `_()` in Python and `__()` in JavaScript
- Translation context — resolving ambiguous words
- Managing language files and when to rebuild

---

## 20.1 How Frappe Loads Translations

Frappe loads translations **dynamically at runtime** from CSV files in your app's `translations/` folder. No database migration or `bench migrate` is needed — just a browser refresh (or `bench clear-cache` if translations don't appear immediately).

The only time you need `bench build` is when you use `__()` in custom frontend JavaScript files that go through the asset bundler.

---

## 20.2 Setting Up Translations

### Step 1: Create the translations folder

```
apps/
  my_app/
    my_app/
      translations/       ← create this folder
        ar.csv            ← Arabic
        es.csv            ← Spanish
        fr.csv            ← French
```

The folder must be at the **root of your app's Python package** — the same level as `hooks.py`.

### Step 2: Create CSV files

Each file is named with the [ISO 639-1 language code](https://en.wikipedia.org/wiki/List_of_ISO_639-1_codes).

```csv
"Welcome","مرحبا",""
"Save","حفظ",""
"Asset","أصل",""
```

Three columns, **no header row** (a header line would be loaded as a translation):
1. Source string — the original English string exactly as it appears in your code
2. Translated string
3. Context — optional, used to disambiguate the same word with different meanings

Always use the real English text as the source string. Do not invent keys such as `welcome_message`: untranslated languages fall back to the source string, so English users would see the key.

### Step 3: Use translatable strings in code

**Python:**

```python
import frappe
from frappe import _

def validate(doc, method):
    if not doc.asset_name:
        frappe.throw(_("Asset name is required"))

def get_status_label(status):
    labels = {
        "Active":   _("Active"),
        "Inactive": _("Inactive"),
        "Disposed": _("Disposed"),
    }
    return labels.get(status, status)
```

**JavaScript (client scripts):**

```javascript
frappe.ui.form.on("Asset", {
    refresh(frm) {
        frm.add_custom_button(__("Generate Report"), () => {
            frappe.msgprint(__("Report generated successfully"));
        });
    },
});
```

**Jinja templates (print formats, web pages):**

```html
<h1>{{ _("Asset Details") }}</h1>
<p>{{ _("Status") }}: {{ doc.status }}</p>
```

### Strings with variables

Translate the template, then substitute. Never build the string first:

```python
# Correct — the translator sees "Asset {0} is assigned to {1}"
frappe.msgprint(_("Asset {0} is assigned to {1}").format(doc.name, doc.assigned_to))

# Wrong — the lookup key changes with every value, so no translation is ever found
frappe.msgprint(_(f"Asset {doc.name} is assigned to {doc.assigned_to}"))
```

```javascript
frappe.msgprint(__("Asset {0} is assigned to {1}", [frm.doc.name, frm.doc.assigned_to]));
```

---

## 20.3 Translation Context

The same word can mean different things. Use context to disambiguate:

```csv
"charge","شحن","mobile phone charge"
"charge","رسوم","invoice line charge"
```

In code:

```python
# Without context — ambiguous
_("charge")

# With context — precise
_("charge", context="mobile phone charge")   # → شحن
_("charge", context="invoice line charge")   # → رسوم
```

```javascript
// JavaScript
__("charge", null, "mobile phone charge")
__("charge", null, "invoice line charge")
```

---

## 20.4 Finding and Filling Untranslated Strings

`bench get-untranslated` scans the Python, JavaScript and DocType files of an app, collects every string wrapped in `_()` or `__()` plus field labels, and writes the ones that have no translation yet.

**Step 1: Extract**

```bash
# Untranslated strings of one app
bench --site mysite get-untranslated ar untranslated_ar.txt --app my_app

# All strings, translated or not
bench --site mysite get-untranslated ar all_strings.txt --app my_app --all
```

The output has one string per line; newlines inside a string are written as `|||`.

**Step 2: Translate**

Copy the file and translate each line, keeping the same line count and order:

```bash
cp untranslated_ar.txt translated_ar.txt
# Edit translated_ar.txt
```

**Step 3: Import**

```bash
bench --site mysite update-translations ar untranslated_ar.txt translated_ar.txt --app my_app
```

This writes the pairs into `apps/my_app/my_app/translations/ar.csv`, which remains the source of truth.

> **Commit `ar.csv` before this step.** The command rewrites the whole file from the strings it finds in the code. It drops rows whose source string it does not find, and rows with a **context** (the third column, §20.3): those are lost or get the translation without context. Compare with `git diff` afterwards and put such rows back by hand.

**Step 4: Clear cache**

```bash
bench --site mysite clear-cache
```

> **Version note:** the CSV commands above exist in v14 and v15. Version 15 additionally ships gettext-based commands (`bench generate-pot-file`, `bench migrate-csv-to-po`, `bench compile-po-to-mo`); they are not available in v14.

---

## 20.5 When to Clear Cache vs Rebuild

| Change | Action needed |
|--------|--------------|
| Edit a `.csv` translation file | `bench --site mysite clear-cache` then refresh browser |
| Add or change a JS file that goes through the bundler | `bench build --app my_app` (or let `bench watch` rebuild it) — needed for the code change itself, not for the translation |
| Add `_()` to a Python file | `bench start` reloads by itself, then refresh browser; in production run `bench restart` |
| Add `_()` to a Jinja template | Just refresh browser |

---

## 20.6 Language Codes Reference

Common codes used in Frappe:

| Code | Language |
|------|----------|
| `ar` | Arabic |
| `de` | German |
| `es` | Spanish |
| `fr` | French |
| `hi` | Hindi |
| `id` | Indonesian |
| `it` | Italian |
| `ja` | Japanese |
| `ko` | Korean |
| `nl` | Dutch |
| `pt` | Portuguese |
| `ru` | Russian |
| `tr` | Turkish |
| `zh` | Chinese (Simplified) |

Find the full list in **Setup → Language** in your Frappe instance.

---

## 20.7 Complete Example

### App structure

```
my_app/
  my_app/
    translations/
      ar.csv
      es.csv
    doctype/
      asset/
        asset.py
```

### ar.csv

```csv
"Asset","أصل",""
"Asset name is required","اسم الأصل مطلوب",""
"Active","نشط",""
"Inactive","غير نشط",""
"Generate Report","إنشاء تقرير",""
"Report generated successfully","تم إنشاء التقرير بنجاح",""
"charge","شحن","mobile phone charge"
"charge","رسوم","invoice line charge"
```

### asset.py

```python
import frappe
from frappe import _
from frappe.model.document import Document

class Asset(Document):
    def validate(self):
        if not self.asset_name:
            frappe.throw(_("Asset name is required"))

    def get_display_status(self):
        return _("Active") if self.is_active else _("Inactive")
```

### asset.js (client script)

```javascript
frappe.ui.form.on("Asset", {
    refresh(frm) {
        frm.add_custom_button(__("Generate Report"), () => {
            frappe.call({
                method: "my_app.my_module.doctype.asset.asset.generate_report",
                args: { asset: frm.doc.name },
                callback(r) {
                    frappe.msgprint(__("Report generated successfully"));
                },
            });
        });
    },
});
```

### Testing

1. Go to **My Settings** → set Language to Arabic
2. Reload the page
3. Open an Asset form — labels should appear in Arabic
4. If not: `bench --site mysite clear-cache` and reload

---

## Summary

Frappe's i18n system is simple by design:

- Put CSV files in `my_app/translations/<lang_code>.csv`
- Wrap strings with `_()` in Python/Jinja and `__()` in JavaScript
- Use `context` to disambiguate words with multiple meanings
- No migration needed — translations load at runtime
- `bench clear-cache` is usually enough; `bench build` only for bundled JS
- Translate templates with placeholders (`_("... {0}").format(x)`), never f-strings

---

## Exercises

Try each exercise yourself first, then compare with the [solutions](SOLUTIONS.md).

**Exercise 20.1 — Translate a form.**
Starting state: an app with one DocType whose controller and client script contain three hard-coded English messages and no `translations/` folder.
Acceptance criteria:
- With the user language set to a second language, all three messages and every field label appear translated.
- With the language set back to English, the original text appears unchanged.
- No source string in the CSV is an invented key.

**Exercise 20.2 — Fix a message that never translates.**
Starting state: `frappe.throw(_(f"Row {row.idx}: quantity {row.qty} exceeds stock"))` and a CSV entry that is never matched.
Acceptance criteria:
- The message is translated for any row number and quantity.
- `get-untranslated` lists exactly one source string for it.

**Exercise 20.3 — Same word, two meanings.**
Starting state: the word "Order" is used once as a noun (a sales order) and once as a verb (a button) and both show the same translation.
Acceptance criteria:
- Each usage shows a different translation in the target language, in both Python and JavaScript.
- The CSV contains two rows for "Order" that differ only in the third column.

---

**Next Chapter**: Virtual DocTypes and Virtual Fields — working with data that doesn't live in the database.
