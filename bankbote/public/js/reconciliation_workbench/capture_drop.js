// What a drag and drop of files carries, without a desk: whether a drag holds files at all, and which of them
// are worth uploading (bankbote/tests/test_reconciliation_capture_form.py runs this file as it is).

// A drag of text or of a link holds no files; only a drag of files lights a drop target.
export function carries_files(transfer) {
	return Boolean(transfer && transfer.types && Array.from(transfer.types).includes("Files"));
}

// An empty file is no document.
export function dropped_files(transfer) {
	return transfer && transfer.files ? Array.from(transfer.files).filter((file) => file.size > 0) : [];
}
