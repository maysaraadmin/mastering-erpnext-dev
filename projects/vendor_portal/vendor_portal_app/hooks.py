from . import __version__ as app_version

app_name = "vendor_portal_app"
app_title = "Vendor Portal"
app_publisher = "Your Organization"
app_description = "REST API-based vendor portal for external integration"
app_email = "info@example.com"
app_license = "MIT"
required_apps = ["erpnext"]

doc_events = {
	"Purchase Order": {
		"on_submit": "vendor_portal_app.vendor_portal.webhooks.purchase_order.notify_vendor"
	}
}
