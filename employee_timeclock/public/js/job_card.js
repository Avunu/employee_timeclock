// Copyright (c) 2026, Avunu LLC and contributors
// For license information, please see license.txt

frappe.ui.form.on("Job Card", {
	setup_time_logs_columns: function (frm) {
		const time_logs = /** @type {import("frappe-types").ControlTable | undefined} */ (
			frm.fields_dict.time_logs
		);
		const time_logs_grid = time_logs?.grid;
		if (time_logs_grid) {
			/** @param {import("frappe-types").Grid} grid */
			time_logs_grid.df.on_setup = function (grid) {
				grid.setup_user_defined_columns = function () {
					const is_machine_time = frm.doc.is_machine_time;
					const columns = [
						frappe.meta.get_docfield("Job Card Time Log", is_machine_time ? "machine_operator" : "employee"),
						frappe.meta.get_docfield("Job Card Time Log", "from_time"),
						frappe.meta.get_docfield("Job Card Time Log", "to_time"),
						frappe.meta.get_docfield("Job Card Time Log", "time_in_mins"),
					]
						.filter((df) => df != null)
						.map((df) => {
							df.in_list_view = 1;
							df.columns = df.columns || 2;
							return df;
						});
					this.user_defined_columns = /** @type {import("frappe-types").GridDocField[]} */ (columns);
				};
			};
			time_logs_grid.refresh();
		}
	},
	setup: function (frm) {
		frm.trigger("setup_time_logs_columns");
	},
	refresh: function (frm) {
		frm.trigger("setup_time_logs_columns");
	},
});
