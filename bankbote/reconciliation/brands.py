"""Recognising a brand in the text a bank gives a counterparty, without Frappe.

``normalise`` turns a noisy text such as ``KARTENZAHLUNG EXAMPLEMARKT 4711 FIL 03 SAGT DANKE`` into its words;
``match`` finds the brand whose alias is the longest run of those words. The aliases come from the table in the
data file ``brand_aliases.json``: real brand names with the text patterns under which they appear in bank texts
and their official domain, as data and without artwork. A table is a list of entries with these keys::

    {
        "brand": "key",
        "name": "Display name",
        "category": "retail" or null,
        "names": ["Alias", "Other alias"],
        "domain": "example.com",
        "overlaps": ["other-key"],
    }

``brand`` is a unique key of lower-case letters, digits and hyphens, ``category`` null or a category the icons
know, ``names`` one to four words each after normalising, ``domain`` (optional) the official host name of the
brand, the only thing ever sent to a logo provider, ``overlaps`` (optional) the brands whose names contain a name
of this one or the other way round, which the tests of the shipped table otherwise refuse.

A payment service (category ``payment_service``) is named in a text next to the merchant it paid; the merchant
wins over the service when both are found."""

import json
import re
import unicodedata
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from pathlib import Path

DATA_FILE = Path(__file__).with_name("brand_aliases.json")

MAX_WORDS = 4
BRAND_KEY = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
ENTRY_KEYS = frozenset({"brand", "name", "category", "names"})
OPTIONAL_KEYS = frozenset({"domain", "overlaps"})
SERVICE_CATEGORY = "payment_service"
DOMAIN = re.compile(r"(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}")

# What terminals, card schemes and banks put around a name; none of it says who the counterparty is.
NOISE = frozenset(
	{
		"kartenzahlung",
		"girocard",
		"lastschrift",
		"sagt",
		"danke",
		"vielen",
		"dank",
		"pos",
		"terminal",
		"filiale",
		"fil",
		"nr",
		"mktp",
	}
)
UMLAUTS = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"})


@dataclass(frozen=True)
class Alias:
	"""One brand of the table: ``names`` are the word runs that name it."""

	brand: str
	name: str
	category: str | None
	names: tuple[tuple[str, ...], ...]
	domain: str | None = None
	overlaps: tuple[str, ...] = ()


def fold_words(text: str) -> tuple[str, ...]:
	"""The words of a text in lower case, umlauts spelled out and accents removed; nothing is dropped."""
	folded = unicodedata.normalize("NFKD", text.casefold().translate(UMLAUTS))
	return tuple(re.findall(r"[a-z0-9]+", "".join(c for c in folded if not unicodedata.combining(c))))


def is_domain(value: object) -> bool:
	"""Whether the value is a host name in lower case such as ``example.com``: letters, digits and hyphens in
	labels, at least one dot, a TLD of letters; no scheme, port, path, user or address."""
	return isinstance(value, str) and DOMAIN.fullmatch(value) is not None


def normalise(text: str) -> tuple[str, ...]:
	"""The words that can name a counterparty: without numbers (store, terminal and card numbers) and noise."""
	return tuple(
		word for word in fold_words(text) if word not in NOISE and not any(c.isdigit() for c in word)
	)


def parse(table: object, categories: Collection[str]) -> tuple[Alias, ...]:
	"""The aliases of a table; a table that is not valid is refused as a whole."""
	if not isinstance(table, dict) or set(table) != {"aliases"} or not isinstance(table["aliases"], list):
		raise ValueError('a table of brand aliases is {"aliases": [...]}')
	found: list[Alias] = []
	for entry in table["aliases"]:
		if not isinstance(entry, dict) or not ENTRY_KEYS <= set(entry) <= ENTRY_KEYS | OPTIONAL_KEYS:
			raise ValueError(f"an entry has the keys {sorted(ENTRY_KEYS)} and maybe {sorted(OPTIONAL_KEYS)}")
		brand, name, category, names = (entry[key] for key in ("brand", "name", "category", "names"))
		if not isinstance(brand, str) or not BRAND_KEY.match(brand):
			raise ValueError(f"{brand!r} is no brand key")
		if any(alias.brand == brand for alias in found):
			raise ValueError(f"the brand {brand} is twice in the table")
		if not isinstance(name, str) or not name.strip():
			raise ValueError(f"the brand {brand} has no name")
		if category is not None and category not in categories:
			raise ValueError(f"the brand {brand} has the unknown category {category!r}")
		if not isinstance(names, list) or not names or not all(isinstance(item, str) for item in names):
			raise ValueError(f"the brand {brand} needs a list of names")
		words = tuple(dict.fromkeys(normalise(item) for item in names))
		if not all(0 < len(item) <= MAX_WORDS for item in words):
			raise ValueError(f"a name of the brand {brand} has no word or more than {MAX_WORDS}")
		domain = entry.get("domain")
		if domain is not None:
			domain = domain.lower() if isinstance(domain, str) else domain
			if not is_domain(domain):
				raise ValueError(f"the brand {brand} has no valid domain")
		overlaps = entry.get("overlaps", [])
		if not isinstance(overlaps, list) or not all(isinstance(item, str) for item in overlaps):
			raise ValueError(f"the overlaps of the brand {brand} are a list of brand keys")
		found.append(Alias(brand, name.strip(), category, words, domain, tuple(overlaps)))
	keys = {alias.brand for alias in found}
	for alias in found:
		if not set(alias.overlaps) <= keys - {alias.brand}:
			raise ValueError(f"the overlaps of the brand {alias.brand} name brands the table does not have")
	return tuple(found)


def load(categories: Collection[str]) -> tuple[Alias, ...]:
	"""The table the app ships."""
	return parse(json.loads(DATA_FILE.read_text(encoding="utf-8")), categories)


def _runs(words: tuple[str, ...], name: tuple[str, ...]) -> bool:
	return any(words[start : start + len(name)] == name for start in range(len(words) - len(name) + 1))


def match(text: str, aliases: Collection[Alias]) -> Alias | None:
	"""The brand of the longest name found in the text as a run of whole words. Two brands with a name of the same
	length found in one text are no match: the text does not say which is meant. A payment service counts only
	when no other brand is found, so that the merchant behind it wins."""
	words = normalise(text)
	found = [(alias, len(name)) for alias in aliases for name in alias.names if _runs(words, name)]
	pool = [item for item in found if item[0].category != SERVICE_CATEGORY] or found
	longest = max((length for _alias, length in pool), default=0)
	best: Mapping[str, Alias] = {alias.brand: alias for alias, length in pool if length == longest}
	return next(iter(best.values())) if len(best) == 1 else None
