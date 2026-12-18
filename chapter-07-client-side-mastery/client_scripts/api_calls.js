/**
 * API Call Examples
 * Chapter 7: Client-Side Mastery
 * 
 * Demonstrates frappe.call() patterns for Frappe v14 and v15.
 * 
 * - frappe.call() can only reach server functions decorated with
 *   @frappe.whitelist(); the server must check permissions itself.
 * - Frappe already shows the server's error message when a call fails;
 *   add an error callback when you need to clean up or say more.
 * - Methods under custom_app.api.* are functions you write yourself.
 */

// Example 1: Basic API Call
// frappe.client.get_count is a whitelisted framework method; it applies the
// current user's permissions.
function show_draft_order_count(customer) {
	frappe.call({
		method: 'frappe.client.get_count',
		args: {
			doctype: 'Sales Order',
			filters: {
				customer: customer,
				docstatus: 0
			}
		},
		callback: function(r) {
			// The server's return value is always in r.message
			frappe.msgprint(__('Draft Sales Orders: {0}', [r.message || 0]));
		}
	});
}

// Example 2: API Call with Error Handling
function create_sales_invoice_from_order(sales_order) {
	frappe.call({
		method: 'erpnext.selling.doctype.sales_order.sales_order.make_sales_invoice',
		args: {
			source_name: sales_order
		},
		freeze: true,
		freeze_message: __('Creating Sales Invoice...'),
		callback: function(r) {
			if (r.message) {
				frappe.model.sync(r.message);
				frappe.set_route('Form', r.message.doctype, r.message.name);
			}
		},
		error: function(r) {
			frappe.msgprint({
				title: __('Error'),
				message: __('Failed to create Sales Invoice'),
				indicator: 'red'
			});
		}
	});
}

// Example 3: Async/Await Pattern
async function get_item_stock(item_code, warehouse) {
	try {
		const response = await frappe.call({
			method: 'erpnext.stock.utils.get_stock_balance',
			args: {
				item_code: item_code,
				warehouse: warehouse
			}
		});
		
		return response.message || 0;
	} catch (error) {
		console.error('Failed to get stock:', error);
		return 0;
	}
}

// Example 4: Multiple API Calls in Sequence
async function process_bulk_orders(orders) {
	let results = [];
	
	for (let order of orders) {
		try {
			const result = await frappe.call({
				method: 'custom_app.api.process_order',
				args: {
					order_id: order
				}
			});
			
			results.push({
				order: order,
				status: 'success',
				data: result.message
			});
		} catch (error) {
			results.push({
				order: order,
				status: 'failed',
				error: error.message
			});
		}
	}
	
	return results;
}

// Example 5: API Call with Progress Indicator
// frappe.call has no progress option. The server reports progress with
//   frappe.publish_realtime('import_progress', {'current': i, 'total': n}, user=frappe.session.user)
// and the client listens for that event.
function import_bulk_data(file_url) {
	const title = __('Importing Data');
	
	frappe.realtime.off('import_progress');
	frappe.realtime.on('import_progress', function(data) {
		frappe.show_progress(title, data.current, data.total);
	});
	
	frappe.call({
		method: 'custom_app.api.import_data',
		args: {
			file_url: file_url
		},
		callback: function(r) {
			if (r.message) {
				frappe.msgprint(__('Import completed: {0} records', [r.message.count]));
			}
		},
		always: function() {
			frappe.realtime.off('import_progress');
			frappe.hide_progress();
		}
	});
}

// Example 6: Batch API Calls
async function update_multiple_records(records) {
	const batch_size = 10;
	let batches = [];
	
	// Split into batches
	for (let i = 0; i < records.length; i += batch_size) {
		batches.push(records.slice(i, i + batch_size));
	}
	
	// Process batches
	for (let batch of batches) {
		await Promise.all(batch.map(record => 
			frappe.call({
				method: 'frappe.client.set_value',
				args: {
					doctype: record.doctype,
					name: record.name,
					fieldname: record.fieldname,
					value: record.value
				}
			})
		));
	}
	
	frappe.show_alert(__('All records updated'), 5);
}

// Example 7: Calling the Server from a Form Event
// Register handlers with frappe.ui.form.on (not the legacy cur_frm.cscript).
frappe.ui.form.on('Sales Order', {
	customer: function(frm) {
		// Triggered when the customer field changes
		if (frm.doc.customer) {
			frappe.call({
				method: 'frappe.client.get_value',
				args: {
					doctype: 'Customer',
					filters: { name: frm.doc.customer },
					fieldname: ['territory', 'customer_group']
				},
				callback: function(r) {
					if (r.message) {
						frm.set_value('territory', r.message.territory);
					}
				},
				// Always add an error callback for production code
				error: function(r) {
					frappe.msgprint({
						title: __('Error'),
						message: __('Could not fetch customer details. Please try again.'),
						indicator: 'red'
					});
					console.error('Customer fetch error:', r);
				}
			});
		}
	},

	refresh: function(frm) {
		// Triggered on every form refresh
		frm.set_intro(__('Review items before submitting.'), 'blue');
	}
});

// Example 8: Action Button Handler
// Pass frm in from the form event instead of relying on the global cur_frm.
function submit_custom_action(frm) {
	frappe.call({
		method: 'custom_app.api.perform_action',
		args: { name: frm.doc.name },
		freeze: true,
		freeze_message: __('Processing...'),
		callback: function(r) {
			if (r.message && r.message.success) {
				frappe.show_alert({ message: __('Action completed'), indicator: 'green' });
				frm.reload_doc();
			}
		},
		error: function() {
			// Runs when the request fails; Frappe has already shown the
			// server's error message.
			frappe.show_alert({ message: __('Action failed'), indicator: 'red' });
		}
	});
}
