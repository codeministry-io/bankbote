// How the page shows what the server sends: translated sentences, facts, amounts and dates in the person's
// locale. Nothing here decides anything; the running sum of chosen invoices is for the eye only, and the
// preview from the server is what gets posted.

// Parameters that are words of the user interface, such as "sales invoice", translated like the template.
const TRANSLATED_PARAMETERS = ["kind"];

const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;
const AMOUNT = /^-?\d+\.\d+$/;
// Parameters that name an amount of money.
const AMOUNT_PARAMETERS = ["amount", "discount"];

// A sentence of the server is an English template with named placeholders; the desk translates the template
// (each has a German row in translations/de.csv) and the page fills in the values afterwards, dates and
// amounts in the person's format.
export function sentence_text(sentence, currency = "") {
	if (!sentence) return "";
	const params = sentence.params || {};
	return __(sentence.template).replace(/\{(\w+)\}/g, (placeholder, name) => {
		if (!(name in params)) return placeholder;
		const value = String(params[name]);
		if (TRANSLATED_PARAMETERS.includes(name)) return __(value);
		if (ISO_DATE.test(value)) return date_text(value);
		if (AMOUNT_PARAMETERS.includes(name) && AMOUNT.test(value)) return money(value, currency);
		return value;
	});
}

// A fact the site does not have reads "Not known"; a fact it has without a value reads "Not given".
export function fact_text(fact) {
	if (!fact || !fact.known) return __("Not known");
	return fact.value === "" ? __("Not given") : fact.value;
}

// A party as a person reads it: its kind, then its name with its id behind it as the server labels it
// (party_names.py), or the id alone where the server gives no label.
export function party_text(party_type, party, label) {
	if (!party) return "";
	return [party_type ? __(party_type) : "", label || party].filter(Boolean).join(" ");
}

export function is_known(fact) {
	return Boolean(fact && fact.known && fact.value !== "");
}

function places(text) {
	const point = String(text).indexOf(".");
	return point === -1 ? 0 : String(text).length - point - 1;
}

// Amounts arrive as exact decimal texts; they become numbers only to be formatted, with every decimal place
// they have, in the currency of the row.
export function money(text, currency) {
	if (text === null || text === undefined || text === "") return "";
	const decimals = places(text) > 2 ? places(text) : undefined;
	return format_currency(Number(text), currency, decimals);
}

const DECIMAL = /^-?\d+(\.\d+)?$/;

// An amount of a form as the person reads and types it: in their number format, with every decimal place the
// exact text has. A text that is no amount yet is shown as it was typed.
export function amount_input_text(text, currency) {
	if (!DECIMAL.test(String(text ?? ""))) return text ?? "";
	return format_number(Number(text), get_number_format(currency), places(text));
}

// What the person typed, read with the desk's own rule for their number format, as the exact decimal text the
// server reads. A text that is no amount stays as it was, so that the form names the amount as missing.
export function canonical_amount(text, currency) {
	const typed = String(text ?? "").trim();
	const read = strip_number_groups(typed, get_number_format(currency));
	return DECIMAL.test(read) ? read : typed;
}

// A quantity as the document gives it, with its decimal places: "2.500" stays "2.500".
export function quantity_text(text) {
	if (text === null || text === undefined || text === "") return "";
	return format_number(Number(text), null, places(text));
}

export function percent(text) {
	return `${format_number(Number(text), null, places(text))} %`;
}

export function signed_money(text, currency, direction) {
	const sign = direction === "out" ? "−" : "+";
	return `${sign} ${money(text, currency)}`;
}

export function date_text(iso) {
	return iso ? frappe.datetime.str_to_user(iso) : "";
}

// The dates of a candidate, each with its label, in one line: an opening item says so; an invoice gives the
// date of the invoice and when it is due; anything else the date it was posted.
export function candidate_dates(candidate) {
	if (candidate.opening) {
		return [__("Opening item"), __("posted {0}", [date_text(candidate.posting_date)])].join(" · ");
	}
	const parts = [];
	if (candidate.invoice_date) parts.push(__("invoice of {0}", [date_text(candidate.invoice_date)]));
	else parts.push(__("posted {0}", [date_text(candidate.posting_date)]));
	if (candidate.due_date) parts.push(__("due {0}", [date_text(candidate.due_date)]));
	return parts.join(" · ");
}

// The same dates for the line of a candidate, where the room is short: the first date without its label,
// which the tooltip gives, and the date it is due.
export function candidate_dates_short(candidate) {
	if (candidate.opening) return [__("Opening item"), date_text(candidate.posting_date)].join(" · ");
	const parts = [date_text(candidate.invoice_date || candidate.posting_date)];
	if (candidate.due_date) parts.push(__("due {0}", [date_text(candidate.due_date)]));
	return parts.join(" · ");
}

export function is_zero(text) {
	return /^-?0*(\.0*)?$/.test(String(text));
}

// Frappe builds for es2017, which has BigInt but no literals of it.
const ZERO = BigInt(0);

function scaled(text, scale) {
	const [whole, fraction = ""] = String(text).replace("-", "").split(".");
	const value = BigInt(whole + fraction.padEnd(scale, "0"));
	return String(text).startsWith("-") ? -value : value;
}

// The exact sum of decimal texts, as a decimal text: for the running sum of chosen invoices, which is shown
// beside the amount of the row while the server's preview is on its way.
export function add_amounts(texts) {
	const scale = Math.max(2, ...texts.map(places));
	const total = texts.reduce((sum, text) => sum + scaled(text, scale), ZERO);
	const negative = total < ZERO;
	const digits = (negative ? -total : total).toString().padStart(scale + 1, "0");
	const text = `${digits.slice(0, -scale)}.${digits.slice(-scale)}`;
	return negative ? `-${text}` : text;
}

// left minus right, exactly, as a decimal text.
export function subtract_amounts(left, right) {
	const negated = String(right).startsWith("-") ? String(right).slice(1) : `-${right}`;
	return add_amounts([left, negated]);
}

export function compare_amounts(left, right) {
	const scale = Math.max(2, places(left), places(right));
	const difference = scaled(left, scale) - scaled(right, scale);
	return difference === ZERO ? 0 : difference > ZERO ? 1 : -1;
}

export function shortened(text, length = 60) {
	if (!text || text.length <= length) return text || "";
	return `${text.slice(0, length - 1).trimEnd()}…`;
}
