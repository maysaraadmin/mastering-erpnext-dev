# Common Pitfalls & Troubleshooting Guide

## 🚨 Common Pitfalls for ERPNext Developers

### 1. Cache API Differences Between v14 and v15

**Problem**: Using the v15-only attribute form of the cache API in an app that must also run on v14

**Symptoms**: Code written on v15 fails on a v14 bench the first time it touches the cache

**Explanation**: On v14 the cache is reached by calling `frappe.cache()`. v15 added the attribute form `frappe.cache`, and kept the call form for backward compatibility.

**Solution**:
```python
# Works on v14 and v15
value = frappe.cache().get_value(key, expires=True)  # expires=True: the key has an expiry
frappe.cache().set_value(key, value, expires_in_sec=3600)

# v15+ only
value = frappe.cache.get_value(key, expires=True)
```

Use `get_value` / `set_value` rather than the raw Redis methods: they add the site prefix to the key and serialise the value for you.

**Prevention**: If your app supports v14, use the call form everywhere

---

### 2. N+1 Query Problem

**Problem**: Making database queries inside loops

**Symptoms**: Slow page loads, high database load

**Bad Code**:
```python
# DON'T DO THIS - N+1 queries
for item in sales_order.items:
    item_name = frappe.db.get_value('Item', item.item_code, 'item_name')
```

**Good Code**:
```python
# DO THIS - Single query
item_codes = [item.item_code for item in sales_order.items]
item_names = frappe.db.get_all('Item', 
    filters={'name': ['in', item_codes]}, 
    fields=['name', 'item_name'])
name_lookup = {item.name: item.item_name for item in item_names}

for item in sales_order.items:
    item.item_name = name_lookup.get(item.item_code)
```

---

### 3. Infinite Loop in Hooks

**Problem**: Hook methods triggering each other recursively

**Symptoms**: Maximum recursion depth exceeded, system hangs

**Bad Code**:
```python
# DON'T DO THIS - Can cause infinite loops
def on_update(self):
    self.update_related_document()

def update_related_document(self):
    # This triggers on_update again!
    related_doc.save()
```

**Good Code**:
```python
# DO THIS - Prevent recursion
def on_update(self):
    if frappe.flags.updating_related:
        return

    frappe.flags.updating_related = True
    try:
        self.update_related_document()
    finally:
        frappe.flags.updating_related = False
```

`frappe.flags` returns `None` for a flag that was never set, so test the flag's value. `hasattr(frappe.flags, ...)` is always true and must not be used for this.

---

### 4. Manual Commits Inside Business Logic

**Problem**: Calling `frappe.db.commit()` in the middle of a request, or catching an exception and carrying on

**Symptoms**: Half-finished changes stay in the database after an error

**Explanation**: Frappe wraps every web request and every background job in one transaction. It commits when the request finishes and rolls everything back if an exception escapes. You get all-or-nothing behaviour by doing nothing.

**Bad Code**:
```python
# DON'T DO THIS - the commit makes doc1 permanent even if doc2 fails
def create_order_with_shipment(order_data, shipment_data):
    doc1 = frappe.get_doc(order_data)
    doc1.insert()
    frappe.db.commit()

    doc2 = frappe.get_doc(shipment_data)
    doc2.insert()
```

**Good Code**:
```python
# DO THIS - no commit; if the second insert raises, both are rolled back
def create_order_with_shipment(order_data, shipment_data):
    doc1 = frappe.get_doc(order_data)
    doc1.insert()

    doc2 = frappe.get_doc(shipment_data)
    doc2.insert()
```

If one step is allowed to fail without cancelling the rest, isolate it with a savepoint:

```python
frappe.db.savepoint("optional_step")
try:
    send_to_partner(doc1)
except Exception:
    frappe.db.rollback(save_point="optional_step")
    frappe.log_error(title="Partner sync failed")
```

Explicit commits belong only in long-running scripts and batch jobs that process many independent records.

---

### 5. Client Script Timing Issues

**Problem**: Setting values unconditionally in `refresh`

**Symptoms**: Saved values are overwritten, and every form shows "Not Saved" as soon as it is opened

**Bad Code**:
```javascript
// DON'T DO THIS - refresh runs after every load and every save
frappe.ui.form.on('Sales Order', {
    refresh: function(frm) {
        frm.set_value('customer', 'CUST-001');
    }
});
```

**Good Code**:
```javascript
// DO THIS - Set defaults once, and only on new documents
frappe.ui.form.on('Sales Order', {
    onload: function(frm) {
        if (frm.is_new() && !frm.doc.customer) {
            frm.set_value('customer', 'CUST-001');
        }
    }
});
```

---

### 6. Permission Bypass in Custom APIs

**Problem**: Not checking permissions in whitelisted methods

**Symptoms**: Security vulnerability, unauthorized access

**Bad Code**:
```python
# DON'T DO THIS - No permission check
@frappe.whitelist()
def get_sensitive_data():
    return frappe.db.get_all('Sensitive DocType', fields=['*'])
```

**Good Code**:
```python
# DO THIS - frappe.get_list applies the caller's permissions to every row
@frappe.whitelist()
def get_sensitive_data():
    return frappe.get_list('Sensitive DocType', fields=['name', 'title', 'status'])
```

`frappe.get_all` and `frappe.db.get_all` ignore permissions. Checking `frappe.has_permission('Sensitive DocType', 'read')` and then calling `get_all` is still a leak: the check passes for a user who may read only some records, and `get_all` returns all of them. See `SECURITY_GUIDE.md`.

---

### 7. Loading Everything Into Memory

**Problem**: Reading a whole large table at once in a background job

**Symptoms**: Worker memory grows until the job is killed

**Bad Code**:
```python
# DON'T DO THIS - every row is held in memory at once
def process_large_dataset():
    all_data = frappe.get_all('Large Table', fields=['*'])
    for row in all_data:
        process_row(row)
```

**Good Code**:
```python
# DO THIS - process in batches, in a background job
def process_large_dataset():
    batch_size = 1000
    start = 0

    while True:
        batch = frappe.get_all(
            'Large Table',
            fields=['name', 'status'],
            order_by='name',
            limit_start=start,
            limit_page_length=batch_size,
        )
        if not batch:
            break

        for row in batch:
            process_row(row)

        frappe.db.commit()  # batch job: keep each transaction small
        start += batch_size
```

Start it with `frappe.enqueue(process_large_dataset, queue='long')`. Do not expose a job like this as a whitelisted method that runs inside the web request.

---

### 8. SQL Injection Vulnerabilities

**Problem**: Direct string interpolation in queries

**Symptoms**: Security vulnerability, data theft

**Bad Code**:
```python
# DON'T DO THIS - SQL injection risk
def get_user_data(user_email):
    query = f"SELECT * FROM `tabUser` WHERE email = '{user_email}'"
    return frappe.db.sql(query, as_dict=True)
```

**Good Code**:
```python
# DO THIS - Use parameterized queries
def get_user_data(user_email):
    query = "SELECT * FROM `tabUser` WHERE email = %s"
    return frappe.db.sql(query, (user_email,), as_dict=True)
```

---

## 🔧 Troubleshooting Checklist

### Performance Issues

- [ ] Check for N+1 queries
- [ ] Review cache usage
- [ ] Analyze slow queries in logs
- [ ] Check background job queue

### Data Integrity Issues

- [ ] Verify transaction boundaries
- [ ] Check validation logic
- [ ] Review hook dependencies
- [ ] Test rollback scenarios

### Security Issues

- [ ] Review permission checks
- [ ] Check for SQL injection
- [ ] Validate input sanitization
- [ ] Audit API access controls

### Memory Issues

- [ ] Monitor memory usage
- [ ] Check for circular references
- [ ] Review cleanup in finally blocks
- [ ] Test with large datasets

## 🚀 Prevention Strategies

1. **Code Review Guidelines**
   - Always check for version compatibility
   - Look for database queries in loops
   - Verify permission checks in APIs
   - Review transaction boundaries

2. **Testing Strategies**
   - Test with different Frappe versions
   - Include performance tests
   - Test error scenarios
   - Verify rollback behavior

3. **Monitoring Setup**
   - Monitor database query performance
   - Track memory usage
   - Log slow operations
   - Set up alerts for errors

## 📚 Additional Resources

- [Frappe Framework Documentation](https://docs.frappe.io/framework)
- [ERPNext Community Forum](https://discuss.frappe.io)
