"""The header of the Reconciliation Workbench, without Frappe: the companies a person may reconcile and the bank
accounts of each, with the IBAN in full in groups of four as everywhere on the page."""

from collections.abc import Iterable, Mapping

from bankbote.reconciliation import facts


def _grouped(iban: str | None) -> str | None:
	"""A bank account without an IBAN, such as one of a payment service, has none to show."""
	return facts.group_iban(iban) if iban and iban.strip() else None


def build(
	settings: Iterable[Mapping], bank_accounts: Iterable[Mapping], can_set_up: bool
) -> dict[str, object]:
	"""``settings`` are the enabled Reconciliation Settings the person may read, ``bank_accounts`` the company
	bank accounts the person may read; ``can_set_up`` tells the page whether to offer creating settings."""
	accounts: dict[str, list[dict]] = {row["company"]: [] for row in settings}
	for account in bank_accounts:
		if account["company"] in accounts:
			accounts[account["company"]].append(
				{
					"name": account["name"],
					"label": account["account_name"] or account["name"],
					"iban": _grouped(account["iban"]),
				}
			)
	return {
		"companies": [
			{"name": company, "bank_accounts": sorted(rows, key=lambda row: (row["label"], row["name"]))}
			for company, rows in sorted(accounts.items())
		],
		"can_set_up": can_set_up,
	}
