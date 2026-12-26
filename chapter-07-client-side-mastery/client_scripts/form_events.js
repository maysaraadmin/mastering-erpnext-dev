/**
 * Form Events Examples
 * Chapter 7: Client-Side Mastery
 * 
 * Demonstrates common form events and their usage.
 *
 * The examples use Sales Order because its fields are familiar. ERPNext's own
 * Sales Order script already fetches customer/item details and calculates
 * totals, so use Examples 2 and 3 as patterns for your own DocTypes rather
 * than adding them to Sales Order as they are.
 */

// Example 1: Basic Form Events
frappe.ui.form.on('Sales Order', {
	// Triggered when form is loaded/refreshed
	refresh: function(frm) {
		// Add custom button
		if (frm.doc.docstatus === 1 && frm.doc.status !== 'Closed') {
			frm.add_custom_button(__('Create Delivery Note'), function() {
				create_delivery_note(frm);
			});
		}
		
		// Show the PO date only when a customer PO number has been entered
		frm.toggle_display('po_date', !!frm.doc.po_no);
	},
	
	// Triggered when form is loaded for the first time
	onload: function(frm) {
		// Set default filters for link fields. On a new Sales Order, ERPNext replaces
		// this one with its own; see Example 2 in dynamic_ui.js
		frm.set_query('customer', function() {
			return {
				filters: {
					'disabled': 0
				}
			};
		});
	},
	
	// Triggered before form is saved
	validate: function(frm) {
		// Client-side validation
		if (frm.doc.delivery_date && frm.doc.transaction_date) {
			if (frappe.datetime.get_diff(frm.doc.delivery_date, frm.doc.transaction_date) < 0) {
				frappe.msgprint(__('Delivery date cannot be before transaction date'));
				frappe.validated = false;
			}
		}
	},
	
	// Triggered before form is submitted
	// NOTE: Frappe continues as soon as this handler returns (it only waits for
	// a returned Promise or for pending server calls). Setting
	// frappe.validated = false later, inside a frappe.confirm() callback, is
	// therefore too late to block the submission. Enforce the rule in the
	// controller's before_submit on the server.
	before_submit: function(frm) {
		if (frm.doc.grand_total > 100000) {
			// Warn the user via a non-blocking alert; actual guard is server-side.
			frappe.show_alert({
				message: __('High-value order — ensure approvals are in place before submitting.'),
				indicator: 'orange'
			}, 8);
		}
	},
	
	// Triggered after form is saved
	after_save: function(frm) {
		frappe.show_alert({
			message: __('Sales Order saved successfully'),
			indicator: 'green'
		}, 5);
	}
});

// Example 2: Field-Level Events
frappe.ui.form.on('Sales Order', {
	// Customer field change
	customer: function(frm) {
		if (frm.doc.customer) {
			// Fetch customer details
			frappe.call({
				method: 'frappe.client.get',
				args: {
					doctype: 'Customer',
					name: frm.doc.customer
				},
				callback: function(r) {
					if (r.message) {
						frm.set_value('customer_name', r.message.customer_name);
						frm.set_value('territory', r.message.territory);
						frm.set_value('customer_group', r.message.customer_group);
					}
				}
			});
		}
	},
	
	// Transaction date change
	transaction_date: function(frm) {
		if (frm.doc.transaction_date) {
			// Auto-set delivery date (7 days from transaction)
			let delivery_date = frappe.datetime.add_days(frm.doc.transaction_date, 7);
			frm.set_value('delivery_date', delivery_date);
		}
	},
	
	// Discount percentage change
	additional_discount_percentage: function(frm) {
		calculate_totals(frm);
	}
});

// Example 3: Child Table Events
frappe.ui.form.on('Sales Order Item', {
	// When item is added to child table
	items_add: function(frm, cdt, cdn) {
		let row = locals[cdt][cdn];
		row.qty = 1;
		frm.refresh_field('items');
	},
	
	// When item code is selected
	item_code: function(frm, cdt, cdn) {
		let row = locals[cdt][cdn];
		
		if (row.item_code) {
			// Fetch item details
			frappe.call({
				method: 'frappe.client.get',
				args: {
					doctype: 'Item',
					name: row.item_code
				},
				callback: function(r) {
					if (r.message) {
						frappe.model.set_value(cdt, cdn, 'item_name', r.message.item_name);
						frappe.model.set_value(cdt, cdn, 'description', r.message.description);
						frappe.model.set_value(cdt, cdn, 'rate', r.message.standard_rate);
						frappe.model.set_value(cdt, cdn, 'uom', r.message.stock_uom);
					}
				}
			});
		}
	},
	
	// When quantity changes
	qty: function(frm, cdt, cdn) {
		calculate_item_amount(frm, cdt, cdn);
	},
	
	// When rate changes
	rate: function(frm, cdt, cdn) {
		calculate_item_amount(frm, cdt, cdn);
	},
	
	// When item is removed
	items_remove: function(frm, cdt, cdn) {
		calculate_totals(frm);
	}
});

// Helper Functions
function calculate_item_amount(frm, cdt, cdn) {
	let row = locals[cdt][cdn];
	
	if (row.qty && row.rate) {
		let amount = row.qty * row.rate;
		frappe.model.set_value(cdt, cdn, 'amount', amount);
		calculate_totals(frm);
	}
}

function calculate_totals(frm) {
	let total = 0;
	
	// Sum all item amounts
	(frm.doc.items || []).forEach(function(item) {
		total += item.amount || 0;
	});
	
	frm.set_value('total', total);
	
	// Apply discount
	let discount_amount = 0;
	if (frm.doc.additional_discount_percentage) {
		discount_amount = total * frm.doc.additional_discount_percentage / 100;
	}
	
	frm.set_value('discount_amount', discount_amount);
	frm.set_value('grand_total', total - discount_amount);
}

function create_delivery_note(frm) {
	frappe.model.open_mapped_doc({
		method: 'erpnext.selling.doctype.sales_order.sales_order.make_delivery_note',
		frm: frm
	});
}
