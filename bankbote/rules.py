"""What a delivered statement must be, without Frappe: its year and number, its file name and source path, the hash
of its content and its title. Each refusal carries an English message that the desk translates; no message
repeats a value it was given, so neither the content of a file nor a path or name of the source reaches a
response or a log."""

import hashlib
import re

# A Data field of Frappe holds 140 characters.
DATA_LENGTH = 140
# Year and number are information as the source has it, never part of the identity of a statement: a number
# may repeat within a year. An Int field of Frappe is a signed 32-bit column.
YEARS = range(1000, 10000)
NUMBERS = range(1, 1_000_000_000)
UNKNOWN = 0

YEAR_INVALID = "The year of a bank statement must be empty or a whole number from 1000 to 9999."
NUMBER_INVALID = "The number of a bank statement must be empty or a whole number from 1 to 999999999."
FILE_NAME_MISSING = "The file has no name."
FILE_NAME_INVALID = (
	"The file name must be a plain name without a path or control characters; send the path as source_path."
)
FILE_NAME_TOO_LONG = "The file name is longer than 140 characters."
SOURCE_PATH_INVALID = "source_path must be a relative path below the folder of the account, without '..' and control characters."
SOURCE_PATH_TOO_LONG = "source_path is longer than 140 characters."
FILE_MISSING = "No file was sent in the part file."
FILE_EMPTY = "The file is empty."
MESSAGES = (
	YEAR_INVALID,
	NUMBER_INVALID,
	FILE_NAME_MISSING,
	FILE_NAME_INVALID,
	FILE_NAME_TOO_LONG,
	SOURCE_PATH_INVALID,
	SOURCE_PATH_TOO_LONG,
	FILE_MISSING,
	FILE_EMPTY,
)

_DIGITS = re.compile(r"[0-9]+")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


class Refused(ValueError):
	"""A value a statement cannot carry; ``message`` is one of MESSAGES."""

	def __init__(self, message: str):
		super().__init__(message)
		self.message = message


def _optional_int(value: object, allowed: range, message: str) -> int:
	"""Nothing given is unknown, and so is the 0 an Int field of Frappe holds when it was never set; a value that
	was given must lie in its range, so a request that sends "0" is refused."""
	if value is None or (isinstance(value, str) and not value.strip()):
		return UNKNOWN
	if isinstance(value, bool):
		raise Refused(message)
	if isinstance(value, int):
		if value == UNKNOWN:
			return UNKNOWN
		number = value
	elif isinstance(value, str) and _DIGITS.fullmatch(value.strip()):
		number = int(value.strip())
	else:
		raise Refused(message)
	if number not in allowed:
		raise Refused(message)
	return number


def statement_year(value: object) -> int:
	"""The year of a statement, 0 when it is not known."""
	return _optional_int(value, YEARS, YEAR_INVALID)


def statement_number(value: object) -> int:
	"""The number of a statement within its year, 0 when it is not known."""
	return _optional_int(value, NUMBERS, NUMBER_INVALID)


def file_name(value: str | None) -> str:
	"""The name a file had at the source: one plain name, never a path."""
	if not value or not value.strip():
		raise Refused(FILE_NAME_MISSING)
	if "/" in value or "\\" in value or value in {".", ".."} or _CONTROL.search(value):
		raise Refused(FILE_NAME_INVALID)
	if len(value) > DATA_LENGTH:
		raise Refused(FILE_NAME_TOO_LONG)
	return value


def source_path(value: str | None) -> str:
	"""The path of the file below the folder of its account at the source, empty when it is not known."""
	if value is None or not value.strip():
		return ""
	parts = value.replace("\\", "/").split("/")
	if value.startswith(("/", "\\")) or ".." in parts or "" in parts or _CONTROL.search(value):
		raise Refused(SOURCE_PATH_INVALID)
	if len(value) > DATA_LENGTH:
		raise Refused(SOURCE_PATH_TOO_LONG)
	return value


def content(value: bytes | None) -> bytes:
	"""The content of a delivered file, which must not be empty."""
	if value is None:
		raise Refused(FILE_MISSING)
	if not value:
		raise Refused(FILE_EMPTY)
	return value


def sha256(value: bytes) -> str:
	"""The SHA-256 of a content in 64 lower-case hexadecimal digits."""
	return hashlib.sha256(value).hexdigest()


def title(bank_account: str, year: int, number: int, name: str) -> str:
	"""The title of a statement: its account with year and number, or with its file name when either is unknown."""
	part = f"{year}/{number}" if year and number else name
	return f"{bank_account} {part}"[:DATA_LENGTH]
