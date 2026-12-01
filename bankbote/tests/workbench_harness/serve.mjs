// Serves the harness on this machine only: the page, the built bundle, the fixtures and their files, the German
// rows and the page script of the app. With --assets <sites/assets of a bench> the desk's own style sheet and
// icons replace the stand-ins.
import { createReadStream, existsSync } from "node:fs";
import { readFile, stat } from "node:fs/promises";
import http from "node:http";
import path from "node:path";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const APP = path.resolve(HERE, "../..");
const TYPES = {
	".html": "text/html; charset=utf-8",
	".js": "text/javascript; charset=utf-8",
	".css": "text/css; charset=utf-8",
	".json": "application/json; charset=utf-8",
	".csv": "text/csv; charset=utf-8",
	".svg": "image/svg+xml",
	".png": "image/png",
	".pdf": "application/pdf",
	".woff2": "font/woff2",
};
// The icon sprites the desk includes on every page (app_include_icons of Frappe 16).
const DESK_ICONS = ["lucide/icons.svg", "timeless/icons.svg", "espresso/icons.svg"];

function inside(folder, name) {
	const file = path.resolve(folder, `.${path.posix.normalize(`/${name}`)}`);
	return file.startsWith(folder) ? file : null;
}

async function desk(assets) {
	if (!assets) return { styles: ["/desk.css"], icons: ["/icons.svg"] };
	const built = JSON.parse(await readFile(path.join(assets, "assets.json"), "utf8"));
	return {
		styles: [built["desk.bundle.css"], "/frame.css"],
		icons: DESK_ICONS.map((sprite) => `/assets/frappe/icons/${sprite}`),
	};
}

function locate(address, assets, query = new URLSearchParams()) {
	if (address === "/") return path.join(HERE, "index.html");
	if (address === "/translations/de.csv") return path.join(APP, "translations", "de.csv");
	if (address === "/page/reconciliation_workbench.js") {
		return path.join(APP, "bankbote_reconciliation/page/reconciliation_workbench/reconciliation_workbench.js");
	}
	if (address.startsWith("/files/")) return inside(path.join(HERE, "dist", "files"), address.slice("/files/".length));
	if (address.startsWith("/assets/")) return assets ? inside(assets, address.slice("/assets/".length)) : null;
	// The print of a sales invoice is drawn for it; any other document without a file prints as the invented invoice.
	if (address.startsWith("/api/method/frappe.utils.print_format.download_pdf")) {
		const name = query.get("doctype") === "Sales Invoice" ? query.get("name") : null;
		const own = name && inside(path.join(HERE, "dist", "files", "print"), `${name}.pdf`);
		return own && existsSync(own) ? own : path.join(HERE, "dist", "files", "invoice-4711.pdf");
	}
	return inside(HERE, address);
}

export function serve({ assets = null, port = 0 } = {}) {
	const folder = assets ? path.resolve(assets) : null;
	const server = http.createServer(async (request, response) => {
		const address = decodeURIComponent(new URL(request.url, "http://localhost").pathname);
		try {
			if (address === "/desk.json") {
				response.writeHead(200, { "Content-Type": TYPES[".json"] });
				response.end(JSON.stringify(await desk(folder)));
				return;
			}
			if (address.startsWith("/app/")) {
				response.writeHead(200, { "Content-Type": TYPES[".html"] });
				response.end("<!doctype html><title>Harness</title><p>The harness opens no form.</p>");
				return;
			}
			const file = locate(address, folder, new URL(request.url, "http://localhost").searchParams);
			if (!file || !(await stat(file)).isFile()) throw new Error("not found");
			response.writeHead(200, { "Content-Type": TYPES[path.extname(file)] || "application/octet-stream", "Cache-Control": "no-store" });
			createReadStream(file).pipe(response);
		} catch (error) {
			response.writeHead(404, { "Content-Type": "text/plain" });
			response.end("Not found");
		}
	});
	return new Promise((resolve) => {
		server.listen(port, "127.0.0.1", () => {
			resolve({ url: `http://127.0.0.1:${server.address().port}/`, close: () => new Promise((done) => server.close(done)) });
		});
	});
}

function option(name) {
	const at = process.argv.indexOf(name);
	return at === -1 ? null : process.argv[at + 1];
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
	const running = await serve({ assets: option("--assets"), port: Number(option("--port") || 8765) });
	console.log(`${running.url}?lang=de   (Ctrl+C stops it)`);
}
