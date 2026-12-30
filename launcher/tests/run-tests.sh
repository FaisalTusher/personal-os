#!/bin/sh
# Tests for open-app and the wrappers. Needs only POSIX sh and standard tools.
# shellcheck disable=SC2016  # single-quoted text below is program code on purpose
set -u

HERE=$(cd "$(dirname "$0")" && pwd)
OA=$HERE/../bin/open-app
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT

# A made-up home folder, and a user id that is not root (the tests may run as root).
HOME=$T/home
export HOME
mkdir -p "$HOME"
unset XDG_DATA_HOME
PERSONAL_OS_TEST_UID=1000
export PERSONAL_OS_TEST_UID
# what a run says is kept in a file only where a test asks for it (the default would depend on how this suite is started)
PERSONAL_OS_RUNLOG=0
export PERSONAL_OS_RUNLOG
# starting a program next to one that runs depends on helpers that may or may not be installed where this is run: it is off
# here, and the tests of it switch it on for themselves
PERSONAL_OS_JOIN=0
export PERSONAL_OS_JOIN
# the fonts that are put on a drive after it is made run a program of the sandbox more: off here, the tests of it switch it on
PERSONAL_OS_FONTS=0
export PERSONAL_OS_FONTS
# a program that comes while the sandbox of the last one is on its way out waits for the end of it (up to ten seconds): off here, so
# that a drive that is held on purpose is turned away from at once, and the tests of the waiting switch it on
PERSONAL_OS_SETTLE=0
export PERSONAL_OS_SETTLE
# a PC program is given its folder (or its parts) to read and starts in it: off here, so that the checks below keep the one file
# that they name, and the checks of the folder (near the end) switch it on for themselves
PERSONAL_OS_PROGRAM_FOLDER=0
export PERSONAL_OS_PROGRAM_FOLDER
# the tests read the programs of this tree: no compiled copy may be made next to them (a folder of such copies in launcher/bin would
# stop the image build, which copies everything in that folder)
PYTHONDONTWRITEBYTECODE=1
export PYTHONDONTWRITEBYTECODE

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

pad() { dd if=/dev/zero bs=1 count="$1" 2>/dev/null; }

kind() { "$OA" --detect "$1"; }

# ---- sample files ----------------------------------------------------------
{ printf 'MZ'; pad 58; printf '\100\000\000\000'; printf 'PE\000\000'; pad 20; } > "$T/app.exe"
{ printf 'MZ'; pad 100; } > "$T/fake.exe"
{ printf '\320\317\021\340\241\261\032\341'; pad 32; } > "$T/setup.msi"
cp "$T/setup.msi" "$T/letter.doc"
{ printf '\177ELF\002\001\001\000'; pad 16; } > "$T/prog"
{ printf '\177ELF\002\001\001\000AI\002'; pad 16; } > "$T/tool.AppImage"
{ printf '\317\372\355\376'; pad 16; } > "$T/macprog"
{ printf '\312\376\272\276\000\000\000\002'; pad 16; } > "$T/fatprog"
{ printf '\312\376\272\276\000\000\000\064'; pad 16; } > "$T/Thing.class"
{ printf 'PK\003\004'; pad 8; printf 'AndroidManifest.xml'; pad 8; } > "$T/game.apk"
{ printf 'PK\003\004'; pad 8; printf 'AndroidManifest.xml'; pad 8; } > "$T/noext"
{ printf 'PK\003\004'; pad 8; printf 'hello.txt'; pad 8; } > "$T/plain.zip"
{ printf '!<arch>\ndebian-binary   '; pad 8; } > "$T/pkg.deb"
{ printf 'xar!'; pad 16; } > "$T/inst.pkg"
{ pad 16; printf 'koly'; } > "$T/disk.dmg"
printf '@echo off\r\ndir\r\n' > "$T/run.BAT"
printf '#!/bin/sh\necho hi\n' > "$T/script.sh"
printf 'hello\n' > "$T/notes.txt"
printf '[Flatpak Ref]\n' > "$T/thing.flatpakref"
# the shortcut of an installed PC program: its 76-byte header (the size 76 and the number of the shortcut class)
{ printf 'L\000\000\000\001\024\002\000\000\000\000\000\300\000\000\000\000\000\000F'; pad 56; } > "$T/prog.lnk"
cp "$T/prog.lnk" "$T/Prog2.LNK"
cp "$T/prog.lnk" "$T/prog.dat"
{ printf 'L\000\000\000\001\024\002\000\000\000\000\000\300\000\000\000\000\000\000G'; pad 56; } > "$T/bad.lnk"

mkdir -p "$T/Cool.app/Contents/MacOS" "$T/Odd.app/Contents/MacOS" "$T/Two.app/Contents/MacOS"
printf '<plist><dict><key>CFBundleExecutable</key>\n<string>coolbin</string></dict></plist>' > "$T/Cool.app/Contents/Info.plist"
pad 4 > "$T/Cool.app/Contents/MacOS/coolbin"
pad 4 > "$T/Cool.app/Contents/MacOS/helper"
pad 4 > "$T/Odd.app/Contents/MacOS/only"
pad 4 > "$T/Two.app/Contents/MacOS/a"
pad 4 > "$T/Two.app/Contents/MacOS/b"
mkdir -p "$T/folder"

# ---- detection -------------------------------------------------------------
check detect-pe          exe        "$(kind "$T/app.exe")"
check detect-fake-exe    unknown        "$(kind "$T/fake.exe")"
check detect-msi         msi        "$(kind "$T/setup.msi")"
check detect-ole-not-msi unknown        "$(kind "$T/letter.doc")"
check detect-elf         native-elf      "$(kind "$T/prog")"
check detect-appimage    native-appimage "$(kind "$T/tool.AppImage")"
check detect-macho       macho      "$(kind "$T/macprog")"
check detect-fat-macho   macho      "$(kind "$T/fatprog")"
check detect-java-class  unknown        "$(kind "$T/Thing.class")"
check detect-apk         apk    "$(kind "$T/game.apk")"
check detect-apk-noext   apk    "$(kind "$T/noext")"
check detect-zip         unknown        "$(kind "$T/plain.zip")"
check detect-deb         native-deb      "$(kind "$T/pkg.deb")"
check detect-pkg         pkg        "$(kind "$T/inst.pkg")"
check detect-dmg         dmg        "$(kind "$T/disk.dmg")"
check detect-bat         bat     "$(kind "$T/run.BAT")"
check detect-shell       native-script   "$(kind "$T/script.sh")"
check detect-flatpak     native-flatpak  "$(kind "$T/thing.flatpakref")"
check detect-lnk         lnk     "$(kind "$T/prog.lnk")"
check detect-lnk-capital-name lnk "$(kind "$T/Prog2.LNK")"
check detect-lnk-bytes-without-the-name unknown "$(kind "$T/prog.dat")"
check detect-lnk-wrong-class-number unknown "$(kind "$T/bad.lnk")"
check detect-lnk-is-not-a-program-file unknown "$(kind "$T/fake.exe")"
check detect-text        unknown        "$(kind "$T/notes.txt")"
check detect-app         appdir        "$(kind "$T/Cool.app")"
check detect-folder      unknown        "$(kind "$T/folder")"

# ---- fake layers on PATH ---------------------------------------------------
# The fake sandbox records its arguments and then runs what follows "--", so the
# whole chain open-app -> sandbox -> layer can be followed.
FAKE=$T/fake
mkdir -p "$FAKE"
for c in wine darling waydroid pkexec flatpak; do
  printf '#!/bin/sh\nprintf "%%s\\n" "$*" > "%s/%s.log"\n' "$T" "$c" > "$FAKE/$c"
  chmod +x "$FAKE/$c"
done
mkfake_sandbox() { # DIR
  {
    printf '#!/bin/sh\nprintf "%%s\\n" "$*" > "%s/sandbox.log"\n' "$T"
    # like the real one: the .exe drive is made, and named to the program
    printf 'if [ "$1" = --wineprefix ]; then mkdir -p "$2"; WINEPREFIX=$2; export WINEPREFIX; fi\n'
    printf 'while [ "$#" -gt 0 ] && [ "$1" != -- ]; do shift; done\nshift\nexec "$@"\n'
  } > "$1/personal-os-sandbox"
  # Wine's first-time set-up: fills the drive, and writes down how it was asked to
  {
    printf '#!/bin/sh\nprintf "%%s|%%s|%%s\\n" "$*" "${WINEDLLOVERRIDES:-}" "${WINEDEBUG:-}" >> "%s/wineboot.log"\n' "$T"
    printf '[ -e "%s/wineboot-fails" ] && exit 1\n[ -e "%s/wineboot-slow" ] && exec sleep 30\n: > "$WINEPREFIX/system.reg"\n: > "$WINEPREFIX/.update-timestamp"\n' "$T" "$T"
  } > "$1/wineboot"
  chmod +x "$1/personal-os-sandbox" "$1/wineboot"
}
mkfake_sandbox "$FAKE"
WITH="$FAKE:/usr/bin:/bin"
WITHOUT="/usr/bin:/bin"

# only Wine, no sandbox
FAKE_NOSB=$T/fake-nosandbox
mkdir -p "$FAKE_NOSB"
cp "$FAKE/wine" "$FAKE_NOSB/wine"
WITH_NOSB="$FAKE_NOSB:/usr/bin:/bin"

dry() { PATH=$WITH "$OA" --dry-run "$@" 2>&1; }

# ---- commands --------------------------------------------------------------
SB="personal-os-sandbox --wineprefix '$HOME/.local/share/personal-os/wine/default'"
check cmd-exe     "$SB --ro '$T/app.exe' -- wine '$T/app.exe'"              "$(dry "$T/app.exe")"
check cmd-msi     "$SB --ro '$T/setup.msi' -- wine msiexec /i '$T/setup.msi'" "$(dry "$T/setup.msi")"
check cmd-bat     "$SB --ro '$T/run.BAT' -- wine cmd /c '$T/run.BAT'"       "$(dry "$T/run.BAT")"
check cmd-msi-with-words "$SB --ro '$T/setup.msi' -- wine msiexec /i '$T/setup.msi' '/qn' 'INSTALLDIR=C:\\Tools'" "$(dry "$T/setup.msi" /qn 'INSTALLDIR=C:\Tools')"
check cmd-bat-with-words "$SB --ro '$T/run.BAT' -- wine cmd /c '$T/run.BAT' 'one' 'two words'" "$(dry "$T/run.BAT" one 'two words')"
check cmd-lnk     "$SB --ro '$T/prog.lnk' -- wine start /wait /unix '$T/prog.lnk'" "$(dry "$T/prog.lnk")"
check cmd-macho   "darling '$T/macprog'"                      "$(dry "$T/macprog")"
check cmd-app     "darling '$T/Cool.app/Contents/MacOS/coolbin'" "$(dry "$T/Cool.app")"
check cmd-app-one "darling '$T/Odd.app/Contents/MacOS/only'"  "$(dry "$T/Odd.app")"
check cmd-apk     "waydroid app install '$T/game.apk'"        "$(dry "$T/game.apk" | tail -n 1)"
check cmd-deb     "pkexec apt-get install -y '$T/pkg.deb'"    "$(dry "$T/pkg.deb" | tail -n 1)"
case $(dry "$T/pkg.deb") in
  *"gives its author full control of this computer"*) check cmd-deb-warns yes yes ;;
  *) check cmd-deb-warns yes no ;;
esac
# a double-click in the file manager must never start a system package installation
check desktop-entry-not-for-packages 0 "$(grep -c 'debian' "$HERE/../data/personal-os-open.desktop")"
check desktop-entry-still-for-windows 1 "$(grep -c 'application/x-msdownload' "$HERE/../data/personal-os-open.desktop")"
check cmd-flatpak "flatpak install -y '$T/thing.flatpakref'"  "$(dry "$T/thing.flatpakref")"

chmod +x "$T/prog" "$T/script.sh"
check cmd-elf     "'$T/prog'"                                 "$(dry "$T/prog")"
check cmd-script  "'$T/script.sh'"                            "$(dry "$T/script.sh")"

# path with a quote and spaces
cp "$T/app.exe" "$T/it's here.exe"
Q="'$T/it'\\''s here.exe'"
check cmd-quote "$SB --ro $Q -- wine $Q" "$(dry "$T/it's here.exe")"

# relative path is made absolute
check cmd-relative "$SB --ro '$T/app.exe' -- wine '$T/app.exe'" \
  "$(cd "$T" && PATH=$WITH "$OA" --dry-run app.exe 2>&1)"

# ---- sandbox options -------------------------------------------------------
mkdir -p "$T/docs" "$T/docs2"
check share-one "$SB --share '$T/docs' --ro '$T/app.exe' -- wine '$T/app.exe'" \
  "$(dry --share "$T/docs" "$T/app.exe")"
check share-two "$SB --share '$T/docs' --share '$T/docs2' --ro '$T/app.exe' -- wine '$T/app.exe'" \
  "$(dry --share "$T/docs" --share "$T/docs2" "$T/app.exe")"
check no-sandbox-cmd "wine '$T/app.exe'" \
  "$(PATH=$WITH "$OA" --dry-run --no-sandbox "$T/app.exe" 2>/dev/null)"
case $(PATH=$WITH "$OA" --dry-run --no-sandbox "$T/app.exe" 2>&1 >/dev/null) in
  *"without the sandbox"*) check no-sandbox-warns ok ok ;;
  *) check no-sandbox-warns "a warning" "none" ;;
esac
# the sandbox only applies to .exe programs
check share-ignored-linux "'$T/prog'" "$(dry --share "$T/docs" "$T/prog")"

# ---- exit codes ------------------------------------------------------------
code() { "$@" >/dev/null 2>&1; echo $?; }

check exit-no-file     2 "$(code env PATH="$WITH" "$OA" "$T/missing.exe")"
check exit-no-args     2 "$(code env PATH="$WITH" "$OA")"
check exit-bad-option  2 "$(code env PATH="$WITH" "$OA" --nope "$T/app.exe")"
check exit-bad-share   2 "$(code env PATH="$WITH" "$OA" --share "$T/not-here" "$T/app.exe")"
check exit-share-noarg 2 "$(code env PATH="$WITH" "$OA" --share)"
check exit-dmg         4 "$(code env PATH="$WITH" "$OA" "$T/disk.dmg")"
check exit-unknown     4 "$(code env PATH="$WITH" "$OA" "$T/notes.txt")"
check exit-two-exes    4 "$(code env PATH="$WITH" "$OA" "$T/Two.app")"
# The program name inside a .app program comes from the app itself; it must not be
# able to point outside the app's own program folder.
mkdir -p "$T/Sly.app/Contents/MacOS"
printf '<plist><dict><key>CFBundleExecutable</key><string>../outside</string></dict></plist>' > "$T/Sly.app/Contents/Info.plist"
pad 4 > "$T/Sly.app/Contents/outside"
pad 4 > "$T/Sly.app/Contents/MacOS/a"
pad 4 > "$T/Sly.app/Contents/MacOS/b"
check exit-app-name-with-path 4 "$(code env PATH="$WITH" "$OA" "$T/Sly.app")"
rm -f "$T/Sly.app/Contents/MacOS/b"
check cmd-app-name-with-path-falls-back "darling '$T/Sly.app/Contents/MacOS/a'" "$(dry "$T/Sly.app")"
chmod -x "$T/prog"
check exit-not-exec    4 "$(code env PATH="$WITH" "$OA" "$T/prog")"
chmod +x "$T/prog"

if ! PATH=$WITHOUT command -v wine >/dev/null 2>&1; then
  check exit-no-wine     3 "$(code env PATH="$WITHOUT" "$OA" "$T/app.exe")"
  check exit-no-darling  3 "$(code env PATH="$WITHOUT" "$OA" "$T/macprog")"
  check exit-no-waydroid 3 "$(code env PATH="$WITHOUT" "$OA" "$T/game.apk")"
  msg=$(PATH=$WITHOUT "$OA" "$T/app.exe" 2>&1)
  case $msg in
    *".exe layer is not installed"*) check msg-no-wine ok ok ;;
    *) check msg-no-wine "mentions the .exe layer" "$msg" ;;
  esac
fi

# Wine present, sandbox missing: refuse, unless told otherwise
check exit-no-sandbox   3 "$(code env PATH="$WITH_NOSB" "$OA" "$T/app.exe")"
msg=$(PATH=$WITH_NOSB "$OA" "$T/app.exe" 2>&1)
case $msg in
  *"sandbox"*"not installed"*) check msg-no-sandbox ok ok ;;
  *) check msg-no-sandbox "mentions the sandbox" "$msg" ;;
esac
check no-sandbox-flag-works "wine '$T/app.exe'" \
  "$(PATH=$WITH_NOSB "$OA" --dry-run --no-sandbox "$T/app.exe" 2>/dev/null)"

# ---- refusing to run as root -----------------------------------------------
printf 'MemTotal:    4000000 kB\nMemAvailable: 3000000 kB\n' > "$T/ok-meminfo"
check exit-root-exe   6 "$(code env PATH="$WITH" PERSONAL_OS_MEMINFO="$T/ok-meminfo" PERSONAL_OS_TEST_UID=0 "$OA" "$T/app.exe")"
check exit-root-elf   6 "$(code env PATH="$WITH" PERSONAL_OS_TEST_UID=0 "$OA" "$T/prog")"
check root-dry-run-ok 0 "$(code env PATH="$WITH" PERSONAL_OS_MEMINFO="$T/ok-meminfo" PERSONAL_OS_TEST_UID=0 "$OA" --dry-run "$T/app.exe")"
check root-detect-ok  0 "$(code env PERSONAL_OS_TEST_UID=0 "$OA" --detect "$T/app.exe")"
rm -f "$T/wine.log"
PATH=$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo PERSONAL_OS_TEST_UID=0 "$OA" "$T/app.exe" >/dev/null 2>&1
check root-nothing-started "no" "$([ -e "$T/wine.log" ] && echo yes || echo no)"

# ---- memory check ----------------------------------------------------------
printf 'MemTotal:    4000000 kB\nMemAvailable:  102400 kB\n' > "$T/low-meminfo"

out=$(PATH=$WITH PERSONAL_OS_MEMINFO=$T/low-meminfo "$OA" --dry-run "$T/app.exe" 2>&1)
case $out in
  *"low memory"*) check mem-low-warns ok ok ;;
  *) check mem-low-warns "a low memory warning" "$out" ;;
esac
check mem-low-exit 5 "$(code env PATH="$WITH" PERSONAL_OS_MEMINFO="$T/low-meminfo" "$OA" "$T/app.exe")"
check mem-force-ok "$SB --ro '$T/app.exe' -- wine '$T/app.exe'" \
  "$(PATH=$WITH PERSONAL_OS_MEMINFO=$T/low-meminfo "$OA" --dry-run --force "$T/app.exe" 2>&1)"
check mem-enough   "$SB --ro '$T/app.exe' -- wine '$T/app.exe'" \
  "$(PATH=$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" --dry-run "$T/app.exe" 2>&1)"
check mem-android-low 5 \
  "$(code env PATH="$WITH" PERSONAL_OS_MEMINFO="$T/low-meminfo" "$OA" "$T/game.apk")"

# ---- real run hands the right arguments to the layer -----------------------
PATH=$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe"
check run-wine "$T/app.exe" "$(cat "$T/wine.log" 2>/dev/null)"
check run-sandbox-args \
  "--wineprefix $HOME/.local/share/personal-os/wine/default --ro $T/app.exe -- wine $T/app.exe" \
  "$(cat "$T/sandbox.log" 2>/dev/null)"
PATH=$WITH "$OA" "$T/macprog"
check run-darling "$T/macprog" "$(cat "$T/darling.log" 2>/dev/null)"

# ---- the .exe drive is set up once, quietly ------------------------------
DRIVE=$HOME/.local/share/personal-os/wine/default
# the run above was the first: Wine's set-up ran before the program, with its
# download offers switched off for that step
check drive-set-up-first "--init|mscoree=d;mshtml=d|-all" "$(cat "$T/wineboot.log" 2>/dev/null)"
check drive-is-there yes "$([ -f "$DRIVE/system.reg" ] && echo yes || echo no)"
PATH=$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe"
check drive-set-up-only-once 1 "$(wc -l < "$T/wineboot.log" | tr -d ' ')"
# asked for by itself (Settings does, right after PC programs are turned on)
rm -rf "$DRIVE" "$T/wineboot.log"
out=$(PATH=$WITH "$OA" --prepare-exe 2>&1)
check prepare-exit 0 "$?"
check prepare-ran "--init|mscoree=d;mshtml=d|-all" "$(cat "$T/wineboot.log" 2>/dev/null)"
case $out in *"Your .exe drive is ready."*) check prepare-says ok ok ;; *) check prepare-says "ready" "$out" ;; esac
out=$(PATH=$WITH "$OA" --prepare-exe 2>&1)
check prepare-again "0 1" "$? $(wc -l < "$T/wineboot.log" | tr -d ' ')"
check prepare-as-root 6 "$(code env PATH="$WITH" PERSONAL_OS_TEST_UID=0 "$OA" --prepare-exe)"
check prepare-no-sandbox 3 "$(code env PATH="$WITH_NOSB" "$OA" --prepare-exe)"
if ! PATH=$WITHOUT command -v wine >/dev/null 2>&1; then
  check prepare-no-wine 3 "$(code env PATH="$WITHOUT" "$OA" --prepare-exe)"
fi
# the set-up fails: the program is not started on half a drive
rm -rf "$DRIVE" "$T/wine.log"; : > "$T/wineboot-fails"
check drive-set-up-fails 5 "$(code env PATH="$WITH" PERSONAL_OS_MEMINFO="$T/ok-meminfo" "$OA" "$T/app.exe")"
check drive-set-up-fails-no-run no "$([ -e "$T/wine.log" ] && echo yes || echo no)"
check prepare-fails 5 "$(code env PATH="$WITH" "$OA" --prepare-exe)"
case $(PATH=$WITH "$OA" --prepare-exe 2>&1 >/dev/null | tail -n 1) in
  *"the .exe drive could not be set up (wineboot ended with status 1).") check prepare-fails-says ok ok ;;
  *) check prepare-fails-says "the failure in words" "$(PATH=$WITH "$OA" --prepare-exe 2>&1 >/dev/null | tail -n 1)" ;;
esac
rm -f "$T/wineboot-fails"

# ---- a drive that was not set up to the end is finished; one that is complete is left alone ----------------------------------
# Wine's set-up writes the registry files early and the file ".update-timestamp" as the very last thing. A set-up that was cut short
# (the computer hung and was switched off, the disk was full) leaves a drive that looks as if it was there, and every program that
# is started in it stops at once. The drive is made complete with Wine's own set-up, once; DRIVE.ready (next to the drive) says that
# it was seen to end well, so that this is not looked at again.
drive_gone() { rm -rf "$DRIVE" "$DRIVE.ready" "$DRIVE.fonts-1" "$T/wineboot.log" "$T/wine.log"; }
drive_half() { drive_gone; mkdir -p "$DRIVE/drive_c"; : > "$DRIVE/system.reg"; }
drive_whole() { drive_half; : > "$DRIVE/.update-timestamp"; }
exists() { [ -e "$1" ] && echo yes || echo no; }
calls() { if [ -f "$1" ]; then wc -l < "$1" | tr -d ' '; else echo 0; fi; }

drive_whole
out=$(PATH=$WITH "$OA" --prepare-exe 2>&1); rc=$?
check drive-whole-is-left-alone "0 no yes" "$rc $(exists "$T/wineboot.log") $(exists "$DRIVE.ready")"
case $out in *"Your .exe drive is ready."*) check drive-whole-says-ready ok ok ;; *) check drive-whole-says-ready "ready" "$out" ;; esac
# an older drive (made before this check existed) that has the marker of the set-up: nothing to do either, the same with the program
drive_whole
PATH=$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe"
check drive-whole-runs-the-program "0 $T/app.exe" "$(calls "$T/wineboot.log") $(cat "$T/wine.log")"

drive_half
out=$(PATH=$WITH "$OA" --prepare-exe 2>&1); rc=$?
check drive-cut-short-is-finished "0 1 yes" "$rc $(calls "$T/wineboot.log") $(exists "$DRIVE.ready")"
case $out in *"was not set up to the end; finishing it"*"Your .exe drive is ready."*) check drive-cut-short-says ok ok ;; *) check drive-cut-short-says "that it is finished" "$out" ;; esac
check drive-cut-short-set-up-as-first "--init|mscoree=d;mshtml=d|-all" "$(cat "$T/wineboot.log")"
PATH=$WITH "$OA" --prepare-exe >/dev/null 2>&1
check drive-cut-short-finished-only-once 1 "$(calls "$T/wineboot.log")"
drive_half
PATH=$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe"
check drive-cut-short-then-the-program "0 1 $T/app.exe" "$? $(calls "$T/wineboot.log") $(cat "$T/wine.log")"

# finishing fails: the drive is no reason to refuse (it is tried as it is), and the way out is said in words
drive_half; : > "$T/wineboot-fails"
out=$(PATH=$WITH "$OA" --prepare-exe 2>&1); rc=$?
rm -f "$T/wineboot-fails"
check drive-cut-short-fails-is-no-refusal 0 "$rc"
case $out in *"could not be finished (wineboot ended with status 1)."*"It is tried as it is."*"Reset .exe drive"*) check drive-cut-short-fails-says ok ok ;; *) check drive-cut-short-fails-says "the way out" "$out" ;; esac
case $out in *"Your .exe drive is ready."*) check drive-cut-short-fails-does-not-say-ready "not ready" "$out" ;; *"could not be finished (see above)"*) check drive-cut-short-fails-does-not-say-ready ok ok ;; *) check drive-cut-short-fails-does-not-say-ready "a note" "$out" ;; esac
check drive-cut-short-fails-is-not-marked no "$(exists "$DRIVE.ready")"
drive_half; : > "$T/wineboot-fails"
PATH=$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" >/dev/null 2>&1
check drive-cut-short-fails-the-program-is-tried "0 $T/app.exe" "$? $(cat "$T/wine.log" 2>/dev/null)"
rm -f "$T/wineboot-fails"

# a set-up that does not end is stopped after the time that was given, and it is said why (nothing waits for ever)
drive_gone; : > "$T/wineboot-slow"
t0=$(date +%s)
out=$(PERSONAL_OS_PREPARE_SECONDS=1 PATH=$WITH "$OA" --prepare-exe 2>&1); rc=$?
t1=$(date +%s)
rm -f "$T/wineboot-slow"
check prepare-too-slow-exit 5 "$rc"
check prepare-too-slow-was-stopped-in-time yes "$([ $((t1 - t0)) -le 10 ] && echo yes || echo "no ($((t1 - t0)) s)")"
case $out in *"could not be set up (it was not done after 1 second(s), so it was stopped). A slow or a full disk is the usual reason (Settings, Apps and memory)."*) check prepare-too-slow-says ok ok ;; *) check prepare-too-slow-says "the time and the usual reason" "$out" ;; esac
drive_half; : > "$T/wineboot-slow"
out=$(PERSONAL_OS_HEAL_SECONDS=1 PATH=$WITH "$OA" --prepare-exe 2>&1); rc=$?
rm -f "$T/wineboot-slow"
check heal-too-slow-is-no-refusal 0 "$rc"
case $out in *"could not be finished (it was not done after 1 second(s), so it was stopped)."*"It is tried as it is."*) check heal-too-slow-says ok ok ;; *) check heal-too-slow-says "the time" "$out" ;; esac

# ---- the fonts that are not here are put on Liberation Sans, once for each drive, with the engine's own "reg add" ---------------------
FONTS=$T/fake-fonts
mkdir -p "$FONTS"
cp "$FAKE/personal-os-sandbox" "$FAKE/wineboot" "$FONTS/"
printf '#!/bin/sh\nprintf "%%s\\n" "$*" >> "%s/regcalls.log"\n' "$T" > "$FONTS/wine"
chmod +x "$FONTS/wine"
drive_gone; rm -f "$T/regcalls.log"
out=$(PERSONAL_OS_FONTS=1 PATH="$FONTS:/usr/bin:/bin" "$OA" --prepare-exe 2>&1); rc=$?
check fonts-after-the-set-up-exit 0 "$rc"
check fonts-five-names "5" "$(calls "$T/regcalls.log")"
check fonts-all-on-liberation-sans "5" "$(grep -c '^reg add HKCU.Software.Wine.Fonts.Replacements /v .* /t REG_SZ /d Liberation Sans /f$' "$T/regcalls.log")"
check fonts-the-names "Microsoft YaHei|Microsoft YaHei UI|Segoe UI|Segoe UI Light|Segoe UI Semibold" "$(sed -n 's/^reg add [^ ]* \/v \(.*\) \/t REG_SZ.*/\1/p' "$T/regcalls.log" | sort | tr '\n' '|' | sed 's/|$//')"
check fonts-marked yes "$(exists "$DRIVE.fonts-1")"
PERSONAL_OS_FONTS=1 PATH="$FONTS:/usr/bin:/bin" "$OA" --prepare-exe >/dev/null 2>&1
check fonts-only-once "5" "$(calls "$T/regcalls.log")"
# a program that is opened for a drive from before: the fonts are put on it at that start, once
drive_whole; rm -f "$T/regcalls.log"
PERSONAL_OS_FONTS=1 PATH="$FONTS:/usr/bin:/bin" PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" >/dev/null 2>&1
check fonts-for-an-older-drive "5 yes" "$(grep -c '^reg add' "$T/regcalls.log") $(exists "$DRIVE.fonts-1")"
# a drive that is made new has the fonts put on it again, also when the marker of the old one was left
rm -f "$T/regcalls.log"; rm -rf "$DRIVE"
PERSONAL_OS_FONTS=1 PATH="$FONTS:/usr/bin:/bin" "$OA" --prepare-exe >/dev/null 2>&1
check fonts-again-for-a-new-drive "5" "$(grep -c '^reg add' "$T/regcalls.log")"
# the switch, and a command that does not work (it is not tried again at every start)
drive_gone; rm -f "$T/regcalls.log"
PERSONAL_OS_FONTS=0 PATH="$FONTS:/usr/bin:/bin" "$OA" --prepare-exe >/dev/null 2>&1
check fonts-off-switch "no" "$(exists "$T/regcalls.log")"
printf '#!/bin/sh\nprintf "%%s\\n" "$*" >> "%s/regcalls.log"\nexit 3\n' "$T" > "$FONTS/wine"
drive_gone; rm -f "$T/regcalls.log"
out=$(PERSONAL_OS_FONTS=1 PATH="$FONTS:/usr/bin:/bin" "$OA" --prepare-exe 2>&1); rc=$?
check fonts-that-fail-are-no-reason-to-refuse "0 yes" "$rc $(exists "$DRIVE.fonts-1")"
check fonts-that-fail-stop-at-the-first "1" "$(calls "$T/regcalls.log")"

# ---- --reset-exe: a drive that does not work is taken away and made again --------------------------------------------------------
drive_gone
mkdir -p "$DRIVE/drive_c/users/me/Documents" "$DRIVE/dosdevices"
: > "$DRIVE/system.reg"; : > "$DRIVE/.update-timestamp"; : > "$DRIVE.ready"; : > "$DRIVE.fonts-1"
echo old > "$DRIVE/drive_c/users/me/Documents/old.txt"
chmod 500 "$DRIVE/drive_c/users/me"                  # what a program made without the right to write is given back by the person's own rights
out=$(PATH=$WITH "$OA" --reset-exe 2>&1); rc=$?
check reset-exit 0 "$rc"
check reset-the-old-drive-is-gone no "$(exists "$DRIVE/drive_c/users/me/Documents/old.txt")"
check reset-a-new-one-is-made "1 yes yes" "$(calls "$T/wineboot.log") $(exists "$DRIVE/system.reg") $(exists "$DRIVE.ready")"
check reset-the-fonts-mark-of-the-old-one-is-gone no "$(exists "$DRIVE.fonts-1")"
case $out in *"Your .exe drive is new. What was installed in it is gone and has to be installed again; your documents stay where they are."*) check reset-says ok ok ;; *) check reset-says "the words" "$out" ;; esac
case $out in *indows*|*Wine*) check reset-names-no-other-system "no name" "$out" ;; *) check reset-names-no-other-system ok ok ;; esac
# a link in the place of the drive: only the link goes, what it points to stays
drive_gone; mkdir -p "$T/linktarget" "${DRIVE%/*}"; echo keep > "$T/linktarget/keep.txt"; ln -s "$T/linktarget" "$DRIVE"
PATH=$WITH "$OA" --reset-exe >/dev/null 2>&1; rc=$?
check reset-link-exit 0 "$rc"
check reset-link-what-it-pointed-to-stays "yes dir" "$([ -f "$T/linktarget/keep.txt" ] && echo yes || echo no) $([ -L "$DRIVE" ] && echo link || echo dir)"
rm -rf "$T/linktarget"
# links inside the drive (the folders of the person's documents in a drive can point out of it): they go with the drive, what they
# point to stays, and its rights are not touched (the rights are given back only to what is in the drive)
drive_gone
mkdir -p "$DRIVE/drive_c/users/me" "$T/outside-docs"
: > "$DRIVE/system.reg"; : > "$DRIVE/.update-timestamp"
echo keep > "$T/outside-docs/mine.txt"
ln -s "$T/outside-docs" "$DRIVE/drive_c/users/me/Documents"
chmod 500 "$T/outside-docs"
PATH=$WITH "$OA" --reset-exe >/dev/null 2>&1; rc=$?
check reset-links-inside-exit 0 "$rc"
check reset-links-inside-what-they-point-to-stays "yes 500" "$([ -f "$T/outside-docs/mine.txt" ] && echo yes || echo no) $(stat -c %a "$T/outside-docs")"
check reset-links-inside-are-gone no "$([ -L "$DRIVE/drive_c/users/me/Documents" ] && echo yes || echo no)"
chmod 700 "$T/outside-docs"; rm -rf "$T/outside-docs"
check reset-as-root 6 "$(code env PATH="$WITH" PERSONAL_OS_TEST_UID=0 "$OA" --reset-exe)"
check reset-no-sandbox 3 "$(code env PATH="$WITH_NOSB" "$OA" --reset-exe)"
if ! PATH=$WITHOUT command -v wine >/dev/null 2>&1; then
  check reset-no-wine 3 "$(code env PATH="$WITHOUT" "$OA" --reset-exe)"
fi
check reset-without-a-home 2 "$(code env -u HOME PATH="$WITH" "$OA" --reset-exe)"
# the new drive cannot be made: said, and nothing is claimed
drive_whole; : > "$T/wineboot-fails"
out=$(PATH=$WITH "$OA" --reset-exe 2>&1); rc=$?
rm -f "$T/wineboot-fails"
check reset-set-up-fails 5 "$rc"
case $out in *"Your .exe drive is new"*) check reset-set-up-fails-claims-nothing "no claim" "$out" ;; *"the .exe drive could not be set up (wineboot ended with status 1)."*) check reset-set-up-fails-claims-nothing ok ok ;; *) check reset-set-up-fails-claims-nothing "the failure" "$out" ;; esac
drive_gone
# Wine is told to keep its notes to itself, unless you ask for them
printf '#!/bin/sh\nprintf "%%s" "${WINEDEBUG:-unset}" > "%s/winedebug.log"\n' "$T" > "$FAKE/wine"
PATH=$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe"
check wine-quiet-by-default "-all" "$(cat "$T/winedebug.log")"
PATH=$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo WINEDEBUG=+relay "$OA" "$T/app.exe"
check wine-notes-when-asked "+relay" "$(cat "$T/winedebug.log")"
# Wine's own crash windows are switched off (its debugger, winedbg.exe), whatever else is said about overrides
printf '#!/bin/sh\nprintf "%%s" "${WINEDLLOVERRIDES:-unset}" > "%s/overrides.log"\n' "$T" > "$FAKE/wine"
PATH=$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe"
check wine-debugger-off "winedbg.exe=d;winemenubuilder.exe=d" "$(cat "$T/overrides.log")"
PATH=$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo WINEDLLOVERRIDES='dxgi=n' "$OA" "$T/app.exe"
check wine-debugger-off-keeps-the-persons-overrides "dxgi=n;winedbg.exe=d;winemenubuilder.exe=d" "$(cat "$T/overrides.log")"
# a program that stops at once with a failure code: the person is told, in words, and the code is passed on
printf '#!/bin/sh\nexit "${FAKE_WINE_EXIT:-0}"\n' > "$FAKE/wine"
out=$(FAKE_WINE_EXIT=5 PATH=$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" 2>&1); rc=$?
check quick-stop-code-is-passed-on 5 "$rc"
case $out in *"app.exe ended after "*" second(s), with the code 5. If you did not close it yourself, it could not work here."*"disks, USB sticks"*"Virtual PCs"*) check quick-stop-says ok ok ;; *) check quick-stop-says "the program ended, and why it may not work here" "$out" ;; esac
case $out in *indows*|*Wine*) check quick-stop-names-no-other-system "no name" "$out" ;; *) check quick-stop-names-no-other-system ok ok ;; esac
out=$(FAKE_WINE_EXIT=0 PATH=$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" 2>&1); rc=$?
check quick-stop-success-exit 0 "$rc"
check quick-stop-success-says-nothing "" "$out"
for sig in 129 143 159; do
  out=$(FAKE_WINE_EXIT=$sig PATH=$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" 2>&1); rc=$?
  check "quick-stop-signal-$sig-is-passed-on" "$sig" "$rc"
  check "quick-stop-signal-$sig-says-nothing" "" "$out"
done
out=$(FAKE_WINE_EXIT=160 PATH=$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" 2>&1); rc=$?
check quick-stop-160-is-a-failure-code "160" "$rc"
case $out in *"with the code 160"*) check quick-stop-160-says ok ok ;; *) check quick-stop-160-says "a note" "$out" ;; esac
# how long a program ran is not measured with the clock: a virtual PC starts with the time of the computer it runs on and
# a few seconds later the network sets the clock right (a jump of hours); a program was once said to have ended after
# -21585 seconds. A stand-in for "date" that goes back by that much with every call shows it.
mkdir -p "$T/fake-date"
cat > "$T/fake-date/date" <<'EOF'
#!/bin/sh
n=$(cat "$DATE_COUNT" 2>/dev/null || echo 0)
n=$((n + 1))
echo "$n" > "$DATE_COUNT"
echo $((1796000000 - (n - 1) * 21585))
EOF
chmod +x "$T/fake-date/date"
rm -f "$T/date-count"
out=$(DATE_COUNT=$T/date-count FAKE_WINE_EXIT=5 PATH=$T/fake-date:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" 2>&1)
case $out in *"app.exe ended after "[0-9]" second(s), with the code 5."*) check quick-stop-clock-set-back-uses-the-kernels-count ok ok ;; *) check quick-stop-clock-set-back-uses-the-kernels-count "a small number of seconds" "$out" ;; esac
check quick-stop-clock-not-asked "no" "$([ -e "$T/date-count" ] && echo yes || echo no)"
printf '1000.50 2000.00\n' > "$T/uptime"
out=$(PERSONAL_OS_UPTIME_FILE=$T/uptime FAKE_WINE_EXIT=5 PATH=$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" 2>&1)
case $out in *"app.exe ended after 0 second(s), with the code 5."*) check quick-stop-reads-the-count-of-the-kernel ok ok ;; *) check quick-stop-reads-the-count-of-the-kernel "after 0 seconds" "$out" ;; esac
# where the count cannot be read, the clock is used, and a duration below nothing says 0
for bad in "$T/no-such-file" "$T/garbage"; do
  printf 'not a number\n' > "$T/garbage"
  rm -f "$T/date-count"
  out=$(DATE_COUNT=$T/date-count PERSONAL_OS_UPTIME_FILE=$bad FAKE_WINE_EXIT=5 PATH=$T/fake-date:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" 2>&1)
  case $out in *"app.exe ended after 0 second(s), with the code 5."*) check "quick-stop-clock-set-back-says-0-${bad##*/}" ok ok ;; *) check "quick-stop-clock-set-back-says-0-${bad##*/}" "after 0 seconds" "$out" ;; esac
done
# one that ran for a while is left alone
printf '#!/bin/sh\nsleep 2\nexit 3\n' > "$FAKE/wine"
out=$(PERSONAL_OS_QUICK_STOP_SECONDS=1 PATH=$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" 2>&1); rc=$?
check quick-stop-long-run-code-is-passed-on 3 "$rc"
check quick-stop-long-run-says-nothing "" "$out"
out=$(PERSONAL_OS_QUICK_STOP_SECONDS=5 PATH=$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" 2>&1); rc=$?
case $out in *"with the code 3"*) check quick-stop-within-the-time-says ok ok ;; *) check quick-stop-within-the-time-says "a note" "$out" ;; esac
# with a window to show it in and no terminal, a small window says it (a stand-in for the Settings program records the call)
mkdir -p "$T/fake-window"
printf '#!/bin/sh\nprintf "%%s|" "$@" > "%s/window.log"\n' "$T" > "$T/fake-window/personal-os-settings"
chmod +x "$T/fake-window/personal-os-settings"
rm -f "$T/window.log"
printf '#!/bin/sh\nexit 5\n' > "$FAKE/wine"
WAYLAND_DISPLAY=wayland-test PATH=$T/fake-window:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" >/dev/null 2>&1
case $(cat "$T/window.log" 2>/dev/null) in
  "ask|--title|This program stopped|--text|app.exe ended after "*"|--ok|OK|--cancel||--extra|Find out why|") check quick-stop-window ok ok ;;
  *) check quick-stop-window "a window that says why" "$(cat "$T/window.log" 2>/dev/null)" ;;
esac
rm -f "$T/window.log"
PATH=$T/fake-window:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo env -u WAYLAND_DISPLAY -u DISPLAY "$OA" "$T/app.exe" >/dev/null 2>&1
check quick-stop-no-window-without-a-screen no "$([ -e "$T/window.log" ] && echo yes || echo no)"
# a program that writes USB sticks (it cannot work here: it needs the disks themselves) is pointed to the one that does
cp "$T/app.exe" "$T/rufus-4.16.exe"
cp "$T/app.exe" "$T/Etcher-Setup.exe"
out=$(FAKE_WINE_EXIT=5 PATH=$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/rufus-4.16.exe" 2>&1); rc=$?
check quick-stop-usb-tool-code-is-passed-on 5 "$rc"
case $out in *"rufus-4.16.exe ended after "*"with the code 5."*"use \"Make a USB stick\" from the menu"*) check quick-stop-usb-tool-points-to-ours ok ok ;; *) check quick-stop-usb-tool-points-to-ours "the hint" "$out" ;; esac
case $out in *indows*|*Wine*) check quick-stop-usb-tool-names-no-other-system "no name" "$out" ;; *) check quick-stop-usb-tool-names-no-other-system ok ok ;; esac
out=$(FAKE_WINE_EXIT=5 PATH=$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/Etcher-Setup.exe" 2>&1)
case $out in *"use \"Make a USB stick\" from the menu"*) check quick-stop-usb-tool-name-in-any-case ok ok ;; *) check quick-stop-usb-tool-name-in-any-case "the hint" "$out" ;; esac
out=$(FAKE_WINE_EXIT=5 PATH=$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" 2>&1)
case $out in *"Make a USB stick"*) check quick-stop-other-programs-get-no-usb-hint "no hint" "$out" ;; *) check quick-stop-other-programs-get-no-usb-hint ok ok ;; esac
# RustDesk's PC build cannot work here (its background service needs parts of the other system); its makers' version for this system
# is a layer in Settings, Apps, and the window says so, with a failure code and also with the code 0 (its window just closes)
cp "$T/app.exe" "$T/rustdesk-1.4.1-x86_64.exe"
cp "$T/app.exe" "$T/RustDesk.exe"
out=$(FAKE_WINE_EXIT=5 PATH=$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/rustdesk-1.4.1-x86_64.exe" 2>&1); rc=$?
check quick-stop-rustdesk-code-is-passed-on 5 "$rc"
case $out in *"rustdesk-1.4.1-x86_64.exe ended after "*"with the code 5."*"RustDesk has a version made for this system: in Settings, Apps, turn on \"RustDesk (remote desktop)\"."*) check quick-stop-rustdesk-points-to-the-layer ok ok ;; *) check quick-stop-rustdesk-points-to-the-layer "the hint" "$out" ;; esac
case $out in *indows*|*Wine*) check quick-stop-rustdesk-names-no-other-system "no name" "$out" ;; *) check quick-stop-rustdesk-names-no-other-system ok ok ;; esac
out=$(FAKE_WINE_EXIT=5 PATH=$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/RustDesk.exe" 2>&1)
case $out in *"turn on \"RustDesk (remote desktop)\""*) check quick-stop-rustdesk-name-in-any-case ok ok ;; *) check quick-stop-rustdesk-name-in-any-case "the hint" "$out" ;; esac
case $out in *"Make a USB stick"*) check quick-stop-rustdesk-gets-no-usb-hint "no hint" "$out" ;; *) check quick-stop-rustdesk-gets-no-usb-hint ok ok ;; esac
out=$(FAKE_WINE_EXIT=5 PATH=$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" 2>&1)
case $out in *"RustDesk"*) check quick-stop-other-programs-get-no-rustdesk-hint "no hint" "$out" ;; *) check quick-stop-other-programs-get-no-rustdesk-hint ok ok ;; esac
printf '#!/bin/sh\nexit 0\n' > "$FAKE/wine"
out=$(PATH=$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/rustdesk-1.4.1-x86_64.exe" 2>&1); rc=$?
check quick-stop-rustdesk-closed-code-is-passed-on 0 "$rc"
case $out in *"rustdesk-1.4.1-x86_64.exe closed after "*" second(s)."*"turn on \"RustDesk (remote desktop)\"."*) check quick-stop-rustdesk-closed-points-to-the-layer ok ok ;; *) check quick-stop-rustdesk-closed-points-to-the-layer "the hint" "$out" ;; esac
case $out in *indows*|*Wine*) check quick-stop-rustdesk-closed-names-no-other-system "no name" "$out" ;; *) check quick-stop-rustdesk-closed-names-no-other-system ok ok ;; esac
out=$(PATH=$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/RustDesk.exe" 2>&1)
case $out in *"RustDesk.exe closed after "*) check quick-stop-rustdesk-closed-name-in-any-case ok ok ;; *) check quick-stop-rustdesk-closed-name-in-any-case "the hint" "$out" ;; esac
out=$(PATH=$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" 2>&1); rc=$?
check quick-stop-other-programs-closed-well-say-nothing "0|" "$rc|$out"
printf '#!/bin/sh\nsleep 2\nexit 0\n' > "$FAKE/wine"
out=$(PERSONAL_OS_QUICK_STOP_SECONDS=1 PATH=$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/RustDesk.exe" 2>&1)
check quick-stop-rustdesk-long-run-says-nothing "" "$out"
printf '#!/bin/sh\nexit 5\n' > "$FAKE/wine"
# in a window: the first button opens the stick maker (through personal-os-run), the other only closes. The stand-ins live in
# a folder of their own: personal-os-run is also what open-app starts programs with, so the stand-in passes those on
FW=$T/fake-window-usb
mkdir -p "$FW"
printf '#!/bin/sh\nprintf "%%s|" "$@" > "%s/window.log"\nexit "${FAKE_ASK_ANSWER:-0}"\n' "$T" > "$FW/personal-os-settings"
printf '#!/bin/sh\nprintf "%%s\\n" "$*" >> "%s/run.log"\ncase $1 in personal-os-usb) exit 0 ;; esac\nexec "$@"\n' "$T" > "$FW/personal-os-run"
chmod +x "$FW/personal-os-settings" "$FW/personal-os-run"
rm -f "$T/window.log" "$T/run.log"
FAKE_ASK_ANSWER=0 WAYLAND_DISPLAY=wayland-test PATH=$FW:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/rufus-4.16.exe" >/dev/null 2>&1
sleep 1
case $(cat "$T/window.log" 2>/dev/null) in
  "ask|--title|This program stopped|--text|rufus-4.16.exe ended after "*"|--ok|Make a USB stick|--cancel|Close|") check quick-stop-usb-tool-window ok ok ;;
  *) check quick-stop-usb-tool-window "a window with a button for the stick maker" "$(cat "$T/window.log" 2>/dev/null)" ;;
esac
check quick-stop-usb-tool-first-button-opens-the-stick-maker 1 "$(grep -c '^personal-os-usb$' "$T/run.log" 2>/dev/null)"
rm -f "$T/window.log" "$T/run.log"
FAKE_ASK_ANSWER=1 WAYLAND_DISPLAY=wayland-test PATH=$FW:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/rufus-4.16.exe" >/dev/null 2>&1
sleep 1
check quick-stop-usb-tool-other-button-opens-nothing 0 "$(grep -c '^personal-os-usb$' "$T/run.log" 2>/dev/null)"
rm -f "$T/window.log" "$T/run.log"
FAKE_ASK_ANSWER=0 WAYLAND_DISPLAY=wayland-test PATH=$FW:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" >/dev/null 2>&1
sleep 1
check quick-stop-other-programs-open-nothing 0 "$(grep -c '^personal-os-usb$' "$T/run.log" 2>/dev/null)"
case $(cat "$T/window.log" 2>/dev/null) in
  "ask|--title|This program stopped|--text|app.exe ended after "*"|--ok|OK|--cancel||--extra|Find out why|") check quick-stop-other-programs-keep-their-window ok ok ;;
  *) check quick-stop-other-programs-keep-their-window "the usual window" "$(cat "$T/window.log" 2>/dev/null)" ;;
esac
# RustDesk's PC build that closed with the code 0: a small window says so, where there is a screen and no terminal (the question
# that comes before the start is answered with "Run this file anyway", the answer 4; it has checks of its own below);
# another program that ended well opens no window
printf '#!/bin/sh\nexit 0\n' > "$FAKE/wine"
rm -f "$T/window.log" "$T/run.log"
FAKE_ASK_ANSWER=4 WAYLAND_DISPLAY=wayland-test PATH=$FW:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/RustDesk.exe" >/dev/null 2>&1
sleep 1
case $(cat "$T/window.log" 2>/dev/null) in
  "ask|--title|RustDesk closed|--text|RustDesk.exe closed after "*"turn on \"RustDesk (remote desktop)\".|--ok|Open Settings|--cancel|Close|") check quick-stop-rustdesk-closed-window ok ok ;;
  *) check quick-stop-rustdesk-closed-window "a window with the hint" "$(cat "$T/window.log" 2>/dev/null)" ;;
esac
rm -f "$T/window.log" "$T/run.log"
FAKE_ASK_ANSWER=0 WAYLAND_DISPLAY=wayland-test PATH=$FW:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" >/dev/null 2>&1
sleep 0.5
check quick-stop-other-programs-closed-well-open-no-window no "$([ -e "$T/window.log" ] && echo yes || echo no)"

# ---- RustDesk's PC build, opened from the desktop: asked before anything is started ---------------------------------------
# A stand-in for the question window that keeps every call (one line each) and answers the question that comes first and the
# windows that come later as it is told (FAKE_FIRST_ANSWER, FAKE_LATER_ANSWER; 0 the first button, 4 the one in the middle,
# 1 the window was closed). The stand-in for Wine writes down that it was started.
FR=$T/fake-window-rustdesk
mkdir -p "$FR"
cat > "$FR/personal-os-settings" <<EOT
#!/bin/sh
{ printf '%s|' "\$@"; echo; } >> "$T/rd-window.log"
case \$1:\$3 in
  ask:"RustDesk has a version for this system"|ask:"RustDesk is on this computer") exit "\${FAKE_FIRST_ANSWER:-1}" ;;
  ask:*) exit "\${FAKE_LATER_ANSWER:-1}" ;;
esac
exit 0
EOT
cp "$FW/personal-os-run" "$FR/personal-os-run"
chmod +x "$FR/personal-os-settings" "$FR/personal-os-run"
# RustDesk's version for this system, when it is "here": a stand-in that writes down that it was opened
FN=$T/fake-rustdesk-here
mkdir -p "$FN"
printf '#!/bin/sh\necho "the version for this system" >> "%s/native.log"\n' "$T" > "$FN/rustdesk"
chmod +x "$FN/rustdesk"
printf '#!/bin/sh\necho ran >> "%s/wine-ran.log"\nexit 0\n' "$T" > "$FAKE/wine"
rd_clean() { rm -f "$T/rd-window.log" "$T/run.log" "$T/wine-ran.log" "$T/native.log"; }
rd_count() { if [ -e "$T/rd-window.log" ]; then grep -c '' "$T/rd-window.log"; else echo 0; fi; }
rd_line() { sed -n "${1}p" "$T/rd-window.log" 2>/dev/null; }
rd_wait() { n=0; while [ "$n" -lt 40 ] && [ "$(rd_count)" -lt "$1" ]; do sleep 0.1; n=$((n + 1)); done; }
rd_ran() { if [ -e "$T/wine-ran.log" ]; then echo yes; else echo no; fi; }

# the first button, where that version is not here: Settings shows its switch, and the file is not started
rd_clean
FAKE_FIRST_ANSWER=0 WAYLAND_DISPLAY=wayland-test PATH=$FR:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/rustdesk-1.4.1-x86_64.exe" >/dev/null 2>&1; rc=$?
rd_wait 2
check rustdesk-first-open-settings-ends-well 0 "$rc"
case $(rd_line 1) in
  "ask|--title|RustDesk has a version for this system|--text|rustdesk-1.4.1-x86_64.exe is RustDesk's build for PCs. It was tried and cannot work here: "*" Its switch is in Settings, Apps: \"RustDesk (remote desktop)\".|--ok|Open Settings|--cancel|Close|--extra|Run this file anyway|") check rustdesk-first-asks-before-the-start ok ok ;;
  *) check rustdesk-first-asks-before-the-start "the question" "$(rd_line 1)" ;;
esac
case $(rd_line 1) in *indows*|*Wine*|*wine*) check rustdesk-first-names-no-other-system "no name" "$(rd_line 1)" ;; *) check rustdesk-first-names-no-other-system ok ok ;; esac
check rustdesk-first-open-settings-shows-the-switch "apps|--want|rustdesk|" "$(rd_line 2)"
check rustdesk-first-open-settings-asks-once 2 "$(rd_count)"
check rustdesk-first-open-settings-starts-nothing no "$(rd_ran)"
check rustdesk-first-open-settings-opens-no-program no "$([ -e "$T/native.log" ] && echo yes || echo no)"
# the window was closed: nothing is started and nothing is opened
rd_clean
FAKE_FIRST_ANSWER=1 WAYLAND_DISPLAY=wayland-test PATH=$FR:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/RustDesk.exe" >/dev/null 2>&1; rc=$?
sleep 0.5
check rustdesk-first-closed-ends-well 0 "$rc"
check rustdesk-first-closed-asks-once 1 "$(rd_count)"
check rustdesk-first-closed-starts-nothing no "$(rd_ran)"
# "Run this file anyway": the file is started; it closes at once, and the window that says so has the same first button
rd_clean
FAKE_FIRST_ANSWER=4 FAKE_LATER_ANSWER=0 WAYLAND_DISPLAY=wayland-test PATH=$FR:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/RustDesk.exe" >/dev/null 2>&1; rc=$?
rd_wait 3
check rustdesk-first-anyway-starts-the-file yes "$(rd_ran)"
check rustdesk-first-anyway-code-is-passed-on 0 "$rc"
case $(rd_line 2) in
  "ask|--title|RustDesk closed|--text|RustDesk.exe closed after "*" second(s). "*"turn on \"RustDesk (remote desktop)\".|--ok|Open Settings|--cancel|Close|") check rustdesk-closed-window-has-the-button ok ok ;;
  *) check rustdesk-closed-window-has-the-button "the window with the button" "$(rd_line 2)" ;;
esac
check rustdesk-closed-first-button-shows-the-switch "apps|--want|rustdesk|" "$(rd_line 3)"
rd_clean
FAKE_FIRST_ANSWER=4 FAKE_LATER_ANSWER=1 WAYLAND_DISPLAY=wayland-test PATH=$FR:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/RustDesk.exe" >/dev/null 2>&1
sleep 0.5
check rustdesk-closed-other-button-opens-nothing 2 "$(rd_count)"
# ... and when it stops with a failure code: the usual window, with that first button in place of "Find out why"
printf '#!/bin/sh\necho ran >> "%s/wine-ran.log"\nexit 5\n' "$T" > "$FAKE/wine"
rd_clean
FAKE_FIRST_ANSWER=4 FAKE_LATER_ANSWER=0 WAYLAND_DISPLAY=wayland-test PATH=$FR:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/RustDesk.exe" >/dev/null 2>&1; rc=$?
rd_wait 3
check rustdesk-stopped-code-is-passed-on 5 "$rc"
case $(rd_line 2) in
  "ask|--title|This program stopped|--text|RustDesk.exe ended after "*"with the code 5."*"turn on \"RustDesk (remote desktop)\"."*"|--ok|Open Settings|--cancel|Close|") check rustdesk-stopped-window-has-the-button ok ok ;;
  *) check rustdesk-stopped-window-has-the-button "the window with the button" "$(rd_line 2)" ;;
esac
check rustdesk-stopped-first-button-shows-the-switch "apps|--want|rustdesk|" "$(rd_line 3)"
rd_clean
FAKE_FIRST_ANSWER=4 FAKE_LATER_ANSWER=1 WAYLAND_DISPLAY=wayland-test PATH=$FR:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/RustDesk.exe" >/dev/null 2>&1
sleep 0.5
check rustdesk-stopped-other-button-opens-nothing 2 "$(rd_count)"
printf '#!/bin/sh\necho ran >> "%s/wine-ran.log"\nexit 0\n' "$T" > "$FAKE/wine"
# the version for this system is here: the first button opens it (as an app of its own), and no PC program is started
rd_clean
FAKE_FIRST_ANSWER=0 WAYLAND_DISPLAY=wayland-test PATH=$FN:$FR:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/rustdesk-1.4.1-x86_64.exe" >/dev/null 2>&1; rc=$?
n=0; while [ "$n" -lt 40 ] && [ ! -e "$T/native.log" ]; do sleep 0.1; n=$((n + 1)); done
check rustdesk-first-here-ends-well 0 "$rc"
check rustdesk-first-here-the-question "ask|--title|RustDesk is on this computer|--text|rustdesk-1.4.1-x86_64.exe is RustDesk's build for PCs, which cannot work here. RustDesk's version for this system is on this computer already. Open that one?|--ok|Open RustDesk|--cancel|Close|--extra|Run this file anyway|" "$(rd_line 1)"
check rustdesk-first-here-opens-that-version "the version for this system" "$(cat "$T/native.log" 2>/dev/null)"
check rustdesk-first-here-as-an-app-of-its-own 1 "$(grep -c '^rustdesk$' "$T/run.log" 2>/dev/null)"
check rustdesk-first-here-asks-once 1 "$(rd_count)"
check rustdesk-first-here-starts-no-pc-program no "$(rd_ran)"
# ... the file all the same: when it has closed, the words and the button point at the version that is here
rd_clean
FAKE_FIRST_ANSWER=4 FAKE_LATER_ANSWER=0 WAYLAND_DISPLAY=wayland-test PATH=$FN:$FR:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/RustDesk.exe" >/dev/null 2>&1
n=0; while [ "$n" -lt 40 ] && [ ! -e "$T/native.log" ]; do sleep 0.1; n=$((n + 1)); done
case $(rd_line 2) in
  "ask|--title|RustDesk closed|--text|RustDesk.exe closed after "*" RustDesk's version for this system is on this computer already: open RustDesk from the Start menu.|--ok|Open RustDesk|--cancel|Close|") check rustdesk-closed-here-window ok ok ;;
  *) check rustdesk-closed-here-window "the window with the button" "$(rd_line 2)" ;;
esac
check rustdesk-closed-here-first-button-opens-that-version "the version for this system" "$(cat "$T/native.log" 2>/dev/null)"
check rustdesk-closed-here-opens-no-settings 2 "$(rd_count)"
# ... its layer is switched off in Settings, Apps (the program is still on the disk): the switch is shown, nothing is opened
mkdir -p "$T/rd-off/var/lib/personal-os/modules"
echo off > "$T/rd-off/var/lib/personal-os/modules/rustdesk"
rd_clean
FAKE_FIRST_ANSWER=0 PERSONAL_OS_ROOT=$T/rd-off WAYLAND_DISPLAY=wayland-test PATH=$FN:$FR:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/RustDesk.exe" >/dev/null 2>&1
rd_wait 2
case $(rd_line 1) in
  "ask|--title|RustDesk has a version for this system|"*"|--ok|Open Settings|--cancel|Close|--extra|Run this file anyway|") check rustdesk-first-switched-off-shows-the-switch ok ok ;;
  *) check rustdesk-first-switched-off-shows-the-switch "the question with Open Settings" "$(rd_line 1)" ;;
esac
check rustdesk-first-switched-off-opens-settings "apps|--want|rustdesk|" "$(rd_line 2)"
check rustdesk-first-switched-off-opens-no-program no "$([ -e "$T/native.log" ] && echo yes || echo no)"
echo on > "$T/rd-off/var/lib/personal-os/modules/rustdesk"
rd_clean
FAKE_FIRST_ANSWER=1 PERSONAL_OS_ROOT=$T/rd-off WAYLAND_DISPLAY=wayland-test PATH=$FN:$FR:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/RustDesk.exe" >/dev/null 2>&1
check rustdesk-first-switched-on-is-here "RustDesk is on this computer" "$(rd_line 1 | cut -d '|' -f 3)"
# the layer for .exe files is off: the question comes all the same, and "Run this file anyway" leads to the Apps page of that layer
mkdir -p "$T/rd-exe-off/var/lib/personal-os/modules"
echo off > "$T/rd-exe-off/var/lib/personal-os/modules/exe"
rd_clean
FAKE_FIRST_ANSWER=4 PERSONAL_OS_ROOT=$T/rd-exe-off WAYLAND_DISPLAY=wayland-test PATH=$FR:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/RustDesk.exe" >/dev/null 2>&1
rd_wait 2
check rustdesk-first-exe-layer-off-asks-first "RustDesk has a version for this system" "$(rd_line 1 | cut -d '|' -f 3)"
check rustdesk-first-exe-layer-off-then-its-page "apps|--want|exe|--file|$T/RustDesk.exe|" "$(rd_line 2)"
check rustdesk-first-exe-layer-off-starts-nothing no "$(rd_ran)"
# nothing is asked: without a screen, in a dry run, for another program, and for a file of that name that is no PC program
rd_clean
DISPLAY='' WAYLAND_DISPLAY='' PATH=$FR:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/RustDesk.exe" >/dev/null 2>&1
check rustdesk-first-without-a-screen-asks-nothing 0 "$(rd_count)"
check rustdesk-first-without-a-screen-starts-the-file yes "$(rd_ran)"
rd_clean
out=$(FAKE_FIRST_ANSWER=0 WAYLAND_DISPLAY=wayland-test PATH=$FR:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" --dry-run "$T/RustDesk.exe" 2>&1)
check rustdesk-first-dry-run-asks-nothing 0 "$(rd_count)"
case $out in *"wine "*"RustDesk.exe"*) check rustdesk-first-dry-run-prints-the-plan ok ok ;; *) check rustdesk-first-dry-run-prints-the-plan "the plan" "$out" ;; esac
rd_clean
FAKE_FIRST_ANSWER=0 WAYLAND_DISPLAY=wayland-test PATH=$FR:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" >/dev/null 2>&1
check rustdesk-first-other-programs-are-not-asked 0 "$(rd_count)"
check rustdesk-first-other-programs-are-started yes "$(rd_ran)"
cp "$T/macprog" "$T/rustdesk-for-another-system"
rd_clean
FAKE_FIRST_ANSWER=0 WAYLAND_DISPLAY=wayland-test PATH=$FR:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/rustdesk-for-another-system" >/dev/null 2>&1
check rustdesk-first-only-pc-programs-are-asked-about 0 "$(cat "$T/rd-window.log" 2>/dev/null | grep -c 'RustDesk has a version\|RustDesk is on this computer')"
rd_clean
printf '#!/bin/sh\nexit 5\n' > "$FAKE/wine"
rm -f "$T/window.log" "$T/run.log"
# the third button of that window, "Find out why" (the answer 4), opens the page of Settings that checks PC programs, with the check
# started; the other answers open nothing
rm -f "$T/window.log" "$T/run.log"
FAKE_ASK_ANSWER=4 WAYLAND_DISPLAY=wayland-test PATH=$FW:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" >/dev/null 2>&1
n=0; while [ "$n" -lt 30 ] && [ "$(cat "$T/window.log" 2>/dev/null)" != "installed|--want|check|" ]; do sleep 0.1; n=$((n + 1)); done
check quick-stop-find-out-why-opens-the-check "installed|--want|check|" "$(cat "$T/window.log" 2>/dev/null)"
for answer in 0 1; do
  rm -f "$T/window.log"
  FAKE_ASK_ANSWER=$answer WAYLAND_DISPLAY=wayland-test PATH=$FW:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" >/dev/null 2>&1
  sleep 0.5
  case $(cat "$T/window.log" 2>/dev/null) in
    "ask|"*) check "quick-stop-answer-$answer-opens-no-page" ok ok ;;
    *) check "quick-stop-answer-$answer-opens-no-page" "only the window" "$(cat "$T/window.log" 2>/dev/null)" ;;
  esac
done
printf '#!/bin/sh\nprintf "%%s\\n" "$*" > "%s/wine.log"\n' "$T" > "$FAKE/wine"

# ---- the .exe drive is taken by a program that still runs ----------------------
# personal-os-sandbox keeps one lock on the drive (the file default.lock next to it) and refuses a second sandbox with the
# code 5. That was said only on a terminal, which a double-click does not have: the person read "ended after 0 second(s),
# with the code 5, it could not work here" and took the program for broken, one program after the other, because one that
# stayed on in the background kept the drive. Now the drive being taken is said in words, with what is running, and the
# person can stop it and go on with one click.
if command -v flock >/dev/null 2>&1; then
  LOCK=$DRIVE.lock
  PD=$T/fake-pcdrive
  mkdir -p "$PD"
  # a stand-in for personal-os-pc-drive: "status" says what is held (the names are in holder.names), "stop" ends the holder
  # (unless the file stop-does-nothing is there) and writes down that it was asked to
  cat > "$PD/personal-os-pc-drive" <<EOT
#!/bin/sh
case \$1 in
  status)
    if [ -s "$T/holder.pid" ] && kill -0 "\$(cat "$T/holder.pid")" 2>/dev/null; then
      echo busy
      [ -s "$T/holder.names" ] && sed 's/^/program /' "$T/holder.names"
    else
      echo free
    fi ;;
  stop)
    echo stop >> "$T/pcdrive.log"
    if [ ! -e "$T/stop-does-nothing" ] && [ -s "$T/holder.pid" ]; then
      kill "\$(cat "$T/holder.pid")" 2>/dev/null
      n=0; while kill -0 "\$(cat "$T/holder.pid")" 2>/dev/null && [ \$n -lt 30 ]; do sleep 0.1; n=\$((n + 1)); done
    fi
    exit 0 ;;
  rundir)
    [ -e "$T/no-rundir" ] && exit 1
    echo personal-os-pc/0123456789abcdef
    exit 0 ;;
  join)
    shift
    echo "join \$*" >> "$T/join.log"
    st=; while [ \$# -gt 0 ]; do case \$1 in --status) st=\$2; shift ;; esac; shift; done
    [ -e "$T/join-ok" ] || exit 7
    [ -z "\$st" ] || echo joined > "\$st"
    [ ! -e "$T/join-detail" ] || cat "$T/join-detail" >&2
    exit "\$(cat "$T/join-code" 2>/dev/null || echo 0)" ;;
  tidy)
    echo tidy >> "$T/tidy.log"
    exit 0 ;;
esac
EOT
  chmod +x "$PD/personal-os-pc-drive"
  start_holder() { # [NAMES...]: another program takes the drive, and says it is there
    rm -f "$T/ready" "$T/holder.names"
    for _n in "$@"; do echo "$_n" >> "$T/holder.names"; done
    sh -c 'exec 9>>"$1"; flock -n 9 || exit 1; : > "$2"; exec sleep 25' sh "$LOCK" "$T/ready" >/dev/null 2>&1 &
    HOLDER=$!
    echo "$HOLDER" > "$T/holder.pid"
    n=0; while [ ! -e "$T/ready" ] && [ "$n" -lt 50 ]; do sleep 0.1; n=$((n + 1)); done
  }
  end_holder() {
    kill "$HOLDER" 2>/dev/null; wait "$HOLDER" 2>/dev/null
    n=0; while [ "$n" -lt 100 ] && ( exec 8>>"$LOCK"; ! flock -n 8 ); do sleep 0.1; n=$((n + 1)); done
    rm -f "$T/holder.pid" "$T/holder.names"
  }
  start_holder
  rm -f "$T/wine.log"
  # no window, and nothing that can say what runs: the words are said, nothing is started
  out=$(PATH=$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" 2>&1); rc=$?
  check drive-busy-exit 5 "$rc"
  case $out in *"Another PC program is still running in your .exe drive"*"--replace"*"Apps and memory"*) check drive-busy-says ok ok ;; *) check drive-busy-says "that the drive is taken" "$out" ;; esac
  case $out in *"left running in the background"*) check drive-busy-without-names-says-what-it-may-be ok ok ;; *) check drive-busy-without-names-says-what-it-may-be "a guess in words" "$out" ;; esac
  check drive-busy-starts-nothing no "$([ -e "$T/wine.log" ] && echo yes || echo no)"
  case $out in *"ended after"*|*"could not work here"*) check drive-busy-does-not-blame-the-program "no blame" "$out" ;; *) check drive-busy-does-not-blame-the-program ok ok ;; esac
  case $out in *indows*|*Wine*) check drive-busy-names-no-other-system "no name" "$out" ;; *) check drive-busy-names-no-other-system ok ok ;; esac
  end_holder
  # what runs is named
  start_holder tray.exe updater.exe
  out=$(PATH=$PD:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" 2>&1); rc=$?
  check drive-busy-with-names-exit 5 "$rc"
  case $out in *"Running now: tray.exe, updater.exe."*) check drive-busy-names-what-runs ok ok ;; *) check drive-busy-names-what-runs "the names" "$out" ;; esac
  # with a window to show it in and no terminal, the person is asked, with the names, and can say no
  rm -f "$T/window.log" "$T/pcdrive.log"
  FAKE_ASK_ANSWER=1 WAYLAND_DISPLAY=wayland-test PATH=$PD:$FW:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" >/dev/null 2>&1; rc=$?
  check drive-busy-no-means-exit-5 5 "$rc"
  case $(cat "$T/window.log" 2>/dev/null) in
    "ask|--warning|--title|A PC program is still running|--text|Another PC program is still running in your .exe drive, and only one can run there at a time. Running now: tray.exe, updater.exe. Stop it and open this one? Whatever it has not saved is lost.|--ok|Stop it and open this one|--cancel|Cancel|") check drive-busy-window-asks-and-names ok ok ;;
    *) check drive-busy-window-asks-and-names "the question" "$(cat "$T/window.log" 2>/dev/null)" ;;
  esac
  check drive-busy-no-stops-nothing "" "$(cat "$T/pcdrive.log" 2>/dev/null)"
  check drive-busy-no-starts-nothing no "$([ -e "$T/wine.log" ] && echo yes || echo no)"
  check drive-busy-no-leaves-the-program-running yes "$(kill -0 "$HOLDER" 2>/dev/null && echo yes || echo no)"
  # ... and yes: the program in the drive is stopped and this one is opened
  rm -f "$T/window.log" "$T/pcdrive.log" "$T/wine.log"
  FAKE_ASK_ANSWER=0 WAYLAND_DISPLAY=wayland-test PATH=$PD:$FW:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" >/dev/null 2>&1; rc=$?
  check drive-busy-yes-exit 0 "$rc"
  check drive-busy-yes-stops-the-program stop "$(cat "$T/pcdrive.log" 2>/dev/null)"
  check drive-busy-yes-starts-this-one yes "$([ -e "$T/wine.log" ] && echo yes || echo no)"
  # yes, but the program does not go: it is said, and nothing is started on top of it
  end_holder
  start_holder tray.exe
  : > "$T/stop-does-nothing"
  rm -f "$T/window.log" "$T/pcdrive.log" "$T/wine.log"
  FAKE_ASK_ANSWER=0 WAYLAND_DISPLAY=wayland-test PATH=$PD:$FW:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" >/dev/null 2>&1; rc=$?
  check drive-busy-cannot-stop-exit 5 "$rc"
  case $(cat "$T/window.log" 2>/dev/null) in
    "ask|--title|This could not be done|--text|The running PC program could not be stopped. Restart the computer and try again.|--ok|OK|--cancel||") check drive-busy-cannot-stop-says ok ok ;;
    *) check drive-busy-cannot-stop-says "the window that says it" "$(cat "$T/window.log" 2>/dev/null)" ;;
  esac
  check drive-busy-cannot-stop-starts-nothing no "$([ -e "$T/wine.log" ] && echo yes || echo no)"
  # --replace: stopped without asking
  rm -f "$T/stop-does-nothing" "$T/window.log" "$T/pcdrive.log" "$T/wine.log"
  PATH=$PD:$FW:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" --replace "$T/app.exe" >/dev/null 2>&1; rc=$?
  check drive-busy-replace-exit 0 "$rc"
  check drive-busy-replace-stops-the-program stop "$(cat "$T/pcdrive.log" 2>/dev/null)"
  check drive-busy-replace-asks-nothing no "$([ -e "$T/window.log" ] && echo yes || echo no)"
  check drive-busy-replace-starts-this-one yes "$([ -e "$T/wine.log" ] && echo yes || echo no)"
  # --replace with a drive that nobody holds is an ordinary run
  rm -f "$T/pcdrive.log" "$T/wine.log"
  PATH=$PD:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" --replace "$T/app.exe" >/dev/null 2>&1; rc=$?
  check drive-free-replace-exit 0 "$rc"
  check drive-free-replace-stops-nothing "" "$(cat "$T/pcdrive.log" 2>/dev/null)"
  check drive-free-replace-starts-the-program yes "$([ -e "$T/wine.log" ] && echo yes || echo no)"
  # --replace when the program does not go
  start_holder tray.exe
  : > "$T/stop-does-nothing"
  rm -f "$T/pcdrive.log" "$T/wine.log"
  out=$(PATH=$PD:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" --replace "$T/app.exe" 2>&1); rc=$?
  check drive-busy-replace-cannot-stop-exit 5 "$rc"
  case $out in *"could not be stopped"*) check drive-busy-replace-cannot-stop-says ok ok ;; *) check drive-busy-replace-cannot-stop-says "that it could not be stopped" "$out" ;; esac
  check drive-busy-replace-cannot-stop-starts-nothing no "$([ -e "$T/wine.log" ] && echo yes || echo no)"
  # --stop-exe: the programs in the drive are stopped, and that is all
  rm -f "$T/stop-does-nothing" "$T/pcdrive.log" "$T/wine.log"
  out=$(PATH=$PD:$WITH "$OA" --stop-exe 2>&1); rc=$?
  check stop-exe-exit 0 "$rc"
  case $out in *"are stopped"*) check stop-exe-says ok ok ;; *) check stop-exe-says "that they are stopped" "$out" ;; esac
  check stop-exe-asks-for-the-stop stop "$(cat "$T/pcdrive.log" 2>/dev/null)"
  check stop-exe-starts-nothing no "$([ -e "$T/wine.log" ] && echo yes || echo no)"
  end_holder
  out=$(PATH=$PD:$WITH "$OA" --stop-exe 2>&1); rc=$?
  check stop-exe-nothing-running-exit 0 "$rc"
  case $out in *"Nothing is running in your .exe drive"*) check stop-exe-nothing-running-says ok ok ;; *) check stop-exe-nothing-running-says "that nothing runs" "$out" ;; esac
  start_holder tray.exe
  : > "$T/stop-does-nothing"
  out=$(PATH=$PD:$WITH "$OA" --stop-exe 2>&1); rc=$?
  check stop-exe-cannot-exit 5 "$rc"
  case $out in *"could not be stopped"*) check stop-exe-cannot-says ok ok ;; *) check stop-exe-cannot-says "that it could not be stopped" "$out" ;; esac
  rm -f "$T/stop-does-nothing"
  check stop-exe-for-root-is-refused 6 "$(code env PERSONAL_OS_TEST_UID=0 PATH="$PD:$WITH" "$OA" --stop-exe)"
  # a test run of the command (--dry-run) only prints it, whatever the drive is doing
  out=$(PATH=$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" --dry-run "$T/app.exe" 2>&1); rc=$?
  check drive-busy-dry-run-exit 0 "$rc"
  # the program that holds the drive ends: the next one starts
  end_holder
  rm -f "$T/wine.log"
  PATH=$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" >/dev/null 2>&1
  check drive-free-again-starts-the-program yes "$([ -e "$T/wine.log" ] && echo yes || echo no)"

  # ---- a drive that is on its way out: the sandbox of a program that has just ended ----------------------------------------------
  # The drive is taken for as long as the sandbox of the last program has not ended, which is a few seconds after the last program
  # has. Nothing that a person started runs in it then (personal-os-pc-drive status names no program), and a program that came in that
  # moment was turned away with "Another PC program is still running": the boot test saw it for a package that was installed right
  # after another one was closed. Now the next program waits for the end of the moment (PERSONAL_OS_SETTLE steps of a fifth of a
  # second), and only when nothing that a person started runs.
  start_short_holder() { # SECONDS: the drive is taken, no program that a person started runs in it, and it lets go by itself
    rm -f "$T/ready" "$T/holder.names"
    sh -c 'exec 9>>"$1"; flock -n 9 || exit 1; : > "$2"; exec sleep "$3"' sh "$LOCK" "$T/ready" "$1" >/dev/null 2>&1 &
    HOLDER=$!
    echo "$HOLDER" > "$T/holder.pid"
    n=0; while [ ! -e "$T/ready" ] && [ "$n" -lt 50 ]; do sleep 0.1; n=$((n + 1)); done
  }
  start_short_holder 2
  rm -f "$T/wine.log" "$T/pcdrive.log"
  t0=$(date +%s)
  out=$(PERSONAL_OS_SETTLE=50 PATH=$PD:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" 2>&1); rc=$?
  t1=$(date +%s)
  check settle-waits-and-goes-on-exit 0 "$rc"
  check settle-waits-and-goes-on-says-nothing "" "$out"
  check settle-waits-and-goes-on-starts-the-program yes "$([ -e "$T/wine.log" ] && echo yes || echo no)"
  check settle-waited-for-the-end-of-the-sandbox no "$(kill -0 "$HOLDER" 2>/dev/null && echo yes || echo no)"
  check settle-did-not-wait-long yes "$([ $((t1 - t0)) -le 8 ] && echo yes || echo no)"
  check settle-stops-nothing "" "$(cat "$T/pcdrive.log" 2>/dev/null)"
  wait "$HOLDER" 2>/dev/null; rm -f "$T/holder.pid"
  # a number that is not a number is the usual ten seconds, not an error
  start_short_holder 1
  rm -f "$T/wine.log"
  out=$(PERSONAL_OS_SETTLE=abc PATH=$PD:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" 2>&1); rc=$?
  check settle-a-word-for-the-number-is-the-usual-time "0 yes" "$rc $([ -e "$T/wine.log" ] && echo yes || echo no)"
  check settle-a-word-for-the-number-says-nothing "" "$out"
  wait "$HOLDER" 2>/dev/null; rm -f "$T/holder.pid"
  # a PC program that a person started runs: turned away at once, with its name, as before
  start_holder tray.exe
  rm -f "$T/wine.log"
  t0=$(date +%s)
  out=$(PERSONAL_OS_SETTLE=50 PATH=$PD:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" 2>&1); rc=$?
  t1=$(date +%s)
  check settle-with-a-program-running-exit 5 "$rc"
  check settle-with-a-program-running-is-at-once yes "$([ $((t1 - t0)) -le 3 ] && echo yes || echo no)"
  case $out in *"Running now: tray.exe."*) check settle-with-a-program-running-names-it ok ok ;; *) check settle-with-a-program-running-names-it "the name" "$out" ;; esac
  check settle-with-a-program-running-starts-nothing no "$([ -e "$T/wine.log" ] && echo yes || echo no)"
  end_holder
  # nothing says what runs, and the drive stays taken: it waits the time it was given and then says so, as before
  start_holder
  rm -f "$T/wine.log"
  t0=$(date +%s)
  out=$(PERSONAL_OS_SETTLE=5 PATH=$PD:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" 2>&1); rc=$?
  t1=$(date +%s)
  check settle-gives-up-exit 5 "$rc"
  check settle-gives-up-after-the-time-it-was-given yes "$([ $((t1 - t0)) -le 5 ] && echo yes || echo no)"
  case $out in *"Another PC program is still running in your .exe drive"*"left running in the background"*) check settle-gives-up-says ok ok ;; *) check settle-gives-up-says "the words" "$out" ;; esac
  check settle-gives-up-starts-nothing no "$([ -e "$T/wine.log" ] && echo yes || echo no)"
  check settle-gives-up-leaves-the-sandbox yes "$(kill -0 "$HOLDER" 2>/dev/null && echo yes || echo no)"
  # switched off: at once
  t0=$(date +%s)
  PERSONAL_OS_SETTLE=0 PATH=$PD:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" >/dev/null 2>&1; rc=$?
  t1=$(date +%s)
  check settle-off-exit 5 "$rc"
  check settle-off-is-at-once yes "$([ $((t1 - t0)) -le 3 ] && echo yes || echo no)"
  # where nothing can say what runs (the program for that is not there) it does not wait for a guess
  t0=$(date +%s)
  PERSONAL_OS_SETTLE=50 PATH=$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" >/dev/null 2>&1; rc=$?
  t1=$(date +%s)
  check settle-without-the-program-that-says-what-runs-exit 5 "$rc"
  check settle-without-the-program-that-says-what-runs-is-at-once yes "$([ $((t1 - t0)) -le 3 ] && echo yes || echo no)"
  # --replace stops what is there and does not wait for anything
  rm -f "$T/wine.log" "$T/pcdrive.log"
  t0=$(date +%s)
  PERSONAL_OS_SETTLE=50 PATH=$PD:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" --replace "$T/app.exe" >/dev/null 2>&1; rc=$?
  t1=$(date +%s)
  check settle-replace-exit 0 "$rc"
  check settle-replace-stops-it stop "$(cat "$T/pcdrive.log" 2>/dev/null)"
  check settle-replace-does-not-wait yes "$([ $((t1 - t0)) -le 4 ] && echo yes || echo no)"
  check settle-replace-starts-the-program yes "$([ -e "$T/wine.log" ] && echo yes || echo no)"
  end_holder
  # the drive made new waits for the end of the sandbox in the same way, and takes it away only afterwards
  drive_whole
  start_short_holder 2
  t0=$(date +%s)
  out=$(PERSONAL_OS_SETTLE=50 PATH=$PD:$WITH "$OA" --reset-exe 2>&1); rc=$?
  t1=$(date +%s)
  check settle-reset-exit 0 "$rc"
  case $out in *"Your .exe drive is new."*) check settle-reset-says-it-is-new ok ok ;; *) check settle-reset-says-it-is-new "the words" "$out" ;; esac
  check settle-reset-waited-for-the-end-of-the-sandbox no "$(kill -0 "$HOLDER" 2>/dev/null && echo yes || echo no)"
  check settle-reset-made-a-new-drive "1 yes" "$(calls "$T/wineboot.log") $(exists "$DRIVE/system.reg")"
  check settle-reset-did-not-wait-long yes "$([ $((t1 - t0)) -le 8 ] && echo yes || echo no)"
  wait "$HOLDER" 2>/dev/null; rm -f "$T/holder.pid"
  # ... and with a program that runs, it is turned away at once, the drive stays
  drive_whole
  start_holder tray.exe
  t0=$(date +%s)
  out=$(PERSONAL_OS_SETTLE=50 PATH=$PD:$WITH "$OA" --reset-exe 2>&1); rc=$?
  t1=$(date +%s)
  check settle-reset-with-a-program-running-exit 5 "$rc"
  check settle-reset-with-a-program-running-is-at-once yes "$([ $((t1 - t0)) -le 3 ] && echo yes || echo no)"
  check settle-reset-with-a-program-running-leaves-the-drive yes "$(exists "$DRIVE/system.reg")"
  end_holder
  drive_gone

  # ---- a program is started next to the one that runs --------------------------------------------------------------------
  # The sandbox of a PC program has a small helper inside (personal-os-pc-serve) that takes the next program from outside, and
  # "personal-os-pc-drive join" hands it over. Where that works nothing is asked and nothing is stopped; where it does not (the
  # sandbox has no helper, the program has more words, it needs .NET put into the drive first) it is as it was.
  PS=$T/fake-pcserve
  mkdir -p "$PS"
  printf '#!/bin/sh\nexit 0\n' > "$PS/personal-os-pc-serve"
  chmod +x "$PS/personal-os-pc-serve"
  JB="personal-os-sandbox --wineprefix '$DRIVE'"
  check join-first-program-gets-the-serve-option "$JB --pc-serve 'personal-os-pc/0123456789abcdef' --ro '$T/app.exe' -- wine '$T/app.exe'" \
    "$(PERSONAL_OS_JOIN=1 PATH=$PD:$PS:$WITH "$OA" --dry-run "$T/app.exe" 2>&1)"
  check join-switched-off-no-serve-option "$JB --ro '$T/app.exe' -- wine '$T/app.exe'" \
    "$(PERSONAL_OS_JOIN=0 PATH=$PD:$PS:$WITH "$OA" --dry-run "$T/app.exe" 2>&1)"
  check join-no-helper-no-serve-option "$JB --ro '$T/app.exe' -- wine '$T/app.exe'" \
    "$(PERSONAL_OS_JOIN=1 PATH=$PD:$WITH "$OA" --dry-run "$T/app.exe" 2>&1)"
  check join-no-tool-no-serve-option "$JB --ro '$T/app.exe' -- wine '$T/app.exe'" \
    "$(PERSONAL_OS_JOIN=1 PATH=$PS:$WITH "$OA" --dry-run "$T/app.exe" 2>&1)"
  : > "$T/no-rundir"
  check join-no-folder-no-serve-option "$JB --ro '$T/app.exe' -- wine '$T/app.exe'" \
    "$(PERSONAL_OS_JOIN=1 PATH=$PD:$PS:$WITH "$OA" --dry-run "$T/app.exe" 2>&1)"
  rm -f "$T/no-rundir"
  check join-a-program-of-the-drive-keeps-the-option "$JB --pc-serve 'personal-os-pc/0123456789abcdef' -- wine '$DRIVE/drive_c/x.exe'" \
    "$(mkdir -p "$DRIVE/drive_c"; cp "$T/app.exe" "$DRIVE/drive_c/x.exe"; PERSONAL_OS_JOIN=1 PATH=$PD:$PS:$WITH "$OA" --dry-run "$DRIVE/drive_c/x.exe" 2>&1)"
  rm -f "$T/sandbox.log"
  PERSONAL_OS_JOIN=1 PATH=$PD:$PS:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" >/dev/null 2>&1
  case $(cat "$T/sandbox.log" 2>/dev/null) in
    "--wineprefix $DRIVE --pc-serve personal-os-pc/0123456789abcdef --ro $T/app.exe -- wine $T/app.exe") check join-first-program-starts-with-the-option ok ok ;;
    *) check join-first-program-starts-with-the-option "the sandbox with --pc-serve" "$(cat "$T/sandbox.log" 2>/dev/null)" ;;
  esac
  rm -f "$T/join.log" "$T/tidy.log"
  check join-free-drive-asks-nobody-to-join "" "$(cat "$T/join.log" 2>/dev/null)"
  # the copies that an earlier join made are cleared away when nothing runs, and only if there are any
  check join-no-inbox-no-tidy "" "$(cat "$T/tidy.log" 2>/dev/null)"
  mkdir -p "$DRIVE/drive_c/pc-inbox"
  PERSONAL_OS_JOIN=1 PATH=$PD:$PS:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" >/dev/null 2>&1
  check join-an-inbox-is-tidied tidy "$(cat "$T/tidy.log" 2>/dev/null)"
  rmdir "$DRIVE/drive_c/pc-inbox"

  # a program is running; the sandbox takes the next one
  start_holder tray.exe
  : > "$T/join-ok"
  rm -f "$T/join.log" "$T/wine.log" "$T/pcdrive.log" "$T/window.log" "$T/tidy.log"
  mkdir -p "$DRIVE/drive_c/pc-inbox"
  out=$(PERSONAL_OS_JOIN=1 PATH=$PD:$PS:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" 2>&1); rc=$?
  check join-busy-exit 0 "$rc"
  check join-busy-says-nothing "" "$out"
  check join-busy-hands-the-program-over "join --status F --drive $DRIVE exe $T/app.exe" "$(sed 's/ --status [^ ]* / --status F /' "$T/join.log" 2>/dev/null)"
  check join-busy-starts-no-second-sandbox no "$([ -e "$T/wine.log" ] && echo yes || echo no)"
  check join-busy-stops-nothing "" "$(cat "$T/pcdrive.log" 2>/dev/null)"
  check join-busy-leaves-the-running-program yes "$(kill -0 "$HOLDER" 2>/dev/null && echo yes || echo no)"
  check join-busy-does-not-tidy-what-may-be-in-use "" "$(cat "$T/tidy.log" 2>/dev/null)"
  check join-busy-leaves-no-file-for-the-answer 0 "$(ls "${XDG_RUNTIME_DIR:-${TMPDIR:-/tmp}}" 2>/dev/null | grep -c '^open-app-join\.')"
  rmdir "$DRIVE/drive_c/pc-inbox"
  # with a window and no terminal nothing is asked either
  rm -f "$T/join.log"
  FAKE_ASK_ANSWER=1 WAYLAND_DISPLAY=wayland-test PERSONAL_OS_JOIN=1 PATH=$PD:$PS:$FW:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" >/dev/null 2>&1; rc=$?
  check join-busy-window-exit 0 "$rc"
  check join-busy-window-asks-nothing no "$([ -e "$T/window.log" ] && echo yes || echo no)"
  check join-busy-window-hands-the-program-over 1 "$(grep -c '^join ' "$T/join.log")"
  # each kind
  for pair in "setup.msi:msi" "run.BAT:bat" "prog.lnk:lnk" "app.exe:exe"; do
    rm -f "$T/join.log"
    PERSONAL_OS_JOIN=1 PATH=$PD:$PS:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/${pair%%:*}" >/dev/null 2>&1
    check "join-kind-${pair##*:}-${pair%%:*}" "join --status F --drive $DRIVE ${pair##*:} $T/${pair%%:*}" "$(sed 's/ --status [^ ]* / --status F /' "$T/join.log" 2>/dev/null)"
  done
  # the program's own number is the number of this one, and a program that stops at once says why (what the join said on its
  # error channel is what the run log keeps)
  echo 3 > "$T/join-code"
  printf 'err:module:it did not work\n' > "$T/join-detail"
  out=$(PERSONAL_OS_RUNLOG=1 PERSONAL_OS_JOIN=1 PATH=$PD:$PS:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" 2>&1); rc=$?
  check join-busy-passes-the-number-on 3 "$rc"
  case $out in *"app.exe ended after"*"with the code 3"*"What the system said: err:module:it did not work"*) check join-busy-says-why-it-stopped ok ok ;; *) check join-busy-says-why-it-stopped "the words with the reason" "$out" ;; esac
  rm -f "$T/join-code" "$T/join-detail"

  # a program that needs what lies next to it is not handed to the sandbox that runs (that one cannot be given the folder, and
  # the copy in the drive would be the one file): the person is told what runs, as before the hand-over was there
  mkdir -p "$T/pf-join" "$T/pf-join-alone"
  cp "$T/app.exe" "$T/pf-join/tool.exe"; echo lib > "$T/pf-join/helper.dll"
  cp "$T/app.exe" "$T/pf-join-alone/solo.exe"
  rm -f "$T/join.log" "$T/wine.log"
  out=$(PERSONAL_OS_PROGRAM_FOLDER=1 PERSONAL_OS_JOIN=1 PATH=$PD:$PS:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/pf-join/tool.exe" 2>&1); rc=$?
  check join-folder-program-is-not-handed-over "" "$(cat "$T/join.log" 2>/dev/null)"
  check join-folder-program-is-turned-away 5 "$rc"
  case $out in *"Another PC program is still running in your .exe drive"*"Running now: tray.exe."*) check join-folder-program-says-what-runs ok ok ;; *) check join-folder-program-says-what-runs "what runs" "$out" ;; esac
  check join-folder-program-starts-no-second-sandbox no "$([ -e "$T/wine.log" ] && echo yes || echo no)"
  # ... and one that is alone in its folder is handed over as before
  rm -f "$T/join.log" "$T/wine.log"
  out=$(PERSONAL_OS_PROGRAM_FOLDER=1 PERSONAL_OS_JOIN=1 PATH=$PD:$PS:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/pf-join-alone/solo.exe" 2>&1); rc=$?
  check join-program-alone-in-its-folder-is-handed-over "join --status F --drive $DRIVE exe $T/pf-join-alone/solo.exe" "$(sed 's/ --status [^ ]* / --status F /' "$T/join.log" 2>/dev/null)"
  check join-program-alone-in-its-folder-exit 0 "$rc"
  rm -f "$T/join.log" "$T/wine.log"

  # it is as it was where the sandbox cannot take the program: the helper is not there (the number 7), more words, --replace
  rm -f "$T/join-ok" "$T/join.log" "$T/wine.log" "$T/window.log" "$T/pcdrive.log"
  out=$(PERSONAL_OS_JOIN=1 PATH=$PD:$PS:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" 2>&1); rc=$?
  check join-refused-exit 5 "$rc"
  case $out in *"Another PC program is still running in your .exe drive"*"Running now: tray.exe."*"--replace"*) check join-refused-says-what-it-did ok ok ;; *) check join-refused-says-what-it-did "the busy words" "$out" ;; esac
  check join-refused-asked-once 1 "$(grep -c '^join ' "$T/join.log")"
  check join-refused-starts-nothing no "$([ -e "$T/wine.log" ] && echo yes || echo no)"
  check join-refused-leaves-the-running-program yes "$(kill -0 "$HOLDER" 2>/dev/null && echo yes || echo no)"
  check join-refused-leaves-no-file-for-the-answer 0 "$(ls "${XDG_RUNTIME_DIR:-${TMPDIR:-/tmp}}" 2>/dev/null | grep -c '^open-app-join\.')"
  # ... and with a window, the question as before; yes stops it and opens this one
  rm -f "$T/join.log" "$T/window.log" "$T/pcdrive.log" "$T/wine.log"
  FAKE_ASK_ANSWER=0 WAYLAND_DISPLAY=wayland-test PERSONAL_OS_JOIN=1 PATH=$PD:$PS:$FW:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" >/dev/null 2>&1; rc=$?
  check join-refused-window-yes-exit 0 "$rc"
  case $(cat "$T/window.log" 2>/dev/null) in
    "ask|--warning|--title|A PC program is still running|--text|Another PC program is still running"*) check join-refused-window-asks ok ok ;;
    *) check join-refused-window-asks "the question" "$(cat "$T/window.log" 2>/dev/null)" ;;
  esac
  check join-refused-window-stops-the-program stop "$(cat "$T/pcdrive.log" 2>/dev/null)"
  check join-refused-window-starts-this-one yes "$([ -e "$T/wine.log" ] && echo yes || echo no)"
  # more words, --replace and "off": no attempt at all
  end_holder
  start_holder tray.exe
  : > "$T/join-ok"
  rm -f "$T/join.log" "$T/pcdrive.log" "$T/wine.log"
  out=$(PERSONAL_OS_JOIN=1 PATH=$PD:$PS:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" /silent 2>&1); rc=$?
  check join-more-words-no-attempt "5:" "$rc:$(cat "$T/join.log" 2>/dev/null)"
  PERSONAL_OS_JOIN=1 PATH=$PD:$PS:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" --replace "$T/app.exe" >/dev/null 2>&1; rc=$?
  check join-replace-no-attempt "0:" "$rc:$(cat "$T/join.log" 2>/dev/null)"
  check join-replace-stops-the-program stop "$(cat "$T/pcdrive.log" 2>/dev/null)"
  end_holder
  start_holder tray.exe
  rm -f "$T/join.log" "$T/pcdrive.log"
  out=$(PERSONAL_OS_JOIN=0 PATH=$PD:$PS:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" 2>&1); rc=$?
  check join-off-no-attempt "5:" "$rc:$(cat "$T/join.log" 2>/dev/null)"
  # a program that runs without the sandbox does not use the drive: nothing to join
  rm -f "$T/join.log"
  PERSONAL_OS_JOIN=1 PATH=$PD:$PS:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" --no-sandbox "$T/app.exe" >/dev/null 2>&1; rc=$?
  check join-no-sandbox-no-attempt "0:" "$rc:$(cat "$T/join.log" 2>/dev/null)"
  # no tool to hand it over with: as before
  out=$(PERSONAL_OS_JOIN=1 PATH=$PS:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" 2>&1); rc=$?
  check join-no-tool-as-before 5 "$rc"
  : > "$T/join-ok"
  # a root user gets no program started at all (the refusal comes before the drive is looked at)
  check join-for-root-is-refused 6 "$(code env PERSONAL_OS_TEST_UID=0 PERSONAL_OS_JOIN=1 PATH="$PD:$PS:$WITH" "$OA" "$T/app.exe")"
  end_holder
  rm -f "$T/join-ok" "$T/join.log" "$T/wine.log"
  # ---- a drive that is in use is not finished, not given fonts, and not taken away -------------------------------------------------
  rm -f "$T/stop-does-nothing" "$T/join-ok"
  drive_half
  start_holder tray.exe
  PERSONAL_OS_FONTS=1 PATH=$PD:$FONTS:$WITH "$OA" --prepare-exe >/dev/null 2>&1; rc=$?
  check in-use-no-finishing-no-fonts "0 no no" "$rc $(exists "$T/wineboot.log") $(exists "$DRIVE.fonts-1")"
  end_holder
  drive_whole
  echo stays > "$DRIVE/drive_c/stay.txt"
  start_holder tray.exe updater.exe
  rm -f "$T/pcdrive.log"
  out=$(PATH=$PD:$WITH "$OA" --reset-exe 2>&1); rc=$?
  check reset-in-use-exit 5 "$rc"
  check reset-in-use-keeps-the-drive "yes" "$(exists "$DRIVE/drive_c/stay.txt")"
  case $out in *"Running now: tray.exe, updater.exe."*"Run this again with --replace to stop them first."*) check reset-in-use-says ok ok ;; *) check reset-in-use-says "the programs and --replace" "$out" ;; esac
  check reset-in-use-stops-nothing "" "$(cat "$T/pcdrive.log" 2>/dev/null)"
  # --replace: they are stopped first, then the drive is made new
  rm -f "$T/wineboot.log"
  out=$(PATH=$PD:$WITH "$OA" --reset-exe --replace 2>&1); rc=$?
  check reset-replace-exit 0 "$rc"
  check reset-replace-stops-the-programs stop "$(cat "$T/pcdrive.log" 2>/dev/null)"
  check reset-replace-makes-it-new "no 1" "$(exists "$DRIVE/drive_c/stay.txt") $(calls "$T/wineboot.log")"
  end_holder
  # they cannot be stopped: the drive stays as it is, and it is said
  drive_whole
  echo stays > "$DRIVE/drive_c/stay.txt"
  start_holder tray.exe
  : > "$T/stop-does-nothing"
  out=$(PATH=$PD:$WITH "$OA" --reset-exe --replace 2>&1); rc=$?
  check reset-cannot-stop-exit 5 "$rc"
  check reset-cannot-stop-keeps-the-drive yes "$(exists "$DRIVE/drive_c/stay.txt")"
  case $out in *"could not be stopped. Restart the computer and try again."*) check reset-cannot-stop-says ok ok ;; *) check reset-cannot-stop-says "that they could not be stopped" "$out" ;; esac
  end_holder
  rm -f "$T/stop-does-nothing" "$T/pcdrive.log" "$T/wine.log"
  drive_gone
  mkdir -p "$DRIVE"
  # ---- programs that are started at the same moment line up (the gate) ------------------------------------------------------
  # Programs started at the same moment (several files opened at once, one more while the first is still coming up, the very
  # first start that sets the drive up) each looked at the drive and decided alone: the sandbox of the first takes the drive a
  # moment before its helper listens for the next program, so the next one found the drive taken and nobody to hand itself to and
  # was refused ("ended after 0 second(s), with the code 5"); two that both saw a free drive each started a sandbox, and the second
  # was refused. Here a made-up sandbox takes the drive, makes the socket of its helper one second later and stays a while, and
  # made-up personal-os-pc-drive answers "join" only when that socket is there (as the real one does).
  GD=$T/fake-gate
  GRUN=$T/gate-run
  GSOCK=$GRUN/personal-os-pc/0123456789abcdef/sock
  GATEFILE=$DRIVE.start
  mkdir -p "$GD" "$GRUN/personal-os-pc/0123456789abcdef" "$DRIVE"
  chmod 700 "$GRUN" "$GRUN/personal-os-pc" "$GRUN/personal-os-pc/0123456789abcdef"
  cat > "$GD/personal-os-sandbox" <<EOT
#!/bin/sh
case \$* in
  *wineboot*)
    # the set-up of the drive: the sandbox only runs it
    while [ "\$#" -gt 0 ] && [ "\$1" != -- ]; do shift; done
    shift
    mkdir -p "$DRIVE"; WINEPREFIX=$DRIVE; export WINEPREFIX
    exec "\$@" ;;
esac
echo "start \$(date +%s.%N)" >> "$T/gate-sandbox.log"
[ ! -S "$GSOCK" ] || echo "stale-socket-there" >> "$T/gate-sandbox.log"
exec 9>>"$LOCK"
if ! flock -w 1 9; then
  echo "refused" >> "$T/gate-sandbox.log"
  echo "personal-os-sandbox: another program is already running in this .exe drive ($DRIVE). Wait until it has closed" >&2
  exit 5
fi
sleep "\${GATE_READY:-1}"
python3 -c 'import socket, sys, time
s = socket.socket(socket.AF_UNIX)
s.bind(sys.argv[1])
time.sleep(float(sys.argv[2]))' "$GSOCK" "\${GATE_STAY:-3}" &
sleep "\${GATE_STAY:-3}"
rm -f "$GSOCK"
exit 0
EOT
  cat > "$GD/wineboot" <<EOT
#!/bin/sh
echo "wineboot \$(date +%s.%N)" >> "$T/gate-wineboot.log"
sleep 1
: > "\$WINEPREFIX/system.reg"
: > "\$WINEPREFIX/.update-timestamp"
EOT
  cat > "$GD/personal-os-pc-drive" <<EOT
#!/bin/sh
case \$1 in
  rundir) echo personal-os-pc/0123456789abcdef ;;
  status) if ( exec 8>>"$LOCK"; ! flock -n 8 ); then echo busy; else echo free; fi ;;
  stop|tidy) : ;;
  join)
    shift
    st=; while [ \$# -gt 0 ]; do case \$1 in --status) st=\$2; shift ;; esac; shift; done
    if [ -S "$GSOCK" ]; then
      echo "join \$(date +%s.%N) socket-there" >> "$T/gate-join.log"
      [ -z "\$st" ] || echo joined > "\$st"
      sleep "\${GATE_JOIN_STAY:-0}"
      exit 0
    fi
    echo "join \$(date +%s.%N) no-socket" >> "$T/gate-join.log"
    exit 7 ;;
esac
EOT
  chmod +x "$GD/personal-os-sandbox" "$GD/wineboot" "$GD/personal-os-pc-drive"
  # a window program that keeps a record: a question is answered with "no" after two seconds, a waiting window stays until it is closed
  GW=$T/fake-gate-window
  mkdir -p "$GW"
  cat > "$GW/personal-os-settings" <<EOT
#!/bin/sh
case \$1 in
  ask) echo "ask \$(date +%s.%N)" >> "$T/gate-ask.log"; sleep 2; exit 1 ;;
  busy) echo "busy \$*" >> "$T/gate-busy.log"; exec sleep 31 ;;
esac
exit 0
EOT
  chmod +x "$GW/personal-os-settings"
  gate_clear() {
    rm -f "$T"/gate-*.log "$T"/gate-*.out "$T"/gate-*.say "$GSOCK" "$GATEFILE" "$DRIVE/system.reg" "$DRIVE/.update-timestamp" "$DRIVE.ready"
    : > "$DRIVE/system.reg"
    : > "$DRIVE/.update-timestamp"
  }
  # gate_start NAME [VAR=value ...]: open-app on app.exe in the background; "exit-status end start" go to gate-NAME.out
  gate_start() {
    _gs_name=$1; shift
    ( _gs_s=$(date +%s.%N)
      env XDG_RUNTIME_DIR="$GRUN" PERSONAL_OS_JOIN=1 PATH="${GATE_PATH:-$GD:$PS:$WITH}" PERSONAL_OS_MEMINFO=$T/ok-meminfo "$@" "$OA" "$T/app.exe" > "$T/gate-$_gs_name.say" 2>&1
      echo "$? $(date +%s.%N) $_gs_s" > "$T/gate-$_gs_name.out" ) &
  }
  gate_wait() { # NAME...: until each has ended (at most 40 seconds)
    for _gw_name in "$@"; do
      _gw_n=0; while [ ! -s "$T/gate-$_gw_name.out" ] && [ "$_gw_n" -lt 400 ]; do sleep 0.1; _gw_n=$((_gw_n + 1)); done
    done
    wait
  }
  gate_took() { awk '{printf "%.1f", $2 - $3}' "$T/gate-$1.out"; }
  gate_code() { awk '{print $1}' "$T/gate-$1.out"; }

  # one program starts, the next comes 0.3 seconds later, while the sandbox is there and its helper is not yet
  gate_clear
  gate_start A; sleep 0.3; gate_start B
  gate_wait A B
  check gate-one-sandbox-for-two-programs 1 "$(grep -c '^start' "$T/gate-sandbox.log")"
  check gate-the-second-found-the-socket "socket-there" "$(awk '{print $3}' "$T/gate-join.log")"
  check gate-the-second-was-asked-once 1 "$(grep -c '^join' "$T/gate-join.log")"
  check gate-both-ended-well "0 0" "$(gate_code A) $(gate_code B)"
  check gate-the-second-says-nothing "" "$(cat "$T/gate-B.say")"
  check gate-the-second-waited-for-the-socket yes "$(awk '{print (($2 - $3) >= 0.6) ? "yes" : "no"}' "$T/gate-B.out")"
  check gate-the-second-did-not-wait-for-the-first-to-end yes "$(awk '{print (($2 - $3) < 2.6) ? "yes" : "no"}' "$T/gate-B.out")"
  check gate-the-first-lasts-as-long-as-its-sandbox yes "$(awk '{print (($2 - $3) >= 3.5) ? "yes" : "no"}' "$T/gate-A.out")"
  check gate-file-is-next-to-the-drive yes "$([ -f "$GATEFILE" ] && echo yes || echo no)"
  check gate-file-is-the-persons-own 600 "$(stat -c %a "$GATEFILE" 2>/dev/null)"
  # the same, with the gate switched off: the second finds the drive taken and nobody to hand itself to, as it was before
  gate_clear
  gate_start A PERSONAL_OS_GATE=0; sleep 0.3; gate_start B PERSONAL_OS_GATE=0
  gate_wait A B
  check gate-off-the-second-is-refused-as-before 5 "$(gate_code B)"
  case $(cat "$T/gate-B.say") in *"Another PC program is still running in your .exe drive"*) check gate-off-the-second-says-so ok ok ;; *) check gate-off-the-second-says-so "the busy words" "$(cat "$T/gate-B.say")" ;; esac
  check gate-off-makes-no-gate-file no "$([ -e "$GATEFILE" ] && echo yes || echo no)"

  # a socket that an earlier sandbox left (it was ended by force) is taken away before the next sandbox starts: it would say that
  # the helper listens when it does not
  gate_clear
  python3 -c 'import socket, sys; s = socket.socket(socket.AF_UNIX); s.bind(sys.argv[1])' "$GSOCK"
  check gate-test-left-a-socket yes "$([ -S "$GSOCK" ] && echo yes || echo no)"
  gate_start A; sleep 0.3; gate_start B
  gate_wait A B
  check gate-an-old-socket-is-gone-when-the-sandbox-starts 0 "$(grep -c 'stale' "$T/gate-sandbox.log")"
  check gate-with-an-old-socket-the-second-still-waited yes "$(awk '{print (($2 - $3) >= 0.6) ? "yes" : "no"}' "$T/gate-B.out")"
  check gate-with-an-old-socket-both-ended-well "0 0" "$(gate_code A) $(gate_code B)"

  # the gate is let go as soon as the sandbox is ready, not when the program has ended: a program that comes later does not wait
  gate_clear
  gate_start A GATE_STAY=7
  sleep 2.5
  check gate-not-held-while-the-program-runs yes "$( ( exec 8>>"$GATEFILE"; flock -n 8 ) && echo yes || echo no)"
  gate_start C
  gate_wait C
  check gate-a-later-program-does-not-wait yes "$(awk '{print (($2 - $3) < 1.5) ? "yes" : "no"}' "$T/gate-C.out")"
  check gate-a-later-program-is-handed-over "socket-there" "$(awk '{print $3}' "$T/gate-join.log" | tail -n 1)"
  gate_wait A

  # six at the same moment: one sandbox, five hand themselves over, nobody is refused
  gate_clear
  for n in 1 2 3 4 5 6; do gate_start "M$n"; done
  gate_wait M1 M2 M3 M4 M5 M6
  check gate-six-at-once-one-sandbox 1 "$(grep -c '^start' "$T/gate-sandbox.log")"
  check gate-six-at-once-five-hand-themselves-over "5 5" "$(grep -c 'socket-there' "$T/gate-join.log") $(grep -c '^join' "$T/gate-join.log")"
  check gate-six-at-once-all-ended-well "0 0 0 0 0 0" "$(for n in 1 2 3 4 5 6; do printf '%s ' "$(gate_code "M$n")"; done | sed 's/ $//')"
  check gate-six-at-once-nobody-says-anything "" "$(cat "$T"/gate-M*.say)"
  # ... and the ones that hand themselves over do not keep the next one waiting while their program runs: the programs stay for
  # three seconds, and the hand-overs still follow each other at once
  gate_clear
  for n in 1 2 3 4 5 6; do gate_start "M$n" GATE_JOIN_STAY=3; done
  gate_wait M1 M2 M3 M4 M5 M6
  check gate-six-at-once-with-long-programs-five-hand-themselves-over 5 "$(grep -c '^join' "$T/gate-join.log")"
  check gate-the-ones-handed-over-do-not-keep-the-next-waiting yes "$(awk 'NR == 1 {first = $2} {last = $2} END {print ((last - first) < 2.5) ? "yes" : "no"}' "$T/gate-join.log")"
  # ... and with the gate off, some of them are refused (what the person saw)
  gate_clear
  for n in 1 2 3 4 5 6; do gate_start "M$n" PERSONAL_OS_GATE=0; done
  gate_wait M1 M2 M3 M4 M5 M6
  check gate-off-six-at-once-some-are-refused yes "$([ "$(for n in 1 2 3 4 5 6; do gate_code "M$n"; done | grep -c '^5$')" -ge 1 ] && echo yes || echo no)"

  # a question (the drive is taken and cannot be shared) does not keep the others from looking: the gate is let go first
  gate_clear
  start_holder tray.exe
  GATE_PATH=$GD:$PS:$GW:$WITH
  gate_start A WAYLAND_DISPLAY=wayland-test; sleep 0.4; gate_start B WAYLAND_DISPLAY=wayland-test
  gate_wait A B
  GATE_PATH=
  check gate-both-asked 2 "$(grep -c '^ask' "$T/gate-ask.log")"
  check gate-the-second-question-did-not-wait-for-the-first yes "$(awk 'NR == 1 {a = $2} NR == 2 {print (($2 - a) < 1.5) ? "yes" : "no"}' "$T/gate-ask.log")"
  check gate-both-said-no-with-5 "5 5" "$(gate_code A) $(gate_code B)"
  end_holder

  # a program that has to wait long for its turn says so, in a window that goes away when the turn comes
  gate_clear
  GATE_PATH=$GD:$PS:$GW:$WITH
  gate_start A GATE_READY=3.5 GATE_STAY=4; sleep 0.3; gate_start B WAYLAND_DISPLAY=wayland-test
  gate_wait A B
  GATE_PATH=
  case $(cat "$T/gate-busy.log" 2>/dev/null) in
    "busy busy --title Starting PC programs --text Another PC program is starting right now. This one follows it in a moment. --seconds 300") check gate-a-long-wait-is-said-in-a-window ok ok ;;
    *) check gate-a-long-wait-is-said-in-a-window "the waiting window" "$(cat "$T/gate-busy.log" 2>/dev/null)" ;;
  esac
  check gate-the-waiting-window-is-closed 0 "$(ps -eo args= | grep -c '^sleep 31$')"
  check gate-after-a-long-wait-the-second-was-handed-over "0 0" "$(gate_code A) $(gate_code B)"

  # the first start of all sets the drive up once, also when another program is started meanwhile
  gate_clear
  rm -f "$DRIVE/system.reg"
  gate_start A; sleep 0.3; gate_start B
  gate_wait A B
  check gate-the-drive-is-set-up-once 1 "$(grep -c '^wineboot' "$T/gate-wineboot.log")"
  check gate-after-the-set-up-both-ended-well "0 0" "$(gate_code A) $(gate_code B)"
  gate_clear
  rm -f "$T/gate-sandbox.log"

  # ---- taking a PC program away again: --uninstall NAME ------------------------------------------------------------------------
  # NAME is the key of a program in the list that personal-os-pc-menu installed prints (the list of the drive's programs that a
  # real PC shows for "uninstall"). Wine's uninstaller runs the program's own uninstaller, in the same sandbox as the programs are.
  # A name that is not in that list is never handed on, and nothing else is started next to an uninstaller.
  UI=$T/fake-uninstall
  mkdir -p "$UI"
  cat > "$UI/personal-os-pc-menu" <<EOT
#!/bin/sh
case \$1 in
  installed) [ ! -e "$T/menu-list-fails" ] || exit 1; cat "$T/installed.list" ;;
  remove) echo "remove \$2 (\$#)" >> "$T/menu.log"; echo "A program was taken away."; exit "\$(cat "$T/remove-code" 2>/dev/null || echo 0)" ;;
  kind) if [ "\$2" = "\$(cat "$T/kind-msi" 2>/dev/null)" ]; then echo msi; else echo other; fi ;;
  *) echo "\$*" >> "$T/menu.log" ;;
esac
exit 0
EOT
  chmod +x "$UI/personal-os-pc-menu"
  printf '%s\n' '7-Zip|7-Zip 23.01 (x64)|23.01|Igor Pavlov|5800' '{3B0E-AA}|A program with braces|1.0||0' \
    'Some Program 2|Some Program|2.0|A Maker|120' > "$T/installed.list"
  UW=$T/fake-uninstall-wine
  mkdir -p "$UW"
  printf '#!/bin/sh\nprintf "%%s\\n" "$*" > "%s/uninstall-wine.log"\nexit "$(cat "%s/uninstall-code" 2>/dev/null || echo 0)"\n' "$T" "$T" > "$UW/wine"
  chmod +x "$UW/wine"
  UPATH=$UI:$UW:$WITH
  JU="personal-os-sandbox --wineprefix '$DRIVE'"
  check uninstall-dry-run-is-the-uninstaller-of-the-engine "$JU -- wine uninstaller --remove '7-Zip'" \
    "$(PATH=$UPATH "$OA" --dry-run --uninstall 7-Zip 2>&1)"
  check uninstall-dry-run-braces-and-spaces "$JU -- wine uninstaller --remove '{3B0E-AA}'" "$(PATH=$UPATH "$OA" --dry-run --uninstall '{3B0E-AA}' 2>&1)"
  check uninstall-dry-run-a-name-with-a-space "$JU -- wine uninstaller --remove 'Some Program 2'" "$(PATH=$UPATH "$OA" --dry-run --uninstall 'Some Program 2' 2>&1)"
  check uninstall-dry-run-nothing-is-read-only-and-nothing-is-served "no" \
    "$(case $(PATH=$UPATH "$OA" --dry-run --uninstall 7-Zip 2>&1) in *--ro*|*--pc-serve*) echo yes ;; *) echo no ;; esac)"
  # the same where a first program WOULD be given the helper option: joining is on, and the helper, the tool and its folder are there
  check uninstall-dry-run-no-helper-option-where-a-program-gets-one "$JU -- wine uninstaller --remove '7-Zip'" \
    "$(PERSONAL_OS_JOIN=1 PATH=$PD:$PS:$UPATH "$OA" --dry-run --uninstall 7-Zip 2>&1)"
  check uninstall-a-name-that-is-not-listed 2 "$(code env PATH="$UPATH" "$OA" --uninstall "not-installed")"
  case $(PATH=$UPATH "$OA" --uninstall "not-installed" 2>&1) in
    *"no PC program with the name 'not-installed' is installed in your .exe drive"*) check uninstall-unknown-says-so ok ok ;;
    *) check uninstall-unknown-says-so "the words" "$(PATH=$UPATH "$OA" --uninstall "not-installed" 2>&1)" ;;
  esac
  check uninstall-a-part-of-a-name-is-not-a-name 2 "$(code env PATH="$UPATH" "$OA" --uninstall "7-Z")"
  check uninstall-a-name-with-a-pattern-is-not-a-name 2 "$(code env PATH="$UPATH" "$OA" --uninstall '.*')"
  check uninstall-a-name-with-a-bar-is-not-a-name 2 "$(code env PATH="$UPATH" "$OA" --uninstall '7-Zip|x')"
  check uninstall-a-name-of-another-case-is-not-a-name 2 "$(code env PATH="$UPATH" "$OA" --uninstall '7-ZIP')"
  check uninstall-no-name 2 "$(code env PATH="$UPATH" "$OA" --uninstall)"
  check uninstall-a-file-too 2 "$(code env PATH="$UPATH" "$OA" --uninstall 7-Zip "$T/app.exe")"
  check uninstall-extra-words-too 2 "$(code env PATH="$UPATH" "$OA" --uninstall 7-Zip /S)"
  check uninstall-without-the-list-program 2 "$(code env PATH="$UW:$WITH" "$OA" --uninstall 7-Zip)"
  : > "$T/menu-list-fails"
  check uninstall-with-a-list-that-fails 2 "$(code env PATH="$UPATH" "$OA" --uninstall 7-Zip)"
  rm -f "$T/menu-list-fails"
  check uninstall-as-root 6 "$(code env PATH="$UPATH" PERSONAL_OS_TEST_UID=0 "$OA" --uninstall 7-Zip)"
  # for real, with the made-up engine and sandbox: the command that the sandbox is given, and the number that comes back
  rm -f "$T/sandbox.log" "$T/uninstall-wine.log" "$T/menu.log"
  PATH=$UPATH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" --uninstall 7-Zip >/dev/null 2>&1
  check uninstall-ends-well 0 "$?"
  check uninstall-the-sandbox-gets-the-drive-and-the-command "--wineprefix $DRIVE -- wine uninstaller --remove 7-Zip" "$(cat "$T/sandbox.log" 2>/dev/null)"
  check uninstall-the-engine-gets-the-key "uninstaller --remove 7-Zip" "$(cat "$T/uninstall-wine.log" 2>/dev/null)"
  check uninstall-the-menu-is-made-again "update --notify" "$(sed -n 1p "$T/menu.log" 2>/dev/null)"
  # RustDesk's PC build that was installed here is taken away like any other program, also from the desktop: the question
  # that leads to its version for this system is for opening that build, not for this
  cp "$T/installed.list" "$T/installed.list.kept"
  printf '%s\n' 'RustDesk|RustDesk|1.4.1|Purslane Ltd|60000' >> "$T/installed.list"
  rm -f "$T/rd-window.log" "$T/uninstall-wine.log"
  FAKE_FIRST_ANSWER=1 WAYLAND_DISPLAY=wayland-test PATH=$FR:$UPATH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" --uninstall RustDesk >/dev/null 2>&1
  check uninstall-rustdesk-ends-well 0 "$?"
  check uninstall-rustdesk-is-not-asked-about 0 "$(cat "$T/rd-window.log" 2>/dev/null | grep -c 'RustDesk has a version\|RustDesk is on this computer')"
  check uninstall-rustdesk-the-engine-gets-the-key "uninstaller --remove RustDesk" "$(cat "$T/uninstall-wine.log" 2>/dev/null)"
  mv "$T/installed.list.kept" "$T/installed.list"
  rm -f "$T/rd-window.log" "$T/uninstall-wine.log" "$T/menu.log"
  # and for real, where a program would be given the helper option: the sandbox of the uninstaller is not asked to serve others
  rm -f "$T/sandbox.log"
  PERSONAL_OS_JOIN=1 PATH=$PD:$PS:$UPATH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" --uninstall 7-Zip >/dev/null 2>&1
  check uninstall-the-sandbox-is-not-asked-to-serve-others "--wineprefix $DRIVE -- wine uninstaller --remove 7-Zip" "$(cat "$T/sandbox.log" 2>/dev/null)"
  # a program from an installer package (.msi) is taken away by the installer service itself, without questions (the windows of its
  # full user interface could wait for an answer that nobody sees); every other program by Wine's uninstaller, as before
  echo '{3B0E-AA}' > "$T/kind-msi"
  check uninstall-dry-run-a-package-goes-by-the-installer-service "$JU -- wine msiexec /x '{3B0E-AA}' /qn" "$(PATH=$UPATH "$OA" --dry-run --uninstall '{3B0E-AA}' 2>&1)"
  check uninstall-dry-run-another-program-still-goes-by-the-uninstaller "$JU -- wine uninstaller --remove '7-Zip'" "$(PATH=$UPATH "$OA" --dry-run --uninstall 7-Zip 2>&1)"
  rm -f "$T/sandbox.log" "$T/uninstall-wine.log" "$T/menu.log"
  PATH=$UPATH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" --uninstall '{3B0E-AA}' >/dev/null 2>&1
  check uninstall-a-package-ends-well 0 "$?"
  check uninstall-a-package-the-sandbox-gets-the-installer-service "--wineprefix $DRIVE -- wine msiexec /x {3B0E-AA} /qn" "$(cat "$T/sandbox.log" 2>/dev/null)"
  check uninstall-a-package-the-engine-gets-it-too "msiexec /x {3B0E-AA} /qn" "$(cat "$T/uninstall-wine.log" 2>/dev/null)"
  check uninstall-a-package-the-menu-is-made-again "update --notify" "$(sed -n 1p "$T/menu.log" 2>/dev/null)"
  echo 3 > "$T/uninstall-code"
  out=$(PATH=$UPATH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" --uninstall '{3B0E-AA}' 2>&1); rc=$?
  check uninstall-a-package-the-number-comes-back 3 "$rc"
  case $out in
    *"the uninstaller of {3B0E-AA} ended with the code 3."*) check uninstall-a-package-failure-is-said ok ok ;;
    *) check uninstall-a-package-failure-is-said "the words" "$out" ;;
  esac
  rm -f "$T/uninstall-code" "$T/kind-msi"
  echo 3 > "$T/uninstall-code"
  out=$(PATH=$UPATH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" --uninstall 7-Zip 2>&1); rc=$?
  check uninstall-the-number-of-the-uninstaller-comes-back 3 "$rc"
  case $out in
    *"the uninstaller of 7-Zip ended with the code 3."*) check uninstall-a-failure-is-said ok ok ;;
    *) check uninstall-a-failure-is-said "the words" "$out" ;;
  esac
  check uninstall-a-failure-is-not-a-quick-stop "no" "$(case $out in *"could not work here"*) echo yes ;; *) echo no ;; esac)"
  echo 137 > "$T/uninstall-code"
  out=$(PATH=$UPATH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" --uninstall 7-Zip 2>&1); rc=$?
  check uninstall-closed-by-a-signal-says-nothing "137 " "$rc $out"
  rm -f "$T/uninstall-code"
  # the drive is taken by a program that runs: without --replace the words and no uninstall; with it the program is stopped first
  start_holder tray.exe
  rm -f "$T/sandbox.log" "$T/pcdrive.log"
  out=$(PATH=$PD:$UPATH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" --uninstall 7-Zip 2>&1); rc=$?
  check uninstall-with-a-running-program-is-turned-away 5 "$rc"
  case $out in
    *"Another PC program is still running in your .exe drive"*"tray.exe"*) check uninstall-says-what-runs ok ok ;;
    *) check uninstall-says-what-runs "the busy words" "$out" ;;
  esac
  check uninstall-with-a-running-program-nothing-was-started "" "$(cat "$T/sandbox.log" 2>/dev/null)"
  check uninstall-with-a-running-program-nothing-was-stopped "" "$(cat "$T/pcdrive.log" 2>/dev/null)"
  PATH=$PD:$UPATH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" --replace --uninstall 7-Zip >/dev/null 2>&1
  check uninstall-replace-ends-well 0 "$?"
  check uninstall-replace-stops-the-running-program "stop" "$(cat "$T/pcdrive.log" 2>/dev/null)"
  check uninstall-replace-then-uninstalls "--wineprefix $DRIVE -- wine uninstaller --remove 7-Zip" "$(cat "$T/sandbox.log" 2>/dev/null)"
  end_holder
  rm -f "$T/sandbox.log" "$T/pcdrive.log" "$T/menu.log" "$T/uninstall-wine.log"

  # ---- taking a PC program away without its uninstaller: --remove-exe-program NAME ---------------------------------------------
  # For a program whose own uninstaller does not take it away (it hangs, it asks for something that cannot be answered). The work is
  # done by personal-os-pc-menu on the drive's files; this part makes sure that no PC program runs in the drive meanwhile (--replace
  # stops them first), starts nothing in the engine or the sandbox, and makes the Start menu again afterwards.
  rm -f "$T/menu.log" "$T/sandbox.log" "$T/pcdrive.log" "$T/remove-code"
  out=$(PATH=$UPATH "$OA" --remove-exe-program 7-Zip 2>&1); rc=$?
  check remove-ends-well 0 "$rc"
  check remove-says-what-the-menu-program-said "A program was taken away." "$out"
  check remove-asks-the-menu-program-for-that-name-only "remove 7-Zip (2)" "$(sed -n 1p "$T/menu.log" 2>/dev/null)"
  check remove-the-menu-is-made-again-afterwards "update --notify" "$(sed -n 2p "$T/menu.log" 2>/dev/null)"
  check remove-starts-nothing-in-the-sandbox "" "$(cat "$T/sandbox.log" 2>/dev/null)"
  check remove-a-name-with-a-space-and-braces-goes-as-one-word "remove {3B0E-AA} (2)" \
    "$(rm -f "$T/menu.log"; PATH=$UPATH "$OA" --remove-exe-program '{3B0E-AA}' >/dev/null 2>&1; sed -n 1p "$T/menu.log")"
  check remove-a-name-with-a-space-goes-as-one-word "remove Some Program 2 (2)" \
    "$(rm -f "$T/menu.log"; PATH=$UPATH "$OA" --remove-exe-program 'Some Program 2' >/dev/null 2>&1; sed -n 1p "$T/menu.log")"
  for _given in 2 4 5 6; do
    echo "$_given" > "$T/remove-code"
    rm -f "$T/menu.log"
    PATH=$UPATH "$OA" --remove-exe-program 7-Zip >/dev/null 2>&1; rc=$?
    check "remove-passes-on-the-code-$_given" "$_given $(printf 'remove 7-Zip (2)\nupdate --notify')" "$rc $(cat "$T/menu.log" 2>/dev/null)"
  done
  rm -f "$T/remove-code"
  # a dry run says what would be done, and takes nothing away, asks nothing of the drive
  rm -f "$T/menu.log"
  check remove-dry-run-says-the-command "personal-os-pc-menu remove '7-Zip'" "$(PATH=$UPATH "$OA" --dry-run --remove-exe-program 7-Zip 2>&1)"
  check remove-dry-run-takes-nothing-away "" "$(cat "$T/menu.log" 2>/dev/null)"
  # what is refused before anything is asked of the menu program
  check remove-a-file-too 2 "$(code env PATH="$UPATH" "$OA" --remove-exe-program 7-Zip "$T/app.exe")"
  check remove-extra-words-too 2 "$(code env PATH="$UPATH" "$OA" --remove-exe-program 7-Zip /S)"
  check remove-and-uninstall-together 2 "$(code env PATH="$UPATH" "$OA" --remove-exe-program 7-Zip --uninstall 7-Zip)"
  check remove-no-name 2 "$(code env PATH="$UPATH" "$OA" --remove-exe-program)"
  check remove-as-root 6 "$(code env PATH="$UPATH" PERSONAL_OS_TEST_UID=0 "$OA" --remove-exe-program 7-Zip)"
  check remove-without-a-home 2 "$(code env -u HOME PATH="$UPATH" "$OA" --remove-exe-program 7-Zip)"
  check remove-without-the-menu-program 3 "$(code env PATH="$UW:$WITH" "$OA" --remove-exe-program 7-Zip)"
  check remove-refusals-ask-the-menu-program-for-nothing "" "$(cat "$T/menu.log" 2>/dev/null)"
  # the drive is taken by a program that runs: without --replace the words and nothing removed; with it the program is stopped first
  start_holder tray.exe
  rm -f "$T/menu.log" "$T/pcdrive.log"
  out=$(PATH=$PD:$UPATH "$OA" --remove-exe-program 7-Zip 2>&1); rc=$?
  check remove-with-a-running-program-is-turned-away 5 "$rc"
  case $out in
    *"Another PC program is still running in your .exe drive"*"tray.exe"*"Run this again with --replace to stop them first."*) check remove-says-what-runs ok ok ;;
    *) check remove-says-what-runs "the busy words" "$out" ;;
  esac
  check remove-with-a-running-program-nothing-was-removed-or-stopped "" "$(cat "$T/menu.log" 2>/dev/null)$(cat "$T/pcdrive.log" 2>/dev/null)"
  out=$(PATH=$PD:$UPATH "$OA" --replace --remove-exe-program 7-Zip 2>&1); rc=$?
  check remove-replace-ends-well 0 "$rc"
  check remove-replace-stops-the-running-program "stop" "$(cat "$T/pcdrive.log" 2>/dev/null)"
  check remove-replace-then-removes "remove 7-Zip (2)" "$(sed -n 1p "$T/menu.log" 2>/dev/null)"
  end_holder
  # they cannot be stopped: nothing is removed
  start_holder tray.exe
  : > "$T/stop-does-nothing"
  rm -f "$T/menu.log" "$T/pcdrive.log"
  out=$(PATH=$PD:$UPATH "$OA" --replace --remove-exe-program 7-Zip 2>&1); rc=$?
  check remove-cannot-stop-exit 5 "$rc"
  case $out in
    *"could not be stopped. Restart the computer and try again."*) check remove-cannot-stop-says ok ok ;;
    *) check remove-cannot-stop-says "that they could not be stopped" "$out" ;;
  esac
  check remove-cannot-stop-removes-nothing "" "$(cat "$T/menu.log" 2>/dev/null)"
  end_holder
  # the sandbox of a program that has just ended is on its way out (no program that a person started runs in it): the program is taken
  # away when it has ended, not turned away
  start_short_holder 2
  rm -f "$T/menu.log" "$T/pcdrive.log"
  t0=$(date +%s)
  out=$(PERSONAL_OS_SETTLE=50 PATH=$PD:$UPATH "$OA" --remove-exe-program 7-Zip 2>&1); rc=$?
  t1=$(date +%s)
  check remove-waits-for-the-end-of-the-sandbox-exit 0 "$rc"
  check remove-waits-and-then-removes "remove 7-Zip (2)" "$(sed -n 1p "$T/menu.log" 2>/dev/null)"
  check remove-waited-for-the-end-of-the-sandbox no "$(kill -0 "$HOLDER" 2>/dev/null && echo yes || echo no)"
  check remove-waited-and-stopped-nothing "" "$(cat "$T/pcdrive.log" 2>/dev/null)"
  check remove-did-not-wait-long yes "$([ $((t1 - t0)) -le 8 ] && echo yes || echo no)"
  wait "$HOLDER" 2>/dev/null; rm -f "$T/holder.pid"
  rm -f "$T/stop-does-nothing" "$T/sandbox.log" "$T/pcdrive.log" "$T/menu.log" "$T/uninstall-wine.log"

  # a program that is refused at the very moment (another one took the drive after the look): it is not the program's fault
  cat > "$FAKE/wine" <<EOT
#!/bin/sh
sh -c 'exec 9>>"\$1"; flock -n 9 || exit 1; exec sleep 3' sh "$LOCK" >/dev/null 2>&1 &
sleep 0.5
exit 5
EOT
  chmod +x "$FAKE/wine"
  out=$(PATH=$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" 2>&1); rc=$?
  check drive-taken-at-the-moment-code-is-passed-on 5 "$rc"
  case $out in *"Another PC program is still running in your .exe drive"*"say yes to stopping it"*) check drive-taken-at-the-moment-says ok ok ;; *) check drive-taken-at-the-moment-says "that the drive is taken" "$out" ;; esac
  case $out in *"ended after"*) check drive-taken-at-the-moment-does-not-blame-the-program "no blame" "$out" ;; *) check drive-taken-at-the-moment-does-not-blame-the-program ok ok ;; esac
  # wait until that stand-in's lock is gone, then: the same code 5 with nobody holding the drive is the program's own
  n=0; while [ "$n" -lt 100 ] && ( exec 8>>"$LOCK"; ! flock -n 8 ); do sleep 0.1; n=$((n + 1)); done
  rm -f "$FAKE/wine"
  printf '#!/bin/sh\nexit 5\n' > "$FAKE/wine"; chmod +x "$FAKE/wine"
  out=$(PATH=$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" 2>&1)
  case $out in *"app.exe ended after "*"with the code 5."*) check code-5-with-a-free-drive-keeps-the-old-words ok ok ;; *) check code-5-with-a-free-drive-keeps-the-old-words "the old words" "$out" ;; esac
  printf '#!/bin/sh\nprintf "%%s\\n" "$*" > "%s/wine.log"\n' "$T" > "$FAKE/wine"; chmod +x "$FAKE/wine"
fi

# ---- what a run says is kept, and a program that stops at once says why ------------------------------------------
# From a double-click there is no terminal for what a program says on its error channel: Wine's errors, the sandbox's
# refusals. The first part of it is kept in a file (state folder, only for the person) and the last lines of it are
# added to the window that says that a program stopped, in the words of this system.
RL=$HOME/.local/state/personal-os
rm -rf "$RL" "$T/winedebug.log"
printf '#!/bin/sh\nprintf "%%s" "${WINEDEBUG:-unset}" > "%s/winedebug.log"\n' "$T" > "$FAKE/wine"
PERSONAL_OS_RUNLOG=1 PATH=$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" >/dev/null 2>&1
check runlog-wine-keeps-its-errors-only "fixme-all" "$(cat "$T/winedebug.log")"
PERSONAL_OS_RUNLOG=1 PATH=$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo WINEDEBUG=+relay "$OA" "$T/app.exe" >/dev/null 2>&1
check runlog-wine-notes-when-asked "+relay" "$(cat "$T/winedebug.log")"
check runlog-the-folder-is-the-persons-own 700 "$(stat -c %a "$RL" 2>/dev/null)"
check runlog-the-file-is-the-persons-own 600 "$(stat -c %a "$RL/open-app.log" 2>/dev/null)"
pipes=0; for f in "$RL"/*.pipe; do [ -e "$f" ] && pipes=$((pipes + 1)); done
check runlog-no-pipe-is-left 0 "$pipes"
check runlog-nothing-else-is-left "open-app.log" "$(ls "$RL" 2>/dev/null | tr '\n' ' ' | sed 's/ $//')"
# off: nothing is written, and Wine is quiet as before
rm -rf "$RL" "$T/winedebug.log"
PERSONAL_OS_RUNLOG=0 PATH=$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" >/dev/null 2>&1
check runlog-off-writes-nothing no "$([ -e "$RL" ] && echo yes || echo no)"
check runlog-off-keeps-wine-quiet "-all" "$(cat "$T/winedebug.log")"
# a program that stops at once: the window says what the run said (errors only, in the words of this system)
cat > "$FAKE/wine" <<'EOT'
#!/bin/sh
echo "fixme:ntdll:NtQuerySomething stub" >&2
echo "wine: cannot find the file C:\\users\\x\\Foo.dll" >&2
echo "err:module:import_dll Library MSVCP140.dll (which is needed by Windows program app.exe) not found" >&2
exit 3
EOT
chmod +x "$FAKE/wine"
rm -f "$T/window.log"
PERSONAL_OS_RUNLOG=1 WAYLAND_DISPLAY=wayland-test PATH=$T/fake-window:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" >/dev/null 2>&1
win=$(cat "$T/window.log" 2>/dev/null)
case $win in *"What the system said: "*"err:module:import_dll Library MSVCP140.dll"*"not found"*) check runlog-window-says-what-the-run-said ok ok ;; *) check runlog-window-says-what-the-run-said "the last lines" "$win" ;; esac
case $win in *fixme*) check runlog-window-leaves-out-the-notes "no fixme lines" "$win" ;; *) check runlog-window-leaves-out-the-notes ok ok ;; esac
case $win in *indows*|*Wine*|*wine:*) check runlog-window-names-no-other-system "no names" "$win" ;; *) check runlog-window-names-no-other-system ok ok ;; esac
case $win in *"engine: cannot find the file"*) check runlog-window-uses-the-words-of-this-system ok ok ;; *) check runlog-window-uses-the-words-of-this-system "engine / PC" "$win" ;; esac
case $win in *"needed by PC program app.exe"*) check runlog-window-says-pc-for-the-other-system ok ok ;; *) check runlog-window-says-pc-for-the-other-system "PC program" "$win" ;; esac
case $win in *"ended after "*"with the code 3."*"What the system said: "*) check runlog-window-keeps-the-usual-words-first ok ok ;; *) check runlog-window-keeps-the-usual-words-first "usual words, then the lines" "$win" ;; esac
# nothing was said: the usual window, as before
printf '#!/bin/sh\nexit 3\n' > "$FAKE/wine"; chmod +x "$FAKE/wine"
rm -f "$T/window.log"
PERSONAL_OS_RUNLOG=1 WAYLAND_DISPLAY=wayland-test PATH=$T/fake-window:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" >/dev/null 2>&1
case $(cat "$T/window.log" 2>/dev/null) in *"What the system said"*) check runlog-silent-run-adds-nothing "the usual window" "$(cat "$T/window.log")" ;; *"ended after "*) check runlog-silent-run-adds-nothing ok ok ;; *) check runlog-silent-run-adds-nothing "the usual window" "$(cat "$T/window.log" 2>/dev/null)" ;; esac
# a program that could not get a file it needs (the log that a big office program left on a real laptop): the lines that say
# which file come first, in plain words, and what the engine says about NTLM (nothing here uses it) does not push them out
cat > "$FAKE/wine" <<'EOT'
#!/bin/sh
printf '%s\n' '0358:err:module:import_dll Library kso.dll (which is needed by L"C:\\users\\darksoul\\AppData\\Local\\Kingsoft\\WPS Office\\12.1.0.29681\\office6\\ksomisc.exe") not found' >&2
printf '%s\n' '0358:err:module:loader_init Importing dlls for L"C:\\users\\darksoul\\AppData\\Local\\Kingsoft\\WPS Office\\12.1.0.29681\\office6\\ksomisc.exe" failed, status c0000135' >&2
printf '%s\n' '039c:err:winediag:ntlm_check_version ntlm_auth was not found. Make sure that ntlm_auth >= 3.0.25 is in your path. Usually, you can find it in the winbind package of your distribution.' >&2
printf '%s\n' '039c:err:ntlm:ntlm_LsaApInitializePackage no NTLM support, expect problems' >&2
exit 1
EOT
chmod +x "$FAKE/wine"
rm -f "$T/window.log"
PERSONAL_OS_RUNLOG=1 WAYLAND_DISPLAY=wayland-test PATH=$T/fake-window:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" >/dev/null 2>&1
win=$(cat "$T/window.log" 2>/dev/null)
case $win in *"What the system said: err:module:import_dll Library kso.dll (which is needed by ksomisc.exe) not found | err:module:loader_init Importing dlls for ksomisc.exe failed, status c0000135"*) check cause-the-missing-file-and-the-engines-words ok ok ;; *) check cause-the-missing-file-and-the-engines-words "the cause, then the engine's own words" "$win" ;; esac
case $win in *[Nn][Tt][Ll][Mm]*|*ntlm_auth*) check cause-ntlm-notes-do-not-push-it-out "no NTLM lines" "$win" ;; *) check cause-ntlm-notes-do-not-push-it-out ok ok ;; esac
case $win in *darksoul*|*Kingsoft*|*'??'*|*'L?'*|*0358*|*039c*) check cause-the-long-place-is-cut-to-the-name "the name only" "$win" ;; *) check cause-the-long-place-is-cut-to-the-name ok ok ;; esac
case $win in *"The program needs a file that is missing or cannot be used: kso.dll. If it was installed here before"*"Reset .exe drive"*"installed again)."*) check cause-says-it-in-plain-words ok ok ;; *) check cause-says-it-in-plain-words "plain words and the way out" "$win" ;; esac
case $win in *"Some PC programs cannot"*|*"driver of their own"*) check cause-leaves-out-the-words-about-disks "no words about disks" "$win" ;; *) check cause-leaves-out-the-words-about-disks ok ok ;; esac
case $win in *"ended after "*"with the code 1."*"The program needs a file"*"What the system said: "*) check cause-keeps-the-order-of-the-window ok ok ;; *) check cause-keeps-the-order-of-the-window "usual words, the file, the lines" "$win" ;; esac
# several files, and a file that is there but could not be used: up to three are named
cat > "$FAKE/wine" <<'EOT'
#!/bin/sh
printf '%s\n' '0024:err:module:import_dll Library one.dll (which is needed by L"C:\\a\\b.exe") not found' >&2
printf '%s\n' '0024:err:module:import_dll Library two.dll (which is needed by L"C:\\a\\b.exe") not found' >&2
printf '%s\n' '0024:err:module:import_dll Loading library three.dll (which is needed by L"C:\\a\\b.exe") failed (error c000007b).' >&2
printf '%s\n' '0024:err:module:import_dll Library four.dll (which is needed by L"C:\\a\\b.exe") not found' >&2
exit 1
EOT
rm -f "$T/window.log"
PERSONAL_OS_RUNLOG=1 WAYLAND_DISPLAY=wayland-test PATH=$T/fake-window:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" >/dev/null 2>&1
win=$(cat "$T/window.log" 2>/dev/null)
case $win in *"cannot be used: one.dll, two.dll, three.dll. "*) check cause-names-up-to-three-files ok ok ;; *) check cause-names-up-to-three-files "one.dll, two.dll, three.dll" "$win" ;; esac
case $win in *four.dll.\ *|*"used: one.dll, two.dll, three.dll, four.dll"*) check cause-names-no-fourth-file "three names" "$win" ;; *) check cause-names-no-fourth-file ok ok ;; esac
# a program made with .NET: the engine here does not carry that, and the window says so instead of the disks and the drivers
printf '#!/bin/sh\nprintf "%%s\\n" '"'"'0024:err:module:import_dll Library mscoree.dll (which is needed by L"C:\\\\a\\\\net.exe") not found'"'"' >&2\nexit 1\n' > "$FAKE/wine"; chmod +x "$FAKE/wine"
rm -f "$T/window.log"
PERSONAL_OS_RUNLOG=1 WAYLAND_DISPLAY=wayland-test PATH=$T/fake-window:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" >/dev/null 2>&1
win=$(cat "$T/window.log" 2>/dev/null)
case $win in *"made with .NET, which this system does not carry yet"*) check cause-dotnet-is-said-in-plain-words ok ok ;; *) check cause-dotnet-is-said-in-plain-words "made with .NET" "$win" ;; esac
case $win in *"Reset .exe drive"*|*"Some PC programs cannot"*) check cause-dotnet-has-no-reset-advice "no reset, no disk words" "$win" ;; *) check cause-dotnet-has-no-reset-advice ok ok ;; esac
# the cause is shown even when much is said after it
cat > "$FAKE/wine" <<'EOT'
#!/bin/sh
i=0; while [ "$i" -lt 12 ]; do printf '%s\n' "err:test:before $i" >&2; i=$((i + 1)); done
printf '%s\n' '0024:err:module:import_dll Library middle.dll (which is needed by L"C:\\a\\b.exe") not found' >&2
i=0; while [ "$i" -lt 12 ]; do printf '%s\n' "err:test:after $i" >&2; i=$((i + 1)); done
exit 1
EOT
rm -f "$T/window.log"
PERSONAL_OS_RUNLOG=1 WAYLAND_DISPLAY=wayland-test PATH=$T/fake-window:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" >/dev/null 2>&1
win=$(cat "$T/window.log" 2>/dev/null)
case $win in *"What the system said: err:module:import_dll Library middle.dll (which is needed by b.exe) not found | err:test:after 10 | err:test:after 11"*) check cause-comes-first-wherever-it-was-said ok ok ;; *) check cause-comes-first-wherever-it-was-said "the cause, then the last two lines" "$win" ;; esac
case $win in *"err:test:before"*) check cause-leaves-out-what-came-before "no early lines" "$win" ;; *) check cause-leaves-out-what-came-before ok ok ;; esac
# the notes of the engine keep out of the window also with the number of the thread in front of them; a window of nothing but NTLM is the usual one
cat > "$FAKE/wine" <<'EOT'
#!/bin/sh
printf '%s\n' '0024:fixme:ntdll:NtQuerySomething stub' >&2
printf '%s\n' '0024:err:test:something real' >&2
printf '%s\n' '039c:err:ntlm:ntlm_LsaApInitializePackage no NTLM support, expect problems' >&2
exit 1
EOT
rm -f "$T/window.log"
PERSONAL_OS_RUNLOG=1 WAYLAND_DISPLAY=wayland-test PATH=$T/fake-window:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" >/dev/null 2>&1
win=$(cat "$T/window.log" 2>/dev/null)
case $win in *fixme*|*NtQuery*) check cause-notes-with-a-thread-number-are-left-out "no fixme lines" "$win" ;; *) check cause-notes-with-a-thread-number-are-left-out ok ok ;; esac
case $win in *"What the system said: err:test:something real"*) check cause-without-a-missing-file-shows-the-last-lines ok ok ;; *) check cause-without-a-missing-file-shows-the-last-lines "err:test:something real" "$win" ;; esac
case $win in *"Some PC programs cannot"*) check cause-without-a-missing-file-keeps-the-old-words ok ok ;; *) check cause-without-a-missing-file-keeps-the-old-words "the usual words" "$win" ;; esac
cat > "$FAKE/wine" <<'EOT'
#!/bin/sh
printf '%s\n' '039c:err:winediag:ntlm_check_version ntlm_auth was not found. Make sure that ntlm_auth >= 3.0.25 is in your path.' >&2
printf '%s\n' '039c:err:ntlm:ntlm_LsaApInitializePackage no NTLM support, expect problems' >&2
exit 1
EOT
rm -f "$T/window.log"
PERSONAL_OS_RUNLOG=1 WAYLAND_DISPLAY=wayland-test PATH=$T/fake-window:$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" >/dev/null 2>&1
case $(cat "$T/window.log" 2>/dev/null) in *"What the system said"*) check cause-only-ntlm-adds-nothing "the usual window" "$(cat "$T/window.log")" ;; *"ended after "*) check cause-only-ntlm-adds-nothing ok ok ;; *) check cause-only-ntlm-adds-nothing "the usual window" "$(cat "$T/window.log" 2>/dev/null)" ;; esac
# a program that says a great deal is neither stopped nor lets the file grow without end
cat > "$FAKE/wine" <<'EOT'
#!/bin/sh
i=0; while [ "$i" -lt 3000 ]; do echo "err:test:flood this line is long enough to fill the pipe quickly, number $i, 0123456789012345678901234567890123456789012345678901234567890123456789" >&2; i=$((i + 1)); done
exit 0
EOT
chmod +x "$FAKE/wine"
rm -rf "$RL"
start=$(date +%s)
PERSONAL_OS_RUNLOG=1 PATH=$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo timeout 40 "$OA" "$T/app.exe" >/dev/null 2>&1; rc=$?
check runlog-flood-does-not-stop-the-program 0 "$rc"
check runlog-flood-is-quick yes "$([ $(( $(date +%s) - start )) -le 8 ] && echo yes || echo no)"
n=0; while [ "$n" -lt 30 ] && [ "$(wc -c < "$RL/open-app.log" 2>/dev/null || echo 0)" -lt 30000 ]; do sleep 0.1; n=$((n + 1)); done
check runlog-flood-file-is-capped 30000 "$(wc -c < "$RL/open-app.log" 2>/dev/null)"
# a program that leaves something running in the background (the usual case): the run is over when the program is,
# and what is left holds nothing that the caller waits for
cat > "$FAKE/wine" <<'EOT'
#!/bin/sh
sleep 6 >/dev/null &
echo "err:test:started a helper" >&2
exit 0
EOT
chmod +x "$FAKE/wine"
rm -rf "$RL"
start=$(date +%s)
out=$(PERSONAL_OS_RUNLOG=1 PATH=$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" 2>&1); rc=$?
check runlog-background-helper-exit 0 "$rc"
check runlog-background-helper-is-not-waited-for yes "$([ $(( $(date +%s) - start )) -le 4 ] && echo yes || echo no)"
# the state folder cannot be made: the run goes on without a file
rm -rf "$HOME/.local/state"; mkdir -p "$HOME/.local"; : > "$HOME/.local/state"
printf '#!/bin/sh\nprintf "%%s" "${WINEDEBUG:-unset}" > "%s/winedebug.log"\nexit 0\n' "$T" > "$FAKE/wine"; chmod +x "$FAKE/wine"
rm -f "$T/winedebug.log"
PERSONAL_OS_RUNLOG=1 PATH=$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" >/dev/null 2>&1; rc=$?
check runlog-no-folder-the-program-still-runs 0 "$rc"
check runlog-no-folder-wine-is-quiet "-all" "$(cat "$T/winedebug.log" 2>/dev/null)"
rm -f "$HOME/.local/state"
printf '#!/bin/sh\nprintf "%%s\\n" "$*" > "%s/wine.log"\n' "$T" > "$FAKE/wine"; chmod +x "$FAKE/wine"

# ---- a kind of app that is switched off is not used -----------------------------
OFFROOT=$T/offroot
mkdir -p "$OFFROOT/var/lib/personal-os/modules"
echo off > "$OFFROOT/var/lib/personal-os/modules/exe"
rm -f "$T/wine.log"
out=$(PATH=$WITH PERSONAL_OS_ROOT=$OFFROOT PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" 2>&1)
check off-exit 3 "$?"
case $out in *".exe layer is switched off. Turn it on in Settings, under Apps"*) check off-says ok ok ;; *) check off-says "switched off" "$out" ;; esac
check off-no-run no "$([ -e "$T/wine.log" ] && echo yes || echo no)"
check off-dry-run 3 "$(code env PATH="$WITH" PERSONAL_OS_ROOT="$OFFROOT" "$OA" --dry-run "$T/app.exe")"
check off-prepare 3 "$(code env PATH="$WITH" PERSONAL_OS_ROOT="$OFFROOT" "$OA" --prepare-exe)"
echo on > "$OFFROOT/var/lib/personal-os/modules/exe"
check on-again-runs 0 "$(code env PATH="$WITH" PERSONAL_OS_ROOT="$OFFROOT" PERSONAL_OS_MEMINFO="$T/ok-meminfo" "$OA" "$T/app.exe")"
# other kinds are not touched by the Windows switch
echo off > "$OFFROOT/var/lib/personal-os/modules/exe"
check off-windows-leaves-mac 0 "$(code env PATH="$WITH" PERSONAL_OS_ROOT="$OFFROOT" "$OA" "$T/macprog")"
check off-windows-leaves-linux 0 "$(code env PATH="$WITH" PERSONAL_OS_ROOT="$OFFROOT" "$OA" --dry-run "$T/prog")"

# ---- started from the file manager: windows instead of messages --------------------
# (PERSONAL_OS_WINDOW=1 stands for "no terminal"; the stand-in for Settings
# writes down how it was called and answers as told.)
WIN=$T/fake-window
mkdir -p "$WIN"
cp "$FAKE"/* "$WIN/"
printf '#!/bin/sh\nprintf "%%s\\n" "$*" > "%s/settings.log"\nexit "$(cat "%s/settings-answer" 2>/dev/null || echo 0)"\n' "$T" "$T" > "$WIN/personal-os-settings"
chmod +x "$WIN/personal-os-settings"
WITHWIN="$WIN:/usr/bin:/bin"
rm -f "$T/settings.log" "$T/wine.log"
PATH=$WITHWIN PERSONAL_OS_WINDOW=1 DISPLAY=:0 PERSONAL_OS_ROOT=$OFFROOT PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" >/dev/null 2>&1
check window-off-opens-settings "apps --want exe --file $T/app.exe" "$(cat "$T/settings.log" 2>/dev/null)"
check window-off-no-run no "$([ -e "$T/wine.log" ] && echo yes || echo no)"
# memory is short: a question; "start anyway" starts, anything else does not
rm -f "$T/settings.log" "$T/wine.log"; echo 0 > "$T/settings-answer"
PATH=$WITHWIN PERSONAL_OS_WINDOW=1 DISPLAY=:0 PERSONAL_OS_MEMINFO=$T/low-meminfo "$OA" "$T/app.exe" >/dev/null 2>&1
check window-low-memory-asks 0 "$?"
case $(cat "$T/settings.log" 2>/dev/null) in
  "ask --warning --title Memory is short --text Only "*" MB of memory is free"*"may become slow, or hang"*"--ok Start anyway --cancel Do not start") check window-low-memory-words ok ok ;;
  *) check window-low-memory-words "the question" "$(cat "$T/settings.log" 2>/dev/null)" ;;
esac
check window-low-memory-yes-runs "$T/app.exe" "$(cat "$T/wine.log" 2>/dev/null)"
rm -f "$T/wine.log"; echo 1 > "$T/settings-answer"
check window-low-memory-no 5 "$(code env PATH="$WITHWIN" PERSONAL_OS_WINDOW=1 DISPLAY=:0 PERSONAL_OS_MEMINFO="$T/low-meminfo" "$OA" "$T/app.exe")"
check window-low-memory-no-run no "$([ -e "$T/wine.log" ] && echo yes || echo no)"
# with a terminal, or without a desktop, it stays a message
rm -f "$T/settings.log"
check terminal-stays-message 5 "$(code env PATH="$WITHWIN" PERSONAL_OS_NO_WINDOW=1 DISPLAY=:0 PERSONAL_OS_MEMINFO="$T/low-meminfo" "$OA" "$T/app.exe")"
check no-desktop-stays-message 5 "$(code env -u DISPLAY -u WAYLAND_DISPLAY PATH="$WITHWIN" PERSONAL_OS_WINDOW=1 PERSONAL_OS_MEMINFO="$T/low-meminfo" "$OA" "$T/app.exe")"
check no-window-was-asked no "$([ -e "$T/settings.log" ] && echo yes || echo no)"

# ---- every way of failing says so in a window; the first drive has a waiting window --------------
# (Started from the file manager the message would be printed where nobody reads it: a double-click
# that cannot work looked as if nothing had happened at all. This stand-in for Settings adds every
# call to one list, so that more than one window can be told apart.)
WIN2=$T/fake-window2
mkdir -p "$WIN2"
cp "$FAKE"/* "$WIN2/"
printf '#!/bin/sh\nprintf "%%s\\n" "$*" >> "%s/settings-all.log"\nexit 0\n' "$T" > "$WIN2/personal-os-settings"
printf '#!/bin/sh\nprintf "%%s\\n" "$*" >> "%s/notify.log"\n' "$T" > "$WIN2/notify-send"
chmod +x "$WIN2/personal-os-settings" "$WIN2/notify-send"
WITHWIN2="$WIN2:/usr/bin:/bin"
ONLYSET=$T/only-settings
mkdir -p "$ONLYSET"
cp "$WIN2/personal-os-settings" "$ONLYSET/"
ONLYSETPATH="$ONLYSET:/usr/bin:/bin"
win() { PERSONAL_OS_WINDOW=1 DISPLAY=:0 PERSONAL_OS_MEMINFO=$T/ok-meminfo "$@" >/dev/null 2>&1; echo $?; }
shown() { cat "$T/settings-all.log" 2>/dev/null; }
reset_win() { rm -f "$T/settings-all.log" "$T/notify.log" "$T/wineboot.log" "$T/wine.log"; rm -rf "$HOME/.local/share/personal-os/wine"; }

reset_win
check win-nofile-exit 2 "$(win env PATH="$WITHWIN2" "$OA" "$T/not-here.exe")"
case $(shown) in
  "ask --title This could not be opened --text no such file: "*"not-here.exe --ok OK --cancel ") check win-nofile-words ok ok ;;
  *) check win-nofile-words "a window that says the file is missing" "$(shown)" ;;
esac
reset_win
check win-unknown-exit 4 "$(win env PATH="$WITHWIN2" "$OA" "$T/notes.txt")"
case $(shown) in
  "ask --title This could not be opened --text This file type is not recognised. --ok OK --cancel ") check win-unknown-words ok ok ;;
  *) check win-unknown-words "a window that says the type is not recognised" "$(shown)" ;;
esac
reset_win
check win-old-dos-exit 4 "$(win env PATH="$WITHWIN2" "$OA" "$T/fake.exe")"
case $(shown) in
  *"very old DOS or 16-bit PC program, or a damaged download"*" --ok OK --cancel ") check win-old-dos-words ok ok ;;
  *) check win-old-dos-words "the DOS note in a window" "$(shown)" ;;
esac
reset_win
check win-not-executable-exit 4 "$(chmod -x "$T/prog"; win env PATH="$WITHWIN2" "$OA" "$T/prog")"
case $(shown) in
  *"is not marked as executable. Run: chmod +x"*) check win-not-executable-words ok ok ;;
  *) check win-not-executable-words "the chmod note in a window" "$(shown)" ;;
esac
chmod +x "$T/prog"
reset_win
# a layer that is not there (or off): the page of Settings where it is turned on, with the file in hand
check win-no-layer-exit 0 "$(win env PATH="$ONLYSETPATH" "$OA" "$T/macprog")"
check win-no-layer-words "apps --want apple --file $T/macprog" "$(shown)"
# a plain program that is missing (not a layer): the window that says so
reset_win
check win-no-flatpak-exit 3 "$(win env PATH="$ONLYSETPATH" "$OA" "$T/thing.flatpakref")"
case $(shown) in
  "ask --title This could not be opened --text the Flatpak is not installed. --ok OK --cancel ") check win-no-flatpak-words ok ok ;;
  *) check win-no-flatpak-words "a window that says Flatpak is missing" "$(shown)" ;;
esac
reset_win
check win-root-exit 6 "$(win env PERSONAL_OS_TEST_UID=0 PATH="$WITHWIN2" "$OA" "$T/app.exe")"
case $(shown) in
  *"refusing to run programs as root"*) check win-root-words ok ok ;;
  *) check win-root-words "the root refusal in a window" "$(shown)" ;;
esac
# a drive that cannot be made: told in a window, after the waiting window
reset_win
: > "$T/wineboot-fails"
check win-drive-fails-exit 5 "$(win env PATH="$WITHWIN2" "$OA" "$T/app.exe")"
rm -f "$T/wineboot-fails"
case $(shown) in
  "busy --title Setting up PC programs --text "*"takes about a minute or two"*" --seconds 900"*"ask --title This could not be opened --text the .exe drive could not be set up (wineboot ended with status 1)."*) check win-drive-fails-words ok ok ;;
  *) check win-drive-fails-words "the waiting window, then the failure" "$(shown)" ;;
esac
check win-drive-fails-not-run no "$([ -e "$T/wine.log" ] && echo yes || echo no)"
# the window of a drive that cannot be made has the button that finds out why (the other windows that say that a file cannot be
# opened do not: the check has nothing to say about a missing file)
case $(shown) in
  *"ask --title This could not be opened --text the .exe drive could not be set up"*"--ok OK --cancel  --extra Find out why"*) check win-drive-fails-has-find-out-why ok ok ;;
  *) check win-drive-fails-has-find-out-why "the third button" "$(shown)" ;;
esac
# the first time: a waiting window while the drive is made, then the program is started
reset_win
check win-first-time-exit 0 "$(win env PATH="$WITHWIN2" "$OA" "$T/app.exe")"
case $(shown) in
  "busy --title Setting up PC programs --text Your own drive for .exe programs is being made."*" --seconds 900") check win-first-time-busy ok ok ;;
  *) check win-first-time-busy "only the waiting window" "$(shown)" ;;
esac
check win-first-time-runs "$T/app.exe" "$(cat "$T/wine.log" 2>/dev/null)"
check win-notice "--app-name=open-app --icon=personal-os-settings Opening a PC program It can take a few seconds to start." "$(head -n 1 "$T/notify.log" 2>/dev/null)"
# the second time the drive exists: neither a waiting window nor an error window, but the notice
rm -f "$T/settings-all.log" "$T/notify.log" "$T/wine.log"
check win-second-time-exit 0 "$(win env PATH="$WITHWIN2" "$OA" "$T/app.exe")"
check win-second-time-no-window no "$([ -s "$T/settings-all.log" ] && echo yes || echo no)"
check win-second-time-runs "$T/app.exe" "$(cat "$T/wine.log" 2>/dev/null)"
# a terminal, a dry run: no window, no notice
reset_win
check win-terminal-exit 2 "$(code env PERSONAL_OS_NO_WINDOW=1 DISPLAY=:0 PATH="$WITHWIN2" "$OA" "$T/not-here.exe")"
check win-dry-exit 4 "$(code env PERSONAL_OS_WINDOW=1 DISPLAY=:0 PATH="$WITHWIN2" "$OA" --dry-run "$T/notes.txt")"
check win-terminal-dry-no-window no "$([ -s "$T/settings-all.log" ] && echo yes || echo no)"
check win-terminal-no-notice no "$([ -s "$T/notify.log" ] && echo yes || echo no)"
reset_win

# ---- words after the file go to the program; a file that starts with a dash -------------------------
check words-exe "$SB --ro '$T/app.exe' -- wine '$T/app.exe' '/S' 'two words'" "$(dry "$T/app.exe" /S "two words")"
check words-exe-dash "$SB --ro '$T/app.exe' -- wine '$T/app.exe' '-x' '--flag=1'" "$(dry "$T/app.exe" -x --flag=1)"
check words-after-dashes "$SB --ro '$T/app.exe' -- wine '$T/app.exe' '--dry-run'" "$(dry -- "$T/app.exe" --dry-run)"
check words-native "'$T/prog' 'a' 'b c'" "$(dry "$T/prog" a "b c")"
check words-quoted "$SB --ro '$T/app.exe' -- wine '$T/app.exe' '\$(touch pwned) ; x' '\\'" "$(dry "$T/app.exe" '$(touch pwned) ; x' '\')"
check words-option-first-still-an-error 2 "$(code env PATH="$WITH" "$OA" --nope "$T/app.exe" /S)"
cp "$T/app.exe" "$T/-dash.exe"
check file-with-dash "$SB --ro '$T/-dash.exe' -- wine '$T/-dash.exe'" "$(cd "$T" && PATH=$WITH "$OA" --dry-run -- -dash.exe 2>&1)"
rm -f "$T/-dash.exe"
# ---- hostile file names ----------------------------------------------------
# A file name must never be run as a command. The fake Wine writes the first
# argument it receives, exactly, and the payloads try to create files named
# pwned1..3 in the folder the test runs in.
FAKE2=$T/fake2
mkdir -p "$FAKE2" "$T/work"
printf '#!/bin/sh\nprintf "%%s" "$1" > "%s/wine-arg.log"\nprintf "%%s" "$#" > "%s/wine-argc.log"\n' "$T" "$T" > "$FAKE2/wine"
chmod +x "$FAKE2/wine"
mkfake_sandbox "$FAKE2"
WITH2="$FAKE2:/usr/bin:/bin"

# the words reach the program as separate words, and are never run
mkdir -p "$T/work2"
check words-run-exit 0 "$(cd "$T/work2" && code env PATH="$WITH2" "$OA" "$T/app.exe" '$(touch pwned1)' '`touch pwned2`' ';touch pwned3')"
check words-run-count 4 "$(cat "$T/wine-argc.log" 2>/dev/null)"
check words-run-nothing-made "" "$(ls "$T/work2")"


hostile() { # label, file name
  label=$1
  name=$2
  path=$T/work/$name
  cp "$T/app.exe" "$path"
  rm -f "$T/wine-arg.log" "$T/wine-argc.log"
  (cd "$T/work" && PATH=$WITH2 PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$path" >/dev/null 2>&1)
  printf '%s' "$path" > "$T/expected-arg"
  if cmp -s "$T/expected-arg" "$T/wine-arg.log"; then got=exact; else got=different; fi
  check "hostile-$label-arg" exact "$got"
  check "hostile-$label-argc" 1 "$(cat "$T/wine-argc.log" 2>/dev/null)"
  rm -f "$path"
}
hostile space      'a b.exe'
hostile squote     "it's.exe"
hostile dquote     'q"d.exe'
hostile dollar     '$(touch pwned1).exe'
hostile backtick   '`touch pwned2`.exe'
hostile semicolon  'x;touch pwned3;.exe'
hostile glob       'g*?[x].exe'
hostile backslash  'back\slash.exe'
hostile newline    'new
line.exe'
n=0
for f in "$T/work"/pwned*; do [ -e "$f" ] && n=$((n + 1)); done
check hostile-nothing-ran 0 "$n"

# a name that starts with a dash must not be taken for an option
mkdir -p "$T/dash"
cp "$T/app.exe" "$T/dash/-dash.exe"
rm -f "$T/wine-arg.log"
(cd "$T/dash" && PATH=$WITH2 PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" -- -dash.exe >/dev/null 2>&1)
check hostile-leading-dash "$T/dash/-dash.exe" "$(cat "$T/wine-arg.log" 2>/dev/null)"

# A program installed inside the .exe drive is not shared a second time
# (a read-only copy of its own file would stop it updating or removing itself).
DRV=$HOME/.local/share/personal-os/wine/default
mkdir -p "$DRV/drive_c/Program Files/App"
cp "$T/app.exe" "$DRV/drive_c/Program Files/App/app.exe"
check cmd-exe-inside-drive \
  "personal-os-sandbox --wineprefix '$DRV' -- wine '$DRV/drive_c/Program Files/App/app.exe'" \
  "$(dry "$DRV/drive_c/Program Files/App/app.exe")"
case $(dry "$T/app.exe") in
  *" --ro '$T/app.exe' -- wine '$T/app.exe'") check cmd-exe-outside-drive-read-only yes yes ;;
  *) check cmd-exe-outside-drive-read-only yes "no: $(dry "$T/app.exe")" ;;
esac

# ---- wrappers --------------------------------------------------------------
BIN=$HERE/../bin
mkdir -p "$T/proj"
rm -f "$T/sandbox.log"
(cd "$T/proj" && PATH=$WITH "$BIN/exe-prompt" /c dir)
check wrap-cmd "cmd /c dir" "$(cat "$T/wine.log")"
check wrap-cmd-sandbox \
  "--wineprefix $HOME/.local/share/personal-os/wine/default --keep-terminal --share $T/proj -- wine cmd /c dir" \
  "$(cat "$T/sandbox.log")"
# started from the home folder: nothing of it is shared
rm -f "$T/sandbox.log"
(cd "$HOME" && PATH=$WITH "$BIN/exe-prompt" /c dir 2>/dev/null)
check wrap-cmd-home \
  "--wineprefix $HOME/.local/share/personal-os/wine/default --keep-terminal -- wine cmd /c dir" \
  "$(cat "$T/sandbox.log")"
# switched off on purpose
rm -f "$T/sandbox.log" "$T/wine.log"
(cd "$T/proj" && PERSONAL_OS_NO_SANDBOX=1 PATH=$WITH "$BIN/exe-prompt" /c dir 2>/dev/null)
check wrap-cmd-nosandbox "cmd /c dir" "$(cat "$T/wine.log")"
check wrap-cmd-nosandbox-direct "no" "$([ -e "$T/sandbox.log" ] && echo yes || echo no)"
check wrap-cmd-root 6 "$(code env PATH="$WITH" PERSONAL_OS_TEST_UID=0 "$BIN/exe-prompt")"
check wrap-cmd-no-sandbox-installed 3 "$(code env PATH="$WITH_NOSB" "$BIN/exe-prompt")"

PATH=$WITH "$BIN/apple-shell"
check wrap-mac "shell" "$(cat "$T/darling.log")"
# Waydroid opens its shell only for the administrator: the wrapper goes through sudo
printf '#!/bin/sh\nprintf "%%s\\n" "$*" > "%s/sudo.log"\nexec "$@"\n' "$T" > "$FAKE/sudo"
chmod +x "$FAKE/sudo"
rm -f "$T/waydroid.log" "$T/sudo.log"
PATH=$WITH "$BIN/phone-system" ls /sdcard
check wrap-android "shell ls /sdcard" "$(cat "$T/waydroid.log")"
check wrap-android-through-sudo "waydroid shell ls /sdcard" "$(cat "$T/sudo.log")"
rm -f "$T/waydroid.log" "$T/sudo.log"
PERSONAL_OS_TEST_UID=0 PATH=$WITH "$BIN/phone-system"
check wrap-android-as-root "shell" "$(cat "$T/waydroid.log")"
check wrap-android-as-root-no-sudo no "$([ -e "$T/sudo.log" ] && echo yes || echo no)"
rm -f "$FAKE/sudo"
if ! PATH=$WITHOUT command -v waydroid >/dev/null 2>&1; then
  check wrap-android-missing 3 "$(code env PATH="$WITHOUT" "$BIN/phone-system")"
fi
if ! PATH=$WITHOUT command -v wine >/dev/null 2>&1; then
  check wrap-cmd-missing 3 "$(code env PATH="$WITHOUT" "$BIN/exe-prompt")"
fi

# ---- Android: the system is started, the app installed, then opened --------------
# A made-up Waydroid that behaves like the real one in the ways open-app relies
# on: its session is up only after it was asked for, Android can list its apps
# a few looks later, and an installed app joins the list after that.
AND=$T/android-fake
AS=$T/android-state
mkdir -p "$AND"
cp "$FAKE/personal-os-sandbox" "$AND/"
cat > "$AND/waydroid" <<EOF
#!/bin/sh
S=$AS
echo "\$*" >> "\$S/calls"
case "\$1 \${2-}" in
  "status ")
    if [ -e "\$S/started" ]; then echo "Session:	RUNNING"; else echo "Session:	STOPPED"; fi ;;
  "session start")
    [ -e "\$S/never-starts" ] || : > "\$S/started" ;;
  "session stop")
    rm -f "\$S/started" ;;
  "app list")
    [ -e "\$S/started" ] || { echo "WayDroid session is stopped" >&2; exit 1; }
    n=\$(cat "\$S/looks" 2>/dev/null || echo 0)
    n=\$((n + 1))
    echo "\$n" > "\$S/looks"
    [ "\$n" -ge 3 ] || exit 0
    printf 'Name: Files\npackageName: com.android.documentsui\ncategories:\n'
    if [ -e "\$S/installed" ]; then cat "\$S/new-apps" 2>/dev/null; fi ;;
  "app install")
    [ -e "\$S/install-fails" ] && exit 1
    : > "\$S/installed" ;;
  "prop get")
    [ -e "\$S/started" ] || exit 1
    cat "\$S/own-windows" 2>/dev/null; echo ;;
  "prop set")
    [ -e "\$S/started" ] && [ ! -e "\$S/prop-fails" ] || exit 1
    # like the real one: Android can list its apps again only a few looks after the next start
    printf '%s' "\$4" > "\$S/own-windows"; rm -f "\$S/looks" ;;
esac
exit 0
EOF
chmod +x "$AND/waydroid"
WITHAND="$AND:/usr/bin:/bin"
# (a person who has used phone apps before: the choice about windows is made)
android_fresh() { rm -rf "$AS"; mkdir -p "$AS"; printf 'Name: Game\npackageName: org.example.game\n' > "$AS/new-apps"; printf true > "$AS/own-windows"; }
android_calls() { grep -v -e '^status' -e '^app list' -e '^prop get' "$AS/calls" 2>/dev/null | tr '\n' ';'; }
aopen() { env PATH="$WITHAND" PERSONAL_OS_NO_WINDOW=1 PERSONAL_OS_PHONE_STEP=0 PERSONAL_OS_MEMINFO="$T/ok-meminfo" "$@" "$OA" "$T/game.apk"; }

android_fresh
out=$(aopen 2>&1); rc=$?
check android-open-exit 0 "$rc"
check android-open-steps "session start;app install $T/game.apk;app launch org.example.game;" "$(android_calls)"
check_has() { if printf '%s\n' "$2" | grep -Eq -- "$3"; then PASS=$((PASS + 1)); else FAIL=$((FAIL + 1)); printf 'FAIL %s\n  wanted: %s\n  in: %s\n' "$1" "$3" "$2"; fi; }
check_has android-open-says-starting "$out" 'starting the phone system'
# the system is up already: it is not started a second time, and nothing is said about starting
: > "$AS/calls"; rm -f "$AS/installed"
out=$(aopen 2>&1)
check android-open-again-steps "app install $T/game.apk;app launch org.example.game;" "$(android_calls)"
check android-open-again-quiet "" "$out"
# the very first time for this person: each app gets a window of its own from
# now on, which counts from Android's next start, so it is started once more
android_fresh; rm -f "$AS/own-windows"
out=$(aopen 2>&1); rc=$?
check android-first-time "0|session start;prop set persist.waydroid.multi_windows true;session stop;session start;app install $T/game.apk;app launch org.example.game;|true" "$rc|$(android_calls)|$(cat "$AS/own-windows")"
# a person who chose the one big Android screen keeps it
android_fresh; printf false > "$AS/own-windows"
aopen >/dev/null 2>&1
check android-own-choice-kept "session start;app install $T/game.apk;app launch org.example.game;|false" "$(android_calls)|$(cat "$AS/own-windows")"
# the choice cannot be made (Android refuses): Android is not stopped for it, the app opens all the same
android_fresh; rm -f "$AS/own-windows"; : > "$AS/prop-fails"
aopen >/dev/null 2>&1
check android-choice-refused "session start;prop set persist.waydroid.multi_windows true;app install $T/game.apk;app launch org.example.game;" "$(android_calls)"
# with the program that gives every app a compartment of its own at hand,
# Android's session gets one too (and is not part of whichever app asked)
mkdir -p "$T/android-run"
cp "$AND/waydroid" "$AND/personal-os-sandbox" "$T/android-run/"
printf '#!/bin/sh\necho "in a compartment: $*" >> "%s/calls"\nexec "$@"\n' "$AS" > "$T/android-run/personal-os-run"
chmod +x "$T/android-run/personal-os-run"
android_fresh
env PATH="$T/android-run:/usr/bin:/bin" PERSONAL_OS_NO_WINDOW=1 PERSONAL_OS_PHONE_STEP=0 PERSONAL_OS_MEMINFO="$T/ok-meminfo" "$OA" "$T/game.apk" >/dev/null 2>&1
check android-session-in-its-own-compartment "in a compartment: waydroid session start;session start;app install $T/game.apk;app launch org.example.game;" "$(android_calls)"
# it never comes up
android_fresh; : > "$AS/never-starts"
out=$(aopen PERSONAL_OS_PHONE_WAIT=6 2>&1); rc=$?
check android-never-starts 5 "$rc"
check_has android-never-starts-says "$out" 'did not start in 6 seconds'
check android-never-starts-installs-nothing "session start;" "$(android_calls)"
# Android refuses the file
android_fresh; : > "$AS/install-fails"
out=$(aopen 2>&1); rc=$?
check android-install-fails 5 "$rc"
check_has android-install-fails-says "$out" 'could not install'
# the app was there before (nothing new in the list), or two appeared: the phone system itself is shown
android_fresh; : > "$AS/new-apps"
out=$(aopen 2>&1)
check android-nothing-new "session start;app install $T/game.apk;show-full-ui;" "$(android_calls)"
check_has android-nothing-new-says "$out" 'the phone system itself is shown'
android_fresh; printf 'packageName: org.example.one\npackageName: org.example.two\n' > "$AS/new-apps"
aopen >/dev/null 2>&1
check android-two-new "session start;app install $T/game.apk;show-full-ui;" "$(android_calls)"
# little memory: not started; but with Android running already its memory is taken, so the app is opened
android_fresh
check android-low-memory 5 "$(code env PATH="$WITHAND" PERSONAL_OS_NO_WINDOW=1 PERSONAL_OS_PHONE_STEP=0 PERSONAL_OS_MEMINFO="$T/low-meminfo" "$OA" "$T/game.apk")"
check android-low-memory-starts-nothing "" "$(android_calls)"
: > "$AS/started"; echo 5 > "$AS/looks"
check android-low-memory-but-running 0 "$(code env PATH="$WITHAND" PERSONAL_OS_NO_WINDOW=1 PERSONAL_OS_PHONE_STEP=0 PERSONAL_OS_MEMINFO="$T/low-meminfo" "$OA" "$T/game.apk")"
# as root: never
android_fresh
check android-as-root 6 "$(code env PATH="$WITHAND" PERSONAL_OS_TEST_UID=0 PERSONAL_OS_NO_WINDOW=1 PERSONAL_OS_MEMINFO="$T/ok-meminfo" "$OA" "$T/game.apk")"
check android-as-root-starts-nothing "" "$(android_calls)"
# switched off in Settings
android_fresh; mkdir -p "$T/offroot/var/lib/personal-os/modules"; echo off > "$T/offroot/var/lib/personal-os/modules/apk"
out=$(aopen PERSONAL_OS_ROOT="$T/offroot" 2>&1); rc=$?
check android-switched-off 3 "$rc"
check_has android-switched-off-says "$out" 'switched off.*Settings'
check android-switched-off-starts-nothing "" "$(android_calls)"

# An app file says itself which app it holds (in Android's packed form of its
# description). With that name known, the app is opened even when other new
# apps turn up at the same moment; a name that is not a plain app name is not
# trusted, and the file is then handled by the list of apps as before.
if command -v python3 >/dev/null 2>&1; then
  python3 - "$T" <<'EOF'
import struct, sys, zipfile
folder = sys.argv[1]

def pool(strings, utf8):
    blobs = []
    for s in strings:
        if utf8:
            b = s.encode("utf-8")
            def length(n):
                return bytes([n]) if n < 0x80 else bytes([0x80 | (n >> 8), n & 0xff])
            blobs.append(length(len(s)) + length(len(b)) + b + b"\0")
        else:
            blobs.append(struct.pack("<H", len(s)) + s.encode("utf-16-le") + b"\0\0")
    offsets, o = [], 0
    for b in blobs:
        offsets.append(o)
        o += len(b)
    body = b"".join(blobs)
    body += b"\0" * (-len(body) % 4)
    start = 28 + 4 * len(strings)
    return struct.pack("<HHIIIIII", 1, 28, start + len(body), len(strings), 0, 0x100 if utf8 else 0, start, 0) + \
        b"".join(struct.pack("<I", x) for x in offsets) + body

def element(name, attributes):
    body = struct.pack("<IIHHHHHH", 0xFFFFFFFF, name, 20, 20, len(attributes), 0, 0, 0)
    for n, v in attributes:
        body += struct.pack("<IIIHBBI", 0xFFFFFFFF, n, v, 8, 0, 3, v)
    return struct.pack("<HHIII", 0x0102, 16, 16 + len(body), 1, 0xFFFFFFFF) + body

def manifest(package, utf8, first="manifest"):
    strings = ["versionCode", "package", first, package, "x" * 300, "30"]
    body = pool(strings, utf8) + struct.pack("<HHII", 0x0180, 8, 12, 0x0101021b) + \
        struct.pack("<HHIIIII", 0x0100, 16, 24, 1, 0xFFFFFFFF, 4, 5) + element(2, [(0, 5), (1, 3), (4, 5)])
    return struct.pack("<HHI", 3, 8, 8 + len(body)) + body

for name, package, utf8, first in (("named8", "org.example.game", True, "manifest"),
                                   ("named16", "com.example.app_two", False, "manifest"),
                                   ("hostile", "a;rm -rf x", True, "manifest"),
                                   ("odd", "org.example.game", True, "application")):
    with zipfile.ZipFile("%s/%s.apk" % (folder, name), "w") as z:
        z.writestr("AndroidManifest.xml", manifest(package, utf8, first))
        z.writestr("classes.dex", b"dex")
with zipfile.ZipFile(folder + "/broken.apk", "w") as z:
    z.writestr("AndroidManifest.xml", b"\x03\x00\x08\x00\xff\xff\xff\x7f" + b"\x01\x00\x1c\x00\xff\xff")
EOF
  aopen_file() { _f=$1; shift; env PATH="$WITHAND" PERSONAL_OS_NO_WINDOW=1 PERSONAL_OS_PHONE_STEP=0 PERSONAL_OS_MEMINFO="$T/ok-meminfo" "$@" "$OA" "$T/$_f"; }
  check apk-kind-named apk "$(kind "$T/named8.apk")"
  # two new apps appear, but the file named its own
  android_fresh; printf 'packageName: org.example.other\npackageName: org.example.game\n' > "$AS/new-apps"
  aopen_file named8.apk >/dev/null 2>&1
  check apk-named-utf8 "session start;app install $T/named8.apk;app launch org.example.game;" "$(android_calls)"
  android_fresh; printf 'packageName: org.example.other\npackageName: com.example.app_two\n' > "$AS/new-apps"
  aopen_file named16.apk >/dev/null 2>&1
  check apk-named-utf16 "session start;app install $T/named16.apk;app launch com.example.app_two;" "$(android_calls)"
  # Android never lists it among the apps that can be opened: the phone system itself is shown
  android_fresh; printf 'packageName: org.example.other\n' > "$AS/new-apps"
  out=$(aopen_file named8.apk 2>&1)
  check apk-named-but-not-listed "session start;app install $T/named8.apk;show-full-ui;" "$(android_calls)"
  check_has apk-named-but-not-listed-says "$out" 'does not list it among the apps that can be opened'
  # a name that is not a plain app name is not used; neither is a description that does not start as it should
  for f in hostile odd broken; do
    android_fresh
    aopen_file "$f.apk" >/dev/null 2>&1
    check "apk-$f-falls-back-to-the-list" "session start;app install $T/$f.apk;app launch org.example.game;" "$(android_calls)"
  done
fi

# the android command
android_fresh
PATH=$WITHAND "$BIN/phone-system" --show; PATH=$WITHAND "$BIN/phone-system" --apps >/dev/null 2>&1; PATH=$WITHAND "$BIN/phone-system" --status >/dev/null; PATH=$WITHAND "$BIN/phone-system" --stop
check wrap-android-words "show-full-ui;app list;status;session stop;" "$(tr '\n' ';' < "$AS/calls")"
check wrap-android-switched-off 3 "$(code env PATH="$WITHAND" PERSONAL_OS_ROOT="$T/offroot" "$BIN/phone-system" --show)"
check_has wrap-android-help "$(PATH=$WITHAND "$BIN/phone-system" --help)" 'phone-system --stop'

# ---- every program opened is an app of its own (personal-os-run) ----------------
# With the runner on the computer, what open-app and cmd start goes through
# it, so that one greedy program is slowed or stopped itself.
RUNDIR=$T/with-runner
mkdir -p "$RUNDIR"
cp "$FAKE"/* "$RUNDIR/"
printf '#!/bin/sh\nprintf "%%s\\n" "$*" > "%s/runner.log"\nexec "$@"\n' "$T" > "$RUNDIR/personal-os-run"
chmod +x "$RUNDIR/personal-os-run"
WITHRUN="$RUNDIR:/usr/bin:/bin"
rm -f "$T/runner.log" "$T/wine.log"
PATH=$WITHRUN PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe"
check runner-windows-program \
  "personal-os-sandbox --wineprefix $HOME/.local/share/personal-os/wine/default --ro $T/app.exe -- wine $T/app.exe" \
  "$(cat "$T/runner.log" 2>/dev/null)"
check runner-windows-program-still-runs "$T/app.exe" "$(cat "$T/wine.log" 2>/dev/null)"
rm -f "$T/runner.log"
printf '#!/bin/sh\necho hi\n' > "$T/hello.sh"; chmod +x "$T/hello.sh"
PATH=$WITHRUN PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/hello.sh" >/dev/null 2>&1
check runner-linux-program "$T/hello.sh" "$(cat "$T/runner.log" 2>/dev/null)"
# what is only shown, not started, names the program itself
check runner-not-in-dry-run "$SB --ro '$T/app.exe' -- wine '$T/app.exe'" "$(PATH=$WITHRUN "$OA" --dry-run "$T/app.exe" 2>&1)"
rm -f "$T/runner.log"
PATH=$WITHRUN PERSONAL_OS_NO_RUNNER=1 PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe"
check runner-can-be-left-out no "$([ -e "$T/runner.log" ] && echo yes || echo no)"
rm -f "$T/runner.log"
(cd "$T/proj" && PATH=$WITHRUN "$BIN/exe-prompt" /c dir 2>/dev/null)
check runner-cmd \
  "personal-os-sandbox --wineprefix $HOME/.local/share/personal-os/wine/default --keep-terminal --share $T/proj -- wine cmd /c dir" \
  "$(cat "$T/runner.log" 2>/dev/null)"

# ---- .NET programs: Wine Mono is put into the .exe drive, once -----------------------
# $2 below is always a literal escape sequence written in this file, so it is safe as a format
# shellcheck disable=SC2059
dotnet_pe() { # BITS CLR-ENTRY FILE: a made-up .exe program header with the .NET entry as given
  case $1 in
    32) { printf 'MZ'; pad 58; printf '\100\000\000\000'; printf 'PE\000\000'; pad 20; printf '\013\001'; pad 206; printf "$2"; pad 64; } > "$3" ;;
    64) { printf 'MZ'; pad 58; printf '\100\000\000\000'; printf 'PE\000\000'; pad 20; printf '\013\002'; pad 222; printf "$2"; pad 64; } > "$3" ;;
  esac
}
isnet() { "$OA" --detect-dotnet "$1"; }
dotnet_pe 32 '\010\040\000\000' "$T/net32.exe"
dotnet_pe 64 '\010\040\000\000' "$T/net64.exe"
dotnet_pe 32 '\000\000\000\000' "$T/native32.exe"
dotnet_pe 64 '\000\000\000\000' "$T/native64.exe"
{ printf 'MZ'; pad 58; printf '\377\377\377\177'; pad 400; } > "$T/lie.exe"
{ printf 'MZ'; pad 58; printf '\100\000\000\000'; printf 'PE\000\000'; pad 20; printf '\013\003'; pad 400; } > "$T/rom.exe"
check dotnet-32-bit-header   dotnet "$(isnet "$T/net32.exe")"
check dotnet-64-bit-header   dotnet "$(isnet "$T/net64.exe")"
check dotnet-native-32       native "$(isnet "$T/native32.exe")"
check dotnet-native-64       native "$(isnet "$T/native64.exe")"
check dotnet-header-too-short native "$(isnet "$T/app.exe")"
check dotnet-not-a-program   native "$(isnet "$T/fake.exe")"
check dotnet-pointer-far-off native "$(isnet "$T/lie.exe")"
check dotnet-unknown-header  native "$(isnet "$T/rom.exe")"
check dotnet-elf             native "$(isnet "$T/prog")"
check dotnet-text            native "$(isnet "$T/notes.txt")"
check dotnet-kind-unchanged  exe "$(kind "$T/net64.exe")"

# the fake Wine here keeps every call, and puts "Wine Mono" into the drive when asked to install it
FAKE_DN=$T/fake-dotnet
mkdir -p "$FAKE_DN" "$T/rootdn/usr/share/wine/mono" "$T/rootnone"
cp "$FAKE/personal-os-sandbox" "$FAKE/wineboot" "$FAKE_DN/"
cat > "$FAKE_DN/wine" <<EOF
#!/bin/sh
printf '%s\n' "\$*" >> "$T/winecalls.log"
case \$1 in
  msiexec) [ -e "$T/msi-fails" ] || mkdir -p "\$WINEPREFIX/drive_c/windows/mono/mono-2.0" ;;
esac
EOF
chmod +x "$FAKE_DN/wine"
: > "$T/rootdn/usr/share/wine/mono/wine-mono-9.4.0-x86.msi"
MSI="$T/rootdn/usr/share/wine/mono/wine-mono-9.4.0-x86.msi"
DRIVES=$HOME/.local/share/personal-os/wine
net() { # ROOT FILE [OPTIONS]: open a program, say what it did on stderr
  _root=$1; _file=$2; shift 2
  : > "$T/winecalls.log"
  PATH="$FAKE_DN:/usr/bin:/bin" PERSONAL_OS_ROOT=$_root PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$@" "$_file" 2>&1
}
calls() { tr '\n' ';' < "$T/winecalls.log"; }

rm -rf "${DRIVES:?}"
OUT=$(net "$T/rootdn" "$T/net64.exe")
check dotnet-first-run-says "open-app: setting up .NET in your .exe drive (once, a few seconds)" "$(printf '%s\n' "$OUT" | grep 'setting up .NET')"
check dotnet-first-run-calls "msiexec /i $MSI /qn;$T/net64.exe;" "$(calls)"
check dotnet-first-run-in-drive yes "$([ -d "$DRIVES/default/drive_c/windows/mono/mono-2.0" ] && echo yes || echo no)"
OUT=$(net "$T/rootdn" "$T/net64.exe")
check dotnet-second-run-quiet "" "$(printf '%s\n' "$OUT" | grep 'setting up .NET')"
check dotnet-second-run-calls "$T/net64.exe;" "$(calls)"
rm -rf "${DRIVES:?}"
OUT=$(net "$T/rootdn" "$T/net32.exe")
check dotnet-32-bit-program-too "msiexec /i $MSI /qn;$T/net32.exe;" "$(calls)"
rm -rf "${DRIVES:?}"
OUT=$(net "$T/rootdn" "$T/native64.exe")
check dotnet-native-program-no-mono "$T/native64.exe;" "$(calls)"
check dotnet-native-program-quiet "" "$(printf '%s\n' "$OUT" | grep 'setting up .NET')"
rm -rf "${DRIVES:?}"
OUT=$(net "$T/rootnone" "$T/net64.exe")
check dotnet-no-installer-says "yes" "$(printf '%s\n' "$OUT" | grep -q 'the .NET runtime (Wine Mono) is not on this computer' && echo yes || echo no)"
check dotnet-no-installer-still-starts "$T/net64.exe;" "$(calls)"
rm -rf "${DRIVES:?}"
: > "$T/msi-fails"
OUT=$(net "$T/rootdn" "$T/net64.exe")
rm -f "$T/msi-fails"
check dotnet-install-fails-says "yes" "$(printf '%s\n' "$OUT" | grep -q 'could not be put into your .exe drive' && echo yes || echo no)"
check dotnet-install-fails-still-starts "msiexec /i $MSI /qn;$T/net64.exe;" "$(calls)"
rm -rf "${DRIVES:?}"
OUT=$(net "$T/rootdn" "$T/net64.exe" --no-sandbox)
check dotnet-no-sandbox-leaves-it "$T/net64.exe;" "$(calls)"
# what is only shown
rm -rf "${DRIVES:?}"
check dotnet-dry-run-says "yes" "$(PATH="$FAKE_DN:/usr/bin:/bin" PERSONAL_OS_ROOT="$T/rootdn" "$OA" --dry-run "$T/net64.exe" 2>&1 | grep -q '^# a .NET program: Wine Mono is put into the .exe drive first' && echo yes || echo no)"
check dotnet-dry-run-native-silent "no" "$(PATH="$FAKE_DN:/usr/bin:/bin" PERSONAL_OS_ROOT="$T/rootdn" "$OA" --dry-run "$T/native64.exe" 2>&1 | grep -q 'Wine Mono' && echo yes || echo no)"
check dotnet-dry-run-touches-nothing "no" "$([ -d "$DRIVES/default" ] && echo yes || echo no)"
rm -rf "${DRIVES:?}"

# ---- disc images (.iso): a virtual PC of their own ---------------------------------
# The words CD001 (ISO 9660) or BEA01 (UDF) stand at byte 32769 of a disc image.
mkiso() { # FILE WORD
  { dd if=/dev/zero bs=32769 count=1 2>/dev/null; printf '%s' "$2"; pad 2000; } > "$1"
}
mkiso "$T/disc.iso" CD001
mkiso "$T/udf.ISO" BEA01
mkiso "$T/other.iso" XXXXX
mkiso "$T/disc.img" CD001
pad 100 > "$T/tiny.iso"
check detect-iso-9660 disc-image "$(kind "$T/disc.iso")"
check detect-iso-udf-and-capitals disc-image "$(kind "$T/udf.ISO")"
check detect-iso-without-the-words unknown "$(kind "$T/other.iso")"
check detect-disc-under-another-extension unknown "$(kind "$T/disc.img")"
check detect-iso-too-short unknown "$(kind "$T/tiny.iso")"
check detect-iso-wins-over-nothing-else unknown "$(kind "$T/notes.txt")"
# the stand-ins: the virtual PC program writes down how it was asked; so does the compartment program
FAKEQ=$T/fake-qemu
mkdir -p "$FAKEQ"
printf '#!/bin/sh\nexit 0\n' > "$FAKEQ/qemu-system-x86_64"
printf '#!/bin/sh\nprintf "%%s\\n" "$*" > "%s/vm.log"\n' "$T" > "$FAKEQ/personal-os-vm"
printf '#!/bin/sh\nprintf "%%s\\n" "$*" > "%s/runner.log"\nexec "$@"\n' "$T" > "$FAKEQ/personal-os-run"
chmod +x "$FAKEQ"/*
WITHQ="$FAKEQ:/usr/bin:/bin"
check cmd-iso "personal-os-vm open '$T/disc.iso'" "$(PATH=$WITHQ "$OA" --dry-run "$T/disc.iso" 2>&1)"
check cmd-iso-capital-name "personal-os-vm open '$T/udf.ISO'" "$(PATH=$WITHQ "$OA" --dry-run "$T/udf.ISO" 2>&1)"
rm -f "$T/vm.log" "$T/runner.log"
PATH=$WITHQ "$OA" "$T/disc.iso" >/dev/null 2>&1
check run-iso-exit 0 "$?"
check run-iso "open $T/disc.iso" "$(cat "$T/vm.log" 2>/dev/null)"
# the virtual PC program makes its own compartment, with room for its memory: none is put around it
check run-iso-no-outer-compartment no "$([ -e "$T/runner.log" ] && echo yes || echo no)"
# no .exe layer is needed to open a disc
rm -f "$T/vm.log"
check run-iso-needs-no-wine 0 "$(code env PATH="$WITHQ" "$OA" "$T/disc.iso")"
check run-iso-needs-no-wine-ran "open $T/disc.iso" "$(cat "$T/vm.log" 2>/dev/null)"
# not installed: every program of this computer but that one (a computer that has QEMU would
# otherwise show the layer as installed)
NOQ=$T/without-qemu
mkdir -p "$NOQ"
for d in /usr/bin /bin; do
  for f in "$d"/*; do
    b=${f##*/}
    [ "$b" = qemu-system-x86_64 ] || [ -e "$NOQ/$b" ] || ln -s "$f" "$NOQ/$b"
  done
done
out=$(PATH=$NOQ "$OA" "$T/disc.iso" 2>&1); rc=$?
check iso-not-installed-exit 3 "$rc"
check_has iso-not-installed-says "$out" 'the virtual PC layer is not installed\. Turn it on in Settings, under Apps \(or: sudo personal-os-module on vpc\)\.'
check iso-not-installed-dry-run 3 "$(code env PATH="$NOQ" "$OA" --dry-run "$T/disc.iso")"
# switched off in Settings
mkdir -p "$T/offq/var/lib/personal-os/modules"
echo off > "$T/offq/var/lib/personal-os/modules/vpc"
rm -f "$T/vm.log"
out=$(PATH=$WITHQ PERSONAL_OS_ROOT=$T/offq "$OA" "$T/disc.iso" 2>&1); rc=$?
check iso-off-exit 3 "$rc"
check_has iso-off-says "$out" 'the virtual PC layer is switched off\. Turn it on in Settings, under Apps \(or: sudo personal-os-module on vpc\)\.'
check iso-off-no-run no "$([ -e "$T/vm.log" ] && echo yes || echo no)"
# the Windows switch is another switch
echo on > "$T/offq/var/lib/personal-os/modules/vpc"
echo off > "$T/offq/var/lib/personal-os/modules/exe"
check iso-windows-off-leaves-discs 0 "$(code env PATH="$WITHQ" PERSONAL_OS_ROOT="$T/offq" "$OA" "$T/disc.iso")"
# started from the file manager: Settings is shown, on the page where it can be turned on
WINQ=$T/fake-window-q
mkdir -p "$WINQ"
cp "$FAKEQ"/* "$WINQ/"
printf '#!/bin/sh\nprintf "%%s\\n" "$*" > "%s/settings.log"\nexit 0\n' "$T" > "$WINQ/personal-os-settings"
chmod +x "$WINQ/personal-os-settings"
echo off > "$T/offq/var/lib/personal-os/modules/vpc"
rm -f "$T/settings.log" "$T/vm.log"
PATH="$WINQ:/usr/bin:/bin" PERSONAL_OS_WINDOW=1 DISPLAY=:0 PERSONAL_OS_ROOT=$T/offq "$OA" "$T/disc.iso" >/dev/null 2>&1
check window-iso-off-opens-settings "apps --want vpc --file $T/disc.iso" "$(cat "$T/settings.log" 2>/dev/null)"
check window-iso-off-no-run no "$([ -e "$T/vm.log" ] && echo yes || echo no)"
# never as root
check iso-as-root 6 "$(code env PATH="$WITHQ" PERSONAL_OS_TEST_UID=0 "$OA" "$T/disc.iso")"
check iso-as-root-dry-run 0 "$(code env PATH="$WITHQ" PERSONAL_OS_TEST_UID=0 "$OA" --dry-run "$T/disc.iso")"
# a double-click in the file manager is offered for disc images
check desktop-entry-has-discs 1 "$(grep -c 'application/x-iso9660-image' "$HERE/../data/personal-os-open.desktop")"
# a file name with odd letters arrives in one piece
mkiso "$T/work/it's a disc; touch pwned.iso" CD001
rm -f "$T/vm.log"
PATH=$WITHQ "$OA" "$T/work/it's a disc; touch pwned.iso" >/dev/null 2>&1
check iso-odd-name "open $T/work/it's a disc; touch pwned.iso" "$(cat "$T/vm.log" 2>/dev/null)"
check iso-odd-name-nothing-ran no "$([ -e "$T/work/pwned.iso" ] || [ -e pwned.iso ] && echo yes || echo no)"
rm -f "$T/work/it's a disc; touch pwned.iso"

# ---- shortcuts of installed PC programs (.lnk) and the Start menu that is made from them ----------------------------------------------
# A shortcut in the .exe drive is opened by Wine's own "start". Each time a PC program has ended, and now and then while one runs,
# the Start menu is made again (personal-os-pc-menu update); the program that a shortcut starts decides whether .NET is needed.
FAKE_LNK=$T/fake-lnk
mkdir -p "$FAKE_LNK"
cp "$FAKE_DN"/* "$FAKE_LNK/"
cat > "$FAKE_LNK/personal-os-pc-menu" <<MENUEOF
#!/bin/sh
printf '%s\n' "\$*" >> "$T/menucalls.log"
if [ "\$1" = target ] && [ -e "$T/menu-target" ]; then cat "$T/menu-target"; fi
if [ "\$1" = launch ] && [ -e "$T/menu-launch" ]; then cat "$T/menu-launch"; fi
exit 0
MENUEOF
chmod +x "$FAKE_LNK/personal-os-pc-menu"
LNKDRIVE=$HOME/.local/share/personal-os/wine/default
rm -rf "${DRIVES:?}"
mkdir -p "$LNKDRIVE/drive_c/ProgramData/x"
INLNK=$LNKDRIVE/drive_c/ProgramData/x/Prog.lnk
cp "$T/prog.lnk" "$INLNK"
lnkrun() { # [OPTIONS]: open the shortcut in the drive; what it says is printed
  : > "$T/winecalls.log"; : > "$T/menucalls.log"
  PATH="$FAKE_LNK:/usr/bin:/bin" PERSONAL_OS_ROOT=$T/rootdn PERSONAL_OS_MEMINFO=$T/ok-meminfo "$@" "$INLNK" 2>&1
}
menucalls() { tr '\n' ';' < "$T/menucalls.log"; }
check lnk-detect-in-the-drive lnk "$("$OA" --detect "$INLNK")"
echo "$T/net64.exe" > "$T/menu-target"
check lnk-detect-dotnet-with-a-dotnet-program dotnet "$(PATH="$FAKE_LNK:/usr/bin:/bin" "$OA" --detect-dotnet "$INLNK")"
echo "$T/native64.exe" > "$T/menu-target"
check lnk-detect-dotnet-with-a-native-program native "$(PATH="$FAKE_LNK:/usr/bin:/bin" "$OA" --detect-dotnet "$INLNK")"
rm -f "$T/menu-target"
check lnk-detect-dotnet-without-an-answer native "$(PATH="$FAKE_LNK:/usr/bin:/bin" "$OA" --detect-dotnet "$INLNK")"
# what is only shown: the command, and the .NET line when the program of the shortcut is a .NET program; nothing is touched
echo "$T/net64.exe" > "$T/menu-target"
: > "$T/menucalls.log"
OUT=$(PATH="$FAKE_LNK:/usr/bin:/bin" PERSONAL_OS_ROOT=$T/rootdn "$OA" --dry-run "$INLNK" 2>&1)
check lnk-dry-run-command "personal-os-sandbox --wineprefix '$LNKDRIVE' -- wine start /wait /unix '$INLNK'" "$(printf '%s\n' "$OUT" | tail -n 1)"
check lnk-dry-run-says-dotnet yes "$(printf '%s\n' "$OUT" | grep -q '^# a .NET program: Wine Mono is put into the .exe drive first' && echo yes || echo no)"
check lnk-dry-run-does-not-make-the-menu "target $INLNK;launch $INLNK;" "$(menucalls)"
check lnk-dry-run-touches-no-drive no "$([ -e "$LNKDRIVE/system.reg" ] && echo yes || echo no)"
# a run: Wine's start, .NET put in first when the shortcut's program needs it, and the Start menu made again at the end
OUT=$(lnkrun "$OA")
check lnk-run-dotnet-program "msiexec /i $MSI /qn;start /wait /unix $INLNK;" "$(calls)"
check lnk-run-makes-the-menu-again "target $INLNK;launch $INLNK;update --notify;" "$(menucalls)"
rm -rf "$LNKDRIVE/drive_c/windows"
echo "$T/native64.exe" > "$T/menu-target"
OUT=$(lnkrun "$OA")
check lnk-run-native-program "start /wait /unix $INLNK;" "$(calls)"
rm -f "$T/menu-target"
OUT=$(lnkrun "$OA")
check lnk-run-program-not-known "start /wait /unix $INLNK;" "$(calls)"
check lnk-run-program-not-known-still-makes-the-menu "target $INLNK;launch $INLNK;update --notify;" "$(menucalls)"
# a program that ends with a failure code: the code is passed on, and the menu is made again all the same
printf '#!/bin/sh\nexit 7\n' > "$FAKE_LNK/wine"
chmod +x "$FAKE_LNK/wine"
_rc=0; OUT=$(lnkrun "$OA") || _rc=$?
check lnk-run-failure-code-is-passed-on 7 "$_rc"
check lnk-run-failure-makes-the-menu-again "target $INLNK;launch $INLNK;update --notify;" "$(menucalls)"
check lnk-run-failure-says-what-ended yes "$(printf '%s\n' "$OUT" | grep -q 'Prog.lnk ended after .* second(s), with the code 7' && echo yes || echo no)"
cp "$FAKE_DN/wine" "$FAKE_LNK/wine"
# Wine's "start" answers 4 for every shortcut it starts, at once, whatever happens to the program: that is not a failure
printf '#!/bin/sh\nexit 4\n' > "$FAKE_LNK/wine"
chmod +x "$FAKE_LNK/wine"
_rc=0; OUT=$(lnkrun "$OA") || _rc=$?
check lnk-start-answer-4-is-not-a-failure 0 "$_rc"
check lnk-start-answer-4-says-nothing no "$(printf '%s\n' "$OUT" | grep -q 'ended after' && echo yes || echo no)"
cp "$FAKE_DN/wine" "$FAKE_LNK/wine"
# a shortcut that adds nothing to its program (the Start menu program names the file: "launch") is opened as that program
echo "$T/native64.exe" > "$T/menu-launch"
OUT=$(PATH="$FAKE_LNK:/usr/bin:/bin" PERSONAL_OS_ROOT=$T/rootdn "$OA" --dry-run "$INLNK" 2>&1)
check lnk-launch-dry-run-command "personal-os-sandbox --wineprefix '$LNKDRIVE' --ro '$T/native64.exe' -- wine '$T/native64.exe'" "$(printf '%s\n' "$OUT" | tail -n 1)"
check lnk-launch-detect-is-still-a-shortcut lnk "$("$OA" --detect "$INLNK")"
OUT=$(lnkrun "$OA")
check lnk-launch-run-opens-the-program "$T/native64.exe;" "$(calls)"
check lnk-launch-run-makes-the-menu-again "target $INLNK;launch $INLNK;update --notify;" "$(menucalls)"
# the number it ends with is its own, and a program that fails at once is told, with its own name
printf '#!/bin/sh\nexit 7\n' > "$FAKE_LNK/wine"
chmod +x "$FAKE_LNK/wine"
_rc=0; OUT=$(lnkrun "$OA") || _rc=$?
check lnk-launch-failure-code-is-passed-on 7 "$_rc"
check lnk-launch-failure-says-what-ended yes "$(printf '%s\n' "$OUT" | grep -q 'native64.exe ended after .* second(s), with the code 7' && echo yes || echo no)"
printf '#!/bin/sh\nexit 4\n' > "$FAKE_LNK/wine"
chmod +x "$FAKE_LNK/wine"
_rc=0; OUT=$(lnkrun "$OA") || _rc=$?
check lnk-launch-its-own-4-is-its-own 4 "$_rc"
check lnk-launch-its-own-4-is-told yes "$(printf '%s\n' "$OUT" | grep -q 'native64.exe ended after .* second(s), with the code 4' && echo yes || echo no)"
cp "$FAKE_DN/wine" "$FAKE_LNK/wine"
# extra words are not left out: the shortcut is used
: > "$T/winecalls.log"; : > "$T/menucalls.log"
PATH="$FAKE_LNK:/usr/bin:/bin" PERSONAL_OS_ROOT=$T/rootdn PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" -- "$INLNK" extra >/dev/null 2>&1
check lnk-launch-not-with-extra-words "no" "$(grep -q '^launch ' "$T/menucalls.log" && echo yes || echo no)"
# a name that is not a file is not taken
echo "$T/no-such-file.exe" > "$T/menu-launch"
OUT=$(lnkrun "$OA")
check lnk-launch-answer-that-is-not-a-file-is-not-taken "start /wait /unix $INLNK;" "$(calls)"
rm -f "$T/menu-launch"
# without the sandbox the program does not use this drive: its menu is left alone
OUT=$(lnkrun "$OA" --no-sandbox)
check lnk-no-sandbox-leaves-the-menu "target $INLNK;launch $INLNK;" "$(menucalls)"
# a program that is run for a while: the menu is kept up to date meanwhile (here every second), and the watcher ends with it
printf '#!/bin/sh\nsleep 3\n' > "$FAKE_LNK/wine"
chmod +x "$FAKE_LNK/wine"
: > "$T/winecalls.log"; : > "$T/menucalls.log"
PATH="$FAKE_LNK:/usr/bin:/bin" PERSONAL_OS_ROOT=$T/rootdn PERSONAL_OS_MEMINFO=$T/ok-meminfo PERSONAL_OS_MENU_SECONDS=1 "$OA" "$INLNK" >/dev/null 2>&1
check lnk-menu-is-made-again-while-the-program-runs yes "$([ "$(grep -c '^update --notify$' "$T/menucalls.log")" -ge 3 ] && echo yes || echo no)"
_n1=$(grep -c . "$T/menucalls.log"); sleep 3; _n2=$(grep -c . "$T/menucalls.log")
check lnk-menu-watcher-ends-with-the-program "$_n1" "$_n2"
cp "$FAKE_DN/wine" "$FAKE_LNK/wine"
# the watcher must not keep the output of open-app open (a caller that waits for the end of the output would wait for it)
_t0=$(date +%s)
_out=$(PATH="$FAKE_LNK:/usr/bin:/bin" PERSONAL_OS_ROOT=$T/rootdn PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$INLNK" 2>&1)
check lnk-run-does-not-wait-for-the-watcher yes "$([ $(( $(date +%s) - _t0 )) -le 3 ] && echo yes || echo no)"
# an ordinary .exe program also makes the menu again (an installer is one)
: > "$T/menucalls.log"
rm -f "$T/menu-target"
PATH="$FAKE_LNK:/usr/bin:/bin" PERSONAL_OS_ROOT=$T/rootdn PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$T/app.exe" >/dev/null 2>&1
check exe-run-makes-the-menu-again "update --notify;" "$(menucalls)"
rm -rf "${DRIVES:?}"

# ---- the Start menu program itself: shortcuts as Wine's shell writes them, hostile ones, damaged ones -----------------------------------
if command -v python3 >/dev/null 2>&1; then
  menu_out=$(timeout 300 python3 "$HERE/pc-menu-test.py" "$HERE/../bin/personal-os-pc-menu" 2>&1)
  PASS=$((PASS + $(printf '%s\n' "$menu_out" | grep -c '^ok ')))
  menu_bad=$(printf '%s\n' "$menu_out" | grep -v '^ok ' | head -n 40)
  if [ -n "$menu_bad" ]; then
    FAIL=$((FAIL + 1))
    printf 'FAIL pc-menu\n%s\n' "$menu_bad"
  fi
  check pc-menu-ran-all-its-checks yes "$([ "$(printf '%s\n' "$menu_out" | grep -c '^ok ')" -ge 650 ] && echo yes || echo no)"
else
  echo "the Start menu program was not tried: python3 is not installed"
fi

# ---- what keeps the .exe drive busy, and stopping it (personal-os-pc-drive) ----------------------
# A made-up process list for what it reads and decides, and real processes for what it ends.
if command -v python3 >/dev/null 2>&1; then
  drive_out=$(timeout 300 python3 "$HERE/pc-drive-test.py" "$HERE/../bin/personal-os-pc-drive" 2>&1)
  PASS=$((PASS + $(printf '%s\n' "$drive_out" | grep -c '^ok ')))
  drive_bad=$(printf '%s\n' "$drive_out" | grep -v '^ok ' | head -n 40)
  if [ -n "$drive_bad" ]; then
    FAIL=$((FAIL + 1))
    printf 'FAIL pc-drive\n%s\n' "$drive_bad"
  fi
  check pc-drive-ran-all-its-checks yes "$([ "$(printf '%s\n' "$drive_out" | grep -c '^ok ')" -ge 75 ] && echo yes || echo no)"
else
  echo "the .exe drive program was not tried: python3 is not installed"
fi

# ---- a PC program started next to the one that runs (personal-os-pc-serve, and "join" of personal-os-pc-drive) ----
# The helper inside the sandbox with a stand-in for Wine, and the part on the outside against a made-up sandbox that says
# all kinds of things, then the two together.
if command -v python3 >/dev/null 2>&1; then
  serve_out=$(timeout 300 python3 "$HERE/pc-serve-test.py" "$HERE/../bin/personal-os-pc-serve" 2>&1)
  PASS=$((PASS + $(printf '%s\n' "$serve_out" | grep -c '^ok ')))
  serve_bad=$(printf '%s\n' "$serve_out" | grep -v '^ok ' | head -n 40)
  if [ -n "$serve_bad" ]; then
    FAIL=$((FAIL + 1))
    printf 'FAIL pc-serve\n%s\n' "$serve_bad"
  fi
  check pc-serve-ran-all-its-checks yes "$([ "$(printf '%s\n' "$serve_out" | grep -c '^ok ')" -ge 90 ] && echo yes || echo no)"
  join_out=$(timeout 300 python3 "$HERE/pc-join-test.py" "$HERE/../bin/personal-os-pc-drive" "$HERE/../bin/personal-os-pc-serve" 2>&1)
  PASS=$((PASS + $(printf '%s\n' "$join_out" | grep -c '^ok ')))
  join_bad=$(printf '%s\n' "$join_out" | grep -v '^ok ' | head -n 40)
  if [ -n "$join_bad" ]; then
    FAIL=$((FAIL + 1))
    printf 'FAIL pc-join\n%s\n' "$join_bad"
  fi
  check pc-join-ran-all-its-checks yes "$([ "$(printf '%s\n' "$join_out" | grep -c '^ok ')" -ge 100 ] && echo yes || echo no)"
  # the check that says why a PC program does not start (made-up programs stand in for everything that it asks)
  pccheck_out=$(timeout 500 python3 "$HERE/pc-check-test.py" "$HERE/../bin/personal-os-pc-check" 2>&1)
  PASS=$((PASS + $(printf '%s\n' "$pccheck_out" | grep -c '^ok ')))
  pccheck_bad=$(printf '%s\n' "$pccheck_out" | grep -v '^ok ' | head -n 40)
  if [ -n "$pccheck_bad" ]; then
    FAIL=$((FAIL + 1))
    printf 'FAIL pc-check\n%s\n' "$pccheck_bad"
  fi
  check pc-check-ran-all-its-checks yes "$([ "$(printf '%s\n' "$pccheck_out" | grep -c '^ok ')" -ge 160 ] && echo yes || echo no)"
  # reading the files of PC programs ahead after a session has started (a made-up /proc, made-up folders of the system and a drive)
  pcwarm_out=$(timeout 300 python3 "$HERE/pc-warm-test.py" "$HERE/../bin/personal-os-pc-warm" 2>&1)
  PASS=$((PASS + $(printf '%s\n' "$pcwarm_out" | grep -c '^ok ')))
  pcwarm_bad=$(printf '%s\n' "$pcwarm_out" | grep -v '^ok ' | head -n 40)
  if [ -n "$pcwarm_bad" ]; then
    FAIL=$((FAIL + 1))
    printf 'FAIL pc-warm\n%s\n' "$pcwarm_bad"
  fi
  check pc-warm-ran-all-its-checks yes "$([ "$(printf '%s\n' "$pcwarm_out" | grep -c '^ok ')" -ge 38 ] && echo yes || echo no)"
  # open-app writes down what a PC program uses once, a few seconds after it started, and only where the program is there
  check pc-warm-open-app-notes-once 1 "$(grep -c '^        personal-os-pc-warm note$' "$OA")"
  check pc-warm-open-app-asks-whether-it-is-there 1 "$(grep -c 'PERSONAL_OS_WARM_SECONDS:-6}" \] && command -v personal-os-pc-warm >/dev/null 2>&1; then$' "$OA")"
  # it starts nothing, asks for no rights and uses no network
  check pc-warm-starts-nothing "" "$(grep -n -E 'subprocess|os\.system|os\.exec|os\.spawn|socket|urllib|sudo|pkexec' "$HERE/../bin/personal-os-pc-warm" | head -n 3)"
else
  echo "the programs that start a PC program next to a running one were not tried: python3 is not installed"
fi

# ---- the folder of a PC program ---------------------------------------------------------------------------------------------
# A PC program from outside the drive is given its own folder to read and starts in it; in a main folder (the home folder,
# Downloads and the like, the top folder of a stick) it is given only what looks like its parts. (The plan is looked at here; that a
# real program finds its library that way was tried with the real engine and the real sandbox, and is tried in the image test.)
PFT=$T/pf
PSB="personal-os-sandbox --wineprefix '$DRIVE'"
mkdir -p "$PFT/own/sub" "$PFT/alone" "$PFT/dotted" "$PFT/stick/prog" "$PFT/absdocs" "$HOME/Downloads/Game_Data" "$HOME/Downloads/other folder" \
  "$HOME/.hidden/prog" "$HOME/Stuff" "$HOME/Desktop"
printf '#!/bin/sh\n[ "$1" = -q ] && [ "$2" = "%s" ]\n' "$PFT/stick" > "$T/fake-mountpoint"
chmod +x "$T/fake-mountpoint"
cp "$T/app.exe" "$PFT/own/tool.exe"; echo lib > "$PFT/own/helper.dll"; echo more > "$PFT/own/sub/more.txt"
cp "$T/app.exe" "$PFT/alone/solo.exe"
cp "$T/app.exe" "$PFT/dotted/tool.exe"; echo x > "$PFT/dotted/.settings"
pf_plan() { PERSONAL_OS_PROGRAM_FOLDER=1 PERSONAL_OS_MOUNTPOINT=$T/fake-mountpoint PATH=$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" --dry-run "$@" 2>&1; }
pf_given() { printf '%s\n' "$1" | grep -o -- "--ro '[^']*'" | LC_ALL=C sort | tr '\n' ' ' | sed 's/ $//'; }
pf_cwd() { printf '%s\n' "$1" | grep -o -- "--cwd '[^']*'"; }

# its own folder: the whole folder, to read, and the program starts in it
check folder-own-is-given-whole "$PSB --ro '$PFT/own/tool.exe' --ro '$PFT/own' --cwd '$PFT/own' -- wine '$PFT/own/tool.exe'" "$(pf_plan "$PFT/own/tool.exe")"
check folder-own-words-after-the-file-stay "$PSB --ro '$PFT/own/tool.exe' --ro '$PFT/own' --cwd '$PFT/own' -- wine '$PFT/own/tool.exe' '/S' 'two words'" "$(pf_plan "$PFT/own/tool.exe" /S "two words")"
# alone in its folder: nothing more to give, it starts in its folder all the same
check folder-alone-gets-the-file-only "$PSB --ro '$PFT/alone/solo.exe' --cwd '$PFT/alone' -- wine '$PFT/alone/solo.exe'" "$(pf_plan "$PFT/alone/solo.exe")"
# a hidden file next to it is something that lies next to it
check folder-own-with-a-hidden-file "$PSB --ro '$PFT/dotted/tool.exe' --ro '$PFT/dotted' --cwd '$PFT/dotted' -- wine '$PFT/dotted/tool.exe'" "$(pf_plan "$PFT/dotted/tool.exe")"
# the other kinds of PC files: an installer package and a batch file
printf '\320\317\021\340\241\261\032\341 a package' > "$PFT/own/setup.msi"
printf '@echo off\r\n' > "$PFT/own/run.bat"
check folder-own-package "$PSB --ro '$PFT/own/setup.msi' --ro '$PFT/own' --cwd '$PFT/own' -- wine msiexec /i '$PFT/own/setup.msi'" "$(pf_plan "$PFT/own/setup.msi")"
check folder-own-batch-file "$PSB --ro '$PFT/own/run.bat' --ro '$PFT/own' --cwd '$PFT/own' -- wine cmd /c '$PFT/own/run.bat'" "$(pf_plan "$PFT/own/run.bat")"
rm -f "$PFT/own/setup.msi" "$PFT/own/run.bat"
# switched off (as this suite has it everywhere else): the one file, as before
check folder-switched-off "$PSB --ro '$PFT/own/tool.exe' -- wine '$PFT/own/tool.exe'" "$(PATH=$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" --dry-run "$PFT/own/tool.exe" 2>&1)"
# a way to it through a link: the program is opened by its real place (the sandbox shows it there)
ln -s "$PFT/own" "$PFT/link-to-own"
check folder-through-a-link-real-place "$PSB --ro '$PFT/own/tool.exe' --ro '$PFT/own' --cwd '$PFT/own' -- wine '$PFT/own/tool.exe'" "$(pf_plan "$PFT/link-to-own/tool.exe")"
check folder-through-a-link-real-place-switched-off "$PSB --ro '$PFT/own/tool.exe' -- wine '$PFT/own/tool.exe'" "$(PATH=$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" --dry-run "$PFT/link-to-own/tool.exe" 2>&1)"

# a main folder (Downloads): the program, and what looks like its parts; nothing else of the folder
DLF=$HOME/Downloads
cp "$T/app.exe" "$DLF/Game.exe"
for f in Game.ini Game-1.bin Game_notes.txt UnityPlayer.dll extra.OCX data1.cab readme.txt photo.jpg layout.dat "Game notes.txt" Gamer.txt; do echo x > "$DLF/$f"; done
cp "$T/app.exe" "$DLF/other.exe"
printf '\320\317\021\340\241\261\032\341 a package' > "$DLF/Other.msi"
echo y > "$DLF/Game_Data/level0"
echo z > "$DLF/other folder/file.dll"
ln -s "$HOME/Stuff" "$DLF/Game_link"
ln -s "$T/app.exe" "$DLF/linked.dll"
# a folder that only has the name of a library is not a part
mkdir -p "$DLF/folder.dll"
echo x > "$DLF/folder.dll/inside.txt"
out=$(pf_plan "$DLF/Game.exe")
check folder-main-gives-the-parts "--ro '$DLF/Game-1.bin' --ro '$DLF/Game.exe' --ro '$DLF/Game.ini' --ro '$DLF/Game_Data' --ro '$DLF/Game_notes.txt' --ro '$DLF/UnityPlayer.dll' --ro '$DLF/data1.cab' --ro '$DLF/extra.OCX'" "$(pf_given "$out")"
check folder-main-starts-in-the-folder "--cwd '$DLF'" "$(pf_cwd "$out")"
check folder-main-is-not-given-whole 0 "$(printf '%s\n' "$out" | grep -c -- "--ro '$DLF' ")"
case $out in "$PSB --ro '$DLF/Game.exe' --ro "*" --cwd '$DLF' -- wine '$DLF/Game.exe'") check folder-main-plan-shape ok ok ;; *) check folder-main-plan-shape "the file first, the folder to start in last" "$out" ;; esac
# another program there gets its own parts, not those of the first one
out=$(pf_plan "$DLF/other.exe")
check folder-main-other-program "--ro '$DLF/UnityPlayer.dll' --ro '$DLF/data1.cab' --ro '$DLF/extra.OCX' --ro '$DLF/other.exe'" "$(pf_given "$out")"
# a package there: the cabinets and libraries next to it
out=$(pf_plan "$DLF/Other.msi")
check folder-main-package "--ro '$DLF/Other.msi' --ro '$DLF/UnityPlayer.dll' --ro '$DLF/data1.cab' --ro '$DLF/extra.OCX'" "$(pf_given "$out")"
# the home folder itself, and a hidden folder of it
cp "$T/app.exe" "$HOME/prog.exe"; echo l > "$HOME/prog.dll"; echo n > "$HOME/notes.txt"
check folder-home-is-a-main-folder "--ro '$HOME/prog.dll' --ro '$HOME/prog.exe'" "$(pf_given "$(pf_plan "$HOME/prog.exe")")"
cp "$T/app.exe" "$HOME/.hidden/prog/x.exe"; echo l > "$HOME/.hidden/prog/y.dll"; echo n > "$HOME/.hidden/prog/z.txt"
check folder-hidden-is-a-main-folder "--ro '$HOME/.hidden/prog/x.exe' --ro '$HOME/.hidden/prog/y.dll'" "$(pf_given "$(pf_plan "$HOME/.hidden/prog/x.exe")")"
rm -f "$HOME/prog.exe" "$HOME/prog.dll" "$HOME/notes.txt"
# a folder below a main folder is the program's own again
mkdir -p "$DLF/Tools/MyTool"
cp "$T/app.exe" "$DLF/Tools/MyTool/t.exe"; echo l > "$DLF/Tools/MyTool/t.dat"
check folder-below-a-main-folder-is-own "$PSB --ro '$DLF/Tools/MyTool/t.exe' --ro '$DLF/Tools/MyTool' --cwd '$DLF/Tools/MyTool' -- wine '$DLF/Tools/MyTool/t.exe'" "$(pf_plan "$DLF/Tools/MyTool/t.exe")"
# the desktop's own list of the main folders: one that was renamed, and one that lies somewhere else
cp "$T/app.exe" "$HOME/Stuff/s.exe"; echo l > "$HOME/Stuff/s.dll"; echo n > "$HOME/Stuff/letter.txt"
cp "$T/app.exe" "$PFT/absdocs/d.exe"; echo l > "$PFT/absdocs/d.dll"; echo n > "$PFT/absdocs/letter.txt"
check folder-not-in-the-list-is-own "--ro '$HOME/Stuff' --ro '$HOME/Stuff/s.exe'" "$(pf_given "$(pf_plan "$HOME/Stuff/s.exe")")"
mkdir -p "$HOME/.config"
printf '# made by the desktop\nXDG_DOWNLOAD_DIR="$HOME/Stuff"\nXDG_DOCUMENTS_DIR="%s"\nXDG_MUSIC_DIR="$HOME/"\nNOT_A_DIR="/"\n' "$PFT/absdocs" > "$HOME/.config/user-dirs.dirs"
check folder-renamed-main-folder "--ro '$HOME/Stuff/s.dll' --ro '$HOME/Stuff/s.exe'" "$(pf_given "$(pf_plan "$HOME/Stuff/s.exe")")"
check folder-main-folder-somewhere-else "--ro '$PFT/absdocs/d.dll' --ro '$PFT/absdocs/d.exe'" "$(pf_given "$(pf_plan "$PFT/absdocs/d.exe")")"
check folder-the-list-does-not-make-others-main "$PSB --ro '$PFT/own/tool.exe' --ro '$PFT/own' --cwd '$PFT/own' -- wine '$PFT/own/tool.exe'" "$(pf_plan "$PFT/own/tool.exe")"
rm -f "$HOME/.config/user-dirs.dirs"
# the top folder of a stick or disk is a main folder; a folder on it is the program's own
cp "$T/app.exe" "$PFT/stick/setup.exe"; echo b > "$PFT/stick/setup-1.bin"; echo a > "$PFT/stick/autorun.inf"; echo p > "$PFT/stick/holiday.jpg"
cp "$T/app.exe" "$PFT/stick/prog/p.exe"; echo q > "$PFT/stick/prog/q.dat"
check folder-top-of-a-stick-is-a-main-folder "--ro '$PFT/stick/setup-1.bin' --ro '$PFT/stick/setup.exe'" "$(pf_given "$(pf_plan "$PFT/stick/setup.exe")")"
check folder-on-a-stick-is-own "--ro '$PFT/stick/prog' --ro '$PFT/stick/prog/p.exe'" "$(pf_given "$(pf_plan "$PFT/stick/prog/p.exe")")"
# no more than 64 parts are given in a main folder
cp "$T/app.exe" "$HOME/Desktop/m.exe"
i=0; while [ "$i" -lt 70 ]; do echo l > "$HOME/Desktop/part$i.dll"; i=$((i + 1)); done
check folder-main-at-most-64-parts 65 "$(pf_plan "$HOME/Desktop/m.exe" | grep -o -- "--ro '[^']*'" | grep -c .)"
# a program of the drive starts in its own folder, and is given nothing
mkdir -p "$DRIVE/drive_c/Program Files/App"
cp "$T/app.exe" "$DRIVE/drive_c/Program Files/App/app.exe"
echo lib > "$DRIVE/drive_c/Program Files/App/helper.dll"       # (the drive is the program's already: nothing of it is given a second time)
check folder-program-of-the-drive-starts-in-its-folder "$PSB --cwd '$DRIVE/drive_c/Program Files/App' -- wine '$DRIVE/drive_c/Program Files/App/app.exe'" "$(pf_plan "$DRIVE/drive_c/Program Files/App/app.exe")"
check folder-program-of-the-drive-switched-off "$PSB -- wine '$DRIVE/drive_c/Program Files/App/app.exe'" "$(PATH=$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" --dry-run "$DRIVE/drive_c/Program Files/App/app.exe" 2>&1)"
rm -rf "$DRIVE/drive_c/Program Files/App"
# names with signs in them reach the sandbox as they are
mkdir -p "$PFT/it's a \$tool"
cp "$T/app.exe" "$PFT/it's a \$tool/t.exe"; echo l > "$PFT/it's a \$tool/t.dll"
rm -f "$T/sandbox.log"
PERSONAL_OS_PROGRAM_FOLDER=1 PATH=$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$PFT/it's a \$tool/t.exe" >/dev/null 2>&1
check folder-names-with-signs "--wineprefix $DRIVE --ro $PFT/it's a \$tool/t.exe --ro $PFT/it's a \$tool --cwd $PFT/it's a \$tool -- wine $PFT/it's a \$tool/t.exe" "$(cat "$T/sandbox.log" 2>/dev/null)"

# a program in a main folder that stops at once because a file is missing: the window says why its other files were not seen
cat > "$FAKE/wine" <<'EOT'
#!/bin/sh
echo '002c:err:wineboot:process_run_key Error running cmd L"C:\\windows\\system32\\winemenubuilder.exe -a -r" (126).' >&2
echo '0024:err:module:import_dll Library engine.dll (which is needed by L"Z:\\home\\x\\Downloads\\Game.exe") not found' >&2
echo '0024:err:module:loader_init Importing dlls for L"Z:\\home\\x\\Downloads\\Game.exe" failed, status c0000135' >&2
exit 53
EOT
chmod +x "$FAKE/wine"
out=$(PERSONAL_OS_PROGRAM_FOLDER=1 PERSONAL_OS_RUNLOG=1 PATH=$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$DLF/Game.exe" 2>&1); rc=$?
check folder-main-missing-file-code 53 "$rc"
case $out in
  *"The program needs a file that is missing or cannot be used: engine.dll. It lies in one of your main folders ($DLF), where a PC program is shown only itself and the files that look like its parts, not your other files. If its other files lie next to it, put the program and all its files into a folder of their own and open it there."*) check folder-main-missing-file-says-why ok ok ;;
  *) check folder-main-missing-file-says-why "the words about the main folder" "$out" ;;
esac
case $out in *"Reset .exe drive"*) check folder-main-missing-file-not-the-other-advice "no word about a new drive" "$out" ;; *) check folder-main-missing-file-not-the-other-advice ok ok ;; esac
# the engine's line about its menu maker (switched off here on purpose, for every run) is not shown as something the program said
case $out in *menubuilder*|*process_run_key*) check stop-words-leave-out-the-menu-maker "no word about the menu maker" "$out" ;; *"What the system said: err:module:import_dll Library engine.dll"*) check stop-words-leave-out-the-menu-maker ok ok ;; *) check stop-words-leave-out-the-menu-maker "the cause, without the menu maker" "$out" ;; esac
case $out in *indows*|*"Wine"*|*" wine "*) check folder-main-missing-file-names-no-other-system "no name" "$out" ;; *) check folder-main-missing-file-names-no-other-system ok ok ;; esac
# ... in its own folder (it was given everything there): the usual words
out=$(PERSONAL_OS_PROGRAM_FOLDER=1 PERSONAL_OS_RUNLOG=1 PATH=$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$PFT/own/tool.exe" 2>&1)
case $out in
  *"The program needs a file that is missing or cannot be used: engine.dll. If it was installed here before"*"Reset .exe drive"*) check folder-own-missing-file-usual-words ok ok ;;
  *) check folder-own-missing-file-usual-words "the usual words" "$out" ;;
esac
case $out in *"main folders"*) check folder-own-missing-file-no-word-about-main-folders "none" "$out" ;; *) check folder-own-missing-file-no-word-about-main-folders ok ok ;; esac
# ... and alone in a main folder (nothing lies next to it that it was not given): the usual words too
mkdir -p "$HOME/Documents"
cp "$T/app.exe" "$HOME/Documents/only.exe"
out=$(PERSONAL_OS_PROGRAM_FOLDER=1 PERSONAL_OS_RUNLOG=1 PATH=$WITH PERSONAL_OS_MEMINFO=$T/ok-meminfo "$OA" "$HOME/Documents/only.exe" 2>&1)
case $out in *"main folders"*) check folder-alone-in-a-main-folder-usual-words "the usual words" "$out" ;; *"Reset .exe drive"*) check folder-alone-in-a-main-folder-usual-words ok ok ;; *) check folder-alone-in-a-main-folder-usual-words "the usual words" "$out" ;; esac
printf '#!/bin/sh\nexit 5\n' > "$FAKE/wine"

printf '%s passed, %s failed\n' "$PASS" "$FAIL"
[ "$FAIL" -eq 0 ]
