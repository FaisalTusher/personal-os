#!/bin/sh
# uninstall-check.sh - after a PC program was taken away with its own uninstaller, is it gone from the list of programs?
#
# The boot test of the image does this on the installed system (the scene "uninstalling a PC program"): a program is
# registered the way an installer does it (a name, a version, a maker, a size and the command that takes it away),
# "open-app --uninstall" runs that command through Wine's own uninstaller, and the list that personal-os-pc-menu reads from
# the drive's registry files must not hold the program afterwards. That scene needs the whole image (50 minutes). This script
# does the same on a throw-away Debian 13 with the real Wine of the layer, in a few minutes, and says what it finds at each
# step, so that a failure can be looked into at once.
#
# Six things are tried, each on the same drive:
#   plain         the uninstaller of the test takes its entry out of the registry with "reg delete", as it stands. Said, not
#                 judged: the test registers its entry with the 32-bit "cmd" that "wine cmd" starts (the 32-bit view of the
#                 registry, Wow6432Node), while Wine's uninstaller starts the uninstall command with its own 64-bit "cmd", so a
#                 plain "reg delete" looks in the 64-bit view and finds nothing. That is what the boot test of the image met
#                 first. A real uninstaller takes its entry out of the view that it wrote it into.
#   both-views    the same for both views of the registry (/reg:64 and /reg:32). Judged: the program has to be gone from the list.
#   persistent    as "both-views", while Wine's background service is kept running on purpose (wineserver -p), as it is when a
#                 program that was started before is still running in the drive: the service writes its registry files only
#                 now and then (every 30 seconds) and when it ends, so the list shows the program for a while. Said, not judged.
#   7-Zip         a real program: its installer is run quietly, its uninstall command is made quiet too (nobody is here to press
#                 the button), and "open-app --uninstall 7-Zip" has to take it away. Judged (when the installer can be fetched).
#   7-Zip, quick  the same program installed again from its installer program and taken away the quick way, "open-app
#                 --remove-exe-program 7-Zip" (the folder with a file of the test in it, the entry and the shortcuts go, Wine's
#                 uninstaller is not asked); installed once more afterwards. Judged (when the installer can be fetched).
#   .msi          the package of 7-Zip (an installer package, the other kind of installer that people double-click), from its makers:
#                 installed without questions through the launcher; what the installer service of Wine wrote about it in the registry
#                 files is printed (the code of the package, the lists of its files); taken away with "open-app --uninstall KEY" (the
#                 launcher asks the installer service, without questions); installed again and taken away the quick way, "open-app
#                 --remove-exe-program KEY" (the folder, the entry and the installer's record go, Wine is not asked); installed a
#                 third time, which has to put the files back (the record that is left would make the installer service believe
#                 that the package is there already). What Wine's own uninstaller does with the same package is said, not judged.
#                 Judged (when the package can be fetched).
#
# The container has no user namespaces, so the sandbox cannot be made here: the uninstaller is run without it
# (--no-sandbox), and the script waits for Wine's service the way the sandbox does (wineserver -w) before it reads the
# registry files, which the service writes when it ends.
#
# It changes nothing in the project. It is meant for a container that is thrown away, as administrator, with a network.
#
# Usage (inside the container):  sh desktop/tests/uninstall-check.sh [--out DIR]
# Prints "RESULT NAME: ..." for each way and exits 1 when the program was still in the list after "both-views" or after 7-Zip's own
# uninstaller, or when 7-Zip was not taken away the quick way or not installed again afterwards, or when a package was not taken away by
# the launcher (both ways) or not installed again afterwards.
set -u

OUT=/tmp/uninstall-check
while [ "$#" -gt 0 ]; do
  case $1 in
    --out) OUT=${2:?}; shift 2 ;;
    *) echo "uninstall-check: unknown word $1" >&2; exit 2 ;;
  esac
done
[ "$(id -u)" = 0 ] || { echo "uninstall-check: run it as administrator, in a container made to be thrown away" >&2; exit 2; }
REPO=$(cd "$(dirname "$0")/../.." && pwd -P)
MODULE=$REPO/desktop/modules/exe.module
PACKAGES=$(sed -n 's/^PACKAGES="\(.*\)"$/\1/p' "$MODULE" | head -n 1)
[ -n "$PACKAGES" ] || { echo "uninstall-check: no PACKAGES line in $MODULE" >&2; exit 2; }
mkdir -p "$OUT"

export DEBIAN_FRONTEND=noninteractive
dpkg --add-architecture i386
apt-get -o Acquire::Retries=5 update >/dev/null 2>&1 || { echo "apt-get update failed"; exit 1; }
echo "--- the packages of the .exe layer: $PACKAGES"
# shellcheck disable=SC2086  # the list is words on purpose
apt-get -o Acquire::Retries=5 install -y --no-install-recommends $PACKAGES >/tmp/layer.log 2>&1 \
  || { echo "install of the layer FAILED"; tail -n 10 /tmp/layer.log | cut -c 1-200; exit 1; }
apt-get -o Acquire::Retries=5 install -y --no-install-recommends xvfb xauth procps python3 util-linux coreutils curl ca-certificates >/tmp/tools.log 2>&1 \
  || { echo "install of the tools FAILED"; tail -n 10 /tmp/tools.log | cut -c 1-200; exit 1; }
SERVICES=
for f in /usr/lib/wine/wineserver*; do [ -e "$f" ] && SERVICES="$SERVICES ${f##*/}"; done
echo "wine: $(wine --version 2>&1 | head -n 1); the service of Wine is called:$SERVICES"

# an ordinary user runs the programs, as on the real system (the launcher refuses to run programs as administrator)
if ! id tester >/dev/null 2>&1; then useradd -m -s /bin/sh tester; fi
D=/home/tester/.local/share/personal-os/wine/default
mkdir -p "$(dirname "$D")"
chown -R tester /home/tester "$OUT"
Xvfb :77 -screen 0 1024x768x24 >/tmp/xvfb.log 2>&1 &
sleep 3

cat > "$OUT/env.sh" <<EOF
export HOME=/home/tester XDG_RUNTIME_DIR=/tmp/xdg-tester DISPLAY=:77
export WINEPREFIX=$D
export WINEDEBUG=-all WINEDLLOVERRIDES='mscoree=d;mshtml=d;winemenubuilder.exe=d;winedbg.exe=d'
export PATH=$REPO/launcher/bin:$REPO/desktop/bin:/usr/local/bin:/usr/bin:/bin
export PERSONAL_OS_NO_WINDOW=1 PERSONAL_OS_NO_RUNNER=1 PERSONAL_OS_NO_NOTICE=1
mkdir -p "\$XDG_RUNTIME_DIR"; chmod 700 "\$XDG_RUNTIME_DIR"
cd "\$HOME"
EOF
chmod 644 "$OUT/env.sh"

# tw SECONDS COMMAND...: as the ordinary user, in the drive's environment, with a time limit
tw() {
  _tw_limit=$1; shift
  su tester -c ". $OUT/env.sh; timeout -k 5 $_tw_limit $*"
}
# wait_server: until Wine's service of the drive has ended; it writes the registry files when it ends
wait_server() {
  tw 90 "wineserver -w" >/dev/null 2>&1
  _n=0
  while pgrep -f 'wineserver' >/dev/null 2>&1 && [ "$_n" -lt 40 ]; do sleep 0.5; _n=$((_n + 1)); done
  if pgrep -f 'wineserver' >/dev/null 2>&1; then
    echo "  (Wine's service was still there after the wait: $(pgrep -af wineserver | head -n 2 | cut -c 1-120 | tr '\n' ';'))"
  fi
}
# count FILE: how many lines of a file name the program (0 when there is no such file)
count() { grep -c 'PersonalOSBootTest' "$1" 2>/dev/null || true; }
# listed: how many times the list of programs that can be taken away holds the test program
listed() { tw 60 "personal-os-pc-menu installed" 2>/dev/null | grep -c '^PersonalOSBootTest|' || true; }
# in_file: what the registry file says about the program (the lines that name it)
in_file() { grep -n 'PersonalOSBootTest' "$D/system.reg" 2>/dev/null | head -n 3 | cut -c 1-120 | tr '\n' ' '; }

echo "--- the drive"
t0=$(date +%s)
tw 400 "wineboot --init" >"$OUT/wineboot.txt" 2>&1
wait_server
echo "wineboot ended after $(($(date +%s) - t0)) s; system.reg: $([ -f "$D/system.reg" ] && echo there || echo MISSING)"
[ -f "$D/system.reg" ] || { echo "RESULT drive: not made"; exit 1; }
echo "what Wine's uninstaller lists by itself: $(tw 60 'wine uninstaller --list' 2>&1 | head -n 3 | tr '\n' ';' | cut -c 1-200)"
wait_server

KEY='HKLM\Software\Microsoft\Windows\CurrentVersion\Uninstall\PersonalOSBootTest'
KEY_SED=$(printf '%s' "$KEY" | sed 's/\\/\\\\/g')
# the registration, as the boot test makes it
sed 's/$/\r/' > "$OUT/register.bat" <<EOF
@echo off
reg add "$KEY" /v DisplayName /t REG_SZ /d "Boot Test Program" /f
reg add "$KEY" /v DisplayVersion /t REG_SZ /d "1.2.3" /f
reg add "$KEY" /v Publisher /t REG_SZ /d "Test Maker" /f
reg add "$KEY" /v EstimatedSize /t REG_DWORD /d 5120 /f
reg add "$KEY" /v UninstallString /t REG_SZ /d "cmd /c C:\\boot-test-uninstall.bat" /f
EOF
# the ways of taking the entry away, each with a log of what every step said
sed -e "s|@KEY@|$KEY_SED|g" -e 's/$/\r/' > "$OUT/plain.bat" <<'EOF'
@echo off
echo start >> C:\boot-test-un.log
del C:\boot-test-mark.txt >> C:\boot-test-un.log 2>&1
reg delete "@KEY@" /f >> C:\boot-test-un.log 2>&1
echo reg delete ended with %errorlevel% >> C:\boot-test-un.log
reg query "@KEY@" >> C:\boot-test-un.log 2>&1
echo reg query ended with %errorlevel% >> C:\boot-test-un.log
exit /b 0
EOF
sed -e "s|@KEY@|$KEY_SED|g" -e 's/$/\r/' > "$OUT/both-views.bat" <<'EOF'
@echo off
echo start >> C:\boot-test-un.log
del C:\boot-test-mark.txt >> C:\boot-test-un.log 2>&1
reg delete "@KEY@" /f /reg:64 >> C:\boot-test-un.log 2>&1
echo reg delete 64 ended with %errorlevel% >> C:\boot-test-un.log
reg delete "@KEY@" /f /reg:32 >> C:\boot-test-un.log 2>&1
echo reg delete 32 ended with %errorlevel% >> C:\boot-test-un.log
reg query "@KEY@" /reg:64 >> C:\boot-test-un.log 2>&1
echo reg query 64 ended with %errorlevel% >> C:\boot-test-un.log
reg query "@KEY@" /reg:32 >> C:\boot-test-un.log 2>&1
echo reg query 32 ended with %errorlevel% >> C:\boot-test-un.log
exit /b 0
EOF

ALL_OK=yes
for variant in plain both-views persistent; do
  echo "--- the way: $variant"
  cp "$OUT/register.bat" "$D/drive_c/boot-test-register.bat"
  if [ "$variant" = plain ]; then cp "$OUT/plain.bat" "$D/drive_c/boot-test-uninstall.bat"; else cp "$OUT/both-views.bat" "$D/drive_c/boot-test-uninstall.bat"; fi
  echo "made by the test" > "$D/drive_c/boot-test-mark.txt"
  rm -f "$D/drive_c/boot-test-un.log"
  chown tester "$D/drive_c"/boot-test-*
  tw 120 "wine cmd /c 'C:\\boot-test-register.bat'" >"$OUT/$variant-register.txt" 2>&1
  wait_server
  echo "registered: the list holds the program $(listed) time(s) (one is right); the registry file names it on $(count "$D/system.reg") line(s)"
  if [ "$variant" = persistent ]; then
    tw 30 "wineserver -p" >/dev/null 2>&1
    sleep 2
    echo "Wine's service kept running on purpose: $(pgrep -af 'wineserver' | head -n 1 | cut -c 1-100)"
  fi
  t0=$(date +%s)
  tw 150 "open-app --no-sandbox --force --uninstall PersonalOSBootTest" >"$OUT/$variant-uninstall.txt" 2>&1
  rc=$?
  echo "open-app --uninstall: exit status $rc after $(($(date +%s) - t0)) s; says: $(tr '\n' ' ' < "$OUT/$variant-uninstall.txt" | cut -c 1-300)"
  echo "its mark: $([ -e "$D/drive_c/boot-test-mark.txt" ] && echo still there || echo gone)"
  echo "what the batch file said: $(tr '\r\n' '  ' < "$D/drive_c/boot-test-un.log" 2>/dev/null | cut -c 1-700)"
  echo "right after it: the registry file names the program on $(count "$D/system.reg") line(s); the list holds it $(listed) time(s)"
  if [ "$variant" = persistent ]; then
    sleep 35
    echo "35 s later, the service still running: the registry file names the program on $(count "$D/system.reg") line(s); the list holds it $(listed) time(s)"
    tw 30 "wineserver -k" >/dev/null 2>&1
  fi
  wait_server
  echo "after Wine's service ended: the registry file names the program on $(count "$D/system.reg") line(s) $(in_file)"
  after=$(listed)
  echo "RESULT $variant: the list holds the program afterwards $after time(s) (none is right)"
  [ "$variant" != both-views ] || [ "$after" = 0 ] || ALL_OK=no
done
rm -f "$D/drive_c/boot-test-register.bat" "$D/drive_c/boot-test-uninstall.bat" "$D/drive_c/boot-test-mark.txt" "$D/drive_c/boot-test-un.log"

echo "--- a real program: 7-Zip, taken away with its own uninstaller"
Z=/tmp/7z-setup.exe
# its_command: the uninstall command of 7-Zip as the registry file holds it (the file is written when Wine's service ends)
its_command() { grep -a -A 12 -F 'CurrentVersion\\Uninstall\\7-Zip]' "$D/system.reg" 2>/dev/null | grep -a '"UninstallString"=' | head -n 1 | cut -c 1-120; }
# seven_zip WAY: installs 7-Zip quietly, makes its uninstall command quiet (nobody is here to press a button) the way WAY says,
# takes it away with "open-app --uninstall 7-Zip", and says what is left. WAY is "quoted" (the command as 7-Zip itself writes
# its quiet one: the path in quotes, then /S) or "unquoted" (the path without quotes and /S after it, which Windows runs by
# trying the path word by word, and which the program then reads its own command line from). -> SEVEN_LEFT, the number of
# times the list holds the program afterwards
seven_zip() {
  tw 300 "wine $Z /S" >"$OUT/7zip-install-$1.txt" 2>&1
  wait_server
  echo "installed: $(find "$D/drive_c/Program Files/7-Zip" -maxdepth 1 -printf '%f ' 2>/dev/null | cut -c 1-100); the list: $(tw 60 'personal-os-pc-menu installed' 2>/dev/null | grep '^7-Zip|' | cut -c 1-100)"
  if [ "$1" = quoted ]; then
    _cmd='\"C:\Program Files\7-Zip\Uninstall.exe\" /S'
  else
    _cmd='C:\Program Files\7-Zip\Uninstall.exe /S'
  fi
  printf '@echo off\r\nreg add "HKLM\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\7-Zip" /v UninstallString /t REG_SZ /d "%s" /f /reg:64\r\n' "$_cmd" > "$D/drive_c/quiet-7zip.bat"
  chown tester "$D/drive_c/quiet-7zip.bat"
  tw 120 "wine cmd /c 'C:\\quiet-7zip.bat'" >"$OUT/7zip-quiet-$1.txt" 2>&1
  wait_server
  rm -f "$D/drive_c/quiet-7zip.bat"
  echo "its command now: $(its_command)"
  t0=$(date +%s)
  tw 200 "open-app --no-sandbox --force --uninstall 7-Zip" >"$OUT/7zip-uninstall-$1.txt" 2>&1
  rc=$?
  echo "open-app --uninstall 7-Zip: exit status $rc after $(($(date +%s) - t0)) s; says: $(tr '\n' ' ' < "$OUT/7zip-uninstall-$1.txt" | cut -c 1-300)"
  echo "right after it: programs of the drive still running: $(pgrep -af -i 'Uninstall|Au_|nsu|7-Zip' | cut -c 1-100 | head -n 4 | tr '\n' ';')"
  echo "right after it, in Wine's service: $(tw 60 'wine reg query "HKLM\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\7-Zip" /v DisplayName /reg:64' 2>&1 | grep -v '^$' | head -n 2 | cut -c 1-100 | tr '\n' ';')"
  wait_server
  echo "its folder afterwards: $([ -d "$D/drive_c/Program Files/7-Zip" ] && echo "still there: $(find "$D/drive_c/Program Files/7-Zip" -maxdepth 1 -printf '%f ' | cut -c 1-120)" || echo gone)"
  SEVEN_LEFT=$(tw 60 'personal-os-pc-menu installed' 2>/dev/null | grep -c '^7-Zip|')
  echo "its command in the registry file: $(its_command); the file names 7-Zip on $(grep -a -c -i '7-zip' "$D/system.reg" 2>/dev/null) line(s)"
  echo "its entry in the registry file: $(grep -a -c -F 'CurrentVersion\\Uninstall\\7-Zip]' "$D/system.reg" 2>/dev/null) section(s) (7-Zip's own uninstaller leaves it; the list does not show a program whose uninstaller is gone)"
}
if curl -fsSL --retry 3 --max-time 120 -o "$Z" https://www.7-zip.org/a/7z2409-x64.exe && [ -s "$Z" ]; then
  chmod 644 "$Z"
  seven_zip quoted
  echo "RESULT 7-Zip with its own quiet command: the list holds the program afterwards $SEVEN_LEFT time(s) (none is right)"
  [ "$SEVEN_LEFT" = 0 ] || ALL_OK=no
  echo "--- 7-Zip again, with the command written without quotes (said, not judged)"
  seven_zip unquoted
  echo "RESULT 7-Zip with the unquoted command: the list holds the program afterwards $SEVEN_LEFT time(s)"
else
  echo "RESULT 7-Zip: the installer could not be fetched, so this was not tried"
fi

echo "--- a real program from an installer program (.exe), taken away the quick way (Remove): 7-Zip"
# its_folder: what 7-Zip's folder holds (a few names), or gone
its_folder() {
  if [ -d "$D/drive_c/Program Files/7-Zip" ]; then
    echo "there: $(find "$D/drive_c/Program Files/7-Zip" -maxdepth 1 -printf '%f ' | cut -c 1-80)"
  else
    echo gone
  fi
}
# its_shortcuts: the shortcuts of 7-Zip that the installer put into the Start menu and onto the desktop (their names), or none
its_shortcuts() {
  _s=$(find "$D/drive_c" -iname '*.lnk' 2>/dev/null | grep -i '7-zip' | sed 's|.*/||' | sort | tr '\n' ';')
  echo "${_s:-none}"
}
# its_entries: how many sections of the registry file are the entry of 7-Zip's own installer program
its_entries() { grep -a -c -F 'CurrentVersion\\Uninstall\\7-Zip]' "$D/system.reg" 2>/dev/null || true; }
if [ -s "$Z" ]; then
  rm -rf "${D:?}/drive_c/Program Files/7-Zip"
  tw 300 "wine $Z /S" >"$OUT/7zip-install-remove.txt" 2>&1
  wait_server
  echo "installed: the folder: $(its_folder); the list: $(tw 60 'personal-os-pc-menu installed' 2>/dev/null | grep '^7-Zip|' | cut -c 1-100); its entry in the registry file: $(its_entries) section(s); its shortcuts: $(its_shortcuts)"
  echo "its entry: $(grep -a -A 16 -F 'CurrentVersion\\Uninstall\\7-Zip]' "$D/system.reg" | grep -a -e 'InstallLocation' -e 'DisplayIcon' -e 'UninstallString' -e 'WindowsInstaller' | cut -c 1-150 | tr '\n' ';')"
  echo "what the program says it is: kind $(tw 60 "personal-os-pc-menu kind '7-Zip'" 2>&1 | head -n 1)"
  if [ ! -f "$D/drive_c/Program Files/7-Zip/7z.exe" ]; then
    echo "RESULT exe-remove: 7-Zip was not installed from its installer program, so the quick way was not tried"
    ALL_OK=no
  else
    echo "the folder holds a file of the test, which the installer did not bring: it has to go with the folder"
    echo test > "$D/drive_c/Program Files/7-Zip/made-by-the-test.txt"
    chown tester "$D/drive_c/Program Files/7-Zip/made-by-the-test.txt"
    t0=$(date +%s)
    tw 120 "open-app --no-sandbox --force --remove-exe-program 7-Zip" >"$OUT/7zip-remove.txt" 2>&1
    rc=$?
    echo "open-app --remove-exe-program: exit status $rc after $(($(date +%s) - t0)) s; says: $(tr '\n' '|' < "$OUT/7zip-remove.txt" | cut -c 1-400)"
    wait_server
    LEFT_IN_LIST=$(tw 60 'personal-os-pc-menu installed' 2>/dev/null | grep -c '^7-Zip|')
    echo "afterwards: the folder: $(its_folder); the list holds it $LEFT_IN_LIST time(s); its entry in the registry file: $(its_entries) section(s); its shortcuts: $(its_shortcuts)"
    echo "what the registry file still says about 7-Zip (keys that the program wrote outside its own entry; not taken away, said, not judged): $(grep -a -c -i '7-zip' "$D/system.reg" 2>/dev/null || true) line(s), in these sections:"
    awk '/^\[/ { section = $0 } tolower($0) ~ /7-zip/ { seen[substr(section, 1, 130)] = 1 } END { for (s in seen) print "    " s }' "$D/system.reg" 2>/dev/null | sort | head -n 20
    if [ "$rc" = 0 ] && [ ! -d "$D/drive_c/Program Files/7-Zip" ] && [ "$LEFT_IN_LIST" = 0 ] && [ "$(its_entries)" = 0 ]; then
      echo "RESULT exe-remove: 7-Zip was taken away the quick way (the folder and the entry are gone, the list does not hold it)"
    else
      echo "RESULT exe-remove: 7-Zip was NOT taken away completely (exit status $rc)"
      ALL_OK=no
    fi
    tw 120 "open-app --no-sandbox --force --remove-exe-program 7-Zip" >"$OUT/7zip-remove-again.txt" 2>&1
    echo "asked a second time (nothing is there to take away; said, not judged): exit status $?; says: $(tr '\n' '|' < "$OUT/7zip-remove-again.txt" | cut -c 1-200)"
    tw 300 "wine $Z /S" >"$OUT/7zip-install-after-remove.txt" 2>&1
    wait_server
    if [ -f "$D/drive_c/Program Files/7-Zip/7z.exe" ]; then
      echo "RESULT exe-reinstall: 7-Zip was installed again after the quick way took it away"
    else
      echo "RESULT exe-reinstall: 7-Zip was NOT installed again after the quick way took it away"
      ALL_OK=no
    fi
    echo "the program that was installed again says: $(tw 60 "wine 'C:\\Program Files\\7-Zip\\7z.exe'" 2>/dev/null | tr -d '\r' | grep -v '^$' | head -n 1 | cut -c 1-100)"
  fi
else
  echo "RESULT exe-remove: the installer program could not be fetched, so this was not tried"
fi

echo "--- an installer package (.msi): the package of 7-Zip, from its makers"
M=/tmp/7z-setup.msi
# msi_key: the key of the program that came from the package, as the list of programs holds it (a product code in braces)
msi_key() { tw 60 'personal-os-pc-menu installed' 2>/dev/null | awk -F'|' '$1 ~ /^[{]/ && index($2, "7-Zip") { print $1; exit }'; }
# squashed CODE: how the installer service of Wine writes a product code in the registry files (written out here on its own, not by
# the program that is tried)
squashed() {
  python3 -I -c '
import sys
digits = sys.argv[1].strip("{}").replace("-", "")
print("".join([digits[7 - at] for at in range(8)] + [digits[11 - at] for at in range(4)] + [digits[15 - at] for at in range(4)]
              + [digits[16 + 2 * at + 1 - side] for at in range(8) for side in range(2)]).upper())' "$1"
}
# listed_key: the key of the package in the list of programs, or none
listed_key() { _k=$(msi_key); echo "${_k:-none}"; }
# record_lines: how many lines of the registry file hold the squashed code (the installer service's record of the package)
record_lines() { grep -a -c -i "$1" "$D/system.reg" 2>/dev/null || true; }
# record_rest CODE: the lines of the registry file that hold the squashed code, each with the section that it is in (at most 40)
record_rest() {
  awk -v code="$1" '/^\[/ { section = $0; next } index(toupper($0), code) { print "    " substr(section, 1, 140) "  =>  " substr($0, 1, 90) }' "$D/system.reg" 2>/dev/null | head -n 40
}
# install_package WORD: installs the package without questions the way the launcher does it and says what came of it. -> PKEY (the
# key of the program in the list, empty when there is none), PKG_RC
install_package() {
  t0=$(date +%s)
  tw 300 "open-app --no-sandbox --force $M /qn" >"$OUT/msi-install-$1.txt" 2>&1
  PKG_RC=$?
  wait_server
  PKEY=$(msi_key)
  echo "installed ($1): exit status $PKG_RC after $(($(date +%s) - t0)) s; the folder: $(its_folder); the key in the list: ${PKEY:-none}; says: $(tail -n 2 "$OUT/msi-install-$1.txt" | tr '\n' ' ' | cut -c 1-200)"
}
if curl -fsSL --retry 3 --max-time 120 -o "$M" https://www.7-zip.org/a/7z2409-x64.msi && [ -s "$M" ]; then
  chmod 644 "$M"
  echo "the package: $(stat -c %s "$M") bytes, sha256 $(sha256sum "$M" | cut -c 1-64)"
  rm -rf "${D:?}/drive_c/Program Files/7-Zip"
  # the entry that 7-Zip's own uninstaller leaves behind (see above) names the same folder as the package does, and the quick way
  # keeps a folder that another entry names: it is taken away first
  for view in 64 32; do
    tw 60 "wine reg delete \"HKLM\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\7-Zip\" /f /reg:$view" >/dev/null 2>&1
  done
  wait_server
  echo "the entry of the other installer of 7-Zip is gone from the registry file: $(grep -a -c -F 'CurrentVersion\\Uninstall\\7-Zip]' "$D/system.reg" 2>/dev/null || true) section(s) of it are left"
  install_package first
  if [ -z "$PKEY" ] || [ ! -f "$D/drive_c/Program Files/7-Zip/7z.exe" ]; then
    echo "RESULT msi: the package was not installed through the launcher, so nothing more was tried"
    ALL_OK=no
  else
    SQ=$(squashed "$PKEY")
    echo "what Wine's installer service wrote: the code $PKEY is written $SQ"
    echo "  its entry: $(grep -a -A 16 -F "CurrentVersion\\\\Uninstall\\\\$PKEY]" "$D/system.reg" | grep -a -e 'WindowsInstaller' -e 'UninstallString' -e 'InstallLocation' -e 'DisplayIcon' -e 'SystemComponent' | cut -c 1-150 | tr '\n' ';')"
    echo "  the lines of the registry file that name the code, all in all: $(record_lines "$SQ"); each with its section:"
    record_rest "$SQ"
    echo "what the program says the package is: kind $(tw 60 "personal-os-pc-menu kind '$PKEY'" 2>&1 | head -n 1)"

    echo "--- the package taken away with the launcher (Wine's installer service, without questions)"
    t0=$(date +%s)
    tw 240 "open-app --no-sandbox --force --uninstall '$PKEY'" >"$OUT/msi-uninstall.txt" 2>&1
    rc=$?
    echo "open-app --uninstall: exit status $rc after $(($(date +%s) - t0)) s; says: $(tr '\n' ' ' < "$OUT/msi-uninstall.txt" | cut -c 1-300)"
    wait_server
    echo "afterwards: the folder: $(its_folder); the list: $(listed_key); record lines: $(record_lines "$SQ")"
    record_rest "$SQ"
    if [ "$rc" = 0 ] && [ ! -d "$D/drive_c/Program Files/7-Zip" ] && [ -z "$(msi_key)" ]; then
      echo "RESULT msi-uninstall: the package was taken away (the folder is gone, the list does not hold it)"
    else
      echo "RESULT msi-uninstall: the package was NOT taken away (exit status $rc)"
      ALL_OK=no
    fi

    echo "--- the package installed again, and taken away the quick way (Remove)"
    install_package second
    if [ -z "$PKEY" ] || [ ! -f "$D/drive_c/Program Files/7-Zip/7z.exe" ]; then
      echo "RESULT msi-remove: the package was not installed again, so the quick way was not tried"
      ALL_OK=no
    else
      echo "the folder holds a file of the test, which the package did not bring: it has to go with the folder"
      echo test > "$D/drive_c/Program Files/7-Zip/made-by-the-test.txt"
      chown tester "$D/drive_c/Program Files/7-Zip/made-by-the-test.txt"
      t0=$(date +%s)
      tw 120 "open-app --remove-exe-program '$PKEY'" >"$OUT/msi-remove.txt" 2>&1
      rc=$?
      echo "open-app --remove-exe-program: exit status $rc after $(($(date +%s) - t0)) s; says: $(tr '\n' '|' < "$OUT/msi-remove.txt" | cut -c 1-400)"
      wait_server
      echo "afterwards: the folder: $(its_folder); the list: $(listed_key); record lines: $(record_lines "$SQ"); the registry file names 7-Zip's package on $(grep -a -c -F "$PKEY" "$D/system.reg" 2>/dev/null || true) line(s)"
      record_rest "$SQ"
      if [ "$rc" = 0 ] && [ ! -d "$D/drive_c/Program Files/7-Zip" ] && [ -z "$(msi_key)" ] && [ "$(record_lines "$SQ")" = 0 ]; then
        echo "RESULT msi-remove: the package was taken away the quick way (the folder, the entry and the installer's record are gone)"
      else
        echo "RESULT msi-remove: the package was NOT taken away completely (exit status $rc)"
        ALL_OK=no
      fi

      echo "--- the package installed a third time, after the quick way: has it put its files back?"
      install_package third
      if [ -n "$PKEY" ] && [ -f "$D/drive_c/Program Files/7-Zip/7z.exe" ]; then
        echo "RESULT msi-reinstall: the package was installed again after the quick way took it away"
      else
        echo "RESULT msi-reinstall: the package was NOT installed again after the quick way took it away"
        ALL_OK=no
      fi
      echo "the program that was installed again says: $(tw 60 "wine 'C:\\Program Files\\7-Zip\\7z.exe'" 2>/dev/null | tr -d '\r' | grep -v '^$' | head -n 1 | cut -c 1-100)"

      echo "--- Wine's own uninstaller with the same package (the way Settings took it away before; said, not judged)"
      wait_server
      t0=$(date +%s)
      tw 120 "wine uninstaller --remove '$PKEY'" >"$OUT/msi-wine-uninstaller.txt" 2>&1
      rc=$?
      echo "wine uninstaller --remove: exit status $rc after $(($(date +%s) - t0)) s (124 or 137 = it was stopped after the time ran out); says: $(tr '\n' ' ' < "$OUT/msi-wine-uninstaller.txt" | cut -c 1-300)"
      echo "right after it, programs of the drive still running: $(pgrep -af -i 'msiexec|7z' | cut -c 1-100 | head -n 4 | tr '\n' ';')"
      tw 30 "wineserver -k" >/dev/null 2>&1
      wait_server
      echo "afterwards: the folder: $(its_folder); the list: $(listed_key)"
    fi
  fi
else
  echo "RESULT msi: the package could not be fetched, so this was not tried"
fi
pkill -u tester >/dev/null 2>&1
[ "$ALL_OK" = yes ]
