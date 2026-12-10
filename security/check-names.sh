#!/bin/sh
# check-names.sh - make sure that no other system's name is written in the files
# that go onto a computer with Personal OS.
#
# Usage: check-names.sh [--root DIR]
#
#   --root DIR   the folder to look in: the files as they are to be on the
#                computer. Default: the staged package folder of a build
#                (set WORK, as image/build.sh does).
#
# It reads every text file under DIR, comments included, and reports each line
# that holds the name of another system (as a whole word, with this capital
# letter), apart from the few places where the name is part of how something
# technical is written and cannot change (see ALLOWED below).
#
# Exit codes: 0 no such name, 1 at least one found, 2 bad usage.
set -u

PROG=check-names.sh

# The names. Case matters: "Linux" is looked for, "linux" (as in binder_linux,
# or in a file name) is not.
WORDS='Debian|Ubuntu|Linux|GNU|Windows|Android|macOS|MacOS|iOS|iPadOS|iPhone|Fedora|openSUSE|FreeBSD|OpenBSD|NetBSD|ChromeOS|CentOS|LineageOS|Mac OS|OS X|Red Hat|Chrome OS'

# What stays, because it is how something technical is written:
#   origin=Debian, label=Debian-Security   the security archive, as the unattended
#                                          upgrades program names it
#   GRUB_DISTRIBUTOR="Debian"              the setting that the signed boot loader
#                                          and the EFI folder name must keep seeing
#   Contents/MacOS                         where an .app program keeps its program
#   AndroidManifest.xml                    the description inside a phone app
ALLOWED='s/origin=Debian//g; s/label=Debian-Security//g; s/GRUB_DISTRIBUTOR="Debian"//g; s#Contents/MacOS##g; s/AndroidManifest\.xml//g'
# Files that are exempt as a whole, because they name the words they take out
# of the boot menu (paths from DIR).
EXEMPT_FILES='./etc/grub.d/10_linux'
# Two files tell web sites what kind of computer this is, so that a download page offers the .exe first (the
# browser's User-Agent line, and the small add-on that answers the "client hints"). The name has to be written
# there, in exactly this form; anything else in those files is checked as everywhere.
FILE_UA='s/Windows NT 10\.0; Win64; x64//g'
FILE_HINT='s/\\"Windows\\"//g; s/"Windows"//g'

ROOT=
while [ $# -gt 0 ]; do
  case $1 in
    --root)
      [ $# -ge 2 ] || { echo "$PROG: --root needs a value" >&2; exit 2; }
      ROOT=$2; shift ;;
    -h|--help) sed -n '2,/^set -u/p' "$0" | sed -e '$d' -e 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "$PROG: unknown option: $1" >&2; exit 2 ;;
  esac
  shift
done
if [ -z "$ROOT" ]; then
  [ -n "${WORK:-}" ] || { echo "$PROG: give --root DIR (or set WORK to a build folder)" >&2; exit 2; }
  ROOT=$WORK/pkgroot
fi
[ -d "$ROOT" ] || { echo "$PROG: $ROOT is not a folder" >&2; exit 2; }

RX="(^|[^A-Za-z0-9_])($WORDS)([^A-Za-z0-9_]|\$)"
found=0
checked=0
cd "$ROOT" || exit 2
LIST=$(mktemp "${TMPDIR:-/tmp}/check-names.XXXXXX")
trap 'rm -f "$LIST"' EXIT INT TERM
find . -type f -print | LC_ALL=C sort > "$LIST"
while IFS= read -r f; do
  case " $EXEMPT_FILES " in *" $f "*) continue ;; esac
  grep -Iq . "$f" 2>/dev/null || continue          # empty or not text
  checked=$((checked + 1))
  allowed=$ALLOWED
  case $f in
    ./etc/chromium.d/personal-os-windows) allowed="$ALLOWED; $FILE_UA" ;;
    ./usr/share/chromium/extensions/personal-os-platform/*) allowed="$ALLOWED; $FILE_HINT" ;;
  esac
  hits=$(sed -E "$allowed" "$f" | grep -nE "$RX" | cut -c1-200 || true)
  # The search words of a menu entry (Keywords=) are what a person types to
  # find it, in small letters too.
  case $f in
    *.desktop)
      more=$(grep -inE '^Keywords(\[[^]]*\])?=.*(windows|android|linux|debian|ubuntu|macos|iphone|ipados)' "$f" | cut -c1-200 || true)
      if [ -n "$more" ]; then hits=$(printf '%s\n%s' "$hits" "$more" | sed '/^$/d'); fi ;;
  esac
  if [ -n "$hits" ]; then
    found=$((found + 1))
    printf '%s\n' "$hits" | sed "s|^|${f#./}:|"
  fi
done < "$LIST"
if [ "$found" -gt 0 ]; then
  echo "$PROG: the name of another system is written in $found file(s) (of $checked)" >&2
  exit 1
fi
echo "$PROG: no other system's name in $checked files"
exit 0
