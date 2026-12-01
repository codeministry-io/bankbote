// The keys of the page (docs/reconciliation.md, "Keys"). They are registered as page shortcuts of the desk, so
// they act only on this page, only when no input has the focus, and appear in the desk's own table of
// shortcuts, which "?" opens. The desk's global shortcuts (Ctrl+S, Ctrl+K, Ctrl+G, Shift+/, Shift+T,
// Shift+Ctrl+R) are not taken.

export const KIND_KEYS = { bank_fee: "g", transfer_leg: "t", counter_account: "c", draft: "d" };
export const ACTION_KEYS = { hold: "z", undo: "u" };

// The desk names a key by its key code, so a key of the number pad can carry the name of a letter; each entry
// also says which key it means, by the character it types.
function keys() {
	return [
		{ shortcuts: ["down", "j"], typed: ["ArrowDown", "j"], description: __("Next bank transaction"), run: (page) => page.step(1) },
		{ shortcuts: ["up", "k"], typed: ["ArrowUp", "k"], description: __("Previous bank transaction"), run: (page) => page.step(-1) },
		{ shortcuts: ["right"], typed: ["ArrowRight"], description: __("Open the bank transaction"), run: (page) => page.open_detail() },
		{ shortcuts: ["enter"], typed: ["Enter"], description: __("Open the bank transaction, or post the preview when it is open"), run: (page) => page.enter() },
		{
			shortcuts: ["1", "2", "3", "4", "5", "6", "7", "8", "9"],
			typed: ["1", "2", "3", "4", "5", "6", "7", "8", "9"],
			description: __("Choose a candidate by its number; for invoices, choose or remove one"),
			run: (page, typed) => page.candidate(Number(typed) - 1),
		},
		{ shortcuts: ["space"], typed: [" "], description: __("Mark the bank transaction for bulk confirm"), run: (page) => page.mark() },
		{ shortcuts: ["a"], typed: ["a"], description: __("Confirm the proposal of a rule"), run: (page) => page.confirm() },
		{ shortcuts: ["x"], typed: ["x"], description: __("Reject the proposal of a rule (with a reason)"), run: (page) => page.reject() },
		{ shortcuts: ["g"], typed: ["g"], description: __("Bank fee"), run: (page) => page.kind("bank_fee") },
		{ shortcuts: ["t"], typed: ["t"], description: __("Transfer leg"), run: (page) => page.kind("transfer_leg") },
		{ shortcuts: ["c"], typed: ["c"], description: __("Counter account"), run: (page) => page.kind("counter_account") },
		{ shortcuts: ["d"], typed: ["d"], description: __("Open as draft"), run: (page) => page.kind("draft") },
		{ shortcuts: ["z"], typed: ["z"], description: __("Put on hold (with a note)"), run: (page) => page.action("hold") },
		{ shortcuts: ["u"], typed: ["u"], description: __("Undo (with a reason)"), run: (page) => page.action("undo") },
		{ shortcuts: ["v"], typed: ["v"], description: __("Show the document large beside the facts of the row, or return"), run: (page) => page.document() },
		{ shortcuts: ["m"], typed: ["m"], description: __("Show the document as its data or as its image"), run: (page) => page.view() },
		{ shortcuts: ["i"], typed: ["i"], description: __("Show or hide the checks of a proposal"), run: (page) => page.checks() },
		{ shortcuts: ["y"], typed: ["y"], description: __("Copy the bank transaction"), run: (page) => page.copy_row() },
		{ shortcuts: ["f"], typed: ["f"], description: __("Next file of the document"), run: (page) => page.next_file() },
		{ shortcuts: ["/"], typed: ["/"], description: __("Search"), run: (page) => page.search() },
		{ shortcuts: ["escape"], typed: ["Escape"], description: __("Back"), run: (page) => page.back() },
	];
}

function is_input(element) {
	return $(element).is("input, select, textarea, [contenteditable=true]");
}

// Enter and Space belong to a focused button, link or summary, which they press.
function is_pressable(element) {
	return $(element).is("button, a, summary, [role=button]");
}

function dialog_open() {
	return Boolean(window.cur_dialog && window.cur_dialog.display);
}

export function bind_keys(page, actions) {
	const visible = () => page.wrapper.is(":visible");
	for (const entry of keys()) {
		for (const shortcut of entry.shortcuts) {
			frappe.ui.keys.add_shortcut({
				shortcut,
				page,
				description: entry.description,
				condition: () => visible() && !dialog_open(),
				action: (event) => {
					const typed = event.key.length === 1 ? event.key.toLowerCase() : event.key;
					if (!entry.typed.includes(typed)) return false;
					if (["Enter", " "].includes(event.key) && is_pressable(document.activeElement)) return false;
					return entry.run(actions, typed) !== false;
				},
			});
		}
	}

	// On keyboards where "/" or "?" are typed with other keys than on a US keyboard, the desk's key names miss
	// them; the characters themselves still mean search and the table of shortcuts.
	$(document).on("keydown.bankbote-workbench", (event) => {
		if (!visible() || dialog_open() || is_input(event.target)) return;
		if (event.ctrlKey || event.metaKey || event.altKey) return;
		const name = frappe.ui.keys.get_key(event);
		// In the large document, + and - zoom and 0 returns to 100 %, whatever key the keyboard types them with.
		if (actions.zooming() && (event.key === "+" || event.key === "-")) {
			event.preventDefault();
			actions.zoom(event.key === "+" ? 25 : -25);
		} else if (actions.zooming() && event.key === "0") {
			event.preventDefault();
			actions.zoom_reset();
		} else if (event.key === "/" && name !== "/") {
			event.preventDefault();
			actions.search();
		} else if (event.key === "?" && name !== "shift+/") {
			event.preventDefault();
			frappe.ui.keys.show_keyboard_shortcut_dialog();
		}
	});
}
