/**
 * Dynamic UI Examples
 * Chapter 7: Client-Side Mastery
 * 
 * Demonstrates dynamic form manipulation
 */

// Example 1: Conditional Field Display
frappe.ui.form.on('Customer', {
	refresh: function(frm) {
		// Show/hide fields based on customer type
		toggle_fields_by_customer_type(frm);
	},
	
	customer_type: function(frm) {
		toggle_fields_by_customer_type(frm);
	}
});

function toggle_fields_by_customer_type(frm) {
	// Tax ID is shown and mandatory for companies only
	const is_company = frm.doc.customer_type === 'Company';
	frm.toggle_display('tax_id', is_company);
	frm.toggle_reqd('tax_id', is_company);
}

// Example 2: Dynamic Filters
// In your own DocTypes, use setup. ERPNext sets its own filters on Purchase Order
// while the form loads, so here they must be set after that.
frappe.ui.form.on('Purchase Order', {
	onload_post_render: function(frm) {
		// Static filter for the supplier field
		frm.set_query('supplier', function() {
			return {
				filters: {
					'disabled': 0
				}
			};
		});
		
		// Dynamic filter: the function runs each time the dropdown opens,
		// so it always sees the current company
		frm.set_query('set_warehouse', function() {
			return {
				filters: {
					'company': frm.doc.company,
					'is_group': 0
				}
			};
		});
		
		// This replaces ERPNext's item filter, so has_variants (no templates) is repeated
		frm.set_query('item_code', 'items', function() {
			return {
				filters: {
					'is_purchase_item': 1,
					'has_variants': 0,
					'disabled': 0
				}
			};
		});
	},
	
	company: function(frm) {
		// The chosen warehouse may not belong to the new company
		frm.set_value('set_warehouse', '');
	}
});

// Example 3: Custom Buttons and Actions
// "Tracked Asset" is the custom DocType from projects/asset_management/.
// The my_app.api.* methods are whitelisted functions you write yourself.
frappe.ui.form.on('Tracked Asset', {
	refresh: function(frm) {
		// Buttons are added in refresh (the toolbar is rebuilt on every refresh).
		// Add custom buttons based on status
		if (frm.doc.status === 'In Stock') {
			frm.add_custom_button(__('Assign Asset'), function() {
				show_assignment_dialog(frm);
			}, __('Actions'));
			
			frm.add_custom_button(__('Mark Under Maintenance'), function() {
				mark_under_maintenance(frm);
			}, __('Actions'));
		}
		
		if (frm.doc.status === 'In Use') {
			frm.add_custom_button(__('Release Asset'), function() {
				release_asset(frm);
			}, __('Actions'));
		}
		
		// Add report button
		frm.add_custom_button(__('Asset History'), function() {
			frappe.set_route('query-report', 'Asset Utilization Report');
		});
	}
});

function show_assignment_dialog(frm) {
	let d = new frappe.ui.Dialog({
		title: __('Assign Asset'),
		fields: [
			{
				fieldname: 'employee',
				fieldtype: 'Link',
				label: __('Employee'),
				options: 'Employee',
				reqd: 1
			},
			{
				fieldname: 'from_date',
				fieldtype: 'Date',
				label: __('From Date'),
				default: frappe.datetime.get_today(),
				reqd: 1
			},
			{
				fieldname: 'to_date',
				fieldtype: 'Date',
				label: __('To Date')
			},
			{
				fieldname: 'notes',
				fieldtype: 'Small Text',
				label: __('Notes')
			}
		],
		primary_action_label: __('Assign'),
		primary_action: function(values) {
			frappe.call({
				method: 'my_app.api.assign_asset',
				args: {
					asset: frm.doc.name,
					employee: values.employee,
					from_date: values.from_date,
					to_date: values.to_date,
					notes: values.notes
				},
				callback: function(r) {
					if (r.message) {
						frappe.msgprint(__('Asset assigned successfully'));
						frm.reload_doc();
						d.hide();
					}
				}
			});
		}
	});
	
	d.show();
}

function mark_under_maintenance(frm) {
	frappe.confirm(
		__('Are you sure you want to mark this asset as under maintenance?'),
		function() {
			frm.set_value('status', 'Under Maintenance');
			frm.save();
		}
	);
}

function release_asset(frm) {
	frappe.call({
		method: 'my_app.api.release_asset',
		args: {
			asset: frm.doc.name
		},
		callback: function(r) {
			if (r.message) {
				frappe.msgprint(__('Asset released successfully'));
				frm.reload_doc();
			}
		}
	});
}

// Example 4: Real-time Field Updates
frappe.ui.form.on('Quotation', {
	refresh: function(frm) {
		// Setup real-time updates
		setup_realtime_updates(frm);
	}
});

function setup_realtime_updates(frm) {
	// refresh runs many times: remove the previous listener first, otherwise
	// every refresh adds another one and the alert fires several times.
	// The server sends the event with frappe.publish_realtime('quotation_updated', {...}).
	frappe.realtime.off('quotation_updated');
	frappe.realtime.on('quotation_updated', function(data) {
		if (data.quotation === frm.doc.name) {
			frappe.show_alert({
				message: __('Quotation was updated by {0}', [data.user]),
				indicator: 'blue'
			});
			
			// Reloading discards unsaved edits, so only do it when there are none
			if (!frm.is_dirty()) {
				frm.reload_doc();
			}
		}
	});
}

// Example 5: Field Formatting
frappe.ui.form.on('Item', {
	item_code: function(frm) {
		// Auto-format item code to uppercase
		if (frm.doc.item_code) {
			frm.set_value('item_code', frm.doc.item_code.toUpperCase());
		}
	},
	
	standard_rate: function(frm) {
		// Format currency display
		if (frm.doc.standard_rate) {
			frm.set_df_property('standard_rate', 'description', 
				__('Formatted: {0}', [format_currency(frm.doc.standard_rate)]));
		}
	}
});
