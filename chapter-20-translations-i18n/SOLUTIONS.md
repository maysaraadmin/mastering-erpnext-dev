# Chapter 20: Exercise Solutions

Try each [exercise](README.md) first. The examples use German (`de`) and an app called `myapp`.

## Exercise 20.1: Translate a Form

Wrap each message, in Python with `_()` and in JavaScript with `__()`:

```python
frappe.throw(_("Title is required"))
frappe.msgprint(_("Book {0} was saved").format(self.title))
```

```javascript
frm.add_custom_button(__("Reserve Book"), () => reserve(frm));
```

Field labels need no code. Frappe collects them from the DocType's JSON file.

```bash
bench --site <site> get-untranslated de untranslated.txt --app myapp
```

Write the lines from that file into `myapp/translations/de.csv`, each with its translation:

```csv
"Title is required","Titel ist erforderlich",""
"Book {0} was saved","Buch {0} wurde gespeichert",""
"Reserve Book","Buch reservieren",""
```

```bash
bench --site <site> clear-cache
```

Set the language of your user to German under **My Settings** and reload the page.

Copy the source strings from the tool's output instead of typing them. One different space or full stop makes the key an invented one, and the translation is never found. The `{0}` must stay in the translation.

## Exercise 20.2: Fix a Message That Never Translates

```python
frappe.throw(_("Row {0}: quantity {1} exceeds stock").format(row.idx, row.qty))
```

```csv
"Row {0}: quantity {1} exceeds stock","Zeile {0}: Menge {1} übersteigt den Bestand",""
```

The f-string is filled in *before* `_()` sees it. Frappe then looks for "Row 3: quantity 7 exceeds stock", which is in no CSV file. With placeholders the key is always the same.

Before the translation exists, `get-untranslated` lists `Row {0}: quantity {1} exceeds stock` once. After you add it and clear the cache, it is no longer listed, except with `--all`.

A related mistake is `_("Row {0} …".format(row.idx))`. The bracket is in the wrong place, and the result is the same as with the f-string.

## Exercise 20.3: Same Word, Two Meanings

```python
_("Order", context="Sales document")
_("Order", context="Button: place an order")
```

```javascript
__("Order", null, "Sales document");
__("Order", null, "Button: place an order");
```

```csv
"Order","Auftrag","Sales document"
"Order","Bestellen","Button: place an order"
```

- **In JavaScript the context is the third argument.** The second is the list of replacements, here `null`.
- **The context must be the same text** in the code and in the CSV, letter for letter. If it is not found, Frappe uses the translation without a context, if there is one.
- **Do not run `update-translations` on this file afterwards** without a commit. It drops rows that have a context (§20.4).
