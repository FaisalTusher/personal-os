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
# Three ways are tried, each on the same drive:
#   plain         the uninstaller of the test takes its entry out of the registry with "reg delete", as it stands
#   both-views    the same for both views of the registry (/reg:64 and /reg:32), as an uninstaller made for a 32-bit or a
#                 64-bit Windows does for the entry of its own program
#   persistent    as "plain", while Wine's background service is kept running on purpose (wineserver -p), as it is when a
#                 program that was started before is still running in the drive: the service writes its registry files only
#                 now and then (every 30 seconds) and when it ends, so the list shows the program for a while
#
# The container has no user namespaces, so the sandbox cannot be made here: the uninstaller is run without it
# (--no-sandbox), and the script waits for Wine's service the way the sandbox does (wineserver -w) before it reads the
# registry files, which the service writes when it ends.
#
# It changes nothing in the project. It is meant for a container that is thrown away, as administrator, with a network.
#
# Usage (inside the container):  sh desktop/tests/uninstall-check.sh [--out DIR]
# Prints "RESULT NAME: ..." for each way and exits 1 when the program was still in the list after "plain" or "both-views".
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
apt-get -o Acquire::Retries=5 install -y --no-install-recommends xvfb xauth procps python3 util-linux coreutils >/tmp/tools.log 2>&1 \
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
cp "$OUT/plain.bat" "$OUT/persistent.bat"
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
  cp "$OUT/$variant.bat" "$D/drive_c/boot-test-uninstall.bat"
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
  [ "$variant" = persistent ] || [ "$after" = 0 ] || ALL_OK=no
done
rm -f "$D/drive_c/boot-test-register.bat" "$D/drive_c/boot-test-uninstall.bat" "$D/drive_c/boot-test-mark.txt" "$D/drive_c/boot-test-un.log"
pkill -u tester >/dev/null 2>&1
[ "$ALL_OK" = yes ]
