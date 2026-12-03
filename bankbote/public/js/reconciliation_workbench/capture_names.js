// The words of the capture on the page, in one place (the names the server gives are in
// bankbote/reconciliation/capture_names.py). A name is changed here and there, in one commit; each has its
// German row in translations/de.csv.

export const NAMES = {
	add_document: __("Add Document…"),
	drop_hint: __("Drop a document here"),
	capture_title: __("Capture Purchase Invoice"),
	post: __("Post Invoice and Reconcile"),
	attach_voucher: __("Attach to Voucher"),
	attach_invoice: __("Attach to Invoice"),
	remove: __("Remove Document"),
	full_form: __("Open in the Full Form"),
};

// The label of where a value came from; an origin without a label (an app that pre-captures names its own) is
// shown as it is.
export function origin_label(origin) {
	return (
		{
			row: __("From the bank transaction"),
			e_invoice: __("From the e-invoice"),
			last_invoice: __("Like the last invoice of this supplier"),
			bank_account: __("By the IBAN on record"),
			party_suggested: __("Suggested by ERPNext"),
			typed: __("Typed in"),
		}[origin] || origin
	);
}
