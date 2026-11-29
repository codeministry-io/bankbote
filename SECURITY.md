# Security

## Supported versions

Security fixes are made for the branch `main` and for the latest release. Older versions are not maintained.

## Reporting a vulnerability

Please do **not** report it as a public issue. Report it through GitHub's private reporting: ["Report a vulnerability"](https://github.com/encircle360-oss/bankbote/security/advisories/new) under *Security*. Only you and the maintainers of the repository see the report. Without a GitHub account, send a description to **oss@encircle360.com**.

Helpful are: the affected version, steps to reproduce, the possible impact and, if you have one, a proposed fix. Do not send real master passwords, API keys, certificates, IBANs or transactions.

We confirm receipt as fast as we can, usually within a few working days, and agree the publication of a fix with you.

## What Bankbote guarantees in handling secrets and data

- The master password of the Hibiscus Server and the API keys and secrets of the ERPNext installations come from files, are not stored, not logged, and are sent only to the address they belong to; Bankbote never follows redirects.
- For the Hibiscus Server, Bankbote trusts exactly the configured certificate.
- Every account goes to exactly the one configured target; an account without a mapping goes nowhere.
- Log, error messages and health output contain no secrets, no full IBANs, and no amounts, purpose texts or names.
- Bankbote talks only to the configured Hibiscus Server and the configured ERPNext installations.
- Dependencies, CI tools, actions and base images are pinned exactly; Dependabot, Trivy, secret scans, `zizmor` and CodeQL run in the CI.

[Security](docs/sicherheit.md) describes the security model and its assumptions.

Please report vulnerabilities in Hibiscus Server or ERPNext themselves directly to the project concerned.
