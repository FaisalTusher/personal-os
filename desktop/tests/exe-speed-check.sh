#!/bin/sh
# exe-speed-check.sh - how long do the steps of starting a .exe program take under Debian 13's Wine, one by one?
#
# People wait for .exe programs: once for the drive that Wine makes for them (the "C: drive"), and again, a little, at
# every start. This script puts a number on each step, on a throw-away Debian 13 that has the packages of the .exe layer
# (exe-check.sh puts them there and calls this script; it can also be run by itself in the same kind of container):
#
#   - making the drive (wineboot --init, with the add-ons for .NET and for web pages off, as open-app does), plainly and
#     in the sandbox, and what the drive holds (its size, its biggest folders, how many of the system's files in it are only
#     placeholders), so that what takes the time can be told from what only looks big
#   - what copying a finished drive costs (a plain copy, one made of hard links, one made of symbolic links), to tell
#     whether a ready-made drive could be handed out faster than Wine makes one, and whether a program starts in each
#   - the start of a program that does nothing (a 64-bit one and a 32-bit one), with Wine's background service not running
#     yet (what the first program after a pause costs), already running, and kept running on purpose (wineserver -p)
#   - the time until the window of a program shows, in the same three ways
#   - the same through this system's sandbox, where the container lets the sandbox be made
#
# It prints lines that begin with "SPEED". It changes nothing in the project. It is meant for a container that is
# thrown away, as administrator.
#
# Usage:  sh desktop/tests/exe-speed-check.sh [--out DIR]
# From exe-check.sh the screen :77 (Xvfb), SANDBOX, SANDBOX_WORKS and DL are handed over as environment; by itself
# the script starts its own screen and makes its own programs.
set -u

OUT=${SPEED_OUT:-/tmp/exe-speed}
while [ "$#" -gt 0 ]; do
  case $1 in
    --out) OUT=${2:?}; shift 2 ;;
    *) echo "exe-speed-check: unknown word $1" >&2; exit 2 ;;
  esac
done
[ "$(id -u)" = 0 ] || { echo "exe-speed-check: run it as administrator, in a container made to be thrown away" >&2; exit 2; }
REPO=$(cd "$(dirname "$0")/../.." && pwd -P)
SANDBOX=${SANDBOX:-$REPO/launcher/bin/personal-os-sandbox}
SANDBOX_WORKS=${SANDBOX_WORKS:-unknown}
mkdir -p "$OUT"
DL=${DL:-$OUT/dl}
mkdir -p "$DL"
if ! id tester >/dev/null 2>&1; then useradd -m -s /bin/sh tester; fi
chown tester "$OUT" "$DL"

OWN_SCREEN=
if [ -z "${SPEED_SCREEN:-}" ]; then
  Xvfb :79 -screen 0 1024x768x24 >/tmp/xvfb-speed.log 2>&1 &
  OWN_SCREEN=$!
  sleep 3
  SCREEN=:79
else
  SCREEN=$SPEED_SCREEN
fi
cleanup() { if [ -n "$OWN_SCREEN" ]; then kill "$OWN_SCREEN" 2>/dev/null; fi; }
trap cleanup EXIT

now() { date +%s.%N; }
span() { awk -v a="$1" -v b="$2" 'BEGIN { printf "%.2f", b - a }'; }
say() { echo "SPEED $*"; }

echo "--- speed of the steps of starting a .exe program"
say "computer: $(nproc) processors, $(awk '/MemTotal/ {printf "%d MB", $2 / 1024}' /proc/meminfo) memory; $(wine --version 2>&1 | head -n 1); folder system: $(stat -f -c %T "$OUT")"

# ---- two small programs, made here: one that does nothing and one that shows a window ------------------------------
cat > "$DL/quick.c" <<'EOF'
int main(void) { return 0; }
EOF
cat > "$DL/speed-window.c" <<'EOF'
#include <windows.h>
static LRESULT CALLBACK proc(HWND w, UINT m, WPARAM a, LPARAM b) {
  if (m == WM_DESTROY) { PostQuitMessage(0); return 0; }
  return DefWindowProc(w, m, a, b);
}
int WINAPI WinMain(HINSTANCE i, HINSTANCE p, LPSTR c, int n) {
  WNDCLASS k = {0};
  k.lpfnWndProc = proc; k.hInstance = i; k.lpszClassName = "probe"; k.hbrBackground = (HBRUSH)(COLOR_WINDOW + 1);
  RegisterClass(&k);
  HWND w = CreateWindow("probe", "Speed window probe", WS_OVERLAPPEDWINDOW | WS_VISIBLE, 100, 100, 400, 300, 0, 0, i, 0);
  if (!w) return 3;
  MSG m;
  while (GetMessage(&m, 0, 0, 0)) { TranslateMessage(&m); DispatchMessage(&m); }
  return 0;
}
EOF
x86_64-w64-mingw32-gcc -O1 -o "$DL/quick64.exe" "$DL/quick.c" 2>/tmp/mingw-speed.log || { echo "quick64.exe was NOT made"; head -n 3 /tmp/mingw-speed.log; }
x86_64-w64-mingw32-gcc -mwindows -O1 -o "$DL/speed-window64.exe" "$DL/speed-window.c" 2>>/tmp/mingw-speed.log || echo "speed-window64.exe was NOT made"
if apt-get -o Acquire::Retries=5 install -y --no-install-recommends gcc-mingw-w64-i686 >/tmp/mingw32.log 2>&1; then
  i686-w64-mingw32-gcc -O1 -o "$DL/quick32.exe" "$DL/quick.c" 2>>/tmp/mingw-speed.log || echo "quick32.exe was NOT made"
else
  echo "the 32-bit compiler could not be installed"
fi
chown -R tester "$DL"

# ---- how a program is run -----------------------------------------------------------------------------------------
# tw HOME PREFIX COMMAND...: as the ordinary user, on the screen in memory, with what open-app hands to Wine
# (every call has a time limit: the first run of this check stood still for 40 minutes in one of them, so that the
# job had to be cancelled and nothing was told; with the limit a stuck call is said, and the rest goes on)
tw() {
  _h=$1; _p=$2; shift 2
  su tester -c "HOME=$_h WINEPREFIX=$_p DISPLAY=$SCREEN WINEDEBUG=-all WINEDLLOVERRIDES='winedbg.exe=d' timeout -k 5 ${TW_LIMIT:-150} $*"
}
# make_drive NAME -> makes the drive $OUT/NAME/drive the way open-app does and prints how long it took
make_drive() {
  _w=$OUT/$1
  rm -rf "$_w"; mkdir -p "$_w/home" "$_w/drive"; chown -R tester "$_w"
  _t0=$(now)
  su tester -c "HOME=$_w/home WINEPREFIX=$_w/drive DISPLAY=$SCREEN WINEDLLOVERRIDES='mscoree=d;mshtml=d' WINEDEBUG=-all timeout 400 wineboot --init" >/dev/null 2>&1
  _t1=$(now)
  span "$_t0" "$_t1"
}
# (the service is called wineserver64 on this system, so the plain name of "wineserver" is not a name that pgrep can find
# with -x; the first version of this check never waited for the service to end, and the next start of a program met a
# service that was still shutting down)
stop_server() { # HOME PREFIX: ends Wine's background service of that drive and waits until it is gone
  _s0=$(now)
  TW_LIMIT=30 tw "$1" "$2" "wineserver -k" >/dev/null 2>&1; _krc=$?
  TW_LIMIT=30 tw "$1" "$2" "wineserver -w" >/dev/null 2>&1; _wrc=$?
  # (its own counter: the loops that call this function count with _i, and a shared name made every one of them start over
  # at each turn, for ever; that, and not Wine, was why the first two runs of this check never came to an end)
  _sw=0
  while [ "$_sw" -lt 40 ] && pgrep -u tester wineserver >/dev/null 2>&1; do sleep 0.25; _sw=$((_sw + 1)); done
  _s1=$(now)
  # said only when something was odd (a call that did not end by itself, or a service that would not go)
  if [ "$_krc" = 124 ] || [ "$_wrc" = 124 ] || [ "$_sw" -ge 40 ]; then
    say "  (ending the service: kill said $_krc, wait said $_wrc, $(span "$_s0" "$_s1") s, still there: $(pgrep -u tester -c wineserver 2>/dev/null))"
    wine_state
  fi
}
# what is running of Wine, for the moment a call was stopped by its time limit
wine_state() {
  say "what runs of Wine now:"
  # shellcheck disable=SC2009  # the list of every process with its times is wanted, not only the numbers of some
  ps -u tester -o pid,ppid,etime,stat,args --sort=start_time 2>/dev/null | grep -i -E 'wine|services|explorer|plugplay|winedevice|svchost|su ' | grep -v grep | cut -c1-200 | head -n 20
}

# ---- 1. making the drive ----------------------------------------------------------------------------------------
echo "--- making the drive"
T=$(make_drive base)
D=$OUT/base/drive
say "make the drive (wineboot --init), plainly: $T s"
say "the drive: $(du -sm "$D" 2>/dev/null | cut -f1) MB in $(find "$D" -type f 2>/dev/null | wc -l) files, $(find "$D" -type l 2>/dev/null | wc -l) links"
say "biggest folders of drive C: $(cd "$D/drive_c" 2>/dev/null && du -sm ./* ./windows/* 2>/dev/null | sort -rn | head -n 8 | awk '{printf "%s=%sMB ", $2, $1}')"
say "system32: $(du -sm "$D/drive_c/windows/system32" 2>/dev/null | cut -f1) MB in $(find "$D/drive_c/windows/system32" -type f 2>/dev/null | wc -l) files; syswow64: $(du -sm "$D/drive_c/windows/syswow64" 2>/dev/null | cut -f1) MB in $(find "$D/drive_c/windows/syswow64" -type f 2>/dev/null | wc -l) files"
_all=$(find "$D/drive_c/windows/system32" -name '*.dll' -type f 2>/dev/null | wc -l)
_fake=$(grep -l -a "Wine placeholder DLL" "$D"/drive_c/windows/system32/*.dll 2>/dev/null | wc -l)
say "system32's dll files: $_all, of which placeholders (small stand-ins): $_fake; the biggest files there: $(find "$D/drive_c/windows/system32" -name '*.dll' -type f -printf '%s %f\n' 2>/dev/null | sort -rn | head -n 4 | awk '{printf "%s=%dKB ", $2, $1 / 1024}')"
say "the registry files: $(find "$D" -maxdepth 1 -name '*.reg' -type f -printf '%f=%sB ' 2>/dev/null)"
say "what wineboot leaves running: $(pgrep -u tester -a 'wineserver|services|winedevice|plugplay|explorer|svchost|rpcss' 2>/dev/null | awk '{print $2}' | sort | uniq -c | awk '{printf "%s x%s ", $2, $1}')"
stop_server "$OUT/base/home" "$D"

if [ "$SANDBOX_WORKS" = yes ]; then
  _w=$OUT/sandbox-make
  rm -rf "$_w"; mkdir -p "$_w/home" "$_w/drive"; chown -R tester "$_w"
  _t0=$(now)
  su tester -c "HOME=$_w/home XDG_RUNTIME_DIR=$_w/run DISPLAY=$SCREEN WINEDLLOVERRIDES='mscoree=d;mshtml=d' WINEDEBUG=-all timeout 400 sh $SANDBOX --wineprefix $_w/drive -- wineboot --init" >/dev/null 2>&1
  _t1=$(now)
  say "make the drive in the sandbox: $(span "$_t0" "$_t1") s"
  rm -rf "$_w"
fi

# a second wineboot on a finished drive, and an update
_t0=$(now); tw "$OUT/base/home" "$D" "wineboot --init" >/dev/null 2>&1; _t1=$(now)
say "wineboot --init again on the finished drive: $(span "$_t0" "$_t1") s"
stop_server "$OUT/base/home" "$D"
_t0=$(now); tw "$OUT/base/home" "$D" "wineboot -u" >/dev/null 2>&1; _t1=$(now)
say "wineboot -u (update) on the finished drive: $(span "$_t0" "$_t1") s"
stop_server "$OUT/base/home" "$D"

# ---- 2. copying a finished drive ---------------------------------------------------------------------------------
echo "--- copying a finished drive"
for how in "cp -a" "cp -al" "cp -as"; do
  _c=$OUT/copy
  rm -rf "$_c"; mkdir -p "$_c"
  _t0=$(now)
  case $how in
    "cp -as") cp -as "$D" "$_c/drive" 2>/dev/null ;;
    *) $how "$D" "$_c/drive" 2>/dev/null ;;
  esac
  _t1=$(now)
  say "$how of the finished drive: $(span "$_t0" "$_t1") s ($(du -sm "$_c/drive" 2>/dev/null | cut -f1) MB counted)"
  chown -R tester "$_c" 2>/dev/null
  mkdir -p "$_c/home"; chown tester "$_c/home"
  _t0=$(now)
  tw "$_c/home" "$_c/drive" "wine $DL/quick64.exe" >/dev/null 2>&1; _rc=$?
  _t1=$(now)
  say "  a program started in that copy: exit $_rc after $(span "$_t0" "$_t1") s"
  stop_server "$_c/home" "$_c/drive"
done
rm -rf "$OUT/copy"

# ---- 3. starting programs ------------------------------------------------------------------------------------------
H=$OUT/base/home
# the same program again and again: $1 is the label, $2 the command (a program name for wine), $3 how many times,
# $4 what to do before each (stop = Wine's service is ended first, none = it is left as it is)
repeat_run() {
  _label=$1; _prog=$2; _n=$3; _before=$4
  say "starting now: $_label"
  _list=
  _i=0
  while [ "$_i" -lt "$_n" ]; do
    if [ "$_before" = stop ]; then stop_server "$H" "$D"; sleep 1; fi
    _t0=$(now)
    TW_LIMIT=45 tw "$H" "$D" "wine $_prog" >/dev/null 2>&1; _rc=$?
    _t1=$(now)
    _list="$_list$(span "$_t0" "$_t1")$([ "$_rc" = 124 ] && echo '(stuck: stopped by the time limit)')$([ "$_rc" != 0 ] && [ "$_rc" != 124 ] && echo "(exit $_rc)") "
    if [ "$_rc" != 0 ]; then wine_state; fi
    _i=$((_i + 1))
  done
  say "$_label: $_list s"
}
echo "--- starting a program that does nothing (from the shell to its end)"
if [ -s "$DL/quick64.exe" ]; then
  repeat_run "64-bit, Wine's service not running before each start" "$DL/quick64.exe" 3 stop
  repeat_run "64-bit, the service left running (one start right after the other)" "$DL/quick64.exe" 3 none
  tw "$H" "$D" "wineserver -p" >/dev/null 2>&1
  sleep 2
  repeat_run "64-bit, the service kept running on purpose (wineserver -p)" "$DL/quick64.exe" 3 none
  stop_server "$H" "$D"
fi
if [ -s "$DL/quick32.exe" ]; then
  repeat_run "32-bit, Wine's service not running before each start" "$DL/quick32.exe" 3 stop
  repeat_run "32-bit, the service left running" "$DL/quick32.exe" 3 none
  stop_server "$H" "$D"
fi

# the time until a window shows
window_time() { # LABEL BEFORE(stop|none)
  _label=$1; _before=$2
  _list=
  _i=0
  while [ "$_i" -lt 3 ]; do
    if [ "$_before" = stop ]; then stop_server "$H" "$D"; sleep 1; fi
    _t0=$(now)
    tw "$H" "$D" "wine $DL/speed-window64.exe" >/dev/null 2>&1 &
    _wp=$!
    if DISPLAY=$SCREEN timeout 90 xdotool search --sync --onlyvisible --name 'Speed window probe' >/dev/null 2>&1; then
      _t1=$(now); _list="$_list$(span "$_t0" "$_t1") "
    else
      _list="${_list}none "
    fi
    stop_server "$H" "$D"
    kill "$_wp" 2>/dev/null; wait "$_wp" 2>/dev/null
    _i=$((_i + 1))
  done
  say "$_label: $_list s"
}
echo "--- the time until the window of a program shows"
if [ -s "$DL/speed-window64.exe" ]; then
  window_time "window, Wine's service not running before each start" stop
  tw "$H" "$D" "wineserver -p" >/dev/null 2>&1
  sleep 2
  window_time "window, the service kept running on purpose (wineserver -p)" none
  stop_server "$H" "$D"
fi

# ---- 4. the same through the sandbox -------------------------------------------------------------------------------
if [ "$SANDBOX_WORKS" = yes ] && [ -s "$DL/quick64.exe" ]; then
  echo "--- through the sandbox"
  _w=$OUT/sbx
  rm -rf "$_w"; mkdir -p "$_w/home" "$_w/drive" "$_w/run"; chown -R tester "$_w"; chmod 700 "$_w/run"
  su tester -c "HOME=$_w/home XDG_RUNTIME_DIR=$_w/run DISPLAY=$SCREEN WINEDLLOVERRIDES='mscoree=d;mshtml=d' WINEDEBUG=-all timeout 400 sh $SANDBOX --wineprefix $_w/drive -- wineboot --init" >/dev/null 2>&1
  _list=
  _i=0
  while [ "$_i" -lt 3 ]; do
    _t0=$(now)
    su tester -c "HOME=$_w/home XDG_RUNTIME_DIR=$_w/run DISPLAY=$SCREEN WINEDEBUG=-all WINEDLLOVERRIDES='winedbg.exe=d' timeout 120 sh $SANDBOX --wineprefix $_w/drive --ro $DL/quick64.exe -- wine $DL/quick64.exe" >/dev/null 2>&1
    _t1=$(now)
    _list="$_list$(span "$_t0" "$_t1") "
    _i=$((_i + 1))
  done
  say "64-bit start in the sandbox (the sandbox, and Wine's service in it, new each time): $_list s"
  rm -rf "$_w"
fi

rm -rf "$OUT/base"
echo "--- end of the speed measures"
