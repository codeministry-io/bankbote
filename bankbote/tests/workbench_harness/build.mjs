// Builds the bundle of the Reconciliation Workbench for the harness from the real entry of the app, with the
// same esbuild and Vue versions as Frappe 16: dist/workbench.js and, from the styles of the components,
// dist/workbench.css. Nothing of the app is copied or changed.
import { build } from "esbuild";
import { createHash } from "node:crypto";
import { readFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { compileScript, compileStyle, parse } from "vue/compiler-sfc";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const BUNDLE = path.resolve(HERE, "../../public/js/reconciliation_workbench");

// A single-file component becomes a module with its template compiled into it and one style sheet per
// <style> block, which esbuild bundles like any other style sheet.
const components = {
	name: "components",
	setup(builder) {
		const styles = new Map();
		builder.onLoad({ filter: /\.vue$/ }, async (file) => {
			const source = await readFile(file.path, "utf8");
			const id = createHash("sha256").update(file.path).digest("hex").slice(0, 8);
			const { descriptor, errors } = parse(source, { filename: file.path });
			if (errors.length) return { errors: errors.map((error) => ({ text: String(error) })) };
			const script = compileScript(descriptor, { id, inlineTemplate: true });
			const imports = descriptor.styles.map((style, index) => {
				const compiled = compileStyle({ source: style.content, filename: file.path, id, scoped: style.scoped });
				const name = `${file.path}?style=${index}`;
				styles.set(name, compiled.code);
				return `import ${JSON.stringify(name)};`;
			});
			return { contents: `${imports.join("\n")}\n${script.content}`, loader: "js", resolveDir: path.dirname(file.path) };
		});
		builder.onResolve({ filter: /\?style=\d+$/ }, (found) => ({ path: found.path, namespace: "component-style" }));
		builder.onLoad({ filter: /.*/, namespace: "component-style" }, (file) => ({
			contents: styles.get(file.path),
			loader: "css",
		}));
	},
};

export async function build_bundle({ minify = false } = {}) {
	await build({
		entryPoints: [path.join(BUNDLE, "reconciliation_workbench.bundle.js")],
		outfile: path.join(HERE, "dist", "workbench.js"),
		bundle: true,
		format: "iife",
		target: "es2017",
		minify,
		sourcemap: "inline",
		logLevel: "warning",
		nodePaths: [path.join(HERE, "node_modules")],
		define: {
			__VUE_OPTIONS_API__: "true",
			__VUE_PROD_DEVTOOLS__: "false",
			__VUE_PROD_HYDRATION_MISMATCH_DETAILS__: "false",
			"process.env.NODE_ENV": '"production"',
		},
		plugins: [components],
	});
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
	await build_bundle({ minify: process.argv.includes("--minify") });
}
