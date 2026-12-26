# Chapter 5: The Controller – Document Class Deep Dive

## 🎯 Learning Objectives

By the end of this chapter, you will master:

- **How** the Document class internally manages state and database operations
- **Why** hook execution order is critical for data integrity and performance
- **When** to use different data access methods for optimal performance
- **How** database transactions work within the controller lifecycle
- **Advanced patterns** for preventing infinite loops and recursive operations
- **Performance optimization** techniques for complex controller logic

## 📚 Chapter Topics

### 5.1 Understanding Document Class Architecture

**What a controller is**

Every DocType has a Python class that inherits from `frappe.model.document.Document`. `frappe.get_doc()` loads the row (and its child rows) from the database into an instance of that class; the fields become attributes (`doc.customer`), and `doc.insert()`, `doc.save()`, `doc.submit()`, `doc.cancel()` and `doc.delete()` write it back. Around each write Frappe calls a fixed sequence of methods on the instance. You customise behaviour by defining those methods.

> **📊 Visual Reference**: `resources/diagrams/document_lifecycle.md` shows the same lifecycle as a diagram.

#### The Document Lifecycle

`[...]` marks the SQL write. Every method is optional.

```
doc.insert()   before_insert → autoname → before_validate → validate → before_save
               → [INSERT] → after_insert → on_update → on_change

doc.save()     before_validate → validate → before_save
               → [UPDATE] → on_update → on_change

doc.submit()   before_validate → validate → before_submit
               → [UPDATE docstatus=1] → on_update → on_submit → on_change

doc.save()     before_update_after_submit
(submitted)    → [UPDATE] → on_update_after_submit → on_change

doc.cancel()   before_cancel
               → [UPDATE docstatus=2] → on_cancel → on_change

doc.delete()   on_trash → on_change → (link check) → [DELETE] → after_delete
```

Things to remember:

- There is **no** `after_save`, `after_submit`, `after_cancel` or `before_trash`. A method with such a name is simply never called. Use `on_update`, `on_submit`, `on_cancel` and `on_trash`.
- `validate` runs **before** `before_save`. Anything your validation depends on (totals, defaults) must be computed in `before_validate` or at the start of `validate`.
- `on_trash` runs *before* the row is deleted, so it is the place to block a deletion.
- For each method, Frappe first calls the controller's own method and then any `doc_events` handlers registered in `hooks.py` (Chapter 3).

#### Transactions

A web request (and a background job) runs inside one database transaction. Frappe commits it when the request finishes successfully and rolls it back when an exception such as `frappe.throw()` escapes. That is why a failed `on_submit` also undoes the docstatus change, and why controllers should not call `frappe.db.commit()` themselves.


#### A First Controller

```python
# Simple controller with basic hooks - perfect for getting started
import frappe
from frappe import _
from frappe.model.document import Document


class TrackedAsset(Document):
    def validate(self):
        """Called before saving - basic validation"""
        if not self.asset_name:
            frappe.throw(_("Asset Name is required"))

        if (self.purchase_amount or 0) < 0:
            frappe.throw(_("Purchase Amount cannot be negative"))

    def before_save(self):
        """Called just before saving - set values"""
        if not self.status:
            self.status = "In Stock"

    def on_update(self):
        """Called after saving"""
        frappe.msgprint(_("Asset {0} has been updated").format(self.name))
```

**Understanding Hook Order:**
1. `validate()` → Check data validity
2. `before_save()` → Prepare data for saving  
3. `on_update()` → Actions after successful save

This simple pattern covers most common controller use cases. The examples use a custom DocType called "Tracked Asset": ERPNext already has DocTypes named "Asset" and "Production Plan", so do not reuse those names (or their controller class names) for your own DocTypes.

### 5.2 Controller Hooks in Order

In the snippets below, methods that are called but not defined (`self.send_notifications()` and so on) stand for your own logic.

#### Naming and Previous Values

```python
class CustomDocument(Document):
    def autoname(self):
        """Set self.name for a new document (only needed for custom naming logic)"""
        prefix = "GOV" if self.customer_type == "Government" else "COM"
        self.name = f"{prefix}-{self.customer_name[:3].upper()}-{frappe.generate_hash(length=6)}"

    def validate(self):
        # Do not override __init__ to remember "old" values: Frappe keeps the
        # saved version of the document for you while it is being saved.
        previous = self.get_doc_before_save()      # None for a new document
        if previous and self.has_value_changed("status"):
            self.validate_status_change(previous.status, self.status)
```

#### Validation Hooks

```python
class CustomDocument(Document):
    def validate(self):
        """Main validation hook - called before save and before submit"""
        self.validate_required_fields()
        self.validate_business_rules()
        self.validate_items()
    
    def validate_required_fields(self):
        """Fields marked mandatory in the DocType are checked by Frappe itself;
        use this only for conditional requirements"""
        if self.order_type == "Maintenance" and not self.get("delivery_date"):
            frappe.throw(_("{0} is required").format(_("Delivery Date")))
    
    def validate_business_rules(self):
        """Validate business rules"""
        # Example: no order for a disabled customer
        if self.customer and frappe.db.get_value("Customer", self.customer, "disabled"):
            frappe.throw(_("Customer {0} is disabled").format(self.customer))
        
        # Example: compare dates as dates, not as strings
        if self.transaction_date and getdate(self.transaction_date) > getdate(today()):
            frappe.throw(_("Transaction date cannot be in the future"))
    
    def validate_items(self):
        """Validate child table rows"""
        for item in self.get("items"):
            if flt(item.qty) <= 0:
                frappe.throw(_("Row {0}: quantity must be greater than 0").format(item.idx))
            
            if flt(item.rate) < 0:
                frappe.throw(_("Row {0}: rate cannot be negative").format(item.idx))
```

Use `_("... {0} ...").format(value)` for messages. `_(f"...")` cannot be translated, because the string that reaches `_()` already contains the value. The snippets assume `from frappe import _` and `from frappe.utils import flt, getdate, today`.

#### Pre-Save Hooks

```python
class CustomDocument(Document):
    def before_save(self):
        """Called after validate, before the row is written"""
        self.calculate_totals()
        self.set_default_values()
        self.format_data()
    
    def before_insert(self):
        """Called once, before a new document is validated and inserted"""
        # creation, owner, modified and modified_by are set by Frappe itself
        if not self.transaction_date:
            self.transaction_date = today()
    
    def calculate_totals(self):
        """Calculate totals and derived values"""
        total_amount = 0
        total_quantity = 0
        
        for item in self.get('items', []):
            item.amount = item.qty * item.rate
            total_amount += item.amount
            total_quantity += item.qty
        
        self.total_amount = total_amount
        self.total_quantity = total_quantity
        self.net_total = total_amount - flt(self.discount_amount)
    
    def set_default_values(self):
        """Set default values"""
        if not self.transaction_date:
            self.transaction_date = today()
    
    def format_data(self):
        """Format data for consistency"""
        if self.customer_name:
            self.customer_name = self.customer_name.title()
        
        # Format phone numbers
        if self.phone:
            self.phone = ''.join(filter(str.isdigit, self.phone))
```

#### Save Hooks

```python
class CustomDocument(Document):
    def on_update(self):
        """Called after the row is written - on insert, save AND submit.
        The transaction is still open: an exception here rolls the save back."""
        self.update_related_documents()
        self.send_notifications()
    
    def on_change(self):
        """Called last, after every write (including db_set and cancel)"""
        self.clear_my_cache()
```

Do not override `db_insert()` or `db_update()` in a normal controller; they are the framework's SQL writers. (Virtual DocTypes, Chapter 21, are the exception.)

Never call `self.save()` from `on_update`: it starts the lifecycle again. To change a field after the row has been written, use `self.db_set("fieldname", value)`.

#### Submission Hooks

```python
class CustomDocument(Document):
    def before_submit(self):
        """Called before docstatus becomes 1; throw here to block submission"""
        self.validate_submission_requirements()
    
    def on_submit(self):
        """Called after docstatus has become 1 - create the side effects"""
        self.create_accounting_entries()
        self.update_inventory()
        self.send_submission_confirmation()
    
    def before_update_after_submit(self):
        """Called when a submitted document is saved again.
        Frappe only lets fields marked "Allow on Submit" change."""
        self.validate_allowed_changes()
    
    def on_update_after_submit(self):
        """Called after such a change has been written"""
        self.update_related_status()
```

#### Cancellation Hooks

```python
class CustomDocument(Document):
    def before_cancel(self):
        """Called before docstatus becomes 2; throw here to block cancellation"""
        self.check_cancellation_allowed()
    
    def on_cancel(self):
        """Called after docstatus has become 2 - undo the side effects of on_submit"""
        self.reverse_accounting_entries()
        self.reverse_inventory_updates()
        self.send_cancellation_notification()
    
    def on_trash(self):
        """Called BEFORE the document is deleted; throw here to block deletion"""
        if self.has_linked_payments():
            frappe.throw(_("Cannot delete: payments are linked to this document"))
    
    def after_delete(self):
        """Called after the row has been deleted"""
        self.remove_generated_files()
```

### 5.3 Data Access Methods

#### Understanding the Differences

```python
class DataAccessExample(Document):
    def demonstrate_data_access(self):
        """Different ways to access document data"""
        
        # 1. Direct attribute access (fastest)
        customer_name = self.customer_name
        total_amount = self.total_amount
        
        # 2. Using get() method (safe, with default)
        customer_name = self.get('customer_name', default='Unknown Customer')
        total_amount = self.get('total_amount') or 0
        
        # 3. Using get_value(): the in-memory value cast to the field's type
        #    (no database access)
        total_amount = self.get_value('total_amount')
        
        # 4. The value currently stored in the database (one query)
        saved_status = self.get_db_value('status')
        
        # 5. Accessing child table data
        for item in self.get('items'):
            item_code = item.item_code
            quantity = item.get('qty') or 0
        
        # 6. Getting single value from another document
        customer_email = frappe.db.get_value('Customer', self.customer, 'email_id')
        
        # 7. Getting multiple values from another document
        customer_data = frappe.db.get_value('Customer', self.customer, 
                                          ['email_id', 'customer_group', 'territory'])
        if customer_data:
            email, group, territory = customer_data
```

#### Performance Considerations

```python
class PerformanceOptimizedController(Document):
    def efficient_data_access(self):
        """Efficient data access patterns"""
        
        # Good: one query for a list of documents.
        # frappe.get_all ignores user permissions (use it for internal logic);
        # frappe.get_list applies them (use it for data returned to a user).
        customers = frappe.get_all('Customer', 
                                   fields=['name', 'customer_name', 'email_id'],
                                   filters={'disabled': 0})
        
        # Bad: Multiple individual queries in loop
        # for item in self.items:
        #     item_name = frappe.db.get_value('Item', item.item_code, 'item_name')
        
        # Good: Single query with IN clause
        item_codes = [item.item_code for item in self.items]
        item_names = frappe.get_all('Item',
                                    fields=['name', 'item_name'],
                                    filters={'name': ['in', item_codes]})
        
        # Create lookup dictionary
        item_lookup = {item.name: item.item_name for item in item_names}
        
        # Use lookup in loop
        for item in self.items:
            item.item_name = item_lookup.get(item.item_code)
```

### 5.4 Preventing Infinite Loops

The usual cause of an endless loop is calling `self.save()` (or saving a document whose own hooks save this one again) from `on_update`. Prefer `self.db_set()` for writing a field after save; when two documents really must update each other, guard the code with a flag:

#### Common Loop Scenarios

```python
class LoopPreventionController(Document):
    def safe_update_related(self):
        """Safely update related documents without loops"""
        
        # Method 1: Check if already updating
        if hasattr(self, '_updating_related'):
            return
        
        self._updating_related = True
        try:
            # Update related documents
            for child in self.get('items', []):
                if child.item_code:
                    # Update item statistics
                    self.update_item_stats(child.item_code)
        finally:
            delattr(self, '_updating_related')
    
    def safe_cross_validation(self):
        """Safe cross-document validation"""
        
        # Method 2: Use flag to prevent recursion
        if frappe.flags.in_cross_validation:
            return
        
        frappe.flags.in_cross_validation = True
        try:
            # Cross-validation logic
            self.validate_with_related_docs()
        finally:
            frappe.flags.in_cross_validation = False
    
    def safe_recursive_operation(self):
        """Safe recursive operations"""
        
        # Method 3: Track call stack
        if not hasattr(frappe.local, 'call_stack'):
            frappe.local.call_stack = []
        
        method_name = 'safe_recursive_operation'
        if method_name in frappe.local.call_stack:
            return
        
        frappe.local.call_stack.append(method_name)
        try:
            # Recursive operation
            self.process_related_data()
        finally:
            frappe.local.call_stack.remove(method_name)
```

### 5.5 Managing Document State

#### Understanding docstatus

`docstatus` is 0 (Draft), 1 (Submitted) or 2 (Cancelled) and only moves forward. Frappe enforces the transitions; your controller reacts to them in the matching hooks:

| Transition | How | Hooks that run | What the framework allows |
|------------|-----|----------------|---------------------------|
| 0 → 0 | `save()` | `validate`, `before_save`, `on_update` | Any field may change |
| 0 → 1 | `submit()` | `validate`, `before_submit`, `on_update`, `on_submit` | Only for submittable DocTypes |
| 1 → 1 | `save()` | `before_update_after_submit`, `on_update_after_submit` | Only fields with "Allow on Submit" may change; `validate` does **not** run |
| 1 → 2 | `cancel()` | `before_cancel`, `on_cancel` | No field changes |
| 2 → … | — | — | A cancelled document cannot be saved again. **Amend** copies it into a new draft with `amended_from` set |

```python
class DocumentStateController(Document):
    def validate(self):
        # Runs for drafts (save) and on the way to submitted (submit)
        if self.docstatus == 0:
            self.calculate_provisional_totals()

    def before_update_after_submit(self):
        # Extra rules on top of "Allow on Submit"
        if self.has_value_changed("status"):
            self.validate_status_change()

    def on_submit(self):
        self.create_accounting_entries()

    def on_cancel(self):
        self.reverse_accounting_entries()
```

Put state-specific work in the hook for that transition instead of branching on `self.docstatus` inside one large method.


### 5.6 `frappe.call()` and `run_doc_method`

`frappe.call()` is the bridge between JavaScript and Python DocType methods. When you call `frm.call('method_name')`, Frappe automatically:
1. Takes your current document data
2. Creates a Document object on the server via `frappe.get_doc()`
3. Executes your whitelisted method on that object
4. Returns the result

**The full flow:**
```
frm.call('calculate_total')
    ↓
HTTP POST to /api/method/run_doc_method
    ↓
run_doc_method() creates doc = frappe.get_doc(docs)
    ↓
doc.run_method('calculate_total')
    ↓
Your @frappe.whitelist() method executes
    ↓
Response returned to client
```

**Why Postman gives "Method not found":** Postman needs to use the `run_doc_method` endpoint with the complete document data structure, not just the method name.

**Server-side method:**
```python
class MyDocType(Document):
    @frappe.whitelist()
    def calculate_total(self, multiplier=1.0):
        """Called from client via frm.call()"""
        self.total = sum(item.amount for item in self.items) * multiplier
        return self.total
    
    @frappe.whitelist()
    def get_related_data(self, param=None):
        # self is the document — already loaded, no need to fetch.
        # get_list applies the caller's permissions; get_all would not.
        result = frappe.get_list("Related DocType",
            filters={"parent_ref": self.name},
            fields=["name", "value"]
        )
        return result
```

**Client-side call patterns:**
```javascript
// Pattern 1: frm.call (simplest — sends frm.doc automatically)
frm.call('calculate_total', { multiplier: 1.5 })
    .then(r => {
        frm.set_value('total', r.message);
    });

// Pattern 2: frappe.call with doc
frappe.call({
    doc: frm.doc,
    method: 'calculate_total',
    args: { multiplier: 1.5 },
    callback: r => {
        frm.set_value('total', r.message);
        frm.refresh_field('total');
    }
});

// Pattern 3: frappe.call with dt/dn (fetch from DB)
frappe.call({
    method: 'run_doc_method',
    args: {
        method: 'calculate_total',
        dt: 'My DocType',
        dn: frm.doc.name,
        args: { multiplier: 1.5 }
    }
});

// Pattern 4: module-level function (not a DocType method)
frappe.call({
    method: 'myapp.utils.currency.get_exchange_rate',
    args: { from_currency: 'USD', to_currency: 'EUR' },
    callback: r => console.log(r.message)
});
```

**Postman / REST API:**
```http
# Call a DocType instance method
POST /api/method/run_doc_method
{
    "method": "calculate_total",
    "dt": "Sales Invoice",
    "dn": "SINV-00001",
    "args": {"multiplier": 1.1}
}

# Call a module-level function
POST /api/method/myapp.utils.currency.get_exchange_rate
{
    "from_currency": "USD",
    "to_currency": "EUR"
}
```

### 5.7 Creating Related Documents

A common controller pattern: creating a new related document from an existing one (e.g., creating Asset Maintenance from Asset, creating User from Employee).

**The pattern:**
```
User clicks button → JS collects data → frappe.call() → Python creates doc → JS navigates to new doc
```

**Server-side (Python):**
```python
@frappe.whitelist()
def create_asset_maintenance(asset, item_code, item_name, asset_category, company):
    """Create Asset Maintenance from Asset"""
    doc = frappe.new_doc("Asset Maintenance")
    doc.update({
        "asset_name": asset,
        "company": company,
        "item_code": item_code,
        "item_name": item_name,
        "asset_category": asset_category,
    })
    return doc  # Return unsaved draft for user to review
```

**Client-side (JavaScript):**
```javascript
create_asset_maintenance: function(frm) {
    frappe.call({
        method: "erpnext.assets.doctype.asset.asset.create_asset_maintenance",
        args: {
            asset: frm.doc.name,
            item_code: frm.doc.item_code,
            item_name: frm.doc.item_name,
            asset_category: frm.doc.asset_category,
            company: frm.doc.company,
        },
        callback: function(r) {
            // Sync document to local model, then navigate
            var doc = frappe.model.sync(r.message)[0];
            frappe.set_route("Form", doc.doctype, doc.name);
        }
    });
}
```

**`frappe.model.sync()` explained:** Takes the server response dictionary and stores it in Frappe's client-side `locals` object, making it available for navigation and form loading without another server round-trip.

**More complex example — create and save immediately:**
```python
@frappe.whitelist()
def create_user_from_employee(employee, email=None):
    emp = frappe.get_doc("Employee", employee)
    emp.check_permission("write")  # get_doc() does not check permissions
    
    # Parse name
    parts = emp.employee_name.split(" ")
    first_name = parts[0]
    last_name = " ".join(parts[1:]) if len(parts) > 1 else ""
    
    user = frappe.new_doc("User")
    user.update({
        "email": email or emp.prefered_email,
        "first_name": first_name,
        "last_name": last_name,
        "enabled": 1,
        "gender": emp.gender,
    })
    user.insert()
    
    # Update employee with user link
    emp.user_id = user.name
    emp.save()
    
    return user.name  # Return name, not doc (caller reloads current form)
```

```javascript
// Client: reload current form instead of navigating
create_user: function(frm) {
    if (!frm.doc.prefered_email) {
        frappe.throw(__("Please enter Preferred Contact Email"));
    }
    frappe.call({
        method: "myapp.employee.create_user_from_employee",
        args: { employee: frm.doc.name },
        freeze: true,
        freeze_message: __("Creating User..."),
        callback: r => frm.reload_doc()
    });
}
```

**With child tables:**
```python
@frappe.whitelist()
def create_purchase_from_sales(sales_order):
    so = frappe.get_doc("Sales Order", sales_order)
    # get_doc() does not check permissions: without these lines any logged-in user
    # could read the items and prices of any order
    so.check_permission("read")
    frappe.has_permission("Purchase Order", "create", throw=True)

    po = frappe.new_doc("Purchase Order")
    po.supplier = "DEFAULT-SUPPLIER"
    po.transaction_date = frappe.utils.today()
    
    for item in so.items:
        po.append("items", {
            "item_code": item.item_code,
            "qty": item.qty,
            "rate": item.rate * 0.7,  # 30% margin
        })
    
    return po  # Return draft for review
```

**Best practices:**
- Always use `@frappe.whitelist()` — without it, the method is inaccessible from JS
- Return the document (not just the name) when you want to navigate to it
- Return just the name when you want to reload the current form
- Use `freeze: true` for operations that take time
- Validate on the client side for a fast response, and always again on the server
- Use `doc.update({...})` instead of setting fields one by one

### 5.8 Decorators in Frappe Controllers

#### What Are Decorators?

A decorator modifies or enhances a function/method without changing its source code.

```python
@decorator
def func():
    pass
# Equivalent to: func = decorator(func)
```

#### `@property` — Computed Attributes

Converts a method into a read-only attribute. Accessed like a field, computed dynamically.

```python
class AccountsController(Document):
    @property
    def company_currency(self):
        # A single leading underscore: a double one would be name-mangled
        # by Python to _AccountsController__company_currency
        if not hasattr(self, "_company_currency"):
            self._company_currency = get_company_currency(self.company)
        return self._company_currency

# Usage (no parentheses!)
print(doc.company_currency)  # Not doc.company_currency()
```

**When to use `@property`:**
- Computed values based on other fields
- Lazy loading of related data
- Semantic aliases for existing fields
- Boolean checks (`is_overdue`, `is_remote_file`)

**Real examples from Frappe/ERPNext:**

```python
# frappe/core/doctype/file/file.py
@property
def is_remote_file(self):
    if self.file_url:
        return self.file_url.startswith(URL_PREFIXES)
    return not self.content

# frappe/core/doctype/communication/communication.py
@property
def sender_mailid(self):
    return parse_addr(self.sender)[1] if self.sender else ""
```

#### `@cached_property` — Cached Computed Attributes

Like `@property` but caches the result after the first access. From `functools`.

```python
from functools import cached_property

class BaseDocument:
    @cached_property
    def meta(self):
        return frappe.get_meta(self.doctype)

    @cached_property
    def permitted_fieldnames(self) -> set[str]:
        return set(get_permitted_fields(doctype=self.doctype))
```

**`@property` vs `@cached_property`:**

| | `@property` | `@cached_property` |
|---|---|---|
| Computed | Every access | Only first access |
| Use for | Dynamic values | Expensive, stable values |
| Memory | No extra | Stores result |

#### `@frappe.whitelist()` — API Exposure

Makes a method callable from JavaScript or external APIs.

```python
class ServiceRequest(Document):          # a custom, submittable DocType
    @frappe.whitelist()
    def approve_request(self):
        self.check_permission("write")
        self.status = "Approved"
        self.save()
        return {"status": "success"}

# Module-level function
@frappe.whitelist()
def get_draft_orders(customer=None):
    filters = {"docstatus": 0}
    if customer:
        filters["customer"] = customer
    # get_list (not get_all) so the caller only sees orders they may read
    return frappe.get_list("Sales Order", filters=filters, fields=["name", "customer", "grand_total"])

# Allow guest access - return only data that is meant to be public
@frappe.whitelist(allow_guest=True)
def public_catalog():
    return frappe.get_all("Item", filters={"disabled": 0, "is_sales_item": 1}, fields=["name", "item_name"])

# Restrict HTTP method
@frappe.whitelist(methods=["POST"])
def create_order(data):
    pass
```

**Calling from JavaScript:**

```javascript
// Call doc method
frm.call({
    method: "approve_request",
    doc: frm.doc,
    callback: (r) => console.log(r.message)
});

// Call module function
frappe.call({
    method: "myapp.api.get_draft_orders",
    args: { customer: "CUST-001" },
    callback: (r) => console.log(r.message)
});
```

**Calling via Postman:**

```http
POST /api/method/run_doc_method
{ "method": "approve_request", "dt": "Service Request", "dn": "SR-0001" }

POST /api/method/myapp.api.get_draft_orders
{ "customer": "CUST-001" }
```

#### `@staticmethod` — Class-Scoped Utilities

No `self` or `cls`. Required for Virtual DocType methods.

```python
class APILog(Document):
    # Virtual DocType — these are required
    @staticmethod
    def get_list(args):
        return fetch_logs_from_api()

    @staticmethod
    def get_count(args):
        return len(fetch_logs_from_api())

    @staticmethod
    def get_stats(args):
        return {}
```

#### `@classmethod` — Factory Methods

Receives the class (`cls`) instead of the instance. Useful for alternative constructors.

```python
# erpnext's class, extended in your app and registered with override_doctype_class
class CustomSalesOrder(SalesOrder):
    @classmethod
    def create_from_quotation(cls, quotation_name):
        quotation = frappe.get_doc("Quotation", quotation_name)
        order = frappe.new_doc("Sales Order")
        order.update({
            "customer": quotation.party_name,   # Quotation stores its customer in party_name
        })
        for item in quotation.items:
            order.append("items", {"item_code": item.item_code, "qty": item.qty})
        return order
```

#### `Document.hook` — How `doc_events` Are Attached

You never write this decorator yourself. When Frappe calls a lifecycle method through `doc.run_method("validate")`, it wraps the controller's method with `Document.hook`, which calls your method first and then every handler that installed apps registered for that DocType and event:

```python
# In another app's hooks.py
doc_events = {
    "Sales Order": {
        "validate": "custom_app.validations.validate_sales_order"
    }
}
```

```python
# custom_app/validations.py
def validate_sales_order(doc, method=None):
    ...
```

Because the wrapping happens in `run_method`, calling `doc.validate()` directly runs only the controller method, without the `doc_events` handlers.

#### Custom Decorators

```python
# Permission check decorator
from functools import wraps

import frappe
from frappe import _

def require_permission(doctype, ptype="read"):
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            if not frappe.has_permission(doctype, ptype):
                frappe.throw(_("Not permitted"), frappe.PermissionError)
            return func(*args, **kwargs)
        return wrapper
    return decorator

@frappe.whitelist()
@require_permission("Task", "write")
def close_task(task_name):
    doc = frappe.get_doc("Task", task_name)
    doc.status = "Completed"
    doc.save()   # save() also checks permission on this particular document
```

#### Quick Reference

| Decorator | Purpose | Access |
|---|---|---|
| `@property` | Computed attribute, recalculated every time | `obj.attr` |
| `@cached_property` | Computed attribute, cached after first call | `obj.attr` |
| `@frappe.whitelist()` | Expose to HTTP API | `/api/method/...` |
| `@staticmethod` | Utility, no instance/class needed | `Class.method()` |
| `@classmethod` | Factory/class-level operations | `Class.method()` |
| `Document.hook` | Applied by Frappe in `run_method` so `doc_events` handlers run | — |

## 🛠️ Practical Exercises

Try each exercise yourself first, then compare with the [solutions](SOLUTIONS.md).

### Exercise 5.1: Complete Controller Implementation

**Starting state:** a custom submittable DocType "Tracked Asset" (fields as in `projects/asset_management/`) with an empty controller class.

Implement `validate` (purchase date not in the future, non-negative amount), compute `current_value`, and block deletion of assets whose status is "In Use".

**Done when:** saving with a future purchase date shows your error, `current_value` is filled after save, deleting an "In Use" asset is refused, and a `print()` in each hook shows the order from section 5.1 in the `bench start` output. Compare with `controller_examples/asset_controller.py`.

### Exercise 5.2: Loop Prevention

**Starting state:** the controller from Exercise 5.1 with an `on_update` that calls `self.save()` (it fails with a recursion error).

Fix it so that a "last checked on" field is written after every save without re-running the lifecycle.

**Done when:** saving succeeds, the field is updated in the database, and `validate` runs exactly once per save.

### Exercise 5.3: State Management

**Starting state:** the same DocType, submittable, with a `notes` field marked "Allow on Submit".

Create a follow-up document in `on_submit`, undo it in `on_cancel`, and reject changes to `notes` after submit unless the user has the "Asset Manager" role.

**Done when:** submit creates the follow-up, cancel removes or cancels it, and a user without the role gets your error when editing `notes` on a submitted document. Compare with `controller_examples/production_plan_controller.py`, which creates and cancels Work Orders the same way.

## 🚀 Best Practices

### Controller Design

- **Keep methods focused** on single responsibilities
- **Use descriptive method names** for clarity
- **Handle errors gracefully** with meaningful messages
- **Document complex logic** with comments

### Performance Optimization

- **Minimize database queries** in loops
- **Use caching** for frequently accessed data
- **Batch operations** when possible
- **Profile performance** of critical methods

### Error Handling

- **Validate early** to fail fast
- **Provide clear error messages** to users
- **Log errors** for debugging
- **Handle edge cases** gracefully

## 📖 Further Reading

- [Document API Reference](https://docs.frappe.io/framework/user/en/api/document)
- [Controllers](https://docs.frappe.io/framework/user/en/basics/doctypes/controllers)
- [Database API](https://docs.frappe.io/framework/user/en/api/database)

## 🎯 Chapter Summary

Mastering controllers is essential for robust Frappe applications:

- **Lifecycle hooks** provide complete control over document behavior
- **Data access methods** offer flexibility with performance considerations
- **Loop prevention** ensures system stability
- **State management** controls document workflows
- **Performance optimization** maintains application responsiveness

---

**Next Chapter**: Mastering the Frappe ORM for efficient database operations.
