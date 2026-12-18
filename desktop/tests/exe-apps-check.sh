#!/bin/sh
# exe-apps-check.sh - do twenty well-known PC programs (applications) install and open under Debian 13's Wine, the way the .exe layer sets it up?
#
# People do not start with tiny tools. They start with what they use every day: a web browser, a mail program, an office suite, a video
# player, an archive program, a remote-desktop tool. This script gets such programs from their makers' own pages (the installers, as a
# person gets them) and says, for each one, in plain lines what happened:
#   1. the installer, opened like a double-click: did a window show, how soon, what is it called, did it stay (a picture is kept)
#   2. the installer, asked to work without questions (the switches that its kind of installer knows): the exit status, the time it took,
#      and how many .exe files it put into the drive
#   3. the program that was installed, opened: did a window show, how soon, is it still running some seconds later (a picture is kept);
#      a command line program is asked for its version instead
# A program that shows no window the first time is tried once more with the switches that its makers give for a computer without a graphics
# card and for a box around the program ("--no-sandbox --disable-gpu"), and the result says which of the two worked.
# Programs that need no installing (AnyDesk, RustDesk, the USB writer) are only opened.
#
# Wine runs as in the .exe layer: its packages, a drive made by "wineboot --init" with the add-ons for .NET and for web pages off, Wine's
# debugger and its menu builder off (open-app does the same). What this script cannot try is this system's sandbox (bubblewrap needs the
# kernel's user namespaces, which a plain container does not give) and the graphics card of a real laptop; the last lines say so.
#
# It changes nothing in the project. It is meant for a container that is thrown away, as administrator, with a network; the programs are
# downloaded from their makers' own pages and are run only there, by an ordinary user.
#
# Usage (inside the container):  sh desktop/tests/exe-apps-check.sh [--out DIR] [--apps "chrome firefox ..."] [--no-apt] [--budget MINUTES] [--list]
#   --apps    only these programs (default: all twenty, in the order that --list prints)
#   --no-apt  the packages are there already (for a try on a computer that has Wine)
#   --budget  the minutes that the whole run may take (default 50: a program that could not end in the time that is left is not started)
#   --list    print the names and stop
# For a try without a network: EXE_APPS_LOCAL=DIR makes "get" take the file of that name from DIR instead of from the makers' page.
set -u

ALL_APPS="chrome firefox thunderbird vlc libreoffice 7zip winrar notepadpp sumatra telegram anydesk rustdesk rufus audacity obs python git node vscode putty"

OUT=/tmp/exe-apps
APPS=
APT=1
BUDGET=50
START=$(date +%s)
while [ "$#" -gt 0 ]; do
  case $1 in
    --out) OUT=${2:?}; shift 2 ;;
    --apps) APPS=${2:?}; shift 2 ;;
    --no-apt) APT=0; shift ;;
    --budget) BUDGET=${2:?}; shift 2 ;;
    --list) echo "$ALL_APPS"; exit 0 ;;
    *) echo "exe-apps-check: unknown word $1" >&2; exit 2 ;;
  esac
done
[ -n "$APPS" ] || APPS=$ALL_APPS
[ "$(id -u)" = 0 ] || { echo "exe-apps-check: run it as administrator, in a container made to be thrown away" >&2; exit 2; }
REPO=$(cd "$(dirname "$0")/../.." && pwd -P)
LOCAL=${EXE_APPS_LOCAL:-}
mkdir -p "$OUT/dl" "$OUT/pics"
DL=$OUT/dl

export DEBIAN_FRONTEND=noninteractive
if [ "$APT" = 1 ]; then
  MODULE=$REPO/desktop/modules/exe.module
  PACKAGES=$(sed -n 's/^PACKAGES="\(.*\)"$/\1/p' "$MODULE" | head -n 1)
  [ -n "$PACKAGES" ] || { echo "exe-apps-check: no PACKAGES line in $MODULE" >&2; exit 2; }
  dpkg --add-architecture i386
  apt-get -o Acquire::Retries=5 update >/dev/null 2>&1 || { echo "apt-get update failed"; exit 1; }
  echo "--- the packages of the .exe layer: $PACKAGES"
  # shellcheck disable=SC2086  # the list is words on purpose
  apt-get -o Acquire::Retries=5 install -y --no-install-recommends $PACKAGES >/tmp/layer.log 2>&1 \
    || { echo "install of the layer FAILED"; tail -n 10 /tmp/layer.log | cut -c 1-200; exit 1; }
  apt-get -o Acquire::Retries=5 install -y --no-install-recommends xvfb xauth x11-utils xdotool imagemagick \
    curl ca-certificates procps coreutils util-linux >/tmp/tools.log 2>&1 \
    || { echo "install of the tools FAILED"; tail -n 10 /tmp/tools.log | cut -c 1-200; exit 1; }
fi
echo "wine: $(wine --version 2>&1 | head -n 1); computer: $(nproc) processors, $(awk '/MemTotal/ {printf "%d MB", $2 / 1024}' /proc/meminfo) memory, $(df -m "$OUT" | awk 'NR == 2 {print $4}') MB free"

# an ordinary user runs the programs, as on the real system (Wine and the sandbox refuse to run as administrator)
if ! id tester >/dev/null 2>&1; then useradd -m -s /bin/sh tester; fi
chown -R tester "$OUT"

Xvfb :77 -screen 0 1280x800x24 >/tmp/xvfb.log 2>&1 &
XVFB=$!
sleep 3
# shellcheck disable=SC2329  # it runs when the script ends (trap)
cleanup() { kill "$XVFB" 2>/dev/null; }
trap cleanup EXIT

# ---- small helpers -------------------------------------------------------------------------------------------------
shq() { # WORD -> the word, quoted for a shell
  printf "'%s'" "$(printf '%s' "$1" | sed "s/'/'\\\\''/g")"
}
winpath() { # UNIX-PATH -> the same file as Wine writes it (the drive Z: is the whole computer)
  printf 'Z:%s' "$(printf '%s' "$1" | sed 's|/|\\|g')"
}
now() { date +%s; }
magic() { od -An -tx1 -N4 "$1" 2>/dev/null | tr -d ' \n'; }

get() { # NAME URL -> $DL/NAME, when it is a Windows program or an installer package
  rm -f "$DL/$1"
  if [ -n "$LOCAL" ]; then
    cp "$LOCAL/$1" "$DL/$1" 2>/dev/null
  else
    curl -fsSL --retry 3 --max-time 900 -A 'Mozilla/5.0 (X11; Linux x86_64) exe-apps-check' -o "$DL/$1" "$2" 2>/dev/null
  fi
  if [ -s "$DL/$1" ]; then
    case $(magic "$DL/$1") in
      4d5a*|d0cf11e0) echo "  got $1: $(wc -c < "$DL/$1") bytes, sha256 $(sha256sum "$DL/$1" | cut -c 1-64)"; return 0 ;;
      *) echo "  NOT got $1: what came from $2 is not a Windows program (it begins with $(magic "$DL/$1"))" ;;
    esac
  else
    echo "  NOT got $1 ($2)"
  fi
  rm -f "$DL/$1"
  return 1
}
found() { # VALUE WHAT -> says so (and fails) when the value is empty
  [ -n "$1" ] && return 0
  echo "  NOT got $A_FILE: could not find $2"
  return 1
}
page() { curl -fsSL --retry 3 --max-time 90 -A 'Mozilla/5.0 (X11; Linux x86_64) exe-apps-check' "$1" 2>/dev/null; }
gh_tag() { # PROJECT-PAGE -> its latest tag, from the redirect of ".../releases/latest"
  curl -fsSL --retry 3 --max-time 60 -o /dev/null -w '%{url_effective}' "$1/releases/latest" 2>/dev/null | sed 's|.*/tag/||'
}
gh_file() { # PROJECT-PAGE REGEX... -> the address of the first file of the latest release that the first matching pattern finds
  _proj=$1; shift
  _tag=$(gh_tag "$_proj")
  if [ -z "$_tag" ]; then echo "  (no latest release was found for $_proj)" >&2; return 1; fi
  _assets=$(page "$_proj/releases/expanded_assets/$_tag" | grep -o 'href="[^"]*/releases/download/[^"]*"' | sed 's/^href="//; s/"$//')
  for _re in "$@"; do
    _hit=$(printf '%s\n' "$_assets" | grep -E "$_re" | head -n 1)
    if [ -n "$_hit" ]; then printf '%s\n' "$_hit" | sed 's|^/|https://github.com/|'; return 0; fi
  done
  echo "  (the latest release of $_proj is $_tag; the files on its page: $(printf '%s\n' "$_assets" | sed 's|.*/||' | head -n 12 | tr '\n' ' '))" >&2
  return 1
}

# ---- the programs: where they come from, how they are told to work without questions, what is opened afterwards ----------
# After app_spec: A_TITLE, A_FILE (the installer), A_KIND (exe | msi | portable), A_QUIET (the switches), A_MAIN (the file name of the program
# to open after the install), A_CONSOLE (yes: it has no window, ask it for its version), A_ALT (what to add the second time), A_WAIT
# (seconds to watch the window of the program), A_INSTALL (seconds the install may take), A_ALT_ENV (a setting to add, as NAME=value, the
# second time: for a program whose window opens but stays empty), A_MSILOG (yes: the install package writes a full log of its own),
# A_RETRY_MENU (yes: when the install without questions fails, try once more with Wine's menu maker left on), A_SAID (how many of the
# lines that Wine called an error are shown)
app_spec() {
  A_TITLE=$1; A_FILE=$1.exe; A_KIND=exe; A_QUIET=; A_MAIN=; A_CONSOLE=no; A_ALT=; A_ALT_ENV=; A_WAIT=25; A_INSTALL=420
  A_MSILOG=no; A_RETRY_MENU=no; A_SAID=6
  case $1 in
    # not one of the twenty: the office suite whose installer a person could not get to work; asked for by name (--apps wps). Only
    # opened, as a double-click does: nothing in its window is pressed, so nothing is agreed to and nothing is installed
    wps)         A_TITLE="WPS Office (its small installer)"; A_KIND=portable; A_WAIT=75; A_SAID=40 ;;
    chrome)      A_TITLE="Google Chrome"; A_QUIET="/silent /install"; A_MAIN=chrome.exe; A_ALT="--no-sandbox --disable-gpu"; A_WAIT=35 ;;
    firefox)     A_TITLE="Mozilla Firefox"; A_QUIET="/S"; A_MAIN=firefox.exe; A_WAIT=35 ;;
    thunderbird) A_TITLE="Mozilla Thunderbird"; A_QUIET="/S"; A_MAIN=thunderbird.exe; A_WAIT=35 ;;
    vlc)         A_TITLE="VLC media player"; A_QUIET="/S"; A_MAIN=vlc.exe ;;
    libreoffice) A_TITLE="LibreOffice"; A_FILE=libreoffice.msi; A_KIND=msi; A_QUIET="/qn"; A_MAIN=soffice.exe; A_WAIT=70; A_INSTALL=900
                 A_ALT_ENV="SAL_DISABLE_SKIA=1" ;;
    7zip)        A_TITLE="7-Zip"; A_QUIET="/S"; A_MAIN=7zFM.exe ;;
    winrar)      A_TITLE="WinRAR"; A_QUIET="/S"; A_MAIN=WinRAR.exe ;;
    notepadpp)   A_TITLE="Notepad++"; A_QUIET="/S"; A_MAIN=notepad++.exe ;;
    sumatra)     A_TITLE="SumatraPDF"; A_QUIET="-s"; A_MAIN=SumatraPDF.exe ;;
    telegram)    A_TITLE="Telegram Desktop"; A_QUIET="/VERYSILENT /SUPPRESSMSGBOXES /NORESTART"; A_MAIN=Telegram.exe; A_ALT="--no-sandbox" ;;
    anydesk)     A_TITLE="AnyDesk"; A_KIND=portable ;;
    rustdesk)    A_TITLE="RustDesk"; A_KIND=portable ;;
    rufus)       A_TITLE="Rufus"; A_KIND=portable ;;
    audacity)    A_TITLE="Audacity"; A_FILE=audacity.msi; A_KIND=msi; A_QUIET="/qn"; A_MAIN=audacity.exe ;;
    obs)         A_TITLE="OBS Studio"; A_QUIET="/S"; A_MAIN=obs64.exe; A_WAIT=40; A_INSTALL=600 ;;
    python)      A_TITLE="Python"; A_QUIET="/quiet InstallAllUsers=0 PrependPath=0 Include_launcher=0 Include_test=0 Include_doc=0"; A_MAIN=python.exe; A_CONSOLE=yes ;;
    git)         A_TITLE="Git"; A_QUIET="/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /NOCANCEL /SP-"; A_MAIN=git.exe; A_CONSOLE=yes; A_INSTALL=600 ;;
    node)        A_TITLE="Node.js"; A_FILE=node.msi; A_KIND=msi; A_QUIET="/qn"; A_MAIN=node.exe; A_CONSOLE=yes
                 A_MSILOG=yes; A_RETRY_MENU=yes ;;
    vscode)      A_TITLE="Visual Studio Code"; A_QUIET="/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /MERGETASKS=!runcode"; A_MAIN=Code.exe
                 A_ALT="--no-sandbox --disable-gpu"; A_WAIT=40; A_INSTALL=600 ;;
    putty)       A_TITLE="PuTTY"; A_FILE=putty.msi; A_KIND=msi; A_QUIET="/qn"; A_MAIN=putty.exe ;;
    *)           return 1 ;;
  esac
  return 0
}

app_get() { # NAME -> the installer in $DL/$A_FILE, or a failure
  if [ -n "$LOCAL" ]; then get "$A_FILE" "the folder $LOCAL"; return; fi
  case $1 in
    wps)
      # the small installer that the makers' page hands out (it fetches the rest itself). The page builds the address in the browser
      # (with a number for each visitor in the name), so the places where the same file is known to lie are tried one after the other
      for _u in https://wdl1.pcfg.cache.wpscdn.com/wpsdl/wpsoffice/onlinesetup/distsrc/200.1092/wpsinst/wps_office_inst.exe \
                https://wdl1.pcfg.cache.wpscdn.com/wpsdl/wpsoffice/onlinesetup/distsrc/200.1087/wpsinst/wps_office_inst.exe \
                https://wdl1.pcfg.cache.wpscdn.com/wpsdl/wpsoffice/onlinesetup/distsrc/100.1001/wpsinst/wps_office_inst.exe; do
        get "$A_FILE" "$_u" && return 0
      done
      return 1 ;;
    chrome) get "$A_FILE" https://dl.google.com/chrome/install/ChromeStandaloneSetup64.exe ;;
    firefox) get "$A_FILE" "https://download.mozilla.org/?product=firefox-latest-ssl&os=win64&lang=en-US" ;;
    thunderbird)
      # the version of the file that the person had (162.0); the newest one when that is not there any more
      get "$A_FILE" "https://download.mozilla.org/?product=thunderbird-162.0-SSL&os=win64&lang=en-US" \
        || get "$A_FILE" "https://download.mozilla.org/?product=thunderbird-latest-ssl&os=win64&lang=en-US" ;;
    vlc)
      # (get.videolan.org answers a page to choose a mirror, which is no program: the file itself is on download.videolan.org)
      _f=$(page https://download.videolan.org/pub/videolan/vlc/last/win64/ | grep -o -E 'vlc-[0-9.]+-win64\.exe' | sort -V | tail -n 1)
      found "$_f" "the name of the file on the page of VLC" && get "$A_FILE" "https://download.videolan.org/pub/videolan/vlc/last/win64/$_f" ;;
    libreoffice)
      _v=$(page https://download.documentfoundation.org/libreoffice/stable/ | grep -o -E 'href="[0-9]+\.[0-9]+\.[0-9]+/"' | grep -o -E '[0-9]+\.[0-9]+\.[0-9]+' | sort -V | tail -n 1)
      found "$_v" "the version on the page of LibreOffice" && get "$A_FILE" "https://download.documentfoundation.org/libreoffice/stable/$_v/win/x86_64/LibreOffice_${_v}_Win_x86-64.msi" ;;
    7zip)
      _u=$(gh_file https://github.com/ip7z/7zip '/7z[0-9]+-x64\.exe$')
      if [ -n "$_u" ]; then get "$A_FILE" "$_u"; else get "$A_FILE" https://www.7-zip.org/a/7z2409-x64.exe; fi ;;
    winrar)
      _f=$(page https://www.rarlab.com/download.htm | grep -o -E '/rar/winrar-x64-[0-9]+\.exe' | sort -V | tail -n 1)
      found "$_f" "the name of the file on the page of WinRAR" && get "$A_FILE" "https://www.rarlab.com$_f" ;;
    notepadpp)
      _u=$(gh_file https://github.com/notepad-plus-plus/notepad-plus-plus '/npp\.[0-9.]+\.Installer\.x64\.exe$')
      found "$_u" "the file in the latest release of Notepad++" && get "$A_FILE" "$_u" ;;
    sumatra)
      # the version of the file that the person had (3.6.1); what the page of the program offers when that is not there any more
      get "$A_FILE" https://files.sumatrapdfreader.org/software/sumatrapdf/rel/3.6.1/SumatraPDF-3.6.1-64-install.exe && return 0
      _u=$(page https://www.sumatrapdfreader.org/download-free-pdf-viewer | grep -o -E 'https?://[^"]*SumatraPDF-[0-9.]+-64-install\.exe' | head -n 1)
      found "$_u" "the file on the page of SumatraPDF" && get "$A_FILE" "$_u" ;;
    telegram) get "$A_FILE" https://telegram.org/dl/desktop/win64 ;;
    anydesk) get "$A_FILE" https://download.anydesk.com/AnyDesk.exe ;;
    rustdesk)
      _u=$(gh_file https://github.com/rustdesk/rustdesk '/rustdesk-[0-9.]+-x86_64\.exe$')
      found "$_u" "the file in the latest release of RustDesk" && get "$A_FILE" "$_u" ;;
    rufus)
      _u=$(gh_file https://github.com/pbatard/rufus '/rufus-[0-9.]+\.exe$')
      found "$_u" "the file in the latest release of Rufus" && get "$A_FILE" "$_u" ;;
    audacity)
      # version 4 comes as an .msi and a .7z for x86_64 (the files of 4.0.2 were read from the page of the release on 15 December 2026)
      _u=$(gh_file https://github.com/audacity/audacity '/audacity-win-[0-9.]+-x86_64\.msi$' '/[Aa]udacity-win-[^/]*(x86_64|x64)[^/]*\.msi$')
      found "$_u" "the file in the latest release of Audacity" && get "$A_FILE" "$_u" ;;
    obs)
      _u=$(gh_file https://github.com/obsproject/obs-studio '/OBS-Studio-[0-9.]+-Windows(-x64)?-Installer\.exe$')
      found "$_u" "the file in the latest release of OBS Studio" && get "$A_FILE" "$_u" ;;
    python)
      _u=$(page https://www.python.org/downloads/windows/ | grep -o -E 'https://www\.python\.org/ftp/python/3\.[0-9]+\.[0-9]+/python-3\.[0-9]+\.[0-9]+-amd64\.exe' | sort -V | tail -n 1)
      found "$_u" "the file on the page of Python" && get "$A_FILE" "$_u" ;;
    git)
      _u=$(gh_file https://github.com/git-for-windows/git '/Git-[0-9.]+-64-bit\.exe$')
      found "$_u" "the file in the latest release of Git for Windows" && get "$A_FILE" "$_u" ;;
    node)
      _f=$(page https://nodejs.org/dist/latest-v24.x/SHASUMS256.txt | grep -o -E 'node-v[0-9.]+-x64\.msi' | head -n 1)
      found "$_f" "the name of the file on the page of Node.js" && get "$A_FILE" "https://nodejs.org/dist/latest-v24.x/$_f" ;;
    vscode) get "$A_FILE" "https://code.visualstudio.com/sha/download?build=stable&os=win32-x64-user" ;;
    putty)
      _f=$(page https://the.earth.li/~sgtatham/putty/latest/w64/ | grep -o -E 'putty-64bit-[0-9.]+-installer\.msi' | head -n 1)
      found "$_f" "the name of the file on the page of PuTTY" && get "$A_FILE" "https://the.earth.li/~sgtatham/putty/latest/w64/$_f" ;;
    *) return 1 ;;
  esac
}

# ---- a drive, a run, a look at the screen ---------------------------------------------------------------------------------
PRISTINE=$OUT/pristine
make_pristine() {
  mkdir -p "$PRISTINE/home"
  chown -R tester "$PRISTINE"
  su tester -c "HOME=$PRISTINE/home WINEPREFIX=$PRISTINE/drive DISPLAY=:77 WINEDLLOVERRIDES='mscoree=d;mshtml=d' WINEDEBUG=-all timeout 300 wineboot --init" >/dev/null 2>&1
  su tester -c "HOME=$PRISTINE/home WINEPREFIX=$PRISTINE/drive WINEDEBUG=-all timeout 60 wineserver -w" >/dev/null 2>&1
  [ -d "$PRISTINE/drive/drive_c" ]
}

# GO_OVERRIDES (the list of what Wine leaves out; the engine's list when empty) and GO_ENV (one more setting, NAME=value) are read by write_go
GO_OVERRIDES=; GO_ENV=
write_go() { # SCRIPT HOME DRIVE DIRECTORY WORDS... -> a script that goes to the directory and runs Wine on the words
  _s=$1; _home=$2; _drive=$3; _dir=$4; shift 4
  {
    echo '#!/bin/sh'
    echo "export HOME=$(shq "$_home") WINEPREFIX=$(shq "$_drive") DISPLAY=:77"
    echo "export WINEDEBUG='err+all,fixme-all'"
    echo "export WINEDLLOVERRIDES=$(shq "${GO_OVERRIDES:-mscoree=d;mshtml=d;winedbg.exe=d;winemenubuilder.exe=d}")"
    if [ -n "${GO_ENV:-}" ]; then echo "export $(shq "$GO_ENV")"; fi
    echo "export XDG_RUNTIME_DIR=$(shq "$_home/run")"
    # shellcheck disable=SC2016  # the text is for the script that is written, not for this one
    echo 'mkdir -p "$XDG_RUNTIME_DIR"; chmod 700 "$XDG_RUNTIME_DIR"'
    echo "cd $(shq "$_dir") || exit 97"
    printf 'exec wine'
    for _w in "$@"; do printf ' %s' "$(shq "$_w")"; done
    echo
  } > "$_s"
  chmod 755 "$_s"
}

list_windows() { # the names of the windows that are showing, without the little ones that Wine keeps for itself
  DISPLAY=:77 xdotool search --onlyvisible --name '.' 2>/dev/null | while read -r _w; do
    _n=$(DISPLAY=:77 xdotool getwindowname "$_w" 2>/dev/null | cut -c 1-44)
    case $_n in ""|"Default IME"|"MSCTFIME UI"|"Wine System Tray") continue ;; esac
    printf '[%s] ' "$_n"
  done
}

picture() { # NAME -> a picture of the screen, kept, and written into the log (as text) so that it can be seen from there
  DISPLAY=:77 import -window root -resize 640x400 "$OUT/pics/$1.png" 2>/dev/null || return 0
  echo "  picture $1: $(identify -format '%k colours' "$OUT/pics/$1.png" 2>/dev/null) (a window that stays empty has few)"
  echo "PICTURE-BEGIN $1"
  base64 "$OUT/pics/$1.png" 2>/dev/null
  echo "PICTURE-END $1"
}

stop_all() { # DRIVE -> nothing of that drive and nothing of the user is left
  su tester -c "WINEPREFIX=$1 WINEDEBUG=-all timeout 30 wineserver -k" >/dev/null 2>&1
  pkill -u tester >/dev/null 2>&1
  sleep 1
}

# look SCRIPT DRIVE SECONDS LOG -> R_ALIVE (yes/no), R_CODE (the exit status when it ended), R_ENDED (the second when it ended; 0 = it
# did not end), R_FIRST (seconds until the first window; 0 = none), R_WINDOWS (their names), R_SECS (how long it was watched): the
# program runs for the seconds, or until it ends, whichever is first. With the fifth word "yes" (the program is opened to see whether it
# stays) a program that has ended but whose window is still there is watched on for the whole time: a window that goes away in the
# first seconds, as the one of a program that needs a service of the other system does, is not "working".
R_ALIVE=; R_CODE=; R_ENDED=0; R_FIRST=0; R_WINDOWS=; R_SECS=0
look() {
  _script=$1; _drive=$2; _secs=$3; _log=$4; _keep=${5:-no}
  R_ALIVE=yes; R_CODE=; R_ENDED=0; R_FIRST=0; R_WINDOWS=; R_SECS=0
  su tester -c "timeout -k 5 $((_secs + 15)) sh $_script" >"$_log" 2>&1 &
  _runner=$!
  LOOK_RUNNER=$_runner
  _i=0
  _ended=0
  while [ "$_i" -lt "$_secs" ]; do
    sleep 1
    _i=$((_i + 1))
    if [ "$_ended" -eq 0 ] && ! kill -0 "$_runner" 2>/dev/null; then
      _ended=$_i; R_ENDED=$_i
      wait "$_runner" 2>/dev/null; R_CODE=$?
    fi
    if [ "$R_FIRST" -eq 0 ]; then
      _w=$(list_windows)
      if [ -n "$_w" ]; then R_FIRST=$_i; fi
    fi
    # the program has ended (some programs only start another one and end): a window that is going to show shows within seconds
    if [ "$_ended" -gt 0 ] && [ "$R_FIRST" -eq 0 ] && [ "$_i" -ge $((_ended + 6)) ]; then break; fi
    if [ "$_ended" -gt 0 ] && [ "$R_FIRST" -gt 0 ] && [ "$_i" -ge $((_ended + 2)) ]; then
      if [ "$_keep" != yes ]; then break; fi
      if [ -z "$(list_windows)" ]; then break; fi
    fi
  done
  R_SECS=$_i
  R_WINDOWS=$(list_windows)
  if kill -0 "$_runner" 2>/dev/null; then
    R_ALIVE=yes
  elif [ -n "$R_WINDOWS" ]; then
    R_ALIVE=yes      # it ended, but the window that it (or what it started) made is still there
  else
    R_ALIVE=no
  fi
  # (the caller takes the picture while the program still runs, then calls finish_look)
}
finish_look() { # DRIVE -> the program is stopped
  stop_all "$1"
  wait "${LOOK_RUNNER:-0}" 2>/dev/null
}
wine_said() { # LOG -> the first lines of what Wine called an error
  grep -E 'err:|Unhandled|page fault|exception' "$1" 2>/dev/null | grep -v -E 'winemenubuilder|winedbg' | cut -c 1-400 | head -n "${A_SAID:-6}" | sed 's/^/      wine said: /'
}

# one quiet run: run SCRIPT to its end (or the seconds) -> Q_CODE, Q_SECS
Q_CODE=; Q_SECS=0
quiet_run() {
  _script=$1; _secs=$2; _log=$3
  _t0=$(now)
  su tester -c "timeout -k 10 $_secs sh $_script" >"$_log" 2>&1
  Q_CODE=$?
  Q_SECS=$(( $(now) - _t0 ))
}

count_exe() { # DRIVE MARKER -> how many .exe files were made after the marker (not Wine's own folder)
  find "$1/drive_c" -newer "$2" -type f -iname '*.exe' 2>/dev/null | grep -c -v -i '/drive_c/windows/'
}

# ---- one program ----------------------------------------------------------------------------------------------------------
SUMMARY=
add_summary() { SUMMARY="$SUMMARY$1
"; }
show_log() { # LOG -> the last lines of what the program or the installer said (for a program that did not work)
  grep -v -E 'winemenubuilder|^$' "$1" 2>/dev/null | tail -n 10 | cut -c 1-400 | sed 's/^/      log: /'
}
msi_said() { # LOG -> the lines of the install package's own log that tell why it stopped, and its end
  if [ ! -s "$1" ]; then echo "      (the package wrote no log of its own)"; return; fi
  tr -d '\000\r' < "$1" | grep -a -n -E 'Return value 3|returned actual error|Error [0-9]{4}|Note: 1: [0-9]{4}|[Ff]ailed' | cut -c 1-300 | head -n 10 | sed 's/^/      package log: /'
  echo "      the end of the package's log:"
  tr -d '\000\r' < "$1" | tail -n 8 | cut -c 1-300 | sed 's/^/      package log: /'
}
shallowest() { # the file with the fewest folders above it, from the lines on the input
  awk -F/ '{print NF "\t" $0}' | sort -n | head -n 1 | cut -f 2-
}

# describe_run: what look() found -> D_LEVEL (2 = it opened a window and stays, 1 = a window showed but the program ended, 0 = no window)
# and D_TEXT (the same in words)
D_LEVEL=0; D_TEXT=
describe_run() {
  if [ "$R_FIRST" -gt 0 ] && [ "$R_ALIVE" = yes ]; then
    D_LEVEL=2; D_TEXT="opens: a window after ${R_FIRST}s, still there at ${R_SECS}s"
  elif [ "$R_FIRST" -gt 0 ]; then
    D_LEVEL=1; D_TEXT="a window showed after ${R_FIRST}s, then the program ended${R_CODE:+ (status $R_CODE)}"
  elif [ "$R_ALIVE" = yes ]; then
    D_LEVEL=0; D_TEXT="runs, but shows no window (${R_SECS}s)"
  else
    D_LEVEL=0; D_TEXT="ends at once${R_CODE:+ (status $R_CODE)}, no window"
  fi
}

finish_app() { # VERDICT -> the line of the table at the end, what was made for this program removed
  add_summary "$name|$A_TITLE|$1|$v_installer|$v_quiet|$v_program"
  echo "  RESULT $A_TITLE: $1 ($(( $(now) - t_app )) s)"
  stop_all "$work/drive"
  rm -rf "$work" "$inst"
}

try_app() {
  name=$1
  app_spec "$name" || { echo "=== $name: not a name that this script knows"; return; }
  echo "=== APP $name ($A_TITLE)"
  v_installer=-; v_quiet=-; v_program=-
  t_app=$(now)
  left=$(( BUDGET * 60 - (t_app - START) ))
  if [ "$left" -lt $(( A_INSTALL + 240 )) ]; then
    echo "  not tried: $(( left / 60 )) minutes are left of the time that this run may take"
    add_summary "$name|$A_TITLE|NOT TRIED|-|-|no time left"
    return
  fi
  if ! app_get "$name"; then
    add_summary "$name|$A_TITLE|NOT TRIED|-|-|the installer could not be got from the page of its makers"
    return
  fi
  inst=$DL/$A_FILE
  chown tester "$inst"
  work=$OUT/run-$name
  rm -rf "$work"
  mkdir -p "$work"
  chown tester "$work"

  # 1. the installer, opened like a double-click (a program that needs no installing is opened here, and that is all)
  cp -a "$PRISTINE/drive" "$work/drive-a" && chown -R tester "$work"
  mkdir -p "$work/home-a" && chown tester "$work/home-a"
  if [ "$A_KIND" = msi ]; then
    write_go "$work/go-a.sh" "$work/home-a" "$work/drive-a" "$DL" msiexec /i "$(winpath "$inst")"
  else
    write_go "$work/go-a.sh" "$work/home-a" "$work/drive-a" "$DL" "$inst"
  fi
  if [ "$A_KIND" = portable ]; then _wait=$A_WAIT; _keep=yes; else _wait=30; _keep=no; fi
  look "$work/go-a.sh" "$work/drive-a" "$_wait" "$work/a.log" "$_keep"
  describe_run
  if [ -n "$R_WINDOWS" ]; then
    echo "  the installer, opened: first window after $R_FIRST s: $R_WINDOWS; still running at $R_SECS s: $R_ALIVE"
    picture "$name-installer"
  elif [ "$R_ALIVE" = yes ]; then
    echo "  the installer, opened: running at $R_SECS s, but no window"
    picture "$name-installer"
  else
    echo "  the installer, opened: ended by itself with the status $R_CODE after $R_SECS s; no window"
  fi
  wine_said "$work/a.log"
  if [ "$name" = wps ]; then
    # what it put into the drive while it was open (the programs it unpacked or fetched), to see how far it came
    echo "  programs that it put into the drive: $(find "$work/drive-a/drive_c" -newer "$work/go-a.sh" -type f -iname '*.exe' 2>/dev/null | grep -v -i '/drive_c/windows/' | sed 's|.*/||' | sort | head -n 20 | tr '\n' ' ')"
    echo "  libraries that it put into the drive: $(find "$work/drive-a/drive_c" -newer "$work/go-a.sh" -type f -iname '*.dll' 2>/dev/null | grep -c -v -i '/drive_c/windows/'); all that it wrote there: $(find "$work/drive-a/drive_c" -newer "$work/go-a.sh" -type f 2>/dev/null | grep -v -i '/drive_c/windows/' | tr '\n' '\0' | xargs -0 -r du -cm 2>/dev/null | tail -n 1 | cut -f 1) MB"
    echo "  the last lines of what was said:"
    grep -v -E 'winemenubuilder|^$' "$work/a.log" 2>/dev/null | tail -n 14 | cut -c 1-400 | sed 's/^/      log: /'
  fi
  finish_look "$work/drive-a"
  rm -rf "$work/drive-a" "$work/home-a"
  if [ "$A_KIND" = portable ]; then
    # the program itself was opened just now
    v_program=$D_TEXT
    case $D_LEVEL in
      2) finish_app WORKS ;;
      1) show_log "$work/a.log"; finish_app "OPENS WITH PROBLEMS" ;;
      *) show_log "$work/a.log"; finish_app FAILS ;;
    esac
    return
  fi
  if [ "$D_LEVEL" -gt 0 ]; then v_installer="window after ${R_FIRST}s"; elif [ "$R_ALIVE" = yes ]; then v_installer="runs, no window"; else v_installer="ends at once (status $R_CODE), no window"; fi

  # 2. the installer, asked to work without questions, on a fresh drive
  cp -a "$PRISTINE/drive" "$work/drive" && chown -R tester "$work"
  mkdir -p "$work/home" && chown tester "$work/home"
  : > "$work/marker"
  sleep 1
  # shellcheck disable=SC2086  # the switches are words on purpose
  if [ "$A_KIND" = msi ] && [ "$A_MSILOG" = yes ]; then
    write_go "$work/go-q.sh" "$work/home" "$work/drive" "$DL" msiexec /i "$(winpath "$inst")" $A_QUIET '/l*v' "$(winpath "$work/msi.log")"
  elif [ "$A_KIND" = msi ]; then
    write_go "$work/go-q.sh" "$work/home" "$work/drive" "$DL" msiexec /i "$(winpath "$inst")" $A_QUIET
  else
    write_go "$work/go-q.sh" "$work/home" "$work/drive" "$DL" "$inst" $A_QUIET
  fi
  look "$work/go-q.sh" "$work/drive" "$A_INSTALL" "$work/q.log"
  if [ "$R_ENDED" -eq 0 ]; then
    Q_CODE=none; Q_SECS=$R_SECS
    echo "  the installer was still running after $A_INSTALL s; windows: ${R_WINDOWS:-none}"
    picture "$name-install-stuck"
  else
    Q_CODE=$R_CODE; Q_SECS=$R_ENDED
    [ -z "$R_WINDOWS" ] || echo "  windows that were there when the installer ended: $R_WINDOWS"
  fi
  _t1=$(now)
  if [ "$R_ENDED" -gt 0 ]; then su tester -c "WINEPREFIX=$work/drive WINEDEBUG=-all timeout 150 wineserver -w" >/dev/null 2>&1; fi
  made=$(count_exe "$work/drive" "$work/marker")
  if [ "$R_ENDED" -eq 0 ]; then
    echo "  the installer, asked to work without questions ($A_QUIET): did not end in $Q_SECS s, so it was stopped; .exe files that it made: $made"
    v_quiet="did not end in ${Q_SECS}s (stopped), $made .exe"
  else
    echo "  the installer, asked to work without questions ($A_QUIET): ended with the status $Q_CODE after $Q_SECS s (then $(( $(now) - _t1 )) s until nothing of it was left); .exe files that it made: $made"
    v_quiet="status $Q_CODE, ${Q_SECS}s, $made .exe"
  fi
  [ "$Q_CODE" = 0 ] || wine_said "$work/q.log"
  if [ "$Q_CODE" != 0 ] && [ "$A_MSILOG" = yes ]; then msi_said "$work/msi.log"; fi
  finish_look "$work/drive"
  if [ "$Q_CODE" != 0 ] && [ "$A_RETRY_MENU" = yes ]; then
    # the engine leaves Wine's menu maker out (winemenubuilder); a package that makes Start menu entries may stop on that
    cp -a "$PRISTINE/drive" "$work/drive-r" && chown -R tester "$work"
    mkdir -p "$work/home-r" && chown tester "$work/home-r"
    GO_OVERRIDES='mscoree=d;mshtml=d;winedbg.exe=d'
    # shellcheck disable=SC2086  # the switches are words on purpose
    write_go "$work/go-r.sh" "$work/home-r" "$work/drive-r" "$DL" msiexec /i "$(winpath "$inst")" $A_QUIET '/l*v' "$(winpath "$work/msi-r.log")"
    GO_OVERRIDES=
    quiet_run "$work/go-r.sh" "$A_INSTALL" "$work/r.log"
    echo "  once more, with Wine's menu maker left on (the engine turns it off): status $Q_CODE after $Q_SECS s"
    v_quiet="$v_quiet; with the menu maker on: status $Q_CODE"
    if [ "$Q_CODE" = 0 ]; then
      stop_all "$work/drive-r"
      rm -rf "${work:?}/drive" "${work:?}/home"
      mv "$work/drive-r" "$work/drive"
      mv "$work/home-r" "$work/home"
    else
      wine_said "$work/r.log"
      msi_said "$work/msi-r.log"
      stop_all "$work/drive-r"
      rm -rf "$work/drive-r" "$work/home-r"
    fi
  fi

  # 3. the program that was installed
  main=$(find "$work/drive/drive_c" -type f -iname "$A_MAIN" 2>/dev/null | grep -v -i '/drive_c/windows/' | shallowest)
  if [ -z "$main" ]; then
    echo "  the program $A_MAIN was not found in the drive after the install; .exe files that the installer made: $(find "$work/drive/drive_c" -newer "$work/marker" -type f -iname '*.exe' 2>/dev/null | grep -v -i '/drive_c/windows/' | sed "s|.*/drive_c/||" | head -n 6 | tr '\n' ' ')"
    show_log "$work/q.log"
    v_program="the installed program was not found"
    finish_app FAILS
    return
  fi
  echo "  the program: ${main#"$work"/drive/drive_c/}"
  maindir=${main%/*}
  if [ "$A_CONSOLE" = yes ]; then
    write_go "$work/go-m.sh" "$work/home" "$work/drive" "$maindir" "$main" --version
    quiet_run "$work/go-m.sh" 120 "$work/m.log"
    said=$(grep -v -E '^[0-9a-f]+:(err|fixme):' "$work/m.log" | tr -d '\r' | head -n 2 | tr '\n' ' ' | cut -c 1-100)
    echo "  the program, asked for its version: status $Q_CODE after $Q_SECS s; it says: ${said:-nothing}"
    if [ "$Q_CODE" = 0 ] && [ -n "$said" ]; then
      v_program="answers: $said"
      finish_app WORKS
    else
      v_program="did not answer (status $Q_CODE)"
      wine_said "$work/m.log"
      show_log "$work/m.log"
      finish_app FAILS
    fi
    return
  fi
  write_go "$work/go-m.sh" "$work/home" "$work/drive" "$maindir" "$main"
  look "$work/go-m.sh" "$work/drive" "$A_WAIT" "$work/m.log" yes
  describe_run
  first_level=$D_LEVEL; v_program=$D_TEXT
  if [ -n "$R_WINDOWS" ]; then
    echo "  the program, opened: first window after $R_FIRST s: $R_WINDOWS; still running at $R_SECS s: $R_ALIVE"
    picture "$name-program"
  elif [ "$R_ALIVE" = yes ]; then
    echo "  the program, opened: running at $R_SECS s, but no window"
    picture "$name-program"
  else
    echo "  the program, opened: ended by itself with the status $R_CODE after $R_SECS s; no window"
  fi
  wine_said "$work/m.log"
  finish_look "$work/drive"
  level=$first_level
  if { [ "$first_level" -lt 2 ] && [ -n "$A_ALT" ]; } || [ -n "$A_ALT_ENV" ]; then
    echo "  once more, with: $A_ALT ${A_ALT_ENV:+(and the setting $A_ALT_ENV)}"
    GO_ENV=$A_ALT_ENV
    # shellcheck disable=SC2086  # the switches are words on purpose
    write_go "$work/go-m2.sh" "$work/home" "$work/drive" "$maindir" "$main" $A_ALT
    GO_ENV=
    look "$work/go-m2.sh" "$work/drive" "$A_WAIT" "$work/m2.log" yes
    describe_run
    if [ -n "$R_WINDOWS" ]; then
      echo "  the program with those switches: first window after $R_FIRST s: $R_WINDOWS; still running at $R_SECS s: $R_ALIVE"
      picture "$name-program-alt"
    else
      echo "  the program with those switches: no window; running at $R_SECS s: $R_ALIVE${R_CODE:+; ended with the status $R_CODE}"
    fi
    wine_said "$work/m2.log"
    finish_look "$work/drive"
    v_program="$v_program; with ${A_ALT}${A_ALT_ENV}: $D_TEXT"
    if [ "$first_level" -lt 2 ] && [ "$D_LEVEL" -ge 1 ]; then level=1; fi
  fi
  case $level in
    2) finish_app WORKS ;;
    1) show_log "$work/m.log"; finish_app "OPENS WITH PROBLEMS" ;;
    *) show_log "$work/m.log"; finish_app FAILS ;;
  esac
}

# ---- go ----------------------------------------------------------------------------------------------------------------------
echo "--- making the drive that the programs start from (wineboot --init, the add-ons for .NET and for web pages off)"
t0=$(now)
if ! make_pristine; then
  echo "the drive was NOT made"
  su tester -c "HOME=$PRISTINE/home WINEPREFIX=$PRISTINE/drive DISPLAY=:77 WINEDEBUG=err+all timeout 120 wineboot --init" 2>&1 | head -n 8 | cut -c 1-200
  exit 1
fi
echo "the drive was made in $(( $(now) - t0 )) s; it holds $(du -sm "$PRISTINE/drive" | cut -f1) MB"
pkill -u tester >/dev/null 2>&1

for app in $APPS; do
  try_app "$app"
  df -m "$OUT" | awk 'NR == 2 {print "  (free: " $4 " MB)"}'
done

echo
echo "=== SUMMARY: what a person gets who downloads each program from its makers and uses it in the .exe layer's Wine ==="
printf '%s' "$SUMMARY" | while IFS='|' read -r s_name s_title s_verdict s_installer s_quiet s_program; do
  [ -n "$s_name" ] || continue
  if [ "$s_installer" = - ] && [ "$s_quiet" = - ]; then
    echo "SUMMARY $s_title: $s_verdict - $s_program"
  else
    echo "SUMMARY $s_title: $s_verdict - the installer opened: $s_installer; installed without questions: $s_quiet; the program: $s_program"
  fi
done
n_all=$(printf '%s' "$SUMMARY" | grep -c .)
n_w=$(printf '%s' "$SUMMARY" | grep -c '|WORKS|')
n_p=$(printf '%s' "$SUMMARY" | grep -c '|OPENS WITH PROBLEMS|')
n_f=$(printf '%s' "$SUMMARY" | grep -c '|FAILS|')
n_n=$(printf '%s' "$SUMMARY" | grep -c '|NOT TRIED|')
echo "TOTAL: $n_all programs: $n_w work, $n_p open with problems, $n_f fail, $n_n not tried; $(( ($(now) - START) / 60 )) minutes"
echo
echo "NOT tried here: this system's sandbox (a plain container cannot make it) and the graphics card of a real laptop."
exit 0
