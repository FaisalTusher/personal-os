#!/bin/sh
# Start a Personal OS image in QEMU with 4 GB of RAM (the project's memory
# target), so it can be tried without touching a real PC.
#
# Usage: sh image/run-vm.sh [options] IMAGE.iso
#   --ram MB            memory for the virtual PC (default 4096)
#   --no-secure-boot    UEFI without Secure Boot
#   --bios              old-style BIOS boot instead of UEFI
#   --dry-run           print the QEMU command and stop
#   -h, --help
#
# Needs: qemu-system-x86 and, for UEFI, the ovmf package.
# Status: the command line is checked by tests; the image has not been booted.

set -u

PROG=run-vm.sh
say() { printf '%s: %s\n' "$PROG" "$*" >&2; }

RAM=4096
SECURE=1
UEFI=1
DRY=0
ISO=

while [ $# -gt 0 ]; do
  case $1 in
    --ram)
      [ $# -ge 2 ] || { say "--ram needs a number"; exit 2; }
      RAM=$2; shift ;;
    --no-secure-boot) SECURE=0 ;;
    --bios)           UEFI=0 ;;
    --dry-run)        DRY=1 ;;
    -h|--help)        sed -n '2,/^$/p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    -*)               say "unknown option: $1"; exit 2 ;;
    *)                ISO=$1 ;;
  esac
  shift
done

case $RAM in
  ''|*[!0-9]*) say "--ram must be a whole number of megabytes"; exit 2 ;;
esac
[ -n "$ISO" ] || { say "give the image file"; exit 2; }
[ -f "$ISO" ] || { say "no such file: $ISO"; exit 2; }

quote() {
  _q=$(printf '%sx' "$1" | sed "s/'/'\\\\''/g")
  printf "'%s'" "${_q%x}"
}

ARGS=
add() {
  for a in "$@"; do ARGS="$ARGS $(quote "$a")"; done
}

OVMF_DIR=${PERSONAL_OS_OVMF_DIR:-/usr/share/OVMF}
VARS_COPY=

add -m "$RAM" -smp 2

if [ -w /dev/kvm ] 2>/dev/null || [ "$DRY" -eq 1 ]; then
  add -enable-kvm -cpu host
else
  say "no /dev/kvm: the virtual PC will be very slow"
  add -cpu max
fi

if [ "$UEFI" -eq 1 ]; then
  if [ "$SECURE" -eq 1 ]; then
    CODE=$OVMF_DIR/OVMF_CODE_4M.secboot.fd
    VARS=$OVMF_DIR/OVMF_VARS_4M.ms.fd
    add -machine q35,smm=on -global driver=cfi.pflash01,property=secure,value=on
  else
    CODE=$OVMF_DIR/OVMF_CODE_4M.fd
    VARS=$OVMF_DIR/OVMF_VARS_4M.fd
    add -machine q35
  fi
  if [ ! -f "$CODE" ] || [ ! -f "$VARS" ]; then
    say "UEFI firmware not found in $OVMF_DIR. Install it with: apt install ovmf"
    exit 3
  fi
  if [ "$DRY" -eq 1 ]; then
    VARS_COPY=/tmp/personal-os-vars.fd
  else
    VARS_COPY=$(mktemp /tmp/personal-os-vars.XXXXXX)
    cp "$VARS" "$VARS_COPY"
  fi
  code_q=$(printf '%sx' "$CODE" | sed 's/,/,,/g'); code_q=${code_q%x}
  add -drive "if=pflash,format=raw,unit=0,file=$code_q,readonly=on"
  add -drive "if=pflash,format=raw,unit=1,file=$VARS_COPY"
else
  add -machine q35
fi

add -device virtio-vga -device qemu-xhci -device usb-kbd -device usb-tablet
add -nic user,model=virtio-net-pci
# QEMU splits these values at commas; a comma in a name is written twice.
iso_q=$(printf '%sx' "$ISO" | sed 's/,/,,/g'); iso_q=${iso_q%x}
add -drive "file=$iso_q,media=cdrom,readonly=on" -boot order=d

if [ "$DRY" -eq 1 ]; then
  printf 'qemu-system-x86_64%s\n' "$ARGS"
  exit 0
fi

command -v qemu-system-x86_64 >/dev/null 2>&1 ||
  { say "qemu is not installed. Install it with: apt install qemu-system-x86"; exit 3; }

eval "qemu-system-x86_64 $ARGS"
rc=$?
[ -z "$VARS_COPY" ] || rm -f "$VARS_COPY"
exit "$rc"
