#!/usr/bin/env bash
# Fails when the native program needs a shared library other than glibc's, or a glibc newer than the
# documentation states. The documentation states the version as "glibc in Version **X.Y** oder
# neuer"; the program names every glibc version it needs in its version needs (.gnu.version_r),
# which the dynamic loader checks before the program starts.
#
#   check-glibc.sh <program> <documentation.md>
set -euo pipefail

fail() {
  echo "::error::$1"
  exit 1
}

[[ $# == 2 && -f $1 && -f $2 ]] || fail "usage: $0 <program> <documentation.md>"
program=$1
documentation=$2

needed=$(readelf --dynamic --wide "$program" | sed -n 's/.*(NEEDED).*\[\(.*\)\]$/\1/p')
[[ -n $needed ]] || fail "$program needs no shared library, so it is no program linked against glibc"
while read -r library; do
  case $library in
    libc.so.6 | libm.so.6 | libdl.so.2 | libpthread.so.0 | librt.so.1 | ld-linux-*.so.*) ;;
    *) fail "$program needs $library, which is no library of glibc" ;;
  esac
done <<< "$needed"

versions=$(readelf --version-info --wide "$program" | grep -o 'Name: GLIBC_[^ ]*' | sed 's/^Name: GLIBC_//' | sort -u || true)
[[ -n $versions ]] || fail "$program names no glibc version it needs"
while read -r version; do
  [[ $version =~ ^[0-9]+(\.[0-9]+)+$ ]] ||
    fail "$program needs GLIBC_$version, which is no version number; state what it requires in $documentation"
done <<< "$versions"
required=$(sort -V <<< "$versions" | tail -n 1)

stated=$(grep -o 'glibc in Version \*\*[0-9.]*\*\* oder neuer' "$documentation" | grep -o '[0-9][0-9.]*' | sort -u || true)
[[ -n $stated ]] || fail "$documentation states no version as \"glibc in Version **X.Y** oder neuer\""
[[ $(wc -l <<< "$stated") == 1 ]] || fail "$documentation states more than one version of glibc: $(paste -sd " " <<< "$stated")"

echo "$program needs glibc $required (versions $(paste -sd " " <<< "$versions")); $documentation states $stated"
if [[ $(printf '%s\n' "$stated" "$required" | sort -V | tail -n 1) != "$stated" ]]; then
  fail "$program needs glibc $required, newer than the $stated that $documentation states"
fi
