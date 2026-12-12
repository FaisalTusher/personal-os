#!/bin/sh
# installer-check.sh - the installer's page about drives and its disk step, in Debian 13's real installer.
#
# Run inside Debian 13 (as root, in the cloud's throw-away container) with these installed: calamares,
# calamares-settings-debian, python3, python3-yaml, fdisk, dosfstools, e2fsprogs, util-linux, xvfb, xdotool, imagemagick
# and the libraries of Qt's X11 platform. It touches no disk: the installer sees an empty computer.
#
#   A. the disk step on plain files with the real partition and file system tools, and Debian's own "mount"
#      and "fstab" steps fed with what it leaves (installer-step-check.py);
#   B. the build's own hook that turns Debian's installer settings into ours, run on Debian's real files;
#   C. the real installer, started on a virtual screen with only the page about drives and our step, shown
#      the disks of a made-up computer: the page is looked at (pictures), its controls are clicked, and the
#      installer's own log says what the page chose and what the step did with it.
#
# The page is shown a made-up computer whose disks have names that no real computer has (a cloud machine has a
# disk called nvme0n1 or sda of its own, which the step would find in its list of the real disks). Nothing is ever
# written to a disk: the container has no device files, the test refuses to press Install when the disk it
# chose exists on this machine, and the step has to say that the disk is not there.
#
# Output: lines that start with "PASS" or "FAIL", the pictures (PICTURE-BEGIN ... PICTURE-END, see
# desktop/tests/layout-check.sh), and the installer's log lines. Exit status 1 when a check failed.
set -u

REPO=${REPO:-$(cd "$(dirname "$0")/../.." && pwd)}
CHROOT=$REPO/image/config/includes.chroot
STEP=$CHROOT/usr/lib/calamares/modules/personal-os-disk
FAILS=0
LOG=/tmp/calamares.out

pass() { echo "PASS $*"; }
fail() { echo "FAIL $*"; FAILS=$((FAILS + 1)); }
step() { echo; echo "=== $*"; }

picture() { # NAME FILE
  echo "PICTURE-BEGIN $1 $(identify -format '%wx%h' "$2")"
  base64 -w 76 "$2"
  echo "PICTURE-END"
}

shot() { # NAME
  DISPLAY=:99 import -window root "/tmp/$1.png" 2>/dev/null && picture "$1" "/tmp/$1.png"
}

# the made-up computer's disks, as the page offers them: a name for each that no real computer has
PRETEND_BEST=/dev/nvme7n7
PRETEND_NAMES='s#/dev/nvme0n1#/dev/nvme7n7#g; s#/dev/sda#/dev/sdy#g; s#/dev/sdb#/dev/sdz#g'

ORIGIN_X=0
ORIGIN_Y=0
calibrate() { # where on the screen is the page? Move the pointer twice; the page says where it is within itself each time
  DISPLAY=:99 xdotool mousemove 700 400
  sleep 1
  DISPLAY=:99 xdotool mousemove 740 440
  sleep 1
  there=$(grep 'personal-os: pointer' "$LOG" | tail -n 1 | sed 's/.*pointer //')
  case $there in
    [0-9]*,[0-9]*)
      ORIGIN_X=$((740 - ${there%,*}))
      ORIGIN_Y=$((440 - ${there#*,}))
      pass "the page's place on the screen is known ($ORIGIN_X,$ORIGIN_Y)"
      ;;
    *) fail "the page does not say where the pointer is within it (got: ${there:-nothing})" ;;
  esac
}

where() { # NAME -> "x y" on the screen, the middle of the control that the page named in its last "places" line
  grep 'personal-os: places' "$LOG" | tail -n 1 | tr ' ' '\n' | grep "^$1=" | tail -n 1 | sed 's/^[a-z]*=//' |
    awk -F, -v ox="$ORIGIN_X" -v oy="$ORIGIN_Y" '{ if (NF == 4) printf "%d %d", ox + $1 + $3 / 2, oy + $2 + $4 / 2 }'
}

click() { # NAME
  spot=$(where "$1")
  if [ -z "$spot" ]; then fail "no place known for $1"; return 1; fi
  # shellcheck disable=SC2086
  set -- $spot
  DISPLAY=:99 xdotool mousemove "$1" "$2" click 1
  sleep 1
  DISPLAY=:99 xdotool mousemove 700 500   # away from the control, so it does not stay in its hover look
}

last_choice() { grep 'personal-os: drives chosen' "$LOG" | tail -n 1 | sed 's/.*personal-os: //'; }
choice_file() { tr '\n' ' ' < /run/personal-os-install/choice.ini 2>/dev/null; }   # what the page left for the step

step "A. the disk step: real tools, Debian's own later steps"
python3 "$REPO/desktop/tests/installer-step-check.py" "$STEP/main.py" || FAILS=$((FAILS + 1))

step "B. the build's hooks on Debian's own installer files"
cp -R "$CHROOT/etc/calamares/." /etc/calamares/
mkdir -p /usr/lib/calamares/modules
cp -R "$STEP" /usr/lib/calamares/modules/
cp /etc/calamares/settings.conf /tmp/settings.debian
cp /etc/calamares/modules/welcome.conf /tmp/welcome.debian
echo "--- what Debian's steps require before them (before the hooks), and the boot loader step's descriptor:"
python3 "$REPO/desktop/tests/installer-requirements.py" --report
cat /usr/lib/x86_64-linux-gnu/calamares/modules/bootloader/module.desc 2>&1 | head -n 20
for hook in 5150-personal-os-installer 5160-personal-os-installer-look 5165-personal-os-installer-drives; do
  if sh "$REPO/image/config/hooks/live/$hook.hook.chroot"; then pass "hook $hook"; else fail "hook $hook"; fi
done
echo "--- what Debian's steps require before them (after the hook):"
if python3 "$REPO/desktop/tests/installer-requirements.py"; then
  pass "no step of the installer requires the partition step any more"
else
  fail "a step of the installer still requires the partition step"
fi
echo "--- Debian's pages and steps, and ours:"
grep -v '^[[:space:]]*#' /etc/calamares/settings.conf | grep -v '^[[:space:]]*$' | tr '\n' ' ' | cut -c 1-900; echo
echo "--- the first page's checks:"
grep -v '^[[:space:]]*#' /etc/calamares/modules/welcome.conf | grep -v '^[[:space:]]*$' | tr '\n' ' ' | cut -c 1-400; echo
# the hook must also stop when Debian's file is not in the form it knows
cp /tmp/settings.debian /tmp/odd.conf
sed -i '/^  - partition$/d' /tmp/odd.conf
cp /etc/calamares/settings.conf /tmp/settings.ours
cp /tmp/odd.conf /etc/calamares/settings.conf
if sh "$REPO/image/config/hooks/live/5165-personal-os-installer-drives.hook.chroot" 2>/dev/null; then
  fail "the hook goes on when Debian's file has no partition page"
else
  pass "the hook stops when Debian's file has no partition page"
fi
cp /tmp/settings.ours /etc/calamares/settings.conf

step "C. the real installer, with the page about drives"
python3 - <<'PY'
import re
text = open("/etc/calamares/settings.conf", encoding="utf-8").read()
# only the page about drives and our step: the other pages need a network, time zones and a keyboard
text = re.sub(r"(^- show:\n)(?:  - .*\n)+", r"\1  - notesqml@drives\n", text, flags=re.M)
text = re.sub(r"(^- exec:\n)(?:  - .*\n)+", r"\1  - personal-os-disk\n", text, flags=re.M)
text = text.replace("prompt-install: true", "prompt-install: false")
open("/etc/calamares/settings.conf", "w", encoding="utf-8").write(text)
PY
mkdir -p /run/personal-os-install
python3 "$STEP/main.py" --qml --sample | sed "$PRETEND_NAMES" > /run/personal-os-install/disks.qml
if head -n 3 /run/personal-os-install/disks.qml | grep -q 'import QtQuick'; then pass "the disks' data file was written"; else fail "the disks' data file"; fi

Xvfb :99 -screen 0 1280x800x24 >/tmp/xvfb.log 2>&1 &
XVFB=$!
sleep 3
export DISPLAY=:99 QT_QUICK_BACKEND=software QT_QPA_PLATFORM=xcb
calamares -d >"$LOG" 2>&1 &
CAL=$!
i=0
while [ "$i" -lt 90 ] && ! grep -q 'personal-os: places' "$LOG"; do sleep 1; i=$((i + 1)); done
sleep 2
if grep -q 'personal-os: places' "$LOG"; then pass "the page opened and reported its places (after $i s)"; else fail "the page did not open (after $i s)"; fi
echo "--- the installer's words about the page, its files and its modules:"
grep -i -E 'qml|drives|notes|personal-os|module|error|warn|fail' "$LOG" | grep -v -i 'translation\|locale' | head -n 60 | cut -c 1-260
echo "--- the windows on the screen:"
xwininfo -root -tree 2>/dev/null | grep -E '^ +0x' | head -n 12
shot installer-1-first

echo "--- what the page chose at first: $(last_choice)"
calibrate
# the page must not have made the installer complain about it
if grep -E 'drives\.qml|notesqml' "$LOG" | grep -i -E 'error|cannot|not a type|unavailable|binding loop|TypeError|ReferenceError|is not installed' >/dev/null; then
  fail "the installer complained about the page: $(grep -E 'drives\.qml|notesqml' "$LOG" | grep -i -E 'error|cannot|not a type|unavailable|binding loop|TypeError|ReferenceError|is not installed' | head -n 3 | tr '\n' ' ')"
else
  pass "the installer made no complaint about the page"
fi
case $(last_choice) in
  *"$PRETEND_BEST"*"D 1"*) pass "the best disk is chosen at first, with a drive D" ;;
  *) fail "the first choice is not the internal disk with a drive D: $(last_choice)" ;;
esac
echo "--- the file the page left for the step: $(choice_file)"
case $(choice_file) in
  *"[drives]"*"device=$PRETEND_BEST"*"diskSize=256060514304"*"secondDrive=true"*) pass "the page left its first choice in the file (with the disk's size)" ;;
  *) fail "the page left no usable choice in the file: $(choice_file)" ;;
esac
click toggle; shot installer-2-without-d
case $(last_choice) in *"D 0 GB"*) pass "the switch takes drive D away" ;; *) fail "the switch did not take drive D away: $(last_choice)" ;; esac
case $(choice_file) in *"secondDrive=false"*) pass "the file follows the switch" ;; *) fail "the file did not follow the switch: $(choice_file)" ;; esac
click toggle; click minus; click minus; shot installer-3-smaller-c
case $(last_choice) in *"D 1"*) pass "drive D is back after the switch is pressed again" ;; *) fail "drive D is not back: $(last_choice)" ;; esac
case $(choice_file) in *"secondDrive=true"*) pass "the file follows the switch again" ;; *) fail "the file did not follow the switch again: $(choice_file)" ;; esac
size_before=$(choice_file | sed -n 's/.*systemGiB=\([0-9]*\).*/\1/p')
click plus; click plus; click plus
shot installer-4-bigger-c
echo "--- what the page chose at last: $(last_choice)"
echo "--- the file the page left for the step: $(choice_file)"
size_after=$(choice_file | sed -n 's/.*systemGiB=\([0-9]*\).*/\1/p')
if [ -n "$size_before" ] && [ -n "$size_after" ] && [ "$size_after" -eq $((size_before + 15)) ]; then
  pass "three presses of the plus button made drive C 15 GB bigger in the file ($size_before to $size_after)"
else
  fail "the file did not follow the size buttons (before: ${size_before:-none}, after: ${size_after:-none})"
fi
ls -la /run/personal-os-install

step "the installer's own window and buttons"
xdotool search --onlyvisible --name '.' 2>/dev/null | while read -r w; do echo "$w $(xdotool getwindowname "$w" 2>/dev/null) $(xdotool getwindowgeometry "$w" 2>/dev/null | tr '\n' ' ')"; done | head -n 12

step "pressing Install (the step must say that the disk it was told about is not there)"
# Never on a disk that exists: the made-up disk must be the one in the page's file and must not be on this machine.
CHOSEN=$(sed -n 's/^device=//p' /run/personal-os-install/choice.ini 2>/dev/null | head -n 1)
if [ "$CHOSEN" != "$PRETEND_BEST" ] || [ -e "$CHOSEN" ] || [ -e "/sys/block/${CHOSEN#/dev/}" ]; then
  fail "Install is not pressed: the disk in the page's file (${CHOSEN:-none}) is not the made-up one, or it exists on this machine"
else
  WIN=$(xdotool search --onlyvisible --class calamares 2>/dev/null | head -n 1)
  echo "the installer's window: ${WIN:-none}"
  if [ -n "$WIN" ]; then xdotool windowfocus "$WIN" 2>/dev/null; fi
  xdotool key alt+i
  i=0
  while [ "$i" -lt 10 ] && ! grep -q 'disk step:' "$LOG"; do sleep 1; i=$((i + 1)); done
  if ! grep -q 'disk step:' "$LOG" && [ -n "$WIN" ]; then
    # the key did not do it: press the button that is at the lower right of the window
    eval "$(xdotool getwindowgeometry --shell "$WIN")"
    echo "the key did not start the work; pressing the button at the window's lower right ($X,$Y $WIDTH x $HEIGHT)"
    DISPLAY=:99 xdotool mousemove $((X + WIDTH - 127)) $((Y + HEIGHT - 19)) click 1
    i=0
    while [ "$i" -lt 10 ] && ! grep -q 'disk step:' "$LOG"; do sleep 1; i=$((i + 1)); done
  fi
  sleep 2
  shot installer-5-after-install
  grep -E 'disk step|Starting job|personal-os-disk|ERROR|Installation' "$LOG" | tail -n 20 | cut -c 1-300
  if grep -q "disk step: The disk you chose ($CHOSEN) is not in this computer any more" "$LOG"; then
    pass "the step ran, read the page's choice and refused a disk that is not there"
  elif grep -q 'disk step: The page about drives was not filled in' "$LOG"; then
    fail "the step ran but found no choice in the page's file"
  else
    fail "the step did not run (or did not say what it should)"
  fi
  if grep -E 'disk step: (wipefs|sfdisk|mkfs|umount|swapoff|mdadm|dmsetup)' "$LOG" >/dev/null; then
    fail "the step started to work on a disk that is not there"
  else
    pass "the step did not start any work on the disk that is not there"
  fi
fi

kill "$CAL" 2>/dev/null
sleep 2

step "D. the real installer with all its pages and steps, as the build leaves them (the first build with the page about drives stopped here)"
# Nothing is cut out of the sequence this time. A step that needs another step before it, a step that cannot be
# loaded or a page that is not there makes the installer stop at once, with a window that says so.
cp /tmp/settings.ours /etc/calamares/settings.conf
rm -f /run/personal-os-install/choice.ini
: > "$LOG"
calamares -d >"$LOG" 2>&1 &
CAL=$!
i=0
while [ "$i" -lt 90 ] && ! grep -q 'Starting\|ViewManager\|initFailed' "$LOG" 2>/dev/null; do sleep 1; i=$((i + 1)); done
sleep 15
echo "--- the installer's errors (if any) after its start:"
grep -E 'ERROR' "$LOG" | head -n 20 | cut -c 1-260
if grep -E 'initFailed|failed modules|before it in sequence|could not be loaded|Bad main script|Error while loading|unable to load' "$LOG" >/dev/null; then
  fail "the installer did not start with all its steps: $(grep -E 'initFailed|failed modules|before it in sequence|could not be loaded|Bad main script|Error while loading|unable to load' "$LOG" | head -n 3 | tr '\n' ' ' | cut -c 1-400)"
elif kill -0 "$CAL" 2>/dev/null; then
  pass "the installer started with all its pages and steps and is running"
else
  fail "the installer is not running after its start"
fi
shot installer-6-all-pages
# on to the page about drives: Next three times (welcome, location, keyboard)
WIN=$(xdotool search --onlyvisible --class calamares 2>/dev/null | head -n 1)
n=0
while [ "$n" -lt 3 ]; do
  if [ -n "$WIN" ]; then DISPLAY=:99 xdotool windowfocus "$WIN" 2>/dev/null; fi
  DISPLAY=:99 xdotool key alt+n
  n=$((n + 1))
  sleep 6
done
shot installer-7-on-the-drives-page
if ! kill -0 "$CAL" 2>/dev/null; then
  fail "the installer stopped while going on to the page about drives"
elif grep -E 'ERROR|initFailed|failed modules' "$LOG" >/dev/null; then
  fail "the installer reported an error on the way to the page about drives: $(grep -E 'ERROR|initFailed|failed modules' "$LOG" | head -n 2 | tr '\n' ' ' | cut -c 1-300)"
else
  pass "the installer went on through its first pages ($n presses of Next) without an error"
fi

kill "$CAL" 2>/dev/null
kill "$XVFB" 2>/dev/null

step "E. what Debian's later steps read (only printed: for reading, nothing is judged here)"
M=/usr/lib/x86_64-linux-gnu/calamares/modules
echo "--- the helper of the step bootloader-config"
sed -n '1,70p' /usr/share/calamares/helpers/calamares-bootloader-config 2>&1 | cut -c 1-200
echo "--- bootloader/main.py: install_grub and run"
awk '/^def install_grub/{p=1} /^def install_secureboot/{p=0} p' "$M/bootloader/main.py" | cut -c 1-200
awk '/^def run\(/{p=1} p' "$M/bootloader/main.py" | head -n 90 | cut -c 1-200
echo "--- grubcfg/main.py: run"
awk '/^def run\(/{p=1} p' "$M/grubcfg/main.py" | head -n 80 | cut -c 1-200
echo "--- the descriptors of the steps in the sequence"
for n in mount unpackfs fstab bootloader grubcfg initramfscfg initramfs luksbootkeyfile machineid; do
  printf '%s: ' "$n"; grep -v '^#' "$M/$n/module.desc" 2>&1 | tr '\n' ' '; echo
done

echo
echo "installer-check: $FAILS failed"
[ "$FAILS" = 0 ]
