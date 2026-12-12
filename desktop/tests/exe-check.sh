#!/bin/sh
# exe-check.sh - do well-known .exe programs start under Debian 13's Wine, the way the .exe layer sets it up?
#
# People try the same few programs first: a small tool they have downloaded, a text editor, an SSH client, a USB writer.
# This script puts the packages of the .exe layer on a throw-away Debian 13 as the switch program does (no recommended
# packages, the 32-bit side added), makes a ".exe drive" the way open-app does (wineboot --init, with the .NET and
# web-page add-ons off) and starts each program for a while on a screen that is only in memory (Xvfb): first plainly, then
# in this system's sandbox (when the container lets the sandbox be made). Of each it prints whether it was still running,
# the titles of the windows it opened and what Wine said about it. A picture of the screen is printed (as text) for the
# ones that did not show a window of their own, so that a crash message can be read.
#
# Then it starts the USB writer (which cannot work under Wine: it asks Windows' disk service for the disks, and that
# service is not there) several times, each time with Wine's crash windows ("Wine Debugger", "Program Error") switched off in a
# different way, on a screen of its own, and prints which windows are left and whether the program ended by itself, so that
# the quiet way can be picked by what Wine does and not by what it is remembered to do.
#
# It changes nothing in the project. It is meant for a container that is thrown away, as administrator, with a network;
# the programs are downloaded from their makers' own pages and run only there.
#
# Usage (inside the container):  sh desktop/tests/exe-check.sh [--out DIR] [--recommends]
#   --recommends  also run again with Wine's recommended packages installed (what a plain "apt install wine" brings)
set -u

OUT=/tmp/exe-check
RECOMMENDS=0
while [ "$#" -gt 0 ]; do
  case $1 in
    --out) OUT=${2:?}; shift 2 ;;
    --recommends) RECOMMENDS=1; shift ;;
    *) echo "exe-check: unknown word $1" >&2; exit 2 ;;
  esac
done
[ "$(id -u)" = 0 ] || { echo "exe-check: run it as administrator, in a container made to be thrown away" >&2; exit 2; }
REPO=$(cd "$(dirname "$0")/../.." && pwd -P)
MODULE=$REPO/desktop/modules/exe.module
SANDBOX=$REPO/launcher/bin/personal-os-sandbox
PACKAGES=$(sed -n 's/^PACKAGES="\(.*\)"$/\1/p' "$MODULE" | head -n 1)
[ -n "$PACKAGES" ] || { echo "exe-check: no PACKAGES line in $MODULE" >&2; exit 2; }
mkdir -p "$OUT/dl" "$OUT/pics"
DL=$OUT/dl

export DEBIAN_FRONTEND=noninteractive
dpkg --add-architecture i386
apt-get -o Acquire::Retries=5 update >/dev/null 2>&1 || { echo "apt-get update failed"; exit 1; }
echo "--- the packages of the .exe layer: $PACKAGES"
# shellcheck disable=SC2086  # the list is words on purpose
apt-get -o Acquire::Retries=5 install -y --no-install-recommends $PACKAGES >/tmp/layer.log 2>&1 \
  || { echo "install of the layer FAILED"; tail -n 10 /tmp/layer.log | cut -c 1-200; exit 1; }
apt-get -o Acquire::Retries=5 install -y --no-install-recommends xvfb xauth x11-utils x11-apps xdotool imagemagick \
  bubblewrap curl ca-certificates unzip python3 procps gcc-mingw-w64-x86-64 >/tmp/tools.log 2>&1 \
  || { echo "install of the tools FAILED"; tail -n 10 /tmp/tools.log | cut -c 1-200; exit 1; }
echo "wine: $(wine --version 2>&1 | head -n 1)   bubblewrap: $(bwrap --version 2>&1 | head -n 1)"

# an ordinary user runs the programs, as on the real system (the sandbox and Wine refuse to run as administrator)
if ! id tester >/dev/null 2>&1; then useradd -m -s /bin/sh tester; fi
chown -R tester "$OUT"

# ---- the programs ----------------------------------------------------------------------------------------------
echo "--- getting the programs from their makers' pages"
latest_tag() { # PROJECT-PAGE -> its latest tag, from the redirect of ".../releases/latest"
  curl -fsSL --retry 3 --max-time 60 -o /dev/null -w '%{url_effective}' "$1/releases/latest" 2>/dev/null | sed 's|.*/tag/||'
}
get() { # NAME URL -> $DL/NAME (or nothing)
  if curl -fsSL --retry 3 --max-time 180 -o "$DL/$1" "$2" 2>/dev/null && [ -s "$DL/$1" ]; then
    echo "  got $1: $(wc -c < "$DL/$1") bytes, sha256 $(sha256sum "$DL/$1" | cut -c 1-16)..."
  else
    rm -f "$DL/$1"; echo "  NOT got $1 ($2)"
  fi
}
RUFUS=https://github.com/pbatard/rufus
get rufus-4.16.exe "$RUFUS/releases/download/v4.16/rufus-4.16.exe"
tag=$(latest_tag "$RUFUS")
if [ -n "$tag" ] && [ "$tag" != v4.16 ]; then get "rufus-${tag#v}.exe" "$RUFUS/releases/download/$tag/rufus-${tag#v}.exe"; fi
NPP=https://github.com/notepad-plus-plus/notepad-plus-plus
tag=$(latest_tag "$NPP")
if [ -n "$tag" ]; then
  get npp.zip "$NPP/releases/download/$tag/npp.${tag#v}.portable.x64.zip"
  if [ -s "$DL/npp.zip" ]; then mkdir -p "$DL/npp" && unzip -q -o "$DL/npp.zip" -d "$DL/npp" && cp "$DL/npp/notepad++.exe" "$DL/notepad-plus-plus.exe" 2>/dev/null; fi
fi
get putty.exe https://the.earth.li/~sgtatham/putty/latest/w64/putty.exe
get 7zr.exe https://www.7-zip.org/a/7zr.exe

# a plain window program, made here: if even this one shows no window, the problem is the test setup, not the programs
cat > "$DL/window.c" <<'EOF'
#include <windows.h>
static LRESULT CALLBACK proc(HWND w, UINT m, WPARAM a, LPARAM b) {
  if (m == WM_DESTROY) { PostQuitMessage(0); return 0; }
  return DefWindowProc(w, m, a, b);
}
int WINAPI WinMain(HINSTANCE i, HINSTANCE p, LPSTR c, int n) {
  WNDCLASS k = {0};
  k.lpfnWndProc = proc; k.hInstance = i; k.lpszClassName = "probe"; k.hbrBackground = (HBRUSH)(COLOR_WINDOW + 1);
  RegisterClass(&k);
  HWND w = CreateWindow("probe", "Plain window probe", WS_OVERLAPPEDWINDOW | WS_VISIBLE, 100, 100, 400, 300, 0, 0, i, 0);
  if (!w) return 3;
  MSG m;
  while (GetMessage(&m, 0, 0, 0)) { TranslateMessage(&m); DispatchMessage(&m); }
  return 0;
}
EOF
if x86_64-w64-mingw32-gcc -mwindows -O1 -o "$DL/plain-window.exe" "$DL/window.c" 2>/tmp/mingw.log; then
  echo "  made plain-window.exe"
else
  echo "  plain-window.exe was NOT made"; head -n 5 /tmp/mingw.log
fi
chown -R tester "$OUT"

# ---- one run -----------------------------------------------------------------------------------------------------
SANDBOX_WORKS=no
run_one() { # LABEL FILE MODE(plain|sandbox) SECONDS -> prints what happened
  label=$1; file=$2; mode=$3; secs=$4
  work=$OUT/run-$$-$label-$mode
  mkdir -p "$work/home" "$work/drive"
  chown -R tester "$work"
  cat > "$work/go.sh" <<EOF
#!/bin/sh
export HOME=$work/home XDG_RUNTIME_DIR=$work/run DISPLAY=:77 WINEDEBUG=err+all,fixme-all
mkdir -p "\$XDG_RUNTIME_DIR"; chmod 700 "\$XDG_RUNTIME_DIR"
cd "\$HOME"
if [ "$mode" = sandbox ]; then
  exec sh "$SANDBOX" --wineprefix "$work/drive" --ro "$file" -- wine "$file"
else
  export WINEPREFIX=$work/drive
  exec wine "$file"
fi
EOF
  chmod +x "$work/go.sh"
  # the .exe drive, made the way open-app makes it (the add-ons for .NET and for web pages off, nothing said)
  if [ "$mode" = sandbox ]; then
    su tester -c "HOME=$work/home XDG_RUNTIME_DIR=$work/run DISPLAY=:77 WINEDLLOVERRIDES='mscoree=d;mshtml=d' WINEDEBUG=-all timeout 180 sh $SANDBOX --wineprefix $work/drive -- wineboot --init" >/dev/null 2>&1
  else
    su tester -c "HOME=$work/home WINEPREFIX=$work/drive DISPLAY=:77 WINEDLLOVERRIDES='mscoree=d;mshtml=d' WINEDEBUG=-all timeout 180 wineboot --init" >/dev/null 2>&1
  fi
  su tester -c "timeout $((secs + 20)) sh $work/go.sh" >"$work/wine.log" 2>&1 &
  runner=$!
  sleep "$secs"
  ended=
  if kill -0 "$runner" 2>/dev/null; then
    alive=yes
  else
    alive=no
    wait "$runner" 2>/dev/null; ended=" (ended with status $?)"
  fi
  windows=$(DISPLAY=:77 xdotool search --onlyvisible --name '.' 2>/dev/null | while read -r w; do
    printf '[%s] ' "$(DISPLAY=:77 xdotool getwindowname "$w" 2>/dev/null | cut -c 1-50)"; done)
  crashed=no
  case $windows in *"Program Error"*|*"Wine Debugger"*|*"serious problem"*) crashed=YES ;; esac
  echo "RESULT $label ($mode): still running after $secs s: $alive$ended; crash window: $crashed; windows: ${windows:-none}"
  grep -E 'err:|Unhandled|page fault|exception' "$work/wine.log" 2>/dev/null | cut -c 1-190 | head -n 6 | sed 's/^/    wine said: /'
  if { [ "$crashed" = YES ] || [ -z "$windows" ]; } && [ "$PICS" -lt 5 ] && [ "$label" != 7zr ]; then
    PICS=$((PICS + 1))
    DISPLAY=:77 import -window root -resize 640x480 "$OUT/pics/$label-$mode.png" 2>/dev/null
    echo "PICTURE-BEGIN $label-$mode"
    base64 "$OUT/pics/$label-$mode.png" 2>/dev/null
    echo "PICTURE-END $label-$mode"
  fi
  pkill -u tester >/dev/null 2>&1
  wait "$runner" 2>/dev/null
  sleep 1
}
PICS=0

# a screen in memory for all runs
Xvfb :77 -screen 0 1024x768x24 >/tmp/xvfb.log 2>&1 &
XVFB=$!
sleep 3

# does the sandbox work in this container at all? (it needs the kernel's user namespaces)
if su tester -c "sh $SANDBOX -- /bin/true" >/tmp/sandbox-try.log 2>&1; then SANDBOX_WORKS=yes; fi
echo "the sandbox works in this container: $SANDBOX_WORKS"
[ "$SANDBOX_WORKS" = yes ] || head -n 3 /tmp/sandbox-try.log | sed 's/^/    sandbox said: /'

# how long the steps of starting a program take (making the drive, copying it, the starts): exe-speed-check.sh, first,
# while nothing else runs on this computer
SPEED_SCREEN=:77 SPEED_OUT="$OUT/speed" DL="$DL" SANDBOX="$SANDBOX" SANDBOX_WORKS="$SANDBOX_WORKS" \
  timeout -k 20 900 sh "$REPO/desktop/tests/exe-speed-check.sh" 2>&1 || echo "the speed measures did not finish (or took more than 15 minutes and were stopped: the checks that follow must not wait for them)"
pkill -u tester >/dev/null 2>&1
sleep 1

# the first look: every program plainly; and in the sandbox the plain window, the USB writer and the editor
matrix_layer() {
  for f in plain-window rufus-4.16 notepad-plus-plus putty 7zr; do
    [ -s "$DL/$f.exe" ] && run_one "$f" "$DL/$f.exe" plain 14
  done
  for f in "$DL"/rufus-*.exe; do
    [ -s "$f" ] || continue
    case ${f##*/} in rufus-4.16.exe) continue ;; esac
    run_one "$(basename "${f%.exe}")" "$f" plain 14
  done
  if [ "$SANDBOX_WORKS" = yes ]; then
    for f in plain-window rufus-4.16 notepad-plus-plus; do
      [ -s "$DL/$f.exe" ] && run_one "$f" "$DL/$f.exe" sandbox 18
    done
  fi
}
echo "--- the programs, with the packages of the layer only"
matrix_layer

# what Wine itself says when the USB writer stops: no debugger is called (it is taken out of the .exe drive), so the
# exception and the places it came from are written where this script can read them
if [ -s "$DL/rufus-4.16.exe" ]; then
  echo "--- the USB writer once more, with Wine's debugger taken out and more of what Wine says about it"
  work=$OUT/diag
  mkdir -p "$work/home" "$work/drive" && chown -R tester "$work"
  su tester -c "HOME=$work/home WINEPREFIX=$work/drive DISPLAY=:77 WINEDLLOVERRIDES='mscoree=d;mshtml=d' WINEDEBUG=-all timeout 180 wineboot --init" >/dev/null 2>&1
  su tester -c "HOME=$work/home WINEPREFIX=$work/drive DISPLAY=:77 WINEDEBUG=-all wine reg delete 'HKLM\\Software\\Microsoft\\Windows NT\\CurrentVersion\\AeDebug' /f" >/dev/null 2>&1
  su tester -c "HOME=$work/home WINEPREFIX=$work/drive DISPLAY=:77 WINEDEBUG=err+all,fixme+all,+seh,+loaddll timeout 25 wine $DL/rufus-4.16.exe" >"$work/diag.log" 2>&1
  echo "lines in the log: $(wc -l < "$work/diag.log")"
  echo "the Windows version this drive says it is: $(su tester -c "HOME=$work/home WINEPREFIX=$work/drive WINEDEBUG=-all wine winecfg -v 2>&1" | head -n 1)"
  echo "libraries that were not found or could not be loaded:"
  grep -E "not found|Failed to load|failed to load|could not load|import_dll" "$work/diag.log" | cut -c 1-200 | sort -u | head -n 12
  echo "what Wine said about the exception:"
  grep -E "Unhandled|exception|page fault|Backtrace|=>[0-9]" "$work/diag.log" | cut -c 1-200 | head -n 24
  echo "the last 25 lines of err: and fixme: only:"
  grep -E "^[0-9a-f]+:(err|fixme):" "$work/diag.log" | cut -c 1-200 | tail -n 25
  echo "the last 12 libraries loaded:"
  grep "loaddll:build_module\|Loaded " "$work/diag.log" | cut -c 1-160 | tail -n 12
fi

# ---- a program that was "installed": the shortcut that Wine's own shell writes, and the Start menu that is made from it ---------------
# The Start menu of the PC programs (launcher/bin/personal-os-pc-menu) reads the shortcuts (.lnk) that an installer leaves in the .exe
# drive. This makes them the way an installer does (through the shell's own shortcut object), with Wine's own shell, and prints what
# the program makes of them and whether Wine's "start" opens one (what open-app does with a shortcut).
echo "--- the Start menu of the PC programs: shortcuts as Wine's own shell writes them"
if [ -s "$DL/plain-window.exe" ]; then
  cat > "$DL/mklink.c" <<'EOF'
#define COBJMACROS
#include <windows.h>
#include <shlobj.h>
#include <stdio.h>
/* mklink TARGET LINKFILE [DESCRIPTION [WORKDIR]]: a shortcut, made the way an installer makes one */
int wmain(int argc, wchar_t **argv) {
  IShellLinkW *sl = NULL;
  IPersistFile *pf = NULL;
  HRESULT hr;
  if (argc < 3) return 1;
  CoInitialize(NULL);
  hr = CoCreateInstance(&CLSID_ShellLink, NULL, CLSCTX_INPROC_SERVER, &IID_IShellLinkW, (void **)&sl);
  if (FAILED(hr)) { printf("no shell link object: %lx\n", (unsigned long)hr); return 2; }
  hr = IShellLinkW_SetPath(sl, argv[1]);
  if (FAILED(hr)) { printf("SetPath: %lx\n", (unsigned long)hr); return 3; }
  if (argc > 3 && argv[3][0]) IShellLinkW_SetDescription(sl, argv[3]);
  if (argc > 4 && argv[4][0]) IShellLinkW_SetWorkingDirectory(sl, argv[4]);
  hr = IShellLinkW_QueryInterface(sl, &IID_IPersistFile, (void **)&pf);
  if (FAILED(hr)) { printf("no IPersistFile: %lx\n", (unsigned long)hr); return 4; }
  hr = IPersistFile_Save(pf, argv[2], TRUE);
  if (FAILED(hr)) { printf("Save: %lx\n", (unsigned long)hr); return 5; }
  IPersistFile_Release(pf);
  IShellLinkW_Release(sl);
  CoUninitialize();
  return 0;
}
EOF
  if x86_64-w64-mingw32-gcc -municode -mconsole -O1 -o "$DL/mklink.exe" "$DL/mklink.c" -lole32 -luuid 2>/tmp/mingw-link.log; then
    echo "  made mklink.exe"
  else
    echo "  mklink.exe was NOT made"; head -n 8 /tmp/mingw-link.log
  fi
fi
if [ -s "$DL/mklink.exe" ] && [ -s "$DL/plain-window.exe" ]; then
  work=$OUT/menu
  mkdir -p "$work/home" "$work/drive" "$work/apps"
  chown -R tester "$work"
  su tester -c "HOME=$work/home WINEPREFIX=$work/drive DISPLAY=:77 WINEDLLOVERRIDES='mscoree=d;mshtml=d' WINEDEBUG=-all timeout 180 wineboot --init" >/dev/null 2>&1
  D=$work/drive/drive_c
  START="$D/ProgramData/Microsoft/Windows/Start Menu/Programs/Test Program"
  # the program that was "installed": in its own folder of the drive, with its folder in the Start menu (as an installer makes them)
  mkdir -p "$D/Program Files/Test Program" "$START"
  cp "$DL/plain-window.exe" "$D/Program Files/Test Program/Test Program.exe"
  cp "$DL/mklink.exe" "$D/mklink.exe"
  printf 'read me\n' > "$D/Program Files/Test Program/readme.txt"
  chown -R tester "$work"
  make_link() { # TARGET LINKFILE DESCRIPTION WORKDIR (all of them paths as a PC program writes them)
    {
      printf '#!/bin/sh\nexport HOME=%s WINEPREFIX=%s DISPLAY=:77 WINEDEBUG=-all\n' "$work/home" "$work/drive"
      printf "exec timeout 60 wine 'C:\\\\mklink.exe' '%s' '%s' '%s' '%s'\n" "$1" "$2" "$3" "$4"
    } > "$work/mk.sh"
    chmod 755 "$work/mk.sh"
    su tester -c "sh $work/mk.sh" 2>&1 | head -n 5 | sed 's/^/    mklink said: /'
  }
  make_link 'C:\Program Files\Test Program\Test Program.exe' 'C:\ProgramData\Microsoft\Windows\Start Menu\Programs\Test Program\Test Program.lnk' 'A test program' 'C:\Program Files\Test Program'
  make_link 'C:\windows\system32\notepad.exe' 'C:\ProgramData\Microsoft\Windows\Start Menu\Programs\Test Program\Notepad.lnk' 'The drive notepad' ''
  make_link 'C:\Program Files\Test Program\Test Program.exe' 'C:\ProgramData\Microsoft\Windows\Start Menu\Programs\Test Program\Uninstall Test Program.lnk' 'Take it away' ''
  make_link 'C:\Program Files\Test Program\readme.txt' 'C:\ProgramData\Microsoft\Windows\Start Menu\Programs\Test Program\Test Program Readme.lnk' 'Read it' ''
  echo "the shortcuts that Wine's shell wrote:"
  find "$D/ProgramData/Microsoft/Windows/Start Menu" -name '*.lnk' | sort | while read -r f; do echo "  ${f#"$D"/}: $(wc -c < "$f") bytes"; done
  LNK="$START/Test Program.lnk"
  if [ -s "$LNK" ]; then
    echo "the first 160 bytes of Test Program.lnk (hex, then the signs):"
    od -An -tx1z -w16 -N 160 "$LNK" | sed 's/^/    /'
    if command -v strings >/dev/null 2>&1; then
      echo "the strings of it (one byte each, then two bytes each):"
      strings -n 4 "$LNK" | head -n 8 | sed 's/^/    /'
      strings -n 4 -e l "$LNK" | head -n 8 | sed 's/^/    /'
    fi
  fi
  cat > "$work/menu.sh" <<EOF
#!/bin/sh
export HOME=$work/home XDG_DATA_HOME=$work/home/.local/share PERSONAL_OS_PC_DRIVE=$work/drive PERSONAL_OS_PC_APPLICATIONS=$work/apps PERSONAL_OS_NO_NOTICE=1
exec python3 $REPO/launcher/bin/personal-os-pc-menu "\$@"
EOF
  chmod 755 "$work/menu.sh"
  menu() { su tester -c "sh $work/menu.sh $*" 2>&1; }
  echo "what the program lists (id|name|shortcut|program):"
  menu list | sed 's/^/    /'
  echo "update: $(menu update)"
  names=$(for f in "$work"/apps/*.desktop; do [ -f "$f" ] && sed -n 's/^Name=//p' "$f"; done | sort | tr '\n' '|')
  echo "RESULT menu-entries: ${names:-none}"
  for f in "$work"/apps/*.desktop; do
    [ -f "$f" ] || continue
    echo "  entry ${f##*/}:"; sed 's/^/      /' "$f"
  done
  echo "RESULT menu-target: $(menu target "'$LNK'")"
  # opening it the way open-app does: Wine's own "start", which waits for the program (a window of the program must appear)
  cat > "$work/start.sh" <<EOF
#!/bin/sh
export HOME=$work/home WINEPREFIX=$work/drive DISPLAY=:77 WINEDEBUG=-all
exec timeout 40 wine start /wait /unix "$LNK"
EOF
  chmod 755 "$work/start.sh"
  su tester -c "sh $work/start.sh" >"$work/start.log" 2>&1 &
  starter=$!
  sleep 14
  windows=$(DISPLAY=:77 xdotool search --onlyvisible --name '.' 2>/dev/null | while read -r w; do
    printf '[%s] ' "$(DISPLAY=:77 xdotool getwindowname "$w" 2>/dev/null | cut -c 1-50)"; done)
  if kill -0 "$starter" 2>/dev/null; then waiting=yes; else waiting=no; fi
  echo "RESULT start-shortcut: start still waiting after 14 s: $waiting; windows: ${windows:-none}"
  head -n 5 "$work/start.log" | cut -c 1-190 | sed 's/^/    start said: /'
  pkill -u tester >/dev/null 2>&1
  wait "$starter" 2>/dev/null
  sleep 1
else
  echo "  (the shortcut maker was not made, so this part was not tried)"
fi

# ---- the crash windows, switched off in different ways -------------------------------------------------------------------
# quiet_try NAME EXTRA-ENVIRONMENT, with the registry changes (a .reg file) on its standard input, or nothing
quiet_try() {
  name=$1; extra=$2
  work=$OUT/quiet-$name
  rm -rf "$work"; mkdir -p "$work/home"
  cp -a "$OUT/quiet-base/drive" "$work/drive"
  cat > "$work/quiet.reg"
  chown -R tester "$work"
  cat > "$work/env.sh" <<EOF
export HOME=$work/home WINEPREFIX=$work/drive DISPLAY=:77 WINEDEBUG=-all
EOF
  if [ -s "$work/quiet.reg" ]; then
    su tester -c ". $work/env.sh; wine regedit /S $work/quiet.reg" >"$work/step.log" 2>&1 \
      || echo "    (the registry step said: $(head -n 1 "$work/step.log" | cut -c 1-120))"
    su tester -c ". $work/env.sh; wineserver -k; wineserver -w" >/dev/null 2>&1
  fi
  pkill -u tester >/dev/null 2>&1; sleep 1
  cat > "$work/go.sh" <<EOF
. $work/env.sh
export WINEDEBUG=err+all,fixme-all $extra
start=\$(date +%s)
timeout 30 wine $DL/rufus-4.16.exe
echo "wine ended with status \$? after \$((\$(date +%s) - start)) s"
EOF
  su tester -c "sh $work/go.sh" >"$work/wine.log" 2>&1 &
  runner=$!
  sleep 12
  if kill -0 "$runner" 2>/dev/null; then alive="still running"; else alive="ended"; fi
  windows=$(DISPLAY=:77 xdotool search --onlyvisible --name '.' 2>/dev/null | while read -r w; do
    printf '[%s] ' "$(DISPLAY=:77 xdotool getwindowname "$w" 2>/dev/null | cut -c 1-50)"; done)
  echo "QUIET $name: after 12 s: $alive; windows: ${windows:-none}; $(grep 'wine ended with status' "$work/wine.log" | head -n 1)"
  grep -E 'Unhandled|page fault|exception|ebugger' "$work/wine.log" | cut -c 1-170 | head -n 3 | sed 's/^/    wine said: /'
  pkill -u tester >/dev/null 2>&1
  wait "$runner" 2>/dev/null
  sleep 1
}

if [ -s "$DL/rufus-4.16.exe" ]; then
  echo "--- the USB writer with Wine's crash windows switched off in different ways (windows seen 12 s after the start)"
  work=$OUT/quiet-base
  rm -rf "$work"; mkdir -p "$work/home" "$work/drive"; chown -R tester "$work"
  pkill -u tester >/dev/null 2>&1; sleep 1
  su tester -c "HOME=$work/home WINEPREFIX=$work/drive DISPLAY=:77 WINEDLLOVERRIDES='mscoree=d;mshtml=d' WINEDEBUG=-all timeout 180 wineboot --init" >/dev/null 2>&1
  su tester -c "HOME=$work/home WINEPREFIX=$work/drive WINEDEBUG=-all wineserver -k; wineserver -w" >/dev/null 2>&1
  echo "  what this drive says about the debugger: $(grep -A 3 -i 'AeDebug' "$work/drive/system.reg" | tr -d '\r' | tr '\n' '|' | cut -c 1-300)"
  quiet_try none "" </dev/null
  quiet_try crashdialog "" <<'REG'
REGEDIT4

[HKEY_CURRENT_USER\Software\Wine\WineDbg]
"ShowCrashDialog"=dword:00000000
REG
  quiet_try aedebug-deleted "" <<'REG'
REGEDIT4

[-HKEY_LOCAL_MACHINE\Software\Microsoft\Windows NT\CurrentVersion\AeDebug]
REG
  quiet_try winedbg-off "WINEDLLOVERRIDES='mscoree=d;mshtml=d;winedbg.exe=d'" </dev/null
  quiet_try debugger-empty "" <<'REG'
REGEDIT4

[HKEY_LOCAL_MACHINE\Software\Microsoft\Windows NT\CurrentVersion\AeDebug]
"Debugger"=""
"Auto"="1"
REG
  quiet_try debugger-exit "" <<'REG'
REGEDIT4

[HKEY_LOCAL_MACHINE\Software\Microsoft\Windows NT\CurrentVersion\AeDebug]
"Debugger"="C:\\windows\\system32\\cmd.exe /c exit"
"Auto"="1"
REG
  quiet_try crashdialog-and-winedbg-off "WINEDLLOVERRIDES='mscoree=d;mshtml=d;winedbg.exe=d'" <<'REG'
REGEDIT4

[HKEY_CURRENT_USER\Software\Wine\WineDbg]
"ShowCrashDialog"=dword:00000000
REG
fi

if [ "$RECOMMENDS" = 1 ]; then
  echo "--- the same, with the packages that Wine recommends"
  if apt-get -o Acquire::Retries=5 install -y wine wine64 libwine wine32:i386 >/tmp/rec.log 2>&1; then
    echo "recommended packages installed: $(grep -c '^Setting up ' /tmp/rec.log) set up"
  else
    echo "recommends install FAILED"; tail -n 5 /tmp/rec.log
  fi
  for f in plain-window rufus-4.16 putty; do
    [ -s "$DL/$f.exe" ] && run_one "$f-recommends" "$DL/$f.exe" plain 14
  done
fi
kill "$XVFB" 2>/dev/null
echo "finished"
