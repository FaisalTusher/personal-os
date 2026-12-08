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

# The firmware packages live in Debian's "non-free-firmware" area. A machine
# whose own package sources leave that area out cannot look them up, and that
# says nothing about whether they exist (the build turns the area on for the
# image by itself). They are then reported as not checked instead of missing.
fwnames=$(sed -e 's/#.*//' -e 's/[[:space:]]//g' -e '/^$/d' "$LISTS/firmware.list.chroot" 2>/dev/null)
have_fw_area=1
apt-cache policy 2>/dev/null | grep -q 'non-free-firmware' || have_fw_area=0

# A name is looked up exactly as written; "*" must never turn into file names.
set -f
total=0
missing=0
unchecked=0
for p in $pkgs; do
  total=$((total + 1))
  cand=$(apt-cache policy "$p" 2>/dev/null | awk '/Candidate:/ { print $2; exit }')
  if [ -z "$cand" ] || [ "$cand" = "(none)" ]; then
    if [ "$have_fw_area" -eq 0 ] && printf '%s\n' "$fwnames" | grep -qxF -- "$p"; then
      echo "NOT CHECKED $p"
      unchecked=$((unchecked + 1))
    else
      echo "MISSING $p"
      missing=$((missing + 1))
    fi
  fi
done

if [ "$unchecked" -gt 0 ]; then
  echo "note: $unchecked firmware package(s) could not be looked up, because this machine's own package sources do not include the non-free-firmware area"
fi
echo "$total packages checked, $missing missing"
[ "$missing" -eq 0 ]
