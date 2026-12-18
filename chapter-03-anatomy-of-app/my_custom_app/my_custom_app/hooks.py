"""
My Custom App - Hooks Configuration
Chapter 3: Anatomy of an App

Every name in this file is a hook that Frappe v14/v15 actually reads.
Frappe ignores names it does not know, so a misspelt hook fails silently:
check new hooks against the commented template that `bench new-app` generates.

The dotted paths point at modules you would write yourself
(my_custom_app/tasks.py, my_custom_app/permissions.py, ...).

hooks.py is imported before a site/database is available. Keep it to plain
assignments: no frappe.db calls and no frappe.get_installed_apps() here.
"""

app_name = "my_custom_app"
app_title = "My Custom App"
app_publisher = "Mastering ERPNext Development"
app_description = "Example application demonstrating Frappe app structure"
app_email = "contact@example.com"
app_license = "MIT"

# Apps that must be installed before this one
# required_apps = ["erpnext"]

# =============================================================================
# DOCUMENT HOOKS
# =============================================================================

# Document events - called as handler(doc, method) during the document lifecycle
doc_events = {
    "User": {
        "validate": "my_custom_app.user_events.validate_user",
        "on_update": "my_custom_app.user_events.on_user_update",
        "after_insert": "my_custom_app.user_events.after_user_insert",
    },
    # ToDo is not submittable, so on_submit/on_cancel would never fire for it
    "ToDo": {
        "validate": "my_custom_app.todo_events.validate_todo",
        "on_trash": "my_custom_app.todo_events.on_todo_trash",
    },
    # A handler for a DocType of an app that is not installed is simply never called,
    # so no "is ERPNext installed?" check is needed here.
    "Sales Order": {
        "validate": "my_custom_app.erpnext_hooks.validate_sales_order",
        "on_submit": "my_custom_app.erpnext_hooks.on_sales_order_submit",
    },
}

# Permission query conditions - return an SQL condition that filters list views
permission_query_conditions = {
    "ToDo": "my_custom_app.permissions.get_todo_permission_conditions",
}

# Has permission - return False to deny access to a single document
has_permission = {
    "ToDo": "my_custom_app.permissions.has_todo_permission",
}

# Replace the controller class of an existing DocType.
# The class must inherit from the original controller.
override_doctype_class = {
    "ToDo": "my_custom_app.overrides.CustomToDo",
}

# =============================================================================
# SCHEDULER HOOKS
# =============================================================================

scheduler_events = {
    "hourly": [
        "my_custom_app.tasks.process_queue",
    ],
    "daily": [
        "my_custom_app.tasks.daily_cleanup",
        "my_custom_app.tasks.send_daily_summary",
    ],
    "weekly": [
        "my_custom_app.tasks.weekly_maintenance",
    ],
    "monthly": [
        "my_custom_app.tasks.generate_monthly_report",
    ],
    "cron": {
        "0 2 * * *": ["my_custom_app.tasks.nightly_export"],  # Daily at 2 AM
        "0 */6 * * *": ["my_custom_app.tasks.sync_external_data"],  # Every 6 hours
    },
}

# =============================================================================
# DESK (UI) HOOKS
# =============================================================================

# Included on every Desk page
app_include_js = ["/assets/my_custom_app/js/app.js"]
app_include_css = ["/assets/my_custom_app/css/app.css"]

# Included on every website/portal page
# web_include_js = ["/assets/my_custom_app/js/website.js"]
# web_include_css = ["/assets/my_custom_app/css/website.css"]

# Extra client script for the form of an existing DocType
# (path is relative to the app package)
doctype_js = {
    "ToDo": "public/js/todo.js",
    "Sales Order": "public/js/sales_order.js",
}

# Extra client script for the list view of an existing DocType
# doctype_list_js = {"ToDo": "public/js/todo_list.js"}

# =============================================================================
# WEBSITE HOOKS
# =============================================================================

# Map a URL pattern to a website route (a page under www/ or a web view)
website_route_rules = [
    {"from_route": "/tools/<path:app_path>", "to_route": "tools"},
]

# DocTypes whose documents are rendered as web pages (a list of DocType names)
# website_generators = ["Custom Page"]

# =============================================================================
# SESSION / BOOT HOOKS
# =============================================================================

# Called as fn(bootinfo) when a Desk session starts; add data for the client here
boot_session = "my_custom_app.boot.set_session_data"

# =============================================================================
# INSTALL / MIGRATE HOOKS
# =============================================================================

after_install = "my_custom_app.install.after_install"
before_uninstall = "my_custom_app.uninstall.before_uninstall"
after_migrate = ["my_custom_app.install.after_migrate"]

# =============================================================================
# FIXTURES
# =============================================================================

# Records exported by `bench --site <site> export-fixtures --app my_custom_app`
# and imported again on install and on every migrate.
fixtures = [
    {"dt": "Custom Field", "filters": [["module", "=", "My Custom App"]]},
    {"dt": "Property Setter", "filters": [["module", "=", "My Custom App"]]},
    {"dt": "Role Profile", "filters": [["name", "like", "Custom%"]]},
    {"dt": "Client Script", "filters": [["module", "=", "My Custom App"]]},
]
