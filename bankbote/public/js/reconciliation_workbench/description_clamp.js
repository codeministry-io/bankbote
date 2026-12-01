// The description of a bank transaction shows its first lines, so that everything below it stands at the same
// height for every row; a control shows the rest. The rule is here, without a dependency, so that it can be
// tested on its own (bankbote/tests/test_reconciliation_layout.py runs this file as it is).

export const DESCRIPTION_LINES = 2;

// What the control says, from what the browser measured: `full_height` of the whole text, `shown_height` of the
// lines in view and the top of each marked fragment within the text. The text is long when not all of it
// shows, and a match is hidden when a marked fragment starts below the lines in view.
export function clamp_state({ full_height, shown_height, mark_tops }) {
	const long = full_height > shown_height + 1;
	return { long, hidden_match: long && mark_tops.some((top) => top >= shown_height - 1) };
}
