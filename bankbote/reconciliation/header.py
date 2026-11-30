"""The header of the Reconciliation Workbench, without Frappe: the companies a person may reconcile and the bank
accounts of each, with the IBAN masked as everywhere else in Bankbote."""

from collections.abc import Iterable, Mapping

# The first and the last four characters of an IBAN stay visible: the country and check digits, and the end of
# the account number, which is how people tell their accounts apart.
SHOWN = 4
ELLIPSIS = "…"


def mask_iban(iban: str | None) -> str | None:
	compact = "".join((iban or "").split()).upper()
	if not compact:
		return None
	if len(compact) <= 2 * SHOWN:
		return ELLIPSIS
	return f"{compact[:SHOWN]}{ELLIPSIS}{compact[-SHOWN:]}"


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
					"iban": mask_iban(account["iban"]),
				}
			)
	return {
		"companies": [
			{"name": company, "bank_accounts": sorted(rows, key=lambda row: (row["label"], row["name"]))}
			for company, rows in sorted(accounts.items())
		],
		"can_set_up": can_set_up,
	}
