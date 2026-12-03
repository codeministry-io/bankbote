"""How the workbench names a party, without Frappe. A customer's or supplier's id may be a number that nobody can
read, its name is the title (``customer_name``, ``supplier_name``, ``employee_name``): wherever the page or a
sentence of the server shows a party, it shows the name with the id behind it, and the id alone where the name is
the id or not known, as for a party that no longer exists or that the person may not read."""

from collections.abc import Mapping


def label(party: str | None, name: str | None = "") -> str:
	"""``"Example Parcel Ltd (70404)"``; the id alone where the name says nothing more; nothing without a party."""
	party = (party or "").strip()
	name = (name or "").strip()
	if not party:
		return ""
	return f"{name} ({party})" if name and name != party else party


def of(names: Mapping[tuple[str, str], str], party_type: str, party: str) -> str:
	"""The label of a party from the names a page read of its parties, by (party type, party)."""
	return label(party, names.get((party_type, party), ""))
