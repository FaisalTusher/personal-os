#!/bin/sh
# rustdesk-helper-check.sh - run the real set-up program of the RustDesk layer (launcher/bin/personal-os-add-rustdesk)
# in a bare container of the base system's release, and look at what it did.
#
# It is for a cloud container that is thrown away afterwards (the Desktop check runs it): it installs a package, makes a user, and
# the set-up program fetches one file from the makers of RustDesk and puts it in with apt. In order:
#   1. it measures the disk, runs the set-up program (--yes) and measures again; apt's own words about what it had to fetch and
#      what it added are printed, so that the sizes in desktop/modules/rustdesk.module can be set from facts (the container is
#      bare: on the installed system most of the libraries are there already, so the real figures are smaller);
#   2. the set-up program's own check (--check), then RustDesk, started from /usr/bin as an ordinary user on a virtual screen:
#      its windows, a picture of the screen, its ID, its version, the memory its processes use;
#   3. the set-up program again (it must only switch the service on, and fetch nothing), --stop, --remove (the package must be
#      gone), and one more install after the removal.
# NOT tried here: the background service (a container has no init system), this system's own desktop (Wayland: showing the screen to
# another computer), a connection to another computer.
#
# Usage: sh rustdesk-helper-check.sh [--out DIR] [--no-apt] [--wait SECONDS]
#   --out DIR        where to keep what is made (default /tmp/rustdesk-helper)
#   --no-apt         install no tools (for the tests of this script)
#   --wait SECONDS   how long the program is given to open (default 40)
# For the tests of this script: RUSTDESK_HELPER=FILE is run in place of the set-up program of this tree, and RUSTDESK_BIN=FILE is
# opened in place of /usr/bin/rustdesk.
# Exit codes: 0 it ran (the answer is in the output), 2 bad usage, 5 the tools of the check could not be installed, 6 not run as
# root.

set -u

OUT=/tmp/rustdesk-helper
NOAPT=0
WAIT=40
USAGE="Usage: sh rustdesk-helper-check.sh [--out DIR] [--no-apt] [--wait SECONDS]"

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
  echo "rustdesk-helper-check: run it as root, in a container that is thrown away (it installs a package and makes a user)" >&2
  exit 6
fi

REPO=$(cd "$(dirname "$0")/../.." && pwd -P)
HELPER=${RUSTDESK_HELPER:-$REPO/launcher/bin/personal-os-add-rustdesk}
BIN=${RUSTDESK_BIN:-/usr/bin/rustdesk}
STARTED=$(date +%s)

say() { printf '%s\n' "$*"; }
section() { printf '\n== %s\n' "$*"; }
used_kb() { df -Pk / | awk 'NR == 2 { print $3 }'; }

if [ ! -f "$HELPER" ]; then
  echo "rustdesk-helper-check: the set-up program is not at $HELPER" >&2
  exit 2
fi

list_windows() { # the names of the windows that are showing
  DISPLAY=:77 xdotool search --onlyvisible --name '.' 2>/dev/null | while read -r _w; do
    _n=$(DISPLAY=:77 xdotool getwindowname "$_w" 2>/dev/null | cut -c 1-44)
    [ -n "$_n" ] || continue
    printf '[%s] ' "$_n"
  done
}

picture() { # NAME -> a picture of the screen, kept, and written into the log (as text) so that it can be seen from there
  DISPLAY=:77 import -window root -resize 640x400 "$OUT/pics/$1.png" 2>/dev/null || return 0
  echo "PICTURE-BEGIN $1"
  base64 "$OUT/pics/$1.png" 2>/dev/null
  echo "PICTURE-END $1"
}

as_tester() { # SECONDS COMMAND... -> the command, as the ordinary user, on the virtual screen, ended after SECONDS
  _secs=$1; shift
  su tester -c "cd /tmp && env HOME=/home/tester DISPLAY=:77 XDG_RUNTIME_DIR=/tmp/xdg-tester LIBGL_ALWAYS_SOFTWARE=1 GDK_BACKEND=x11 NO_AT_BRIDGE=1 timeout $_secs $*"
}

pkg_state() { # -> "installed 1.5.5" or "not installed"
  _st=$(dpkg-query -W -f='${db:Status-Status} ${Version}' rustdesk 2>/dev/null)
  case $_st in installed*) printf '%s' "$_st" ;; *) printf 'not installed' ;; esac
}

run_helper() { # LOGNAME ARGS... -> runs the set-up program, keeps what it says, says the exit status and the lines that matter
  _name=$1; shift
  _t=$(date +%s)
  sh "$HELPER" "$@" >"$OUT/$_name.log" 2>&1 </dev/null
  _rc=$?
  say "exit status: $_rc, after $(( $(date +%s) - _t )) seconds"
  H_RC=$_rc
  say "its steps: $(sed -n 's/^STEP: //p' "$OUT/$_name.log" | tr '\n' '|' | cut -c 1-300)"
  grep -E 'Need to get|After this operation|newly installed|^personal-os-add-rustdesk:|^E: |^W: ' "$OUT/$_name.log" | cut -c 1-300 | head -n 12
  say "the end of what it said:"
  tail -n 8 "$OUT/$_name.log" | cut -c 1-240
}

mkdir -p "$OUT/pics" "$OUT/run"
chmod 755 "$OUT" "$OUT/pics"
id tester >/dev/null 2>&1 || useradd -m -s /bin/sh tester
chown tester "$OUT/run"
mkdir -p /tmp/xdg-tester
chown tester /tmp/xdg-tester
chmod 700 /tmp/xdg-tester

section "the container before"
say "release: $(sed -n 's/^VERSION_CODENAME=//p' /etc/os-release | head -n 1); processor: $(dpkg --print-architecture 2>/dev/null); free: $(df -m / | awk 'NR == 2 { print $4 }') MB"
say "a program to fetch with: wget $(command -v wget >/dev/null 2>&1 && echo yes || echo no), curl $(command -v curl >/dev/null 2>&1 && echo yes || echo no); the list of trusted certificates: $([ -s /etc/ssl/certs/ca-certificates.crt ] && echo yes || echo no)"
say "the package now: $(pkg_state)"
if [ "$NOAPT" -eq 0 ]; then
  # the lists of what the package archive offers are made now, so that they are not counted as what RustDesk costs
  apt-get -o Acquire::Retries=5 update >/dev/null 2>&1
fi
USED0=$(used_kb)

# ---- 1. the set-up program --------------------------------------------------------------------------------------------------
section "the plan that the set-up program shows (nothing is changed)"
sh "$HELPER" --plan 2>&1 | head -n 40 | cut -c 1-200

section "the set-up program, with --yes"
run_helper helper-1 --yes
H1_RC=$H_RC
USED1=$(used_kb)
say "the package after: $(pkg_state)"
say "DISK: the disk in use grew by $(( (USED1 - USED0) / 1024 )) MB (what the set-up program fetched, plus what apt added, plus RustDesk itself; the file it fetched is gone again)"
say "the program: $(find "$BIN" -maxdepth 0 -printf '%p, %y, links to: %l' 2>&1 | cut -c 1-160)"
say "what was left behind: $(find /tmp -maxdepth 1 -name 'personal-os-rustdesk.*' 2>/dev/null | wc -l) work folders in /tmp"

section "the set-up program's own check"
sh "$HELPER" --check >"$OUT/check.log" 2>&1
CHECK_RC=$?
cut -c 1-240 "$OUT/check.log"
say "exit status: $CHECK_RC"

# ---- 2. open it ------------------------------------------------------------------------------------------------------------
if [ "$NOAPT" -eq 0 ]; then
  section "tools to look at the screen"
  apt-get -o Acquire::Retries=5 update >/dev/null 2>&1
  if ! apt-get -o Acquire::Retries=5 install -y --no-install-recommends xvfb xdotool imagemagick procps util-linux \
      libgl1-mesa-dri libegl1 libegl-mesa0 libglx-mesa0 libgles2 fonts-dejavu-core >/dev/null 2>"$OUT/apt-tools.err"; then
    say "the tools could not be installed:"
    tail -n 5 "$OUT/apt-tools.err"
    exit 5
  fi
  say "done"
fi

section "open RustDesk as an ordinary user on a virtual screen"
Xvfb :77 -screen 0 1280x800x24 -ac -nolisten tcp >"$OUT/xvfb.log" 2>&1 &
XVFB_PID=$!
sleep 3
cat > "$OUT/run/start.sh" <<EOF
#!/bin/sh
cd /tmp
timeout $((WAIT + 90)) '$BIN' > '$OUT/run/gui.log' 2>&1
echo "\$?" > '$OUT/run/gui.exit'
EOF
chmod 755 "$OUT/run/start.sh"
as_tester 5 "setsid sh '$OUT/run/start.sh' >/dev/null 2>&1 &" >/dev/null 2>&1
sleep "$WAIT"
WINDOWS=$(list_windows)
ALIVE=no
if pgrep -u tester -x rustdesk >/dev/null 2>&1 || pgrep -u tester -f "$BIN" >/dev/null 2>&1; then ALIVE=yes; fi
say "the program still runs after $WAIT seconds: $ALIVE"
if [ -s "$OUT/run/gui.exit" ]; then say "it ended, with the code $(cat "$OUT/run/gui.exit")"; fi
say "windows: ${WINDOWS:-none}"
picture rustdesk-helper-window
say "MEMORY: the processes of RustDesk use $(ps -u tester -o rss= -o args= 2>/dev/null | awk '/rustdesk/ { s += $1 } END { printf "%d", s / 1024 }') MB (resident, summed; shared parts are counted once for each process)"
say "what the program wrote while it ran (the last 12 lines):"
tail -n 12 "$OUT/run/gui.log" 2>/dev/null | cut -c 1-220
THE_ID=$(as_tester 30 "'$BIN' --get-id" 2>/dev/null | tail -n 1 | tr -cd '0-9A-Za-z' | cut -c 1-40)
THE_VERSION=$(as_tester 20 "'$BIN' --version" 2>&1 | tail -n 1 | tr -cd '0-9A-Za-z. _-' | cut -c 1-40)
say "its ID (--get-id): ${THE_ID:-nothing}"
say "its version (--version): ${THE_VERSION:-nothing}"
pkill -u tester >/dev/null 2>&1
kill "$XVFB_PID" >/dev/null 2>&1

# ---- 3. the second time, stop, remove, again ---------------------------------------------------------------------------------
section "the set-up program again (RustDesk is there: it may only switch the service on, and must fetch nothing)"
run_helper helper-2 --yes
H2_RC=$H_RC
say "did it fetch again: $(grep -c -E 'Fetching RustDesk' "$OUT/helper-2.log") time(s) (0 is right)"

section "--stop"
run_helper helper-stop --stop
HS_RC=$H_RC
say "the package after --stop: $(pkg_state) (stopping does not remove it)"

section "--remove --yes"
run_helper helper-remove --remove --yes
HR_RC=$H_RC
say "the package after --remove: $(pkg_state)"
say "the program after --remove: $([ -e "$BIN" ] && echo "still there" || echo "gone")"
say "its own check after the removal: $(sh "$HELPER" --check 2>&1 | head -n 1 | cut -c 1-160)"

section "the set-up program once more, after the removal (the libraries are there; only RustDesk is fetched)"
run_helper helper-3 --yes
H3_RC=$H_RC
say "the package after: $(pkg_state)"

# ---- 4. the answer ----------------------------------------------------------------------------------------------------------
section "result"
_bad=
[ "$H1_RC" -eq 0 ] || _bad="$_bad the first run ended with $H1_RC;"
case $(pkg_state) in "installed 1.5.5") ;; *) _bad="$_bad the package is not installed in the expected version at the end;" ;; esac
[ "$CHECK_RC" -eq 0 ] || _bad="$_bad its own check found a problem;"
[ "$ALIVE" = yes ] && [ -n "$WINDOWS" ] || _bad="$_bad RustDesk showed no window (runs: $ALIVE);"
case $THE_ID in [0-9][0-9][0-9][0-9][0-9][0-9]*) ;; *) _bad="$_bad no ID number was given;" ;; esac
[ "$H2_RC" -eq 0 ] || _bad="$_bad the second run ended with $H2_RC;"
[ "$HS_RC" -eq 0 ] || _bad="$_bad --stop ended with $HS_RC;"
[ "$HR_RC" -eq 0 ] || _bad="$_bad --remove ended with $HR_RC;"
[ "$H3_RC" -eq 0 ] || _bad="$_bad the run after the removal ended with $H3_RC;"
if [ -z "$_bad" ]; then
  say "RUSTDESK-HELPER: WORKS - installed, opened a window and gave an ID, run again, stopped, removed and put in again"
else
  say "RUSTDESK-HELPER: PROBLEMS -$_bad"
fi
say "took $(( $(date +%s) - STARTED )) seconds"
exit 0
