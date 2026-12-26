# -*- coding: utf-8 -*-
"""
Background Job Examples
Chapter 8: Server Script Hooks & Schedulers

Copy into your app as your_app/background_jobs/bulk_operations.py — the dotted
paths below must be importable by the worker process.
"""

import frappe
from frappe import _
from frappe.utils import flt

# Operations a client is allowed to queue. Never pass a client-supplied
# dotted path to frappe.enqueue: that lets a user run any importable function.
BULK_OPERATIONS = {
	'update_item_prices': 'your_app.background_jobs.bulk_operations._bulk_update_prices',
}


@frappe.whitelist(methods=['POST'])
def enqueue_bulk_operation(operation, price_list, percentage_change):
	"""Queue one of the allow-listed bulk operations"""
	frappe.only_for('System Manager')

	if operation not in BULK_OPERATIONS:
		frappe.throw(_('Unknown bulk operation: {0}').format(operation))

	frappe.enqueue(
		BULK_OPERATIONS[operation],
		queue='long',
		timeout=3600,
		price_list=price_list,
		percentage_change=flt(percentage_change)
	)

	return {'status': 'queued', 'message': _('Operation has been queued')}


def _bulk_update_prices(price_list, percentage_change):
	"""Background worker for bulk price update"""
	# The job runs as the user who enqueued it
	user = frappe.session.user

	try:
		items = frappe.get_all('Item Price',
			filters={'price_list': price_list},
			fields=['name', 'price_list_rate']
		)

		updated_count = 0

		# One transaction on purpose. A percentage change is not repeatable: with a commit
		# per batch, a job that fails halfway and is run again would change prices twice.
		for item in items:
			new_rate = item.price_list_rate * (1 + percentage_change / 100)

			frappe.db.set_value('Item Price', item.name, 'price_list_rate', new_rate)
			updated_count += 1

		frappe.db.commit()

		frappe.publish_realtime(
			'bulk_update_complete',
			{'message': _('Updated {0} item prices').format(updated_count)},
			user=user
		)

	except Exception:
		frappe.db.rollback()
		frappe.log_error(title='Bulk price update failed')

		frappe.publish_realtime(
			'bulk_update_failed',
			{'message': _('Price update failed, no price was changed. Check error log.')},
			user=user
		)
		frappe.db.commit()  # keep the Error Log entry; the worker rolls back when we re-raise
		raise  # otherwise the job would be marked as finished
