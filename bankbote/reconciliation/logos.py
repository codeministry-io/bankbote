"""The logo provider of the Reconciliation Workbench, without Frappe: the requests it builds, the answers it
accepts, the rate it keeps and the batch it works off.

An operator may switch one outside service on, Logo.dev (``PROVIDERS``), so that a counterparty recognised as a
brand shows its logo. Without a provider and a key nothing here makes a request (``start`` gives ``None``). With
them, a background job (logo_job.py, never a page request) asks for the logo of a domain, once, through the API
that the provider documents for storing logos, ``GET /v2/brands/logo?domain=`` with the secret key in the header,
and stores the file the answer points to. Only the domain is ever sent: no name text, account number, amount or
description reaches this module. The HTTP client is injected; the tests use a fake one.

What this relies on is in docs/reconciliation.md#logos-from-an-outside-service, with the provider's pages."""

import json
import re
import time
from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import urlparse, urlunparse

from bankbote.reconciliation.brands import is_domain

PROVIDERS = ("Logo.dev",)
API = "https://api.logo.dev/v2/brands/logo"
# The provider documents 100 API requests per minute on its free plan; one every 1.5 seconds is 40.
PROVIDER_LIMIT_PER_MINUTE = 100
MIN_INTERVAL = 1.5
# The provider asks for a timeout of at least 15 seconds on a lookup.
TIMEOUT = 15
MAX_BYTES = 256 * 1024
IMAGE_QUERY = "format=png&size=128"
MISS_RETRY_DAYS = 30
BATCH_SIZE = 50

NAME_PREFIX = "bankbote-logo-"
MISS_PREFIX = "bankbote-logo-miss-"
LOGO_FILE = re.compile(rf"{NAME_PREFIX}(?P<domain>.+)\.(?:png|jpg|webp)")
MISS_FILE = re.compile(rf"{MISS_PREFIX}(?P<domain>.+)\.txt")

MISS = "miss"
PENDING = "pending"
FAILED = "failed"

REFUSALS = {
	401: "the key is refused",
	403: "the key is refused",
	402: "the credits are used up",
	429: "the provider asks to slow down",
}


@dataclass(frozen=True)
class Request:
	url: str
	headers: Mapping[str, str]


@dataclass(frozen=True)
class Response:
	status: int
	headers: Mapping[str, str]
	body: bytes


class Client(Protocol):
	def get(self, request: Request, *, timeout: float) -> Response: ...


@dataclass(frozen=True)
class Logo:
	domain: str
	content: bytes
	extension: str
	etag: str


@dataclass(frozen=True)
class Summary:
	saved: int = 0
	missed: int = 0
	pending: int = 0
	failed: int = 0
	stopped: str = ""


class Stop(Exception):
	"""The provider refuses; asking on would not help, so the batch ends."""


def lookup_request(domain: str, key: str) -> Request:
	"""The one request that names a company: its domain in the address, the key in the header."""
	if not is_domain(domain):
		raise ValueError("a logo is asked for by a domain")
	return Request(f"{API}?domain={domain}", {"Authorization": f"Bearer {key}", "Accept": "application/json"})


def download_request(url: object) -> Request | None:
	"""The request for the file a lookup points to, without the key; only https to a host name, as a small PNG."""
	if not isinstance(url, str):
		return None
	parsed = urlparse(url)
	try:
		port = parsed.port
	except ValueError:
		return None
	host = parsed.hostname or ""
	if (
		parsed.scheme != "https"
		or port is not None
		or parsed.username
		or parsed.password
		or not is_domain(host)
	):
		return None
	query = f"{parsed.query}&{IMAGE_QUERY}" if parsed.query else IMAGE_QUERY
	return Request(urlunparse(parsed._replace(query=query, fragment="")), {"Accept": "image/*"})


def host_of(website: object) -> str | None:
	"""The host name of a party's or bank's website, in lower case without ``www.``, or None when it is no host
	name (an address, a name without a dot, a user, a port that is no number)."""
	if not isinstance(website, str) or not website.strip():
		return None
	text = website.strip()
	parsed = urlparse(text if "://" in text else f"//{text}")
	try:
		_ = parsed.port  # reading it raises for a port that is no number
	except ValueError:
		return None
	if parsed.username or parsed.password:
		return None
	host = (parsed.hostname or "").rstrip(".").removeprefix("www.")
	return host if is_domain(host) else None


def logo_name(domain: str, extension: str) -> str:
	return f"{NAME_PREFIX}{domain}.{extension}"


def miss_name(domain: str) -> str:
	return f"{MISS_PREFIX}{domain}.txt"


def domain_of(file_name: str) -> str | None:
	"""The domain of a cached logo's file name; None for any other file."""
	found = LOGO_FILE.fullmatch(file_name or "")
	return found["domain"] if found and is_domain(found["domain"]) else None


def missed_domain(file_name: str) -> str | None:
	"""The domain of a miss marker's file name; None for any other file."""
	found = MISS_FILE.fullmatch(file_name or "")
	return found["domain"] if found and is_domain(found["domain"]) else None


def image_extension(content: bytes) -> str | None:
	"""The extension of a PNG, JPEG or WebP image by its first bytes; anything else is no logo."""
	if content.startswith(b"\x89PNG\r\n\x1a\n"):
		return "png"
	if content.startswith(b"\xff\xd8\xff"):
		return "jpg"
	if content[:4] == b"RIFF" and content[8:12] == b"WEBP":
		return "webp"
	return None


class LogoProvider:
	"""Asks the provider for the logo of one domain at a time, never faster than ``MIN_INTERVAL``."""

	def __init__(
		self,
		client: Client,
		key: str,
		*,
		sleep: Callable[[float], None] = time.sleep,
		monotonic: Callable[[], float] = time.monotonic,
	):
		self._client = client
		self._key = key
		self._sleep = sleep
		self._monotonic = monotonic
		self._last: float | None = None

	def __repr__(self) -> str:
		return "LogoProvider()"

	def fetch(self, domain: str) -> Logo | str:
		"""The logo of the domain; ``MISS`` when the provider has none, ``PENDING`` while it is still indexing the
		brand, ``FAILED`` for anything that may work next time. Raises ``Stop`` when the provider refuses."""
		if not is_domain(domain):
			return FAILED
		self._keep_the_rate()
		answer = self._get(lookup_request(domain, self._key))
		if answer is None:
			return FAILED
		if answer.status in REFUSALS:
			raise Stop(REFUSALS[answer.status])
		if answer.status == 202:
			return PENDING
		if answer.status == 404:
			return MISS
		if answer.status != 200:
			return FAILED
		return self._download(domain, answer)

	def _keep_the_rate(self) -> None:
		if self._last is not None and (rest := MIN_INTERVAL - (self._monotonic() - self._last)) > 0:
			self._sleep(rest)
		self._last = self._monotonic()

	def _get(self, request: Request) -> Response | None:
		try:
			return self._client.get(request, timeout=TIMEOUT)
		# Whatever the network does costs this domain, never the run.
		except Exception:
			return None

	def _download(self, domain: str, answer: Response) -> Logo | str:
		try:
			data = json.loads(answer.body).get("data")
		except ValueError, AttributeError:
			return FAILED
		if not isinstance(data, dict):
			return FAILED
		if data.get("url") is None:
			return MISS
		request = download_request(data["url"])
		if request is None:
			return FAILED
		file = self._get(request)
		if file is None or file.status != 200 or not file.body or len(file.body) > MAX_BYTES:
			return FAILED
		extension = image_extension(file.body)
		if extension is None:
			return FAILED
		etag = data.get("etag")
		return Logo(domain, file.body, extension, etag if isinstance(etag, str) else "")


def start(provider: object, key: object, client: Client) -> LogoProvider | None:
	"""The provider the operator chose, or None: without a known provider and a key there is no request at all."""
	if provider not in PROVIDERS or not isinstance(key, str) or not key.strip():
		return None
	return LogoProvider(client, key.strip())


def plan(wanted: Iterable[str], *, cached: Collection[str], missed: Collection[str], limit: int) -> list[str]:
	"""The domains to ask for in one run: each once, in order, without those with a logo or a recent miss."""
	todo = sorted({domain for domain in wanted if is_domain(domain)} - set(cached) - set(missed))
	return todo[: max(limit, 0)]


def run_batch(
	provider: LogoProvider,
	domains: Iterable[str],
	*,
	save: Callable[[Logo], None],
	miss: Callable[[str], None],
) -> Summary:
	"""Fetches each domain once and hands the result to ``save`` or ``miss``. Never raises: a domain that goes
	wrong is counted, and a refusal of the provider ends the batch and says why."""
	saved = missed = pending = failed = 0
	stopped = ""
	for domain in domains:
		try:
			found = provider.fetch(domain)
			if isinstance(found, Logo):
				save(found)
				saved += 1
			elif found == MISS:
				miss(domain)
				missed += 1
			elif found == PENDING:
				pending += 1
			else:
				failed += 1
		except Stop as refusal:
			stopped = str(refusal)
			break
		# A store that fails costs this domain, not the run.
		except Exception:
			failed += 1
	return Summary(saved, missed, pending, failed, stopped)
