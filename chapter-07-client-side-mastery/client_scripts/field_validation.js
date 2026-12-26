/**
 * Field Validation Examples
 * Chapter 7: Client-Side Mastery
 * 
 * Demonstrates client-side validation patterns.
 *
 * Client-side validation is a convenience for the user. It can be bypassed
 * (REST API, data import, another script), so every rule that matters must
 * also be enforced in the controller's validate() on the server.
 */

// Example 1: Email Validation
// Lead, not Customer: on Customer the email and mobile number are read-only
// (they come from the primary contact), so nobody can type into them.
frappe.ui.form.on('Lead', {
	email_id: function(frm) {
		if (frm.doc.email_id) {
			if (!validate_email(frm.doc.email_id)) {
				frappe.msgprint(__('Please enter a valid email address'));
				frm.set_value('email_id', '');
			}
		}
	}
});

function validate_email(email) {
	const re = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
	return re.test(email);
}

// Example 2: Phone Number Validation
frappe.ui.form.on('Lead', {
	mobile_no: function(frm) {
		if (frm.doc.mobile_no) {
			let cleaned = clean_phone_number(frm.doc.mobile_no);
			// Only set when it differs, otherwise the handler would trigger itself again
			if (cleaned !== frm.doc.mobile_no) {
				frm.set_value('mobile_no', cleaned);
			}
		}
	}
});

function clean_phone_number(phone) {
	// Remove non-numeric characters
	let cleaned = phone.replace(/\D/g, '');
	
	// Format based on length
	if (cleaned.length === 10) {
		return cleaned.replace(/(\d{3})(\d{3})(\d{4})/, '($1) $2-$3');
	}
	
	return phone;
}

// Example 3: Date Range Validation
frappe.ui.form.on('Project', {
	expected_start_date: function(frm) {
		validate_date_range(frm);
	},
	
	expected_end_date: function(frm) {
		validate_date_range(frm);
	}
});

function validate_date_range(frm) {
	if (frm.doc.expected_start_date && frm.doc.expected_end_date) {
		if (frappe.datetime.get_diff(frm.doc.expected_end_date, frm.doc.expected_start_date) < 0) {
			frappe.msgprint(__('End date cannot be before start date'));
			frm.set_value('expected_end_date', '');
		}
	}
}

// Example 4: Numeric Range Validation
frappe.ui.form.on('Item', {
	min_order_qty: function(frm) {
		validate_numeric_range(frm, 'min_order_qty', 0, 10000);
	},
	
	max_discount: function(frm) {
		// A percentage
		validate_numeric_range(frm, 'max_discount', 0, 100);
	}
});

function validate_numeric_range(frm, fieldname, min, max) {
	let value = frm.doc[fieldname];
	
	if (value !== null && value !== undefined) {
		if (value < min || value > max) {
			frappe.msgprint(__('Value must be between {0} and {1}', [min, max]));
			frm.set_value(fieldname, '');
		}
	}
}

// Example 5: Custom Field Validation
frappe.ui.form.on('Sales Order', {
	validate: function(frm) {
		// Validate total items
		if (!frm.doc.items || frm.doc.items.length === 0) {
			frappe.msgprint(__('Please add at least one item'));
			frappe.validated = false;
			return;
		}
		
		// Validate item quantities
		let has_invalid_qty = false;
		frm.doc.items.forEach(function(item) {
			if (!item.qty || item.qty <= 0) {
				frappe.msgprint(__('Row {0}: Quantity must be greater than zero', [item.idx]));
				has_invalid_qty = true;
			}
		});
		
		if (has_invalid_qty) {
			frappe.validated = false;
			return;
		}
		
		// Frappe waits for server calls started in a handler before it goes on
		// with the save, so a frappe.call() callback could still set
		// frappe.validated = false. Checks that need server data (credit limit,
		// stock, duplicates) nevertheless belong in the controller's validate() /
		// on_submit(): a client-side check is skipped by the REST API and by
		// imports. ERPNext checks the credit limit on the server itself.
	}
});

// Example 6: Duplicate Check
frappe.ui.form.on('Lead', {
	email_id: function(frm) {
		if (frm.doc.email_id && frm.is_new()) {
			check_duplicate_email(frm);
		}
	}
});

function check_duplicate_email(frm) {
	frappe.call({
		method: 'frappe.client.get_list',
		args: {
			doctype: 'Lead',
			filters: {
				email_id: frm.doc.email_id
			},
			fields: ['name']
		},
		callback: function(r) {
			if (r.message && r.message.length > 0) {
				frappe.msgprint({
					title: __('Duplicate Email'),
					message: __('A lead with this email already exists: {0}', [r.message[0].name]),
					indicator: 'orange'
				});
			}
		}
	});
}
