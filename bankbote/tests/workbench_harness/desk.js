// A stand-in for the desk of Frappe, with only what the Reconciliation Workbench uses: the translation function,
// the formats, the controls, the page shortcuts and a server that answers from the invented fixtures. The page
// script and the bundle of the app run against it unchanged.
(function () {
	const params = new URLSearchParams(window.location.search);
	const language = params.get("lang") === "de" ? "de" : "en";
	const harness = {
		language,
		// The delay of every answer of the server in milliseconds, to see the page while it loads.
		delay: Number(params.get("delay") || 0),
		messages: {},
		fixtures: null,
		calls: [],
		alerts: [],
	};
	window.harness = harness;

	// ---- jQuery, as far as the page uses it

	class Found {
		constructor(elements) {
			this.elements = elements.filter(Boolean);
			this.length = this.elements.length;
		}
		get(index) {
			return this.elements[index];
		}
		is(selector) {
			if (selector === ":visible") return this.elements.some((element) => element.getClientRects().length > 0);
			return this.elements.some((element) => element.matches && element.matches(selector));
		}
		find(selector) {
			return new Found(this.elements.flatMap((element) => Array.from(element.querySelectorAll(selector))));
		}
		on(names, handler) {
			for (const name of names.split(" ")) {
				for (const element of this.elements) element.addEventListener(name.split(".")[0], handler);
			}
			return this;
		}
		trigger(name) {
			for (const element of this.elements) {
				if (name === "focus") element.focus();
				else element.dispatchEvent(new Event(name, { bubbles: true }));
			}
			return this;
		}
		attr(name, value) {
			if (value === undefined) return this.elements[0] && this.elements[0].getAttribute(name);
			for (const element of this.elements) element.setAttribute(name, value);
			return this;
		}
		html(value) {
			for (const element of this.elements) element.innerHTML = value;
			return this;
		}
		text() {
			return this.elements.map((element) => element.textContent).join("");
		}
		append(markup) {
			for (const element of this.elements) element.insertAdjacentHTML("beforeend", markup);
			return this;
		}
		prop(name, value) {
			for (const element of this.elements) element[name] = value;
			return this;
		}
		addClass(name) {
			for (const element of this.elements) element.classList.add(name);
			return this;
		}
		removeClass(name) {
			for (const element of this.elements) element.classList.remove(name);
			return this;
		}
	}

	function $(target) {
		if (target instanceof Found) return target;
		if (typeof target === "string" && target.trim().startsWith("<")) {
			const template = document.createElement("template");
			template.innerHTML = target.trim();
			return new Found(Array.from(template.content.children));
		}
		if (typeof target === "string") return new Found(Array.from(document.querySelectorAll(target)));
		return new Found([target]);
	}
	$.fn = Found.prototype;
	window.$ = window.jQuery = $;

	// ---- Translation: the rows of the app's translations/de.csv, and the few words of ERPNext the page shows

	const ERPNEXT_WORDS = {
		"Sales Invoice": "Ausgangsrechnung",
		"Journal Entry": "Buchungssatz",
		"Bank Transaction": "Banktransaktion",
		"Bank Account": "Bankkonto",
		"Posting Date": "Buchungsdatum",
	};

	function parse_csv(text) {
		const rows = [];
		let row = [];
		let cell = "";
		let quoted = false;
		for (let at = 0; at < text.length; at++) {
			const char = text[at];
			if (quoted) {
				if (char === '"' && text[at + 1] === '"') {
					cell += '"';
					at++;
				} else if (char === '"') quoted = false;
				else cell += char;
			} else if (char === '"') quoted = true;
			else if (char === ",") {
				row.push(cell);
				cell = "";
			} else if (char === "\n") {
				row.push(cell);
				rows.push(row);
				row = [];
				cell = "";
			} else if (char !== "\r") cell += char;
		}
		if (cell || row.length) rows.push([...row, cell]);
		return rows;
	}

	window.__ = function (text, values) {
		const found = harness.messages[text] || text;
		if (!values) return found;
		return found.replace(/\{(\d+)\}/g, (placeholder, at) => (values[at] === undefined ? placeholder : values[at]));
	};

	// ---- Formats of the person: German with a decimal comma and day.month.year, English the other way

	const GERMAN = language === "de";
	const LOCALE = GERMAN ? "de-DE" : "en-US";
	const SYMBOLS = { EUR: "€", USD: "$", GBP: "£", CHF: "CHF" };

	window.get_number_format = () => (GERMAN ? "#.###,##" : "#,###.##");
	window.get_number_format_info = () => ({ decimal_str: GERMAN ? "," : ".", group_sep: GERMAN ? "." : ",", precision: 2 });
	window.strip_number_groups = function (text) {
		const info = window.get_number_format_info();
		const ungrouped = text.split(info.group_sep).join("");
		return info.decimal_str === "." ? ungrouped : ungrouped.split(info.decimal_str).join(".");
	};
	window.format_number = function (value, format, decimals) {
		const places = decimals === null || decimals === undefined ? 2 : decimals;
		return new Intl.NumberFormat(LOCALE, { minimumFractionDigits: places, maximumFractionDigits: places }).format(value);
	};
	window.format_currency = function (value, currency, decimals) {
		const number = window.format_number(value, null, decimals === undefined ? 2 : decimals);
		const symbol = SYMBOLS[currency] || currency || "";
		if (!symbol) return number;
		return GERMAN ? `${number} ${symbol}` : `${symbol} ${number}`;
	};

	function iso(day) {
		const pad = (number) => String(number).padStart(2, "0");
		return `${day.getFullYear()}-${pad(day.getMonth() + 1)}-${pad(day.getDate())}`;
	}

	function today() {
		return new Date(`${harness.fixtures ? harness.fixtures.today : "2027-01-29"}T12:00:00`);
	}

	// The one chain of moment the page uses: the first day of the month before.
	window.moment = function () {
		let day = today();
		const chain = {
			subtract(count, unit) {
				if (unit === "months") day = new Date(day.getFullYear(), day.getMonth() - count, day.getDate(), 12);
				return chain;
			},
			startOf(unit) {
				if (unit === "month") day = new Date(day.getFullYear(), day.getMonth(), 1, 12);
				return chain;
			},
			format: () => iso(day),
		};
		return chain;
	};

	// ---- The server: every answer comes from the fixtures; nothing is written anywhere

	const PAGE_SIZE = 50;
	const REFUSAL = { ok: false, reason: "harness", message: "The harness writes nothing: this request is not answered." };

	function text_of(fact) {
		return fact && fact.known && fact.value ? String(fact.value).toLowerCase() : "";
	}

	function open_rows(args) {
		const fixtures = harness.fixtures;
		const search = (args.search || "").toLowerCase();
		const rows = {};
		for (const [code, list] of Object.entries(fixtures.rows)) {
			rows[code] = list.filter(
				(row) =>
					(!args.bank_account || row.bank_account === args.bank_account) &&
					(!search ||
						[text_of(row.counterparty), text_of(row.description), text_of(row.reference), row.name.toLowerCase(), row.amount].some(
							(text) => text.includes(search)
						))
			);
		}
		return rows;
	}

	function rows(args) {
		const fixtures = harness.fixtures;
		const found = open_rows(args);
		const groups = fixtures.groups.map((group) => ({ ...group, count: (found[group.code] || []).length }));
		const first = groups.find((group) => group.count > 0);
		const code = args.group || (first ? first.code : null);
		const start = Number(args.start || 0);
		const everything = Object.values(found).flat();
		const selected = args.selected ? everything.find((row) => row.name === args.selected) || null : null;
		return {
			groups,
			rows: (found[code] || []).slice(start, start + PAGE_SIZE),
			notes: [],
			total: everything.length,
			selected,
		};
	}

	function preview(args) {
		const previews = harness.fixtures.previews[args.bank_transaction] || {};
		const choice = typeof args.choice === "string" ? JSON.parse(args.choice) : args.choice || {};
		let key = args.kind;
		if (args.kind === "pay_invoices") key = `pay_invoices:${choice.invoices[0].name}`;
		return previews[key] || { ok: false, reason: "harness", message: "The harness has no preview for this choice." };
	}

	function capture(args) {
		const fixtures = harness.fixtures;
		const detail = fixtures.details[args.bank_transaction];
		return (
			fixtures.captures[args.bank_transaction] || {
				ok: true,
				bank_transaction: args.bank_transaction,
				mode: detail && detail.row.direction === "out" ? "invoice" : "attach_invoice",
				can_create: true,
				pending: null,
				documents: [],
			}
		);
	}

	const ANSWERS = {
		"bankbote.reconciliation.api.context": () => harness.fixtures.context,
		"bankbote.reconciliation.api.rows": rows,
		"bankbote.reconciliation.api.row": (args) => harness.fixtures.details[args.bank_transaction],
		"bankbote.reconciliation.api.preview": preview,
		"bankbote.reconciliation.api.transit": () => harness.fixtures.transit,
		"bankbote.reconciliation.api.capture_options": capture,
		"bankbote.reconciliation.api.supplier_label": (args) => harness.fixtures.supplier_labels[args.supplier] || args.supplier,
		// The preview of a completed form; a form of the fixtures without one is refused, as anything not shown.
		"bankbote.reconciliation.api.capture_preview": (args) => harness.fixtures.capture_previews[args.bank_transaction] || REFUSAL,
		// A dropped file is answered with the document that waits at the row of the fixtures.
		"bankbote.reconciliation.api.drop_file": (args) => ({
			...Object.values(harness.fixtures.captures)[0],
			bank_transaction: args.bank_transaction,
			refused: [],
		}),
		"bankbote.reconciliation.provider_api.status": () => ({ available: true, interface: 1, message: null }),
		"bankbote.reconciliation.provider_api.proposals": (args) => {
			const names = typeof args.bank_transactions === "string" ? JSON.parse(args.bank_transactions) : args.bank_transactions;
			const known = harness.fixtures.proposals[language];
			return { ok: true, rows: Object.fromEntries(names.filter((name) => known[name]).map((name) => [name, known[name]])) };
		},
	};

	function answer(method, args) {
		const found = ANSWERS[method];
		const message = found ? found(args || {}) : REFUSAL;
		if (message === undefined) throw new Error(`no fixture for ${method}`);
		return JSON.parse(JSON.stringify(message));
	}

	// The upload of a dropped file is taken and forgotten; the page then asks drop_file.
	const browser_fetch = window.fetch.bind(window);
	window.fetch = function (address, options) {
		if (String(address).startsWith("/api/method/upload_file")) {
			const body = JSON.stringify({ message: { name: "f-harness" } });
			return Promise.resolve(new Response(body, { status: 200, headers: { "Content-Type": "application/json" } }));
		}
		return browser_fetch(address, options);
	};

	// ---- The desk

	function slug(doctype) {
		return doctype.toLowerCase().replace(/ /g, "-");
	}

	function escape_html(text) {
		return String(text).replace(/[&<>"']/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char]);
	}

	function show_alert(options, seconds) {
		const message = typeof options === "string" ? options : options.message;
		harness.alerts.push(message);
		const box = document.getElementById("harness-alerts");
		const note = document.createElement("div");
		note.className = "harness-alert";
		note.textContent = message;
		box.appendChild(note);
		setTimeout(() => note.remove(), (seconds || 5) * 1000);
	}

	// A control of the desk: the label and the field in the structure the desk gives them.
	function make_control({ parent, df, only_input }) {
		const wrapper = document.createElement("div");
		wrapper.className = "frappe-control input-max-width";
		wrapper.dataset.fieldtype = df.fieldtype;
		wrapper.dataset.fieldname = df.fieldname || "";
		const label = only_input ? "" : `<div class="clearfix"><label class="control-label">${escape_html(df.label || "")}</label></div>`;
		wrapper.innerHTML = `<div class="form-group">${label}<div class="control-input-wrapper"><div class="control-input"></div></div></div>`;
		const input = document.createElement(df.fieldtype === "Select" ? "select" : df.fieldtype === "Small Text" ? "textarea" : "input");
		input.className = "input-with-feedback form-control";
		if (df.fieldtype === "Date") input.type = "date";
		if (df.label) input.setAttribute("aria-label", df.label);
		wrapper.querySelector(".control-input").appendChild(input);
		parent.appendChild(wrapper);
		const control = {
			df,
			$wrapper: $(wrapper),
			$input: $(input),
			get_value: () => input.value,
			set_value(value) {
				input.value = value === null || value === undefined ? "" : value;
			},
			set_options() {
				if (input.tagName !== "SELECT") return;
				const options = Array.isArray(control.df.options) ? control.df.options : String(control.df.options || "").split("\n");
				input.innerHTML = options
					.map((option) => (typeof option === "string" ? { label: option, value: option } : option))
					.map((option) => `<option value="${escape_html(option.value)}">${escape_html(option.label)}</option>`)
					.join("");
			},
		};
		control.set_options();
		input.addEventListener("change", () => df.change && df.change());
		return control;
	}

	// A dialog of the desk, enough to see its title, its fields and its buttons.
	class Dialog {
		constructor(options) {
			this.options = options;
			this.fields_dict = {};
			this.display = false;
			this.element = document.createElement("div");
			this.element.className = "harness-dialog modal";
			this.element.innerHTML = `<div class="harness-dialog-box"><h4>${escape_html(options.title || "")}</h4><div class="harness-dialog-body"></div><div class="harness-dialog-actions"></div></div>`;
			const body = this.element.querySelector(".harness-dialog-body");
			this.$wrapper = $(this.element);
			this.$body = $(body);
			for (const df of options.fields || []) {
				const host = document.createElement("div");
				body.appendChild(host);
				if (df.fieldtype === "HTML") {
					host.innerHTML = df.options || "";
					this.fields_dict[df.fieldname] = { df, $wrapper: $(host) };
				} else {
					this.fields_dict[df.fieldname] = make_control({ parent: host, df });
				}
			}
			const actions = this.element.querySelector(".harness-dialog-actions");
			const close = document.createElement("button");
			close.className = "btn btn-default btn-sm";
			close.textContent = options.secondary_action_label || window.__("Close");
			close.addEventListener("click", () => (options.secondary_action ? options.secondary_action() : this.hide()));
			actions.appendChild(close);
			this.primary = document.createElement("button");
			this.primary.className = "btn btn-primary btn-sm";
			this.primary.textContent = options.primary_action_label || "";
			this.primary.hidden = !options.primary_action;
			this.primary.addEventListener("click", () => options.primary_action && options.primary_action.call(this, this.get_values()));
			actions.appendChild(this.primary);
		}
		show() {
			document.body.appendChild(this.element);
			this.display = true;
			window.cur_dialog = this;
		}
		hide() {
			this.element.remove();
			this.display = false;
			window.cur_dialog = null;
		}
		get_values() {
			const values = {};
			for (const [name, field] of Object.entries(this.fields_dict)) {
				if (field.get_value) values[name] = field.get_value();
			}
			return values;
		}
		get_value(name) {
			return this.fields_dict[name] && this.fields_dict[name].get_value ? this.fields_dict[name].get_value() : null;
		}
		set_value(name, value) {
			if (this.fields_dict[name] && this.fields_dict[name].set_value) this.fields_dict[name].set_value(value);
		}
		set_title(title) {
			this.element.querySelector("h4").textContent = title;
		}
		set_primary_action(label, action) {
			this.primary.hidden = false;
			this.primary.textContent = label;
			this.options.primary_action = action;
		}
		get_primary_btn() {
			return $(this.primary);
		}
		disable_primary_action() {
			this.primary.disabled = true;
		}
		enable_primary_action() {
			this.primary.disabled = false;
		}
	}

	// The keys of the desk: a page shortcut acts when its page is in view and no field has the focus.
	const KEY_NAMES = { ArrowDown: "down", ArrowUp: "up", ArrowLeft: "left", ArrowRight: "right", Enter: "enter", Escape: "escape", " ": "space" };
	const shortcuts = [];

	function key_of(event) {
		let key = KEY_NAMES[event.key] || String(event.key).toLowerCase();
		if (event.altKey) key = `alt+${key}`;
		if (event.shiftKey && event.key.length > 1) key = `shift+${key}`;
		if (event.shiftKey && event.key === "?") key = "shift+/";
		if (event.ctrlKey || event.metaKey) key = `ctrl+${key}`;
		return key;
	}

	window.addEventListener("keydown", (event) => {
		const key = key_of(event);
		for (const entry of shortcuts.filter((shortcut) => shortcut.shortcut === key)) {
			if ($(document.activeElement).is("input, select, textarea, [contenteditable=true]")) continue;
			if (entry.condition && !entry.condition()) continue;
			if (entry.page && !entry.page.wrapper.is(":visible")) continue;
			const prevent = entry.action(event);
			if (prevent || prevent === undefined) event.preventDefault();
		}
	});

	const frappe = {
		session: { user: "accountant@example.com" },
		boot: { sysdefaults: {} },
		sys_defaults: { number_format: GERMAN ? "#.###,##" : "#,###.##" },
		csrf_token: "harness",
		route_options: null,
		pages: { "reconciliation-workbench": {} },
		provide(name) {
			let scope = window;
			for (const part of name.split(".")) scope = scope[part] = scope[part] || {};
			return scope;
		},
		call({ method, args, callback, error }) {
			harness.calls.push({ method, args });
			setTimeout(() => {
				try {
					callback({ message: answer(method, args) });
				} catch (failure) {
					console.error(failure);
					if (error) error({});
				}
			}, harness.delay);
		},
		require: (name) =>
			new Promise((resolve, reject) => {
				const script = document.createElement("script");
				script.src = `dist/${name.replace("reconciliation_workbench.bundle.js", "workbench.js")}`;
				script.onload = resolve;
				script.onerror = reject;
				document.head.appendChild(script);
			}),
		datetime: {
			get_today: () => iso(today()),
			str_to_user(text) {
				const [year, month, day] = String(text).split("-");
				return GERMAN ? `${day}.${month}.${year}` : `${day}-${month}-${year}`;
			},
		},
		defaults: { get_user_default: () => null },
		show_alert,
		msgprint: (options) => show_alert(typeof options === "string" ? options : options.message),
		confirm(message, yes) {
			if (window.confirm(message) && yes) yes();
		},
		new_doc: (doctype) => show_alert(`${doctype}: the harness opens no form.`),
		utils: {
			escape_html,
			get_form_link: (doctype, name) => `/app/${slug(doctype)}/${encodeURIComponent(name)}`,
			icon(name, size = "sm") {
				const name_of_size = typeof size === "string" ? `icon-${size}` : "";
				return `<svg class="icon ${name_of_size}" aria-hidden="true"><use href="#icon-${escape_html(name)}"></use></svg>`;
			},
		},
		ui: {
			Dialog,
			form: { make_control },
			keys: {
				add_shortcut: (entry) => shortcuts.push(entry),
				get_key: key_of,
				show_keyboard_shortcut_dialog() {
					const seen = new Map();
					for (const entry of shortcuts) seen.set(entry.description, [...(seen.get(entry.description) || []), entry.shortcut]);
					const rows = Array.from(seen, ([description, keys]) => `<tr><td>${keys.map((key) => `<kbd>${escape_html(key)}</kbd>`).join(" ")}</td><td>${escape_html(description)}</td></tr>`);
					new Dialog({ title: window.__("Keyboard Shortcuts"), fields: [{ fieldtype: "HTML", fieldname: "keys", options: `<table class="harness-keys">${rows.join("")}</table>` }] }).show();
				},
			},
			// The frame of a page as the desk builds it: the head with the title, and the one column of the body.
			make_app_page({ parent, title }) {
				parent.innerHTML = `
					<div class="page-head flex"><div class="container"><div class="row flex-nowrap align-center page-head-content justify-between">
						<div class="page-title"><div class="flex title-area ellipsis"><h3 class="ellipsis title-text">${escape_html(title)}</h3></div></div>
					</div></div></div>
					<div class="container page-body"><div class="page-wrapper"><div class="page-content">
						<div class="layout-main"><div class="layout-main-section-wrapper"><div class="layout-main-section"></div></div></div>
					</div></div></div>`;
				parent.page = { wrapper: $(parent), title };
			},
		},
	};
	window.frappe = frappe;
	// The desk gives every Vue app its translation function and itself.
	window.SetVueGlobals = function (app) {
		app.config.globalProperties.__ = window.__;
		app.config.globalProperties.frappe = frappe;
	};

	// ---- Starting: the fixtures, the German rows, the icons, then the page script of the app

	async function text(address) {
		const response = await browser_fetch(address);
		if (!response.ok) throw new Error(`${address}: ${response.status}`);
		return response.text();
	}

	harness.start = async function () {
		harness.fixtures = JSON.parse(await text("dist/fixtures.json"));
		if (GERMAN) {
			for (const [english, german] of parse_csv(await text("/translations/de.csv"))) harness.messages[english] = german;
			for (const [english, german] of Object.entries(ERPNEXT_WORDS)) harness.messages[english] = harness.messages[english] || german;
		}
		document.documentElement.lang = language;
		const desk = JSON.parse(await text("/desk.json"));
		for (const sheet of desk.styles) {
			const link = document.createElement("link");
			link.rel = "stylesheet";
			link.href = sheet;
			document.head.insertBefore(link, document.getElementById("workbench-styles"));
			await new Promise((resolve) => (link.onload = link.onerror = resolve));
		}
		const symbols = document.getElementById("all-symbols");
		for (const sprite of desk.icons) symbols.insertAdjacentHTML("beforeend", await text(sprite));
		const wrapper = document.getElementById("page-reconciliation-workbench");
		await new Promise((resolve, reject) => {
			const script = document.createElement("script");
			script.src = "/page/reconciliation_workbench.js";
			script.onload = resolve;
			script.onerror = reject;
			document.head.appendChild(script);
		});
		// The page script puts the workbench on its wrapper once the bundle is loaded.
		const mounted = new Promise((resolve) => {
			Object.defineProperty(wrapper, "workbench", {
				configurable: true,
				set(workbench) {
					Object.defineProperty(wrapper, "workbench", { value: workbench, writable: true, configurable: true });
					resolve(workbench);
				},
			});
		});
		frappe.pages["reconciliation-workbench"].on_page_load(wrapper);
		harness.workbench = await mounted;
		harness.store = harness.workbench.store;
		await document.fonts.ready;
		document.body.dataset.harness = "ready";
	};
})();
