#!/bin/sh
# Tests for personal-os-unpack (a double click on a packed folder: .zip, .rar, .7z and the like), for its menu entry
# and for the file kinds that are given to it. Needs POSIX sh and python3; the checks that unpack for real need
# bsdtar (the package libarchive-tools) and are left out, with a line that says so, where it is not installed.
#
# No window is opened and no file manager is started: the window program, the program that starts apps and the file
# manager are stand-ins that write down what they were asked. bsdtar is the real one, and so are the packed folders:
# they are made here, with python3 and with bsdtar itself, the harmful ones too.
# shellcheck disable=SC2016  # single-quoted text below is program code on purpose
set -u

HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)
UNPACK=$HERE/../bin/personal-os-unpack
ENTRY=$HERE/../data/personal-os-unpack.desktop
MIME=$REPO/image/config/includes.chroot/etc/xdg/mimeapps.list
T=$(mktemp -d)
trap 'chmod -R u+rwX "$T" 2>/dev/null; rm -rf "$T"' EXIT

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
    printf 'FAIL %s\n  wanted a match for: %s\n  in: %s\n' "$1" "$3" "$2"
  fi
}
check_lacks() { # name text regex
  if printf '%s\n' "$2" | grep -Eq -- "$3"; then
    FAIL=$((FAIL + 1))
    printf 'FAIL %s\n  did not want a match for: %s\n  in: %s\n' "$1" "$3" "$2"
  else
    PASS=$((PASS + 1))
  fi
}

# ---- stand-ins ------------------------------------------------------------------------------------------------------
BIN=$T/bin
mkdir -p "$BIN" "$T/home/Downloads"
cat > "$BIN/settings" <<'EOF'
#!/bin/sh
# the window program: writes down what it was asked; a "busy" window stays until it is ended, as the real one does
printf '%s\n' "$*" >> "$FAKE_LOG/windows"
if [ "${1-}" = busy ]; then echo "$$" > "$FAKE_LOG/busy.pid"; exec sleep 30; fi
exit 0
EOF
cat > "$BIN/runner" <<'EOF'
#!/bin/sh
for word in "$@"; do printf '%s\n' "$word"; done > "$FAKE_LOG/runner"
exec "$@"
EOF
cat > "$BIN/files" <<'EOF'
#!/bin/sh
for word in "$@"; do printf '%s\n' "$word"; done > "$FAKE_LOG/files"
exit 0
EOF
# an unpacker that knows nothing: lists two files of 3 MB each and unpacks nothing (for the checks of names and room,
# which then need no real one)
cat > "$BIN/lister" <<'EOF'
#!/bin/sh
case " $* " in
  *" -tvf "*) printf -- '-rw-r--r--  0 0      0     3145728 Dec 27 19:02 a.bin\n-rw-r--r--  0 0      0     3145728 Dec 27 19:02 b/c.bin\n'; exit 0 ;;
esac
exit 1
EOF
chmod +x "$BIN/settings" "$BIN/runner" "$BIN/files" "$BIN/lister"
FAKE_LOG=$T/log
mkdir -p "$FAKE_LOG"
export FAKE_LOG

unpack() { # with a screen, the stand-ins for the windows and the file manager, and no program that starts apps
  env PERSONAL_OS_ROOT="$T" PERSONAL_OS_SETTINGS="$BIN/settings" PERSONAL_OS_RUNNER="" PERSONAL_OS_FILES="$BIN/files" \
    WAYLAND_DISPLAY=test-0 HOME="$T/home" sh "$UNPACK" "$@"
}
quiet() { # the same without a screen
  env -u WAYLAND_DISPLAY -u DISPLAY PERSONAL_OS_ROOT="$T" PERSONAL_OS_SETTINGS="$BIN/settings" PERSONAL_OS_RUNNER="" \
    PERSONAL_OS_FILES="$BIN/files" HOME="$T/home" sh "$UNPACK" "$@"
}
listed() { # with the unpacker that only lists
  env PERSONAL_OS_ROOT="$T" PERSONAL_OS_SETTINGS="$BIN/settings" PERSONAL_OS_RUNNER="" PERSONAL_OS_FILES="$BIN/files" \
    PERSONAL_OS_UNPACKER="$BIN/lister" WAYLAND_DISPLAY=test-0 HOME="$T/home" sh "$UNPACK" "$@"
}
fresh() { rm -f "$FAKE_LOG"/*; }
windows() { cat "$FAKE_LOG/windows" 2>/dev/null; }

# ---- how it is called -------------------------------------------------------------------------------------------------
out=$(unpack --help 2>&1); rc=$?
check help-exit 0 "$rc"
check_has help-says-usage "$out" '^Usage: personal-os-unpack FILE'
check_has help-says-what-it-keeps "$out" 'nothing that is there is ever written over'
out=$(unpack --kinds 2>&1); rc=$?
check kinds-exit 0 "$rc"
check kinds-list "packed folders: zip rar 7z cab tar tgz tbz2 tbz txz tzst tar.gz tar.bz2 tar.xz tar.zst" "$out"
unpack --kinds more >/dev/null 2>&1; check kinds-takes-nothing 2 "$?"
unpack >/dev/null 2>&1; check no-file-exit 2 "$?"
unpack "" >/dev/null 2>&1; check empty-name-exit 2 "$?"
unpack a.zip b.zip >/dev/null 2>&1; check two-files-exit 2 "$?"
unpack --nonsense a.zip >/dev/null 2>&1; check unknown-option-exit 2 "$?"
fresh
out=$(unpack "$T/not-there.zip" 2>&1); rc=$?
check missing-file-exit 3 "$rc"
check_has missing-file-says-so "$out" 'not-there\.zip is not there, or it cannot be read'
check_has missing-file-window "$(windows)" '^ask --title That file cannot be opened --text not-there\.zip is not there'
mkdir -p "$T/a-folder.zip"
unpack "$T/a-folder.zip" >/dev/null 2>&1; check a-folder-is-not-a-file 3 "$?"
fresh
printf 'x' > "$T/some.zip"
out=$(env PERSONAL_OS_ROOT="$T" PERSONAL_OS_SETTINGS="$BIN/settings" PERSONAL_OS_UNPACKER="$T/no-such-program" \
  WAYLAND_DISPLAY=test-0 HOME="$T/home" sh "$UNPACK" "$T/some.zip" 2>&1); rc=$?
check no-unpacker-exit 7 "$rc"
check_has no-unpacker-says-so "$out" 'the program that does it \(bsdtar\) is not on this computer'
check_has no-unpacker-window "$(windows)" '^ask --title This cannot be unpacked '

# ---- the name of the new folder (with the unpacker that only lists) -------------------------------------------------------
N=$T/names
mkdir -p "$N"
plan_of() { # NAME -> the last part of the folder that --plan names, after the kind and a bar
  : > "$N/$1"
  listed --plan "$N/$1" 2>/dev/null | tr '\n' '|' | sed "s#|$N/#|#; s#|\$##"
  rm -f "$N/$1"
}
check name-zip "zip|Tool" "$(plan_of Tool.zip)"
check name-big-letters "zip|TOOL" "$(plan_of TOOL.ZIP)"
check name-rar "rar|Setup v1.2" "$(plan_of 'Setup v1.2.rar')"
check name-7z "7z|pack" "$(plan_of pack.7z)"
check name-cab "cab|data1" "$(plan_of data1.cab)"
check name-tar "tar|a" "$(plan_of a.tar)"
check name-tar-gz "tar.gz|a.b" "$(plan_of a.b.tar.gz)"
check name-tgz "tgz|a" "$(plan_of a.tgz)"
check name-tar-bz2 "tar.bz2|a" "$(plan_of a.tar.bz2)"
check name-tbz2 "tbz2|a" "$(plan_of a.tbz2)"
check name-tar-xz "tar.xz|a" "$(plan_of a.TAR.XZ)"
check name-txz "txz|a" "$(plan_of a.txz)"
check name-tar-zst "tar.zst|a" "$(plan_of a.tar.zst)"
check name-other-script "zip|টুল প্যাক" "$(plan_of 'টুল প্যাক.zip')"
check name-dots-and-blanks-at-the-end-go "zip|x" "$(plan_of 'x. . .zip')"
check name-only-an-ending "other|unpacked" "$(plan_of .zip)"
check name-hidden-becomes-plain "zip|unpacked" "$(plan_of '.hidden.zip')"
check name-no-ending "other|setup unpacked" "$(plan_of setup)"
check name-unknown-ending "other|setup.exe unpacked" "$(plan_of setup.exe)"
check name-with-a-dash-in-front "zip|-x" "$(plan_of ./-x.zip | sed 's#|\./#|#')"
# what is there is never written over: the next free name
: > "$N/Tool.zip"; mkdir "$N/Tool"
check name-second "$N/Tool (2)" "$(listed --plan "$N/Tool.zip" 2>/dev/null | tail -n 1)"
: > "$N/Tool (2)"
check name-third-when-a-file-has-the-second "$N/Tool (3)" "$(listed --plan "$N/Tool.zip" 2>/dev/null | tail -n 1)"
ln -s /nowhere "$N/Tool (3)"
check name-a-dangling-link-counts-too "$N/Tool (4)" "$(listed --plan "$N/Tool.zip" 2>/dev/null | tail -n 1)"
check plan-unpacks-nothing "Tool Tool (2) Tool (3) Tool.zip" "$(ls "$N" | tr '\n' ' ' | sed 's/ $//')"
# a file given by a name without a folder, and through a link to its folder
ln -s "$N" "$T/way"
check plan-through-a-link-to-the-folder "$N/Tool (4)" "$(listed --plan "$T/way/Tool.zip" 2>/dev/null | tail -n 1)"
check plan-by-the-name-alone "$N/Tool (4)" "$(cd "$N" && listed --plan Tool.zip 2>/dev/null | tail -n 1)"

# ---- room ----------------------------------------------------------------------------------------------------------------
R=$T/room
mkdir -p "$R"; : > "$R/big.zip"
fresh
out=$(PERSONAL_OS_FREE_KB=70000 listed --plan "$R/big.zip" 2>&1); rc=$?
check room-too-little-exit 5 "$rc"
check_has room-too-little-says-the-numbers "$out" 'big\.zip needs about 6 MB when it is unpacked, and the disk of .* has 69 MB free'
check_has room-too-little-window "$(windows)" '^ask --title Not enough room '
out=$(PERSONAL_OS_FREE_KB=71680 listed --plan "$R/big.zip" 2>&1); rc=$?
check room-just-enough-exit 0 "$rc"
check room-just-enough-plan "$R/big" "$(printf '%s\n' "$out" | tail -n 1)"
out=$(PERSONAL_OS_FREE_KB=71679 listed --plan "$R/big.zip" 2>&1); rc=$?
check room-one-short-exit 5 "$rc"
out=$(PERSONAL_OS_FREE_KB=nonsense listed --plan "$R/big.zip" 2>&1); rc=$?
check room-unknown-goes-on 0 "$rc"

# ---- a folder that cannot be written to -----------------------------------------------------------------------------------
if [ "$(id -u)" != 0 ]; then
  RO=$T/readonly
  mkdir -p "$RO"; : > "$RO/Disc.zip"; chmod 555 "$RO"
  check readonly-goes-to-downloads "$T/home/Downloads/Disc" "$(listed --plan "$RO/Disc.zip" 2>/dev/null | tail -n 1)"
  chmod 555 "$T/home/Downloads"
  check readonly-then-the-home-folder "$T/home/Disc" "$(listed --plan "$RO/Disc.zip" 2>/dev/null | tail -n 1)"
  chmod 555 "$T/home"
  fresh
  out=$(listed --plan "$RO/Disc.zip" 2>&1); rc=$?
  check nowhere-to-put-exit 5 "$rc"
  check_has nowhere-to-put-says-so "$out" 'neither its own folder nor Downloads can be written to'
  chmod 755 "$T/home" "$T/home/Downloads" "$RO"
else
  echo "note: run as administrator, so the 4 checks of a folder that cannot be written to are left out"
fi

# ---- unpacking for real ---------------------------------------------------------------------------------------------------
if command -v bsdtar >/dev/null 2>&1 && command -v python3 >/dev/null 2>&1; then
  W=$T/work
  mkdir -p "$W"
  ( cd "$W" && python3 - <<'PY'
import base64, io, stat, tarfile, zipfile

def z(name, entries):
    with zipfile.ZipFile(name, "w") as f:
        for entry in entries:
            if isinstance(entry, tuple):
                f.writestr(entry[0], entry[1])
            else:
                f.writestr(entry, b"")

z("flat.zip", [("a.txt", "a\n"), ("b/c d.txt", "c\n")])
z("One Folder.zip", [("Tool/setup.exe", "MZ"), ("Tool/lib/helper.dll", "MZ"), ("Tool/read me.txt", "hello\n")])
z("one-file.zip", [("only.txt", "only\n")])
z("টুল প্যাক.zip", [("সেটাপ.exe", "MZ"), ("ফোল্ডার/নথি.txt", "x\n")])
z("-dash.zip", [("a.txt", "a\n")])
z("empty.zip", [])
z("up.zip", [("ok.txt", "ok\n"), ("../evil-up.txt", "up\n")])
z("abs.zip", [("ok.txt", "ok\n"), ("/evil-abs/x.txt", "abs\n")])
z("many.zip", [("f%03d.txt" % n, "x") for n in range(401)])
with zipfile.ZipFile("rights.zip", "w") as f:
    f.writestr("ok.txt", "ok\n")
    for name, mode in (("suid.sh", 0o6755), ("locked-away.txt", 0o000), ("world.txt", 0o666)):
        info = zipfile.ZipInfo(name); info.create_system = 3; info.external_attr = (stat.S_IFREG | mode) << 16
        f.writestr(info, "#!/bin/sh\n")
with tarfile.open("only-links.tar", "w") as t:
    info = tarfile.TarInfo("away"); info.type = tarfile.SYMTYPE; info.linkname = "/etc"
    t.addfile(info)
with tarfile.open("packed.tar.gz", "w:gz") as t:
    info = tarfile.TarInfo("inside/a.txt"); info.size = 2; t.addfile(info, io.BytesIO(b"a\n"))
    info = tarfile.TarInfo("inside/b.txt"); info.size = 2; t.addfile(info, io.BytesIO(b"b\n"))
# a small .rar file (the fifth form of that kind), made on 27 December 2026 with the program of the makers of that
# kind: a.txt ("hello") and sub/b c.txt ("two")
open("five.rar", "wb").write(base64.b64decode(
    "UmFyIRoHAQAzkrXlCgEFBgAFAQGAgACwWS3DIwIDC4YABIYApIMCIDA6NoAAAQVhLnR4dAoDE9JgMWuA4/UQaGVsbG8KsgP8CikC"
    "AwuEAASEAKSDAnQIF5aAAAELc3ViL2IgYy50eHQKAxPSYDFrgOP1EHR3bwqR8ql3GwIDCwABAO2DAYAAAQNzdWIKAxPSYDFrgOP1"
    "EB13VlEDBQQA"))
open("junk.zip", "w").write("this is not a packed folder\n")
PY
  )
  # the links of the harmful ones point at a file outside, which must stay as it is
  OUTSIDE=$T/outside.txt
  echo untouched > "$OUTSIDE"
  ( cd "$W" && OUTSIDE="$OUTSIDE" python3 - <<'PY'
import io, os, stat, tarfile, zipfile
outside = os.environ["OUTSIDE"]
with zipfile.ZipFile("through.zip", "w") as f:
    f.writestr("ok.txt", "ok\n")
    link = zipfile.ZipInfo("way"); link.create_system = 3; link.external_attr = (stat.S_IFLNK | 0o777) << 16
    f.writestr(link, os.path.dirname(outside))
    f.writestr("way/through.txt", "through\n")
with tarfile.open("odd.tar", "w") as t:
    def add(name, data=b"x\n", mode=0o644, kind=tarfile.REGTYPE, link=""):
        info = tarfile.TarInfo(name); info.mode = mode; info.type = kind; info.linkname = link
        if kind == tarfile.REGTYPE:
            info.size = len(data); t.addfile(info, io.BytesIO(data))
        else:
            t.addfile(info)
    add("pack/ok.txt")
    add("pack/pipe", kind=tarfile.FIFOTYPE)
    add("pack/out", kind=tarfile.SYMTYPE, link=outside)
    add("pack/up", kind=tarfile.SYMTYPE, link="../../..")
    add("pack/self", kind=tarfile.SYMTYPE, link=".")
    add("pack/in", kind=tarfile.SYMTYPE, link="ok.txt")
    add("pack/chain", kind=tarfile.SYMTYPE, link="out")
    add("pack/ro", mode=0o555, kind=tarfile.DIRTYPE)
    add("pack/ro/deep.txt")
PY
  )
  # packed folders that only bsdtar can make here: a .7z file, and a .zip file that is locked with a password
  ( cd "$W" && mkdir seven && echo seven > seven/s.txt && echo more > seven/t.txt && bsdtar -c --format 7zip -f seven.7z -C seven . 2>/dev/null
    echo secret > locked-in.txt
    bsdtar -c --format zip --options zip:encryption=zipcrypt --passphrase secret -f locked.zip locked-in.txt 2>/dev/null
    rm -rf seven locked-in.txt )
  leftovers() { ls -A "$1" | grep -c 'unpacking' ; }

  # a plain one: a new folder next to it, the file stays, the file manager shows the folder, no window
  fresh
  out=$(unpack "$W/flat.zip" 2>&1); rc=$?
  check flat-exit 0 "$rc"
  check flat-prints-the-folder "$W/flat" "$out"
  check flat-a "a" "$(cat "$W/flat/a.txt" 2>/dev/null)"
  check flat-c "c" "$(cat "$W/flat/b/c d.txt" 2>/dev/null)"
  check flat-the-file-stays yes "$([ -s "$W/flat.zip" ] && echo yes || echo no)"
  check flat-file-manager-shows-it "$W/flat" "$(cat "$FAKE_LOG/files" 2>/dev/null)"
  check flat-no-window "" "$(windows)"
  check flat-nothing-hidden-left 0 "$(leftovers "$W")"
  check flat-folder-rights "$(mkdir "$T/probe" && stat -c %a "$T/probe")" "$(stat -c %a "$W/flat")"
  # again: the first one is not touched
  echo mine > "$W/flat/mine.txt"
  fresh
  out=$(unpack "$W/flat.zip" 2>&1); rc=$?
  check again-exit 0 "$rc"
  check again-prints-the-second "$W/flat (2)" "$out"
  check again-first-kept "mine" "$(cat "$W/flat/mine.txt" 2>/dev/null)"
  check again-second-has-it "a" "$(cat "$W/flat (2)/a.txt" 2>/dev/null)"
  check again-second-is-clean no "$([ -e "$W/flat (2)/mine.txt" ] && echo yes || echo no)"
  # through the program that starts apps
  fresh
  env PERSONAL_OS_ROOT="$T" PERSONAL_OS_SETTINGS="$BIN/settings" PERSONAL_OS_RUNNER="$BIN/runner" PERSONAL_OS_FILES="$BIN/files" \
    WAYLAND_DISPLAY=test-0 HOME="$T/home" sh "$UNPACK" "$W/flat.zip" >/dev/null 2>&1
  check runner-starts-the-file-manager "$BIN/files|$W/flat (3)" "$(tr '\n' '|' < "$FAKE_LOG/runner" 2>/dev/null | sed 's/|$//')"
  # without a screen: unpacked, and nothing is started
  fresh
  out=$(quiet "$W/flat.zip" 2>&1); rc=$?
  check no-screen-exit 0 "$rc"
  check no-screen-prints-the-folder "$W/flat (4)" "$out"
  check no-screen-no-file-manager no "$([ -e "$FAKE_LOG/files" ] && echo yes || echo no)"
  fresh
  out=$(PERSONAL_OS_NO_WINDOW=1 unpack "$W/flat.zip" 2>&1); rc=$?
  check no-window-exit 0 "$rc"
  check no-window-no-file-manager no "$([ -e "$FAKE_LOG/files" ] && echo yes || echo no)"

  # exactly one folder in it: no folder in a folder, and the name is that of the file
  out=$(unpack "$W/One Folder.zip" 2>&1); rc=$?
  check one-folder-exit 0 "$rc"
  check one-folder-prints "$W/One Folder" "$out"
  check one-folder-no-folder-in-a-folder "lib read me.txt setup.exe" "$(ls "$W/One Folder" | tr '\n' ' ' | sed 's/ $//')"
  check one-folder-deep "MZ" "$(cat "$W/One Folder/lib/helper.dll" 2>/dev/null)"
  check one-folder-nothing-hidden-left 0 "$(leftovers "$W")"
  # exactly one file in it: a folder with that file
  out=$(unpack "$W/one-file.zip" 2>&1)
  check one-file "only" "$(cat "$W/one-file/only.txt" 2>/dev/null)"
  # names in another script, and a name that begins with a dash
  out=$(unpack "$W/টুল প্যাক.zip" 2>&1); rc=$?
  check other-script-exit 0 "$rc"
  check other-script-folder "$W/টুল প্যাক" "$out"
  check other-script-files "ফোল্ডার সেটাপ.exe" "$(ls "$W/টুল প্যাক" | tr '\n' ' ' | sed 's/ $//')"
  check other-script-in-a-plain-session "x" "$(cd "$W" && rm -rf "টুল প্যাক" && LC_ALL=C LANG=C unpack "টুল প্যাক.zip" >/dev/null 2>&1; cat "$W/টুল প্যাক/ফোল্ডার/নথি.txt" 2>/dev/null)"
  out=$(cd "$W" && unpack ./-dash.zip 2>&1); rc=$?
  check dash-name-exit 0 "$rc"
  check dash-name "a" "$(cat "$W/-dash/a.txt" 2>/dev/null)"

  # the other kinds
  out=$(unpack "$W/packed.tar.gz" 2>&1); rc=$?
  check tar-gz-exit 0 "$rc"
  check tar-gz-one-folder-taken "a.txt b.txt" "$(ls "$W/packed" 2>/dev/null | tr '\n' ' ' | sed 's/ $//')"
  if [ -s "$W/seven.7z" ]; then
    out=$(unpack "$W/seven.7z" 2>&1); rc=$?
    check 7z-exit 0 "$rc"
    check 7z-content "seven" "$(cat "$W/seven/s.txt" 2>/dev/null)"
  else
    echo "note: this bsdtar makes no .7z file, so the 2 checks of that kind are left out"
  fi
  out=$(unpack "$W/five.rar" 2>&1); rc=$?
  check rar-exit 0 "$rc"
  check rar-content "hello|two" "$(cat "$W/five/a.txt" 2>/dev/null)|$(cat "$W/five/sub/b c.txt" 2>/dev/null)"
  # a kind by what is in the file, not by its name
  cp "$W/flat.zip" "$W/noending"
  out=$(unpack "$W/noending" 2>&1); rc=$?
  check no-ending-exit 0 "$rc"
  check no-ending-folder "$W/noending unpacked" "$out"

  # ---- what must not be unpacked -----------------------------------------------------------------------------------------
  fresh
  out=$(unpack "$W/junk.zip" 2>&1); rc=$?
  check junk-exit 4 "$rc"
  check_has junk-says-so "$out" 'junk\.zip cannot be unpacked: it is damaged, or it is not a packed folder of a kind that is known here'
  check_has junk-window "$(windows)" '^ask --title This cannot be unpacked '
  check junk-no-folder no "$([ -e "$W/junk" ] && echo yes || echo no)"
  check junk-no-file-manager no "$([ -e "$FAKE_LOG/files" ] && echo yes || echo no)"
  out=$(unpack "$W/empty.zip" 2>&1); rc=$?
  check empty-exit 4 "$rc"
  check_has empty-says-so "$out" 'empty\.zip has nothing in it'
  # a name that leads out of the folder: nothing is kept, nothing lands outside
  fresh
  out=$(unpack "$W/up.zip" 2>&1); rc=$?
  check up-exit 4 "$rc"
  check_has up-says-so "$out" 'up\.zip could not be unpacked to the end: .*has something in it that leads out of its own folder.* Nothing of it was kept'
  check up-no-folder no "$([ -e "$W/up" ] && echo yes || echo no)"
  check up-nothing-outside no "$([ -e "$W/evil-up.txt" ] || [ -e "$T/evil-up.txt" ] && echo yes || echo no)"
  check up-nothing-hidden-left 0 "$(leftovers "$W")"
  check up-no-file-manager no "$([ -e "$FAKE_LOG/files" ] && echo yes || echo no)"
  # a name that starts at the top of the computer lands inside the folder
  out=$(unpack "$W/abs.zip" 2>&1); rc=$?
  check abs-nothing-at-the-top no "$([ -e /evil-abs ] && echo yes || echo no)"
  if [ "$rc" -eq 0 ]; then
    check abs-lands-inside "abs" "$(cat "$W/abs/evil-abs/x.txt" 2>/dev/null)"
  else
    check abs-refused-whole no "$([ -e "$W/abs" ] && echo yes || echo no)"
  fi
  # writing through a link that the packed folder brings along
  out=$(unpack "$W/through.zip" 2>&1); rc=$?
  check through-nothing-outside no "$([ -e "$T/through.txt" ] && echo yes || echo no)"
  check through-exit 4 "$rc"
  check through-no-folder no "$([ -e "$W/through" ] && echo yes || echo no)"
  # links, a pipe, a folder that cannot be written to
  out=$(unpack "$W/odd.tar" 2>&1); rc=$?
  check odd-exit 0 "$rc"
  check_has odd-says-what-was-not-kept "$out" '5 thing\(s\) of odd\.tar were not kept'
  check odd-kept "in ok.txt ro" "$(ls "$W/odd" 2>/dev/null | tr '\n' ' ' | sed 's/ $//')"
  check odd-link-inside-works "x" "$(cat "$W/odd/in" 2>/dev/null)"
  check odd-outside-untouched "untouched" "$(cat "$OUTSIDE")"
  check odd-readonly-folder-can-be-changed yes "$([ -w "$W/odd/ro" ] && echo yes || echo no)"
  check odd-deep-file "x" "$(cat "$W/odd/ro/deep.txt" 2>/dev/null)"
  out=$(unpack "$W/only-links.tar" 2>&1); rc=$?
  check only-links-exit 4 "$rc"
  check_has only-links-says-so "$out" 'had nothing in it that could be kept'
  check only-links-no-folder no "$([ -e "$W/only-links" ] && echo yes || echo no)"
  check only-links-nothing-hidden-left 0 "$(leftovers "$W")"
  # rights: nothing runs as somebody else, the person can read everything, nobody else can change it
  out=$(unpack "$W/rights.zip" 2>&1); rc=$?
  check rights-exit 0 "$rc"
  check rights-no-setuid "" "$(find "$W/rights" -perm /7000 2>/dev/null)"
  check rights-readable yes "$([ -r "$W/rights/locked-away.txt" ] && echo yes || echo no)"
  check rights-not-for-all-to-change "" "$(find "$W/rights" -perm /022 2>/dev/null)"
  # locked with a password: said, nothing kept, and nobody is asked on the terminal
  if [ -s "$W/locked.zip" ]; then
    fresh
    out=$(unpack "$W/locked.zip" 2>&1); rc=$?
    check locked-exit 4 "$rc"
    check_has locked-says-so "$out" 'locked\.zip is locked with a password\. A packed folder that is locked cannot be opened here yet'
    check_has locked-window "$(windows)" '^ask --title This is locked with a password '
    check locked-no-folder no "$([ -e "$W/locked" ] && echo yes || echo no)"
    check locked-nothing-hidden-left 0 "$(leftovers "$W")"
    # with a terminal to ask on (the program is started from a Terminal window): it must not ask there either
    rm -rf "$W/locked"
    cat > "$T/on-a-terminal.py" <<'EOF'
import os, pty, select, signal, sys, time
pid, fd = pty.fork()
if pid == 0:
    os.execvp("sh", ["sh", sys.argv[1], sys.argv[2]])
said = b""
status = None
end = time.time() + 20
while time.time() < end:
    ready, _, _ = select.select([fd], [], [], 0.2)
    if ready:
        try:
            piece = os.read(fd, 4096)
        except OSError:
            piece = b""
        said += piece
    done, code = os.waitpid(pid, os.WNOHANG)
    if done:
        status = os.waitstatus_to_exitcode(code)
        break
if status is None:
    os.kill(pid, signal.SIGKILL)
    os.waitpid(pid, 0)
print("%s %s" % ("waited" if status is None else status, "asked" if b"passphrase" in said.lower() else "quiet"))
EOF
    asked=$(PERSONAL_OS_ROOT="$T" PERSONAL_OS_SETTINGS="$BIN/settings" PERSONAL_OS_RUNNER="" PERSONAL_OS_FILES="$BIN/files" \
      WAYLAND_DISPLAY=test-0 HOME="$T/home" python3 "$T/on-a-terminal.py" "$UNPACK" "$W/locked.zip" 2>&1)
    check locked-asks-nothing-on-a-terminal "4 quiet" "$asked"
  else
    echo "note: this bsdtar makes no locked .zip file, so the 6 checks of a password are left out"
  fi

  # ---- a big one gets a window while it is unpacked, and the window goes -----------------------------------------------------
  fresh
  out=$(unpack "$W/many.zip" 2>&1); rc=$?
  check many-exit 0 "$rc"
  check many-all-there 401 "$(ls "$W/many" | wc -l | tr -d ' ')"
  check_has many-window "$(windows)" '^busy --title Unpacking --text many\.zip is being unpacked into the folder many '
  sleep 1
  check many-window-was-there yes "$([ -s "$FAKE_LOG/busy.pid" ] && echo yes || echo no)"
  check many-window-is-gone gone "$(kill -0 "$(cat "$FAKE_LOG/busy.pid" 2>/dev/null)" 2>/dev/null && echo there || echo gone)"

  # ---- the settings of the test are not read on the real computer ---------------------------------------------------------
  out=$(env PERSONAL_OS_UNPACKER="$T/no-such-program" PERSONAL_OS_NO_WINDOW=1 HOME="$T/home" sh "$UNPACK" --plan "$W/flat.zip" 2>&1); rc=$?
  check environment-not-read-without-the-root 0 "$rc"
else
  echo "note: bsdtar (libarchive-tools) or python3 is not installed, so the checks that unpack for real are left out"
fi

# ---- the entry and the file kinds -------------------------------------------------------------------------------------------
check entry-starts-it "Exec=personal-os-unpack %f" "$(grep '^Exec=' "$ENTRY")"
check entry-out-of-the-menu "NoDisplay=true" "$(grep '^NoDisplay=' "$ENTRY")"
check entry-no-terminal "Terminal=false" "$(grep '^Terminal=' "$ENTRY")"
check entry-is-an-application "Type=Application" "$(grep '^Type=' "$ENTRY")"
TYPES=$(sed -n 's/^MimeType=//p' "$ENTRY" | tr ';' '\n' | sed '/^$/d' | sort)
DEFAULTS=$(sed -n 's/=personal-os-unpack\.desktop$//p' "$MIME" | sort)
check entry-has-ten-kinds 10 "$(printf '%s\n' "$TYPES" | wc -l | tr -d ' ')"
check defaults-are-the-types-of-the-entry "$TYPES" "$DEFAULTS"
for type in application/zip application/vnd.rar application/x-7z-compressed application/vnd.ms-cab-compressed application/x-tar \
            application/x-compressed-tar application/x-xz-compressed-tar; do
  check "default-for-$type" "$type=personal-os-unpack.desktop" "$(grep -F "$type=" "$MIME")"
done
check entry-takes-no-program "" "$(printf '%s\n' "$TYPES" | grep -E 'executable|msdownload|x-msi|x-bat|shellscript|x-sh$|debian|android|java|iso|html|^text/' | head -n 3)"
check defaults-all-under-the-one-heading 1 "$(grep -c '^\[' "$MIME")"
check programs-still-go-to-open-app "application/x-msdownload=personal-os-open.desktop" "$(grep -F 'application/x-msdownload=' "$MIME")"
check pictures-still-go-to-the-viewer "image/png=personal-os-view.desktop" "$(grep -F 'image/png=' "$MIME")"

# ---- the code itself ------------------------------------------------------------------------------------------------------
check script-syntax 0 "$(sh -n "$UNPACK" >/dev/null 2>&1; echo $?)"
check script-can-run yes "$([ -x "$UNPACK" ] && echo yes || echo no)"
check script-plain-letters "" "$(LC_ALL=C grep -n '[^ -~]' "$UNPACK" | head -n 3)"
check never-with-the-way-out-option "" "$(grep -n -E '"\$UNPACKER" [^|]*-(P|-absolute-paths|-insecure)' "$UNPACK")"
check unpacks-without-the-owner 1 "$(grep -c '"\$UNPACKER" -x --no-same-owner -f "\$ABS"' "$UNPACK")"
check asks-on-no-terminal 2 "$(grep -c 'quiet env LC_ALL=C.UTF-8 "\$UNPACKER"' "$UNPACK")"
check starts-nothing-from-the-folder "" "$(grep -n -E 'open-app|wine|eval ' "$UNPACK" | grep -v '^[0-9]*:#')"
check takes-nothing-from-the-network "" "$(grep -n -E 'curl|wget|https?://' "$UNPACK")"
if command -v shellcheck >/dev/null 2>&1; then
  check shellcheck-unpack "" "$(shellcheck -s sh "$UNPACK" 2>&1 | grep -E '\((error|warning)\)' | head -n 5)"
  check shellcheck-tests "" "$(shellcheck -s sh "$0" 2>&1 | grep -E '\((error|warning)\)' | head -n 5)"
fi
NAMES_ROOT=$T/names-root
mkdir -p "$NAMES_ROOT/usr/local/bin" "$NAMES_ROOT/usr/share/applications" "$NAMES_ROOT/etc/xdg"
cp "$UNPACK" "$NAMES_ROOT/usr/local/bin/"
cp "$ENTRY" "$NAMES_ROOT/usr/share/applications/"
cp "$MIME" "$NAMES_ROOT/etc/xdg/"
check names-in-the-new-files "0" "$(sh "$REPO/security/check-names.sh" --root "$NAMES_ROOT" >/dev/null 2>&1; echo $?)"

echo "unpack tests: $PASS passed, $FAIL failed"
[ "$FAIL" -eq 0 ]
