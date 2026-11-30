## What changes?

<!-- One topic per pull request. What changes for operators, what internally? -->

## Source

<!-- Which place in the source code of Hibiscus Server or ERPNext, which documentation shows the behaviour the change relies on? -->

## Checklist

- [ ] Tests first: every change has a test that fails without it. No test was weakened.
- [ ] Connector: `./gradlew check` in `connector/` passes locally: tests, format and 100% line and branch coverage.
- [ ] App: `pytest --cov` passes (100% of the modules without Frappe); for changes to Frappe parts, `bench --site <site> run-tests --app bankbote` too.
- [ ] `pre-commit run --all-files` passes.
- [ ] The documentation under `docs/` and in the README matches the code.
- [ ] No real IBANs, names, purpose texts, credentials, certificates or host names in code, tests, logs or screenshots.
- [ ] Amounts of money are `BigDecimal`, never `double`; nothing secret and nothing personal reaches a log, an exception, the health output or a response of the app.
