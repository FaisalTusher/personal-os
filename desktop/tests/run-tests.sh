#!/bin/sh
# Tests for the desktop's own programs and for the parts of the image that
# belong to them: starting the desktop, the login screen and its safety net,
# the start-up picture, the names in the boot menus, and the build switches
# that leave each of them out.
#
# Needs: POSIX sh, python3. Optional: rsvg-convert, shellcheck.
# Nothing here needs root, a network, a screen or a Debian machine.
# shellcheck disable=SC2016  # single-quoted text below is program code on purpose

set -u

HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)
BIN=$REPO/desktop/bin
INC=$REPO/image/config/includes.chroot
BUILD=$REPO/image/build.sh

T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT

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

check_has() { # name text regex
  if printf '%s\n' "$2" | grep -Eq -- "$3"; then
    PASS=$((PASS + 1))
  else
    FAIL=$((FAIL + 1))
    printf 'FAIL %s\n  wanted a line matching: %s\n  got:\n%s\n' "$1" "$3" "$(printf '%s\n' "$2" | head -n 12 | sed 's/^/    /')"
  fi
}

# ---- 0. the look tool, as the tests below use it -----------------------------------
# personal-os-look makes the settings files of the rail, the launcher, the windows and the other programs
# from one list of settings. A copy of the original look is made here once, as a new account gets it, for
# the tests that read what the rail and the launcher are made from. The programs that the tool tells to
# read their files again are made-up ones that write down what they were asked.

PY=$(command -v python3)
L=$BIN/personal-os-look
mkdir -p "$T/lookbin"
for _p in swaybg swayidle pkill makoctl labwc; do
  printf '#!/bin/sh\necho "%s $*" >> "%s/look-calls"\n' "$_p" "$T" > "$T/lookbin/$_p"
  chmod +x "$T/lookbin/$_p"
done
printf '\377\330\377\340 a jpeg' > "$T/default.jpg"
echo "quiet splash" > "$T/cmdline"
lookhome() { # a fresh home folder with the settings files as a new account gets them
  rm -rf "$1"; mkdir -p "$1"; cp -R "$INC/etc/skel/.config" "$1/.config"
}
lookrun() { # HOME-FOLDER args... : the tool, in an environment of its own
  _h=$1; shift
  env -i HOME="$_h" PATH="$T/lookbin:/usr/bin:/bin" LANG=C.UTF-8 PERSONAL_OS_LOOK_ALLOW_ROOT=1 \
    PERSONAL_OS_LOOK_TEMPLATES="$REPO/desktop/data/look" PERSONAL_OS_LOOK_THEMES="$REPO/desktop/data/themes" \
    PERSONAL_OS_DEFAULT_WALLPAPER="$T/default.jpg" PERSONAL_OS_CMDLINE="$T/cmdline" "$PY" "$L" "$@"
}
lookhome "$T/made"
lookrun "$T/made" apply >"$T/made.log" 2>&1
check look-original-made-exit 0 "$?"
check look-original-made-files 10 "$(find "$T/made/.config" -type f \( -path '*/waybar/*' -o -path '*/fuzzel/*' -o -path '*/mako/*' -o -path '*/foot/*' -o -path '*/swaylock/*' -o -path '*/gtk-*/*' -o -name themerc-override \) | wc -l | tr -d ' ')"

# ---- 1. starting the desktop -------------------------------------------------

mkdir -p "$T/bin"
printf '#!/bin/sh\necho "labwc started layout=${XKB_DEFAULT_LAYOUT:-} variant=${XKB_DEFAULT_VARIANT:-} type=$XDG_SESSION_TYPE data=$XDG_DATA_DIRS${LD_PRELOAD:+ with=$LD_PRELOAD}"\n' > "$T/bin/labwc"
chmod +x "$T/bin/labwc"
# the real one sends the desktop's messages to the journal, which a test machine may not have
printf '#!/bin/sh\nshift 2\nexec "$@"\n' > "$T/bin/systemd-cat"
chmod +x "$T/bin/systemd-cat"
printf 'XKBMODEL="pc105"\nXKBLAYOUT="de"\nXKBVARIANT="nodeadkeys"\nXKBOPTIONS=""\n' > "$T/keyboard"

out=$(PERSONAL_OS_TEST_UID=0 PATH="$T/bin:/usr/bin:/bin" sh "$BIN/personal-os-desktop" 2>&1)
check desktop-refuses-root 6 "$?"
check_has desktop-refuses-root-says "$out" 'refusing to start a desktop for the administrator'
out=$(PERSONAL_OS_TEST_UID=1000 PATH="$T/empty" /bin/sh "$BIN/personal-os-desktop" 2>&1)
check desktop-without-labwc 3 "$?"
# (PERSONAL_OS_ROOT: a place without the desktop's library, whatever this machine has)
out=$(PERSONAL_OS_TEST_UID=1000 PERSONAL_OS_ROOT="$T/noroot" PERSONAL_OS_KEYBOARD_FILE="$T/keyboard" PERSONAL_OS_DRY_RUN=1 XDG_DATA_DIRS='' PATH="$T/bin:/usr/bin:/bin" sh "$BIN/personal-os-desktop" 2>&1)
check desktop-dry-run "0 layout=de variant=nodeadkeys data=/usr/local/share:/usr/share
starts: labwc" "$? $out"
out=$(PERSONAL_OS_TEST_UID=1000 PERSONAL_OS_ROOT="$T/noroot" PERSONAL_OS_KEYBOARD_FILE="$T/keyboard" XDG_DATA_DIRS=/flatpak:/usr/share PATH="$T/bin:/bin" sh "$BIN/personal-os-desktop" 2>&1)
check desktop-becomes-labwc "labwc started layout=de variant=nodeadkeys type=wayland data=/flatpak:/usr/share" "$out"
out=$(PERSONAL_OS_TEST_UID=1000 PERSONAL_OS_ROOT="$T/noroot" PERSONAL_OS_KEYBOARD_FILE="$T/none" XDG_DATA_DIRS='' PATH="$T/bin:/bin" sh "$BIN/personal-os-desktop" 2>&1)
check desktop-without-keyboard-file "labwc started layout= variant= type=wayland data=/usr/local/share:/usr/share" "$out"
# The desktop program gets this system's small library that makes it patient
# with slow programs - when the library is there, and only the desktop program.
mkdir -p "$T/proot/usr/lib/personal-os" "$T/patient"
: > "$T/proot/usr/lib/personal-os/patient-desktop.so"
out=$(PERSONAL_OS_TEST_UID=1000 PERSONAL_OS_ROOT="$T/proot" PERSONAL_OS_KEYBOARD_FILE="$T/none" PERSONAL_OS_DRY_RUN=1 XDG_DATA_DIRS='' PATH="$T/bin:/usr/bin:/bin" sh "$BIN/personal-os-desktop" 2>&1)
check_has desktop-library-for-labwc-only "$out" "^starts: env LD_PRELOAD=$T/proot/usr/lib/personal-os/patient-desktop.so labwc\$"
# (this stand-in for the library is an empty file: the system's loader says so and goes on)
out=$(PERSONAL_OS_TEST_UID=1000 PERSONAL_OS_ROOT="$T/proot" PERSONAL_OS_KEYBOARD_FILE="$T/none" XDG_DATA_DIRS='' PATH="$T/bin:/usr/bin:/bin" sh "$BIN/personal-os-desktop" 2>&1)
check_has desktop-starts-with-the-library "$out" "^labwc started layout= variant= type=wayland data=/usr/local/share:/usr/share with=$T/proot/usr/lib/personal-os/patient-desktop.so\$"
# The library itself, built here when there is a compiler, against stand-ins
# for the Wayland library: a new one that can be asked for more room, and an
# old one that cannot.
if command -v gcc >/dev/null 2>&1; then
  P=$T/patient
  printf '#include <stddef.h>\n#include <stdio.h>\nstruct wl_display { int x; };\nstatic struct wl_display one;\nstruct wl_display *wl_display_create(void) { puts("made"); return &one; }\n' > "$P/old.c"
  { cat "$P/old.c"; printf 'void wl_display_set_default_max_buffer_size(struct wl_display *d, size_t n) { printf("room %%zu %%s\\n", n, d == &one ? "for it" : "for another"); }\n'; } > "$P/new.c"
  printf '#include <stdio.h>\n#include <stdlib.h>\nstruct wl_display;\nstruct wl_display *wl_display_create(void);\nint main(void) { const char *p = getenv("LD_PRELOAD"); printf("%%s preload=%%s\\n", wl_display_create() ? "display" : "none", p ? p : "-"); fflush(stdout); return system("echo child preload=${LD_PRELOAD:--}"); }\n' > "$P/prog.c"
  built=yes
  gcc -shared -fPIC -O2 -Wall -Wextra -Werror -Wpedantic -o "$P/patient-desktop.so" "$REPO/desktop/src/patient-desktop.c" -ldl 2> "$P/errors" || built="no: $(head -n 3 "$P/errors")"
  check patient-library-builds-without-a-warning yes "$built"
  for kind in old new; do
    mkdir -p "$P/$kind"
    gcc -shared -fPIC -o "$P/$kind/libwayland-server.so.0" "$P/$kind.c" 2>/dev/null
    gcc -o "$P/$kind/prog" "$P/prog.c" "$P/$kind/libwayland-server.so.0" -Wl,-rpath,"$P/$kind" 2>/dev/null
  done
  check patient-library-asks-for-room "made
room 1048576 for it
display preload=-
child preload=-" "$(LD_PRELOAD="$P/patient-desktop.so" "$P/new/prog" 2>&1)"
  check patient-library-with-an-old-wayland "made
display preload=-
child preload=-" "$(LD_PRELOAD="$P/patient-desktop.so" "$P/old/prog" 2>&1)"
  check patient-library-not-loaded-changes-nothing "made
display preload=-
child preload=-" "$("$P/new/prog" 2>&1)"
fi
# the text login on the first console uses the same program
check_has session-script-uses-it "$(cat "$INC/etc/profile.d/personal-os-session.sh")" '^  exec personal-os-desktop$'
check_has session-script-first-console-only "$(cat "$INC/etc/profile.d/personal-os-session.sh")" '= /dev/tty1 \]'
# The login manager starts the login screen through a login shell on the same
# console, as a system account: the script must leave both alone. Run for
# real, with stand-ins for id and tty.
sess() { # UID TTY [VAR=value] -> what the script did
  printf '#!/bin/sh\necho %s\n' "$1" > "$T/bin/id"; printf '#!/bin/sh\necho %s\n' "$2" > "$T/bin/tty"
  printf '#!/bin/sh\necho desktop-started\n' > "$T/bin/personal-os-desktop"
  chmod +x "$T/bin/id" "$T/bin/tty" "$T/bin/personal-os-desktop"
  env -i PATH="$T/bin" ${3:+"$3"} /bin/sh -c ". '$INC/etc/profile.d/personal-os-session.sh'; echo shell-stays"
}
check session-person-on-first-console desktop-started "$(sess 1000 /dev/tty1)"
check session-person-on-second-console shell-stays "$(sess 1000 /dev/tty2)"
check session-administrator shell-stays "$(sess 0 /dev/tty1)"
check session-system-account shell-stays "$(sess 109 /dev/tty1)"
check session-login-screen-itself shell-stays "$(sess 1000 /dev/tty1 GREETD_SOCK=/run/greetd.sock)"
check session-inside-a-desktop shell-stays "$(sess 1000 /dev/tty1 WAYLAND_DISPLAY=wayland-0)"
rm -f "$T/bin/id" "$T/bin/tty" "$T/bin/personal-os-desktop"

# ---- 2. the login screen's safety net ----------------------------------------

mkstub() { # NAME EXIT-STATUS: a stand-in that writes down how it was called
  printf '#!/bin/sh\necho "%s $*" >> "%s/calls"\nexit %s\n' "$1" "$T" "$2" > "$T/bin/$1"
  chmod +x "$T/bin/$1"
}
session() { # -> $OUT, $RC, and the stand-ins' calls in $T/calls
  rm -f "$T/calls"
  OUT=$(XDG_RUNTIME_DIR="$T" PERSONAL_OS_TEXT_LOGIN="$T/bin/agreety" PERSONAL_OS_KEYBOARD_FILE="$T/keyboard" \
    sh "$T/session" 2>&1)
  RC=$?
}
# the program sets its own PATH; for the test it gets the stand-ins' folder
sed "s|^PATH=/usr/local/bin:/usr/bin:/bin\$|PATH=$T/bin:/usr/bin:/bin|" "$BIN/personal-os-greeter-session" > "$T/session"
check session-path-line-found 1 "$(grep -c "^PATH=$T/bin:/usr/bin:/bin\$" "$T/session")"
mkstub personal-os-greeter 0; mkstub logger 0; mkstub agreety 0
mkstub cage 0; session
check session-login-ok "0|cage -s -d -- personal-os-greeter" "$RC|$(cat "$T/calls")"
mkstub cage 3; session
check session-falls-back-status 0 "$RC"
check_has session-falls-back-to-text "$(cat "$T/calls")" '^agreety --cmd personal-os-desktop$'
check_has session-says-why "$(cat "$T/calls")" '^logger -t personal-os-login the login screen ended with status 3'
# a login that worked is a login that worked, whatever the window program's status
printf '#!/bin/sh\necho "cage $*" >> "%s/calls"\n: > "%s/personal-os-greeter.done"\nexit 134\n' "$T" "$T" > "$T/bin/cage"
session
check session-login-worked-despite-status "0|cage -s -d -- personal-os-greeter" "$RC|$(cat "$T/calls")"
check session-mark-is-cleared no "$([ -e "$T/personal-os-greeter.done" ] && echo yes || echo no)"
# a mark left over from an earlier login does not count for a later failure
: > "$T/personal-os-greeter.done"; mkstub cage 3; session
check_has session-old-mark-does-not-count "$(cat "$T/calls")" '^agreety --cmd personal-os-desktop$'
rm -f "$T/bin/cage"; session
check_has session-no-cage-text-login "$(cat "$T/calls")" '^agreety --cmd personal-os-desktop$'
rm -f "$T/bin/agreety"; session
check session-nothing-works 1 "$RC"
check_has session-nothing-works-says "$OUT" 'neither the login screen nor the text login could start'

# ---- 2b. the text login of the first console: silent in the live session, the usual one everywhere else -----

TL=$BIN/personal-os-tty1-login
mkdir -p "$T/tl"
cat > "$T/tl/agetty" <<EOF
#!/bin/sh
for a in "\$@"; do printf '%s|' "\$a"; done > "$T/tl/args"
exit 0
EOF
chmod +x "$T/tl/agetty"
cat > "$T/tl/passwd" <<'EOF'
root:x:0:0:root:/root:/bin/bash
toor:x:0:0:second administrator:/root:/bin/bash
nobody:x:65534:65534:nobody:/nonexistent:/usr/sbin/nologin
user:x:1000:1000:Live user:/home/user:/bin/bash
alice:x:1001:1001::/home/alice:/bin/bash
low:x:999:999::/home/low:/bin/bash
edge:x:59999:59999::/home/edge:/bin/bash
high:x:60000:60000::/home/high:/bin/bash
bad:x:abc:1000::/home/bad:/bin/bash
Alice:x:1002:1002::/home/Alice:/bin/bash
a-b_c9:x:1003:1003::/home/a-b_c9:/bin/bash
EOF
tl() { # CMDLINE [VAR=value] -> $GOT (the words that agetty was started with, each followed by "|"), $RC
  rm -f "$T/tl/args"
  printf '%s\n' "$1" > "$T/tl/cmdline"
  env ${2:+"$2"} PERSONAL_OS_AGETTY="$T/tl/agetty" PERSONAL_OS_CMDLINE="$T/tl/cmdline" PERSONAL_OS_PASSWD="$T/tl/passwd" \
    sh "$TL" tty1 linux > "$T/tl/out" 2>&1
  RC=$?
  GOT=$(cat "$T/tl/args" 2>/dev/null)
}
QUIET='--skip-login|--noissue|--nohints|--nonewline|--noclear|--autologin'
USUAL='-o|-- \u|--noreset|--noclear|tty1|linux|'
LIVE='BOOT_IMAGE=/live/vmlinuz boot=live components hostname=personal-os username=user quiet splash loglevel=3 vt.global_cursor_default=0 systemd.show_status=0'
tl "$LIVE"
check tty1-live-session-logs-in-quietly "0 $QUIET|user|tty1|linux|" "$RC $GOT"
tl 'boot=live components quiet splash'
check tty1-live-session-without-a-name-uses-user "0 $QUIET|user|tty1|linux|" "$RC $GOT"
tl 'boot=live components username=alice quiet'
check tty1-live-session-name-from-the-command-line "0 $QUIET|alice|tty1|linux|" "$RC $GOT"
tl 'boot=live live-config.username=alice quiet'
check tty1-live-session-name-from-the-long-word "0 $QUIET|alice|tty1|linux|" "$RC $GOT"
tl 'boot=live username=a-b_c9'
check tty1-live-session-name-with-dash-and-digits "0 $QUIET|a-b_c9|tty1|linux|" "$RC $GOT"
tl 'boot=live username=edge'
check tty1-live-session-highest-account-number "0 $QUIET|edge|tty1|linux|" "$RC $GOT"
tl 'boot=live username=user' USER=root
check tty1-the-environment-does-not-choose-the-account "0 $QUIET|user|tty1|linux|" "$RC $GOT"
# every other start is the usual login, which asks for a password
tl 'BOOT_IMAGE=/boot/vmlinuz-6.12 root=UUID=1234 ro quiet splash loglevel=3'
check tty1-installed-system-asks-for-a-password "0 $USUAL" "$RC $GOT"
tl 'root=boot=live ro'
check tty1-the-word-must-stand-alone-1 "0 $USUAL" "$RC $GOT"
tl 'boot=livefoo username=user'
check tty1-the-word-must-stand-alone-2 "0 $USUAL" "$RC $GOT"
tl 'xboot=live username=user'
check tty1-the-word-must-stand-alone-3 "0 $USUAL" "$RC $GOT"
tl 'boot=live noautologin'
check tty1-live-session-noautologin-asks "0 $USUAL" "$RC $GOT"
tl 'boot=live live-config.noautologin'
check tty1-live-session-long-noautologin-asks "0 $USUAL" "$RC $GOT"
tl 'username=user quiet'
check tty1-a-name-alone-is-not-a-live-session "0 $USUAL" "$RC $GOT"
tl ''
check tty1-empty-command-line "0 $USUAL" "$RC $GOT"
rm -f "$T/tl/cmdline"
env PERSONAL_OS_AGETTY="$T/tl/agetty" PERSONAL_OS_CMDLINE="$T/tl/no-such-file" PERSONAL_OS_PASSWD="$T/tl/passwd" sh "$TL" tty1 linux > "$T/tl/out" 2>&1
check tty1-no-command-line-file "0 $USUAL" "$? $(cat "$T/tl/args")"
# which accounts may be logged in by themselves: a person's, never the administrator or a system account
for who in root toor nobody low high ghost bad Alice -user 1user 'a;b' 'a b' 'a$(id)' 'a`id`' "a'b" 'a*' ../root ''; do
  tl "boot=live username=$who"
  check "tty1-live-session-refuses-$(printf '%s' "$who" | tr -c 'A-Za-z0-9' '_')" "0 $USUAL" "$RC $GOT"
done
long=abcdefghijklmnopqrstuvwxyzabcdefg
printf '%s:x:1004:1004::/home/x:/bin/bash\n' "$long" >> "$T/tl/passwd"
tl "boot=live username=$long"
check tty1-live-session-refuses-a-name-of-33-letters "0 $USUAL" "$RC $GOT"
# the words after the terminal's name are passed on as they come, in both forms
rm -f "$T/tl/args"; printf 'boot=live username=user\n' > "$T/tl/cmdline"
env PERSONAL_OS_AGETTY="$T/tl/agetty" PERSONAL_OS_CMDLINE="$T/tl/cmdline" PERSONAL_OS_PASSWD="$T/tl/passwd" sh "$TL" tty2 xterm-256color extra > /dev/null 2>&1
check tty1-live-session-passes-the-rest-on "$QUIET|user|tty2|xterm-256color|extra|" "$(cat "$T/tl/args")"
rm -f "$T/tl/args"; printf 'ro quiet\n' > "$T/tl/cmdline"
env PERSONAL_OS_AGETTY="$T/tl/agetty" PERSONAL_OS_CMDLINE="$T/tl/cmdline" PERSONAL_OS_PASSWD="$T/tl/passwd" sh "$TL" tty2 xterm-256color > /dev/null 2>&1
check tty1-usual-login-passes-the-rest-on "-o|-- \\u|--noreset|--noclear|tty2|xterm-256color|" "$(cat "$T/tl/args")"
# a stand-in for the login program that is not there, and one that cannot run
env PERSONAL_OS_AGETTY="$T/tl/no-such-agetty" PERSONAL_OS_CMDLINE="$T/tl/cmdline" PERSONAL_OS_PASSWD="$T/tl/passwd" sh "$TL" tty1 linux > "$T/tl/out" 2>&1
check tty1-no-login-program-status 127 "$?"
check_has tty1-no-login-program-says "$(cat "$T/tl/out")" 'the text login program \(agetty\) is not there'
# the program of this machine, when it is there: it takes the options that the program of the live session is given
if [ -x /sbin/agetty ] || [ -x /usr/sbin/agetty ]; then
  real=/sbin/agetty; [ -x "$real" ] || real=/usr/sbin/agetty
  check tty1-this-machines-login-program-knows-the-quiet-words 5 "$("$real" --help 2>&1 | grep -c -E -e '--skip-login|--noissue|--nonewline|--nohints|--autologin')"
fi
# the rule that starts it: the name sorts after the live session's own autologin and after the rule that frees the console
DR=$INC/usr/lib/systemd/system/getty@tty1.service.d
check tty1-rule-name-sorts-last zz-personal-os-quiet.conf "$({ echo live-config_autologin.conf; find "$DR" -type f -printf '%f\n'; } | LC_ALL=C sort | tail -n 1)"
check tty1-rule-is-the-only-new-file "personal-os-login.conf zz-personal-os-quiet.conf" "$(find "$DR" -type f -printf '%f\n' | LC_ALL=C sort | tr '\n' ' ' | sed 's/ $//')"
check tty1-rule-lines "[Service]
ExecStart=
ExecStart=-/usr/local/bin/personal-os-tty1-login %I \${TERM}" "$(grep -v '^#' "$DR/zz-personal-os-quiet.conf")"
check tty1-rule-is-not-in-etc "" "$(find "$INC/etc/systemd" -name 'zz-personal-os-quiet.conf' | head -n 1)"
# silent logins: an empty list of accounts to hush means all of them
check tty1-hushlogins-exists-and-is-empty "yes 0" "$([ -f "$INC/etc/hushlogins" ] && echo yes) $(wc -c < "$INC/etc/hushlogins" | tr -d ' ')"
check tty1-no-message-of-the-day-in-the-image 0 "$(wc -c < "$INC/etc/motd" | tr -d ' ')"
Q=$REPO/image/config/hooks/live/5610-personal-os-quiet-login.hook.chroot
check tty1-hook-is-there-and-runs yes "$([ -x "$Q" ] && echo yes)"
check_has tty1-hook-names-the-hush-file "$(cat "$Q")" "HUSHLOGIN_FILE /etc/hushlogins"
check_has tty1-hook-removes-the-kernel-name-line "$(cat "$Q")" 'rm -f /etc/update-motd.d/10-uname'
check_has tty1-hook-stops-when-the-program-is-missing "$(cat "$Q")" 'personal-os-tty1-login /sbin/agetty'
check tty1-program-runs yes "$([ -x "$TL" ] && echo yes)"
check tty1-program-syntax "" "$(sh -n "$TL" 2>&1 | head -n 2)"
check tty1-program-never-reads-a-name-from-the-environment 0 "$(grep -c -E '\$\{?(USER|LOGNAME|LIVE_USER)\b' "$TL")"
# the text login is not started by the image when the login screen is the only way in... but it stays for the live session
check_has tty1-login-rule-still-frees-the-console "$(cat "$DR/personal-os-login.conf")" '^ConditionKernelCommandLine=\|boot=live$'

# ---- 3. the login screen and greetd's protocol -------------------------------

got=$(python3 - "$BIN/personal-os-greeter" "$T" <<'EOF'
import collections, importlib.machinery, importlib.util, json, os, socket, struct, sys, threading
sys.dont_write_bytecode = True
loader = importlib.machinery.SourceFileLoader("greeter", sys.argv[1])
spec = importlib.util.spec_from_loader("greeter", loader)
g = importlib.util.module_from_spec(spec)
loader.exec_module(g)
tmp = sys.argv[2]

def serve(path, script, seen):
    """A made-up greetd: answers each message with the next entry of script."""
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(path)
    server.listen(1)
    def run():
        conn, _ = server.accept()
        for answer in script:
            head = conn.recv(4)
            if len(head) < 4:
                break
            (size,) = struct.unpack("=I", head)
            seen.append(json.loads(conn.recv(size).decode()))
            data = answer if isinstance(answer, bytes) else json.dumps(answer).encode()
            conn.sendall(struct.pack("=I", len(data)) + data if not isinstance(answer, bytes) else answer)
        conn.close()
        server.close()
    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    return thread

def attempt(name, script, answers, start=True):
    path = os.path.join(tmp, "sock-%s" % name)
    seen, asked = [], []
    thread = serve(path, script, seen)
    replies = collections.deque(answers)
    def answer(sort, text):
        asked.append((sort, text))
        return replies.popleft() if sort in ("secret", "visible") else None
    greetd = g.Greetd(path)
    greetd.open()
    try:
        ready, why = g.conversation(greetd, "tester", answer)
        started = g.start_session(greetd, "personal-os-desktop") if ready and start else None
    except (OSError, ValueError) as problem:
        ready, why, started = "raised", str(problem), None
    greetd.close()
    thread.join(2)
    return ready, why, started, seen, asked

secret = {"type": "auth_message", "auth_message_type": "secret", "auth_message": "Password: "}
ok = {"type": "success"}
ready, why, started, seen, asked = attempt("right", [secret, ok, ok], ["s3cret"])
print("right:", ready, repr(why), repr(started), [m["type"] for m in seen])
print("  first:", seen[0], "| answer:", seen[1].get("response"), "| start:", seen[2].get("cmd"), seen[2].get("env"))
ready, why, started, seen, asked = attempt("wrong", [secret, {"type": "error", "error_type": "auth_error", "description": "pam"}, ok], ["bad"])
print("wrong:", ready, repr(why), [m["type"] for m in seen])
ready, why, started, seen, asked = attempt("refused", [{"type": "error", "error_type": "error", "description": "no such user"}, ok], [])
print("refused:", ready, repr(why), [m["type"] for m in seen])
info = {"type": "auth_message", "auth_message_type": "info", "auth_message": "Last login: yesterday"}
ready, why, started, seen, asked = attempt("notice", [info, secret, ok, ok], ["s3cret"])
print("notice:", ready, [m["type"] for m in seen], "response" in seen[1], asked[0])
visible = {"type": "auth_message", "auth_message_type": "visible", "auth_message": "Code: "}
ready, why, started, seen, asked = attempt("two", [secret, visible, ok, ok], ["s3cret", "123456"])
print("two questions:", ready, [m.get("response") for m in seen[1:3]], [a[0] for a in asked])
ready, why, started, seen, asked = attempt("stop", [secret, ok], [None])
print("given up:", ready, repr(why), [m["type"] for m in seen])
ready, why, started, seen, asked = attempt("many", [secret] * 30, ["x"] * 30)
print("endless questions:", ready, repr(why), len(seen) <= 26)
ready, why, started, seen, asked = attempt("huge", [struct.pack("=I", 50000000)], [])
print("huge message:", ready, why[:26])
ready, why, started, seen, asked = attempt("odd", [{"type": "surprise"}], [])
print("unknown answer:", ready, why[:48])
ready, why, started, seen, asked = attempt("nostart", [secret, ok, {"type": "error", "error_type": "error", "description": "no shell"}], ["s3cret"])
print("session refused:", ready, repr(started))

Entry = collections.namedtuple("Entry", "pw_name pw_uid pw_gecos pw_shell")
entries = [Entry("root", 0, "root", "/bin/bash"), Entry("daemon", 1, "", "/usr/sbin/nologin"),
           Entry("_greetd", 999, "", "/usr/sbin/nologin"), Entry("zoe", 1001, "Zoe Example,,,", "/bin/bash"),
           Entry("amir", 1000, "", "/bin/sh"), Entry("guest", 1002, "Guest", "/usr/sbin/nologin"),
           Entry("frozen", 1003, "Frozen", "/bin/false"), Entry("nobody", 65534, "nobody", "/usr/sbin/nologin")]
print("people:", g.people(entries, (1000, 60000)))
open(os.path.join(tmp, "defs"), "w").write("# comment\nUID_MIN\t\t 500\nUID_MAX 1001\nSYS_UID_MAX 499\n")
print("range:", g.login_range(os.path.join(tmp, "defs")), g.login_range(os.path.join(tmp, "missing")))
open(os.path.join(tmp, "conf"), "w").write('# c\nwallpaper = /srv/pic.jpg\nclock=no\nsession="my-desktop --flag"\nunknown=1\nbroken line\nsession=\n')
print("conf:", sorted(g.read_conf(os.path.join(tmp, "conf")).items()))
print("conf missing:", g.read_conf(os.path.join(tmp, "nothing")) == g.DEFAULTS)
picture = os.path.join(tmp, "pic.jpg")
open(picture, "w").write("x")
sheet = os.path.join(tmp, "sheet.css")
open(sheet, "w").write('window { background-image: linear-gradient(red, blue), url("@WALLPAPER@"); }')
g.CSS_FILES = (os.path.join(tmp, "no.css"), sheet)
print("css:", g.css_text({"wallpaper": picture}) == 'window { background-image: linear-gradient(red, blue), url("file://%s"); }' % picture,
      g.css_text({"wallpaper": os.path.join(tmp, "gone.jpg")}), g.css_text({"wallpaper": picture + '");x'}),
      g.css_text({"wallpaper": "none"}))
os.environ["XDG_RUNTIME_DIR"] = tmp
g.leave_mark()
print("mark:", os.path.exists(os.path.join(tmp, g.DONE_MARK)), os.path.getsize(os.path.join(tmp, g.DONE_MARK)))
os.remove(os.path.join(tmp, g.DONE_MARK))
os.environ["XDG_RUNTIME_DIR"] = os.path.join(tmp, "no-such-folder")
g.leave_mark()
print("mark without a folder:", os.path.exists(os.path.join(tmp, "no-such-folder")))
demo = g.DemoGreetd()
print("demo:", g.conversation(demo, "x", lambda s, t: "demo"), g.conversation(demo, "x", lambda s, t: "other"))
EOF
)
check greeter-protocol "right: True '' '' ['create_session', 'post_auth_message_response', 'start_session']
  first: {'type': 'create_session', 'username': 'tester'} | answer: s3cret | start: ['personal-os-desktop'] ['XDG_SESSION_TYPE=wayland', 'XDG_CURRENT_DESKTOP=labwc:wlroots', 'XDG_SESSION_DESKTOP=personal-os']
wrong: False 'wrong' ['create_session', 'post_auth_message_response', 'cancel_session']
refused: False 'no such user' ['create_session', 'cancel_session']
notice: True ['create_session', 'post_auth_message_response', 'post_auth_message_response', 'start_session'] False ('info', 'Last login: yesterday')
two questions: True ['s3cret', '123456'] ['secret', 'visible']
given up: False 'stopped' ['create_session', 'cancel_session']
endless questions: False 'greetd asked too many questions' True
huge message: raised greetd sent a message of 5
unknown answer: False greetd sent an answer this program does not know
session refused: True 'no shell'
people: [('amir', 'amir'), ('zoe', 'Zoe Example')]
range: (500, 1001) (1000, 60000)
conf: [('clock', 'no'), ('session', 'my-desktop --flag'), ('wallpaper', '/srv/pic.jpg')]
conf missing: True
css: True window { background-image: linear-gradient(red, blue); } window { background-image: linear-gradient(red, blue); } window { background-image: linear-gradient(red, blue); }
mark: True 0
mark without a folder: False
demo: (True, '') (False, 'wrong')" "$got"
# the login screen asks the screen program for a roomy size before its window is made (a virtual PC's small, squarish screen)
got=$(python3 - "$BIN/personal-os-greeter" "$T" <<'EOF'
import importlib.machinery, importlib.util, os, sys
sys.dont_write_bytecode = True
loader = importlib.machinery.SourceFileLoader("greeter", sys.argv[1])
spec = importlib.util.spec_from_loader("greeter", loader)
g = importlib.util.module_from_spec(spec)
loader.exec_module(g)
tmp = sys.argv[2]
stub = os.path.join(tmp, "screen-stub")
with open(stub, "w") as handle:
    handle.write('#!/bin/sh\necho "$*" > "%s/screen-stub.log"\n' % tmp)
os.chmod(stub, 0o755)
os.environ["PERSONAL_OS_SCREEN"] = stub
g.make_screen_roomy()
print(open(os.path.join(tmp, "screen-stub.log")).read().strip())
os.environ["PERSONAL_OS_SCREEN"] = os.path.join(tmp, "not-there")
g.make_screen_roomy()
print("survived a missing program")
EOF
)
check greeter-asks-the-screen-program "start
survived a missing program" "$got"
# the login screen draws its sizes bigger on a screen with many dots for its size (and does not do it twice when the compositor did)
got=$(python3 - "$BIN/personal-os-greeter" "$T" <<'EOF'
import importlib.machinery, importlib.util, os, sys
sys.dont_write_bytecode = True
loader = importlib.machinery.SourceFileLoader("greeter", sys.argv[1])
spec = importlib.util.spec_from_loader("greeter", loader)
g = importlib.util.module_from_spec(spec)
loader.exec_module(g)
tmp = sys.argv[2]
css = 'a { font-size: 24px; margin: 0 16px -4px 8.5px; background: url("x12px.png"); width: calc(100% - 4px); color: rgba(1, 2, 3, 0.3); } #a12px { min-width: 300px; border: 1px solid }'
print(g.scale_css(css, 1.25))
print(g.scale_css(css, 1.0) == css, g.scale_css(css, 0.5) == css)
print(g.scale_css("a { border: 1px; margin: 2px 6px }", 1.5))
sheet = os.path.join(tmp, "factor.css")
open(sheet, "w").write('window { padding: 10px; background-image: linear-gradient(red, blue), url("@WALLPAPER@"); }')
g.CSS_FILES = (sheet,)
print(g.css_text({"wallpaper": "none"}, 2))
print(g.css_text({"wallpaper": "none"}) == 'window { padding: 10px; background-image: linear-gradient(red, blue); }')
stub = os.path.join(tmp, "screen-factor-stub")
def stub_says(text):
    with open(stub, "w") as handle:
        handle.write("#!/bin/sh\ncat <<'END'\n%s\nEND\n" % text)
    os.chmod(stub, 0o755)
os.environ["PERSONAL_OS_SCREEN"] = stub
for label, text in (("laptop", '{"outputs": [{"name": "eDP-1", "enabled": true, "recommended_scale": 1.25, "scale": 1.0}], "virtual": false}'),
                    ("compositor-took-it", '{"outputs": [{"name": "eDP-1", "enabled": true, "recommended_scale": 1.25, "scale": 1.25}], "virtual": false}'),
                    ("took-part-of-it", '{"outputs": [{"name": "eDP-1", "enabled": true, "recommended_scale": 1.5, "scale": 1.25}], "virtual": false}'),
                    ("first-screen-that-is-on", '{"outputs": [{"name": "A", "enabled": false, "recommended_scale": 2, "scale": 1}, {"name": "B", "enabled": true, "recommended_scale": 1.5, "scale": 1}], "virtual": false}'),
                    ("virtual-pc", '{"outputs": [{"name": "Virtual-1", "enabled": true, "recommended_scale": 1.0, "scale": 1.0}], "virtual": true}'),
                    ("no-screens", '{"outputs": []}'),
                    ("rubbish", 'not json at all'),
                    ("odd-numbers", '{"outputs": [{"name": "X", "enabled": true, "recommended_scale": 9, "scale": 1}]}'),
                    ("no-numbers", '{"outputs": [{"name": "X", "enabled": true}]}')):
    stub_says(text)
    print(label, g.screen_factor())
os.environ["PERSONAL_OS_SCREEN"] = os.path.join(tmp, "not-there")
print("no-program", g.screen_factor())
for said in ("1.5", "9", "0.5", "x"):
    os.environ["PERSONAL_OS_GREETER_FACTOR"] = said
    print("said", said, g.screen_factor())
EOF
)
check greeter-sizes-follow-the-screen "a { font-size: 30px; margin: 0 20px -5px 11px; background: url(\"x12px.png\"); width: calc(100% - 5px); color: rgba(1, 2, 3, 0.3); } #a12px { min-width: 375px; border: 1px solid }
True True
a { border: 2px; margin: 3px 9px }
window { padding: 20px; background-image: linear-gradient(red, blue); }
True
laptop 1.25
compositor-took-it 1.0
took-part-of-it 1.2
first-screen-that-is-on 1.5
virtual-pc 1.0
no-screens 1.0
rubbish 1.0
odd-numbers 1.0
no-numbers 1.0
no-program 1.0
said 1.5 1.5
said 9 3.0
said 0.5 1.0
said x 1.0" "$got"
check greeter-resizes-before-the-window-and-not-in-the-demo 1 "$(awk '/^    if not demo:$/ {getline nxt; if (nxt ~ /make_screen_roomy\(\)/) n++} END {print n+0}' "$BIN/personal-os-greeter")"
check greeter-resizes-before-the-toolkit 1 "$(awk '/make_screen_roomy\(\)  / {a = NR} /import gi$/ {b = NR} END {print (a && b && a < b) ? 1 : 0}' "$BIN/personal-os-greeter")"
out=$(python3 "$BIN/personal-os-greeter" --nonsense 2>&1); check greeter-bad-option 2 "$?"
out=$(env -u GREETD_SOCK python3 "$BIN/personal-os-greeter" 2>&1); check greeter-needs-greetd 3 "$?"
check_has greeter-needs-greetd-says "$out" 'GREETD_SOCK is not set'
check_has greeter-help "$(python3 "$BIN/personal-os-greeter" --help)" '^Usage: personal-os-greeter'
# the password never reaches a log, a file or another program's command line
# (the one file it makes, the mark of a finished login, is made empty: nothing is ever written)
check greeter-no-password-leak "" "$(grep -n -E 'print\(.*(secret|response|text\b)|subprocess.*(secret|first_secret)|\.write\(|logging|syslog' "$BIN/personal-os-greeter" | grep -v 'would ' | head -n 3)"

# ---- 4. settings files of the login screen and the start-up picture ------------

G=$INC/etc/greetd/config.toml
check_has greetd-first-console "$(cat "$G")" '^vt = 1$'
check_has greetd-unprivileged-screen "$(cat "$G")" '^user = "_greetd"$'
check_has greetd-starts-our-screen "$(cat "$G")" '^command = "personal-os-greeter-session"$'
check greetd-no-automatic-login 0 "$(grep -c -E '^[[:space:]]*\[initial_session\]' "$G")"
check greetd-toml-wellformed ok "$(python3 -c '
import sys, tomllib
d = tomllib.load(open(sys.argv[1], "rb"))
print("ok" if sorted(d) == ["default_session", "terminal"] and d["terminal"] == {"vt": 1} else d)' "$G" 2>&1)"
check_has greetd-not-in-live-session "$(cat "$INC/etc/systemd/system/greetd.service.d/personal-os.conf")" '^ConditionKernelCommandLine=!boot=live$'
D=$INC/usr/lib/systemd/system/getty@tty1.service.d/personal-os-login.conf
check_has text-login-when-no-greetd "$(cat "$D")" '^ConditionPathExists=\|!/usr/sbin/greetd$'
check_has text-login-in-live-session "$(cat "$D")" '^ConditionKernelCommandLine=\|boot=live$'
# a rule file under /etc/systemd/system/getty@... would look like a leftover
# automatic login to the audit and to the install test
check text-login-rule-not-in-etc "" "$(find "$INC/etc/systemd" -path '*getty@*' | head -n 2)"
check_has splash-stays-until-next-screen "$(cat "$INC/etc/systemd/system/plymouth-quit.service.d/personal-os.conf" | tr '\n' '|')" '\|ExecStart=\|ExecStart=-/usr/bin/plymouth quit --retain-splash\|$'
check_has splash-theme-chosen "$(cat "$INC/etc/plymouth/plymouthd.conf")" '^Theme=personal-os$'
TH=$INC/usr/share/plymouth/themes/personal-os
check_has splash-theme-method "$(cat "$TH/personal-os.plymouth")" '^ModuleName=two-step$'
check_has splash-theme-folder "$(cat "$TH/personal-os.plymouth")" '^ImageDir=/usr/share/plymouth/themes/personal-os$'
missing=
for f in watermark.png throbber-0001.png throbber-0030.png lock.png entry.png bullet.png capslock.png keyboard.png; do
  [ -s "$TH/$f" ] || missing="$missing $f"
done
check splash-theme-pictures "" "$missing"
check splash-ring-frames 30 "$(find "$TH" -name 'throbber-*.png' | wc -l)"
check_has issue-has-our-name "$(head -n 1 "$INC/etc/issue")" '^Personal OS '

# the hook that keeps the large graphics drivers out of the start-up files:
# Debian's own hook, run with a longer list of drivers to leave out
H=$INC/usr/share/personal-os/initramfs/plymouth-hook
# a made-up hook in the shape of Debian's (read from the real one on 9 December 2026)
cat > "$T/debians-hook" <<EOF
#!/bin/sh
set -e
PREREQ=""
prereqs()
{
	echo "\${PREREQ}"
}
case "\${1}" in
	prereqs)
		prereqs
		exit 0
		;;
esac
THEMES="/usr/share/plymouth/themes"
mkdir -p "\${DESTDIR}/\${THEMES}/personal-os"
echo "another package's logo" > "\${DESTDIR}/\${THEMES}/personal-os/watermark.png"
# add drm modules
MODULES_EXCLUDE="mga r128 savage sis tdfx via panfrost"
echo "leaving out: \$MODULES_EXCLUDE" > "$T/hook-ran"
[ ! -e "$T/hook-must-fail" ] || exit 7
EOF
hook() { # [ARGS] -> $RC; what the made-up hook saw is in $T/hook-ran
  rm -f "$T/hook-ran"; rm -rf "$T/initrd"; mkdir -p "$T/initrd"
  OUT=$(DESTDIR=$T/initrd PERSONAL_OS_PLYMOUTH_HOOK=$T/debians-hook sh "$H" "$@" 2>&1); RC=$?
}
hook
check splash-hook-exit 0 "$RC"
check splash-hook-longer-list "leaving out: mga r128 savage sis tdfx via panfrost amd amdgpu i915 xe nouveau radeon" "$(cat "$T/hook-ran")"
check splash-hook-leaves-debians-alone 1 "$(grep -c '^MODULES_EXCLUDE="mga r128 savage sis tdfx via panfrost"$' "$T/debians-hook")"
# the theme folder of the real system is not on a test machine, so the picture step is tried on its own tree below
check splash-hook-says-nothing "" "$OUT"
hook prereqs
check splash-hook-prereqs "0||no" "$RC|$OUT|$([ -e "$T/hook-ran" ] && echo yes || echo no)"
: > "$T/hook-must-fail"; hook
check splash-hook-passes-failure-on 7 "$RC"
rm -f "$T/hook-must-fail"
# Debian's hook without the list (a future change): run as it is, and say so
sed -i 's/^MODULES_EXCLUDE=.*/EXCLUDED_NOW_ELSEWHERE=1/; s/leaving out: .*" >/ran unchanged" >/' "$T/debians-hook"
hook
check splash-hook-unknown-shape "0 ran unchanged" "$RC $(cat "$T/hook-ran")"
check_has splash-hook-unknown-shape-says "$OUT" 'could not lengthen the list of graphics drivers'
# no plymouth package (any more): nothing happens, and nothing fails
OUT=$(DESTDIR=$T/initrd PERSONAL_OS_PLYMOUTH_HOOK=$T/not-there sh "$H" 2>&1); check splash-hook-without-plymouth "0|" "$?|$OUT"
OUT=$(PERSONAL_OS_PLYMOUTH_HOOK=$T/not-there sh "$H" prereqs 2>&1); check splash-hook-without-plymouth-prereqs "0|" "$?|$OUT"
check_has splash-hook-our-picture-wins "$(cat "$H")" '^  cp "\$theme/watermark.png" "\$DESTDIR\$theme/watermark.png"'
# the build puts it in place of Debian's hook with dpkg-divert, and checks the result
B5=$REPO/image/config/hooks/live/5500-personal-os-splash.hook.chroot
check_has splash-build-moves-debians-hook "$(cat "$B5")" '^  dpkg-divert --local --rename --divert "\$kept" --add "\$debians" >/dev/null \|\|$'
check_has splash-build-checks-the-shape "$(cat "$B5")" "grep -q '\^MODULES_EXCLUDE=\"' \"\\\$kept\""
check_has splash-build-looks-at-the-result "$(cat "$B5")" 'files of graphics drivers that should have stayed out'
check_has splash-build-limits-the-size "$(cat "$B5")" 'if \[ "\$mb" -gt 125 \]; then'

# ---- 5. the name in the start-up menu ----------------------------------------

M=$INC/etc/default/grub.d/60-personal-os-menu.cfg
printf '#!/bin/sh\nGRUB_DISTRIBUTOR=FromTheInstaller\nGRUB_TIMEOUT=5\n. "%s"\necho "$GRUB_DISTRIBUTOR|$GRUB_TIMEOUT_STYLE|$GRUB_TIMEOUT"\n' "$M" > "$T/grub-mkconfig"
cp "$T/grub-mkconfig" "$T/grub-efi-amd64.postinst"
mkdir -p "$T/usr/sbin" && cp "$T/grub-mkconfig" "$T/usr/sbin/grub-mkconfig"
check menu-name-for-the-menu "Personal OS|hidden|1" "$(sh "$T/grub-mkconfig")"
check menu-name-for-the-menu-full-path "Personal OS|hidden|1" "$(sh "$T/usr/sbin/grub-mkconfig")"
check menu-name-for-the-boot-folder "Debian|hidden|1" "$(sh "$T/grub-efi-amd64.postinst")"
check menu-name-for-a-plain-shell "Debian" "$(sh -c ". '$M'; echo \"\$GRUB_DISTRIBUTOR\"")"

# The menu's entries are made by the base system's own program, put aside by the package; the wrapper in its place tidies
# the words (see etc/grub.d/10_linux). The lines that print "Loading ..." on the black screen before the start-up picture
# are not kept, in any language; other lines that print something are. Run on made-up output of the real program.
W=$INC/etc/grub.d/10_linux
sed -n '/^tidy() {/,/^}/p' "$W" > "$T/tidy.sh"
check grub-wrapper-has-its-tidy-function 1 "$(grep -c '^tidy() {$' "$T/tidy.sh")"
printf '%s\n' "menuentry 'Debian GNU/Linux' --class debian {" "	load_video" "	echo	'Loading Linux 6.12.1-amd64 ...'" \
  "	linux	/boot/vmlinuz-6.12.1-amd64 root=UUID=1 ro  quiet splash" "	echo	'Loading initial ramdisk ...'" \
  "	initrd	/boot/initrd.img-6.12.1-amd64" "}" "submenu 'Advanced options for Debian GNU/Linux' {" \
  "	menuentry 'Debian GNU/Linux, with Linux 6.12.1-amd64 (recovery mode)' {" "		echo	'Lade Linux 6.12.1-amd64 ...'" \
  "		linux	/boot/vmlinuz-6.12.1-amd64 root=UUID=1 ro single" "		echo	'Lade Initial-RAM-Disk ...'" \
  "		initrd	/boot/initrd.img-6.12.1-amd64" "	}" "}" "	echo	'a message that stays'" "	echo" "	echo	'two in a row: the first stays'" \
  "	echo	'Loading Linux x ...'" "	linuxefi	/boot/vmlinuz-x" "	echo 'the last line stays'" > "$T/menu-in.txt"
# shellcheck source=/dev/null
tidied=$(. "$T/tidy.sh"; tidy < "$T/menu-in.txt")
check grub-wrapper-no-loading-line 0 "$(printf '%s\n' "$tidied" | grep -c -i 'loading\|lade ')"
check grub-wrapper-keeps-the-kernel-lines 3 "$(printf '%s\n' "$tidied" | grep -c -E '^[[:space:]]*(linux|linuxefi)[[:space:]]')"
check grub-wrapper-keeps-the-ramdisk-lines 2 "$(printf '%s\n' "$tidied" | grep -c -E '^[[:space:]]*initrd[[:space:]]')"
check grub-wrapper-keeps-other-echo-lines 4 "$(printf '%s\n' "$tidied" | grep -c -E '^[[:space:]]*echo([[:space:]]|$)')"
check grub-wrapper-still-says-the-short-name "menuentry 'Debian' --class debian {" "$(printf '%s\n' "$tidied" | sed -n 1p)"
check grub-wrapper-still-says-kernel "1" "$(printf '%s\n' "$tidied" | grep -c "with kernel 6.12.1-amd64 (recovery mode)")"
check grub-wrapper-output-line-count 16 "$(printf '%s\n' "$tidied" | wc -l | tr -d ' ')"
[ -e /usr/share/personal-os/diverted/etc/grub.d/10_linux ] || check grub-wrapper-without-the-program 1 "$(sh "$W" >/dev/null 2>&1; echo $?)"
rm -f "$T/tidy.sh" "$T/menu-in.txt"

# the boot menus of the USB stick
B=$REPO/image/bootloaders
check_has bootmenu-grub-entry "$(cat "$B/grub.cfg")" '^menuentry "Personal OS" '
check bootmenu-grub-words 3 "$(grep -c -E '^	(linux	@KERNEL_LIVE@ @APPEND_LIVE@( nomodeset)?|initrd	@INITRD_LIVE@)$' "$B/grub.cfg" | awk '{print ($1 == 4) ? 3 : $1}')"
# live-build replaces every line that holds this word with its own entries
check bootmenu-grub-no-entry-marker 0 "$(cat "$B"/*.cfg "$B"/*.in "$B"/*.txt | grep -c 'LINUX_LIVE')"
check bootmenu-no-debian-word 0 "$(cat "$B"/*.cfg "$B"/*.in "$B"/*.txt | grep -c -i 'debian\|live system')"
# After Enter, the window the system is started in has the menu's picture behind it and is as large as the screen: without
# both, a black rectangle showed between the menu and the start-up picture (seen in pictures of the menu: GRUB in a
# virtual computer, with the menu files of this folder)
check_has bootmenu-grub-picture-behind-the-start "$(cat "$B/grub.cfg")" '^	background_image -m stretch /boot/grub/splash\.png$'
check bootmenu-grub-picture-only-if-there 1 "$(grep -c '^if \[ -f /boot/grub/splash\.png \]; then$' "$B/grub.cfg")"
check bootmenu-grub-picture-after-the-settings yes "$(awk '/^source \/boot\/grub\/config\.cfg$/ && !s { s = NR } /^	background_image / && !p { p = NR } END { print (s && p && s < p) ? "yes" : "no" }' "$B/grub.cfg")"
check bootmenu-grub-picture-before-the-entries yes "$(awk '/^	background_image / && !p { p = NR } /^menuentry / && !m { m = NR } END { print (p && m && p < m) ? "yes" : "no" }' "$B/grub.cfg")"
check bootmenu-theme-window-is-the-screen 5 "$(grep -c -E '^terminal-(left|top|border): "0"$|^terminal-(width|height): "100%"$' "$B/theme.txt")"
check bootmenu-theme-window-before-the-parts yes "$(awk '/^terminal-height:/ && !h { h = NR } /^\+ / && !c { c = NR } END { print (h && c && h < c) ? "yes" : "no" }' "$B/theme.txt")"
check_has bootmenu-bios-entry "$(cat "$B/live.cfg.in")" '^	menu label \^Personal OS$'
check bootmenu-bios-words 2 "$(grep -c '^	append @APPEND_LIVE@' "$B/live.cfg.in")"
check_has bootmenu-bios-keeps-installer-line "$(cat "$B/menu.cfg")" '^@OPTIONAL_INSTALLER_INCLUDE@$'
# The BIOS menu is drawn 80 columns wide on 29 text rows. These rules come from pictures of the menu
# (isolinux in a virtual computer): the bar is the width less 22 columns and the text has a column of
# room on each side, so "Personal OS (safe graphics)" was cut after 20 characters when the width was
# 44; the bar is in the middle when 2 * hshift + width + 2 is 80 (one off is fine); the hint and the
# command line (Tab) must be on the screen; and the help row must not be, or it wipes the hint.
menu_number() { # file name -> the number in the line "menu NAME number", or "none"
  awk -v k="$2" '$1 == "menu" && $2 == k && $3 ~ /^[0-9]+$/ { print $3; f = 1; exit } END { if (!f) print "none" }' "$1"
}
BW=$(menu_number "$B/menu.cfg" width)
BH=$(menu_number "$B/menu.cfg" hshift)
BV=$(menu_number "$B/stdmenu.cfg" vshift)
BT=$(menu_number "$B/stdmenu.cfg" tabmsgrow)
BC=$(menu_number "$B/stdmenu.cfg" cmdlinerow)
BM=$(menu_number "$B/stdmenu.cfg" helpmsgrow)
BL=$(sed -n 's/^[[:space:]]*menu label //p' "$B/live.cfg.in" | tr -d '^' | awk '{ if (length($0) > m) m = length($0) } END { print m + 0 }')
bootmenu_rule() { # name, a condition in awk (w h v t c m n), what it means when the condition is false
  case "$BW $BH $BV $BT $BC $BM" in
    *none*) check "$1" ok "a number of the menu is missing"; return ;;
  esac
  if [ "$(awk -v w="$BW" -v h="$BH" -v v="$BV" -v t="$BT" -v c="$BC" -v m="$BM" -v n="$BL" "BEGIN { print (($2) ? 1 : 0) }")" = 1 ]; then
    check "$1" ok ok
  else
    check "$1" ok "$3 (width $BW, hshift $BH, vshift $BV, tabmsgrow $BT, cmdlinerow $BC, helpmsgrow $BM, longest entry $BL)"
  fi
}
bootmenu_rule bootmenu-bios-longest-entry-fits 'n <= w - 24' 'the longest entry does not fit in the bar'
bootmenu_rule bootmenu-bios-menu-in-the-middle '2 * h + w + 2 >= 79 && 2 * h + w + 2 <= 81' 'the menu is not in the middle'
bootmenu_rule bootmenu-bios-hint-on-screen 'v + t <= 28' 'the hint (tabmsgrow) is off the screen'
bootmenu_rule bootmenu-bios-command-line-on-screen 'v + c <= 27' 'the command line (cmdlinerow) is too low to run on to the last row'
bootmenu_rule bootmenu-bios-help-row-off-screen 'v + m >= 30' 'the help row is on the screen and wipes the hint'
# the picture is turned into a PNG where the system's font may be missing
check bootmenu-picture-needs-no-font 0 "$(grep -c '<text' "$B/splash.svg")"
check_has bootmenu-picture-size "$(head -c 300 "$B/splash.svg")" 'width="640" height="480"'
if command -v rsvg-convert >/dev/null 2>&1; then
  rsvg-convert --format png --width 800 --height 600 "$B/splash.svg" -o "$T/splash.png" 2>"$T/rsvg.err"
  check bootmenu-picture-renders "0 yes" "$? $([ -s "$T/splash.png" ] && echo yes || echo no)"
fi

# ---- 6. the build switches -----------------------------------------------------

stage() { # NAME [VAR=value...] -> the staged tree in $T/NAME
  env "$@" WORK="$T/$S" sh "$BUILD" --stage-only >"$T/$S.log" 2>&1
}
S=all; stage S=all
check stage-all-exit 0 "$?"
A=$T/all/config
I=$T/all/pkgroot                 # the files of the system: the tree that is made into the package
for f in package-lists/splash.list.chroot package-lists/login.list.chroot hooks/live/5500-personal-os-splash.hook.chroot \
         hooks/live/5600-personal-os-login.hook.chroot; do
  check "stage-all-has-${f##*/}" yes "$([ -s "$A/$f" ] && echo yes || echo no)"
done
for f in usr/local/bin/personal-os-greeter usr/local/bin/personal-os-desktop etc/greetd/config.toml \
         usr/share/personal-os/greeter.css etc/personal-os/greeter.conf usr/share/plymouth/themes/personal-os/watermark.png \
         usr/share/polkit-1/rules.d/50-personal-os-login-power.rules usr/local/bin/personal-os-usb usr/local/bin/personal-os-usb-write \
         usr/share/applications/personal-os-usb.desktop usr/share/applications/personal-os-power.desktop \
         usr/share/icons/hicolor/48x48/apps/personal-os-power.png usr/share/icons/hicolor/128x128/apps/personal-os-power.png; do
  check "stage-all-has-${f##*/}" yes "$([ -s "$I/$f" ] && echo yes || echo no)"
done
check stage-all-makes-the-package yes "$([ -s "$A/includes.chroot_after_packages/usr/share/personal-os-build/personal-os.deb" ] && echo yes || echo no)"
check stage-all-programs-can-run "" "$(find "$I/usr/local/bin" "$I/usr/share/personal-os/initramfs" "$A/hooks/live" -type f ! -perm -0111 \( -name '*personal-os*' -o -name 'plymouth-hook' \) | head -n 3)"
check_has stage-all-quiet-start "$(cat "$I/etc/default/grub.d/50-personal-os.cfg")" ' quiet splash loglevel=3 vt\.global_cursor_default=0 systemd\.show_status=0"$'
# the same words start the live session from the USB stick, and the build accepts the words it is given
check stage-all-quiet-start-in-the-live-menu 1 "$(grep -c -F -- 'components hostname=$LIVE_HOSTNAME username=$LIVE_USER $KERNEL_PARAMS$SPLASH_WORDS $EXTRA_APPEND"' "$BUILD")"
check stage-splash-words-are-ones-the-build-accepts 0 "$(sed -n 's/^SPLASH_PARAMS="\(.*\)"$/\1/p' "$REPO/image/settings.sh" | grep -c '[^A-Za-z0-9=._ -]')"
S=nosplash; stage S=nosplash WITH_SPLASH=0
check stage-nosplash-exit 0 "$?"
check stage-nosplash-leaves-out "" "$(find "$T/nosplash/config" "$T/nosplash/pkgroot" -name 'splash.list.chroot' -o -name '*plymouth*' -o -name '*personal-os-splash*' -o -name 'initramfs' | head -n 3)"
check stage-nosplash-no-quiet-words 0 "$(grep -c 'splash\|quiet' "$T/nosplash/pkgroot/etc/default/grub.d/50-personal-os.cfg")"
check stage-nosplash-no-cursor-or-status-words 0 "$(grep -c 'vt\.global_cursor_default\|show_status' "$T/nosplash/pkgroot/etc/default/grub.d/50-personal-os.cfg")"
check stage-nosplash-keeps-login yes "$([ -s "$T/nosplash/config/package-lists/login.list.chroot" ] && echo yes || echo no)"
S=nologin; stage S=nologin WITH_LOGIN_SCREEN=0
check stage-nologin-exit 0 "$?"
check stage-nologin-leaves-out "" "$(find "$T/nologin/config" "$T/nologin/pkgroot" -name 'login.list.chroot' -o -name '*greet*' -o -name '*personal-os-login*' -o -name 'personal-os-login.conf' | head -n 3)"
check stage-nologin-keeps-quiet-text-login yes "$([ -s "$T/nologin/pkgroot/usr/lib/systemd/system/getty@tty1.service.d/zz-personal-os-quiet.conf" ] && echo yes || echo no)"
check stage-nologin-keeps-desktop-start yes "$([ -x "$T/nologin/pkgroot/usr/local/bin/personal-os-desktop" ] && echo yes || echo no)"
S=bad; stage S=bad WITH_SPLASH=yes
check stage-bad-switch-stops 1 "$?"
check_has stage-bad-switch-says "$(cat "$T/bad.log")" "switches take 0 or 1, not 'yes'"

# ---- 7. Settings: what it works out, without its window ---------------------------

mkdir -p "$T/sroot/usr/share/personal-os/modules" "$T/sroot/etc/personal-os/modules"
cp "$REPO"/desktop/modules/*.module "$T/sroot/usr/share/personal-os/modules/"
# The programs of this computer, but not the ones the layers look for: a computer that has Wine or
# QEMU would otherwise show a layer as installed before anything turned it on.
mkdir -p "$T/hostbin"
for _d in /usr/bin /bin; do
  for _f in "$_d"/*; do
    case ${_f##*/} in
      wine|wine64|wine32|waydroid|darling|qemu-system-x86_64|rustdesk|vlc|libreoffice) ;;
      *) [ -e "$T/hostbin/${_f##*/}" ] || ln -s "$_f" "$T/hostbin/${_f##*/}" ;;
    esac
  done
done
printf '#!/bin/sh\nPATH="%s/hostbin" PERSONAL_OS_ROOT="%s/sroot" exec sh "%s/personal-os-module" "$@"\n' "$T" "$T" "$BIN" > "$T/bin/the-module"
lookhome "$T/settings-home"
printf '#!/bin/sh\nexec env -i HOME="%s" PATH="%s/lookbin:/usr/bin:/bin" LANG=C.UTF-8 PERSONAL_OS_LOOK_ALLOW_ROOT=1 PERSONAL_OS_LOOK_TEMPLATES="%s/desktop/data/look" PERSONAL_OS_LOOK_THEMES="%s/desktop/data/themes" PERSONAL_OS_DEFAULT_WALLPAPER="%s/default.jpg" PERSONAL_OS_CMDLINE="%s/cmdline" "%s" "%s" "$@"\n' \
  "$T/settings-home" "$T" "$REPO" "$REPO" "$T" "$T" "$PY" "$L" > "$T/bin/the-look"
chmod +x "$T/bin/the-module" "$T/bin/the-look"
got=$(PERSONAL_OS_MODULE="$T/bin/the-module" PERSONAL_OS_LOOK="$T/bin/the-look" PERSONAL_OS_SHARE="$INC/usr/share/personal-os" \
  XDG_CONFIG_HOME="$T/no-config" python3 - "$BIN/personal-os-settings" <<'EOF'
import importlib.machinery, importlib.util, os, sys
sys.dont_write_bytecode = True
loader = importlib.machinery.SourceFileLoader("settings", sys.argv[1])
spec = importlib.util.spec_from_loader("settings", loader)
s = importlib.util.module_from_spec(spec)
loader.exec_module(s)
print("fields:", s.fields("a=1\nb=x=y\nnote=one\nnote=two\nplain line\n"))
print("sizes:", [s.size_words(v) for v in (350, "1900", 999, 1000, 0, None, "many")])
print("layers:", [(e["name"], e["state"], e["weight"]) for e in s.layers()])
windows = s.layer("exe")
print("windows:", windows["title"], windows["download_mb"], windows["verdict"], s.layer("nothing"))
print("light:", s.on_question(windows))
again = dict(windows, installed="yes")
print("again:", s.on_question(again)[1:])
live = dict(windows, live="yes")
print("live:", "live session" in s.on_question(live)[1], s.on_question(live)[2:])
heavy = {"title": "phone apps", "verdict": "tight+busy", "download_mb": "1200", "disk_mb": "3500", "installed": "no",
         "memory_words": ["phone apps take about 2.0 GB.", "The PC can become slow, or hang."]}
title, text, button, warning = s.on_question(heavy)
print("heavy:", title, "|", button, warning, "|", text.endswith("phone apps take about 2.0 GB. The PC can become slow, or hang."))
# the real phone-app layer says where it comes from, in place of the words about Debian
android = s.layer("apk")
question = s.on_question(dict(android, verdict="ok"))[1]
print("android:", android["helper"], "come from the Waydroid project" in question,
      "the system's package sources" in question, "about 1.0 GB" in question, "about 2.2 GB" in question)
print("after:", s.after_on_words(windows).startswith("Open an .exe or .msi"), "disc image" in s.after_on_words(s.layer("vpc")),
      s.after_on_words({}).startswith("Open a file of that kind"), s.after_on_words({"after_on": "  "}).startswith("Open a file"))
print("busy:", s.parse_arguments(["busy", "--text", "T", "--seconds", "30"])["seconds"], s.parse_arguments(["busy"]),
      "|", s.parse_arguments(["busy", "--text", "T", "--seconds", "soon"]))
print("refused:", s.on_question({"title": "phone apps", "verdict": "refuse", "memory_words": "They stay off."}))
print("terse:", s.split_terse(r"*:Home\: upstairs:82:WPA2"), s.split_terse(r"a\\b:c"))
found = s.wifi_networks(" :Cafe:64:WPA2 WPA3\n*:Home\\: up:51:WPA2\n :Home\\: up:82:WPA2\n :Open:47:\n ::90:WPA2\n :Weak:x:WPA3\nrubbish\n :Cafe:70:WPA2\n")
print("wifi:", [(e["ssid"], e["signal"], e["in_use"]) for e in found])
print("keys:", [s.key_management(v) for v in ("", "--", "WPA2", "WPA1 WPA2", "WPA3", "WPA2 WPA3", "WEP", "WPA2 802.1X", "OWE")])
print("bars:", [s.bars(v) for v in (0, 25, 26, 50, 51, 75, 76, 100)])
print("volume:", s.volume_of("Volume: 0.45"), s.volume_of("Volume: 1.00 [MUTED]"), s.volume_of("no such node"))
print("brightness:", s.brightness_state('{"present": true, "percent": 50, "devices": [{"name": "intel_backlight", "percent": 50}, {"name": "acpi_video0", "percent": 40}, {"name": "bad name;"}]}'),
      s.brightness_state('{"present": false, "percent": null, "devices": []}'), s.brightness_state('{"present": true, "percent": 150, "devices": [{"name": "x"}]}'),
      s.brightness_state('{"present": true, "percent": 5, "devices": []}'), s.brightness_state("not json"), s.brightness_state(""))
print("screen:", s.size_label("1920x1080"), "|", s.size_label("1280x800", True), "|", s.size_label("1366x768"), "|", s.size_label("1000x1000"), "|", s.size_label("big"), "|", repr(s.size_label(None)))
shown = s.screen_state('{"outputs": [{"name": "VGA-1", "title": "T", "enabled": true, "current": "1024x768", "chosen": "", "sizes": [{"size": "1024x768", "preferred": true}, {"size": "bad"}, {"size": "800x600"}]}, {"name": "OFF-1", "enabled": false, "sizes": []}, {"name": "bad name", "sizes": []}]}')
print("screens:", s.screen_state("not json"), s.screen_state("{}"), s.screen_state('{"outputs": []}'), [(o["name"], o["current"], [e["size"] for e in o["sizes"]], [e["preferred"] for e in o["sizes"]]) for o in shown])
print("arguments:", s.parse_arguments([])["page"], s.parse_arguments(["network"])["page"], s.parse_arguments(["nowhere"]),
      "|", s.parse_arguments(["apps", "--want", "exe", "--file", "/a b/x.exe"])["file"],
      "|", s.parse_arguments(["ask", "--text", "T", "--ok", "Go", "--warning"])["ok"], s.parse_arguments(["ask"]),
      "|", s.parse_arguments(["apps", "--sideways"]), "|", s.parse_arguments(["apps", "--want"]))
print("extra:", s.parse_arguments(["ask", "--text", "T", "--extra", "Never"])["extra"], s.parse_arguments(["ask", "--text", "T"])["extra"] == "",
      s.parse_arguments(["ask", "--text", "T", "--extra"]), s.EXTRA_RESPONSE)
pages = ('{"keys": [{"name": "a", "kind": "color", "value": "#fff", "group": "g1"}, {"name": "b", "kind": "int", "value": "3", "group": "g2"}, '
         '{"name": "c", "kind": "int", "value": "3", "group": "login"}], "groups": [{"id": "g1", "title": "One", "about": ""}, '
         '{"id": "g2", "title": "Two", "about": ""}, {"id": "login", "title": "Login", "about": ""}, {"id": "g3", "title": "Empty", "about": ""}]}')
state = s.look_state(pages)
print("look state:", s.look_state("not json"), s.look_state("[]"), s.look_state('{"keys": [1], "groups": []}'), state is not None)
print("look groups:", [(g["id"], [k["name"] for k in ks]) for g, ks in s.look_groups(state)], [g["id"] for g, ks in s.look_groups(state, leave_out=("g1",))])
state["login_screen"] = False
print("no login screen:", [g["id"] for g, ks in s.look_groups(state)])
everything = ["orb", "files", "web", "clock", "power"]
print("rail order:", s.rail_order(["web", "orb", "nonsense"], everything))
print("rail switched:", s.rail_switched(["orb", "clock"], everything, "web", True), s.rail_switched(["orb", "web", "clock"], everything, "web", False),
      s.rail_switched(["orb"], everything, "power", True), s.rail_switched([], everything, "files", True))
print("rail moved:", s.rail_moved(["a", "b", "c"], "b", -1), s.rail_moved(["a", "b", "c"], "a", -1), s.rail_moved(["a", "b", "c"], "c", 1), s.rail_moved(["a", "b", "c"], "x", 1))
print("colour:", s.rgba_hex(1, 0.5, 0), s.rgba_hex(-1, 2, 0.2))
print("spin:", s.spin_text(10.4, "int"), s.spin_text(0.97, "float"), s.spin_text(1.0, "float"), s.spin_text(0.5, "float"))
sheet = s.css_text()
print("style sheet:", "window#settings" in sheet, "@" in sheet.replace("@define-color", ""), "#6cc4ff" in sheet)
sheet_again = s.css_text(original=True)
print("original sheet:", sheet_again == "", "window#settings" in sheet_again)
print("icons:", s.icons_folder().endswith("shell"))
facts = dict(s.about_facts())
print("about:", sorted(facts) == sorted(set(facts)), "System" in facts, "Kernel" in facts, "Built on" in facts, "Memory" in facts)
rows = dict(s.about_rows())
print("about credit:", rows["System"].splitlines()[-1] == "Developed by FaisalTusher-info@faisaltusher.com", len(rows["System"].splitlines()), len(s.about_rows()) == len(facts))
EOF
)
check settings-logic "fields: {'a': '1', 'b': 'x=y', 'note': ['one', 'two']}
sizes: ['350 MB', '1.9 GB', '999 MB', '1.0 GB', '', '', '']
layers: [('exe', 'off', 'light'), ('apk', 'off', 'heavy'), ('films', 'off', 'light'), ('office', 'off', 'light'), ('apple', 'planned', 'light'), ('vpc', 'off', 'heavy'), ('rustdesk', 'off', 'light'), ('ipa', 'impossible', 'light')]
windows: PC programs (.exe) 490 ok {}
light: ('Turn PC programs (.exe) on?', \"This downloads about 490 MB and takes about 2.2 GB of disk space. Wine and its programs come from the system's package sources and are kept up to date with the rest of the system. One extra that the package sources do not have, the .NET runtime (85 MB of the download), comes from Wine's makers and must match a fixed fingerprint. A person's drive for these programs starts at about 1.4 GB; the first .NET program adds about 0.3 GB to it.\\n\\nEach person who uses them needs about 1.7 GB more, in a folder of their own.\", 'Turn on', False)
again: ('Their programs are still on the disk, so nothing has to be downloaded.', 'Turn on', False)
live: True ('Turn on', False)
heavy: Turn phone apps on? | Turn on anyway True | True
android: personal-os-add-phone-apps True False True True
after: True True True True
busy: 30 busy needs --text | --seconds needs a number
refused: ('phone apps stay off on this computer', 'They stay off.', None, True)
terse: ['*', 'Home: upstairs', '82', 'WPA2'] ['a\\\\b', 'c']
wifi: [('Home: up', 51, True), ('Cafe', 70, False), ('Open', 47, False), ('Weak', 0, False)]
keys: ['open', 'open', 'wpa-psk', 'wpa-psk', 'sae', 'wpa-psk', 'wep', 'other', 'other']
bars: [1, 1, 2, 2, 3, 3, 4, 4]
volume: (45, False) (100, True) (None, False)
brightness: (50, ['intel_backlight', 'acpi_video0']) None None None None None
screen: 1920 × 1080 (16:9) | 1280 × 800 (16:10), recommended | 1366 × 768 (16:9) | 1000 × 1000 | big | ''
screens: None None [] [('VGA-1', '1024x768', ['1024x768', '800x600'], [True, False])]
arguments: apps network there is no page called 'nowhere' | /a b/x.exe | Go ask needs --text | unknown option: --sideways | --want needs a value
extra: Never True --extra needs a value 4
look state: None None None True
look groups: [('g1', ['a']), ('g2', ['b']), ('login', ['c'])] ['g2', 'login']
no login screen: ['g1', 'g2']
rail order: [('web', True), ('orb', True), ('files', False), ('clock', False), ('power', False)]
rail switched: ['orb', 'web', 'clock'] ['orb', 'clock'] ['orb', 'power'] ['files']
rail moved: ['b', 'a', 'c'] ['a', 'b', 'c'] ['a', 'b', 'c'] ['a', 'b', 'c']
colour: #ff8000 #00ff33
spin: 10 0.97 1 0.5
style sheet: True False True
original sheet: False True
icons: True
about: True True False False True
about credit: True 2 True" "$got"
# what the Updates page works out from the status, the history and the clock
got=$(TZ=UTC PERSONAL_OS_SHARE="$INC/usr/share/personal-os" XDG_CONFIG_HOME="$T/no-config" python3 - "$BIN/personal-os-settings" <<'EOF'
import importlib.machinery, importlib.util, sys
sys.dont_write_bytecode = True
loader = importlib.machinery.SourceFileLoader("settings", sys.argv[1])
spec = importlib.util.spec_from_loader("settings", loader)
s = importlib.util.module_from_spec(spec)
loader.exec_module(s)
now = 1800010000
print("when:", [s.when_words(v, now) for v in (1800010000, 1800009950, 1800009900, 1800009000, 1800006400, 1800000000, 1799900000, 1799500000, 1798000000, 1800020000, "", "x", 0, None)])
print("history:", s.update_history("1800000000|installed|Personal OS 0.2.0 -> 0.2.1\n1800000500|failed|download of 0.2.2\njunk\n|x|y\n1800000900|setting|mode = auto\n1800001000|rolled back|Personal OS 0.2.1 -> 0.2.0\n1800001100|refused|an update would remove programs\n1800001200|odd|something\n", now))
print("history-limit:", len(s.update_history("\n".join("%d|installed|v%d" % (1800000000 + i, i) for i in range(20)), now)), s.update_history("", now))
f = s.fields
print("view-none:", s.update_view({})["known"], s.update_view({})["os_chip"], s.update_view({})["can_install"])
v = s.update_view(f("installed=0.2.0\ncandidate=0.2.1\nos_update=1\nbase_count=1\nsecurity_count=0\nremove_count=0\nok=1\nchecked=1800009000\ndownload_mb=12\nreboot=0\nkept=2\ncan_rollback=no\nmode=auto\nsecurity=no\n"), now)
print("view-ready:", v["os_line"], "|", v["os_chip"], "|", v["others_line"], "|", v["checked_line"], "|", v["install_line"], v["can_install"], v["restart"], v["problem"] == "", v["kept"], v["mode"], v["security"], v["can_rollback"], repr(v["rollback_line"]))
v = s.update_view(f("installed=0.2.1\ncandidate=0.2.1\nos_update=0\nbase_count=0\nok=1\nchecked=1799900000\nreboot=1\ncan_rollback=yes\nlast_from=0.2.0\nmode=sometimes\nsecurity=perhaps\n"), now)
print("view-current:", v["os_line"], "|", v["os_chip"], "|", v["others_line"], "|", v["checked_line"], "|", v["can_install"], v["restart"], v["mode"], v["security"], "|", v["rollback_line"])
v = s.update_view(f("installed=0.2.1\ncandidate=0.2.2\nos_update=0\nskipped=1\nbase_count=2\nsecurity_count=2\nremove_count=1\nok=0\nerror=Could not reach the update servers. Is the network on?\nchecked=1800000000\ndownload_mb=300\n"), now)
print("view-skipped:", v["os_line"], "|", v["os_chip"], "|", v["others_line"], "|", v["can_install"], v["removal"], "|", v["problem"], "|", v["install_line"] == "")
v = s.update_view(f("installed=0.2.1\ncandidate=0.2.1\nok=0\nbase_count=1\nsecurity_count=0\n"), now)
print("view-broken-numbers:", v["others_line"], v["problem"], v["checked_line"], v["can_rollback"], repr(v["rollback_line"]))
print("modes:", [m[0] for m in s.UPDATE_MODES], [p[0] for p in s.PAGES][-3:])
print("arguments:", s.parse_arguments(["updates"])["page"])
EOF
)
check settings-update-logic "when: ['just now', 'just now', '1 minute ago', '16 minutes ago', '1 hour ago', '2 hours ago', 'yesterday', '5 days ago', '23 December 2026', 'just now', '', '', '', '']
history: [('2 hours ago', 'something'), ('2 hours ago', 'Not installed: an update would remove programs'), ('2 hours ago', 'Put back: Personal OS 0.2.1 → 0.2.0'), ('2 hours ago', 'Changed: mode = auto'), ('2 hours ago', 'Did not work: download of 0.2.2'), ('2 hours ago', 'Installed: Personal OS 0.2.0 → 0.2.1')]
history-limit: 8 []
view-none: False ('Not looked at', 'chip-off') False
view-ready: Version 0.2.0. Version 0.2.1 is ready. | ('Ready to install', 'chip-ready') | 1 update for the programs of this computer. | 16 minutes ago. | About 12 MB to download. True False True 2 auto no False ''
view-current: Version 0.2.1. This is the newest version. | ('Up to date', 'chip') | No other updates are waiting. | Yesterday. | False True notify yes | Puts Personal OS 0.2.0 back. Version 0.2.1 is not offered again until a newer one comes.
view-skipped: Version 0.2.1. Version 0.2.2 was taken away on purpose, and is not offered again until a newer one comes. | ('Could not look', 'chip-off') | 2 updates for the programs of this computer, 2 of them security fixes. | False True | Could not reach the update servers. Is the network on? | True
view-broken-numbers: 1 update for the programs of this computer. The last look did not work. Not yet. False ''
modes: ['notify', 'auto', 'off'] ['updates', 'power', 'about']
arguments: updates" "$got"
# looking and installing go through the program that asks for no password, everything else through the update program
check settings-update-pkexec-fixed-program 1 "$(grep -c '\[PKEXEC, shutil.which(program) or program\] + command' "$BIN/personal-os-settings")"
check settings-update-program-by-word 1 "$(grep -c '^        program = UPDATE_NOW if command\[:1\] in (\["check"\], \["apply"\]) else UPDATE$' "$BIN/personal-os-settings")"
check settings-update-now-program-is-fixed 1 "$(grep -c '^UPDATE_NOW = os.environ.get("PERSONAL_OS_UPDATE_NOW_PROGRAM", "personal-os-update-now")$' "$BIN/personal-os-settings")"
check settings-update-pkexec-is-the-systems 1 "$(grep -c '^PKEXEC = os.environ.get("PERSONAL_OS_PKEXEC", "pkexec")$' "$BIN/personal-os-settings")"
S=$BIN/personal-os-settings
# a Wi-Fi password is written into a file for NetworkManager and nowhere else:
# never into a command line, where other programs could read it
check settings-password-not-on-a-command-line "" "$(grep -n 'password' "$S" | grep -E 'run\(|Popen|\+= *\[' | head -n 3)"
check settings-password-into-a-private-file 1 "$(grep -c 'secrets.write("802-11-wireless-security.%s:%s\\n" % (name, password))' "$S")"
check_has settings-password-file-is-removed "$(cat "$S")" '^                        os\.remove\(path\)$'
check_has settings-failed-network-not-kept "$(cat "$S")" 'run\(\["nmcli", "connection", "delete", "id", ssid\], timeout=20\)   # do not keep what did not work'
# what needs the administrator goes through the system's password window, with a fixed program
check settings-root-only-through-pkexec "" "$(grep -n -E '"sudo"|"su"|os\.setuid|os\.seteuid' "$S" | head -n 3)"
check settings-pkexec-uses 2 "$(grep -c '"pkexec", shutil.which(' "$S")"
out=$(python3 "$S" nowhere 2>&1); check settings-bad-page "2" "$?"
check_has settings-help "$(python3 "$S" --help)" '^Usage: personal-os-settings \[PAGE\] \[options\]$'
# the password window's wording and limits
POL=$REPO/desktop/data/org.personal-os.policy
check policy-wellformed ok "$(python3 -c '
import sys, xml.dom.minidom
doc = xml.dom.minidom.parse(sys.argv[1])
actions = doc.getElementsByTagName("action")
found = {}
for a in actions:
    path = a.getElementsByTagName("annotate")[0].firstChild.data
    defaults = {n.tagName: n.firstChild.data for d in a.getElementsByTagName("defaults") for n in d.childNodes if n.nodeType == 1}
    found[a.getAttribute("id")] = (path, defaults)
every = {"allow_any": "auth_admin", "allow_inactive": "auth_admin", "allow_active": "auth_admin"}
wanted = {"org.personal-os.module": "/usr/local/bin/personal-os-module", "org.personal-os.audit": "/usr/local/sbin/personal-os-audit",
          "org.personal-os.update": "/usr/local/bin/personal-os-update", "org.personal-os.look": "/usr/local/bin/personal-os-look",
          "org.personal-os.update-now": "/usr/local/bin/personal-os-update-now",
          "org.personal-os.browser-install": "/usr/local/bin/personal-os-browser-install",
          "org.personal-os.usb-write": "/usr/local/bin/personal-os-usb-write"}
now = dict(every, allow_active="yes")                 # the one thing that needs no password: a person at this computer
ok = {k: v[0] for k, v in found.items()} == wanted and all(v[1] == (now if k == "org.personal-os.update-now" else every) for k, v in found.items())
print("ok" if ok else found)' "$POL" 2>&1)"
D=$REPO/desktop/data/personal-os-settings.desktop
check_has settings-entry-exec "$(cat "$D")" '^Exec=personal-os-settings$'
check_has settings-entry-icon "$(cat "$D")" '^Icon=personal-os-settings$'
check settings-entry-icon-exists yes "$([ -s "$INC/usr/share/icons/hicolor/64x64/apps/personal-os-settings.png" ] && echo yes || echo no)"
missing=
for i in apps net-wifi vol look wallpaper clock about lock-small settings updates update update-restart; do [ -s "$INC/usr/share/personal-os/shell/$i.png" ] || missing="$missing $i"; done
check settings-page-icons "" "$missing"
# the rail and the desktop menu lead to it
RAIL=$T/made/.config/waybar/config
check_has rail-settings-button "$(cat "$RAIL")" '^    "on-click": "personal-os-run personal-os-settings",?$'
check_has rail-network-opens-settings "$(cat "$RAIL")" '^    "on-click": "personal-os-run personal-os-settings network",?$'
check rail-no-text-tool-left 0 "$(grep -c 'nmtui' "$RAIL" "$INC/etc/skel/.config/labwc/menu.xml" | awk -F: '{n += $2} END {print n}')"
# the wallpaper: a page of its own, reached from the desktop's menu and from the list of programs
check_has menu-change-wallpaper "$(tr -d '\n' < "$INC/etc/skel/.config/labwc/menu.xml")" '<item label="Change wallpaper"> *<action name="Execute"><command>personal-os-run personal-os-settings wallpaper</command>'
check menu-wallpaper-page-exists wallpaper "$(python3 -c 'import importlib.machinery, importlib.util, sys
sys.dont_write_bytecode = True
loader = importlib.machinery.SourceFileLoader("settings", sys.argv[1])
spec = importlib.util.spec_from_loader("settings", loader)
m = importlib.util.module_from_spec(spec)
loader.exec_module(m)
print(m.parse_arguments(["wallpaper"])["page"])' "$BIN/personal-os-settings" 2>&1)"
WALLENTRY=$REPO/desktop/data/personal-os-wallpaper.desktop
check_has wallpaper-entry-exec "$(cat "$WALLENTRY")" '^Exec=personal-os-settings wallpaper$'
check_has wallpaper-entry-name "$(cat "$WALLENTRY")" '^Name=Wallpaper$'
check_has wallpaper-entry-icon "$(cat "$WALLENTRY")" '^Icon=personal-os-settings$'
check wallpaper-entry-is-copied 1 "$(grep -c 'personal-os-wallpaper.desktop' "$REPO/image/build.sh")"
USBENTRY=$REPO/desktop/data/personal-os-usb.desktop
check_has usb-entry-exec "$(cat "$USBENTRY")" '^Exec=personal-os-usb %f$'
check_has usb-entry-name "$(cat "$USBENTRY")" '^Name=Make a USB stick$'
check_has usb-entry-opens-disc-images "$(cat "$USBENTRY")" '^MimeType=.*application/x-iso9660-image;'
check usb-entry-is-copied 1 "$(grep -c 'personal-os-usb.desktop' "$REPO/image/build.sh")"
check_has usb-entry-icon-is-ours "$(cat "$USBENTRY")" '^Icon=personal-os-usb$'
for size in 48 64 128; do
  check "usb-entry-icon-$size-exists" yes "$([ -s "$INC/usr/share/icons/hicolor/${size}x${size}/apps/personal-os-usb.png" ] && echo yes || echo no)"
done
check usb-entry-names-no-other-system 0 "$(grep -Ec '(^|[^A-Za-z0-9_])(Debian|Ubuntu|Linux|GNU|Windows|Android|macOS|iOS|Fedora|Chrome OS)([^A-Za-z0-9_]|$)' "$USBENTRY")"
check usb-hook-checks-the-programs yes "$(grep -q 'personal-os-usb personal-os-usb-write' "$REPO/image/config/hooks/live/5700-personal-os-desktop.hook.chroot" &&
  grep -q 'personal-os-usb.desktop' "$REPO/image/config/hooks/live/5700-personal-os-desktop.hook.chroot" && echo yes || echo no)"
# "Power off" in the Start menu: an entry of its list that opens the short list of lock, log out, restart and shut down (the list
# is personal-os-power; nothing is shut down by the entry itself, so that a slip of the pointer or the Enter key cannot end the work)
POWERENTRY=$REPO/desktop/data/personal-os-power.desktop
POWERHOOK=$REPO/image/config/hooks/live/5700-personal-os-desktop.hook.chroot
check_has power-entry-exec "$(cat "$POWERENTRY")" '^Exec=personal-os-power$'
check_has power-entry-name-is-plain "$(cat "$POWERENTRY")" '^Name=Power off$'
check power-entry-name-has-nothing-in-front 0 "$(grep -Ec '^Name\[?[^=]*=[[:space:]\\]' "$POWERENTRY")"
check_has power-entry-says-what-is-in-it "$(cat "$POWERENTRY")" '^GenericName=Shut down, restart, log out, lock$'
check_has power-entry-icon-is-ours "$(cat "$POWERENTRY")" '^Icon=personal-os-power$'
check_has power-entry-is-no-terminal-program "$(cat "$POWERENTRY")" '^Terminal=false$'
check_has power-entry-can-be-found-by-shut-down-and-restart "$(cat "$POWERENTRY")" '^Keywords=.*shutdown;.*restart;'
check power-entry-is-shown 0 "$(grep -Ec '^(NoDisplay|Hidden|OnlyShowIn|NotShowIn)=' "$POWERENTRY")"
check power-entry-does-nothing-by-itself 0 "$(grep -Ec '^Exec=.*(shutdown|poweroff|reboot|restart|logout|lock|systemctl)' "$POWERENTRY")"
check power-entry-is-copied 1 "$(grep -c 'personal-os-power.desktop' "$REPO/image/build.sh")"
for size in 48 64 128; do
  check "power-entry-icon-$size-exists" yes "$([ -s "$INC/usr/share/icons/hicolor/${size}x${size}/apps/personal-os-power.png" ] && echo yes || echo no)"
done
check power-entry-icon-is-drawn-by-the-art-script 1 "$(grep -c '"personal-os-power": tile(' "$REPO/image/art/make-art.py")"
check power-entry-names-no-other-system 0 "$(grep -Ec '(^|[^A-Za-z0-9_])(Debian|Ubuntu|Linux|GNU|Windows|Android|macOS|iOS|Fedora|Chrome OS)([^A-Za-z0-9_]|$)' "$POWERENTRY")"
check power-hook-checks-the-entry-and-the-program yes "$(grep -q 'personal-os-power.desktop' "$POWERHOOK" &&
  grep -q '^\[ -x /usr/local/bin/personal-os-power \]' "$POWERHOOK" && echo yes || echo no)"
check power-program-is-executable yes "$([ -x "$INC/usr/local/bin/personal-os-power" ] && echo yes || echo no)"
# the Start menu of the PC programs that were installed in the .exe drive (personal-os-pc-menu; its checks of what it does are in
# launcher/tests/pc-menu-test.py): the program, the picture its entries show, the image's own check of both
PCMENU=$REPO/launcher/bin/personal-os-pc-menu
check pc-menu-program-is-executable yes "$([ -x "$PCMENU" ] && echo yes || echo no)"
check pc-menu-program-is-copied-with-the-launcher-programs 1 "$(grep -c 'cp "\$REPO"/launcher/bin/\* ' "$REPO/image/build.sh")"
check_has pc-menu-entry-icon-is-ours "$(cat "$PCMENU")" '"Icon=personal-os-pc-program"'
for size in 48 64 128; do
  check "pc-menu-icon-$size-exists" yes "$([ -s "$INC/usr/share/icons/hicolor/${size}x${size}/apps/personal-os-pc-program.png" ] && echo yes || echo no)"
done
check pc-menu-names-no-other-system 0 "$(grep -Ec '(^|[^A-Za-z0-9_])(Debian|Ubuntu|Linux|GNU|Windows|Android|macOS|iOS|Fedora|Chrome OS)([^A-Za-z0-9_]|$)' "$PCMENU")"
check pc-menu-hook-checks-the-program yes "$(grep -q 'personal-os-pc-menu' "$REPO/image/config/hooks/live/5700-personal-os-desktop.hook.chroot" &&
  grep -q 'personal-os-pc-program.png' "$REPO/image/config/hooks/live/5700-personal-os-desktop.hook.chroot" && echo yes || echo no)"
check pc-menu-start-of-a-session-asks-for-it 1 "$(grep -c 'quiet(\["personal-os-pc-menu", "update"\], wait=False)' "$BIN/personal-os-look")"
check pc-warm-start-of-a-session-asks-for-it 1 "$(grep -c 'quiet(\["personal-os-pc-warm", "warm", "--later"\], wait=False)' "$BIN/personal-os-look")"
check pc-warm-hook-checks-the-program yes "$(grep -q 'personal-os-rail-poke personal-os-pc-warm personal-os-pc-drive' "$INC/../hooks/live/5700-personal-os-desktop.hook.chroot" && grep -q 'personal-os-pc-warm --help' "$INC/../hooks/live/5700-personal-os-desktop.hook.chroot" && echo yes || echo no)"
# what keeps the .exe drive busy, and stopping it (personal-os-pc-drive; its checks of what it does are in launcher/tests/pc-drive-test.py):
# the program, that it is copied with the others and that the image's own check runs it
PCDRIVE=$REPO/launcher/bin/personal-os-pc-drive
check pc-drive-program-is-executable yes "$([ -x "$PCDRIVE" ] && echo yes || echo no)"
check pc-drive-names-no-other-system 0 "$(grep -Ec '(^|[^A-Za-z0-9_])(Debian|Ubuntu|Linux|GNU|Windows|Android|macOS|iOS|Fedora|Chrome OS)([^A-Za-z0-9_]|$)' "$PCDRIVE")"
check pc-drive-hook-checks-the-program yes "$(grep -q 'personal-os-rail-poke personal-os-pc-drive' "$REPO/image/config/hooks/live/5700-personal-os-desktop.hook.chroot" &&
  grep -q 'personal-os-pc-drive --help' "$REPO/image/config/hooks/live/5700-personal-os-desktop.hook.chroot" && echo yes || echo no)"
check pc-drive-open-app-asks-it-to-stop 1 "$(grep -c 'personal-os-pc-drive stop' "$REPO/launcher/bin/open-app")"
# starting the next PC program next to the one that runs (personal-os-pc-serve inside the sandbox, `personal-os-pc-drive join` outside;
# their checks of what they do are in launcher/tests/pc-serve-test.py and pc-join-test.py)
PCSERVE=$REPO/launcher/bin/personal-os-pc-serve
check pc-serve-program-is-executable yes "$([ -x "$PCSERVE" ] && echo yes || echo no)"
check pc-serve-names-no-other-system 0 "$(grep -Ec '(^|[^A-Za-z0-9_])(Debian|Ubuntu|Linux|GNU|Windows|Android|macOS|iOS|Fedora|Chrome OS)([^A-Za-z0-9_]|$)' "$PCSERVE")"
check pc-serve-hook-checks-the-program yes "$(grep -q 'personal-os-pc-drive personal-os-pc-serve personal-os-pc-check; do' "$REPO/image/config/hooks/live/5700-personal-os-desktop.hook.chroot" &&
  grep -q 'personal-os-pc-serve --help' "$REPO/image/config/hooks/live/5700-personal-os-desktop.hook.chroot" && echo yes || echo no)"
check pc-serve-open-app-joins 2 "$(grep -c '^    personal-os-pc-drive join --status' "$REPO/launcher/bin/open-app")"
check pc-serve-sandbox-starts-it 1 "$(grep -c 'personal-os-pc-serve}' "$REPO/launcher/bin/personal-os-sandbox")"
# the check that says why a PC program does not start (personal-os-pc-check; its checks of what it does are in launcher/tests/pc-check-test.py)
PCCHECK=$REPO/launcher/bin/personal-os-pc-check
check pc-check-program-is-executable yes "$([ -x "$PCCHECK" ] && echo yes || echo no)"
check pc-check-names-no-other-system 0 "$(grep -Ec '(^|[^A-Za-z0-9_])(Debian|Ubuntu|Linux|GNU|Windows|Android|macOS|iOS|Fedora|Chrome OS)([^A-Za-z0-9_]|$)' "$PCCHECK")"
check pc-check-hook-checks-the-program yes "$(grep -q 'personal-os-pc-serve personal-os-pc-check; do' "$REPO/image/config/hooks/live/5700-personal-os-desktop.hook.chroot" &&
  grep -q 'personal-os-pc-check --help' "$REPO/image/config/hooks/live/5700-personal-os-desktop.hook.chroot" && echo yes || echo no)"
check pc-check-settings-asks-it 1 "$(grep -c '^PC_CHECK = os.environ.get("PERSONAL_OS_PC_CHECK", "personal-os-pc-check")' "$BIN/personal-os-settings")"
check wallpapers-are-copied 1 "$(grep -c 'desktop/data/wallpapers/\*.jpg' "$REPO/image/build.sh")"
check_has wallpapers-are-checked-by-the-image-hook "$(cat "$REPO/image/config/hooks/live/5700-personal-os-desktop.hook.chroot")" '^done < /usr/share/personal-os/wallpapers/index\.txt$'
# the ready-made wallpapers: every picture the list names is there and is a picture, and no picture is left out of the list
WP=$REPO/desktop/data/wallpapers
check wallpaper-list-and-folder-agree "" "$(
  { grep -v '^#' "$WP/index.txt" | cut -d'|' -f1; } | sort > "$T/wp-listed"
  for f in "$WP"/*; do [ "${f##*/}" = index.txt ] || printf '%s\n' "${f##*/}"; done | sort > "$T/wp-files"
  diff "$T/wp-listed" "$T/wp-files" 2>&1 | head -n 5)"
check wallpaper-list-has-three-fields "" "$(grep -v '^#' "$WP/index.txt" | grep -v -E '^[A-Za-z0-9_-]+\.jpg\|[^|]+\|[^|]+$' | head -n 3)"
check wallpapers-are-jpeg-files "" "$(for f in "$WP"/*.jpg; do [ "$(head -c 3 "$f" | od -An -tx1 | tr -d ' ')" = ffd8ff ] || echo "$f"; done)"
check wallpapers-are-twelve-with-the-original 12 "$(( $(find "$WP" -name '*.jpg' | wc -l) + 1 ))"
check_has menu-settings "$(cat "$INC/etc/skel/.config/labwc/menu.xml")" '<command>personal-os-run personal-os-settings</command>'

# ---- 7b. Settings: the Virtual PCs page, in a real window on a virtual screen -----------------------
# Needs the window toolkit for Python (GTK 3) and Xvfb (a screen that is only in memory); without them
# this part is skipped. The program that makes the virtual PCs is a made-up one that writes down how it
# was asked.
GUIPY=
for _py in python3 /usr/bin/python3 /usr/bin/python3.13 /usr/bin/python3.12 /usr/bin/python3.11; do
  if command -v "$_py" >/dev/null 2>&1 && "$_py" -c 'import gi; gi.require_version("Gtk", "3.0"); from gi.repository import Gtk' >/dev/null 2>&1; then
    GUIPY=$_py
    break
  fi
done
if [ -n "$GUIPY" ] && command -v xvfb-run >/dev/null 2>&1; then
  G=$T/gui
  mkdir -p "$G/root/usr/share/personal-os/modules" "$G/root/etc/personal-os/modules" "$G/root/var/lib/personal-os/modules" "$G/bin" "$G/hostbin" "$G/cfg"
  cp "$REPO"/desktop/modules/*.module "$G/root/usr/share/personal-os/modules/"
  for _d in /usr/bin /bin; do
    for _f in "$_d"/*; do
      case ${_f##*/} in
        wine|wine64|wine32|waydroid|darling|qemu-system-x86_64|rustdesk|vlc|libreoffice) ;;
        *) [ -e "$G/hostbin/${_f##*/}" ] || ln -s "$_f" "$G/hostbin/${_f##*/}" ;;
      esac
    done
  done
  # QEMU is "there", so the layer shows as on
  printf '#!/bin/sh\nexit 0\n' > "$G/hostbin/qemu-system-x86_64"
  chmod +x "$G/hostbin/qemu-system-x86_64"
  printf '#!/bin/sh\nPATH="%s/hostbin" PERSONAL_OS_ROOT="%s/root" exec sh "%s/personal-os-module" "$@"\n' "$G" "$G" "$BIN" > "$G/bin/the-module"
  cp "$T/bin/the-look" "$G/bin/the-look"       # the real look tool, in a home folder of its own
  cat > "$G/bin/personal-os-vm" <<'MADEUP'
#!/bin/sh
echo "$*" >> "$VM_GUI_LOG"
case $1 in
  list)
    if [ -e "$VM_GUI_LOG.nolist" ]; then echo "personal-os-vm: made-up failure: no list" >&2; exit 3; fi
    printf 'win|running|4096|2|23140|/home/user/Downloads/Win11.iso\ntest|stopped|2048|2|812|\nUbuntu-24.04|stopped|8192|4|9000|\nrubbish line\n' ;;
  *)
    if [ -e "$VM_GUI_LOG.fail" ]; then echo "personal-os-vm: made-up failure: $1 did not work" >&2; exit 5; fi ;;
esac
exit 0
MADEUP
  # the program of the Power page: it only writes down the word it was given
  cat > "$G/bin/personal-os-power" <<'MADEUP'
#!/bin/sh
echo "$*" >> "${0%/*}/../power.log"
exit 0
MADEUP
  chmod +x "$G/bin/the-module" "$G/bin/the-look" "$G/bin/personal-os-vm" "$G/bin/personal-os-power"
  gui=$(PERSONAL_OS_MODULE="$G/bin/the-module" PERSONAL_OS_LOOK="$G/bin/the-look" PERSONAL_OS_VM="$G/bin/personal-os-vm" \
    PERSONAL_OS_SHARE="$INC/usr/share/personal-os" XDG_CONFIG_HOME="$G/cfg" \
    timeout 180 xvfb-run -a -s "-screen 0 1280x800x24" "$GUIPY" "$HERE/settings-gui-test.py" "$BIN/personal-os-settings" "$G" 2>&1)
  PASS=$((PASS + $(printf '%s\n' "$gui" | grep -c '^ok ')))
  gui_bad=$(printf '%s\n' "$gui" | grep -v '^ok ' | head -n 30)
  if [ -n "$gui_bad" ]; then
    FAIL=$((FAIL + 1))
    printf 'FAIL settings-gui-virtual-pcs\n%s\n' "$gui_bad"
  fi
  check settings-gui-ran-all-its-checks yes "$([ "$(printf '%s\n' "$gui" | grep -c '^ok ')" -ge 30 ] && echo yes || echo no)"

  # ---- 7a2. Notepad: reading and writing text files, taking back and doing again, finding, and its window on a virtual
  # screen with made-up answers in place of the person's ----
  mkdir -p "$G/notepad-work"
  notepad=$(timeout 180 xvfb-run -a -s "-screen 0 1280x800x24" "$GUIPY" "$HERE/notepad-test.py" "$BIN/personal-os-notepad" "$G/notepad-work" 2>&1)
  PASS=$((PASS + $(printf '%s\n' "$notepad" | grep -c '^ok ')))
  notepad_bad=$(printf '%s\n' "$notepad" | grep -v '^ok ' | head -n 30)
  if [ -n "$notepad_bad" ]; then
    FAIL=$((FAIL + 1))
    printf 'FAIL notepad-window\n%s\n' "$notepad_bad"
  fi
  check notepad-ran-all-its-checks yes "$([ "$(printf '%s\n' "$notepad" | grep -c '^ok ')" -ge 220 ] && echo yes || echo no)"

  # ---- 7b. Settings: the Installed apps page; a made-up list of PC programs, a made-up uninstaller and a made-up .exe drive ----
  mkdir -p "$G/inst/bin"
  cat > "$G/inst/bin/personal-os-pc-menu" <<'MADEUP'
#!/bin/sh
if [ "$1" = installed ]; then
  if [ -e "$INSTALLED_GUI_LIST.fail" ]; then echo "personal-os-pc-menu: made-up failure: no list" >&2; exit 4; fi
  cat "$INSTALLED_GUI_LIST"
  exit 0
fi
exit 2
MADEUP
  cat > "$G/inst/bin/open-app" <<'MADEUP'
#!/bin/sh
echo "$*" >> "$INSTALLED_GUI_LOG"
removing=no
for last; do [ "$last" = --remove-exe-program ] && removing=yes; done
if [ "$removing" = yes ]; then
  # taking a program away without its uninstaller: it fails only when the test asks for that, and says what it took
  if [ -e "$INSTALLED_GUI_LOG.removefail" ]; then echo "personal-os-pc-menu: made-up failure: the folder could not be taken away" >&2; exit 5; fi
elif [ -e "$INSTALLED_GUI_LOG.fail" ]; then echo "open-app: made-up failure: the uninstaller did not work" >&2; exit 5; fi
for last; do :; done
if [ ! -e "$INSTALLED_GUI_LOG.keep" ]; then
  grep -v "^$last|" "$INSTALLED_GUI_LIST" > "$INSTALLED_GUI_LIST.new"
  mv "$INSTALLED_GUI_LIST.new" "$INSTALLED_GUI_LIST"
fi
if [ "$removing" = yes ]; then
  printf 'Some program was taken away.\nIts folder is gone (3 files).\nIts entry is gone from the list of installed programs.\n'
fi
exit 0
MADEUP
  cat > "$G/inst/bin/personal-os-pc-drive" <<'MADEUP'
#!/bin/sh
if [ "$1" = status ]; then
  if [ -e "$INSTALLED_GUI_LOG.drive" ]; then cat "$INSTALLED_GUI_LOG.drive"; else echo free; fi
fi
exit 0
MADEUP
  # the check of PC programs: it says what is in the file calls.log.check (the test writes it), after a moment when asked to
  cat > "$G/inst/bin/personal-os-pc-check" <<'MADEUP'
#!/bin/sh
echo "check $*" >> "$INSTALLED_GUI_LOG"
if [ -e "$INSTALLED_GUI_LOG.checkfail" ]; then echo "personal-os-pc-check: made-up failure" >&2; exit 4; fi
if [ -e "$INSTALLED_GUI_LOG.checkslow" ]; then sleep 2; fi
cat "$INSTALLED_GUI_LOG.check"
exit 0
MADEUP
  chmod +x "$G/inst/bin/personal-os-pc-menu" "$G/inst/bin/open-app" "$G/inst/bin/personal-os-pc-drive" "$G/inst/bin/personal-os-pc-check"
  gui=$(PERSONAL_OS_MODULE="$G/bin/the-module" PERSONAL_OS_LOOK="$G/bin/the-look" \
    PERSONAL_OS_PC_MENU="$G/inst/bin/personal-os-pc-menu" PERSONAL_OS_OPEN_APP="$G/inst/bin/open-app" \
    PERSONAL_OS_PC_DRIVE_PROGRAM="$G/inst/bin/personal-os-pc-drive" PERSONAL_OS_PC_CHECK="$G/inst/bin/personal-os-pc-check" \
    INSTALLED_GUI_LOG="$G/inst/calls.log" INSTALLED_GUI_LIST="$G/inst/list.txt" \
    PERSONAL_OS_SHARE="$INC/usr/share/personal-os" XDG_CONFIG_HOME="$G/cfg" \
    timeout 180 xvfb-run -a -s "-screen 0 1280x800x24" "$GUIPY" "$HERE/installed-gui-test.py" "$BIN/personal-os-settings" "$G/inst" 2>&1)
  PASS=$((PASS + $(printf '%s\n' "$gui" | grep -c '^ok ')))
  gui_bad=$(printf '%s\n' "$gui" | grep -v '^ok ' | head -n 30)
  if [ -n "$gui_bad" ]; then
    FAIL=$((FAIL + 1))
    printf 'FAIL settings-gui-installed-apps\n%s\n' "$gui_bad"
  fi
  check settings-gui-installed-ran-all-its-checks yes "$([ "$(printf '%s\n' "$gui" | grep -c '^ok ')" -ge 165 ] && echo yes || echo no)"

  # ---- 7c. Settings: the Updates page; a made-up personal-os-update and a made-up password window ----
  mkdir -p "$G/upd"
  cat > "$G/bin/the-update" <<'MADEUP'
#!/bin/sh
echo "$*" >> "$UPDATE_GUI_LOG"
if [ -e "$UPDATE_GUI_LOG.slow" ]; then echo "Looking..."; sleep 2; fi
if [ -e "$UPDATE_GUI_LOG.fail" ]; then echo "personal-os-update: made-up failure: $1 did not work" >&2; exit 1; fi
echo "Done."
exit 0
MADEUP
  # what Update now runs (personal-os-update-now): it only looks for updates and installs them, so it writes down
  # that it was the one that was asked, and what for
  cat > "$G/bin/the-update-now" <<'MADEUP'
#!/bin/sh
echo "now $*" >> "$UPDATE_GUI_LOG"
if [ -e "$UPDATE_GUI_LOG.slow" ]; then echo "Looking..."; sleep 2; fi
if [ -e "$UPDATE_GUI_LOG.fail" ]; then echo "personal-os-update-now: made-up failure: $1 did not work" >&2; exit 1; fi
echo "Done."
exit 0
MADEUP
  cat > "$G/bin/the-pkexec" <<'MADEUP'
#!/bin/sh
if [ -e "$UPDATE_GUI_LOG.dismissed" ]; then
  echo "Error executing command as another user: Not authorized" >&2
  echo "This incident has been reported." >&2
  exit 126
fi
exec "$@"
MADEUP
  cat > "$G/bin/the-restart" <<'MADEUP'
#!/bin/sh
echo restart >> "$UPDATE_GUI_LOG"
MADEUP
  chmod +x "$G/bin/the-update" "$G/bin/the-update-now" "$G/bin/the-pkexec" "$G/bin/the-restart"
  gui=$(PERSONAL_OS_MODULE="$G/bin/the-module" PERSONAL_OS_LOOK="$G/bin/the-look" PERSONAL_OS_VM="$G/bin/personal-os-vm" \
    PERSONAL_OS_UPDATE="$G/bin/the-update" PERSONAL_OS_UPDATE_NOW_PROGRAM="$G/bin/the-update-now" \
    PERSONAL_OS_PKEXEC="$G/bin/the-pkexec" PERSONAL_OS_RESTART="$G/bin/the-restart" \
    PERSONAL_OS_UPDATE_STATE="$G/upd/state" UPDATE_GUI_LOG="$G/upd/update.log" \
    PERSONAL_OS_SHARE="$INC/usr/share/personal-os" XDG_CONFIG_HOME="$G/cfg" \
    timeout 180 xvfb-run -a -s "-screen 0 1280x800x24" "$GUIPY" "$HERE/updates-gui-test.py" "$BIN/personal-os-settings" "$G/upd" 2>&1)
  PASS=$((PASS + $(printf '%s\n' "$gui" | grep -c '^ok ')))
  gui_bad=$(printf '%s\n' "$gui" | grep -v '^ok ' | head -n 30)
  if [ -n "$gui_bad" ]; then
    FAIL=$((FAIL + 1))
    printf 'FAIL settings-gui-updates\n%s\n' "$gui_bad"
  fi
  check settings-gui-updates-ran-all-its-checks yes "$([ "$(printf '%s\n' "$gui" | grep -c '^ok ')" -ge 60 ] && echo yes || echo no)"

  # ---- 7d. Settings: the Look page, with the real look tool working in a home folder of its own ----
  mkdir -p "$G/look"
  lookhome "$G/look/home"
  lookrun "$G/look/home" apply >"$G/look/apply.log" 2>&1
  printf '#!/bin/sh\nexec env -i HOME="%s" PATH="%s/lookbin:/usr/bin:/bin" LANG=C.UTF-8 PERSONAL_OS_LOOK_ALLOW_ROOT=1 PERSONAL_OS_LOOK_TEMPLATES="%s/desktop/data/look" PERSONAL_OS_LOOK_THEMES="%s/desktop/data/themes" PERSONAL_OS_DEFAULT_WALLPAPER="%s/default.jpg" PERSONAL_OS_CMDLINE="%s/cmdline" "%s" "%s" "$@"\n' \
    "$G/look/home" "$T" "$REPO" "$REPO" "$T" "$T" "$PY" "$L" > "$G/bin/the-look-page"
  printf '#!/bin/sh\necho "$*" >> "%s/look/pkexec.log"\nexit 0\n' "$G" > "$G/bin/the-pkexec-look"
  chmod +x "$G/bin/the-look-page" "$G/bin/the-pkexec-look"
  gui=$(PERSONAL_OS_LOOK="$G/bin/the-look-page" PERSONAL_OS_PKEXEC="$G/bin/the-pkexec-look" PERSONAL_OS_SHARE="$INC/usr/share/personal-os" \
    XDG_CONFIG_HOME="$G/cfg" timeout 240 xvfb-run -a -s "-screen 0 1280x1000x24" "$GUIPY" "$HERE/look-gui-test.py" "$BIN/personal-os-settings" "$G/look" 2>&1)
  PASS=$((PASS + $(printf '%s\n' "$gui" | grep -c '^ok ')))
  gui_bad=$(printf '%s\n' "$gui" | grep -v '^ok ' | head -n 30)
  if [ -n "$gui_bad" ]; then
    FAIL=$((FAIL + 1))
    printf 'FAIL settings-gui-look\n%s\n' "$gui_bad"
  fi
  check settings-gui-look-ran-all-its-checks yes "$([ "$(printf '%s\n' "$gui" | grep -c '^ok ')" -ge 60 ] && echo yes || echo no)"

  # ---- 7e. Settings: one window at a time (a second start asks the open one for a page, and ends) ----
  mkdir -p "$G/single"
  gui=$(PERSONAL_OS_MODULE="$G/bin/the-module" PERSONAL_OS_LOOK="$G/bin/the-look" PERSONAL_OS_VM="$G/bin/personal-os-vm" \
    PERSONAL_OS_UPDATE="$G/bin/the-update" PERSONAL_OS_PKEXEC="$G/bin/the-pkexec" PERSONAL_OS_UPDATE_STATE="$G/upd/state" \
    UPDATE_GUI_LOG="$G/upd/update.log" VM_GUI_LOG="$G/vm.log" \
    PERSONAL_OS_SHARE="$INC/usr/share/personal-os" XDG_CONFIG_HOME="$G/cfg" \
    timeout 180 xvfb-run -a -s "-screen 0 1280x800x24" "$GUIPY" "$HERE/single-gui-test.py" "$BIN/personal-os-settings" "$G/single" 2>&1)
  PASS=$((PASS + $(printf '%s\n' "$gui" | grep -c '^ok ')))
  gui_bad=$(printf '%s\n' "$gui" | grep -v '^ok ' | head -n 30)
  if [ -n "$gui_bad" ]; then
    FAIL=$((FAIL + 1))
    printf 'FAIL settings-gui-single-window\n%s\n' "$gui_bad"
  fi
  check settings-gui-single-window-ran-all-its-checks yes "$([ "$(printf '%s\n' "$gui" | grep -c '^ok ')" -ge 30 ] && echo yes || echo no)"

  # ---- 7f. Settings: the Screen size card of the Sound and screen page (a made-up personal-os-screen) ----
  mkdir -p "$G/screen"
  gui=$(PERSONAL_OS_MODULE="$G/bin/the-module" PERSONAL_OS_LOOK="$G/bin/the-look" \
    PERSONAL_OS_SHARE="$INC/usr/share/personal-os" XDG_CONFIG_HOME="$G/cfg" \
    timeout 240 xvfb-run -a -s "-screen 0 1280x800x24" "$GUIPY" "$HERE/screen-gui-test.py" "$BIN/personal-os-settings" "$G/screen" 2>&1)
  PASS=$((PASS + $(printf '%s\n' "$gui" | grep -c '^ok ')))
  gui_bad=$(printf '%s\n' "$gui" | grep -v '^ok ' | head -n 30)
  if [ -n "$gui_bad" ]; then
    FAIL=$((FAIL + 1))
    printf 'FAIL settings-gui-screen-size\n%s\n' "$gui_bad"
  fi
  check settings-gui-screen-size-ran-all-its-checks yes "$([ "$(printf '%s\n' "$gui" | grep -c '^ok ')" -ge 55 ] && echo yes || echo no)"

  # ---- 7g. Settings: the Wallpaper page, with the real look tool working in a home folder of its own ----
  mkdir -p "$G/wallpaper"
  lookhome "$G/wallpaper/home"
  cp "$INC/usr/share/personal-os/wallpaper.jpg" "$G/wallpaper/default.jpg"          # a real picture: the page shows it
  printf '#!/bin/sh\nexec env -i HOME="%s" PATH="%s/lookbin:/usr/bin:/bin" LANG=C.UTF-8 PERSONAL_OS_LOOK_ALLOW_ROOT=1 PERSONAL_OS_LOOK_TEMPLATES="%s/desktop/data/look" PERSONAL_OS_LOOK_THEMES="%s/desktop/data/themes" PERSONAL_OS_DEFAULT_WALLPAPER="%s/default.jpg" PERSONAL_OS_CMDLINE="%s/cmdline" "%s" "%s" "$@"\n' \
    "$G/wallpaper/home" "$T" "$REPO" "$REPO" "$G/wallpaper" "$T" "$PY" "$L" > "$G/bin/the-look-wallpaper"
  chmod +x "$G/bin/the-look-wallpaper"
  gui=$(PERSONAL_OS_LOOK="$G/bin/the-look-wallpaper" PERSONAL_OS_SHARE="$INC/usr/share/personal-os" PERSONAL_OS_WALLPAPERS="$WP" \
    XDG_CONFIG_HOME="$G/cfg" timeout 240 xvfb-run -a -s "-screen 0 1280x1000x24" "$GUIPY" "$HERE/wallpaper-gui-test.py" "$BIN/personal-os-settings" "$G/wallpaper" 2>&1)
  PASS=$((PASS + $(printf '%s\n' "$gui" | grep -c '^ok ')))
  gui_bad=$(printf '%s\n' "$gui" | grep -v '^ok ' | head -n 30)
  if [ -n "$gui_bad" ]; then
    FAIL=$((FAIL + 1))
    printf 'FAIL settings-gui-wallpaper\n%s\n' "$gui_bad"
  fi
  check settings-gui-wallpaper-ran-all-its-checks yes "$([ "$(printf '%s\n' "$gui" | grep -c '^ok ')" -ge 90 ] && echo yes || echo no)"

  # ---- 7h. Settings: the Clock page, with the real look tool and the real watch program ----
  mkdir -p "$G/clock"
  lookhome "$G/clock/home"
  printf '#!/bin/sh\nexec env -i HOME="%s" PATH="%s/lookbin:/usr/bin:/bin" LANG=C.UTF-8 PERSONAL_OS_LOOK_ALLOW_ROOT=1 PERSONAL_OS_LOOK_TEMPLATES="%s/desktop/data/look" PERSONAL_OS_LOOK_THEMES="%s/desktop/data/themes" PERSONAL_OS_DEFAULT_WALLPAPER="%s/default.jpg" PERSONAL_OS_CMDLINE="%s/cmdline" "%s" "%s" "$@"\n' \
    "$G/clock/home" "$T" "$REPO" "$REPO" "$T" "$T" "$PY" "$L" > "$G/bin/the-look-clock"
  chmod +x "$G/bin/the-look-clock"
  gui=$(PERSONAL_OS_LOOK="$G/bin/the-look-clock" PERSONAL_OS_SHARE="$INC/usr/share/personal-os" PERSONAL_OS_CLOCKFACE="$BIN/personal-os-clockface" \
    XDG_CONFIG_HOME="$G/cfg" timeout 240 xvfb-run -a -s "-screen 0 1280x1400x24" "$GUIPY" "$HERE/clock-gui-test.py" "$BIN/personal-os-settings" "$G/clock" 2>&1)
  PASS=$((PASS + $(printf '%s\n' "$gui" | grep -c '^ok ')))
  gui_bad=$(printf '%s\n' "$gui" | grep -v '^ok ' | head -n 30)
  if [ -n "$gui_bad" ]; then
    FAIL=$((FAIL + 1))
    printf 'FAIL settings-gui-clock\n%s\n' "$gui_bad"
  fi
  check settings-gui-clock-ran-all-its-checks yes "$([ "$(printf '%s\n' "$gui" | grep -c '^ok ')" -ge 130 ] && echo yes || echo no)"
  # ---- 7i. Settings: the Mouse and touchpad page, with the real look tool working in a home folder of its own ----
  mkdir -p "$G/pointer"
  lookhome "$G/pointer/home"
  printf '#!/bin/sh\nexec env -i HOME="%s" PATH="%s/lookbin:/usr/bin:/bin" LANG=C.UTF-8 PERSONAL_OS_LOOK_ALLOW_ROOT=1 PERSONAL_OS_LOOK_TEMPLATES="%s/desktop/data/look" PERSONAL_OS_LOOK_THEMES="%s/desktop/data/themes" PERSONAL_OS_DEFAULT_WALLPAPER="%s/default.jpg" PERSONAL_OS_CMDLINE="%s/cmdline" "%s" "%s" "$@"\n' \
    "$G/pointer/home" "$T" "$REPO" "$REPO" "$T" "$T" "$PY" "$L" > "$G/bin/the-look-pointer"
  chmod +x "$G/bin/the-look-pointer"
  gui=$(PERSONAL_OS_LOOK="$G/bin/the-look-pointer" PERSONAL_OS_SHARE="$INC/usr/share/personal-os" \
    XDG_CONFIG_HOME="$G/cfg" timeout 240 xvfb-run -a -s "-screen 0 1280x1000x24" "$GUIPY" "$HERE/pointer-gui-test.py" "$BIN/personal-os-settings" "$G/pointer" 2>&1)
  PASS=$((PASS + $(printf '%s\n' "$gui" | grep -c '^ok ')))
  gui_bad=$(printf '%s\n' "$gui" | grep -v '^ok ' | head -n 30)
  if [ -n "$gui_bad" ]; then
    FAIL=$((FAIL + 1))
    printf 'FAIL settings-gui-pointer\n%s\n' "$gui_bad"
  fi
  check settings-gui-pointer-ran-all-its-checks yes "$([ "$(printf '%s\n' "$gui" | grep -c '^ok ')" -ge 40 ] && echo yes || echo no)"
  # ---- 7j. Settings: the battery card of the Power page (a made-up personal-os-battery) ----
  mkdir -p "$G/battery"
  gui=$(PERSONAL_OS_SHARE="$INC/usr/share/personal-os" XDG_CONFIG_HOME="$G/cfg" \
    timeout 240 xvfb-run -a -s "-screen 0 1280x1000x24" "$GUIPY" "$HERE/battery-gui-test.py" "$BIN/personal-os-settings" "$G/battery" 2>&1)
  PASS=$((PASS + $(printf '%s\n' "$gui" | grep -c '^ok ')))
  gui_bad=$(printf '%s\n' "$gui" | grep -v '^ok ' | head -n 30)
  if [ -n "$gui_bad" ]; then
    FAIL=$((FAIL + 1))
    printf 'FAIL settings-gui-battery\n%s\n' "$gui_bad"
  fi
  check settings-gui-battery-ran-all-its-checks yes "$([ "$(printf '%s\n' "$gui" | grep -c '^ok ')" -ge 45 ] && echo yes || echo no)"
  # ---- 7k. Settings: the Bluetooth page (a made-up personal-os-bluetooth that this test steers) ----
  mkdir -p "$G/bluetooth"
  gui=$(PERSONAL_OS_SHARE="$INC/usr/share/personal-os" XDG_CONFIG_HOME="$G/cfg" \
    timeout 420 xvfb-run -a -s "-screen 0 1280x1000x24" "$GUIPY" "$HERE/bluetooth-gui-test.py" "$BIN/personal-os-settings" "$G/bluetooth" 2>&1)
  PASS=$((PASS + $(printf '%s\n' "$gui" | grep -c '^ok ')))
  gui_bad=$(printf '%s\n' "$gui" | grep -v '^ok ' | head -n 30)
  if [ -n "$gui_bad" ]; then
    FAIL=$((FAIL + 1))
    printf 'FAIL settings-gui-bluetooth\n%s\n' "$gui_bad"
  fi
  check settings-gui-bluetooth-ran-all-its-checks yes "$([ "$(printf '%s\n' "$gui" | grep -c '^ok ')" -ge 110 ] && echo yes || echo no)"
  # ---- 7l. Settings: the Network page (the real personal-os-network, on a made-up nmcli: fake-nmcli.py keeps its state in a file) ----
  mkdir -p "$G/network"
  gui=$(PERSONAL_OS_SHARE="$INC/usr/share/personal-os" XDG_CONFIG_HOME="$G/cfg" \
    timeout 420 xvfb-run -a -s "-screen 0 1280x1000x24" "$GUIPY" -B "$HERE/network-gui-test.py" "$BIN/personal-os-settings" "$BIN/personal-os-network" "$G/network" 2>&1)
  PASS=$((PASS + $(printf '%s\n' "$gui" | grep -c '^ok ')))
  gui_bad=$(printf '%s\n' "$gui" | grep -v '^ok ' | head -n 30)
  if [ -n "$gui_bad" ]; then
    FAIL=$((FAIL + 1))
    printf 'FAIL settings-gui-network\n%s\n' "$gui_bad"
  fi
  check settings-gui-network-ran-all-its-checks yes "$([ "$(printf '%s\n' "$gui" | grep -c '^ok ')" -ge 190 ] && echo yes || echo no)"
  # The login screen's password box and a key that is held down (or seems to be): one letter for each tap
  gui=$(timeout 180 xvfb-run -a -s "-screen 0 1280x800x24" "$GUIPY" "$HERE/greeter-gui-test.py" "$BIN/personal-os-greeter" 2>&1)
  PASS=$((PASS + $(printf '%s\n' "$gui" | grep -c '^ok ')))
  gui_bad=$(printf '%s\n' "$gui" | grep -v '^ok ' | head -n 30)
  if [ -n "$gui_bad" ]; then
    FAIL=$((FAIL + 1))
    printf 'FAIL greeter-gui\n%s\n' "$gui_bad"
  fi
  check greeter-gui-ran-all-its-checks yes "$([ "$(printf '%s\n' "$gui" | grep -c '^ok ')" -ge 30 ] && echo yes || echo no)"
  # The Apps and memory window: all of the memory in parts that add up to 100 %, on a made-up computer
  mkdir -p "$G/tasks"
  gui=$(PERSONAL_OS_SHARE="$INC/usr/share/personal-os" timeout 300 xvfb-run -a -s "-screen 0 1280x1400x24" "$GUIPY" \
    "$HERE/tasks-gui-test.py" "$BIN/personal-os-tasks" "$G/tasks" 2>&1)
  PASS=$((PASS + $(printf '%s\n' "$gui" | grep -c '^ok ')))
  gui_bad=$(printf '%s\n' "$gui" | grep -v '^ok ' | grep -v '^tasks-gui-test: all passed' | head -n 30)
  if [ -n "$gui_bad" ]; then
    FAIL=$((FAIL + 1))
    printf 'FAIL tasks-gui\n%s\n' "$gui_bad"
  fi
  check tasks-gui-ran-all-its-checks yes "$([ "$(printf '%s\n' "$gui" | grep -c '^ok ')" -ge 70 ] && echo yes || echo no)"
  # Make a USB stick: the real window and the real writer, in a made-up computer (plain files for the sticks)
  mkdir -p "$G/usb"
  gui=$(PERSONAL_OS_SHARE="$INC/usr/share/personal-os" timeout 240 xvfb-run -a -s "-screen 0 1280x800x24" "$GUIPY" "$HERE/usb-gui-test.py" \
    "$BIN/personal-os-usb" "$REPO/launcher/bin/personal-os-usb-write" "$G/usb" 2>&1)
  PASS=$((PASS + $(printf '%s\n' "$gui" | grep -c '^ok ')))
  gui_bad=$(printf '%s\n' "$gui" | grep -v '^ok ' | head -n 30)
  if [ -n "$gui_bad" ]; then
    FAIL=$((FAIL + 1))
    printf 'FAIL usb-gui\n%s\n' "$gui_bad"
  fi
  check usb-gui-ran-all-its-checks yes "$([ "$(printf '%s\n' "$gui" | grep -c '^ok ')" -ge 120 ] && echo yes || echo no)"
else
  printf 'skipped: the Virtual PCs and Updates pages in a window (needs GTK for Python and xvfb-run)\n'
fi

# ---- 8. the look tool: every colour, typeface, size, corner, place and text -------------------------
# The checks are in look-test.py, which counts its own: the list of settings and the values each may
# have, the looks, what is made from them (the rail, the launcher, the windows, the terminal, the lock
# screen, the programs' style, the login screen), undo, sharing a look, your own additions, and that
# nothing a person types can break out of the file it lands in. It needs only Python and no screen.

look_out=$(PERSONAL_OS_TEST_TMP="$T" timeout 300 "$PY" "$HERE/look-test.py" "$REPO" 2>&1)
PASS=$((PASS + $(printf '%s\n' "$look_out" | grep -c '^ok ')))
look_bad=$(printf '%s\n' "$look_out" | grep -v '^ok \|^skipped\|^look-test: [0-9]* passed, 0 failed' | head -n 40)
if [ -n "$look_bad" ]; then
  FAIL=$((FAIL + 1))
  printf 'FAIL look-tool\n%s\n' "$look_bad"
fi
check look-tool-ran-all-its-checks yes "$([ "$(printf '%s\n' "$look_out" | grep -c '^ok ')" -ge 700 ] && echo yes || echo no)"
printf '%s\n' "$look_out" | grep '^skipped' || true
# the round watch of the rail: its program, tried in many ways (the hands, the colours, what it refuses, where it keeps
# its picture and how, what the pointer resting on it says)
face_out=$(PERSONAL_OS_TEST_TMP="$T" timeout 120 "$PY" "$HERE/clockface-test.py" "$BIN/personal-os-clockface" 2>&1)
PASS=$((PASS + $(printf '%s\n' "$face_out" | grep -c '^ok ')))
face_bad=$(printf '%s\n' "$face_out" | grep -v '^ok \|^skipped\|^clockface-test: [0-9]* passed, 0 failed' | head -n 30)
if [ -n "$face_bad" ]; then
  FAIL=$((FAIL + 1))
  printf 'FAIL clockface\n%s\n' "$face_bad"
fi
check clockface-ran-all-its-checks yes "$([ "$(printf '%s\n' "$face_out" | grep -c '^ok ')" -ge 120 ] && echo yes || echo no)"
check clockface-is-executable yes "$([ -x "$BIN/personal-os-clockface" ] && echo yes || echo no)"
# the Command Prompt: personal-os-cmd takes the commands that the prompt of other systems takes (dir, cd, copy, type, ipconfig, ping, ...),
# with drive letters, backslash paths, %NAME%, &, &&, ||, | and >; its checks are in cmd-test.py (made-up programs and drives, no screen, no
# network; a window is made only in a terminal of the test's own)
cmd_out=$(timeout 240 "$PY" -B "$HERE/cmd-test.py" "$REPO" 2>&1)
PASS=$((PASS + $(printf '%s\n' "$cmd_out" | grep -c '^ok ')))
cmd_bad=$(printf '%s\n' "$cmd_out" | grep -v '^ok \|^skipped\|^cmd-test: [0-9]* passed, 0 failed' | head -n 30)
if [ -n "$cmd_bad" ]; then
  FAIL=$((FAIL + 1))
  printf 'FAIL cmd-prompt\n%s\n' "$cmd_bad"
fi
check cmd-prompt-ran-all-its-checks yes "$([ "$(printf '%s\n' "$cmd_out" | grep -c '^ok ')" -ge 1000 ] && echo yes || echo no)"
check cmd-prompt-is-executable yes "$([ -x "$BIN/personal-os-cmd" ] && echo yes || echo no)"
# Notepad runs as the person and starts no other program, asks nothing of the network, and is written in plain letters
NOTEPAD=$BIN/personal-os-notepad
NPENTRY=$REPO/desktop/data/personal-os-notepad.desktop
check notepad-program-is-executable yes "$([ -x "$NOTEPAD" ] && echo yes || echo no)"
check notepad-program-is-only-ascii "" "$(LC_ALL=C grep -nP '[^\x00-\x7F]' "$NOTEPAD" | head -n 3)"
check notepad-program-starts-nothing "" "$(grep -n -E 'pkexec|sudo|setuid|seteuid|shell=True|os\.system|eval\(|exec\(|subprocess|popen|socket|urllib|http' "$NOTEPAD" | head -n 3)"
check notepad-program-compiles 0 "$(python3 -B -c 'import sys; compile(open(sys.argv[1], encoding="utf-8").read(), sys.argv[1], "exec")' "$NOTEPAD" >/dev/null 2>&1; echo $?)"
check_has notepad-entry-exec "$(cat "$NPENTRY")" '^Exec=personal-os-notepad %f$'
check_has notepad-entry-icon-is-ours "$(cat "$NPENTRY")" '^Icon=personal-os-notepad$'
check_has notepad-entry-window-class "$(cat "$NPENTRY")" '^StartupWMClass=personal-os-notepad$'
check notepad-entry-is-copied 1 "$(grep -c 'personal-os-notepad.desktop' "$REPO/image/build.sh")"
for size in 48 64 128; do
  check "notepad-entry-icon-$size-exists" yes "$([ -s "$INC/usr/share/icons/hicolor/${size}x${size}/apps/personal-os-notepad.png" ] && echo yes || echo no)"
  check "viewer-entry-icon-$size-exists" yes "$([ -s "$INC/usr/share/icons/hicolor/${size}x${size}/apps/personal-os-view.png" ] && echo yes || echo no)"
done
check notepad-entry-names-no-other-system 0 "$(grep -Ec '(^|[^A-Za-z0-9_])(Debian|Ubuntu|Linux|GNU|Windows|Android|macOS|iOS|Fedora|Chrome OS)([^A-Za-z0-9_]|$)' "$NPENTRY")"
check notepad-hook-checks-the-programs yes "$(grep -q '^         personal-os-view personal-os-notepad .$' "$REPO/image/config/hooks/live/5700-personal-os-desktop.hook.chroot" &&
  grep -q 'personal-os-notepad.desktop' "$REPO/image/config/hooks/live/5700-personal-os-desktop.hook.chroot" && echo yes || echo no)"
check notepad-icon-is-drawn-by-the-art-program 2 "$(grep -c '^    "personal-os-\(notepad\|view\)": tile(' "$REPO/image/art/make-art.py")"
CMDENTRY=$REPO/desktop/data/personal-os-cmd.desktop
check_has cmd-entry-exec "$(cat "$CMDENTRY")" '^Exec=personal-os-cmd --window$'
check_has cmd-entry-name "$(cat "$CMDENTRY")" '^Name=Command Prompt$'
check_has cmd-entry-icon-is-ours "$(cat "$CMDENTRY")" '^Icon=personal-os-cmd$'
check_has cmd-entry-window-class "$(cat "$CMDENTRY")" '^StartupWMClass=personal-os-cmd$'
check_has cmd-entry-is-found-by-its-short-name "$(cat "$CMDENTRY")" '^Keywords=cmd;'
check cmd-entry-is-copied 1 "$(grep -c 'personal-os-cmd.desktop' "$REPO/image/build.sh")"
for size in 48 64 128; do
  check "cmd-entry-icon-$size-exists" yes "$([ -s "$INC/usr/share/icons/hicolor/${size}x${size}/apps/personal-os-cmd.png" ] && echo yes || echo no)"
done
check cmd-entry-names-no-other-system 0 "$(grep -Ec '(^|[^A-Za-z0-9_])(Debian|Ubuntu|Linux|GNU|Windows|Android|macOS|iOS|Fedora|Chrome OS)([^A-Za-z0-9_]|$)' "$CMDENTRY")"
check cmd-hook-checks-the-program yes "$(grep -q 'personal-os-clockface personal-os-cmd' "$REPO/image/config/hooks/live/5700-personal-os-desktop.hook.chroot" &&
  grep -q 'personal-os-cmd.desktop' "$REPO/image/config/hooks/live/5700-personal-os-desktop.hook.chroot" && echo yes || echo no)"
check cmd-hook-starts-the-program yes "$(grep -q 'personal-os-cmd /c ver' "$REPO/image/config/hooks/live/5700-personal-os-desktop.hook.chroot" && echo yes || echo no)"
check cmd-icon-is-drawn-by-the-art-script 1 "$(grep -c '"personal-os-cmd": tile(' "$REPO/image/art/make-art.py")"
# the PowerShell window: personal-os-powershell is a prompt in the way of the PowerShell of other systems (commands named Verb-Noun, parameters,
# variables, pipelines, if, foreach, function, try) on the drives of the Command Prompt, started by the entry "PowerShell" of the Start menu or by
# powershell in the Command Prompt; its checks are in powershell-test.py (made-up programs and drives, no screen, no network; a window is made only
# in a terminal of the test's own)
ps_out=$(timeout 900 "$PY" -B "$HERE/powershell-test.py" "$REPO" 2>&1)
PASS=$((PASS + $(printf '%s\n' "$ps_out" | grep -c '^ok ')))
ps_bad=$(printf '%s\n' "$ps_out" | grep -v '^ok \|^skipped\|^powershell-test: [0-9]* passed, 0 failed' | head -n 30)
if [ -n "$ps_bad" ]; then
  FAIL=$((FAIL + 1))
  printf 'FAIL powershell-window\n%s\n' "$ps_bad"
fi
check powershell-ran-all-its-checks yes "$([ "$(printf '%s\n' "$ps_out" | grep -c '^ok ')" -ge 4950 ] && echo yes || echo no)"
check powershell-program-is-executable yes "$([ -x "$BIN/personal-os-powershell" ] && echo yes || echo no)"
check powershell-program-is-only-ascii "" "$(LC_ALL=C grep -nP '[^\x00-\x7F]' "$BIN/personal-os-powershell" | head -n 3)"
check powershell-program-runs-as-the-user "" "$(grep -n -E 'pkexec|sudo|setuid|seteuid|shell=True|os\.system|eval\(|exec\(|subprocess|popen' "$BIN/personal-os-powershell" | head -n 3)"
check powershell-program-puts-a-window-in-its-place-in-one-place 1 "$(grep -c 'os\.exec' "$BIN/personal-os-powershell")"
PSENTRY=$REPO/desktop/data/personal-os-powershell.desktop
check_has powershell-entry-exec "$(cat "$PSENTRY")" '^Exec=personal-os-powershell --window$'
check_has powershell-entry-name "$(cat "$PSENTRY")" '^Name=PowerShell$'
check_has powershell-entry-icon-is-ours "$(cat "$PSENTRY")" '^Icon=personal-os-powershell$'
check_has powershell-entry-window-class "$(cat "$PSENTRY")" '^StartupWMClass=personal-os-powershell$'
check_has powershell-entry-is-found-by-its-short-name "$(cat "$PSENTRY")" '^Keywords=powershell;'
check powershell-entry-is-copied 1 "$(grep -c 'personal-os-powershell.desktop' "$REPO/image/build.sh")"
for size in 48 64 128; do
  check "powershell-entry-icon-$size-exists" yes "$([ -s "$INC/usr/share/icons/hicolor/${size}x${size}/apps/personal-os-powershell.png" ] && echo yes || echo no)"
done
check powershell-entry-names-no-other-system 0 "$(grep -Ec '(^|[^A-Za-z0-9_])(Debian|Ubuntu|Linux|GNU|Windows|Android|macOS|iOS|Fedora|Chrome OS)([^A-Za-z0-9_]|$)' "$PSENTRY")"
check powershell-hook-checks-the-program yes "$(grep -q 'personal-os-cmd personal-os-powershell' "$REPO/image/config/hooks/live/5700-personal-os-desktop.hook.chroot" &&
  grep -q 'personal-os-powershell.desktop' "$REPO/image/config/hooks/live/5700-personal-os-desktop.hook.chroot" && echo yes || echo no)"
check powershell-hook-starts-the-program yes "$(grep -q "personal-os-powershell -Command '6 \* 7'" "$REPO/image/config/hooks/live/5700-personal-os-desktop.hook.chroot" && echo yes || echo no)"
check powershell-icon-is-drawn-by-the-art-script 1 "$(grep -c '"personal-os-powershell": tile(' "$REPO/image/art/make-art.py")"
# The Start menu opens and closes with one program (personal-os-menu): the round button of the taskbar, the logo key and D and Alt + F3 open it
# and close it when it is open, a click on the empty desktop closes it (the desktop's mouse settings), and a click on a window or on a button
# of the taskbar takes the keyboard from it, on which it ends by itself (its settings: keyboard-focus=on-demand); menu-test.py tries the
# program with made-up pkill and fuzzel, the rest is looked at here and tried for real in the cloud (menu-check.sh)
menu_out=$(timeout 120 "$PY" -B "$HERE/menu-test.py" "$REPO" 2>&1)
PASS=$((PASS + $(printf '%s\n' "$menu_out" | grep -c '^ok ')))
menu_bad=$(printf '%s\n' "$menu_out" | grep -v '^ok \|^skipped\|^menu-test: [0-9]* passed, 0 failed' | head -n 30)
if [ -n "$menu_bad" ]; then
  FAIL=$((FAIL + 1))
  printf 'FAIL start-menu-program\n%s\n' "$menu_bad"
fi
check start-menu-program-ran-all-its-checks yes "$([ "$(printf '%s\n' "$menu_out" | grep -c '^ok ')" -ge 25 ] && echo yes || echo no)"
check start-menu-program-is-executable yes "$([ -x "$BIN/personal-os-menu" ] && echo yes || echo no)"
RCXML=$INC/etc/skel/.config/labwc/rc.xml
check start-menu-key-logo-d-opens-and-closes-it 1 "$(tr -d '\n' < "$RCXML" | grep -Eoc '<keybind key="W-d">[[:space:]]*<action name="Execute"><command>personal-os-menu</command></action>')"
check start-menu-key-alt-f3-opens-and-closes-it 1 "$(tr -d '\n' < "$RCXML" | grep -Eoc '<keybind key="A-F3">[[:space:]]*<action name="Execute"><command>personal-os-menu</command></action>')"
check start-menu-no-key-starts-the-launcher-by-itself 0 "$(grep -c '<command>fuzzel</command>' "$RCXML")"
check start-menu-left-click-on-the-desktop-closes-it 1 "$(tr -d '\n' < "$RCXML" | grep -Eoc '<context name="Root">[[:space:]]*<mousebind button="Left" action="Press">[[:space:]]*<action name="Execute"><command>personal-os-menu --close</command></action>')"
check start-menu-middle-click-on-the-desktop-closes-it 1 "$(tr -d '\n' < "$RCXML" | grep -Eoc '<mousebind button="Middle" action="Press">[[:space:]]*<action name="Execute"><command>personal-os-menu --close</command></action>')"
check start-menu-click-on-a-window-closes-it 3 "$(sed -n '/<context name="Client">/,/<\/context>/p' "$RCXML" | grep -c '<mousebind button="\(Left\|Middle\|Right\)" action="Click">')"
check start-menu-click-on-a-window-runs-the-program 3 "$(sed -n '/<context name="Client">/,/<\/context>/p' "$RCXML" | grep -c '<command>personal-os-menu --close</command>')"
# (a binding for the press of a button on a window would take the place of the window manager's own: it focuses and raises the window)
check start-menu-bindings-of-a-window-leave-the-presses-to-the-window-manager 0 "$(sed -n '/<context name="Client">/,/<\/context>/p' "$RCXML" | grep -c 'action="Press"')"
check start-menu-right-click-on-the-desktop-still-brings-the-menu-of-the-desktop 0 "$(sed -n '/<context name="Root">/,/<\/context>/p' "$RCXML" | grep -c 'button="Right"')"
LAUNCHER_INI=$REPO/desktop/data/look/fuzzel.ini.in
check_has start-menu-lets-the-keyboard-go "$(cat "$LAUNCHER_INI")" '^keyboard-focus=on-demand$'
check_has start-menu-ends-when-the-keyboard-goes "$(cat "$LAUNCHER_INI")" '^exit-on-keyboard-focus-loss=yes$'
check start-menu-round-button-opens-and-closes-it 1 "$(grep -c '^    "on-click": "personal-os-menu",\{0,1\}$' "$T/made/.config/waybar/config")"
check start-menu-hook-checks-the-program yes "$(grep -q 'personal-os-menu --close' "$REPO/image/config/hooks/live/5700-personal-os-desktop.hook.chroot" && echo yes || echo no)"
check start-menu-keys-are-in-the-list-of-shipped-files 0 "$(python3 -B "$REPO/image/update/skel-stock.py" --check >/dev/null 2>&1; echo $?)"
# what 0.4.5 changed in the keys (old-homes, folder 18 holds the keys of 0.3.9 to 0.4.4): the keys of this tree, with the changes taken back
# one by one (each must be there exactly as many times as it says), are the keys of folder 18 and nothing else
cat > "$T/rc-back-to-0.4.4.py" <<'PY'
import re
import sys
text = open(sys.argv[1], encoding="utf-8").read()
def back(old, new, count):
    global text
    if text.count(old) != count:
        sys.exit("not %d times: %s" % (count, old[:60]))
    text = text.replace(old, new)
back("The bindings below take those away", "The empty lines below take those away", 1)
back("""does. A right click still brings the desktop's menu and a window's own menu.
         A left or a middle click on the empty desktop closes the Start menu when it is open
         (the empty desktop takes the keyboard from nobody, so the Start menu would stay). -->""",
     "does. A right click still brings the desktop's menu and a window's own menu. -->", 1)
text, n = re.subn(r'<mousebind button="(Left|Middle)" action="Press">\n\s*<action name="Execute"><command>personal-os-menu --close</command></action>\n\s*</mousebind>',
                  r'<mousebind button="\1" action="Press" />', text)
if n != 2:
    sys.exit("not 2 mouse bindings: %d" % n)
text, n = re.subn(r'    <!-- The same for a click on a window:.*?-->\n    <context name="Client">.*?</context>\n', "", text, flags=re.S)
if n != 1:
    sys.exit("not 1 block for the windows: %d" % n)
back("    <!-- The Start menu: the logo key and D opens it, and closes it when it is open (so does the round button) -->\n", "", 1)
back("<command>personal-os-menu</command>", "<command>fuzzel</command>", 2)
sys.stdout.write(text)
PY
python3 -I -B "$T/rc-back-to-0.4.4.py" "$RCXML" > "$T/rc-back-to-0.4.4.xml" 2> "$T/rc-back-to-0.4.4.err"
check start-menu-keys-are-the-only-change-to-the-keys-of-0.4.4 "" "$(cat "$T/rc-back-to-0.4.4.err"; diff "$T/rc-back-to-0.4.4.xml" "$HERE/data/old-homes/18-e2e6c54/rc.xml")"
# the cloud's try of all of it (menu-check.sh, Debian 13's window manager, taskbar and launcher): the script is shell, the recipe runs it for the
# settings of this tree, and twice more to compare (the old keyboard setting, and the desktop before this version)
check menu-check-script-is-valid-shell ok "$(sh -n "$HERE/menu-check.sh" 2>&1 && echo ok)"
check menu-check-is-run-by-the-cloud-recipe 1 "$(grep -cF 'sh desktop/tests/menu-check.sh --install-share --out /work/out/menu || status=$?' "$REPO/.github/workflows/desktop-check.yml")"
# the runs of it in the recipe (each run is joined into one line first): the first one, with the settings of this tree, decides the result of the job;
# the other four only compare (they cannot change the result): the old keyboard setting, the desktop before this version (the old keyboard
# setting and the mouse that does nothing for the empty desktop), the new keyboard setting alone, and the desktop before this version with
# no picture on the wall
MENU_RUNS=$(awk '/menu-check.sh --install-share/ { line = $0; while (line ~ /\\$/) { sub(/\\$/, "", line); getline more; line = line more } print line }' "$REPO/.github/workflows/desktop-check.yml" | sed 's/  */ /g')
check menu-check-runs-five-times-in-the-cloud-recipe 5 "$(printf '%s\n' "$MENU_RUNS" | grep -c .)"
check menu-check-first-run-decides-the-result 1 "$(printf '%s\n' "$MENU_RUNS" | grep -c '^ sh desktop/tests/menu-check.sh --install-share --out /work/out/menu || status=\$?$')"
check menu-check-the-others-only-compare 4 "$(printf '%s\n' "$MENU_RUNS" | grep -c ' || true$')"
check menu-check-tries-the-old-keyboard-setting 3 "$(printf '%s\n' "$MENU_RUNS" | grep -cF -- '--ini-filter "s/^keyboard-focus=.*/keyboard-focus=exclusive/"')"
check menu-check-tries-the-desktop-before-this-version 3 "$(printf '%s\n' "$MENU_RUNS" | grep -cF -- '--rc-filter "s/personal-os-menu --close/true/g"')"
check menu-check-tries-it-with-no-picture-on-the-wall 1 "$(printf '%s\n' "$MENU_RUNS" | grep -cF -- '--no-wallpaper')"
check menu-check-recipe-installs-the-program-of-the-picture-on-the-wall 1 "$(grep -c '^                fuzzel foot wlrctl swaybg procps ' "$REPO/.github/workflows/desktop-check.yml")"
check menu-check-looks-at-the-keyboard-the-clicks-and-the-keys 8 "$(grep -c '^if wanted \(keyboard\|key-opens\|key-closes\|bare-desktop\|trace\|desktop-click\|window-click\|button\)' "$HERE/menu-check.sh")"
# the cloud's look at the Start menu (layout-check.sh, with the real launcher) asks layout-probe.py whether the entry "Power off" is the
# first of the list; the decision is tried here with made-up pictures (it needs PIL)
if "$PY" -c 'import PIL' >/dev/null 2>&1; then
  probe_out=$(timeout 120 "$PY" -B "$HERE/layout-probe-test.py" 2>&1)
  PASS=$((PASS + $(printf '%s\n' "$probe_out" | grep -c '^ok ')))
  probe_bad=$(printf '%s\n' "$probe_out" | grep -v '^ok \|^layout-probe-test: [0-9]* passed, 0 failed' | head -n 30)
  if [ -n "$probe_bad" ]; then
    FAIL=$((FAIL + 1))
    printf 'FAIL layout-probe\n%s\n' "$probe_bad"
  fi
  check layout-probe-ran-all-its-checks yes "$([ "$(printf '%s\n' "$probe_out" | grep -c '^ok ')" -ge 30 ] && echo yes || echo no)"
else
  echo "skipped: the layout probe's test needs PIL"
fi
check layout-check-puts-the-real-power-entry-in-a-list 1 "$(grep -c 'cp "$REPO/desktop/data/personal-os-power.desktop" "$_apps_first/applications/' "$HERE/layout-check.sh")"
check layout-check-asks-for-the-first-entry 1 "$(grep -c '"$OUT/$_v-launcher-first.png" "$_ini"' "$HERE/layout-check.sh")"
check layout-probe-names-the-first-entry-check 1 "$(grep -c '"power-off-is-the-first-entry"' "$HERE/layout-probe.py")"
# the first row is looked at for three persons: one who opened nothing and one who opened programs, with the real program that keeps the
# entry at the top (it is run in the check, on a file of counts of their own), and, as the control, one for whom it was not run
check layout-check-runs-the-order-program-for-two-persons 1 "$(grep -c 'sh "$REPO/desktop/bin/personal-os-start-order"' "$HERE/layout-check.sh")"
check layout-check-asks-for-the-list-after-use-and-the-control 1 "$(grep -c '"$OUT/$_v-launcher-used.png" "$OUT/$_v-launcher-bare.png"' "$HERE/layout-check.sh")"
check layout-check-gives-each-person-a-file-of-counts-of-their-own 1 "$(grep -c 'XDG_CACHE_HOME="$SCRATCH/launcher-cache-$_case" fuzzel' "$HERE/layout-check.sh")"
check layout-probe-names-the-control-check 1 "$(grep -c '"power-off-is-not-first-without-the-program"' "$HERE/layout-probe.py")"
check layout-probe-names-the-check-after-use 1 "$(grep -c 'first_entry(before, used, ini, "-after-use")' "$HERE/layout-probe.py")"
check layout-and-menu-jobs-have-the-icon-theme-base 2 "$(grep -c 'librsvg2-common hicolor-icon-theme$' "$REPO/.github/workflows/desktop-check.yml")"
check clockface-is-shipped-by-the-image-build yes "$(grep -q 'desktop/bin' "$REPO/image/build.sh" && echo yes || echo no)"
# the desktop starts with it, before the programs that read what it makes
check_has look-autostart-uses-it "$(cat "$INC/etc/skel/.config/labwc/autostart")" '^  personal-os-look start$'
check look-autostart-first "personal-os-look start" "$(grep -v '^#' "$INC/etc/skel/.config/labwc/autostart" | grep -v '^$' | sed -n 2p | sed 's/^ *//')"
# an update cannot change the copies of the desktop's own files that accounts already have, so the look tool replaces the
# ones that are an older shipped version (image/update/skel-stock.py keeps the list of those; the list holds this tree's)
check skel-stock-list-is-complete 0 "$(env -i PATH="/usr/bin:/bin" "$PY" -I "$REPO/image/update/skel-stock.py" --check >/dev/null 2>&1; echo $?)"
check skel-stock-list-is-shipped yes "$([ -s "$INC/usr/share/personal-os/skel-stock.list" ] && echo yes || echo no)"
check skel-stock-list-is-plain 0 "$(grep -v '^#' "$INC/usr/share/personal-os/skel-stock.list" | grep -vcE '^[0-9a-f]{64}  (rc\.xml|menu\.xml|autostart|environment)$')"
check skel-stock-tool-usage 2 "$(env -i PATH="/usr/bin:/bin" "$PY" -I "$REPO/image/update/skel-stock.py" --nonsense >/dev/null 2>&1; echo $?)"
check look-start-renews-the-files yes "$(grep -q 'refresh_desktop_files' "$BIN/personal-os-look" && echo yes || echo no)"
# what a new account gets does not hold a copy of what the tool makes (it is made again at every start)
for f in waybar/config waybar/style.css fuzzel/fuzzel.ini mako/config foot/foot.ini gtk-3.0/gtk.css; do
  check "skel-has-no-made-file-${f##*/}" no "$([ -e "$INC/etc/skel/.config/$f" ] && echo yes || echo no)"
done
# the original look: the files that come with the system are exactly what the templates make
out=$(env -i PATH="/usr/bin:/bin" PERSONAL_OS_LOOK_TEMPLATES="$REPO/desktop/data/look" PERSONAL_OS_LOOK_THEMES="$REPO/desktop/data/themes" \
  "$PY" "$L" render --check "$INC" 2>&1); rc=$?
check look-shipped-files-are-the-original-look 0 "$rc"
check look-shipped-files-no-difference "" "$out"
# What the settings store says when nobody has chosen otherwise (the file that sets its defaults). On this desktop the
# toolkit's programs and the web browser read their window buttons, typeface, icon set and pointer from the store when
# the system has the schemas for it (it does: the file manager's libraries need them), and then they do not read the
# settings.ini files at all. The schemas' own default for the window buttons is the close button alone, which is how the
# browser's title bar came to have only that one.
OVR=$INC/usr/share/glib-2.0/schemas/90_personal-os.gschema.override
check store-defaults-file-is-shipped yes "$([ -f "$OVR" ] && echo yes || echo no)"
check_has store-defaults-all-three-buttons "$(cat "$OVR")" "^button-layout='appmenu:minimize,maximize,close'\$"
check_has store-defaults-typeface "$(cat "$OVR")" "^font-name='Inter Variable 10\.5'\$"
check_has store-defaults-pointer "$(cat "$OVR")" "^cursor-theme='PersonalOS'\$"
check store-defaults-names-no-other-system 0 "$(grep -Ecw 'Debian|Ubuntu|Linux|GNU|Windows|Android|macOS|iOS|Fedora|Chrome OS' "$OVR")"
if command -v glib-compile-schemas >/dev/null 2>&1 && command -v gsettings >/dev/null 2>&1 \
   && [ -f /usr/share/glib-2.0/schemas/org.gnome.desktop.wm.preferences.gschema.xml ] \
   && [ -f /usr/share/glib-2.0/schemas/org.gnome.desktop.interface.gschema.xml ]; then
  S=$T/store-schemas
  mkdir -p "$S"
  cp /usr/share/glib-2.0/schemas/*.xml "$S/"
  cp "$OVR" "$S/"
  out=$(glib-compile-schemas --strict "$S" 2>&1); rc=$?
  check store-defaults-compile-with-the-systems-schemas 0 "$rc"
  check store-defaults-compile-says-nothing "" "$out"
  for _pair in "org.gnome.desktop.wm.preferences button-layout|appmenu:minimize,maximize,close" \
               "org.gnome.desktop.interface font-name|Inter Variable 10.5" \
               "org.gnome.desktop.interface icon-theme|Adwaita" \
               "org.gnome.desktop.interface color-scheme|prefer-dark" \
               "org.gnome.desktop.interface cursor-theme|PersonalOS"; do
    _key=${_pair%%|*}; _want=${_pair#*|}
    # shellcheck disable=SC2086  # the schema and the key are two words
    _got=$(GSETTINGS_SCHEMA_DIR=$S GSETTINGS_BACKEND=memory gsettings get $_key 2>&1)
    check "store-defaults-say-${_key##* }" "'$_want'" "$_got"
  done
else
  printf 'skipped: the settings store defaults are not compiled here (needs glib-compile-schemas, gsettings and the desktop schemas)\n'
fi

# ---- 8b. one app cannot take the whole computer: personal-os-run ------------------

RUN=$BIN/personal-os-run
R=$T/run
mkdir -p "$R/root/etc/personal-os" "$R/home/.config/personal-os" "$R/rt" "$R/with" "$R/broken" "$R/none"
cp "$REPO/desktop/data/apps.conf" "$R/root/etc/personal-os/apps.conf"
printf 'MemTotal:        4000000 kB\nMemFree:          100000 kB\n' > "$R/meminfo"
# a made-up systemd-run that does what the real one does with --scope: notes
# how it was asked, then becomes the program after "--"
cat > "$R/with/systemd-run" <<EOF
#!/bin/sh
echo "\$*" > "$R/asked"
while [ "\$1" != -- ]; do shift; done
shift
exec "\$@"
EOF
# one that cannot make a compartment (no session manager): it starts nothing
printf '#!/bin/sh\necho "Failed to connect to bus" >&2\nexit 1\n' > "$R/broken/systemd-run"
printf '#!/bin/sh\necho "ran: $* | oom=$(cat /proc/self/oom_score_adj)"\nexit 7\n' > "$R/prog"
chmod +x "$R/with/systemd-run" "$R/broken/systemd-run" "$R/prog"
run_it() { # PATH-DIR ARGS...
  _d=$1; shift
  env -i PATH="$_d:/usr/bin:/bin" HOME="$R/home" XDG_RUNTIME_DIR="$R/rt" PERSONAL_OS_ROOT="$R/root" \
    PERSONAL_OS_MEMINFO="$R/meminfo" sh "$RUN" "$@" 2>&1
}
out=$(run_it "$R/with" --show chromium --new-window)
check run-show "systemd-run --user --scope --quiet --collect --slice=app.slice --unit=app-personalos-chromium-NNN.scope -p MemoryHigh=2200000K -p MemoryMax=2600000K -p MemorySwapMax=600000K -p CPUWeight=100 -p OOMPolicy=continue -- chromium --new-window" \
  "$(printf '%s\n' "$out" | sed 's/chromium-[0-9]*\.scope/chromium-NNN.scope/')"
out=$(run_it "$R/with" "$R/prog" one 'two words'); rc=$?
check run-in-a-compartment "7|ran: one two words | oom=200" "$rc|$out"
check_has run-asks-for-limits "$(cat "$R/asked")" '^--user --scope --quiet --collect --slice=app\.slice --unit=app-personalos-prog-[0-9]+\.scope -p MemoryHigh=2200000K -p MemoryMax=2600000K -p MemorySwapMax=600000K -p CPUWeight=100 -p OOMPolicy=continue -- /bin/sh -c '
check run-leaves-no-mark 0 "$(find "$R/rt" -mindepth 1 | wc -l | tr -d ' ')"
# a session manager that does not know the word about ending one process
# only: the compartment is made without that word, with all the limits
mkdir -p "$R/older"
cat > "$R/older/systemd-run" <<EOF
#!/bin/sh
case " \$* " in *OOMPolicy*) echo "Unknown assignment: OOMPolicy=continue" >&2; exit 1 ;; esac
echo "\$*" > "$R/asked"
while [ "\$1" != -- ]; do shift; done
shift
exec "\$@"
EOF
chmod +x "$R/older/systemd-run"
: > "$R/asked"
out=$(run_it "$R/older" "$R/prog" one); rc=$?
check run-older-session-manager "7|ran: one | oom=200" "$rc|$out"
check_has run-older-session-manager-keeps-the-limits "$(cat "$R/asked")" '^--user --scope .* -p MemoryHigh=2200000K -p MemoryMax=2600000K -p MemorySwapMax=600000K -p CPUWeight=100 -- /bin/sh -c '
# no compartment can be made: the program runs all the same, as it would have
out=$(run_it "$R/broken" "$R/prog" a b); rc=$?
check_has run-without-a-session-manager "$rc|$out" '^7\|ran: a b \| oom='
out=$(run_it "$R/none" "$R/prog" a); rc=$?
check_has run-without-systemd "$rc|$out" '^7\|ran: a \| oom='
out=$(env -i PATH="$R/with:/usr/bin:/bin" HOME="$R/home" PERSONAL_OS_ROOT="$R/root" PERSONAL_OS_MEMINFO="$R/meminfo" sh "$RUN" "$R/prog" x 2>&1); rc=$?
check_has run-without-a-session-folder "$rc|$out" '^7\|ran: x \| oom='
# a name with odd letters makes a tame compartment name; the program still gets its own
mkdir -p "$R/My Apps"; cp "$R/prog" "$R/My Apps/run me;rm -rf x"
out=$(run_it "$R/with" "$R/My Apps/run me;rm -rf x" 'a;b'); rc=$?
check run-odd-name "7|ran: a;b | oom=200" "$rc|$out"
check_has run-odd-name-unit "$(cat "$R/asked")" ' --unit=app-personalos-run_me_rm__rf_x-[0-9]+\.scope '
# your own numbers win over the computer's; numbers that make no sense are not used
printf 'MEMORY_SLOW_AT=40\nSWAP_AT_MOST="10"\nCPU_SHARE=50\n' > "$R/home/.config/personal-os/apps.conf"
check_has run-own-settings "$(run_it "$R/with" --show x)" 'MemoryHigh=1600000K -p MemoryMax=2600000K -p MemorySwapMax=400000K -p CPUWeight=50 '
printf 'MEMORY_SLOW_AT=100\nMEMORY_STOP_AT=100\nSWAP_AT_MOST=100\n' > "$R/home/.config/personal-os/apps.conf"
check_has run-no-limits "$(run_it "$R/with" --show x)" 'MemoryHigh=infinity -p MemoryMax=infinity -p MemorySwapMax=infinity -p CPUWeight=100 '
printf 'MEMORY_SLOW_AT=90\nMEMORY_STOP_AT=50\n' > "$R/home/.config/personal-os/apps.conf"
check_has run-stop-never-below-slow "$(run_it "$R/with" --show x)" 'MemoryHigh=3600000K -p MemoryMax=3600000K '
printf 'MEMORY_SLOW_AT=5\nMEMORY_STOP_AT=$(reboot)\nSWAP_AT_MOST=-3\nCPU_SHARE=0\nMEMORY_SLOW_AT = 2x\n' > "$R/home/.config/personal-os/apps.conf"
check_has run-senseless-settings-ignored "$(run_it "$R/with" --show x)" 'MemoryHigh=2200000K -p MemoryMax=2600000K -p MemorySwapMax=600000K -p CPUWeight=100 '
rm -f "$R/home/.config/personal-os/apps.conf"
printf 'nothing useful\n' > "$R/meminfo.bad"
check_has run-unknown-memory-size "$(env -i PATH="$R/with:/usr/bin:/bin" HOME="$R/home" XDG_RUNTIME_DIR="$R/rt" PERSONAL_OS_ROOT="$R/root" PERSONAL_OS_MEMINFO="$R/meminfo.bad" sh "$RUN" --show x)" 'MemoryHigh=infinity -p MemoryMax=infinity '
check run-nothing-to-start 2 "$(run_it "$R/with" >/dev/null 2>&1; echo $?)"
check run-unknown-option 2 "$(run_it "$R/with" --sideways x >/dev/null 2>&1; echo $?)"
# an app made to be big (a virtual PC) asks for an amount of its own: that amount to slow it,
# a tenth and 256 MB more to stop it, never more than 90 per cent of the memory (3600000K here)
check_has run-memory-own-amount "$(run_it "$R/with" --show --memory-mb 1000 x)" 'MemoryHigh=1024000K -p MemoryMax=1388544K -p MemorySwapMax=600000K -p CPUWeight=100 '
check_has run-memory-own-amount-any-order "$(run_it "$R/with" --memory-mb 1000 --show x)" 'MemoryHigh=1024000K -p MemoryMax=1388544K '
check_has run-memory-never-over-nine-tenths "$(run_it "$R/with" --show --memory-mb 9000 x)" 'MemoryHigh=3600000K -p MemoryMax=3600000K '
out=$(run_it "$R/with" --memory-mb 1000 "$R/prog" big); rc=$?
check run-memory-own-amount-runs "7|ran: big | oom=200" "$rc|$out"
check_has run-memory-own-amount-asked "$(cat "$R/asked")" ' -p MemoryHigh=1024000K -p MemoryMax=1388544K -p MemorySwapMax=600000K '
printf 'MEMORY_SLOW_AT=100\nMEMORY_STOP_AT=100\nSWAP_AT_MOST=100\n' > "$R/home/.config/personal-os/apps.conf"
check_has run-memory-own-amount-no-limit-wins "$(run_it "$R/with" --show --memory-mb 1000 x)" 'MemoryHigh=infinity -p MemoryMax=infinity '
rm -f "$R/home/.config/personal-os/apps.conf"
check_has run-memory-own-amount-unknown-total "$(env -i PATH="$R/with:/usr/bin:/bin" HOME="$R/home" XDG_RUNTIME_DIR="$R/rt" PERSONAL_OS_ROOT="$R/root" PERSONAL_OS_MEMINFO="$R/meminfo.bad" sh "$RUN" --show --memory-mb 1000 x)" 'MemoryHigh=1024000K -p MemoryMax=1388544K '
for bad in abc 0 007 -5 '' 12345678 '1 2'; do
  check "run-memory-bad-number-[$bad]" 2 "$(run_it "$R/with" --memory-mb "$bad" x >/dev/null 2>&1; echo $?)"
done
check run-memory-no-number 2 "$(run_it "$R/with" --memory-mb >/dev/null 2>&1; echo $?)"
# the settings file that comes with the system: plain numbers, in range
check apps-conf-lines "" "$(grep -v '^#' "$REPO/desktop/data/apps.conf" | grep -v '^$' | grep -Ev '^(MEMORY_SLOW_AT|MEMORY_STOP_AT|SWAP_AT_MOST|CPU_SHARE)=[0-9]+$')"
check apps-conf-values "55 65 15 100" "$(sed -n 's/^[A-Z_]*=//p' "$REPO/desktop/data/apps.conf" | tr '\n' ' ' | sed 's/ $//')"
# the desktop starts its apps through it, and is not itself among them
check launcher-uses-the-runner 1 "$(grep -c '^launch-prefix=personal-os-run$' "$T/made/.config/fuzzel/fuzzel.ini")"
check rail-uses-the-runner 11 "$(grep -c '"on-click[a-z-]*": "personal-os-run ' "$T/made/.config/waybar/config")"
check menu-uses-the-runner 5 "$(grep -c '<command>personal-os-run ' "$INC/etc/skel/.config/labwc/menu.xml")"
check desktop-itself-not-an-app 0 "$(grep -c 'personal-os-run' "$INC/etc/skel/.config/labwc/autostart" "$BIN/personal-os-desktop" | awk -F: '{s += $2} END {print s}')"
check session-manager-may-share-out-the-processor 1 "$(grep -c '^Delegate=pids memory cpu$' "$INC/etc/systemd/system/user@.service.d/10-personal-os-apps.conf")"
check desktop-memory-kept 1 "$(grep -c '^MemoryLow=300M$' "$INC/etc/systemd/system/session-.scope.d/10-personal-os-desktop.conf")"
check thrash-guard 1 "$(grep -c '^w- /sys/kernel/mm/lru_gen/min_ttl_ms - - - - 1000$' "$INC/etc/tmpfiles.d/personal-os-memory.conf")"
for p in labwc waybar Xwayland swaylock greetd pipewire NetworkManager; do
  check "never-closed-for-memory-$p" 1 "$(grep -c "[(|]${p}[|)]" "$INC/etc/default/earlyoom")"
done
# The system's own jobs in the background (package lists, trimming the disk, log rotation, ...) run at the
# lowest priority, for the processor and for the disk, so they never slow down what a person is doing.
for u in apt-daily apt-daily-upgrade dpkg-db-backup e2scrub_all fstrim logrotate man-db systemd-tmpfiles-clean; do
  check "background-job-$u" "Nice=19 CPUSchedulingPolicy=idle IOSchedulingClass=idle CPUWeight=1 IOWeight=1" \
    "$(sed -n '/^\[Service\]$/,$ { /^[A-Z]/p }' "$INC/etc/systemd/system/$u.service.d/10-personal-os-background.conf" 2>/dev/null | tr '\n' ' ' | sed 's/ $//')"
done
# ... and they are still switched on: only their priority was lowered
check background-jobs-still-on 1 "$(grep -c '^  apt-daily-upgrade.timer \\$' "$REPO/image/config/hooks/live/5200-personal-os-services.hook.chroot")"

# ---- 8c. "Apps and memory": what each app takes; sleep, wake, fast, close ---------

TASKS=$BIN/personal-os-tasks
K=$T/tasks
mkdir -p "$K/bin" "$K/apps" "$K/run" "$K/root2/etc/personal-os"
DESKPID=
DESK=
DESKS=0
WATCHPID=
SETS=0
trap 'kill "${DESKPID:-}" "${WATCHPID:-}" 2>/dev/null; rm -rf "$T"' EXIT
mkapp() { # NAME PID MEMORY-MB STORED-MB FROZEN WEIGHT [COMMAND LINE, its words parted by |]
  d=$S/cg/app-personalos-$1-$2.scope
  mkdir -p "$d" "$S/proc/$2"
  echo "$2" > "$d/cgroup.procs"
  echo $(($3 * 1048576)) > "$d/memory.current"
  echo $(($4 * 1048576)) > "$d/memory.swap.current"
  printf 'usage_usec 5000000\nuser_usec 1\n' > "$d/cpu.stat"
  printf 'populated 1\nfrozen %s\n' "$5" > "$d/cgroup.events"
  echo "$6" > "$d/cpu.weight"
  : > "$d/memory.reclaim"
  printf '%s' "${7:-$1}" | tr '|' '\0' > "$S/proc/$2/cmdline"
  printf '%s\n' "${7:-$1}" | sed 's/|.*//; s|.*/||' | cut -c 1-15 > "$S/proc/$2/comm"
}
newapps() { # a fresh set of the same made-up apps, with nothing asked of the session manager yet
  SETS=$((SETS + 1))
  S=$K/set$SETS
  mkdir -p "$S/cg" "$S/proc"
  echo "$S" > "$K/current"
  : > "$S/calls"
  mkapp chromium 2101 1412 96 0 100 '/usr/lib/chromium/chromium|--no-first-run'
  mkapp foot 2333 38 0 0 100
  mkapp personal_os_sandbox 2410 318 12 0 800 'bwrap|--unshare-all|wine|C:\Program Files\7-Zip\7zFM.exe'
  mkapp pcmanfm 2502 22 61 1 100
  mkapp gnome_calculator 2600 51 0 0 10 '/usr/bin/gnome-calculator'
  mkdir -p "$S/cg/app-personalos-gone-2999.scope"; : > "$S/cg/app-personalos-gone-2999.scope/cgroup.procs"   # ended a moment ago
  mkdir -p "$S/cg/some-other.service" "$S/cg/app-flatpak-x-1.scope"                                          # not started by the desktop
}
printf '[Desktop Entry]\nType=Application\nName=Calculator\nExec=env LANG=C gnome-calculator --new %%U\n' > "$K/apps/org.gnome.Calculator.desktop"
# a made-up session manager: it notes what it was asked, and plays stopping,
# waking and the share of the processor on the made-up files
cat > "$K/bin/systemctl" <<EOF
#!/bin/sh
S=\$(cat "$K/current")
echo "systemctl \$*" >> "\$S/calls"
case "\$2" in
  is-active) [ -e "\$S/watcher-runs" ]; exit \$? ;;
  freeze) [ ! -e "\$S/fail-freeze" ] || { echo "Failed to freeze (made up)"; exit 1; }
          echo "client 0: stopped \$3" >> "$K/desk.log"        # in the same list as the windows, to see the order
          sed -i 's/^frozen .*/frozen 1/' "\$S/cg/\$3/cgroup.events" ;;
  thaw)   sed -i 's/^frozen .*/frozen 0/' "\$S/cg/\$3/cgroup.events" ;;
  set-property) for word in "\$@"; do case \$word in CPUWeight=*) echo "\${word#CPUWeight=}" > "\$S/cg/\$4/cpu.weight" ;; esac; done ;;
esac
exit 0
EOF
cat > "$K/bin/systemd-run" <<EOF
#!/bin/sh
S=\$(cat "$K/current")
echo "systemd-run \$*" >> "\$S/calls"
[ ! -e "\$S/no-watcher" ]
EOF
printf '#!/bin/sh\nPERSONAL_OS_MEMINFO="%s/meminfo" PERSONAL_OS_ROOT="$(cat "%s/root")" exec sh "%s" "$@"\n' "$R" "$K" "$RUN" > "$K/bin/personal-os-run"
chmod +x "$K/bin/systemctl" "$K/bin/systemd-run" "$K/bin/personal-os-run"
echo "$R/root" > "$K/root"
desk() { # WINDOW...   a made-up desktop with these windows (see fake-desktop.py)
  nodesk
  DESKS=$((DESKS + 1))
  : > "$K/desk.log"
  python3 "$HERE/fake-desktop.py" "$K/run/desk$DESKS" "$K/desk.log" "$@" &
  DESKPID=$!
  _n=0
  while [ ! -S "$K/run/desk$DESKS" ] && [ $_n -lt 80 ]; do sleep 0.1; _n=$((_n + 1)); done
  DESK=desk$DESKS
}
nodesk() {
  [ -z "$DESKPID" ] || { kill "$DESKPID" 2>/dev/null; wait "$DESKPID" 2>/dev/null; }
  DESKPID=
  DESK=
}
# shellcheck disable=SC2086  # the two settings for the desktop are two words on purpose
tasks() { env -i PATH="$K/bin:/usr/bin:/bin" HOME="$R/home" PERSONAL_OS_CGROUP="$S/cg" PERSONAL_OS_PROC="$S/proc" \
  PERSONAL_OS_MEMINFO="$R/meminfo" PERSONAL_OS_APPLICATIONS="$K/apps" \
  ${DESK:+XDG_RUNTIME_DIR=$K/run WAYLAND_DISPLAY=$DESK} python3 "$TASKS" "$@" 2>&1; }
tcalls() { sed 's/ --description=.*--setenv=PATH=[^ ]*//; s| [^ ]*python3[^ ]* | PYTHON |' "$S/calls" | tr '\n' ';'; }
asked() { sed 's/^client [0-9]*: //' "$K/desk.log" | tr '\n' ';'; }           # what the desktop was asked about windows
frozen() { sed -n 's/^frozen //p' "$S/cg/app-personalos-$1.scope/cgroup.events"; }
THE_WINDOWS='chromium-browser:New_Tab:front foot:Terminal:shown 7zFM.exe:7-Zip:shown pcmanfm:Files:away org.gnome.Calculator:Calculator:shown'

# the list: names people know, the biggest first, and what each is doing
newapps
check tasks-list "app-personalos-chromium-2101.scope|Web browser|1412|96|running
app-personalos-personal_os_sandbox-2410.scope|7zFM.exe (.exe)|318|12|fast
app-personalos-gnome_calculator-2600.scope|Calculator|51|0|resting
app-personalos-foot-2333.scope|Terminal|38|0|running
app-personalos-pcmanfm-2502.scope|Files|22|61|sleeping" "$(tasks --list)"
check tasks-no-apps "0|" "$(env -i PATH=/usr/bin:/bin PERSONAL_OS_CGROUP="$K/none" python3 "$TASKS" --list; echo "$?|")"
check tasks-windows-need-a-desktop 3 "$(tasks --windows >/dev/null 2>&1; echo $?)"

# whose the windows are: by the program's name, by the menu entry a window
# names, by the .exe program inside a compartment; and one that is nobody's
# shellcheck disable=SC2086
desk $THE_WINDOWS 'xdg-desktop-portal-gtk:Open File:shown'
check tasks-windows "chromium-browser|New_Tab|front|app-personalos-chromium-2101.scope
foot|Terminal|shown|app-personalos-foot-2333.scope
7zFM.exe|7-Zip|shown|app-personalos-personal_os_sandbox-2410.scope
pcmanfm|Files|away|app-personalos-pcmanfm-2502.scope
org.gnome.Calculator|Calculator|shown|app-personalos-gnome_calculator-2600.scope
xdg-desktop-portal-gtk|Open File|shown|-" "$(tasks --windows)"
check tasks-same-program "True False True True False False" "$(python3 - "$TASKS" <<'EOF'
import importlib.machinery, importlib.util, sys
loader = importlib.machinery.SourceFileLoader("tasks", sys.argv[1])
tasks = importlib.util.module_from_spec(importlib.util.spec_from_loader("tasks", loader))
loader.exec_module(tasks)
print(*(tasks.same_program(one, other) for one, other in (
    ("libreoffice", "libreoffice_writer"), ("foot", "footclient"), ("chromium", "chromium"),
    ("gimp_2.10", "gimp"), ("organizer", "org"), ("calculator", "gnome_calculator"))))
EOF
)"

# the web browser is called the same, whichever one it is and however it was started (the rail starts it through
# personal-os-browser, an old menu entry may start Chrome or Chromium by their own names)
check tasks-title-web-browser "Web browser|Web browser|Web browser|Web browser" "$(python3 - "$TASKS" <<'EOF'
import importlib.machinery, importlib.util, sys
loader = importlib.machinery.SourceFileLoader("tasks", sys.argv[1])
tasks = importlib.util.module_from_spec(importlib.util.spec_from_loader("tasks", loader))
loader.exec_module(tasks)
print(*(tasks.title_of(name, [["/opt/google/chrome/chrome", "--no-first-run"]])
        for name in ("personal_os_browser", "google_chrome_stable", "google_chrome", "chromium")), sep="|")
EOF
)"

# a virtual PC is called by the name it was given
check tasks-title-virtual-pc "win11 (virtual PC)|Virtual PC|win11 (virtual PC)|Terminal" "$(python3 - "$TASKS" <<'EOF'
import importlib.machinery, importlib.util, sys
loader = importlib.machinery.SourceFileLoader("tasks", sys.argv[1])
tasks = importlib.util.module_from_spec(importlib.util.spec_from_loader("tasks", loader))
loader.exec_module(tasks)
print(tasks.title_of("qemu_system_x86_64", [["qemu-system-x86_64", "-name", "win11", "-m", "4096"]]),
      tasks.title_of("qemu_system_x86_64", [["qemu-system-x86_64", "-m", "4096"]]),
      tasks.title_of("qemu_system_x86_64", [["sh"], ["qemu-system-x86_64", "-name", "win11,debug-threads=on"]]),
      tasks.title_of("foot", [["foot"]]), sep="|")
EOF
)"
# a terminal with the program's name in a command line (a search for it) is still a terminal
check tasks-title-terminal-that-mentions-qemu "Terminal|Terminal" "$(python3 - "$TASKS" <<'EOF'
import importlib.machinery, importlib.util, sys
loader = importlib.machinery.SourceFileLoader("tasks", sys.argv[1])
tasks = importlib.util.module_from_spec(importlib.util.spec_from_loader("tasks", loader))
loader.exec_module(tasks)
print(tasks.title_of("foot", [["foot"], ["pgrep", "-f", "qemu-system-x86_64", "-name", "sectest"]]),
      tasks.title_of("foot", [["foot"], ["sh", "-c", "pgrep -f qemu-system-x86_64"], ["qemu-system-x86_64", "-name", "x"]]), sep="|")
EOF
)"

# ... also when it runs in its safety cage (the compartment is then the cage's), and the cage of a .exe program stays what it was
check tasks-title-virtual-pc-in-the-cage "win11 (virtual PC)|My PC (virtual PC)|Virtual PC|notepad.exe (.exe)|.exe program" "$(python3 - "$TASKS" <<'EOF'
import importlib.machinery, importlib.util, sys
loader = importlib.machinery.SourceFileLoader("tasks", sys.argv[1])
tasks = importlib.util.module_from_spec(importlib.util.spec_from_loader("tasks", loader))
loader.exec_module(tasks)
print(tasks.title_of("personal_os_sandbox", [["sh", "/usr/local/bin/personal-os-sandbox", "--no-gpu", "--", "qemu-system-x86_64", "-name", "win11", "-m", "4096"],
                                              ["bwrap", "--unshare-all", "--", "qemu-system-x86_64", "-name", "win11", "-m", "4096"]]),
      tasks.title_of("personal_os_sandbox", [["bwrap", "--unshare-all", "--", "/usr/bin/qemu-system-x86_64", "-name", "My PC", "-m", "4096"]]),
      tasks.title_of("personal_os_sandbox", [["bwrap", "--", "qemu-system-x86_64", "-m", "4096"]]),
      tasks.title_of("personal_os_sandbox", [["bwrap", "--", "wine", "C:\\\\windows\\\\notepad.exe"]]),
      tasks.title_of("personal_os_sandbox", [["bwrap", "--", "wine", "-name"]]), sep="|")
EOF
)"

# sleep: the windows are put away first, the watcher is started, then the app
# is stopped and the kernel asked for all of its memory
out=$(tasks --sleep app-personalos-chromium-2101.scope); rc=$?
check tasks-sleep "0|asleep; about 0 MB of memory freed" "$rc|$out"
check tasks-sleep-puts-the-window-away-first "set_minimized chromium-browser;stopped app-personalos-chromium-2101.scope;" "$(asked)"
check tasks-sleep-order "systemctl --user is-active --quiet personal-os-tasks-watch.service;systemd-run --user --quiet --collect --unit=personal-os-tasks-watch.service --property=Restart=always --property=RestartSec=1 PYTHON $TASKS --watch;systemctl --user freeze app-personalos-chromium-2101.scope;systemctl --user set-property --runtime app-personalos-chromium-2101.scope MemorySwapMax=infinity;" "$(tcalls)"
check_has tasks-watcher-knows-the-desktop "$(cat "$S/calls")" "^systemd-run .* --setenv=WAYLAND_DISPLAY=$DESK --setenv=XDG_RUNTIME_DIR=$K/run --setenv=PATH="
check tasks-sleep-asks-the-kernel-for-all-of-it "$((1412 * 1048576)) swappiness=200" "$(cat "$S/cg/app-personalos-chromium-2101.scope/memory.reclaim")"
check_has tasks-sleeping-in-the-list "$(tasks --list)" '^app-personalos-chromium-2101\.scope\|Web browser\|1412\|96\|sleeping$'
check_has tasks-sleeping-window-is-away "$(tasks --windows)" '^chromium-browser\|New_Tab\|away\|'
check tasks-sleep-twice "asleep already" "$(tasks --sleep app-personalos-chromium-2101.scope)"
# wake: let it go on, and call its windows back to the front
: > "$S/calls"; : > "$K/desk.log"
out=$(tasks --wake app-personalos-chromium-2101.scope)
check tasks-wake "awake|systemctl --user thaw app-personalos-chromium-2101.scope;systemctl --user set-property --runtime app-personalos-chromium-2101.scope MemorySwapMax=600000K;|unset_minimized chromium-browser;activate chromium-browser;" "$out|$(tcalls)|$(asked)"
check_has tasks-woken-window-is-in-front "$(tasks --windows)" '^chromium-browser\|New_Tab\|front\|'
check tasks-wake-awake "awake already" "$(tasks --wake app-personalos-chromium-2101.scope)"
# a second sleep finds the watcher running and does not start another
touch "$S/watcher-runs"; : > "$S/calls"
tasks --sleep app-personalos-foot-2333.scope >/dev/null
check tasks-one-watcher "systemctl --user is-active --quiet personal-os-tasks-watch.service;systemctl --user freeze app-personalos-foot-2333.scope;systemctl --user set-property --runtime app-personalos-foot-2333.scope MemorySwapMax=infinity;" "$(tcalls)"

# an app is NOT stopped while a window of it stays on the screen: a window
# that will not be put away, no desktop to ask, a desktop that is not there
newapps
desk 'chromium:New_Tab:shown' 'foot:Terminal:front:stubborn'
out=$(tasks --sleep app-personalos-foot-2333.scope); rc=$?
check tasks-stubborn-window-rests "0|resting (its windows could not be put away, so it is not stopped); about 0 MB of memory freed" "$rc|$out"
check tasks-stubborn-window-not-stopped "0|systemctl --user set-property --runtime app-personalos-foot-2333.scope CPUWeight=10;" "$(frozen foot-2333)|$(tcalls)"
check tasks-stubborn-window-squeezed "$((38 * 1048576)) swappiness=200" "$(cat "$S/cg/app-personalos-foot-2333.scope/memory.reclaim")"
check_has tasks-resting-in-the-list "$(tasks --list)" '\|Terminal\|38\|0\|resting$'
: > "$S/calls"
check tasks-resting-wakes "awake|systemctl --user set-property --runtime app-personalos-foot-2333.scope CPUWeight=100;" "$(tasks --wake app-personalos-foot-2333.scope)|$(tcalls)"
nodesk
newapps
out=$(tasks --sleep app-personalos-chromium-2101.scope)
check_has tasks-no-desktop-rests "$out" '^resting \('
check tasks-no-desktop-not-stopped "0|systemctl --user set-property --runtime app-personalos-chromium-2101.scope CPUWeight=10;" "$(frozen chromium-2101)|$(tcalls)"
newapps
: > "$K/run/nothing"
out=$(env -i PATH="$K/bin:/usr/bin:/bin" HOME="$R/home" PERSONAL_OS_CGROUP="$S/cg" PERSONAL_OS_PROC="$S/proc" PERSONAL_OS_MEMINFO="$R/meminfo" \
  XDG_RUNTIME_DIR="$K/run" WAYLAND_DISPLAY=nothing python3 "$TASKS" --sleep app-personalos-chromium-2101.scope 2>&1)
check_has tasks-broken-desktop-rests "$out" '^resting \('
# ... nor when nothing would wake it: the watcher cannot be started. Its window comes back.
newapps
touch "$S/no-watcher"
desk 'chromium:New_Tab:front' 'foot:Terminal:shown'
out=$(tasks --sleep app-personalos-chromium-2101.scope)
check_has tasks-no-watcher-rests "$out" '^resting \('
check tasks-no-watcher-not-stopped "0|set_minimized chromium;unset_minimized chromium;activate chromium;" "$(frozen chromium-2101)|$(asked)"
# ... and when the session manager cannot stop it, it says so and the window comes back
newapps
touch "$S/fail-freeze"; : > "$K/desk.log"
out=$(tasks --sleep app-personalos-chromium-2101.scope); rc=$?
check tasks-sleep-fails "1|Failed to freeze (made up)|set_minimized chromium;unset_minimized chromium;activate chromium;" "$rc|$out|$(asked)"
check tasks-sleep-fails-squeezes-nothing "" "$(cat "$S/cg/app-personalos-chromium-2101.scope/memory.reclaim")"
# an app without a window is stopped when every window on the screen is
# somebody else's, and rests when one could be its own
newapps
out=$(tasks --sleep app-personalos-personal_os_sandbox-2410.scope)
check tasks-no-window-sleeps "asleep; about 0 MB of memory freed|1" "$out|$(frozen personal_os_sandbox-2410)"
newapps
desk 'chromium:New_Tab:front' 'mystery:Whose is this:shown'
out=$(tasks --sleep app-personalos-personal_os_sandbox-2410.scope)
check_has tasks-unknown-window-rests "$out" '^resting \('
check tasks-unknown-window-not-stopped 0 "$(frozen personal_os_sandbox-2410)"

# the watcher: a sleeping app goes on when its window is called back (as the
# rail does on a click), and not before
newapps
# shellcheck disable=SC2086
desk $THE_WINDOWS
tasks --watch > "$K/watch.out" 2>&1 &
WATCHPID=$!
sleep 1.5
check tasks-watcher-waits "" "$(tcalls)"
env -i XDG_RUNTIME_DIR="$K/run" WAYLAND_DISPLAY="$DESK" python3 - "$TASKS" <<'EOF'
import importlib.machinery, importlib.util, sys
loader = importlib.machinery.SourceFileLoader("tasks", sys.argv[1])
tasks = importlib.util.module_from_spec(importlib.util.spec_from_loader("tasks", loader))
loader.exec_module(tasks)
desk = tasks.screen()
for window in desk.windows.values():
    if window["app_id"] == "pcmanfm":
        desk.call_back(window)
desk.sync()
EOF
_n=0
while [ ! -s "$S/calls" ] && [ $_n -lt 50 ]; do sleep 0.1; _n=$((_n + 1)); done
sleep 0.3
check tasks-watcher-wakes "systemctl --user thaw app-personalos-pcmanfm-2502.scope;systemctl --user set-property --runtime app-personalos-pcmanfm-2502.scope MemorySwapMax=600000K;|0|still watching" \
  "$(tcalls)|$(frozen pcmanfm-2502)|$(kill -0 "$WATCHPID" 2>/dev/null && echo 'still watching')"
kill "$WATCHPID" 2>/dev/null; wait "$WATCHPID" 2>/dev/null; WATCHPID=
check tasks-watch-needs-a-desktop 3 "$(DESK='' tasks --watch >/dev/null 2>&1; echo $?)"

# fast and ordinary; everything for one app; all awake again
newapps
touch "$S/watcher-runs"
# shellcheck disable=SC2086
desk $THE_WINDOWS
out=$(tasks --fast app-personalos-foot-2333.scope)
check tasks-fast "fast|systemctl --user set-property --runtime app-personalos-foot-2333.scope CPUWeight=800 MemoryHigh=infinity;" "$out|$(tcalls)"
: > "$S/calls"
out=$(tasks --normal app-personalos-personal_os_sandbox-2410.scope)
check tasks-normal "an ordinary share again|systemctl --user set-property --runtime app-personalos-personal_os_sandbox-2410.scope CPUWeight=100 MemoryHigh=2200000K;" "$out|$(tcalls)"
: > "$S/calls"
out=$(tasks --fast app-personalos-pcmanfm-2502.scope)       # a sleeping app is woken to be made fast
check tasks-fast-wakes "fast|systemctl --user thaw app-personalos-pcmanfm-2502.scope;systemctl --user set-property --runtime app-personalos-pcmanfm-2502.scope MemorySwapMax=600000K;systemctl --user set-property --runtime app-personalos-pcmanfm-2502.scope CPUWeight=800 MemoryHigh=infinity;" "$out|$(tcalls)"
newapps
touch "$S/watcher-runs"
# shellcheck disable=SC2086
desk $THE_WINDOWS
out=$(tasks --sleep-others app-personalos-chromium-2101.scope)   # not the app itself, not what sleeps or rests already
check tasks-sleep-others "2 other apps asleep, about 0 MB of memory freed|1 1 0|set_minimized 7zFM.exe;stopped app-personalos-personal_os_sandbox-2410.scope;set_minimized foot;stopped app-personalos-foot-2333.scope;" \
  "$out|$(frozen personal_os_sandbox-2410) $(frozen foot-2333) $(frozen chromium-2101)|$(asked)"
newapps
touch "$S/watcher-runs"
# shellcheck disable=SC2086
desk $THE_WINDOWS
out=$(tasks --all-for app-personalos-foot-2333.scope)
check tasks-all-for "fast; 2 other apps asleep, about 0 MB of memory freed|800|1 1 0" \
  "$out|$(cat "$S/cg/app-personalos-foot-2333.scope/cpu.weight")|$(frozen chromium-2101) $(frozen personal_os_sandbox-2410) $(frozen foot-2333)"
check tasks-wake-all "4 apps woken|0 0 0 100" "$(tasks --wake-all)|$(frozen chromium-2101) $(frozen personal_os_sandbox-2410) $(frozen pcmanfm-2502) $(cat "$S/cg/app-personalos-gnome_calculator-2600.scope/cpu.weight")"
# the shares follow what the person set for all apps (apps.conf)
newapps
printf 'CPU_SHARE=200\n' > "$K/root2/etc/personal-os/apps.conf"
echo "$K/root2" > "$K/root"
tasks --fast app-personalos-foot-2333.scope >/dev/null
check tasks-fast-follows-the-settings "systemctl --user set-property --runtime app-personalos-foot-2333.scope CPUWeight=1600 MemoryHigh=infinity;" "$(tcalls)"
echo "$R/root" > "$K/root"

# while the phone system runs it has a line of its own, sorted in with the
# apps; it can be stopped, and none of the other words touch it
newapps
mkdir -p "$K/phone"
# (2659 MB counted by the kernel, 1500 of them copies of files, of which 65 are shared memory and no copies)
echo $((2659 * 1048576)) > "$K/phone/memory.current"; echo $((80 * 1048576)) > "$K/phone/memory.swap.current"
printf 'anon %s\nfile %s\nkernel 1000\nshmem %s\n' $((1100 * 1048576)) $((1500 * 1048576)) $((65 * 1048576)) > "$K/phone/memory.stat"
printf 'usage_usec 900\n' > "$K/phone/cpu.stat"
printf '#!/bin/sh\necho "phone-system $*" >> "%s/current-calls"\n' "$K" > "$K/bin/phone-system"; chmod +x "$K/bin/phone-system"
out=$(env PATH="$K/bin:/usr/bin:/bin" HOME="$R/home" PERSONAL_OS_CGROUP="$S/cg" PERSONAL_OS_PROC="$S/proc" PERSONAL_OS_MEMINFO="$R/meminfo" PERSONAL_OS_APPLICATIONS="$K/apps" PERSONAL_OS_PHONE_CGROUP="$K/phone" python3 "$TASKS" --list)
check tasks-phone-line "app-personalos-chromium-2101.scope|Web browser|1412|96|running
phone|Phone system (with all its apps)|1224|80|running
app-personalos-personal_os_sandbox-2410.scope|7zFM.exe (.exe)|318|12|fast" "$(printf '%s\n' "$out" | head -n 3)"
check tasks-no-phone-line 0 "$(tasks --list | grep -c '^phone|')"
# The phone system's own helpers on this side (its session, the commands that open
# its windows) are no apps of their own, and a phone app's window is no
# stranger: a program without a window is still stopped while one is open
mkapp waydroid 2700 30 0 0 100 'python3|/usr/bin/waydroid|session|start'
check tasks-phone-helpers-not-listed 0 "$(tasks --list | grep -c 'waydroid')"
# the program that starts a virtual PC (and keeps its TPM) is no app of its own either; the virtual PC itself, QEMU in
# its cage, is listed under the name it was given
mkapp personal_os_vm 2800 9 0 0 100 'sh|/usr/bin/personal-os-vm|start|sectest'
mkapp personal_os_sandbox 2810 1100 0 0 100 'bwrap|--unshare-all|--|qemu-system-x86_64|-name|sectest|-m|1024'
check tasks-vm-starter-not-listed 0 "$(tasks --list | grep -c 'personal_os_vm')"
check tasks-vm-itself-listed 1 "$(tasks --list | grep -c '^app-personalos-personal_os_sandbox-2810\.scope|sectest (virtual PC)|1100|')"
desk 'chromium:New_Tab:front' 'waydroid.org.fdroid.fdroid:F-Droid:shown'
out=$(tasks --sleep app-personalos-personal_os_sandbox-2410.scope)
check tasks-phone-window-is-no-stranger "asleep; about 0 MB of memory freed|1" "$out|$(frozen personal_os_sandbox-2410)"
nodesk
# what an app takes: the kernel's count less the copies of files it keeps for speed
newapps
printf 'anon %s\nfile %s\nshmem %s\n' $((20 * 1048576)) $((30 * 1048576)) $((6 * 1048576)) > "$S/cg/app-personalos-foot-2333.scope/memory.stat"
check_has tasks-file-copies-not-counted "$(tasks --list)" '^app-personalos-foot-2333\.scope\|Terminal\|14\|0\|running$'
out=$(env PATH="$K/bin:/usr/bin:/bin" HOME="$R/home" PERSONAL_OS_CGROUP="$S/cg" PERSONAL_OS_PROC="$S/proc" PERSONAL_OS_MEMINFO="$R/meminfo" PERSONAL_OS_PHONE_CGROUP="$K/phone" python3 "$TASKS" --stop-phone; echo "rc=$?")
check tasks-stop-phone "The phone system is stopped
rc=0|phone-system --stop" "$out|$(cat "$K/current-calls")"
for word in --sleep --close --fast; do
  check "tasks-phone-is-no-app$word" 1 "$(env PATH="$K/bin:/usr/bin:/bin" PERSONAL_OS_CGROUP="$S/cg" PERSONAL_OS_PROC="$S/proc" PERSONAL_OS_PHONE_CGROUP="$K/phone" python3 "$TASKS" "$word" phone >/dev/null 2>&1; echo $?)"
done
check tasks-phone-untouched "" "$(tcalls)"

# close: a sleeping app is woken first (asleep it could not end), or ended without asking
newapps
tasks --close app-personalos-pcmanfm-2502.scope >/dev/null
check tasks-close-sleeping "systemctl --user thaw app-personalos-pcmanfm-2502.scope;systemctl --user set-property --runtime app-personalos-pcmanfm-2502.scope MemorySwapMax=600000K;systemctl --user kill --signal=TERM app-personalos-pcmanfm-2502.scope;" "$(tcalls)"
newapps
tasks --close-now app-personalos-pcmanfm-2502.scope >/dev/null
check tasks-close-now "systemctl --user kill --signal=KILL app-personalos-pcmanfm-2502.scope;" "$(tcalls)"
# names that are not an app's: nothing is done
newapps
for bad in app-personalos-nothing-1.scope ../../etc some-other.service app-personalos-gone-2999.scope 'app-personalos-x-1.scope; reboot'; do
  out=$(tasks --close "$bad"); rc=$?
  check "tasks-no-such-app-$bad" "1|" "$rc|$(tcalls)"
done
check tasks-needs-a-name 2 "$(tasks --sleep >/dev/null 2>&1; echo $?)"
check tasks-unknown-option 2 "$(tasks --sideways >/dev/null 2>&1; echo $?)"
check_has tasks-help "$(tasks --help)" 'only stopped when its windows could be put away first'
nodesk

# all of the memory, in parts that add up to the whole (100 %): made-up copies of the kernel's files (see memory-test.py)
memory_out=$(timeout 120 python3 "$HERE/memory-test.py" "$BIN/personal-os-tasks" 2>&1)
PASS=$((PASS + $(printf '%s\n' "$memory_out" | grep -c '^ok ')))
memory_bad=$(printf '%s\n' "$memory_out" | grep -v '^ok ' | grep -v '^memory-test: all passed' | head -n 40)
if [ -n "$memory_bad" ]; then
  FAIL=$((FAIL + 1))
  printf 'FAIL memory-parts\n%s\n' "$memory_bad"
fi
check memory-parts-ran-all-its-checks yes "$([ "$(printf '%s\n' "$memory_out" | grep -c '^ok ')" -ge 90 ] && echo yes || echo no)"
check tasks-help-tells-about-the-parts yes "$(tasks --help | grep -q -e '--memory' && echo yes || echo no)"

# it is reachable: the rail's dial, the dial on every window's title, the desktop's menu, the launcher
check rail-has-the-dial 1 "$(grep -c '"on-click": "personal-os-run personal-os-tasks"' "$T/made/.config/waybar/config")"
check_has rail-dial-changes-colour "$(cat "$T/made/.config/waybar/style.css")" '^#memory\.full \{ background-image: url\("/usr/share/personal-os/shell/dial-full\.png"\); \}$'
check window-titles-have-the-dial 1 "$(grep -c '<layout>menu:iconify,max,close</layout>' "$INC/etc/skel/.config/labwc/rc.xml")"
check_has window-dial-opens-it "$(tr -d '\n' < "$INC/etc/skel/.config/labwc/rc.xml")" '<context name="WindowMenu"> *<mousebind button="Left" action="Click"> *<action name="Focus" /> *<action name="Raise" /> *<action name="Execute"><command>personal-os-run personal-os-tasks</command>'
# Menus open on a right click only. labwc has bindings of its own that open a menu on a left or a middle click
# (on the desktop, on a window's icon); rc.xml must replace or empty them. A later binding for the same button and
# click replaces the built-in one, and one with no action empties it (deduplicate_mouse_bindings in src/config/rcxml.c
# and include/config/default-bindings.h of labwc 0.8.3, the version of the image). Seen on a real labwc (0.7.1,
# started without a screen): with the old file a left click on the desktop opened the menu; with this one only a
# right click does.
cat > "$T/rc-menus.py" <<'PY'
import sys
import xml.etree.ElementTree as ET
# the built-in bindings of labwc 0.8.3 that show a menu: (context, button, click)
effective = {("Root", "Left", "Press"): ["ShowMenu"], ("Root", "Right", "Press"): ["ShowMenu"],
             ("Root", "Middle", "Press"): ["ShowMenu"], ("Title", "Right", "Click"): ["ShowMenu"],
             ("WindowMenu", "Left", "Click"): ["ShowMenu"], ("WindowMenu", "Right", "Click"): ["ShowMenu"],
             ("Icon", "Left", "Click"): ["ShowMenu"], ("Icon", "Right", "Click"): ["ShowMenu"]}
for context in ET.parse(sys.argv[1]).getroot().iter("context"):
    for bind in context.iter("mousebind"):
        key = (context.get("name"), bind.get("button"), bind.get("action"))
        actions = [a.get("name") for a in bind.findall("action")]
        if actions:
            effective[key] = actions
        else:
            effective.pop(key, None)
print("".join("%s %s %s;" % key for key, actions in sorted(effective.items()) if "ShowMenu" in actions))
PY
check rc-menus-only-on-right-click "Icon Right Click;Root Right Press;Title Right Click;WindowMenu Right Click;" "$(python3 "$T/rc-menus.py" "$INC/etc/skel/.config/labwc/rc.xml")"
# the desktop's menu has no power entries; they are behind the rail's power button, Ctrl + Alt + Delete and Win + L
check menu-has-no-power-entries 0 "$(grep -c -E 'swaylock|systemctl|<action name="Exit"' "$INC/etc/skel/.config/labwc/menu.xml")"
check rail-has-no-power-button-from-the-start 0 "$(grep -c '"on-click": "personal-os-power"' "$T/made/.config/waybar/config")"
check_has power-keys-ctrl-alt-delete "$(tr -d '\n' < "$INC/etc/skel/.config/labwc/rc.xml")" '<keybind key="C-A-Delete"> *<action name="Execute"><command>personal-os-power</command>'
check_has power-keys-win-l "$(tr -d '\n' < "$INC/etc/skel/.config/labwc/rc.xml")" '<keybind key="W-l"> *<action name="Execute"><command>swaylock -f</command>'
# Ctrl + W closes the active window (the Close action, which a program with unsaved work answers with its own question); one key
# for it only, and the lines that say so are the only difference between the keys of 0.3.8 (old-homes, folder 17) and those of 0.3.9
# to 0.4.4 (folder 18); what 0.4.5 changed in the keys is checked with the Start menu (start-menu-keys-are-the-only-change-...)
check_has close-key-ctrl-w "$(tr -d '\n' < "$INC/etc/skel/.config/labwc/rc.xml")" '<keybind key="C-w"> *<action name="Close" */> *</keybind>'
check close-key-ctrl-w-is-bound-once 1 "$(grep -c 'key="C-w"' "$INC/etc/skel/.config/labwc/rc.xml")"
awk '/<!-- Ctrl \+ W closes the window/ { skip = 1 } skip { if ($0 ~ /<\/keybind>/) skip = 0; next } { print }' "$HERE/data/old-homes/18-e2e6c54/rc.xml" > "$T/rc-without-ctrl-w.xml"
check close-key-is-the-only-change-to-the-keys-of-0.3.8 "" "$(diff "$T/rc-without-ctrl-w.xml" "$HERE/data/old-homes/17-3ff7938/rc.xml")"
check close-key-the-comment-says-how-to-take-it-away 1 "$(grep -c 'delete the three lines below and choose "Reload settings"' "$INC/etc/skel/.config/labwc/rc.xml")"
missing=
for f in shell/dial.png shell/dial-tight.png shell/dial-full.png; do [ -s "$INC/usr/share/personal-os/$f" ] || missing="$missing $f"; done
for f in menu-active.png menu-inactive.png menu_hover-active.png menu_hover-inactive.png; do [ -s "$INC/usr/share/themes/PersonalOS/labwc/$f" ] || missing="$missing $f"; done
check dial-pictures "" "$missing"
if command -v desktop-file-validate >/dev/null 2>&1; then
  check tasks-entry "" "$(desktop-file-validate "$REPO/desktop/data/personal-os-tasks.desktop" 2>&1)"
  check wallpaper-entry "" "$(desktop-file-validate "$REPO/desktop/data/personal-os-wallpaper.desktop" 2>&1)"
  check usb-entry "" "$(desktop-file-validate "$REPO/desktop/data/personal-os-usb.desktop" 2>&1)"
  check cmd-entry "" "$(desktop-file-validate "$REPO/desktop/data/personal-os-cmd.desktop" 2>&1)"
  check powershell-entry "" "$(desktop-file-validate "$REPO/desktop/data/personal-os-powershell.desktop" 2>&1)"
  check power-entry "" "$(desktop-file-validate "$REPO/desktop/data/personal-os-power.desktop" 2>&1)"
fi

# ---- 8d. the screen is not locked while a song or a video plays: personal-os-idle ---------------------
# (made-up busctl, pactl, swaylock and pgrep: what players say, what sound there is, and what was asked)
IDLE=$BIN/personal-os-idle
I=$T/idle
mkdir -p "$I/bin" "$I/run" "$I/only"
chmod 700 "$I/run"
printf '#!/bin/sh\ncase "$*" in\n  *" list") cat "%s/names" 2>/dev/null ;;\n  *get-property*) printf "s \\"%%s\\"\\n" "$(cat "%s/status" 2>/dev/null)" ;;\nesac\n' "$I" "$I" > "$I/bin/busctl"
printf '#!/bin/sh\ncat "%s/sinks" 2>/dev/null\n' "$I" > "$I/bin/pactl"
printf '#!/bin/sh\necho "swaylock $*" >> "%s/locks"\n' "$I" > "$I/bin/swaylock"
printf '#!/bin/sh\n[ -e "%s/locked" ]\n' "$I" > "$I/bin/pgrep"
chmod +x "$I/bin/busctl" "$I/bin/pactl" "$I/bin/swaylock" "$I/bin/pgrep"
# a path with neither busctl nor pactl, for "no way to know"
for _c in id stat awk grep sleep date cat rm mkdir setsid sh; do
  _w=$(command -v "$_c" 2>/dev/null) && ln -sf "$_w" "$I/only/$_c"
done
cp "$I/bin/swaylock" "$I/bin/pgrep" "$I/only/"
idle() { # PATH-DIR args...
  _d=$1; shift
  env -i PATH="$_d:/usr/bin:/bin" XDG_RUNTIME_DIR="$I/run" PERSONAL_OS_IDLE_INTERVAL=1 "$@"
}
alive() { # PID: is the program still running? (one that has ended but was not collected yet is not)
  [ -n "$1" ] && kill -0 "$1" 2>/dev/null && ! grep -q '^State:[[:space:]]*Z' "/proc/$1/status" 2>/dev/null
}
idle_reset() {
  [ -f "$I/run/personal-os-idle-$(id -u)/waiting.pid" ] && kill "$(cat "$I/run/personal-os-idle-$(id -u)/waiting.pid")" 2>/dev/null
  rm -f "$I/names" "$I/status" "$I/sinks" "$I/locks" "$I/locked"
  rm -rf "${I:?}/run/personal-os-idle-$(id -u)"
}
MPRIS='org.mpris.MediaPlayer2.chromium.instance4242  4242 chromium user :1.77 -    -  -
org.freedesktop.Notifications                          1 mako     user :1.2  -    -  -'
playing() { idle "$I/bin" "$IDLE" playing >/dev/null 2>&1; echo $?; }
waiting_file=$I/run/personal-os-idle-$(id -u)/waiting.pid
idle_reset
check idle-nothing-playing 1 "$(playing)"
printf '%s\n' "$MPRIS" > "$I/names"; echo Playing > "$I/status"
check idle-player-playing 0 "$(playing)"
echo Paused > "$I/status"
check idle-player-paused 1 "$(playing)"
echo Stopped > "$I/status"
check idle-player-stopped 1 "$(playing)"
printf 'org.freedesktop.Notifications  1 mako user :1.2 - - -\n' > "$I/names"; echo Playing > "$I/status"
check idle-other-services-do-not-count 1 "$(playing)"
idle_reset
printf 'Sink Input #7\n\tCorked: no\n\tMute: no\n' > "$I/sinks"
check idle-sound-coming-out 0 "$(playing)"
printf 'Sink Input #7\n\tCorked: yes\n\tMute: no\n' > "$I/sinks"
check idle-sound-paused 1 "$(playing)"
idle_reset
printf 'Sink Input #7\n\tCorked: no\n' > "$I/sinks"
check idle-no-tools-no-way-to-know 1 "$(idle "$I/only" "$IDLE" playing >/dev/null 2>&1; echo $?)"
check idle-bad-word 2 "$(idle "$I/bin" "$IDLE" nonsense >/dev/null 2>&1; echo $?)"
check idle-no-word 2 "$(idle "$I/bin" "$IDLE" >/dev/null 2>&1; echo $?)"

# nothing plays: locked at once
idle_reset
idle "$I/bin" "$IDLE" lock >/dev/null 2>&1
check idle-lock-at-once "swaylock -f" "$(cat "$I/locks" 2>/dev/null)"
check idle-lock-at-once-nothing-waits no "$([ -e "$waiting_file" ] && echo yes || echo no)"
# already locked: not a second time
idle_reset; : > "$I/locked"
idle "$I/bin" "$IDLE" lock >/dev/null 2>&1
check idle-lock-not-twice no "$([ -e "$I/locks" ] && echo yes || echo no)"
# something plays: not locked, and one waiting that is not started a second time
idle_reset
printf '%s\n' "$MPRIS" > "$I/names"; echo Playing > "$I/status"
idle "$I/bin" "$IDLE" lock >/dev/null 2>&1
check idle-playing-not-locked no "$([ -e "$I/locks" ] && echo yes || echo no)"
sleep 1
_w1=$(cat "$waiting_file" 2>/dev/null)
check idle-playing-somebody-waits yes "$(case $_w1 in ''|*[!0-9]*) echo no ;; *) alive "$_w1" && echo yes || echo no ;; esac)"
idle "$I/bin" "$IDLE" lock >/dev/null 2>&1
check idle-waits-only-once "$_w1" "$(cat "$waiting_file" 2>/dev/null)"
sleep 2
check idle-still-playing-still-not-locked no "$([ -e "$I/locks" ] && echo yes || echo no)"
# the music stops: locked, once, and nothing waits any more
echo Paused > "$I/status"
_i=0; while [ "$_i" -lt 12 ] && [ ! -e "$I/locks" ]; do sleep 0.5; _i=$((_i + 1)); done
check idle-stopped-locked "swaylock -f" "$(cat "$I/locks" 2>/dev/null)"
sleep 1
check idle-locked-nothing-waits no "$([ -e "$waiting_file" ] && echo yes || echo no)"
check idle-waiting-ended no "$(alive "$_w1" && echo yes || echo no)"
# somebody comes back while it plays: no lock later, when it stops
idle_reset
printf '%s\n' "$MPRIS" > "$I/names"; echo Playing > "$I/status"
idle "$I/bin" "$IDLE" lock >/dev/null 2>&1
sleep 0.4
_w2=$(cat "$waiting_file" 2>/dev/null)
idle "$I/bin" "$IDLE" resume >/dev/null 2>&1
check idle-resume-takes-the-note-away no "$([ -e "$waiting_file" ] && echo yes || echo no)"
echo Paused > "$I/status"
sleep 3
check idle-resume-no-lock-later no "$([ -e "$I/locks" ] && echo yes || echo no)"
check idle-resume-waiting-ended no "$(alive "$_w2" && echo yes || echo no)"
# a long time of playing: locked anyway when the limit is reached
idle_reset
printf '%s\n' "$MPRIS" > "$I/names"; echo Playing > "$I/status"
env -i PATH="$I/bin:/usr/bin:/bin" XDG_RUNTIME_DIR="$I/run" PERSONAL_OS_IDLE_INTERVAL=1 PERSONAL_OS_IDLE_MAX=2 "$IDLE" lock >/dev/null 2>&1
_i=0; while [ "$_i" -lt 16 ] && [ ! -e "$I/locks" ]; do sleep 0.5; _i=$((_i + 1)); done
check idle-limit-locks-anyway "swaylock -f" "$(cat "$I/locks" 2>/dev/null)"
idle_reset
# no safe place for the note (a link where the folder should be): it locks as usual, and writes nothing through the link
mkdir -p "$I/elsewhere"
ln -s "$I/elsewhere" "$I/run/personal-os-idle-$(id -u)"
printf '%s\n' "$MPRIS" > "$I/names"; echo Playing > "$I/status"
idle "$I/bin" "$IDLE" lock >/dev/null 2>&1
check idle-unsafe-folder-locks "swaylock -f" "$(cat "$I/locks" 2>/dev/null)"
check idle-unsafe-folder-nothing-written "" "$(ls "$I/elsewhere")"
rm -f "$I/run/personal-os-idle-$(id -u)"
idle_reset
for _p in $(pgrep -f "$IDLE wait" 2>/dev/null); do kill "$_p" 2>/dev/null; done

# ---- 8e. a picture of the screen: personal-os-shot ---------------------------------------
# (made-up grim, slurp, wl-copy, notify-send and date: what was asked of them is written down)
SHOT=$BIN/personal-os-shot
SHD=$T/shot
mkdir -p "$SHD/bin" "$SHD/home"
cat > "$SHD/bin/grim" <<'MADEUP'
#!/bin/sh
echo "grim $*" >> "$SHOT_LOG"
[ -e "$SHOT_LOG.grim-fails" ] && exit 1
for last; do :; done
printf 'PNGDATA' > "$last"
MADEUP
cat > "$SHD/bin/slurp" <<'MADEUP'
#!/bin/sh
echo "slurp $*" >> "$SHOT_LOG"
[ -e "$SHOT_LOG.slurp-stopped" ] && exit 1
echo "10,20 300x200"
MADEUP
cat > "$SHD/bin/wl-copy" <<'MADEUP'
#!/bin/sh
echo "wl-copy $* <$(cat)" >> "$SHOT_LOG"
MADEUP
cat > "$SHD/bin/notify-send" <<'MADEUP'
#!/bin/sh
echo "notify-send $*" >> "$SHOT_LOG"
MADEUP
cat > "$SHD/bin/date" <<'MADEUP'
#!/bin/sh
echo 2026-12-11_03-04-05
MADEUP
chmod +x "$SHD/bin/grim" "$SHD/bin/slurp" "$SHD/bin/wl-copy" "$SHD/bin/notify-send" "$SHD/bin/date"
shot() { # args... : the program, with the made-up tools first in the path
  env -i HOME="$SHD/home" PATH="$SHD/bin:/usr/bin:/bin" WAYLAND_DISPLAY=wayland-test SHOT_LOG="$SHD/log" "$@"
}
shot_reset() { rm -rf "${SHD:?}/home" "${SHD:?}/log" "${SHD:?}/log".*; mkdir -p "$SHD/home"; : > "$SHD/log"; }
shot_reset
out=$(shot sh "$SHOT" screen 2>&1); rc=$?
check shot-screen-exit 0 "$rc"
check shot-screen-file "$SHD/home/Pictures/Screenshots/Screenshot_2026-12-11_03-04-05.png" "$out"
check shot-screen-has-a-picture PNGDATA "$(cat "$SHD/home/Pictures/Screenshots/Screenshot_2026-12-11_03-04-05.png")"
check_has shot-screen-asks-for-the-whole-screen "$(cat "$SHD/log")" '^grim -- .*/Screenshot_2026-12-11_03-04-05\.png$'
check shot-screen-asks-for-no-area 0 "$(grep -c '^slurp' "$SHD/log")"
check_has shot-screen-clipboard "$(cat "$SHD/log")" '^wl-copy --type image/png <PNGDATA$'
check_has shot-screen-notice "$(cat "$SHD/log")" '^notify-send --app-name=personal-os-shot .*Picture taken'
check shot-folder-is-private 700 "$(stat -c %a "$SHD/home/Pictures/Screenshots")"
check shot-file-is-private 600 "$(stat -c %a "$SHD/home/Pictures/Screenshots/Screenshot_2026-12-11_03-04-05.png")"
# the same second again: another name
out=$(shot sh "$SHOT" 2>&1)
check shot-second-in-the-same-second "$SHD/home/Pictures/Screenshots/Screenshot_2026-12-11_03-04-05_2.png" "$out"
out=$(shot sh "$SHOT" 2>&1)
check shot-third-in-the-same-second "$SHD/home/Pictures/Screenshots/Screenshot_2026-12-11_03-04-05_3.png" "$out"
check shot-three-files 3 "$(find "$SHD/home/Pictures/Screenshots" -type f | wc -l | tr -d ' ')"
# a folder that is there already keeps its rights
shot_reset; mkdir -p "$SHD/home/Pictures/Screenshots"; chmod 755 "$SHD/home/Pictures/Screenshots"
shot sh "$SHOT" >/dev/null 2>&1
check shot-existing-folder-kept 755 "$(stat -c %a "$SHD/home/Pictures/Screenshots")"
# an area
shot_reset
out=$(shot sh "$SHOT" area 2>&1); rc=$?
check shot-area-exit 0 "$rc"
check_has shot-area-asks-for-it "$(cat "$SHD/log")" '^grim -g 10,20 300x200 -- .*/Screenshot_2026-12-11_03-04-05\.png$'
check shot-area-is-marked-before-the-picture "slurp grim" "$(grep -o '^slurp\|^grim' "$SHD/log" | tr '\n' ' ' | sed 's/ $//')"
# the marking is stopped: no picture, no notice, no complaint
shot_reset; : > "$SHD/log.slurp-stopped"
out=$(shot sh "$SHOT" area 2>&1); rc=$?
check shot-area-stopped-exit 0 "$rc"
check shot-area-stopped-says-nothing "" "$out"
check shot-area-stopped-no-picture 0 "$(grep -c '^grim' "$SHD/log")"
check shot-area-stopped-no-notice 0 "$(grep -c '^notify-send' "$SHD/log")"
check shot-area-stopped-no-file 0 "$(find "$SHD/home/Pictures/Screenshots" -type f 2>/dev/null | wc -l | tr -d ' ')"
# the desktop gives no picture
shot_reset; : > "$SHD/log.grim-fails"
out=$(shot sh "$SHOT" 2>&1); rc=$?
check shot-grim-fails-exit 1 "$rc"
check_has shot-grim-fails-says "$out" 'the picture could not be taken'
check_has shot-grim-fails-notice "$(cat "$SHD/log")" 'No picture taken'
check shot-grim-fails-no-leftover 0 "$(find "$SHD/home/Pictures/Screenshots" -type f | wc -l | tr -d ' ')"
check shot-grim-fails-no-clipboard 0 "$(grep -c '^wl-copy' "$SHD/log")"
# what is not there
shot_reset
mkdir -p "$SHD/nogrim"; for _c in sh cat date mkdir stat; do ln -sf "$(command -v "$_c")" "$SHD/nogrim/$_c"; done
out=$(env -i HOME="$SHD/home" PATH="$SHD/nogrim" WAYLAND_DISPLAY=w SHOT_LOG="$SHD/log" sh "$SHOT" 2>&1); rc=$?
check shot-no-grim-exit 3 "$rc"
check_has shot-no-grim-says "$out" 'grim is not installed'
rm -f "$SHD/nogrim/grim"; cp "$SHD/bin/grim" "$SHD/nogrim/grim"
out=$(env -i HOME="$SHD/home" PATH="$SHD/nogrim" WAYLAND_DISPLAY=w SHOT_LOG="$SHD/log" sh "$SHOT" area 2>&1); rc=$?
check shot-no-slurp-exit 3 "$rc"
check_has shot-no-slurp-says "$out" 'slurp is not installed'
out=$(env -i HOME="$SHD/home" PATH="$SHD/nogrim" WAYLAND_DISPLAY=w SHOT_LOG="$SHD/log" sh "$SHOT" 2>&1); rc=$?
check shot-no-clipboard-no-notice-still-works 0 "$rc"
check shot-no-clipboard-file-made 1 "$(find "$SHD/home/Pictures/Screenshots" -type f | wc -l | tr -d ' ')"
out=$(shot env -u WAYLAND_DISPLAY sh "$SHOT" 2>&1); rc=$?
check shot-no-desktop-exit 1 "$rc"
check_has shot-no-desktop-says "$out" 'no desktop here'
# without the clipboard program the notice says only where it is (a path of its own, in which there is no clipboard program at
# all, whatever this computer has installed)
shot_reset
mkdir -p "$SHD/nowl"; for _c in sh cat date mkdir stat; do ln -sf "$(command -v "$_c")" "$SHD/nowl/$_c"; done
cp "$SHD/bin/grim" "$SHD/bin/notify-send" "$SHD/nowl/"      # (only names that are not links: a copy over a link would change what it points to)
check shot-no-wl-copy-really-absent no "$(env -i PATH="$SHD/nowl" sh -c 'command -v wl-copy >/dev/null 2>&1 && echo yes || echo no')"
env -i HOME="$SHD/home" PATH="$SHD/nowl" WAYLAND_DISPLAY=wayland-test SHOT_LOG="$SHD/log" sh "$SHOT" >/dev/null 2>&1
check_has shot-no-wl-copy-notice "$(cat "$SHD/log")" '^notify-send .*Picture taken It is in '
check shot-no-wl-copy-says-nothing-about-the-clipboard 0 "$(grep -c 'clipboard' "$SHD/log")"
# usage
out=$(shot sh "$SHOT" nonsense 2>&1); rc=$?
check shot-bad-word-exit 2 "$rc"
out=$(shot sh "$SHOT" screen area 2>&1); rc=$?
check shot-two-words-exit 2 "$rc"
out=$(shot sh "$SHOT" --help 2>&1); rc=$?
check shot-help-exit 0 "$rc"
check_has shot-help-says "$out" 'Usage: personal-os-shot'
# another folder, with spaces and quotes in its name
shot_reset
odd="$SHD/an odd folder/it's here"
out=$(shot env PERSONAL_OS_SHOT_FOLDER="$odd" sh "$SHOT" 2>&1); rc=$?
check shot-own-folder-exit 0 "$rc"
check shot-own-folder-file "$odd/Screenshot_2026-12-11_03-04-05.png" "$out"
check shot-own-folder-has-it yes "$([ -s "$odd/Screenshot_2026-12-11_03-04-05.png" ] && echo yes || echo no)"
# the Pictures folder as the system names it
shot_reset
printf '#!/bin/sh\necho "%s/Bilder"\n' "$SHD/home" > "$SHD/bin/xdg-user-dir"; chmod +x "$SHD/bin/xdg-user-dir"
out=$(shot sh "$SHOT" 2>&1)
check shot-pictures-by-the-system "$SHD/home/Bilder/Screenshots/Screenshot_2026-12-11_03-04-05.png" "$out"
printf '#!/bin/sh\necho "%s"\n' "$SHD/home" > "$SHD/bin/xdg-user-dir"
shot_reset
out=$(shot sh "$SHOT" 2>&1)
check shot-pictures-is-the-home-folder-itself "$SHD/home/Pictures/Screenshots/Screenshot_2026-12-11_03-04-05.png" "$out"
rm -f "$SHD/bin/xdg-user-dir"
# the keys of the desktop start it
RC=$INC/etc/skel/.config/labwc/rc.xml
check_has shot-key-print-screen "$(tr -d '\n' < "$RC" | sed 's/<keybind/\n<keybind/g')" '<keybind key="Print">.*<command>personal-os-shot screen</command>'
check_has shot-key-area "$(tr -d '\n' < "$RC" | sed 's/<keybind/\n<keybind/g')" '<keybind key="W-S-s">.*<command>personal-os-shot area</command>'
check shot-program-is-shipped yes "$([ -x "$SHOT" ] && echo yes || echo no)"
for _pkg in grim slurp wl-clipboard; do
  check "shot-package-$_pkg" 1 "$(grep -cx "$_pkg" "$REPO/image/config/package-lists/personal-os.list.chroot")"
done

# ---- 8f. the size of the picture on the screen: personal-os-screen ---------------------------------
# (a made-up wlr-randr that keeps its state like a screen does; the checks are in screen-test.py, which counts its own)
screen_out=$(timeout 300 "$PY" "$HERE/screen-test.py" "$BIN/personal-os-screen" 2>&1)
PASS=$((PASS + $(printf '%s\n' "$screen_out" | grep -c '^ok ')))
screen_bad=$(printf '%s\n' "$screen_out" | grep -v '^ok ' | head -n 40)
if [ -n "$screen_bad" ]; then
  FAIL=$((FAIL + 1))
  printf 'FAIL screen-size-program\n%s\n' "$screen_bad"
fi
check screen-size-program-ran-all-its-checks yes "$([ "$(printf '%s\n' "$screen_out" | grep -c '^ok ')" -ge 80 ] && echo yes || echo no)"
check screen-size-program-is-shipped yes "$([ -x "$BIN/personal-os-screen" ] && echo yes || echo no)"
check screen-package-wlr-randr 1 "$(grep -cx wlr-randr "$REPO/image/config/package-lists/personal-os.list.chroot")"
# the lock that waits for a song or a video: the watcher, and the tools it asks (pactl is in pulseaudio-utils)
for _pkg in swayidle pulseaudio-utils; do
  check "idle-package-$_pkg" 1 "$(grep -cx "$_pkg" "$REPO/image/config/package-lists/personal-os.list.chroot")"
done
check idle-program-is-shipped yes "$([ -x "$BIN/personal-os-idle" ] && echo yes || echo no)"
# the programs and the cloud check of the .exe hook are shipped and well formed
check wine-hook-check-syntax "" "$(sh -n "$HERE/wine-hook-check.sh" 2>&1)"
check wine-hook-check-needs-the-layer-file 2 "$(sh "$HERE/wine-hook-check.sh" /nonexistent >/dev/null 2>&1; echo $?)"
check wine-hook-check-the-layer-lists-packages yes "$(grep -q '^PACKAGES=".\+"$' "$REPO/desktop/modules/exe.module" && echo yes || echo no)"
check wine-hook-check-reads-the-layer-list yes "$(grep -q 'PACKAGES=\$(sed' "$HERE/wine-hook-check.sh" && echo yes || echo no)"
# the cloud check of twenty everyday programs (each from the page of its makers: opened as an installer, installed without
# questions, opened once installed): the script is well formed, knows each of its twenty programs (where it comes from, how it is
# installed without questions, what is opened afterwards), refuses words it does not know, and the cloud recipe runs it in four
# jobs that take each program once
check exe-apps-check-syntax "" "$(sh -n "$HERE/exe-apps-check.sh" 2>&1)"
check exe-apps-check-knows-twenty-programs 20 "$(sh "$HERE/exe-apps-check.sh" --list | wc -w)"
check exe-apps-check-each-program-has-its-spec-and-its-source "" "$(for n in $(sh "$HERE/exe-apps-check.sh" --list); do [ "$(grep -c "^    $n)" "$HERE/exe-apps-check.sh")" -ge 2 ] || printf '%s ' "$n"; done)"
check exe-apps-check-refuses-words-it-does-not-know 2 "$(sh "$HERE/exe-apps-check.sh" --nonsense >/dev/null 2>&1; echo $?)"
check exe-apps-check-is-run-by-the-cloud-recipe 4 "$(grep -c 'sh desktop/tests/exe-apps-check.sh --out /tmp/exe-apps --apps' "$REPO/.github/workflows/desktop-check.yml")"
check exe-apps-check-the-four-jobs-take-each-program-once "$(sh "$HERE/exe-apps-check.sh" --list | tr ' ' '\n' | sort | tr '\n' ' ')" "$(sed -n 's/.*exe-apps-check.sh --out \/tmp\/exe-apps --apps "\(.*\)"$/\1/p' "$REPO/.github/workflows/desktop-check.yml" | tr ' ' '\n' | sort | tr '\n' ' ')"
check exe-apps-check-runs-a-downloaded-program-only-as-the-test-user 0 "$(grep -c -E '^[[:space:]]*(wine |exec wine |sh "?\$DL|"?\$DL/)' "$HERE/exe-apps-check.sh")"
# what the first twenty-program run showed, and what was changed because of it
check exe-apps-check-vlc-comes-from-the-download-server 1 "$(grep -c 'https://download.videolan.org/pub/videolan/vlc/last/win64/\$_f"' "$HERE/exe-apps-check.sh")"
check exe-apps-check-vlc-is-not-got-from-the-mirror-page 0 "$(grep -v '^ *#' "$HERE/exe-apps-check.sh" | grep -c 'get\.videolan\.org')"
check exe-apps-check-says-what-was-on-the-page-when-a-file-is-not-found 1 "$(grep -c 'the files on its page' "$HERE/exe-apps-check.sh")"
check exe-apps-check-watches-opened-programs-on 3 "$(grep -c -E '^ *look .* (yes|"\$_keep")$' "$HERE/exe-apps-check.sh")"
check exe-apps-check-libreoffice-gets-a-second-run-with-its-drawing-layer-off 1 "$(grep -c 'A_ALT_ENV="SAL_DISABLE_SKIA=1"' "$HERE/exe-apps-check.sh")"
check exe-apps-check-node-gets-the-log-of-its-package-and-a-second-try 1 "$(grep -c 'A_MSILOG=yes; A_RETRY_MENU=yes' "$HERE/exe-apps-check.sh")"

# ---- 8e2. RustDesk's own package for this kind of system, tried in the cloud (rustdesk-native-check.sh) --------------
# (the script gets the package of its makers and runs the program, so here only what can be known without that: the script is well
# formed, refuses words it does not know, takes the package only from the pages of the makers, never installs it the way that runs its
# scripts, runs nothing of it as administrator, and the cloud recipe runs it once)
RDN=$HERE/rustdesk-native-check.sh
check rustdesk-native-check-syntax "" "$(sh -n "$RDN" 2>&1)"
check rustdesk-native-check-says-how-it-is-used 0 "$(sh "$RDN" --help 2>&1 | grep -q -e '--resolve-only' -e '--no-apt' && echo 0 || echo 1)"
check rustdesk-native-check-refuses-words-it-does-not-know 2 "$(sh "$RDN" --nonsense >/dev/null 2>&1; echo $?)"
check rustdesk-native-check-refuses-a-wait-that-is-not-a-number 2 "$(sh "$RDN" --wait soon >/dev/null 2>&1; echo $?)"
check rustdesk-native-check-is-run-by-the-cloud-recipe 1 "$(grep -c 'sh desktop/tests/rustdesk-native-check.sh --out /tmp/rustdesk-native' "$REPO/.github/workflows/desktop-check.yml")"
check rustdesk-native-check-gets-things-only-from-the-pages-of-its-makers "" "$(grep -o 'https\?://[A-Za-z0-9./_-]*' "$RDN" | grep -v -E '^https://(github\.com|api\.github\.com/repos)/rustdesk/rustdesk' | tr '\n' ' ')"
check rustdesk-native-check-never-runs-the-scripts-of-the-package 0 "$(grep -v '^ *#' "$RDN" | grep -c -E 'dpkg +(-i|--install|--unpack|--configure)|apt(-get)? +install[^|]* \./|apt(-get)? +install[^|]* "?\$DEB')"
check rustdesk-native-check-only-looks-into-the-package-without-running-it 0 "$(grep -v '^ *#' "$RDN" | grep -o 'dpkg-deb *-[A-Za-z]*' | grep -c -v -E 'dpkg-deb *-(f|c|e|x)$')"
check rustdesk-native-check-runs-the-program-only-as-the-test-user 0 "$(grep -v '^ *#' "$RDN" | grep -c -E '^[[:space:]]*[^[:space:]]*\$MAIN')"
check rustdesk-native-check-asks-the-loader-only-as-the-test-user 0 "$(grep -v '^ *#' "$RDN" | grep "ldd" | grep -c -v 'su tester')"
check rustdesk-native-check-does-not-print-the-settings-of-the-program 0 "$(grep -c -E 'cat[^|]*(RustDesk|rustdesk)[0-9A-Za-z_]*\.toml|\.config/rustdesk' "$RDN")"
check rustdesk-native-check-says-what-it-did-not-try 1 "$(grep -c 'NOT tried here' "$RDN")"

# ---- 8e3. the set-up program of the RustDesk layer, tried for real in a bare container (rustdesk-helper-check.sh) --------
# (the script runs the set-up program of this tree as administrator in a container that is thrown away, and opens RustDesk as the
# test user; here only what can be known without that: it is well formed, refuses words it does not know, fetches nothing itself,
# runs the program only as the test user, tries every mode of the set-up program, and the cloud recipe runs it once)
RDH=$HERE/rustdesk-helper-check.sh
check rustdesk-helper-check-syntax "" "$(sh -n "$RDH" 2>&1)"
check rustdesk-helper-check-says-how-it-is-used 0 "$(sh "$RDH" --help 2>&1 | grep -q -e '--no-apt' && echo 0 || echo 1)"
check rustdesk-helper-check-refuses-words-it-does-not-know 2 "$(sh "$RDH" --nonsense >/dev/null 2>&1; echo $?)"
check rustdesk-helper-check-refuses-a-wait-that-is-not-a-number 2 "$(sh "$RDH" --wait soon >/dev/null 2>&1; echo $?)"
check rustdesk-helper-check-is-run-by-the-cloud-recipe 1 "$(grep -c 'sh desktop/tests/rustdesk-helper-check.sh --out /tmp/rustdesk-helper' "$REPO/.github/workflows/desktop-check.yml")"
check rustdesk-helper-check-fetches-nothing-itself 0 "$(grep -v '^ *#' "$RDH" | grep -v 'command -v' | grep -c -E '(^|[^A-Za-z_-])(curl|wget)( |$)')"
check rustdesk-helper-check-runs-the-set-up-program-of-this-tree 1 "$(grep -c '^HELPER=\${RUSTDESK_HELPER:-\$REPO/launcher/bin/personal-os-add-rustdesk}$' "$RDH")"
check rustdesk-helper-check-runs-the-program-only-as-the-test-user 0 "$(grep -v '^ *#' "$RDH" | grep -c -E '^[[:space:]]*[^[:space:]]*\$BIN')"
check rustdesk-helper-check-says-what-it-did-not-try 1 "$(grep -c 'NOT tried here' "$RDH")"
check rustdesk-helper-check-tries-every-mode-of-the-set-up-program "yes|yes|yes|yes|yes" "$(for m in --plan --yes --check --stop --remove; do grep -q -e "run_helper [a-z0-9-]* $m" -e '"\$HELPER" '"$m" "$RDH" && printf yes || printf no; printf '|'; done | sed 's/|$//')"

# ---- 8e4. RustDesk on the desktop's own window manager, tried in a cloud container (rustdesk-session-check.sh) -------------
# (the script is run for real by the Desktop check; here only what can be told without labwc and without RustDesk)
RDS=$HERE/rustdesk-session-check.sh
check rustdesk-session-check-syntax "" "$(sh -n "$RDS" 2>&1)"
check rustdesk-session-check-says-how-it-is-used 0 "$(sh "$RDS" --help 2>&1 | grep -q -e '--no-apt' && echo 0 || echo 1)"
check rustdesk-session-check-refuses-words-it-does-not-know 2 "$(sh "$RDS" --nonsense >/dev/null 2>&1; echo $?)"
check rustdesk-session-check-refuses-a-wait-that-is-not-a-number 2 "$(sh "$RDS" --wait soon >/dev/null 2>&1; echo $?)"
check rustdesk-session-check-is-run-by-the-cloud-recipe 1 "$(grep -c 'sh desktop/tests/rustdesk-session-check.sh --out /tmp/rustdesk-session' "$REPO/.github/workflows/desktop-check.yml")"
check rustdesk-session-check-fetches-nothing-itself 0 "$(grep -v '^ *#' "$RDS" | grep -v 'command -v' | grep -c -E '(^|[^A-Za-z_-])(curl|wget)( |$)')"
check rustdesk-session-check-runs-the-set-up-program-of-this-tree 1 "$(grep -c '^HELPER=\${RUSTDESK_HELPER:-\$REPO/launcher/bin/personal-os-add-rustdesk}$' "$RDS")"
check rustdesk-session-check-never-runs-the-program-itself 0 "$(grep -v '^ *#' "$RDS" | grep -c -E '^[[:space:]]*[^[:space:]]*\$BIN')"
check rustdesk-session-check-has-no-screen-of-its-own 1 "$(grep -v '^ *#' "$RDS" | grep -c 'WLR_BACKENDS=headless')"
check rustdesk-session-check-tries-three-ways "yes|yes|yes" "$(for w in 'wayland|' 'x11|GDK_BACKEND=x11' 'x11-soft|GDK_BACKEND=x11 LIBGL_ALWAYS_SOFTWARE=1'; do grep -q -F "\"$w\"" "$RDS" && printf yes || printf no; printf '|'; done | sed 's/|$//')"
check rustdesk-session-check-says-what-it-did-not-try 1 "$(grep -c '^say "NOT tried here' "$RDS")"

# ---- 8f2. the brightness of a laptop's screen: personal-os-brightness -------------------------------
# (a made-up folder of backlights, made-up helper programs and an ordinary account; the checks are in brightness-test.py)
bright_out=$(timeout 300 "$PY" "$HERE/brightness-test.py" "$BIN/personal-os-brightness" 2>&1)
PASS=$((PASS + $(printf '%s\n' "$bright_out" | grep -c '^ok ')))
bright_bad=$(printf '%s\n' "$bright_out" | grep -v '^ok ' | head -n 40)
if [ -n "$bright_bad" ]; then
  FAIL=$((FAIL + 1))
  printf 'FAIL brightness-program\n%s\n' "$bright_bad"
fi
check brightness-program-ran-all-its-checks yes "$([ "$(printf '%s\n' "$bright_out" | grep -c '^ok ')" -ge 100 ] && echo yes || echo no)"
check brightness-program-is-shipped yes "$([ -x "$BIN/personal-os-brightness" ] && echo yes || echo no)"
check brightness-keys-use-the-program 2 "$(grep -c '<command>personal-os-brightness \(up\|down\) --notify</command>' "$RC")"
check brightness-keys-do-not-pick-one-backlight-any-more 0 "$(grep -c '<command>brightnessctl' "$RC")"
check brightness-package-brightnessctl 1 "$(grep -cx brightnessctl "$REPO/image/config/package-lists/personal-os.list.chroot")"
# the chosen brightness stays after a restart: the program keeps it and puts it back, the desktop asks for that each time it starts
check brightness-program-has-restore 1 "$(grep -c '^def restore():' "$BIN/personal-os-brightness")"
check brightness-program-keeps-the-choice 1 "$(grep -c 'why_not = remember(percent)' "$BIN/personal-os-brightness")"
check brightness-restore-is-in-the-help 1 "$(grep -c '^       personal-os-brightness restore ' "$BIN/personal-os-brightness")"
check look-puts-the-brightness-back-at-the-start 1 "$(grep -c 'quiet(\["personal-os-brightness", "restore"\], wait=False)' "$BIN/personal-os-look")"
check look-start-calls-it 1 "$(grep -c '^    start_brightness()$' "$BIN/personal-os-look")"
check settings-says-the-brightness-stays 1 "$(grep -c 'The brightness you choose stays after a restart' "$BIN/personal-os-settings")"

# ---- 8f3. the battery and the charger: personal-os-battery ---------------------------------------------------
# (a made-up folder of power sources, made-up notify-send and pkill; the checks are in battery-test.py)
battery_out=$(timeout 300 "$PY" "$HERE/battery-test.py" "$BIN/personal-os-battery" 2>&1)
PASS=$((PASS + $(printf '%s\n' "$battery_out" | grep -c '^ok ')))
battery_bad=$(printf '%s\n' "$battery_out" | grep -v '^ok ' | head -n 40)
if [ -n "$battery_bad" ]; then
  FAIL=$((FAIL + 1))
  printf 'FAIL battery-program\n%s\n' "$battery_bad"
fi
check battery-program-ran-all-its-checks yes "$([ "$(printf '%s\n' "$battery_out" | grep -c '^ok ')" -ge 120 ] && echo yes || echo no)"
check battery-program-is-shipped yes "$([ -x "$BIN/personal-os-battery" ] && echo yes || echo no)"
check battery-pictures-are-shipped "" "$(for l in 0 10 20 30 40 50 60 70 80 90 100; do for f in battery-$l battery-chg-$l battery-hold-$l battery-weak-$l; do [ -s "$INC/usr/share/personal-os/shell/$f.png" ] || printf '%s ' "$f"; done; done; for f in battery battery-full; do [ -s "$INC/usr/share/personal-os/shell/$f.png" ] || printf '%s ' "$f"; done)"
check battery-rail-button-is-the-program yes "$(grep -q '"exec": "personal-os-battery rail"' "$REPO/desktop/tests/data/waybar-default.json" && echo yes || echo no)"

# ---- 8f3b. telling the taskbar to look again: personal-os-rail-poke -------------------------------------------
# (stand-ins for the taskbar that are real processes called waybar, and start without listening for any signal; the checks
# are in rail-poke-test.py). A real-time signal ends a program that does not listen for it, and a taskbar that is starting does
# not listen yet: in versions 0.3.2 and 0.3.3 the battery program signalled it with pkill while the desktop started, and the
# desktop of a laptop (the only kind of computer that has a battery) came up without a taskbar. A virtual PC has no battery, so
# the tests of the image never saw it.
poke_out=$(timeout 300 "$PY" "$HERE/rail-poke-test.py" "$BIN/personal-os-rail-poke" 2>&1)
PASS=$((PASS + $(printf '%s\n' "$poke_out" | grep -c '^ok ')))
poke_bad=$(printf '%s\n' "$poke_out" | grep -v '^ok ' | head -n 40)
if [ -n "$poke_bad" ]; then
  FAIL=$((FAIL + 1))
  printf 'FAIL rail-poke-program\n%s\n' "$poke_bad"
fi
check rail-poke-program-ran-all-its-checks yes "$([ "$(printf '%s\n' "$poke_out" | grep -c '^ok ')" -ge 45 ] && echo yes || echo no)"
check rail-poke-program-is-shipped yes "$([ -x "$BIN/personal-os-rail-poke" ] && echo yes || echo no)"
check rail-poke-program-is-made-executable-and-tried-by-the-hook 2 "$(grep -c 'personal-os-rail-poke' "$REPO/image/config/hooks/live/5700-personal-os-desktop.hook.chroot")"
check battery-program-tells-the-taskbar-through-the-poke-program yes "$(grep -q '"personal-os-rail-poke"' "$BIN/personal-os-battery" && echo yes || echo no)"
check battery-program-does-not-run-pkill 0 "$(grep -cE "[\"']pkill[\"']" "$BIN/personal-os-battery")"
check update-program-tells-the-taskbar-through-the-poke-program 1 "$(grep -c 'personal-os-rail-poke "\$SIGNAL"' "$REPO/launcher/bin/personal-os-update")"
check update-program-sends-no-real-time-signal-itself 0 "$(grep -v '^ *#' "$REPO/launcher/bin/personal-os-update" | grep -c 'RTMIN')"
check no-program-sends-a-real-time-signal-with-pkill "" "$(grep -lE 'pkill[^#]*RTMIN|kill[^#]*-RTMIN' "$BIN"/* "$REPO"/launcher/bin/* 2>/dev/null | tr '\n' ' ')"
check autostart-looks-for-the-taskbar-once-more 1 "$(grep -c '^( sleep 6; pgrep -u "$(id -u)" -x waybar >/dev/null 2>&1 || waybar >/dev/null 2>&1 ) >/dev/null 2>&1 &$' "$INC/etc/skel/.config/labwc/autostart")"
check autostart-second-look-comes-after-the-first-start 1 "$(awk '/^waybar >\/dev\/null 2>&1 &$/ {a = NR} /^\( sleep 6; pgrep/ {b = NR} END {print (a && b && b > a) ? 1 : 0}' "$INC/etc/skel/.config/labwc/autostart")"
check rail-style-gives-the-battery-button-the-rules-of-the-other-buttons 2 "$(grep -c '#custom-battery, #memory\|#custom-battery:hover' "$REPO/desktop/data/look/rail.css.in")"

# ---- 8f3c. the whole desktop on a laptop that was updated: session-check.sh ------------------------------------
# The check itself starts labwc and the taskbar for each home folder that an older version made, on a computer with a battery
# and a screen that says how big it is, with the programs of this tree over it (it runs in the cloud recipe "Desktop check" and
# can be run here: sh desktop/tests/session-check.sh). Here: that it is there, that the folders it uses are what they claim
# to be, and that the recipe runs it.
OLDH=$HERE/data/old-homes
OLDP=$HERE/data/old-programs
check session-check-script-is-valid-shell ok "$(sh -n "$HERE/session-check.sh" 2>&1 && echo ok)"
check session-check-is-run-by-the-cloud-recipe 1 "$(grep -c 'sh desktop/tests/session-check.sh --install-share --out /work/out/session' "$REPO/.github/workflows/desktop-check.yml")"
check old-homes-one-folder-for-each-set-of-files-that-was-shipped 18 "$(find "$OLDH" -mindepth 1 -maxdepth 1 -type d | wc -l)"
check old-homes-each-has-its-four-files "" "$(for d in "$OLDH"/[0-9]*; do for f in autostart rc.xml menu.xml environment; do [ -s "$d/$f" ] || echo "$d/$f"; done; done | tr '\n' ' ')"
check old-homes-the-list-names-each-folder "" "$(for d in "$OLDH"/[0-9]*; do grep -q "^$(basename "$d")  " "$OLDH/LIST" || basename "$d"; done | tr '\n' ' ')"
check old-homes-the-ones-that-can-take-an-update-are-tried 12 "$(grep -l 'personal-os-look' "$OLDH"/[0-9]*/autostart | wc -l)"
# the set of version 0.3.3 (folder 16) is the start-up list of this tree without the second look for the taskbar; the newest old
# set (folder 18, the versions 0.3.9 to 0.4.4) has the start-up list, the menu and the environment of this tree, and the keys
# of the version before this one (the one before it, folder 17, has no key for closing a window)
grep -v -e '^# A few seconds later the taskbar is looked for once more' -e '^# while it starts (a signal that came too early' \
  -e '^( sleep 6; pgrep -u' "$INC/etc/skel/.config/labwc/autostart" > "$T/autostart-without-second-look"
check old-homes-start-up-list-of-0.3.3-is-this-one-without-the-second-look "" "$(diff "$T/autostart-without-second-look" "$OLDH"/16-*/autostart)"
newest_old_home=
for d in "$OLDH"/[0-9]*; do newest_old_home=$d; done
check old-homes-newest-set-is-the-one-of-0.3.9-to-0.4.4 18-e2e6c54 "$(basename "$newest_old_home")"
check old-homes-newest-set-has-the-start-up-list-of-this-tree "" "$(diff "$INC/etc/skel/.config/labwc/autostart" "$newest_old_home/autostart")"
check old-homes-newest-set-has-the-menu-of-this-tree "" "$(diff "$INC/etc/skel/.config/labwc/menu.xml" "$newest_old_home/menu.xml")"
check old-homes-newest-set-has-the-environment-of-this-tree "" "$(diff "$INC/etc/skel/.config/labwc/environment" "$newest_old_home/environment")"
check old-homes-newest-set-has-the-key-for-closing-a-window 1 "$(grep -c 'key="C-w"' "$newest_old_home/rc.xml")"
check old-homes-the-set-before-has-no-key-for-closing-a-window 0 "$(grep -c 'key="C-w"' "$OLDH"/17-*/rc.xml)"
check old-programs-the-battery-program-of-0.3.3-is-there yes "$([ -x "$OLDP/personal-os-battery-0.3.3" ] && grep -q 'pkill' "$OLDP/personal-os-battery-0.3.3" && echo yes || echo no)"
check old-programs-the-battery-program-of-0.3.3-is-the-old-one-and-not-this-one differ "$(cmp -s "$OLDP/personal-os-battery-0.3.3" "$BIN/personal-os-battery" && echo same || echo differ)"

# ---- 8f4. Bluetooth: personal-os-bluetooth ---------------------------------------------------------------------
# (a made-up Bluetooth service on a private bus of its own, a made-up switch for radios and made-up folders of the kernel's;
# the checks are in bluetooth-test.py, and it needs Python with GLib's bus (GIO) and dbus-daemon)
if [ -n "$GUIPY" ] && command -v dbus-daemon >/dev/null 2>&1 && "$GUIPY" -c 'from gi.repository import Gio' >/dev/null 2>&1; then
  bluetooth_out=$(timeout 420 "$GUIPY" "$HERE/bluetooth-test.py" "$BIN/personal-os-bluetooth" 2>&1)
  PASS=$((PASS + $(printf '%s\n' "$bluetooth_out" | grep -c '^ok ')))
  bluetooth_bad=$(printf '%s\n' "$bluetooth_out" | grep -v '^ok ' | head -n 40)
  if [ -n "$bluetooth_bad" ]; then
    FAIL=$((FAIL + 1))
    printf 'FAIL bluetooth-program\n%s\n' "$bluetooth_bad"
  fi
  check bluetooth-program-ran-all-its-checks yes "$([ "$(printf '%s\n' "$bluetooth_out" | grep -c '^ok ')" -ge 130 ] && echo yes || echo no)"
else
  printf 'skipped: the Bluetooth program (needs GTK for Python and dbus-daemon)\n'
fi
check bluetooth-program-is-shipped yes "$([ -x "$BIN/personal-os-bluetooth" ] && echo yes || echo no)"
check bluetooth-pictures-are-shipped "" "$(for f in bluetooth mouse headphones keyboard phone; do [ -s "$INC/usr/share/personal-os/shell/$f.png" ] || printf '%s ' "$f"; done)"
check bluetooth-is-in-the-image-list 2 "$(grep -cx -e 'bluez' -e 'libspa-0.2-bluetooth' "$REPO/image/config/package-lists/personal-os.list.chroot")"
check bluetooth-page-comes-after-network yes "$(grep -q '("network", "Network", "net-wifi"), ("bluetooth", "Bluetooth", "bluetooth")' "$BIN/personal-os-settings" && echo yes || echo no)"

# ---- 8f5. Network: personal-os-network (cable and Wi-Fi connections: the address by hand or from the router) ------------------
# (a made-up nmcli, fake-nmcli.py, that keeps the connections in a file and refuses what the real one refuses; the checks are in
# network-test.py, which needs Python only)
network_out=$(timeout 420 "$PY" -B "$HERE/network-test.py" "$BIN/personal-os-network" 2>&1)
PASS=$((PASS + $(printf '%s\n' "$network_out" | grep -c '^ok ')))
network_bad=$(printf '%s\n' "$network_out" | grep -v '^ok ' | head -n 40)
if [ -n "$network_bad" ]; then
  FAIL=$((FAIL + 1))
  printf 'FAIL network-program\n%s\n' "$network_bad"
fi
check network-program-ran-all-its-checks yes "$([ "$(printf '%s\n' "$network_out" | grep -c '^ok ')" -ge 400 ] && echo yes || echo no)"
check network-program-is-shipped yes "$([ -x "$BIN/personal-os-network" ] && echo yes || echo no)"
check network-program-is-only-ascii "" "$(LC_ALL=C grep -nP '[^\x00-\x7F]' "$BIN/personal-os-network" | head -n 3)"
check network-program-runs-as-the-user "" "$(grep -n -E 'pkexec|sudo|setuid|seteuid|shell=True|os\.system|eval\(|exec\(' "$BIN/personal-os-network" | head -n 3)"
check network-program-starts-one-program-only 1 "$(grep -c 'subprocess\.run(\["nmcli"\] + list(arguments)' "$BIN/personal-os-network")"
check network-program-starts-it-in-english 1 "$(grep -c 'LC_ALL="C", LANG="C", LANGUAGE="C"' "$BIN/personal-os-network")"
check network-page-asks-the-program 1 "$(grep -c '^NETWORK = shlex.split(os.environ.get("PERSONAL_OS_NETWORK", "personal-os-network")) ' "$BIN/personal-os-settings")"
check network-page-never-runs-nmcli-for-the-addresses "" "$(grep -n -E 'nmcli.*(ipv4|ipv6)\.' "$BIN/personal-os-settings" | head -n 3)"

# ---- 8g. the mouse pointers: a set of Personal OS's own, which is the system's own ------------------
# (cursor-check.py reads every file the way the pointer library of the system does, and counts its own checks)
CURSORS=$INC/usr/share/icons/PersonalOS
cursor_out=$("$PY" "$HERE/cursor-check.py" "$CURSORS" 2>&1)
check cursors-no-failure "" "$(printf '%s\n' "$cursor_out" | grep -v '^ok ' | grep -v '^skip ' | head -n 12)"
check cursors-looked-at-everything yes "$([ "$(printf '%s\n' "$cursor_out" | grep -c '^ok ')" -ge 15 ] && echo yes || echo no)"
# what is in the image is what the program makes (only where it can be run: it needs PIL and rsvg-convert)
if "$PY" -c 'import PIL' >/dev/null 2>&1 && command -v rsvg-convert >/dev/null 2>&1; then
  "$PY" "$REPO/desktop/tools/make-cursors.py" --theme "$T/cursors-now" >/dev/null 2>&1
  check cursors-same-as-the-program-makes ok "$("$PY" "$HERE/cursor-check.py" "$CURSORS" --made-now "$T/cursors-now" 2>&1 | awk '/^ok made-now /{ print "ok"; exit } /^FAIL/{ print; exit }')"
fi
# the system's own set is this one (the package registers it, see image/update/postinst), and the settings name it
check cursors-look-names-the-set yes "$(grep -q '^themename("gtk.cursor", "PersonalOS",' "$L" && echo yes || echo no)"
check cursors-no-name-of-another-system "" "$(grep -rIlwE 'Debian|Ubuntu|Linux|GNU|Windows|Android|macOS|iOS|Fedora' "$CURSORS" 2>/dev/null | head -n 3)"

# ---- 8h. the words for kinds of files: the file manager names no other system -------------------------------------
# (the system's own list of kinds says "Windows or DOS program" for a .exe, "Android package" for an .apk and so on;
# Personal OS's file changes the words, and mime-names-check.py reads the result the way the file manager does)
MIMEXML=$INC/usr/local/share/mime/packages/personal-os.xml
check mime-names-file-is-shipped yes "$([ -f "$MIMEXML" ] && echo yes || echo no)"
if command -v update-mime-database >/dev/null 2>&1 && "$PY" -c 'import gi' >/dev/null 2>&1; then
  mime_out=$("$PY" "$HERE/mime-names-check.py" "$MIMEXML" 2>&1)
  check mime-names-no-failure "" "$(printf '%s\n' "$mime_out" | grep -v '^ok ' | head -n 12)"
  check mime-names-looked-at-everything yes "$([ "$(printf '%s\n' "$mime_out" | grep -c '^ok ')" -ge 12 ] && echo yes || echo no)"
  # a file with a kind taken out of the file is found by the check (the check can fail)
  sed -e '/application\/x-msi"/,/<\/mime-type>/d' "$MIMEXML" > "$T/partial-mime.xml"
  check mime-names-check-can-fail 1 "$("$PY" "$HERE/mime-names-check.py" "$T/partial-mime.xml" >/dev/null 2>&1; echo $?)"
fi
check cursors-generator-is-in-the-repo yes "$([ -f "$REPO/desktop/tools/make-cursors.py" ] && echo yes || echo no)"

# ---- 8i. "Power off" stays at the top of the Start menu: personal-os-start-order ---------------------------------
# (the launcher lists the programs that were opened most often first, and the rest by name; the program writes a high count for the
# entry into the launcher's own file of counts, ~/.cache/fuzzel, one line per program: the name of its entry file, a bar, the count.
# What the real launcher then shows is looked at in the cloud, by layout-check.sh with the launcher of the image)
ORDER=$BIN/personal-os-start-order
check start-order-program-is-executable yes "$([ -x "$ORDER" ] && echo yes || echo no)"
check start-order-program-is-only-ascii "" "$(LC_ALL=C grep -nP '[^\x00-\x7F]' "$ORDER" | head -n 2)"
check start-order-names-no-other-system 0 "$(grep -Ec '(^|[^A-Za-z0-9_])(Debian|Ubuntu|Linux|GNU|Windows|Android|macOS|iOS|Fedora|Chrome OS)([^A-Za-z0-9_]|$)' "$ORDER")"
check start-order-uses-no-network-and-no-administrator 0 "$(grep -Ec '(^|[^A-Za-z])(curl|wget|sudo|pkexec|ssh|nc|eval)([^A-Za-z]|$)' "$ORDER")"
check start-order-hook-checks-the-program yes "$(grep -q 'personal-os-start-order' "$POWERHOOK" &&
  grep -q 'personal-os-start-order --help' "$POWERHOOK" && echo yes || echo no)"
check start-order-look-asks-for-it-at-the-start-of-a-session 1 "$(grep -c 'quiet(\["personal-os-start-order"\], wait=False)' "$L")"
order() { # HOME-FOLDER [NAME=value ...]: the program, in an environment of its own
  _h=$1; shift
  env -i HOME="$_h" PATH=/usr/bin:/bin "$@" sh "$ORDER"
}
orderfile() { # HOME-FOLDER: the launcher's file of counts of that home folder
  printf '%s/.cache/fuzzel' "$1"
}
# a home folder with no cache folder: the folder and the file are made, for the person alone
mkdir -p "$T/order/new"
order "$T/order/new" >"$T/order/new.log" 2>&1
check start-order-new-exit 0 "$?"
check start-order-new-says-nothing "" "$(cat "$T/order/new.log")"
check start-order-new-file "personal-os-power.desktop|100000" "$(cat "$(orderfile "$T/order/new")")"
check start-order-new-file-is-the-persons-alone "-rw-------" "$(stat -c %A "$(orderfile "$T/order/new")")"
check start-order-new-folder-is-the-persons-alone "drwx------" "$(stat -c %A "$T/order/new/.cache")"
# done twice: nothing changes (the same file, not written again)
_inode=$(stat -c %i "$(orderfile "$T/order/new")")
order "$T/order/new"
check start-order-again-exit 0 "$?"
check start-order-again-leaves-the-file "$_inode personal-os-power.desktop|100000" "$(stat -c %i "$(orderfile "$T/order/new")") $(cat "$(orderfile "$T/order/new")")"
# a file of a person who opened programs: the other lines stay as they are (also one that is not a line of the launcher), ours is first
mkdir -p "$T/order/used/.cache"
printf 'org.example.one.desktop|7\nnot a line of the launcher\norg.example.two.desktop|3\n' > "$(orderfile "$T/order/used")"
order "$T/order/used"
check start-order-used-exit 0 "$?"
check start-order-used-file "personal-os-power.desktop|100000|org.example.one.desktop|7|not a line of the launcher|org.example.two.desktop|3" "$(tr '\n' '|' < "$(orderfile "$T/order/used")" | sed 's/|$//')"
# a lower count (the entry was opened, or an older file) is raised; the line is one line, also where there were two
mkdir -p "$T/order/low/.cache"
printf 'org.example.one.desktop|7\npersonal-os-power.desktop|2\npersonal-os-power.desktop|9\n' > "$(orderfile "$T/order/low")"
order "$T/order/low"
check start-order-low-file "personal-os-power.desktop|100000|org.example.one.desktop|7" "$(tr '\n' '|' < "$(orderfile "$T/order/low")" | sed 's/|$//')"
# a count that is higher already (the entry was opened a lot) is left alone, the whole file
mkdir -p "$T/order/high/.cache"
printf 'org.example.one.desktop|7\npersonal-os-power.desktop|100050\n' > "$(orderfile "$T/order/high")"
_sum=$(cksum < "$(orderfile "$T/order/high")")
order "$T/order/high"
check start-order-high-file-is-left-alone "$_sum" "$(cksum < "$(orderfile "$T/order/high")")"
# a count with more digits than that, and one with letters
mkdir -p "$T/order/long/.cache" "$T/order/letters/.cache"
printf 'personal-os-power.desktop|12345678901234567890\n' > "$(orderfile "$T/order/long")"
_sum=$(cksum < "$(orderfile "$T/order/long")")
order "$T/order/long"
check start-order-long-count-is-left-alone "$_sum" "$(cksum < "$(orderfile "$T/order/long")")"
printf 'personal-os-power.desktop|abc\n' > "$(orderfile "$T/order/letters")"
order "$T/order/letters"
check start-order-count-with-letters-is-made-again "personal-os-power.desktop|100000" "$(cat "$(orderfile "$T/order/letters")")"
# an empty file
mkdir -p "$T/order/empty/.cache"
: > "$(orderfile "$T/order/empty")"
order "$T/order/empty"
check start-order-empty-file "personal-os-power.desktop|100000" "$(cat "$(orderfile "$T/order/empty")")"
# a file that is a link is the person's business; so is a folder where the file would be
mkdir -p "$T/order/link/.cache" "$T/order/dir/.cache/fuzzel"
echo "the person's own" > "$T/order/link-target"
ln -s "$T/order/link-target" "$(orderfile "$T/order/link")"
order "$T/order/link"
check start-order-link-exit 0 "$?"
check start-order-link-target-is-not-written "the person's own" "$(cat "$T/order/link-target")"
check start-order-link-is-still-a-link link "$([ -L "$(orderfile "$T/order/link")" ] && echo link || echo other)"
order "$T/order/dir"
check start-order-folder-in-the-way-exit 0 "$?"
check start-order-folder-in-the-way-stays-a-folder dir "$([ -d "$(orderfile "$T/order/dir")" ] && echo dir || echo other)"
# the cache folder that the person names (an absolute path) is used, one that is not written as a full path is not
mkdir -p "$T/order/xdg-home"
order "$T/order/xdg-home" XDG_CACHE_HOME="$T/order/xdg"
check start-order-named-folder-is-used "personal-os-power.desktop|100000" "$(cat "$T/order/xdg/fuzzel" 2>/dev/null)"
check start-order-named-folder-leaves-the-home-alone no "$([ -e "$T/order/xdg-home/.cache" ] && echo yes || echo no)"
mkdir -p "$T/order/rel-home"
order "$T/order/rel-home" XDG_CACHE_HOME=relative/folder
check start-order-relative-folder-is-not-used "personal-os-power.desktop|100000" "$(cat "$T/order/rel-home/.cache/fuzzel" 2>/dev/null)"
# no home folder at all: nothing is done, nothing is said
mkdir -p "$T/order/nohome"
(cd "$T/order/nohome" && env -i PATH=/usr/bin:/bin sh "$ORDER" >"$T/order/nohome.log" 2>&1; echo $? >"$T/order/nohome.rc")
check start-order-no-home-exit 0 "$(cat "$T/order/nohome.rc")"
check start-order-no-home-says-nothing "" "$(cat "$T/order/nohome.log")"
check start-order-no-home-writes-nothing 0 "$(find "$T/order/nohome" -type f | grep -vc 'nohome\.')"
# a cache folder that cannot be made (a file is in its place): said in a line, exit status 1
echo file > "$T/order/afile"
order "$T/order/new" XDG_CACHE_HOME="$T/order/afile/cache" >"$T/order/blocked.log" 2>&1
check start-order-blocked-exit 1 "$?"
check_has start-order-blocked-says-so "$(cat "$T/order/blocked.log")" 'could not be made'
# words
sh "$ORDER" --help >"$T/order/help.log" 2>&1
check start-order-help-exit 0 "$?"
check_has start-order-help-says-what-it-does "$(cat "$T/order/help.log")" 'Power off'
sh "$ORDER" bogus >"$T/order/bogus.log" 2>&1
check start-order-unknown-word-exit 2 "$?"
# ---- a program that was just installed is put right below "Power off" (the Start menu shows six programs at a time, so a new one
# that is listed by its name was out of sight, and a person who had installed it did not find it). The entries are made-up files in
# folders of the test's own. That the real launcher lists by these counts is what layout-check.sh looks at in the cloud for "Power off".
neworder() { # HOME-FOLDER: the program with the test's own folders of entries (the person's, and two of the system)
  _h=$1; shift
  env -i HOME="$_h" PATH=/usr/bin:/bin XDG_DATA_DIRS="$T/order/sys1:relative/sys:$T/order/sys2:$T/order/not-there" "$@" sh "$ORDER"
}
knownfile() { printf '%s/.local/state/personal-os/start-menu.known' "$1"; }
entry() { mkdir -p "$(dirname "$1")"; printf '[Desktop Entry]\nType=Application\nName=x\nExec=true\n' > "$1"; }
NH=$T/order/fresh
mkdir -p "$NH" "$T/order/sys1/applications" "$T/order/sys2/applications"
entry "$T/order/sys1/applications/org.example.files.desktop"
entry "$T/order/sys2/applications/org.example.web.desktop"
entry "$T/order/sys2/applications/personal-os-power.desktop"
# the first time: what is there is written down, and nothing is new
neworder "$NH" >"$T/order/fresh.log" 2>&1
check start-order-first-look-exit 0 "$?"
check start-order-first-look-says-nothing "" "$(cat "$T/order/fresh.log")"
check start-order-first-look-puts-nothing-up "personal-os-power.desktop|100000" "$(cat "$(orderfile "$NH")")"
check start-order-first-look-writes-the-list "org.example.files.desktop|org.example.web.desktop|personal-os-power.desktop" "$(tr '\n' '|' < "$(knownfile "$NH")" | sed 's/|$//')"
check start-order-list-is-the-persons-alone "-rw------- drwx------" "$(stat -c %A "$(knownfile "$NH")") $(stat -c %A "$NH/.local/state/personal-os")"
# a program is installed (a package of the system, one of the person's own, one in a folder below): each is put above the others,
# below "Power off"; a name that the launcher's file cannot hold is left out
entry "$T/order/sys1/applications/vlc.desktop"
entry "$NH/.local/share/applications/personal-os-pc-0123456789ab.desktop"
entry "$T/order/sys2/applications/kde/okular.desktop"
entry "$T/order/sys2/applications/with space.desktop"
entry "$T/order/sys2/applications/bar|name.desktop"
entry "$T/order/sys2/applications/too/deep/below.desktop"
: > "$T/order/sys2/applications/not-an-entry.txt"
neworder "$NH" >"$T/order/fresh.log" 2>&1
check start-order-new-programs-exit 0 "$?"
check start-order-new-programs-says-nothing "" "$(cat "$T/order/fresh.log")"
check start-order-new-programs-are-put-below-power-off "personal-os-power.desktop|100000|kde-okular.desktop|3|personal-os-pc-0123456789ab.desktop|2|vlc.desktop|1" "$(tr '\n' '|' < "$(orderfile "$NH")" | sed 's/|$//')"
check start-order-new-programs-are-in-the-list "kde-okular.desktop|org.example.files.desktop|org.example.web.desktop|personal-os-pc-0123456789ab.desktop|personal-os-power.desktop|vlc.desktop" "$(tr '\n' '|' < "$(knownfile "$NH")" | sed 's/|$//')"
# again: nothing is new, neither file is written again
_inode="$(stat -c %i "$(orderfile "$NH")") $(stat -c %i "$(knownfile "$NH")")"
neworder "$NH"
check start-order-new-programs-again-changes-nothing "$_inode" "$(stat -c %i "$(orderfile "$NH")") $(stat -c %i "$(knownfile "$NH")")"
# programs were opened meanwhile (the launcher counts); the next new program is above the one that was opened most
printf 'personal-os-power.desktop|100003\norg.example.files.desktop|41\nvlc.desktop|1\nnot a line of the launcher\nkde-okular.desktop|3\n' > "$(orderfile "$NH")"
entry "$T/order/sys1/applications/audacity.desktop"
neworder "$NH"
check start-order-newest-is-above-the-most-opened "personal-os-power.desktop|100003|audacity.desktop|42|org.example.files.desktop|41|vlc.desktop|1|not a line of the launcher|kde-okular.desktop|3" "$(tr '\n' '|' < "$(orderfile "$NH")" | sed 's/|$//')"
# a program that is taken away leaves the list, and is new when it is installed again: one line, with the highest count
rm "$T/order/sys1/applications/vlc.desktop"
neworder "$NH"
check start-order-removed-program-leaves-the-list 0 "$(grep -c '^vlc\.desktop$' "$(knownfile "$NH")")"
check start-order-removed-program-keeps-its-line 1 "$(grep -c '^vlc\.desktop|1$' "$(orderfile "$NH")")"
entry "$T/order/sys1/applications/vlc.desktop"
neworder "$NH"
check start-order-installed-again-is-new-again "vlc.desktop|43" "$(grep '^vlc\.desktop|' "$(orderfile "$NH")" | tr '\n' ' ' | sed 's/ $//')"
# never as much as "Power off", whatever the launcher's file says of another program
printf 'personal-os-power.desktop|100000\norg.example.files.desktop|99999\norg.example.web.desktop|123456\n' > "$(orderfile "$NH")"
entry "$T/order/sys1/applications/one.desktop"; entry "$T/order/sys1/applications/two.desktop"
neworder "$NH"
check start-order-new-program-stays-below-power-off "personal-os-power.desktop|100000|one.desktop|99999|two.desktop|99999|org.example.files.desktop|99999|org.example.web.desktop|123456" "$(tr '\n' '|' < "$(orderfile "$NH")" | sed 's/|$//')"
# "Power off" itself is never one of the new programs (a list from which it is missing)
grep -v '^personal-os-power' "$(knownfile "$NH")" > "$T/order/known.tmp"; cat "$T/order/known.tmp" > "$(knownfile "$NH")"
neworder "$NH"
check start-order-power-off-is-never-new 1 "$(grep -c '^personal-os-power\.desktop|' "$(orderfile "$NH")")"
# the first look of a person who has PC programs already (the update to this version): the ones that were never opened from the
# Start menu are put up, the one that was opened keeps its count, and so does every other program
PH=$T/order/pc
mkdir -p "$PH/.cache"
entry "$PH/.local/share/applications/personal-os-pc-aaaaaaaaaaaa.desktop"
entry "$PH/.local/share/applications/personal-os-pc-bbbbbbbbbbbb.desktop"
entry "$PH/.local/share/applications/personal-os-pc-cccccccccccc.desktop"
entry "$PH/.local/share/applications/the-persons-own.desktop"
printf 'personal-os-power.desktop|100000\npersonal-os-pc-bbbbbbbbbbbb.desktop|5\norg.example.web.desktop|2\n' > "$(orderfile "$PH")"
neworder "$PH"
check start-order-first-look-puts-up-the-pc-programs-never-opened "personal-os-power.desktop|100000|personal-os-pc-aaaaaaaaaaaa.desktop|7|personal-os-pc-cccccccccccc.desktop|6|personal-os-pc-bbbbbbbbbbbb.desktop|5|org.example.web.desktop|2" "$(tr '\n' '|' < "$(orderfile "$PH")" | sed 's/|$//')"
check start-order-first-look-lists-the-persons-own-too 1 "$(grep -c '^the-persons-own\.desktop$' "$(knownfile "$PH")")"
# the same with no file of the launcher yet
PH2=$T/order/pc2
entry "$PH2/.local/share/applications/personal-os-pc-dddddddddddd.desktop"
neworder "$PH2"
check start-order-first-look-with-no-counts "personal-os-power.desktop|100000|personal-os-pc-dddddddddddd.desktop|1" "$(tr '\n' '|' < "$(orderfile "$PH2")" | sed 's/|$//')"
# the folders that the person names are used (full paths only)
XH=$T/order/named
mkdir -p "$XH"
entry "$T/order/named-data/applications/personal-os-pc-eeeeeeeeeeee.desktop"
neworder "$XH" XDG_DATA_HOME="$T/order/named-data" XDG_STATE_HOME="$T/order/named-state"
check start-order-named-folders-are-used "personal-os-pc-eeeeeeeeeeee.desktop|1 yes no" "$(sed -n 2p "$(orderfile "$XH")") $([ -f "$T/order/named-state/personal-os/start-menu.known" ] && echo yes || echo no) $([ -e "$XH/.local" ] && echo yes || echo no)"
# a list that is a link is the person's business: it is not written through, and nothing counts as new
LH=$T/order/listlink
mkdir -p "$LH/.local/state/personal-os"
echo "the person's own" > "$T/order/listlink-target"
ln -s "$T/order/listlink-target" "$(knownfile "$LH")"
entry "$LH/.local/share/applications/personal-os-pc-ffffffffffff.desktop"
neworder "$LH" >"$T/order/listlink.log" 2>&1
check start-order-list-link-exit 0 "$?"
check start-order-list-link-target-is-not-written "the person's own" "$(cat "$T/order/listlink-target")"
check start-order-list-link-puts-nothing-up "personal-os-power.desktop|100000" "$(cat "$(orderfile "$LH")")"
# a list that cannot be written is said in a line (exit status 1), after the launcher's file was written: new the next time too
if [ "$(id -u)" != 0 ]; then
  BH=$T/order/listblocked
  entry "$BH/.local/share/applications/personal-os-pc-999999999999.desktop"
  mkdir -p "$BH/.local/state"; : > "$BH/.local/state/personal-os"
  neworder "$BH" >"$T/order/listblocked.log" 2>&1
  check start-order-list-blocked-exit 1 "$?"
  check_has start-order-list-blocked-says-so "$(cat "$T/order/listblocked.log")" 'could not be made'
  check start-order-list-blocked-put-the-program-up 1 "$(grep -c '^personal-os-pc-999999999999\.desktop|1$' "$(orderfile "$BH")")"
fi
# only the names of the entries are read: the program opens no entry file (it has no word that reads one)
check start-order-reads-no-entry-file 0 "$(grep -Ec '(cat|sed|awk|grep|head|read)[^|]*\.desktop"' "$ORDER")"
# the Start menu program asks for it each time before the launcher starts, and opens the Start menu whatever it answers
check start-menu-asks-for-the-new-programs-first yes "$(awk '/personal-os-start-order >\/dev\/null 2>&1 <\/dev\/null \|\| true/ { seen = NR } /^exec fuzzel$/ { if (seen && seen < NR) print "yes"; else print "no" }' "$BIN/personal-os-menu")"
mkdir -p "$T/order/menu-bin" "$T/order/menu-home"
printf '#!/bin/sh\nexit 1\n' > "$T/order/menu-bin/pkill"
printf '#!/bin/sh\necho order >> "$MENU_LOG"\nexit 1\n' > "$T/order/menu-bin/personal-os-start-order"
printf '#!/bin/sh\necho "fuzzel $*" >> "$MENU_LOG"\n' > "$T/order/menu-bin/fuzzel"
chmod +x "$T/order/menu-bin/pkill" "$T/order/menu-bin/personal-os-start-order" "$T/order/menu-bin/fuzzel"
env -i HOME="$T/order/menu-home" PATH="$T/order/menu-bin:/usr/bin:/bin" MENU_LOG="$T/order/menu.log" sh "$BIN/personal-os-menu" >/dev/null 2>&1
check start-menu-open-exit 0 "$?"
check start-menu-open-order "order|fuzzel " "$(tr '\n' '|' < "$T/order/menu.log" | sed 's/|$//')"
: > "$T/order/menu.log"
env -i HOME="$T/order/menu-home" PATH="$T/order/menu-bin:/usr/bin:/bin" MENU_LOG="$T/order/menu.log" sh "$BIN/personal-os-menu" --close >/dev/null 2>&1
check start-menu-close-starts-nothing "" "$(cat "$T/order/menu.log")"
rm "$T/order/menu-bin/personal-os-start-order"; : > "$T/order/menu.log"
env -i HOME="$T/order/menu-home" PATH="$T/order/menu-bin:/usr/bin:/bin" MENU_LOG="$T/order/menu.log" sh "$BIN/personal-os-menu" >/dev/null 2>&1
check start-menu-opens-without-the-order-program "fuzzel " "$(tr '\n' '|' < "$T/order/menu.log" | sed 's/|$//')"
# no half-made file is left behind anywhere
check start-order-leaves-no-temporary-file 0 "$(find "$T/order" \( -name '.fuzzel.*' -o -name '.start-menu.*' \) | wc -l | tr -d ' ')"

# ---- 8j. the menu of a right click in a terminal window: personal-os-terminal-menu ---------------------------------
# A person said that the right mouse button shows nothing in a terminal and that nothing can be copied or pasted there. The terminal
# program has no menu of its own and its keys for the clipboard are Ctrl+Shift+C and Ctrl+Shift+V only. Its settings (made by the look
# tool) now put marked text on the clipboard, let Ctrl+V paste, and start personal-os-terminal-menu on a right click. Here: the settings,
# and what the program does without its window. The window itself, on the real window manager with the real terminal, is
# terminal-menu-check.sh, which the Desktop check runs in the cloud.
TMENU=$BIN/personal-os-terminal-menu
check tmenu-program-is-executable yes "$([ -x "$TMENU" ] && echo yes || echo no)"
check tmenu-program-is-only-ascii "" "$(LC_ALL=C grep -nP '[^\x00-\x7F]' "$TMENU" | head -n 3)"
check tmenu-program-compiles 0 "$(python3 -B -c 'import sys; compile(open(sys.argv[1], encoding="utf-8").read(), sys.argv[1], "exec")' "$TMENU" >/dev/null 2>&1; echo $?)"
check tmenu-program-uses-no-shell-and-no-network "" "$(grep -n -E 'pkexec|sudo|setuid|seteuid|shell=True|os\.system|eval\(|exec\(|socket|urllib|http' "$TMENU" | head -n 3)"
check tmenu-program-never-reads-the-clipboard-itself "" "$(grep -n -E 'wl-paste|wl-copy|Gtk\.Clipboard|get_clipboard' "$TMENU" | head -n 3)"
# the settings: in the template, in the file that comes with the system, and in what the look tool makes for a new account
tmenu_sections() { # FILE -> "section: line" for every setting line (what is in which part of the file)
  awk '/^\[/ { part = $0; next } /^[a-z]/ { print part ": " $0 }' "$1"
}
for _f in "$REPO/desktop/data/look/foot.ini.in" "$INC/etc/xdg/foot/foot.ini" "$T/made/.config/foot/foot.ini"; do
  case $_f in *.in) _n=template ;; "$INC"/*) _n=shipped ;; *) _n=made ;; esac
  _lines=$(tmenu_sections "$_f")
  check_has "tmenu-settings-$_n-right-click-starts-the-menu" "$_lines" '^\[mouse-bindings\]: pipe-visible=\[personal-os-terminal-menu\] BTN_RIGHT$'
  check_has "tmenu-settings-$_n-right-click-is-taken-from-stretching" "$_lines" '^\[mouse-bindings\]: select-extend=none$'
  # (the terminal refuses its whole settings file when a button is given to two things: the old use must go first)
  check "tmenu-settings-$_n-taken-away-before-it-is-given" yes "$([ "$(grep -n '^select-extend=none$' "$_f" | cut -d: -f1)" -lt "$(grep -n '^pipe-visible=' "$_f" | cut -d: -f1)" ] && echo yes || echo no)"
  check_has "tmenu-settings-$_n-ctrl-v-pastes" "$_lines" '^\[key-bindings\]: clipboard-paste=Control\+Shift\+v Control\+v XF86Paste$'
  check_has "tmenu-settings-$_n-marked-text-goes-to-the-clipboard" "$_lines" '^\[main\]: selection-target=both$'
  check "tmenu-settings-$_n-ctrl-c-is-left-alone" 0 "$(grep -c '^clipboard-copy=' "$_f")"
  # the colours stay the last part: a line of your own without a part of its own (custom/terminal.ini) lands there, as before
  check "tmenu-settings-$_n-colours-are-the-last-part" "[colors]" "$(grep '^\[' "$_f" | tail -n 1)"
  check "tmenu-settings-$_n-each-part-once" "" "$(grep '^\[' "$_f" | sort | uniq -d)"
done
if command -v foot >/dev/null 2>&1; then
  check tmenu-settings-the-terminal-accepts-them 0 "$(foot --config="$T/made/.config/foot/foot.ini" --check-config >/dev/null 2>&1; echo $?)"
fi
# what the program does without its window (a made-up key presser writes down what it was asked)
TM=$T/tmenu
mkdir -p "$TM/bin"
cat > "$TM/bin/keys" <<MADEUP
#!/bin/sh
echo "keys \$*" >> "$TM/log"
readlink "/proc/\$PPID/fd/0" > "$TM/stdin" 2>/dev/null
[ -z "\${KEYS_FAIL:-}" ] || { echo "Compositor does not support the virtual keyboard protocol" >&2; exit 1; }
MADEUP
chmod +x "$TM/bin/keys"
tmenu() { env -i PATH="/usr/bin:/bin" HOME="$TM" PERSONAL_OS_TERMINAL_MENU_KEYS="$TM/bin/keys" "$@"; }
out=$(tmenu "$PY" "$TMENU" --help 2>&1); rc=$?
check tmenu-help-exit 0 "$rc"
check_has tmenu-help-says "$out" '^Usage: personal-os-terminal-menu '
check tmenu-help-presses-nothing no "$([ -e "$TM/log" ] && echo yes || echo no)"
out=$(tmenu "$PY" "$TMENU" --paste </dev/null 2>&1); rc=$?
check tmenu-paste-exit "0|" "$rc|$out"
check tmenu-paste-presses-the-paste-key "keys -k XF86Paste" "$(cat "$TM/log" 2>/dev/null)"
rm -f "$TM/log"
out=$(tmenu "$PY" "$TMENU" --copy </dev/null 2>&1); rc=$?
check tmenu-copy-exit "0|" "$rc|$out"
check tmenu-copy-presses-the-copy-key "keys -k XF86Copy" "$(cat "$TM/log" 2>/dev/null)"
rm -f "$TM/log"
# the terminal hands the text of its window to the program: it is not read, and the pipe is let go before the key is pressed
out=$(yes 'a line of the terminal window' 2>/dev/null | head -c 400000 | tmenu timeout 20 "$PY" "$TMENU" --paste 2>&1); rc=$?
check tmenu-the-text-of-the-window-is-left "0||keys -k XF86Paste" "$rc|$out|$(cat "$TM/log" 2>/dev/null)"
check tmenu-the-text-of-the-window-is-let-go /dev/null "$(cat "$TM/stdin" 2>/dev/null)"
rm -f "$TM/log"
out=$(tmenu KEYS_FAIL=1 "$PY" "$TMENU" --paste </dev/null 2>&1); rc=$?
check tmenu-key-presser-fails-exit 4 "$rc"
check_has tmenu-key-presser-fails-says-why "$out" '^personal-os-terminal-menu: the key could not be pressed \(.*/keys\): Compositor does not support the virtual keyboard protocol$'
out=$(env -i PATH="/usr/bin:/bin" HOME="$TM" PERSONAL_OS_TERMINAL_MENU_KEYS="$TM/bin/not-there" "$PY" "$TMENU" --copy </dev/null 2>&1); rc=$?
check tmenu-key-presser-missing-exit 4 "$rc"
check_has tmenu-key-presser-missing-says "$out" '^personal-os-terminal-menu: the key could not be pressed '
rm -f "$TM/log"
for _words in "bogus" "--copy --paste" "--paste now" "-x"; do
  # shellcheck disable=SC2086
  out=$(tmenu "$PY" "$TMENU" $_words </dev/null 2>&1); rc=$?
  check "tmenu-unknown-words-exit-$(printf '%s' "$_words" | tr ' ' '_')" 2 "$rc"
  check_has "tmenu-unknown-words-says-$(printf '%s' "$_words" | tr ' ' '_')" "$out" '^personal-os-terminal-menu: unknown words: .* \(see --help\)$'
done
check tmenu-unknown-words-press-nothing no "$([ -e "$TM/log" ] && echo yes || echo no)"
# no screen (or no window toolkit): no menu, a plain word, and nothing is pressed
out=$(tmenu "$PY" "$TMENU" </dev/null 2>&1); rc=$?
check tmenu-no-screen-exit 3 "$rc"
check_has tmenu-no-screen-says "$out" '^personal-os-terminal-menu: (there is no screen that a menu can be put on|the window toolkit is missing: )'
check tmenu-no-screen-presses-nothing no "$([ -e "$TM/log" ] && echo yes || echo no)"
# one menu at a time: while one program holds the session's lock, a second one ends at once and presses nothing
mkdir -p "$TM/run"
check tmenu-one-at-a-time "first: taken|second: refused|third: taken" "$(XDG_RUNTIME_DIR="$TM/run" python3 -B -c '
import importlib.machinery, importlib.util, os, subprocess, sys
loader = importlib.machinery.SourceFileLoader("tmenu", sys.argv[1])
spec = importlib.util.spec_from_loader("tmenu", loader)
tmenu = importlib.util.module_from_spec(spec)
loader.exec_module(tmenu)
ask = "import importlib.machinery, importlib.util, sys\nloader = importlib.machinery.SourceFileLoader(\"tmenu\", sys.argv[1])\nspec = importlib.util.spec_from_loader(\"tmenu\", loader)\ntmenu = importlib.util.module_from_spec(spec)\nloader.exec_module(tmenu)\nprint(\"refused\" if tmenu.the_only_one() is None else \"taken\")"
def other():
    return subprocess.run([sys.executable, "-B", "-c", ask, sys.argv[1]], capture_output=True, text=True).stdout.strip()
lock = tmenu.the_only_one()
first = "refused" if lock is None else "taken"
second = other()
os.close(lock)
print("first: " + first, "second: " + second, "third: " + other(), sep="|")' "$TMENU" 2>&1)"
check tmenu-one-at-a-time-lock-is-the-sessions-own "600 personal-os-terminal-menu.lock" "$(stat -c '%a %n' "$TM/run"/* 2>/dev/null | sed 's|/.*/||')"
# where the menu goes (at the pointer, and wholly on the screen), and the entries with the keys they stand for
check tmenu-place-and-entries "(100, 100)|(1126, 656)|(4, 4)|(1126, 300)|(640, 656)|(0, 0)|(30, 0)|Copy:Ctrl+Shift+C:XF86Copy|Paste:Ctrl+V:XF86Paste" "$(python3 -B -c '
import importlib.machinery, importlib.util, sys
loader = importlib.machinery.SourceFileLoader("tmenu", sys.argv[1])
spec = importlib.util.spec_from_loader("tmenu", loader)
tmenu = importlib.util.module_from_spec(spec)
loader.exec_module(tmenu)
size, room = (150, 60), (1280, 720)
print(tmenu.place((100, 100), size, room), tmenu.place((1279, 719), size, room), tmenu.place((0, 0), size, room),
      tmenu.place((5000, 300), size, room), tmenu.place((640.7, 5000), size, room),
      tmenu.place((30, 30), size, (100, 40)), tmenu.place((30, 30), size, (400, 40)),
      "|".join(":".join(entry) for entry in tmenu.ENTRIES), sep="|")' "$TMENU" 2>&1)"
# the image has what the program needs, an update brings it to an older computer, and the build stops when a piece is missing
for _pkg in gir1.2-gtklayershell-0.1 wtype; do
  check "tmenu-package-in-the-image-$_pkg" 1 "$(grep -cx "$_pkg" "$REPO/image/config/package-lists/personal-os.list.chroot")"
  check "tmenu-package-comes-with-an-update-$_pkg" 1 "$(grep -cx "$_pkg" "$REPO/image/update/needs.list")"
done
TMHOOK=$REPO/image/config/hooks/live/5700-personal-os-desktop.hook.chroot
check tmenu-hook-checks-the-program yes "$(grep -q '^         personal-os-terminal-menu .$' "$TMHOOK" && echo yes || echo no)"
check tmenu-hook-checks-the-key-presser 1 "$(grep -c '^command -v wtype >/dev/null 2>&1 || stop ' "$TMHOOK")"
check tmenu-hook-checks-the-sheet 1 "$(grep -c '^python3 -c .import gi; gi.require_version("GtkLayerShell", "0.1"); from gi.repository import GtkLayerShell. || stop ' "$TMHOOK")"
check tmenu-hook-checks-the-settings 1 "$(grep -c '^grep -q .*pipe-visible=.*personal-os-terminal-menu.* BTN_RIGHT.* /etc/xdg/foot/foot.ini || stop ' "$TMHOOK")"
# the cloud's look at the real thing
TMCHECK=$HERE/terminal-menu-check.sh
check tmenu-check-syntax "" "$(sh -n "$TMCHECK" 2>&1 | head -n 2)"
check tmenu-check-goes-through-every-scene 12 "$(grep -c '^if wanted \(settings\|marked\|menu\|again\|keyboard\|paste\|copy\|beside\|twice\|held\|keys\|prompt\); then$' "$TMCHECK")"
check tmenu-check-is-in-the-cloud-recipe 1 "$(grep -c '^              sh desktop/tests/terminal-menu-check.sh --out /work/out/terminal || status=\$?$' "$REPO/.github/workflows/desktop-check.yml")"
check tmenu-check-recipe-installs-what-it-needs 1 "$(grep -c '^                labwc foot xvfb xdotool grim wl-clipboard wtype dbus-bin dbus-daemon .$' "$REPO/.github/workflows/desktop-check.yml")"
check tmenu-check-recipe-installs-the-sheet 1 "$(grep -c '^                python3 python3-gi gir1.2-gtk-3.0 gir1.2-gtklayershell-0.1 ' "$REPO/.github/workflows/desktop-check.yml")"

# ---- 8k. packed folders (.zip, .rar, .7z): personal-os-unpack is in the image, with the program that it needs ----------
# A person said again that .exe files and other files from a PC do not run. The engine for .exe files was tried with real
# installers and worked; what the image did not have at all was a program for packed folders, and much of what comes from a PC
# comes packed. personal-os-unpack (launcher/bin, with its own tests in launcher/tests/unpack-tests.sh) unpacks one into a new
# folder on a double click. Here: that it reaches the image and an installed computer whole.
UNPACK=$REPO/launcher/bin/personal-os-unpack
HOOK57=$REPO/image/config/hooks/live/5700-personal-os-desktop.hook.chroot
check unpack-program-is-executable yes "$([ -x "$UNPACK" ] && echo yes || echo no)"
check unpack-program-syntax 0 "$(sh -n "$UNPACK" >/dev/null 2>&1; echo $?)"
check unpack-tests-syntax 0 "$(sh -n "$REPO/launcher/tests/unpack-tests.sh" >/dev/null 2>&1; echo $?)"
check unpack-entry-is-there yes "$([ -s "$REPO/launcher/data/personal-os-unpack.desktop" ] && echo yes || echo no)"
check unpack-entry-goes-into-the-image 1 "$(grep -c 'cp "\$REPO"/launcher/data/\*.desktop "\$inc/usr/share/applications/"' "$REPO/image/build.sh")"
check unpack-program-goes-into-the-image 1 "$(grep -c 'cp "\$REPO"/launcher/bin/\* "\$inc/usr/local/bin/"' "$REPO/image/build.sh")"
check unpack-tool-in-the-package-list 1 "$(grep -c '^libarchive-tools$' "$REPO/image/config/package-lists/personal-os.list.chroot")"
check unpack-tool-in-the-needs-of-the-update 1 "$(grep -c '^libarchive-tools$' "$REPO/image/update/needs.list")"
check unpack-tool-is-the-one-the-program-calls 1 "$(grep -c '^UNPACKER=bsdtar$' "$UNPACK")"
check unpack-hook-insists-on-the-program 1 "$(grep -c '^         personal-os-unpack .$' "$HOOK57")"
check unpack-hook-insists-on-the-tool 1 "$(grep -c '^command -v bsdtar >/dev/null 2>&1 || stop ' "$HOOK57")"
check unpack-hook-insists-on-the-entry 1 "$(grep -c '^\[ -s /usr/share/applications/personal-os-unpack.desktop \] || stop ' "$HOOK57")"
check unpack-hook-insists-on-the-kind 1 "$(grep -c "^grep -q '\^application/zip=personal-os-unpack.desktop\$' /etc/xdg/mimeapps.list || stop " "$HOOK57")"
check unpack-hook-unpacks-for-real 1 "$(grep -c 'PERSONAL_OS_NO_WINDOW=1 /usr/local/bin/personal-os-unpack "\$_up/Tool.zip"' "$HOOK57")"
check unpack-hook-looks-at-what-came-out 1 "$(grep -c '"\$(cat "\$_up/Tool/read me.txt" 2>/dev/null)" = works' "$HOOK57")"
check unpack-kinds-in-the-list-of-programs 10 "$(grep -c '=personal-os-unpack\.desktop$' "$INC/etc/xdg/mimeapps.list")"
# the hook's own trial, done here the way the hook does it (where the unpacking program is installed)
if command -v bsdtar >/dev/null 2>&1; then
  _up=$T/unpack-hook
  mkdir -p "$_up/Tool" && echo works > "$_up/Tool/read me.txt"
  ( cd "$_up" && bsdtar -c --format zip -f Tool.zip Tool && rm -r Tool )
  check unpack-hook-trial-exit 0 "$(HOME="$_up" PERSONAL_OS_NO_WINDOW=1 sh "$UNPACK" "$_up/Tool.zip" >/dev/null 2>&1; echo $?)"
  check unpack-hook-trial-content works "$(cat "$_up/Tool/read me.txt" 2>/dev/null)"
fi

# ---- 9. everything is well-formed ------------------------------------------------

for f in "$BIN/personal-os-desktop" "$BIN/personal-os-greeter-session" "$BIN/personal-os-tty1-login" "$BIN/personal-os-clockface" "$BIN/personal-os-start-order" "$H" "$M" "$REPO"/image/config/hooks/live/5[567]00-*.hook.chroot "$REPO"/image/config/hooks/live/5610-*.hook.chroot; do
  check "syntax-${f##*/}" "" "$(sh -n "$f" 2>&1 | head -n 2)"
done
if command -v shellcheck >/dev/null 2>&1; then
  check shellcheck-desktop "" "$(shellcheck "$BIN/personal-os-desktop" "$BIN/personal-os-greeter-session" "$BIN/personal-os-tty1-login" "$BIN/personal-os-run" "$BIN/personal-os-clockface" "$BIN/personal-os-start-order" "$H" \
    "$BIN/personal-os-idle" "$BIN/personal-os-shot" "$HERE/wine-hook-check.sh" "$HERE/terminal-menu-check.sh" \
    "$REPO"/image/config/hooks/live/5[567]00-*.hook.chroot "$REPO"/image/config/hooks/live/5610-*.hook.chroot "$HERE/run-tests.sh" 2>&1 | head -n 12)"
fi
check python-compiles "" "$(python3 -c 'import ast, sys
for name in sys.argv[1:]: ast.parse(open(name).read())' "$BIN/personal-os-greeter" "$BIN/personal-os-settings" "$BIN/personal-os-tasks" "$BIN/personal-os-look" "$BIN/personal-os-screen" "$BIN/personal-os-brightness" "$BIN/personal-os-battery" "$BIN/personal-os-rail-poke" "$HERE/rail-poke-test.py" "$BIN/personal-os-bluetooth" "$BIN/personal-os-network" "$REPO/image/update/skel-stock.py" "$REPO/desktop/tools/make-cursors.py" "$HERE/cursor-check.py" "$HERE/mime-names-check.py" "$HERE/look-test.py" "$HERE/clockface-test.py" "$HERE/clock-gui-test.py" "$HERE/screen-test.py" "$HERE/screen-gui-test.py" "$HERE/brightness-test.py" "$HERE/battery-test.py" "$HERE/battery-gui-test.py" "$HERE/bluetooth-test.py" "$HERE/bluetooth-gui-test.py" "$HERE/fake-bluez.py" "$HERE/network-test.py" "$HERE/network-gui-test.py" "$HERE/fake-nmcli.py" "$HERE/pointer-gui-test.py" "$HERE/single-gui-test.py" "$HERE/wallpaper-gui-test.py" "$HERE/memory-test.py" "$HERE/tasks-gui-test.py" "$REPO/desktop/tools/make-wallpapers.py" 2>&1 | tail -n 1)"
if python3 -m pyflakes --version >/dev/null 2>&1; then
  check pyflakes-greeter "" "$(python3 -m pyflakes "$BIN/personal-os-greeter" "$HERE/greeter-gui-test.py" 2>&1 | head -n 6)"
  check pyflakes-usb "" "$(python3 -m pyflakes "$BIN/personal-os-usb" "$REPO/launcher/bin/personal-os-usb-write" "$REPO/launcher/bin/personal-os-pc-menu" "$REPO/launcher/tests/pc-menu-test.py" "$REPO/launcher/bin/personal-os-pc-drive" "$REPO/launcher/tests/pc-drive-test.py" "$REPO/launcher/bin/personal-os-pc-serve" "$REPO/launcher/tests/pc-serve-test.py" "$REPO/launcher/tests/pc-join-test.py" "$REPO/launcher/bin/personal-os-pc-check" "$REPO/launcher/tests/pc-check-test.py" "$HERE/usb-gui-test.py" "$HERE/installed-gui-test.py" 2>&1 | head -n 6)"
  check pyflakes-look "" "$(python3 -m pyflakes "$BIN/personal-os-look" "$REPO/image/update/skel-stock.py" "$HERE/look-test.py" "$HERE/layout-probe.py" "$HERE/layout-probe-test.py" 2>&1 | head -n 6)"
  check pyflakes-screen "" "$(python3 -m pyflakes "$BIN/personal-os-screen" "$BIN/personal-os-brightness" "$BIN/personal-os-battery" "$BIN/personal-os-rail-poke" "$HERE/rail-poke-test.py" "$BIN/personal-os-bluetooth" "$BIN/personal-os-network" "$HERE/bluetooth-test.py" "$HERE/bluetooth-gui-test.py" "$HERE/fake-bluez.py" "$HERE/network-test.py" "$HERE/network-gui-test.py" "$HERE/fake-nmcli.py" "$HERE/screen-test.py" "$HERE/screen-gui-test.py" "$HERE/brightness-test.py" "$HERE/battery-test.py" "$HERE/battery-gui-test.py" "$HERE/single-gui-test.py" "$HERE/memory-test.py" "$HERE/tasks-gui-test.py" "$BIN/personal-os-tasks" 2>&1 | head -n 6)"
  check pyflakes-cursors "" "$(python3 -m pyflakes "$REPO/desktop/tools/make-cursors.py" "$HERE/cursor-check.py" "$HERE/mime-names-check.py" 2>&1 | head -n 6)"
  check pyflakes-cmd "" "$(python3 -m pyflakes "$BIN/personal-os-cmd" "$HERE/cmd-test.py" 2>&1 | head -n 6)"
  check pyflakes-powershell "" "$(python3 -m pyflakes "$BIN/personal-os-powershell" "$HERE/powershell-test.py" 2>&1 | head -n 6)"
  check pyflakes-wallpapers "" "$(python3 -m pyflakes "$REPO/desktop/tools/make-wallpapers.py" "$HERE/wallpaper-gui-test.py" "$HERE/pointer-gui-test.py" "$HERE/look-gui-test.py" "$HERE/clockface-test.py" "$HERE/clock-gui-test.py" 2>&1 | head -n 6)"
fi

printf '%s passed, %s failed\n' "$PASS" "$FAIL"
[ "$FAIL" -eq 0 ]
