# Chapter 24: Monkey Patching — Override Core Without Touching It

## What is Monkey Patching?

**Monkey patching** = change a core method, function, or class at runtime **without editing the core source files**.

In Python, functions and methods are ordinary objects that can be reassigned:

```python
# Original function in some_module.py
def original_function():
    return "original behavior"

# Your replacement
def enhanced_function():
    return "enhanced behavior"

# Monkey patch — replace the original
import some_module
some_module.original_function = enhanced_function
```

It is powerful and it is the **last resort**. Every patch is a private fork of someone else's code that breaks silently when that code changes.

---

## When to Use Monkey Patching

### Reasonable use cases
- **Bug fixes** — a defect in Frappe or a third-party app that you cannot wait for upstream to fix
- **Temporary workarounds** — with a ticket to remove them
- **Instrumentation** — adding logging or timing around a function that has no hook

### Do not use it for
- **Document behaviour** — use `doc_events` or `override_doctype_class`
- **API behaviour** — use `override_whitelisted_methods`
- **Fields and form layout** — use Custom Fields and Property Setters (Chapter 29)
- **UI changes** — use Client Scripts or your own bundle (Chapters 23 and 30)
- **Security controls** — see "Security Is Not a Monkey-Patch Job" below

---

## Prefer Frappe's Override Mechanisms

Before patching, check whether Frappe already has an extension point for what you need.

### Document events — add behaviour

```python
# hooks.py
doc_events = {
    "User": {
        "before_save": "custom_app.overrides.user_overrides.before_save",
        "after_insert": "custom_app.overrides.user_overrides.after_insert"
    },
    "*": {
        "on_update": "custom_app.overrides.global_overrides.on_update"
    }
}
```

### Whitelisted method override — replace an API endpoint

```python
# hooks.py
override_whitelisted_methods = {
    "frappe.desk.doctype.event.event.get_events": "custom_app.overrides.event_overrides.get_events"
}
```

### DocType class override — replace a controller

```python
# hooks.py
override_doctype_class = {
    "User": "custom_app.overrides.user_overrides.CustomUser"
}
```

```python
# custom_app/overrides/user_overrides.py
import frappe
from frappe import _
from frappe.core.doctype.user.user import User

class CustomUser(User):
    def validate(self):
        super().validate()  # Always call super() so core validation still runs
        if self.email and not self.email.endswith("@company.com"):
            frappe.throw(_("Only company email addresses are allowed."))
```

Only one app's class wins for a given DocType: if two installed apps override the same DocType, the one loaded last replaces the other. Use `doc_events` when you only need to add behaviour.

### Boot hooks — add data to `frappe.boot`

`boot_session` and `extend_bootinfo` are both valid hooks. Each registered function receives the `bootinfo` dict that is sent to the browser when the desk loads:

```python
# hooks.py
extend_bootinfo = "custom_app.boot.extend_bootinfo"
```

```python
# custom_app/boot.py
def extend_bootinfo(bootinfo):
    bootinfo.my_custom_config = {"feature_enabled": True}
```

These hooks are for **data**. They run each time a desk page is loaded, in whichever web process served that request, so they are the wrong place to apply a monkey patch.

---

## How a Python Patch Actually Behaves

Three facts decide whether a patch works. Most broken patches ignore at least one.

**1. A patch lives in one process.**
Assigning `module.function = replacement` changes memory in the current Python process only. A bench runs several: each Gunicorn web worker, each background worker, the scheduler, and every `bench` command. A patch applied in one of them does not exist in the others, and it is gone when the process exits. Applying a patch from `after_install`, from a `bench execute` call, or from a request handler therefore does not patch the site.

**2. A patch changes one name, not every reference.**

```python
import frappe.utils
frappe.utils.get_url = my_get_url
```

Code that calls `frappe.utils.get_url(...)` now gets your version. Code that did `from frappe.utils import get_url` **before** your patch ran holds its own reference to the original and is unaffected. Much of Frappe and ERPNext imports names this way, so check how your target is actually called.

**3. A patch is process-wide, not site-wide.**
All sites on a bench share the same worker processes. Once your app's code is imported, its patches affect every site served by that process — including sites where your app is not installed — unless the patched function checks for that itself.

---

## Where and How to Apply a Patch

Frappe has no "process started" hook. The reliable place is import time of your own package: every process that runs any of your app's code imports `custom_app/__init__.py` first.

```python
# custom_app/__init__.py
__version__ = "0.0.1"

from custom_app.monkey import apply_patches

apply_patches()
```

Write the patching code so it can run any number of times and so the original stays reachable:

```python
# custom_app/monkey.py
import functools


def patch(owner, name, make_wrapper):
    """Replace owner.<name> with make_wrapper(original), at most once per process."""
    current = getattr(owner, name)
    if getattr(current, "_patched_by", None) == "custom_app":
        return  # already patched — wrapping again would stack wrappers or recurse
    wrapper = functools.wraps(current)(make_wrapper(current))
    wrapper._patched_by = "custom_app"
    wrapper._original = current
    setattr(owner, name, wrapper)


def apply_patches():
    # Import targets inside the function: importing the package must stay cheap
    # and must not fail when a target app is missing.
    try:
        import third_party_app.utils as target
    except ImportError:
        return  # third-party app is not on this bench

    patch(target, "buggy_function", _fix_buggy_function)


def _fix_buggy_function(original):
    """
    Wraps third_party_app.utils.buggy_function.

    Why: upstream raises TypeError when the first argument is None (issue link here).
    Remove when: third_party_app >= x.y, which contains the fix.
    """
    import frappe

    def wrapper(*args, **kwargs):
        # The patch is process-wide; behave normally for sites without our app
        if "custom_app" not in frappe.get_installed_apps():
            return original(*args, **kwargs)
        if not args or args[0] is None:
            return None
        return original(*args, **kwargs)

    return wrapper
```

Why each part is there:

- **The `_patched_by` guard** makes the patch idempotent. The common alternative — `module._original_f = module.f; module.f = wrapper` with no guard — stores the wrapper as the "original" the second time it runs, and the wrapper then calls itself until Python raises `RecursionError`.
- **The wrapper calls the original** instead of copying its body, so upstream changes inside the function still apply.
- **The docstring** records why the patch exists and when to delete it.
- **Nothing restores the original on uninstall.** When the app is removed its code is no longer imported, and the patch disappears at the next restart.

### Wrapping a method

The same helper works for methods; the wrapper receives `self` as its first argument:

```python
def _log_slow_calls(original):
    import time
    import frappe

    def wrapper(self, *args, **kwargs):
        start = time.monotonic()
        try:
            return original(self, *args, **kwargs)
        finally:
            elapsed = time.monotonic() - start
            if elapsed > 1:
                frappe.logger("custom_app").warning(f"{type(self).__name__} call took {elapsed:.2f}s")

    return wrapper

# in apply_patches():
#   from third_party_app.services import Importer
#   patch(Importer, "run", _log_slow_calls)
```

For a DocType controller, use `override_doctype_class` instead of patching the class.

### The limit you cannot code around

A process only applies the patch when it first imports your package. Frappe caches the merged hooks in Redis, so a freshly started worker can begin serving requests without having imported your app yet; until something does import it, the original function runs. A monkey patch therefore gives you "usually", not "always". If the behaviour must hold from the first request, it needs a real hook or an upstream change.

---

## Temporary Patches in Tests

For tests, use the standard library. It restores the original automatically, even when the test fails:

```python
from unittest.mock import patch

import frappe.utils

def test_handles_missing_site_url():
    with patch.object(frappe.utils, "get_url", return_value="https://example.test"):
        assert build_link("/app/item") == "https://example.test/app/item"
```

---

## Security Is Not a Monkey-Patch Job

Do not replace `frappe.auth` functions or `frappe.handler.handle` to add rate limiting, login throttling or IP filtering. Given the limits above, such a patch can be absent in some processes, and it breaks without warning when Frappe changes the function. Frappe ships these controls:

| Need | Built-in |
|------|----------|
| Rate-limit an endpoint | `@rate_limit(limit=5, seconds=60)` from `frappe.rate_limiter` (Chapter 26) |
| Lock out repeated failed logins | System Settings → "Allow Consecutive Login Attempts" and "Allow Login After Fail" |
| Restrict a user to IP addresses | User → "Restrict IP" |
| Custom request authentication | `auth_hooks` in `hooks.py` (Chapter 18) |
| Run a check on every request | `before_request` in `hooks.py` (Chapter 18) |

---

## Best Practices

1. **Exhaust the hooks first** — `doc_events`, `override_doctype_class`, `override_whitelisted_methods`
2. **Apply at import time of your package**, never from install hooks, boot hooks or request handlers
3. **Make every patch idempotent** and keep a reference to the original
4. **Wrap, don't copy** — call the original from your wrapper
5. **Check how the target is imported** — `from x import f` call sites are not affected
6. **Guard per site** on multi-site benches
7. **Document why and until when** in the wrapper's docstring
8. **Re-test every patch after each Frappe/ERPNext upgrade** — a renamed or re-signatured target fails at runtime, not at install

---

## Troubleshooting

### The patch has no effect
- The calling code imported the function by name before your patch ran (fact 2). Patch the name in the module that *uses* it, or find another approach.
- The process has not imported your app yet (see "The limit you cannot code around").
- You applied it somewhere that runs in a different process (fact 1).

### `RecursionError` after a while
The patch is applied more than once without a guard and the "original" it saved is its own wrapper. Use the `patch()` helper above.

### Circular import when the app loads
Import the target module inside `apply_patches()`, not at the top of the file.

### Two apps patch the same function
With the helper above both wrappers apply, each around the previous one, in the order the apps are imported. If they must not both run, the two apps need to agree on one owner — this cannot be detected reliably at runtime.

---

## Summary

Monkey patching changes behaviour for which Frappe offers no hook, at a price: the patch is per process, only affects call sites that look the name up at call time, applies to every site on the bench, and breaks silently on upgrade. Use Frappe's override hooks whenever they fit. When you must patch, do it at import time of your package, idempotently, by wrapping the original, and write down when the patch can be deleted.

JavaScript can be patched the same way (replacing a class or function on the `frappe` namespace from your bundle); Chapter 30 shows two examples.

---

## Exercises

Try each exercise yourself first, then compare with the [solutions](SOLUTIONS.md).

**Exercise 24.1 — Find the hook.**
Starting state: three requirements — (a) block saving a Customer without a tax ID, (b) change what a standard whitelisted method returns, (c) add a method to the Sales Invoice controller that a print format can call.
Acceptance criteria:
- Each requirement is implemented with a hook, with no assignment to any attribute of a Frappe or ERPNext module or class.
- You can name, for each, which hook you used and why a monkey patch would have been worse.

**Exercise 24.2 — Make a patch idempotent.**
Starting state: an `apply_patches()` that does `mod._original_f = mod.f; mod.f = wrapper` and is called from two places.
Acceptance criteria:
- Calling `apply_patches()` ten times in one process leaves exactly one wrapper around the original.
- Calling the patched function does not raise `RecursionError`.
- A test proves both points.

**Exercise 24.3 — Show the import-binding problem.**
Starting state: module A defines `f`; module B does `from A import f` and calls it; module C calls `A.f()`.
Acceptance criteria:
- After patching `A.f`, a test shows C gets the new behaviour and B still gets the old one.
- You change the patch (not B or C) so that both get the new behaviour, and explain in one sentence why that works.

---

**Next Chapter**: Advanced Bench — commands, architecture, and process management.
