# Copyright (c) 2026, Avunu LLC and contributors
# For license information, please see license.txt

"""Kiosks without a login, for a site that has not issued badges yet. Off by default.

On only where the site config has ``employee_timeclock_anonymous_kiosk: 1``. Guest may then use the
kiosk pages, and the Employee Clock-in/out form accepts an Employee ID in place of a badge. IDs are
guessable, so anyone who can reach the site can punch for anyone: it is a step on the way to
badges, not a replacement for them.

To turn it off: remove the key, run a migrate (it restores the web form's "Login Required") and
restart the web processes.
"""

import frappe

CONFIG_KEY = "employee_timeclock_anonymous_kiosk"

SCAN_LIMIT = 300
"""Scans allowed per client IP and window while this is on, in place of ``KIOSK_SCAN_LIMIT``."""

_TRACKER = "employee_timeclock.www.job_timeclock.job_timeclock."
_KIOSK = "employee_timeclock.www.timeclock."

GUEST_METHODS = (
	"employee_timeclock.timeclock.api.submit_checkin",
	_KIOSK + "authenticate_employee",
	_KIOSK + "log_in_employee",
	_KIOSK + "log_out_employee",
	_KIOSK + "punch",
	# Queued offline punches and timer actions; these still need a badge.
	_KIOSK + "sync_punches",
	_TRACKER + "sync_timer_events",
	_TRACKER + "authenticate_employee",
	_TRACKER + "get_user_session_employee",
	_TRACKER + "log_in_employee",
	_TRACKER + "log_out_employee",
	_TRACKER + "get_work_orders",
	_TRACKER + "get_operations",
	_TRACKER + "get_workstations",
	_TRACKER + "get_device_info",
	_TRACKER + "get_active_timer",
	_TRACKER + "start_timer",
	_TRACKER + "stop_timer",
	_TRACKER + "get_machine_timers",
	_TRACKER + "stop_machine_timer",
	_TRACKER + "submit_jobcard",
)


def enabled() -> bool:
	"""Whether this site's config turns kiosks without a login on."""
	return bool(frappe.conf.get(CONFIG_KEY))


def employee_by_id(value: str | None) -> str | None:
	"""Return the active Employee whose ID was typed or scanned, or None. Always None while off."""
	value = (value or "").strip()
	if not value or not enabled():
		return None
	employee = frappe.db.get_value("Employee", {"name": value, "status": "Active"}, "name")
	return str(employee) if employee else None


def before_request() -> None:
	"""Let Guest call the kiosk endpoints, on a site that has this on."""
	if enabled():
		for path in GUEST_METHODS:
			frappe.guest_methods.add(frappe.get_attr(path))


def after_migrate() -> None:
	"""A migrate re-imports the web form with "Login Required"; clear it again while this is on."""
	if enabled():
		frappe.db.set_value("Web Form", "employee-timelog", "login_required", 0)
