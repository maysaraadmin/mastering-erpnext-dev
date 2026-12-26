/**
 * Custom Dialog Examples
 * Chapter 7: Client-Side Mastery
 * 
 * Demonstrates creating custom dialogs and prompts.
 *
 * Methods under custom_app.api.* are whitelisted functions you write yourself.
 */

// Example 1: Simple Dialog
function show_simple_dialog() {
	let d = new frappe.ui.Dialog({
		title: __('Enter Details'),
		fields: [
			{
				fieldname: 'customer_name',
				fieldtype: 'Data',
				label: __('Customer Name'),
				reqd: 1
			},
			{
				fieldname: 'email',
				fieldtype: 'Data',
				label: __('Email'),
				options: 'Email'
			}
		],
		primary_action_label: __('Submit'),
		primary_action: function(values) {
			console.log(values);
			d.hide();
		}
	});
	
	d.show();
}

// Example 2: Dialog with Conditional Fields
// depends_on works in dialogs as it does in forms
function show_conditional_dialog() {
	let d = new frappe.ui.Dialog({
		title: __('Configure'),
		fields: [
			{fieldname: 'mode', fieldtype: 'Select', label: __('Mode'), options: 'Auto\nManual', default: 'Auto'},
			{
				fieldname: 'manual_value',
				fieldtype: 'Float',
				label: __('Value'),
				depends_on: "eval:doc.mode=='Manual'",
				mandatory_depends_on: "eval:doc.mode=='Manual'"
			}
		],
		primary_action_label: __('Apply'),
		primary_action: function(values) {
			console.log(values);
			d.hide();
		}
	});
	
	d.show();
}

// Example 3: Confirmation Dialog
function confirm_delete_records(records) {
	frappe.confirm(
		__('Are you sure you want to delete {0} records? This action cannot be undone.', [records.length]),
		function() {
			// User confirmed
			delete_records(records);
		},
		function() {
			// User cancelled
			frappe.show_alert(__('Deletion cancelled'), 3);
		}
	);
}

// Example 4: Prompt Dialog
function prompt_for_reason(frm) {
	frappe.prompt({
		fieldname: 'reason',
		fieldtype: 'Small Text',
		label: __('Reason for Cancellation'),
		reqd: 1
	}, function(values) {
		// Process with reason
		cancel_document_with_reason(frm, values.reason);
	}, __('Cancel Document'));
}

// Example 5: Multi-Field Prompt
// frm is a submitted Sales Invoice
function prompt_for_payment_details(frm) {
	frappe.prompt([
		{
			fieldname: 'amount',
			fieldtype: 'Currency',
			label: __('Amount'),
			default: frm.doc.outstanding_amount,
			reqd: 1
		},
		{
			fieldname: 'remarks',
			fieldtype: 'Small Text',
			label: __('Remarks')
		}
	], function(values) {
		create_payment_entry(frm, values);
	}, __('Payment Details'));
}

// Example 6: Dialog with Dynamic Fields
// Builds a quick-entry dialog from the mandatory fields of a DocType.
// frappe.model.with_doctype loads the metadata if it is not on the client yet.
function show_dynamic_dialog(doctype) {
	frappe.model.with_doctype(doctype, function() {
		let fields = frappe.get_meta(doctype).fields
			.filter(f => f.reqd && !f.hidden
				&& !frappe.model.no_value_type.includes(f.fieldtype)
				&& !frappe.model.table_fields.includes(f.fieldtype))
			.map(f => ({
				fieldname: f.fieldname,
				fieldtype: f.fieldtype,
				label: __(f.label),
				options: f.options,
				reqd: f.reqd
			}));
		
		let d = new frappe.ui.Dialog({
			title: __('Create {0}', [__(doctype)]),
			fields: fields,
			primary_action_label: __('Create'),
			primary_action: function(values) {
				create_document(doctype, values);
				d.hide();
			}
		});
		
		d.show();
	});
}

// Example 7: Dialog with Table
function show_bulk_update_dialog() {
	let d = new frappe.ui.Dialog({
		title: __('Bulk Update Items'),
		fields: [
			{
				fieldname: 'items',
				fieldtype: 'Table',
				label: __('Items to Update'),
				cannot_add_rows: false,
				cannot_delete_rows: false,
				fields: [
					{
						fieldname: 'item_code',
						fieldtype: 'Link',
						label: __('Item'),
						options: 'Item',
						in_list_view: 1,
						reqd: 1
					},
					{
						fieldname: 'new_rate',
						fieldtype: 'Currency',
						label: __('New Rate'),
						in_list_view: 1,
						reqd: 1
					}
				]
			}
		],
		primary_action_label: __('Update All'),
		primary_action: function(values) {
			bulk_update_items(values.items);
			d.hide();
		}
	});
	
	d.show();
}

// Helper Functions
function delete_records(records) {
	frappe.call({
		method: 'custom_app.api.bulk_delete',
		args: {
			records: records
		},
		callback: function(r) {
			frappe.msgprint(__('Records deleted successfully'));
		}
	});
}

function cancel_document_with_reason(frm, reason) {
	// A submitted document cannot be edited and saved from the client.
	// Let a server method store the reason and cancel the document in one
	// transaction, then reload the form.
	frappe.call({
		method: 'custom_app.api.cancel_with_reason',
		args: {
			doctype: frm.doc.doctype,
			name: frm.doc.name,
			reason: reason
		},
		freeze: true,
		callback: function() {
			frm.reload_doc();
		}
	});
}

function create_payment_entry(frm, values) {
	// get_payment_entry returns an unsaved Payment Entry for the given document
	frappe.call({
		method: 'erpnext.accounts.doctype.payment_entry.payment_entry.get_payment_entry',
		args: {
			dt: frm.doc.doctype,
			dn: frm.doc.name,
			party_amount: values.amount
		},
		callback: function(r) {
			if (r.message) {
				if (values.remarks) {
					// Without custom_remarks, Payment Entry overwrites remarks when it is saved
					r.message.custom_remarks = 1;
					r.message.remarks = values.remarks;
				}
				let doc = frappe.model.sync(r.message)[0];
				frappe.set_route('Form', doc.doctype, doc.name);
			}
		}
	});
}

function create_document(doctype, values) {
	frappe.call({
		method: 'frappe.client.insert',
		args: {
			doc: Object.assign({doctype: doctype}, values)
		},
		callback: function(r) {
			if (r.message) {
				frappe.msgprint(__('Created {0}', [r.message.name]));
				frappe.set_route('Form', doctype, r.message.name);
			}
		}
	});
}

function bulk_update_items(items) {
	frappe.call({
		method: 'custom_app.api.bulk_update_item_rates',
		args: {
			items: items
		},
		callback: function(r) {
			frappe.msgprint(__('Updated {0} items', [items.length]));
		}
	});
}
