#!/bin/sh
# terminal-menu-check.sh - does a right click in a terminal bring a menu, and do Copy and Paste work? With the real window manager (labwc) and
# the real terminal program (foot), worked with a mouse and a keyboard, the way a person works them.
#
#   sh desktop/tests/terminal-menu-check.sh [--out DIR] [--only NAME] [--python PROGRAM]
#
# A person has said that the right mouse button shows nothing in a terminal, and that no text can be copied or pasted there. The terminal
# program has no menu of its own, copies only with Ctrl+Shift+C and pastes only with Ctrl+Shift+V. Since version 0.5.4 its settings (made by the
# look program from desktop/data/look/foot.ini.in) put marked text on the clipboard at once, let Ctrl+V paste, and start personal-os-terminal-menu
# on a right click: a menu with Copy and Paste, which presses the terminal's own key for the one that is chosen (wtype). Whether the real
# terminal takes those settings, and whether the real window manager lets the menu find the pointer, take the keyboard and give both back,
# can only be seen with them. So this starts a desktop (labwc with the desktop's own keys and mouse, the terminal's settings as the look
# program makes them for a new account) and goes through:
#   settings      the terminal accepts the settings that the look program makes (--check-config)
#   marked        text that is marked with the mouse (a double click on a word) is on the clipboard
#   menu          a right click brings the menu, where the pointer is; Escape takes it away and nothing reaches the terminal
#   again         a second right click without moving the mouse brings it again (the terminal has the pointer back)
#   keyboard      Down and Enter choose Paste: what is on the clipboard arrives in the terminal
#   paste         a click on Paste does the same
#   copy          a click on Copy puts the marked text on the clipboard (after something else was put there)
#   beside        a click beside the menu takes it away, and what is typed afterwards reaches the terminal
#   twice         two right clicks, one right after the other, bring one menu and not two
#   held          the right button held down for a while: the menu comes where the pointer is when the button is let go
#   keys          Ctrl+V pastes, Ctrl+Shift+V pastes, and Ctrl+C alone still reaches the program in the terminal as the key that stops it
#   prompt        the same right click in a Command Prompt window (the same terminal program under another name)
# It prints "ok NAME", "FAIL NAME: ..." or "info NAME: ..." for each, keeps a picture of the screen at the steps in --out, and exits 1 when
# anything failed.
#
# The window manager runs on a screen that only exists in memory (Xvfb), and the mouse and the keyboard are that screen's (xdotool): they stay,
# as the ones of a real computer do. (A program that sends keys or clicks to the window manager directly makes a device of its own each time,
# and the first click or key after it is made can be lost; that would say nothing about the menu.)
#
# Needs: labwc foot Xvfb xdotool grim wl-copy wl-paste wtype dbus-run-session pgrep python3 with gi (Gtk 3 and GtkLayerShell). --python names
# the Python that runs the menu program, for a machine whose /usr/bin/python3 has no gi.
# Changes nothing outside the --out folder and its own temporary folder; stops only the programs it started.
set -u

HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)
INC=$REPO/image/config/includes.chroot
OUT=
ONLY=
PYTHON=
while [ $# -gt 0 ]; do
  case $1 in
    --out) OUT=$2; shift ;;
    --only) ONLY=$2; shift ;;
    --python) PYTHON=$2; shift ;;
    *) echo "terminal-menu-check.sh: unknown option: $1" >&2; exit 2 ;;
  esac
  shift
done
[ -n "$OUT" ] || OUT=$(mktemp -d)
mkdir -p "$OUT"
[ -n "$PYTHON" ] || PYTHON=/usr/bin/python3

for tool in labwc foot Xvfb xdotool grim wl-copy wl-paste wtype dbus-run-session pgrep "$PYTHON"; do
  command -v "$tool" >/dev/null 2>&1 || { echo "terminal-menu-check.sh: $tool is not installed" >&2; exit 2; }
done
if ! "$PYTHON" -c 'import gi; gi.require_version("Gtk", "3.0"); gi.require_version("GtkLayerShell", "0.1")' 2>/dev/null; then
  echo "terminal-menu-check.sh: $PYTHON has no gi with Gtk 3 and GtkLayerShell" >&2; exit 2
fi

GOOD=0
BAD=0
ok() { GOOD=$((GOOD + 1)); echo "ok $1"; }
bad() { BAD=$((BAD + 1)); echo "FAIL $1: $2"; }
info() { echo "info $1: $2"; }
wanted() { [ -z "$ONLY" ] || [ "$ONLY" = "$1" ]; }

echo "versions: $(labwc --version 2>&1 | head -n 1); $(foot --version 2>&1 | head -n 1); wtype $(dpkg-query -W -f='${Version}' wtype 2>/dev/null);" \
     "$(dpkg-query -W -f='${Package} ${Version}; ' libgtk-layer-shell0 libwlroots-0.18 libwlroots-0.19 libwlroots12t64 2>/dev/null)"

# ---- the programs of this tree on a path of their own ------------------------------------------------------
SCRATCH=$(mktemp -d)
BIN=$SCRATCH/bin
mkdir -p "$BIN"
for f in "$REPO"/desktop/bin/* "$REPO"/launcher/bin/*; do
  [ -f "$f" ] && ln -sf "$f" "$BIN/$(basename "$f")"
done
# what the desktop's mouse settings call for every click on a window (it closes the Start menu, which is not open here)
rm -f "$BIN/personal-os-menu"; printf '#!/bin/sh\nexit 0\n' > "$BIN/personal-os-menu"; chmod +x "$BIN/personal-os-menu"
# the menu program, with the Python that was named, writing down where its entries are and what it could not do
PLAN=$SCRATCH/plan
rm -f "$BIN/personal-os-terminal-menu"
cat > "$BIN/personal-os-terminal-menu" <<EOT
#!/bin/sh
PERSONAL_OS_TERMINAL_MENU_PLAN='$PLAN' exec '$PYTHON' '$REPO/desktop/bin/personal-os-terminal-menu' "\$@" 2>>'$OUT/menu-program.log'
EOT
chmod +x "$BIN/personal-os-terminal-menu"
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
  "$PYTHON" "$REPO/desktop/bin/personal-os-look" apply --force >/dev/null 2>&1
INI=$H/.config/foot/foot.ini
if [ ! -s "$INI" ]; then echo "terminal-menu-check.sh: the look program made no settings for the terminal" >&2; exit 2; fi
echo "terminal settings (the lines that matter here): $(grep -E '^(selection-target|clipboard-paste|select-extend|pipe-visible)=' "$INI" | tr '\n' ' ')"
# nothing of the desktop is started but the window manager
printf '#!/bin/sh\n' > "$H/.config/labwc/autostart"

# ---- the screen, the window manager ----------------------------------------------------------------------
ME=$(id -u)
PIDS=
ours() { # ours NAME-PATTERN: the process numbers of the programs of THIS desktop whose command line has the pattern
  for _p in $(pgrep -u "$ME" -f "$1" 2>/dev/null); do
    case $(ps -o stat= -p "$_p" 2>/dev/null) in Z*|"") continue ;; esac
    if [ -r "/proc/$_p/environ" ] && tr '\0' '\n' < "/proc/$_p/environ" 2>/dev/null | grep -qx "XDG_RUNTIME_DIR=$R"; then
      printf '%s\n' "$_p"
    fi
  done
}
cleanup() {
  for _p in $(ours 'personal-os-terminal-menu') $(ours 'foot ') $(ours "labwc -C $H/.config/labwc"); do kill "$_p" 2>/dev/null; done
  for _p in $PIDS; do kill "$_p" 2>/dev/null; done
  sleep 1
  if [ -n "${SCRATCH:-}" ] && [ -d "$SCRATCH" ]; then rm -rf "${SCRATCH:?}"; fi
}
trap cleanup EXIT INT TERM

Xvfb -displayfd 3 -screen 0 1280x800x24 -nolisten tcp 3> "$SCRATCH/display" > "$OUT/xvfb.log" 2>&1 &
PIDS="$PIDS $!"
i=0
while [ "$i" -lt 40 ] && [ ! -s "$SCRATCH/display" ]; do sleep 0.25; i=$((i + 1)); done
XD=:$(head -n 1 "$SCRATCH/display" 2>/dev/null)
if [ "$XD" = ":" ]; then echo "FAIL desktop-starts: the screen in memory (Xvfb) did not start"; exit 1; fi

export XDG_RUNTIME_DIR="$R" WLR_RENDERER=pixman XDG_SESSION_TYPE=wayland HOME="$H" XDG_CONFIG_HOME="$H/.config"
export XDG_DATA_DIRS="/usr/share" PATH="$BIN:$PATH" LANG=C.UTF-8 PERSONAL_OS_VIRTUAL=no
unset WAYLAND_DISPLAY DISPLAY
DISPLAY=$XD WLR_BACKENDS=x11 setsid dbus-run-session -- labwc -C "$H/.config/labwc" > "$OUT/labwc.log" 2>&1 &
i=0
while [ "$i" -lt 60 ] && [ ! -S "$R/wayland-0" ]; do sleep 0.5; i=$((i + 1)); done
if [ ! -S "$R/wayland-0" ]; then
  echo "FAIL desktop-starts: the window manager made no screen"
  tail -n 8 "$OUT/labwc.log" | cut -c 1-200
  exit 1
fi
export WAYLAND_DISPLAY=wayland-0
sleep 2
ok desktop-starts

# ---- the mouse, the keyboard and the eyes ----------------------------------------------------------------
X() { DISPLAY=$XD xdotool "$@" >/dev/null 2>&1; }
snap() { grim "$OUT/$1.png" 2>/dev/null; }
move() { X mousemove "$1" "$2"; sleep 0.3; }
menus() { ours 'personal-os-terminal-menu$'; }
menu_up() { [ -n "$(menus)" ]; }
wait_menu() { _n=0; rm -f "$PLAN"; while [ "$_n" -lt $(($1 * 5)) ]; do [ -s "$PLAN" ] && menu_up && return 0; sleep 0.2; _n=$((_n + 1)); done; return 1; }
wait_gone() { _n=0; while [ "$_n" -lt $(($1 * 5)) ]; do menu_up || return 0; sleep 0.2; _n=$((_n + 1)); done; return 1; }
# right_click: the right button, then the menu is waited for (its plan is made again each time)
right_click() { rm -f "$PLAN"; X click 3; _n=0; while [ "$_n" -lt 40 ]; do [ -s "$PLAN" ] && menu_up && { sleep 0.3; return 0; }; sleep 0.2; _n=$((_n + 1)); done; return 1; }
close_menu() { if menu_up; then X key Escape; wait_gone 4; fi; }
# plan_of NAME -> "X Y WIDTH HEIGHT" of the menu ("menu") or of one of its entries ("entry Copy")
plan_of() { sed -n "s/^$1 \\([0-9]* [0-9]* [0-9]* [0-9]*\\).*/\\1/p" "$PLAN" 2>/dev/null | head -n 1; }
# click_entry NAME: the pointer goes to the middle of the entry, then the left button
click_entry() {
  # shellcheck disable=SC2046
  set -- $(plan_of "entry $1")
  [ $# -eq 4 ] || return 1
  move $(($1 + $3 / 2)) $(($2 + $4 / 2)); X click 1
}
clip() { timeout 5 wl-paste -n 2>/dev/null; }
set_clip() { printf '%s' "$1" | wl-copy 2>/dev/null; sleep 0.4; }

# the terminal: a window as large as the screen, full of one long word, with a program that writes down every byte it is given
TYPED=$SCRATCH/typed
WORD=markme
start_terminal() {
  : > "$TYPED"
  setsid foot --maximized -T terminal-menu-check -e sh -c "stty raw -echo; i=0; while [ \$i -lt 400 ]; do printf '$WORD'; i=\$((i + 1)); done; cat >> '$TYPED'" > "$OUT/foot.log" 2>&1 &
  _n=0
  while [ "$_n" -lt 40 ] && [ -z "$(ours 'foot .*terminal-menu-check')" ]; do sleep 0.25; _n=$((_n + 1)); done
  sleep 1.5
}
typed() { cat "$TYPED" 2>/dev/null; }
forget() { : > "$TYPED"; }

if wanted settings; then
  out=$(foot --config="$INI" --check-config 2>&1); status=$?
  if [ "$status" -eq 0 ]; then ok terminal-accepts-the-settings; else bad terminal-accepts-the-settings "$(printf '%s' "$out" | tr '\n' ' ' | cut -c 1-300)"; fi
fi

start_terminal
if [ -z "$(ours 'foot .*terminal-menu-check')" ]; then
  bad terminal-opens "$(tail -n 3 "$OUT/foot.log" | tr '\n' ' ' | cut -c 1-300)"
  echo "terminal-menu-check: $GOOD ok, $BAD failed"
  exit 1
fi
snap terminal-open
# a click into the terminal first: it has the keyboard and the pointer
move 400 300; X click 1; sleep 0.5

if wanted marked; then
  set_clip "something else"
  move 400 120; X click --repeat 2 --delay 60 1; sleep 0.8
  got=$(clip)
  if printf '%s' "$got" | grep -Eq "^($WORD)+\$"; then ok marked-text-is-on-the-clipboard; else bad marked-text-is-on-the-clipboard "the clipboard holds: $(printf '%s' "$got" | cut -c 1-80)"; fi
  snap marked
fi

if wanted menu; then
  forget
  move 400 300
  if right_click; then
    ok right-click-brings-the-menu
    snap menu
    # shellcheck disable=SC2046
    set -- $(plan_of menu)
    if [ $# -eq 4 ] && [ "$1" -ge 396 ] && [ "$1" -le 404 ] && [ "$2" -ge 296 ] && [ "$2" -le 304 ]; then ok menu-is-where-the-pointer-is
    else bad menu-is-where-the-pointer-is "the pointer is at 400 300, the menu at: $(head -n 1 "$PLAN" 2>/dev/null)"; fi
    X key Escape
    if wait_gone 4; then ok escape-takes-the-menu-away; else bad escape-takes-the-menu-away "the menu stayed"; fi
    sleep 0.5
    if [ -z "$(typed)" ]; then ok escape-does-not-reach-the-terminal; else bad escape-does-not-reach-the-terminal "the terminal was given: $(typed | od -c | head -n 2 | tr '\n' ' ')"; fi
  else
    bad right-click-brings-the-menu "no menu came ($(tail -n 2 "$OUT/menu-program.log" 2>/dev/null | tr '\n' ' ' | cut -c 1-200))"
  fi
  close_menu
fi

if wanted again; then
  move 500 350
  if right_click; then
    X key Escape; wait_gone 4; sleep 0.4
    # the mouse is not moved: the terminal must have been given the pointer again when the menu went
    if right_click; then ok second-right-click-without-moving-brings-it-again; else bad second-right-click-without-moving-brings-it-again "no menu came"; fi
  else
    bad second-right-click-without-moving-brings-it-again "the first menu did not come"
  fi
  close_menu
fi

if wanted keyboard; then
  forget; set_clip "KEYB.ok"
  move 450 320
  if right_click; then
    X key Down; sleep 0.3; snap keyboard; X key Return
    wait_gone 4; sleep 0.8
    if [ "$(typed)" = "KEYB.ok" ]; then ok down-and-enter-paste; else bad down-and-enter-paste "the terminal was given: $(typed | cut -c 1-80)"; fi
  else
    bad down-and-enter-paste "no menu came"
  fi
  close_menu
fi

if wanted paste; then
  forget; set_clip "Pasted with the mouse"
  move 300 400
  if right_click; then
    click_entry Paste
    wait_gone 4; sleep 0.8
    if [ "$(typed)" = "Pasted with the mouse" ]; then ok click-on-paste-pastes; else bad click-on-paste-pastes "the terminal was given: $(typed | cut -c 1-80)"; fi
    # and once more, where the pointer now is (on what was the entry): the terminal has the pointer again
    forget
    if right_click; then
      click_entry Paste; wait_gone 4; sleep 0.8
      if [ "$(typed)" = "Pasted with the mouse" ]; then ok click-on-paste-a-second-time; else bad click-on-paste-a-second-time "the terminal was given: $(typed | cut -c 1-80)"; fi
    else
      bad click-on-paste-a-second-time "no menu came"
    fi
  else
    bad click-on-paste-pastes "no menu came"
  fi
  close_menu
fi

if wanted copy; then
  move 400 120; X click --repeat 2 --delay 60 1; sleep 0.8
  set_clip "something else"
  move 600 300
  if right_click; then
    click_entry Copy
    wait_gone 4; sleep 0.8
    got=$(clip)
    if printf '%s' "$got" | grep -Eq "^($WORD)+\$"; then ok click-on-copy-copies; else bad click-on-copy-copies "the clipboard holds: $(printf '%s' "$got" | cut -c 1-80)"; fi
  else
    bad click-on-copy-copies "no menu came"
  fi
  close_menu
fi

if wanted beside; then
  forget
  move 500 300
  if right_click; then
    move 900 600; X click 1
    if wait_gone 4; then ok click-beside-takes-the-menu-away; else bad click-beside-takes-the-menu-away "the menu stayed"; fi
    sleep 0.5
    X type "xy"; sleep 0.6
    if [ "$(typed)" = "xy" ]; then ok typing-reaches-the-terminal-afterwards; else bad typing-reaches-the-terminal-afterwards "the terminal was given: $(typed | od -c | head -n 2 | tr '\n' ' ')"; fi
  else
    bad click-beside-takes-the-menu-away "no menu came"
  fi
  close_menu
fi

if wanted twice; then
  forget
  move 520 420
  rm -f "$PLAN"
  X click --repeat 2 --delay 30 3
  if wait_menu 6; then
    sleep 1.5
    count=$(menus | grep -c .)
    if [ "$count" -eq 1 ]; then ok two-quick-right-clicks-bring-one-menu; else bad two-quick-right-clicks-bring-one-menu "$count menus are open"; fi
    X key Escape; sleep 1
    if menu_up; then bad one-escape-takes-it-away "a menu is still open"; else ok one-escape-takes-it-away; fi
  else
    # (the second click can land on the first menu's sheet, which takes it for a click beside the menu and goes)
    info two-quick-right-clicks "no menu stayed open: the second click closed the first menu"
  fi
  close_menu; close_menu
fi

if wanted held; then
  move 700 500
  rm -f "$PLAN"
  X mousedown 3; sleep 1.5
  if [ -s "$PLAN" ]; then info held-button "the menu was shown while the button was held: $(head -n 1 "$PLAN")"; fi
  X mouseup 3
  if wait_menu 4; then
    sleep 0.5
    # shellcheck disable=SC2046
    set -- $(plan_of menu)
    if [ $# -eq 4 ] && [ "$1" -ge 696 ] && [ "$1" -le 704 ] && [ "$2" -ge 496 ] && [ "$2" -le 504 ]; then ok held-button-menu-is-where-the-pointer-is
    else bad held-button-menu-is-where-the-pointer-is "the pointer is at 700 500, the menu at: $(head -n 1 "$PLAN" 2>/dev/null)"; fi
    snap held
  else
    bad held-button-menu-is-where-the-pointer-is "no menu came after the button was let go"
  fi
  close_menu
fi

if wanted keys; then
  forget; set_clip "V1."
  X key ctrl+v; sleep 0.6
  if [ "$(typed)" = "V1." ]; then ok ctrl-v-pastes; else bad ctrl-v-pastes "the terminal was given: $(typed | od -c | head -n 2 | tr '\n' ' ')"; fi
  forget; set_clip "V2."
  X key ctrl+shift+v; sleep 0.6
  if [ "$(typed)" = "V2." ]; then ok ctrl-shift-v-pastes; else bad ctrl-shift-v-pastes "the terminal was given: $(typed | od -c | head -n 2 | tr '\n' ' ')"; fi
  forget
  X key ctrl+c; sleep 0.6
  if [ "$(od -An -c "$TYPED" | tr -d ' \n')" = "003" ]; then ok ctrl-c-still-reaches-the-program; else bad ctrl-c-still-reaches-the-program "the terminal was given: $(od -c "$TYPED" | head -n 2 | tr '\n' ' ')"; fi
  move 400 120; X click --repeat 2 --delay 60 1; sleep 0.6
  set_clip "something else"
  X key ctrl+shift+c; sleep 0.6
  got=$(clip)
  if printf '%s' "$got" | grep -Eq "^($WORD)+\$"; then ok ctrl-shift-c-copies; else bad ctrl-shift-c-copies "the clipboard holds: $(printf '%s' "$got" | cut -c 1-80)"; fi
fi

if wanted prompt; then
  for _p in $(ours 'foot .*terminal-menu-check'); do kill "$_p" 2>/dev/null; done
  sleep 1
  setsid "$PYTHON" "$REPO/desktop/bin/personal-os-cmd" --window > "$OUT/prompt.log" 2>&1 &
  _n=0
  while [ "$_n" -lt 40 ] && [ -z "$(ours 'foot --app-id=personal-os-cmd')" ]; do sleep 0.25; _n=$((_n + 1)); done
  sleep 2
  if [ -n "$(ours 'foot --app-id=personal-os-cmd')" ]; then
    # the middle of the screen: the window is put there
    move 512 384; X click 1; sleep 0.5
    if right_click; then ok right-click-in-the-command-prompt-brings-the-menu; else bad right-click-in-the-command-prompt-brings-the-menu "no menu came"; fi
    snap prompt
    close_menu
  else
    bad right-click-in-the-command-prompt-brings-the-menu "the Command Prompt window did not open ($(tail -n 2 "$OUT/prompt.log" | tr '\n' ' ' | cut -c 1-200))"
  fi
  for _p in $(ours 'foot --app-id=personal-os-cmd'); do kill "$_p" 2>/dev/null; done
fi

if [ -s "$OUT/menu-program.log" ]; then info what-the-menu-program-said "$(tr '\n' ' ' < "$OUT/menu-program.log" | cut -c 1-400)"; fi
echo "terminal-menu-check: $GOOD ok, $BAD failed"
[ "$BAD" -eq 0 ]
