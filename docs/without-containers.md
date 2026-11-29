# Running without containers

From 0.4.1 on, every GitHub release carries, next to the [image](operation.md#the-image), the Bankbote Connector as files that run without a container: the executable jar for every system with Java 25, and the native program for Linux. It is the same service with the same configuration, the same ports, endpoints, health output and log as in the image. The native program is exactly the file `/bankbote` from the image of the same version, not a second build.

## Which file for whom

| | Executable jar | Native program |
|---|---|---|
| File on the release | `bankbote-connector-X.Y.Z.jar` | `bankbote-connector-X.Y.Z-linux-amd64`, `bankbote-connector-X.Y.Z-linux-arm64` |
| runs on | every system on which Java 25 runs | Linux on `amd64` or `arm64` with glibc |
| needs | a Java 25 runtime | glibc **2.34** or newer, nothing else |
| start and memory, [measured](#measured) | about 2 to 3 s to start, about 230 to 300 MiB resident | about 0.1 s to start, about 160 MiB (`amd64`) and 200 MiB (`arm64`) resident |
| checked by CI | on Linux `amd64` with the Java 25 runtime as a systemd service with the unit below, with the same checks as the image | on a runner of its own platform as a systemd service with the unit below, with the same checks as the image; also that it needs no library other than glibc and no newer glibc than stated above |

If you can run a container, use the [image](operation.md#the-image): there the network namespace separates Bankbote from the rest of the host, see [On the host](#on-the-host).

## Requirements

- **Jar:** a Java 25 runtime (`java -version` reports 25); a JDK is not needed, CI starts the jar with the JRE.
- **Native program:** Linux on `amd64` (x86-64) or `arm64` (aarch64) with glibc **2.34** or newer; `ldd --version` reports the version. Everything except glibc is linked into the program. Systems with musl instead of glibc, such as Alpine, do not work. macOS and Windows do not work; use the jar there.
- **Both:** outgoing HTTPS to the Hibiscus Server and to every ERPNext site, and a writable directory for temporary files (`/tmp` or `java.io.tmpdir`): the embedded Tomcat creates its working directory there on start.

## On the host

Without a container there is no network namespace of its own. Bankbote still listens on `127.0.0.1:8089`, but that is now the loopback address of the host: **every process and every user of the host** can reach `POST /notify`, `POST /run` and `GET /actuator/health`. The model in [Security](security.md#the-endpoints) assumes that only processes run there that would be trusted with the master password anyway; without a container, that applies to the whole host. A call can trigger a run, which delivers nothing twice, and read the last run with the names of the targets, masked IBANs, counters and error messages, nothing else. An enabled [probe port](operation.md#probes) without `bankbote.probes.address` listens on all addresses of the host, so also for other machines on the network; it answers only the two probes. So run Bankbote without a container only on a host on which no foreign users and services run, ideally on the same host as the Hibiscus Server, which then notifies Bankbote at `http://127.0.0.1:8089/notify`.

## Download and verify

Every file is listed in `SHA256SUMS` and has a GitHub provenance attestation, which shows that it was built from the tag in GitHub Actions of this repository. The jar has an SBOM (SPDX), `bankbote-connector-vX.Y.Z-jar.spdx.json`. The native program has none of its own; it is built from the same libraries that this SBOM names, and the SBOMs of the images, `bankbote-connector-vX.Y.Z-amd64.spdx.json` and `bankbote-connector-vX.Y.Z-arm64.spdx.json`, describe the base it runs on in the image.

```bash
version=X.Y.Z
file=bankbote-connector-$version-linux-amd64   # or -linux-arm64, or bankbote-connector-$version.jar
base=https://github.com/encircle360-oss/bankbote/releases/download/v$version
curl --fail --location --remote-name "$base/$file" --remote-name "$base/SHA256SUMS"
sha256sum --check --ignore-missing SHA256SUMS
gh attestation verify "$file" -R encircle360-oss/bankbote
```

`sha256sum --check` must report `OK` for the file; `gh attestation verify` needs the GitHub CLI. A download has no file permissions; the native program becomes executable on installation (`install -m 0755`, see below).

## Configuration

Bankbote reads the configuration as in the image, see [Configuration](configuration.md): every key, every environment variable and every argument is the same, and so is the check on start. Only the location of the file follows from the working directory.

Without an argument, Spring Boot searches, in this order, `optional:classpath:/`, `optional:classpath:/config/`, `optional:file:./`, `optional:file:./config/` and `optional:file:./config/*/` (the default in Spring Boot 4.2's `ConfigDataEnvironment`); `./` is the working directory of the process, not the directory of the file. Bankbote changes nothing about this. A file `./config/application.yaml` in the working directory is therefore read without an argument; a later location overrides individual keys of an earlier one. The image runs in the working directory `/` and so finds `/config/application.yaml`. The unit below sets the working directory `/etc/bankbote-connector` and so finds `/etc/bankbote-connector/config/application.yaml`. If the file is missing, Bankbote starts up to the configuration check and names what is missing.

The paths of the secrets and of the certificate in the file are paths on the host, such as `password-file: /etc/bankbote-connector/secrets/master-password`.

## As a systemd service

A dedicated system user `bankbote`, the program under `/opt/bankbote-connector`, configuration and secrets under `/etc/bankbote-connector`. Configuration and secrets belong to `root` and the group `bankbote`; only this group may read them, and no one except `root` may change them:

```bash
sudo useradd --system --user-group --no-create-home --home-dir / --shell /usr/sbin/nologin bankbote
sudo install -d -m 0755 /opt/bankbote-connector
sudo install -m 0755 bankbote-connector-X.Y.Z-linux-amd64 /opt/bankbote-connector/bankbote-connector
# or the jar: sudo install -m 0644 bankbote-connector-X.Y.Z.jar /opt/bankbote-connector/bankbote-connector.jar
sudo install -d -o root -g bankbote -m 0750 /etc/bankbote-connector /etc/bankbote-connector/config /etc/bankbote-connector/secrets
sudo install -o root -g bankbote -m 0640 application.yaml /etc/bankbote-connector/config/
sudo install -o root -g bankbote -m 0640 master-password hibiscus.pem company-a.key company-a.secret /etc/bankbote-connector/secrets/
```

The unit `/etc/systemd/system/bankbote-connector.service`; for the jar, with the second `ExecStart` line instead of the first:

```ini
[Unit]
Description=Bankbote Connector
Documentation=https://github.com/encircle360-oss/bankbote/blob/main/docs/without-containers.md
Wants=network-online.target
After=network-online.target

[Service]
Type=exec
User=bankbote
Group=bankbote
WorkingDirectory=/etc/bankbote-connector
ExecStart=/opt/bankbote-connector/bankbote-connector
# the jar instead, with the path of the java of Java 25:
# ExecStart=/usr/bin/java -jar /opt/bankbote-connector/bankbote-connector.jar
Restart=on-failure
RestartSec=30s
NoNewPrivileges=yes
CapabilityBoundingSet=
PrivateTmp=yes
PrivateDevices=yes
ProtectSystem=strict
ProtectHome=yes
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectKernelLogs=yes
ProtectControlGroups=yes
ProtectClock=yes
ProtectHostname=yes
ProtectProc=invisible
RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6 AF_NETLINK
RestrictNamespaces=yes
RestrictRealtime=yes
RestrictSUIDSGID=yes
LockPersonality=yes
RemoveIPC=yes
SystemCallArchitectures=native
SystemCallFilter=@system-service
SystemCallErrorNumber=EPERM
UMask=0077

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now bankbote-connector
journalctl -u bankbote-connector -f
curl -s http://127.0.0.1:8089/actuator/health
```

What the hardening allows, and why that is enough:

| Bankbote needs | this way in the unit |
|---|---|
| a writable `/tmp` for the working directory of the embedded Tomcat | `PrivateTmp=yes`: a separate, empty `/tmp` that disappears with the service. Otherwise, with `ProtectSystem=strict`, the whole file system is read-only; Bankbote writes nothing else |
| read configuration and secrets | `ProtectSystem=strict` allows reading; `/home`, `/root` and `/run/user` are invisible with `ProtectHome=yes`, so the files must not be there |
| only read the folder of the [statements](operation.md#electronic-statements) | likewise: readable if the user `bankbote` may read the files, read-only through `ProtectSystem=strict`, not under `/home` |
| listen on `127.0.0.1:8089` and on the [probe port](operation.md#probes), HTTPS to Hibiscus Server and ERPNext | `RestrictAddressFamilies` allows IPv4 and IPv6, plus `AF_UNIX` and `AF_NETLINK`, through which glibc resolves names and can query the addresses of the host. Ports from 1024 up need no capability; a port below that does not work with `CapabilityBoundingSet=` |
| no permissions beyond those of the user | `NoNewPrivileges=yes`, `CapabilityBoundingSet=` (no capabilities), `SystemCallFilter=@system-service` with `EPERM` for every other system call, `RestrictNamespaces=yes`, `UMask=0077` |

`MemoryDenyWriteExecute=yes` is left out on purpose: the JVM of the jar generates machine code at runtime and does not start with it. `PrivateNetwork=yes` and `IPAddressDeny=` are left out because Bankbote must reach the Hibiscus Server and the ERPNext sites; to restrict outgoing traffic to their addresses, use `IPAddressAllow=` or the host's firewall.

`Restart=on-failure` restarts Bankbote after a crash. A faulty configuration ends Bankbote on start with the message of the check; the unit then restarts it every 30 s until the configuration is right, and the journal shows the message each time.

### Measured

Measured by the CI smoke test with the test's configuration, a Hibiscus Server that does not answer, and no settings for heap or garbage collector: the time Spring Boot reports on start (`Started BankboteApplication in … seconds`), and the `VmRSS` of the process after the first, failed run. With a real configuration and real runs the values differ; the memory also depends on the machine's memory, from which the JVM and the native program size their heap.

| Variant | Environment | Start | resident |
|---|---|---|---|
| native program `amd64` | GitHub runner `ubuntu-latest` (Ubuntu 26.04), 4 CPUs, 15,983 MiB | 0.099 s and 0.111 s | 160 MiB |
| native program `arm64` | GitHub runner `ubuntu-26.04-arm`, 4 CPUs, 15,940 MiB | 0.112 s and 0.111 s | 202 MiB |
| jar, JRE Temurin 25.0.5.1 | GitHub runner `ubuntu-latest` (Ubuntu 26.04), 4 CPUs, 15,983 MiB | 2.05 s | 226 MiB |
| jar, JDK Temurin 25.0.5 | likewise | 3.10 s | 241 MiB |
| jar, GraalVM CE 25.0.2 JVM, without systemd | workstation with AMD Ryzen 9 6900HX, 16 threads, 27 GiB, NixOS, three starts | 2.20 s to 2.21 s | 280 to 296 MiB, 15 s later 241 to 256 MiB |

The native program ran in two CI runs with the same memory, the jar with the JRE and with the JDK in one each.

## Updates

Download and verify the new file as above, put it in place of the old one and restart the service:

```bash
sudo install -m 0755 bankbote-connector-X.Y.Z-linux-amd64 /opt/bankbote-connector/bankbote-connector
sudo systemctl restart bankbote-connector
```

For the jar likewise, with `install -m 0644 … /opt/bankbote-connector/bankbote-connector.jar`. Otherwise, what is described under [Updates](operation.md#updates) applies: Bankbote has no state except the report of the last run, and the first run after the start backfills what lies in the window. Before an update, read the section of the version in [CHANGELOG.md](../CHANGELOG.md).

## What is tested and what is not

Tested in CI, in every pull request that touches the service, its build or this page, and before every release, before anything is published:

- the native program for `linux/amd64` on `ubuntu-latest` and for `linux/arm64` on `ubuntu-26.04-arm`, each on a runner of its own platform; the jar with the JRE Temurin 25 on `ubuntu-latest` (`amd64`); `ubuntu-latest` and `ubuntu-26.04-arm` are Ubuntu 26.04 with glibc 2.43 today;
- both as a systemd service under a system user `bankbote` with exactly the hardening of the unit above (the smoke test compares its settings with this page), configuration and secrets readable only for the group as above, with the same checks as the image: `config/application.yaml` in the working directory without an argument, health, a failed run against a Hibiscus Server that does not answer, probe port from an address of the host other than loopback, port 8089 not reachable there, environment variables and arguments, no secret in the log, start without configuration and with a wrong mapping; also that the service runs as `bankbote`, without capabilities and without new privileges;
- that the native program is the same file as `/bankbote` in the tested image and, on release, in the published image (SHA-256), and that it needs no library other than glibc and no newer glibc than the one stated above.

**Not tested:**

- the jar on macOS, Windows and `arm64`, with a Java distribution other than Temurin, and on a Linux distribution other than the runner's. It runs where Java 25 runs, but CI starts it only on Linux;
- the native program on a distribution other than the runner's and with a glibc older than the runner's. That it works with glibc 2.34 follows from the versions it requires; CI starts it only with the runner's glibc, 2.43 today;
- the sections `[Unit]` and `[Install]` of the unit, `Restart=`, and reading a folder of statements under this hardening. The smoke test starts the service as a transient unit with the settings from `[Service]`, without statements;
- real systems, as in the [README](../README.md#what-is-tested-and-what-is-not).
