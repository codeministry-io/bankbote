// Takes the pictures of the README from the harness: German, light, in a window of 1600 × 1000 pixels, so that the
// document stands beside the booking, cut to the page itself (or to the large view where it is open) without the
// stand-in of the desk's sidebar and the room the desk leaves on the right, and brought down to 256 colours with
// pngquant. One browser, closed when the run
// ends; nothing keeps running. Writes to docs/bilder unless --out names another folder.
//
//   node readme.mjs [--out <folder>] [--chromium <path>] [--pngquant <path>]
import { execFileSync } from "node:child_process";
import { access, mkdir, unlink } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright-core";
import { build_bundle } from "./build.mjs";
import { serve } from "./serve.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));

function option(name, fallback = null) {
	const at = process.argv.indexOf(name);
	return at === -1 ? fallback : process.argv[at + 1];
}

function tool(name, variable) {
	return option(`--${name}`) || process.env[variable] || execFileSync("which", [name], { encoding: "utf8" }).trim();
}

const OUT = path.resolve(option("--out", path.join(HERE, "..", "..", "..", "docs", "bilder")));
const WIDTH = 1600;
const HEIGHT = 1000;
const ROW = (number) => `ACC-BTN-2027-${String(number).padStart(5, "0")}`;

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
	await page.waitForTimeout(300);
}

async function keys(page, ...pressed) {
	for (const key of pressed) {
		await page.keyboard.press(key);
		await page.waitForTimeout(250);
	}
	await settled(page);
	await page.waitForTimeout(600);
}

// The page itself, from its left edge to the right edge of its panes, or the large view where it is open; whole
// pixels, so that the same page gives the same picture.
async function picture_box(page) {
	return page.evaluate(() => {
		const focus = document.querySelector(".bankbote-focus");
		if (focus) {
			const box = focus.getBoundingClientRect();
			return { x: Math.floor(box.left), y: Math.floor(box.top), width: Math.ceil(box.width), height: Math.ceil(box.height) };
		}
		const content = document.querySelector("#page-reconciliation-workbench").getBoundingClientRect();
		const panes = document.querySelector(".bankbote-panes").getBoundingClientRect();
		const left = Math.floor(content.left);
		return { x: left, y: 0, width: Math.ceil(panes.right) + 16 - left, height: window.innerHeight };
	});
}

// One picture each: the file name under docs/bilder and how the page gets there.
const PICTURES = {
	// A payment with one clear candidate, the matched number marked in its text, the print of the invoice beside.
	"abgleich-ein-kandidat": async (page) => show(page, 1),
	// One payment for two invoices of a supplier: both chosen, the sum meets the bank amount, the e-invoice beside.
	"abgleich-zwei-rechnungen": async (page) => {
		await show(page, 2);
		await keys(page, "ArrowRight", "1", "2");
	},
	// A receipt captured beside its document: a line per position, each with its tax rate, and what would be booked.
	"abgleich-beleg-erfassen": async (page) => {
		await show(page, 42, "nothing_found");
		await page.evaluate(() => window.harness.store.open_capture());
		await page.waitForTimeout(1500);
		await page.evaluate(() => {
			document.querySelector(".bankbote-capture").scrollIntoView({ block: "start" });
			window.scrollTo(0, 0);
		});
		await page.waitForTimeout(300);
	},
	// A payment less the early payment discount after the discount's last day: the invoice chosen, the preview
	// books a partial payment and offers the discount for the person to take on the other party's acceptance.
	"abgleich-skonto-nach-frist": async (page) => {
		await show(page, 43);
		await keys(page, "ArrowRight", "1");
		await page.evaluate(() => {
			document.querySelector(".bankbote-preview").scrollIntoView({ block: "start" });
			window.scrollTo(0, 0);
		});
		await page.waitForTimeout(300);
	},
	// The data of an e-invoice, large: parties, lines, the VAT breakdown at two rates and the totals.
	"abgleich-e-rechnung": async (page) => {
		await show(page, 2);
		await keys(page, "ArrowRight", "1", "v");
	},
	// Rows without a candidate with the brand and category icons of their counterparties; a bank fee booked with
	// one key, its voucher previewed before it is posted.
	"abgleich-ohne-kandidat": async (page) => {
		await show(page, 33, "nothing_found");
		await keys(page, "ArrowRight", "g");
	},
};

const pngquant = tool("pngquant", "PNGQUANT");
await access(path.join(HERE, "dist", "fixtures.json")).catch(() => {
	throw new Error("dist/fixtures.json is missing: write the fixtures first, see README.md");
});
await build_bundle();
await mkdir(OUT, { recursive: true });
const server = await serve();
// Raster on the processor, in one thread, so that edges are drawn the same in every run.
const browser = await chromium.launch({
	executablePath: tool("chromium", "CHROMIUM"),
	headless: true,
	args: ["--disable-gpu", "--num-raster-threads=1", "--force-color-profile=srgb", "--disable-partial-raster"],
});
try {
	const context = await browser.newContext({
		viewport: { width: WIDTH, height: HEIGHT },
		deviceScaleFactor: 1,
		locale: "de",
		colorScheme: "light",
		reducedMotion: "reduce",
	});
	const page = await context.newPage();
	page.on("pageerror", (error) => console.error(error.message));
	for (const [name, run] of Object.entries(PICTURES)) {
		await page.goto(`${server.url}?lang=de`);
		await page.evaluate(() => window.localStorage.clear());
		await page.reload();
		await page.waitForSelector("body[data-harness=ready]");
		await settled(page);
		await run(page);
		await page.mouse.move(WIDTH - 1, HEIGHT - 1);
		const raw = path.join(OUT, `${name}.raw.png`);
		await page.screenshot({ path: raw, clip: await picture_box(page) });
		const target = path.join(OUT, `${name}.png`);
		execFileSync(pngquant, ["256", "--speed", "1", "--strip", "--force", "--output", target, raw]);
		await unlink(raw);
		console.log(target);
	}
	await context.close();
} finally {
	await browser.close();
	await server.close();
}
