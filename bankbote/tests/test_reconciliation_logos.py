"""The logo provider without Frappe and without a network: the requests it builds, the answers it accepts, the rate
it keeps and the batch it works off. The HTTP client is injected; every domain is invented."""

import json
from unittest import TestCase

from bankbote.reconciliation import logos

KEY = "sk_invented_key_for_tests"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 32
WEBP = b"RIFF\x24\x00\x00\x00WEBPVP8 " + b"\x00" * 16
SIGNED = "https://files.example.com/logo/abc?sig=xyz"


def api_answer(url: str | None = SIGNED, etag: str = "e1", status: int = 200) -> logos.Response:
	data = {"object": "image", "status": "ready", "url": url, "etag": etag}
	return logos.Response(status, {}, json.dumps({"data": data, "metadata": {}}).encode())


class FakeClient:
	"""Answers by host: the lookup at the API and the download at the file host."""

	def __init__(self, api=None, download=None):
		self.api = api if api is not None else api_answer()
		self.download = download if download is not None else logos.Response(200, {}, PNG)
		self.requests: list[logos.Request] = []
		self.timeouts: list[float] = []

	def get(self, request: logos.Request, *, timeout: float) -> logos.Response:
		self.requests.append(request)
		self.timeouts.append(timeout)
		answer = self.api if request.url.startswith(logos.API) else self.download
		if isinstance(answer, Exception):
			raise answer
		return answer(request) if callable(answer) else answer


class Clock:
	def __init__(self):
		self.now = 100.0
		self.slept: list[float] = []

	def monotonic(self) -> float:
		return self.now

	def sleep(self, seconds: float) -> None:
		self.slept.append(seconds)
		self.now += seconds


def provider(client, clock=None, key=KEY) -> logos.LogoProvider:
	clock = clock or Clock()
	return logos.LogoProvider(client, key, sleep=clock.sleep, monotonic=clock.monotonic)


class RequestTest(TestCase):
	def test_the_lookup_sends_a_domain_and_the_key_in_the_header_only(self):
		request = logos.lookup_request("examplemarkt.example", KEY)
		self.assertEqual(request.url, "https://api.logo.dev/v2/brands/logo?domain=examplemarkt.example")
		self.assertEqual(request.headers, {"Authorization": f"Bearer {KEY}", "Accept": "application/json"})
		self.assertNotIn(KEY, request.url)

	def test_the_lookup_refuses_what_is_no_domain(self):
		for value in (
			"",
			"https://examplemarkt.example",
			"examplemarkt.example/x",
			"Max Mustermann",
			"DE02120300000000202051",
			"examplemarkt.example&token=x",
			"a b.example",
			"127.0.0.1",
			"EXAMPLEMARKT.example",
		):
			with self.subTest(value=value), self.assertRaises(ValueError):
				logos.lookup_request(value, KEY)

	def test_the_download_has_no_key_and_asks_for_a_small_png(self):
		request = logos.download_request(SIGNED)
		self.assertEqual(request.headers, {"Accept": "image/*"})
		self.assertEqual(request.url, "https://files.example.com/logo/abc?sig=xyz&format=png&size=128")

	def test_the_download_url_may_come_without_a_query(self):
		self.assertEqual(
			logos.download_request("https://files.example.com/a").url,
			"https://files.example.com/a?format=png&size=128",
		)

	def test_the_download_goes_only_to_a_host_by_name_over_https(self):
		for url in (
			"http://files.example.com/a",
			"https://127.0.0.1/a",
			"https://[::1]/a",
			"https://localhost/a",
			"https://user:pw@files.example.com/a",
			"https://files.example.com:8443/a",
			"https://files.example.com:notaport/a",
			"ftp://files.example.com/a",
			"//files.example.com/a",
			"",
			None,
			3,
		):
			with self.subTest(url=url):
				self.assertIsNone(logos.download_request(url))


class WebsiteTest(TestCase):
	def test_the_host_of_a_website(self):
		cases = {
			"https://www.Lieferant.example/kontakt?x=1": "lieferant.example",
			"lieferant.example": "lieferant.example",
			"http://shop.lieferant.example:8080/": "shop.lieferant.example",
			"  WWW.lieferant.example  ": "lieferant.example",
			"https://lieferant.example.": "lieferant.example",
		}
		for website, host in cases.items():
			with self.subTest(website=website):
				self.assertEqual(logos.host_of(website), host)

	def test_what_is_no_public_host_gives_none(self):
		for website in (
			"",
			None,
			"   ",
			"localhost",
			"http://127.0.0.1/",
			"https://[::1]/",
			"mailto:a@lieferant.example",
			"https://user@lieferant.example",
			"not a host",
			"https://intranet/",
			"https://lieferant.example:notaport/",
			"https://münchen.example/",
			3,
		):
			with self.subTest(website=website):
				self.assertIsNone(logos.host_of(website))


class NameTest(TestCase):
	def test_the_file_of_a_logo_and_the_marker_of_a_miss(self):
		self.assertEqual(
			logos.logo_name("examplemarkt.example", "png"), "bankbote-logo-examplemarkt.example.png"
		)
		self.assertEqual(
			logos.miss_name("examplemarkt.example"), "bankbote-logo-miss-examplemarkt.example.txt"
		)

	def test_a_name_gives_its_domain_back(self):
		self.assertEqual(logos.domain_of("bankbote-logo-examplemarkt.example.png"), "examplemarkt.example")
		self.assertEqual(logos.domain_of("bankbote-logo-miss-examplemarkt.example.txt"), None)
		self.assertIsNone(logos.domain_of("logo.png"))
		self.assertIsNone(logos.domain_of("bankbote-logo-.png"))
		self.assertIsNone(logos.domain_of("bankbote-logo-examplemarkt.example"))

	def test_a_miss_gives_its_domain_back(self):
		self.assertEqual(
			logos.missed_domain("bankbote-logo-miss-examplemarkt.example.txt"), "examplemarkt.example"
		)
		self.assertIsNone(logos.missed_domain("bankbote-logo-examplemarkt.example.png"))
		self.assertIsNone(logos.missed_domain("bankbote-logo-miss-.txt"))

	def test_the_extension_follows_the_content(self):
		self.assertEqual(logos.image_extension(PNG), "png")
		self.assertEqual(logos.image_extension(JPEG), "jpg")
		self.assertEqual(logos.image_extension(WEBP), "webp")
		for body in (b"", b"<html>", b"GIF89a", b"\x89PNG"):
			with self.subTest(body=body):
				self.assertIsNone(logos.image_extension(body))


class StartTest(TestCase):
	def test_without_a_provider_or_a_key_there_is_no_provider_and_no_request(self):
		client = FakeClient()
		for name, key in (
			("", KEY),
			(None, KEY),
			("Logo.dev", ""),
			("Logo.dev", None),
			("Logo.dev", "   "),
			("Other", KEY),
		):
			with self.subTest(name=name, key=key):
				self.assertIsNone(logos.start(name, key, client))
		self.assertEqual(client.requests, [])

	def test_the_one_provider(self):
		self.assertEqual(logos.PROVIDERS, ("Logo.dev",))
		self.assertIsInstance(logos.start("Logo.dev", f" {KEY} ", FakeClient()), logos.LogoProvider)

	def test_the_key_is_not_in_the_text_of_the_provider(self):
		self.assertNotIn(KEY, repr(logos.start("Logo.dev", KEY, FakeClient())))


class FetchTest(TestCase):
	def test_a_logo_is_looked_up_and_downloaded(self):
		client = FakeClient()
		found = provider(client).fetch("examplemarkt.example")
		self.assertEqual(found, logos.Logo("examplemarkt.example", PNG, "png", "e1"))
		self.assertEqual(
			[request.url for request in client.requests],
			[
				"https://api.logo.dev/v2/brands/logo?domain=examplemarkt.example",
				"https://files.example.com/logo/abc?sig=xyz&format=png&size=128",
			],
		)

	def test_only_the_domain_is_sent_and_the_key_only_to_the_api(self):
		client = FakeClient()
		provider(client).fetch("examplemarkt.example")
		api, download = client.requests
		self.assertEqual(api.headers["Authorization"], f"Bearer {KEY}")
		self.assertNotIn("Authorization", download.headers)
		for request in client.requests:
			self.assertNotIn(KEY, request.url)
			self.assertEqual(set(request.headers) - {"Authorization", "Accept"}, set())

	def test_the_timeout_is_short(self):
		client = FakeClient()
		provider(client).fetch("examplemarkt.example")
		self.assertEqual(client.timeouts, [logos.TIMEOUT, logos.TIMEOUT])
		self.assertLessEqual(logos.TIMEOUT, 20)

	def test_an_image_in_another_format_is_kept_by_its_content(self):
		found = provider(FakeClient(download=logos.Response(200, {}, JPEG))).fetch("a.example")
		self.assertEqual((found.extension, found.content), ("jpg", JPEG))

	def test_no_brand_is_a_miss(self):
		not_found = logos.Response(404, {}, b'{"data": {"status": "not_found"}}')
		self.assertEqual(provider(FakeClient(api=not_found)).fetch("a.example"), logos.MISS)

	def test_a_brand_without_a_logo_is_a_miss(self):
		self.assertEqual(provider(FakeClient(api=api_answer(url=None))).fetch("a.example"), logos.MISS)

	def test_a_brand_still_being_indexed_is_asked_again_later(self):
		pending = logos.Response(202, {"Retry-After": "30"}, b"{}")
		self.assertEqual(provider(FakeClient(api=pending)).fetch("a.example"), logos.PENDING)

	def test_a_failure_of_the_provider_or_the_network_is_asked_again_later(self):
		cases = (
			logos.Response(500, {}, b""),
			logos.Response(502, {}, b"oops"),
			logos.Response(200, {}, b"not json"),
			logos.Response(200, {}, b"[]"),
			logos.Response(200, {}, b'{"data": []}'),
			logos.Response(200, {}, b'{"data": {"url": 3}}'),
			api_answer(url="http://files.example.com/a"),
			api_answer(url="https://127.0.0.1/a"),
			TimeoutError("took too long"),
			OSError("no route"),
		)
		for answer in cases:
			with self.subTest(answer=answer):
				self.assertEqual(provider(FakeClient(api=answer)).fetch("a.example"), logos.FAILED)

	def test_a_failed_download_is_asked_again_later(self):
		for answer in (
			logos.Response(403, {}, b""),
			logos.Response(200, {}, b"<html>expired</html>"),
			logos.Response(200, {}, b""),
			logos.Response(200, {}, PNG + b"\x00" * logos.MAX_BYTES),
			OSError("reset"),
		):
			with self.subTest(answer=answer):
				self.assertEqual(provider(FakeClient(download=answer)).fetch("a.example"), logos.FAILED)

	def test_an_etag_that_is_no_text_is_kept_empty(self):
		body = json.dumps({"data": {"url": SIGNED, "etag": 3}}).encode()
		found = provider(FakeClient(api=logos.Response(200, {}, body))).fetch("a.example")
		self.assertEqual(found.etag, "")

	def test_a_refusal_stops_everything(self):
		for status, reason in (
			(401, "the key is refused"),
			(403, "the key is refused"),
			(402, "the credits are used up"),
			(429, "the provider asks to slow down"),
		):
			with self.subTest(status=status):
				with self.assertRaises(logos.Stop) as stopped:
					provider(FakeClient(api=logos.Response(status, {}, b""))).fetch("a.example")
				self.assertEqual(str(stopped.exception), reason)

	def test_what_is_no_domain_never_reaches_the_client(self):
		client = FakeClient()
		self.assertEqual(provider(client).fetch("Max Mustermann"), logos.FAILED)
		self.assertEqual(client.requests, [])

	def test_the_requests_keep_the_rate_below_the_limit_of_the_provider(self):
		clock = Clock()
		client = FakeClient()
		fetcher = provider(client, clock)
		for domain in ("a.example", "b.example", "c.example"):
			fetcher.fetch(domain)
		starts = list(clock.slept)
		self.assertEqual(len(starts), 2)
		self.assertGreaterEqual(min(starts), logos.MIN_INTERVAL - 0.001)
		self.assertLessEqual(60 / logos.MIN_INTERVAL, 60)
		self.assertLess(60 / logos.MIN_INTERVAL, logos.PROVIDER_LIMIT_PER_MINUTE)

	def test_no_wait_when_enough_time_has_passed(self):
		clock = Clock()
		fetcher = provider(FakeClient(), clock)
		fetcher.fetch("a.example")
		clock.now += 10
		fetcher.fetch("b.example")
		self.assertEqual(clock.slept, [])

	def test_the_wait_is_the_rest_of_the_interval(self):
		clock = Clock()
		fetcher = provider(FakeClient(), clock)
		fetcher.fetch("a.example")
		clock.now += 0.5
		fetcher.fetch("b.example")
		self.assertEqual(clock.slept, [logos.MIN_INTERVAL - 0.5])


class Store:
	def __init__(self, fail_on: str | None = None):
		self.saved: list[logos.Logo] = []
		self.missed: list[str] = []
		self.fail_on = fail_on

	def save(self, logo: logos.Logo) -> None:
		if logo.domain == self.fail_on:
			raise RuntimeError("disk full")
		self.saved.append(logo)

	def miss(self, domain: str) -> None:
		if domain == self.fail_on:
			raise RuntimeError("disk full")
		self.missed.append(domain)


class BatchTest(TestCase):
	def run_batch(self, client, domains, store=None):
		store = store or Store()
		summary = logos.run_batch(provider(client), domains, save=store.save, miss=store.miss)
		return summary, store

	def test_each_domain_is_fetched_once_and_stored(self):
		client = FakeClient()
		summary, store = self.run_batch(client, ["a.example", "b.example"])
		self.assertEqual(summary, logos.Summary(saved=2, missed=0, pending=0, failed=0, stopped=""))
		self.assertEqual([logo.domain for logo in store.saved], ["a.example", "b.example"])

	def test_a_miss_is_recorded(self):
		not_found = logos.Response(404, {}, b"{}")
		summary, store = self.run_batch(FakeClient(api=not_found), ["a.example"])
		self.assertEqual((summary.missed, store.missed), (1, ["a.example"]))

	def test_pending_and_failed_are_counted_and_not_recorded(self):
		summary, store = self.run_batch(FakeClient(api=logos.Response(202, {}, b"{}")), ["a.example"])
		self.assertEqual((summary.pending, store.missed, store.saved), (1, [], []))
		summary, store = self.run_batch(FakeClient(api=logos.Response(500, {}, b"")), ["a.example"])
		self.assertEqual((summary.failed, store.missed, store.saved), (1, [], []))

	def test_a_refusal_ends_the_batch_and_says_why(self):
		client = FakeClient(api=logos.Response(429, {}, b""))
		summary, store = self.run_batch(client, ["a.example", "b.example", "c.example"])
		self.assertEqual(summary.stopped, "the provider asks to slow down")
		self.assertEqual(len(client.requests), 1)
		self.assertEqual((store.saved, store.missed), ([], []))

	def test_a_failing_store_is_counted_and_the_batch_goes_on(self):
		summary, _store = self.run_batch(FakeClient(), ["a.example", "b.example"], Store(fail_on="a.example"))
		self.assertEqual((summary.saved, summary.failed), (1, 1))
		not_found = logos.Response(404, {}, b"{}")
		summary, _store = self.run_batch(FakeClient(api=not_found), ["a.example"], Store(fail_on="a.example"))
		self.assertEqual((summary.missed, summary.failed), (0, 1))

	def test_an_empty_batch_makes_no_request(self):
		client = FakeClient()
		summary, _store = self.run_batch(client, [])
		self.assertEqual((summary, client.requests), (logos.Summary(), []))

	def test_every_request_of_a_batch_carries_only_a_domain(self):
		client = FakeClient()
		self.run_batch(client, ["a.example", "b.example"])
		for request in client.requests:
			self.assertNotIn(KEY, request.url)
		lookups = [request for request in client.requests if request.url.startswith(logos.API)]
		self.assertEqual(
			[request.url.removeprefix(logos.API + "?domain=") for request in lookups],
			["a.example", "b.example"],
		)
		for request in lookups:
			self.assertEqual(request.url.count("="), 1)


class PlanTest(TestCase):
	def test_the_domains_to_fetch(self):
		wanted = ["b.example", "a.example", "b.example", "c.example", "d.example", "Bad Name", "e.example"]
		self.assertEqual(
			logos.plan(wanted, cached={"a.example"}, missed={"c.example"}, limit=2),
			["b.example", "d.example"],
		)

	def test_nothing_wanted_nothing_planned(self):
		self.assertEqual(logos.plan([], cached=set(), missed=set(), limit=5), [])
		self.assertEqual(logos.plan(["a.example"], cached=set(), missed=set(), limit=0), [])

	def test_a_domain_that_is_no_host_is_never_planned(self):
		self.assertEqual(
			logos.plan(["https://a.example", "", "a b.example"], cached=set(), missed=set(), limit=5), []
		)


class LimitsTest(TestCase):
	def test_the_published_limits_and_ours(self):
		self.assertEqual(logos.PROVIDER_LIMIT_PER_MINUTE, 100)
		self.assertEqual(logos.MISS_RETRY_DAYS, 30)
		self.assertEqual(logos.BATCH_SIZE, 50)
