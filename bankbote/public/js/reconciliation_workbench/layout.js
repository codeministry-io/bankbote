// How wide the panes of the page are: the list, the booking in the middle, and the document or the preview on
// the right, with a separator between each two that a person drags. The rules are here, without a dependency, so
// that they can be tested on their own (bankbote/tests/test_reconciliation_layout.py runs this file as it is).

// A separator sets the share of the page's width, in percent, of the pane on its outer side. In a wide window
// the document stands beside the booking: the list on the left, the document on the right. Otherwise the
// preview stands on the right and the list beside it has a share of its own, because there is less to share.
// `key` is the name the share has among what the browser remembers.
export const SEPARATORS = {
	list: { fallback: 20, min: 14, max: 40, side: "left", key: "list_width" },
	document: { fallback: 46, min: 30, max: 65, side: "right", key: "document_width" },
	narrow_list: { fallback: 27, min: 18, max: 45, side: "left", key: "narrow_list_width" },
	preview: { fallback: 30, min: 20, max: 45, side: "right", key: "preview_width" },
};

// The two separators of the page: with the document beside the booking, and without.
export const WIDE = { left: "list", right: "document" };
export const NARROW = { left: "narrow_list", right: "preview" };

// The narrowest a pane gets, in pixels: below it a bank transaction, a candidate or a document cannot be read.
export const NARROWEST = { list: 232, narrow_list: 232, middle: 380, document: 320, preview: 260 };

// The room a separator takes between two panes, in pixels, and what one press of an arrow key moves it by.
export const SEPARATOR_WIDTH = 14;
export const KEY_STEP = 2;

function tenth(number) {
	return Math.round(number * 10) / 10;
}

// A share within the limits of its separator; anything that is no number is the default.
export function clamped_share(name, percent) {
	const separator = SEPARATORS[name];
	if (typeof percent !== "number" || !Number.isFinite(percent)) return separator.fallback;
	return tenth(Math.min(separator.max, Math.max(separator.min, percent)));
}

// The shares the browser gave back, each valid or the default.
export function saved_shares(saved) {
	const shares = {};
	for (const [name, separator] of Object.entries(SEPARATORS)) {
		shares[name] = clamped_share(name, saved ? saved[separator.key] : undefined);
	}
	return shares;
}

// The widths of the three panes in pixels for a page `width` pixels wide; `names` are its two separators. No
// pane gets narrower than its least width: the middle is served first, and the list gives way last.
export function pane_columns(width, shares, names) {
	const room = width - 2 * SEPARATOR_WIDTH;
	const wanted = (name) => Math.max(NARROWEST[name], Math.round((width * shares[name]) / 100));
	const right = Math.max(
		NARROWEST[names.right],
		Math.min(wanted(names.right), room - NARROWEST.middle - wanted(names.left))
	);
	const left = Math.max(NARROWEST[names.left], Math.min(wanted(names.left), room - NARROWEST.middle - right));
	return { left, middle: Math.max(0, room - left - right), right };
}

// The share a separator may be given on a page `width` pixels wide: its pane and the middle keep their least
// widths beside the other pane as it stands.
export function limited_share(name, percent, { width, shares, names }) {
	const wanted = clamped_share(name, percent);
	if (!(width > 0)) return wanted;
	const other = name === names.left ? names.right : names.left;
	const beside = Math.max(NARROWEST[other], Math.round((width * shares[other]) / 100));
	const least = (NARROWEST[name] / width) * 100;
	const most = ((width - 2 * SEPARATOR_WIDTH - NARROWEST.middle - beside) / width) * 100;
	return clamped_share(name, Math.max(least, Math.min(most, wanted)));
}

// The share a separator stands for when the pointer is at `x`, in a page from `left` to `right`.
export function share_at(name, x, { left, right }) {
	const width = right - left;
	if (!(width > 0)) return SEPARATORS[name].fallback;
	return ((SEPARATORS[name].side === "left" ? x - left : right - x) / width) * 100;
}

// What a key does to a share: an arrow moves the separator its way, Home and End go to the limits and Enter
// returns to the default. Any other key is not the separator's and gives null.
export function keyed_share(name, share, key) {
	const separator = SEPARATORS[name];
	const outward = separator.side === "left" ? "ArrowRight" : "ArrowLeft";
	const inward = separator.side === "left" ? "ArrowLeft" : "ArrowRight";
	if (key === outward) return clamped_share(name, share + KEY_STEP);
	if (key === inward) return clamped_share(name, share - KEY_STEP);
	if (key === "Home") return separator.min;
	if (key === "End") return separator.max;
	if (key === "Enter") return separator.fallback;
	return null;
}
