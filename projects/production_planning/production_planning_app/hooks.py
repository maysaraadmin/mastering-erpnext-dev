# -*- coding: utf-8 -*-
from . import __version__ as app_version

app_name = "production_planning_app"
app_title = "Production Planning"
app_publisher = "Your Organization"
app_description = "Advanced production planning and scheduling system"
app_icon = "octicon octicon-gear"
app_color = "orange"
app_email = "info@example.com"
app_license = "MIT"
required_apps = ["erpnext"]

# Document Events
doc_events = {
	"Sales Order": {
		"on_submit": "production_planning_app.production_planning.utils.sales_order.create_production_plan_from_sales_order"
	}
}

# Scheduled Tasks
scheduler_events = {
	"all": [],
	"daily": [
		"production_planning_app.tasks.daily.update_production_status"
	],
	"hourly": [],
	"weekly": [
		"production_planning_app.tasks.weekly.generate_capacity_report"
	],
	"monthly": []
}

# Permissions
permission_query_conditions = {
	"Production Schedule": "production_planning_app.production_planning.doctype.production_schedule.production_schedule.get_permission_query_conditions"
}
has_permission = {
	"Production Schedule": "production_planning_app.production_planning.doctype.production_schedule.production_schedule.has_permission"
}
