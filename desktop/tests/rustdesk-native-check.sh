#!/bin/sh
# rustdesk-native-check.sh - tries RustDesk's own package for this kind of system (a .deb, from the release page of its
# makers) in the container of the cloud check, which is thrown away afterwards.
#
# Why: the Windows build of RustDesk does not work in the engine for PC programs (its window closes after a second, and its
# service asks for parts of the other system that the engine does not have), so a person who needs RustDesk cannot use it
# that way. The makers also publish a package for this kind of system. Before anything of it is offered to a person, this
# says what it needs, what it would do when it is installed, and whether it opens a window and shows its ID.
#
# What it does (as root in the container, and as the ordinary user "tester" for everything of the package that is run):
#   1. finds the newest release of the makers and its file rustdesk-VERSION-x86_64.deb, gets it, and says its size, its
#      SHA-256 as measured here, and the SHA-256 that the makers' page shows for it (when it shows one);
#   2. reads the package WITHOUT running anything of it: what it needs, the list of its files, the scripts that would run as
#      root when it is installed (printed, to be read), its service and desktop files, the server names inside its program;
#   3. unpacks it into a folder (its scripts are NOT run), installs what it says it needs from the system's own package
#      source (first as a simulation, to say how much that is), and says which libraries are still missing;
#   4. opens the program as "tester" on a virtual screen, waits, lists the windows, keeps a picture of the screen, asks the
#      program for its ID and its version;
#   5. says in one line what happened.
#
# Not tried here: this system's own desktop (a Wayland one: whether the program can take a picture of its screen so that
# another computer can see it), the service that the package sets up (it needs systemd), a connection to another computer.
# The program does what it always does when it starts: it asks the public servers of its makers for an ID.
#
# Usage: sh rustdesk-native-check.sh [--out DIR] [--no-apt] [--wait SECONDS] [--resolve-only]
#   --out DIR        where to keep what is made (default /tmp/rustdesk-native)
#   --no-apt         install no tools and no libraries (for the tests of this script)
#   --wait SECONDS   how long the program is given to open (default 40)
#   --resolve-only   only find the release and its file and say what the makers' page shows; download nothing
# For the tests of this script: RUSTDESK_LOCAL=FILE.deb uses that file in place of the download; RUSTDESK_API_FILE=FILE and
# RUSTDESK_PAGE_FILE=FILE (with RUSTDESK_PAGE_TAG) stand in for what the two pages of the makers answer.
# Exit codes: 0 it ran (the answer is in the output), 2 bad usage, 5 the tools of the check could not be installed, 6 not run
# as root (it makes a user and installs packages: only for a container that is thrown away).

set -u

OUT=/tmp/rustdesk-native
NOAPT=0
WAIT=40
RESOLVE_ONLY=0
USAGE="Usage: sh rustdesk-native-check.sh [--out DIR] [--no-apt] [--wait SECONDS] [--resolve-only]"

while [ $# -gt 0 ]; do
  case $1 in
    --out) [ $# -ge 2 ] || { echo "$USAGE" >&2; exit 2; }; OUT=$2; shift ;;
    --wait) [ $# -ge 2 ] || { echo "$USAGE" >&2; exit 2; }; WAIT=$2; shift ;;
    --no-apt) NOAPT=1 ;;
    --resolve-only) RESOLVE_ONLY=1 ;;
    -h|--help) echo "$USAGE"; exit 0 ;;
    *) echo "$USAGE" >&2; exit 2 ;;
  esac
  shift
done
case $WAIT in ''|*[!0-9]*) echo "$USAGE" >&2; exit 2 ;; esac

if [ "$(id -u)" -ne 0 ]; then
  echo "rustdesk-native-check: run it as root, in a container that is thrown away (it makes a user and installs packages)" >&2
  exit 6
fi

say() { printf '%s\n' "$*"; }
section() { printf '\n== %s\n' "$*"; }

DEB=$OUT/rustdesk.deb
MAIN=
TAG=
NAME=
URL=
GOT=
PAGE_SHA=
WINDOWS=
ALIVE=no
THE_ID=
THE_VERSION=
STARTED=$(date +%s)

list_windows() { # the names of the windows that are showing
  DISPLAY=:77 xdotool search --onlyvisible --name '.' 2>/dev/null | while read -r _w; do
    _n=$(DISPLAY=:77 xdotool getwindowname "$_w" 2>/dev/null | cut -c 1-44)
    [ -n "$_n" ] || continue
    printf '[%s] ' "$_n"
  done
}

picture() { # NAME -> a picture of the screen, kept, and written into the log (as text) so that it can be seen from there
  DISPLAY=:77 import -window root -resize 640x400 "$OUT/pics/$1.png" 2>/dev/null || return 0
  echo "PICTURE-BEGIN $1"
  base64 "$OUT/pics/$1.png" 2>/dev/null
  echo "PICTURE-END $1"
}

as_tester() { # SECONDS COMMAND... -> the command, as the ordinary user, on the virtual screen, ended after SECONDS
  _secs=$1; shift
  su tester -c "cd /tmp && env HOME=/home/tester DISPLAY=:77 XDG_RUNTIME_DIR=/tmp/xdg-tester LIBGL_ALWAYS_SOFTWARE=1 GDK_BACKEND=x11 NO_AT_BRIDGE=1 timeout $_secs $*"
}

missing_libs() { # FILE -> the libraries that the loader does not find for it, as the ordinary user ("none" when all are there)
  _m=$(su tester -c "ldd '$1' 2>&1" | grep 'not found' | sort -u)
  if [ -n "$_m" ]; then printf '%s\n' "$_m" | head -n 30; else say "none"; fi
}

# ---- the container ------------------------------------------------------------------------------------------------------
mkdir -p "$OUT/pics" "$OUT/run" "$OUT/ctl" "$OUT/root"
chmod 755 "$OUT" "$OUT/pics" "$OUT/root"

if [ "$NOAPT" -eq 0 ]; then
  section "set up the container"
  apt-get -o Acquire::Retries=5 update >/dev/null 2>&1
  if ! apt-get -o Acquire::Retries=5 install -y --no-install-recommends ca-certificates curl jq xvfb xdotool imagemagick procps \
      coreutils util-linux binutils libgl1-mesa-dri libegl1 libegl-mesa0 libglx-mesa0 libgles2 fonts-dejavu-core \
      >/dev/null 2>"$OUT/apt-setup.err"; then
    say "the tools of the check could not be installed:"
    tail -n 5 "$OUT/apt-setup.err"
    exit 5
  fi
  say "done"
fi
id tester >/dev/null 2>&1 || useradd -m -s /bin/sh tester
chown tester "$OUT/run"
mkdir -p /tmp/xdg-tester
chown tester /tmp/xdg-tester
chmod 700 /tmp/xdg-tester

# ---- 1. the package ------------------------------------------------------------------------------------------------------
resolve_from_api() { # FILE -> TAG, NAME, URL and PAGE_SHA from what the programming interface of GitHub answered (nonzero: unusable)
  TAG=$(jq -r '.tag_name // empty' "$1" 2>/dev/null)
  NAME=$(jq -r '[.assets[]? | select(.name | test("^rustdesk-[0-9][0-9A-Za-z._-]*-x86_64\\.deb$"))] | .[0].name // empty' "$1" 2>/dev/null)
  [ -n "$TAG" ] && [ -n "$NAME" ] || return 1
  URL=$(jq -r --arg n "$NAME" '[.assets[] | select(.name == $n)] | .[0].browser_download_url // empty' "$1" 2>/dev/null)
  PAGE_SHA=$(jq -r --arg n "$NAME" '[.assets[] | select(.name == $n)] | .[0].digest // empty' "$1" 2>/dev/null | sed -n 's/^sha256://p')
  [ -n "$URL" ] || URL=https://github.com/rustdesk/rustdesk/releases/download/$TAG/$NAME
  return 0
}

resolve_from_page() { # TAG FILE -> NAME, URL and PAGE_SHA from the list of files that the release page shows (nonzero: unusable)
  TAG=$1
  [ -n "$TAG" ] || return 1
  _page=$(tr '\n' ' ' < "$2" 2>/dev/null)
  NAME=$(printf '%s' "$_page" | grep -o 'rustdesk-[0-9][0-9A-Za-z._-]*-x86_64\.deb' | head -n 1)
  [ -n "$NAME" ] || return 1
  URL=https://github.com/rustdesk/rustdesk/releases/download/$TAG/$NAME
  # the part of the page that belongs to this file only (up to the next file), and the SHA-256 in it, when the page shows one
  PAGE_SHA=$(printf '%s' "$_page" | sed 's/releases\/download\//\nASSET /g' | grep "^ASSET $TAG/$NAME\"" | head -n 1 \
    | grep -o 'sha256:[0-9a-f]\{64\}' | head -n 1 | cut -c 8-)
  return 0
}

find_release() {
  _api=$OUT/release.json
  if [ -n "${RUSTDESK_API_FILE:-}" ]; then
    cp "$RUSTDESK_API_FILE" "$_api" 2>/dev/null
  else
    curl -sS -L --max-time 60 -H 'Accept: application/vnd.github+json' -o "$_api" \
      https://api.github.com/repos/rustdesk/rustdesk/releases/latest 2>"$OUT/api.err"
  fi
  if [ -s "$_api" ] && resolve_from_api "$_api"; then
    say "found through the programming interface of GitHub"
    return 0
  fi
  say "the programming interface of GitHub gave no usable answer ($(jq -r '.message // empty' "$_api" 2>/dev/null | cut -c 1-100)$(tail -n 1 "$OUT/api.err" 2>/dev/null | cut -c 1-100)); the release page is read instead"
  _htmltag=${RUSTDESK_PAGE_TAG:-}
  if [ -z "${RUSTDESK_PAGE_FILE:-}" ]; then
    _htmltag=$(curl -sS -I --max-time 60 https://github.com/rustdesk/rustdesk/releases/latest 2>/dev/null | tr -d '\r' \
      | sed -n 's/^[Ll]ocation: .*\/tag\/\(.*\)$/\1/p' | tail -n 1)
    [ -n "$_htmltag" ] || { say "the newest release could not be found on the page of its makers"; return 1; }
    curl -sS -L --max-time 90 -o "$OUT/release.html" "https://github.com/rustdesk/rustdesk/releases/expanded_assets/$_htmltag" 2>"$OUT/page.err"
  else
    cp "$RUSTDESK_PAGE_FILE" "$OUT/release.html" 2>/dev/null
  fi
  if resolve_from_page "$_htmltag" "$OUT/release.html"; then
    say "found on the release page"
    return 0
  fi
  say "no file named rustdesk-VERSION-x86_64.deb could be found for the release '$_htmltag'"
  return 1
}

get_package() {
  if [ -n "${RUSTDESK_LOCAL:-}" ]; then
    cp "$RUSTDESK_LOCAL" "$DEB" 2>/dev/null || { say "the file RUSTDESK_LOCAL names could not be copied"; return 1; }
    TAG=local
    NAME=${RUSTDESK_LOCAL##*/}
    return 0
  fi
  find_release || return 1
  say "release: $TAG"
  say "file: $NAME"
  say "from: $URL"
  say "SHA-256 that the makers' page shows for it: ${PAGE_SHA:-none shown}"
  if [ "$RESOLVE_ONLY" -eq 1 ]; then return 2; fi
  if ! curl -fL --max-time 900 -o "$DEB" "$URL" 2>"$OUT/download.err"; then
    say "the download failed:"
    tail -n 3 "$OUT/download.err"
    return 1
  fi
  return 0
}

section "the package from the page of its makers"
get_package
_got=$?
if [ "$_got" -eq 2 ]; then
  exit 0
fi
if [ "$_got" -eq 0 ]; then
  GOT=$(sha256sum "$DEB" | cut -d' ' -f1)
  say "size: $(wc -c < "$DEB") bytes"
  say "SHA-256 of the file as measured here: $GOT"
  if [ -n "$PAGE_SHA" ]; then
    if [ "$PAGE_SHA" = "$GOT" ]; then
      say "the makers' page shows the same SHA-256 for it"
    else
      say "THE MAKERS' PAGE SHOWS ANOTHER SHA-256: $PAGE_SHA"
    fi
  else
    say "the makers' page shows no SHA-256 for it: the value above is only what was measured here"
  fi
  if [ "$(dpkg-deb -f "$DEB" Package 2>/dev/null)" != rustdesk ]; then
    say "the file is not a package named rustdesk"
    GOT=
  fi
fi

if [ -z "$GOT" ]; then
  section "result"
  say "RUSTDESK-NATIVE: NOT TRIED - the package could not be had (see above)"
  exit 0
fi

# ---- 2. what the package says (nothing of it is run) ---------------------------------------------------------------------
section "what the package says about itself (nothing of it is run)"
dpkg-deb -f "$DEB" Package Version Architecture Installed-Size Maintainer Depends Pre-Depends Recommends Suggests Conflicts Provides 2>&1 \
  | cut -c 1-700

section "its files: permissions, size, path (the first 60)"
dpkg-deb -c "$DEB" 2>/dev/null | awk '{ print $1, $3, $6, $7, $8 }' | head -n 60
say "..."
say "files in all: $(dpkg-deb -c "$DEB" 2>/dev/null | wc -l)"

section "the files that start something or ask for rights (services, desktop entries, rights rules, programs in bin)"
dpkg-deb -c "$DEB" 2>/dev/null | awk '{ print $1, $6, $7, $8 }' | grep -E '\.service|\.desktop|\.policy|/s?bin/|systemd|polkit|pam|sudoers|udev|setuid' | head -n 40

dpkg-deb -e "$DEB" "$OUT/ctl" 2>/dev/null
for f in preinst postinst prerm postrm; do
  if [ -f "$OUT/ctl/$f" ]; then
    section "the script $f of the package (it would run as root when the package is installed or removed)"
    sed -n '1,90p' "$OUT/ctl/$f" | cut -c 1-200
  fi
done

# ---- 3. unpack, libraries ------------------------------------------------------------------------------------------------
section "unpack it (its scripts are not run) and find the program"
dpkg-deb -x "$DEB" "$OUT/root" 2>"$OUT/unpack.err" || { say "it could not be unpacked:"; tail -n 3 "$OUT/unpack.err"; }
chmod -R go+rX "$OUT/root" 2>/dev/null
say "SIZE: unpacked it takes $(du -sm "$OUT/root" | cut -f1) MB in $(find "$OUT/root" -type f | wc -l) files (the file itself: $(wc -c < "$DEB") bytes)"
for _c in $(find "$OUT/root" -type f -name rustdesk -perm -u+x 2>/dev/null | sort); do
  if [ -z "$MAIN" ]; then MAIN=$_c; fi
  if readelf -h "$_c" >/dev/null 2>&1; then MAIN=$_c; break; fi
done
if [ -z "$MAIN" ]; then
  say "no program named rustdesk is in the package"
  section "result"
  say "RUSTDESK-NATIVE: FAILS - the package holds no program named rustdesk"
  exit 0
fi
MAIN_DIR=${MAIN%/*}
say "program: ${MAIN#"$OUT"/root}"
say "its size: $(wc -c < "$MAIN") bytes; kind: $(readelf -h "$MAIN" 2>/dev/null | sed -n 's/^ *Type: *//p' | head -n 1)"
say "what lies beside it: $(find "$MAIN_DIR" -maxdepth 1 -mindepth 1 -printf '%f ' 2>/dev/null | cut -c 1-300)"
if [ -d "$MAIN_DIR/lib" ]; then say "its lib folder: $(find "$MAIN_DIR/lib" -maxdepth 1 -mindepth 1 -printf '%f ' 2>/dev/null | cut -c 1-300)"; fi

section "addresses of servers that are written into its files (what it would talk to by default)"
find "$OUT/root" -type f \( -name 'librustdesk*' -o -name rustdesk \) -exec strings -a {} + 2>/dev/null \
  | grep -o -E '[A-Za-z0-9.-]+\.rustdesk\.com|https?://[A-Za-z0-9./_-]+' | sort -u | head -n 30

DEPS=$(dpkg-deb -f "$DEB" Depends 2>/dev/null | tr ',' '\n' | sed -e 's/^ *//' -e 's/ *|.*//' -e 's/ *(.*//' -e 's/ *$//' \
  | grep -v '^$' | tr '\n' ' ')
say "what it asks for (the first of each choice): $DEPS"

if [ "$NOAPT" -eq 0 ]; then
  section "what its needs would add to a bare container (a simulation)"
  # shellcheck disable=SC2086
  apt-get install -s --no-install-recommends $DEPS 2>&1 | grep -E 'newly installed|additional disk space|Unable to locate|has no installation candidate|E: ' | head -n 8
  section "install what it needs, from the system's own package source"
  # shellcheck disable=SC2086
  if apt-get install -y --no-install-recommends $DEPS >"$OUT/apt-deps.log" 2>&1; then
    say "installed in one step"
    say "SIZE: apt's own words on it (the container already has the tools of this check, so this is a little less than a bare system needs):"
    grep -E 'newly installed|Need to get|After this operation' "$OUT/apt-deps.log" | cut -c 1-200
  else
    say "not in one step; one by one:"
    tail -n 3 "$OUT/apt-deps.log" | cut -c 1-200
    for _p in $DEPS; do
      apt-get install -y --no-install-recommends "$_p" >/dev/null 2>"$OUT/apt-one.err" \
        || say "could not be installed: $_p ($(tail -n 1 "$OUT/apt-one.err" | cut -c 1-140))"
    done
  fi
fi

section "libraries that the program still does not find (listed by the loader, as the ordinary user)"
missing_libs "$MAIN"
for _lib in $(find "$MAIN_DIR" -type f -name 'librustdesk*.so*' 2>/dev/null | sort | head -n 2); do
  say "and for ${_lib#"$OUT"/root}:"
  missing_libs "$_lib"
done

# ---- 4. open it ------------------------------------------------------------------------------------------------------------
section "open the program as an ordinary user on a virtual screen"
Xvfb :77 -screen 0 1280x800x24 -ac -nolisten tcp >"$OUT/xvfb.log" 2>&1 &
XVFB_PID=$!
sleep 3
cat > "$OUT/run/start.sh" <<EOF
#!/bin/sh
cd /tmp
timeout $((WAIT + 90)) '$MAIN' > '$OUT/run/gui.log' 2>&1
echo "\$?" > '$OUT/run/gui.exit'
EOF
chmod 755 "$OUT/run/start.sh"
as_tester 5 "setsid sh '$OUT/run/start.sh' >/dev/null 2>&1 &" >/dev/null 2>&1
sleep "$WAIT"
WINDOWS=$(list_windows)
if pgrep -u tester -f "$MAIN" >/dev/null 2>&1; then ALIVE=yes; fi
say "the program still runs after $WAIT seconds: $ALIVE"
if [ -s "$OUT/run/gui.exit" ]; then say "it ended, with the code $(cat "$OUT/run/gui.exit")"; fi
say "windows: ${WINDOWS:-none}"
picture rustdesk-native-window
say "MEMORY: the processes of RustDesk use $(ps -u tester -o rss= -o args= 2>/dev/null | awk '/rustdesk/ { s += $1 } END { printf "%d", s / 1024 }') MB (resident, summed; shared parts are counted once for each process)"
say "what the program wrote while it ran (the last 25 lines):"
tail -n 25 "$OUT/run/gui.log" 2>/dev/null | cut -c 1-220

THE_ID=$(as_tester 30 "'$MAIN' --get-id" 2>"$OUT/run/getid.err" | tail -n 1 | tr -cd '0-9A-Za-z' | cut -c 1-40)
THE_VERSION=$(as_tester 20 "'$MAIN' --version" 2>&1 | tail -n 1 | tr -cd '0-9A-Za-z. _-' | cut -c 1-40)
say "its ID (--get-id): ${THE_ID:-nothing}"
say "its version (--version): ${THE_VERSION:-nothing}"
if [ -s "$OUT/run/getid.err" ]; then say "what --get-id said on its error channel:"; tail -n 5 "$OUT/run/getid.err" | cut -c 1-200; fi

say "what it made in the home folder of the test user (names only; its settings hold keys and are not printed):"
find /home/tester -maxdepth 4 \( -path '*/rustdesk*' -o -path '*/RustDesk*' \) 2>/dev/null | head -n 12
_log=$(find /home/tester -type f -name '*.log' -path '*ustdesk*' -printf '%T@ %p\n' 2>/dev/null | sort -rn | head -n 1 | cut -d' ' -f2-)
if [ -n "$_log" ]; then say "the end of its own log file ${_log#/home/tester/}:"; tail -n 15 "$_log" | cut -c 1-200; fi

pkill -u tester >/dev/null 2>&1
kill "$XVFB_PID" >/dev/null 2>&1

# ---- 5. the answer ---------------------------------------------------------------------------------------------------------
section "result"
case $THE_ID in
  [0-9][0-9][0-9][0-9][0-9][0-9]*) _id_ok=yes ;;
  *) _id_ok=no ;;
esac
if [ "$ALIVE" = yes ] && [ -n "$WINDOWS" ] && [ "$_id_ok" = yes ]; then
  _verdict="WORKS - it opens a window and gives an ID"
elif [ "$ALIVE" = yes ] || [ -n "$WINDOWS" ] || [ "$_id_ok" = yes ]; then
  _verdict="OPENS WITH PROBLEMS - runs: $ALIVE; window: ${WINDOWS:-none}; ID: ${THE_ID:-none}"
else
  _verdict="FAILS - it did not stay open, showed no window and gave no ID"
fi
say "RUSTDESK-NATIVE: $_verdict"
say "release $TAG, file $NAME, $(wc -c < "$DEB") bytes, SHA-256 $GOT"
say "took $(( $(date +%s) - STARTED )) seconds"
say "NOT tried here: this system's own desktop (Wayland: taking a picture of the screen for another computer), the service that the package sets up, a connection to another computer."
exit 0
