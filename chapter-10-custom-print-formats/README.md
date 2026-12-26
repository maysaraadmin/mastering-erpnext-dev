# Chapter 10: Custom Print Formats and Template Design

## 🎯 Learning Objectives

By the end of this chapter, you will know:

- **How** Frappe renders a Print Format (print view → Jinja → wkhtmltopdf)
- **When** to use the Print Format Builder and when to write a custom Jinja format
- **How** to write a custom HTML/Jinja print format that survives PDF conversion
- **How** to generate and attach a PDF from server-side code, with permission checks
- **How** to add custom Jinja filters and methods through the `jinja` hook

## 📚 Chapter Topics

### 10.1 How Frappe Renders a Print Format

A print request (`/printview`, the **Print** button, or `frappe.get_print()`) goes through `frappe/www/printview.py`:

1. The document is loaded and **print permission is checked** (`validate_print_permission` requires `read` or `print` permission on the document). For submittable DocTypes, drafts and cancelled documents are refused unless *Print Settings → Allow Print for Draft / Cancelled* is enabled.
2. The Print Format's template is compiled with Frappe's **sandboxed** Jinja environment (`frappe.get_jenv()`, a `SandboxedEnvironment` subclass).
3. The template is rendered with this context:

| Variable | Content |
|----------|---------|
| `doc` | The document being printed |
| `meta` | The DocType meta |
| `layout` | Section/column layout (used by builder-made formats) |
| `letter_head` | Rendered HTML of the Letter Head (already rendered with `doc`) |
| `footer` | Footer HTML of the Letter Head |
| `no_letterhead` | Truthy when the user unticked "Letter Head" |
| `print_settings` | The Print Settings document |

4. For PDF output the resulting HTML is passed to `frappe.utils.pdf.get_pdf()`, which calls **wkhtmltopdf** (through `pdfkit`).

**Kinds of Print Format**

The `Print Format` DocType decides what is rendered:

| Kind | Fields | Use it for |
|------|--------|-----------|
| Builder format | `custom_format = 0` (layout stored in `format_data`) | Rearranging/hiding standard fields without code |
| Custom Jinja format | `custom_format = 1`, `print_format_type = "Jinja"`, template in `html`, styles in `css` | Full control of the layout — the subject of this chapter |
| Custom JS format | `custom_format = 1`, `print_format_type = "JS"` | Client-side (microtemplate) formats |
| Raw printing | `raw_printing = 1`, template in `raw_commands` | Label/receipt printers that take raw commands |

To ship a format with your app, enable developer mode, set **Standard = Yes** and pick your app's **Module**: Frappe then exports the Print Format as a JSON file under that module's `print_format/` folder, and it is installed with `bench migrate`.

**Two facts that shape everything below**

- **Autoescaping is off** in Frappe's Jinja environment. Any free-text value you print (`{{ doc.customer_name }}`, remarks, descriptions typed by users) is inserted as raw HTML. Escape plain-text fields with `|e`.
- **wkhtmltopdf uses an old WebKit engine.** CSS Grid and modern Flexbox are not supported, and there is no "responsive" layout on paper. Use tables (or Bootstrap-3-style float columns such as `col-xs-6`) for layout, fixed units (`mm`, `pt`, `px`), and `page-break-inside: avoid` / `page-break-before: always` to control pagination.

### 10.2 Building a Custom Print Format

This chapter ships two working templates:

- [`print_format_templates/sales_invoice.html`](print_format_templates/sales_invoice.html) — an invoice for ERPNext's **Sales Invoice**, styled by [`css/invoice_styles.css`](css/invoice_styles.css)
- [`print_format_templates/asset_label.html`](print_format_templates/asset_label.html) — a 4×2 inch label for the **Tracked Asset** DocType of the Asset Management project

**To install one:** create a new *Print Format*, choose the DocType, tick **Custom Format**, set **Print Format Type** to *Jinja*, paste the template into **HTML** and the stylesheet into **CSS**.

The patterns to copy from `sales_invoice.html`:

```html
<!-- Layout with tables, not flex/grid -->
<table class="invoice-header">
	<tr>
		<td style="width: 50%;">{{ doc.company|e }}</td>
		<td style="width: 50%; text-align: right;">{{ doc.name|e }}</td>
	</tr>
</table>

<!-- Escape free text; print the ready-made address block, not the Address link name -->
<strong>{{ doc.customer_name|e }}</strong><br>
{{ doc.address_display or "" }}

<!-- Let Frappe format currency, dates and numbers the way the form does -->
{% for item in doc.items %}
<tr>
	<td>{{ item.item_name|e }}</td>
	<td>{{ item.get_formatted("qty", doc) }}</td>
	<td>{{ item.get_formatted("rate", doc) }}</td>
	<td>{{ item.get_formatted("amount", doc) }}</td>
</tr>
{% endfor %}

{{ doc.get_formatted("grand_total") }}
{{ doc.in_words|e }}
```

- **`doc.get_formatted(fieldname)`** returns the value formatted according to the field type (currency symbol and precision, date format, etc.). For child rows pass the parent as the second argument — `item.get_formatted("rate", doc)` — so the row uses the parent's currency.
- **Amount in words:** ERPNext sales and purchase documents already store it in `doc.in_words`. For your own DocTypes compute it in the controller with `frappe.utils.money_in_words(amount, currency)`.
- **Letter Head:** the template receives the rendered Letter Head in `letter_head`. Honour the user's checkbox:

```html
{% if letter_head and not no_letterhead %}
<div class="letter-head">{{ letter_head }}</div>
{% endif %}
```

- **Images** must be reachable by wkhtmltopdf on the server: use file URLs from the site (`/files/logo.png`), not images that need a browser session.

### 10.3 Server-Side PDF Generation

**The simple case — an existing Print Format.** `frappe.get_print()` renders a document with a Print Format and returns HTML, or PDF bytes with `as_pdf=True`:

```python
import frappe

pdf_bytes = frappe.get_print("Sales Invoice", "ACC-SINV-2025-00001", print_format="Standard", as_pdf=True)
```

`frappe.attach_print(doctype, name, print_format=...)` wraps this and returns a `{"fname": ..., "fcontent": ...}` dict, ready to pass in the `attachments` list of `frappe.sendmail()`.

**The custom case — your own template.** Use `frappe.render_template()` (which uses the same sandboxed environment as print formats) and pass the HTML to `frappe.utils.pdf.get_pdf()`:

```python
# asset_management/utils/pdf_utils.py
import frappe
from frappe.utils.pdf import get_pdf


@frappe.whitelist(methods=["POST"])  # it writes a File, and Frappe rolls GET requests back
def generate_asset_pdf(asset_name: str) -> dict:
    """Render a Tracked Asset label to PDF and attach it to the record."""
    doc = frappe.get_doc("Tracked Asset", asset_name)
    # get_doc() does not check permissions; a whitelisted method must.
    doc.check_permission("print")

    html = frappe.render_template("templates/asset_label.html", {"doc": doc})
    pdf_bytes = get_pdf(html, options={"page-size": "A4", "orientation": "Portrait"})

    file_doc = frappe.get_doc(
        {
            "doctype": "File",
            "file_name": f"{asset_name}.pdf",
            "attached_to_doctype": doc.doctype,
            "attached_to_name": doc.name,
            "is_private": 1,
            "content": pdf_bytes,
        }
    )
    file_doc.insert()

    return {"file_url": file_doc.file_url}
```

Key points:
- `frappe.render_template()` accepts a template string or a single-line path ending in a template extension (`.html`, `.css`, `.md`, …); paths are resolved by the Jinja loader across installed apps (`templates/asset_label.html` is found in any app's `templates/` folder).
- `get_pdf(html, options=None, output=None)` renders with **wkhtmltopdf**; `options` are wkhtmltopdf command-line options without the leading dashes.
- Never render a template string supplied by an end user with plain `jinja2.Environment` — always go through `frappe.render_template()`, which is sandboxed.
- Attach generated PDFs as `File` documents so they appear in the document's attachment list, and insert them with the caller's permissions (no `ignore_permissions`).

### 10.4 Custom Jinja Filters

Jinja filters transform a value inside a template (`{{ value | my_filter }}`). Filters and methods registered by an app are available in every template rendered through Frappe's environment: print formats, web pages, email templates and `frappe.render_template()`.

#### Step 1: Create the Filter Function

```python
# your_app/utils/jinja_filters.py

def english_to_arabic_numbers(value):
    """Convert Western digits to Arabic-Indic digits: 1234 -> ١٢٣٤"""
    if value is None or value == "":
        return value
    return str(value).translate(str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩"))
```

#### Step 2: Register the Filter

Register it with the `jinja` hook in your app's `hooks.py`. `filters` become `{{ value | name }}`, `methods` become `{{ name(value) }}`. Each entry is a dotted path to a function (or to a module, which registers every function defined in it); the template name is the function's own name.

```python
# your_app/hooks.py

jinja = {
    # "methods": ["your_app.utils.jinja_methods"],
    "filters": [
        "your_app.utils.jinja_filters.english_to_arabic_numbers",
        "your_app.utils.text_filters",
        "your_app.utils.number_filters",
    ],
}
```

Only list modules that exist. Frappe imports them whenever it renders a template, so one wrong path breaks every print format and web page on the site.

Hooks are cached: run `bench --site your-site clear-cache` (or restart) after changing them.

#### Step 3: Use in Templates

```jinja
{{ doc.name | english_to_arabic_numbers }}
{{ doc.remarks | truncate_words(20) | e }}
```

Because autoescaping is off, a filter that returns HTML is inserted as-is. A filter that builds HTML from user data must escape that data itself (see `highlight_search` below).

#### String and Text Filters

```python
# your_app/utils/text_filters.py

def camel_case(value):
    """Convert string to camel case"""
    if not value:
        return value
    
    # Remove special characters and split by spaces/underscores
    words = []
    current_word = ''
    
    for char in value:
        if char.isalnum():
            current_word += char.lower()
        else:
            if current_word:
                words.append(current_word)
                current_word = ''
    
    if current_word:
        words.append(current_word)
    
    # Convert to camel case
    if not words:
        return value
    
    result = words[0]
    for word in words[1:]:
        result += word.capitalize()
    
    return result

def snake_case(value):
    """Convert string to snake case"""
    if not value:
        return value
    
    # Convert camel case to snake case
    import re
    s1 = re.sub('(.)([A-Z][a-z]+)', r'\1_\2', value)
    s2 = re.sub('([a-z0-9])([A-Z])', r'\1_\2', s1)
    return s2.lower()

def truncate_words(value, length=30, suffix='...'):
    """Truncate string to specified number of words"""
    if not value:
        return value
    
    words = value.split()
    
    if len(words) <= length:
        return value
    
    truncated = ' '.join(words[:length]) + suffix
    return truncated

def highlight_search(value, search_term, highlight_class='highlight'):
    """Highlight search term in text"""
    if not value or not search_term:
        return value
    
    # Escape HTML entities
    import html
    escaped_value = html.escape(value)
    escaped_search = html.escape(search_term)
    
    # Highlight search term
    highlighted = escaped_value.replace(
        escaped_search,
        f'<span class="{highlight_class}">{escaped_search}</span>'
    )
    
    return highlighted

def format_phone(value, country_code='+20'):
    """Format phone number"""
    if not value:
        return value
    
    # Remove all non-digit characters
    digits = ''.join(filter(str.isdigit, str(value)))
    
    if not digits:
        return value
    
    # Format based on length
    if len(digits) == 10:
        # Egyptian mobile number
        return f"{country_code} {digits[:1]} {digits[1:4]} {digits[4:7]} {digits[7:]}"
    elif len(digits) == 11 and digits.startswith('0'):
        # Egyptian mobile with leading zero
        return f"{country_code} {digits[1]} {digits[2:5]} {digits[5:8]} {digits[8:]}"
    else:
        # Return as-is if format is unknown
        return value
```

#### Number Filters

```python
# your_app/utils/number_filters.py

def format_currency_arabic(value, currency='جنيه'):
    """Format currency amount in Arabic"""
    if not value:
        return value
    
    try:
        amount = float(value)
        
        # Format with thousands separator
        formatted_amount = "{:,.2f}".format(amount)
        
        # Replace English digits with Arabic
        arabic_digits = {
            '0': '٠', '1': '١', '2': '٢', '3': '٣', '4': '٤',
            '5': '٥', '6': '٦', '7': '٧', '8': '٨', '9': '٩'
        }
        
        for english, arabic in arabic_digits.items():
            formatted_amount = formatted_amount.replace(english, arabic)
        
        return f"{formatted_amount} {currency}"
        
    except (ValueError, TypeError):
        return value

def percentage_change(old_value, new_value):
    """Calculate percentage change between two values"""
    try:
        old = float(old_value)
        new = float(new_value)
        
        if old == 0:
            return 0 if new == 0 else float('inf')
        
        change = ((new - old) / old) * 100
        return round(change, 2)
        
    except (ValueError, TypeError):
        return 0

def format_file_size(size_bytes):
    """Format file size in human readable format"""
    if not size_bytes:
        return '0 Bytes'
    
    try:
        size = float(size_bytes)
        
        units = ['Bytes', 'KB', 'MB', 'GB', 'TB']
        unit_index = 0
        
        while size >= 1024 and unit_index < len(units) - 1:
            size /= 1024
            unit_index += 1
        
        return f"{size:.1f} {units[unit_index]}"
        
    except (ValueError, TypeError):
        return '0 Bytes'

def ordinal_suffix(value):
    """Add ordinal suffix to number (1st, 2nd, 3rd, etc.)"""
    try:
        number = int(value)
        
        if 11 <= number % 100 <= 13:
            suffix = 'th'
        else:
            suffix = {1: 'st', 2: 'nd', 3: 'rd'}.get(number % 10, 'th')
        
        return f"{number}{suffix}"
        
    except (ValueError, TypeError):
        return value
```
#### Using Custom Filters in a Print Format

```html
<div class="print-format">
	<h2>{{ doc.name | english_to_arabic_numbers }}</h2>

	<table class="items-table">
		{% for item in doc.items %}
		<tr>
			<td>{{ item.item_name | truncate_words(8) | e }}</td>
			<td>{{ item.qty | english_to_arabic_numbers }}</td>
			<td>{{ item.amount | format_currency_arabic }}</td>
		</tr>
		{% endfor %}
	</table>

	<p>Total: {{ doc.grand_total | format_currency_arabic }}</p>
	<p>In words: {{ doc.in_words | e }}</p>
	<p>Outstanding: {{ doc.get_formatted("outstanding_amount") }}</p>
</div>
```

#### Testing Custom Filters

Filters are plain functions, so test them directly. Put the file inside your app so `bench run-tests` finds it:

```python
# your_app/tests/test_jinja_filters.py
# bench --site your-site run-tests --module your_app.tests.test_jinja_filters

from frappe.tests.utils import FrappeTestCase

from your_app.utils.jinja_filters import english_to_arabic_numbers
from your_app.utils.text_filters import camel_case, snake_case


class TestCustomJinjaFilters(FrappeTestCase):
    def test_english_to_arabic_numbers(self):
        self.assertEqual(english_to_arabic_numbers("1234"), "١٢٣٤")
        self.assertEqual(english_to_arabic_numbers(5678), "٥٦٧٨")
        self.assertEqual(english_to_arabic_numbers(0), "٠")
        self.assertEqual(english_to_arabic_numbers(""), "")
        self.assertIsNone(english_to_arabic_numbers(None))

    def test_camel_case(self):
        self.assertEqual(camel_case("hello world"), "helloWorld")
        self.assertEqual(camel_case("test_case_filter"), "testCaseFilter")
        self.assertEqual(camel_case(""), "")

    def test_snake_case(self):
        self.assertEqual(snake_case("HelloWorld"), "hello_world")
        self.assertEqual(snake_case("TestCaseFilter"), "test_case_filter")
        self.assertEqual(snake_case(""), "")
```

## 🛠️ Practical Exercises

Try each exercise yourself first, then compare with the [solutions](SOLUTIONS.md).

### Exercise 10.1: Build a Complete Custom Print Format

**Start from:** a site with ERPNext, one submitted Sales Invoice with at least two items and one tax row, and the files `print_format_templates/sales_invoice.html` + `css/invoice_styles.css` from this chapter.

**Done when:** a Print Format named "Book Invoice" (Custom Format, Jinja) renders that invoice as PDF with the Letter Head shown only when the checkbox is ticked, all amounts printed through `get_formatted`, a customer named `<b>Test</b>` printed literally (not bold), and a 40-row invoice breaking across pages without splitting a row.

### Exercise 10.2: Measure and Optimize a Print Format

**Start from:** the print format from Exercise 10.1, modified so that each item row calls `frappe.db.get_value("Item", item.item_code, "brand")`.

**Done when:** you have recorded the query count for printing a 40-row invoice (Recorder at `/app/recorder`), removed the per-row query (one query before the loop, or a field already on the row), and the recorded query count no longer grows with the number of rows.

### Exercise 10.3: Create a Multi-Language Print Format

**Start from:** the same Sales Invoice and a customer whose **Print Language** is Arabic (`ar`); the `english_to_arabic_numbers` filter from section 10.4 not yet registered.

**Done when:** the filter is registered through the `jinja` hook and covered by a passing `bench run-tests` module; the static labels of your template are wrapped in `{{ _("...") }}`; printing the invoice in Arabic shows translated labels, right-to-left layout (`dir="rtl"`), and Arabic-Indic digits for the quantities, while printing in English is unchanged.

## 🚀 Best Practices

### Template Design

- **Lay out with tables or float columns** — wkhtmltopdf does not support CSS Grid or modern Flexbox
- **Use print units** (`mm`, `pt`) and set page size and margins in a `.print-format { margin-top: 10mm; page-size: A4; }` rule; Frappe passes those to wkhtmltopdf and ignores `@page`
- **Control pagination** with `page-break-inside: avoid` on rows and blocks that must stay together
- **Escape free text** with `|e`; never mark user input as safe
- **Format values with `get_formatted`** instead of hand-formatting numbers and dates
- **Test the PDF**, not only the browser preview — they use different rendering engines

### Performance

- **Do not cache rendered print HTML** — a cached print of an edited document is a wrong document
- **Keep queries out of loops** in templates; fetch once before the loop or compute in the controller
- **Keep images small and local** — wkhtmltopdf downloads every image on each render
- **Print in bulk in the background** — the list view's bulk print uses `frappe.utils.print_format.download_multi_pdf`

### Custom Filters

- **Keep them pure** (value in, value out) so they are trivial to test
- **Handle `None` and empty values** — print formats are rendered for incomplete drafts too
- **Escape user data** inside any filter that returns HTML

## 📖 Further Reading

- Frappe source: `frappe/www/printview.py` (rendering), `frappe/utils/pdf.py` (PDF), `frappe/utils/jinja.py` (environment and the `jinja` hook)
- [Jinja Template Documentation](https://jinja.palletsprojects.com/)
- [wkhtmltopdf](https://wkhtmltopdf.org/)

## 🎯 Chapter Summary

- A Print Format is a Jinja template rendered in Frappe's sandboxed environment with `doc`, `letter_head`, `print_settings` and friends, then converted to PDF by wkhtmltopdf
- Custom formats need table-based, print-unit layouts and explicit escaping of free text
- `doc.get_formatted()` gives form-identical formatting for currency, dates and numbers
- `frappe.get_print()` / `frappe.attach_print()` cover standard server-side PDFs; `frappe.render_template()` + `get_pdf()` cover custom ones — always behind a permission check
- Custom filters and methods are registered through the `jinja` hook in `hooks.py`
