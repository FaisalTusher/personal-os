#!/bin/sh
# menu-check.sh - does the Start menu close when it should? With Debian 13's own window manager (labwc), taskbar (waybar) and launcher
# (fuzzel), worked with a pointer and a keyboard that the window manager gets from a program (wlrctl), the way a person works them.
#
#   sh desktop/tests/menu-check.sh [--install-share] [--out DIR] [--only NAME] [--ini-filter SED-SCRIPT] [--rc-filter SED-SCRIPT] [--no-wallpaper]
#
# What the other checks never did: use the Start menu. A person has said that a click outside the Start menu did not close it, so that it could only be
# closed with the Escape key. The Start menu is the launcher (fuzzel), which took the keyboard for itself while it was open, so a click on another
# window did not move it; since version 0.4.5 it lets the keyboard go (keyboard-focus=on-demand) and ends when the keyboard goes
# (exit-on-keyboard-focus-loss=yes), the desktop's mouse settings close it for a click on the empty desktop, and one program (personal-os-menu) opens and
# closes it for the round button of the taskbar, the logo key and D, and Alt + F3. Whether the real window manager and the real launcher do what those
# settings ask can only be seen with them, so this starts a desktop (labwc without a screen, the taskbar, the files of this tree: the desktop's own
# keys and mouse in rc.xml, the launcher's settings made by the look program) and goes through:
#   launcher-settings  the launcher accepts the settings that the look program makes (--check-config)
#   key-opens          the logo key and D opens the Start menu
#   keyboard           with a window that has the keyboard, the Start menu takes it when it opens (what is typed does not go to the window
#                      behind it); said, not complained about: what is typed finds a made-up program, Enter starts it (a computer that
#                      sends keys through a program can lose them); the Start menu ends when a program was started
#   key-closes         the logo key and D a second time closes it
#   bare-desktop       with no window open, a click on the empty desktop (the picture on the wall, as a person has it) closes the Start menu, however it
#                      was opened (the logo key and D, the round button of the taskbar, or a program that started the launcher), and the list of
#                      "Power off" (no window can take the keyboard from them then; this is what a person sees just after signing in); a click
#                      on an empty part of the taskbar is said
#   trace              only said: what the launcher saw of the keyboard (its own record of the conversation with the window manager) when the
#                      empty desktop was clicked
#   desktop-click      with windows open, a click on the empty desktop closes it, however it was opened
#   window-click       a click on another window closes it, and that window gets the keyboard (not the one that had it before); a click on the window
#                      that had the keyboard before the Start menu opened closes it too, however it was opened
#   button             a click on the round button of the taskbar opens it (and what is typed then finds a program), a second click closes it
#   power-list         the list of "Power off" (the same launcher, with a list of its own) closes for a click on the desktop too
#   taskbar-click      only said (a click on an empty part of the taskbar closes it or not): no complaint either way
# It prints "ok NAME", "FAIL NAME: ..." or "info NAME: ..." for each, keeps a picture of the screen at the steps in --out, and exits 1 when anything failed.
#
# The picture on the wall is the real one (swaybg, started the way the desktop's start-up list starts it) unless --no-wallpaper says not to: a click on
# the wall is what a person does most when they click away from the Start menu.
#
# Needs: labwc waybar grim dbus-run-session wlrctl foot fuzzel pgrep pkill ps python3, and swaybg for the picture on the wall (--install-share: the pictures and the look files of this tree are
# put into /usr/share, for a throw-away machine only). --ini-filter and --rc-filter run a sed script over the launcher's settings and over the
# desktop's keys and mouse (rc.xml) after they are made, to look at how a Start menu that is set up in another way behaves: the cloud recipe
# tries the old keyboard setting ("exclusive") and the desktop before version 0.4.5 (the mouse does nothing for the empty desktop), to
# compare, and it is also how to try this on a launcher that is older than the one of Debian 13.
# Changes nothing else outside the --out folder and its own temporary folder; stops only the programs it started.
set -u

HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)
INC=$REPO/image/config/includes.chroot
OUT=
INSTALL=0
ONLY=
FILTER=
RCFILTER=
WALL=1
while [ $# -gt 0 ]; do
  case $1 in
    --out) OUT=$2; shift ;;
    --install-share) INSTALL=1 ;;
    --only) ONLY=$2; shift ;;
    --ini-filter) FILTER=$2; shift ;;
    --rc-filter) RCFILTER=$2; shift ;;
    --no-wallpaper) WALL=0 ;;
    *) echo "menu-check.sh: unknown option: $1" >&2; exit 2 ;;
  esac
  shift
done
[ -n "$OUT" ] || OUT=$(mktemp -d)
mkdir -p "$OUT"
SCRATCH=$(mktemp -d)

for tool in labwc waybar grim dbus-run-session wlrctl foot fuzzel pgrep pkill ps python3; do
  command -v "$tool" >/dev/null 2>&1 || { echo "menu-check.sh: $tool is not installed" >&2; exit 2; }
done

if [ "$INSTALL" -eq 1 ]; then
  mkdir -p /usr/share/personal-os /usr/share/themes/PersonalOS /usr/share/personal-os/look /usr/share/personal-os/themes
  cp -a "$INC/usr/share/personal-os/." /usr/share/personal-os/
  cp -a "$INC/usr/share/themes/PersonalOS/." /usr/share/themes/PersonalOS/
  cp -a "$INC/usr/share/icons/hicolor/." /usr/share/icons/hicolor/ 2>/dev/null
  cp "$REPO"/desktop/data/look/*.in /usr/share/personal-os/look/
  cp "$REPO"/desktop/data/themes/*.theme /usr/share/personal-os/themes/
fi

GOOD=0
BAD=0
ok() { GOOD=$((GOOD + 1)); echo "ok $1"; }
bad() { BAD=$((BAD + 1)); echo "FAIL $1: $2"; }
info() { echo "info $1: $2"; }
# wanted NAME: is this scene asked for (--only)?
wanted() { [ -z "$ONLY" ] || [ "$ONLY" = "$1" ]; }

echo "versions: $(labwc --version 2>&1 | head -n 1); $(waybar --version 2>&1 | head -n 1); $(fuzzel --version 2>&1 | head -n 1); $(foot --version 2>&1 | head -n 1); swaybg $(/usr/bin/swaybg --version 2>&1 | head -n 1);" \
     "wlrctl $(wlrctl --version 2>&1 | head -n 1); $(dpkg-query -W -f='${Package} ${Version}; ' libwlroots-0.18 libwlroots-0.19 2>/dev/null)"

# ---- the programs of this tree on a path of their own, and the stand-ins ---------------------------------
BIN=$SCRATCH/bin
mkdir -p "$BIN"
for f in "$REPO"/desktop/bin/* "$REPO"/launcher/bin/* "$INC/usr/local/bin/personal-os-power"; do
  [ -f "$f" ] && ln -sf "$f" "$BIN/$(basename "$f")"
done
# what a desktop does not need here and would only make unsteady: the picture on the wall, the lock timer, the notices, the offer of a browser
for p in swaybg swayidle makoctl personal-os-browser; do rm -f "${BIN:?}/$p"; printf '#!/bin/sh\nexit 0\n' > "$BIN/$p"; chmod +x "$BIN/$p"; done
# what the look program asks of programs when it makes its files (it would end a taskbar of the machine it runs on)
STUBS=$SCRATCH/stubs
mkdir -p "$STUBS"
for p in swayidle pkill makoctl labwc swaybg; do printf '#!/bin/sh\nexit 0\n' > "$STUBS/$p"; chmod +x "$STUBS/$p"; done

# ---- the home folder of the person, made the way the desktop makes it ------------------------------------
H=$SCRATCH/home
R=$SCRATCH/run
mkdir -p "$H/.config/personal-os" "$R"
chmod 700 "$R"
cp -R "$INC/etc/skel/.config/." "$H/.config/"
env -i HOME="$H" PATH="$STUBS:/usr/bin:/bin" LANG=C.UTF-8 PERSONAL_OS_LOOK_ALLOW_ROOT=1 \
  PERSONAL_OS_LOOK_TEMPLATES="$REPO/desktop/data/look" PERSONAL_OS_LOOK_THEMES="$REPO/desktop/data/themes" \
  PERSONAL_OS_DEFAULT_WALLPAPER=/usr/share/personal-os/wallpaper.jpg \
  /usr/bin/python3 "$REPO/desktop/bin/personal-os-look" apply --force >/dev/null 2>&1
INI=$H/.config/fuzzel/fuzzel.ini
if [ ! -s "$INI" ]; then echo "menu-check.sh: the look program made no settings for the launcher" >&2; exit 2; fi
if [ -n "$FILTER" ]; then
  sed -i -e "$FILTER" "$INI"
  info launcher-settings "changed with --ini-filter"
fi
if [ -n "$RCFILTER" ]; then
  sed -i -e "$RCFILTER" "$H/.config/labwc/rc.xml"
  info desktop-keys-and-mouse "changed with --rc-filter"
fi
echo "launcher settings (the lines that matter here): $(grep -E '^(layer|keyboard-focus|exit-on-keyboard-focus-loss|anchor)=' "$INI" | tr '\n' ' ')"

# two programs of made-up names for the launcher to find and start (they only write down that they were started): "Aaa" comes first in the
# list, so Enter starts it when what was typed did not arrive, and "Zzqx" is what the typed name finds
APPS=$SCRATCH/share/applications
mkdir -p "$APPS"
LAUNCHED=$SCRATCH/launched
FIRST=$SCRATCH/launched-first
cat > "$APPS/zzqx-menu-test.desktop" <<EOT
[Desktop Entry]
Type=Application
Name=Zzqx Menu Test
Exec=touch $LAUNCHED
Terminal=false
EOT
cat > "$APPS/aaa-menu-test-first.desktop" <<EOT
[Desktop Entry]
Type=Application
Name=Aaa Menu Test First
Exec=touch $FIRST
Terminal=false
EOT

cat > "$H/.config/labwc/autostart" <<EOT
#!/bin/sh
waybar -c $H/.config/waybar/config -s $H/.config/waybar/style.css >$OUT/waybar.log 2>&1 &
EOT
# the picture on the wall, the way the look program starts it (the real program, not the stand-in that the path has)
if [ "$WALL" -eq 1 ] && [ -x /usr/bin/swaybg ]; then
  if [ -s /usr/share/personal-os/wallpaper.jpg ]; then
    echo "/usr/bin/swaybg -c '#0d1522' -i /usr/share/personal-os/wallpaper.jpg -m fill >$OUT/swaybg.log 2>&1 &" >> "$H/.config/labwc/autostart"
  else
    echo "/usr/bin/swaybg -c '#0d1522' >$OUT/swaybg.log 2>&1 &" >> "$H/.config/labwc/autostart"
  fi
  WALL_RUNS=1
else
  WALL_RUNS=0
fi
chmod +x "$H/.config/labwc/autostart"

PIDS=
cleanup() {
  for _p in $PIDS; do kill "$_p" 2>/dev/null; done
  # the window manager and the taskbar of this desktop, found by the folder of their own files, and what they started (by the runtime folder)
  for _p in $(pgrep -f "labwc -C $H/.config/labwc" 2>/dev/null) $(pgrep -f "waybar -c $H/.config" 2>/dev/null); do kill "$_p" 2>/dev/null; done
  for _p in $(pgrep -u "$(id -u)" -x swaybg 2>/dev/null); do
    if [ -r "/proc/$_p/environ" ] && tr '\0' '\n' < "/proc/$_p/environ" 2>/dev/null | grep -qx "XDG_RUNTIME_DIR=$R"; then kill "$_p" 2>/dev/null; fi
  done
  sleep 1
  if [ -n "${SCRATCH:-}" ] && [ -d "$SCRATCH" ]; then rm -rf "${SCRATCH:?}"; fi
}
trap cleanup EXIT INT TERM

export XDG_RUNTIME_DIR="$R" WLR_BACKENDS=headless WLR_RENDERER=pixman WLR_LIBINPUT_NO_DEVICES=1 WLR_HEADLESS_OUTPUTS=1
export XDG_SESSION_TYPE=wayland HOME="$H" XDG_CONFIG_HOME="$H/.config" GTK_OVERLAY_SCROLLING=0 PERSONAL_OS_VIRTUAL=no
export XDG_DATA_DIRS="$SCRATCH/share:/usr/share" PATH="$BIN:$PATH" LANG=C.UTF-8
setsid dbus-run-session -- labwc -C "$H/.config/labwc" > "$OUT/labwc.log" 2>&1 &
i=0
while [ "$i" -lt 60 ] && [ ! -S "$R/wayland-0" ]; do sleep 0.5; i=$((i + 1)); done
export WAYLAND_DISPLAY=wayland-0
if [ ! -S "$R/wayland-0" ]; then
  echo "FAIL desktop-starts: the window manager made no screen"
  tail -n 8 "$OUT/labwc.log" | cut -c 1-200
  exit 1
fi
# the taskbar, then a little time for everything to settle
i=0
while [ "$i" -lt 60 ] && ! grep -q "Bar configured" "$OUT/waybar.log" 2>/dev/null; do sleep 0.5; i=$((i + 1)); done
sleep 2
if grep -q "Bar configured" "$OUT/waybar.log" 2>/dev/null; then ok desktop-starts; else bad desktop-starts "the taskbar did not come up"; fi
if [ "$WALL_RUNS" -eq 1 ]; then
  if pgrep -u "$(id -u)" -x swaybg >/dev/null 2>&1; then info picture-on-the-wall "swaybg runs"; else info picture-on-the-wall "swaybg did not start ($(head -n 2 "$OUT/swaybg.log" 2>/dev/null | tr '\n' ' ' | cut -c 1-120))"; fi
else
  info picture-on-the-wall "none (not asked for, or swaybg is not installed)"
fi

# ---- the pointer, the keyboard and the eyes -------------------------------------------------------------
ME=$(id -u)
# menus: the process numbers of the launchers of THIS desktop (the ones that have its runtime folder in their environment), that are not ended
# (a program that has ended and is not yet cleared away by its parent does not count)
menus() {
  for _p in $(pgrep -u "$ME" -x fuzzel 2>/dev/null); do
    case $(ps -o stat= -p "$_p" 2>/dev/null) in Z*|"") continue ;; esac
    if [ -r "/proc/$_p/environ" ] && tr '\0' '\n' < "/proc/$_p/environ" 2>/dev/null | grep -qx "XDG_RUNTIME_DIR=$R"; then
      printf '%s\n' "$_p"
    fi
  done
}
alive() { [ -n "$(menus)" ]; }
# wait_alive SECONDS / wait_gone SECONDS
wait_alive() { _n=0; while [ "$_n" -lt $(($1 * 5)) ]; do alive && return 0; sleep 0.2; _n=$((_n + 1)); done; return 1; }
wait_gone() { _n=0; while [ "$_n" -lt $(($1 * 5)) ]; do alive || return 0; sleep 0.2; _n=$((_n + 1)); done; return 1; }
snap() { grim "$OUT/$1.png" 2>/dev/null; }
# click_at X Y: the pointer goes to the corner first (it moves by steps, from where it is), then to the spot; then it clicks
click_at() { wlrctl pointer move -5000 -5000 >/dev/null 2>&1; sleep 0.2; wlrctl pointer move "$1" "$2" >/dev/null 2>&1; sleep 0.4; wlrctl pointer click left >/dev/null 2>&1; sleep 0.6; }
# the first thing that is typed after a click is lost (the keyboard that the window manager gets is new each time: it gets its keys across only
# after one of its own), so a key that does nothing goes first
prime() { wlrctl keyboard type "" modifiers SHIFT >/dev/null 2>&1; sleep 0.6; }
type_text() { prime; wlrctl keyboard type "$1" >/dev/null 2>&1; sleep 0.5; }
logo_d() { wlrctl keyboard type d modifiers SUPER >/dev/null 2>&1; }
# between scenes: no Start menu, whatever the last one left
close_menu() { for _p in $(menus); do kill "$_p" 2>/dev/null; done; wait_gone 6 || true; sleep 0.5; }
# open_menu: with the logo key and D, up to three times (the first key that is sent can be lost); true when it is open
open_menu() {
  close_menu
  _try=0
  while [ "$_try" -lt 3 ]; do
    _try=$((_try + 1))
    logo_d
    if wait_alive 4; then
      [ "$_try" -gt 1 ] && info key-sent-again "the Start menu opened at try $_try (the first key of a program that sends keys can be lost)"
      sleep 1
      return 0
    fi
  done
  return 1
}

ORB_X=25
grim "$SCRATCH/size.png" 2>/dev/null
SIZE=$(python3 -c 'import struct, sys
data = open(sys.argv[1], "rb").read(24)
print("%d %d" % struct.unpack(">II", data[16:24]) if data[:8] == b"\x89PNG\r\n\x1a\n" else "0 0")' "$SCRATCH/size.png" 2>/dev/null)
WIDTH=${SIZE% *}
HEIGHT=${SIZE#* }
[ "${HEIGHT:-0}" -gt 200 ] 2>/dev/null || { WIDTH=1280; HEIGHT=720; }
ORB_Y=$((HEIGHT - 22))
echo "the screen is $WIDTH x $HEIGHT dots; the round button is looked for at $ORB_X,$ORB_Y"

# open_by HOW: the Start menu opened the way a person opens it: key (the logo key and D), orb (a click on the round button of the taskbar) or
# program (the launcher started by a program, the way the list of "Power off" is started); true when it is open
open_by() {
  case $1 in
    key) open_menu; return $? ;;
    orb)
      close_menu
      _try=0
      while [ "$_try" -lt 3 ]; do
        _try=$((_try + 1))
        click_at "$ORB_X" "$ORB_Y"
        if wait_alive 4; then sleep 1; return 0; fi
      done
      return 1 ;;
    program)
      close_menu
      setsid fuzzel > "$OUT/fuzzel-program.log" 2>&1 &
      PIDS="$PIDS $!"
      if wait_alive 6; then sleep 1; return 0; fi
      return 1 ;;
  esac
  return 1
}
# click_closes NAME HOW X Y WHERE: the Start menu opened HOW, a click at X,Y: it must end
click_closes() {
  if open_by "$2"; then
    click_at "$3" "$4"
    if wait_gone 6; then ok "$1"; else bad "$1" "the Start menu (opened by: $2) stayed open after a click on $5"; snap "$1-failed"; fi
  else
    bad "$1" "the Start menu did not open (opened by: $2)"
  fi
  close_menu
}

# ---- the scenes ----------------------------------------------------------------------------------------
# A program that sends keys to the window manager (wlrctl) makes a keyboard of its own each time; in a computer without a keyboard device the
# window manager only knows of it while that program runs, so the first key that is sent can be lost and a program that is already open can miss
# its start. A few keys that do nothing (the shift key) go first, to make the way known.
prime; sleep 1; prime; sleep 1

if wanted launcher-settings; then
  out=$(fuzzel --config "$INI" --check-config 2>&1)
  status=$?
  case $out in
    *"invalid option"*) info launcher-settings-accepted "this launcher does not have a way to check its settings ($(fuzzel --version 2>&1 | head -n 1))" ;;
    *) if [ "$status" -eq 0 ]; then ok launcher-settings-accepted; else bad launcher-settings-accepted "the launcher does not accept the settings the look program made: $(printf '%s' "$out" | head -n 3 | tr '\n' ' ' | cut -c 1-240)"; fi ;;
  esac
fi

if wanted key-opens; then
  if open_menu; then ok logo-key-and-d-opens-the-menu; snap menu-open
  else bad logo-key-and-d-opens-the-menu "no launcher after the logo key and D (the keys of the desktop, ~/.config/labwc/rc.xml, run personal-os-menu)"; snap key-opens-failed; fi
fi

# Nothing is open on the desktop (a person who has just signed in): a click on the empty desktop goes to no window, so no window can take the
# keyboard from the Start menu, and only the mouse settings of the desktop can close it. (With windows open, the window manager gives the keyboard
# to one of them for such a click, and the Start menu ends by itself: that is what the scenes further down see.)
if wanted bare-desktop; then
  windows=$(wlrctl toplevel list 2>/dev/null | grep -c .)
  if [ "$windows" -ne 0 ]; then
    info click-on-the-bare-desktop "not tried: $windows window(s) are open"
  else
    click_closes click-on-the-bare-desktop-closes-the-menu key 1100 150 "the empty desktop, with no window open"
    click_closes click-on-the-bare-desktop-closes-the-menu-from-the-round-button orb 1100 150 "the empty desktop, with no window open"
    click_closes click-on-the-bare-desktop-closes-a-menu-that-a-program-started program 1100 150 "the empty desktop, with no window open"
    if open_menu; then
      click_at 700 "$ORB_Y"
      if wait_gone 4; then info click-on-an-empty-part-of-the-taskbar-with-no-window "the Start menu closed"; else info click-on-an-empty-part-of-the-taskbar-with-no-window "the Start menu stayed open"; fi
      close_menu
    fi
    close_menu
    personal-os-power > "$OUT/power-list-bare.log" 2>&1 &
    PIDS="$PIDS $!"
    if wait_alive 12; then
      sleep 1
      click_at 1100 150
      if wait_gone 6; then ok click-on-the-bare-desktop-closes-the-power-list; else bad click-on-the-bare-desktop-closes-the-power-list "the list of Power off stayed open after a click on the empty desktop, with no window open"; fi
    else
      bad click-on-the-bare-desktop-closes-the-power-list "the list of Power off did not open ($(head -n 2 "$OUT/power-list-bare.log" | tr '\n' ' ' | cut -c 1-160))"
    fi
    close_menu
  fi
fi

# What the launcher itself says of the keyboard when the empty desktop is clicked (its own record of what the window manager told it): only said
if wanted trace; then
  windows=$(wlrctl toplevel list 2>/dev/null | grep -c .)
  if [ "$windows" -ne 0 ]; then
    info trace "not tried: $windows window(s) are open"
  else
    close_menu
    WAYLAND_DEBUG=1 setsid fuzzel > /dev/null 2> "$OUT/fuzzel-trace.log" &
    PIDS="$PIDS $!"
    if wait_alive 6; then
      sleep 1
      click_at 1100 150
      if wait_gone 6; then _end="the launcher ended"; else _end="the launcher stayed"; fi
      _enter=$(grep -c 'wl_keyboard@[0-9]*\.enter' "$OUT/fuzzel-trace.log" 2>/dev/null)
      _leave=$(grep -c 'wl_keyboard@[0-9]*\.leave' "$OUT/fuzzel-trace.log" 2>/dev/null)
      _how=$(grep -o 'set_keyboard_interactivity([0-9]*)' "$OUT/fuzzel-trace.log" 2>/dev/null | sort -u | tr '\n' ' ')
      info trace "after a click on the empty desktop $_end; the keyboard entered it $_enter time(s) and left it $_leave time(s); it asked for: $_how"
    else
      info trace "the launcher did not open"
    fi
    close_menu
  fi
fi

# a window with the keyboard, then the Start menu opens over it: what is typed must go to the Start menu, not to the window behind it
if wanted keyboard; then
  TYPED_A=$SCRATCH/typed-a
  TYPED_B=$SCRATCH/typed-b
  : > "$TYPED_A"
  : > "$TYPED_B"
  # B is the big one, behind; A the small one on top of it (it has the keyboard)
  setsid foot -T menucheck-b --window-size-pixels=700x500 -e sh -c "stty -icanon -echo; cat > '$TYPED_B'" > "$OUT/foot-b.log" 2>&1 &
  PIDS="$PIDS $!"
  sleep 3
  setsid foot -T menucheck-a --window-size-pixels=300x200 -e sh -c "stty -icanon -echo; cat > '$TYPED_A'" > "$OUT/foot-a.log" 2>&1 &
  PIDS="$PIDS $!"
  sleep 3
  snap two-windows
  windows=$(wlrctl toplevel list 2>/dev/null | grep -c 'menucheck-')
  if [ "$windows" -ne 2 ]; then
    bad two-windows-for-the-check "the two windows of the check did not come up ($windows of 2)"
  else
    # does what is typed reach the window? (the same way as the rest uses to send keys; before anything is open)
    KEYS_OK=0
    for _try in 1 2 3; do
      prime
      wlrctl keyboard type "aaa
" >/dev/null 2>&1
      sleep 1
      if grep -q '^aaa$' "$TYPED_A" 2>/dev/null; then KEYS_OK=1; break; fi
    done
    if [ "$KEYS_OK" -eq 1 ]; then
      ok keys-reach-a-window-without-the-menu
      [ "$_try" -gt 1 ] && info keys-sent-again "they arrived at try $_try (the first keys that a program sends can be lost)"
    else info keys-reach-a-window-without-the-menu "no: what was typed did not arrive in the window that has the keyboard in 3 tries (A: $(tr '\n' '|' < "$TYPED_A" | cut -c 1-30)); the scenes that need it say so"; fi
    rm -f "$LAUNCHED" "$FIRST"
    if open_menu; then
      prime
      wlrctl keyboard type "zzqx" >/dev/null 2>&1
      sleep 1.5
      snap menu-typed
      BEHIND=0
      grep -q 'zzqx' "$TYPED_A" "$TYPED_B" 2>/dev/null && BEHIND=1
      # Enter: with the name that was typed, the list is only the "Zzqx" program; without it, the first of the list ("Aaa") starts
      prime
      wlrctl keyboard type "
" >/dev/null 2>&1
      i=0
      while [ "$i" -lt 40 ] && [ ! -e "$LAUNCHED" ] && [ ! -e "$FIRST" ]; do sleep 0.2; i=$((i + 1)); done
      if [ "$BEHIND" -eq 1 ]; then
        bad the-menu-takes-the-keyboard "what was typed with the Start menu open went to the window behind it: the Start menu did not get the keyboard when it opened"
      elif [ -e "$LAUNCHED" ] || [ -e "$FIRST" ]; then
        ok the-menu-takes-the-keyboard-from-the-window-behind-it
      elif [ "$KEYS_OK" -eq 1 ]; then
        ok the-menu-takes-the-keyboard-from-the-window-behind-it
        info the-menu-takes-the-keyboard-from-the-window-behind-it "the typed name went to no window, and Enter started nothing: the keys that a program sends can be lost"
      else
        info the-menu-takes-the-keyboard-from-the-window-behind-it "cannot tell: no key arrived anywhere in this computer"
      fi
      if [ -e "$LAUNCHED" ]; then
        ok typed-name-finds-the-program-and-enter-starts-it
      elif [ -e "$FIRST" ]; then
        info typed-name-finds-the-program-and-enter-starts-it "Enter reached the Start menu but the name that was typed did not (the keys that a program sends can be lost; the first of the list was started)"
      else
        info typed-name-finds-the-program-and-enter-starts-it "no key reached the Start menu (the keys that a program sends can be lost)"
      fi
      if [ -e "$LAUNCHED" ] || [ -e "$FIRST" ]; then
        if wait_gone 6; then ok the-menu-ends-when-it-started-a-program; else bad the-menu-ends-when-it-started-a-program "the Start menu is still there after a program was chosen"; snap menu-stays-after-enter; fi
      fi
    else
      bad the-menu-takes-the-keyboard "the Start menu did not open"
    fi
  fi
fi

if wanted key-closes; then
  if open_menu; then
    prime
    logo_d
    if ! wait_gone 4; then logo_d; fi
    if wait_gone 6; then ok logo-key-and-d-closes-an-open-menu; else bad logo-key-and-d-closes-an-open-menu "the Start menu stayed open after the logo key and D a second time"; snap key-closes-failed; fi
  else
    bad logo-key-and-d-closes-an-open-menu "the Start menu did not open"
  fi
fi

if wanted desktop-click; then
  click_closes click-on-the-empty-desktop-closes-the-menu key 1100 150 "the empty desktop"
  click_closes click-on-the-empty-desktop-closes-the-menu-from-the-round-button orb 1100 150 "the empty desktop"
  click_closes click-on-the-empty-desktop-closes-a-menu-that-a-program-started program 1100 150 "the empty desktop"
fi

# the window behind is clicked: the Start menu ends, and the window that was clicked has the keyboard
if wanted window-click; then
  windows=$(wlrctl toplevel list 2>/dev/null | grep -c 'menucheck-')
  if [ "$windows" -ne 2 ]; then
    bad click-on-a-window-closes-the-menu "the two windows of the check are not there ($windows of 2)"
  elif open_menu; then
    snap window-click-before
    click_at 320 140
    if wait_gone 6; then ok click-on-a-window-closes-the-menu; else bad click-on-a-window-closes-the-menu "the Start menu stayed open after a click on another window"; snap window-click-failed; fi
    snap window-click-after
    : > "$TYPED_A"
    : > "$TYPED_B"
    prime
    wlrctl keyboard type "bbb
" >/dev/null 2>&1
    sleep 1
    if grep -q '^bbb$' "$TYPED_B" 2>/dev/null; then ok the-window-that-was-clicked-has-the-keyboard
    elif [ ! -s "$TYPED_A" ] && [ ! -s "$TYPED_B" ]; then info the-window-that-was-clicked-has-the-keyboard "no key arrived in either window (this computer may not pass keys to a window after a click)"
    else bad the-window-that-was-clicked-has-the-keyboard "what was typed after the click did not arrive in the window that was clicked (B: $(tr '\n' '|' < "$TYPED_B" | cut -c 1-40); A: $(tr '\n' '|' < "$TYPED_A" | cut -c 1-40))"; fi
    close_menu
  else
    bad click-on-a-window-closes-the-menu "the Start menu did not open"
  fi
  # the window that has the keyboard (B, after the click above) is clicked: it has the keyboard back from the Start menu only if the window manager
  # moves it, and it does not for a window that was the active one before the Start menu opened; only the mouse settings of the desktop close it
  if [ "$windows" -eq 2 ]; then
    click_closes click-on-the-window-that-had-the-keyboard-closes-the-menu key 320 140 "the window that had the keyboard before"
    click_closes click-on-the-window-that-had-the-keyboard-closes-the-menu-from-the-round-button orb 320 140 "the window that had the keyboard before"
    click_closes click-on-the-window-that-had-the-keyboard-closes-a-menu-that-a-program-started program 320 140 "the window that had the keyboard before"
  fi
fi

if wanted button; then
  close_menu
  click_at "$ORB_X" "$ORB_Y"
  if wait_alive 12; then ok round-button-opens-the-menu; snap button-open
  else bad round-button-opens-the-menu "no Start menu after a click on the round button of the taskbar (at $ORB_X,$ORB_Y)"; snap button-open-failed; fi
  if alive; then
    # a person who clicked the round button types the name of a program: it must reach the Start menu the same way as after the keys
    sleep 1
    rm -f "$LAUNCHED" "$FIRST"
    prime
    wlrctl keyboard type "zzqx" >/dev/null 2>&1
    sleep 1.5
    prime
    wlrctl keyboard type "
" >/dev/null 2>&1
    i=0
    while [ "$i" -lt 40 ] && [ ! -e "$LAUNCHED" ] && [ ! -e "$FIRST" ]; do sleep 0.2; i=$((i + 1)); done
    if [ -e "$LAUNCHED" ]; then ok typed-name-after-the-round-button-finds-the-program
    elif [ -e "$FIRST" ]; then info typed-name-after-the-round-button-finds-the-program "Enter reached the Start menu but the name that was typed did not (the keys that a program sends can be lost)"
    else info typed-name-after-the-round-button-finds-the-program "no key reached the Start menu (the keys that a program sends can be lost)"; fi
    close_menu
    click_at "$ORB_X" "$ORB_Y"
    if wait_alive 12; then
      sleep 1
      click_at "$ORB_X" "$ORB_Y"
      if wait_gone 6; then ok round-button-closes-an-open-menu; else bad round-button-closes-an-open-menu "the Start menu stayed open after a second click on the round button"; snap button-close-failed; fi
    else
      bad round-button-closes-an-open-menu "the Start menu did not open for the second try"
    fi
  fi
fi

if wanted power-list; then
  close_menu
  # the program of "Power off" itself (its list is the launcher with a list of its own); clicking away from it chooses nothing, so it does nothing
  personal-os-power > "$OUT/power-list.log" 2>&1 &
  PIDS="$PIDS $!"
  if wait_alive 12; then
    sleep 1
    snap power-list-open
    click_at 1100 150
    if wait_gone 6; then ok click-on-the-desktop-closes-the-power-list; else bad click-on-the-desktop-closes-the-power-list "the list of Power off stayed open after a click on the empty desktop"; fi
  else
    bad click-on-the-desktop-closes-the-power-list "the list of Power off did not open ($(head -n 2 "$OUT/power-list.log" | tr '\n' ' ' | cut -c 1-160))"
  fi
fi

if wanted taskbar-click; then
  if open_menu; then
    click_at 700 "$ORB_Y"
    if wait_gone 4; then info click-on-an-empty-part-of-the-taskbar "the Start menu closed"; else info click-on-an-empty-part-of-the-taskbar "the Start menu stayed open (the taskbar takes no keyboard)"; fi
    snap taskbar-click
  fi
fi
close_menu

echo "menu-check: $GOOD ok, $BAD failed"
[ "$BAD" -eq 0 ]
