#!/bin/sh
# layout-check.sh - the real rail and window manager, without a screen: where do windows go?
#
#   sh desktop/tests/layout-check.sh [--variants "zone margin"] [--size 800x600] [--out DIR] [--install-share]
#
# Starts the window manager (labwc, without a screen) and the rail (waybar) with the files that
# personal-os-look makes, opens a window of its own (one loud colour) in a few ways - a plain one, one that
# is bigger than the screen, one made full size, and after the size of the screen was changed - takes a picture
# of the screen each time, and says whether the window is beside the rail or under it. Each way of keeping
# room for the rail (see layout-probe.py, "patch") is tried in a desktop of its own.
#
# Needs: labwc waybar grim wlr-randr dbus-run-session python3 with gi (Gtk 3) and PIL.
# --install-share puts the pictures and themes of the image into /usr/share (for a throw-away machine only).
# Changes nothing else outside the --out folder (a new temporary folder when not given); stops only the
# programs it started.
set -u

HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)
PROBE=$HERE/layout-probe.py
# the program that reads the pictures needs PIL, the one that opens the window needs gi; they can be two programs
MEASURE_PYTHON=${LAYOUT_MEASURE_PYTHON:-/usr/bin/python3}
VARIANTS="current"
SIZE=800x600
OUT=
INSTALL=0
while [ $# -gt 0 ]; do
  case $1 in
    --variants) VARIANTS=$2; shift ;;
    --size) SIZE=$2; shift ;;
    --out) OUT=$2; shift ;;
    --install-share) INSTALL=1 ;;
    *) echo "layout-check.sh: unknown option: $1" >&2; exit 2 ;;
  esac
  shift
done
[ -n "$OUT" ] || OUT=$(mktemp -d)
mkdir -p "$OUT"
INC=$REPO/image/config/includes.chroot

for tool in labwc waybar grim wlr-randr dbus-run-session python3; do
  command -v "$tool" >/dev/null 2>&1 || { echo "layout-check.sh: $tool is needed" >&2; exit 2; }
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

STUBS=$OUT/stubs
mkdir -p "$STUBS"
for p in swayidle pkill makoctl labwc swaybg; do printf '#!/bin/sh\nexit 0\n' > "$STUBS/$p"; chmod +x "$STUBS/$p"; done

DESK=
stop_desktop() {
  # the window manager and the rail of this desktop, found by the folder of their own files (so that no other
  # window manager or rail is touched)
  if [ -n "$DESK" ]; then
    for p in $(pgrep -f "labwc -C $DESK/.config/labwc" 2>/dev/null) $(pgrep -f "waybar -c $DESK/.config" 2>/dev/null); do
      kill "$p" 2>/dev/null
    done
    sleep 1
  fi
  DESK=
}
trap stop_desktop EXIT INT TERM

make_home() { # HOME
  rm -rf "${1:?}"
  mkdir -p "$1/.config/personal-os"
  cp -R "$INC/etc/skel/.config/." "$1/.config/"
  env -i HOME="$1" PATH="$STUBS:/usr/bin:/bin" LANG=C.UTF-8 PERSONAL_OS_LOOK_ALLOW_ROOT=1 \
    PERSONAL_OS_LOOK_TEMPLATES="$REPO/desktop/data/look" PERSONAL_OS_LOOK_THEMES="$REPO/desktop/data/themes" \
    PERSONAL_OS_DEFAULT_WALLPAPER=/usr/share/personal-os/wallpaper.jpg \
    /usr/bin/python3 "$REPO/desktop/bin/personal-os-look" apply --force >/dev/null 2>&1
}

# bars_seen NAME -> how often the rail has said that it was set up for the screen
bars_seen() { grep -c "Bar configured" "$OUT/waybar-$1.log" 2>/dev/null || true; }

# set_size NAME SIZE: change the size of the screen and wait until the rail has taken notice
set_size() {
  _before=$(bars_seen "$1")
  wlr-randr --output HEADLESS-1 --custom-mode "$2" >/dev/null 2>&1
  i=0
  while [ "$i" -lt 30 ] && [ "$(bars_seen "$1")" -le "$_before" ]; do sleep 0.5; i=$((i + 1)); done
  sleep 2
}

start_desktop() { # NAME HOME
  cat > "$2/.config/labwc/autostart" <<EOT
#!/bin/sh
waybar -c $2/.config/waybar/config -s $2/.config/waybar/style.css >$OUT/waybar-$1.log 2>&1 &
EOT
  chmod +x "$2/.config/labwc/autostart"
  : > "$OUT/waybar-$1.log"
  export XDG_RUNTIME_DIR=$OUT/run-$1
  rm -rf "$XDG_RUNTIME_DIR"; mkdir -p "$XDG_RUNTIME_DIR" && chmod 700 "$XDG_RUNTIME_DIR"
  export WLR_BACKENDS=headless WLR_RENDERER=pixman WLR_LIBINPUT_NO_DEVICES=1 WLR_HEADLESS_OUTPUTS=1
  export XDG_SESSION_TYPE=wayland HOME="$2" XDG_CONFIG_HOME="$2/.config" GTK_OVERLAY_SCROLLING=0
  DESK=$2
  setsid dbus-run-session -- labwc -C "$2/.config/labwc" > "$OUT/labwc-$1.log" 2>&1 &
  i=0
  while [ "$i" -lt 40 ] && [ ! -S "$XDG_RUNTIME_DIR/wayland-0" ]; do sleep 0.5; i=$((i + 1)); done
  export WAYLAND_DISPLAY=wayland-0
  # the rail first, then the size of the screen (a screen that changes while the rail starts is another matter)
  i=0
  while [ "$i" -lt 40 ] && [ "$(bars_seen "$1")" -lt 1 ]; do sleep 0.5; i=$((i + 1)); done
  sleep 1
  set_size "$1" "$SIZE"
}

# look NAME LABEL PROBE-OPTIONS...: open the probe window, take a picture, say where it is
look() {
  _v=$1; _label=$2; shift 2
  /usr/bin/python3 "$PROBE" window "$@" --seconds 30 >"$OUT/probe.log" 2>&1 &
  _p=$!
  sleep "${SETTLE:-4}"
  grim "$OUT/$_v-$_label.png" 2>/dev/null
  kill "$_p" 2>/dev/null; wait "$_p" 2>/dev/null
  _line=$("$MEASURE_PYTHON" "$PROBE" measure "$OUT/$_v-$_label.png" 2>&1)
  _rail=$(printf '%s' "$_line" | sed -n 's/.*rail=[0-9]*\.\.\([0-9]*\).*/\1/p')
  _left=$(printf '%s' "$_line" | sed -n 's/.*probe=\([0-9]*\)\.\..*/\1/p')
  if [ -z "$_left" ]; then _verdict="NO WINDOW SEEN"
  elif [ -z "$_rail" ]; then _verdict="NO RAIL SEEN"
  elif [ "$_left" -le "$_rail" ]; then _verdict="UNDER THE RAIL"
  else _verdict=ok; fi
  printf '%-8s %-12s %s -> %s\n' "$_v" "$_label" "$_line" "$_verdict"
  case $_verdict in ok) ;; *) BAD=$((BAD + 1)) ;; esac
}

BAD=0
for V in $VARIANTS; do
  H=$OUT/home-$V
  make_home "$H"
  /usr/bin/python3 "$PROBE" patch "$V" "$H" || exit 2
  start_desktop "$V" "$H"
  look "$V" plain
  look "$V" big --size 900x700
  look "$V" maximised --maximize
  set_size "$V" 1024x768
  look "$V" after-1024
  set_size "$V" "$SIZE"
  look "$V" back
  if [ "$BAD" -gt 0 ]; then
    echo "--- $V: the last lines of the window manager's and the rail's messages"
    tail -n 6 "$OUT/labwc-$V.log" | cut -c 1-200
    tail -n 6 "$OUT/waybar-$V.log" | cut -c 1-200
  fi
  stop_desktop
done
echo "layout-check: $BAD picture(s) where the window was not beside the rail (pictures: $OUT)"
[ "$BAD" -eq 0 ]
