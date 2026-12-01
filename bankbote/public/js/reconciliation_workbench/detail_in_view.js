// What the middle of the page shows for the selected bank transaction. Its detail comes from the server a
// moment after the selection; until then the row as the list already has it stands in its place, so the head
// and the facts do not disappear between two rows. The rule is here, without a dependency, so that it can be
// tested on its own (bankbote/tests/test_reconciliation_layout.py runs this file as it is).

// `pending` says that only the row is known: candidates, notes and actions are not shown from it.
export function detail_in_view(detail, state, selected, rows) {
	if (!selected || state === "failed") return { detail: null, pending: false };
	if (detail && state !== "loading" && detail.row.name === selected) return { detail, pending: false };
	const row = rows.find((entry) => entry.name === selected);
	if (!row) return { detail: null, pending: true };
	return { detail: { row, candidates: [], vouchers: [], notes: [], kinds: [], not_unique: false }, pending: true };
}
