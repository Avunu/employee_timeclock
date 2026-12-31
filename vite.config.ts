// Copyright (c) 2026, Avunu LLC and contributors
// For license information, please see license.txt

import { defineConfig } from "vite";
import autoprefixer from "autoprefixer";
import Vue from "@vitejs/plugin-vue";
import Icons from "unplugin-icons/vite";
import IconsResolver from "unplugin-icons/resolver";
import Components from "unplugin-vue-components/vite";
import { resolve, dirname } from "path";
import { fileURLToPath } from "url";
import { existsSync, realpathSync } from "fs";
import { createRequire } from "module";
import type { Plugin, ResolvedConfig } from "vite";

// frappe-ui's components declare props with imported types, which Vue's SFC compiler resolves
// through TypeScript's JS API. The app's `typescript` is the native TS 7 build, which has none, so
// point the compiler at the TS 6 copy (the `typescript6` alias), the same instance plugin-vue loads.
const require = createRequire(import.meta.url);
require("vue/compiler-sfc").registerTS(() => require("typescript6"));

// Tailwind is frappe-ui's peer dependency (tailwindcss >=3.4.2 <4), not a direct one of this app, so
// load its PostCSS plugins from frappe-ui's own install, the same copy its preset comes from.
const requireFromFrappeUI = createRequire(import.meta.resolve("frappe-ui"));
const tailwindcss = requireFromFrappeUI("tailwindcss");
const nesting = requireFromFrappeUI("tailwindcss/nesting");

const __filename = fileURLToPath(import.meta.url);
const __dirname = dirname(__filename);

// Where a package is installed for the files in `from`: the nearest node_modules above it. pnpm links
// packages into node_modules, and a package's own dependencies are beside its real folder.
function packageRoot(pkg: string, from: string): string | undefined {
	for (let dir = from; ; dir = dirname(dir)) {
		const link = resolve(dir, "node_modules", pkg);
		if (existsSync(link)) return realpathSync(link);
		if (dir === dirname(dir)) return undefined;
	}
}

// @tiptap v3 ships source-only (no dist/). This plugin resolves all @tiptap/*
// imports to their TypeScript source so Rolldown can compile them directly.
function tiptapSourcePlugin(): Plugin {
	return {
		name: "tiptap-source-resolve",
		enforce: "pre",
		resolveId(id, importer) {
			if (!id.startsWith("@tiptap/")) return;
			const m = id.match(/^(@tiptap\/[^/]+)(\/.*)?$/);
			if (!m) return;
			const [, pkg, subpath] = m;
			const pkgRoot = packageRoot(pkg, __dirname) ?? (importer && packageRoot(pkg, dirname(importer)));
			if (!pkgRoot) return;
			const hasSrc = existsSync(resolve(pkgRoot, "src"));
			const srcRoot = hasSrc ? resolve(pkgRoot, "src") : pkgRoot;
			if (subpath) {
				const candidate = resolve(srcRoot, subpath.slice(1));
				if (existsSync(`${candidate}.ts`)) return `${candidate}.ts`;
				const index = resolve(candidate, "index.ts");
				if (existsSync(index)) return index;
			} else {
				const index = resolve(srcRoot, "index.ts");
				if (existsSync(index)) return index;
			}
		},
	};
}

function frappeNotifyPlugin(changedFiles: string[]): Plugin {
	let isFirstBuild = true;
	let resolvedConfig: ResolvedConfig;

	return {
		name: "frappe-notify",
		configResolved(config) {
			resolvedConfig = config;
		},
		closeBundle() {
			const isWatch = !!resolvedConfig?.build?.watch;

			if (isFirstBuild) {
				isFirstBuild = false;
				return;
			}

			if (isWatch) notifyFrappeReload(changedFiles);
		},
	};
}

async function notifyFrappeReload(changedFiles: string[]) {
	try {
		const redisUrl = process.env.FRAPPE_REDIS_QUEUE || "redis://localhost:13000";
		const { createClient } = await import("@redis/client");
		const client = createClient({ url: redisUrl });

		await client.connect();
		await client.publish(
			"events",
			JSON.stringify({
				event: "build_event",
				message: {
					success: true,
					changed_files: changedFiles,
					live_reload: true,
				},
			}),
		);
		await client.disconnect();
	} catch (error) {
		console.log(`🔄 ${changedFiles.join(", ")} rebuilt - please refresh your browser manually`);
		console.warn("⚠️  Could not connect to Redis for live reload:", (error as Error).message);
	}
}

// Get the SPA to build from the environment. The kiosks are React, built by frappe's esbuild from
// public/js/*.bundle.ts, so the old Vue job tracker (/job_timeclock_vue) is the only one left here.
const appName = process.env.VITE_APP || "job_timeclock";

interface AppConfig {
	/** The bundle name: the build writes `<bundle>.bundle.[hash].js|css`, which the `www` page loads by
	 * that name through `bundled_asset`. Not `timeclock`, so it stays apart from the bundles esbuild builds for the app. */
	bundle: string;
	entry: string;
	srcDir: string;
}

// Map of app configurations
// Source: public/js/<app>  |  Output: public/dist/{js,css}/<bundle>.bundle.[hash].*
const appConfigs: Record<string, AppConfig> = {
	job_timeclock: {
		bundle: "job_timeclock_vue",
		entry: "job_timeclock.ts",
		srcDir: "employee_timeclock/public/js/job_timeclock",
	},
};

const config = appConfigs[appName];
if (!config) {
	throw new Error(`Unknown app: ${appName}. Valid apps: ${Object.keys(appConfigs).join(", ")}`);
}

export default defineConfig({
	plugins: [
		tiptapSourcePlugin(),
		Vue(),
		Icons({
			compiler: "vue3",
			autoInstall: true,
		}),
		Components({
			dts: true,
			resolvers: [IconsResolver()],
		}),
		frappeNotifyPlugin([`${config.bundle}.bundle.js`]),
	],
	define: {
		"process.env.NODE_ENV": JSON.stringify("production"),
	},
	css: {
		// Set here and not in a postcss.config file: PostCSS looks for one in every folder above, so the
		// frontends of the apps in this repo's bench would build with it too.
		postcss: {
			plugins: [nesting(), tailwindcss({ config: resolve(__dirname, "tailwind.config.ts") }), autoprefixer()],
		},
	},
	build: {
		outDir: resolve(__dirname, "employee_timeclock/public/dist"),
		// esbuild's bundles and the other SPA's build live here too
		emptyOutDir: false,
		// one manifest per SPA, so the second build does not overwrite the first's;
		// scripts/vite-register.mjs reads every .vite/manifest*.json
		manifest: `.vite/manifest.${appName}.json`,
		target: "es2020",
		minify: true,
		lib: {
			entry: resolve(__dirname, config.srcDir, config.entry),
			formats: ["es"],
		},
		rolldownOptions: {
			output: {
				entryFileNames: `js/${config.bundle}.bundle.[hash].js`,
				chunkFileNames: `js/${config.bundle}-[name]-[hash].js`,
				assetFileNames: `css/${config.bundle}.bundle.[hash][extname]`,
			},
		},
		sourcemap: true,
	},
	resolve: {
		alias: {
			"@": resolve(__dirname, config.srcDir),
		},
	},
});
