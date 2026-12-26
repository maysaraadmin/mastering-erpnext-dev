# Chapter 23: Exercise Solutions

Try each [exercise](README.md) first. The app is called `myapp` here.

## Exercise 23.1: Your First Bundle

```javascript
// myapp/public/js/format_helpers.js
export function short_id(name) {
    return name.split("-").pop();
}
```

```javascript
// myapp/public/js/banner.js: runs when it is loaded, exports nothing
console.log("myapp loaded");
```

```javascript
// myapp/public/js/myapp.bundle.js
import "./banner";
import { short_id } from "./format_helpers";

frappe.provide("myapp.utils");
Object.assign(myapp.utils, { short_id });
```

```python
# hooks.py
app_include_js = ["myapp.bundle.js"]
```

```bash
bench build --app myapp
bench --site <site> clear-cache
```

Remove the two old `/assets/...` entries from `app_include_js`, or the code runs twice. The network tab now shows one file, such as `/assets/myapp/dist/js/myapp.bundle.X4K2PQ7A.js`.

Call the function from a form script:

```javascript
frappe.ui.form.on("ToDo", {
    refresh(frm) {
        console.log(myapp.utils.short_id(frm.doc.name));
    },
});
```

If you see `myapp.utils.short_id is not a function`, the export was never attached to `window`. Importing a file only runs it; `Object.assign` is what makes the function reachable from outside the bundle.

For the last criterion, run `bench watch` (or `bench start`, which includes it), save a source file, wait for the rebuild message and refresh the page.

## Exercise 23.2: Load on Demand

```bash
cd apps/myapp && yarn add chart.js
```

```javascript
// myapp/public/js/charts.bundle.js
import Chart from "chart.js/auto";

frappe.provide("myapp.charts");

myapp.charts.show = function (title, labels, values) {
    const dialog = new frappe.ui.Dialog({ title });
    const canvas = document.createElement("canvas");
    dialog.body.appendChild(canvas);
    dialog.show();
    new Chart(canvas, { type: "bar", data: { labels, datasets: [{ label: title, data: values }] } });
};
```

Remove `charts.bundle.js` from `app_include_js`, run `bench build --app myapp`, and load the file when the button is clicked:

```javascript
frappe.ui.form.on("Sales Order", {
    refresh(frm) {
        frm.add_custom_button(__("Show Chart"), () => {
            frappe.require("charts.bundle.js", () => {
                const items = frm.doc.items;
                myapp.charts.show(
                    __("Amount per Item"),
                    items.map((d) => d.item_code),
                    items.map((d) => d.amount)
                );
            });
        });
    },
});
```

`frappe.require` finds the hashed file name and remembers which files it has loaded, so the second click makes no request.

ERPNext already includes `frappe.Chart` (frappe-charts). For a simple bar chart you need no library at all. The exercise uses one only because it needs something large to load.

## Exercise 23.3: Explain a Stale Asset

1. **What does the server announce?**

```bash
grep myapp.bundle.js sites/assets/assets.json
ls -l sites/assets/myapp/dist/js/
```

2. **What does the browser load?** Look for `myapp.bundle` in the network tab and compare the hash.

| `assets.json` | Browser | Cause | Fix |
|---|---|---|---|
| Old hash | Old hash | Nobody ran the build after deploying | `bench build --app myapp --production` |
| New hash | Old hash | The page was rendered with an old cached manifest | `bench --site <site> clear-cache`, then `bench restart` |
| New hash | New hash, old behaviour | The fix is not in the bundle: it was not deployed, or no file imports it | `git -C apps/myapp log -1`, then check the `import` lines |

The hash comes from the content of the file. This is why browsers may keep a bundle for a long time: changed content always has a new address. It also means that asking users to clear their browser cache does not help here. The page itself names the wrong file.
