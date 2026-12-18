#!/bin/sh
# native-apps-check.sh - do well-known programs, in their versions made for this system, install from Debian 13's own package archive and
# open, on top of what the Personal OS image carries?
#
# Many people start with the PC installers (.exe, .msi) of the programs that they know. Some of those cannot work under Wine (tried in
# desktop/tests/exe-apps-check.sh). Most of these programs have a version made for this kind of system, and Debian 13's archive carries it:
# signed, updated with the rest of the system, and no file from anywhere else is needed. This script finds out, for each candidate:
#   1. what the package system would fetch and how much room it takes (asked before anything is installed, on top of the image's own
#      packages, so that the numbers are the ones a Personal OS computer would see);
#   2. whether it installs, which entry it puts into the menu (name, command, picture), and which command starts it;
#   3. whether it opens a window, as an ordinary user on a virtual screen, whether it is still there some seconds later, how much memory
#      it takes, and a picture of the screen.
# It changes nothing in the project. It is meant for a container that is thrown away, as administrator, with a network. Nothing comes from
# anywhere but the system's own package archive.
#
# Usage (inside the container):  sh desktop/tests/native-apps-check.sh [--out DIR] [--apps "vlc gimp ..."] [--no-base] [--list]
set -u

ALL_APPS="vlc libreoffice telegram obs audacity gimp thunderbird qbittorrent keepassxc inkscape filezilla putty node"
OUT=/tmp/native-apps
APPS=
BASE=1
while [ "$#" -gt 0 ]; do
  case $1 in
    --out) OUT=${2:?}; shift 2 ;;
    --apps) APPS=${2:?}; shift 2 ;;
    --no-base) BASE=0; shift ;;
    --list) echo "$ALL_APPS"; exit 0 ;;
    *) echo "native-apps-check: unknown word $1" >&2; exit 2 ;;
  esac
done
[ -n "$APPS" ] || APPS=$ALL_APPS
[ "$(id -u)" = 0 ] || { echo "native-apps-check: run it as administrator, in a container made to be thrown away" >&2; exit 2; }
REPO=$(cd "$(dirname "$0")/../.." && pwd -P)
mkdir -p "$OUT/pics"
export DEBIAN_FRONTEND=noninteractive
APT="apt-get -o Acquire::Retries=5"

# app_spec NAME -> N_TITLE, N_PACKAGES, N_COMMAND (what starts it), N_CONSOLE (yes: no window, ask it for its version), N_WAIT
app_spec() {
  N_TITLE=$1; N_PACKAGES=$1; N_COMMAND=$1; N_CONSOLE=no; N_WAIT=25
  case $1 in
    vlc)         N_TITLE="VLC media player" ;;
    libreoffice) N_TITLE="LibreOffice"; N_PACKAGES="libreoffice-writer libreoffice-calc libreoffice-impress libreoffice-gtk3"; N_COMMAND="libreoffice --norestore"; N_WAIT=40 ;;
    telegram)    N_TITLE="Telegram"; N_PACKAGES="telegram-desktop"; N_COMMAND="telegram-desktop" ;;
    obs)         N_TITLE="OBS Studio"; N_PACKAGES="obs-studio"; N_COMMAND="obs"; N_WAIT=35 ;;
    audacity)    N_TITLE="Audacity" ;;
    gimp)        N_TITLE="GIMP"; N_WAIT=45 ;;
    thunderbird) N_TITLE="Thunderbird"; N_WAIT=35 ;;
    qbittorrent) N_TITLE="qBittorrent" ;;
    keepassxc)   N_TITLE="KeePassXC" ;;
    inkscape)    N_TITLE="Inkscape"; N_WAIT=45 ;;
    filezilla)   N_TITLE="FileZilla" ;;
    putty)       N_TITLE="PuTTY" ;;
    node)        N_TITLE="Node.js"; N_PACKAGES="nodejs npm"; N_COMMAND="node --version"; N_CONSOLE=yes ;;
    *) return 1 ;;
  esac
  return 0
}

$APT update >/dev/null 2>&1 || { echo "apt-get update failed"; exit 1; }
if [ "$BASE" = 1 ]; then
  # what the image carries (its two lists), without the parts that only a real computer needs: the start-up, the installer, the firmware
  LIST=$(cat "$REPO/image/config/package-lists/personal-os.list.chroot" "$REPO/image/config/package-lists/browser.list.chroot" 2>/dev/null \
    | sed 's/#.*//' | tr -s ' \t' '\n' | grep -v '^$' \
    | grep -v -E '^(live-|grub|shim|calamares|cryptsetup|systemd-cryptsetup|initramfs|os-prober|mokutil|efibootmgr|user-setup|keyboard-configuration|console-setup|plymouth|unattended-upgrades|apparmor|earlyoom|systemd-zram|udisks2|network-manager|wpasupplicant|nftables|greetd|cage|squashfs|parted|fdisk|dosfstools|ntfs-3g|rsync|e2fsprogs|firmware|intel-microcode|amd64-microcode)' | tr '\n' ' ')
  echo "--- the image's own packages (without the start-up, the installer and the like): $(echo "$LIST" | wc -w) names"
  # shellcheck disable=SC2086  # the list is words on purpose
  if $APT install -y --no-install-recommends $LIST >/tmp/base.log 2>&1; then
    echo "the image's packages: installed ($(dpkg-query -W 2>/dev/null | wc -l) packages now)"
  else
    echo "the image's packages: NOT all installed; the sizes below are then larger than on a Personal OS computer"
    tail -n 5 /tmp/base.log | cut -c 1-200 | sed 's/^/    apt: /'
  fi
fi
$APT install -y --no-install-recommends xvfb xauth x11-utils xdotool imagemagick procps dbus-daemon >/tmp/tools.log 2>&1 \
  || { echo "install of the tools FAILED"; tail -n 6 /tmp/tools.log | cut -c 1-200; exit 1; }
echo "computer: $(nproc) processors, $(awk '/MemTotal/ {printf "%d MB", $2 / 1024}' /proc/meminfo) memory"

# 1. what each one would fetch, asked before any of them is installed
echo "--- what the package system would fetch for each (asked before any is installed)"
for name in $APPS; do
  app_spec "$name" || continue
  # shellcheck disable=SC2086
  $APT install --no-install-recommends --assume-no $N_PACKAGES >"/tmp/ask-$name.log" 2>&1
  new=$(sed -n 's/^[0-9]* upgraded, \([0-9]*\) newly installed.*/\1/p' "/tmp/ask-$name.log" | head -n 1)
  get=$(sed -n 's/^Need to get \([^ ]* [kMG]B\).*/\1/p' "/tmp/ask-$name.log" | head -n 1)
  use=$(sed -n 's/^After this operation, \([^ ]* [kMG]B\).*/\1/p' "/tmp/ask-$name.log" | head -n 1)
  have=$(apt-cache policy "${N_PACKAGES%% *}" 2>/dev/null | sed -n 's/^ *Candidate: //p')
  if [ -z "$have" ] || [ "$have" = "(none)" ]; then
    echo "SIZE $name|$N_TITLE|NOT IN THE ARCHIVE|-|-|-"
  else
    echo "SIZE $name|$N_TITLE|version $have|${new:-?} new packages|fetch ${get:-?}|disk ${use:-?}"
  fi
done

# 1b. only asked, never installed or opened here: other programs for the same and for nearby jobs (films, packed folders, office,
# documents, and the ones of the list above that are not installed in this run), to compare what each would cost. Names joined by a
# plus sign are asked for together.
ONLY_ASKED="mpv 7zip unar xarchiver engrampa file-roller abiword gnumeric evince libreoffice-writer+libreoffice-gtk3 libreoffice-calc+libreoffice-gtk3"
for name in $ALL_APPS; do
  case " $APPS " in
    *" $name "*) ;;
    *) app_spec "$name" && ONLY_ASKED="$ONLY_ASKED $(echo "$N_PACKAGES" | tr ' ' '+')" ;;
  esac
done
echo "--- only asked what they would fetch (none of these is installed or opened in this run)"
for item in $ONLY_ASKED; do
  pkgs=$(echo "$item" | tr '+' ' ')
  # shellcheck disable=SC2086
  $APT install --no-install-recommends --assume-no $pkgs >/tmp/ask-only.log 2>&1
  new=$(sed -n 's/^[0-9]* upgraded, \([0-9]*\) newly installed.*/\1/p' /tmp/ask-only.log | head -n 1)
  get=$(sed -n 's/^Need to get \([^ ]* [kMG]B\).*/\1/p' /tmp/ask-only.log | head -n 1)
  use=$(sed -n 's/^After this operation, \([^ ]* [kMG]B\).*/\1/p' /tmp/ask-only.log | head -n 1)
  have=$(apt-cache policy "${pkgs%% *}" 2>/dev/null | sed -n 's/^ *Candidate: //p')
  if [ -z "$have" ] || [ "$have" = "(none)" ]; then
    echo "SIZE-ONLY $item|NOT IN THE ARCHIVE|-|-|-"
  else
    echo "SIZE-ONLY $item|version $have|${new:-?} new packages|fetch ${get:-?}|disk ${use:-?}"
  fi
done

if ! id tester >/dev/null 2>&1; then useradd -m -s /bin/sh tester; fi
Xvfb :78 -screen 0 1280x800x24 >/tmp/xvfb.log 2>&1 &
XVFB=$!
sleep 3
# shellcheck disable=SC2329  # it runs when the script ends (trap)
cleanup() { kill "$XVFB" 2>/dev/null; }
trap cleanup EXIT

list_windows() {
  DISPLAY=:78 xdotool search --onlyvisible --name '.' 2>/dev/null | while read -r _w; do
    _n=$(DISPLAY=:78 xdotool getwindowname "$_w" 2>/dev/null | cut -c 1-44)
    [ -n "$_n" ] && printf '[%s] ' "$_n"
  done
}
picture() {
  DISPLAY=:78 import -window root -resize 640x400 "$OUT/pics/$1.png" 2>/dev/null || return 0
  echo "  picture $1: $(identify -format '%k colours' "$OUT/pics/$1.png" 2>/dev/null)"
  echo "PICTURE-BEGIN $1"
  base64 "$OUT/pics/$1.png" 2>/dev/null
  echo "PICTURE-END $1"
}

SUMMARY=
for name in $APPS; do
  app_spec "$name" || { echo "=== $name: not a name that this script knows"; continue; }
  echo "=== APP $name ($N_TITLE)"
  t0=$(date +%s)
  before=$(df -m / | awk 'NR == 2 {print $3}')
  # shellcheck disable=SC2086
  if ! $APT install -y --no-install-recommends $N_PACKAGES >"/tmp/install-$name.log" 2>&1; then
    echo "  the install FAILED:"; tail -n 6 "/tmp/install-$name.log" | cut -c 1-220 | sed 's/^/    apt: /'
    SUMMARY="$SUMMARY$name|$N_TITLE|NOT INSTALLED|-
"
    continue
  fi
  echo "  installed in $(( $(date +%s) - t0 )) s; disk grew by $(( $(df -m / | awk 'NR == 2 {print $3}') - before )) MB (after the ones before it)"
  # the entries that it puts into the menu
  for pkg in $N_PACKAGES; do
    dpkg -L "$pkg" 2>/dev/null | grep -E '^/usr/share/applications/[^/]*\.desktop$' | while read -r d; do
      echo "  menu entry ${d##*/}: Name=$(sed -n 's/^Name=//p' "$d" | head -n 1) | Exec=$(sed -n 's/^Exec=//p' "$d" | head -n 1 | cut -c 1-60) | Icon=$(sed -n 's/^Icon=//p' "$d" | head -n 1) | NoDisplay=$(sed -n 's/^NoDisplay=//p' "$d" | head -n 1)"
    done
  done
  cmd=${N_COMMAND%% *}
  if ! command -v "$cmd" >/dev/null 2>&1; then
    echo "  the command $cmd is NOT there after the install"
    SUMMARY="$SUMMARY$name|$N_TITLE|INSTALLED, NO COMMAND|-
"
    continue
  fi
  if [ "$N_CONSOLE" = yes ]; then
    said=$(su tester -c "timeout 30 $N_COMMAND" 2>&1 | head -n 1 | cut -c 1-80)
    echo "  $N_COMMAND says: $said"
    if [ -n "$said" ]; then verdict="WORKS - answers: $said"; else verdict="INSTALLED, SAYS NOTHING"; fi
    SUMMARY="$SUMMARY$name|$N_TITLE|$verdict|-
"
    continue
  fi
  mkdir -p "/tmp/run-$name" && chown tester "/tmp/run-$name" && chmod 700 "/tmp/run-$name"
  su tester -c "cd /home/tester && XDG_RUNTIME_DIR=/tmp/run-$name DISPLAY=:78 timeout $((N_WAIT + 20)) dbus-run-session -- $N_COMMAND" >"/tmp/run-$name.log" 2>&1 &
  runner=$!
  first=0; i=0
  while [ "$i" -lt "$N_WAIT" ]; do
    sleep 1; i=$((i + 1))
    if [ "$first" -eq 0 ] && [ -n "$(list_windows)" ]; then first=$i; fi
    kill -0 "$runner" 2>/dev/null || break
  done
  windows=$(list_windows)
  alive=no; kill -0 "$runner" 2>/dev/null && alive=yes
  mem=$(for p in $(pgrep -u tester); do awk '/^VmRSS:/ {print $2}' "/proc/$p/status" 2>/dev/null; done | awk '{s += $1} END {print int(s / 1024)}')
  echo "  opened: first window after $first s; windows at $i s: ${windows:-none}; still running: $alive; memory of all it started: ${mem:-0} MB"
  picture "native-$name"
  if [ "$first" -gt 0 ] && [ "$alive" = yes ]; then
    verdict="WORKS - a window after ${first}s, still there at ${i}s, ${mem:-0} MB"
  elif [ "$first" -gt 0 ]; then
    verdict="A WINDOW, THEN IT ENDED"
  elif [ "$alive" = yes ]; then
    verdict="RUNS, NO WINDOW"
  else
    verdict="ENDS AT ONCE"
  fi
  if [ "$first" -eq 0 ] || [ "$alive" != yes ]; then tail -n 6 "/tmp/run-$name.log" | cut -c 1-220 | sed 's/^/    it said: /'; fi
  pkill -u tester >/dev/null 2>&1
  sleep 2
  pkill -9 -u tester >/dev/null 2>&1
  wait "$runner" 2>/dev/null
  SUMMARY="$SUMMARY$name|$N_TITLE|$verdict|${windows:-none}
"
done

echo "=== RESULTS"
printf '%s' "$SUMMARY" | while IFS='|' read -r n title verdict windows; do
  [ -n "$n" ] || continue
  echo "NATIVE $title: $verdict; windows: $windows"
done
echo "What this cannot say: how each program does on a real graphics card, with sound, a camera or a microphone, and on this desktop's own"
echo "window manager (the virtual screen here has none)."
echo "NATIVE-APPS: done"
