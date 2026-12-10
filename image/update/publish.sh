#!/bin/sh
# publish.sh - publish an update of Personal OS: sign the source with the secret
# key, check it the way a computer will, and put it in the release that the
# computers look at. The workflow "Publish a Personal OS update" runs this; it
# can be run by hand with the same inputs.
#
# Usage: publish.sh --repo OWNER/REPO --deb FILE --public-key FILE --work DIR [options]
#
#   --repo OWNER/REPO     the repository whose release holds the source
#   --deb FILE            the package to publish (made by image/update/build-package.sh)
#   --public-key FILE     the PUBLIC key the images trust (image/update/personal-os-archive.asc)
#   --work DIR            a folder to work in (made; must not exist yet)
#   --tag NAME            the release that holds the source (default update-stable)
#   --published-url URL   where computers read the source from (default: the release's
#                         download address of this repository); https:// or file://
#   --target COMMIT       the commit a new release is made at
#   --valid-days N        how long computers trust the signature (default 365)
#   --readback-tries N    how many times each file is read back from the published address before
#                         it is given up (default 30: after a file is put in, GitHub may hand out
#                         "not found" or an older copy for a while)
#   --readback-wait S     seconds between those tries (default 10)
#
# The secret key comes in the environment variable UPDATE_SIGNING_KEY (the text of
# the key, armoured), never on a command line. GH_TOKEN is the token that gh uses.
#
# What it refuses, before anything is published:
#   - a secret key that is not the key the images trust (their computers would
#     refuse every update signed with it)
#   - a version older than the published one, or the same version with other contents
#   - a source whose signatures do not check out against the public key alone
# After publishing it reads the source back from the address the computers use (waiting,
# if need be, until every file reads back exactly as it was made here) and checks that too. The secret key lives in a folder of its own that is removed at the
# end, whatever happens.
#
# Exit status: 0 published, 1 refused or failed, 2 bad usage.
set -eu

PROG=publish.sh
say() { printf '%s: %s\n' "$PROG" "$*" >&2; }
die() { say "$*"; exit 1; }
usage() { say "$*"; exit 2; }

HERE=$(cd "$(dirname "$0")" && pwd)
REPO=
DEB=
PUB=
WORK=
TAG=update-stable
URL=
TARGET=
DAYS=365
TRIES=30
WAIT=10
while [ $# -gt 0 ]; do
  case $1 in
    --repo|--deb|--public-key|--work|--tag|--published-url|--target|--valid-days|--readback-tries|--readback-wait)
      [ $# -ge 2 ] || usage "$1 needs a value"
      case $1 in
        --repo) REPO=$2 ;;
        --deb) DEB=$2 ;;
        --public-key) PUB=$2 ;;
        --work) WORK=$2 ;;
        --tag) TAG=$2 ;;
        --published-url) URL=$2 ;;
        --target) TARGET=$2 ;;
        --valid-days) DAYS=$2 ;;
        --readback-tries) TRIES=$2 ;;
        --readback-wait) WAIT=$2 ;;
      esac
      shift ;;
    -h|--help) sed -n '2,/^set -eu/p' "$0" | sed -e '$d' -e 's/^# \{0,1\}//'; exit 0 ;;
    *) usage "unknown option: $1" ;;
  esac
  shift
done

if [ -z "$REPO" ] || [ -z "$DEB" ] || [ -z "$PUB" ] || [ -z "$WORK" ]; then usage "--repo, --deb, --public-key and --work are needed"; fi
case $REPO in
  */*/*|*/|/*|'') usage "--repo: '$REPO' is not OWNER/REPO" ;;
  *[!A-Za-z0-9_./-]*) usage "--repo: '$REPO' has an unusual character" ;;
  */*) ;;
  *) usage "--repo: '$REPO' is not OWNER/REPO" ;;
esac
case $TAG in
  ''|[!A-Za-z0-9]*|*[!A-Za-z0-9._-]*) usage "--tag: '$TAG' may use letters, digits, dots, dashes and underscores" ;;
esac
case $DAYS in ''|*[!0-9]*) usage "--valid-days: '$DAYS' is not a number" ;; esac
case $TRIES in ''|*[!0-9]*|0) usage "--readback-tries: '$TRIES' is not a number of 1 or more" ;; esac
case $WAIT in ''|*[!0-9]*) usage "--readback-wait: '$WAIT' is not a number of seconds" ;; esac
case $TARGET in *[!A-Za-z0-9._/-]*) usage "--target: '$TARGET' has an unusual character" ;; esac
[ -n "$URL" ] || URL=https://github.com/$REPO/releases/download/$TAG/
case $URL in
  https://*|file:///*) ;;
  *) usage "--published-url: only https:// or file:/// addresses" ;;
esac
case $URL in */) ;; *) URL=$URL/ ;; esac
[ -f "$DEB" ] || usage "$DEB is not a file"
[ -f "$PUB" ] || usage "$PUB is not a file"
[ ! -e "$WORK" ] || usage "$WORK exists already; give a folder that is not there"
[ -n "${UPDATE_SIGNING_KEY:-}" ] || usage "the secret key is not in UPDATE_SIGNING_KEY"
for t in gpg gh curl dpkg dpkg-deb xz sha256sum awk; do
  command -v "$t" >/dev/null 2>&1 || usage "$t is not installed"
done
[ -f "$HERE/make-repo.sh" ] || usage "make-repo.sh is not beside this program"

umask 077
mkdir -p "$WORK/gnupg" "$WORK/verify" "$WORK/published"
chmod 0700 "$WORK/gnupg" "$WORK/verify"
cleanup() { rm -rf "$WORK/gnupg" "$WORK/verify"; }
trap cleanup EXIT
trap 'exit 1' INT TERM

fingerprint_of() { # HOME-FOLDER secret|public -> the fingerprint of the first key
  if [ "$2" = secret ]; then _l=--list-secret-keys; else _l=--list-keys; fi
  gpg --homedir "$1" --batch "$_l" --with-colons 2>/dev/null | awk -F: '$1 == "fpr" { print $10; exit }'
}

# ---- 1. the key ------------------------------------------------------------------------------
printf '%s\n' "$UPDATE_SIGNING_KEY" | gpg --homedir "$WORK/gnupg" --batch --import >/dev/null 2>&1 || die "the secret key could not be read"
SECRET_FPR=$(fingerprint_of "$WORK/gnupg" secret)
[ -n "$SECRET_FPR" ] || die "there is no secret key in UPDATE_SIGNING_KEY"
gpg --homedir "$WORK/verify" --batch --import "$PUB" >/dev/null 2>&1 || die "$PUB is not a public key"
# the file that the images carry must hold the public key and nothing secret
if gpg --homedir "$WORK/verify" --batch --list-secret-keys --with-colons 2>/dev/null | grep -q '^sec:'; then
  die "$PUB holds a SECRET key. It must hold only the public key; take the secret key out of the repository and make a new key"
fi
PUBLIC_FPR=$(fingerprint_of "$WORK/verify" public)
[ "$(gpg --homedir "$WORK/verify" --batch --list-keys --with-colons 2>/dev/null | grep -c '^pub:')" = 1 ] ||
  die "$PUB must hold exactly one key"
[ -n "$PUBLIC_FPR" ] || die "$PUB is not a public key"
if [ "$SECRET_FPR" != "$PUBLIC_FPR" ]; then
  die "the secret key is not the key that the images trust (the images trust $PUBLIC_FPR); nothing is published"
fi
say "signing with the key $PUBLIC_FPR"

# ---- 2. the version ----------------------------------------------------------------------------
NEW_VERSION=$(dpkg-deb -f "$DEB" Version 2>/dev/null) || die "$DEB is not a package"
[ "$(dpkg-deb -f "$DEB" Package 2>/dev/null)" = personal-os ] || die "$DEB is not the package personal-os"
NEW_SUM=$(sha256sum < "$DEB" | cut -c1-64)
case $URL in
  file:///*)
    if [ -f "${URL#file://}Packages" ]; then cp "${URL#file://}Packages" "$WORK/published/Packages"; HAVE=yes; else HAVE=no; fi ;;
  *)
    # a new address each time, so that a cached answer ("not found" before the first publication, or the
    # list of an older version) is not taken for what is published now, and is not made at the real address
    # (-L: GitHub answers a download with a redirect to the file; the answer that counts is the last one)
    CODE=$(curl -sSL --max-time 60 -o "$WORK/published/Packages" -w '%{http_code}' "${URL}Packages?fresh=$(date +%s)" 2>/dev/null) || CODE=000
    case $CODE in
      200) HAVE=yes ;;
      404) HAVE=no ;;
      *) die "the published source could not be read (answer $CODE); not publishing, so that an older version is not put over a newer one" ;;
    esac ;;
esac
if [ "$HAVE" = yes ]; then
  OLD_VERSION=$(awk '/^Package: / { on = ($2 == "personal-os") } on && /^Version: / { print $2; exit }' "$WORK/published/Packages")
  OLD_SUM=$(awk '/^Package: / { on = ($2 == "personal-os") } on && /^SHA256: / { print $2; exit }' "$WORK/published/Packages")
  if [ -n "$OLD_VERSION" ]; then
    if dpkg --compare-versions "$NEW_VERSION" lt "$OLD_VERSION"; then
      die "version $NEW_VERSION is older than the published $OLD_VERSION; nothing is published"
    fi
    if [ "$NEW_VERSION" = "$OLD_VERSION" ] && [ "$NEW_SUM" != "$OLD_SUM" ]; then
      die "version $NEW_VERSION is published already, with other contents; raise OS_VERSION in image/settings.sh"
    fi
    say "published now: $OLD_VERSION; publishing: $NEW_VERSION"
  fi
else
  say "nothing is published yet; this is the first publication"
fi

# ---- 3. the source, signed and checked as a computer will check it ------------------------------------
sh "$HERE/make-repo.sh" --deb "$DEB" --out "$WORK/repo" --sign "$SECRET_FPR" --gnupghome "$WORK/gnupg" --valid-days "$DAYS" >/dev/null ||
  die "the source could not be made"

# signed_by_the_key STATUS-LINES: gpg says the signature is good and made by the key the images trust (its own
# fingerprint or, for a signing subkey, the one of the key it belongs to)
signed_by_the_key() {
  printf '%s\n' "$1" | awk -v f="$PUBLIC_FPR" '$2 == "VALIDSIG" && ($3 == f || $12 == f) { ok = 1 } END { exit !ok }'
}

verify_source() { # FOLDER: signatures against the public key alone, then the sums the files must have
  _d=$1
  for f in InRelease Release Release.gpg Packages Packages.xz; do [ -s "$_d/$f" ] || { say "$f is missing in $_d"; return 1; }; done
  _st=$(gpg --homedir "$WORK/verify" --batch --status-fd 1 --verify "$_d/InRelease" 2>/dev/null) || { say "InRelease: the signature is not good"; return 1; }
  signed_by_the_key "$_st" || { say "InRelease: not signed by the key the images trust"; return 1; }
  _st=$(gpg --homedir "$WORK/verify" --batch --status-fd 1 --verify "$_d/Release.gpg" "$_d/Release" 2>/dev/null) || { say "Release.gpg: the signature is not good"; return 1; }
  signed_by_the_key "$_st" || { say "Release.gpg: not signed by the key the images trust"; return 1; }
  for f in Packages Packages.xz; do
    _want=$(awk -v n="$f" '$3 == n && length($1) == 64 { print $1; exit }' "$_d/Release")
    _got=$(sha256sum < "$_d/$f" | cut -c1-64)
    if [ -z "$_want" ] || [ "$_want" != "$_got" ]; then say "$f does not match the sum in Release"; return 1; fi
  done
  _file=$(awk '/^Package: / { on = ($2 == "personal-os") } on && /^Filename: / { sub(/^\.\//, "", $2); print $2; exit }' "$_d/Packages")
  _want=$(awk '/^Package: / { on = ($2 == "personal-os") } on && /^SHA256: / { print $2; exit }' "$_d/Packages")
  [ -n "$_file" ] || { say "the list of packages does not hold personal-os"; return 1; }
  case $_file in */*|*[!A-Za-z0-9._+~-]*) say "the package file name '$_file' is not plain"; return 1 ;; esac
  [ -f "$_d/$_file" ] || { say "the package $_file is missing in $_d"; return 1; }
  [ "$(sha256sum < "$_d/$_file" | cut -c1-64)" = "$_want" ] || { say "the package $_file does not match its sum"; return 1; }
  return 0
}
verify_source "$WORK/repo" || die "the source made here is not good; nothing is published"
DEB_NAME=$(awk '/^Package: / { on = ($2 == "personal-os") } on && /^Filename: / { sub(/^\.\//, "", $2); print $2; exit }' "$WORK/repo/Packages")

# ---- 4. publish ----------------------------------------------------------------------------------------
if ! gh release view "$TAG" --repo "$REPO" >/dev/null 2>&1; then
  say "making the release $TAG"
  set -- release create "$TAG" --repo "$REPO" --prerelease --title "Personal OS update source (not a download)" \
    --notes "This release holds the files that computers running Personal OS read to find their updates. Nothing here is meant to be downloaded by hand; the Settings program, under Updates, does it. Every file is signed."
  if [ -n "$TARGET" ]; then set -- "$@" --target "$TARGET"; fi
  gh "$@" >/dev/null || die "the release $TAG could not be made"
fi
# the files computers need in the order in which a half-finished publication does the least harm:
# the package first, the signed description last
for f in "$DEB_NAME" Packages Packages.xz Release Release.gpg InRelease; do
  gh release upload "$TAG" "$WORK/repo/$f" --repo "$REPO" --clobber >/dev/null || die "$f could not be uploaded; the source may be half published, run this again"
done
# older package files are not needed any more
for old in $(gh release view "$TAG" --repo "$REPO" --json assets --jq '.assets[].name' 2>/dev/null || true); do
  case $old in
    personal-os_*_all.deb)
      [ "$old" = "$DEB_NAME" ] || gh release delete-asset "$TAG" "$old" --repo "$REPO" --yes >/dev/null 2>&1 || say "the old file $old could not be removed (harmless)" ;;
  esac
done

# ---- 5. read it back the way a computer does ---------------------------------------------------------------
# After a file is put in, GitHub can hand out "not found" or an older copy for a while (the address is
# cached), so each file is read again until it is exactly the file that was made here.
mkdir -p "$WORK/readback"
for f in InRelease Release Release.gpg Packages Packages.xz "$DEB_NAME"; do
  tries=0
  while :; do
    rm -f "$WORK/readback/$f"
    case $URL in
      file:///*) cp "${URL#file://}$f" "$WORK/readback/$f" 2>/dev/null || rm -f "$WORK/readback/$f" ;;
      *) curl -fsSL --max-time 120 -o "$WORK/readback/$f" "$URL$f" 2>/dev/null || rm -f "$WORK/readback/$f" ;;
    esac
    if [ -f "$WORK/readback/$f" ] && cmp -s "$WORK/repo/$f" "$WORK/readback/$f"; then break; fi
    tries=$((tries + 1))
    if [ "$tries" -ge "$TRIES" ]; then
      if [ -f "$WORK/readback/$f" ]; then die "$f is read back from $URL as another file than the one published (an older copy still handed out?); check the release by hand"; fi
      die "$f could not be read back from $URL; check the release by hand"
    fi
    say "waiting for $f to read back as published (try $tries of $TRIES)"
    sleep "$WAIT"
  done
done
verify_source "$WORK/readback" || die "what is published does not check out; look at the release $TAG by hand"
for f in InRelease Release Packages Packages.xz "$DEB_NAME"; do
  cmp -s "$WORK/repo/$f" "$WORK/readback/$f" || die "$f as published differs from the one made here; run this again"
done
say "published: Personal OS $NEW_VERSION, signed with $PUBLIC_FPR, valid for $DAYS days"
