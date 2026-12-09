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

# ---- 1. starting the desktop -------------------------------------------------

mkdir -p "$T/bin"
printf '#!/bin/sh\necho "labwc started layout=${XKB_DEFAULT_LAYOUT:-} variant=${XKB_DEFAULT_VARIANT:-} type=$XDG_SESSION_TYPE data=$XDG_DATA_DIRS"\n' > "$T/bin/labwc"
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
out=$(PERSONAL_OS_TEST_UID=1000 PERSONAL_OS_KEYBOARD_FILE="$T/keyboard" PERSONAL_OS_DRY_RUN=1 XDG_DATA_DIRS='' PATH="$T/bin:/usr/bin:/bin" sh "$BIN/personal-os-desktop" 2>&1)
check desktop-dry-run "0 layout=de variant=nodeadkeys data=/usr/local/share:/usr/share" "$? $out"
out=$(PERSONAL_OS_TEST_UID=1000 PERSONAL_OS_KEYBOARD_FILE="$T/keyboard" XDG_DATA_DIRS=/flatpak:/usr/share PATH="$T/bin:/bin" sh "$BIN/personal-os-desktop" 2>&1)
check desktop-becomes-labwc "labwc started layout=de variant=nodeadkeys type=wayland data=/flatpak:/usr/share" "$out"
out=$(PERSONAL_OS_TEST_UID=1000 PERSONAL_OS_KEYBOARD_FILE="$T/none" XDG_DATA_DIRS='' PATH="$T/bin:/bin" sh "$BIN/personal-os-desktop" 2>&1)
check desktop-without-keyboard-file "labwc started layout= variant= type=wayland data=/usr/local/share:/usr/share" "$out"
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
open(sheet, "w").write('window { background-image: url("@WALLPAPER@"); }')
g.CSS_FILES = (os.path.join(tmp, "no.css"), sheet)
print("css:", g.css_text({"wallpaper": picture}) == 'window { background-image: url("file://%s"); }' % picture,
      g.css_text({"wallpaper": os.path.join(tmp, "gone.jpg")}), g.css_text({"wallpaper": picture + '");x'}))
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
css: True window { background-image: url(\"\"); } window { background-image: url(\"\"); }
mark: True 0
mark without a folder: False
demo: (True, '') (False, 'wrong')" "$got"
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

# the boot menus of the USB stick
B=$REPO/image/bootloaders
check_has bootmenu-grub-entry "$(cat "$B/grub.cfg")" '^menuentry "Personal OS" '
check bootmenu-grub-words 3 "$(grep -c -E '^	(linux	@KERNEL_LIVE@ @APPEND_LIVE@( nomodeset)?|initrd	@INITRD_LIVE@)$' "$B/grub.cfg" | awk '{print ($1 == 4) ? 3 : $1}')"
# live-build replaces every line that holds this word with its own entries
check bootmenu-grub-no-entry-marker 0 "$(cat "$B"/*.cfg "$B"/*.in "$B"/*.txt | grep -c 'LINUX_LIVE')"
check bootmenu-no-debian-word 0 "$(cat "$B"/*.cfg "$B"/*.in "$B"/*.txt | grep -c -i 'debian\|live system')"
check_has bootmenu-bios-entry "$(cat "$B/live.cfg.in")" '^	menu label \^Personal OS$'
check bootmenu-bios-words 2 "$(grep -c '^	append @APPEND_LIVE@' "$B/live.cfg.in")"
check_has bootmenu-bios-keeps-installer-line "$(cat "$B/menu.cfg")" '^@OPTIONAL_INSTALLER_INCLUDE@$'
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
I=$A/includes.chroot_after_packages
for f in package-lists/splash.list.chroot package-lists/login.list.chroot hooks/live/5500-personal-os-splash.hook.chroot \
         hooks/live/5600-personal-os-login.hook.chroot includes.chroot_after_packages/usr/local/bin/personal-os-greeter \
         includes.chroot_after_packages/usr/local/bin/personal-os-desktop includes.chroot_after_packages/etc/greetd/config.toml \
         includes.chroot_after_packages/usr/share/personal-os/greeter.css includes.chroot_after_packages/etc/personal-os/greeter.conf \
         includes.chroot_after_packages/usr/share/plymouth/themes/personal-os/watermark.png; do
  check "stage-all-has-${f##*/}" yes "$([ -s "$A/$f" ] && echo yes || echo no)"
done
check stage-all-programs-can-run "" "$(find "$I/usr/local/bin" "$I/usr/share/personal-os/initramfs" "$A/hooks/live" -type f ! -perm -0111 \( -name '*personal-os*' -o -name 'plymouth-hook' \) | head -n 3)"
check_has stage-all-quiet-start "$(cat "$I/etc/default/grub.d/50-personal-os.cfg")" ' quiet splash loglevel=3"$'
S=nosplash; stage S=nosplash WITH_SPLASH=0
check stage-nosplash-exit 0 "$?"
check stage-nosplash-leaves-out "" "$(find "$T/nosplash/config" -name 'splash.list.chroot' -o -name '*plymouth*' -o -name '*personal-os-splash*' -o -name 'initramfs' | head -n 3)"
check stage-nosplash-no-quiet-words 0 "$(grep -c 'splash\|quiet' "$T/nosplash/config/includes.chroot_after_packages/etc/default/grub.d/50-personal-os.cfg")"
check stage-nosplash-keeps-login yes "$([ -s "$T/nosplash/config/package-lists/login.list.chroot" ] && echo yes || echo no)"
S=nologin; stage S=nologin WITH_LOGIN_SCREEN=0
check stage-nologin-exit 0 "$?"
check stage-nologin-leaves-out "" "$(find "$T/nologin/config" -name 'login.list.chroot' -o -name '*greet*' -o -name '*personal-os-login*' -o -path '*getty@*' | head -n 3)"
check stage-nologin-keeps-desktop-start yes "$([ -x "$T/nologin/config/includes.chroot_after_packages/usr/local/bin/personal-os-desktop" ] && echo yes || echo no)"
S=bad; stage S=bad WITH_SPLASH=yes
check stage-bad-switch-stops 1 "$?"
check_has stage-bad-switch-says "$(cat "$T/bad.log")" "switches take 0 or 1, not 'yes'"

# ---- 7. everything is well-formed ------------------------------------------------

for f in "$BIN/personal-os-desktop" "$BIN/personal-os-greeter-session" "$H" "$M" "$REPO"/image/config/hooks/live/5[56]00-*.hook.chroot; do
  check "syntax-${f##*/}" "" "$(sh -n "$f" 2>&1 | head -n 2)"
done
if command -v shellcheck >/dev/null 2>&1; then
  check shellcheck-desktop "" "$(shellcheck "$BIN/personal-os-desktop" "$BIN/personal-os-greeter-session" "$H" \
    "$REPO"/image/config/hooks/live/5[56]00-*.hook.chroot "$HERE/run-tests.sh" 2>&1 | head -n 12)"
fi
check python-compiles "" "$(python3 -c 'import ast, sys; ast.parse(open(sys.argv[1]).read())' "$BIN/personal-os-greeter" 2>&1 | tail -n 1)"
if python3 -m pyflakes --version >/dev/null 2>&1; then
  check pyflakes-greeter "" "$(python3 -m pyflakes "$BIN/personal-os-greeter" 2>&1 | head -n 6)"
fi

printf '%s passed, %s failed\n' "$PASS" "$FAIL"
[ "$FAIL" -eq 0 ]
