#!/bin/sh
# Tests for personal-os-add-phone-apps. Needs POSIX sh, the usual tools and gpg.
#
# Nothing here touches the network or the real system: apt-get, apt-cache, dpkg,
# dpkg-query, wget, systemctl, modinfo and waydroid are stand-ins, every file
# goes into a made-up root folder (with a space in its name on purpose) and the
# keys are made up. gpg is the real one, because the key checks are the point.
# shellcheck disable=SC2016  # single-quoted text below is program code on purpose
set -u

HERE=$(cd "$(dirname "$0")" && pwd)
ADD=$HERE/../bin/personal-os-add-phone-apps
T=$(mktemp -d)
GH=$T/gh

command -v gpg >/dev/null 2>&1 || { echo "these tests need gpg (sudo apt-get install gpg)"; exit 1; }
REALGPG=$(command -v gpg)
SH=$(command -v sh)

cleanup() {
  GNUPGHOME=$GH gpgconf --kill all >/dev/null 2>&1
  rm -rf "$T"
}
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

# ---- made-up keys -------------------------------------------------------------

mkdir -m 700 "$GH"
gpgt() { GNUPGHOME=$GH "$REALGPG" --no-options --batch --no-tty --quiet --pinentry-mode loopback --passphrase '' "$@"; }
fprof() { gpgt --with-colons --fingerprint --list-keys "$1" 2>/dev/null | awk -F: '$1 == "fpr" { print $10; exit }'; }

gpgt --quick-generate-key "Test Key A <a@example.invalid>" ed25519 sign never 2>/dev/null
gpgt --quick-generate-key "Test Key B <b@example.invalid>" ed25519 sign never 2>/dev/null
FPR_A=$(fprof a@example.invalid)
FPR_B=$(fprof b@example.invalid)
[ -n "$FPR_A" ] && [ -n "$FPR_B" ] && [ "$FPR_A" != "$FPR_B" ] || { echo "cannot make test keys with gpg"; exit 1; }
# the real source hands out its key in the binary form; both forms must do
gpgt --export "$FPR_A" > "$T/keyA.gpg"
gpgt --armor --export "$FPR_A" > "$T/keyA.asc"
gpgt --export "$FPR_B" > "$T/keyB.gpg"
gpgt --export-secret-keys "$FPR_A" > "$T/secA.gpg" 2>/dev/null
cat "$T/keyA.gpg" "$T/keyB.gpg" > "$T/keyAB.gpg"
cat "$T/keyB.gpg" "$T/keyA.gpg" > "$T/keyBA.gpg"
cat "$T/keyA.gpg" "$T/secA.gpg" > "$T/keyA-with-secret.gpg"
printf 'this is not a key\n' > "$T/junk-small.gpg"
head -c 600 /dev/urandom > "$T/junk-medium.gpg"
head -c 300000 /dev/zero | tr '\0' 'x' > "$T/junk-huge.gpg"
: > "$T/empty.gpg"

# the copy of the program under test: the pin is swapped for the made-up key A
GOOD=$T/add-good
sed "s/^PINNED_FPR=.*/PINNED_FPR=$FPR_A/" "$ADD" > "$GOOD"
check swap-pin-changed-one-line 1 "$(grep -c "^PINNED_FPR=$FPR_A\$" "$GOOD")"

# ---- stand-ins ------------------------------------------------------------------

mkdir -p "$T/base" "$T/bin" "$T/stand" "$T/tmp" "$T/home"
for c in awk cat chmod cmp cp cut date df dirname env find grep head id install ln mkdir mktemp mv rm sed sort tail tr wc; do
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
    case " $* " in
      *" --only-upgrade "*) exit 0 ;;
      *" waydroid "*)
        if [ "${FAKE_FAIL_INSTALL:-0}" = 1 ]; then echo "E: Unable to install (made up)" >&2; exit 100; fi
        if [ "${FAKE_FAIL_INSTALL:-0}" = once ] && [ ! -e "$FAKE_STATE/once-install" ]; then
          : > "$FAKE_STATE/once-install"; echo "E: Connection reset by peer (made up)" >&2; exit 100
        fi
        for p in waydroid python3-gbinder libgbinder libglibutil dnsmasq-base; do : > "$FAKE_STATE/pkg-$p"; done
        ln -sf "$FAKE_STAND/waydroid" "$FAKE_HELPERS/waydroid"
        exit 0 ;;
    esac
    if [ "${FAKE_FAIL_HELPERS:-0}" = 1 ]; then echo "E: Unable to locate package (made up)" >&2; exit 100; fi
    if [ "${FAKE_FAIL_HELPERS:-0}" = once ] && [ ! -e "$FAKE_STATE/once-helpers" ]; then
      : > "$FAKE_STATE/once-helpers"; echo "E: Connection reset by peer (made up)" >&2; exit 100
    fi
    for p in "$@"; do
      case $p in
        wget) ln -sf "$FAKE_STAND/wget" "$FAKE_HELPERS/wget" ;;
        gpg)  ln -sf "$FAKE_REALGPG" "$FAKE_HELPERS/gpg" ;;
      esac
    done
    exit 0 ;;
  purge)
    if [ "${FAKE_FAIL_PURGE:-0}" = 1 ]; then echo "E: purge failed (made up)" >&2; exit 100; fi
    for p in "$@"; do rm -f "$FAKE_STATE/pkg-$p"; done
    rm -f "$FAKE_HELPERS/waydroid"
    exit 0 ;;
esac
exit 0
EOF

cat > "$T/bin/apt-cache" <<'EOF'
#!/bin/sh
echo "apt-cache $*" >> "$FAKE_LOG"
cand=${FAKE_CANDIDATE:-1.6.3}
[ "${FAKE_NO_CANDIDATE:-0}" = 1 ] && cand='(none)'
src=${FAKE_POLICY_SOURCE:-https://repo.waydro.id trixie/main amd64 Packages}
printf 'waydroid:\n  Installed: (none)\n  Candidate: %s\n  Version table:\n     %s 500\n        500 %s\n' "$cand" "$cand" "$src"
EOF

cat > "$T/bin/sleep" <<'EOF'
#!/bin/sh
echo "sleep $*" >> "$FAKE_LOG"
exit 0
EOF

cat > "$T/bin/dpkg" <<'EOF'
#!/bin/sh
[ "$1" = --print-architecture ] && { echo "${FAKE_ARCH:-amd64}"; exit 0; }
exit 1
EOF

cat > "$T/bin/dpkg-query" <<'EOF'
#!/bin/sh
for a in "$@"; do pkg=$a; done
[ -e "$FAKE_STATE/pkg-$pkg" ] || exit 1
case $* in
  *Version*) printf '1.6.3' ;;
  *)         printf 'installed' ;;
esac
EOF

cat > "$T/bin/modinfo" <<'EOF'
#!/bin/sh
[ "${FAKE_NO_BINDER:-0}" = 1 ] && exit 1
echo "filename: /lib/modules/x/kernel/drivers/android/binder_linux.ko.xz"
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

cat > "$T/stand/waydroid" <<'EOF'
#!/bin/sh
echo "waydroid $*" >> "$FAKE_WDLOG"
case $1 in
  init)
    printf '[Downloading] 10 MB/900 MB\r[Downloading] 900 MB/900 MB\n'
    if [ "${FAKE_INIT_FAIL:-0}" = 1 ]; then echo "ERROR: Failed to download (made up)"; exit 1; fi
    mkdir -p "$PERSONAL_OS_ROOT/var/lib/waydroid/images"
    echo system > "$PERSONAL_OS_ROOT/var/lib/waydroid/images/system.img"
    echo vendor > "$PERSONAL_OS_ROOT/var/lib/waydroid/images/vendor.img"
    printf '[waydroid]\nsystem_datetime = %s\n' "${FAKE_SYSTEM_TIME:-$(date +%s)}" > "$PERSONAL_OS_ROOT/var/lib/waydroid/waydroid.cfg" ;;
  upgrade)
    if [ "${FAKE_UPGRADE_FAIL:-0}" = 1 ]; then echo "ERROR: no network (made up)"; exit 1; fi ;;
esac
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
cp "$FAKE_KEY" "$out"
EOF
chmod 0755 "$T"/bin/* "$T"/stand/*

R="$T/my root"                      # a space in the name, on purpose
FAKE_LOG=$T/apt.log
FAKE_NETLOG=$T/net.log
FAKE_SVCLOG=$T/svc.log
FAKE_WDLOG=$T/wd.log
FAKE_STATE=$T/state
FAKE_HELPERS=$T/h
FAKE_STAND=$T/stand
FAKE_REALGPG=$REALGPG
export FAKE_LOG FAKE_NETLOG FAKE_SVCLOG FAKE_WDLOG FAKE_STATE FAKE_HELPERS FAKE_STAND FAKE_REALGPG

# reset: a fresh made-up computer where everything the program needs is present
reset() {
  rm -rf "$R" "$FAKE_STATE" "$FAKE_HELPERS" "$T/tmp"
  mkdir -p "$R/etc" "$FAKE_STATE" "$FAKE_HELPERS" "$T/tmp"
  printf 'PRETTY_NAME="Debian GNU/Linux 13 (trixie)"\nVERSION_CODENAME=trixie\n' > "$R/etc/os-release"
  printf 'BOOT_IMAGE=/boot/vmlinuz root=UUID=1 ro quiet splash\n' > "$T/cmdline"
  ln -sf "$REALGPG" "$FAKE_HELPERS/gpg"
  ln -sf "$FAKE_STAND/wget" "$FAKE_HELPERS/wget"
  : > "$FAKE_LOG"
  : > "$FAKE_NETLOG"
  : > "$FAKE_SVCLOG"
  : > "$FAKE_WDLOG"
  unset FAKE_FAIL_UPDATE FAKE_FAIL_INSTALL FAKE_FAIL_HELPERS FAKE_FAIL_PURGE FAKE_NET_FAIL \
        FAKE_NO_CANDIDATE FAKE_ARCH FAKE_CANDIDATE FAKE_POLICY_SOURCE FAKE_NO_BINDER \
        FAKE_INIT_FAIL FAKE_UPGRADE_FAIL FAKE_SYSTEM_TIME PERSONAL_OS_PHONE_MIN_KB
  FAKE_KEY=$T/keyA.gpg
  export FAKE_KEY
  SUT=$GOOD
  UIDX=0
}

# add ARGS...: the program under test, on the made-up computer
add() {
  PATH="$FAKE_HELPERS:$T/bin:$T/base" HOME="$T/home" TMPDIR="$T/tmp" \
    PERSONAL_OS_ROOT="$R" PERSONAL_OS_TEST_UID="$UIDX" PERSONAL_OS_CMDLINE="$T/cmdline" "$SH" "$SUT" "$@"
}

# files besides the one every made-up computer starts with (/etc/os-release)
nfiles() { find "$R" -type f ! -name os-release 2>/dev/null | wc -l | tr -d ' '; }
applog() { tr '\n' '|' < "$FAKE_LOG"; }
svclog() { tr '\n' '|' < "$FAKE_SVCLOG"; }
wdlog() { tr '\n' '|' < "$FAKE_WDLOG"; }
has_log() { grep -q -- "$1" "$FAKE_LOG" && echo yes || echo no; }
steps() { printf '%s\n' "$1" | sed -n 's/^STEP: //p' | tr '\n' '|'; }

KEYFILE="$R/usr/share/keyrings/waydroid.gpg"
SRCFILE="$R/etc/apt/sources.list.d/waydroid.sources"
PINFILE="$R/etc/apt/preferences.d/personal-os-waydroid"
REAL_FPR=7CE0331F71E0A238BB1002D70E406D181DCEE19C

# ---- 1. the pinned key --------------------------------------------------------

check pin-is-the-fingerprint-read-from-the-source 1 "$(grep -c "^PINNED_FPR=$REAL_FPR\$" "$ADD")"

# a made-up key is not the pinned key: refused, nothing changed (the real, unswapped program)
reset; SUT=$ADD
out=$(add --yes </dev/null 2>&1); rc=$?
check wrongkey-exit 4 "$rc"
check_has wrongkey-says-why "$out" 'does not have the fingerprint this program expects'
check_has wrongkey-says-nothing-changed "$out" 'nothing was changed'
check wrongkey-no-files 0 "$(nfiles)"
check wrongkey-no-waydroid "no" "$(has_log 'install.* waydroid')"
check wrongkey-no-update "no" "$(has_log '^apt-get update')"
check wrongkey-no-service "" "$(svclog)"

bad_download() { # name file expected-exit
  reset; FAKE_KEY=$2; export FAKE_KEY
  out=$(add --yes </dev/null 2>&1); rc=$?
  check "download-$1-exit" "$3" "$rc"
  check "download-$1-no-files" 0 "$(nfiles)"
  check "download-$1-no-waydroid" "no" "$(has_log 'install.* waydroid')"
}
bad_download other-key        "$T/keyB.gpg"             4
bad_download two-keys         "$T/keyAB.gpg"            4
# the pinned key with a second one, whichever comes first, is not "the pinned key"
bad_download two-keys-pinned-last "$T/keyBA.gpg"        4
bad_download secret-too       "$T/keyA-with-secret.gpg" 4
check_has download-secret-too-stopped-at-the-fingerprint-check "$out" 'does not have the fingerprint this program expects'
bad_download not-a-key-small  "$T/junk-small.gpg"       4
check_has download-not-a-key-small-says "$out" 'is not a key file \(18 bytes\)'
bad_download not-a-key-medium "$T/junk-medium.gpg"      4
bad_download huge-file        "$T/junk-huge.gpg"        4
check_has download-huge-file-says "$out" 'is not a key file \(300000 bytes\)'
bad_download empty-file       "$T/empty.gpg"            4
check_has download-empty-file-says "$out" 'is not a key file \(0 bytes\)'
reset; FAKE_NET_FAIL=1; export FAKE_NET_FAIL
out=$(add --yes </dev/null 2>&1); rc=$?
check download-network-failure-exit 5 "$rc"
check_has download-network-failure-says "$out" 'could not download'
check download-network-failure-no-files 0 "$(nfiles)"

# ---- 2. the normal set-up -------------------------------------------------------

reset
out=$(add --yes </dev/null 2>&1); rc=$?
check install-exit 0 "$rc"
check_has install-done "$out" '^Done\. Phone apps can be opened now'
check install-apt-order \
  'apt-get update|apt-cache policy waydroid|apt-get install -y --no-install-recommends waydroid dnsmasq-base|apt-get clean|' \
  "$(applog)"
check install-key-url-only 1 "$(grep -c 'https://repo.waydro.id/waydroid.gpg$' "$FAKE_NETLOG")"
check install-net-one-call 1 "$(wc -l < "$FAKE_NETLOG" | tr -d ' ')"
check install-steps "Checking the key of Waydroid's package source|Reading the package lists|Installing Waydroid|Fetching the phone system (about 1.1 GB; this takes a few minutes)|Starting the phone-system service|done|" "$(steps "$out")"
check install-waydroid-calls 'waydroid init|' "$(wdlog)"
check install-services \
  'systemctl disable --now lxc-net.service|systemctl disable --now lxc.service|systemctl mask lxc-net.service|systemctl enable waydroid-container.service|systemctl is-active --quiet waydroid-container.service|systemctl start waydroid-container.service|' \
  "$(svclog)"
check install-temp-folder-removed 0 "$(find "$T/tmp" -mindepth 1 | wc -l | tr -d ' ')"
check install-source-file "# Written by personal-os-add-phone-apps. Remove it with: sudo personal-os-add-phone-apps --remove
X-Repolib-Name: Waydroid
Types: deb
URIs: https://repo.waydro.id/
Suites: trixie
Components: main
Architectures: amd64
Signed-By: /usr/share/keyrings/waydroid.gpg" "$(cat "$SRCFILE")"
check install-limit-file "Explanation: Written by personal-os-add-phone-apps. Waydroid's package source may deliver
Explanation: only the packages named in the second entry.
Package: *
Pin: origin repo.waydro.id
Pin-Priority: -1

Package: waydroid python3-gbinder libgbinder libglibutil
Pin: origin repo.waydro.id
Pin-Priority: 500" "$(cat "$PINFILE")"
check install-key-is-the-pinned-one "$FPR_A" \
  "$(GNUPGHOME=$GH "$REALGPG" --no-options --batch --show-keys --with-colons "$KEYFILE" 2>/dev/null | awk -F: '$1 == "fpr" { print $10; exit }')"
check install-key-file-is-binary no "$(grep -q 'BEGIN PGP' "$KEYFILE" && echo yes || echo no)"
check install-files-modes "644 644 644" "$(stat -c %a "$KEYFILE" "$SRCFILE" "$PINFILE" | tr '\n' ' ' | sed 's/ $//')"
check install-system-there yes "$([ -s "$R/var/lib/waydroid/images/system.img" ] && echo yes || echo no)"
# the armoured form of the same key is taken as well
reset; FAKE_KEY=$T/keyA.asc; export FAKE_KEY
out=$(add --yes </dev/null 2>&1); rc=$?
check install-armoured-key 0 "$rc"
check install-armoured-key-stored-binary no "$(grep -q 'BEGIN PGP' "$KEYFILE" && echo yes || echo no)"

# the service runs already (its package starts it): it is not started again
reset; : > "$FAKE_STATE/active-waydroid-container.service"
add --yes </dev/null >/dev/null 2>&1
check install-running-service-left-alone no "$(grep -q 'systemctl start' "$FAKE_SVCLOG" && echo yes || echo no)"

# the container tools' helper for ordinary users loses its administrator's right
reset; mkdir -p "$R/usr/libexec/lxc"; echo helper > "$R/usr/libexec/lxc/lxc-user-nic"; chmod 4755 "$R/usr/libexec/lxc/lxc-user-nic"
add --yes </dev/null >/dev/null 2>&1
check install-setuid-helper-tamed 755 "$(stat -c %a "$R/usr/libexec/lxc/lxc-user-nic")"

# asking first; the plan
reset
out=$(printf 'n\n' | add 2>&1); rc=$?
check answer-no-exit 7 "$rc"
check answer-no-nothing-changed "0|" "$(nfiles)|$(applog)"
check_has answer-no-shows-plan "$out" 'accept it only if its fingerprint is exactly'
reset
out=$(printf 'y\n' | add 2>&1); rc=$?
check answer-yes-exit 0 "$rc"
reset; UIDX=1000
out=$(add --plan 2>&1); rc=$?
check plan-exit 0 "$rc"
check plan-changes-nothing "0||" "$(nfiles)|$(applog)|$(svclog)"
check_has plan-shows-the-fingerprint-in-groups "$out" "$(printf '%s' "$FPR_A" | sed 's/..../& /g; s/ $//')"
check_has plan-names-the-four-packages "$out" 'may deliver only: waydroid python3-gbinder libgbinder libglibutil'
check_has plan-says-where-from "$out" 'come from the Waydroid project, not from'
check_has plan-says-sizes "$out" 'about 1\.1 GB to'

# the helper programs are fetched from Debian first when they are missing
reset; rm -f "$FAKE_HELPERS/gpg" "$FAKE_HELPERS/wget"
out=$(add --yes </dev/null 2>&1); rc=$?
check helpers-exit 0 "$rc"
check_has helpers-installed-first "$(applog)" '^apt-get update\|apt-get install -y --no-install-recommends wget gpg\|apt-get update\|apt-cache policy waydroid'
reset; rm -f "$FAKE_HELPERS/gpg" "$FAKE_HELPERS/wget"; FAKE_FAIL_HELPERS=1; export FAKE_FAIL_HELPERS
out=$(add --yes </dev/null 2>&1); rc=$?
check helpers-fail-exit 5 "$rc"
check helpers-fail-no-files 0 "$(nfiles)"

# ---- 3. computers it is not for ---------------------------------------------------

reset; UIDX=1000
out=$(add --yes </dev/null 2>&1); rc=$?
check not-root-exit 6 "$rc"
check not-root-nothing "0|" "$(nfiles)|$(applog)"
reset; FAKE_ARCH=arm64; export FAKE_ARCH
check other-machine-exit 3 "$(add --yes </dev/null >/dev/null 2>&1; echo $?)"
reset; printf 'VERSION_CODENAME=bookworm\n' > "$R/etc/os-release"
out=$(add --yes </dev/null 2>&1); rc=$?
check other-release-exit 3 "$rc"
check_has other-release-says "$out" "this system says 'bookworm'"
reset; printf 'BOOT_IMAGE=/live/vmlinuz boot=live components quiet splash\n' > "$T/cmdline"
out=$(add --yes </dev/null 2>&1); rc=$?
check live-session-exit 3 "$rc"
check_has live-session-says "$out" 'Install Personal OS first'
check live-session-nothing "0|" "$(nfiles)|$(applog)"
reset; FAKE_NO_BINDER=1; export FAKE_NO_BINDER
out=$(add --yes </dev/null 2>&1); rc=$?
check no-binder-exit 3 "$rc"
check_has no-binder-says "$out" 'no binder driver'
reset; FAKE_NO_BINDER=1; export FAKE_NO_BINDER; mkdir -p "$R/dev"; : > "$R/dev/binderfs"
check binderfs-is-enough 0 "$(add --yes </dev/null >/dev/null 2>&1; echo $?)"
reset; PERSONAL_OS_PHONE_MIN_KB=99999999999; export PERSONAL_OS_PHONE_MIN_KB
out=$(add --yes </dev/null 2>&1); rc=$?
check no-space-exit 5 "$rc"
check_has no-space-says "$out" 'not enough free space'
check no-space-nothing "0|" "$(nfiles)|$(applog)"
reset
check bad-option 2 "$(add --sideways </dev/null >/dev/null 2>&1; echo $?)"
check two-modes 2 "$(add --check --remove </dev/null >/dev/null 2>&1; echo $?)"

# ---- 4. things that go wrong on the way: what was changed is put back -----------

reset; FAKE_FAIL_UPDATE=1; export FAKE_FAIL_UPDATE
out=$(add --yes </dev/null 2>&1); rc=$?
check update-fails-exit 5 "$rc"
check update-fails-files-gone 0 "$(nfiles)"
check_has update-fails-says "$out" 'the new source and key were removed again'
reset; FAKE_NO_CANDIDATE=1; export FAKE_NO_CANDIDATE
out=$(add --yes </dev/null 2>&1); rc=$?
check no-candidate-exit 5 "$rc"
check no-candidate-files-gone 0 "$(nfiles)"
reset; FAKE_POLICY_SOURCE='https://deb.debian.org/debian trixie/main amd64 Packages'; export FAKE_POLICY_SOURCE
out=$(add --yes </dev/null 2>&1); rc=$?
check candidate-from-elsewhere-exit 5 "$rc"
check candidate-from-elsewhere-files-gone 0 "$(nfiles)"
check candidate-from-elsewhere-not-installed no "$(has_log 'install.* waydroid')"
reset; FAKE_FAIL_INSTALL=1; export FAKE_FAIL_INSTALL
out=$(add --yes </dev/null 2>&1); rc=$?
check install-fails-exit 5 "$rc"
check install-fails-files-gone 0 "$(nfiles)"
# each step that reaches out is tried twice before the program gives up, with a pause in between; nothing waits when all is well
count_log() { grep -c -- "$1" "$FAKE_LOG"; }
reset; FAKE_FAIL_UPDATE=1; export FAKE_FAIL_UPDATE
out=$(add --yes </dev/null 2>&1); rc=$?
check update-fails-was-tried-twice "5|2|1" "$rc|$(count_log '^apt-get update$')|$(count_log '^sleep 15$')"
check_has update-fails-says-it-tried-again "$out" '^STEP: That did not finish; trying once more in a moment$'
reset; FAKE_FAIL_INSTALL=1; export FAKE_FAIL_INSTALL
out=$(add --yes </dev/null 2>&1); rc=$?
check install-fails-was-tried-twice "5|2|1" "$rc|$(count_log '^apt-get install -y --no-install-recommends waydroid')|$(count_log '^sleep 15$')"
reset; FAKE_NET_FAIL=1; export FAKE_NET_FAIL
out=$(add --yes </dev/null 2>&1); rc=$?
check key-download-fails-was-tried-twice "5|2|1|0" "$rc|$(grep -c . "$FAKE_NETLOG")|$(count_log '^sleep 15$')|$(nfiles)"
# a step that breaks off once (a connection that was reset) is tried again, and the set-up goes on to its end
reset; out=$(add --yes </dev/null 2>&1); well=$?
reset; FAKE_FAIL_UPDATE=once; export FAKE_FAIL_UPDATE
out=$(add --yes </dev/null 2>&1); rc=$?
check update-breaks-off-once "$well|yes" "$rc|$([ -e "$FAKE_STATE/pkg-waydroid" ] && echo yes || echo no)"
check update-breaks-off-once-is-tried-again "2|1" "$(count_log '^apt-get update$')|$(count_log '^sleep 15$')"
check_has update-breaks-off-once-says-so "$out" '^STEP: That did not finish; trying once more in a moment$'
check update-breaks-off-once-keeps-the-source yes "$([ -s "$SRCFILE" ] && echo yes || echo no)"
reset; FAKE_FAIL_INSTALL=once; export FAKE_FAIL_INSTALL
out=$(add --yes </dev/null 2>&1); rc=$?
check install-breaks-off-once "$well|yes" "$rc|$([ -e "$FAKE_STATE/pkg-waydroid" ] && echo yes || echo no)"
check install-breaks-off-once-is-tried-again "2|1" "$(count_log '^apt-get install -y --no-install-recommends waydroid')|$(count_log '^sleep 15$')"
reset; FAKE_NET_FAIL=once; export FAKE_NET_FAIL
out=$(add --yes </dev/null 2>&1); rc=$?
check key-download-breaks-off-once "$well|yes" "$rc|$([ -e "$FAKE_STATE/pkg-waydroid" ] && echo yes || echo no)"
check key-download-breaks-off-once-is-tried-again "2|1" "$(grep -c . "$FAKE_NETLOG")|$(count_log '^sleep 15$')"
reset; rm -f "$FAKE_HELPERS/wget"; FAKE_FAIL_HELPERS=once; export FAKE_FAIL_HELPERS
out=$(add --yes </dev/null 2>&1); rc=$?
check fetcher-install-breaks-off-once "$well|yes" "$rc|$([ -e "$FAKE_STATE/pkg-waydroid" ] && echo yes || echo no)"
check fetcher-install-breaks-off-once-is-tried-again "2|1" "$(count_log '^apt-get install -y --no-install-recommends wget$')|$(count_log '^sleep 15$')"
# a key that is not the expected one is not fetched a second time
reset; FAKE_KEY=$T/keyB.gpg; export FAKE_KEY
out=$(add --yes </dev/null 2>&1); rc=$?
check wrong-key-is-not-fetched-again "1|0" "$(grep -c . "$FAKE_NETLOG")|$(count_log '^sleep')"
reset
out=$(add --yes </dev/null 2>&1); rc=$?
check all-well-no-pause "$well|0|0" "$rc|$(count_log '^sleep')|$(printf '%s\n' "$out" | grep -c 'trying once more')"
# an existing file of the same name comes back as it was
reset; mkdir -p "$R/etc/apt/sources.list.d"; echo "somebody's own" > "$SRCFILE"; FAKE_FAIL_UPDATE=1; export FAKE_FAIL_UPDATE
add --yes </dev/null >/dev/null 2>&1
check rollback-restores-an-older-file "somebody's own" "$(cat "$SRCFILE")"

# the phone system does not arrive: Waydroid stays, and a second run only fetches the system
reset; FAKE_INIT_FAIL=1; export FAKE_INIT_FAIL
out=$(add --yes </dev/null 2>&1); rc=$?
check system-fails-exit 5 "$rc"
check_has system-fails-says "$out" 'run this program again'
check_has system-fails-shows-waydroids-words "$out" 'Failed to download \(made up\)'
check_lacks system-fails-hides-progress-lines "$out" 'Downloading'
check system-fails-source-kept yes "$([ -f "$SRCFILE" ] && [ -f "$KEYFILE" ] && [ -f "$PINFILE" ] && echo yes || echo no)"
check system-fails-no-service no "$(grep -q 'enable waydroid-container' "$FAKE_SVCLOG" && echo yes || echo no)"
unset FAKE_INIT_FAIL; : > "$FAKE_LOG"; : > "$FAKE_NETLOG"; : > "$FAKE_WDLOG"
out=$(add --yes </dev/null 2>&1); rc=$?
check second-run-exit 0 "$rc"
check second-run-no-apt-no-network "|0" "$(applog)|$(wc -l < "$FAKE_NETLOG" | tr -d ' ')"
check second-run-fetches-the-system 'waydroid init|' "$(wdlog)"
check_has second-run-says-ready "$out" 'phone apps are ready'

# everything was set up before: nothing is downloaded, the service is switched on again
: > "$FAKE_LOG"; : > "$FAKE_NETLOG"; : > "$FAKE_WDLOG"; : > "$FAKE_SVCLOG"
rm -f "$FAKE_STATE/active-waydroid-container.service" "$FAKE_STATE/enabled-waydroid-container.service"
out=$(add --yes </dev/null 2>&1); rc=$?
check again-exit 0 "$rc"
check again-nothing-fetched "||0" "$(applog)|$(wdlog)|$(wc -l < "$FAKE_NETLOG" | tr -d ' ')"
check_has again-service-on "$(svclog)" 'systemctl enable waydroid-container.service\|systemctl is-active --quiet waydroid-container.service\|systemctl start waydroid-container.service'

# ---- 5. stop, update, remove ------------------------------------------------------

: > "$FAKE_SVCLOG"; : > "$FAKE_WDLOG"
out=$(add --stop 2>&1); rc=$?
check stop-exit 0 "$rc"
check stop-calls 'waydroid container stop|systemctl disable --now waydroid-container.service|' "$(wdlog)$(svclog)"
check stop-keeps-files yes "$([ -f "$SRCFILE" ] && [ -s "$R/var/lib/waydroid/images/system.img" ] && echo yes || echo no)"
UIDX=1000; check stop-not-root 6 "$(add --stop >/dev/null 2>&1; echo $?)"; UIDX=0

: > "$FAKE_LOG"; : > "$FAKE_WDLOG"
out=$(add --update 2>&1); rc=$?
check update-exit 0 "$rc"
check update-apt 'apt-get update|apt-get install -y --only-upgrade --no-install-recommends waydroid python3-gbinder libgbinder libglibutil|apt-get clean|' "$(applog)"
check update-system 'waydroid upgrade|' "$(wdlog)"
FAKE_UPGRADE_FAIL=1; export FAKE_UPGRADE_FAIL
out=$(add --update 2>&1); rc=$?
check update-system-fails 5 "$rc"
check_has update-system-fails-says "$out" 'could not update the phone system'
unset FAKE_UPGRADE_FAIL

: > "$FAKE_LOG"
out=$(printf 'n\n' | add --remove 2>&1); rc=$?
check remove-answer-no 7 "$rc"
check remove-answer-no-keeps yes "$([ -f "$SRCFILE" ] && [ -s "$R/var/lib/waydroid/images/system.img" ] && echo yes || echo no)"
: > "$FAKE_LOG"; : > "$FAKE_SVCLOG"; : > "$FAKE_WDLOG"
out=$(add --remove --yes 2>&1); rc=$?
check remove-exit 0 "$rc"
check remove-apt 'apt-get purge -y waydroid python3-gbinder libgbinder libglibutil dnsmasq-base|apt-get autoremove -y --purge|apt-get update|' "$(applog)"
check remove-files-gone 0 "$(find "$R" -type f ! -name os-release ! -name personal-os-phone.log | wc -l | tr -d ' ')"
check remove-system-gone no "$([ -e "$R/var/lib/waydroid" ] && echo yes || echo no)"
check_has remove-stops-first "$(wdlog)$(svclog)" '^waydroid container stop\|systemctl disable --now waydroid-container.service\|systemctl unmask lxc-net.service'
check_has remove-says-where-app-data-is "$out" '\.local/share/waydroid'
out=$(add --remove --yes 2>&1); rc=$?
check remove-twice 0 "$rc"
check_has remove-twice-says "$out" 'Nothing to remove'
reset
out=$(add --update 2>&1); rc=$?
check update-without-waydroid 3 "$rc"
reset; FAKE_FAIL_PURGE=1; export FAKE_FAIL_PURGE; unset FAKE_FAIL_PURGE
add --yes </dev/null >/dev/null 2>&1
FAKE_FAIL_PURGE=1; export FAKE_FAIL_PURGE
out=$(add --remove --yes 2>&1); rc=$?
check remove-purge-fails 5 "$rc"
check remove-purge-fails-keeps-source yes "$([ -f "$SRCFILE" ] && [ -f "$KEYFILE" ] && echo yes || echo no)"

# ---- 6. looking it over -----------------------------------------------------------

reset; UIDX=1000
out=$(add --check 2>&1); rc=$?
check check-nothing-set-up 0 "$rc"
check_has check-nothing-set-up-says "$out" 'is not set up on this computer'
reset
add --yes </dev/null >/dev/null 2>&1
UIDX=1000
out=$(add --check 2>&1); rc=$?
check check-good-exit 0 "$rc"
check check-good-summary "summary: 9 passed, 0 failed, 0 warnings" "$(printf '%s\n' "$out" | tail -n 1)"
check_has check-good-limit "$out" '^PASS  LIMIT     the source may deliver only: waydroid python3-gbinder libgbinder libglibutil'
check check-changes-nothing "$(find "$R" -type f | sort | tr '\n' '|')" "$(add --check >/dev/null 2>&1; find "$R" -type f | sort | tr '\n' '|')"

broken() { # name expected-exit regex  (after the caller damaged something)
  out=$(add --check 2>&1); rc=$?
  check "check-$1-exit" "$2" "$rc"
  check_has "check-$1-says" "$out" "$3"
}
sed -i 's|^URIs: .*|URIs: https://example.invalid/|' "$SRCFILE"
broken other-address 1 '^FAIL  SOURCE .*somewhere other than repo.waydro.id'
UIDX=0; add --remove --yes >/dev/null 2>&1; add --yes </dev/null >/dev/null 2>&1; UIDX=1000
sed -i 's|^Signed-By: .*|Signed-By: /etc/apt/trusted.gpg|' "$SRCFILE"
broken other-signer 1 '^FAIL  SIGNEDBY'
UIDX=0; add --remove --yes >/dev/null 2>&1; add --yes </dev/null >/dev/null 2>&1; UIDX=1000
printf 'Trusted: yes\n' >> "$SRCFILE"
broken unsigned-allowed 1 '^FAIL  SIGNATURE'
UIDX=0; add --remove --yes >/dev/null 2>&1; add --yes </dev/null >/dev/null 2>&1; UIDX=1000
cp "$T/keyB.gpg" "$KEYFILE"
broken other-key 1 '^FAIL  KEY'
UIDX=0; add --remove --yes >/dev/null 2>&1; add --yes </dev/null >/dev/null 2>&1; UIDX=1000
sed -i 's/^Pin-Priority: -1/Pin-Priority: 990/' "$PINFILE"
broken limit-lifted 1 '^FAIL  LIMIT'
UIDX=0; add --remove --yes >/dev/null 2>&1; add --yes </dev/null >/dev/null 2>&1; UIDX=1000
sed -i 's/^Package: waydroid .*/Package: waydroid python3-gbinder libgbinder libglibutil libc6/' "$PINFILE"
broken limit-widened 1 '^FAIL  LIMIT'
rm -f "$PINFILE"
broken limit-missing 1 '^FAIL  LIMIT .*is missing'
UIDX=0; add --remove --yes >/dev/null 2>&1
FAKE_SYSTEM_TIME=$(( $(date +%s) - 200 * 86400 )); export FAKE_SYSTEM_TIME
add --yes </dev/null >/dev/null 2>&1; UIDX=1000
broken old-system 0 '^WARN  SYSTEM .*days old'
unset FAKE_SYSTEM_TIME
rm -f "$FAKE_STATE/enabled-waydroid-container.service"
broken service-off 0 '^WARN  SERVICE'
: > "$FAKE_STATE/active-lxc-net.service"
broken extras-running 0 '^WARN  EXTRAS'
rm -f "$FAKE_STATE/pkg-waydroid"
broken package-gone 0 '^WARN  PACKAGE'

# ---- 7. the program itself -----------------------------------------------------

out=$(add --help 2>&1); rc=$?
check help-exit 0 "$rc"
check_has help-names-the-options "$out" '--update'
check program-never-skips-certificate-checks 0 "$(grep -c -e '--no-check-certificate' -e ' -k ' -e '--insecure' "$ADD")"
check program-is-executable yes "$([ -x "$ADD" ] && echo yes || echo no)"

printf '%s passed, %s failed\n' "$PASS" "$FAIL"
[ "$FAIL" -eq 0 ]
