// Takes the screenshots of the harness with a headless Chromium and measures how far the page moves between
// bank transactions. One browser, closed when the run ends; nothing keeps running.
//
//   node shoot.mjs --out <folder> [--assets <sites/assets>] [--lang de,en] [--sizes 1800x916,1440x900]
//                  [--only overview,chosen] [--delay 150] [--chromium <path>]
import { execFileSync } from "node:child_process";
import { access, mkdir, writeFile } from "node:fs/promises";
import path from "node:path";
import { chromium } from "playwright-core";
import { build_bundle } from "./build.mjs";
import { serve } from "./serve.mjs";

function option(name, fallback = null) {
	const at = process.argv.indexOf(name);
	return at === -1 ? fallback : process.argv[at + 1];
}

const OUT = option("--out");
if (!OUT) throw new Error("--out <folder> is required; the screenshots do not belong in the repository");
const LANGUAGES = option("--lang", "de,en").split(",");
const SIZES = option("--sizes", "1800x916,1440x900,1280x720").split(",").map((size) => size.split("x").map(Number));
const ONLY = option("--only") ? option("--only").split(",") : null;
const DELAY = option("--delay", "0");

const ROW = (number) => `ACC-BTN-2027-${String(number).padStart(5, "0")}`;
// The rows the jump between bank transactions is measured on: all open, with candidates and without a note,
// from a short text to the longest, of a bank account and of a payment service.
const MEASURED = [1, 3, 4, 5, 13];
const HEADING = ".bankbote-detail-drop > .bankbote-heading";

async function settled(page) {
	await page.waitForFunction(() => {
		const store = window.harness.store;
		return store && store.list_state === "ready" && ["ready", "idle"].includes(store.detail_state);
	});
	await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))));
}

async function show(page, number, group = "candidate_found") {
	await page.evaluate((code) => window.harness.store.group !== code && window.harness.store.open_group(code), group);
	await settled(page);
	await page.evaluate((name) => window.harness.store.open(name, { focus: "list" }), ROW(number));
	await settled(page);
	await page.waitForTimeout(150);
}

// Each scenario brings the page into a state worth looking at; the name becomes part of the file name.
const SCENARIOS = {
	overview: async (page) => show(page, 1),
	"long-text": async (page) => show(page, 3),
	"long-text-open": async (page) => {
		await show(page, 3);
		const toggle = page.locator(".bankbote-facts [aria-expanded=false].bankbote-more");
		if (await toggle.count()) await toggle.first().click();
	},
	twenty: async (page) => {
		await show(page, 4);
		await page.evaluate(() => (window.harness.store.show_more = true));
	},
	"twenty-chosen": async (page) => {
		await show(page, 4);
		await page.keyboard.press("ArrowRight");
		await page.keyboard.press("3");
		await page.waitForTimeout(200);
	},
	chosen: async (page) => {
		await show(page, 2);
		await page.keyboard.press("ArrowRight");
		await page.keyboard.press("1");
		await page.waitForTimeout(200);
	},
	paypal: async (page) => show(page, 5),
	transfer: async (page) => show(page, 7),
	duplicate: async (page) => show(page, 28),
	proposal: async (page) => show(page, 34, "proposal"),
	nothing: async (page) => show(page, 15, "nothing_found"),
	unknown: async (page) => show(page, 41, "nothing_found"),
	pending: async (page) => show(page, 40, "nothing_found"),
	capture: async (page) => {
		await show(page, 40, "nothing_found");
		await page.evaluate(() => window.harness.store.open_capture());
		await page.waitForTimeout(200);
	},
	"capture-filled": async (page) => {
		await show(page, 18, "nothing_found");
		await page.evaluate(() => window.harness.store.open_capture());
		await page.waitForTimeout(1200);
	},
	"capture-filled-foot": async (page) => {
		await show(page, 18, "nothing_found");
		await page.evaluate(() => window.harness.store.open_capture());
		await page.waitForTimeout(1200);
		await page.evaluate(() => document.querySelector(".bankbote-capture .bankbote-form-buttons").scrollIntoView({ block: "end" }));
	},
	partly: async (page) => show(page, 32, "partly"),
	held: async (page) => show(page, 30, "held"),
	reserved: async (page) => show(page, 31, "reserved"),
	marked: async (page) => {
		await show(page, 1);
		for (const number of [1, 2, 7]) await page.evaluate((name) => window.harness.store.toggle_mark(name), ROW(number));
	},
	large: async (page) => {
		await show(page, 2);
		await page.keyboard.press("v");
		await page.waitForTimeout(400);
	},
	resized: async (page) => {
		await show(page, 3);
		for (const [index, distance] of [[0, 90], [1, -140]]) {
			const handle = page.locator(".bankbote-panes [role=separator]").nth(index);
			if (!(await handle.count())) continue;
			const box = await handle.boundingBox();
			await page.mouse.move(box.x + box.width / 2, box.y + 80);
			await page.mouse.down();
			await page.mouse.move(box.x + box.width / 2 + distance, box.y + 90, { steps: 8 });
			await page.mouse.up();
		}
	},
};

// Where the heading of the candidates stands for each of the measured rows, and how tall the rows of the
// list are; the spread is what a person sees move.
async function measure(page, folder, prefix) {
	const tops = {};
	for (const number of MEASURED) {
		await show(page, number);
		const heading = page.locator(HEADING).first();
		const pane = await page.locator(".bankbote-detail").boundingBox();
		// Within the pane, so that a window that scrolled with the list does not count.
		tops[ROW(number)] = Math.round((await heading.boundingBox()).y - pane.y);
		await page.screenshot({
			path: path.join(folder, `${prefix}-jump-${number}.png`),
			clip: { x: pane.x, y: pane.y, width: pane.width, height: Math.min(pane.height, 460) },
		});
	}
	const heights = await page.locator(".bankbote-row").evaluateAll((rows) => rows.map((row) => Math.round(row.getBoundingClientRect().height)));
	const columns = await page
		.locator(".bankbote-panes > .bankbote-pane, .bankbote-panes > .bankbote-middle")
		.evaluateAll((panes) => panes.map((pane) => Math.round(pane.getBoundingClientRect().width)));
	const values = Object.values(tops);
	return {
		heading_top: tops,
		heading_spread: Math.max(...values) - Math.min(...values),
		row_heights: { min: Math.min(...heights), max: Math.max(...heights), count: heights.length },
		columns,
	};
}

function find_chromium() {
	const given = option("--chromium") || process.env.CHROMIUM;
	if (given) return given;
	return execFileSync("which", ["chromium"], { encoding: "utf8" }).trim();
}

await access(new URL("./dist/fixtures.json", import.meta.url)).catch(() => {
	throw new Error("dist/fixtures.json is missing: write the fixtures first, see README.md");
});
await build_bundle();
await mkdir(OUT, { recursive: true });
const server = await serve({ assets: option("--assets") });
const browser = await chromium.launch({ executablePath: find_chromium(), headless: true });
const measurements = {};
try {
	for (const [width, height] of SIZES) {
		for (const language of LANGUAGES) {
			const prefix = `${language}-${width}x${height}`;
			const context = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: 1, locale: language });
			const page = await context.newPage();
			page.on("pageerror", (error) => console.error(`[${prefix}] ${error.message}`));
			page.on("response", (response) => {
				// One image of the fixtures is missing on purpose, to see what the page draws instead.
				if (response.status() >= 400 && !response.url().endsWith("brand-missing.svg")) {
					console.error(`[${prefix}] ${response.status()} ${response.url()}`);
				}
			});
			await page.goto(`${server.url}?lang=${language}&delay=${DELAY}`);
			await page.waitForSelector("body[data-harness=ready]");
			await settled(page);
			// Every scenario starts from a page that remembers nothing of the one before.
			const fresh = async () => {
				await page.evaluate(() => window.localStorage.clear());
				await page.reload();
				await page.waitForSelector("body[data-harness=ready]");
				await settled(page);
			};
			for (const [name, run] of Object.entries(SCENARIOS)) {
				if (ONLY && !ONLY.includes(name)) continue;
				await fresh();
				await run(page);
				await page.screenshot({ path: path.join(OUT, `${prefix}-${name}.png`) });
			}
			if (!ONLY || ONLY.includes("measure")) {
				await fresh();
				measurements[prefix] = await measure(page, OUT, prefix);
			}
			await context.close();
		}
	}
} finally {
	await browser.close();
	await server.close();
}
if (Object.keys(measurements).length) {
	await writeFile(path.join(OUT, "measurements.json"), `${JSON.stringify(measurements, null, "\t")}\n`);
	for (const [prefix, found] of Object.entries(measurements)) {
		console.log(`${prefix}: heading of the candidates moves ${found.heading_spread}px; rows ${found.row_heights.min}–${found.row_heights.max}px; columns ${found.columns.join(" / ")}`);
	}
}
