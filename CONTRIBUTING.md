# Contributing to Bankbote

Issues and pull requests are welcome. Bankbote is a service that delivers bank transactions from a Hibiscus Server to the ERPNext installations of the companies that own the accounts. This page describes how a contribution works and which rules apply. The rules apply to humans and coding agents alike, see [AGENTS.md](AGENTS.md).

## Reporting bugs and requests

Please open an [issue from the templates](https://github.com/encircle360-oss/bankbote/issues/new/choose). Questions and discussion go to the [Discussions](https://github.com/encircle360-oss/bankbote/discussions) or to [Matrix](https://matrix.to/#/#oss:encircle360.com).

**No real IBANs, purpose texts, names, amounts, master passwords, API keys, certificates or host names** in issues, screenshots, logs or pull requests. The summary of a run from the log or the health endpoint contains only masked IBANs and counters and may be shared as it is. Please do not report security vulnerabilities in public, but as described in [SECURITY.md](SECURITY.md).

## A pull request

1. **Fork and branch.** Branches are named after the topic, such as `source-camt-files`.
2. **Test first.** Every change starts with a test that fails without it, as a commit of its own before the code. No existing test is weakened or deleted to make it pass. Line and branch coverage stays at 100%, in the connector and in the app's modules without Frappe.
3. **Name the source.** Every behaviour of Hibiscus Server or ERPNext that Bankbote relies on needs evidence: the place in the source code with its commit, or the documentation. The evidence goes in `docs/`, not only in the pull request.
4. **One topic per pull request**, documentation in the same pull request.
5. **Check locally:** `./gradlew check` in the directory `connector/`, `pytest --cov` and `pre-commit run --all-files` in the root directory; if you change Frappe parts of the app, also `bench --site <site> run-tests --app bankbote`, see [Development](docs/development.md).
6. **Open the pull request.** The template asks for the change, the source and a checklist. The CI must be green.
7. **Review.** Changes to mapping, idempotency, pending transactions, TLS and secrets are merged only after a maintainer has reviewed them.

## Rules in the code

- **Money is `BigDecimal`**, never `double`. Amounts are read exactly or rejected, never rounded.
- **Fails closed.** What cannot be safely read or mapped is not delivered, but counted and reported.
- **Nothing secret and nothing personal** in logs, exceptions, `toString()` or the health output: no passwords, keys, full IBANs, amounts, purpose texts or names.
- **English in the code and in the documentation**; the German entry point is `README.de.md`, and the texts of the user interface are English in the source with a German translation in `bankbote/translations/de.csv`. Terms of Hibiscus such as `umsatz`, `konto` or `zweck` stay as the interface names them.
- **Comments explain the why**, never the what and never the history of a change.
- **No new dependencies without a reason.** Whatever is added is pinned exactly and justified in the pull request.
- **No code from others.** Other projects may inspire; Bankbote is written independently and talks to Hibiscus and ERPNext only through their interfaces.
- **Style:** in the connector, google-java-format through Spotless, `javac` with `-Xlint:all -Werror`; in the app, `ruff` with the configuration in `pyproject.toml` (tabs, 110 characters, double quotes).

## Commits

Commit messages are in English, in the imperative, and complete the sentence "If applied, this commit will …": `test that a pending transaction is never delivered`, `read the flags of a transaction`. No ticket prefixes, no footers. A message describes what changes and, when the why is not obvious, why.

## Code of conduct

We treat each other with respect, take criticism of the work as being about the work and not personal, and assume that everyone is doing their best. Anyone who does not keep to this will be spoken to by the maintainers and, if necessary, excluded.

## Licence of contributions

By contributing, you agree that your contribution is published under the [AGPL-3.0-or-later](LICENSE), and you confirm that you have the right to contribute it under this licence.
