// Putting a text on the clipboard: through the Clipboard API where the browser gives it (a secure context),
// otherwise by selecting the text so that the person's own Ctrl+C copies it. The browser's parts are handed in,
// so that the rules can be tested on their own (bankbote/tests/test_reconciliation_copy_and_links.py runs this
// file as it is).

export const COPIED = "copied";
export const SELECTED = "selected";

// env.secure: whether the page is in a secure context; env.clipboard: navigator.clipboard or null;
// env.fallback(text): selects the text, and answers COPIED when the browser copied it as well, else SELECTED.
export async function copy_text(text, env) {
	if (env.secure && env.clipboard) {
		try {
			await env.clipboard.writeText(text);
			return COPIED;
		} catch (error) {
			// A refused write (no permission, no focus) is the same as no API: the selection stays.
		}
	}
	return env.fallback(text);
}
