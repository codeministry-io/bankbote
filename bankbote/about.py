"""Über Bankbote: who makes Bankbote and where its source, documentation, issues, community chat and
disclaimer are, the block at the bottom of the workspace Bankbote (about_block.py serves it to the desk). The
block loads nothing from another site; its links open in a new tab and tell their target nothing of the
site."""

from collections.abc import Callable
from html import escape

from bankbote import __version__

# The Custom HTML Block of the workspace, bankbote/fixtures/custom_html_block.json. The desk finds a block of a
# workspace by its translated label, so the name reads the same in every language.
BLOCK = "Über Bankbote"
REPOSITORY = "https://github.com/encircle360-oss/bankbote"
LOGO = "/assets/bankbote/images/bankbote-logo.svg"
SERVICES = "https://encircle360.com/?ref=bankbote"
COMMUNITY = "https://matrix.to/#/#oss:encircle360.com"
LINKS = (
	("Source Code", REPOSITORY),
	("Documentation", f"{REPOSITORY}/blob/main/docs/app.md"),
	("Report a Problem", f"{REPOSITORY}/issues"),
	("Community (Matrix)", COMMUNITY),
	("Disclaimer", f"{REPOSITORY}#disclaimer"),
)
TITLE = "About Bankbote"
LICENCE = "Bankbote is free software (AGPL-3.0) by encircle360 GmbH and all contributors."
DISCLAIMER = "No warranty. Check what Bankbote delivers against the statements of your bank."
SERVICES_TEXT = "Introduction, Operation and Support: {0}"
TEXTS = (TITLE, LICENCE, DISCLAIMER, SERVICES_TEXT, *(label for label, _url in LINKS))


def _link(text: str, url: str) -> str:
	return f'<a href="{escape(url)}" target="_blank" rel="noopener noreferrer">{escape(text)}</a>'


def render(translate: Callable[[str], str], version: str = __version__) -> str:
	"""The block in the language of translate, with the colours of the desk and wrapping on a narrow screen."""
	links = "".join(
		f'<li class="list-inline-item">{_link(translate(label), url)}</li>' for label, url in LINKS
	)
	services = escape(translate(SERVICES_TEXT)).replace("{0}", _link("encircle360.com", SERVICES))
	return (
		f'<section class="bankbote-about" aria-label="{escape(translate(TITLE))}" style="display: flex; '
		"flex-wrap: wrap; align-items: flex-start; gap: var(--padding-md, 1rem); padding: var(--padding-md, 1rem); "
		"border: 1px solid var(--border-color); border-radius: var(--border-radius-md, 0.5rem); "
		'background: var(--card-bg); color: var(--text-color);">'
		f'<img src="{LOGO}" alt="" width="40" height="40" style="flex: none;">'
		'<div style="flex: 1 1 16rem; min-width: 0;">'
		f'<div style="font-weight: 600;">Bankbote {escape(version)}</div>'
		f'<p class="text-muted" style="margin: 0.25rem 0 0;">{escape(translate(LICENCE))}</p>'
		f'<p class="text-muted" style="margin: 0 0 0.25rem;">{escape(translate(DISCLAIMER))}</p>'
		f'<ul class="list-inline" style="margin: 0 0 0.25rem;">{links}</ul>'
		f'<p class="text-muted" style="margin: 0;">{services}</p>'
		"</div></section>"
	)
