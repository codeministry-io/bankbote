"""Recognising a brand in the text a bank gives a counterparty, without Frappe.

``normalise`` turns a noisy text such as ``KARTENZAHLUNG EXAMPLEMARKT 4711 FIL 03 SAGT DANKE`` into its words;
``match`` finds the brand whose alias is the longest run of those words. The aliases come from a table in the
data file ``brand_aliases.json``, which ships empty: the app brings the mechanism, and what the table holds is
the decision of whoever maintains it. A table is a list of entries with these keys::

    {"brand": "key", "name": "Display name", "category": "retail" or null, "names": ["Alias", "Other alias"]}

``brand`` is a unique key of lower-case letters, digits and hyphens, ``category`` null or a category the icons
know, ``names`` one to four words each after normalising."""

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
		"paypal",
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


def fold_words(text: str) -> tuple[str, ...]:
	"""The words of a text in lower case, umlauts spelled out and accents removed; nothing is dropped."""
	folded = unicodedata.normalize("NFKD", text.casefold().translate(UMLAUTS))
	return tuple(re.findall(r"[a-z0-9]+", "".join(c for c in folded if not unicodedata.combining(c))))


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
		if not isinstance(entry, dict) or set(entry) != ENTRY_KEYS:
			raise ValueError(f"an entry has exactly the keys {sorted(ENTRY_KEYS)}")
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
		found.append(Alias(brand, name.strip(), category, words))
	return tuple(found)


def load(categories: Collection[str]) -> tuple[Alias, ...]:
	"""The table the app ships."""
	return parse(json.loads(DATA_FILE.read_text(encoding="utf-8")), categories)


def _runs(words: tuple[str, ...], name: tuple[str, ...]) -> bool:
	return any(words[start : start + len(name)] == name for start in range(len(words) - len(name) + 1))


def match(text: str, aliases: Collection[Alias]) -> Alias | None:
	"""The brand of the longest name found in the text as a run of whole words. Two brands with a name of the same
	length found in one text are no match: the text does not say which is meant."""
	words = normalise(text)
	best: Mapping[str, Alias] = {}
	length = 0
	for alias in aliases:
		for name in alias.names:
			if not _runs(words, name) or len(name) < length:
				continue
			if len(name) > length:
				best, length = {}, len(name)
			best = {**best, alias.brand: alias}
	return next(iter(best.values())) if len(best) == 1 else None
