#!/bin/sh
# Build the Personal OS package: every file of the system that is Personal
# OS's own (programs, settings, look, services) in one .deb, so that it can be
# updated later like any other package (see personal-os-update).
#
# Usage: build-package.sh --root TREE --version VERSION --out DIR [--notes FILE] [--needs LIST]
#
#   --root TREE      the files, laid out as they are to be on the computer
#   --version V      the package version, for example 0.2.0
#   --out DIR        where personal-os_VERSION_all.deb is written
#   --notes FILE     "what is new", plain text, shown by Settings under Updates
#   --needs LIST     the packages of the base system that the package asks for besides
#                    apt and dpkg (names separated by spaces or commas; "none" for none).
#                    Without it: the ones in needs.list, next to this program.
#   --plain PREFIX   a place (path without the first slash, ending in a slash)
#                    whose files are plain files of the package; repeatable
#
# Needs only dpkg-deb. Most files do not travel as files of the package: they
# travel under /usr/share/personal-os/overrides/ and are put in place by the
# package's own program, package-overrides, which puts aside (dpkg-divert) the
# file of another package that one of ours replaces, keeps a file a person
# changed, and takes everything out again when the package is removed. Only
# the files under the "plain" places (default: /usr/local, /usr/share/personal-os
# and /usr/src/personal-os, where nobody else has anything) are files of the
# package in the usual way. See package-overrides for the reasons.
set -eu

PROG=build-package.sh
HERE=$(cd "$(dirname "$0")" && pwd)

say() { printf '%s: %s\n' "$PROG" "$*" >&2; }
die() { say "$*"; exit 1; }

ROOT_TREE=
VERSION=
OUT=
NOTES=
PLAIN=
NEEDS=
NEEDS_GIVEN=0
while [ $# -gt 0 ]; do
  case $1 in
    --root|--version|--out|--notes|--needs|--plain)
      [ $# -ge 2 ] || die "$1 needs a value"
      case $1 in
        --root) ROOT_TREE=$2 ;;
        --version) VERSION=$2 ;;
        --out) OUT=$2 ;;
        --notes) NOTES=$2 ;;
        --needs) NEEDS=$2; NEEDS_GIVEN=1 ;;
        --plain)
          case $2 in
            */) ;;
            *) die "--plain: '$2' must end in a slash" ;;
          esac
          case $2 in
            /*|*[!A-Za-z0-9._/@+-]*) die "--plain: '$2' must be a plain path without the first slash" ;;
          esac
          PLAIN="$PLAIN $2" ;;
      esac
      shift ;;
    -h|--help) sed -n '2,/^set -eu/p' "$0" | sed -e '$d' -e 's/^# \{0,1\}//'; exit 0 ;;
    *) die "unknown option: $1" ;;
  esac
  shift
done

[ -n "$PLAIN" ] || PLAIN="usr/local/ usr/share/personal-os/ usr/src/personal-os/"
[ -d "$ROOT_TREE" ] || die "--root: '$ROOT_TREE' is not a folder"
[ -n "$OUT" ] || die "--out is needed"
case $VERSION in
  ''|*[!A-Za-z0-9.+~-]*) die "--version: '$VERSION' is not a package version (letters, digits and . + ~ - only)" ;;
esac
case $VERSION in
  [0-9]*) ;;
  *) die "--version: '$VERSION' must start with a digit" ;;
esac
[ -z "$NOTES" ] || [ -f "$NOTES" ] || die "--notes: '$NOTES' is not a file"
command -v dpkg-deb >/dev/null 2>&1 || die "dpkg-deb is not installed"

# What the package asks for besides apt and dpkg: the programs of the desktop that its own programs call.
# The names are checked as names; they end up in the package's "Depends" line.
if [ "$NEEDS_GIVEN" = 0 ]; then
  [ -r "$HERE/needs.list" ] || die "needs.list is missing next to this program (or give --needs none)"
  NEEDS=$(sed -e 's/#.*//' "$HERE/needs.list")
fi
NEEDS_LINE=
for _n in $(printf '%s\n' "$NEEDS" | tr ',' ' '); do
  [ "$_n" != none ] || continue
  case $_n in
    [a-z0-9]*) ;;
    *) die "--needs: '$_n' is not a package name" ;;
  esac
  case $_n in
    *[!a-z0-9.+-]*) die "--needs: '$_n' is not a package name (lower case letters, digits and . + - only)" ;;
  esac
  NEEDS_LINE="$NEEDS_LINE, $_n"
done

TMP=$(mktemp -d "${TMPDIR:-/tmp}/personal-os-package.XXXXXX")
trap 'rm -rf "$TMP"' EXIT INT TERM
PKG=$TMP/pkg
mkdir -p "$PKG" "$OUT"
cp -a "$ROOT_TREE/." "$PKG/"
[ ! -e "$PKG/DEBIAN" ] || die "--root holds a DEBIAN folder of its own"

# Plain files, folders and links only.
[ -z "$(find "$PKG" ! -type f ! -type d ! -type l -print -quit)" ] || die "the tree holds files that are not plain files, folders or links"
# Nothing in the package may be writable by anyone but the owner (a work
# folder with a loose umask would otherwise leak into the package).
find "$PKG" ! -type l -exec chmod go-w {} +

# "What is new" is kept as a file too, for the program that tells the person.
if [ -n "$NOTES" ]; then
  mkdir -p "$PKG/usr/share/personal-os"
  cp "$NOTES" "$PKG/usr/share/personal-os/release-notes.txt"
  chmod 0644 "$PKG/usr/share/personal-os/release-notes.txt"
fi

# Every file name must be plain: it ends up in scripts and lists.
(cd "$PKG" && find . \( -type f -o -type l \) -print | sed 's|^\./|/|' | LC_ALL=C sort) > "$TMP/files.list"
[ -s "$TMP/files.list" ] || die "the tree is empty"
while IFS= read -r f; do
  case $f in
    *[!A-Za-z0-9._/@+,:=-]*) die "a file name with an unusual character: $f" ;;
  esac
done < "$TMP/files.list"

# Every file that is not under a plain place travels under overrides/, and
# overrides.list says where each is to go: "f MODE PATH" for a file, "d MODE
# PATH" for a folder that is to exist (and has nothing in it).
OVERRIDES=usr/share/personal-os/overrides
mkdir -p "$PKG/usr/share/personal-os" "$PKG/$OVERRIDES"
: > "$TMP/over.list"
in_plain() { # PATH (without the first slash)
  for _p in $PLAIN; do
    case $1 in "$_p"*) return 0 ;; esac
  done
  return 1
}
# empty folders that are to exist, first (they are empty before anything moves)
(cd "$PKG" && find . -type d -empty -print | sed 's|^\./||' | LC_ALL=C sort) > "$TMP/emptydirs.list"
while IFS= read -r d; do
  [ -n "$d" ] && [ "$d" != "." ] || continue
  if in_plain "$d/"; then continue; fi
  [ "$d" != "$OVERRIDES" ] || continue
  printf 'd %s /%s\n' "$(stat -c %a "$PKG/$d" | awk '{ printf "%04d", $1 }')" "$d" >> "$TMP/over.list"
done < "$TMP/emptydirs.list"
sed 's|^/||' "$TMP/files.list" > "$TMP/files.rel"
while IFS= read -r f; do
  in_plain "$f" && continue
  [ ! -L "$PKG/$f" ] || die "a link outside the plain places: /$f (links are only allowed under: $PLAIN)"
  mode=$(stat -c %a "$PKG/$f" | awk '{ printf "%04d", $1 }')
  mkdir -p "$PKG/$OVERRIDES/$(dirname "$f")"
  mv "$PKG/$f" "$PKG/$OVERRIDES/$f"
  printf 'f %s /%s\n' "$mode" "$f" >> "$TMP/over.list"
done < "$TMP/files.rel"
# folders left empty by the move (and the empty ones recorded above) are not shipped
find "$PKG" -depth -type d -empty ! -path "$PKG" -exec rmdir {} \; 2>/dev/null || true
mkdir -p "$PKG/$OVERRIDES"
LC_ALL=C sort -k3 "$TMP/over.list" > "$PKG/usr/share/personal-os/overrides.list"
cp "$HERE/package-overrides" "$PKG/usr/share/personal-os/package-overrides"
chmod 0755 "$PKG/usr/share/personal-os/package-overrides"
chmod 0644 "$PKG/usr/share/personal-os/overrides.list"

mkdir -p "$PKG/DEBIAN"
(cd "$PKG" && find . -type f ! -path './DEBIAN/*' -printf '%P\0' | LC_ALL=C sort -z | xargs -0 md5sum) > "$PKG/DEBIAN/md5sums"

SIZE=$(du -sk --exclude=DEBIAN "$PKG" | cut -f1)
{
  printf 'Package: personal-os\n'
  printf 'Version: %s\n' "$VERSION"
  printf 'Architecture: all\n'
  printf 'Maintainer: Personal OS <noreply@personal-os.invalid>\n'
  printf 'Installed-Size: %s\n' "$SIZE"
  printf 'Depends: apt, dpkg%s\n' "$NEEDS_LINE"
  printf 'Section: misc\n'
  printf 'Priority: optional\n'
  printf 'Description: Personal OS: the desktop, its settings and its look\n'
  printf ' The programs, settings and look that make this computer Personal OS.\n'
  printf ' Updating this package updates all of them.\n'
  if [ -n "$NOTES" ]; then
    printf ' .\n'
    printf ' What is new in %s:\n' "$VERSION"
    # a description line starts with a space; an empty one is a single dot
    sed -e 's/[[:space:]]*$//' -e 's/^$/./' -e 's/^/ /' "$NOTES" | head -n 60
  fi
} > "$PKG/DEBIAN/control"

cp "$HERE/postinst" "$PKG/DEBIAN/postinst"
cp "$HERE/prerm" "$PKG/DEBIAN/prerm"
chmod 0755 "$PKG/DEBIAN/postinst" "$PKG/DEBIAN/prerm"
chmod 0644 "$PKG/DEBIAN/control" "$PKG/DEBIAN/md5sums"

FILE=$OUT/personal-os_${VERSION}_all.deb
rm -f "$FILE"
dpkg-deb --root-owner-group -Zxz -z6 --build "$PKG" "$FILE" >/dev/null || die "dpkg-deb could not build the package"
say "built $FILE ($(wc -c < "$FILE") bytes, $(wc -l < "$TMP/files.list") files)"
printf '%s\n' "$FILE"
