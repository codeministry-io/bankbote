// Where a link of the page may lead: the route of a document made from its DocType and its name, and the
// address of a file the server gave. Anything else is no link and the page shows the text only. The rules are
// here, without a dependency, so that they can be tested on their own
// (bankbote/tests/test_reconciliation_copy_and_links.py runs this file as it is).

// A DocType name has letters, digits, blanks, hyphens and underscores; the desk turns it into the route.
const DOCTYPE = /^[A-Za-z0-9][A-Za-z0-9 _-]*$/;

function is_site_address(text) {
	return typeof text === "string" && text.startsWith("/") && !text.startsWith("//") && !/[\\\u0000-\u001f\u007f]/.test(text);
}

// `build` is the desk's own route builder, which encodes the name; the page never puts a name into an address itself.
export function form_link(doctype, name, build = (kind, value) => frappe.utils.get_form_link(kind, value)) {
	if (typeof doctype !== "string" || !DOCTYPE.test(doctype)) return null;
	if (typeof name !== "string" || name.trim() === "") return null;
	const route = build(doctype, name);
	return is_site_address(route) ? route : null;
}

// A file of a document is opened by the address of the site that the server gave for it.
export function file_link(url) {
	return is_site_address(url) ? url : null;
}
