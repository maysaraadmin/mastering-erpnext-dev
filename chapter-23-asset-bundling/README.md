# Chapter 23: JavaScript Asset Bundling

## What is Bundling?

Bundling takes multiple JavaScript files and combines them into a single file that the browser loads. Instead of 20 separate HTTP requests, you make one.

**The old way (problematic):**
```html
<script src="jquery.js"></script>
<script src="bootstrap.js"></script>
<script src="my-app.js"></script>
<script src="utils.js"></script>
```

Problems: multiple HTTP requests, manual load ordering, hard dependency management.

**The bundled way:**
```html
<script src="app.bundle.js"></script>
```

---

## Why Frappe Uses esbuild

Frappe v14 and v15 use **esbuild** — a JavaScript bundler written in Go. It's 10-100x faster than Webpack. (v13 and earlier listed files in a `build.json`; everything in this chapter is the v14+ system.)

Frappe also uses its own PostCSS plugin (`@frappe/esbuild-plugin-postcss2`) for CSS processing. PostCSS automatically adds browser prefixes, minifies CSS, and handles modern CSS features.

---

## How Frappe's Bundle System Works

### The `.bundle.js` file is NOT a bundle — it's an entry point

A `.bundle.js` file is:
- An **entry point** (a "shopping list" of imports)
- A **build instruction** for esbuild
- A **source file** that gets processed

It is NOT the final output.

### Build pipeline

```
Source .bundle.js files
        ↓
   esbuild reads file
        ↓
  Follows all imports
        ↓
  Combines all files
        ↓
Creates app.bundle.ABC123.js (with hash)
        ↓
  Updates assets.json
```

### The `assets.json` manifest

`assets.json` is a **manifest file** — a map that tells the system where to find the right assets. It maps logical names to hashed filenames:

```json
{
  "erpnext.bundle.js": "/assets/erpnext/dist/js/erpnext.bundle.ABC123.js"
}
```

At runtime, Frappe looks up `assets.json` to resolve the actual file path.

---

## Step-by-Step: Creating a Bundle

### 1. Create your source files

Source files are ordinary ES modules. Export what other files need:

```javascript
// your_app/public/js/utils/helpers.js
export function formatCurrency(amount, currency = "USD") {
    return new Intl.NumberFormat("en-US", {
        style: "currency",
        currency,
    }).format(amount);
}

export function debounce(func, wait) {
    let timeout;
    return function (...args) {
        clearTimeout(timeout);
        timeout = setTimeout(() => func(...args), wait);
    };
}
```

A file can also just run code when it is loaded. Frappe triggers a `form-refresh` event on `document` every time any form refreshes, which is the supported way to react to all forms (there is no `frappe.ui.form.on("*", ...)` wildcard):

```javascript
// your_app/public/js/form_tweaks.js
$(document).on("form-refresh", (e, frm) => {
    if (frm.doc.docstatus === 2) {
        frm.dashboard.set_headline_alert(__("This document is cancelled"), "red");
    }
});
```

### 2. Create the bundle entry point

```javascript
// your_app/public/js/your_app.bundle.js
// The entry point: it lists what goes into the bundle.

// Side-effect import: the file's code runs, nothing is imported by name
import "./form_tweaks";

// Named import: needed if you want to use the exports
import { formatCurrency, debounce } from "./utils/helpers";

// A bundle has its own scope. To make helpers callable from DocType scripts
// and other bundles, attach them to a namespace on window.
frappe.provide("your_app.utils");
Object.assign(your_app.utils, { formatCurrency, debounce });
```

`import "./utils/helpers"` on its own would bundle the file but leave `formatCurrency` and `debounce` unreachable from outside — exports only exist for files that import them by name.

### 3. Register in hooks.py

```python
# your_app/hooks.py
app_include_js = [
    "your_app.bundle.js"
]
```

### 4. Build assets

```bash
bench build --app your_app
bench --site yoursite clear-cache
```

Any file under `public/` named `*.bundle.js`, `*.bundle.css` or `*.bundle.scss` is built; `hooks.py` only decides which bundles are loaded on every page.

---

## Development vs Production

Bundles are **always** built by esbuild — Frappe never serves the files under `public/js/` in place of a bundle. What differs is who triggers the build.

### Development

`bench start` runs `bench watch` (the `watch:` line of the Procfile). It keeps esbuild running and rebuilds a bundle whenever one of its source files is saved.

- Edit a `.js` file → save → wait for the rebuild line in the terminal → refresh the browser
- If you run the web server without `bench watch`, your changes do not appear until you run `bench build`

### Production

There is no watcher. After deploying new code:

```bash
bench build --app your_app --production   # minified
bench restart
```

Until you build, browsers keep getting the old bundle.

> **The one exception** is the form script that lives next to a DocType (`doctype/sales_order/sales_order.js`) and files registered through `doctype_js`. These are not bundles; Frappe sends them with the form's metadata, so `bench --site yoursite clear-cache` and a reload is enough.

---

## Advanced Patterns

### Multiple bundles

```python
# hooks.py
app_include_js = [
    "core.bundle.js",      # Core functionality — changes rarely
    "ui.bundle.js",        # UI components
]
```

Every bundle listed in `app_include_js` is loaded on **every** desk page. Splitting gives better browser caching (an unchanged bundle keeps its hash), but it does not reduce what is downloaded.

### Loading a bundle on demand

To keep heavy code off pages that do not need it, leave the bundle out of `hooks.py` and load it when it is first needed:

```javascript
// your_app/public/js/reports.bundle.js is built but not in app_include_js
frappe.ui.form.on("Sales Order", {
    refresh(frm) {
        frm.add_custom_button(__("Show Chart"), () => {
            frappe.require("reports.bundle.js", () => your_app.reports.show_chart(frm));
        });
    },
});
```

### CSS bundling

```scss
/* your_app/public/css/your_app.bundle.scss */
@import "./variables";
@import "./components/forms";
@import "./components/tables";
```

```python
# hooks.py
app_include_css = [
    "your_app.bundle.css"
]
```

### HTML template import

```javascript
// your_app.bundle.js
import "./templates/item_card.html";
```

```html
<!-- your_app/public/js/templates/item_card.html -->
<div class="item-card">
    <h4>{{ frappe.utils.escape_html(item_name) }}</h4>
    <p>{{ frappe.utils.escape_html(description) }}</p>
</div>
```

The build registers the file as `frappe.templates["item_card"]`. Render it with:

```javascript
const html = frappe.render_template("item_card", { item_name: "Widget", description: "A widget" });
$(container).html(html);
```

These templates look like Jinja but are JavaScript, and `{{ }}` inserts the value as raw HTML. Escape everything a user can type, as above.

### npm packages

```bash
cd apps/your_app
yarn add date-fns
```

```javascript
// any file that is part of a bundle
import { format } from "date-fns";

const formatted = format(new Date(), "yyyy-MM-dd");
```

---

## ERPNext Bundle Example

```javascript
// apps/erpnext/erpnext/public/js/erpnext.bundle.js
import "./conf";
import "./utils";
import "./queries";
import "./sms_manager";
import "./utils/party";
import "./controllers/stock_controller";
// ... more imports
```

```python
# apps/erpnext/erpnext/hooks.py
app_include_js = "erpnext.bundle.js"
```

What happens during build:
1. esbuild reads `erpnext.bundle.js`
2. Follows all `import` statements
3. Combines all imported files
4. Creates `erpnext.bundle.ABC123.js`
5. Updates `assets.json`

---

## Common Q&A

**Q: Do I need to understand esbuild?**
No. Frappe handles all esbuild configuration. You just create `.bundle.js` files.

**Q: Can I use npm packages?**
Yes. Install with `yarn add package-name` in your app directory, then import in your bundle.

**Q: What's a manifest file?**
A configuration file that lists references to other files. `assets.json` is Frappe's manifest — it maps bundle names to actual compiled file paths with version hashes.

**Q: Is a manifest the same as a bundle?**
No. Manifest = index pointing to files (`assets.json`). Bundle = the actual compiled code.

**Q: How do I debug bundled code?**
Frappe generates source maps. Open browser dev tools and you'll see your original source files, not the bundled version.

**Q: My change does not show up. What do I check?**
In order: is `bench watch` running (development) or did you run `bench build` (production)? Did the build print an error? Then `bench --site yoursite clear-cache`, and hard-refresh the browser. To rebuild from scratch: `bench build --app your_app --force`.

---

## Exercises

Try each exercise yourself first, then compare with the [solutions](SOLUTIONS.md).

**Exercise 23.1 — Your first bundle.**
Starting state: an app with two plain script files in `public/js/` listed individually in `app_include_js` by `/assets/...` path.
Acceptance criteria:
- `hooks.py` lists a single `*.bundle.js` name and the page loads one hashed file from `/assets/your_app/dist/js/`.
- A function defined in one source file is called successfully from a DocType form script.
- With `bench watch` running, editing a source file and refreshing shows the change without running `bench build`.

**Exercise 23.2 — Load on demand.**
Starting state: a bundle of about 200 KB (include any charting library from npm) listed in `app_include_js`.
Acceptance criteria:
- The network tab shows the bundle is no longer requested when opening the desk home page.
- It is requested the first time a specific button is clicked, and the feature works.
- Clicking the button a second time does not download it again.

**Exercise 23.3 — Explain a stale asset.**
Starting state: a production-mode bench where a deployed JavaScript fix is not visible to users.
Acceptance criteria:
- You can state, from `sites/assets/assets.json` and the browser's network tab, which file is being served and why.
- After your fix, the page requests a file with a different hash and the change is visible.

---

**Next Chapter**: Monkey Patching — changing core behaviour when no hook exists.
