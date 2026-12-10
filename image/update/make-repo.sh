#!/bin/sh
# make-repo.sh - make the package source that the computers get their Personal
# OS updates from: a folder holding the packages, the list of them (Packages),
# and a signed description of the folder (Release, InRelease, Release.gpg).
# Any web server can serve it; apt reads it as a "flat" source.
#
# Usage: make-repo.sh --deb FILE [--deb FILE ...] --out DIR [options]
#
#   --deb FILE         a package to put in the source (repeat for more)
#   --out DIR          the folder to make (emptied of old Release/Packages files first)
#   --sign KEYID       sign with this key (fingerprint or id in the key ring); without
#                      it the source is made unsigned, which computers refuse
#   --gnupghome DIR    the GnuPG key ring to sign from (default: the usual one)
#   --valid-days N     how long the signature is good for (default 365): after that
#                      computers stop trusting the source until it is made again
#   --now EPOCH        the time to write instead of the real one (tests)
#
# Needs dpkg-deb, xz, sha256sum, md5sum and, for signing, gpg.
set -eu

PROG=make-repo.sh
say() { printf '%s: %s\n' "$PROG" "$*" >&2; }
die() { say "$*"; exit 1; }

DEBS=
OUT=
KEY=
GNUPGHOME_OPT=
DAYS=365
NOW=
while [ $# -gt 0 ]; do
  case $1 in
    --deb|--out|--sign|--gnupghome|--valid-days|--now)
      [ $# -ge 2 ] || die "$1 needs a value"
      case $1 in
        --deb) DEBS="$DEBS
$2" ;;
        --out) OUT=$2 ;;
        --sign) KEY=$2 ;;
        --gnupghome) GNUPGHOME_OPT=$2 ;;
        --valid-days) DAYS=$2 ;;
        --now) NOW=$2 ;;
      esac
      shift ;;
    -h|--help) sed -n '2,/^set -eu/p' "$0" | sed -e '$d' -e 's/^# \{0,1\}//'; exit 0 ;;
    *) die "unknown option: $1" ;;
  esac
  shift
done

[ -n "$DEBS" ] || die "--deb is needed"
[ -n "$OUT" ] || die "--out is needed"
case $DAYS in ''|*[!0-9]*) die "--valid-days: '$DAYS' is not a number" ;; esac
[ "$DAYS" -ge 1 ] || die "--valid-days must be at least 1"
case $KEY in
  *[!A-Za-z0-9@._-]*) die "--sign: '$KEY' is not a key id or fingerprint" ;;
esac
[ -z "$NOW" ] || case $NOW in *[!0-9]*) die "--now: '$NOW' is not a number" ;; esac
for t in dpkg-deb xz sha256sum md5sum; do
  command -v "$t" >/dev/null 2>&1 || die "$t is not installed"
done
if [ -n "$KEY" ]; then command -v gpg >/dev/null 2>&1 || die "gpg is not installed"; fi
[ -z "$GNUPGHOME_OPT" ] || [ -d "$GNUPGHOME_OPT" ] || die "--gnupghome: '$GNUPGHOME_OPT' is not a folder"

mkdir -p "$OUT"
rm -f "$OUT/Packages" "$OUT/Packages.xz" "$OUT/Release" "$OUT/InRelease" "$OUT/Release.gpg"

# the packages: copied in, each under its own plain name
NAMES=
IFS_SAVE=$IFS
IFS='
'
for f in $DEBS; do
  [ -n "$f" ] || continue
  [ -f "$f" ] || die "$f is not a file"
  dpkg-deb -I "$f" control >/dev/null 2>&1 || die "$f is not a package"
  base=$(basename "$f")
  case $base in
    *[!A-Za-z0-9._+~-]*) die "the package file name '$base' has an unusual character" ;;
    *.deb) ;;
    *) die "'$base' does not end in .deb" ;;
  esac
  if [ "$(cd "$(dirname "$f")" && pwd)/$base" != "$(cd "$OUT" && pwd)/$base" ]; then cp "$f" "$OUT/$base"; fi
  NAMES="$NAMES
$base"
done
IFS=$IFS_SAVE

: > "$OUT/Packages"
printf '%s\n' "$NAMES" | sed '/^$/d' | LC_ALL=C sort | while IFS= read -r base; do
  dpkg-deb -f "$OUT/$base" | sed '/^$/d' >> "$OUT/Packages"
  {
    printf 'Filename: ./%s\n' "$base"
    printf 'Size: %s\n' "$(wc -c < "$OUT/$base" | tr -d ' ')"
    printf 'MD5sum: %s\n' "$(md5sum < "$OUT/$base" | cut -c1-32)"
    printf 'SHA256: %s\n' "$(sha256sum < "$OUT/$base" | cut -c1-64)"
    printf '\n'
  } >> "$OUT/Packages"
done
xz -9 -k -f "$OUT/Packages"

[ -n "$NOW" ] || NOW=$(date +%s)
DATE=$(LC_ALL=C date -u -d "@$NOW" '+%a, %d %b %Y %H:%M:%S UTC')
UNTIL=$(LC_ALL=C date -u -d "@$((NOW + DAYS * 86400))" '+%a, %d %b %Y %H:%M:%S UTC')
{
  printf 'Origin: PersonalOS\n'
  printf 'Label: Personal OS updates\n'
  printf 'Suite: stable\n'
  printf 'Codename: stable\n'
  printf 'Date: %s\n' "$DATE"
  printf 'Valid-Until: %s\n' "$UNTIL"
  printf 'Architectures: all\n'
  printf 'Description: Updates for Personal OS\n'
  printf 'SHA256:\n'
  for f in Packages Packages.xz; do
    printf ' %s %16s %s\n' "$(sha256sum < "$OUT/$f" | cut -c1-64)" "$(wc -c < "$OUT/$f" | tr -d ' ')" "$f"
  done
} > "$OUT/Release"

if [ -n "$KEY" ]; then
  set -- --batch --yes --pinentry-mode loopback --passphrase ''
  if [ -n "$GNUPGHOME_OPT" ]; then set -- "$@" --homedir "$GNUPGHOME_OPT"; fi
  gpg "$@" --local-user "$KEY" --clearsign -o "$OUT/InRelease" "$OUT/Release" >/dev/null 2>&1 || die "could not sign with key $KEY"
  gpg "$@" --local-user "$KEY" --armor --detach-sign -o "$OUT/Release.gpg" "$OUT/Release" >/dev/null 2>&1 || die "could not sign with key $KEY"
  say "made $OUT (signed with $KEY)"
else
  say "made $OUT (NOT signed: computers will refuse it)"
fi
