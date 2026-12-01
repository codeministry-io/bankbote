"""The files of one drop as documents, without Frappe (docs/reconciliation.md, "Several files in one drop").

Files that arrive together are a bundle. A PDF with an e-invoice embedded is one document, and so is a PDF with a
separate XML of the same invoice; an XML alone is a document whose data is the XML; a PDF or an image without
data is a document read by hand. The XML is the data wherever there is one. A pairing is made only where the
text of the PDF names the number of the invoice, or, for a PDF without text, where the file names agree and no
other pairing is possible; otherwise the files stay apart and say so. An XML that is no readable e-invoice is
never hidden: it is attached to the PDF it came with and named with its reason."""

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


@dataclass(frozen=True)
class Item:
	"""A file of the drop: its name and file name, its kind, the data of the e-invoice it holds (or None, with the
	reason it is none, for an XML) and, for a PDF, its text."""

	name: str
	file_name: str
	kind: str
	data: dict | None = None
	reason: str = ""
	text: str = ""


@dataclass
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


def _squeezed(text: str) -> str:
	return re.sub(r"\s+", "", text).casefold()


def _stem(file_name: str) -> str:
	return file_name.rsplit(".", 1)[0].casefold()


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
		if _differs(found.data, item.data) and not any(
			note["code"] == names.FILES_DIFFER for note in found.notes
		):
			found.notes.append(sentence(names.FILES_DIFFER))
	return groups


def _pair(pdfs: Sequence[Item], xml_groups: Sequence[Group]) -> list[Item]:
	"""Pairs each PDF with the XML document it belongs to and returns the PDFs that stay alone."""
	matches = {
		pdf.name: [
			group
			for group in xml_groups
			if len(group.number) >= MIN_NUMBER and _squeezed(group.number) in _squeezed(pdf.text)
		]
		for pdf in pdfs
	}
	claims = {id(group): [pdf for pdf in pdfs if group in matches[pdf.name]] for group in xml_groups}
	alone = []
	for pdf in pdfs:
		found = matches[pdf.name]
		if len(found) == 1 and len(claims[id(found[0])]) == 1:
			found[0].members.append((pdf, VIEW))
			found[0].notes.append(sentence(names.PAIRED_BY_NUMBER, file=pdf.file_name))
		else:
			alone.append(pdf)
			if found:
				for group in found:
					group.notes.append(sentence(names.PAIRING_UNCLEAR, file=pdf.file_name))
	# A PDF without a text and an XML document no other pairing took, with the same file name.
	free_xml = [
		group
		for group in xml_groups
		if not any(part == VIEW for _item, part in group.members)
		and not any(group in matches[pdf.name] for pdf in pdfs)
	]
	free_pdf = [pdf for pdf in alone if not matches[pdf.name] and not pdf.text.strip()]
	if (
		len(free_xml) == 1
		and len(free_pdf) == 1
		and _stem(free_pdf[0].file_name) == _stem(free_xml[0].members[0][0].file_name)
	):
		free_xml[0].members.append((free_pdf[0], VIEW))
		free_xml[0].notes.append(sentence(names.PAIRED_BY_NAME, file=free_pdf[0].file_name))
		alone.remove(free_pdf[0])
	return alone


def pair(items: Sequence[Item]) -> list[Group]:
	"""The documents of a drop, in the order of their first file."""
	groups = _merged(items)
	xml_only = [group for group in groups if all(item.kind == XML for item, _part in group.members)]
	plain = [item for item in items if not item.data and item.kind != XML]
	alone = _pair([item for item in plain if item.kind == PDF], xml_only)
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
	return sorted(groups, key=lambda group: min(order[item.name] for item, _part in group.members))
