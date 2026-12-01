"""A method is called with a verb it allows: every whitelisted method of the app with the verbs it allows, read from
the Python sources, against every call of the front end with its verb, read from the JavaScript sources. Frappe
refuses a method called with another verb with "Not permitted", which no test of the function itself shows."""

import ast
import re
from pathlib import Path
from unittest import TestCase

APP = Path(__file__).resolve().parents[1]
ROOT = APP.parent
WORKBENCH = APP / "public" / "js" / "reconciliation_workbench"
API = "bankbote.reconciliation.api."
PROVIDER = "bankbote.reconciliation.provider_api."
ALL = {"GET", "POST", "PUT", "DELETE"}


def whitelisted() -> dict[str, set[str]]:
	"""The dotted name of each whitelisted function with the verbs it allows; no ``methods`` allows all."""
	found: dict[str, set[str]] = {}
	for path in APP.rglob("*.py"):
		if "tests" in path.parts:
			continue
		module = ".".join(path.relative_to(ROOT).with_suffix("").parts)
		for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
			if not isinstance(node, ast.FunctionDef):
				continue
			for decorator in node.decorator_list:
				if "whitelist" not in ast.unparse(decorator):
					continue
				verbs = set(ALL)
				if isinstance(decorator, ast.Call):
					for keyword in decorator.keywords:
						if keyword.arg == "methods":
							verbs = {str(item).upper() for item in ast.literal_eval(keyword.value)}
				found[f"{module}.{node.name}"] = verbs
	return found


def block(source: str, start: int) -> str:
	"""The text of the braces that open at ``start``."""
	depth = 0
	for index in range(start, len(source)):
		depth += {"{": 1, "}": -1}.get(source[index], 0)
		if depth == 0:
			return source[start : index + 1]
	return source[start:]


def mismatches(calls: list[tuple[str, str, str]], allowed: dict[str, set[str]]) -> list[str]:
	return [
		f"{file} {name} {verb}"
		for file, name, verb in calls
		if name.startswith("bankbote.") and verb not in allowed.get(name, set())
	]


def scan_calls(file: str, source: str) -> list[tuple[str, str, str]]:
	found = []
	constants = dict(re.findall(r'const (\w+) =\s*"([\w.]+)"', source))
	for match in re.finditer(r"frappe\.call\(\{", source):
		text = block(source, match.end() - 1)
		method = re.search(r'\bmethod: (?:"([\w.]+)"|(\w+))', text)
		if not method or ("type" not in text and "method: method" in text):
			continue
		name = method[1] or constants.get(method[2], "")
		verb = re.search(r'\btype: "(\w+)"', text)
		found.append((file, name, (verb[1] if verb else "POST").upper()))
	for match in re.finditer(r"fetch\(`/api/method/\$\{(\w+)\}[^`]*`,?\s*(\{)?", source):
		options = block(source, match.start(2)) if match[2] else ""
		verb = re.search(r'\bmethod: "(\w+)"', options)
		found.append((file, constants.get(match[1], ""), (verb[1] if verb else "GET").upper()))
	for match in re.finditer(r'frappe\.xcall\(\s*(?:"([\w.]+)"|(\w+))', source):
		found.append((file, match[1] or constants.get(match[2], ""), "POST"))
	return found


def frappe_calls() -> list[tuple[str, str, str]]:
	"""(file, method, verb) of every ``frappe.call({...})`` and ``frappe.xcall`` of the front end; without ``type``
	frappe.call sends POST."""
	found = []
	for folder in (APP / "public" / "js", APP / "bankbote_reconciliation", APP / "bankbote"):
		for path in folder.rglob("*"):
			if path.suffix not in {".js", ".vue"}:
				continue
			found += scan_calls(path.name, path.read_text(encoding="utf-8"))
	return found


def workbench_calls() -> list[tuple[str, str]]:
	"""(dotted name, verb) of every call through the helpers of store.js: ``read`` is a GET and ``write`` and
	``call_write`` are POSTs of the api; ``call(PROVIDER + "x", args, "VERB")`` and ``call_provider`` likewise."""
	source = (WORKBENCH / "store.js").read_text(encoding="utf-8")
	found = [(API + name, "GET") for name in re.findall(r'\bread\("(\w+)"', source)]
	found += [(API + name, "POST") for name in re.findall(r'\b(?:write|call_write)\("(\w+)"', source)]
	found += [
		((API if prefix == "API" else PROVIDER) + name, verb)
		for prefix, name, verb in re.findall(r'call\((API|PROVIDER) \+ "(\w+)", [^)]*?"(GET|POST)"\)', source)
	]
	found += [(PROVIDER + name, "POST") for name in re.findall(r'\bcall_provider\("(\w+)"', source)]
	return found


class WhitelistedVerbsTest(TestCase):
	def test_the_scans_find_what_they_should(self):
		self.assertGreater(len(whitelisted()), 25)
		self.assertGreater(len(workbench_calls()), 15)
		names = {name for _file, name, _verb in frappe_calls()}
		self.assertTrue(any(name.endswith("logo_status") for name in names))
		self.assertTrue(any(name.endswith("propose_discount_accounts") for name in names))

	def test_a_method_the_workbench_calls_is_whitelisted_for_that_verb(self):
		allowed = whitelisted()
		for name, verb in workbench_calls():
			with self.subTest(method=name, verb=verb):
				self.assertIn(name, allowed)
				self.assertIn(verb, allowed[name])

	def test_a_call_of_the_forms_and_pages_names_a_whitelisted_method_and_a_verb_it_allows(self):
		allowed = whitelisted()
		calls = frappe_calls()
		self.assertEqual(mismatches(calls, allowed), [])
		for file, name, _verb in calls:
			if name.startswith("bankbote."):
				with self.subTest(file=file, method=name):
					self.assertIn(name, allowed)

	def test_the_scan_sees_a_mismatch(self):
		"""A GET-only method called without a type, as the settings form once did, is found."""
		source = 'const M = "bankbote.x.read";\nfrappe.call({method: M, args: {a: 1}});'
		self.assertEqual(scan_calls("a.js", source), [("a.js", "bankbote.x.read", "POST")])
		self.assertEqual(
			mismatches(scan_calls("a.js", source), {"bankbote.x.read": {"GET"}}),
			["a.js bankbote.x.read POST"],
		)
		typed = 'frappe.call({method: "bankbote.x.read", type: "GET"});'
		self.assertEqual(mismatches(scan_calls("a.js", typed), {"bankbote.x.read": {"GET"}}), [])
		fetched = 'const M = "bankbote.x.read";\nfetch(`/api/method/${M}?c=1`, { method: "POST" });'
		self.assertEqual(scan_calls("a.js", fetched), [("a.js", "bankbote.x.read", "POST")])
		self.assertEqual(
			scan_calls("a.js", 'frappe.xcall("bankbote.x.read")'), [("a.js", "bankbote.x.read", "POST")]
		)
