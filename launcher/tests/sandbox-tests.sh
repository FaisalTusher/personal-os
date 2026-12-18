#!/bin/sh
# Tests for personal-os-sandbox with the real bubblewrap. Needs bubblewrap and a
# kernel that lets it create namespaces; otherwise the tests are skipped.
# shellcheck disable=SC2016  # single-quoted text below is program code on purpose
set -u

HERE=$(cd "$(dirname "$0")" && pwd)
SB=$HERE/../bin/personal-os-sandbox
# Work under /var/tmp, not /tmp: the sandbox replaces /tmp with an empty one, so a
# home folder under /tmp would look hidden even if the sandbox did nothing.
T=$(mktemp -d /var/tmp/personal-os-sandbox-test.XXXXXX 2>/dev/null || mktemp -d)
MARK=$(mktemp)
OWN=/tmp/personal-os-sandbox-own.$$
trap 'rm -rf "$T" "$MARK" "$OWN"' EXIT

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

if ! command -v bwrap >/dev/null 2>&1; then
  echo "SKIP sandbox tests: bubblewrap is not installed"
  exit 0
fi
# Can bubblewrap make namespaces here at all? Probe with the same system folders
# the sandbox uses, so that a missing library folder is not mistaken for a
# kernel that refuses.
probe_args=
for d in bin sbin lib lib32 lib64 libx32; do
  if [ -L "/$d" ]; then
    probe_args="$probe_args --symlink $(readlink "/$d") /$d"
  elif [ -d "/$d" ]; then
    probe_args="$probe_args --ro-bind /$d /$d"
  fi
done
# shellcheck disable=SC2086  # fixed system paths without spaces
if ! bwrap --ro-bind /usr /usr $probe_args --unshare-all true >/dev/null 2>&1; then
  echo "SKIP sandbox tests: bubblewrap cannot create namespaces on this machine"
  exit 0
fi

HOME=$T/home
export HOME
mkdir -p "$HOME/proj" "$T/outside"
unset DISPLAY WAYLAND_DISPLAY XDG_RUNTIME_DIR XAUTHORITY XDG_DATA_HOME
echo "top secret" > "$HOME/secret.txt"
echo "one" > "$HOME/proj/file"
echo "data" > "$T/ro.txt"

code() { "$@" >/dev/null 2>&1; echo $?; }

# ---- it runs, and passes results back ---------------------------------------
check run-basic "ok" "$("$SB" -- sh -c 'echo ok')"
check run-exit-status 7 "$(code "$SB" -- sh -c 'exit 7')"
check run-args-exact "a b'c\"d\$e" "$("$SB" -- sh -c 'printf "%s" "$1"' sh "a b'c\"d\$e")"

# ---- what it hides ----------------------------------------------------------
check home-secret-hidden "hidden" "$("$SB" -- sh -c '[ -e "$HOME/secret.txt" ] && echo visible || echo hidden')"
check home-empty "" "$("$SB" -- sh -c 'ls -A "$HOME"')"
check home-scratch-writable "ok" "$("$SB" -- sh -c 'echo x > "$HOME/scratch" && echo ok')"
check home-scratch-not-kept "no" "$([ -e "$HOME/scratch" ] && echo yes || echo no)"
check shadow-hidden "hidden" "$("$SB" -- sh -c '[ -e /etc/shadow ] && echo visible || echo hidden')"
check root-home-hidden "hidden" "$("$SB" -- sh -c '[ -e /root ] && echo visible || echo hidden')"
check var-hidden "hidden" "$("$SB" -- sh -c '[ -e /var/lib ] && echo visible || echo hidden')"
check passwd-visible "visible" "$("$SB" -- sh -c '[ -e /etc/passwd ] && echo visible || echo hidden')"
check tmp-private "hidden" "$("$SB" -- sh -c '[ -e "$1" ] && echo visible || echo hidden' sh "$MARK")"
check tmp-writable-but-private "ok" "$("$SB" -- sh -c 'echo x > "$1" && [ -e "$1" ] && echo ok' sh "$OWN")"
check tmp-own-file-not-kept "no" "$([ -e "$OWN" ] && echo yes || echo no)"
check usr-readonly "blocked" "$("$SB" -- sh -c 'touch /usr/x 2>/dev/null && echo wrote || echo blocked')"
check env-cleared "0" "$(SECRET_TOKEN=abc "$SB" -- env | grep -c SECRET_TOKEN)"
check env-home-set "$HOME" "$("$SB" -- sh -c 'printf "%s" "$HOME"')"
few=$("$SB" -- sh -c 'ls /proc | grep -c "^[0-9]"')
check pid-namespace "yes" "$([ "$few" -le 8 ] && echo yes || echo "no ($few processes visible)")"

# ---- what it allows ---------------------------------------------------------
check share-readable "one" "$("$SB" --share "$HOME/proj" -- sh -c 'cat "$HOME/proj/file"')"
"$SB" --share "$HOME/proj" -- sh -c 'echo two > "$HOME/proj/new"'
check share-writable "two" "$(cat "$HOME/proj/new" 2>/dev/null)"
check share-only-that-folder "hidden" "$("$SB" --share "$HOME/proj" -- sh -c '[ -e "$HOME/secret.txt" ] && echo visible || echo hidden')"
check ro-readable "data" "$("$SB" --ro "$T/ro.txt" -- cat "$T/ro.txt")"
check ro-not-writable "blocked" "$("$SB" --ro "$T/ro.txt" -- sh -c '{ echo x >> "$1"; } 2>/dev/null && echo wrote || echo blocked' sh "$T/ro.txt")"
check ro-unchanged "data" "$(cat "$T/ro.txt")"

# .exe drive
check drive-env "$T/drive" "$("$SB" --wineprefix "$T/drive" -- sh -c 'printf "%s" "$WINEPREFIX"')"
"$SB" --wineprefix "$T/drive" -- sh -c 'echo kept > "$WINEPREFIX/f"'
check drive-writable "kept" "$(cat "$T/drive/f" 2>/dev/null)"
check drive-private-mode "700" "$(stat -c %a "$T/drive")"

# ---- tricks that should not work -------------------------------------------
# a link inside a shared folder that points at something that is not shared
ln -s "$HOME/secret.txt" "$HOME/proj/sneaky"
check link-to-hidden-file "blocked" "$("$SB" --share "$HOME/proj" -- sh -c 'cat "$HOME/proj/sneaky" >/dev/null 2>&1 && echo read || echo blocked')"
ln -s /etc/shadow "$HOME/proj/shadowlink"
check link-to-shadow "blocked" "$("$SB" --share "$HOME/proj" -- sh -c 'cat "$HOME/proj/shadowlink" >/dev/null 2>&1 && echo read || echo blocked')"
rm -f "$HOME/proj/sneaky" "$HOME/proj/shadowlink"

# one file from inside the home folder, without its neighbours
check ro-in-home-readable "one" "$("$SB" --ro "$HOME/proj/file" -- cat "$HOME/proj/file")"
check ro-in-home-neighbours-hidden "hidden" "$("$SB" --ro "$HOME/proj/file" -- sh -c '[ -e "$HOME/secret.txt" ] && echo visible || echo hidden')"

# the .exe drive inside the home folder, as it will be in real use
WP=$HOME/.local/share/personal-os/wine/default
"$SB" --wineprefix "$WP" -- sh -c 'echo drive > "$WINEPREFIX/c.txt"'
check drive-in-home-kept "drive" "$(cat "$WP/c.txt" 2>/dev/null)"
check drive-in-home-neighbours-hidden "hidden" "$("$SB" --wineprefix "$WP" -- sh -c '[ -e "$HOME/secret.txt" ] && echo visible || echo hidden')"

# a program may not make namespaces of its own (where bubblewrap can stop that)
if bwrap --help 2>&1 | grep -q -- --disable-userns; then
  check no-nested-userns "blocked" "$("$SB" -- sh -c 'unshare --user true 2>/dev/null && echo allowed || echo blocked')"
fi

# system-wide places a program might look for other programs' sockets
check run-hidden "hidden" "$("$SB" -- sh -c '[ -e /run/systemd ] || [ -e /run/dbus ] && echo visible || echo hidden')"
check var-run-hidden "hidden" "$("$SB" -- sh -c '[ -e /var/run ] && echo visible || echo hidden')"

# ---- screen, sound: only the sockets ----------------------------------------
if command -v python3 >/dev/null 2>&1; then
  RT=$T/run-user
  XD=$T/x11
  mkdir -p "$RT/pulse" "$XD"
  chmod 700 "$RT"
  cat > "$T/mksock.py" <<'PY'
import socket, sys
s = socket.socket(socket.AF_UNIX)
s.bind(sys.argv[1])
PY
  for f in wayland-0 bus pulse/native pipewire-0; do python3 "$T/mksock.py" "$RT/$f"; done
  python3 "$T/mksock.py" "$XD/X7"
  python3 "$T/mksock.py" "$XD/X8"
  echo "do not share" > "$RT/token"
  echo "cookie" > "$T/xauth"

  see() { # PATH -> visible | hidden, with a typical desktop environment
    env XDG_RUNTIME_DIR="$RT" WAYLAND_DISPLAY=wayland-0 DISPLAY=:7.0 XAUTHORITY="$T/xauth" \
        PERSONAL_OS_X11_DIR="$XD" "$SB" -- sh -c '[ -e "$1" ] && echo visible || echo hidden' sh "$1"
  }
  # one way to the screen: X11 where there is one; the desktop's own Wayland
  # connection (through which a program could ask for pictures of the whole
  # screen) stays outside
  check rt-wayland-hidden-beside-x11 hidden "$(see "$RT/wayland-0")"
  check rt-wayland-not-named-beside-x11 "display=:7.0 wayland=" "$(env XDG_RUNTIME_DIR="$RT" WAYLAND_DISPLAY=wayland-0 DISPLAY=:7.0 \
    PERSONAL_OS_X11_DIR="$XD" "$SB" -- sh -c 'printf "display=%s wayland=%s" "${DISPLAY:-}" "${WAYLAND_DISPLAY:-}"')"
  # asked for by name: Wayland, and then not X11
  check rt-wayland-when-asked "visible hidden display= wayland=wayland-0" "$(env XDG_RUNTIME_DIR="$RT" WAYLAND_DISPLAY=wayland-0 DISPLAY=:7.0 \
    PERSONAL_OS_X11_DIR="$XD" "$SB" --wayland -- sh -c '[ -e "$1" ] && printf "visible " || printf "hidden "; [ -e "$2" ] && printf "visible " || printf "hidden "; printf "display=%s wayland=%s" "${DISPLAY:-}" "${WAYLAND_DISPLAY:-}"' sh "$RT/wayland-0" "$XD/X7")"
  # no X11 at all: Wayland is the only way to show a window, and that is said
  out=$(env XDG_RUNTIME_DIR="$RT" WAYLAND_DISPLAY=wayland-0 "$SB" -- sh -c '[ -e "$1" ] && echo visible || echo hidden' sh "$RT/wayland-0" 2>&1)
  check rt-wayland-when-nothing-else "visible" "$(printf '%s\n' "$out" | tail -n 1)"
  case $out in
    *"shuts it in less"*) check rt-wayland-fallback-said ok ok ;;
    *) check rt-wayland-fallback-said "a note that the program is shut in less" "$out" ;;
  esac
  # a screen number whose socket is not there is no X11 screen
  check rt-x11-socket-missing-falls-back "visible" "$(env XDG_RUNTIME_DIR="$RT" WAYLAND_DISPLAY=wayland-0 DISPLAY=:9 PERSONAL_OS_X11_DIR="$XD" \
    "$SB" -- sh -c '[ -e "$1" ] && echo visible || echo hidden' sh "$RT/wayland-0" 2>/dev/null)"
  check rt-pulse-visible     visible "$(see "$RT/pulse/native")"
  check rt-pipewire-visible  visible "$(see "$RT/pipewire-0")"
  check rt-session-bus-hidden hidden "$(see "$RT/bus")"
  check rt-other-files-hidden hidden "$(see "$RT/token")"
  check x11-own-socket-visible visible "$(see "$XD/X7")"
  check x11-other-socket-hidden hidden "$(see "$XD/X8")"
  check xauthority-visible   visible "$(see "$T/xauth")"
  check rt-env-passed "$RT" "$(env XDG_RUNTIME_DIR="$RT" "$SB" -- sh -c 'printf "%s" "$XDG_RUNTIME_DIR"')"

  # and the read-only socket can really be talked to
  cat > "$T/srv.py" <<'PY'
import os, socket, sys
path, ready = sys.argv[1], sys.argv[2]
os.unlink(path)
s = socket.socket(socket.AF_UNIX)
s.bind(path)
s.listen(1)
open(ready, "w").close()
c, _ = s.accept()
c.sendall(b"hello")
c.close()
PY
  python3 "$T/srv.py" "$RT/wayland-0" "$T/ready" &
  srv=$!
  i=0
  while [ ! -e "$T/ready" ] && [ "$i" -lt 50 ]; do sleep 0.1; i=$((i + 1)); done
  check rt-socket-connects "hello" "$(env XDG_RUNTIME_DIR="$RT" WAYLAND_DISPLAY=wayland-0 "$SB" --wayland -- \
    python3 -c 'import socket,sys; c=socket.socket(socket.AF_UNIX); c.connect(sys.argv[1]); print(c.recv(5).decode())' "$RT/wayland-0" 2>&1)"
  kill "$srv" 2>/dev/null
  wait "$srv" 2>/dev/null
else
  echo "SKIP socket tests: python3 is not installed"
fi

# the program must not outlive the launcher
if command -v pgrep >/dev/null 2>&1; then
  "$SB" -- sleep 31337 &
  bpid=$!
  i=0
  while [ "$i" -lt 50 ] && ! pgrep -f '^sleep 31337$' >/dev/null 2>&1; do sleep 0.1; i=$((i + 1)); done
  kill -9 "$bpid" 2>/dev/null
  wait "$bpid" 2>/dev/null
  i=0
  while [ "$i" -lt 50 ] && pgrep -f '^sleep 31337$' >/dev/null 2>&1; do sleep 0.1; i=$((i + 1)); done
  check dies-with-launcher "gone" "$(pgrep -f '^sleep 31337$' >/dev/null 2>&1 && echo still-running || echo gone)"
  pkill -f '^sleep 31337$' 2>/dev/null
else
  echo "SKIP launcher-exit test: pgrep is not installed"
fi

# ---- network ----------------------------------------------------------------
check nonet-only-loopback "1" "$("$SB" --no-network -- sh -c 'grep -c : /proc/net/dev')"
check net-has-loopback "yes" "$("$SB" -- sh -c 'grep -q "lo:" /proc/net/dev && echo yes || echo no')"

# ---- refusals ---------------------------------------------------------------
check refuse-home      2 "$(code "$SB" --share "$HOME" -- true)"
check refuse-root      2 "$(code "$SB" --share / -- true)"
check refuse-etc       2 "$(code "$SB" --share /etc -- true)"
check refuse-tmp       2 "$(code "$SB" --share /tmp -- true)"
check refuse-missing   2 "$(code "$SB" --share "$T/nope" -- true)"
check refuse-prefix-home 2 "$(code "$SB" --wineprefix "$HOME" -- true)"
ln -s /etc "$T/linketc"
check refuse-symlink-to-etc 2 "$(code "$SB" --share "$T/linketc" -- true)"
check refuse-no-command 2 "$(code "$SB")"
check refuse-bad-option 2 "$(code "$SB" --nope -- true)"
check refuse-share-noarg 2 "$(code "$SB" --share)"
check bwrap-missing 3 "$(code env PATH=/nonexistent /bin/sh "$SB" -- true)"

# ---- the command it would run -----------------------------------------------
dry=$("$SB" --dry-run --share "$HOME/proj" -- wine 'my file.exe')
for want in --unshare-all --die-with-parent --new-session --cap-drop --clearenv --share-net \
            "'--ro-bind' '/usr' '/usr'" "'wine' 'my file.exe'"; do
  case $dry in
    *"$want"*) check "dry-has-$want" ok ok ;;
    *) check "dry-has-$want" "contains $want" "$dry" ;;
  esac
done
# the terminal: kept only where the kernel itself blocks typing into it
echo 0 > "$T/tiocsti-off"
echo 1 > "$T/tiocsti-on"
kt() { PERSONAL_OS_TIOCSTI_FILE=$1 "$SB" --dry-run "$2" -- true 2>&1; }
case $(kt "$T/tiocsti-off" --keep-terminal) in
  *--new-session*) check keep-terminal-when-safe "no new session" "has one" ;;
  *) check keep-terminal-when-safe ok ok ;;
esac
case $(kt "$T/tiocsti-on" --keep-terminal) in
  *--new-session*) check keep-terminal-refused-when-unsafe ok ok ;;
  *) check keep-terminal-refused-when-unsafe "a new session" "none" ;;
esac
case $(kt "$T/tiocsti-on" --keep-terminal) in
  *warning*) check keep-terminal-warns ok ok ;;
  *) check keep-terminal-warns "a warning" "none" ;;
esac
case $(kt "$T/tiocsti-off" --no-network) in
  *--new-session*) check new-session-by-default ok ok ;;
  *) check new-session-by-default "a new session" "none" ;;
esac
case $(PERSONAL_OS_TIOCSTI_FILE=$T/not-there "$SB" --dry-run --keep-terminal -- true 2>&1) in
  *--new-session*) check keep-terminal-unknown-kernel ok ok ;;
  *) check keep-terminal-unknown-kernel "a new session" "none" ;;
esac

nonet=$("$SB" --dry-run --no-network -- true)
case $nonet in
  *--share-net*) check dry-nonet-no-share-net "no --share-net" "has it" ;;
  *) check dry-nonet-no-share-net ok ok ;;
esac

# ---- folders that would let a program out for good --------------------------
# A program that may change a hidden folder of the home folder can plant a
# start-up file there; one that reaches the session folder can talk to the
# desktop. Neither may be shared.
mkdir -p "$HOME/.config/labwc" "$HOME/.ssh" "$HOME/work/.git" "$T/rt2/sub"
check refuse-hidden-home-folder 2 "$(code "$SB" --share "$HOME/.config" -- true)"
check refuse-inside-hidden-home-folder 2 "$(code "$SB" --share "$HOME/.config/labwc" -- true)"
check refuse-ssh-folder 2 "$(code "$SB" --share "$HOME/.ssh" -- true)"
ln -s "$HOME/.config" "$HOME/work/link-to-config"
check refuse-hidden-through-link 2 "$(code "$SB" --share "$HOME/work/link-to-config" -- true)"
case $("$SB" --share "$HOME/.config" -- true 2>&1) in
  *"hidden folders in your home folder"*) check refuse-hidden-says-why yes yes ;;
  *) check refuse-hidden-says-why yes no ;;
esac
check hidden-folder-deeper-is-fine 0 "$(code "$SB" --share "$HOME/work/.git" -- true)"
check hidden-folder-read-only-is-fine 0 "$(code "$SB" --ro "$HOME/.config" -- true)"
check refuse-session-folder 2 "$(code env XDG_RUNTIME_DIR="$T/rt2" "$SB" --share "$T/rt2" -- true)"
check refuse-inside-session-folder 2 "$(code env XDG_RUNTIME_DIR="$T/rt2" "$SB" --share "$T/rt2/sub" -- true)"
check session-folder-of-nobody-is-a-folder 0 "$(code "$SB" --share "$T/rt2/sub" -- true)"
for d in /proc/self /sys/kernel /dev/shm /run/lock; do
  [ -d "$d" ] || continue
  check "refuse-system-$d" 2 "$(code "$SB" --share "$d" -- true)"
done

# ---- one sandbox per .exe drive ------------------------------------------
if command -v flock >/dev/null 2>&1; then
  D1=$T/drive-lock
  D2=$T/drive-other
  mkdir -p "$T/lockshare"
  "$SB" --wineprefix "$D1" --share "$T/lockshare" -- sh -c 'echo started > "$1/started"; sleep 4' sh "$T/lockshare" &
  holder=$!
  i=0
  while [ ! -e "$T/lockshare/started" ] && [ "$i" -lt 50 ]; do sleep 0.1; i=$((i + 1)); done
  out=$("$SB" --wineprefix "$D1" -- true 2>&1); rc=$?
  check drive-busy-exit 5 "$rc"
  case $out in
    *"already running in this .exe drive"*) check drive-busy-says-why yes yes ;;
    *) check drive-busy-says-why yes "no: $out" ;;
  esac
  check drive-other-drive-is-free 0 "$(code "$SB" --wineprefix "$D2" -- true)"
  check drive-busy-dry-run-still-works 0 "$(code "$SB" --dry-run --wineprefix "$D1" -- true)"
  wait "$holder"
  check drive-free-again 0 "$(code "$SB" --wineprefix "$D1" -- true)"
  # the lock file is outside what the program can see, and the program does not
  # get the open lock either
  check drive-lock-file-outside yes "$([ -f "$D1.lock" ] && echo yes || echo no)"
  check drive-lock-file-hidden hidden "$("$SB" --wineprefix "$D1" -- sh -c '[ -e "$WINEPREFIX.lock" ] && echo visible || echo hidden')"
  check drive-lock-not-handed-on closed "$("$SB" --wineprefix "$D1" -- sh -c '[ -e /proc/self/fd/9 ] && echo open || echo closed')"
  # A look at the drive (open-app, personal-os-pc-drive status and Settings take the lock for a moment, to see whether it is taken)
  # must not turn a sandbox away that starts in that moment: it waits a little for the lock. A drive that is really taken still
  # turns it away, after about a second.
  D3=$T/drive-look
  sh -c 'exec 9>>"$1.lock"; flock 9; : > "$1.ready"; exec sleep 0.6' sh "$D3" &
  look=$!
  i=0
  while [ ! -e "$D3.ready" ] && [ "$i" -lt 100 ]; do sleep 0.05; i=$((i + 1)); done
  t0=$(date +%s.%N)
  check drive-a-look-does-not-turn-it-away 0 "$(code "$SB" --wineprefix "$D3" -- true)"
  t1=$(date +%s.%N)
  wait "$look"
  check drive-a-look-is-waited-for yes "$(awk -v a="$t0" -v b="$t1" 'BEGIN { print ((b - a) >= 0.2) ? "yes" : "no" }')"
  rm -f "$D3.ready"
  sh -c 'exec 9>>"$1.lock"; flock 9; : > "$1.ready"; exec sleep 6' sh "$D3" &
  taken=$!
  i=0
  while [ ! -e "$D3.ready" ] && [ "$i" -lt 100 ]; do sleep 0.05; i=$((i + 1)); done
  t0=$(date +%s.%N)
  check drive-really-taken-still-turns-it-away 5 "$(code "$SB" --wineprefix "$D3" -- true)"
  t1=$(date +%s.%N)
  kill "$taken" 2>/dev/null
  wait "$taken" 2>/dev/null
  check drive-really-taken-answers-in-a-second-or-two yes "$(awk -v a="$t0" -v b="$t1" 'BEGIN { print ((b - a) >= 0.8 && (b - a) <= 3.5) ? "yes" : "no" }')"
else
  echo "SKIP drive lock tests: flock is not installed"
fi

# ---- the sandbox waits for the whole Windows side ---------------------------
# Stand-in for "wineserver -w": notes that it was asked to wait, then waits for
# the helper the main program left behind.
WSD=$T/ws
mkdir -p "$WSD"
cat > "$WSD/fake-wineserver" <<'EOF'
#!/bin/sh
d=$(dirname "$0")
echo "called with: $* (main program finished: $([ -e "$d/main-done" ] && echo yes || echo no))" > "$d/ws.log"
i=0
while [ ! -e "$d/late" ] && [ "$i" -lt 50 ]; do sleep 0.1; i=$((i + 1)); done
exit 0
EOF
chmod 0755 "$WSD/fake-wineserver"
rm -f "$WSD/late" "$WSD/main-done" "$WSD/ws.log"
PERSONAL_OS_WINESERVER="$WSD/fake-wineserver" "$SB" --wineprefix "$T/drive-wait" --share "$WSD" -- \
  sh -c '(sleep 1; echo late > "$1/late") & echo done > "$1/main-done"; exit 7' sh "$WSD"
check wait-keeps-exit-status 7 "$?"
check wait-asked-wineserver "called with: -w (main program finished: yes)" "$(cat "$WSD/ws.log" 2>/dev/null)"
check wait-helper-survived "late" "$(cat "$WSD/late" 2>/dev/null)"
# without a .exe drive nothing waits, and no wrapper is put around the program
rm -f "$WSD/ws.log"
PERSONAL_OS_WINESERVER="$WSD/fake-wineserver" "$SB" --share "$WSD" -- true
check nowait-without-drive no "$([ -e "$WSD/ws.log" ] && echo yes || echo no)"
case $("$SB" --dry-run -- true) in
  *wineserver*|*"trap :"*) check nowait-no-wrapper yes no ;;
  *) check nowait-no-wrapper yes yes ;;
esac
# no wineserver in the sandbox (Wine not installed): the program still runs
check wait-without-wineserver 3 "$(code "$SB" --wineprefix "$T/drive-wait" -- sh -c 'exit 3')"

# ---- the sandbox of a .exe program takes the next one from outside: --pc-serve ----------
# Only one sandbox can use the drive, and it stays while any .exe program is in it. With --pc-serve a helper program is started
# in the background inside it (personal-os-pc-serve), which takes the next program from a socket in the folder that
# --pc-serve names, and starts it in the same sandbox. Here the helper is a stand-in that writes down how it was started.
RT3=$T/run-user3
mkdir -p "$RT3/personal-os-pc/abc" "$RT3/personal-os-vm/win"
chmod 700 "$RT3"
ps3() { env XDG_RUNTIME_DIR="$RT3" "$SB" "$@"; }
check pcserve-needs-a-name 2 "$(code env XDG_RUNTIME_DIR="$RT3" "$SB" --wineprefix "$T/drive-serve" --pc-serve)"
for bad in "personal-os-vm/win" "personal-os-pc/" "personal-os-pc/../x" "personal-os-pc/a b" "personal-os-pc/.x" "/personal-os-pc/abc" \
           "personal-os-pc/abc/def" "personal-os-pc" "abc" "personal-os-pc/-x" 'personal-os-pc/a;b'; do
  check "refuse-pcserve-[$bad]" 2 "$(code env XDG_RUNTIME_DIR="$RT3" "$SB" --wineprefix "$T/drive-serve" --pc-serve "$bad" -- true)"
done
check refuse-pcserve-without-a-drive 2 "$(code env XDG_RUNTIME_DIR="$RT3" "$SB" --pc-serve personal-os-pc/abc -- true)"
case $(env XDG_RUNTIME_DIR="$RT3" "$SB" --pc-serve personal-os-pc/abc -- true 2>&1) in
  *"needs --wineprefix"*) check refuse-pcserve-without-a-drive-says-why yes yes ;;
  *) check refuse-pcserve-without-a-drive-says-why yes no ;;
esac
check refuse-pcserve-no-folder 2 "$(code env XDG_RUNTIME_DIR="$RT3" "$SB" --wineprefix "$T/drive-serve" --pc-serve personal-os-pc/none -- true)"
check refuse-pcserve-no-session-folder 2 "$(code env -u XDG_RUNTIME_DIR "$SB" --wineprefix "$T/drive-serve" --pc-serve personal-os-pc/abc -- true)"
ln -s "$T/elsewhere" "$RT3/personal-os-pc/linked"
mkdir -p "$T/elsewhere"
check refuse-pcserve-link 2 "$(code env XDG_RUNTIME_DIR="$RT3" "$SB" --wineprefix "$T/drive-serve" --pc-serve personal-os-pc/linked -- true)"
rm -f "$RT3/personal-os-pc/linked"
# what is run is named in the command
dry=$(env XDG_RUNTIME_DIR="$RT3" PERSONAL_OS_PC_SERVE=/x/helper "$SB" --dry-run --wineprefix "$T/drive-serve" --pc-serve personal-os-pc/abc -- wine app.exe)
case $dry in
  *"'/x/helper' '$RT3/personal-os-pc/abc/sock' '$T/drive-serve' 'wine' 'app.exe'"*) check pcserve-dry-run-names-the-helper-and-its-socket yes yes ;;
  *) check pcserve-dry-run-names-the-helper-and-its-socket yes "no: $dry" ;;
esac
case $dry in
  *"$RT3/personal-os-pc/abc"*) check pcserve-dry-run-shows-the-folder yes yes ;;
  *) check pcserve-dry-run-shows-the-folder yes no ;;
esac
dry=$(env XDG_RUNTIME_DIR="$RT3" "$SB" --dry-run --wineprefix "$T/drive-serve" -- wine app.exe)
case $dry in
  *"'' '' '$T/drive-serve' 'wine' 'app.exe'"*) check pcserve-not-asked-for-no-helper yes yes ;;
  *) check pcserve-not-asked-for-no-helper yes "no: $dry" ;;
esac
# the stand-in for the helper
HELPER=$T/pcserve-helper.sh
cat > "$HELPER" <<'EOT'
#!/bin/sh
# --sock FILE --drive DIR: writes down how it was started, then stays on
d=$(dirname "$2")
echo "$*" > "$d/args"
if [ -e /proc/self/fd/9 ]; then echo open > "$d/fd9"; else echo closed > "$d/fd9"; fi
printf '%s %s %s\n' "$(readlink /proc/$$/fd/0)" "$(readlink /proc/$$/fd/1)" "$(readlink /proc/$$/fd/2)" > "$d/stdio"
echo "$WINEPREFIX" > "$d/wineprefix"
exec sleep 31.371
EOT
chmod 755 "$HELPER"
SD=$RT3/personal-os-pc/abc
rm -f "$SD"/args "$SD"/fd9 "$SD"/stdio "$SD"/wineprefix
started=$(date +%s)
env XDG_RUNTIME_DIR="$RT3" PERSONAL_OS_PC_SERVE="$HELPER" "$SB" --wineprefix "$T/drive-serve" --ro "$HELPER" --pc-serve personal-os-pc/abc -- sh -c 'sleep 1; exit 7'
rc=$?
took=$(( $(date +%s) - started ))
check pcserve-the-program-keeps-its-number 7 "$rc"
check pcserve-the-helper-does-not-keep-the-sandbox-open yes "$([ "$took" -le 10 ] && echo yes || echo "no: $took seconds")"
check pcserve-the-helper-is-told-its-socket-and-the-drive "--sock $RT3/personal-os-pc/abc/sock --drive $T/drive-serve" "$(cat "$SD/args" 2>/dev/null)"
check pcserve-the-helper-does-not-get-the-lock closed "$(cat "$SD/fd9" 2>/dev/null)"
check pcserve-the-helper-has-no-terminal "/dev/null /dev/null /dev/null" "$(cat "$SD/stdio" 2>/dev/null)"
check pcserve-the-helper-has-the-drive "$T/drive-serve" "$(cat "$SD/wineprefix" 2>/dev/null)"
# (the numbers inside the sandbox are not the ones outside: the helper is looked for by what it runs)
if command -v pgrep >/dev/null 2>&1; then
  check pcserve-the-helper-ends-with-the-sandbox 0 "$(pgrep -f 'sleep 31.371' | wc -l)"
fi
if command -v flock >/dev/null 2>&1; then
  check pcserve-the-drive-is-free-afterwards 0 "$(code env XDG_RUNTIME_DIR="$RT3" "$SB" --wineprefix "$T/drive-serve" -- true)"
fi
# A socket that an earlier sandbox left behind (it was ended by force) is taken away once the drive is ours: it would make open-app
# believe that the helper of the new sandbox listens already. When the drive is taken by another sandbox, the socket is theirs and
# stays.
if command -v flock >/dev/null 2>&1 && command -v python3 >/dev/null 2>&1; then
  mksock() { python3 -c 'import socket, sys; socket.socket(socket.AF_UNIX).bind(sys.argv[1])' "$1"; }
  rm -f "$SD/sock"
  mksock "$SD/sock"
  check pcserve-test-has-an-old-socket yes "$([ -S "$SD/sock" ] && echo yes || echo no)"
  env XDG_RUNTIME_DIR="$RT3" PERSONAL_OS_PC_SERVE="$HELPER" "$SB" --wineprefix "$T/drive-serve" --ro "$HELPER" --pc-serve personal-os-pc/abc -- sh -c 'exit 0'
  check pcserve-an-old-socket-is-taken-away no "$([ -e "$SD/sock" ] && echo yes || echo no)"
  rm -f "$T/drive-serve.ready"
  sh -c 'exec 9>>"$1.lock"; flock 9; : > "$1.ready"; exec sleep 6' sh "$T/drive-serve" &
  taken=$!
  i=0
  while [ ! -e "$T/drive-serve.ready" ] && [ "$i" -lt 100 ]; do sleep 0.05; i=$((i + 1)); done
  mksock "$SD/sock"
  check pcserve-taken-drive-turns-the-sandbox-away 5 "$(code env XDG_RUNTIME_DIR="$RT3" PERSONAL_OS_PC_SERVE="$HELPER" "$SB" --wineprefix "$T/drive-serve" --ro "$HELPER" --pc-serve personal-os-pc/abc -- sh -c 'exit 0')"
  check pcserve-the-socket-of-the-sandbox-that-runs-stays yes "$([ -S "$SD/sock" ] && echo yes || echo no)"
  kill "$taken" 2>/dev/null
  wait "$taken" 2>/dev/null
  rm -f "$SD/sock" "$T/drive-serve.ready"
fi
# the helper lives while the .exe side does: it is there for the whole of the program, and also after it ended, as long as
# something of the .exe side is left
rm -f "$WSD/late" "$WSD/main-done" "$WSD/ws.log"
env XDG_RUNTIME_DIR="$RT3" PERSONAL_OS_PC_SERVE="$HELPER" PERSONAL_OS_WINESERVER="$WSD/fake-wineserver" "$SB" --wineprefix "$T/drive-serve" --ro "$HELPER" \
  --share "$WSD" --pc-serve personal-os-pc/abc -- sh -c '(sleep 1; echo late > "$1/late") & echo done > "$1/main-done"; exit 4' sh "$WSD"
check pcserve-with-a-wait-the-number-is-kept 4 "$?"
check pcserve-with-a-wait-the-wait-was-asked-for "called with: -w (main program finished: yes)" "$(cat "$WSD/ws.log" 2>/dev/null)"
# a helper that is not there, or that fails, changes nothing
rm -f "$SD"/args
check pcserve-no-helper-the-program-runs 3 "$(env XDG_RUNTIME_DIR="$RT3" PERSONAL_OS_PC_SERVE=/nonexistent/helper "$SB" --wineprefix "$T/drive-serve" --pc-serve personal-os-pc/abc -- sh -c 'exit 3'; echo $?)"
printf '#!/bin/sh\nexit 1\n' > "$T/failing-helper.sh"
chmod 755 "$T/failing-helper.sh"
check pcserve-failing-helper-the-program-runs 3 "$(env XDG_RUNTIME_DIR="$RT3" PERSONAL_OS_PC_SERVE="$T/failing-helper.sh" "$SB" --wineprefix "$T/drive-serve" --ro "$T/failing-helper.sh" --pc-serve personal-os-pc/abc -- sh -c 'sleep 0.5; exit 3'; echo $?)"
check pcserve-the-program-gets-its-words-as-they-are "a b|c'd|" "$(env XDG_RUNTIME_DIR="$RT3" PERSONAL_OS_PC_SERVE="$HELPER" "$SB" --wineprefix "$T/drive-serve" --ro "$HELPER" --pc-serve personal-os-pc/abc -- sh -c 'printf "%s|" "$@"' x 'a b' "c'd")"
# without --pc-serve nothing is started
rm -f "$SD"/args
PERSONAL_OS_PC_SERVE="$HELPER" env XDG_RUNTIME_DIR="$RT3" "$SB" --wineprefix "$T/drive-serve" --ro "$HELPER" -- sh -c 'sleep 0.5'
check pcserve-not-asked-for-not-started no "$([ -e "$SD/args" ] && echo yes || echo no)"
# the folder is for the sockets: the session folder stays hidden, and the other folders of it too
check pcserve-the-folder-is-shown yes "$(env XDG_RUNTIME_DIR="$RT3" "$SB" --wineprefix "$T/drive-serve" --pc-serve personal-os-pc/abc -- sh -c '[ -d "$1/personal-os-pc/abc" ] && echo yes || echo no' sh "$RT3")"
check pcserve-the-other-folders-stay-hidden hidden "$(env XDG_RUNTIME_DIR="$RT3" "$SB" --wineprefix "$T/drive-serve" --pc-serve personal-os-pc/abc -- sh -c '[ -e "$1/personal-os-vm" ] && echo visible || echo hidden' sh "$RT3")"
rm -rf "$T/drive-serve"

# ---- what a virtual PC is given: --rw, --run-dir, --kvm, --no-gpu, --info-file ----
# the files of Personal OS's own data: only those, only plain files
OWNDIR=$HOME/.local/share/personal-os/vm/win
mkdir -p "$OWNDIR"
echo "disk" > "$OWNDIR/disk.qcow2"
echo "vars" > "$OWNDIR/OVMF_VARS.fd"
echo "settings" > "$OWNDIR/config"
mkdir -p "$OWNDIR/tpm"
echo "tpm state" > "$OWNDIR/tpm/tpm2-00.permall"
check rw-readable "disk" "$("$SB" --rw "$OWNDIR/disk.qcow2" -- cat "$OWNDIR/disk.qcow2")"
"$SB" --rw "$OWNDIR/disk.qcow2" -- sh -c 'echo changed > "$1"' sh "$OWNDIR/disk.qcow2"
check rw-writable "changed" "$(cat "$OWNDIR/disk.qcow2")"
echo "disk" > "$OWNDIR/disk.qcow2"
check rw-only-that-file "hidden hidden hidden" "$("$SB" --rw "$OWNDIR/disk.qcow2" -- sh -c \
  'for f in "$1/config" "$1/tpm" "$1/OVMF_VARS.fd"; do [ -e "$f" ] && printf "visible " || printf "hidden "; done' sh "$OWNDIR" | sed 's/ $//')"
check rw-two-files "disk vars" "$("$SB" --rw "$OWNDIR/disk.qcow2" --rw "$OWNDIR/OVMF_VARS.fd" -- sh -c 'printf "%s %s" "$(cat "$1/disk.qcow2")" "$(cat "$1/OVMF_VARS.fd")"' sh "$OWNDIR")"
check rw-home-still-hidden "hidden" "$("$SB" --rw "$OWNDIR/disk.qcow2" -- sh -c '[ -e "$HOME/secret.txt" ] && echo visible || echo hidden')"
check refuse-rw-outside-own-data 2 "$(code "$SB" --rw "$HOME/proj/file" -- true)"
check refuse-rw-system-file 2 "$(code "$SB" --rw /etc/passwd -- true)"
check refuse-rw-folder 2 "$(code "$SB" --rw "$OWNDIR" -- true)"
check refuse-rw-missing 2 "$(code "$SB" --rw "$OWNDIR/nothing" -- true)"
check refuse-rw-no-arg 2 "$(code "$SB" --rw)"
ln -s "$OWNDIR/disk.qcow2" "$OWNDIR/link"
check refuse-rw-link-to-own-file 2 "$(code "$SB" --rw "$OWNDIR/link" -- true)"
rm -f "$OWNDIR/link"
ln -s "$HOME/secret.txt" "$OWNDIR/link-out"
check refuse-rw-link-out 2 "$(code "$SB" --rw "$OWNDIR/link-out" -- true)"
rm -f "$OWNDIR/link-out"
# a link in the way: the folder that holds the file points somewhere else
mkdir -p "$T/elsewhere"
echo "other" > "$T/elsewhere/disk.qcow2"
ln -s "$T/elsewhere" "$HOME/.local/share/personal-os/vm/moved"
check refuse-rw-through-folder-link 2 "$(code "$SB" --rw "$HOME/.local/share/personal-os/vm/moved/disk.qcow2" -- true)"
rm -f "$HOME/.local/share/personal-os/vm/moved"
case $("$SB" --rw "$HOME/proj/file" -- true 2>&1) in
  *"own data folder"*) check refuse-rw-says-why yes yes ;;
  *) check refuse-rw-says-why yes no ;;
esac
# the folder of the own data moves with XDG_DATA_HOME
mkdir -p "$T/xdg/personal-os/vm/win"
echo "moved disk" > "$T/xdg/personal-os/vm/win/disk.qcow2"
check rw-follows-xdg-data-home "moved disk" "$(env XDG_DATA_HOME="$T/xdg" "$SB" --rw "$T/xdg/personal-os/vm/win/disk.qcow2" -- cat "$T/xdg/personal-os/vm/win/disk.qcow2")"
check refuse-rw-old-place-when-moved 2 "$(code env XDG_DATA_HOME="$T/xdg" "$SB" --rw "$OWNDIR/disk.qcow2" -- true)"
check refuse-rw-xdg-data-home-itself 2 "$(code env XDG_DATA_HOME="$T/xdg" "$SB" --rw "$T/xdg/stray" -- true)"
echo "x" > "$T/xdg/stray"
check refuse-rw-beside-own-data 2 "$(code env XDG_DATA_HOME="$T/xdg" "$SB" --rw "$T/xdg/stray" -- true)"
# no folder of own data at all: nothing may be changed
check refuse-rw-without-own-data 2 "$(code env HOME="$T/emptyhome" "$SB" --rw "$OWNDIR/disk.qcow2" -- true)"
# a file whose name has spaces and quotes
ODD=$HOME/.local/share/personal-os/vm/"odd name's disk"
echo "odd" > "$ODD"
check rw-odd-name "odd" "$("$SB" --rw "$ODD" -- cat "$ODD")"
rm -f "$ODD"

# a folder of sockets inside the session folder, and nothing else of it
if command -v python3 >/dev/null 2>&1; then
  RT2=$T/run-user2
  mkdir -p "$RT2/personal-os-vm/win" "$RT2/personal-os-vm/other" "$RT2/personal-os-tpm/x" "$T/run-link-target"
  chmod 700 "$RT2"
  echo "mine" > "$RT2/personal-os-vm/win/pid"
  echo "not yours" > "$RT2/personal-os-vm/other/pid"
  echo "token" > "$RT2/token"
  rd() { env XDG_RUNTIME_DIR="$RT2" "$SB" "$@"; }
  check rundir-visible "mine" "$(rd --run-dir personal-os-vm/win -- cat "$RT2/personal-os-vm/win/pid")"
  check rundir-other-pc-hidden "hidden" "$(rd --run-dir personal-os-vm/win -- sh -c '[ -e "$1/personal-os-vm/other" ] && echo visible || echo hidden' sh "$RT2")"
  check rundir-session-hidden "hidden" "$(rd --run-dir personal-os-vm/win -- sh -c '[ -e "$1/token" ] && echo visible || echo hidden' sh "$RT2")"
  rd --run-dir personal-os-vm/win -- sh -c 'echo from inside > "$1/personal-os-vm/win/made"' sh "$RT2"
  check rundir-writable "from inside" "$(cat "$RT2/personal-os-vm/win/made" 2>/dev/null)"
  # a socket made inside can be reached from outside, and the other way round
  cat > "$T/rdsrv.py" <<'PY'
import os, socket, sys
path, ready = sys.argv[1], sys.argv[2]
s = socket.socket(socket.AF_UNIX)
s.bind(path)
s.listen(1)
open(ready, "w").close()
c, _ = s.accept()
c.sendall(b"made inside")
c.close()
PY
  rm -f "$T/rdready"
  rd --ro "$T/rdsrv.py" --run-dir personal-os-vm/win -- python3 "$T/rdsrv.py" "$RT2/personal-os-vm/win/q.sock" "$RT2/personal-os-vm/win/ready" &
  rsrv=$!
  i=0
  while [ ! -e "$RT2/personal-os-vm/win/ready" ] && [ "$i" -lt 50 ]; do sleep 0.1; i=$((i + 1)); done
  check rundir-socket-from-outside "made inside" "$(python3 -c 'import socket,sys; c=socket.socket(socket.AF_UNIX); c.connect(sys.argv[1]); print(c.recv(20).decode())' "$RT2/personal-os-vm/win/q.sock" 2>&1)"
  kill "$rsrv" 2>/dev/null
  wait "$rsrv" 2>/dev/null
  check rundir-env-passed "$RT2" "$(rd --run-dir personal-os-vm/win -- sh -c 'printf "%s" "$XDG_RUNTIME_DIR"')"
  check rundir-two-folders "yes yes" "$(rd --run-dir personal-os-vm/win --run-dir personal-os-tpm/x -- sh -c \
    '[ -d "$1/personal-os-vm/win" ] && printf "yes " || printf "no "; [ -d "$1/personal-os-tpm/x" ] && printf yes || printf no' sh "$RT2")"
  # (the folder inside win exists, so that only the form of the name can refuse it)
  mkdir -p "$RT2/personal-os-vm/win/sub"
  for bad in '../x' 'personal-os-vm' 'personal-os-vm/' 'personal-os-vm/..' 'personal-os-vm/win/sub' 'foo/bar' '/personal-os-vm/win' \
             'personal-os-vm/.hidden' 'personal-os-vm/a b' 'personal-os-vm/missing' 'personal-os-/win' 'Personal-os-vm/win' ''; do
    check "refuse-rundir-[$bad]" 2 "$(code env XDG_RUNTIME_DIR="$RT2" "$SB" --run-dir "$bad" -- true)"
  done
  rmdir "$RT2/personal-os-vm/win/sub"
  ln -s "$T/run-link-target" "$RT2/personal-os-vm/linked"
  check refuse-rundir-link 2 "$(code env XDG_RUNTIME_DIR="$RT2" "$SB" --run-dir personal-os-vm/linked -- true)"
  mv "$RT2/personal-os-vm" "$RT2/real-vm"
  ln -s "$RT2/real-vm" "$RT2/personal-os-vm"
  check refuse-rundir-parent-link 2 "$(code env XDG_RUNTIME_DIR="$RT2" "$SB" --run-dir personal-os-vm/win -- true)"
  rm -f "$RT2/personal-os-vm"
  mv "$RT2/real-vm" "$RT2/personal-os-vm"
  check refuse-rundir-no-session-folder 2 "$(code env -u XDG_RUNTIME_DIR "$SB" --run-dir personal-os-vm/win -- true)"
  check refuse-rundir-no-arg 2 "$(code "$SB" --run-dir)"
else
  echo "SKIP run folder tests: python3 is not installed"
fi

# hardware help, and the graphics card only where it is wanted
check kvm-not-given-by-default "no" "$(env PERSONAL_OS_KVM_NODE=/dev/full "$SB" -- sh -c '[ -e /dev/kvm ] && echo yes || echo no')"
check kvm-given-when-asked "yes" "$(env PERSONAL_OS_KVM_NODE=/dev/full "$SB" --kvm -- sh -c '[ -c /dev/kvm ] && echo yes || echo no')"
check kvm-is-that-device "$(stat -c '%t:%T' /dev/full)" "$(env PERSONAL_OS_KVM_NODE=/dev/full "$SB" --kvm -- stat -c '%t:%T' /dev/kvm)"
check kvm-missing-is-fine 0 "$(code env PERSONAL_OS_KVM_NODE="$T/no-such-device" "$SB" --kvm -- true)"
case $("$SB" --dry-run -- true) in
  *"/dev/dri"*) check gpu-by-default ok ok ;;
  *) check gpu-by-default "the graphics card" "none" ;;
esac
case $("$SB" --dry-run --no-gpu -- true) in
  *"/dev/dri"*) check no-gpu-leaves-it-out "no /dev/dri" "has it" ;;
  *) check no-gpu-leaves-it-out ok ok ;;
esac
check kvm-in-dry-run "yes" "$("$SB" --dry-run --kvm -- true | grep -q "'/dev/kvm'" && echo yes || echo no)"

# what bubblewrap says about the sandbox goes into a file, which the program does not get
"$SB" --info-file "$T/info.json" -- sleep 3 &
ipid=$!
i=0
while ! grep -q child-pid "$T/info.json" 2>/dev/null && [ "$i" -lt 50 ]; do sleep 0.1; i=$((i + 1)); done
cp=$(sed -n 's/.*"child-pid": *\([0-9][0-9]*\).*/\1/p' "$T/info.json" 2>/dev/null)
check info-has-the-child-pid "yes" "$([ -n "$cp" ] && echo yes || echo no)"
check info-pid-is-alive-on-the-outside "yes" "$([ -n "$cp" ] && kill -0 "$cp" 2>/dev/null && echo yes || echo no)"
check info-pid-is-the-sandbox "yes" "$(if [ -r "/proc/$cp/cmdline" ] && tr '\0' ' ' < "/proc/$cp/cmdline" | grep -q 'bwrap'; then echo yes; else echo no; fi)"
wait "$ipid"
check info-not-handed-on "closed" "$("$SB" --info-file "$T/info2.json" -- sh -c '[ -e /proc/self/fd/8 ] && echo open || echo closed')"
check info-file-hidden "hidden" "$("$SB" --info-file "$T/info3.json" -- sh -c '[ -e "$1" ] && echo visible || echo hidden' sh "$T/info3.json")"
case $("$SB" --dry-run --info-file "$T/info4.json" -- true) in
  *"'--info-fd' '8'"*"8>'$T/info4.json'"*) check info-in-dry-run ok ok ;;
  *) check info-in-dry-run "--info-fd 8 and the file" "$("$SB" --dry-run --info-file "$T/info4.json" -- true)" ;;
esac
check info-none-by-default "no" "$("$SB" --dry-run -- true | grep -q 'info-fd' && echo yes || echo no)"
check info-no-arg 2 "$(code "$SB" --info-file)"
check info-unwritable-place 2 "$(code "$SB" --info-file "$T/no/such/folder/info" -- true)"
case $("$SB" --info-file "$T/no/such/folder/info" -- true 2>&1) in
  *"cannot write"*) check info-unwritable-says-why yes yes ;;
  *) check info-unwritable-says-why yes no ;;
esac

# ---- --cwd: the folder that a program starts in ------------------------------
# (a PC program expects to start in its own folder; open-app names it)
mkdir -p "$HOME/progs/tool/sub" "$HOME/progs/lonely" "$HOME/elsewhere"
echo x > "$HOME/progs/tool/tool.bin"
echo y > "$HOME/progs/lonely/one.bin"
echo z > "$HOME/progs/lonely/two.bin"
check cwd-a-folder-given-to-read "$HOME/progs/tool" "$("$SB" --ro "$HOME/progs/tool" --cwd "$HOME/progs/tool" -- pwd)"
check cwd-a-folder-below-one-given "$HOME/progs/tool/sub" "$("$SB" --ro "$HOME/progs/tool" --cwd "$HOME/progs/tool/sub" -- pwd)"
check cwd-the-folder-of-a-file-given "$HOME/progs/lonely" "$("$SB" --ro "$HOME/progs/lonely/one.bin" --cwd "$HOME/progs/lonely" -- pwd)"
check cwd-the-folder-of-a-file-holds-only-that-file "one.bin" "$("$SB" --ro "$HOME/progs/lonely/one.bin" --cwd "$HOME/progs/lonely" -- sh -c 'ls -A | tr "\n" " " | sed "s/ $//"')"
check cwd-a-shared-folder "$HOME/progs/tool" "$("$SB" --share "$HOME/progs/tool" --cwd "$HOME/progs/tool" -- pwd)"
check cwd-named-before-the-folder "$HOME/progs/tool" "$("$SB" --cwd "$HOME/progs/tool" --ro "$HOME/progs/tool" -- pwd)"
check cwd-a-file-by-its-own-name "x" "$("$SB" --ro "$HOME/progs/tool" --cwd "$HOME/progs/tool" -- cat tool.bin)"
check cwd-gives-no-more-to-read "hidden" "$("$SB" --ro "$HOME/progs/lonely/one.bin" --cwd "$HOME/progs/lonely" -- sh -c '[ -e two.bin ] && echo visible || echo hidden')"
check cwd-gives-no-right-to-change "blocked" "$("$SB" --ro "$HOME/progs/tool" --cwd "$HOME/progs/tool" -- sh -c '{ echo x > new.bin; } 2>/dev/null && echo wrote || echo blocked')"
check cwd-nothing-was-written "no" "$([ -e "$HOME/progs/tool/new.bin" ] && echo yes || echo no)"
# a folder that the program was not given: it is not used, that is said, and the program starts all the same
out=$("$SB" --ro "$HOME/progs/tool" --cwd "$HOME/elsewhere" -- sh -c 'pwd; echo started' 2>&1)
case $out in
  *"warning: the program cannot start in $HOME/elsewhere"*) check cwd-not-given-says-so yes yes ;;
  *) check cwd-not-given-says-so yes "$out" ;;
esac
check cwd-not-given-still-starts started "$(printf '%s\n' "$out" | tail -n 1)"
check cwd-not-given-is-not-used no "$(printf '%s\n' "$out" | grep -q -x "$HOME/elsewhere" && echo yes || echo no)"
check cwd-not-given-exit 0 "$(code "$SB" --ro "$HOME/progs/tool" --cwd "$HOME/elsewhere" -- true)"
check cwd-no-such-folder-still-starts started "$("$SB" --ro "$HOME/progs/tool" --cwd "$HOME/no-such-folder" -- echo started 2>/dev/null)"
check cwd-the-home-folder-is-not-given no "$("$SB" --ro "$HOME/progs/tool" --cwd "$HOME" -- sh -c 'ls -A' 2>/dev/null | grep -q secret && echo yes || echo no)"
check cwd-needs-a-folder 2 "$(code "$SB" --cwd)"
case $("$SB" --cwd 2>&1) in *"--cwd needs a folder"*) check cwd-needs-a-folder-says-so yes yes ;; *) check cwd-needs-a-folder-says-so yes no ;; esac
# through a link to a folder that was given: the real place is the one that is used
ln -s "$HOME/progs/tool" "$HOME/progs/link"
check cwd-through-a-link "$HOME/progs/tool" "$("$SB" --ro "$HOME/progs/tool" --cwd "$HOME/progs/link" -- pwd)"
# a link inside a given folder that leads out of it is not a way out
ln -s "$HOME/elsewhere" "$HOME/progs/tool/out"
check cwd-a-link-that-leads-out no "$("$SB" --ro "$HOME/progs/tool" --cwd "$HOME/progs/tool/out" -- pwd 2>/dev/null | grep -q -x "$HOME/elsewhere" && echo yes || echo no)"
rm -f "$HOME/progs/tool/out"
# a folder of the .exe drive (a program that is installed there starts in its own folder)
mkdir -p "$T/drive-cwd/drive_c/Program Files/App"
check cwd-in-the-drive "$T/drive-cwd/drive_c/Program Files/App" "$(PERSONAL_OS_WINESERVER=true "$SB" --wineprefix "$T/drive-cwd" --cwd "$T/drive-cwd/drive_c/Program Files/App" -- pwd)"
# the plan names it, and without --cwd nothing about it is in the plan
case $("$SB" --dry-run --ro "$HOME/progs/tool" --cwd "$HOME/progs/tool" -- true) in
  *"'--chdir' '$HOME/progs/tool'"*) check cwd-the-plan-names-it yes yes ;;
  *) check cwd-the-plan-names-it yes no ;;
esac
case $("$SB" --dry-run --ro "$HOME/progs/tool" -- true) in
  *--chdir*) check cwd-not-asked-for-not-in-the-plan no yes ;;
  *) check cwd-not-asked-for-not-in-the-plan no no ;;
esac

printf '%s passed, %s failed\n' "$PASS" "$FAIL"
[ "$FAIL" -eq 0 ]
