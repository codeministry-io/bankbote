from frappe.model.document import Document


class ReconciliationDiscountAccount(Document):
	# begin: auto-generated types
	# This code is auto-generated. Do not modify anything in this block.

	from typing import TYPE_CHECKING

	if TYPE_CHECKING:
		from frappe.types import DF

		discount_account: DF.Link | None
		item_account: DF.Link | None
		match_by: DF.Literal["Tax Account", "Account Without Tax"]
		note: DF.Data | None
		parent: DF.Data
		parentfield: DF.Data
		parenttype: DF.Data
		rate: DF.Percent
		side: DF.Literal["Granted to customers", "Received from suppliers"]
		tax_account: DF.Link | None
		use_item_account: DF.Check
	# end: auto-generated types

	pass
