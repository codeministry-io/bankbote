"""The icon next to a bank row, to the party of a candidate and to an own bank account, without Frappe.

The server decides what a person sees and the page draws it: every row, every candidate and every own bank
account carries an ``icon`` of this shape, the keys in ``KEYS``:

- ``kind``: ``image`` (``url`` is a file of the site; ``text`` holds the initials the page falls back to when the
  file does not load), ``icon`` (``name`` is a symbol of the desk's icon set, drawn with frappe.utils.icon) or
  ``initials`` (``text`` holds up to two letters);
- ``color``: a stable key of ``PALETTE``, chosen from the name, for the background of the initials.

The chain of a row's counterparty, the first hit wins: the image of the matched party (or, for a transfer between
own accounts, of the company); a brand from the alias table (brands.py); the icon of the row's category; the
initials of the counterparty's name. An own bank account: the image attached to its bank, the generic bank icon,
its initials. Everything a chain needs is read for a whole page at once (``Lookups``), never per row."""

import hashlib
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from bankbote.reconciliation import brands
from bankbote.reconciliation.facts import (
	BankRow,
	OwnBankAccount,
	has_value,
	normalise_iban,
)

IMAGE = "image"
ICON = "icon"
INITIALS = "initials"

# The colours of the desk's own palette for initials; the page maps each key to the desk's colours.
PALETTE = ("blue", "green", "yellow", "orange", "red", "purple", "pink", "cyan")

# The category of a row without a brand and the symbol of the desk's icon set that stands for it.
CATEGORIES = {
	"transfer": "arrow-left-right",
	"fee": "receipt-cent",
	"interest": "percent",
	"payroll": "banknote",
	"tax": "landmark",
	"card": "credit-card",
	"debit_return": "undo-2",
	"payment_service": "wallet",
}
# The kinds of business a brand of the alias table can have.
BRAND_CATEGORIES = {"retail": "shopping-cart", "delivery": "truck", "utility": "zap"}
BANK_ICON = "landmark"
UNKNOWN_ICON = "building-2"

# The ISO 20022 purpose codes a bank gives a payment, and the words of a bank's own name for the kind of
# transaction, in the folded spelling of brands.fold_words.
PURPOSE_CODES = {"SALA": "payroll", "TAXS": "tax", "INTE": "interest"}
PURPOSE_FIELD = "bankbote_purpose_code"
DEBIT_RETURN_WORDS = frozenset({"ruecklastschrift", "rucklastschrift"})
CARD_WORDS = frozenset({"kartenzahlung", "girocard", "debitkarte", "kreditkarte"})
FEE_WORDS = frozenset({"entgelt", "entgelte", "gebuehr", "gebuehren", "fee", "fees"})
INTEREST_WORDS = frozenset({"zins", "zinsen", "interest"})

# Frappe serves the files of a site from these folders; nothing else is drawn as an image.
FILE_FOLDERS = ("/files/", "/private/files/")

KEYS = ("kind", "url", "name", "text", "color")


@dataclass(frozen=True)
class IconView:
	kind: str
	url: str
	name: str
	text: str
	color: str


@dataclass(frozen=True)
class Lookups:
	"""What the icons of one page need, read in a few queries: ``party_images`` the image file of a party by
	(party type, party), ``party_by_iban`` the one party of a counterparty IBAN, ``individuals`` the parties that
	are natural persons, ``own_ibans`` the IBANs of the company's own accounts, ``company_logo`` the logo of the
	company and ``aliases`` the table of brands."""

	party_images: Mapping[tuple[str, str], str] = field(default_factory=dict)
	party_by_iban: Mapping[str, tuple[str, str]] = field(default_factory=dict)
	individuals: frozenset[tuple[str, str]] = frozenset()
	own_ibans: frozenset[str] = frozenset()
	company_logo: str = ""
	aliases: tuple[brands.Alias, ...] = ()


NO_LOOKUPS = Lookups()


def site_file(url: object) -> str:
	"""The url if it is a file of the site, else nothing: no other address is ever drawn, so the page makes no
	request to anybody else."""
	if (
		isinstance(url, str)
		and url.startswith(FILE_FOLDERS)
		and ".." not in url
		and not any(char in url for char in "\"'<>\\\n\r")
	):
		return url
	return ""


def colour_key(text: str) -> str:
	"""A colour of the palette that stays the same for the same name."""
	digest = hashlib.md5(" ".join(text.split()).casefold().encode(), usedforsecurity=False).digest()
	return PALETTE[digest[0] % len(PALETTE)]


def initials(text: str) -> str:
	"""The first letters of the first two words."""
	return "".join(word[0] for word in re.findall(r"[^\W_]+", text)[:2]).upper()


def image_icon(url: str, text: str) -> dict:
	return _plain(IconView(IMAGE, url, "", initials(text), colour_key(text)))


def glyph_icon(name: str, text: str, *, colour: str | None = None) -> dict:
	return _plain(IconView(ICON, "", name, initials(text), colour or colour_key(name)))


def initials_icon(text: str, *, colour: str | None = None, letters: str | None = None) -> dict:
	return _plain(IconView(INITIALS, "", "", letters or initials(text), colour or colour_key(text)))


def _plain(view: IconView) -> dict:
	return {key: getattr(view, key) for key in KEYS}


def party_by_iban(entries: Iterable[tuple[str, str, str]]) -> dict[str, tuple[str, str]]:
	"""The party of each IBAN named by exactly one party; an IBAN of two parties says nothing."""
	found: dict[str, set[tuple[str, str]]] = {}
	for iban, party_type, party in entries:
		if iban and iban.strip():
			found.setdefault(normalise_iban(iban), set()).add((party_type, party))
	return {iban: next(iter(parties)) for iban, parties in found.items() if len(parties) == 1}


def safe_images(images: Mapping[tuple[str, str], object]) -> dict[tuple[str, str], str]:
	"""The images of parties that are files of the site."""
	return {party: url for party, value in images.items() if (url := site_file(value))}


def brand_table() -> tuple[brands.Alias, ...]:
	"""The alias table the app ships."""
	return brands.load(frozenset(CATEGORIES) | frozenset(BRAND_CATEGORIES))


def _party_of(row: BankRow, lookups: Lookups) -> tuple[str, str] | None:
	if has_value(row.party_type) and has_value(row.party):
		return row.party_type, row.party
	if has_value(row.counterparty_iban):
		return lookups.party_by_iban.get(normalise_iban(row.counterparty_iban))
	return None


def category_of(
	row: BankRow, account: OwnBankAccount | None, lookups: Lookups, *, service_fee: bool
) -> str | None:
	"""The kind of a row that has none of a brand: the first signal in this order is the category."""
	if has_value(row.counterparty_iban) and normalise_iban(row.counterparty_iban) in lookups.own_ibans:
		return "transfer"
	if service_fee:
		return "fee"
	purpose = row.field(PURPOSE_FIELD)
	if has_value(purpose) and purpose.strip().upper() in PURPOSE_CODES:
		return PURPOSE_CODES[purpose.strip().upper()]
	words = set(brands.fold_words(row.transaction_type)) if has_value(row.transaction_type) else set()
	if words & DEBIT_RETURN_WORDS or {"return", "debit"} <= words:
		return "debit_return"
	for category, signals in (("card", CARD_WORDS), ("fee", FEE_WORDS), ("interest", INTEREST_WORDS)):
		if words & signals:
			return category
	return "payment_service" if account is not None and account.is_payment_service else None


def _name_of(row: BankRow) -> str:
	if has_value(row.counterparty_name):
		return row.counterparty_name.strip()
	return row.party.strip() if has_value(row.party) else ""


def row_icon(row: BankRow, account: OwnBankAccount | None, lookups: Lookups, *, service_fee: bool) -> dict:
	"""The icon of a row's counterparty, by the chain in the module's description."""
	name = _name_of(row)
	party = _party_of(row, lookups)
	category = category_of(row, account, lookups, service_fee=service_fee)
	if party in lookups.party_images:
		return image_icon(lookups.party_images[party], name)
	if category == "transfer" and lookups.company_logo:
		return image_icon(lookups.company_logo, name)
	if name and party not in lookups.individuals and (brand := brands.match(name, lookups.aliases)):
		if brand.category:
			return glyph_icon(
				{**CATEGORIES, **BRAND_CATEGORIES}[brand.category], brand.name, colour=colour_key(brand.brand)
			)
		return initials_icon(brand.name, colour=colour_key(brand.brand))
	if category:
		return glyph_icon(CATEGORIES[category], name, colour=colour_key(category))
	return initials_icon(name) if initials(name) else glyph_icon(UNKNOWN_ICON, "")


def party_icon(party_type: str, party: str, name: str, lookups: Lookups) -> dict:
	"""The icon of the party of a candidate: its image, else the initials of its name."""
	text = name or party
	if (party_type, party) in lookups.party_images:
		return image_icon(lookups.party_images[(party_type, party)], text)
	return initials_icon(text) if initials(text) else glyph_icon(UNKNOWN_ICON, "")


def account_icon(label: str, *, has_bank: bool, image_url: str) -> dict:
	"""The icon of an own bank account: the image attached to its bank, the generic bank icon, its initials."""
	if url := site_file(image_url):
		return image_icon(url, label)
	if has_bank:
		return glyph_icon(BANK_ICON, label, colour=colour_key(BANK_ICON))
	return initials_icon(label)
