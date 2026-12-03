"""The files of one drop as documents, without Frappe (docs/reconciliation.md, "Several files in one drop").

Files that arrive together are a bundle. A PDF with an e-invoice embedded is one document, and so is a PDF with a
separate XML of the same invoice; an XML alone is a document whose data is the XML; a PDF or an image without
data is a document read by hand. The XML is the data wherever there is one. A PDF is paired with an XML by what
the files are, strongest evidence first: the XML names the PDF as its attached document; the text of the PDF
names the invoice number (and, where the number alone leaves it open, the gross total); for PDFs without text,
the names the files were dropped with answer each other one to one. Never by the name the site stored a file
under, and never against the evidence: a PDF whose text names another invoice of the drop is not paired by its
name. Otherwise the files stay apart and say so. An XML that is no readable e-invoice is never hidden: it is
attached to the PDF it came with and named with its reason."""

import io
import re
from collections.abc import Sequence
from dataclasses import dataclass, field

import pypdf

from bankbote.reconciliation import capture_names as names
from bankbote.reconciliation.capture_names import sentence

XML = "xml"
PDF = "pdf"
OTHER = "other"

# The part a file plays in its document.
BOTH = "both"
DATA = "data"
VIEW = "view"
DOCUMENT = "document"
UNREADABLE_XML = "unreadable_xml"

PAGES_READ = 5
MIN_NUMBER = 4
"""A number shorter than this is found in too many texts to pair by."""


HASH_SUFFIX = 6
"""Frappe stores a file under its name with six characters before the extension when the name is taken on disk:
the end of the content hash, else six random hexadecimal characters (frappe.core.doctype.file.utils.get_file_name)."""


@dataclass(frozen=True)
class Item:
	"""A file of the drop: its name and file name, its kind, the data of the e-invoice it holds (or None, with the
	reason it is none, for an XML) and, for a PDF, its text; the name it was dropped with when the site stored it
	under another, and for an XML the file names of the documents it says it is sent with."""

	name: str
	file_name: str
	kind: str
	data: dict | None = None
	reason: str = ""
	text: str = ""
	dropped_name: str = ""
	references: tuple[str, ...] = ()

	@property
	def dropped(self) -> str:
		return self.dropped_name or self.file_name


@dataclass(eq=False)
class Group:
	"""One document: its files with their parts, the data of its e-invoice and the notes about its pairing."""

	members: list[tuple[Item, str]] = field(default_factory=list)
	data: dict | None = None
	notes: list[dict] = field(default_factory=list)

	@property
	def id(self) -> str:
		return self.members[0][0].name

	@property
	def number(self) -> str:
		return str((self.data or {}).get("number") or "")


def kind_of(file_name: str) -> str:
	lower = file_name.lower()
	return XML if lower.endswith(".xml") else PDF if lower.endswith(".pdf") else OTHER


def pdf_text(content: bytes) -> str:
	"""The text of the first pages of a PDF; empty for a scan, an encrypted or a damaged file."""
	try:
		reader = pypdf.PdfReader(io.BytesIO(content))
		if reader.is_encrypted:
			return ""
		return " ".join((page.extract_text() or "") for page in reader.pages[:PAGES_READ])
	except Exception:  # pypdf raises its own and standard errors for damaged files
		return ""


def _split(file_name: str) -> tuple[str, str]:
	stem, dot, extension = file_name.rpartition(".")
	return (stem, dot + extension) if dot else (file_name, "")


def as_dropped(file_name: str, content_hash: str) -> str:
	"""The name a file was dropped with, read back from the name Frappe stored it under: the stored name without
	the end of its own content hash before the extension. Any other name is returned as it is."""
	stem, extension = _split(file_name)
	suffix = (content_hash or "")[-HASH_SUFFIX:]
	if len(suffix) == HASH_SUFFIX and extension and len(stem) > HASH_SUFFIX and stem.endswith(suffix):
		return stem[:-HASH_SUFFIX] + extension
	return file_name


def stored_as(dropped: str, stored: str) -> bool:
	"""Whether Frappe stored a file dropped under one name under the other: the same name, or the name with six
	hexadecimal characters before its extension."""
	if not dropped or "/" in dropped or "\\" in dropped:
		return False
	stem, extension = _split(dropped)
	pattern = re.escape(stem) + f"[0-9a-f]{{{HASH_SUFFIX}}}" + re.escape(extension)
	return stored == dropped or re.fullmatch(pattern, stored) is not None


def _squeezed(text: str) -> str:
	return re.sub(r"\s+", "", text).casefold()


def _stem(file_name: str) -> str:
	return _split(file_name)[0].casefold()


def _base(file_name: str) -> str:
	return re.split(r"[/\\]", file_name)[-1].strip().casefold()


def _totals(gross: str) -> list[str]:
	"""The ways a text prints a gross total of the e-invoice such as "1178.00": with a point or a comma before the
	cents, with or without the other as the thousands separator."""
	whole, _point, cents = gross.lstrip("-").partition(".")
	if not whole.isdigit() or not cents.isdigit():
		return []
	grouped = f"{int(whole):,}"
	return [
		f"{whole}.{cents}",
		f"{whole},{cents}",
		f"{grouped.replace(',', '.')},{cents}",
		f"{grouped}.{cents}",
	]


def _names_total(text: str, data: dict) -> bool:
	gross = str((data.get("totals") or {}).get("gross") or "")
	squeezed = _squeezed(text)
	return any(
		re.search(r"(?<![\d.,])" + re.escape(printed) + r"(?!\d)", squeezed) for printed in _totals(gross)
	)


def _seller(data: dict) -> str:
	seller = data.get("seller") or {}
	return _squeezed(str(seller.get("vat_id") or seller.get("name") or ""))


def _same_document(group: Group, data: dict) -> bool:
	number = _squeezed(group.number)
	if not number or number != _squeezed(str(data.get("number") or "")):
		return False
	first, second = _seller(group.data), _seller(data)
	return not first or not second or first == second


def _differs(first: dict, second: dict) -> bool:
	return first.get("issue_date") != second.get("issue_date") or (first.get("totals") or {}).get(
		"gross"
	) != (second.get("totals") or {}).get("gross")


def _merged(items: Sequence[Item]) -> list[Group]:
	"""The files with an e-invoice, one group per invoice: a PDF with an e-invoice embedded and an XML of the
	same invoice are one document."""
	groups: list[Group] = []
	for item in items:
		if not item.data:
			continue
		part = BOTH if item.kind == PDF else DATA
		found = next((group for group in groups if _same_document(group, item.data)), None)
		if found is None:
			groups.append(Group([(item, part)], item.data))
			continue
		found.members.append((item, part))
		embedded = [member for member, member_part in found.members if member_part == BOTH]
		separate = [member for member, member_part in found.members if member_part == DATA]
		if embedded and separate and not any(note["code"] == names.SAME_AS_EMBEDDED for note in found.notes):
			found.notes.append(
				sentence(names.SAME_AS_EMBEDDED, file=separate[0].file_name, pdf=embedded[0].file_name)
			)
		if _differs(found.data, item.data) and not any(
			note["code"] == names.FILES_DIFFER for note in found.notes
		):
			found.notes.append(sentence(names.FILES_DIFFER))
	return groups


REFERENCE = "reference"
NUMBER = "number"


def _xml_of(group: Group) -> Item:
	return group.members[0][0]


def _names_number(pdf: Item, group: Group) -> bool:
	return len(group.number) >= MIN_NUMBER and _squeezed(group.number) in _squeezed(pdf.text)


def _names_another(pdf: Item, group: Group, groups: Sequence[Group]) -> bool:
	"""The text of the PDF names the number of another invoice of the drop, and not this one's."""
	return not _names_number(pdf, group) and any(
		_names_number(pdf, other) for other in groups if other is not group
	)


def _referenced(pdf: Item, group: Group) -> bool:
	return any(_base(reference) == _base(pdf.dropped) for reference in _xml_of(group).references)


def _evidence(pdf: Item, group: Group, groups: Sequence[Group]) -> str:
	"""The strongest evidence that a PDF belongs to an XML document, or "" when there is none or it is
	contradicted."""
	if _names_another(pdf, group, groups):
		return ""
	if _referenced(pdf, group):
		return REFERENCE
	if _names_number(pdf, group):
		return NUMBER
	return ""


def _unique(pairs: list[tuple[Item, Group]]) -> tuple[list[tuple[Item, Group]], list[tuple[Item, Group]]]:
	"""The pairs in which the PDF has one XML document and the XML document one PDF, and the others."""
	pdfs = [id(pdf) for pdf, _group in pairs]
	groups = [id(group) for _pdf, group in pairs]
	one = [(pdf, group) for pdf, group in pairs if pdfs.count(id(pdf)) == 1 and groups.count(id(group)) == 1]
	return one, [pair for pair in pairs if pair not in one]


def _pair(pdfs: Sequence[Item], xml_groups: Sequence[Group], invoices: Sequence[Group]) -> list[Item]:
	"""Pairs each PDF with the XML document it belongs to and returns the PDFs that stay alone; ``invoices`` are
	all invoices of the drop, whose numbers a PDF's text may name against a pairing."""
	alone, free_pdfs, free_groups = list(pdfs), list(pdfs), list(xml_groups)

	def take(pdf: Item, group: Group, code: str) -> None:
		group.members.append((pdf, VIEW))
		group.notes.append(sentence(code, file=pdf.file_name))
		for left in (alone, free_pdfs, free_groups):
			left.remove(group if left is free_groups else pdf)

	def unclear(pairs: list[tuple[Item, Group]]) -> None:
		for pdf, group in pairs:
			group.notes.append(sentence(names.PAIRING_UNCLEAR, file=pdf.file_name))
			for left, member in ((free_pdfs, pdf), (free_groups, group)):
				if member in left:
					left.remove(member)

	for level, code in ((REFERENCE, names.PAIRED_BY_REFERENCE), (NUMBER, names.PAIRED_BY_NUMBER)):
		pairs = [
			(pdf, group)
			for pdf in free_pdfs
			for group in free_groups
			if _evidence(pdf, group, invoices) == level
		]
		one, open_pairs = _unique(pairs)
		if level == NUMBER:
			# Where the number alone leaves it open, the gross total the text names as well decides.
			by_total, _rest = _unique(
				[pair for pair in open_pairs if _names_total(pair[0].text, pair[1].data)]
			)
			for pdf, group in by_total:
				take(pdf, group, names.PAIRED_BY_NUMBER_AND_TOTAL)
		for pdf, group in one:
			take(pdf, group, code)
		unclear([(pdf, group) for pdf, group in open_pairs if pdf in free_pdfs and group in free_groups])
	for group in free_groups:
		for pdf in pdfs:
			if _referenced(pdf, group) and _names_another(pdf, group, invoices):
				group.notes.append(sentence(names.REFERENCE_CONTRADICTED, file=pdf.file_name))
	# PDFs without a text and the XML documents left, by the names they were dropped with: only where each of them
	# has exactly one partner of its name.
	scans = [pdf for pdf in free_pdfs if not pdf.text.strip()]
	by_name = [
		(pdf, group)
		for pdf in scans
		for group in free_groups
		if _stem(pdf.dropped) == _stem(_xml_of(group).dropped)
	]
	one, open_pairs = _unique(by_name)
	if open_pairs or len(one) != len(scans) or len(one) != len(free_groups):
		unclear(by_name)
	else:
		for pdf, group in one:
			take(pdf, group, names.PAIRED_BY_NAME)
	return alone


def _other_invoices(groups: Sequence[Group]) -> None:
	"""Files dropped under one name that hold different invoices stay apart; the later document says why."""
	for index, group in enumerate(groups):
		for earlier in groups[:index]:
			if not group.number or not earlier.number or _squeezed(group.number) == _squeezed(earlier.number):
				continue
			found = next(
				(
					(item, other)
					for item, _part in group.members
					for other, _other_part in earlier.members
					if _stem(item.dropped) == _stem(other.dropped)
				),
				None,
			)
			if found:
				group.notes.append(
					sentence(names.OTHER_INVOICE, file=found[0].file_name, other=found[1].file_name)
				)
				break


def pair(items: Sequence[Item]) -> list[Group]:
	"""The documents of a drop, in the order of their first file."""
	groups = _merged(items)
	xml_only = [group for group in groups if all(item.kind == XML for item, _part in group.members)]
	plain = [item for item in items if not item.data and item.kind != XML]
	alone = _pair([item for item in plain if item.kind == PDF], xml_only, list(groups))
	others = [item for item in plain if item.kind != PDF]
	hand = [Group([(item, DOCUMENT)]) for item in items if item in alone or item in others]
	groups += hand
	for xml in (item for item in items if not item.data and item.kind == XML):
		lone = [group for group in hand if group.members[0][0].kind == PDF]
		target = lone[0] if len(lone) == 1 else None
		note = sentence(names.XML_UNREADABLE, file=xml.file_name, reason=xml.reason)
		if target is None:
			groups.append(Group([(xml, UNREADABLE_XML)], notes=[note]))
		else:
			target.members.append((xml, UNREADABLE_XML))
			target.notes.append(note)
	order = {item.name: index for index, item in enumerate(items)}
	ordered = sorted(groups, key=lambda group: min(order[item.name] for item, _part in group.members))
	_other_invoices(ordered)
	return ordered
