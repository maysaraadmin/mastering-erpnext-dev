"""
System health check endpoints.
Chapter 17: Production Pipeline

Place this module in your app (for example myapp/monitoring/health_check.py) and call:

    /api/method/myapp.monitoring.health_check.health_check            (no login; for load balancers)
    /api/method/myapp.monitoring.health_check.detailed_health_check   (System Manager only)

Frappe also ships /api/method/ping, which only proves that the web worker answers.
"""

import shutil
import time

import frappe
from frappe.utils import cint, now
from frappe.utils.background_jobs import get_workers
from frappe.utils.scheduler import is_scheduler_inactive


@frappe.whitelist(allow_guest=True)
def health_check():
	"""Liveness check: the web worker runs and can reach the database.

	Returns no version or system details, because guests can call it.
	"""
	frappe.db.sql("SELECT 1")
	return {"status": "healthy", "timestamp": now()}


@frappe.whitelist()
def detailed_health_check():
	"""Detailed system health. Exposes infrastructure details, so it is restricted."""
	frappe.only_for("System Manager")
	return {
		"database": check_database_health(),
		"redis": check_redis_health(),
		"workers": check_worker_health(),
		"disk": check_disk_usage(),
		"memory": check_memory_usage(),
		"scheduler": check_scheduler_health(),
	}


def check_database_health():
	"""Check database connectivity and round-trip time."""
	try:
		start = time.monotonic()
		frappe.db.sql("SELECT 1")
		response_time = round(time.monotonic() - start, 4)

		return {
			"status": "healthy",
			"response_time": response_time,
			"connections": get_db_connections(),
		}
	except Exception as e:
		return {"status": "unhealthy", "error": str(e)}


def get_db_connections():
	"""Number of open connections to the database server."""
	try:
		result = frappe.db.sql("SHOW STATUS LIKE 'Threads_connected'")
		return cint(result[0][1]) if result else 0
	except Exception:
		return 0


def check_redis_health():
	"""Check connectivity to the Redis cache."""
	try:
		frappe.cache().ping()
		return {"status": "healthy"}
	except Exception as e:
		return {"status": "unhealthy", "error": str(e)}


def check_worker_health():
	"""Check that background workers are registered with the Redis queue.

	RQ worker states are: started, idle, busy, suspended.
	"""
	try:
		states = [worker.get_state() for worker in get_workers()]
		return {
			"status": "healthy" if states else "unhealthy",
			"total_workers": len(states),
			"busy_workers": states.count("busy"),
			"suspended_workers": states.count("suspended"),
		}
	except Exception as e:
		return {"status": "unknown", "error": str(e)}


def check_disk_usage():
	"""Check disk usage of the root filesystem."""
	try:
		total, used, free = shutil.disk_usage("/")
		percent = round(used / total * 100, 1)

		return {
			"status": "healthy" if percent < 80 else "warning",
			"total_gb": round(total / (1024**3), 2),
			"used_gb": round(used / (1024**3), 2),
			"free_gb": round(free / (1024**3), 2),
			"percent_used": percent,
		}
	except Exception as e:
		return {"status": "unknown", "error": str(e)}


def check_memory_usage():
	"""Check memory usage (reads /proc/meminfo, Linux only)."""
	try:
		meminfo = {}
		with open("/proc/meminfo") as f:
			for line in f:
				key, val = line.split(":")
				meminfo[key.strip()] = int(val.split()[0]) * 1024  # kB -> bytes

		total = meminfo.get("MemTotal", 0)
		available = meminfo.get("MemAvailable", 0)
		used = total - available
		percent = round(used / total * 100, 1) if total else 0

		return {
			"status": "healthy" if percent < 80 else "warning",
			"total_gb": round(total / (1024**3), 2),
			"used_gb": round(used / (1024**3), 2),
			"available_gb": round(available / (1024**3), 2),
			"percent_used": percent,
		}
	except Exception as e:
		return {"status": "unknown", "error": str(e)}


def check_scheduler_health():
	"""Check whether the scheduler is allowed to run on this site.

	Inactive means: disabled in System Settings or site config, paused, or
	the site is in maintenance mode.
	"""
	try:
		inactive = is_scheduler_inactive(verbose=False)
		return {"status": "disabled" if inactive else "healthy", "enabled": not inactive}
	except Exception as e:
		return {"status": "unknown", "error": str(e)}
