# Copyright (c) 2026, Avunu LLC and Contributors
# See license.txt

"""Tests for kiosks without a login (``employee_timeclock.anonymous_kiosk``): off unless configured."""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from employee_timeclock import anonymous_kiosk, kiosk
from employee_timeclock.timeclock import api
from employee_timeclock.timeclock.test_api import _make_employee

PUNCH = "2021-03-02 08:15:42"


class TestAnonymousKiosk(IntegrationTestCase):
	employee: str

	@classmethod
	def setUpClass(cls) -> None:
		super().setUpClass()
		cls.employee, _name = _make_employee()

	@classmethod
	def tearDownClass(cls) -> None:
		frappe.set_user("Administrator")
		frappe.db.delete("Employee Checkin", {"employee": cls.employee})
		frappe.db.delete("Workday", {"employee": cls.employee})
		frappe.delete_doc("Employee", cls.employee, force=True, ignore_permissions=True)
		super().tearDownClass()

	def setUp(self) -> None:
		frappe.set_user("Guest")

	def tearDown(self) -> None:
		frappe.set_user("Administrator")

	def test_off_by_default(self) -> None:
		with patch.dict(frappe.local.conf, clear=False):
			frappe.local.conf.pop(anonymous_kiosk.CONFIG_KEY, None)

			self.assertIsNone(anonymous_kiosk.employee_by_id(self.employee))
			self.assertEqual(kiosk.scan_limit(), kiosk.KIOSK_SCAN_LIMIT)
			with self.assertRaises(frappe.PermissionError):
				api.submit_checkin(self.employee, PUNCH)
			with self.assertRaises(frappe.Redirect):
				kiosk.require_login_page()

	def test_guest_punches_with_an_employee_id_when_on(self) -> None:
		with patch.dict(frappe.local.conf, {anonymous_kiosk.CONFIG_KEY: 1}):
			kiosk.require_kiosk_page()
			result = api.submit_checkin(self.employee, PUNCH)

			self.assertEqual(result["log_type"], "IN")
			self.assertEqual(kiosk.scan_limit(), anonymous_kiosk.SCAN_LIMIT)

	def test_unknown_ids_are_still_refused_when_on(self) -> None:
		with patch.dict(frappe.local.conf, {anonymous_kiosk.CONFIG_KEY: 1}):
			for value in ("", "no-such-employee"):
				with self.assertRaises(kiosk.KioskAuthenticationError):
					api.submit_checkin(value, PUNCH)

	def test_guest_methods_are_opened_only_when_on(self) -> None:
		with patch.object(frappe, "guest_methods", set()):
			with patch.dict(frappe.local.conf, clear=False):
				frappe.local.conf.pop(anonymous_kiosk.CONFIG_KEY, None)
				anonymous_kiosk.before_request()
				self.assertEqual(frappe.guest_methods, set())
			with patch.dict(frappe.local.conf, {anonymous_kiosk.CONFIG_KEY: 1}):
				anonymous_kiosk.before_request()
				self.assertEqual(len(frappe.guest_methods), len(anonymous_kiosk.GUEST_METHODS))

	def test_migrate_clears_the_web_forms_login_only_when_on(self) -> None:
		with patch.object(frappe.db, "set_value") as set_value:
			with patch.dict(frappe.local.conf, clear=False):
				frappe.local.conf.pop(anonymous_kiosk.CONFIG_KEY, None)
				anonymous_kiosk.after_migrate()
			set_value.assert_not_called()

			with patch.dict(frappe.local.conf, {anonymous_kiosk.CONFIG_KEY: 1}):
				anonymous_kiosk.after_migrate()
			set_value.assert_called_once_with("Web Form", "employee-timelog", "login_required", 0)
