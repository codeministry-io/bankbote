"""What Bankbote offers its sister apps as Python calls in the same process (docs/interfaces.md): the bank-side
settings of a company, which exist only here, and the booking of a voucher for a bank row with the workbench's own
builder and read-back. A sister app looks a function up at call time, `frappe.get_attr("bankbote.interface.<name>")`,
when "bankbote" is among the installed apps, and never imports Bankbote when its own modules are imported."""

import frappe

from bankbote import __version__

INTERFACE = 1
FUNCTIONS = ("bank_settings", "book_voucher", "check_voucher", "describe")
SETTINGS = "Reconciliation Settings"
DISCOUNT_ACCOUNT = "Reconciliation Discount Account"
SETTING_FIELDS = (
	"company",
	"enabled",
	"transit_account",
	"fee_account",
	"transfer_window_days",
	"sales_invoice_pattern",
	"purchase_invoice_pattern",
)
DISCOUNT_FIELDS = ("side", "match_by", "tax_account", "item_account", "discount_account", "use_item_account")


def describe() -> dict:
	"""The app, its version, the interface version and the functions it offers."""
	return {"app": "bankbote", "version": __version__, "interface": INTERFACE, "functions": list(FUNCTIONS)}


def bank_settings(company: str) -> dict | None:
	"""The Reconciliation Settings of the company as the bank-side settings of the app family, or None when the
	company has none. Read without the person's permissions, like a DocType read by name: the caller decides who
	sees what it does with them. Texts are "" and flags False where nothing is set."""
	if not isinstance(company, str) or not company:
		return None
	values = frappe.db.get_value(SETTINGS, company, list(SETTING_FIELDS), as_dict=True)
	if not values:
		return None
	rows = frappe.get_all(
		DISCOUNT_ACCOUNT,
		filters={"parenttype": SETTINGS, "parent": company, "parentfield": "discount_accounts"},
		fields=list(DISCOUNT_FIELDS),
		order_by="idx asc",
	)
	return {
		"company": values.company,
		"enabled": bool(values.enabled),
		"transit_account": values.transit_account or "",
		"fee_account": values.fee_account or "",
		"transfer_window_days": int(values.transfer_window_days or 0),
		"sales_invoice_pattern": values.sales_invoice_pattern or "",
		"purchase_invoice_pattern": values.purchase_invoice_pattern or "",
		"discount_accounts": [
			{
				"side": row.side or "",
				"match_by": row.match_by or "",
				"tax_account": row.tax_account or "",
				"item_account": row.item_account or "",
				"discount_account": row.discount_account or "",
				"use_item_account": bool(row.use_item_account),
			}
			for row in rows
		],
	}


def book_voucher(spec: dict) -> dict:
	"""Book the voucher a spec describes for its bank row and reconcile it with the row, as the session user, with
	the builder, the checks and the read-back of the Reconciliation Workbench; or refuse. Returns
	{"ok": True, "voucher": {"doctype", "name"}} or {"ok": False, "reason", "message"}. A payment of sales invoices of
	a company taxed on payments received carries the transfer of its output tax as the workbench books it; the spec
	does not mention it. ``notices``, a list of {"code", "message"}, is in the answer only when the caller should know
	something about the booked voucher. Commits nothing; on a
	refusal everything is rolled back to Bankbote's own savepoint. The voucher keeps the caller's remark as it is;
	the party account of a payment is the one its invoices are booked on."""
	from bankbote.reconciliation import posting

	return posting.book_voucher(spec)


def check_voucher(spec: dict) -> dict:
	"""The checks book_voucher makes before it books, as the session user, without booking, locking or writing
	anything: {"ok": True}, with the ``notices`` of book_voucher if there are any, when the voucher would be booked as
	the site stands now, otherwise the refusal
	{"ok": False, "reason", "message"} that book_voucher would give. A rule asks it when it decides, so that a
	decision it calls certain is one Bankbote books."""
	from bankbote.reconciliation import posting

	return posting.check_voucher(spec)
