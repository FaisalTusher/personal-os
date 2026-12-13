#!/bin/sh
# session-check.sh - the desktop of a laptop that was updated: does it come up with its taskbar?
#
#   sh desktop/tests/session-check.sh [--out DIR] [--install-share] [--wait SECONDS] [--only NAME]
#
# What the other checks never did: start the whole desktop the way a person's login starts it (labwc, which runs the
# start-up list ~/.config/labwc/autostart of the person's own home folder), on a computer that is like a laptop (it has a
# battery and a screen that says how big it is, which gives it a larger scale), in a home folder that an OLDER version
# made. In versions 0.3.2 and 0.3.3 the program that watches the battery signalled the taskbar while it started, a signal
# ends a program that does not listen for it yet, and every laptop came up with a wallpaper and a pointer and no taskbar; a
# virtual PC has no battery, so the tests of the image never saw it, and no test had an old home folder under the new software.
#
# Each session below is a desktop of its own (labwc without a screen, the real programs of this tree on its path, a made-up
# folder of power sources, the real wlr-randr telling a 14 inch laptop's size), started, left alone for --wait seconds (12)
# after its taskbar first showed, looked at (is the taskbar running? is it drawn? is the larger scale of a laptop in use? does
# the battery watch run?) and stopped:
#   old-NN-...   one for each set of the desktop's own files that a version shipped (desktop/tests/data/old-homes): the
#                software of this tree starts over the home folder of an older version. The sets from before the look program
#                (their start-up list does not start it) are from versions that had no way to update; they are named and left out.
#   current      the files of this tree, and the next login in the same home folder
#   no-battery   the files of this tree, on a computer without a battery and with no scale (a virtual PC)
#   early-poke   the real program that tells the taskbar to look again is run over and over, from before the taskbar exists
#                until two seconds after it showed: the taskbar must live
#   early-end    something ends the taskbar as it starts: the start-up list must start it again (it looks once more after 6 s)
#   break-...    the checks above CAN fail: with the start-up list of version 0.3.3 (no second look) a program that signals every
#                new taskbar at once (the way the battery program of 0.3.2 and 0.3.3 did, but within a few thousandths of a second
#                of the taskbar's start, so that it does not depend on how fast the computer is), a taskbar that is ended, and the
#                real battery program of version 0.3.3 (desktop/tests/data/old-programs) each leave a desktop without a taskbar,
#                and the check must say so (the last one depends on the speed of the computer: it is counted when it happens)
# It prints "ok NAME" or "FAIL NAME: ..." for each, keeps a picture of every screen in --out, and exits 1 when anything failed.
#
# Needs: labwc waybar grim wlr-randr dbus-run-session pgrep pkill python3 with PIL (the measuring: LAYOUT_MEASURE_PYTHON).
# --install-share puts the pictures and themes of the image into /usr/share (for a throw-away machine only).
# Changes nothing else outside the --out folder and its own temporary folder; stops only the programs it started.
set -u

HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)
INC=$REPO/image/config/includes.chroot
OLD=$HERE/data/old-homes
OLDPROG=$HERE/data/old-programs
MEASURE_PYTHON=${LAYOUT_MEASURE_PYTHON:-/usr/bin/python3}
WAIT=12
OUT=
INSTALL=0
ONLY=
while [ $# -gt 0 ]; do
  case $1 in
    --out) OUT=$2; shift ;;
    --install-share) INSTALL=1 ;;
    --wait) WAIT=$2; shift ;;
    --only) ONLY=$2; shift ;;
    *) echo "session-check.sh: unknown option: $1" >&2; exit 2 ;;
  esac
  shift
done
[ -n "$OUT" ] || OUT=$(mktemp -d)
mkdir -p "$OUT"
# the private folders (runtime, home folders) are kept outside the folder of the results
SCRATCH=$(mktemp -d)

for tool in labwc waybar grim wlr-randr dbus-run-session pgrep pkill python3; do
  command -v "$tool" >/dev/null 2>&1 || { echo "session-check.sh: $tool is needed" >&2; exit 2; }
done

if [ "$INSTALL" -eq 1 ]; then
  mkdir -p /usr/share/personal-os /usr/share/themes/PersonalOS /usr/share/personal-os/look /usr/share/personal-os/themes
  cp -a "$INC/usr/share/personal-os/." /usr/share/personal-os/
  cp -a "$INC/usr/share/themes/PersonalOS/." /usr/share/themes/PersonalOS/
  cp -a "$INC/usr/share/icons/hicolor/." /usr/share/icons/hicolor/ 2>/dev/null
  cp "$REPO"/desktop/data/look/*.in /usr/share/personal-os/look/
  cp "$REPO"/desktop/data/themes/*.theme /usr/share/personal-os/themes/
fi

echo "versions: $(labwc --version 2>&1 | head -n 1); $(waybar --version 2>&1 | head -n 1);" \
     "$(dpkg-query -W -f='${Package} ${Version}; ' libgtk-layer-shell0 libwlroots-0.18 libwlroots-0.19 2>/dev/null)"

# ---- the programs of this tree on a path of their own, and the stand-ins ---------------------------------
BIN=$SCRATCH/bin
mkdir -p "$BIN"
for f in "$REPO"/desktop/bin/* "$REPO"/launcher/bin/*; do
  [ -f "$f" ] && ln -sf "$f" "$BIN/$(basename "$f")"
done
# what a session does not need and would only make unsteady: the picture on the wall (a black screen is easy to read), the
# lock timer, the notices, the offer to add a browser (it looks for the network)
for p in swaybg swayidle makoctl personal-os-browser; do rm -f "${BIN:?}/$p"; printf '#!/bin/sh\nexit 0\n' > "$BIN/$p"; chmod +x "$BIN/$p"; done
# the real wlr-randr, which tells that the screen is as big as the panel of a 14 inch laptop (a screen without a size of its
# own, as a made-up one is, gets no scale)
cat > "$BIN/randr-laptop" <<'EOT'
#!/bin/sh
if [ $# -eq 0 ]; then
  wlr-randr | sed -e '/^  Physical size:/d' -e 's/^  Enabled:/  Physical size: 220x124 mm\n  Enabled:/'
else
  exec wlr-randr "$@"
fi
EOT
chmod +x "$BIN/randr-laptop"
# the same programs, with the battery program of version 0.3.3 in place of the one of this tree
BIN_OLD=$SCRATCH/bin-old
mkdir -p "$BIN_OLD"
cp -a "$BIN/." "$BIN_OLD/"
rm -f "${BIN_OLD:?}/personal-os-battery"
cp "$OLDPROG/personal-os-battery-0.3.3" "$BIN_OLD/personal-os-battery"
chmod 755 "$BIN_OLD/personal-os-battery"

# a laptop's power sources: a battery (63 per cent, going down) and its charger (not connected)
make_power() { # DIR
  mkdir -p "$1/BAT0" "$1/ACAD"
  for kv in type=Battery present=1 status=Discharging capacity=63 capacity_level=Normal energy_now=29800000 energy_full=47300000 \
            energy_full_design=51400000 power_now=9120000 voltage_now=11600000 voltage_min_design=11580000 technology=Li-poly \
            cycle_count=211 model_name=Primary manufacturer=HP scope=System; do
    echo "${kv#*=}" > "$1/BAT0/${kv%%=*}"
  done
  echo Mains > "$1/ACAD/type"
  echo 0 > "$1/ACAD/online"
}

# what a picture of the screen says about the bottom band: the share (per cent) of it that is not black, and the number of
# light pixels (the pictures and letters of the taskbar). The wall of a session is black, so a band that is all black is a
# screen without a taskbar.
cat > "$SCRATCH/measure.py" <<'MEASURE_END'
import sys
from PIL import Image
im = Image.open(sys.argv[1]).convert("RGB")
w, h = im.size
band = im.crop((0, h - 80, w, h))
px = band.load()
panel = lit = 0
for y in range(band.size[1]):
    for x in range(band.size[0]):
        top = max(px[x, y])
        panel += top > 10
        lit += top > 150
print(panel * 100 // (band.size[0] * band.size[1]), lit)
MEASURE_END

# a program that does what the battery program of 0.3.2 and 0.3.3 did, only quicker and always: it signals every program called
# waybar (the number given, SIGRTMIN+N) as soon as it can see one, for the first 150 ms of its life
cat > "$SCRATCH/sender.py" <<'SENDER_END'
import os
import signal
import sys
import time

number = int(sys.argv[1])
seconds = float(sys.argv[2])
sig = signal.SIGRTMIN + number
first = {}
end = time.time() + seconds
while time.time() < end:
    now = time.time()
    for name in os.listdir("/proc"):
        if not name.isdigit():
            continue
        try:
            with open("/proc/%s/comm" % name) as f:
                comm = f.read().strip()
            if comm != "waybar":
                continue
            seen = first.setdefault(name, now)
            if now - seen < 0.15:
                os.kill(int(name), sig)
        except OSError:
            pass
SENDER_END

# ---- one session ---------------------------------------------------------------------------------------
cat > "$SCRATCH/inner.sh" <<'EOT'
#!/bin/sh
# runs inside the private session bus: the window manager (which runs the person's start-up list), and the looking
sessions_pids() { # the processes that have the runtime folder of this session in their environment
  for _d in /proc/[0-9]*; do
    _p=${_d#/proc/}
    [ "$_p" = "$$" ] && continue
    if [ -r "$_d/environ" ] && tr '\0' '\n' < "$_d/environ" 2>/dev/null | grep -qx "XDG_RUNTIME_DIR=$XDG_RUNTIME_DIR"; then
      printf '%s\n' "$_p"
    fi
  done
}
taskbars() { # the taskbars of this session
  for _p in $(pgrep -x waybar 2>/dev/null); do
    if [ -r "/proc/$_p/environ" ] && tr '\0' '\n' < "/proc/$_p/environ" 2>/dev/null | grep -qx "XDG_RUNTIME_DIR=$XDG_RUNTIME_DIR"; then
      printf '%s\n' "$_p"
    fi
  done
}
labwc -C "$HOME/.config/labwc" > "$S_OUT/labwc-$S_LABEL.log" 2>&1 &
LABWC=$!
i=0
while [ "$i" -lt 200 ] && [ ! -S "$XDG_RUNTIME_DIR/wayland-0" ]; do sleep 0.1; i=$((i + 1)); done
export WAYLAND_DISPLAY=wayland-0
start=$(date +%s)
# what acts on the taskbar from the start (before it exists) or at its first moment
case $S_EARLY in
  poke) ( n=0; while [ ! -e "$XDG_RUNTIME_DIR/poke-stop" ]; do personal-os-rail-poke 9; n=$((n + 1)); done; echo "$n" > "$S_OUT/$S_LABEL.pokes" ) & ;;
  plain) python3 "$S_SENDER" 9 "$S_WAIT" & ;;
esac
# the taskbar's first moment (a session that never shows one is given 30 s, one in which a program ends every new taskbar
# at once 8 s). A session that ends the taskbar at the first moment looks often; the others look now and then, so that the
# looking does not slow the start of the desktop.
if [ "$S_EARLY" = end ]; then nap=0.005; else nap=0.2; fi
if [ "$S_EARLY" = plain ]; then limit=8; else limit=30; fi
while [ -z "$(taskbars)" ] && [ "$(( $(date +%s) - start ))" -lt "$limit" ]; do sleep "$nap"; done
seen=$(date +%s)
if [ -n "$(taskbars)" ]; then
  echo "the taskbar was first seen $(( seen - start )) s after the window manager" > "$S_OUT/$S_LABEL.first"
else
  echo "no taskbar was seen in $(( seen - start )) s" > "$S_OUT/$S_LABEL.first"
fi
case $S_EARLY in
  end) kill -KILL $(taskbars) 2>/dev/null ;;
  poke) sleep 2; : > "$XDG_RUNTIME_DIR/poke-stop" ;;
esac
# leave it alone until the time is up
while [ "$(( $(date +%s) - seen ))" -lt "$S_WAIT" ]; do sleep 0.2; done
echo "taskbars=$(taskbars | wc -l)" > "$S_OUT/$S_LABEL.facts"
echo "watch=$(for _p in $(pgrep -f 'personal-os-battery watch' 2>/dev/null); do tr '\0' '\n' < "/proc/$_p/environ" 2>/dev/null | grep -qx "XDG_RUNTIME_DIR=$XDG_RUNTIME_DIR" && echo "$_p"; done | wc -l)" >> "$S_OUT/$S_LABEL.facts"
echo "scale=$(wlr-randr 2>/dev/null | sed -n 's/^  Scale: //p' | head -n 1)" >> "$S_OUT/$S_LABEL.facts"
grim "$S_OUT/session-$S_LABEL.png" >/dev/null 2>&1
# stop what this session started, and nothing else
kill "$LABWC" 2>/dev/null
sleep 0.5
for _p in $(sessions_pids); do kill "$_p" 2>/dev/null; done
wait 2>/dev/null
exit 0
EOT

PASSED=0
FAILED=0
check() { # name expected actual
  if [ "$2" = "$3" ]; then
    PASSED=$((PASSED + 1))
    echo "ok $1"
  else
    FAILED=$((FAILED + 1))
    echo "FAIL $1:"
    echo "  expected: $2"
    echo "  actual:   $3"
  fi
}

# session LABEL HOME BATTERY(yes|no) EARLY(none|poke|plain|end) [BIN-FOLDER]
#   -> the files LABEL.facts and session-LABEL.png in $OUT, and for the checks: DRAWN (yes|no), SCALED (yes|no), and what the
#      session said about itself in FACT_TASKBARS, FACT_WATCH and FACT_SCALE
session() {
  _label=$1; _home=$2; _battery=$3; _early=$4; _bin=${5:-$BIN}
  _run=$SCRATCH/run-$_label
  rm -rf "${_run:?}" "$SCRATCH/power-$_label"
  mkdir -p "$_run" && chmod 700 "$_run"
  _power=
  if [ "$_battery" = yes ]; then
    _power=$SCRATCH/power-$_label
    make_power "$_power"
  fi
  # a computer with a battery is a laptop and has a screen that says how big it is (the scale follows from it)
  if [ "$_battery" = yes ]; then _randr=$BIN/randr-laptop; else _randr=wlr-randr; fi
  env -i HOME="$_home" PATH="$_bin:/usr/bin:/bin:/usr/local/bin" LANG=C.UTF-8 XDG_RUNTIME_DIR="$_run" XDG_SESSION_TYPE=wayland \
    XDG_CURRENT_DESKTOP=labwc:wlroots WLR_BACKENDS=headless WLR_RENDERER=pixman WLR_LIBINPUT_NO_DEVICES=1 WLR_HEADLESS_OUTPUTS=1 \
    PERSONAL_OS_VIRTUAL=no PERSONAL_OS_LOOK_ALLOW_ROOT=1 PERSONAL_OS_RANDR="$_randr" \
    PERSONAL_OS_LOOK_TEMPLATES="$REPO/desktop/data/look" PERSONAL_OS_LOOK_THEMES="$REPO/desktop/data/themes" \
    PERSONAL_OS_SKEL="$INC/etc/skel" PERSONAL_OS_STOCK_LIST="$INC/usr/share/personal-os/skel-stock.list" \
    ${_power:+PERSONAL_OS_POWER_SUPPLY_DIR="$_power"} \
    S_LABEL="$_label" S_OUT="$OUT" S_WAIT="$WAIT" S_EARLY="$_early" S_SENDER="$SCRATCH/sender.py" \
    setsid dbus-run-session -- sh "$SCRATCH/inner.sh" > "$OUT/inner-$_label.log" 2>&1
  DRAWN=no
  PANEL=0; LIT=0
  if [ -s "$OUT/session-$_label.png" ]; then
    _m=$("$MEASURE_PYTHON" "$SCRATCH/measure.py" "$OUT/session-$_label.png")
    PANEL=${_m%% *}; LIT=${_m##* }
    # a taskbar fills the band along the bottom with its own colour and has some light pictures on it
    if [ "${PANEL:-0}" -ge 30 ] && [ "${LIT:-0}" -ge 40 ]; then DRAWN=yes; fi
  fi
  FACT_TASKBARS=$(sed -n 's/^taskbars=//p' "$OUT/$_label.facts" 2>/dev/null)
  FACT_WATCH=$(sed -n 's/^watch=//p' "$OUT/$_label.facts" 2>/dev/null)
  FACT_SCALE=$(sed -n 's/^scale=//p' "$OUT/$_label.facts" 2>/dev/null)
  SCALED=no
  case ${FACT_SCALE:-none} in none|1|1.0|1.000000) ;; *) SCALED=yes ;; esac
  _pokes=; [ -s "$OUT/$_label.pokes" ] && _pokes="; the taskbar was told to look again $(cat "$OUT/$_label.pokes") times"
  echo "  [$_label: $(cat "$OUT/$_label.first" 2>/dev/null)$_pokes; at the end ${FACT_TASKBARS:-no} taskbar(s), the bottom band $PANEL% filled" \
       "with $LIT light pixels (drawn: $DRAWN), scale ${FACT_SCALE:-none}]"
}

new_home() { # HOME FILES-FOLDER
  rm -rf "${1:?}"
  mkdir -p "$1/.config/labwc"
  cp -a "$2/." "$1/.config/labwc/"
}

# the files of the home folder of every older version, in the order of the list
for folder in "$OLD"/[0-9]*; do
  [ -d "$folder" ] || continue
  name=$(basename "$folder")
  label=old-$name
  if [ -n "$ONLY" ] && [ "$ONLY" != "$label" ]; then continue; fi
  if ! grep -q 'personal-os-look' "$folder/autostart"; then
    echo "skip $label: its start-up list does not start the look program (a version from before updates existed: nothing can update it)"
    continue
  fi
  new_home "$SCRATCH/home-$label" "$folder"
  session "$label" "$SCRATCH/home-$label" yes none
  check "$label-taskbar-runs" 1 "${FACT_TASKBARS:-none}"
  check "$label-taskbar-is-drawn" "yes" "$DRAWN"
  check "$label-laptop-scale-is-in-use" "yes" "$SCALED"
  check "$label-battery-watch-runs" 1 "${FACT_WATCH:-none}"
  # the update's own files over the person's own copy of an old version: the copies that nobody changed are replaced
  check "$label-start-up-list-is-the-new-one" "same" "$(cmp -s "$SCRATCH/home-$label/.config/labwc/autostart" "$INC/etc/skel/.config/labwc/autostart" && echo same || echo different)"
  check "$label-nothing-is-left-aside" "" "$(find "$SCRATCH/home-$label/.config/labwc" -name '*personal-os-new' | tr '\n' ' ')"
  check "$label-taskbar-has-the-battery-button" "yes" "$(grep -q '"custom/battery"' "$SCRATCH/home-$label/.config/waybar/config" 2>/dev/null && echo yes || echo no)"
done

# the files of this tree, and the next login in the same home folder
if [ -z "$ONLY" ] || [ "$ONLY" = current ]; then
  new_home "$SCRATCH/home-current" "$INC/etc/skel/.config/labwc"
  session current "$SCRATCH/home-current" yes none
  check "current-taskbar-runs" 1 "${FACT_TASKBARS:-none}"
  check "current-taskbar-is-drawn" "yes" "$DRAWN"
  check "current-laptop-scale-is-in-use" "yes" "$SCALED"
  check "current-battery-watch-runs" 1 "${FACT_WATCH:-none}"
  session current-again "$SCRATCH/home-current" yes none
  check "current-the-next-login-taskbar-runs" 1 "${FACT_TASKBARS:-none}"
  check "current-the-next-login-taskbar-is-drawn" "yes" "$DRAWN"
fi

# a computer without a battery and without a scale (a virtual PC): as before
if [ -z "$ONLY" ] || [ "$ONLY" = no-battery ]; then
  new_home "$SCRATCH/home-no-battery" "$INC/etc/skel/.config/labwc"
  session no-battery "$SCRATCH/home-no-battery" no none
  check "no-battery-taskbar-runs" 1 "${FACT_TASKBARS:-none}"
  check "no-battery-taskbar-is-drawn" "yes" "$DRAWN"
  check "no-battery-no-watch" 0 "${FACT_WATCH:-none}"
fi

# the taskbar is told to look again, over and over, from the moment it exists: it must live
if [ -z "$ONLY" ] || [ "$ONLY" = early-poke ]; then
  new_home "$SCRATCH/home-early-poke" "$INC/etc/skel/.config/labwc"
  session early-poke "$SCRATCH/home-early-poke" yes poke
  check "early-poke-taskbar-runs" 1 "${FACT_TASKBARS:-none}"
  check "early-poke-taskbar-is-drawn" "yes" "$DRAWN"
fi

# something ends the taskbar as it starts: the start-up list starts it again
if [ -z "$ONLY" ] || [ "$ONLY" = early-end ]; then
  new_home "$SCRATCH/home-early-end" "$INC/etc/skel/.config/labwc"
  session early-end "$SCRATCH/home-early-end" yes end
  check "early-end-taskbar-is-started-again" 1 "${FACT_TASKBARS:-none}"
  check "early-end-taskbar-is-drawn" "yes" "$DRAWN"
fi

# the checks above can fail: the start-up list of version 0.3.3 with a program that signals every new taskbar at once, with the
# taskbar ended, and with the real battery program of version 0.3.3
if [ -z "$ONLY" ] || [ "$ONLY" = break ]; then
  last=
  for d in "$OLD"/16-*; do last=$d; done           # the set of version 0.3.3: the start-up list that has no second look at the taskbar
  new_home "$SCRATCH/home-break" "$last"
  session break-signals-at-once "$SCRATCH/home-break" yes plain
  check "break-signals-to-a-new-taskbar-end-it-and-the-check-sees-it" "0 no" "${FACT_TASKBARS:-none} $DRAWN"
  new_home "$SCRATCH/home-break2" "$last"
  session break-ended "$SCRATCH/home-break2" yes end
  check "break-an-ended-taskbar-stays-gone-with-the-start-up-list-of-0.3.3" "0 no" "${FACT_TASKBARS:-none} $DRAWN"
  # the signal of the old program is one signal at a moment that depends on the speed of the computer: up to three tries
  gone=no
  for try in 1 2 3; do
    new_home "$SCRATCH/home-break3" "$last"
    session "break-the-battery-program-of-0.3.3-$try" "$SCRATCH/home-break3" yes none "$BIN_OLD"
    if [ "${FACT_TASKBARS:-none}" = 0 ] && [ "$DRAWN" = no ]; then gone=yes; break; fi
  done
  if [ "$gone" = yes ]; then
    check "break-the-battery-program-of-0.3.3-leaves-no-taskbar-as-on-the-laptop" "yes" "$gone"
  else
    echo "note break-the-battery-program-of-0.3.3: the taskbar lived in all 3 tries (on this computer its signal came after the"
    echo "     taskbar listened for it); it is not counted"
  fi
fi

echo "$PASSED passed, $FAILED failed"
rm -rf "${SCRATCH:?}"
[ "$FAILED" -eq 0 ]
