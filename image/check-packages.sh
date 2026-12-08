#!/bin/sh
# Check that every package named in the package lists exists in the apt index.
#
# build.sh runs this by itself before the long build. Run it on its own on the
# Debian 13 build machine after "apt update" to find a typo in seconds.
#
#   sh image/check-packages.sh          check every package
#   sh image/check-packages.sh --list   only print the package names
#
# EXTRA_PACKAGES="a b" adds more names to check (the same words you give to
# build.sh).
#
# Exit status: 0 all found, 1 something missing, 2 usage error or a name that is
# not a plain package name, 3 the package index is empty (run "apt update").

set -u

HERE=$(cd "$(dirname "$0")" && pwd)
LISTS=${LISTS:-$HERE/config/package-lists}

case ${1-} in
  ""|--list) ;;
  *) echo "usage: check-packages.sh [--list]" >&2; exit 2 ;;
esac

pkgs=$(cat "$LISTS"/*.list.chroot |
  sed -e 's/#.*//' -e 's/[[:space:]]//g' -e '/^$/d')

# Names given in EXTRA_PACKAGES. Globbing is off while the words are split.
extras=
set -f
for p in ${EXTRA_PACKAGES:-}; do
  if ! printf '%s\n' "$p" | LC_ALL=C grep -Eq '^[a-z0-9][a-z0-9+.-]+$'; then
    echo "check-packages.sh: EXTRA_PACKAGES: '$p' is not a plain package name" >&2
    exit 2
  fi
  extras="$extras
$p"
done
set +f
pkgs=$(printf '%s\n%s\n' "$pkgs" "$extras" | sed '/^$/d' | sort -u)

if [ "${1-}" = --list ]; then
  printf '%s\n' "$pkgs"
  exit 0
fi

if [ -r /etc/os-release ]; then
  # shellcheck disable=SC1091
  codename=$(. /etc/os-release; printf '%s' "${VERSION_CODENAME:-unknown}")
  [ "$codename" = trixie ] ||
    echo "note: this machine is '$codename', not trixie; names may differ from the real build" >&2
fi

# Every Debian system knows the package "apt". If apt-cache cannot find even
# that, the index is empty and every name would be reported missing.
probe=$(apt-cache policy apt 2>/dev/null | awk '/Candidate:/ { print $2; exit }')
if [ -z "$probe" ] || [ "$probe" = "(none)" ]; then
  echo "the package index is empty (or apt-cache is missing): run 'sudo apt update' first" >&2
  exit 3
fi

# A name is looked up exactly as written; "*" must never turn into file names.
set -f
total=0
missing=0
for p in $pkgs; do
  total=$((total + 1))
  cand=$(apt-cache policy "$p" 2>/dev/null | awk '/Candidate:/ { print $2; exit }')
  if [ -z "$cand" ] || [ "$cand" = "(none)" ]; then
    echo "MISSING $p"
    missing=$((missing + 1))
  fi
done

echo "$total packages checked, $missing missing"
[ "$missing" -eq 0 ]
