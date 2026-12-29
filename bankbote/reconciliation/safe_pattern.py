"""The safe subset of regular expressions the app family takes for patterns of invoice numbers, without Frappe.

A pattern of the Reconciliation Settings is read by the workbench and by Automatisierungsbote's rules, whose engine
runs every pattern in time linear in the length of the text and therefore understands only this subset. The settings
refuse any other pattern when they are saved, so that a pattern never means something to one reader and nothing to
the other. The subset:

- a literal character; the characters `. ^ $ * + ? { } [ ] ( ) | \\ - /` are escaped with `\\` to be literal;
- `.`, `\\d \\D \\w \\W \\s \\S`, and a class such as `[a-z0-9_]` or `[^0-9]`;
- `*`, `+`, `?`, `{n}`, `{n,}` and `{n,m}` after one of these, with n and m at most `MAX_REPEAT`;
- `^` at the start and `$` at the end of an alternative, and `|` between alternatives.

Groups, back references, look-arounds, lazy or possessive quantifiers and flags are refused."""

MAX_LENGTH = 200
MAX_REPEAT = 50
MAX_STEPS = 400
ESCAPABLE = frozenset(".^$*+?{}[]()|\\-/")
QUANTIFIERS = frozenset("*+?{")


class PatternError(ValueError):
	"""A pattern outside the safe subset, with an English sentence of what is wrong."""


class _Reader:
	def __init__(self, source: str) -> None:
		self.source = source
		self.index = 0

	def peek(self) -> str | None:
		return self.source[self.index] if self.index < len(self.source) else None

	def take(self) -> str:
		char = self.peek()
		if char is None:
			raise PatternError("the pattern ends too early")
		self.index += 1
		return char


def check(source: object) -> None:
	"""Raises PatternError unless the pattern is in the safe subset."""
	if not isinstance(source, str) or not source:
		raise PatternError("a pattern is a non-empty text")
	if len(source) > MAX_LENGTH:
		raise PatternError(f"a pattern has at most {MAX_LENGTH} characters")
	reader = _Reader(source)
	steps = _alternative(reader)
	while reader.peek() == "|":
		reader.take()
		steps += _alternative(reader)
	if steps > MAX_STEPS:
		raise PatternError(f"the pattern repeats too much; it may have at most {MAX_STEPS} steps")


def _alternative(reader: _Reader) -> int:
	if reader.peek() == "^":
		reader.take()
	steps = 0
	while (char := reader.peek()) is not None and char != "|":
		if char == "$":
			reader.take()
			if reader.peek() not in (None, "|"):
				raise PatternError(
					"'$' may only end an alternative; escape it as '\\$' to match a dollar sign"
				)
			break
		_atom(reader)
		minimum, maximum = _quantifier(reader)
		steps += minimum + (1 if maximum is None else maximum - minimum)
		if steps > MAX_STEPS:
			raise PatternError(f"the pattern repeats too much; it may have at most {MAX_STEPS} steps")
	if not steps:
		raise PatternError("an empty alternative would match every text")
	return steps


def _atom(reader: _Reader) -> None:
	char = reader.take()
	if char == "\\":
		_escape(reader)
	elif char == "[":
		_class(reader)
	elif char in "()":
		raise PatternError("groups are not supported; use '|' between whole alternatives")
	elif char in QUANTIFIERS:
		raise PatternError(f"{char!r} must follow something to repeat; escape it to match it")
	elif char == "^":
		raise PatternError("'^' may only start an alternative; escape it as '\\^' to match it")
	elif char in "]}":
		raise PatternError(f"{char!r} must be escaped")


def _escape(reader: _Reader) -> str | None:
	"""The literal character of an escape, None for a named class such as \\d."""
	char = reader.take()
	if char in "dwsDWS":
		return None
	if char in ESCAPABLE:
		return char
	raise PatternError(f"'\\{char}' is not supported")


def _class(reader: _Reader) -> None:
	if reader.peek() == "^":
		reader.take()
	found = False
	while (char := reader.take()) != "]":
		found = True
		if char == "[":
			raise PatternError("'[' must be escaped inside a class")
		low = _escape(reader) if char == "\\" else char
		if low is None:
			continue
		if reader.peek() == "-" and reader.source[reader.index + 1 : reader.index + 2] not in ("", "]"):
			reader.take()
			end = reader.take()
			high = _escape(reader) if end == "\\" else end
			if high is None:
				raise PatternError("a range ends with a single character")
			if high < low:
				raise PatternError(f"the range {low}-{high} runs backwards")
	if not found:
		raise PatternError("an empty class matches nothing")


def _number(reader: _Reader) -> int | None:
	digits = ""
	while (char := reader.peek()) is not None and char.isascii() and char.isdigit():
		digits += reader.take()
	return int(digits) if digits else None


def _quantifier(reader: _Reader) -> tuple[int, int | None]:
	char = reader.peek()
	if char is None or char not in QUANTIFIERS:
		return 1, 1
	reader.take()
	if char == "*":
		bounds: tuple[int, int | None] = (0, None)
	elif char == "+":
		bounds = (1, None)
	elif char == "?":
		bounds = (0, 1)
	else:
		bounds = _braces(reader)
	following = reader.peek()
	if following is not None and following in QUANTIFIERS:
		raise PatternError("a quantifier may not follow a quantifier")
	return bounds


def _braces(reader: _Reader) -> tuple[int, int | None]:
	minimum = _number(reader)
	if minimum is None:
		raise PatternError("'{' starts a repetition such as {2} or {1,3}; escape it to match it")
	maximum: int | None = minimum
	if reader.peek() == ",":
		reader.take()
		maximum = _number(reader)
	if reader.take() != "}":
		raise PatternError("a repetition such as {1,3} is not closed")
	if minimum > MAX_REPEAT or (maximum is not None and maximum > MAX_REPEAT):
		raise PatternError(f"a repetition is at most {MAX_REPEAT}")
	if maximum is not None and maximum < minimum:
		raise PatternError(f"the repetition {{{minimum},{maximum}}} runs backwards")
	return minimum, maximum
