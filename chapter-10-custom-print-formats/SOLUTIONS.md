# Chapter 10: Exercise Solutions

Try each [exercise](README.md) first. The app is called `myapp` here.

## Exercise 10.1: Build a Complete Custom Print Format

1. Create a **Print Format** named "Book Invoice": DocType *Sales Invoice*, module of your app, tick **Custom Format**, Print Format Type *Jinja*.
2. Paste `print_format_templates/sales_invoice.html` into **HTML** and `css/invoice_styles.css` into **Custom CSS**.
3. Add these rules at the end of the CSS. The header row then repeats on every page, and a row never splits:

```css
.items-table thead {
    display: table-header-group;
}

.items-table tr {
    page-break-inside: avoid;
}
```

4. For the `<b>Test</b>` check, create the customer as "Test" and *then* change its **Customer Name** to `<b>Test</b>`. ERPNext does not allow `<` in a document name, and by default the customer name becomes the document name.
5. Create and submit an invoice for that customer. Open it, choose **Print**, select "Book Invoice" and click **PDF**.

| Requirement | What meets it |
|---|---|
| Letter Head only when ticked | `{% if letter_head and not no_letterhead %}` around the letter head |
| Amounts through `get_formatted` | Child rows pass the parent, `item.get_formatted("rate", doc)`, so the row uses the invoice currency |
| `<b>Test</b>` printed literally | `{{ doc.customer_name\|e }}`. Without `e` the name is printed in bold, because Frappe's Jinja does not autoescape |
| No split rows | The CSS above |

If the PDF has no styles but the browser preview does, wkhtmltopdf cannot reach the site's own URL. Check `host_name` in `site_config.json`.

## Exercise 10.2: Measure and Optimize a Print Format

1. Open `/app/recorder` and click **Start**.
2. Print a 40-row invoice, then stop the Recorder and open the request for the print view. Write down the number of queries. The `brand` query appears 40 times.
3. Fetch all brands with one query, before the loop:

```jinja
{% set brands = {} %}
{% for row in frappe.get_all("Item", filters={"name": ["in", doc.items | map(attribute="item_code") | list]}, fields=["name", "brand"]) %}
    {% set _ = brands.update({row.name: row.brand}) %}
{% endfor %}

{% for item in doc.items %}
<tr>
    <td>{{ item.item_name | e }}</td>
    <td>{{ (brands.get(item.item_code) or "") | e }}</td>
</tr>
{% endfor %}
```

4. Record again, with a 5-row and a 40-row invoice. The two counts differ by no more than the queries that load the rows themselves.

In this case there is an even simpler answer: Sales Invoice Item already has a `brand` field, which is filled when the item is chosen. `{{ (item.brand or "") | e }}` needs no query. It also prints the brand as it was at the time of sale.

## Exercise 10.3: Create a Multi-Language Print Format

```python
# myapp/utils/jinja_filters.py
def english_to_arabic_numbers(value):
    """Convert Western digits to Arabic-Indic digits: 1234 -> ١٢٣٤"""
    if value is None or value == "":
        return value
    return str(value).translate(str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩"))
```

```python
# hooks.py
jinja = {
    "filters": ["myapp.utils.jinja_filters.english_to_arabic_numbers"],
}
```

```python
# myapp/tests/test_jinja_filters.py
import frappe
from frappe.tests.utils import FrappeTestCase


class TestArabicNumbers(FrappeTestCase):
    def test_filter_is_registered_and_converts(self):
        html = frappe.render_template("{{ 120 | english_to_arabic_numbers }}", {})
        self.assertEqual(html, "١٢٠")

    def test_empty_values_are_unchanged(self):
        from myapp.utils.jinja_filters import english_to_arabic_numbers

        self.assertIsNone(english_to_arabic_numbers(None))
        self.assertEqual(english_to_arabic_numbers(""), "")
```

```bash
bench --site <site> clear-cache
bench --site <site> run-tests --module myapp.tests.test_jinja_filters
```

In the template:

```jinja
{% set rtl = frappe.lang == "ar" %}
<div class="invoice-container" dir="{{ 'rtl' if rtl else 'ltr' }}">
    <h1>{{ _("INVOICE") }}</h1>
    <table class="items-table">
        <tr><th>{{ _("Item") }}</th><th>{{ _("Qty") }}</th></tr>
        {% for item in doc.items %}
        {% set qty = item.get_formatted("qty", doc) %}
        <tr>
            <td>{{ item.item_name | e }}</td>
            <td>{{ (qty | english_to_arabic_numbers) if rtl else qty }}</td>
        </tr>
        {% endfor %}
    </table>
</div>
```

```csv
"INVOICE","فاتورة",""
"Qty","الكمية",""
```

The CSV goes into `myapp/translations/ar.csv`. Many labels, such as "Item", are already translated by ERPNext. Run `clear-cache` after changing it.

The print view uses the document's **Print Language**, taken from the customer, or the language chosen on the print page. It does not use the language of the logged-in user.
