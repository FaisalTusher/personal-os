#!/bin/sh
# Tests for personal-os-usb-write (the program that puts a disk image on a USB stick, with the administrator's rights).
# Needs POSIX sh, python3 and standard tools (cmp, dd, truncate, sha256sum).
#
# Nothing here touches a real disk. The program is run with a made-up root folder (PERSONAL_OS_ROOT): a made-up /sys with
# a stick, an SD card, an internal disk and some that must be refused, a made-up /proc/self/mountinfo and /proc/swaps, and
# plain files for the sticks. What the real kernel does with the same calls (O_EXCL on a disk that is in use, the read
# back after the kernel's copy was dropped) is tried in the cloud boot test, with a USB stick that QEMU makes.
# shellcheck disable=SC2016  # single-quoted text below is program code on purpose
set -u

HERE=$(cd "$(dirname "$0")" && pwd)
PROG=$HERE/../bin/personal-os-usb-write
REPO=$HERE/../..
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
R=$T/root
B=$T/bin
mkdir -p "$B"
UMOUNT_LOG=$B/umount.log
export UMOUNT_LOG

PASS=0
FAIL=0
check() { # name expected actual
  if [ "$2" = "$3" ]; then
    PASS=$((PASS + 1))
  else
    FAIL=$((FAIL + 1))
    printf 'FAIL %s\n  expected: %s\n  actual:   %s\n' "$1" "$2" "$3"
  fi
}
check_has() { # name text regex
  if printf '%s\n' "$2" | grep -Eq -- "$3"; then
    PASS=$((PASS + 1))
  else
    FAIL=$((FAIL + 1))
    printf 'FAIL %s\n  wanted a match for: %s\n  in:\n%s\n' "$1" "$3" "$(printf '%s\n' "$2" | head -n 12 | sed 's/^/    /')"
  fi
}
check_lacks() { # name text regex
  if printf '%s\n' "$2" | grep -Eq -- "$3"; then
    FAIL=$((FAIL + 1))
    printf 'FAIL %s\n  did not want a match for: %s\n  in:\n%s\n' "$1" "$3" "$(printf '%s\n' "$2" | head -n 12 | sed 's/^/    /')"
  else
    PASS=$((PASS + 1))
  fi
}

# ---- the made-up computer ------------------------------------------------------------------------------------------
# mkdisk NAME KIND SECTORS [READ-ONLY] [VENDOR] [MODEL]: a disk in the made-up /sys. KIND is usb (behind a USB hub), pci
# (an internal disk) or sd (an SD card). The disk's device node is a plain file of the right size, empty and sparse.
USB_PATH=sys/devices/pci0000:00/0000:00:14.0/usb1/1-1/1-1:1.0/host6/target6:0:0/6:0:0:0/block
PCI_PATH=sys/devices/pci0000:00/0000:00:17.0/ata1/host0/target0:0:0/0:0:0:0/block
SD_PATH=sys/devices/pci0000:00/0000:00:1a.0/mmc_host/mmc0/mmc0:0001/block
mkdisk() {
  _n=$1; _kind=$2; _sectors=$3; _ro=${4:-0}; _vendor=${5-SanDisk }; _model=${6-Ultra           }
  case $_kind in
    usb) _d=$R/$USB_PATH/$_n ;;
    pci) _d=$R/$PCI_PATH/$_n ;;
    sd)  _d=$R/$SD_PATH/$_n ;;
  esac
  mkdir -p "$_d/device" "$R/sys/block" "$R/dev"
  printf '%s\n' "$_sectors" > "$_d/size"
  printf '%s\n' "$_ro" > "$_d/ro"
  printf '8:%s\n' "$((DISKS * 16))" > "$_d/dev"
  DISKS=$((DISKS + 1))
  if [ "$_kind" = sd ]; then
    printf 'SD\n' > "$_d/device/type"
    printf 'SC16G\n' > "$_d/device/name"
  else
    printf '%s\n' "$_vendor" > "$_d/device/vendor"
    printf '%s\n' "$_model" > "$_d/device/model"
  fi
  ln -s "$_d" "$R/sys/block/$_n"
  : > "$R/dev/$_n"
  if [ "$_sectors" -le 2000000 ]; then truncate -s "$((_sectors * 512))" "$R/dev/$_n"; fi
}
# mkpart DISK PART MINOR: a partition of a disk
mkpart() {
  _d=$(readlink "$R/sys/block/$1")
  mkdir -p "$_d/$2"
  : > "$_d/$2/partition"
  printf '8:%s\n' "$3" > "$_d/$2/dev"
}
DISKS=0
world() {
  rm -rf "$R"
  mkdir -p "$R/proc/self" "$R/sys/block" "$R/dev"
  : > "$R/proc/self/mountinfo"
  printf 'Filename\t\t\t\tType\t\tSize\t\tUsed\t\tPriority\n' > "$R/proc/swaps"
  DISKS=0
  mkdisk sda pci 300000 0 'ATA     ' 'Samsung SSD 860'
  mkdisk sdb usb 250000 0 'SanDisk ' 'Ultra           '       # 128 MB: the stick that is used
  mkpart sdb sdb1 17
  mkdisk mmcblk0 sd 250000
  : > "$UMOUNT_LOG"
}
# a made-up umount: it writes down how it was asked, and lets go (or not)
cat > "$B/umount" <<'MADEUP'
#!/bin/sh
printf '%s\n' "$*" >> "${UMOUNT_LOG:?}"
[ -z "${UMOUNT_FAILS:-}" ] || { echo "umount: $2: target is busy." >&2; exit 32; }
[ -z "${UMOUNT_STOPS:-}" ] || kill -TERM "$PPID"
exit 0
MADEUP
chmod +x "$B/umount"

# the image: 5 MiB of "A" with an MBR signature; one that has none; one with only the GPT mark; one that is too small
IMG=$T/personal-os.iso
head -c 5242880 /dev/zero | tr '\0' 'A' > "$IMG"
printf '\125\252' | dd of="$IMG" bs=1 seek=510 conv=notrunc 2>/dev/null
NOBOOT=$T/setup-disc.iso
head -c 5242880 /dev/zero | tr '\0' 'B' > "$NOBOOT"
GPTONLY=$T/gpt.img
head -c 5242880 /dev/zero | tr '\0' 'C' > "$GPTONLY"
printf 'EFI PART' | dd of="$GPTONLY" bs=1 seek=512 conv=notrunc 2>/dev/null
SMALL=$T/small.img
head -c 4096 /dev/zero | tr '\0' 'D' > "$SMALL"
printf '\125\252' | dd of="$SMALL" bs=1 seek=510 conv=notrunc 2>/dev/null
BIG=$T/big.img
head -c 150000000 /dev/zero | tr '\0' 'E' > "$BIG"
printf '\125\252' | dd of="$BIG" bs=1 seek=510 conv=notrunc 2>/dev/null
MID=$T/mid.img
head -c 100000000 /dev/zero | tr '\0' 'M' > "$MID"
printf '\125\252' | dd of="$MID" bs=1 seek=510 conv=notrunc 2>/dev/null
IMGSIZE=5242880
STICK_BYTES=128000000

# run the program as "root" in the made-up computer; prints what it said (both outputs) and "|STATUS"
# (the image is the standard input: another one is named in IMAGE, other settings in EXTRA, both set inside $( ) only)
run() { # ARGS...
  # shellcheck disable=SC2086  # EXTRA is a list of NAME=VALUE words without spaces
  ( env PATH="$B:$PATH" PERSONAL_OS_ROOT="$R" PERSONAL_OS_TEST_UID="${AS_UID:-0}" ${EXTRA:-} "$PROG" "$@" < "${IMAGE:-$IMG}" 2>&1 )
  printf '|%s' "$?"
}
status() { printf '%s' "${1##*|}"; }
body() { printf '%s' "${1%|*}"; }
sum() { sha256sum "$1" | cut -d' ' -f1; }
junk() { # FILE: put junk on the places that the program wipes, and just behind the image
  for _at in 0 1048576 5242880 126951424; do
    head -c 1048576 /dev/zero | tr '\0' 'J' | dd of="$1" bs=1048576 seek=$((_at / 1048576)) conv=notrunc 2>/dev/null
  done
}

# ---- the program itself ---------------------------------------------------------------------------------------------
check is-python-in-isolated-mode "#!/usr/bin/python3 -I" "$(head -n 1 "$PROG")"
check is-executable yes "$([ -x "$PROG" ] && echo yes || echo no)"
out=$("$PROG" --help 2>&1); check help-exit 0 "$?"
check_has help-says-usage "$out" 'Usage: personal-os-usb-write --list'
out=$("$PROG" 2>&1); check no-arguments-exit 2 "$?"
check_has no-arguments-says-usage "$out" '^usage: personal-os-usb-write'
out=$("$PROG" write 2>&1); check write-without-device-exit 2 "$?"
out=$("$PROG" write /dev/sdb 2>&1); check write-without-size-exit 2 "$?"
out=$("$PROG" write /dev/sdb 12x 2>&1); check write-size-not-a-number-exit 2 "$?"
out=$("$PROG" --nonsense 2>&1); check unknown-option-exit 2 "$?"

# ---- what is plugged in ---------------------------------------------------------------------------------------------
world
out=$(PATH=$B:$PATH PERSONAL_OS_ROOT=$R "$PROG" --list 2>&1); check list-exit 0 "$?"
printf 'ok\t/dev/mmcblk0\t128000000\tSD card SC16G\nok\t/dev/sdb\t128000000\tSanDisk Ultra\n' > "$T/want"
check list-a-stick-and-a-card "$(cat "$T/want")" "$out"
check_lacks list-does-not-mention-the-internal-disk "$out" '/dev/sda'
check_lacks list-does-not-mention-partitions "$out" 'sdb1'

# what makes a stick refused, each with its reason
world; mkdisk sdc usb $((600 * 1000 * 1000 * 1000 / 512)) 0 'WD      ' 'Elements        '
out=$(PATH=$B:$PATH PERSONAL_OS_ROOT=$R "$PROG" --list 2>&1)
check_has list-too-big "$out" '^no	/dev/sdc	[0-9]+	WD Elements	it is bigger than 512 GiB'
world; mkdisk sdc usb 250000 1
out=$(PATH=$B:$PATH PERSONAL_OS_ROOT=$R "$PROG" --list 2>&1)
check_has list-write-protected "$out" '^no	/dev/sdc	128000000	SanDisk Ultra	it is write-protected'
world; mkdisk sdc usb 0
out=$(PATH=$B:$PATH PERSONAL_OS_ROOT=$R "$PROG" --list 2>&1)
check_has list-empty-reader "$out" '^no	/dev/sdc	0	SanDisk Ultra	there is nothing in it'
world; mkdisk sdc usb 20000
out=$(PATH=$B:$PATH PERSONAL_OS_ROOT=$R "$PROG" --list 2>&1)
check_has list-too-small "$out" '^no	/dev/sdc	10240000	SanDisk Ultra	it is too small \(10\.2 MB\)'
world; printf '36 35 8:17 / /mnt/data rw,relatime shared:1 - ext4 /dev/sdb1 rw\n' > "$R/proc/self/mountinfo"
out=$(PATH=$B:$PATH PERSONAL_OS_ROOT=$R "$PROG" --list 2>&1)
check_has list-mounted-elsewhere "$out" '^no	/dev/sdb	128000000	SanDisk Ultra	it is in use \(its files are at /mnt/data\)'
world; printf '36 35 0:45 / /srv/pool rw,relatime shared:1 - btrfs /dev/sdb1 rw\n' > "$R/proc/self/mountinfo"
out=$(PATH=$B:$PATH PERSONAL_OS_ROOT=$R "$PROG" --list 2>&1)
check_has list-mounted-by-source-name-only "$out" '^no	/dev/sdb	.*it is in use \(its files are at /srv/pool\)'
world; printf '36 35 8:17 / /run/media/ann/STICK rw,relatime shared:1 - vfat /dev/sdb1 rw\n' > "$R/proc/self/mountinfo"
out=$(PATH=$B:$PATH PERSONAL_OS_ROOT=$R "$PROG" --list 2>&1)
check_has list-file-manager-mount-is-let-go "$out" '^ok	/dev/sdb	128000000	SanDisk Ultra$'
world; mkpart sdb sdb2 18
printf 'Filename\t\t\t\tType\t\tSize\t\tUsed\t\tPriority\n/dev/sdb2                               partition\t1000\t0\t-2\n' > "$R/proc/swaps"
out=$(PATH=$B:$PATH PERSONAL_OS_ROOT=$R "$PROG" --list 2>&1)
check_has list-swap "$out" '^no	/dev/sdb	.*it is used as swap space'
world; mkdir -p "$(readlink "$R/sys/block/sdb")/sdb1/holders/dm-0"
out=$(PATH=$B:$PATH PERSONAL_OS_ROOT=$R "$PROG" --list 2>&1)
check_has list-held-by-another-layer "$out" '^no	/dev/sdb	.*another disk layer is using it \(dm-0\)'
world; mkdisk sdc usb 250000 0 "$(printf 'Ev\tl\033[31m')" "$(printf 'Name\r\n')"
out=$(PATH=$B:$PATH PERSONAL_OS_ROOT=$R "$PROG" --list 2>&1)
check_has list-names-are-plain-text "$out" '^ok	/dev/sdc	128000000	Ev l \[31m Name$'
world; mkdisk sdc usb 250000 0 '' ''
out=$(PATH=$B:$PATH PERSONAL_OS_ROOT=$R "$PROG" --list 2>&1)
check_has list-nameless-stick "$out" '^ok	/dev/sdc	128000000	USB stick$'
world; rm -rf "$R/sys"
out=$(PATH=$B:$PATH PERSONAL_OS_ROOT=$R "$PROG" --list 2>&1); check list-without-sys-exit 0 "$?"
check list-without-sys-says-nothing "" "$out"
# a made-up folder that has "usb" in its name does not make an internal disk a stick
USBT=$T/usb-folder-of-tests; mkdir -p "$USBT"
OLDR=$R; R=$USBT/root; world
out=$(PATH=$B:$PATH PERSONAL_OS_ROOT=$R "$PROG" --list 2>&1)
check_lacks list-folder-name-does-not-count "$out" '/dev/sda'
R=$OLDR

# ---- the image ------------------------------------------------------------------------------------------------------
out=$("$PROG" --check-image < "$IMG" 2>&1); check check-image-ok-exit 0 "$?"
check check-image-ok-says-the-size "$IMGSIZE" "$out"
out=$("$PROG" --check-image < "$GPTONLY" 2>&1); check check-image-gpt-only-exit 0 "$?"
check check-image-gpt-only-says-the-size "$IMGSIZE" "$out"
out=$("$PROG" --check-image < "$NOBOOT" 2>&1; printf '|%s' "$?")
check check-image-no-boot-sector-exit 1 "${out##*|}"
check_has check-image-no-boot-sector-says "$out" 'does not start a computer from a stick when it is copied like this'
out=$("$PROG" --check-image < "$SMALL" 2>&1; printf '|%s' "$?")
check check-image-too-small-exit 1 "${out##*|}"
check_has check-image-too-small-says "$out" 'too small to be a disk image'
out=$(cat "$IMG" | "$PROG" --check-image 2>&1; printf '|%s' "$?")
check check-image-from-a-pipe-exit 1 "${out##*|}"
check_has check-image-from-a-pipe-says "$out" 'has to be a file'
out=$("$PROG" --check-image < /dev/null 2>&1; printf '|%s' "$?")
check check-image-device-file-exit 1 "${out##*|}"
out=$("$PROG" --check-image <&- 2>&1; printf '|%s' "$?")
check check-image-no-input-exit 1 "${out##*|}"

# ---- refusals: nothing is written -----------------------------------------------------------------------------------
world; junk "$R/dev/sdb"
before=$(sum "$R/dev/sdb"); internal=$(sum "$R/dev/sda"); card=$(sum "$R/dev/mmcblk0")
out=$(AS_UID=1000; run write /dev/sdb $STICK_BYTES); check not-root-exit 6 "$(status "$out")"
check_has not-root-says "$(body "$out")" "started with the administrator's password"
check not-root-wrote-nothing "$before" "$(sum "$R/dev/sdb")"
# pkexec cleans the environment, and when it is set the made-up folder is not looked at at all
out=$(PKEXEC_UID=1000 PERSONAL_OS_ROOT=$R PERSONAL_OS_TEST_UID=0 "$PROG" write /dev/sdzz 1000000 < "$IMG" 2>&1; printf '|%s' "$?")
case ${out##*|} in 1|6) _ok=yes ;; *) _ok=no ;; esac
check made-up-folder-ignored-under-pkexec yes "$_ok"
check made-up-folder-ignored-wrote-nothing "$before" "$(sum "$R/dev/sdb")"
out=$(PKEXEC_UID=1000 PERSONAL_OS_ROOT=$R "$PROG" --list 2>&1)
check_lacks made-up-folder-ignored-for-the-list-too "$out" 'SanDisk Ultra'

for dev in /dev/sda /dev/sdb1 /dev/nvme0n1 /dev/loop0 sdb /etc/passwd /dev/../etc/passwd '/dev/sdb ' '/dev/sd' '/dev/sdbbb' '/dev/mmcblk0p1' '/dev/disk/by-id/usb-x' '/dev/sdb/../sda'; do
  out=$(run write "$dev" $STICK_BYTES)
  check "refuses-name-[$dev]-exit" 1 "$(status "$out")"
done
check_has refuses-name-says "$(run write /dev/sdb1 $STICK_BYTES)" 'is not the name of a whole USB stick or SD card'
out=$(run write /dev/sda 976773168); check refuses-internal-disk-exit 1 "$(status "$out")"
out=$(run write /dev/sdz $STICK_BYTES); check refuses-no-such-disk-exit 1 "$(status "$out")"
check refuses-nothing-touched "$before" "$(sum "$R/dev/sdb")"
check refuses-internal-disk-untouched "$internal" "$(sum "$R/dev/sda")"

out=$(run write /dev/sdb 999); check refuses-other-size-exit 1 "$(status "$out")"
check_has refuses-other-size-says "$(body "$out")" 'is not the stick that was chosen'
out=$(run write /dev/sdb 128000001); check refuses-size-off-by-one-exit 1 "$(status "$out")"
out=$(IMAGE=$NOBOOT; run write /dev/sdb $STICK_BYTES); check refuses-image-without-boot-sector-exit 1 "$(status "$out")"
out=$(IMAGE=$SMALL; run write /dev/sdb $STICK_BYTES); check refuses-small-image-exit 1 "$(status "$out")"
out=$(IMAGE=$BIG; run write /dev/sdb $STICK_BYTES); check refuses-image-bigger-than-the-stick-exit 1 "$(status "$out")"
check_has refuses-image-bigger-than-the-stick-says "$(body "$out")" 'does not fit on the stick'
out=$(cat "$IMG" | ( PATH=$B:$PATH PERSONAL_OS_ROOT=$R PERSONAL_OS_TEST_UID=0 "$PROG" write /dev/sdb $STICK_BYTES 2>&1; printf '|%s' "$?" ))
check refuses-image-from-a-pipe-exit 1 "$(status "$out")"
check refuses-images-wrote-nothing "$before" "$(sum "$R/dev/sdb")"
# the image is kept on the stick itself
_dev=$(python3 -c 'import os, sys; d = os.stat(sys.argv[1]).st_dev; print("%d:%d" % (os.major(d), os.minor(d)))' "$IMG")
printf '%s\n' "$_dev" > "$R/$USB_PATH/sdb/sdb1/dev"
out=$(run write /dev/sdb $STICK_BYTES); check refuses-image-kept-on-the-stick-exit 1 "$(status "$out")"
check_has refuses-image-kept-on-the-stick-says "$(body "$out")" 'kept on that stick'
check refuses-image-kept-on-the-stick-wrote-nothing "$before" "$(sum "$R/dev/sdb")"

world; junk "$R/dev/sdb"; before=$(sum "$R/dev/sdb")
printf '36 35 8:17 / /mnt/data rw,relatime shared:1 - ext4 /dev/sdb1 rw\n' > "$R/proc/self/mountinfo"
out=$(run write /dev/sdb $STICK_BYTES); check refuses-mounted-elsewhere-exit 1 "$(status "$out")"
check_has refuses-mounted-elsewhere-says "$(body "$out")" 'it is in use \(its files are at /mnt/data\)'
check refuses-mounted-elsewhere-no-umount "" "$(cat "$UMOUNT_LOG")"
world; junk "$R/dev/sdb"
printf '36 35 8:1 / /run/live/medium ro,relatime shared:1 - iso9660 /dev/sdb rw\n' > "$R/proc/self/mountinfo"
out=$(run write /dev/sdb $STICK_BYTES); check refuses-the-live-medium-exit 1 "$(status "$out")"
check_has refuses-the-live-medium-says "$(body "$out")" '/run/live/medium'
world; junk "$R/dev/sdb"
printf '36 35 8:17 / /run/media/ann/STICK rw - vfat /dev/sdb1 rw\n37 35 8:18 / /boot rw - ext4 /dev/sdb2 rw\n' > "$R/proc/self/mountinfo"
mkpart sdb sdb2 18
out=$(run write /dev/sdb $STICK_BYTES); check refuses-one-partition-is-the-system-exit 1 "$(status "$out")"
check refuses-one-partition-is-the-system-let-go-nothing "" "$(cat "$UMOUNT_LOG")"
world; junk "$R/dev/sdb"; mkpart sdb sdb2 18
printf 'Filename\t\t\t\tType\t\tSize\t\tUsed\t\tPriority\n/dev/sdb2                               partition\t1000\t0\t-2\n' > "$R/proc/swaps"
out=$(run write /dev/sdb $STICK_BYTES); check refuses-swap-exit 1 "$(status "$out")"
world; junk "$R/dev/sdb"; mkdir -p "$(readlink "$R/sys/block/sdb")/holders/dm-3"
out=$(run write /dev/sdb $STICK_BYTES); check refuses-held-exit 1 "$(status "$out")"
world; junk "$R/dev/sdb"; printf '1\n' > "$R/$USB_PATH/sdb/ro"
out=$(run write /dev/sdb $STICK_BYTES); check refuses-write-protected-exit 1 "$(status "$out")"
world; junk "$R/dev/sdb"; rm -rf "$R/proc/self/mountinfo"
out=$(run write /dev/sdb $STICK_BYTES); check refuses-unreadable-mounts-exit 1 "$(status "$out")"
world; junk "$R/dev/sdb"; truncate -s 1000000 "$R/dev/sdb"
out=$(run write /dev/sdb $STICK_BYTES); check refuses-stick-that-changed-its-size-exit 1 "$(status "$out")"
check_has refuses-stick-that-changed-its-size-says "$(body "$out")" 'changed its size'
world; rm -f "$R/dev/sdb"
out=$(run write /dev/sdb $STICK_BYTES); check refuses-no-device-node-exit 1 "$(status "$out")"

# ---- the writing ----------------------------------------------------------------------------------------------------
world; junk "$R/dev/sdb"; card=$(sum "$R/dev/mmcblk0"); internal=$(sum "$R/dev/sda")
out=$(run write /dev/sdb $STICK_BYTES); check write-exit 0 "$(status "$out")"
check write-says-the-steps "STEP prepare
STEP write
STEP check
DONE" "$(body "$out" | grep -E '^(STEP|DONE)')"
check_has write-progress-starts "$(body "$out")" '^PROGRESS write 0 5242880$'
check_has write-progress-ends "$(body "$out")" '^PROGRESS write 5242880 5242880$'
check_has write-check-starts "$(body "$out")" '^PROGRESS check 0 5242880$'
check_has write-check-ends "$(body "$out")" '^PROGRESS check 5242880 5242880$'
check write-the-image-is-there 0 "$(cmp -n $IMGSIZE "$IMG" "$R/dev/sdb" >/dev/null 2>&1; echo $?)"
check write-the-image-has-the-boot-sector "55aa" "$(dd if="$R/dev/sdb" bs=1 skip=510 count=2 2>/dev/null | od -An -tx1 | tr -d ' \n')"
check write-the-stick-keeps-its-size $STICK_BYTES "$(wc -c < "$R/dev/sdb" | tr -d ' ')"
check write-wipes-the-last-megabyte 0 "$(tail -c 1048576 "$R/dev/sdb" | cmp -n 1048576 -s - /dev/zero; echo $?)"
check write-the-card-is-untouched "$card" "$(sum "$R/dev/mmcblk0")"
check write-the-internal-disk-is-untouched "$internal" "$(sum "$R/dev/sda")"
check write-no-umount-needed "" "$(cat "$UMOUNT_LOG")"
# what lies between the image and the last megabyte is not touched (it would take minutes on a real stick)
check write-leaves-the-middle-alone "JJJJ" "$(dd if="$R/dev/sdb" bs=1 skip=5242880 count=4 2>/dev/null)"
# a second run on the same stick gives the same result
world; junk "$R/dev/sdb"
out=$(run write /dev/sdb $STICK_BYTES); first=$(sum "$R/dev/sdb")
out=$(run write /dev/sdb $STICK_BYTES); check write-twice-exit 0 "$(status "$out")"
check write-twice-same-stick "$first" "$(sum "$R/dev/sdb")"
# a card
world; junk "$R/dev/mmcblk0"
out=$(run write /dev/mmcblk0 $STICK_BYTES); check write-card-exit 0 "$(status "$out")"
check write-card-the-image-is-there 0 "$(cmp -n $IMGSIZE "$IMG" "$R/dev/mmcblk0" >/dev/null 2>&1; echo $?)"
# an image with only the GPT mark
world
out=$(IMAGE=$GPTONLY; run write /dev/sdb $STICK_BYTES); check write-gpt-image-exit 0 "$(status "$out")"
check write-gpt-image-is-there 0 "$(cmp -n $IMGSIZE "$GPTONLY" "$R/dev/sdb" >/dev/null 2>&1; echo $?)"
# an image whose size is not a multiple of 512 or of the piece size
ODD=$T/odd.img
head -c 4194304 /dev/zero | tr '\0' 'F' > "$ODD"; head -c 1234567 /dev/zero | tr '\0' 'G' >> "$ODD"
printf '\125\252' | dd of="$ODD" bs=1 seek=510 conv=notrunc 2>/dev/null
world; out=$(IMAGE=$ODD; run write /dev/sdb $STICK_BYTES); check write-odd-size-exit 0 "$(status "$out")"
check write-odd-size-the-image-is-there 0 "$(cmp -n "$(wc -c < "$ODD")" "$ODD" "$R/dev/sdb" >/dev/null 2>&1; echo $?)"
check_has write-odd-size-progress-ends "$(body "$out")" '^PROGRESS check 5428871 5428871$'

# what a file manager mounted is let go first, with the path as it is (the kernel writes a space as \040)
world; junk "$R/dev/sdb"
printf '36 35 8:17 / /run/media/ann/MY\\040STICK rw,relatime shared:1 - vfat /dev/sdb1 rw\n' > "$R/proc/self/mountinfo"
out=$(run write /dev/sdb $STICK_BYTES); check write-lets-go-exit 0 "$(status "$out")"
check write-lets-go-the-mount "-- /run/media/ann/MY STICK" "$(cat "$UMOUNT_LOG")"
check write-lets-go-then-writes 0 "$(cmp -n $IMGSIZE "$IMG" "$R/dev/sdb" >/dev/null 2>&1; echo $?)"
world; junk "$R/dev/sdb"; before=$(sum "$R/dev/sdb")
printf '36 35 8:17 / /media/ann/STICK rw - vfat /dev/sdb1 rw\n' > "$R/proc/self/mountinfo"
out=$(EXTRA=UMOUNT_FAILS=1; run write /dev/sdb $STICK_BYTES); check write-cannot-let-go-exit 1 "$(status "$out")"
check_has write-cannot-let-go-says "$(body "$out")" 'could not be let go \(/media/ann/STICK is open somewhere\)'
check write-cannot-let-go-wrote-nothing "$before" "$(sum "$R/dev/sdb")"

# a stick that changes what is written is found out
world; junk "$R/dev/sdb"
out=$(EXTRA=PERSONAL_OS_USB_TEST=corrupt; run write /dev/sdb $STICK_BYTES); check write-faulty-stick-exit 3 "$(status "$out")"
check_has write-faulty-stick-says "$(body "$out")" 'does not hold what was written'
check_lacks write-faulty-stick-is-not-done "$(body "$out")" '^DONE$'
# a write that fails
world; junk "$R/dev/sdb"
out=$(EXTRA=PERSONAL_OS_USB_TEST=fail; run write /dev/sdb $STICK_BYTES); check write-error-exit 5 "$(status "$out")"
check_has write-error-says "$(body "$out")" 'writing to the stick failed: .*(may be faulty|taken out)'
check_lacks write-error-is-not-done "$(body "$out")" '^DONE$'
# the two made-up failures are only for the made-up folder
out=$(PERSONAL_OS_USB_TEST=corrupt PKEXEC_UID=1000 PERSONAL_OS_ROOT=$R PERSONAL_OS_TEST_UID=0 "$PROG" write /dev/sdzz 1000000 < "$IMG" 2>&1; printf '|%s' "$?")
case ${out##*|} in 1|6) _ok=yes ;; *) _ok=no ;; esac
check test-failures-ignored-under-pkexec yes "$_ok"

# the window goes away: nothing is read from the pipe any more
world; junk "$R/dev/sdb"; before=$(sum "$R/dev/sdb")
( PATH=$B:$PATH PERSONAL_OS_ROOT=$R PERSONAL_OS_TEST_UID=0 "$PROG" write /dev/sdb $STICK_BYTES < "$IMG" 2> "$T/err" >&- ; echo $? > "$T/rc" )
check stopped-before-anything-exit 4 "$(cat "$T/rc")"
check_has stopped-before-anything-says "$(cat "$T/err")" 'nothing was written'
check stopped-before-anything-wrote-nothing "$before" "$(sum "$R/dev/sdb")"
# the reader of the output goes away after two lines (the status of the program is asked through a file)
world; junk "$R/dev/sdb"
( ( env PATH="$B:$PATH" PERSONAL_OS_ROOT="$R" PERSONAL_OS_TEST_UID=0 "$PROG" write /dev/sdb $STICK_BYTES < "$MID" 2> "$T/err"; echo $? > "$T/rc" ) | head -n 2 > "$T/lines" )
check stopped-while-writing-exit 4 "$(cat "$T/rc")"
check_has stopped-while-writing-says "$(cat "$T/err")" 'stopped \(the window that started this was closed\)'
check stopped-while-writing-lines "STEP prepare
STEP write" "$(cat "$T/lines")"

# a signal stops it as well (here the made-up umount sends it, while the program waits for it to let go of the stick)
world; junk "$R/dev/sdb"; before=$(sum "$R/dev/sdb")
printf '36 35 8:17 / /run/media/ann/STICK rw - vfat /dev/sdb1 rw\n' > "$R/proc/self/mountinfo"
out=$(EXTRA=UMOUNT_STOPS=1; run write /dev/sdb $STICK_BYTES)
check stopped-by-a-signal-exit 4 "$(status "$out")"
check_has stopped-by-a-signal-says "$(body "$out")" 'stopped \(it was told to stop\): nothing was written'
check stopped-by-a-signal-wrote-nothing "$before" "$(sum "$R/dev/sdb")"

# ---- text and rights ------------------------------------------------------------------------------------------------
check no-other-system-names-in-the-program 0 "$(grep -Ec '(^|[^A-Za-z0-9_])(Debian|Ubuntu|Linux|GNU|Windows|Android|macOS|MacOS|iOS|iPadOS|iPhone|Fedora|openSUSE|FreeBSD|OpenBSD|NetBSD|ChromeOS|CentOS|LineageOS|Mac OS|OS X|Red Hat|Chrome OS)([^A-Za-z0-9_]|$)' "$PROG")"
world
all=""
for case_args in "--list" "--help"; do all="$all$(PATH=$B:$PATH PERSONAL_OS_ROOT=$R "$PROG" $case_args 2>&1)"; done
check no-other-system-names-in-what-it-says 0 "$(printf '%s' "$all" | grep -Ec '(Debian|Ubuntu|Linux|GNU|Windows|Android|macOS|iOS|Fedora|Chrome OS)')"
check the-program-opens-no-file-that-somebody-named 0 "$(grep -c 'open(sys.argv\|os.open(argv\|open(argv' "$PROG")"

# ---- the polkit action and the staging ------------------------------------------------------------------------------
POLICY=$REPO/desktop/data/org.personal-os.policy
check polkit-action-for-the-writer 1 "$(grep -c 'org.freedesktop.policykit.exec.path">/usr/local/bin/personal-os-usb-write<' "$POLICY")"
_block=$(sed -n '/<action id="org.personal-os.usb-write">/,/<\/action>/p' "$POLICY")
check polkit-action-asks-the-administrator "3" "$(printf '%s\n' "$_block" | grep -c '>auth_admin<')"
check polkit-action-never-says-yes 0 "$(printf '%s\n' "$_block" | grep -c '>yes<')"
check_has polkit-action-says-what-it-erases "$_block" '<message>.*erase'

printf 'usb tests: %s passed, %s failed\n' "$PASS" "$FAIL"
[ "$FAIL" -eq 0 ]
