"""The header of the Reconciliation Workbench, without Frappe: the companies a person may reconcile and the bank
accounts of each, with the IBAN in full in groups of four as everywhere on the page."""

from collections.abc import Iterable, Mapping

from bankbote.reconciliation import facts, icons


def _grouped(iban: str | None) -> str | None:
	"""A bank account without an IBAN, such as one of a payment service, has none to show."""
	return facts.group_iban(iban) if iban and iban.strip() else None


def build(
	settings: Iterable[Mapping],
	bank_accounts: Iterable[Mapping],
	can_set_up: bool,
	bank_images: Mapping[str, str] | None = None,
	bank_logos: Mapping[str, str] | None = None,
) -> dict[str, object]:
	"""``settings`` are the enabled Reconciliation Settings the person may read, ``bank_accounts`` the company
	bank accounts the person may read, each with the name of its ``bank`` if it has one; ``can_set_up`` tells
	the page whether to offer creating settings. ``bank_images`` holds the image file attached to a bank, by the
	bank's name and ``bank_logos`` the logo cached for the website of the bank of an account, by the account's name; the icon of an account is that image, else
	that logo, else the generic bank icon, else its initials."""
	accounts: dict[str, list[dict]] = {row["company"]: [] for row in settings}
	for account in bank_accounts:
		if account["company"] in accounts:
			label = account["account_name"] or account["name"]
			bank = account.get("bank")
			accounts[account["company"]].append(
				{
					"name": account["name"],
					"label": label,
					"iban": _grouped(account["iban"]),
					"icon": icons.account_icon(
						label,
						has_bank=bool(bank),
						image_url=(bank_images or {}).get(bank or "", ""),
						logo_url=(bank_logos or {}).get(account["name"], ""),
					),
				}
			)
	return {
		"companies": [
			{"name": company, "bank_accounts": sorted(rows, key=lambda row: (row["label"], row["name"]))}
			for company, rows in sorted(accounts.items())
		],
		"can_set_up": can_set_up,
	}
