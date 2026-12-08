#!/bin/sh
# Check a finished Personal OS image: checksum, signature, boot files, and a
# full security audit of the file system inside it.
#
# Usage: sh image/verify-iso.sh [--keep] IMAGE.iso
#   --keep   leave the unpacked file system in a temporary folder for a look
#
# Needs xorriso and unsquashfs (squashfs-tools). Run it as root, so that the
# file system is unpacked with its real owners and permissions; without root
# the permission checks (SUID files, root-only files) are unreliable.
#
# Exit status: 0 every check passed, 1 at least one FAIL, 2 usage error.

set -u

HERE=$(cd "$(dirname "$0")" && pwd)
AUDIT=${PERSONAL_OS_AUDIT:-$HERE/../security/personal-os-audit}

KEEP=0
ISO=
while [ $# -gt 0 ]; do
  case $1 in
    --keep)    KEEP=1 ;;
    -h|--help) sed -n '2,/^$/p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    -*)        echo "verify-iso.sh: unknown option: $1" >&2; exit 2 ;;
    *)         ISO=$1 ;;
  esac
  shift
done
[ -n "$ISO" ] || { echo "usage: verify-iso.sh [--keep] IMAGE.iso" >&2; exit 2; }
[ -f "$ISO" ] || { echo "verify-iso.sh: no such file: $ISO" >&2; exit 2; }

for c in xorriso unsquashfs; do
  command -v "$c" >/dev/null 2>&1 ||
    { echo "verify-iso.sh: $c is not installed (apt install xorriso squashfs-tools)" >&2; exit 2; }
done

T=$(mktemp -d)
if [ "$KEEP" -eq 1 ]; then
  echo "unpacked files stay in $T"
else
  trap 'rm -rf "$T"' EXIT
fi

FAILS=0
note() { printf '%-5s %-12s %s\n' "$1" "$2" "$3"; }
bad()  { note FAIL "$1" "$2"; FAILS=$((FAILS + 1)); }

DIR=$(dirname "$ISO")
BASE=$(basename "$ISO")

# 1. checksum
if [ -f "$DIR/SHA256SUMS" ]; then
  if (cd "$DIR" && grep -F "  $BASE" SHA256SUMS | sha256sum -c - >/dev/null 2>&1); then
    note PASS CHECKSUM "matches SHA256SUMS"
  else
    bad CHECKSUM "does not match SHA256SUMS (or the image is not listed in it)"
  fi
else
  note WARN CHECKSUM "no SHA256SUMS next to the image"
fi

# 2. signature
if [ -f "$DIR/SHA256SUMS.asc" ]; then
  if command -v gpg >/dev/null 2>&1 &&
     gpg --verify "$DIR/SHA256SUMS.asc" "$DIR/SHA256SUMS" >/dev/null 2>&1; then
    note PASS SIGNATURE "SHA256SUMS is signed by a key in your keyring"
  else
    bad SIGNATURE "SHA256SUMS.asc does not verify with the keys in your keyring"
  fi
else
  note WARN SIGNATURE "the image is not signed"
fi

# 3. boot files for UEFI Secure Boot
for f in /EFI/boot/bootx64.efi /EFI/boot/grubx64.efi; do
  if xorriso -osirrox on -indev "$ISO" -extract "$f" "$T/$(basename "$f")" >/dev/null 2>&1 &&
     [ -s "$T/$(basename "$f")" ]; then
    note PASS BOOTFILES "$f is on the image"
  else
    bad BOOTFILES "$f is missing from the image"
  fi
done
if command -v sbverify >/dev/null 2>&1 && [ -s "$T/bootx64.efi" ]; then
  if sbverify --list "$T/bootx64.efi" 2>/dev/null | grep -qi 'signature'; then
    note PASS BOOTSIGNED "bootx64.efi carries a signature"
  else
    bad BOOTSIGNED "bootx64.efi has no signature, so Secure Boot would refuse it"
  fi
else
  note SKIP BOOTSIGNED "sbverify is not installed (apt install sbsigntool)"
fi

# 4. unpack the file system
if ! xorriso -osirrox on -indev "$ISO" -extract /live/filesystem.squashfs "$T/fs.squashfs" >/dev/null 2>&1 ||
   [ ! -s "$T/fs.squashfs" ]; then
  bad FILESYSTEM "/live/filesystem.squashfs is missing from the image"
  echo "$FAILS check(s) failed"
  exit 1
fi
[ "$(id -u)" -eq 0 ] || note WARN FILESYSTEM "not running as root: permission checks are unreliable"
if ! unsquashfs -no-progress -d "$T/root" "$T/fs.squashfs" >/dev/null 2>"$T/unsquashfs.err"; then
  # Without root, unsquashfs cannot create device files; that alone is not fatal.
  if [ ! -d "$T/root/etc" ]; then
    bad FILESYSTEM "could not unpack the file system"
    echo "$FAILS check(s) failed"
    exit 1
  fi
fi

iso_bytes=$(wc -c < "$ISO")
sq_bytes=$(wc -c < "$T/fs.squashfs")
note INFO SIZE "image $((iso_bytes / 1048576)) MB, compressed file system $((sq_bytes / 1048576)) MB"

# 5. security audit of what is inside
echo
sh "$AUDIT" --profile image --root "$T/root"
rc=$?
[ "$rc" -eq 0 ] || FAILS=$((FAILS + 1))

echo
if [ "$FAILS" -eq 0 ]; then
  echo "verify-iso: all checks passed"
  exit 0
fi
echo "verify-iso: $FAILS check group(s) failed"
exit 1
