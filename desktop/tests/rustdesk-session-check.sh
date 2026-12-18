#!/bin/sh
# rustdesk-session-check.sh - RustDesk on the desktop's own window manager: does its window show where a person opens it?
#
#   sh desktop/tests/rustdesk-session-check.sh [--out DIR] [--wait SECONDS] [--no-apt]
#
# rustdesk-helper-check.sh opened RustDesk on a plain X screen (Xvfb). A person opens it on the desktop of Personal OS: labwc, a
# window manager for Wayland, which runs programs for X through XWayland, on a screen that the window manager itself makes (here:
# no real screen, WLR_BACKENDS=headless, a software renderer, the way menu-check.sh starts it). This puts RustDesk in with the real
# set-up program of this tree (launcher/bin/personal-os-add-rustdesk), then runs three desktops, one after the other, each started
# like a login starts it (labwc runs the start-up list ~/.config/labwc/autostart of the person's home folder), with RustDesk
# started by that list:
#   wayland   RustDesk as it is when nothing is said (GTK picks Wayland itself where a Wayland screen is there)
#   x11       RustDesk told to use X (GDK_BACKEND=x11), which goes through XWayland
#   x11-soft  the same, and told to draw in software (LIBGL_ALWAYS_SOFTWARE=1), as the check on the plain X screen did
# and after --wait seconds (40) looks: does the program run, which windows does the window manager list (wlrctl), what does a
# picture of the screen (grim) show (how many colours: a window that stays empty has few), what did the program say, how much
# memory do its processes use. The pictures are printed in the log between PICTURE-BEGIN NAME and PICTURE-END NAME (base64 of a
# PNG; desktop/tests/exe-apps-check.sh prints its pictures the same way).
# NOT tried here: the background service (a container has no init system), being controlled from another computer (the part that
# needs the screen of this desktop to be shared through a service that the image does not have), a real connection.
#
# It is for a cloud container that is thrown away afterwards (the Desktop check runs it): it installs packages, makes a user and
# puts RustDesk in. Needs root. Exit codes: 0 it ran (the answer is in the output), 2 bad usage, 5 the tools could not be installed
# or the set-up program failed, 6 not run as root.

set -u

OUT=/tmp/rustdesk-session
WAIT=40
NOAPT=0
USAGE="Usage: sh rustdesk-session-check.sh [--out DIR] [--wait SECONDS] [--no-apt]"

while [ $# -gt 0 ]; do
  case $1 in
    --out) [ $# -ge 2 ] || { echo "$USAGE" >&2; exit 2; }; OUT=$2; shift ;;
    --wait) [ $# -ge 2 ] || { echo "$USAGE" >&2; exit 2; }; WAIT=$2; shift ;;
    --no-apt) NOAPT=1 ;;
    -h|--help) echo "$USAGE"; exit 0 ;;
    *) echo "$USAGE" >&2; exit 2 ;;
  esac
  shift
done
case $WAIT in ''|*[!0-9]*) echo "$USAGE" >&2; exit 2 ;; esac

if [ "$(id -u)" -ne 0 ]; then
  echo "rustdesk-session-check: run it as root, in a container that is thrown away (it installs packages and makes a user)" >&2
  exit 6
fi

REPO=$(cd "$(dirname "$0")/../.." && pwd -P)
HELPER=${RUSTDESK_HELPER:-$REPO/launcher/bin/personal-os-add-rustdesk}
BIN=${RUSTDESK_BIN:-/usr/bin/rustdesk}

say() { printf '%s\n' "$*"; }
section() { printf '\n== %s\n' "$*"; }

picture() { # FILE NAME -> the picture in the log, and how many colours it has
  [ -s "$1" ] || { say "(no picture of $2)"; return 0; }
  command -v identify >/dev/null 2>&1 && say "picture $2: $(identify -format '%k colours' "$1" 2>/dev/null) (a window that stays empty has few)"
  echo "PICTURE-BEGIN $2"
  base64 "$1"
  echo "PICTURE-END $2"
}

mkdir -p "$OUT"
chmod 755 "$OUT"

if [ "$NOAPT" -eq 0 ]; then
  section "the tools of this check"
  apt-get -o Acquire::Retries=5 update >/dev/null 2>&1
  if ! apt-get -o Acquire::Retries=5 install -y --no-install-recommends labwc xwayland grim wlrctl dbus-bin dbus-daemon procps \
      imagemagick libgl1-mesa-dri libglx-mesa0 libegl1 fonts-dejavu-core ca-certificates util-linux >"$OUT/apt-tools.log" 2>&1; then
    tail -n 5 "$OUT/apt-tools.log"
    say "RUSTDESK-SESSION: NOT RUN - the tools could not be installed"
    exit 5
  fi
  say "done: labwc $(labwc --version 2>&1 | head -n 1), wlrctl, grim, xwayland"
fi

section "RustDesk, put in by the set-up program of this tree"
sh "$HELPER" --yes >"$OUT/helper.log" 2>&1 </dev/null
HRC=$?
say "exit status: $HRC; the package: $(dpkg-query -W -f='${db:Status-Status} ${Version}' rustdesk 2>/dev/null)"
if [ "$HRC" -ne 0 ] || [ ! -x "$BIN" ]; then
  tail -n 8 "$OUT/helper.log" | cut -c 1-240
  say "RUSTDESK-SESSION: NOT RUN - RustDesk was not put in"
  exit 5
fi

id tester >/dev/null 2>&1 || useradd -m -s /bin/sh tester
UIDT=$(id -u tester)

# one_session NAME ENVWORDS: a desktop of its own (labwc without a screen, as the user tester), started like a login, with RustDesk
# started by its start-up list with ENVWORDS (words for env, possibly none); looked at after WAIT seconds; stopped. Sets
# S_RUNS (yes/no), S_WINDOWS, S_COLOURS, S_MEMORY.
one_session() {
  _name=$1; _envwords=$2
  _home=/home/tester-$_name
  _run=/tmp/xdg-$_name
  rm -rf "${_home:?}" "${_run:?}"
  mkdir -p "$_home/.config/labwc" "$_run" "$OUT/$_name"
  cat > "$_home/.config/labwc/autostart" <<ASEOF
#!/bin/sh
# wait (up to 20 s) until the window manager has told its X screen's name, then start RustDesk like a person's menu does
i=0
while [ -z "\${DISPLAY:-}" ] && [ \$i -lt 20 ]; do sleep 1; i=\$((i + 1)); done
echo "autostart: DISPLAY=\${DISPLAY:-none} WAYLAND_DISPLAY=\${WAYLAND_DISPLAY:-none}" > "$OUT/$_name/autostart.log"
env $_envwords $BIN > "$OUT/$_name/rustdesk.log" 2>&1 &
ASEOF
  chmod +x "$_home/.config/labwc/autostart"
  : > "$OUT/$_name/labwc.log"
  chown -R tester "$_home" "$_run" "$OUT/$_name"
  chmod 700 "$_run"
  su tester -c "cd /tmp && env HOME=$_home XDG_RUNTIME_DIR=$_run XDG_CONFIG_HOME=$_home/.config XDG_SESSION_TYPE=wayland WLR_BACKENDS=headless WLR_RENDERER=pixman WLR_LIBINPUT_NO_DEVICES=1 WLR_HEADLESS_OUTPUTS=1 LANG=C.UTF-8 NO_AT_BRIDGE=1 setsid dbus-run-session -- labwc -C $_home/.config/labwc > $OUT/$_name/labwc.log 2>&1 &" >/dev/null 2>&1
  _i=0
  while [ "$_i" -lt 60 ] && [ ! -S "$_run/wayland-0" ]; do sleep 0.5; _i=$((_i + 1)); done
  if [ ! -S "$_run/wayland-0" ]; then
    say "the window manager made no screen:"
    tail -n 6 "$OUT/$_name/labwc.log" | cut -c 1-200
    S_RUNS=no; S_WINDOWS=; S_COLOURS=; S_MEMORY=; return 0
  fi
  sleep "$WAIT"
  _pids=$(pgrep -u "$UIDT" -f "^$BIN|/usr/share/rustdesk/rustdesk" 2>/dev/null | tr '\n' ' ')
  if [ -n "$_pids" ]; then S_RUNS=yes; else S_RUNS=no; fi
  S_WINDOWS=$(su tester -c "env XDG_RUNTIME_DIR=$_run WAYLAND_DISPLAY=wayland-0 wlrctl toplevel list" 2>&1 | head -n 5 | tr '\n' ';' | cut -c 1-300)
  su tester -c "env XDG_RUNTIME_DIR=$_run WAYLAND_DISPLAY=wayland-0 grim $OUT/$_name/screen.png" >/dev/null 2>&1
  if command -v identify >/dev/null 2>&1 && [ -s "$OUT/$_name/screen.png" ]; then
    S_COLOURS=$(identify -format '%k' "$OUT/$_name/screen.png" 2>/dev/null)
  else
    S_COLOURS=
  fi
  S_MEMORY=0
  for _p in $(pgrep -u "$UIDT" -f "/usr/share/rustdesk|/usr/lib/rustdesk|^$BIN" 2>/dev/null); do
    _rss=$(awk '/^VmRSS:/ { print $2 }' "/proc/$_p/status" 2>/dev/null)
    case $_rss in ''|*[!0-9]*) ;; *) S_MEMORY=$((S_MEMORY + _rss / 1024)) ;; esac
  done
  # stop what this session started, by its folder: the window manager, then what it started
  for _p in $(pgrep -u "$UIDT" -f "labwc -C $_home/.config/labwc" 2>/dev/null); do kill "$_p" 2>/dev/null; done
  sleep 2
  for _p in $(pgrep -u "$UIDT" -f "/usr/share/rustdesk|^$BIN" 2>/dev/null); do kill "$_p" 2>/dev/null; done
  sleep 1
}

for spec in "wayland|" "x11|GDK_BACKEND=x11" "x11-soft|GDK_BACKEND=x11 LIBGL_ALWAYS_SOFTWARE=1"; do
  name=${spec%%|*}; envwords=${spec#*|}
  section "desktop '$name': RustDesk started with: ${envwords:-nothing special}"
  one_session "$name" "$envwords"
  say "autostart said: $(cat "$OUT/$name/autostart.log" 2>/dev/null)"
  say "RustDesk runs after $WAIT seconds: $S_RUNS"
  say "windows the window manager lists: ${S_WINDOWS:-none}"
  say "memory of its processes: ${S_MEMORY:-0} MB"
  say "colours in the picture of the screen: ${S_COLOURS:-not counted}"
  say "what it said (the last 6 lines):"
  tail -n 6 "$OUT/$name/rustdesk.log" 2>/dev/null | cut -c 1-200
  picture "$OUT/$name/screen.png" "rustdesk-session-$name"
  eval "R_$(printf '%s' "$name" | tr -c 'a-z0-9' '_')=\"\$S_RUNS|\${S_COLOURS:-?}\""
done

section "result"
# shellcheck disable=SC2154
say "wayland: $R_wayland; x11: $R_x11; x11-soft: $R_x11_soft  (runs|colours of the picture)"
say "NOT tried here: the background service (a container has no init system), being controlled from another computer, a real connection."
say "RUSTDESK-SESSION: done - look at the pictures"
exit 0
