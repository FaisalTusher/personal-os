#!/bin/sh
# layout-check.sh - the real rail and window manager, without a screen: where do windows go?
#
#   sh desktop/tests/layout-check.sh [--variants "zone margin"] [--size 800x600] [--out DIR] [--install-share]
#                                    [--browser] [--restart]
#
# Starts the window manager (labwc, without a screen) and the rail (waybar) with the files that
# personal-os-look makes, opens a window of its own (one loud colour) in a few ways - a plain one, one that
# is bigger than the screen, one made full size, and after the size of the screen was changed - takes a picture
# of the screen each time, and says whether the window is beside the rail or under it. Each way of keeping
# room for the rail (see layout-probe.py, "patch") is tried in a desktop of its own.
#   --restart   also: the rail is stopped and started again (as the look tool does) with windows open
#   --browser   also: the web browser's own window, started in the ways a person starts it
#   --screen    also: the program that changes the size of the screen (personal-os-screen), with the real wlr-randr
#   --buttons   also: does the web browser draw the window buttons that the look asks for? (needs --browser)
#   --launcher  also: the Start menu, with the real launcher (fuzzel): is its window about half as big as the one of
#               before version 0.2.6, at the bottom of the screen, beside the rail and not on it, and does the
#               power button's short list stay in the middle? (also: does the launcher accept the file the look makes?)
#   --clock     also: the clock of the rail in each of its four designs (the Clock page of Settings), with the rail at the
#               left, the bottom (a bar: the way it comes), the top (a bar) and the right of the screen. The look tool itself makes each change, as Settings does it,
#               in this desktop (with the real pkill and rail program: that is how the rail starts again), and each
#               part of the clock gets a loud colour, so that a picture says what is drawn and where. Runs last.
#
# Needs: labwc waybar grim wlr-randr dbus-run-session python3 with gi (Gtk 3) and PIL (--browser: chromium; --launcher: fuzzel).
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
RESTART=0
BROWSER=0
SCREEN=0
BUTTONS=0
LAUNCHER=0
CLOCK=0
while [ $# -gt 0 ]; do
  case $1 in
    --variants) VARIANTS=$2; shift ;;
    --size) SIZE=$2; shift ;;
    --out) OUT=$2; shift ;;
    --install-share) INSTALL=1 ;;
    --restart) RESTART=1 ;;
    --browser) BROWSER=1 ;;
    --screen) SCREEN=1 ;;
    --buttons) BUTTONS=1 ;;
    --launcher) LAUNCHER=1 ;;
    --clock) CLOCK=1 ;;
    *) echo "layout-check.sh: unknown option: $1" >&2; exit 2 ;;
  esac
  shift
done
[ -n "$OUT" ] || OUT=$(mktemp -d)
mkdir -p "$OUT"
# the private folders (runtime, browser profiles) are kept outside the folder of the results: a program that
# collects the results afterwards, as another user, could not read them
SCRATCH=$(mktemp -d)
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

# the rail of this desktop, whichever way it was started: the process ids of the "waybar" programs that have the runtime
# folder of the desktop (a rail that the look tool started has no file names on its command line)
rail_pids() {
  for _rp in $(pgrep -x waybar 2>/dev/null); do
    if [ -r "/proc/$_rp/environ" ] && tr '\0' '\n' < "/proc/$_rp/environ" | grep -qx "XDG_RUNTIME_DIR=${XDG_RUNTIME_DIR:-none}"; then
      printf '%s\n' "$_rp"
    fi
  done
}

DESK=
stop_desktop() {
  # the window manager and the rail of this desktop, found by the folder of their own files (so that no other
  # window manager or rail is touched)
  if [ -n "$DESK" ]; then
    for p in $(pgrep -f "labwc -C $DESK/.config/labwc" 2>/dev/null) $(pgrep -f "waybar -c $DESK/.config" 2>/dev/null) $(rail_pids); do
      kill "$p" 2>/dev/null
    done
    sleep 1
  fi
  DESK=
}
cleanup() {
  stop_desktop
  if [ -n "${SCRATCH:-}" ] && [ -d "$SCRATCH" ]; then rm -rf "${SCRATCH:?}"; fi
}
trap cleanup EXIT INT TERM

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
  export XDG_RUNTIME_DIR=$SCRATCH/run-$1
  rm -rf "$XDG_RUNTIME_DIR"; mkdir -p "$XDG_RUNTIME_DIR" && chmod 700 "$XDG_RUNTIME_DIR"
  export WLR_BACKENDS=headless WLR_RENDERER=pixman WLR_LIBINPUT_NO_DEVICES=1 WLR_HEADLESS_OUTPUTS=1
  export XDG_SESSION_TYPE=wayland HOME="$2" XDG_CONFIG_HOME="$2/.config" GTK_OVERLAY_SCROLLING=0
  # the cloud computer is a virtual one, and the screen program would give its small screen a roomy size: these
  # pictures are made at the sizes that the checks ask for (the program has its own checks for the virtual case)
  export PERSONAL_OS_VIRTUAL=no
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

# snap NAME LABEL: a picture of the screen, and where the window is in it
snap() {
  _v=$1; _label=$2
  grim "$OUT/$_v-$_label.png" 2>/dev/null
  _line=$("$MEASURE_PYTHON" "$PROBE" measure "$OUT/$_v-$_label.png" 2>&1)
  _rail=$(printf '%s' "$_line" | sed -n 's/.*rail=[0-9]*\.\.\([0-9]*\).*/\1/p')
  _left=$(printf '%s' "$_line" | sed -n 's/.*probe=\([0-9]*\)\.\..*/\1/p')
  # a rail that is a bar along the bottom or the top of the screen (the way it comes): its side and its rows
  _bar=$(printf '%s' "$_line" | sed -n 's/.*bar=\([a-z]*\):\([0-9]*\)\.\.\([0-9]*\).*/\1 \2 \3/p')
  _top=$(printf '%s' "$_line" | sed -n 's/.*probe=[0-9]*\.\.[0-9]*,\([0-9]*\)\.\..*/\1/p')
  _bottom=$(printf '%s' "$_line" | sed -n 's/.*probe=[0-9]*\.\.[0-9]*,[0-9]*\.\.\([0-9]*\).*/\1/p')
  if [ -z "$_left" ]; then _verdict="NO WINDOW SEEN"
  elif [ -n "$_bar" ]; then
    set -- $_bar
    if [ "$1" = bottom ] && [ "$_bottom" -ge "$2" ]; then _verdict="UNDER THE RAIL"
    elif [ "$1" = top ] && [ "$_top" -le "$3" ]; then _verdict="UNDER THE RAIL"
    else _verdict=ok; fi
  elif [ -z "$_rail" ]; then _verdict="NO RAIL SEEN"
  elif [ "$_left" -le "$_rail" ]; then _verdict="UNDER THE RAIL"
  else _verdict=ok; fi
  printf '%-8s %-14s %s -> %s\n' "$_v" "$_label" "$_line" "$_verdict"
  case $_verdict in ok) ;; *) BAD=$((BAD + 1)) ;; esac
}

# look NAME LABEL PROBE-OPTIONS...: open the probe window, take a picture, say where it is
look() {
  _v=$1; _label=$2; shift 2
  /usr/bin/python3 "$PROBE" window "$@" --seconds 30 >"$OUT/probe.log" 2>&1 &
  _p=$!
  sleep "${SETTLE:-4}"
  snap "$_v" "$_label"
  kill "$_p" 2>/dev/null; wait "$_p" 2>/dev/null
}

# the rail told to read its files again (what personal-os-look does when the rail's files changed: the signal
# SIGUSR2); waits until it has said that it is set up again
reload_rail() { # NAME HOME
  _before=$(bars_seen "$1")
  for p in $(pgrep -f "waybar -c $2/.config" 2>/dev/null); do kill -USR2 "$p" 2>/dev/null; done
  i=0
  while [ "$i" -lt 30 ] && [ "$(bars_seen "$1")" -le "$_before" ]; do sleep 0.5; i=$((i + 1)); done
  sleep 2
}

# the window manager told to read its files again (what personal-os-look does when the window theme changed)
reconfigure_rail() { # NAME HOME
  for p in $(pgrep -f "labwc -C $2/.config/labwc" 2>/dev/null); do kill -HUP "$p" 2>/dev/null; done
  sleep 4
}

# the rail stopped, and started again from nothing (with the message bus address of the session that it had)
restart_rail() { # NAME HOME
  _before=$(bars_seen "$1")
  _old=$(pgrep -f "waybar -c $2/.config" 2>/dev/null | head -n 1)
  _bus=
  if [ -n "$_old" ] && [ -r "/proc/$_old/environ" ]; then
    _bus=$(tr '\0' '\n' < "/proc/$_old/environ" | sed -n 's/^DBUS_SESSION_BUS_ADDRESS=//p')
  fi
  for p in $(pgrep -f "waybar -c $2/.config" 2>/dev/null); do kill "$p" 2>/dev/null; done
  sleep 1
  env DBUS_SESSION_BUS_ADDRESS="$_bus" waybar -c "$2/.config/waybar/config" -s "$2/.config/waybar/style.css" >>"$OUT/waybar-$1.log" 2>&1 &
  i=0
  while [ "$i" -lt 30 ] && [ "$(bars_seen "$1")" -le "$_before" ]; do sleep 0.5; i=$((i + 1)); done
  sleep 2
}

# after_rail_change NAME HOME HOW: windows that are open while the rail is told to start again, and new ones after it
after_rail_change() {
  _v=$1; _home=$2; _how=$3
  /usr/bin/python3 "$PROBE" window --maximize --seconds 90 >"$OUT/probe-max.log" 2>&1 &
  _pm=$!
  sleep 4
  "${_how}_rail" "$_v" "$_home"
  sleep 2
  snap "$_v" "$_how-open-maximised"
  kill "$_pm" 2>/dev/null; wait "$_pm" 2>/dev/null
  /usr/bin/python3 "$PROBE" window --size 700x500 --seconds 90 >"$OUT/probe-plain.log" 2>&1 &
  _pp=$!
  sleep 4
  "${_how}_rail" "$_v" "$_home"
  sleep 2
  snap "$_v" "$_how-open-plain"
  kill "$_pp" 2>/dev/null; wait "$_pp" 2>/dev/null
  look "$_v" "$_how-new-plain"
  look "$_v" "$_how-new-big" --size 900x700
  look "$_v" "$_how-new-maximised" --maximize
  if [ "$BROWSER" -eq 1 ]; then
    look_browser "$_v" "$_how-browser"
    look_browser "$_v" "$_how-browser-max" --start-maximized
  fi
}

# the web browser, with a page of the loud colour; its own folder, so that it starts as new
look_browser() { # NAME LABEL BROWSER-OPTIONS...
  _v=$1; _label=$2; shift 2
  _dir=$SCRATCH/browser-$_v-$_label
  rm -rf "$_dir"; mkdir -p "$_dir"
  chromium --no-sandbox --disable-gpu --disable-dev-shm-usage --ozone-platform=wayland --user-data-dir="$_dir" \
    --no-first-run --no-default-browser-check --password-store=basic "$@" \
    "data:text/html,<body style='background:%23ff00ff;margin:0'>" >"$OUT/browser-$_v-$_label.log" 2>&1 &
  sleep "${BROWSER_SETTLE:-14}"
  snap "$_v" "$_label"
  for p in $(pgrep -f "user-data-dir=$_dir" 2>/dev/null); do kill "$p" 2>/dev/null; done
  sleep 2
}

# first_start NAME LABEL: a new profile that is started as a person's first start is (nothing tells the browser
# to skip it): which bookmarks does it get, and what is its home page?
first_start() {
  _v=$1; _label=$2
  _dir=$SCRATCH/first-$_v-$_label
  rm -rf "$_dir"; mkdir -p "$_dir"
  chromium --no-sandbox --disable-gpu --disable-dev-shm-usage --ozone-platform=wayland --user-data-dir="$_dir" \
    --password-store=basic about:blank >"$OUT/first-$_v-$_label.log" 2>&1 &
  sleep "${BROWSER_SETTLE:-14}"
  grim "$OUT/$_v-$_label.png" 2>/dev/null
  for p in $(pgrep -f "user-data-dir=$_dir" 2>/dev/null); do kill "$p" 2>/dev/null; done
  sleep 2
  "$MEASURE_PYTHON" - "$_dir" "$_v" "$_label" <<'PYEOF'
import json, os, sys
folder, variant, label = sys.argv[1:4]
names = []
path = os.path.join(folder, "Default", "Bookmarks")
if os.path.exists(path):
    with open(path) as fh:
        roots = json.load(fh).get("roots", {})
    def walk(node):
        for child in node.get("children", []):
            names.append(child.get("name", "?"))
            walk(child)
    for root in roots.values():
        if isinstance(root, dict):
            walk(root)
    state = "bookmarks: %s" % (names if names else "none")
else:
    state = "no Bookmarks file"
prefs = {}
try:
    with open(os.path.join(folder, "Default", "Preferences")) as fh:
        prefs = json.load(fh)
except Exception as error:
    state += "; no Preferences (%s)" % error
print("%-8s %-18s %s; homepage=%s; home button=%s" % (variant, label, state, prefs.get("homepage"), prefs.get("browser", {}).get("show_home_button")))
PYEOF
}

# screen_say NAME EXPECTED ACTUAL: one line, and a bad one is counted
screen_say() {
  if [ "$2" = "$3" ]; then printf 'screen    %-34s ok (%s)\n' "$1" "$3"
  else printf 'screen    %-34s WRONG: wanted %s, got %s\n' "$1" "$2" "$3"; BAD=$((BAD + 1)); fi
}

# screen_now: the size that the program says is in use, and the one it has kept
screen_now() { # -> "SIZE chosen=CHOSEN"
  "$MEASURE_PYTHON" "$REPO/desktop/bin/personal-os-screen" list 2>/dev/null | "$MEASURE_PYTHON" -c '
import json, sys
try:
    out = json.load(sys.stdin)["outputs"][0]
    print("%s chosen=%s" % (out["current"], out["chosen"]))
except Exception as error:
    print("unreadable: %s" % error)'
}

# screen_check NAME HOME: the program that changes the size of the screen, with the real wlr-randr and window manager
screen_check() {
  _v=$1; _home=$2
  _prog="$REPO/desktop/bin/personal-os-screen"
  export PERSONAL_OS_SCREEN_SECONDS=4
  echo "screen    what the real wlr-randr says: $(wlr-randr 2>&1 | tr '\n' '|' | cut -c 1-400)"
  echo "screen    the program's list: $("$MEASURE_PYTHON" "$_prog" list 2>&1 | tr -d '\n ' | cut -c 1-300)"
  # the login screen is shown by cage, not by the window manager: does it answer wlr-randr (so that the same program
  # could give the login screen of a virtual PC a roomy size)? Information only.
  if command -v cage >/dev/null 2>&1; then
    _cage_run=$SCRATCH/cage-run
    rm -rf "$_cage_run"; mkdir -p "$_cage_run"; chmod 700 "$_cage_run"
    echo "screen    cage and wlr-randr: $(env -u WAYLAND_DISPLAY XDG_RUNTIME_DIR="$_cage_run" WLR_BACKENDS=headless WLR_RENDERER=pixman \
      WLR_LIBINPUT_NO_DEVICES=1 WLR_HEADLESS_OUTPUTS=1 timeout 40 cage -- sh -c 'wlr-randr 2>&1 | head -n 8' 2>&1 | tr '\n' '|' | cut -c 1-500)"
    echo "screen    cage version: $(cage -v 2>&1 | head -n 1)"
  else
    echo "screen    cage is not installed here"
  fi
  rm -f "$_home/.config/personal-os/screen.conf"
  "$MEASURE_PYTHON" "$_prog" set 1024x768 >"$OUT/screen-set1.log" 2>&1; screen_say set-1024x768-exit 0 $?
  screen_say set-1024x768-in-use "1024x768 chosen=1024x768" "$(screen_now)"
  "$MEASURE_PYTHON" "$_prog" set 1280x720 >"$OUT/screen-set2.log" 2>&1; screen_say set-1280x720-exit 0 $?
  screen_say set-1280x720-in-use "1280x720 chosen=1280x720" "$(screen_now)"
  sleep 3
  look "$_v" screen-1280x720          # the rail and a window at the new size
  "$MEASURE_PYTHON" "$_prog" try 800x600 >"$OUT/screen-try1.log" 2>&1; screen_say try-800x600-exit 0 $?
  screen_say try-800x600-in-use "800x600 chosen=1280x720" "$(screen_now)"
  sleep 7
  screen_say try-given-up-by-itself "1280x720 chosen=1280x720" "$(screen_now)"
  "$MEASURE_PYTHON" "$_prog" try 800x600 >"$OUT/screen-try2.log" 2>&1
  "$MEASURE_PYTHON" "$_prog" keep >"$OUT/screen-keep.log" 2>&1; screen_say keep-exit 0 $?
  sleep 7
  screen_say kept-stays "800x600 chosen=800x600" "$(screen_now)"
  # a fresh start of the desktop: the screen is at some other size, and "start" puts the chosen one back
  wlr-randr --output HEADLESS-1 --custom-mode 1024x768 >/dev/null 2>&1
  sleep 2
  screen_say before-start "1024x768 chosen=800x600" "$(screen_now)"
  "$MEASURE_PYTHON" "$_prog" start >"$OUT/screen-start.log" 2>&1; screen_say start-exit 0 $?
  sleep 2
  screen_say start-puts-the-chosen-size-back "800x600 chosen=800x600" "$(screen_now)"
  "$MEASURE_PYTHON" "$_prog" reset >"$OUT/screen-reset.log" 2>&1; screen_say reset-exit 0 $?
  _after_reset=$(screen_now)
  screen_say reset-forgets-the-choice "chosen=" "chosen=${_after_reset#* chosen=}"
  echo "screen    after reset the screen is at: ${_after_reset%% *} (its own size)"
  # the screen follows the size that the kernel lists first (a made-up list stands for the kernel's: the headless screen
  # has no connector of the kernel); the program asks the real wlr-randr for a size that the screen does not list, and for one it lists
  _drm=$SCRATCH/drm; rm -rf "$_drm"; mkdir -p "$_drm/card0-HEADLESS-1"
  printf '%s\n1280x720\n' "${_after_reset%% *}" > "$_drm/card0-HEADLESS-1/modes"
  PERSONAL_OS_VIRTUAL=yes PERSONAL_OS_DRM_DIR="$_drm" PERSONAL_OS_SCREEN_POLL=0.5 "$MEASURE_PYTHON" "$_prog" follow >"$OUT/screen-follow.log" 2>&1 &
  _follow=$!
  sleep 2
  printf '1100x700\n1280x720\n' > "$_drm/card0-HEADLESS-1/modes"
  sleep 3
  screen_say follow-takes-a-size-the-screen-does-not-list "1100x700 chosen=" "$(screen_now)"
  printf '1280x720\n1100x700\n' > "$_drm/card0-HEADLESS-1/modes"
  sleep 3
  screen_say follow-takes-a-size-the-screen-lists "1280x720 chosen=" "$(screen_now)"
  kill "$_follow" 2>/dev/null; wait "$_follow" 2>/dev/null
  echo "screen    what follow said: $(tr '\n' '|' < "$OUT/screen-follow.log" | cut -c 1-200)"
  unset PERSONAL_OS_SCREEN_SECONDS
  set_size "$_v" "$SIZE"
}

# launcher_say NAME EXPECTED ACTUAL: one line, and a bad one is counted
launcher_say() {
  if [ "$2" = "$3" ]; then printf 'launcher  %-34s ok (%s)\n' "$1" "$3"
  else printf 'launcher  %-34s WRONG: wanted %s, got %s\n' "$1" "$2" "$3"; BAD=$((BAD + 1)); fi
}

# launcher_check NAME HOME: the Start menu, with the real launcher. Pictures of the same screen: nothing open; the
# launcher as it was before version 0.2.6 (written out here: a big window in the middle); the launcher as the look
# makes it now (the file in HOME); the same with the real "Power off" entry among 14 other programs (it has to be the
# first of the list); the short list of the power button. layout-probe.py says what the pictures show.
launcher_check() {
  _v=$1; _home=$2
  if ! command -v fuzzel >/dev/null 2>&1; then echo "launcher  fuzzel is not installed here"; BAD=$((BAD + 1)); return; fi
  echo "launcher  version: $(fuzzel --version 2>&1 | head -n 1)"
  _ini=$_home/.config/fuzzel/fuzzel.ini
  if [ ! -f "$_ini" ]; then echo "launcher  no fuzzel/fuzzel.ini in the home folder of this desktop"; BAD=$((BAD + 1)); return; fi
  echo "launcher  the made file says: $(grep -E '^(font|width|lines|line-height|anchor|x-margin|y-margin|horizontal-pad|vertical-pad|inner-pad)=' "$_ini" | tr '\n' ' ')"
  # does the launcher itself take the file (every line a line that it knows)?
  fuzzel --check-config --config="$_ini" >"$OUT/launcher-check-config.log" 2>&1; launcher_say check-config-exit 0 $?
  head -n 6 "$OUT/launcher-check-config.log" | cut -c 1-200 | sed 's/^/launcher  said: /'
  # a list of programs of our own, so that the list is full in a container that has few
  _apps=$SCRATCH/launcher-apps
  rm -rf "$_apps"; mkdir -p "$_apps/applications"
  _n=1
  while [ "$_n" -le 14 ]; do
    printf '[Desktop Entry]\nType=Application\nName=Test program %02d\nExec=true\n' "$_n" > "$_apps/applications/test-$_n.desktop"
    _n=$((_n + 1))
  done
  # a list in which the entry "Power off" (the real file of the project, as it is) has to be the first: it is put among 14 programs
  # whose names begin with "Aaa", which come before it when the list is sorted by name; if the launcher did not keep the space
  # that its name begins with, "Power off" would be the last of the 15, out of sight, and the first row would be a program
  _apps_first=$SCRATCH/launcher-apps-first
  rm -rf "$_apps_first"; mkdir -p "$_apps_first/applications"
  _n=1
  while [ "$_n" -le 14 ]; do
    printf '[Desktop Entry]\nType=Application\nName=Aaa test program %02d\nExec=true\n' "$_n" > "$_apps_first/applications/aaa-$_n.desktop"
    _n=$((_n + 1))
  done
  cp "$REPO/desktop/data/personal-os-power.desktop" "$_apps_first/applications/personal-os-power.desktop"
  # its picture (the red one) is in the icon folders of the image; the container has no such folders, so they are put next to the list
  for _icon in "$REPO"/image/config/includes.chroot/usr/share/icons/hicolor/*/apps/personal-os-power.png; do
    [ -f "$_icon" ] || continue
    _size=${_icon%/apps/*}; _size=${_size##*/}
    mkdir -p "$_apps_first/icons/hicolor/$_size/apps"
    cp "$_icon" "$_apps_first/icons/hicolor/$_size/apps/personal-os-power.png"
  done
  # the launcher of before: in the middle, 40 letters wide, 8 entries, text of 13 points, an entry of 30 points
  # (that is how the launcher reads the number: 40 pixels)
  _old=$SCRATCH/launcher-before.ini
  cat > "$_old" <<EOT
[main]
font=Inter Variable:size=13
width=40
lines=8
horizontal-pad=22
vertical-pad=18
inner-pad=10
line-height=30
layer=overlay
anchor=center

[colors]
background=131d2df7
text=eef3faff
match=f2d48aff
selection=243249ff
selection-text=ffffffff
border=6cc4ffff

[border]
width=2
radius=18
EOT
  grim "$OUT/$_v-launcher-before.png" 2>/dev/null
  for _case in old new first power; do
    case $_case in
      old)   XDG_DATA_DIRS="$_apps:/usr/share" fuzzel --config="$_old" >"$OUT/launcher-$_case.log" 2>&1 & ;;
      new)   XDG_DATA_DIRS="$_apps:/usr/share" fuzzel --config="$_ini" >"$OUT/launcher-$_case.log" 2>&1 & ;;
      first) XDG_DATA_DIRS="$_apps_first:/usr/share" fuzzel --config="$_ini" >"$OUT/launcher-$_case.log" 2>&1 & ;;
      power) printf 'Lock\nLog out\nRestart\nShut down\n' | XDG_DATA_DIRS="$_apps:/usr/share" fuzzel --config="$_ini" --dmenu --lines 4 --width 18 --prompt '' --anchor center >"$OUT/launcher-$_case.log" 2>&1 & ;;
    esac
    _fz=$!
    sleep 5
    grim "$OUT/$_v-launcher-$_case.png" 2>/dev/null
    kill "$_fz" 2>/dev/null; wait "$_fz" 2>/dev/null
    sleep 2
  done
  "$MEASURE_PYTHON" "$PROBE" launcher "$OUT/$_v-launcher-before.png" "$OUT/$_v-launcher-old.png" "$OUT/$_v-launcher-new.png" \
    "$OUT/$_v-launcher-power.png" "$OUT/$_v-launcher-first.png" "$_ini" > "$OUT/launcher-measure.txt" 2>&1
  _rc=$?
  cat "$OUT/launcher-measure.txt"
  if [ "$_rc" -ne 0 ]; then BAD=$((BAD + 1)); fi
  for _case in old new first power; do
    echo "launcher  what the launcher said ($_case): $(head -n 3 "$OUT/launcher-$_case.log" | tr '\n' '|' | cut -c 1-300)"
  done
  # Ways to keep "Power off" at the top of the list (said, not judged: the lines and the pictures in the log are for reading).
  # The launcher does not keep a space that begins a name (a file's "Name = value" ignores the spaces around the sign), so the
  # entry would come after the 14 programs above it, out of sight. Tried: the space as the file format writes it (\s), and the
  # launcher's own memory of what was started most (its cache file, the name or the file's name as the key).
  for _way in space-as-written escaped-space cache-by-title cache-by-file; do
    _dir=$SCRATCH/launcher-order-$_way
    rm -rf "$_dir"; mkdir -p "$_dir/applications" "$_dir/cache"
    cp -R "$_apps_first/icons" "$_dir/icons"
    cp "$_apps_first"/applications/aaa-*.desktop "$_dir/applications/"
    case $_way in
      space-as-written) _name='Name= Power off' ;;
      escaped-space)    _name='Name=\sPower off' ;;
      *)                _name='Name=Power off' ;;
    esac
    { grep -v '^Name=' "$REPO/desktop/data/personal-os-power.desktop"; printf '%s\n' "$_name"; } > "$_dir/applications/personal-os-power.desktop"
    case $_way in
      cache-by-title) printf 'Power off|1000\n' > "$_dir/cache/fuzzel" ;;
      cache-by-file) printf 'personal-os-power.desktop|1000\n' > "$_dir/cache/fuzzel" ;;
    esac
    XDG_DATA_DIRS="$_dir:/usr/share" XDG_CACHE_HOME="$_dir/cache" fuzzel --config="$_ini" >"$OUT/launcher-order-$_way.log" 2>&1 &
    _fz=$!
    sleep 5
    grim "$OUT/$_v-launcher-order-$_way.png" 2>/dev/null
    kill "$_fz" 2>/dev/null; wait "$_fz" 2>/dev/null
    sleep 2
    "$MEASURE_PYTHON" "$PROBE" order "$OUT/$_v-launcher-before.png" "$OUT/$_v-launcher-order-$_way.png" "$_ini" "$_way" 2>&1
  done
}

# buttons_check NAME HOME: does the web browser draw the window buttons that the look asks for? Two pictures of the
# same browser window: the layout of the buttons in the files of the look is "only the close button", then
# "put away, full size, close". Where the two pictures differ is where the buttons are.
buttons_check() {
  _v=$1; _home=$2
  _ini=$_home/.config/gtk-3.0/settings.ini
  if [ ! -f "$_ini" ]; then echo "buttons   no gtk-3.0/settings.ini in the home folder of this desktop"; BAD=$((BAD + 1)); return; fi
  echo "buttons   the look's line: $(grep '^gtk-decoration-layout' "$_ini")"
  _keep=$(grep '^gtk-decoration-layout' "$_ini")
  for _case in close-only three; do
    case $_case in
      close-only) _layout="menu:close" ;;
      three) _layout="menu:minimize,maximize,close" ;;
    esac
    sed -i "s/^gtk-decoration-layout.*/gtk-decoration-layout = $_layout/" "$_ini"
    look_browser "$_v" "buttons-$_case"
  done
  sed -i "s/^gtk-decoration-layout.*/$_keep/" "$_ini"
  "$MEASURE_PYTHON" - "$OUT/$_v-buttons-close-only.png" "$OUT/$_v-buttons-three.png" <<'PYEOF'
import sys
from PIL import Image, ImageChops
a = Image.open(sys.argv[1]).convert("RGB")
b = Image.open(sys.argv[2]).convert("RGB")
diff = ImageChops.difference(a, b).convert("L").point(lambda v: 255 if v > 40 else 0)
box = diff.getbbox()


def page(img):
    # the page of the loud colour tells where the window is
    red, green, blue = img.split()
    mask = ImageChops.multiply(ImageChops.multiply(red.point(lambda v: 255 if v > 250 else 0),
                                                   green.point(lambda v: 255 if v < 5 else 0)),
                               blue.point(lambda v: 255 if v > 250 else 0))
    return mask.getbbox()


pa, pb = page(a), page(b)
print("buttons   page in the first picture: %s, in the second: %s; the pictures differ in: %s" % (pa, pb, box))
if box is None:
    print("buttons   the window buttons are NOT different between the two layouts")
elif pa and box[3] <= pa[1] and box[0] >= pa[2] - 220:
    print("buttons   the pictures differ only in the window's top right corner: the browser follows the layout of the buttons (ok)")
else:
    print("buttons   the pictures differ, but not (only) in the window's top right corner")
PYEOF
}

# clock_say NAME EXPECTED ACTUAL: one line, and a bad one is counted
clock_say() {
  if [ "$2" = "$3" ]; then printf 'clock     %-44s ok (%s)\n' "$1" "$3"
  else printf 'clock     %-44s WRONG: wanted %s, got %s\n' "$1" "$2" "$3"; BAD=$((BAD + 1)); fi
}

# clock_look ARGUMENTS...: the look tool as Settings runs it, in the session of this desktop (the display, the runtime
# folder, the message bus), with the real pkill and the real rail program: that is how it makes the rail start again
clock_look() {
  env -i HOME="$DESK" XDG_CONFIG_HOME="$DESK/.config" LANG=C.UTF-8 PERSONAL_OS_LOOK_ALLOW_ROOT=1 \
    PERSONAL_OS_LOOK_TEMPLATES="$REPO/desktop/data/look" PERSONAL_OS_LOOK_THEMES="$REPO/desktop/data/themes" \
    PERSONAL_OS_DEFAULT_WALLPAPER=/usr/share/personal-os/wallpaper.jpg \
    PATH="$REPO/desktop/bin:$SESSION_STUBS:/usr/bin:/bin" \
    WAYLAND_DISPLAY="$WAYLAND_DISPLAY" XDG_RUNTIME_DIR="$XDG_RUNTIME_DIR" DBUS_SESSION_BUS_ADDRESS="$CLOCK_BUS" XDG_SESSION_TYPE=wayland \
    /usr/bin/python3 "$REPO/desktop/bin/personal-os-look" "$@"
}

# clock_change NAME SETTINGS...: the look tool changes settings (NAME VALUE NAME VALUE ...); when the files of the rail changed,
# wait for the rail that it starts; then a picture of the screen, called $_v-clock-NAME.png
clock_change() {
  _cname=$1; shift
  _sum_before=$(cat "$_chome/.config/waybar/config" "$_chome/.config/waybar/style.css" 2>/dev/null | cksum)
  _old_rail=$(rail_pids | tr '\n' ' ')
  clock_look set "$@" >"$OUT/clock-look-$_cname.log" 2>&1; _rc=$?
  clock_say "$_cname-the-look-tool-says" 0 "$_rc"
  _sum_after=$(cat "$_chome/.config/waybar/config" "$_chome/.config/waybar/style.css" 2>/dev/null | cksum)
  if [ "$_sum_before" != "$_sum_after" ]; then
    _n=0
    while [ "$_n" -lt 60 ] && { [ -z "$(rail_pids)" ] || [ "$(rail_pids | tr '\n' ' ')" = "$_old_rail" ]; }; do sleep 0.25; _n=$((_n + 1)); done
    [ "$(rail_pids | tr '\n' ' ')" != "$_old_rail" ] || { printf 'clock     %-44s WRONG: the rail was not started again within 15 seconds\n' "$_cname"; BAD=$((BAD + 1)); }
    [ "$(rail_pids | wc -l)" -le 1 ] || { printf 'clock     %-44s WRONG: more than one rail is running: %s\n' "$_cname" "$(rail_pids | tr '\n' ' ')"; BAD=$((BAD + 1)); }
  fi
  sleep "${CLOCK_SETTLE:-4}"
  grim "$OUT/$_v-clock-$_cname.png" 2>/dev/null
}

# clock_check NAME HOME: each design of the clock, with the rail at the left, at the bottom, at the top and at the right of the screen. Each
# part of the clock has a loud colour (the hour red, the minutes green, the cards and the face of the watch magenta, the
# rim and marks of the watch yellow), layout-probe.py says what each picture shows, and the pictures are printed into the
# log as text. The rail was started by the harness; from the first change on it is the one the look tool starts.
clock_check() {
  _v=$1; _chome=$2
  SESSION_STUBS=$SCRATCH/session-stubs
  mkdir -p "$SESSION_STUBS"
  for _sp in swayidle makoctl labwc swaybg; do printf '#!/bin/sh\nexit 0\n' > "$SESSION_STUBS/$_sp"; chmod +x "$SESSION_STUBS/$_sp"; done
  _first=$(rail_pids | head -n 1)
  if [ -z "$_first" ]; then echo "clock     no rail is running in this desktop"; BAD=$((BAD + 1)); return; fi
  CLOCK_BUS=$(tr '\0' '\n' < "/proc/$_first/environ" | sed -n 's/^DBUS_SESSION_BUS_ADDRESS=//p')
  echo "clock     the rail program is: $(command -v waybar); the program that draws the watch: $(command -v personal-os-clockface || echo "$REPO/desktop/bin/personal-os-clockface")"
  clock_change loud-colours clock.hour.color '#ff0000' clock.minute.color '#00ff00' clock.second.color '#0000ff' \
    clock.card.color '#ff00ff' clock.face.color '#ffff00' clock.seconds no clock.date no clock.hours 24
  for _pos in left bottom top right; do
    clock_change "position-$_pos" rail.position "$_pos"
    _pics=
    for _design in stacked line card round; do
      clock_change "$_pos-$_design" clock.layout "$_design"
      "$MEASURE_PYTHON" "$PROBE" clock "$OUT/$_v-clock-$_pos-$_design.png" "$_design" "$_pos" | tee "$OUT/clock-$_pos-$_design.txt" | grep -v ' ok (' | cut -c 1-260
      grep -q 'wrong: 0$' "$OUT/clock-$_pos-$_design.txt" || BAD=$((BAD + 1))
      _pics="$_pics $OUT/$_v-clock-$_pos-$_design.png"
    done
    # shellcheck disable=SC2086  # the file names have no spaces
    "$MEASURE_PYTHON" "$PROBE" clocksheet "$_pos" "clock-$_pos-stacked-line-card-round" $_pics
  done
  # the watch with the seconds hand: the picture of it is made again each second, by the program that draws it
  clock_change watch-seconds rail.position left clock.layout round clock.seconds yes clock.date yes
  _face=$XDG_RUNTIME_DIR/personal-os-clock-face.svg
  _s1=$(cksum < "$_face" 2>/dev/null); sleep 2.5; _s2=$(cksum < "$_face" 2>/dev/null)
  if [ -n "$_s1" ] && [ "$_s1" != "$_s2" ]; then clock_say watch-keeps-ticking yes yes; else clock_say watch-keeps-ticking yes "no ($_s1 / $_s2)"; fi
  "$MEASURE_PYTHON" "$PROBE" clocksheet left clock-watch-seconds "$OUT/$_v-clock-watch-seconds.png"
  # back to the original clock
  clock_change original-clock rail.position left clock.layout stacked clock.seconds yes clock.date yes
  "$MEASURE_PYTHON" "$PROBE" clock "$OUT/$_v-clock-original-clock.png" stacked left | grep -v ' ok (' | cut -c 1-260
  echo "clock     rails running at the end: $(rail_pids | wc -l)"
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
  if [ "$BROWSER" -eq 1 ]; then
    look_browser "$V" browser
    look_browser "$V" browser-maximised --start-maximized
    look_browser "$V" browser-size --window-size=700,500
  fi
  if [ "$BROWSER" -eq 1 ] && [ "$BUTTONS" -eq 1 ]; then
    buttons_check "$V" "$H"
  fi
  if [ "$SCREEN" -eq 1 ] && [ -z "${SCREEN_DONE:-}" ]; then
    SCREEN_DONE=1
    screen_check "$V" "$H"
  fi
  if [ "$LAUNCHER" -eq 1 ] && [ -z "${LAUNCHER_DONE:-}" ]; then
    LAUNCHER_DONE=1
    launcher_check "$V" "$H"
  fi
  if [ "$RESTART" -eq 1 ]; then
    after_rail_change "$V" "$H" reconfigure
    after_rail_change "$V" "$H" reload
    after_rail_change "$V" "$H" restart
  fi
  if [ "$CLOCK" -eq 1 ] && [ -z "${CLOCK_DONE:-}" ]; then
    CLOCK_DONE=1
    clock_check "$V" "$H"
  fi
  if [ "$BROWSER" -eq 1 ] && [ "$INSTALL" -eq 1 ] && [ -f "$INC/etc/chromium/master_preferences" ] && [ -f /etc/chromium/master_preferences ]; then
    first_start "$V" first-start-package
    cp /etc/chromium/master_preferences "$SCRATCH/master_preferences.package"
    cp "$INC/etc/chromium/master_preferences" /etc/chromium/master_preferences
    first_start "$V" first-start-ours
    cp "$SCRATCH/master_preferences.package" /etc/chromium/master_preferences
  fi
  if [ "$BAD" -gt 0 ]; then
    echo "--- $V: the last lines of the window manager's and the rail's messages"
    tail -n 6 "$OUT/labwc-$V.log" | cut -c 1-200
    tail -n 6 "$OUT/waybar-$V.log" | cut -c 1-200
  fi
  stop_desktop
done
echo "layout-check: $BAD picture(s) where the window was not beside the rail (pictures: $OUT)"
[ "$BAD" -eq 0 ]
