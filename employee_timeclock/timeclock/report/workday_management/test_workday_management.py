# Copyright (c) 2026, Avunu LLC and Contributors
# See license.txt

"""
Tests for the Workday Management report: the rows it builds from Workdays and Employee Checkins,
and the punch edits its grid sends (add, move, delete, rebuild).

The shared Employee is committed in setUpClass, so teardown deletes the records explicitly instead
of relying on a rollback.
"""

import datetime
from typing import Any, cast

import frappe
from frappe.tests import IntegrationTestCase

from employee_timeclock.timeclock.custom.employee_checkin import EmployeeCheckin
from employee_timeclock.timeclock.report.workday_management import workday_management as report
from employee_timeclock.timeclock.test_api import _make_employee

DATE = "2021-03-01"
FILTERS = {"from_date": DATE, "to_date": DATE}


class TestWorkdayManagement(IntegrationTestCase):
	employee: str
	employee_name: str

	@classmethod
	def setUpClass(cls) -> None:
		super().setUpClass()
		cls.employee, cls.employee_name = _make_employee()

	@classmethod
	def tearDownClass(cls) -> None:
		frappe.delete_doc("Employee", cls.employee, force=True, ignore_permissions=True)
		super().tearDownClass()

	def tearDown(self) -> None:
		frappe.db.delete("Employee Checkin", {"employee": self.employee})
		frappe.db.delete("Workday", {"employee": self.employee})

	def _punch(self, time: str, log_type: str) -> str:
		"""An Employee Checkin inserted without its hooks, as a device sync would leave it."""
		checkin = cast(EmployeeCheckin, frappe.new_doc("Employee Checkin"))
		checkin.employee = self.employee
		checkin.employee_name = self.employee_name
		checkin.time = f"{DATE} {time}"
		checkin.log_type = cast(Any, log_type)
		checkin.db_insert()
		return cast(str, checkin.name)

	def _rows(self, **filters: Any) -> list[dict[str, Any]]:
		_columns, data = report.execute(cast(Any, {**FILTERS, "employee": self.employee, **filters}))
		return data

	def _checkins(self) -> list[dict[str, Any]]:
		return frappe.get_all(
			"Employee Checkin",
			filters={"employee": self.employee},
			fields=["name", "time", "log_type", "workday", "workday_override", "overridden_time"],
			order_by="time asc",
		)

	def _workday(self) -> dict[str, Any]:
		return frappe.get_all(
			"Workday",
			filters={"employee": self.employee},
			fields=["name", "total_hours", "check_in_1", "check_out_1", "check_in_2"],
		)[0]

	def test_punches_without_a_workday_are_reported(self) -> None:
		self._punch("08:00:00", "IN")
		self._punch("12:00:00", "OUT")

		rows = self._rows()

		self.assertEqual([r["row_type"] for r in rows], ["group", "workday", "shift", "new_punch", "total"])
		group, workday, shift = rows[:3]
		self.assertEqual(group["label"], self.employee_name)
		self.assertEqual(group["issue_count"], 1)
		self.assertEqual(workday["status"], report.NO_WORKDAY)
		self.assertEqual(workday["label"], "Monday, March 1")
		self.assertEqual(
			(shift["label"], shift["check_in"], shift["check_out"], shift["hours"]),
			("Shift 1", "8:00 AM", "12:00 PM", 4.0),
		)
		self.assertEqual(rows[-1]["label"], "Total")

	def test_a_synced_day_is_ok_and_hidden_by_issues_only(self) -> None:
		self._punch("08:00:00", "IN")
		self._punch("12:00:00", "OUT")
		report.rebuild_workdays(frappe.as_json([{"employee": self.employee, "date": DATE}]))

		workday = next(r for r in self._rows() if r["row_type"] == "workday")
		self.assertEqual(workday["status"], report.OK)
		self.assertEqual(workday["hours"], 4.0)
		self.assertEqual(self._rows(issues_only=1), [])

	def test_issues_are_reported_in_priority_order(self) -> None:
		self._punch("08:00:00", "OUT")
		report.rebuild_workdays([{"employee": self.employee, "date": DATE}])
		# a second Workday for the same day, an OUT with no IN, and a punch with no log type
		frappe.get_doc(
			{"doctype": "Workday", "employee": self.employee, "date": DATE, "total_hours": 1}
		).db_insert()
		self._punch("09:00:00", "")

		workday = next(r for r in self._rows() if r["row_type"] == "workday")

		self.assertEqual(workday["status"], report.DUPLICATE_WORKDAY)
		self.assertIn("Missing Punch", workday["issues"])
		self.assertIn("Log Type Mismatch", workday["issues"])

	def test_rows_group_by_day(self) -> None:
		self._punch("08:00:00", "IN")

		rows = self._rows(group_by="Day")

		self.assertEqual(rows[0]["label"], "Monday, March 1")
		self.assertEqual(rows[0]["date"], DATE)
		self.assertEqual(rows[1]["label"], self.employee_name)

	def test_columns_follow_the_grouping(self) -> None:
		self.assertEqual(report.get_columns("Day")[0]["label"], "Day")
		self.assertEqual(report.get_columns()[0]["label"], "Employee")

	def test_add_checkin_picks_the_log_type_from_its_slot(self) -> None:
		report.add_checkin(self.employee, DATE, "08:00")
		report.add_checkin(self.employee, DATE, "12:30")

		checkins = self._checkins()
		self.assertEqual([c["log_type"] for c in checkins], ["IN", "OUT"])
		workday = self._workday()
		self.assertEqual(workday["check_in_1"], "8:00 AM")
		self.assertEqual(workday["check_out_1"], "12:30 PM")
		self.assertEqual(workday["total_hours"], 4.5)
		self.assertEqual({c["workday"] for c in checkins}, {workday["name"]})

	def test_update_checkin_moves_the_punch_and_keeps_the_original(self) -> None:
		name = self._punch("08:00:00", "IN")

		report.update_checkin(name, "07:45")

		checkin = self._checkins()[0]
		self.assertEqual(checkin["time"], datetime.datetime(2021, 3, 1, 7, 45))
		self.assertEqual(checkin["workday_override"], 1)
		self.assertEqual(checkin["overridden_time"], datetime.datetime(2021, 3, 1, 8))
		self.assertEqual(self._workday()["check_in_1"], "7:45 AM")

	def test_update_checkin_to_the_same_time_changes_nothing(self) -> None:
		name = self._punch("08:00:00", "IN")

		self.assertEqual(report.update_checkin(name, "08:00"), "No changes made")
		self.assertEqual(self._checkins()[0]["workday_override"], 0)

	def test_delete_checkins_resyncs_the_day(self) -> None:
		keep = self._punch("08:00:00", "IN")
		drop = self._punch("09:00:00", "OUT")
		late = self._punch("10:00:00", "IN")
		self._punch("12:00:00", "OUT")

		report.delete_checkins(frappe.as_json([drop]))

		checkins = self._checkins()
		self.assertEqual([c["name"] for c in checkins[:2]], [keep, late])
		# punches keep their log types: the 8:00 IN has lost its OUT and is a missed punch, and the
		# 10:00 to 12:00 shift still counts
		self.assertEqual([c["log_type"] for c in checkins], ["IN", "IN", "OUT"])
		self.assertEqual(self._workday()["total_hours"], 2.0)
		workday = next(r for r in self._rows() if r["row_type"] == "workday")
		self.assertEqual(workday["status"], report.MISSING_PUNCH)

	def test_editing_requires_write_access_to_workdays(self) -> None:
		frappe.set_user("Guest")
		try:
			with self.assertRaises(frappe.PermissionError):
				report.add_checkin(self.employee, DATE, "08:00")
		finally:
			frappe.set_user("Administrator")

	def test_set_punch_hours_moves_the_out_after_its_in(self) -> None:
		self._punch("08:00:00", "IN")
		out = self._punch("12:00:00", "OUT")

		report.set_punch_hours(out, cast(Any, "4.25"))

		checkin = self._checkins()[1]
		self.assertEqual(checkin["name"], out)
		self.assertEqual(checkin["time"], datetime.datetime(2021, 3, 1, 12, 15))
		self.assertEqual(checkin["workday_override"], 1)
		self.assertEqual(checkin["overridden_time"], datetime.datetime(2021, 3, 1, 12))
		workday = self._workday()
		self.assertEqual(workday["check_out_1"], "12:15 PM")
		self.assertEqual(workday["total_hours"], 4.25)

	def test_set_punch_hours_counts_from_the_in_it_pairs_with(self) -> None:
		self._punch("08:00:00", "IN")
		self._punch("12:00:00", "OUT")
		self._punch("13:00:00", "IN")
		out = self._punch("17:00:00", "OUT")

		report.set_punch_hours(out, 3.5)

		self.assertEqual(self._checkins()[3]["time"], datetime.datetime(2021, 3, 1, 16, 30))
		self.assertEqual(self._workday()["total_hours"], 7.5)

	def test_set_punch_hours_to_the_current_hours_changes_nothing(self) -> None:
		self._punch("08:00:00", "IN")
		out = self._punch("12:00:00", "OUT")

		self.assertEqual(report.set_punch_hours(out, 4), "No changes made")
		self.assertEqual(self._checkins()[1]["workday_override"], 0)

	def test_set_punch_hours_rejects_bad_hours_and_in_punches(self) -> None:
		check_in = self._punch("08:00:00", "IN")
		out = self._punch("12:00:00", "OUT")

		for hours in (0, -1, "0"):
			with self.subTest(hours=hours), self.assertRaisesRegex(frappe.ValidationError, "more than 0"):
				report.set_punch_hours(out, cast(Any, hours))
		# a value that isn't a number is turned away by the whitelisted float annotation
		with self.assertRaises(frappe.FrappeTypeError):
			report.set_punch_hours(out, cast(Any, "abc"))
		with self.assertRaisesRegex(frappe.ValidationError, "only be set on an OUT"):
			report.set_punch_hours(check_in, 4)
		self.assertEqual(
			[c["time"] for c in self._checkins()],
			[datetime.datetime(2021, 3, 1, 8), datetime.datetime(2021, 3, 1, 12)],
		)

	def test_set_punch_hours_keeps_the_punch_in_its_slot(self) -> None:
		self._punch("08:00:00", "IN")
		out = self._punch("12:00:00", "OUT")
		self._punch("13:00:00", "IN")

		# reaching the next punch would reorder the punches, and no shift is longer than the maximum
		with self.assertRaisesRegex(frappe.ValidationError, "after the next punch at 1:00 PM"):
			report.set_punch_hours(out, 5)
		with self.assertRaisesRegex(frappe.ValidationError, "longer than the maximum shift of 16 hours"):
			report.set_punch_hours(out, 16.5)
		self.assertEqual(self._checkins()[1]["time"], datetime.datetime(2021, 3, 1, 12))

	def test_set_punch_hours_runs_a_night_shift_past_midnight(self) -> None:
		"""Regression: the OUT stopped at midnight, so a night shift's hours couldn't be set."""
		self._punch("20:00:00", "IN")
		out = self._punch("22:00:00", "OUT")

		report.set_punch_hours(out, 10)

		self.assertEqual(self._checkins()[1]["time"], datetime.datetime(2021, 3, 2, 6))
		workday = self._workday()
		self.assertEqual((workday["check_out_1"], workday["total_hours"]), ("6:00 AM", 10.0))
		self.assertEqual(len(frappe.get_all("Workday", filters={"employee": self.employee})), 1)

	def test_set_punch_hours_needs_the_in_of_the_shift(self) -> None:
		out = self._punch("12:00:00", "OUT")

		with self.assertRaisesRegex(frappe.ValidationError, "no IN to count the hours from"):
			report.set_punch_hours(out, 4)

	def test_a_night_shift_is_listed_under_the_day_it_started(self) -> None:
		self._punch("22:00:00", "IN")
		out = self._punch("22:00:00", "OUT")
		frappe.db.set_value("Employee Checkin", out, "time", "2021-03-02 06:00:00")
		report.rebuild_workdays([{"employee": self.employee, "date": DATE}])

		rows = self._rows(to_date="2021-03-02")

		workday, shift = (r for r in rows if r["row_type"] in ("workday", "shift"))
		self.assertEqual((workday["date"], workday["status"], workday["hours"]), (DATE, report.OK, 8.0))
		self.assertEqual(
			(shift["check_in"], shift["check_out"], shift["hours"]), ("10:00 PM", "6:00 AM (+1)", 8.0)
		)
		# the next day has no shift of its own
		self.assertFalse([r for r in rows if r["row_type"] == "workday" and r["date"] == "2021-03-02"])

	def test_update_checkin_moves_a_night_shifts_out_after_its_in(self) -> None:
		self._punch("22:00:00", "IN")
		out = self._punch("23:00:00", "OUT")

		report.update_checkin(out, "05:30")

		self.assertEqual(self._checkins()[1]["time"], datetime.datetime(2021, 3, 2, 5, 30))
		self.assertEqual(self._workday()["total_hours"], 7.5)

	def test_add_checkin_on_the_next_date_closes_a_night_shift(self) -> None:
		report.add_checkin(self.employee, DATE, "22:00")
		report.add_checkin(self.employee, "2021-03-02", "06:00")

		self.assertEqual([c["log_type"] for c in self._checkins()], ["IN", "OUT"])
		workdays = frappe.get_all(
			"Workday", filters={"employee": self.employee}, fields=["date", "total_hours"]
		)
		self.assertEqual([(str(w.date), w.total_hours) for w in workdays], [(DATE, 8.0)])

	def test_set_punch_hours_requires_write_access_to_workdays(self) -> None:
		self._punch("08:00:00", "IN")
		out = self._punch("12:00:00", "OUT")

		frappe.set_user("Guest")
		try:
			with self.assertRaises(frappe.PermissionError):
				report.set_punch_hours(out, 5)
		finally:
			frappe.set_user("Administrator")
		self.assertEqual(self._checkins()[1]["time"], datetime.datetime(2021, 3, 1, 12))

	def _shift_rows(self, **filters: Any) -> list[dict[str, Any]]:
		return [r for r in self._rows(**filters) if r["row_type"] == "shift"]

	def _punch_on(self, date: str, time: str, log_type: str) -> str:
		name = self._punch(time, log_type)
		frappe.db.set_value("Employee Checkin", name, "time", f"{date} {time}")
		return name

	def test_each_shift_is_one_row(self) -> None:
		names = [
			self._punch("08:00:00", "IN"),
			self._punch("12:00:00", "OUT"),
			self._punch("13:00:00", "IN"),
			self._punch("17:30:00", "OUT"),
		]

		first, second = self._shift_rows()

		self.assertEqual([first["check_in_name"], first["check_out_name"]], names[:2])
		self.assertEqual([second["check_in_name"], second["check_out_name"]], names[2:])
		self.assertEqual((second["label"], second["hours"]), ("Shift 2", 4.5))
		self.assertEqual((second["check_in_value"], second["check_out_value"]), ("13:00", "17:30"))

	def test_a_missed_punch_leaves_its_half_blank(self) -> None:
		self._punch("08:00:00", "OUT")
		self._punch("09:00:00", "IN")

		lone_out, lone_in = self._shift_rows()

		self.assertEqual(
			(lone_out["check_in"], lone_out["check_in_name"], lone_out["check_out"], lone_out["hours"]),
			("", "", "8:00 AM", None),
		)
		self.assertEqual(
			(lone_in["check_in"], lone_in["check_out"], lone_in["check_out_name"], lone_in["hours"]),
			("9:00 AM", "", "", None),
		)

	def test_source_names_each_device_once(self) -> None:
		check_in = self._punch("08:00:00", "IN")
		check_out = self._punch("12:00:00", "OUT")
		frappe.db.set_value("Employee Checkin", check_in, "device_id", "Scanner")
		self.assertEqual(self._shift_rows()[0]["device_id"], "Scanner")

		frappe.db.set_value("Employee Checkin", check_out, "device_id", "Scanner")
		self.assertEqual(self._shift_rows()[0]["device_id"], "Scanner")

		frappe.db.set_value("Employee Checkin", check_out, "device_id", "Form")
		self.assertEqual(self._shift_rows()[0]["device_id"], "Scanner / Form")

	def test_deleting_one_half_keeps_the_other(self) -> None:
		check_in = self._punch("08:00:00", "IN")
		out = self._punch("12:00:00", "OUT")

		report.delete_checkins([out])

		(shift,) = self._shift_rows()
		self.assertEqual((shift["check_in_name"], shift["check_out"]), (check_in, ""))
		workday = next(r for r in self._rows() if r["row_type"] == "workday")
		self.assertEqual(workday["status"], report.MISSING_PUNCH)

	def test_add_checkin_uses_the_log_type_it_is_given(self) -> None:
		self._punch("08:00:00", "IN")

		report.add_checkin(self.employee, DATE, "13:00", log_type="IN")

		self.assertEqual([c["log_type"] for c in self._checkins()], ["IN", "IN"])
		with self.assertRaises(frappe.FrappeTypeError):
			report.add_checkin(self.employee, DATE, "14:00", log_type=cast(Any, "LUNCH"))

	def test_add_missing_punch_adds_the_out(self) -> None:
		check_in = self._punch("08:00:00", "IN")
		self._punch("13:00:00", "IN")

		report.add_missing_punch(check_in, "12:00")

		checkins = self._checkins()
		self.assertEqual([c["log_type"] for c in checkins], ["IN", "OUT", "IN"])
		self.assertEqual(checkins[1]["time"], datetime.datetime(2021, 3, 1, 12))
		self.assertEqual(self._shift_rows()[0]["hours"], 4.0)

	def test_add_missing_punch_adds_a_night_shifts_out_after_midnight(self) -> None:
		check_in = self._punch("22:00:00", "IN")

		report.add_missing_punch(check_in, "06:00")

		self.assertEqual(self._checkins()[1]["time"], datetime.datetime(2021, 3, 2, 6))
		self.assertEqual(self._shift_rows()[0]["check_out"], "6:00 AM (+1)")
		self.assertEqual(self._workday()["total_hours"], 8.0)

	def test_add_missing_punch_adds_the_in(self) -> None:
		out = self._punch("12:00:00", "OUT")

		report.add_missing_punch(out, "08:00")

		checkin = self._checkins()[0]
		self.assertEqual((checkin["time"], checkin["log_type"]), (datetime.datetime(2021, 3, 1, 8), "IN"))
		self.assertEqual(self._workday()["total_hours"], 4.0)

	def test_add_missing_punch_adds_an_in_the_day_before(self) -> None:
		"""An older IN, too long ago for the OUT, is still open at the new IN: it must not become an OUT."""
		self._punch("08:00:00", "IN")
		out = self._punch_on("2021-03-02", "06:00:00", "OUT")

		report.add_missing_punch(out, "22:00")

		checkins = self._checkins()
		self.assertEqual([c["log_type"] for c in checkins], ["IN", "IN", "OUT"])
		self.assertEqual(checkins[1]["time"], datetime.datetime(2021, 3, 1, 22))
		self.assertEqual([r["hours"] for r in self._shift_rows()], [None, 8.0])

	def test_add_missing_punch_refuses_a_punch_that_would_not_pair(self) -> None:
		check_in = self._punch("08:00:00", "IN")
		with self.assertRaisesRegex(frappe.ValidationError, "longer than the maximum shift"):
			report.add_missing_punch(check_in, "07:00")

		late_in = self._punch("13:00:00", "IN")
		with self.assertRaisesRegex(frappe.ValidationError, "over another punch at 1:00 PM"):
			report.add_missing_punch(check_in, "14:00")

		report.add_missing_punch(late_in, "17:00")
		with self.assertRaisesRegex(frappe.ValidationError, "not missing a punch"):
			report.add_missing_punch(late_in, "18:00")
		self.assertEqual(len(self._checkins()), 3)

	def test_add_missing_punch_requires_write_access_to_workdays(self) -> None:
		check_in = self._punch("08:00:00", "IN")

		frappe.set_user("Guest")
		try:
			with self.assertRaises(frappe.PermissionError):
				report.add_missing_punch(check_in, "12:00")
		finally:
			frappe.set_user("Administrator")
		self.assertEqual(len(self._checkins()), 1)
