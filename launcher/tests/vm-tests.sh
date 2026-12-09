#!/bin/sh
# Tests for personal-os-vm (the virtual PC program). Needs POSIX sh, python3 and
# standard tools. No real QEMU, TPM or disk image is used: the programs it calls
# are made-up ones that write down how they were asked, make the files the real
# ones make, and answer the control socket the way QEMU does. What the real
# QEMU does with the same command line is tried in the cloud test.
# shellcheck disable=SC2016  # single-quoted text below is program code on purpose
set -u

HERE=$(cd "$(dirname "$0")" && pwd)
VM=$HERE/../bin/personal-os-vm
T=$(mktemp -d)
cleanup() {
  # the made-up programs that may still be running all have this folder in their command line
  pkill -f "$T" >/dev/null 2>&1
  rm -rf "$T"
}
trap cleanup EXIT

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
check_has() { # name text pattern
  if printf '%s\n' "$2" | grep -Eq -- "$3"; then
    PASS=$((PASS + 1))
  else
    FAIL=$((FAIL + 1))
    printf 'FAIL %s\n  wanted: %s\n  in: %s\n' "$1" "$3" "$2"
  fi
}
check_not() { # name text pattern
  if printf '%s\n' "$2" | grep -Eq -- "$3"; then
    FAIL=$((FAIL + 1))
    printf 'FAIL %s\n  not wanted: %s\n  in: %s\n' "$1" "$3" "$2"
  else
    PASS=$((PASS + 1))
  fi
}

# ---- the made-up computer ----------------------------------------------------------
LOG=$T/log
BINS=$T/bin
mkdir -p "$LOG" "$BINS" "$T/home" "$T/data" "$T/run" "$T/ovmf" "$T/root/var/lib/personal-os/modules"
chmod 700 "$T/run"
VM_TEST_LOG=$LOG
export VM_TEST_LOG
for f in OVMF_CODE_4M.secboot.fd OVMF_CODE_4M.fd; do printf 'code %s\n' "$f" > "$T/ovmf/$f"; done
printf 'variables with the Microsoft keys\n' > "$T/ovmf/OVMF_VARS_4M.ms.fd"
printf 'variables without keys\n' > "$T/ovmf/OVMF_VARS_4M.fd"
: > "$T/kvm"
printf 'MemTotal:    16000000 kB\nMemAvailable: 12000000 kB\n' > "$T/meminfo"
printf 'MemTotal:    16000000 kB\nMemAvailable:  2000000 kB\n' > "$T/meminfo-low"
printf 'MemTotal:     3000000 kB\nMemAvailable:  2500000 kB\n' > "$T/meminfo-small"
VDIR=$T/data/personal-os/vm
RDIR=$T/run/personal-os-vm

cat > "$BINS/qemu-img" <<'MADEUP'
#!/bin/sh
printf '%s\n' "$*" >> "$VM_TEST_LOG/qemu-img.log"
[ ! -e "$VM_TEST_LOG/qemu-img-fails" ] || { echo "qemu-img: made-up failure" >&2; exit 1; }
printf 'qcow2 %s\n' "$6" > "$5"
MADEUP
cat > "$BINS/swtpm_setup" <<'MADEUP'
#!/bin/sh
printf '%s\n' "$*" >> "$VM_TEST_LOG/swtpm_setup.log"
[ ! -e "$VM_TEST_LOG/swtpm_setup-fails" ] || { echo "swtpm_setup: made-up failure" >&2; exit 1; }
while [ $# -gt 0 ]; do
  [ "$1" != --tpmstate ] || dir=$2
  shift
done
printf 'tpm state\n' > "$dir/tpm2-00.permall"
MADEUP
cat > "$BINS/swtpm" <<'MADEUP'
#!/bin/sh
printf '%s\n' "$*" >> "$VM_TEST_LOG/swtpm.log"
[ ! -e "$VM_TEST_LOG/swtpm-fails" ] || { echo "swtpm: made-up failure" >&2; exit 1; }
sock=
pidf=
for a in "$@"; do
  case $a in
    type=unixio,path=*) sock=${a#type=unixio,path=} ;;
    file=*) pidf=${a#file=} ;;
  esac
done
[ ! -e "$VM_TEST_LOG/swtpm-no-socket" ] || exit 0
# like the real one with --daemon: goes on in the background, the program that started it returns
python3 -I -c '
import os, signal, socket, sys, time
sock, pidf = sys.argv[1], sys.argv[2]
s = socket.socket(socket.AF_UNIX)
s.bind(sock)
s.listen(1)
open(pidf, "w").write("%d\n" % os.getpid())
def bye(*_):
    try:
        os.unlink(sock)
    except OSError:
        pass
    sys.exit(0)
signal.signal(signal.SIGTERM, bye)
while True:
    time.sleep(0.2)
' "$sock" "$pidf" </dev/null >/dev/null 2>&1 &
exit 0
MADEUP
cat > "$BINS/qemu-system-x86_64" <<'MADEUP'
#!/usr/bin/env python3
# a made-up QEMU: writes down how it was asked, makes the pid file and the control
# socket the real one makes, answers the control socket, and ends when told
import json, os, signal, socket, sys, time
log = os.environ.get("VM_TEST_LOG", "/nonexistent")
args = sys.argv[1:]
# what the real one answers to "which sound systems do you have"
if args == ["-audiodev", "help"]:
    try:
        drivers = open(os.path.join(log, "audio-drivers")).read().split()
    except OSError:
        drivers = ["none", "alsa", "pipewire", "pa"]
    print("Available audio drivers:")
    print("\n".join(drivers))
    sys.exit(0)
with open(os.path.join(log, "qemu.args"), "w") as f:
    f.write("\n".join(args) + "\n")
with open(os.path.join(log, "qemu.env"), "w") as f:
    f.write("%s\n" % os.environ.get("WAYLAND_DISPLAY", ""))
def opt(name):
    return args[args.index(name) + 1] if name in args else None
# the real one cannot start without the socket of its TPM
for i, a in enumerate(args):
    if a == "-chardev" and "path=" in args[i + 1]:
        path = [x for x in args[i + 1].split(",") if x.startswith("path=")][0][5:]
        if not os.path.exists(path):
            sys.stderr.write("qemu-system-x86_64: -chardev socket: Failed to connect to socket %s\n" % path)
            sys.exit(1)
if os.path.exists(os.path.join(log, "qemu-fails-at-start")):
    sys.stderr.write("qemu-system-x86_64: made-up failure\n")
    sys.exit(3)
if os.path.exists(os.path.join(log, "qemu-killed-at-start")):
    os.kill(os.getpid(), signal.SIGKILL)
pidfile = opt("-pidfile")      # the real one is not given one in the cage
sock_path = opt("-qmp").split(",")[0].split(":", 1)[1]
if pidfile:
    with open(pidfile, "w") as f:
        f.write("%d\n" % os.getpid())
srv = socket.socket(socket.AF_UNIX)
srv.bind(sock_path)
srv.listen(4)
def bye(*_):
    for p in (sock_path, pidfile):
        try:
            if p:
                os.unlink(p)
        except OSError:
            pass
    sys.exit(0)
signal.signal(signal.SIGTERM, signal.SIG_IGN if os.path.exists(os.path.join(log, "qemu-ignores-term")) else bye)
quit_at = None
srv.settimeout(0.2)
while True:
    if quit_at is not None and time.time() >= quit_at:
        bye()
    try:
        conn, _ = srv.accept()
    except socket.timeout:
        continue
    f = conn.makefile("rw")
    f.write(json.dumps({"QMP": {"version": {"package": "made-up"}, "capabilities": []}}) + "\n")
    f.flush()
    for line in f:
        try:
            cmd = json.loads(line)["execute"]
        except (ValueError, KeyError):
            continue
        with open(os.path.join(log, "qmp.log"), "a") as g:
            g.write(cmd + "\n")
        reply = {"return": {}}
        if cmd == "query-status":
            reply = {"return": {"status": "running", "running": True}}
        f.write(json.dumps(reply) + "\n")
        f.flush()
        if cmd == "quit" and not os.path.exists(os.path.join(log, "qemu-ignores-quit")):
            bye()
        if cmd == "system_powerdown" and not os.path.exists(os.path.join(log, "qemu-ignores-powerdown")):
            quit_at = time.time() + 0.4
    conn.close()
MADEUP
cat > "$BINS/personal-os-sandbox" <<'MADEUP'
#!/bin/sh
# a made-up safety cage: writes down how it was asked, writes the information file the real one
# writes (the number of the program in it), and runs the program in place, with no cage at all
printf '%s\n' "$*" >> "$VM_TEST_LOG/sandbox.log"
if [ -e "$VM_TEST_LOG/sandbox-fails" ]; then
  echo "personal-os-sandbox: made-up failure: no permission to make a new namespace" >&2
  exit 1
fi
info=
while [ $# -gt 0 ]; do
  case $1 in
    --info-file) info=$2; shift ;;
    --rw|--ro|--run-dir) shift ;;
    --) shift; break ;;
  esac
  shift
done
if [ -n "$info" ]; then
  printf '{\n    "child-pid": %s,\n    "mnt-namespace": 4026532264\n}\n' "$$" > "$info"
fi
exec "$@"
MADEUP
cat > "$BINS/bwrap" <<'MADEUP'
#!/bin/sh
exit 0
MADEUP
cat > "$BINS/personal-os-run" <<'MADEUP'
#!/bin/sh
printf '%s\n' "$*" >> "$VM_TEST_LOG/runner.log"
if [ "$1" = --memory-mb ]; then shift 2; fi
exec "$@"
MADEUP
cat > "$BINS/personal-os-settings" <<'MADEUP'
#!/bin/sh
printf '%s\n' "$*" >> "$VM_TEST_LOG/settings.log"
exit "$(cat "$VM_TEST_LOG/settings-answer" 2>/dev/null || echo 0)"
MADEUP
chmod +x "$BINS"/*

# the standard surroundings of one run
PATH_STD=$BINS:/usr/local/bin:/usr/bin:/bin
export HOME="$T/home" XDG_DATA_HOME="$T/data" XDG_RUNTIME_DIR="$T/run"
export PERSONAL_OS_ROOT="$T/root" PERSONAL_OS_KVM="$T/kvm" PERSONAL_OS_OVMF_DIR="$T/ovmf"
export PERSONAL_OS_MEMINFO="$T/meminfo" PERSONAL_OS_FREE_MB=100000 PERSONAL_OS_TEST_UID=1000
export PERSONAL_OS_NO_WINDOW=1 PERSONAL_OS_STOP_WAIT=5
export PATH="$PATH_STD"
export LC_ALL=C
unset WAYLAND_DISPLAY DISPLAY PERSONAL_OS_NO_RUNNER

# every call has a time limit, so a program that wrongly goes on (starts what it should only show,
# say) fails its check instead of leaving the whole test standing; 124 is the word for "cut off"
V() { timeout 25 sh "$VM" "$@" 2>&1; _vrc=$?; [ "$_vrc" -ne 124 ] || echo "TEST: cut off after 25 seconds"; return "$_vrc"; }

# every program of this computer, but not these (a computer that has QEMU would otherwise show a
# missing one as there): the folder to put first on the path
without() { # NAME... -> prints the folder
  _w=$T/without-$1
  rm -rf "$_w"
  mkdir -p "$_w"
  for _d in "$BINS" /usr/local/bin /usr/bin /bin; do
    for _f in "$_d"/*; do
      _b=${_f##*/}
      _skip=0
      for _x in "$@"; do [ "$_b" != "$_x" ] || _skip=1; done
      [ "$_skip" -eq 1 ] || [ -e "$_w/$_b" ] || ln -s "$_f" "$_w/$_b"
    done
  done
  printf '%s\n' "$_w"
}

arg_after() { # FLAG -> the word after the first FLAG in the last QEMU command line
  awk -v k="$1" 'prev == k { print; exit } { prev = $0 }' "$LOG/qemu.args"
}
args_after() { # FLAG -> the words after every FLAG
  awk -v k="$1" 'prev == k { print } { prev = $0 }' "$LOG/qemu.args"
}
start_bg() { # NAME [OPTIONS]: start in the background and wait for the control socket
  rm -f "$T/start.out" "$LOG/qemu.args" "$LOG/qmp.log"
  sh "$VM" start "$@" > "$T/start.out" 2>&1 &
  BGPID=$!
  _n=0
  while [ ! -S "$RDIR/$1/qmp.sock" ] && kill -0 "$BGPID" 2>/dev/null && [ "$_n" -lt 100 ]; do
    sleep 0.1
    _n=$((_n + 1))
  done
}
reap() { # wait for the background start to end; its exit status goes to RC_REAP (143: it had to be ended)
  ( sleep 15; kill "$BGPID" 2>/dev/null ) >/dev/null 2>&1 &
  _w=$!
  wait "$BGPID"
  RC_REAP=$?
  kill "$_w" 2>/dev/null
  wait "$_w" 2>/dev/null
  return 0
}
pcpid() { # NAME -> the number the cage wrote down for that running virtual PC
  sed -n 's/^[[:space:]]*"child-pid":[[:space:]]*\([0-9][0-9]*\).*/\1/p' "$RDIR/.private/$1.cage.json" 2>/dev/null | head -n 1
}
live() { # PID -> yes if that process runs (one that has ended but has not been collected yet does not)
  [ -r "/proc/$1/stat" ] || { echo no; return; }
  case $(sed 's/^[^)]*) //' "/proc/$1/stat" 2>/dev/null | cut -c1) in Z|X|'') echo no ;; *) echo yes ;; esac
}
alive() { # PIDFILE -> yes if the process in it runs
  if [ -f "$1" ]; then live "$(cat "$1")"; else echo no; fi
}
gone() { # PID -> "no" once that process has ended (it may take a moment to react to the signal), else "yes"
  _n=0
  while [ "$(live "$1")" = yes ] && [ "$_n" -lt 40 ]; do sleep 0.1; _n=$((_n + 1)); done
  live "$1"
}
gone_file() { # PIDFILE -> the same, for the process written in a file ("no" when there is no file)
  if [ -f "$1" ]; then gone "$(cat "$1")"; else echo no; fi
}

# ---- 1. what is said without a command -------------------------------------------------------
out=$(V); rc=$?
check no-command-exit 2 "$rc"
check_has no-command-usage "$out" 'personal-os-vm create NAME'
out=$(V --help); rc=$?
check help-exit 0 "$rc"
check_has help-says-own-licence "$out" 'Your own Windows licence is needed'
check_has help-says-the-limits "$out" 'What this does NOT do'
out=$(V frobnicate); rc=$?
check unknown-command-exit 2 "$rc"
check_has unknown-command-says "$out" 'unknown command: frobnicate'
out=$(V create win --sideways); rc=$?
check unknown-option-exit 2 "$rc"

# ---- 2. names and numbers that are refused ---------------------------------------------------------
for bad in '' '.x' '-x' '_x' 'a b' 'a/b' '../x' 'a;b' 'a$b' "a'b" 'a`b`' 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa'; do
  check "name-refused-[$bad]" 2 "$(timeout 25 sh "$VM" create "$bad" >/dev/null 2>&1; echo $?)"
done
check name-refused-nothing-made no "$([ -e "$VDIR" ] && echo yes || echo no)"
for good in a A0 win11 Win-11 work_pc v1.2 aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa; do
  check "name-allowed-[$good]" 0 "$(timeout 25 sh "$VM" create "$good" --dry-run >/dev/null 2>&1; echo $?)"
done
check name-allowed-dry-run-made-nothing no "$([ -e "$VDIR" ] && echo yes || echo no)"
for opt in '--disk abc' '--disk 7' '--disk 4097' '--disk -1' '--ram abc' '--ram 1023' '--ram 262145' '--cpus 0' '--cpus 65' '--cpus x' '--disk' '--ram' '--cpus' '--disc' '--name'; do
  # shellcheck disable=SC2086  # the words of the option are wanted apart
  check "option-refused-[$opt]" 2 "$(timeout 25 sh "$VM" create win $opt >/dev/null 2>&1; echo $?)"
done
check missing-disc-file 2 "$(timeout 25 sh "$VM" create win "$T/nothing.iso" >/dev/null 2>&1; echo $?)"
check missing-disc-folder 2 "$(timeout 25 sh "$VM" create win no/such/folder/disc.iso >/dev/null 2>&1; echo $?)"
check create-needs-a-name 2 "$(timeout 25 sh "$VM" create >/dev/null 2>&1; echo $?)"
check too-many-words 2 "$(timeout 25 sh "$VM" create a b c >/dev/null 2>&1; echo $?)"

# ---- 3. making a virtual PC -----------------------------------------------------------------------
printf 'disc\n' > "$T/disc.iso"
out=$(V create win "$T/disc.iso"); rc=$?
check create-exit 0 "$rc"
check_has create-says-made "$out" 'made the virtual PC win: 4096 MB of memory, 2 processors, a disk of up to 64 GB'
check_has create-says-how-to-start "$out" 'personal-os-vm start win'
check_has create-says-licence "$out" 'Windows needs your own licence'
check_has create-says-press-a-key "$out" 'press any key to boot from CD or DVD'
check create-config "NAME=win
RAM_MB=4096
CPUS=2
DISK_GB=64
SECURE_BOOT=yes
NETWORK=yes
DISC=$T/disc.iso
DRIVERS=" "$(cat "$VDIR/win/config")"
check create-disk-made "qcow2 64G" "$(cat "$VDIR/win/disk.qcow2")"
check create-disk-asked "create -q -f qcow2 $VDIR/win/disk.qcow2 64G" "$(cat "$LOG/qemu-img.log")"
check create-firmware-variables-with-the-keys "variables with the Microsoft keys" "$(cat "$VDIR/win/OVMF_VARS.fd")"
check create-tpm-made "tpm state" "$(cat "$VDIR/win/tpm/tpm2-00.permall")"
check create-tpm-asked "--tpm2 --tpmstate $VDIR/win/tpm --createek --lock-nvram --overwrite" "$(cat "$LOG/swtpm_setup.log")"
check create-folder-private "700" "$(stat -c %a "$VDIR/win")"
check create-folder-of-all-private "700" "$(stat -c %a "$VDIR")"
check create-tpm-folder-private "700" "$(stat -c %a "$VDIR/win/tpm")"
check create-variables-private "600" "$(stat -c %a "$VDIR/win/OVMF_VARS.fd")"
check create-config-private "600" "$(stat -c %a "$VDIR/win/config")"
ENTRY=$T/data/applications/personal-os-vm-win.desktop
check create-menu-entry-name "Name=win (virtual PC)" "$(grep '^Name=' "$ENTRY")"
check create-menu-entry-start "Exec=personal-os-vm start win" "$(grep '^Exec=' "$ENTRY")"
check create-menu-entry-not-in-a-terminal "Terminal=false" "$(grep '^Terminal=' "$ENTRY")"
check create-nothing-started no "$([ -e "$LOG/swtpm.log" ] || [ -e "$LOG/qemu.args" ] && echo yes || echo no)"
out=$(V create win); rc=$?
check create-twice-exit 2 "$rc"
check_has create-twice-says "$out" 'a virtual PC called win exists already'
check create-twice-kept-the-first "NAME=win" "$(head -n 1 "$VDIR/win/config")"

# another one, with everything chosen
cd "$T" || exit 1
printf 'disc2\n' > "$T/other disc's.iso"
out=$(V create Second --disk 100 --ram 8192 --cpus 4 --no-secure-boot --no-network "other disc's.iso"); rc=$?
check create-options-exit 0 "$rc"
check create-options-config "NAME=Second
RAM_MB=8192
CPUS=4
DISK_GB=100
SECURE_BOOT=no
NETWORK=no
DISC=$T/other disc's.iso
DRIVERS=" "$(cat "$VDIR/Second/config")"
check create-options-disk "qcow2 100G" "$(cat "$VDIR/Second/disk.qcow2")"
check create-options-variables-without-keys "variables without keys" "$(cat "$VDIR/Second/OVMF_VARS.fd")"
out=$(V create Bare); rc=$?
check create-no-disc-exit 0 "$rc"
check_has create-no-disc-says "$out" 'it has no installation disc yet: use personal-os-vm start Bare --disc'
check create-no-disc-config-empty "DISC=" "$(grep '^DISC=' "$VDIR/Bare/config")"

# ---- 4. a made virtual PC cannot be made when something is missing or in the way -----------------------
before=$(find "$VDIR" -mindepth 1 -maxdepth 1 | sort | tr '\n' ' ')
for gone in qemu-system-x86_64 qemu-img swtpm swtpm_setup; do
  P=$(without "$gone")
  out=$(env PATH="$P" timeout 25 sh "$VM" create "Without-$gone" 2>&1); rc=$?
  check "create-without-$gone-exit" 3 "$rc"
  check_has "create-without-$gone-says" "$out" "is not installed \\(missing: $gone\\)\\. Turn it on in Settings, under Apps \\(or: sudo personal-os-module on windows-pc\\)"
done
mv "$T/ovmf/OVMF_CODE_4M.secboot.fd" "$T/ovmf/hidden"
out=$(V create NoFirmware 2>&1); rc=$?
mv "$T/ovmf/hidden" "$T/ovmf/OVMF_CODE_4M.secboot.fd"
check create-without-firmware-exit 3 "$rc"
check_has create-without-firmware-says "$out" 'missing: OVMF_CODE_4M.secboot.fd'
echo off > "$T/root/var/lib/personal-os/modules/windows-pc"
out=$(V create Off); rc=$?
check create-switched-off-exit 3 "$rc"
check_has create-switched-off-says "$out" 'Windows in a virtual PC is switched off\. Turn it on in Settings'
out=$(V start win); rc=$?
check start-switched-off-exit 3 "$rc"
echo on > "$T/root/var/lib/personal-os/modules/windows-pc"
check create-after-on 0 "$(timeout 25 sh "$VM" create On --dry-run >/dev/null 2>&1; echo $?)"
check refused-made-nothing "$before" "$(find "$VDIR" -mindepth 1 -maxdepth 1 | sort | tr '\n' ' ')"
# no room, too little memory
out=$(env PERSONAL_OS_FREE_MB=3000 timeout 25 sh "$VM" create Tight 2>&1); rc=$?
check create-no-room-exit 5 "$rc"
check_has create-no-room-says "$out" 'not enough room: 3000 MB free, and a Windows installation needs at least 25000 MB'
check create-no-room-made-nothing no "$([ -e "$VDIR/Tight" ] && echo yes || echo no)"
check create-no-room-force 0 "$(env PERSONAL_OS_FREE_MB=3000 timeout 25 sh "$VM" create Tight --force >/dev/null 2>&1; echo $?)"
out=$(env PERSONAL_OS_MEMINFO="$T/meminfo-small" timeout 25 sh "$VM" create Small 2>&1); rc=$?
check create-small-computer-exit 5 "$rc"
check_has create-small-computer-says "$out" 'this computer has 2929 MB of memory in all, too little for a virtual PC with 4096 MB'
check create-small-computer-ram 0 "$(env PERSONAL_OS_MEMINFO="$T/meminfo-small" timeout 25 sh "$VM" create Small --ram 1536 >/dev/null 2>&1; echo $?)"
# never as root
out=$(env PERSONAL_OS_TEST_UID=0 timeout 25 sh "$VM" create Root 2>&1); rc=$?
check create-root-exit 6 "$rc"
check_has create-root-says "$out" 'refusing to run a virtual PC as root'
check create-root-made-nothing no "$([ -e "$VDIR/Root" ] && echo yes || echo no)"
# a step fails: nothing is left half made
: > "$LOG/qemu-img-fails"
out=$(V create Broken1); rc=$?
rm -f "$LOG/qemu-img-fails"
check create-disk-fails-exit 5 "$rc"
check_has create-disk-fails-says "$out" 'the disk could not be made'
check create-disk-fails-nothing-left no "$([ -e "$VDIR/Broken1" ] && echo yes || echo no)"
: > "$LOG/swtpm_setup-fails"
out=$(V create Broken2); rc=$?
rm -f "$LOG/swtpm_setup-fails"
check create-tpm-fails-exit 5 "$rc"
check_has create-tpm-fails-says "$out" 'the TPM could not be set up'
check_has create-tpm-fails-says-why "$out" 'the TPM could not be set up: swtpm_setup: made-up failure'
check create-tpm-fails-nothing-left no "$([ -e "$VDIR/Broken2" ] && echo yes || echo no)"
check create-fails-no-menu-entry no "$([ -e "$T/data/applications/personal-os-vm-Broken2.desktop" ] && echo yes || echo no)"
# only what is shown
out=$(V create Shown --dry-run --disk 80); rc=$?
check create-dry-run-exit 0 "$rc"
check_has create-dry-run-says "$out" '^# would make the virtual PC Shown in .*/Shown: 4096 MB of memory, 2 processors, a disk of up to 80 GB, Secure Boot yes, network yes'
check create-dry-run-nothing-made no "$([ -e "$VDIR/Shown" ] && echo yes || echo no)"

# ---- 5. the command that starts it ------------------------------------------------------------------------
out=$(V start win --dry-run); rc=$?
check start-dry-run-exit 0 "$rc"
TPMLINE=$(printf '%s\n' "$out" | sed -n 1p)
QLINE=$(printf '%s\n' "$out" | sed -n 2p)
check start-dry-run-two-lines 2 "$(printf '%s\n' "$out" | wc -l | tr -d ' ')"
check_has start-dry-run-tpm "$TPMLINE" "^swtpm socket --tpm2 --tpmstate dir='$VDIR/win/tpm' --ctrl type=unixio,path='$RDIR/win/tpm.sock' --pid file='$RDIR/.private/win.swtpm.pid' --daemon --terminate\$"
check_has start-dry-run-in-a-compartment "$QLINE" '^personal-os-run --memory-mb 4896 personal-os-sandbox '
check_has start-dry-run-qemu-after-the-cage "$QLINE" " -- qemu-system-x86_64 -name 'win' -machine "
check_not start-dry-run-no-pid-file-in-the-cage "$QLINE" '-pidfile'
check_has start-dry-run-cage-no-graphics-card "$QLINE" '^personal-os-run --memory-mb 4896 personal-os-sandbox --no-gpu '
check_has start-dry-run-cage-run-folder "$QLINE" " --run-dir 'personal-os-vm/win' "
check_has start-dry-run-cage-disk-to-change "$QLINE" " --rw '$VDIR/win/disk.qcow2' "
check_has start-dry-run-cage-variables-to-change "$QLINE" " --rw '$VDIR/win/OVMF_VARS.fd' "
check_has start-dry-run-cage-hardware-help "$QLINE" ' --kvm '
check_has start-dry-run-cage-disc-to-read "$QLINE" " --ro '$T/disc.iso' "
check_has start-dry-run-cage-number-file-outside "$QLINE" " --info-file '$RDIR/.private/win.cage.json' -- qemu-system-x86_64 "
check_not start-dry-run-cage-no-network-flag-with-a-card "$QLINE" '--no-network'
check_not start-dry-run-cage-never-the-tpm-folder "$QLINE" "'$VDIR/win/tpm'"
check_not start-dry-run-cage-never-the-settings "$QLINE" "$VDIR/win/config"
check_not start-dry-run-cage-never-a-whole-folder "$QLINE" "(--rw|--ro|--share) '?$VDIR/win/?( |')"
check_has start-dry-run-hardware-help "$QLINE" "-machine q35,smm=on,accel=kvm -cpu host,hv_relaxed,hv_vapic,hv_spinlocks=0x1fff,hv_time -smp 2 -m 4096 "
check_has start-dry-run-secure-boot "$QLINE" "-global driver=cfi.pflash01,property=secure,value=on -drive if=pflash,format=raw,unit=0,readonly=on,file='$T/ovmf/OVMF_CODE_4M.secboot.fd' "
check_has start-dry-run-own-variables "$QLINE" "-drive if=pflash,format=raw,unit=1,file='$VDIR/win/OVMF_VARS.fd' "
check_has start-dry-run-tpm-device "$QLINE" "-chardev socket,id=chrtpm,path='$RDIR/win/tpm.sock' -tpmdev emulator,id=tpm0,chardev=chrtpm -device tpm-crb,tpmdev=tpm0 "
check_has start-dry-run-disk "$QLINE" "-device nvme,serial=personalos0,drive=disk0,bootindex=2 "
check_has start-dry-run-disc "$QLINE" "-drive id=cd0,if=none,media=cdrom,readonly=on,format=raw,file='$T/disc.iso' -device ide-cd,bus=ide.0,drive=cd0,bootindex=1 "
check_has start-dry-run-network-behind-a-translation "$QLINE" ' -nic user,model=e1000e '
check_has start-dry-run-one-screen-card "$QLINE" ' -vga none -device VGA,vgamem_mb=64 '
check_has start-dry-run-window-close "$QLINE" ' -display gtk,window-close=off,zoom-to-fit=on '
check_has start-dry-run-control-socket "$QLINE" " -qmp unix:'$RDIR/win/qmp.sock',server=on,wait=off\$"
check start-dry-run-started-nothing no "$([ -e "$LOG/qemu.args" ] || [ -e "$LOG/swtpm.log" ] || [ -e "$RDIR" ] && echo yes || echo no)"
# what must never be in it: a way in from outside, a way to the files of this computer, a way to its devices
for word in hostfwd virtfs fsdev 9p usb-host -vnc -spice -monitor tcp: telnet 'netdev tap' bridge -incoming -gdb 'redir' 'smb=' 'tftp=' 'guestfwd' ' -serial' ' -parallel' 'chardev pty' '-S ' 'drive file=/dev' '-snapshot'; do
  check_not "start-has-no-$word" "$out" "$word"
done
check_not start-no-block-device-of-this-computer "$out" 'file=/dev/'
# the other settings
out=$(V start Second --dry-run); rc=$?
check start-options-dry-run-exit 0 "$rc"
QLINE=$(printf '%s\n' "$out" | sed -n 2p)
check_has start-options-memory "$QLINE" '^personal-os-run --memory-mb 8992 personal-os-sandbox .* -- qemu-system-x86_64 .* -smp 4 -m 8192 '
check_has start-options-cage-no-network "$QLINE" ' --no-network --info-file '
check_has start-options-cage-odd-disc-name-quoted "$QLINE" " --ro '$T/other disc'\\\\''s.iso' "
check_has start-options-no-secure-boot "$QLINE" "-drive if=pflash,format=raw,unit=0,readonly=on,file='$T/ovmf/OVMF_CODE_4M.fd' "
check_not start-options-no-secure-boot-flag "$QLINE" 'cfi.pflash01'
check_has start-options-no-network "$QLINE" ' -nic none '
check_not start-options-no-network-card "$QLINE" 'e1000e'
check_has start-options-odd-disc-name-quoted "$QLINE" "file='$T/other disc'\\\\''s.iso' "
out=$(V start Bare --dry-run)
check_not start-no-disc-no-drive "$out" 'ide-cd'
# hardware help is not there
out=$(env PERSONAL_OS_KVM="$T/no-kvm" timeout 25 sh "$VM" start win --dry-run 2>&1)
check_has start-no-kvm-says "$out" 'warning: this computer cannot give a virtual PC hardware help .*it will be very slow'
check_has start-no-kvm-tcg "$out" '-machine q35,smm=on,accel=tcg -cpu max -smp 2 -m 4096 '
check_not start-no-kvm-no-hyperv "$(printf '%s\n' "$out" | tail -n 1)" 'hv_'
# sound: what this desktop has
printf '#!/bin/sh\n' > /dev/null
python3 -I -c '
import socket, sys
s = socket.socket(socket.AF_UNIX)
s.bind(sys.argv[1])
' "$T/run/pipewire-0"
check_has start-sound-pipewire "$(V start win --dry-run | tail -n 1)" '-audiodev pipewire,id=snd0 -device intel-hda -device hda-duplex,audiodev=snd0 '
mkdir -p "$T/run/pulse"
python3 -I -c '
import socket, sys
s = socket.socket(socket.AF_UNIX)
s.bind(sys.argv[1])
' "$T/run/pulse/native"
rm -f "$T/run/pipewire-0"
check_has start-sound-pulse "$(V start win --dry-run | tail -n 1)" '-audiodev pa,id=snd0 '
rm -rf "$T/run/pulse"
check_has start-sound-none "$(V start win --dry-run | tail -n 1)" '-audiodev none,id=snd0 '
# a QEMU that was not built for the sound system of the desktop would not start at all: it is left out
sock() { python3 -I -c '
import socket, sys
s = socket.socket(socket.AF_UNIX)
s.bind(sys.argv[1])
' "$1"; }
sock "$T/run/pipewire-0"
mkdir -p "$T/run/pulse"
sock "$T/run/pulse/native"
printf 'none\nalsa\npa\n' > "$LOG/audio-drivers"
check_has start-sound-pipewire-not-built-in "$(V start win --dry-run | tail -n 1)" '-audiodev pa,id=snd0 '
printf 'none\nalsa\n' > "$LOG/audio-drivers"
check_has start-sound-nothing-built-in "$(V start win --dry-run | tail -n 1)" '-audiodev none,id=snd0 '
rm -f "$LOG/audio-drivers" "$T/run/pipewire-0"
rm -rf "$T/run/pulse"
# the compartment program is not there, or not wanted
out=$(env PATH="$(without personal-os-run)" timeout 25 sh "$VM" start win --dry-run 2>&1)
check_has start-no-runner "$(printf '%s\n' "$out" | tail -n 1)" '^personal-os-sandbox --no-gpu '
out=$(env PERSONAL_OS_NO_RUNNER=1 timeout 25 sh "$VM" start win --dry-run 2>&1)
check_has start-runner-switched-off "$(printf '%s\n' "$out" | tail -n 1)" '^personal-os-sandbox --no-gpu '
# a new disc is only shown, not kept
out=$(V start win --disc "$T/other disc's.iso" --dry-run)
check_has start-new-disc-shown "$(printf '%s\n' "$out" | tail -n 1)" "file='$T/other disc'\\\\''s.iso' "
check start-new-disc-dry-run-keeps-config "DISC=$T/disc.iso" "$(grep '^DISC=' "$VDIR/win/config")"
out=$(V start win --disc none --dry-run)
check_not start-disc-none-shown "$out" 'ide-cd'
check start-disc-none-dry-run-keeps-config "DISC=$T/disc.iso" "$(grep '^DISC=' "$VDIR/win/config")"
# a comma in a file name: QEMU divides its options at commas, so there the comma must be written twice
printf 'comma\n' > "$T/odd,disc.iso"
out=$(V start win --disc "$T/odd,disc.iso" --dry-run)
QL=$(printf '%s\n' "$out" | tail -n 1)
check_has start-comma-disc-doubled-for-qemu "$QL" "file='$T/odd,,disc.iso' -device ide-cd"
check_has start-comma-disc-single-for-cage "$QL" " --ro '$T/odd,disc.iso' "
printf 'hostile\n' > "$T/x,readonly=off,format=qcow2.iso"
out=$(V start win --disc "$T/x,readonly=off,format=qcow2.iso" --dry-run)
QL=$(printf '%s\n' "$out" | tail -n 1)
check_has start-hostile-comma-disc-one-value "$QL" "file='$T/x,,readonly=off,,format=qcow2.iso' -device ide-cd"
check_not start-hostile-comma-disc-no-option-of-its-own "$QL" "file='$T/x,readonly=off"
check start-comma-disc-dry-run-keeps-config "DISC=$T/disc.iso" "$(grep '^DISC=' "$VDIR/win/config")"
printf 'drivers\n' > "$T/drivers.iso"
out=$(V start win --drivers "$T/drivers.iso" --dry-run)
check_has start-drivers-second-port "$(printf '%s\n' "$out" | tail -n 1)" "-drive id=cd1,if=none,media=cdrom,readonly=on,format=raw,file='$T/drivers.iso' -device ide-cd,bus=ide.1,drive=cd1 "
# things that are refused
out=$(V start Nothing); rc=$?
check start-unknown-exit 2 "$rc"
check_has start-unknown-says "$out" 'there is no virtual PC called Nothing'
check start-bad-name 2 "$(timeout 25 sh "$VM" start '../win' >/dev/null 2>&1; echo $?)"
check start-no-name 2 "$(timeout 25 sh "$VM" start >/dev/null 2>&1; echo $?)"
out=$(V start win --disc "$T/gone.iso"); rc=$?
check start-new-disc-missing-exit 2 "$rc"
mv "$T/disc.iso" "$T/disc.moved"
out=$(V start win); rc=$?
mv "$T/disc.moved" "$T/disc.iso"
check start-disc-gone-exit 2 "$rc"
check_has start-disc-gone-says "$out" 'the disc image .*/disc\.iso cannot be found\. Start with --disc none'
out=$(env PERSONAL_OS_MEMINFO="$T/meminfo-low" timeout 25 sh "$VM" start win 2>&1); rc=$?
check start-low-memory-exit 5 "$rc"
check_has start-low-memory-says "$out" 'low memory: 1953 MB free, about 5120 MB needed'
check start-low-memory-started-nothing no "$([ -e "$LOG/swtpm.log" ] && echo yes || echo no)"
check start-low-memory-force 0 "$(env PERSONAL_OS_MEMINFO="$T/meminfo-low" timeout 25 sh "$VM" start win --force --dry-run >/dev/null 2>&1; echo $?)"
check start-low-memory-dry-run-also-checks 5 "$(env PERSONAL_OS_MEMINFO="$T/meminfo-low" timeout 25 sh "$VM" start win --dry-run >/dev/null 2>&1; echo $?)"
out=$(env -u XDG_RUNTIME_DIR timeout 25 sh "$VM" start win 2>&1); rc=$?
check start-no-runtime-folder-exit 5 "$rc"
check_has start-no-runtime-folder-says "$out" 'no folder for running programs \(XDG_RUNTIME_DIR is not set\)'
check start-no-runtime-folder-not-tmp no "$(ls /tmp/personal-os-vm-* >/dev/null 2>&1 && echo yes || echo no)"
out=$(env PERSONAL_OS_TEST_UID=0 timeout 25 sh "$VM" start win 2>&1); rc=$?
check start-root-exit 6 "$rc"
check start-root-dry-run 0 "$(env PERSONAL_OS_TEST_UID=0 timeout 25 sh "$VM" start win --dry-run >/dev/null 2>&1; echo $?)"
echo off > "$T/root/var/lib/personal-os/modules/windows-pc"
check start-off-dry-run 3 "$(timeout 25 sh "$VM" start win --dry-run >/dev/null 2>&1; echo $?)"
echo on > "$T/root/var/lib/personal-os/modules/windows-pc"

# ---- 6. settings that are not to be trusted -------------------------------------------------------------------
mkdir -p "$VDIR/Odd/tpm"
: > "$VDIR/Odd/disk.qcow2"
: > "$VDIR/Odd/OVMF_VARS.fd"
oddconf() { # LINES...: a settings file made of these lines
  printf '%s\n' "NAME=Odd" "RAM_MB=${1:-4096}" "CPUS=${2:-2}" "DISK_GB=${3:-64}" "SECURE_BOOT=${4:-yes}" "NETWORK=${5:-yes}" "DISC=${6:-}" "DRIVERS=${7:-}" > "$VDIR/Odd/config"
}
oddconf
check odd-good 0 "$(timeout 25 sh "$VM" start Odd --dry-run >/dev/null 2>&1; echo $?)"
oddconf '4096; touch pwned'
out=$(V start Odd --dry-run); rc=$?
check odd-ram-code-exit 5 "$rc"
check_has odd-ram-code-says "$out" 'the memory in the settings of Odd is not a sensible number'
oddconf 100;     check odd-ram-small 5 "$(timeout 25 sh "$VM" start Odd --dry-run >/dev/null 2>&1; echo $?)"
oddconf 999999;  check odd-ram-huge 5 "$(timeout 25 sh "$VM" start Odd --dry-run >/dev/null 2>&1; echo $?)"
oddconf 4096 0;  check odd-cpus-none 5 "$(timeout 25 sh "$VM" start Odd --dry-run >/dev/null 2>&1; echo $?)"
oddconf 4096 2 4; check odd-disk-small 5 "$(timeout 25 sh "$VM" start Odd --dry-run >/dev/null 2>&1; echo $?)"
oddconf 4096 2 64 maybe; check odd-secure-boot 5 "$(timeout 25 sh "$VM" start Odd --dry-run >/dev/null 2>&1; echo $?)"
oddconf 4096 2 64 yes maybe; check odd-network 5 "$(timeout 25 sh "$VM" start Odd --dry-run >/dev/null 2>&1; echo $?)"
oddconf 4096 2 64 yes yes 'relative/disc.iso'; check odd-disc-relative 5 "$(timeout 25 sh "$VM" start Odd --dry-run >/dev/null 2>&1; echo $?)"
oddconf 4096 2 64 yes yes '' '$(reboot)'; check odd-drivers-not-a-path 5 "$(timeout 25 sh "$VM" start Odd --dry-run >/dev/null 2>&1; echo $?)"
printf 'bomb\n' > "$T/x'; touch PWNED; echo '.iso"
oddconf 4096 2 64 yes yes "$T/x'; touch PWNED; echo '.iso"
out=$(V start Odd --dry-run); rc=$?
check odd-quote-bomb-dry-run-exit 0 "$rc"
check_not odd-quote-bomb-nothing-ran-dry "$out" 'PWNED$'
: > "$VDIR/Odd/config"
check odd-empty-settings 5 "$(timeout 25 sh "$VM" start Odd --dry-run >/dev/null 2>&1; echo $?)"
rm "$VDIR/Odd/config"
check odd-no-settings 5 "$(timeout 25 sh "$VM" start Odd --dry-run >/dev/null 2>&1; echo $?)"
oddconf
rm "$VDIR/Odd/disk.qcow2"
out=$(V start Odd --dry-run); rc=$?
check odd-no-disk-exit 5 "$rc"
check_has odd-no-disk-says "$out" 'the virtual PC Odd is damaged: disk.qcow2 is missing'
: > "$VDIR/Odd/disk.qcow2"
rmdir "$VDIR/Odd/tpm"
out=$(V start Odd --dry-run); rc=$?
check odd-no-tpm-exit 5 "$rc"
check_has odd-no-tpm-says "$out" 'its TPM folder is missing'
# the same settings, with the same line twice: the first counts
mkdir -p "$VDIR/Odd/tpm"
{ oddconf; printf 'RAM_MB=1\n' >> "$VDIR/Odd/config"; }
check odd-first-line-counts 0 "$(timeout 25 sh "$VM" start Odd --dry-run >/dev/null 2>&1; echo $?)"
rm -rf "${VDIR:?}/Odd"

# ---- 7. starting it for real, with the made-up programs ------------------------------------------------------------
rm -f "$LOG/swtpm.log" "$LOG/runner.log"
start_bg win
check start-real-control-socket yes "$([ -S "$RDIR/win/qmp.sock" ] && echo yes || echo no)"
check start-real-tpm-first yes "$([ -S "$RDIR/win/tpm.sock" ] && echo yes || echo no)"
check start-real-tpm-asked "socket --tpm2 --tpmstate dir=$VDIR/win/tpm --ctrl type=unixio,path=$RDIR/win/tpm.sock --pid file=$RDIR/.private/win.swtpm.pid --daemon --terminate" "$(cat "$LOG/swtpm.log")"
check_has start-real-in-a-compartment "$(head -n 1 "$LOG/runner.log")" '^--memory-mb 4896 personal-os-sandbox --no-gpu --run-dir personal-os-vm/win --rw '
check start-real-cage-tried-first "-- true" "$(sed -n 1p "$LOG/sandbox.log" | sed 's/.*\(-- true\)$/\1/')"
check start-real-cage-asked "--no-gpu --run-dir personal-os-vm/win --rw $VDIR/win/disk.qcow2 --rw $VDIR/win/OVMF_VARS.fd --kvm --ro $T/disc.iso --info-file $RDIR/.private/win.cage.json -- qemu-system-x86_64 -name win" "$(sed -n 2p "$LOG/sandbox.log" | sed 's/ -machine .*//')"
check start-real-name "win" "$(arg_after -name)"
check start-real-no-pid-file-asked-of-qemu "" "$(arg_after -pidfile)"
check start-real-cage-number-written yes "$(case $(pcpid win) in ''|*[!0-9]*) echo no ;; *) echo yes ;; esac)"
check start-real-cage-number-is-alive yes "$(live "$(pcpid win)")"
check start-real-cage-notes-outside-the-pc-folder no "$([ -e "$RDIR/win/cage.json" ] || [ -e "$RDIR/win/swtpm.pid" ] && echo yes || echo no)"
check start-real-private-folder-private "700" "$(stat -c %a "$RDIR/.private")"
check start-real-memory "4096" "$(arg_after -m)"
check start-real-processors "2" "$(arg_after -smp)"
check start-real-machine "q35,smm=on,accel=kvm" "$(arg_after -machine)"
check start-real-disc-argument "id=cd0,if=none,media=cdrom,readonly=on,format=raw,file=$T/disc.iso" "$(args_after -drive | sed -n 4p)"
check start-real-nothing-from-the-desktop-needed "" "$(cat "$LOG/qemu.env")"
check start-real-running-one-line-in-list "win|running|4096|2" "$(timeout 25 sh "$VM" list | sed -n 's/^\(win|running|4096|2\)|.*/\1/p')"
check start-real-run-folder-private "700" "$(stat -c %a "$RDIR/win")"
out=$(V start win); rc=$?
check start-twice-exit 5 "$rc"
check_has start-twice-says "$out" 'the virtual PC win is already running'
check start-twice-one-tpm 1 "$(wc -l < "$LOG/swtpm.log" | tr -d ' ')"
check start-real-tpm-running yes "$(alive "$RDIR/.private/win.swtpm.pid")"
TPMPID=$(cat "$RDIR/.private/win.swtpm.pid")
PCPID=$(pcpid win)
out=$(V delete win --yes); rc=$?
check delete-running-exit 5 "$rc"
check_has delete-running-says "$out" 'the virtual PC win is running\. Stop it first'
check delete-running-kept yes "$([ -f "$VDIR/win/config" ] && echo yes || echo no)"
# stop it as a person would
out=$(V stop win); rc=$?
check stop-exit 0 "$rc"
check_has stop-says-asked "$out" 'asked win to shut down, like a press of the power button'
check_has stop-says-done "$out" 'the virtual PC win has shut down'
check stop-asked-the-way-qemu-is-asked "qmp_capabilities
system_powerdown" "$(cat "$LOG/qmp.log")"
reap
check start-real-ends-with-the-pc 0 "$RC_REAP"
check stop-the-tpm-goes-with-it no "$(gone "$TPMPID")"
check stop-the-cage-note-goes-with-it no "$([ -e "$RDIR/.private/win.cage.json" ] && echo yes || echo no)"
check stop-the-pc-is-gone no "$(gone "$PCPID")"
check stop-no-control-socket-left no "$([ -S "$RDIR/win/qmp.sock" ] && echo yes || echo no)"
check stop-not-running-in-list "win|stopped|4096|2" "$(timeout 25 sh "$VM" list | sed -n 's/^\(win|stopped|4096|2\)|.*/\1/p')"
out=$(V stop win); rc=$?
check stop-not-running-exit 0 "$rc"
check_has stop-not-running-says "$out" 'the virtual PC win is not running'
# a PC that does not listen to the power button: waiting ends, --force ends it
: > "$LOG/qemu-ignores-powerdown"
start_bg win
PCPID=$(pcpid win)
out=$(env PERSONAL_OS_STOP_WAIT=2 timeout 25 sh "$VM" stop win 2>&1); rc=$?
check stop-stubborn-exit 5 "$rc"
check_has stop-stubborn-says "$out" 'win is still running\. Look at its window; or use --force'
check stop-stubborn-still-there yes "$(live "$PCPID")"
out=$(V stop win --dry-run); rc=$?
check stop-dry-run-exit 0 "$rc"
check_has stop-dry-run-says "$out" '^# would ask the virtual PC win to shut down$'
check stop-dry-run-still-there yes "$(live "$PCPID")"
out=$(V stop win --force); rc=$?
check stop-force-exit 0 "$rc"
check_has stop-force-says "$out" 'the virtual PC win was stopped; what was not saved in it is lost'
check stop-force-asked "qmp_capabilities
system_powerdown
qmp_capabilities
quit" "$(cat "$LOG/qmp.log")"
reap
check start-real-ends-after-force 0 "$RC_REAP"
rm -f "$LOG/qemu-ignores-powerdown"
check stop-force-pc-gone no "$(gone "$PCPID")"
check stop-force-tpm-gone no "$(gone_file "$RDIR/.private/win.swtpm.pid")"
check stop-unknown 2 "$(timeout 25 sh "$VM" stop Nothing >/dev/null 2>&1; echo $?)"
check stop-no-name 2 "$(timeout 25 sh "$VM" stop >/dev/null 2>&1; echo $?)"
# a new disc asked for on a real start is kept for the next ones; --disc none lets go of it
start_bg win --disc "$T/other disc's.iso" --drivers "$T/drivers.iso"
check start-real-new-disc-used "id=cd0,if=none,media=cdrom,readonly=on,format=raw,file=$T/other disc's.iso" "$(args_after -drive | sed -n 4p)"
check start-real-new-disc-kept "DISC=$T/other disc's.iso" "$(grep '^DISC=' "$VDIR/win/config")"
check start-real-drivers-kept "DRIVERS=$T/drivers.iso" "$(grep '^DRIVERS=' "$VDIR/win/config")"
check start-real-odd-name-arrives-whole "id=cd0,if=none,media=cdrom,readonly=on,format=raw,file=$T/other disc's.iso" "$(args_after -drive | sed -n 4p)"
timeout 25 sh "$VM" stop win --force >/dev/null 2>&1
reap
start_bg win --disc "$T/x,readonly=off,format=qcow2.iso"
check start-real-comma-name-doubled "id=cd0,if=none,media=cdrom,readonly=on,format=raw,file=$T/x,,readonly=off,,format=qcow2.iso" "$(args_after -drive | sed -n 4p)"
# what QEMU makes of that: the words between single commas (a doubled comma stays in its value)
check start-real-comma-name-six-options 6 "$(args_after -drive | sed -n 4p | awk '{ gsub(/,,/, "@@"); print split($0, a, ",") }')"
timeout 25 sh "$VM" stop win --force >/dev/null 2>&1
reap
start_bg win --disc none --drivers none
check start-real-disc-none-let-go "DISC=" "$(grep '^DISC=' "$VDIR/win/config")"
check start-real-drivers-none-let-go "DRIVERS=" "$(grep '^DRIVERS=' "$VDIR/win/config")"
check start-real-disc-none-no-drive "0" "$(grep -c 'ide-cd' "$LOG/qemu.args")"
timeout 25 sh "$VM" stop win --force >/dev/null 2>&1
reap
# the TPM does not come up: it is said, nothing runs
# (a note about a cage, left by an earlier start, must not outlive a start that comes to nothing)
mkdir -p "$RDIR/.private"
printf '{\n    "child-pid": 1\n}\n' > "$RDIR/.private/win.cage.json"
: > "$LOG/swtpm-no-socket"
out=$(V start win); rc=$?
rm -f "$LOG/swtpm-no-socket"
check start-tpm-no-socket-exit 5 "$rc"
check_has start-tpm-no-socket-says "$out" 'the TPM of the virtual PC did not come up'
check start-tpm-no-socket-no-pc no "$([ -e "$RDIR/.private/win.cage.json" ] && echo yes || echo no)"
: > "$LOG/swtpm-fails"
out=$(V start win); rc=$?
rm -f "$LOG/swtpm-fails"
check start-tpm-fails-exit 5 "$rc"
check_has start-tpm-fails-says "$out" 'the TPM of the virtual PC could not be started'
# QEMU itself fails: its status comes back, and the TPM does not stay behind
: > "$LOG/qemu-fails-at-start"
rm -f "$LOG/swtpm.log"
start_bg win
reap
check start-qemu-fails-status 3 "$RC_REAP"
rm -f "$LOG/qemu-fails-at-start"
check start-qemu-fails-says yes "$(grep -q 'made-up failure' "$T/start.out" && echo yes || echo no)"
check_has start-qemu-fails-says-the-status "$(cat "$T/start.out")" 'the virtual PC win ended with an error \(status 3\)\. Start it from a terminal to see why: personal-os-vm start win'
check start-qemu-fails-tpm-not-left no "$(gone_file "$RDIR/.private/win.swtpm.pid")"
# a TPM left over by a start that did not come to anything is ended before the next start
rm -f "$LOG/swtpm.log"
mkdir -p "$RDIR/win"
mkdir -p "$RDIR/.private"
OLD=$(env PERSONAL_OS_X=1 sh "$BINS/swtpm" socket --tpm2 --ctrl "type=unixio,path=$RDIR/win/tpm.sock" --pid "file=$RDIR/.private/win.swtpm.pid" --daemon >/dev/null 2>&1; sleep 1; cat "$RDIR/.private/win.swtpm.pid")
check leftover-tpm-is-running yes "$(alive "$RDIR/.private/win.swtpm.pid")"
start_bg win
check leftover-tpm-ended no "$(gone "$OLD")"
check leftover-new-tpm yes "$(alive "$RDIR/.private/win.swtpm.pid")"
timeout 25 sh "$VM" stop win --force >/dev/null 2>&1
reap
# a process that only has the same number is not taken for the TPM
echo "$$" > "$RDIR/.private/win.swtpm.pid"
start_bg win
check leftover-other-process-spared yes "$(kill -0 "$$" 2>/dev/null && echo yes || echo no)"
timeout 25 sh "$VM" stop win --force >/dev/null 2>&1
reap

# ---- 7b. the safety cage ---------------------------------------------------------------------------------------------
# the cage cannot be built: nothing is started, and it is said why
: > "$LOG/sandbox-fails"
rm -f "$LOG/swtpm.log" "$LOG/qemu.args" "$LOG/sandbox.log"
out=$(V start win); rc=$?
rm -f "$LOG/sandbox-fails"
check start-cage-fails-exit 5 "$rc"
check_has start-cage-fails-says "$out" 'the safety cage for the virtual PC could not be built, so nothing was started: .*no permission to make a new namespace'
check_has start-cage-fails-way-out "$out" '\(--no-sandbox\) but not advised'
check start-cage-fails-no-tpm no "$([ -e "$LOG/swtpm.log" ] && echo yes || echo no)"
check start-cage-fails-no-qemu no "$([ -e "$LOG/qemu.args" ] && echo yes || echo no)"
check start-cage-fails-only-the-try 1 "$(wc -l < "$LOG/sandbox.log" | tr -d ' ')"
check start-cage-fails-nothing-left no "$(find "$RDIR/win" -mindepth 1 2>/dev/null | head -n 1 | grep -q . && echo yes || echo no)"
# the cage is a part of the layer
for gone in personal-os-sandbox bwrap; do
  P=$(without "$gone")
  out=$(env PATH="$P" timeout 25 sh "$VM" start win --dry-run 2>&1); rc=$?
  check "start-without-$gone-exit" 3 "$rc"
  check_has "start-without-$gone-says" "$out" "is not installed \\(missing: $gone\\)"
  out=$(env PATH="$P" timeout 25 sh "$VM" start win --no-sandbox --dry-run 2>&1); rc=$?
  check "start-without-$gone-no-sandbox-exit" 0 "$rc"
done
# without the cage, only when asked, and said loudly
out=$(V start win --no-sandbox --dry-run)
check_has start-no-sandbox-warns "$out" 'warning: started WITHOUT the safety cage \(--no-sandbox\)'
NSLINE=$(printf '%s\n' "$out" | tail -n 1)
check_has start-no-sandbox-plain-qemu "$NSLINE" "^personal-os-run --memory-mb 4896 qemu-system-x86_64 -name 'win' -pidfile '$RDIR/win/qemu.pid' "
check_not start-no-sandbox-no-cage-in-the-line "$NSLINE" 'personal-os-sandbox'
check_has start-no-sandbox-files-as-given "$NSLINE" "file='$VDIR/win/disk.qcow2' "
check_not start-cage-says-nothing-of-no-sandbox "$(V start win --dry-run)" 'WITHOUT'
rm -f "$LOG/sandbox.log"
start_bg win --no-sandbox
check start-no-sandbox-real-no-cage-asked no "$([ -e "$LOG/sandbox.log" ] && echo yes || echo no)"
check start-no-sandbox-real-pid-file "$RDIR/win/qemu.pid" "$(arg_after -pidfile)"
check start-no-sandbox-real-says yes "$(grep -q 'WITHOUT the safety cage' "$T/start.out" && echo yes || echo no)"
check start-no-sandbox-real-listed "win|running|4096|2" "$(timeout 25 sh "$VM" list | sed -n 's/^\(win|running|4096|2\)|.*/\1/p')"
out=$(V stop win); rc=$?
check start-no-sandbox-real-stop-exit 0 "$rc"
reap
check start-no-sandbox-real-ended 0 "$RC_REAP"
# stopped at once, without a cage: the polite signal does it; with a cage the one that cannot be refused
: > "$LOG/qemu-ignores-quit"
start_bg win --no-sandbox
PCPID=$(cat "$RDIR/win/qemu.pid")
out=$(env PERSONAL_OS_FORCE_WAIT=5 timeout 25 sh "$VM" stop win --force 2>&1); rc=$?
check stop-force-no-cage-exit 0 "$rc"
check stop-force-no-cage-pc-gone no "$(gone "$PCPID")"
reap
: > "$LOG/qemu-ignores-term"
start_bg win
PCPID=$(pcpid win)
check stop-force-cage-pc-takes-no-polite-signal yes "$(kill "$PCPID" 2>/dev/null; sleep 0.5; live "$PCPID")"
out=$(env PERSONAL_OS_FORCE_WAIT=5 timeout 25 sh "$VM" stop win --force 2>&1); rc=$?
check stop-force-cage-exit 0 "$rc"
check stop-force-cage-pc-gone no "$(gone "$PCPID")"
reap
check stop-force-cage-start-ends-killed 137 "$RC_REAP"
# a program that was killed could not take its own sockets away; the start program does
check stop-force-cage-leaves-no-socket 0 "$(find "$RDIR/win" -mindepth 1 2>/dev/null | wc -l)"
check stop-force-cage-leaves-no-cage-note no "$([ -e "$RDIR/.private/win.cage.json" ] && echo yes || echo no)"
rm -f "$LOG/qemu-ignores-quit" "$LOG/qemu-ignores-term"
# a virtual PC that is killed is not an error to tell about; one that fails is
: > "$LOG/qemu-killed-at-start"
start_bg win
reap
rm -f "$LOG/qemu-killed-at-start"
check start-killed-status 137 "$RC_REAP"
check start-killed-says-nothing-more no "$(grep -q 'ended with an error' "$T/start.out" && echo yes || echo no)"
: > "$LOG/qemu-fails-at-start"
rm -f "$LOG/settings.log"
out=$(env -u PERSONAL_OS_NO_WINDOW DISPLAY=:0 timeout 25 sh "$VM" start win 2>&1); rc=$?
rm -f "$LOG/qemu-fails-at-start"
check start-fails-from-the-menu-exit 3 "$rc"
check_has start-fails-from-the-menu-says-in-a-window "$(cat "$LOG/settings.log" 2>/dev/null)" '^ask --title Virtual PC --text the virtual PC win ended with an error \(status 3\)'
rm -f "$LOG/settings.log"
# a note of a program that is gone, or of one that is not the virtual PC, is not believed
mkdir -p "$RDIR/.private"
printf '{\n    "child-pid": %s\n}\n' "$$" > "$RDIR/.private/win.cage.json"
out=$(V stop win); rc=$?
check stale-note-stop-exit 0 "$rc"
check_has stale-note-not-running "$out" 'the virtual PC win is not running'
check stale-note-list-stopped stopped "$(timeout 25 sh "$VM" list | sed -n 's/^win|\([a-z]*\)|.*/\1/p')"
printf '{\n    "child-pid": 99999999\n}\n' > "$RDIR/.private/win.cage.json"
check stale-note-gone-process-stopped stopped "$(timeout 25 sh "$VM" list | sed -n 's/^win|\([a-z]*\)|.*/\1/p')"
start_bg win
check stale-note-start-works yes "$([ -S "$RDIR/win/qmp.sock" ] && echo yes || echo no)"
check stale-note-replaced yes "$([ "$(pcpid win)" != 99999999 ] && echo yes || echo no)"
timeout 25 sh "$VM" stop win --force >/dev/null 2>&1
reap
# links in the way of the files: the cage is given the real places, and QEMU the same ones
mkdir -p "$T/real-discs"
printf 'linked disc\n' > "$T/real-discs/linked.iso"
ln -s "$T/real-discs" "$T/discs"
ln -s "$T/data" "$T/linked-data"
out=$(env XDG_DATA_HOME="$T/linked-data" timeout 25 sh "$VM" start win --disc "$T/discs/linked.iso" --dry-run 2>&1)
QL=$(printf '%s\n' "$out" | tail -n 1)
check_has start-links-cage-disc-real-place "$QL" " --ro '$T/real-discs/linked.iso' "
check_has start-links-qemu-disc-real-place "$QL" "file='$T/real-discs/linked.iso' -device ide-cd"
check_has start-links-cage-disk-real-place "$QL" " --rw '$T/data/personal-os/vm/win/disk.qcow2' "
check_has start-links-qemu-disk-real-place "$QL" "file='$T/data/personal-os/vm/win/disk.qcow2' -device nvme"
check_has start-links-cage-variables-real-place "$QL" " --rw '$T/data/personal-os/vm/win/OVMF_VARS.fd' "
check_not start-links-none-left "$QL" 'linked-data|/discs/'
out=$(env XDG_DATA_HOME="$T/linked-data" timeout 25 sh "$VM" start win --disc "$T/discs/linked.iso" --no-sandbox --dry-run 2>&1)
check_has start-links-no-sandbox-as-given "$(printf '%s\n' "$out" | tail -n 1)" "file='$T/discs/linked.iso' -device ide-cd"
rm -f "$T/discs" "$T/linked-data"
rm -rf "${T:?}/real-discs"
# what this program has to trust is not in the folder the cage shows, and goes with the virtual PC
V create Gone >/dev/null
mkdir -p "$RDIR/.private" "$RDIR/Gone"
: > "$RDIR/.private/Gone.cage.json"
: > "$RDIR/.private/Gone.swtpm.pid"
: > "$RDIR/.private/win.cage.json.keep"
check delete-with-notes 0 "$(timeout 25 sh "$VM" delete Gone --yes >/dev/null 2>&1; echo $?)"
check delete-takes-the-cage-note no "$([ -e "$RDIR/.private/Gone.cage.json" ] && echo yes || echo no)"
check delete-takes-the-tpm-note no "$([ -e "$RDIR/.private/Gone.swtpm.pid" ] && echo yes || echo no)"
check delete-takes-the-socket-folder no "$([ -e "$RDIR/Gone" ] && echo yes || echo no)"
check delete-leaves-the-notes-of-others yes "$([ -e "$RDIR/.private/win.cage.json.keep" ] && echo yes || echo no)"
rm -f "$RDIR/.private/win.cage.json.keep" "$RDIR/.private/win.cage.json"

# ---- 7c. the real cage: the same words, the real bubblewrap, a probe in place of QEMU ---------------------------------
REALSB=$HERE/../bin/personal-os-sandbox
REALPATH=/usr/local/bin:/usr/bin:/bin
if PATH=$REALPATH bwrap --unshare-user --ro-bind / / true >/dev/null 2>&1 && command -v python3 >/dev/null 2>&1; then
  cat > "$T/probe.py" <<'PROBE'
import os, socket, sys
rd, vmdir, disc = sys.argv[1], sys.argv[2], sys.argv[3]
def can(action):
    try:
        action()
        return "yes"
    except OSError:
        return "no"
def rewrite(path):
    with open(path, "r+b") as f:
        first = f.read(1)
        f.seek(0)
        f.write(first)
rt = os.environ.get("XDG_RUNTIME_DIR", "")
def listing(path):
    try:
        return ",".join(sorted(os.listdir(path))) or "(empty)"
    except OSError:
        return "(none)"
report = []
report.append("disk-changes: " + can(lambda: rewrite(vmdir + "/disk.qcow2")))
report.append("variables-change: " + can(lambda: rewrite(vmdir + "/OVMF_VARS.fd")))
report.append("settings-visible: " + ("yes" if os.path.exists(vmdir + "/config") else "no"))
report.append("tpm-folder-visible: " + ("yes" if os.path.exists(vmdir + "/tpm") else "no"))
report.append("disc-reads: " + can(lambda: open(disc, "rb").read(4)))
report.append("disc-changes: " + can(lambda: rewrite(disc)))
report.append("home: " + listing(os.environ.get("HOME", "/nonexistent")))
report.append("session-folder: " + listing(rt))
report.append("session-vm-folder: " + listing(rt + "/personal-os-vm"))
report.append("run-folder: " + listing(rd))
report.append("network: " + ",".join(sorted(n for _, n in socket.if_nameindex())))
report.append("kvm-visible: " + ("yes" if os.path.exists("/dev/kvm") else "no"))
report.append("graphics-card-visible: " + ("yes" if os.path.exists("/dev/dri") else "no"))
report.append("other-programs: " + str(len([x for x in os.listdir("/proc") if x.isdigit()])))
for line in open("/proc/self/status"):
    if line.startswith("CapEff:"):
        report.append("powers: " + line.split()[1])
# the socket of the TPM, which was made outside, is reached
s = socket.socket(socket.AF_UNIX)
try:
    s.connect(rd + "/tpm.sock")
    s.sendall(b"ping")
    report.append("tpm-socket: " + s.recv(4).decode())
except OSError as problem:
    report.append("tpm-socket: " + str(problem))
# the control socket is made here, and reached from outside
srv = socket.socket(socket.AF_UNIX)
srv.bind(rd + "/qmp.sock")
srv.listen(1)
open(rd + "/ready", "w").close()
conn, _ = srv.accept()
conn.sendall(b"hello from inside")
conn.close()
print("\n".join(report))
PROBE
  cat > "$T/tpmsrv.py" <<'TPMSRV'
import socket, sys
s = socket.socket(socket.AF_UNIX)
s.bind(sys.argv[1])
s.listen(1)
c, _ = s.accept()
c.recv(4)
c.sendall(b"pong")
c.close()
TPMSRV
  cat > "$T/qmpcli.py" <<'QMPCLI'
import socket, sys
c = socket.socket(socket.AF_UNIX)
c.settimeout(10)
c.connect(sys.argv[1])
print(c.recv(40).decode())
QMPCLI
  real_cage() { # NAME DISC -> runs the probe in the cage that "start NAME --dry-run" asks for; the report in $T/probe.out, what the outside heard in $T/probe.heard
    _n=$1
    _dry=$(timeout 25 sh "$VM" start "$_n" --disc "$2" --dry-run 2>/dev/null | tail -n 1)
    _opts=$(printf '%s\n' "$_dry" | sed -n 's/^personal-os-run --memory-mb [0-9]* personal-os-sandbox \(.*\) --info-file .*/\1/p')
    rm -rf "${RDIR:?}/$_n"
    mkdir -p "$RDIR/$_n"
    chmod 700 "$RDIR/$_n"
    rm -f "$T/probe.out" "$T/probe.heard"
    PATH=$REALPATH python3 -I "$T/tpmsrv.py" "$RDIR/$_n/tpm.sock" > /dev/null 2>&1 &
    _tpm=$!
    _i=0
    while [ ! -S "$RDIR/$_n/tpm.sock" ] && [ "$_i" -lt 50 ]; do sleep 0.1; _i=$((_i + 1)); done
    # shellcheck disable=SC2086  # _opts is a list of words with their own quotes, for eval
    eval "PATH=$REALPATH timeout 60 sh \"$REALSB\" $_opts --ro \"$T/probe.py\" -- python3 -I \"$T/probe.py\" \"$RDIR/$_n\" \"$VDIR/$_n\" \"$2\"" > "$T/probe.out" 2> "$T/probe.err" &
    _probe=$!
    _i=0
    while [ ! -e "$RDIR/$_n/ready" ] && kill -0 "$_probe" 2>/dev/null && [ "$_i" -lt 150 ]; do sleep 0.1; _i=$((_i + 1)); done
    PATH=$REALPATH timeout 20 python3 -I "$T/qmpcli.py" "$RDIR/$_n/qmp.sock" > "$T/probe.heard" 2>&1
    wait "$_probe"
    PROBE_RC=$?
    kill "$_tpm" 2>/dev/null
    wait "$_tpm" 2>/dev/null
    rm -rf "${RDIR:?}/$_n"
    return 0
  }
  probe_says() { sed -n "s/^$1: //p" "$T/probe.out"; }
  real_cage win "$T/disc.iso"
  check real-cage-ran 0 "$PROBE_RC"
  check real-cage-disk-changes yes "$(probe_says disk-changes)"
  check real-cage-variables-change yes "$(probe_says variables-change)"
  check real-cage-settings-hidden no "$(probe_says settings-visible)"
  check real-cage-tpm-folder-hidden no "$(probe_says tpm-folder-visible)"
  check real-cage-disc-reads yes "$(probe_says disc-reads)"
  check real-cage-disc-not-changed no "$(probe_says disc-changes)"
  check real-cage-disc-really-untouched "disc" "$(cat "$T/disc.iso")"
  check real-cage-home-empty "(empty)" "$(probe_says home)"
  check real-cage-session-folder-only-the-vms "personal-os-vm" "$(probe_says session-folder)"
  check real-cage-only-its-own-folder-of-the-vms "win" "$(probe_says session-vm-folder)"
  check real-cage-private-notes-hidden "yes" "$(probe_says session-vm-folder | grep -q private && echo no || echo yes)"
  check real-cage-no-powers "0000000000000000" "$(probe_says powers)"
  check real-cage-tpm-reached pong "$(probe_says tpm-socket)"
  check real-cage-control-socket-reached-from-outside "hello from inside" "$(cat "$T/probe.heard")"
  check real-cage-graphics-card-not-given no "$(probe_says graphics-card-visible)"
  check real-cage-has-a-network-with-a-card yes "$(probe_says network | grep -q . && echo yes || echo no)"
  check real-cage-sees-few-programs yes "$([ "$(probe_says other-programs)" -le 4 ] && echo yes || echo no)"
  check real-cage-kvm-as-the-computer-has-it "$([ -e /dev/kvm ] && echo yes || echo no)" "$(probe_says kvm-visible)"
  real_cage Second "$T/other disc's.iso"
  check real-cage-second-ran 0 "$PROBE_RC"
  check real-cage-second-no-network "lo" "$(probe_says network)"
  check real-cage-second-disk-changes yes "$(probe_says disk-changes)"
  check real-cage-second-disc-reads yes "$(probe_says disc-reads)"
  check real-cage-second-the-other-pc-not-seen "Second" "$(probe_says session-vm-folder)"
else
  echo "SKIP the real cage: bubblewrap cannot make a cage here, or python3 is missing"
fi

# ---- 8. several, and listing --------------------------------------------------------------------------------------------
out=$(timeout 25 sh "$VM" list)
check list-all "Bare|stopped|4096|2
Second|stopped|8192|4
Small|stopped|1536|2
Tight|stopped|4096|2
win|stopped|4096|2" "$(printf '%s\n' "$out" | cut -d'|' -f1-4)"
check list-six-fields "Second|stopped|8192|4|disc:$T/other disc's.iso" "$(printf '%s\n' "$out" | grep '^Second|' | sed 's/^\([^|]*|[^|]*|[^|]*|[^|]*\)|[0-9]*|\(.*\)$/\1|disc:\2/')"
check_has list-size-is-a-number "$out" '^win\|stopped\|4096\|2\|[0-9]+\|'
check list-no-disc-last-field-empty "yes" "$(printf '%s\n' "$out" | grep -q '^Bare|stopped|4096|2|[0-9]*|$' && echo yes || echo no)"
mkdir -p "$VDIR/not a pc"
mkdir -p "$VDIR/bad"
printf 'RAM_MB=1\n' > "$VDIR/bad/config"
check list-skips-what-is-not-a-pc "5" "$(timeout 25 sh "$VM" list | wc -l | tr -d ' ')"
rmdir "$VDIR/not a pc"
rm -rf "${VDIR:?}/bad"
check list-nothing-yet "" "$(env XDG_DATA_HOME="$T/empty" timeout 25 sh "$VM" list)"

# ---- 9. deleting ----------------------------------------------------------------------------------------------------------
out=$(V delete Tight); rc=$?
check delete-asks-exit 2 "$rc"
check_has delete-asks-says "$out" 'this would delete the virtual PC Tight with everything in it \([0-9]+ MB\)\. Windows and what was saved in it cannot be got back\. Add --yes to do it'
check delete-asks-kept yes "$([ -d "$VDIR/Tight" ] && echo yes || echo no)"
out=$(V delete Tight --yes --dry-run); rc=$?
check delete-dry-run-exit 0 "$rc"
check_has delete-dry-run-says "$out" '^# would delete the virtual PC Tight with everything in it'
check delete-dry-run-kept yes "$([ -d "$VDIR/Tight" ] && echo yes || echo no)"
check delete-yes 0 "$(timeout 25 sh "$VM" delete Tight --yes >/dev/null 2>&1; echo $?)"
check delete-gone no "$([ -e "$VDIR/Tight" ] && echo yes || echo no)"
check delete-menu-entry-gone no "$([ -e "$T/data/applications/personal-os-vm-Tight.desktop" ] && echo yes || echo no)"
check delete-leaves-the-others yes "$([ -f "$VDIR/win/config" ] && [ -f "$T/data/applications/personal-os-vm-win.desktop" ] && echo yes || echo no)"
check delete-leaves-the-disc-file yes "$([ -f "$T/disc.iso" ] && echo yes || echo no)"
check delete-unknown 2 "$(timeout 25 sh "$VM" delete Tight --yes >/dev/null 2>&1; echo $?)"
check delete-bad-name 2 "$(timeout 25 sh "$VM" delete '../data' --yes >/dev/null 2>&1; echo $?)"
check delete-no-name 2 "$(timeout 25 sh "$VM" delete >/dev/null 2>&1; echo $?)"
check delete-bad-name-kept-the-folder yes "$([ -d "$T/data" ] && echo yes || echo no)"

# ---- 10. a disc image: made, if need be, and started -------------------------------------------------------------------
rm -rf "${VDIR:?}/windows" "$T/data/applications/personal-os-vm-windows.desktop"
out=$(V open "$T/disc.iso" --dry-run); rc=$?
check open-dry-run-exit 0 "$rc"
check_has open-dry-run-says "$out" '^# would make the virtual PC windows first, with this disc, and then start it$'
check open-dry-run-made-nothing no "$([ -e "$VDIR/windows" ] && echo yes || echo no)"
rm -f "$LOG/swtpm.log" "$LOG/qemu-img.log"
sh "$VM" open "$T/disc.iso" > "$T/start.out" 2>&1 &
BGPID=$!
n=0
while [ ! -S "$RDIR/windows/qmp.sock" ] && kill -0 "$BGPID" 2>/dev/null && [ "$n" -lt 100 ]; do sleep 0.1; n=$((n + 1)); done
check open-made-it yes "$([ -f "$VDIR/windows/config" ] && echo yes || echo no)"
check open-made-it-with-the-disc "DISC=$T/disc.iso" "$(grep '^DISC=' "$VDIR/windows/config")"
check open-started-it yes "$([ -S "$RDIR/windows/qmp.sock" ] && echo yes || echo no)"
check open-started-with-the-disc "id=cd0,if=none,media=cdrom,readonly=on,format=raw,file=$T/disc.iso" "$(args_after -drive | sed -n 4p)"
timeout 25 sh "$VM" stop windows --force >/dev/null 2>&1
reap
# a second disc goes into the same virtual PC, the first one stays kept
printf 'second\n' > "$T/two.iso"
sh "$VM" open "$T/two.iso" > "$T/start.out" 2>&1 &
BGPID=$!
n=0
while [ ! -S "$RDIR/windows/qmp.sock" ] && kill -0 "$BGPID" 2>/dev/null && [ "$n" -lt 100 ]; do sleep 0.1; n=$((n + 1)); done
check open-again-same-pc "1" "$(find "$VDIR" -mindepth 1 -maxdepth 1 -name windows | wc -l | tr -d ' ')"
check open-again-new-disc "DISC=$T/two.iso" "$(grep '^DISC=' "$VDIR/windows/config")"
check open-again-made-one-disk "1" "$(wc -l < "$LOG/qemu-img.log" | tr -d ' ')"
timeout 25 sh "$VM" stop windows --force >/dev/null 2>&1
reap
# another name
sh "$VM" open "$T/two.iso" --name Other > "$T/start.out" 2>&1 &
BGPID=$!
n=0
while [ ! -S "$RDIR/Other/qmp.sock" ] && kill -0 "$BGPID" 2>/dev/null && [ "$n" -lt 100 ]; do sleep 0.1; n=$((n + 1)); done
check open-name-made yes "$([ -f "$VDIR/Other/config" ] && echo yes || echo no)"
timeout 25 sh "$VM" stop Other --force >/dev/null 2>&1
reap
check open-missing-file 2 "$(timeout 25 sh "$VM" open "$T/nothing.iso" >/dev/null 2>&1; echo $?)"
check open-no-file 2 "$(timeout 25 sh "$VM" open >/dev/null 2>&1; echo $?)"
check open-bad-name 2 "$(timeout 25 sh "$VM" open "$T/two.iso" --name '../x' >/dev/null 2>&1; echo $?)"
check open-as-root 6 "$(env PERSONAL_OS_TEST_UID=0 timeout 25 sh "$VM" open "$T/two.iso" --name Rootless >/dev/null 2>&1; echo $?)"
check open-as-root-made-nothing no "$([ -e "$VDIR/Rootless" ] && echo yes || echo no)"
# the layer is off: nothing is made
echo off > "$T/root/var/lib/personal-os/modules/windows-pc"
check open-switched-off 3 "$(timeout 25 sh "$VM" open "$T/two.iso" --name Never >/dev/null 2>&1; echo $?)"
check open-switched-off-made-nothing no "$([ -e "$VDIR/Never" ] && echo yes || echo no)"
echo on > "$T/root/var/lib/personal-os/modules/windows-pc"

# ---- 11. started from the menu: windows instead of messages ---------------------------------------------------------------
rm -f "$LOG/settings.log"
echo 0 > "$LOG/settings-answer"
out=$(env -u PERSONAL_OS_NO_WINDOW DISPLAY=:0 PATH="$(without qemu-img)" PERSONAL_OS_WINDOW=1 timeout 25 sh "$VM" start win 2>&1); rc=$?
check window-missing-exit 3 "$rc"
sleep 0.3
check_has window-missing-opens-the-apps-page "$(cat "$LOG/settings.log" 2>/dev/null)" '^apps$'
rm -f "$LOG/settings.log"
out=$(env -u PERSONAL_OS_NO_WINDOW DISPLAY=:0 timeout 25 sh "$VM" start Nothing 2>&1); rc=$?
check window-error-exit 2 "$rc"
check_has window-error-says-it-in-a-window "$(cat "$LOG/settings.log" 2>/dev/null)" '^ask --title Virtual PC --text there is no virtual PC called Nothing'
rm -f "$LOG/settings.log"
# memory is short: a question; "start anyway" starts, anything else does not
echo 0 > "$LOG/settings-answer"
out=$(env -u PERSONAL_OS_NO_WINDOW DISPLAY=:0 PERSONAL_OS_MEMINFO="$T/meminfo-low" timeout 25 sh "$VM" start win --dry-run 2>&1); rc=$?
check window-low-memory-dry-run-says-in-words 5 "$rc"
rm -f "$LOG/settings.log"
start_bg_window() {
  rm -f "$T/start.out" "$LOG/qemu.args"
  env -u PERSONAL_OS_NO_WINDOW DISPLAY=:0 PERSONAL_OS_MEMINFO="$T/meminfo-low" sh "$VM" start win > "$T/start.out" 2>&1 &
  BGPID=$!
  _n=0
  while [ ! -S "$RDIR/win/qmp.sock" ] && kill -0 "$BGPID" 2>/dev/null && [ "$_n" -lt 50 ]; do sleep 0.1; _n=$((_n + 1)); done
}
start_bg_window
check_has window-low-memory-asks "$(cat "$LOG/settings.log" 2>/dev/null)" '^ask --warning --title Memory is short --text Only 1953 MB of memory is free, and this virtual PC wants 4096 MB for itself and about 1 GB more'
check_has window-low-memory-asks-buttons "$(cat "$LOG/settings.log" 2>/dev/null)" '--ok Start anyway --cancel Do not start$'
check window-low-memory-yes-starts yes "$([ -S "$RDIR/win/qmp.sock" ] && echo yes || echo no)"
timeout 25 sh "$VM" stop win --force >/dev/null 2>&1
reap
rm -f "$LOG/settings.log"
echo 1 > "$LOG/settings-answer"
start_bg_window
reap
check window-low-memory-no-exit 5 "$RC_REAP"
check window-low-memory-no-does-not-start no "$([ -S "$RDIR/win/qmp.sock" ] && echo yes || echo no)"
rm -f "$LOG/settings-answer"

# ---- 12. what the file itself says ------------------------------------------------------------------------------------------------
check source-never-calls-sudo 0 "$(grep -v '^ *#' "$VM" | grep 'sudo' | grep -vc 'Turn it on in Settings')"
check source-runs-as-the-user 1 "$(grep -c '^refuse_root() {' "$VM")"
check source-closes-the-window-without-pulling-the-plug 1 "$(grep -c 'window-close=off' "$VM")"
check source-qmp-only-a-local-socket 1 "$(grep -c -- '-qmp unix:' "$VM")"
check source-no-qmp-over-the-network 0 "$(grep -c -- '-qmp tcp' "$VM")"
check source-no-eval-of-settings 0 "$(grep -n 'eval' "$VM" | grep -c 'cfg_\|C_DISC\|C_DRIVERS')"
check source-umask 1 "$(grep -c '^umask 077$' "$VM")"
check source-no-shared-folder-for-sockets 0 "$(grep -v '^ *#' "$VM" | grep -c '/tmp')"

printf '%s passed, %s failed\n' "$PASS" "$FAIL"
[ "$FAIL" -eq 0 ]
