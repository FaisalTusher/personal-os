#!/bin/sh
# Tests for personal-os-add-rustdesk. Needs POSIX sh and the usual tools.
#
# Nothing here touches the network or the real system: apt-get, dpkg, dpkg-deb, dpkg-query, wget, curl, systemctl and pkill are
# stand-ins, every file goes into a made-up root folder (with a space in its name on purpose), and the "package" is a made-up
# file whose size and SHA-256 are written into a copy of the program in place of the pinned ones. sha256sum is the real one,
# because the fingerprint check is the point.
# shellcheck disable=SC2016  # single-quoted text below is program code on purpose
set -u

HERE=$(cd "$(dirname "$0")" && pwd)
ADD=$HERE/../bin/personal-os-add-rustdesk
T=$(mktemp -d)
SH=$(command -v sh)

cleanup() { rm -rf "$T"; }
trap cleanup EXIT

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
    printf 'FAIL %s\n  wanted a match for: %s\n  in:\n%s\n' "$1" "$3" "$(printf '%s\n' "$2" | head -n 12 | sed 's/^/    /')"
  fi
}
check_lacks() { # name text regex
  if printf '%s\n' "$2" | grep -Eq -- "$3"; then
    FAIL=$((FAIL + 1))
    printf 'FAIL %s\n  did not want a match for: %s\n  in:\n%s\n' "$1" "$3" "$(printf '%s\n' "$2" | head -n 12 | sed 's/^/    /')"
  else
    PASS=$((PASS + 1))
  fi
}

command -v sha256sum >/dev/null 2>&1 || { echo "these tests need sha256sum"; exit 1; }

# ---- the made-up package and the copy of the program under test ---------------------

printf 'a made-up RustDesk package, for the tests only\n' > "$T/rustdesk.deb"
SIZE=$(wc -c < "$T/rustdesk.deb" | tr -d ' ')
SUM=$(sha256sum "$T/rustdesk.deb" | cut -d ' ' -f 1)
# the same length, other bytes: the size check passes, the fingerprint check must not
printf 'a made-up RustDesk package, for the tests ONLY\n' > "$T/same-size.deb"
# a different length
printf 'short\n' > "$T/short.deb"
: > "$T/empty.deb"
check made-up-files-are-as-meant "$SIZE|$SIZE|no" "$(wc -c < "$T/same-size.deb" | tr -d ' ')|$(wc -c < "$T/rustdesk.deb" | tr -d ' ')|$(cmp -s "$T/same-size.deb" "$T/rustdesk.deb" && echo yes || echo no)"

# the copy under test: the pinned size and fingerprint are swapped for the made-up package's
GOOD=$T/add-good
sed -e "s/^PINNED_SIZE=.*/PINNED_SIZE=$SIZE/" -e "s/^PINNED_SHA256=.*/PINNED_SHA256=$SUM/" "$ADD" > "$GOOD"
check swap-changed-two-lines "1|1" "$(grep -c "^PINNED_SIZE=$SIZE\$" "$GOOD")|$(grep -c "^PINNED_SHA256=$SUM\$" "$GOOD")"

# ---- stand-ins ------------------------------------------------------------------

mkdir -p "$T/base" "$T/bin" "$T/stand" "$T/tmp" "$T/home"
for c in awk cat chmod cmp cp cut date df dirname env find grep head id install ln mkdir mktemp mv rm sed sha256sum sort stat tail tr wc; do
  # the plain system tool, not a wrapper that happens to come first in PATH
  if [ -x "/usr/bin/$c" ]; then p=/usr/bin/$c; elif [ -x "/bin/$c" ]; then p=/bin/$c; else p=$(command -v "$c"); fi
  ln -sf "$p" "$T/base/$c"
done

cat > "$T/bin/apt-get" <<'EOF'
#!/bin/sh
echo "apt-get $*" >> "$FAKE_LOG"
case $1 in
  update)
    if [ "${FAKE_FAIL_UPDATE:-0}" = 1 ]; then echo "E: Failed to fetch (made up)" >&2; exit 100; fi
    if [ "${FAKE_FAIL_UPDATE:-0}" = once ] && [ ! -e "$FAKE_STATE/once-update" ]; then
      : > "$FAKE_STATE/once-update"; echo "E: Connection reset by peer (made up)" >&2; exit 100
    fi
    exit 0 ;;
  install)
    deb=
    for a in "$@"; do case $a in *.deb) deb=$a ;; esac; done
    if [ -n "$deb" ]; then
      # what apt may read: the file must exist and be readable for everybody
      [ -r "$deb" ] || { echo "E: cannot read $deb (made up)" >&2; exit 100; }
      printf '%s\n' "$(stat -c %a "$(dirname "$deb")" 2>/dev/null)" > "$FAKE_STATE/work-folder-mode"
      if [ "${FAKE_FAIL_INSTALL:-0}" = 1 ]; then
        [ "${FAKE_HALF:-0}" = 1 ] && printf 'half-configured' > "$FAKE_STATE/status-rustdesk"
        echo "E: Sub-process /usr/bin/dpkg returned an error code (made up)" >&2
        exit 100
      fi
      if [ "${FAKE_FAIL_INSTALL:-0}" = once ] && [ ! -e "$FAKE_STATE/once-install" ]; then
        : > "$FAKE_STATE/once-install"; echo "E: Failed to fetch a library: Connection reset by peer (made up)" >&2; exit 100
      fi
      printf '%s' "${FAKE_INSTALL_VERSION:-1.5.5}" > "$FAKE_STATE/version-rustdesk"
      printf 'installed' > "$FAKE_STATE/status-rustdesk"
      if [ "${FAKE_NO_PROGRAM:-0}" != 1 ]; then
        mkdir -p "$PERSONAL_OS_ROOT/usr/bin"
        : > "$PERSONAL_OS_ROOT/usr/bin/rustdesk"; chmod 755 "$PERSONAL_OS_ROOT/usr/bin/rustdesk"
        ln -sf "$FAKE_STAND/rustdesk" "$FAKE_HELPERS/rustdesk"
      fi
      # the package's own after-install step starts its service
      if [ "${FAKE_POSTINST_SERVICE:-0}" = 1 ]; then : > "$FAKE_STATE/enabled-rustdesk.service"; : > "$FAKE_STATE/active-rustdesk.service"; fi
      exit 0
    fi
    if [ "${FAKE_FAIL_HELPERS:-0}" = 1 ]; then echo "E: Unable to locate package (made up)" >&2; exit 100; fi
    if [ "${FAKE_FAIL_HELPERS:-0}" = once ] && [ ! -e "$FAKE_STATE/once-helpers" ]; then
      : > "$FAKE_STATE/once-helpers"; echo "E: Connection reset by peer (made up)" >&2; exit 100
    fi
    for p in "$@"; do
      case $p in
        wget) ln -sf "$FAKE_STAND/wget" "$FAKE_HELPERS/wget" ;;
      esac
    done
    exit 0 ;;
  purge)
    if [ "${FAKE_FAIL_PURGE:-0}" = 1 ]; then echo "E: purge failed (made up)" >&2; exit 100; fi
    rm -f "$FAKE_STATE/status-rustdesk" "$FAKE_STATE/version-rustdesk" "$FAKE_HELPERS/rustdesk" "$PERSONAL_OS_ROOT/usr/bin/rustdesk"
    exit 0 ;;
esac
exit 0
EOF

cat > "$T/bin/dpkg" <<'EOF'
#!/bin/sh
case $1 in
  --print-architecture) echo "${FAKE_ARCH:-amd64}"; exit 0 ;;
  --verify)
    [ -n "${FAKE_VERIFY:-}" ] && printf '%s\n' "$FAKE_VERIFY"
    exit 0 ;;
  --compare-versions)
    # --compare-versions A ge|gt|lt B (only what the program asks for)
    a=$2; op=$3; b=$4
    top=$(printf '%s\n%s\n' "$a" "$b" | sort -V | tail -n 1)
    case $op in
      ge) [ "$a" = "$b" ] || [ "$top" = "$a" ] ;;
      gt) [ "$a" != "$b" ] && [ "$top" = "$a" ] ;;
      lt) [ "$a" != "$b" ] && [ "$top" = "$b" ] ;;
      *)  exit 2 ;;
    esac
    exit $? ;;
esac
exit 1
EOF

cat > "$T/bin/dpkg-deb" <<'EOF'
#!/bin/sh
# dpkg-deb -f FILE FIELD
case $3 in
  Package)      echo "${FAKE_DEB_PKG:-rustdesk}" ;;
  Version)      echo "${FAKE_DEB_VER:-1.5.5}" ;;
  Architecture) echo "${FAKE_DEB_ARCH:-amd64}" ;;
esac
exit 0
EOF

cat > "$T/bin/dpkg-query" <<'EOF'
#!/bin/sh
# dpkg-query -W -f=FORMAT PACKAGE
[ -e "$FAKE_STATE/status-rustdesk" ] || exit 1
case $* in
  *Version*) cat "$FAKE_STATE/version-rustdesk" ;;
  *)         cat "$FAKE_STATE/status-rustdesk" ;;
esac
EOF

cat > "$T/bin/systemctl" <<'EOF'
#!/bin/sh
echo "systemctl $*" >> "$FAKE_SVCLOG"
case $1 in
  is-active)
    for a in "$@"; do u=$a; done
    [ -e "$FAKE_STATE/active-$u" ] && { echo active; exit 0; }
    echo inactive; exit 3 ;;
  is-enabled)
    [ -e "$FAKE_STATE/enabled-$2" ] && { echo enabled; exit 0; }
    echo disabled; exit 1 ;;
  enable)  for a in "$@"; do case $a in *.service) : > "$FAKE_STATE/enabled-$a" ;; esac; done ;;
  start)   : > "$FAKE_STATE/active-$2" ;;
  disable) for a in "$@"; do case $a in *.service) rm -f "$FAKE_STATE/enabled-$a" "$FAKE_STATE/active-$a" ;; esac; done ;;
esac
exit 0
EOF

cat > "$T/bin/pkill" <<'EOF'
#!/bin/sh
echo "pkill $*" >> "$FAKE_SVCLOG"
exit 0
EOF

cat > "$T/bin/sleep" <<'EOF'
#!/bin/sh
echo "sleep $*" >> "$FAKE_LOG"
exit 0
EOF

cat > "$T/stand/rustdesk" <<'EOF'
#!/bin/sh
exit 0
EOF

cat > "$T/stand/wget" <<'EOF'
#!/bin/sh
echo "wget $*" >> "$FAKE_NETLOG"
[ "${FAKE_NET_FAIL:-0}" = 1 ] && exit 4
if [ "${FAKE_NET_FAIL:-0}" = once ] && [ ! -e "$FAKE_STATE/once-net" ]; then : > "$FAKE_STATE/once-net"; exit 4; fi
for a in "$@"; do
  case $a in --output-document=*) out=${a#--output-document=} ;; esac
done
cp "$FAKE_PKGFILE" "$out"
EOF

cat > "$T/stand/curl" <<'EOF'
#!/bin/sh
echo "curl $*" >> "$FAKE_NETLOG"
[ "${FAKE_NET_FAIL:-0}" = 1 ] && exit 22
if [ "${FAKE_NET_FAIL:-0}" = once ] && [ ! -e "$FAKE_STATE/once-net" ]; then : > "$FAKE_STATE/once-net"; exit 22; fi
out=
prev=
for a in "$@"; do
  [ "$prev" = --output ] && out=$a
  prev=$a
done
cp "$FAKE_PKGFILE" "$out"
EOF
chmod 0755 "$T"/bin/* "$T"/stand/*

R="$T/my root"                      # a space in the name, on purpose
FAKE_LOG=$T/apt.log
FAKE_NETLOG=$T/net.log
FAKE_SVCLOG=$T/svc.log
FAKE_STATE=$T/state
FAKE_HELPERS=$T/h
FAKE_STAND=$T/stand
export FAKE_LOG FAKE_NETLOG FAKE_SVCLOG FAKE_STATE FAKE_HELPERS FAKE_STAND

# reset: a fresh made-up computer where everything the program needs is present
reset() {
  rm -rf "$R" "$FAKE_STATE" "$FAKE_HELPERS" "$T/tmp"
  mkdir -p "$R/etc/ssl/certs" "$FAKE_STATE" "$FAKE_HELPERS" "$T/tmp"
  echo "the list of trusted certificates (made up)" > "$R/etc/ssl/certs/ca-certificates.crt"
  printf 'PRETTY_NAME="Personal OS"\nVERSION_CODENAME=trixie\n' > "$R/etc/os-release"
  printf 'BOOT_IMAGE=/vmlinuz root=/dev/sda2 quiet splash\n' > "$T/cmdline"
  ln -sf "$FAKE_STAND/wget" "$FAKE_HELPERS/wget"
  : > "$FAKE_LOG"
  : > "$FAKE_NETLOG"
  : > "$FAKE_SVCLOG"
  unset FAKE_FAIL_UPDATE FAKE_FAIL_INSTALL FAKE_FAIL_HELPERS FAKE_FAIL_PURGE FAKE_NET_FAIL FAKE_ARCH FAKE_HALF \
        FAKE_DEB_PKG FAKE_DEB_VER FAKE_DEB_ARCH FAKE_INSTALL_VERSION FAKE_NO_PROGRAM FAKE_POSTINST_SERVICE FAKE_VERIFY \
        PERSONAL_OS_RUSTDESK_MIN_KB
  FAKE_PKGFILE=$T/rustdesk.deb
  export FAKE_PKGFILE
  SUT=$GOOD
  UIDX=0
}

# add ARGS...: the program under test, on the made-up computer
add() {
  PATH="$FAKE_HELPERS:$T/bin:$T/base" HOME="$T/home" TMPDIR="$T/tmp" \
    PERSONAL_OS_ROOT="$R" PERSONAL_OS_TEST_UID="$UIDX" PERSONAL_OS_CMDLINE="$T/cmdline" "$SH" "$SUT" "$@"
}

# a made-up computer on which RustDesk was installed before
installed_before() {
  printf 'installed' > "$FAKE_STATE/status-rustdesk"
  printf '1.5.5' > "$FAKE_STATE/version-rustdesk"
  mkdir -p "$R/usr/bin"
  : > "$R/usr/bin/rustdesk"; chmod 755 "$R/usr/bin/rustdesk"
  ln -sf "$FAKE_STAND/rustdesk" "$FAKE_HELPERS/rustdesk"
  : > "$FAKE_STATE/enabled-rustdesk.service"
  : > "$FAKE_STATE/active-rustdesk.service"
}

# files besides the one every made-up computer starts with (/etc/os-release)
nfiles() { find "$R" -type f ! -name os-release ! -name ca-certificates.crt 2>/dev/null | wc -l | tr -d ' '; }
applog() { tr '\n' '|' < "$FAKE_LOG"; }
netlog() { tr '\n' '|' < "$FAKE_NETLOG"; }
svclog() { tr '\n' '|' < "$FAKE_SVCLOG"; }
has_log() { grep -q -- "$1" "$FAKE_LOG" && echo yes || echo no; }
steps() { printf '%s\n' "$1" | sed -n 's/^STEP: //p' | tr '\n' '|'; }
work_left() { find "$T/tmp" -mindepth 1 -maxdepth 1 2>/dev/null | wc -l | tr -d ' '; }

REAL_URL=https://github.com/rustdesk/rustdesk/releases/download/1.5.5/rustdesk-1.5.5-x86_64.deb
REAL_SUM=351ad84e10042e061170287ef5332c9fd8d2c8a41596441ea1fefbc452f4f26f

# ---- 1. what is written into the program ------------------------------------------

check pin-version 1 "$(grep -c '^PINNED_VERSION=1\.5\.5$' "$ADD")"
check pin-file 1 "$(grep -c '^PINNED_FILE=rustdesk-1\.5\.5-x86_64\.deb$' "$ADD")"
check pin-url-is-the-makers-release-page 1 "$(grep -c "^PINNED_URL=$REAL_URL\$" "$ADD")"
check pin-size-is-the-measured-one 1 "$(grep -c '^PINNED_SIZE=25697372$' "$ADD")"
check pin-fingerprint-is-the-measured-one 1 "$(grep -c "^PINNED_SHA256=$REAL_SUM\$" "$ADD")"
check pin-url-names-the-pinned-file 1 "$(grep -c '^PINNED_URL=.*/1\.5\.5/rustdesk-1\.5\.5-x86_64\.deb$' "$ADD")"
check pin-fingerprint-is-64-hex-digits 1 "$(grep -c '^PINNED_SHA256=[0-9a-f]\{64\}$' "$ADD")"
# the only address the program can fetch from is the pinned one
check only-one-address "https://github.com/rustdesk/rustdesk/releases/download/1.5.5/rustdesk-1.5.5-x86_64.deb" \
  "$(grep -v '^ *#' "$ADD" | grep -o 'https\?://[A-Za-z0-9./_-]*' | sort -u | tr '\n' ' ' | sed 's/ $//')"
check the-pin-cannot-come-from-outside 0 "$(grep -c -E '^PINNED_[A-Z0-9]*=\$\{' "$ADD")"
# a value from the environment does not change what is pinned
reset
out=$(PINNED_SHA256=0000000000000000000000000000000000000000000000000000000000000000 PINNED_URL=https://example.invalid/x.deb \
  add --yes </dev/null 2>&1); rc=$?
check pin-ignores-the-environment "0|yes|no" "$rc|$(has_log 'install -y --no-install-recommends')|$(grep -c 'example.invalid' "$FAKE_NETLOG" | sed 's/^0$/no/;s/^[1-9].*/yes/')"

# an address from the environment, under any of the obvious names, is not used
reset
out=$(RUSTDESK_URL=https://example.invalid/a.deb URL=https://example.invalid/b.deb DOWNLOAD_URL=https://example.invalid/c.deb \
  PERSONAL_OS_RUSTDESK_URL=https://example.invalid/d.deb RUSTDESK_DEB=https://example.invalid/e.deb add --yes </dev/null 2>&1); rc=$?
check other-addresses-from-the-environment-are-not-used "0|1|0" "$rc|$(grep -c "$REAL_URL" "$FAKE_NETLOG")|$(grep -c 'example.invalid' "$FAKE_NETLOG")"

# ---- 2. help, usage ------------------------------------------------------------------

reset
out=$(add --help 2>&1); rc=$?
check help-exit 0 "$rc"
check_has help-usage "$out" 'Usage: sudo personal-os-add-rustdesk'
check_has help-lists-the-modes "$out" '--plan.*--check|--stop|--remove'
reset
out=$(add --nonsense 2>&1); rc=$?
check unknown-option-exit 2 "$rc"
check_has unknown-option-says "$out" 'unknown option: --nonsense'
reset
out=$(add --plan --remove 2>&1); rc=$?
check two-modes-exit 2 "$rc"
check_has two-modes-says "$out" 'use only one of'
check two-modes-change-nothing 0 "$(nfiles)"

# ---- 3. the plan (no administrator needed, nothing changes) ---------------------------

reset; UIDX=1000
out=$(add --plan 2>&1); rc=$?
check plan-exit 0 "$rc"
check_has plan-names-the-file "$out" 'rustdesk-1\.5\.5-x86_64\.deb'
check_has plan-names-the-address "$out" 'https://github\.com/'
check_has plan-names-the-size "$out" "exactly $SIZE bytes"
check_has plan-shows-the-fingerprint-in-two-lines "$out" "^ +[0-9a-f]{32}$"
check_has plan-says-the-service "$out" 'background service'
check_has plan-says-the-servers "$out" "makers' public servers"
check_has plan-says-no-self-update "$out" 'update itself|does not update'
check_has plan-says-how-to-undo "$out" 'sudo personal-os-add-rustdesk --remove'
check_has plan-says-how-to-stop "$out" 'sudo personal-os-add-rustdesk --stop'
check plan-changes-nothing "0||" "$(nfiles)|$(applog)|$(netlog)"
reset; UIDX=1000
rm -f "$FAKE_HELPERS/wget"
out=$(add --plan 2>&1); rc=$?
check plan-without-a-fetcher-still-works "0|1" "$rc|$(printf '%s\n' "$out" | grep -c 'will change this computer as follows')"
check plan-without-a-fetcher-changes-nothing "0||" "$(nfiles)|$(applog)|$(netlog)"

# ---- 4. things that stop it before anything is changed -----------------------------------

reset; UIDX=1000
out=$(add --yes </dev/null 2>&1); rc=$?
check not-root-exit 6 "$rc"
check_has not-root-says "$out" 'run it with sudo: sudo personal-os-add-rustdesk'
check not-root-changes-nothing "0|" "$(nfiles)|$(netlog)"
for mode in --stop --remove; do
  reset; UIDX=1000
  out=$(add $mode --yes </dev/null 2>&1); rc=$?
  check "not-root-$mode-exit" 6 "$rc"
done
reset; FAKE_ARCH=arm64; export FAKE_ARCH
out=$(add --yes </dev/null 2>&1); rc=$?
check other-processor-exit 3 "$rc"
check_has other-processor-says "$out" "64-bit PCs \(amd64\) only; this computer reports 'arm64'"
check other-processor-changes-nothing "0|" "$(nfiles)|$(netlog)"
reset
printf 'VERSION_CODENAME=forky\n' > "$R/etc/os-release"
out=$(add --yes </dev/null 2>&1); rc=$?
check other-release-exit 3 "$rc"
check_has other-release-says "$out" "tried on the release called 'trixie'.*'forky'"
check other-release-changes-nothing "0|" "$(nfiles)|$(netlog)"
reset
rm -f "$R/etc/os-release"
out=$(add --yes </dev/null 2>&1); rc=$?
check no-release-file-exit 3 "$rc"
check_has no-release-file-says "$out" "this system says 'unknown'"
# no package system: a program the package system needs is missing
for need in apt-get dpkg-deb dpkg-query; do
  reset
  mv "$T/bin/$need" "$T/bin/$need.off"
  out=$(add --yes </dev/null 2>&1); rc=$?
  mv "$T/bin/$need.off" "$T/bin/$need"
  check "missing-$need-exit" 3 "$rc"
  check_has "missing-$need-says" "$out" "$need is not available"
done
reset; PERSONAL_OS_RUSTDESK_MIN_KB=999999999; export PERSONAL_OS_RUSTDESK_MIN_KB
out=$(add --yes </dev/null 2>&1); rc=$?
check no-space-exit 5 "$rc"
check_has no-space-says "$out" 'not enough free space.*nothing was changed'
check no-space-changes-nothing "0|" "$(nfiles)|$(netlog)"
unset PERSONAL_OS_RUSTDESK_MIN_KB

# ---- 5. the question ------------------------------------------------------------------------

reset
out=$(printf 'n\n' | add 2>&1); rc=$?
check no-answer-exit 7 "$rc"
check_has no-answer-says "$out" 'stopped; nothing was changed'
check no-answer-changes-nothing "0||" "$(nfiles)|$(applog)|$(netlog)"
reset
out=$(add </dev/null 2>&1); rc=$?
check closed-input-is-a-no 7 "$rc"
for ans in y Y yes YES Yes; do
  reset
  out=$(printf '%s\n' "$ans" | add 2>&1); rc=$?
  check "answer-$ans-goes-ahead" "0|yes" "$rc|$(has_log 'install -y --no-install-recommends')"
done
reset
out=$(printf 'maybe\n' | add 2>&1); rc=$?
check other-answer-is-a-no 7 "$rc"
reset
out=$(add 2>&1 </dev/null)
check_has the-question-is-asked "$out" 'Go ahead\? \[y/N\]'
reset
out=$(add --yes </dev/null 2>&1)
check_lacks yes-asks-nothing "$out" 'Go ahead'

# ---- 6. the install ------------------------------------------------------------------------------

reset
out=$(add --yes </dev/null 2>&1); rc=$?
check install-exit 0 "$rc"
check install-steps "Reading the package lists|Fetching RustDesk (about 26 MB)|Checking the file|Installing RustDesk|Switching RustDesk's background service on|done|" "$(steps "$out")"
check install-shows-the-plan-first 1 "$(printf '%s\n' "$out" | grep -c 'will change this computer as follows')"
check install-the-plan-comes-before-the-first-step "yes" "$(printf '%s\n' "$out" | awk '/will change this computer/ { p = NR } /^STEP:/ { if (!s) s = NR } END { print (p && s && p < s) ? "yes" : "no" }')"
check install-apt-order "apt-get update|apt-get install -y --no-install-recommends $T/tmp/personal-os-rustdesk.XXXXXX/rustdesk-1.5.5-x86_64.deb|apt-get clean|" \
  "$(applog | sed 's|personal-os-rustdesk\.[A-Za-z0-9]*|personal-os-rustdesk.XXXXXX|')"
check install-fetched-once-from-the-pinned-address "yes|1" "$(grep -q "$REAL_URL" "$FAKE_NETLOG" && echo yes || echo no)|$(wc -l < "$FAKE_NETLOG" | tr -d ' ')"
check install-wget-gets-the-pinned-address-into-the-work-folder 1 "$(grep -c -- "--output-document=$T/tmp/personal-os-rustdesk\.[A-Za-z0-9]*/rustdesk-1\.5\.5-x86_64\.deb $REAL_URL\$" "$FAKE_NETLOG")"
check install-puts-the-program-there "yes|1.5.5" "$([ -x "$R/usr/bin/rustdesk" ] && echo yes || echo no)|$(cat "$FAKE_STATE/version-rustdesk")"
check install-the-service-is-switched-on "yes|yes" "$([ -e "$FAKE_STATE/enabled-rustdesk.service" ] && echo yes || echo no)|$([ -e "$FAKE_STATE/active-rustdesk.service" ] && echo yes || echo no)"
check install-the-work-folder-is-readable-for-apt 755 "$(cat "$FAKE_STATE/work-folder-mode")"
check install-leaves-no-work-folder-behind 0 "$(work_left)"
check_has install-says-done "$out" 'Done\. RustDesk 1\.5\.5 is installed'
check_has install-says-how-to-open "$out" 'Start menu'
check install-takes-no-recommended-packages 0 "$(grep -c -- '--install-recommends' "$FAKE_LOG")"
check install-never-asks-apt-for-other-packages 0 "$(grep -c 'apt-get install' "$FAKE_LOG" | sed 's/^1$/0/')"
# the package's own after-install step already started the service: no second start
reset; FAKE_POSTINST_SERVICE=1; export FAKE_POSTINST_SERVICE
out=$(add --yes </dev/null 2>&1); rc=$?
check install-service-started-by-the-package "0|0" "$rc|$(grep -c 'systemctl start' "$FAKE_SVCLOG")"
# without wget the helper installs it first (curl is not there either)
reset
rm -f "$FAKE_HELPERS/wget"
out=$(add --yes </dev/null 2>&1); rc=$?
check install-without-a-fetcher-installs-wget "0|yes" "$rc|$(has_log 'install -y --no-install-recommends wget')"
check install-without-a-fetcher-steps "Reading the package lists|Installing what is needed to fetch the file|Fetching RustDesk (about 26 MB)|Checking the file|Installing RustDesk|Switching RustDesk's background service on|done|" "$(steps "$out")"
# the list of trusted certificates is missing: it is put in first (with wget, when that is missing too)
reset; rm -f "$R/etc/ssl/certs/ca-certificates.crt"
out=$(add --yes </dev/null 2>&1); rc=$?
check install-without-certificates-installs-them "0|yes|no" "$rc|$(has_log 'install -y --no-install-recommends ca-certificates')|$(has_log 'recommends wget')"
check_has install-without-certificates-says-so "$out" 'Installing what is needed to fetch the file'
check_has install-without-certificates-plan-says-so "$out" 'missing here: ca-certificates'
reset; rm -f "$R/etc/ssl/certs/ca-certificates.crt" "$FAKE_HELPERS/wget"
out=$(add --yes </dev/null 2>&1); rc=$?
check install-without-anything-installs-both "0|yes" "$rc|$(has_log 'install -y --no-install-recommends wget ca-certificates')"
reset; UIDX=1000; rm -f "$R/etc/ssl/certs/ca-certificates.crt"
out=$(add --plan 2>&1)
check_has plan-says-what-is-missing "$out" 'missing here: ca-certificates'
reset; UIDX=1000
out=$(add --plan 2>&1)
check_lacks plan-says-nothing-is-missing "$out" 'missing here'
# with curl and no wget, curl is used, over HTTPS only
reset
rm -f "$FAKE_HELPERS/wget"; ln -sf "$FAKE_STAND/curl" "$FAKE_HELPERS/curl"
out=$(add --yes </dev/null 2>&1); rc=$?
check install-with-curl "0|1|1|1" "$rc|$(grep -c -- "--proto =https" "$FAKE_NETLOG")|$(grep -c -- '--proto-redir =https' "$FAKE_NETLOG")|$(grep -c -- '--tlsv1.2' "$FAKE_NETLOG")"
check install-with-curl-needs-no-wget 0 "$(has_log 'install -y --no-install-recommends wget' | sed 's/^no$/0/;s/^yes$/1/')"

# ---- 7. what goes wrong while installing -------------------------------------------------------------------

reset; FAKE_FAIL_UPDATE=1; export FAKE_FAIL_UPDATE
out=$(add --yes </dev/null 2>&1); rc=$?
check update-fails-exit 5 "$rc"
check_has update-fails-says "$out" 'could not read the system.s package lists.*nothing was changed'
check update-fails-changes-nothing "0|" "$(nfiles)|$(netlog)"
reset; FAKE_FAIL_HELPERS=1; export FAKE_FAIL_HELPERS
rm -f "$FAKE_HELPERS/wget"
out=$(add --yes </dev/null 2>&1); rc=$?
check fetcher-install-fails-exit 5 "$rc"
check_has fetcher-install-fails-says "$out" 'could not install wget'
check fetcher-install-fails-fetches-nothing "" "$(netlog)"
reset; FAKE_NET_FAIL=1; export FAKE_NET_FAIL
out=$(add --yes </dev/null 2>&1); rc=$?
check download-fails-exit 5 "$rc"
check_has download-fails-says "$out" 'could not download https://github\.com/.*nothing was changed'
check download-fails-installs-nothing "no|0" "$(has_log 'install -y --no-install-recommends /')|$(nfiles)"
check download-fails-leaves-no-work-folder 0 "$(work_left)"
# each step that reaches out is tried twice before the program gives up, with a pause in between; nothing waits when all is well
count_log() { grep -c -- "$1" "$FAKE_LOG"; }
reset; FAKE_FAIL_UPDATE=1; export FAKE_FAIL_UPDATE
out=$(add --yes </dev/null 2>&1); rc=$?
check update-fails-was-tried-twice "5|2|1" "$rc|$(count_log '^apt-get update$')|$(count_log '^sleep 15$')"
check_has update-fails-says-it-tried-again "$out" '^STEP: That did not finish; trying once more in a moment$'
reset; FAKE_NET_FAIL=1; export FAKE_NET_FAIL
out=$(add --yes </dev/null 2>&1); rc=$?
check download-fails-was-tried-twice "5|2|1" "$rc|$(grep -c "$REAL_URL" "$FAKE_NETLOG")|$(count_log '^sleep 15$')"
reset; FAKE_FAIL_INSTALL=1; export FAKE_FAIL_INSTALL
out=$(add --yes </dev/null 2>&1); rc=$?
check install-fails-was-tried-twice "5|2|1" "$rc|$(count_log '^apt-get install -y --no-install-recommends /')|$(count_log '^sleep 15$')"
reset; FAKE_FAIL_HELPERS=1; export FAKE_FAIL_HELPERS
rm -f "$FAKE_HELPERS/wget"
out=$(add --yes </dev/null 2>&1); rc=$?
check fetcher-install-fails-was-tried-twice "5|2|1" "$rc|$(count_log '^apt-get install -y --no-install-recommends wget$')|$(count_log '^sleep 15$')"
# a step that breaks off once (a connection that was reset) is tried again, and RustDesk is set up
reset; FAKE_FAIL_UPDATE=once; export FAKE_FAIL_UPDATE
out=$(add --yes </dev/null 2>&1); rc=$?
check update-breaks-off-once "0|installed|1.5.5" "$rc|$(cat "$FAKE_STATE/status-rustdesk" 2>/dev/null)|$(cat "$FAKE_STATE/version-rustdesk" 2>/dev/null)"
check update-breaks-off-once-is-tried-again "2|1" "$(count_log '^apt-get update$')|$(count_log '^sleep 15$')"
check_has update-breaks-off-once-says-so "$out" '^STEP: That did not finish; trying once more in a moment$'
check_has update-breaks-off-once-ends-well "$out" '^STEP: done$'
reset; FAKE_NET_FAIL=once; export FAKE_NET_FAIL
out=$(add --yes </dev/null 2>&1); rc=$?
check download-breaks-off-once "0|installed|1.5.5" "$rc|$(cat "$FAKE_STATE/status-rustdesk" 2>/dev/null)|$(cat "$FAKE_STATE/version-rustdesk" 2>/dev/null)"
check download-breaks-off-once-is-tried-again "2|1" "$(grep -c "$REAL_URL" "$FAKE_NETLOG")|$(count_log '^sleep 15$')"
check download-breaks-off-once-leaves-no-work-folder 0 "$(work_left)"
reset; FAKE_FAIL_INSTALL=once; export FAKE_FAIL_INSTALL
out=$(add --yes </dev/null 2>&1); rc=$?
check install-breaks-off-once "0|installed|1.5.5" "$rc|$(cat "$FAKE_STATE/status-rustdesk" 2>/dev/null)|$(cat "$FAKE_STATE/version-rustdesk" 2>/dev/null)"
check install-breaks-off-once-is-tried-again "2|1|no" "$(count_log '^apt-get install -y --no-install-recommends /')|$(count_log '^sleep 15$')|$(has_log 'apt-get purge')"
check install-breaks-off-once-fetches-the-file-once 1 "$(grep -c "$REAL_URL" "$FAKE_NETLOG")"
reset; FAKE_FAIL_HELPERS=once; export FAKE_FAIL_HELPERS
rm -f "$FAKE_HELPERS/wget"
out=$(add --yes </dev/null 2>&1); rc=$?
check fetcher-install-breaks-off-once "0|installed" "$rc|$(cat "$FAKE_STATE/status-rustdesk" 2>/dev/null)"
check fetcher-install-breaks-off-once-is-tried-again "2|1" "$(count_log '^apt-get install -y --no-install-recommends wget$')|$(count_log '^sleep 15$')"
# a file that is not the expected one is not fetched a second time: the check of the file is no step that "breaks off"
reset; FAKE_PKGFILE=$T/same-size.deb; export FAKE_PKGFILE
out=$(add --yes </dev/null 2>&1); rc=$?
check wrong-fingerprint-is-not-fetched-again "4|1|0" "$rc|$(grep -c "$REAL_URL" "$FAKE_NETLOG")|$(count_log '^sleep')"
reset
out=$(add --yes </dev/null 2>&1); rc=$?
check all-well-no-pause "0|0|0" "$rc|$(count_log '^sleep')|$(printf '%s\n' "$out" | grep -c 'trying once more')"
check all-well-each-step-once "1|1|1" "$(count_log '^apt-get update$')|$(count_log '^apt-get install -y --no-install-recommends /')|$(grep -c "$REAL_URL" "$FAKE_NETLOG")"
# the wrong size
for pair in short:short empty:empty; do
  what=${pair%%:*}
  reset; FAKE_PKGFILE=$T/$what.deb; export FAKE_PKGFILE
  out=$(add --yes </dev/null 2>&1); rc=$?
  check "wrong-size-$what-exit" 4 "$rc"
  check_has "wrong-size-$what-says" "$out" "not the $SIZE bytes this program expects, so it was NOT installed; nothing was changed"
  check "wrong-size-$what-installs-nothing" "no|0|0" "$(has_log 'apt-get install -y --no-install-recommends /')|$(nfiles)|$(work_left)"
done
# the right size, another fingerprint
reset; FAKE_PKGFILE=$T/same-size.deb; export FAKE_PKGFILE
out=$(add --yes </dev/null 2>&1); rc=$?
check wrong-fingerprint-exit 4 "$rc"
check_has wrong-fingerprint-says "$out" 'does not have the SHA-256 fingerprint this program expects.*NOT installed; nothing was changed'
check_has wrong-fingerprint-says-not-to-work-around "$out" 'Do not work around this'
check wrong-fingerprint-installs-nothing "no|0|0" "$(has_log 'apt-get install -y --no-install-recommends /')|$(nfiles)|$(work_left)"
check wrong-fingerprint-never-reads-the-package "" "$(grep -c 'dpkg-deb' "$FAKE_LOG" | sed 's/^0$//')"
# a file with the right fingerprint that is not the package that was expected
for what in FAKE_DEB_PKG=other FAKE_DEB_VER=1.5.6 FAKE_DEB_ARCH=arm64; do
  reset; env_name=${what%%=*}; env_val=${what#*=}
  eval "$env_name=$env_val; export $env_name"
  out=$(add --yes </dev/null 2>&1); rc=$?
  check "wrong-package-$what-exit" 4 "$rc"
  check_has "wrong-package-$what-says" "$out" "not 'rustdesk 1\.5\.5 \(amd64\)'; nothing was changed"
  check "wrong-package-$what-installs-nothing" "no|0" "$(has_log 'apt-get install -y --no-install-recommends /')|$(nfiles)"
  unset FAKE_DEB_PKG FAKE_DEB_VER FAKE_DEB_ARCH
done
# apt cannot install it
reset; FAKE_FAIL_INSTALL=1; export FAKE_FAIL_INSTALL
out=$(add --yes </dev/null 2>&1); rc=$?
check install-fails-exit 5 "$rc"
check_has install-fails-says "$out" 'install of RustDesk failed, so it was taken away again'
check install-fails-purges-nothing-that-is-not-there "no" "$(has_log 'apt-get purge')"
check install-fails-leaves-nothing "0|0" "$(nfiles)|$(work_left)"
reset; FAKE_FAIL_INSTALL=1; FAKE_HALF=1; export FAKE_FAIL_INSTALL FAKE_HALF
out=$(add --yes </dev/null 2>&1); rc=$?
check install-half-done-exit 5 "$rc"
check install-half-done-is-taken-away "yes|0" "$(has_log 'apt-get purge -y rustdesk')|$(find "$FAKE_STATE" -name status-rustdesk | wc -l | tr -d ' ')"
# an install that ends well but with another version, or without the program
reset; FAKE_INSTALL_VERSION=9.9.9; export FAKE_INSTALL_VERSION
out=$(add --yes </dev/null 2>&1); rc=$?
check other-version-installed-exit 5 "$rc"
check_has other-version-installed-says "$out" 'did not end up installed in the version that was expected, so it was taken away again'
check other-version-installed-is-taken-away "yes|no" "$(has_log 'apt-get purge -y rustdesk')|$([ -e "$FAKE_STATE/status-rustdesk" ] && echo yes || echo no)"

# ---- 8. it was installed before ----------------------------------------------------------------------------

reset; installed_before; rm -f "$FAKE_STATE/enabled-rustdesk.service" "$FAKE_STATE/active-rustdesk.service"
out=$(add --yes </dev/null 2>&1); rc=$?
check again-exit 0 "$rc"
check again-switches-the-service-on "yes|yes" "$([ -e "$FAKE_STATE/enabled-rustdesk.service" ] && echo yes || echo no)|$([ -e "$FAKE_STATE/active-rustdesk.service" ] && echo yes || echo no)"
check again-downloads-nothing "|" "$(netlog)|$(applog)"
check again-says "yes" "$(printf '%s' "$out" | grep -q 'RustDesk is ready' && echo yes || echo no)"
check again-no-question "no" "$(printf '%s' "$out" | grep -q 'Go ahead' && echo yes || echo no)"

# ---- 9. stop ---------------------------------------------------------------------------------------------------------

reset; installed_before
out=$(add --stop </dev/null 2>&1); rc=$?
check stop-exit 0 "$rc"
check stop-switches-the-service-off-and-stops-it "yes" "$(grep -q 'systemctl disable --now rustdesk.service' "$FAKE_SVCLOG" && echo yes || echo no)"
check stop-ends-the-program "yes" "$(grep -q 'pkill -x rustdesk' "$FAKE_SVCLOG" && echo yes || echo no)"
check stop-the-service-is-off "no|no" "$([ -e "$FAKE_STATE/enabled-rustdesk.service" ] && echo yes || echo no)|$([ -e "$FAKE_STATE/active-rustdesk.service" ] && echo yes || echo no)"
check stop-keeps-the-package "installed" "$(cat "$FAKE_STATE/status-rustdesk")"
check stop-removes-nothing "no" "$(has_log 'purge')"
check_has stop-says "$out" 'stopped, and the service does not start again'
reset
out=$(add --stop </dev/null 2>&1); rc=$?
check stop-when-not-installed-exit 0 "$rc"

# ---- 10. remove ------------------------------------------------------------------------------------------------------

reset
out=$(add --remove --yes </dev/null 2>&1); rc=$?
check remove-nothing-exit 0 "$rc"
check_has remove-nothing-says "$out" 'Nothing to remove'
check remove-nothing-changes-nothing "no" "$(has_log 'purge')"
reset; installed_before
out=$(add --remove </dev/null 2>&1); rc=$?
check remove-asks-exit 7 "$rc"
check remove-asks-changes-nothing "installed|no" "$(cat "$FAKE_STATE/status-rustdesk")|$(has_log 'purge')"
reset; installed_before
out=$(printf 'y\n' | add --remove 2>&1); rc=$?
check remove-exit 0 "$rc"
check remove-steps "Stopping RustDesk|Removing RustDesk|done|" "$(steps "$out")"
check remove-purges-rustdesk-only "yes|1" "$(has_log 'apt-get purge -y rustdesk')|$(grep -c 'apt-get purge' "$FAKE_LOG")"
check remove-takes-the-program-away "no|no" "$([ -e "$FAKE_STATE/status-rustdesk" ] && echo yes || echo no)|$([ -e "$R/usr/bin/rustdesk" ] && echo yes || echo no)"
check remove-stops-the-service-first "yes" "$(grep -q 'systemctl disable --now rustdesk.service' "$FAKE_SVCLOG" && echo yes || echo no)"
check remove-never-autoremoves "no" "$(has_log 'autoremove')"
check_has remove-says-what-stays "$out" 'libraries that RustDesk needed stay'
check_has remove-says-the-settings-stay "$out" '\.config/rustdesk'
check_has remove-says-done "$out" 'Done\. RustDesk is gone'
reset; installed_before; FAKE_FAIL_PURGE=1; export FAKE_FAIL_PURGE
out=$(add --remove --yes </dev/null 2>&1); rc=$?
check remove-fails-exit 5 "$rc"
check_has remove-fails-says "$out" 'apt could not remove RustDesk; it was stopped but is still installed'
check remove-fails-keeps-the-package "installed" "$(cat "$FAKE_STATE/status-rustdesk")"

# ---- 11. check ----------------------------------------------------------------------------------------------------------

reset; UIDX=1000
out=$(add --check 2>&1); rc=$?
check check-not-installed-exit 0 "$rc"
check_has check-not-installed-says "$out" 'RustDesk is not installed on this computer'
reset; UIDX=1000; installed_before
out=$(add --check 2>&1); rc=$?
check check-good-exit 0 "$rc"
check_has check-good-package "$out" '^PASS  PACKAGE .*rustdesk 1\.5\.5 is installed'
check_has check-good-program "$out" '^PASS  PROGRAM'
check_has check-good-files "$out" '^PASS  FILES'
check_has check-good-service "$out" '^PASS  SERVICE'
check_has check-good-summary "$out" '^summary: 4 passed, 0 failed, 0 warnings$'
check check-changes-nothing "" "$(applog)"
reset; UIDX=1000; installed_before; rm -f "$FAKE_STATE/enabled-rustdesk.service"
out=$(add --check 2>&1); rc=$?
check check-service-off-exit 0 "$rc"
check_has check-service-off-warns "$out" '^WARN  SERVICE .*switched off, so another computer cannot reach this one'
check_has check-service-off-summary "$out" '^summary: 3 passed, 0 failed, 1 warnings$'
reset; UIDX=1000; installed_before; printf '1.4.0' > "$FAKE_STATE/version-rustdesk"
out=$(add --check 2>&1); rc=$?
check check-other-version-warns "0|yes" "$rc|$(printf '%s' "$out" | grep -q '^WARN  PACKAGE .*1\.4\.0 is installed; this program installs 1\.5\.5' && echo yes || echo no)"
reset; UIDX=1000; installed_before; rm -f "$R/usr/bin/rustdesk"
out=$(add --check 2>&1); rc=$?
check check-missing-program-fails "1|yes" "$rc|$(printf '%s' "$out" | grep -q '^FAIL  PROGRAM' && echo yes || echo no)"
reset; UIDX=1000; installed_before; FAKE_VERIFY='??5?????? /usr/share/rustdesk/rustdesk'; export FAKE_VERIFY
out=$(add --check 2>&1); rc=$?
check check-changed-files-fail "1|yes" "$rc|$(printf '%s' "$out" | grep -q '^FAIL  FILES .*changed or are missing: ??5' && echo yes || echo no)"
# dpkg's guess, an M in the second place (a link where its list has a plain file: RustDesk's own package has one, found in the cloud),
# is only noted; a missing file and a changed content are failures, also next to a note
reset; UIDX=1000; installed_before; FAKE_VERIFY='?M.??????   /usr/lib/rustdesk/libdrmtap.so.0'; export FAKE_VERIFY
out=$(add --check 2>&1); rc=$?
check check-mode-guess-is-not-a-failure-exit 0 "$rc"
check_has check-mode-guess-is-noted "$out" '^PASS  FILES .*dpkg also notes 1 path'
check_has check-mode-guess-summary "$out" '^summary: 4 passed, 0 failed, 0 warnings$'
FAKE_VERIFY='missing     /usr/share/rustdesk/rustdesk'; export FAKE_VERIFY
out=$(add --check 2>&1); rc=$?
check check-missing-file-fails "1|yes" "$rc|$(printf '%s' "$out" | grep -q '^FAIL  FILES .*changed or are missing: missing ' && echo yes || echo no)"
FAKE_VERIFY='?M.??????   /usr/lib/rustdesk/libdrmtap.so.0
??5??????   /usr/share/rustdesk/rustdesk'; export FAKE_VERIFY
out=$(add --check 2>&1); rc=$?
check check-real-change-next-to-a-note-fails "1|yes|yes" "$rc|$(printf '%s' "$out" | grep -q '^FAIL  FILES .*??5' && echo yes || echo no)|$(printf '%s' "$out" | grep -q 'libdrmtap' && echo no || echo yes)"
FAKE_VERIFY='?M.?????? c /etc/rustdesk/some.conf'; export FAKE_VERIFY
out=$(add --check 2>&1); rc=$?
check check-note-of-a-conffile-is-not-a-failure "0|yes" "$rc|$(printf '%s' "$out" | grep -q '^PASS  FILES .*dpkg also notes 1 path' && echo yes || echo no)"
unset FAKE_VERIFY

# ---- 11b. the try-out session, an older RustDesk, a newer one --------------------------------------

reset; printf 'BOOT_IMAGE=/vmlinuz boot=live quiet splash\n' > "$T/cmdline"
out=$(add --yes </dev/null 2>&1); rc=$?
check live-session-exit 3 "$rc"
check_has live-session-says "$out" 'try-out session.*Nothing was changed'
check live-session-changes-nothing "0|" "$(nfiles)|$(netlog)"
reset; printf 'boot=live\n' > "$T/cmdline"; UIDX=1000
out=$(add --plan 2>&1); rc=$?
check live-session-plan-works 0 "$rc"
out=$(add --check 2>&1); rc=$?
check live-session-check-works 0 "$rc"

# an older RustDesk is replaced by the pinned one
reset; installed_before; printf '1.4.0' > "$FAKE_STATE/version-rustdesk"
out=$(add --yes </dev/null 2>&1); rc=$?
check older-is-replaced-exit 0 "$rc"
check older-is-replaced-version "1.5.5" "$(cat "$FAKE_STATE/version-rustdesk")"
check older-is-replaced-by-the-checked-file "yes|yes" "$(has_log 'install -y --no-install-recommends /')|$(grep -q "$REAL_URL" "$FAKE_NETLOG" && echo yes || echo no)"
check_has older-plan-says-replaced "$out" 'RustDesk 1\.4\.0 is installed now; it is replaced'
# the same, failing: the older one is left alone
reset; installed_before; printf '1.4.0' > "$FAKE_STATE/version-rustdesk"; FAKE_FAIL_INSTALL=1; export FAKE_FAIL_INSTALL
out=$(add --yes </dev/null 2>&1); rc=$?
check older-fails-exit 5 "$rc"
check_has older-fails-says "$out" 'The RustDesk that was installed before was left as it is'
check older-fails-never-purges "no|installed|1.4.0" "$(has_log 'apt-get purge')|$(cat "$FAKE_STATE/status-rustdesk")|$(cat "$FAKE_STATE/version-rustdesk")"
# a newer RustDesk than the pinned one is left alone (only its service is switched on)
reset; installed_before; printf '1.6.0' > "$FAKE_STATE/version-rustdesk"
rm -f "$FAKE_STATE/enabled-rustdesk.service" "$FAKE_STATE/active-rustdesk.service"
out=$(add --yes </dev/null 2>&1); rc=$?
check newer-is-left-alone-exit 0 "$rc"
check newer-is-left-alone "1.6.0|no|yes" "$(cat "$FAKE_STATE/version-rustdesk")|$(has_log 'install')|$([ -e "$FAKE_STATE/enabled-rustdesk.service" ] && echo yes || echo no)"
check newer-downloads-nothing "" "$(netlog)"
# -y is --yes
reset
out=$(add -y </dev/null 2>&1); rc=$?
check short-yes-goes-ahead "0|yes" "$rc|$(has_log 'install -y --no-install-recommends /')"

# help goes to the normal output, wrong use to the error output
reset
out=$(add --help 2>/dev/null); rc=$?
check help-goes-to-the-normal-output "0|yes" "$rc|$(printf '%s' "$out" | grep -q 'Usage: sudo personal-os-add-rustdesk' && echo yes || echo no)"
for o in --plan --check --stop --remove --yes --help; do check_has "help-mentions-$o" "$out" "$o"; done
reset
out=$(add --nonsense 2>&1 >/dev/null)
check_has wrong-use-shows-the-usage "$out" 'Usage: sudo personal-os-add-rustdesk'

# ---- 12. the program itself ---------------------------------------------------------------------------------------------------

check syntax "" "$(sh -n "$ADD" 2>&1 | head -n 2)"
if command -v shellcheck >/dev/null 2>&1; then
  check shellcheck "" "$(shellcheck -s sh "$ADD" "$HERE/rustdesk-tests.sh" 2>&1 | head -n 12)"
fi
check starts-with-sh-and-set-u "#!/bin/sh|set -u" "$(sed -n 1p "$ADD")|$(grep -m1 '^set -u$' "$ADD")"
check never-uses-eval 0 "$(grep -v '^ *#' "$ADD" | grep -c -E '(^|[^a-z_])eval ')"
check never-skips-the-certificate-check 0 "$(grep -v '^ *#' "$ADD" | grep -c -E -e '--no-check-certificate|--insecure|-k ')"
check never-installs-with-dpkg-directly 0 "$(grep -v '^ *#' "$ADD" | grep -c -E 'dpkg +(-i|--install|--unpack)')"
check installs-only-the-checked-file 1 "$(grep -v '^ *#' "$ADD" | grep -c 'apt_run install -y --no-install-recommends "\$WORK/\$PINNED_FILE"')"
check checks-the-file-before-installing "yes" "$(awk '/verify_file "\$WORK/ { v = NR } /apt_run install -y --no-install-recommends "\$WORK/ { i = NR } END { print (v && i && v < i) ? "yes" : "no" }' "$ADD")"
# the only things the program takes from the environment are the four test hooks and the temporary folder
check reads-only-the-documented-variables 'PERSONAL_OS_CMDLINE PERSONAL_OS_ROOT PERSONAL_OS_RUSTDESK_MIN_KB PERSONAL_OS_TEST_UID ROOT TMPDIR' \
  "$(grep -o '\${[A-Z_][A-Z_0-9]*:-' "$ADD" | sed 's/^\${//;s/:-$//' | sort -u | tr '\n' ' ' | sed 's/ $//')"
check never-expands-a-variable-without-a-default 0 "$(grep -v '^ *#' "$ADD" | grep -c -E '\$\{(PINNED|RUSTDESK|URL|DEB)[A-Z_]*[^A-Z_}]')"
check never-autoremoves-by-itself 0 "$(grep -v '^ *#' "$ADD" | grep -c 'apt_run autoremove\|apt-get autoremove -y')"
check no-names-of-other-systems 0 "$(grep -c -w -E 'Debian|Ubuntu|Linux|GNU|Windows|Android|macOS|MacOS|iOS|iPadOS|iPhone|Fedora|openSUSE|FreeBSD|ChromeOS|CentOS' "$ADD")"
check keeps-the-live-session-guard 1 "$(grep -c '^    need_installed_system$' "$ADD")"

printf '%s passed, %s failed\n' "$PASS" "$FAIL"
[ "$FAIL" -eq 0 ]
