"""A pattern of invoice numbers derived from the numbers a company already has, without Frappe, so that a bookkeeper
does not have to write a regular expression (docs/reconciliation.md, "Settings").

Each number is read with its runs of whitespace reduced to one blank, as the search of a text reads it
(safe_pattern.collapsed), and then as its shape: a run of letters is kept as it is and compared without regard to case, a run of
digits becomes a run of digits, and any other character is kept, escaped where a regular expression needs it. Numbers of the same shape differ only in their
digits; their runs of digits take the lengths seen, such as `\\d{4}` or `\\d{2,4}`. The most common shapes are joined
with `|` until `COVERAGE` of the numbers match or the pattern would grow beyond `MAX_LENGTH`. The result says how many
of the numbers it matches completely, as the matcher of the family matches them (safe_pattern: ignoring case, a
number of at most its MAX_NUMBER characters), so that a person can judge it before taking it; a pattern the matcher
does not read, such as one with a run of more digits than it repeats, is no proposal.
A derived pattern uses only literals, `\\d{n}`, `\\d{n,m}` and `|`, which Automatisierungsbote's safe subset of
patterns reads as well."""

import re
from collections.abc import Iterable
from dataclasses import dataclass

from bankbote.reconciliation import safe_pattern

SPECIAL = frozenset(".^$*+?{}[]()|\\")
"""The characters a pattern escapes to read them literally; a hyphen and a slash read literally as they are."""
COVERAGE = 0.95
MAX_LENGTH = 200
RUNS = re.compile(r"[^\W\d_]+|\d+|.", re.DOTALL)


@dataclass(frozen=True)
class Derived:
	"""A derived pattern, or None without numbers; how many of the distinct numbers it matches, of how many, and the
	share in whole percent, rounded down; and one number of each shape it takes, as an example."""

	pattern: str | None
	matched: int
	total: int
	examples: tuple[str, ...] = ()

	@property
	def share(self) -> int:
		return self.matched * 100 // self.total if self.total else 0


def _skeleton(number: str) -> tuple[tuple[str, str], ...]:
	parts = []
	for run in RUNS.findall(number):
		if run.isdigit():
			parts.append(("digits", ""))
		elif run.isalpha():
			parts.append(("letters", run.casefold()))
		else:
			parts.append(("other", run))
	return tuple(parts)


def _render(numbers: list[str]) -> str:
	runs = [RUNS.findall(number) for number in numbers]
	pieces = []
	for index, run in enumerate(runs[0]):
		if run.isdigit():
			lengths = [len(item[index]) for item in runs]
			low, high = min(lengths), max(lengths)
			pieces.append(f"\\d{{{low}}}" if low == high else f"\\d{{{low},{high}}}")
		elif run in SPECIAL:
			pieces.append(f"\\{run}")
		else:
			pieces.append(run)
	return "".join(pieces)


def derive_pattern(numbers: Iterable[object]) -> Derived:
	"""The pattern of the most common shapes of the numbers, how many of the distinct numbers it matches completely,
	and an example of each shape it takes."""
	distinct = list(
		dict.fromkeys(
			safe_pattern.collapsed(number) for number in numbers if isinstance(number, str) and number.strip()
		)
	)
	if not distinct:
		return Derived(None, 0, 0)
	shapes: dict[tuple, list[str]] = {}
	for number in distinct:
		shapes.setdefault(_skeleton(number), []).append(number)
	ordered = sorted(shapes.values(), key=len, reverse=True)
	chosen: list[list[str]] = []
	rendered: list[str] = []
	for group in ordered:
		if sum(len(item) for item in chosen) >= COVERAGE * len(distinct):
			break
		piece = _render(group)
		if len("|".join([*rendered, piece])) > MAX_LENGTH:
			break
		chosen.append(group)
		rendered.append(piece)
	if not chosen:
		return Derived(None, 0, len(distinct))
	pattern = "|".join(rendered)
	try:
		compiled = safe_pattern.compile_pattern(pattern)
	except safe_pattern.PatternError:
		return Derived(None, 0, len(distinct))
	matched = sum(1 for number in distinct if compiled.fullmatch(number))
	return Derived(pattern, matched, len(distinct), tuple(group[0] for group in chosen))
