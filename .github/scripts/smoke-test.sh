#!/usr/bin/env bash
# Starts Bankbote as it runs in production, configured by a config/application.yaml in its working
# directory without any argument, with invented credentials and hosts that do not answer, in one of
# two forms:
#
#   smoke-test.sh <image>
#     the image, hardened as docs/operation.md describes it (read-only root file system with a tmpfs on
#     /tmp only, no capabilities, no new privileges), with the file mounted at /config;
#   smoke-test.sh --program <file>
#     the native program, or the executable jar (*.jar) with the java on the PATH, outside a
#     container: a systemd service under the system user bankbote with the hardening of the unit in
#     docs/without-containers.md, configuration and secret files owned by root and readable by the group
#     bankbote only. Needs systemd and sudo; creates the user bankbote if it is missing.
#
# It checks that Bankbote finds the file, binds its configuration, serves its health, answers on the
# probe port only the two probes, keeps the main port on loopback, and stops at a missing
# configuration and at a broken mapping with the message of the configuration check.
set -euo pipefail

port=18089
probe_port=18090
work=$(mktemp -d)

fail() {
  echo "::error::$1"
  exit 1
}

if [[ ${1:-} == --program ]]; then
  mode=program
  [[ -f ${2:-} ]] || fail "usage: $0 <image> | --program <file>"
  program=$(readlink -f "$2")
  name=$(basename "$program")
else
  mode=image
  [[ -n ${1:-} ]] || fail "usage: $0 <image> | --program <file>"
  image=$1
fi

# --- the image -------------------------------------------------------------------------------------

container=bankbote-connector-smoke-$$
hardened=(--read-only --tmpfs /tmp --cap-drop ALL --security-opt no-new-privileges)

# --- the program -----------------------------------------------------------------------------------

# The [Service] settings of the unit in docs/without-containers.md that harden it; the program mode
# checks that the page states exactly these.
hardening=(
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
  RestrictAddressFamilies='AF_UNIX AF_INET AF_INET6 AF_NETLINK'
  RestrictNamespaces=yes
  RestrictRealtime=yes
  RestrictSUIDSGID=yes
  LockPersonality=yes
  RemoveIPC=yes
  SystemCallArchitectures=native
  SystemCallFilter=@system-service
  SystemCallErrorNumber=EPERM
  UMask=0077
)
# The settings of the unit that are no hardening and that the test sets by itself.
unhardened='^(Type|User|Group|WorkingDirectory|ExecStart|Restart|RestartSec)='
root=""
unit=""
units=0
service_pid=""

# Each start is a transient unit of its own; its name is chosen before the start, as a start in the
# background cannot pass it back.
next_unit() {
  units=$((units + 1))
  unit=bankbote-smoke-$$-$units
}

# Runs the program in the unit $unit with its stdout and stderr on those of this script and returns
# its exit code. Arguments NAME=VALUE before -- go into its environment, the ones after -- are its
# arguments.
service() {
  local directory=$1
  shift
  local options=()
  while [[ $1 != -- ]]; do
    options+=(--setenv "$1")
    shift
  done
  shift
  local property
  for property in "${hardening[@]}"; do
    options+=(--property "$property")
  done
  sudo systemd-run --quiet --collect --wait --pipe --unit "$unit" --property Type=exec \
    --property User=bankbote --property Group=bankbote --working-directory "$directory" \
    "${options[@]}" -- "${command[@]}" "$@" < /dev/null
}

# --- both ------------------------------------------------------------------------------------------

logs() {
  if [[ $mode == image ]]; then
    docker logs "$container" 2>&1
  else
    cat "$work/service.log"
  fi
}

stop() {
  if [[ $mode == image ]]; then
    docker rm -f "$container" > /dev/null 2>&1 || true
  elif [[ -n $service_pid ]]; then
    sudo systemctl stop "$unit" 2> /dev/null || true
    wait "$service_pid" 2> /dev/null || true
    service_pid=""
  fi
}

cleanup() {
  stop
  if [[ -n $root ]]; then
    sudo rm -rf "$root"
  fi
  rm -rf "$work"
}
trap cleanup EXIT

# Waits until the address answers with success; shows the end of the log if it never does.
await() {
  if ! curl --fail --silent --retry 30 --retry-delay 1 --retry-all-errors "$1" > /dev/null; then
    logs | tail -n 40
    fail "$1 did not answer"
  fi
}

if [[ $mode == image ]]; then
  secrets=/config
else
  # Every hardening setting this test applies is in the unit of the documentation, and the unit
  # there has no other.
  documentation=$(dirname "$0")/../../docs/without-containers.md
  documented=$(awk '
    /^```ini$/ { ini = 1; next }
    /^```$/ { ini = 0; service = 0 }
    ini && /^\[Service\]$/ { service = 1; next }
    ini && /^\[/ { service = 0 }
    ini && service && /^[A-Za-z]+=/
  ' "$documentation" | grep -Ev "$unhardened" | sort)
  tested=$(printf '%s\n' "${hardening[@]}" | sort)
  if [[ $documented != "$tested" ]]; then
    diff <(echo "$tested") <(echo "$documented") || true
    fail "the hardening of the unit in docs/without-containers.md (>) differs from the tested one (<)"
  fi

  if ! id bankbote > /dev/null 2>&1; then
    sudo useradd --system --user-group --no-create-home --home-dir / --shell /usr/sbin/nologin bankbote
  fi
  # Outside /home and /tmp, which the unit hides from the service.
  root=$(sudo mktemp -d /opt/bankbote-smoke.XXXXXX)
  sudo chmod 0755 "$root"
  sudo install -d -m 0755 "$root/bin" "$root/empty"
  sudo install -d -o root -g bankbote -m 0750 "$root/etc" "$root/etc/config" "$root/etc/secrets"
  if [[ $name == *.jar ]]; then
    sudo install -m 0644 "$program" "$root/bin/$name"
    java=$(readlink -f "$(command -v java)")
    command=("$java" -jar "$root/bin/$name")
  else
    sudo install -m 0755 "$program" "$root/bin/$name"
    command=("$root/bin/$name")
  fi
  secrets=$root/etc/secrets
fi

openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -days 2 \
  -subj /CN=hibiscus.example.com -keyout "$work/hibiscus.key" -out "$work/hibiscus.pem" 2> /dev/null
rm "$work/hibiscus.key"
printf 'smoke-master-password\n' > "$work/password"
printf 'smoke-key\n' > "$work/key"
printf 'smoke-secret\n' > "$work/secret"
cat > "$work/application.yaml" << EOF
server:
  port: $port
bankbote:
  hibiscus:
    url: https://127.0.0.1:9
    certificate: $secrets/hibiscus.pem
    password-file: $secrets/password
    connect-timeout: 2s
  targets:
    - name: company-a
      url: https://erp-a.example.com
      api-key-file: $secrets/key
      api-secret-file: $secrets/secret
  accounts:
    - iban: DE17123456780000000001
      target: company-a
EOF
chmod 0755 "$work"
chmod 0644 "$work"/*
if [[ $mode == program ]]; then
  sudo install -o root -g bankbote -m 0640 "$work/application.yaml" "$root/etc/config/"
  sudo install -o root -g bankbote -m 0640 "$work/hibiscus.pem" "$work/password" "$work/key" \
    "$work/secret" "$root/etc/secrets/"
fi

# The configuration file alone, on the host network, so that the loopback port is reachable here.
if [[ $mode == image ]]; then
  docker run --detach --name "$container" --network host "${hardened[@]}" \
    --volume "$work:/config:ro" "$image" > /dev/null
else
  next_unit
  service "$root/etc" -- > "$work/service.log" 2>&1 &
  service_pid=$!
fi

await "http://127.0.0.1:$port/actuator/health/liveness"

health=""
for _ in $(seq 1 30); do
  health=$(curl --silent "http://127.0.0.1:$port/actuator/health")
  if grep -q '"lastRun"' <<< "$health"; then
    break
  fi
  sleep 1
done
grep -q '"sourceError":"Hibiscus Server cannot be reached' <<< "$health" ||
  fail "the health output does not show the failed run: $health"
status=$(curl --silent --output /dev/null --write-out '%{http_code}' -X POST "http://127.0.0.1:$port/run")
[[ $status == 202 ]] || fail "POST /run answered $status"

logs=$(logs)
# The banner is a resource of the native image; without it the start prints no project address.
grep -q 'https://github.com/encircle360-oss/bankbote' <<< "$logs" ||
  fail "the start banner is missing from the log"
for secret in smoke-master-password smoke-key smoke-secret DE17123456780000000001; do
  if grep -q "$secret" <<< "$logs"; then
    fail "the log shows $secret"
  fi
done
if [[ $mode == program ]]; then
  pid=$(systemctl show --property MainPID --value "$unit")
  process=$(sudo cat "/proc/$pid/status")
  uid=$(id -u bankbote)
  grep -Eq "^Uid:\s+$uid\s+$uid\s+$uid\s+$uid$" <<< "$process" || fail "the service does not run as bankbote"
  grep -Eq '^CapBnd:\s+0+$' <<< "$process" || fail "the service has capabilities in its bounding set"
  grep -Eq '^NoNewPrivs:\s+1$' <<< "$process" || fail "the service may gain new privileges"
  resident=$(awk '/^VmRSS:/ { print $2 }' <<< "$process")
  started=$(grep -o 'Started [A-Za-z]* in [0-9.]* seconds (process running for [0-9.]*)' <<< "$logs" || true)
  memory=$(awk '/^MemTotal:/ { print int($2 / 1024) }' /proc/meminfo)
  echo "::notice::$name: ${started:-no start line}; resident memory after the first run $((resident / 1024)) MiB ($resident KiB); on $(nproc) CPUs with $memory MiB"
fi
stop

# The probe port reached from outside: for the image from outside its network namespace as a
# kubelet would, for the program at an address of the host other than loopback. Environment
# variables add to the file and override it: the main port moves to 18088.
if [[ $mode == image ]]; then
  docker run --detach --name "$container" "${hardened[@]}" --volume "$work:/config:ro" \
    --env BANKBOTE_PROBES_PORT="$probe_port" --env SERVER_PORT=18088 "$image" > /dev/null
  address=$(docker inspect --format '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' "$container")
  [[ -n $address ]] || fail "the container has no address"
else
  next_unit
  service "$root/etc" BANKBOTE_PROBES_PORT="$probe_port" SERVER_PORT=18088 -- \
    > "$work/service.log" 2>&1 &
  service_pid=$!
  address=$(ip -4 -o address show scope global | awk '{ split($4, a, "/"); print a[1]; exit }')
  [[ -n $address ]] || fail "the host has no address other than loopback"
fi

await "http://$address:$probe_port/actuator/health/readiness"
# The first run fails within milliseconds of the start and logs from its own thread, so its line
# can reach the log before the line of the ports; both are awaited.
ports='Tomcat started on ports 18088 (http), 18090 (http)'
for _ in $(seq 1 30); do
  log=$(logs)
  if grep -q 'failed: Hibiscus Server cannot be reached' <<< "$log" && grep -q "$ports" <<< "$log"; then
    break
  fi
  sleep 1
done
grep -q "$ports" <<< "$log" ||
  fail "the main port of the environment and the probe port are not both started"
# The run failed, so the health component delivery is down; the probes do not depend on it.
for probe in liveness readiness; do
  body=$(curl --silent --show-error --fail "http://$address:$probe_port/actuator/health/$probe")
  [[ $body == '{"status":"UP"}' ]] || fail "the probe $probe answered $body"
done
for call in "POST /run" "POST /notify" "GET /actuator/health" "GET /actuator/health/delivery" \
  "GET /actuator/env" "POST /actuator/health/liveness"; do
  read -r method path <<< "$call"
  status=$(curl --silent --output /dev/null --write-out '%{http_code}' -X "$method" \
    "http://$address:$probe_port$path")
  [[ $status == 404 ]] || fail "$call on the probe port answered $status instead of 404"
done
# Nothing listens on the main port at that address: the connection is refused.
code=0
curl --silent --max-time 5 --output /dev/null "http://$address:18088/actuator/health" || code=$?
[[ $code == 7 ]] || fail "the main port answered outside the loopback address (curl exit code $code)"
code=0
curl --silent --max-time 5 --output /dev/null -X POST "http://$address:18088/run" || code=$?
[[ $code == 7 ]] || fail "POST /run reached the main port outside the loopback address (curl exit code $code)"
stop

# Without a configuration file Bankbote starts and stops at the configuration check.
if [[ $mode == image ]]; then
  started=0
  docker run --name "$container" --network none "${hardened[@]}" "$image" > "$work/empty.log" 2>&1 ||
    started=$?
else
  next_unit
  started=0
  service "$root/empty" -- > "$work/empty.log" 2>&1 || started=$?
fi
[[ $started != 0 ]] || fail "Bankbote started without a configuration"
grep -q 'bankbote.hibiscus is missing' "$work/empty.log" || {
  cat "$work/empty.log"
  fail "the start without a configuration did not name the missing keys"
}
stop

# Command-line arguments override the file; a list such as bankbote.accounts comes whole from one
# source, so the account is given here with its IBAN and its target.
broken=(--bankbote.accounts[0].iban=DE17123456780000000001 --bankbote.accounts[0].target=company-x)
if [[ $mode == image ]]; then
  started=0
  docker run --name "$container" --network host "${hardened[@]}" --volume "$work:/config:ro" \
    "$image" "${broken[@]}" > "$work/broken.log" 2>&1 || started=$?
else
  next_unit
  started=0
  service "$root/etc" -- "${broken[@]}" > "$work/broken.log" 2>&1 || started=$?
fi
[[ $started != 0 ]] || fail "Bankbote started with an account mapped to an unknown target"
grep -q 'is mapped to the unknown target company-x' "$work/broken.log" || {
  cat "$work/broken.log"
  fail "the start did not name the broken mapping"
}
stop

# The program reads the invented statement it carries, with an embedded font and three standard
# fonts that are not embedded; a native program that lacks a resource of PDFBox fails here.
if [[ $mode == image ]]; then
  checked=0
  docker run --name "$container" --network none "${hardened[@]}" "$image" --check-statement-text \
    > "$work/check.log" 2>&1 || checked=$?
else
  next_unit
  checked=0
  service "$root/empty" -- --check-statement-text > "$work/check.log" 2>&1 || checked=$?
fi
if [[ $checked != 0 ]] || ! grep -q "statement text: read" "$work/check.log"; then
  cat "$work/check.log"
  fail "the program could not read the year and number of the statement it carries"
fi
grep "statement text: read" "$work/check.log"
echo "smoke test passed"
