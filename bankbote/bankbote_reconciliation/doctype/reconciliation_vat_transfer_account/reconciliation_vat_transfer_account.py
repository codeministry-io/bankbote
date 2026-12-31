from frappe.model.document import Document


class ReconciliationVATTransferAccount(Document):
	# begin: auto-generated types
	# This code is auto-generated. Do not modify anything in this block.

	from typing import TYPE_CHECKING

	if TYPE_CHECKING:
		from frappe.types import DF

		due_account: DF.Link | None
		due_rate: DF.Percent
		not_due_account: DF.Link | None
		not_due_rate: DF.Percent
		note: DF.Data | None
		parent: DF.Data
		parentfield: DF.Data
		parenttype: DF.Data
	# end: auto-generated types

	pass
