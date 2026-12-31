// Copyright (c) 2026, Avunu LLC and contributors
// For license information, please see license.txt

import { createRequire } from "node:module";

// Tailwind is frappe-ui's peer dependency (tailwindcss >=3.4.2 <4), not a direct one of this app, so
// load it from frappe-ui's install, the same copy its preset comes from.
const requireFromFrappeUI = createRequire(require.resolve("./node_modules/frappe-ui/tailwind/preset.js"));
const defaultTheme = requireFromFrappeUI("tailwindcss/defaultTheme");

const config = {
	presets: [require("./node_modules/frappe-ui/tailwind/preset.js")],
	content: [
		"./employee_timeclock/public/js/**/*.{html,vue,js,ts,jsx,tsx}",
		"./employee_timeclock/www/**/*.{html,vue,js,ts,jsx,tsx}",
		"./node_modules/frappe-ui/src/components/**/*.{vue,js,ts,jsx,tsx}",
	],
	theme: {
		extend: {
			// frappe-ui's plugin replaces the entire fontSize scale with its own tokens;
			// restore Tailwind's defaults so standard classes like text-4xl still work.
			fontSize: defaultTheme.fontSize,
		},
	},
	plugins: [],
};

export default config;
