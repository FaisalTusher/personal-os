#!/bin/sh
# Tests for personal-os-add-chrome. Needs POSIX sh, the usual tools and gpg.
#
# Nothing here touches the network or the real system: apt-get, apt-cache, dpkg,
# dpkg-query, wget and curl are stand-ins, every file goes into a made-up root
# folder (with a space in its name on purpose) and the keys are made up. gpg is
# the real one, because the key checks are the point.
# shellcheck disable=SC2016  # single-quoted text below is program code on purpose
set -u

HERE=$(cd "$(dirname "$0")" && pwd)
ADD=$HERE/../bin/personal-os-add-chrome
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
gpgt --armor --export "$FPR_A" > "$T/keyA.asc"
gpgt --armor --export "$FPR_B" > "$T/keyB.asc"
gpgt --armor --export-secret-keys "$FPR_A" > "$T/secA.asc" 2>/dev/null
cat "$T/keyA.asc" "$T/keyB.asc" > "$T/keyAB.asc"
cat "$T/keyA.asc" "$T/secA.asc" > "$T/keyA-with-secret.asc"
printf 'this is not a key\n' > "$T/junk-small.asc"
head -c 600 /dev/urandom | od -An -tx1 | tr -d ' \n' > "$T/junk-medium.asc"
head -c 300000 /dev/zero | tr '\0' 'x' > "$T/junk-huge.asc"
: > "$T/empty.asc"

# the copy of the program under test: the pin is swapped for the made-up key A
GOOD=$T/add-good
sed "s/^PINNED_FPR=.*/PINNED_FPR=$FPR_A/" "$ADD" > "$GOOD"
check swap-pin-changed-one-line 1 "$(grep -c "^PINNED_FPR=$FPR_A\$" "$GOOD")"

# ---- stand-ins ------------------------------------------------------------------

mkdir -p "$T/base" "$T/bin" "$T/stand" "$T/tmp" "$T/home"
for c in awk cat cmp cp cut df dirname env grep head id install ln mkdir mktemp mv rm sed sort tr wc; do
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
      *" google-chrome-stable "*)
        if [ "${FAKE_FAIL_INSTALL:-0}" = 1 ]; then echo "E: Unable to install (made up)" >&2; exit 100; fi
        if [ "${FAKE_FAIL_INSTALL:-0}" = once ] && [ ! -e "$FAKE_STATE/once-install" ]; then
          : > "$FAKE_STATE/once-install"; echo "E: Connection reset by peer (made up)" >&2; exit 100
        fi
        : > "$FAKE_STATE/chrome"
        if [ "${FAKE_BREAK_CONF:-0}" = 1 ]; then
          rm -rf "$PERSONAL_OS_ROOT/etc/apt/apt.conf.d"
          : > "$PERSONAL_OS_ROOT/etc/apt/apt.conf.d"
        fi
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
    rm -f "$FAKE_STATE/chrome"
    exit 0 ;;
esac
exit 0
EOF

cat > "$T/bin/apt-cache" <<'EOF'
#!/bin/sh
echo "apt-cache $*" >> "$FAKE_LOG"
inst='(none)'
[ -e "$FAKE_STATE/chrome" ] && inst=${FAKE_INSTALLED:-158.0.8127.107-1}
cand=${FAKE_CANDIDATE:-158.0.8127.107-1}
[ "${FAKE_NO_CANDIDATE:-0}" = 1 ] && cand='(none)'
src=${FAKE_POLICY_SOURCE:-https://dl.google.com/linux/chrome-stable/deb stable/main amd64 Packages}
printf 'google-chrome-stable:\n  Installed: %s\n  Candidate: %s\n  Version table:\n     %s 500\n        500 %s\n' "$inst" "$cand" "$cand" "$src"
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
[ -e "$FAKE_STATE/chrome" ] || exit 1
case $* in
  *Version*) printf '%s' "${FAKE_INSTALLED:-158.0.8127.107-1}" ;;
  *)         printf 'installed' ;;
esac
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

cat > "$T/stand/curl" <<'EOF'
#!/bin/sh
echo "curl $*" >> "$FAKE_NETLOG"
[ "${FAKE_NET_FAIL:-0}" = 1 ] && exit 22
while [ $# -gt 0 ]; do
  case $1 in --output) out=$2; shift ;; esac
  shift
done
cp "$FAKE_KEY" "$out"
EOF
chmod 0755 "$T"/bin/* "$T"/stand/*

R="$T/my root"                      # a space in the name, on purpose
FAKE_LOG=$T/apt.log
FAKE_NETLOG=$T/net.log
FAKE_STATE=$T/state
FAKE_HELPERS=$T/h
FAKE_STAND=$T/stand
FAKE_REALGPG=$REALGPG
export FAKE_LOG FAKE_NETLOG FAKE_STATE FAKE_HELPERS FAKE_STAND FAKE_REALGPG

# reset: a fresh made-up computer where everything the program needs is present
reset() {
  rm -rf "$R" "$FAKE_STATE" "$FAKE_HELPERS" "$T/tmp" "$T/cmdline"
  mkdir -p "$R" "$FAKE_STATE" "$FAKE_HELPERS" "$T/tmp"
  ln -sf "$REALGPG" "$FAKE_HELPERS/gpg"
  ln -sf "$FAKE_STAND/wget" "$FAKE_HELPERS/wget"
  : > "$FAKE_LOG"
  : > "$FAKE_NETLOG"
  unset FAKE_FAIL_UPDATE FAKE_FAIL_INSTALL FAKE_FAIL_HELPERS FAKE_FAIL_PURGE FAKE_NET_FAIL \
        FAKE_NO_CANDIDATE FAKE_ARCH FAKE_CANDIDATE FAKE_INSTALLED FAKE_POLICY_SOURCE \
        FAKE_BREAK_CONF PERSONAL_OS_CMDLINE PERSONAL_OS_CHROME_MIN_KB
  FAKE_KEY=$T/keyA.asc
  export FAKE_KEY
  SUT=$GOOD
  UIDX=0
}

# add ARGS...: the program under test, on the made-up computer
add() {
  PATH="$FAKE_HELPERS:$T/bin:$T/base" HOME="$T/home" TMPDIR="$T/tmp" \
    PERSONAL_OS_ROOT="$R" PERSONAL_OS_TEST_UID="$UIDX" "$SH" "$SUT" "$@"
}

nfiles() { find "$R" -type f 2>/dev/null | wc -l | tr -d ' '; }
listing() { find "$R" 2>/dev/null | sort | tr '\n' '|'; }
applog() { tr '\n' '|' < "$FAKE_LOG"; }
has_log() { grep -q -- "$1" "$FAKE_LOG" && echo yes || echo no; }

KEYFILE="$R/usr/share/keyrings/google-chrome.gpg"
SRCFILE="$R/etc/apt/sources.list.d/google-chrome.sources"
RULEFILE="$R/etc/apt/apt.conf.d/53personal-os-chrome"
GOOGLE_FPR=EB4C1BFD4F042F6DDDCCEC917721F63BD38B4796

# ---- 1. the pinned key --------------------------------------------------------

check pin-is-googles-fingerprint 1 "$(grep -c "^PINNED_FPR=$GOOGLE_FPR\$" "$ADD")"

# a made-up key is not Google's key: refused, nothing changed (the real, unswapped program)
reset; SUT=$ADD
out=$(add --yes </dev/null 2>&1); rc=$?
check wrongkey-exit 4 "$rc"
check_has wrongkey-says-why "$out" 'does not have the fingerprint this program expects'
check_has wrongkey-says-nothing-changed "$out" 'nothing was changed'
check wrongkey-no-files 0 "$(nfiles)"
check wrongkey-no-chrome "no" "$(has_log 'google-chrome-stable')"
check wrongkey-no-update "no" "$(has_log '^apt-get update')"

# every other kind of bad download is refused too
bad_download() { # name file expected-exit
  reset; FAKE_KEY=$2; export FAKE_KEY
  out=$(add --yes </dev/null 2>&1); rc=$?
  check "download-$1-exit" "$3" "$rc"
  check "download-$1-no-files" 0 "$(nfiles)"
  check "download-$1-no-chrome" "no" "$(has_log 'google-chrome-stable')"
}
bad_download other-key        "$T/keyB.asc"             4
bad_download two-keys         "$T/keyAB.asc"            4
bad_download secret-too       "$T/keyA-with-secret.asc" 4
bad_download not-a-key-small  "$T/junk-small.asc"       4
bad_download not-a-key-medium "$T/junk-medium.asc"      4
bad_download huge-file        "$T/junk-huge.asc"        4
bad_download empty-file       "$T/empty.asc"            4
reset; FAKE_NET_FAIL=1; export FAKE_NET_FAIL
out=$(add --yes </dev/null 2>&1); rc=$?
check download-network-failure-exit 5 "$rc"
check_has download-network-failure-says "$out" 'could not download'
check download-network-failure-no-files 0 "$(nfiles)"

# ---- 2. the normal install ----------------------------------------------------

reset
out=$(add --yes </dev/null 2>&1); rc=$?
check install-exit 0 "$rc"
check_has install-done "$out" '^Done\. Google Chrome is installed'
check install-three-files 3 "$(nfiles)"
check install-apt-order \
  'apt-get update|apt-cache policy google-chrome-stable|apt-get install -y --no-install-recommends google-chrome-stable|' \
  "$(applog)"
check install-key-downloaded-once "wget --quiet --tries=3 --timeout=30 --output-document=$T/tmp/personal-os-chrome." \
  "$(sed 's/\(output-document=[^ ]*personal-os-chrome\.\)[^/]*\/key\.asc.*/\1/' "$FAKE_NETLOG" | head -n 1 | sed 's/^wget //; s/^/wget /')"
check install-key-url-only "1" "$(grep -c 'https://dl.google.com/linux/linux_signing_key.pub$' "$FAKE_NETLOG")"
check install-net-one-call 1 "$(wc -l < "$FAKE_NETLOG" | tr -d ' ')"
check install-temp-folder-removed 0 "$(find "$T/tmp" -mindepth 1 | wc -l | tr -d ' ')"

# what was written
summary=$(gpgt --show-keys --with-colons --fingerprint "$KEYFILE" 2>/dev/null | awk -F: '$1=="pub"{p++} $1=="sec"{s++} $1=="fpr"&&!f{f=$10} END{printf "%d %d %s", p, s, f}')
check install-key-file-holds-only-the-pinned-key "1 0 $FPR_A" "$summary"
check install-key-file-is-binary 0 "$(grep -c 'BEGIN PGP' "$KEYFILE")"
check install-source-uri 1 "$(grep -cFx 'URIs: https://dl.google.com/linux/chrome-stable/deb/' "$SRCFILE")"
check install-source-signed-by 1 "$(grep -cFx 'Signed-By: /usr/share/keyrings/google-chrome.gpg' "$SRCFILE")"
check install-source-types 1 "$(grep -cFx 'Types: deb' "$SRCFILE")"
check install-source-amd64 1 "$(grep -cFx 'Architectures: amd64' "$SRCFILE")"
check install-source-no-trusted 0 "$(grep -ci 'trusted' "$SRCFILE")"
check install-rule-pattern 1 "$(grep -cFx '        "origin=Google LLC,codename=stable,label=Google";' "$RULEFILE")"
check install-rule-one-pattern 1 "$(grep -c 'origin=' "$RULEFILE")"
check install-modes "644 644 644" "$(stat -c %a "$KEYFILE" "$SRCFILE" "$RULEFILE" | tr '\n' ' ' | sed 's/ $//')"
check install-no-leftover-new-files 0 "$(find "$R" -name '*.new.*' | wc -l | tr -d ' ')"
check_lacks install-no-secret-in-output "$out" 'BEGIN PGP'

# running it again is harmless and changes nothing
cp "$SRCFILE" "$T/src.1"; cp "$RULEFILE" "$T/rule.1"; cp "$KEYFILE" "$T/key.1"
out=$(add --yes </dev/null 2>&1); rc=$?
check rerun-exit 0 "$rc"
check rerun-same-source "same" "$(cmp -s "$SRCFILE" "$T/src.1" && echo same || echo different)"
check rerun-same-rule "same" "$(cmp -s "$RULEFILE" "$T/rule.1" && echo same || echo different)"
check rerun-same-key "same" "$(cmp -s "$KEYFILE" "$T/key.1" && echo same || echo different)"

# --no-auto-update: no update rule, and a rule from an earlier run goes away
reset
out=$(add --yes --no-auto-update </dev/null 2>&1); rc=$?
check noauto-exit 0 "$rc"
check noauto-no-rule "no" "$([ -e "$RULEFILE" ] && echo yes || echo no)"
check_has noauto-says-by-hand "$out" 'update by hand:.*--only-upgrade google-chrome-stable'
out=$(add --yes </dev/null 2>&1)
check noauto-then-auto-has-rule yes "$([ -e "$RULEFILE" ] && echo yes || echo no)"
out=$(add --yes --no-auto-update </dev/null 2>&1)
check noauto-removes-old-rule no "$([ -e "$RULEFILE" ] && echo yes || echo no)"

# ---- 3. asking first ----------------------------------------------------------

reset; SUT=$ADD
out=$(printf 'n\n' | add 2>&1); rc=$?
check ask-no-exit 7 "$rc"
check_has ask-shows-pinned-fingerprint "$out" 'EB4C 1BFD 4F04 2F6D DDCC EC91 7721 F63B D38B 4796'
check_has ask-explains-trust "$out" 'come from Google, not from the system'"'"'s own package'
check_has ask-says-how-to-undo "$out" 'personal-os-add-chrome --remove'
check_has ask-asks "$out" 'Go ahead\? \[y/N\]'
check ask-no-changes 0 "$(nfiles)"
reset
out=$(add </dev/null 2>&1); rc=$?
check ask-end-of-input-is-no 7 "$rc"
check ask-end-of-input-no-changes 0 "$(nfiles)"
reset
out=$(printf 'maybe\n' | add 2>&1); rc=$?
check ask-other-answer-is-no 7 "$rc"
reset
out=$(printf 'y\n' | add 2>&1); rc=$?
check ask-y-goes-ahead 0 "$rc"
check ask-y-three-files 3 "$(nfiles)"
reset
out=$(printf 'yes\n' | add 2>&1); rc=$?
check ask-yes-goes-ahead 0 "$rc"
reset
out=$(printf 'n\n' | add 2>&1)
check_lacks ask-not-live-no-live-warning "$out" 'live session'
reset
printf 'BOOT_IMAGE=/live/vmlinuz boot=live components quiet\n' > "$T/cmdline"
PERSONAL_OS_CMDLINE=$T/cmdline; export PERSONAL_OS_CMDLINE
out=$(printf 'n\n' | add 2>&1)
check_has ask-live-warns "$out" 'This is the live session'

# ---- 4. things that stop it before anything is changed --------------------------

reset; UIDX=1000
out=$(add --yes </dev/null 2>&1); rc=$?
check notroot-exit 6 "$rc"
check_has notroot-says-sudo "$out" 'sudo personal-os-add-chrome'
check notroot-no-files 0 "$(nfiles)"
check notroot-no-apt "no" "$(has_log 'apt-get')"
reset; FAKE_ARCH=arm64; export FAKE_ARCH
out=$(add --yes </dev/null 2>&1); rc=$?
check arch-exit 3 "$rc"
check_has arch-says-why "$out" "64-bit PCs \(amd64\) only"
check arch-no-files 0 "$(nfiles)"
reset
mv "$T/bin/apt-get" "$T/apt-get.away"
out=$(add --yes </dev/null 2>&1); rc=$?
mv "$T/apt-get.away" "$T/bin/apt-get"
check noapt-exit 3 "$rc"
reset; PERSONAL_OS_CHROME_MIN_KB=999999999999; export PERSONAL_OS_CHROME_MIN_KB
out=$(add --yes </dev/null 2>&1); rc=$?
check space-exit 5 "$rc"
check_has space-says-why "$out" 'not enough free space'
check space-no-files 0 "$(nfiles)"
reset
check usage-unknown-option-exit 2 "$(add --frobnicate </dev/null >/dev/null 2>&1; echo $?)"
check usage-check-and-remove-exit 2 "$(add --check --remove </dev/null >/dev/null 2>&1; echo $?)"
out=$(add --help 2>&1); rc=$?
check help-exit 0 "$rc"
check_has help-text "$out" 'Usage: sudo personal-os-add-chrome'

# ---- 5. helper programs (wget and gpg are not in the base image) -------------

reset
rm -f "$FAKE_HELPERS/wget" "$FAKE_HELPERS/gpg"
out=$(add --yes </dev/null 2>&1); rc=$?
check helpers-both-exit 0 "$rc"
check helpers-both-apt-order \
  'apt-get update|apt-get install -y --no-install-recommends wget gpg|apt-get update|apt-cache policy google-chrome-stable|apt-get install -y --no-install-recommends google-chrome-stable|' \
  "$(applog)"
check helpers-both-now-present "yes yes" "$([ -e "$FAKE_HELPERS/wget" ] && echo yes) $([ -e "$FAKE_HELPERS/gpg" ] && echo yes)"
reset
rm -f "$FAKE_HELPERS/gpg"
out=$(add --yes </dev/null 2>&1); rc=$?
check helpers-gpg-only-exit 0 "$rc"
check helpers-gpg-only "yes" "$(has_log 'install -y --no-install-recommends gpg$')"
check helpers-gpg-only-no-wget "no" "$(has_log 'recommends wget')"
reset
rm -f "$FAKE_HELPERS/wget" "$FAKE_HELPERS/gpg"; FAKE_FAIL_HELPERS=1; export FAKE_FAIL_HELPERS
out=$(add --yes </dev/null 2>&1); rc=$?
check helpers-fail-exit 5 "$rc"
check helpers-fail-no-files 0 "$(nfiles)"
reset
rm -f "$FAKE_HELPERS/wget"; ln -sf "$FAKE_STAND/curl" "$FAKE_HELPERS/curl"
out=$(add --yes </dev/null 2>&1); rc=$?
check curl-only-exit 0 "$rc"
check curl-only-no-wget-install "no" "$(has_log 'wget')"
check curl-only-https-only "1" "$(grep -c -- "--proto =https --tlsv1.2" "$FAKE_NETLOG")"
check_lacks curl-only-no-insecure "$(cat "$FAKE_NETLOG")" '--insecure| -k '

# ---- 6. failures after the source was written are undone -----------------------

undone() { # name  (the scenario was just run and left $rc and $out)
  check "$1-exit" 5 "$rc"
  check "$1-files-removed" 0 "$(nfiles)"
  check "$1-chrome-not-installed" "no" "$([ -e "$FAKE_STATE/chrome" ] && echo yes || echo no)"
}
reset; FAKE_FAIL_UPDATE=1; export FAKE_FAIL_UPDATE
out=$(add --yes </dev/null 2>&1); rc=$?
undone update-fails
check_has update-fails-says "$out" 'were removed again'
check update-fails-no-install "no" "$(has_log 'install .*google-chrome-stable')"
reset; FAKE_NO_CANDIDATE=1; export FAKE_NO_CANDIDATE
out=$(add --yes </dev/null 2>&1); rc=$?
undone no-candidate
check_has no-candidate-says "$out" 'does not offer google-chrome-stable'
reset; FAKE_POLICY_SOURCE='http://example.invalid/debian trixie/main amd64 Packages'; export FAKE_POLICY_SOURCE
out=$(add --yes </dev/null 2>&1); rc=$?
undone candidate-from-elsewhere
reset; FAKE_FAIL_INSTALL=1; export FAKE_FAIL_INSTALL
out=$(add --yes </dev/null 2>&1); rc=$?
undone install-fails
check_has install-fails-says "$out" 'the install of google-chrome-stable failed'
# each step that reaches out is tried twice before the program gives up, with a pause in between; nothing waits when all is well
count_log() { grep -c -- "$1" "$FAKE_LOG"; }
reset; FAKE_FAIL_UPDATE=1; export FAKE_FAIL_UPDATE
out=$(add --yes </dev/null 2>&1); rc=$?
check update-fails-was-tried-twice "5|1" "$rc|$(count_log '^sleep 15$')"
check_has update-fails-says-it-tried-again "$out" 'that did not finish; trying once more in a moment'
reset; FAKE_FAIL_INSTALL=1; export FAKE_FAIL_INSTALL
out=$(add --yes </dev/null 2>&1); rc=$?
check install-fails-was-tried-twice "5|2|1" "$rc|$(count_log '^apt-get install -y --no-install-recommends google-chrome-stable$')|$(count_log '^sleep 15$')"
reset; FAKE_NET_FAIL=1; export FAKE_NET_FAIL
out=$(add --yes </dev/null 2>&1); rc=$?
check key-download-fails-was-tried-twice "5|2|1|0" "$rc|$(grep -c . "$FAKE_NETLOG")|$(count_log '^sleep 15$')|$(nfiles)"
# a step that breaks off once (a connection that was reset) is tried again, and Chrome is set up
reset; FAKE_FAIL_UPDATE=once; export FAKE_FAIL_UPDATE
out=$(add --yes </dev/null 2>&1); rc=$?
check update-breaks-off-once "0|yes" "$rc|$([ -e "$FAKE_STATE/chrome" ] && echo yes || echo no)"
check update-breaks-off-once-waits-once 1 "$(count_log '^sleep 15$')"
check_has update-breaks-off-once-says-so "$out" 'that did not finish; trying once more in a moment'
check update-breaks-off-once-keeps-the-source yes "$([ -s "$SRCFILE" ] && echo yes || echo no)"
reset; FAKE_FAIL_INSTALL=once; export FAKE_FAIL_INSTALL
out=$(add --yes </dev/null 2>&1); rc=$?
check install-breaks-off-once "0|yes" "$rc|$([ -e "$FAKE_STATE/chrome" ] && echo yes || echo no)"
check install-breaks-off-once-is-tried-again "2|1" "$(count_log '^apt-get install -y --no-install-recommends google-chrome-stable$')|$(count_log '^sleep 15$')"
reset; FAKE_NET_FAIL=once; export FAKE_NET_FAIL
out=$(add --yes </dev/null 2>&1); rc=$?
check key-download-breaks-off-once "0|yes" "$rc|$([ -e "$FAKE_STATE/chrome" ] && echo yes || echo no)"
check key-download-breaks-off-once-is-tried-again "2|1" "$(grep -c . "$FAKE_NETLOG")|$(count_log '^sleep 15$')"
reset; rm -f "$FAKE_HELPERS/wget"; FAKE_FAIL_HELPERS=once; export FAKE_FAIL_HELPERS
out=$(add --yes </dev/null 2>&1); rc=$?
check fetcher-install-breaks-off-once "0|yes" "$rc|$([ -e "$FAKE_STATE/chrome" ] && echo yes || echo no)"
check fetcher-install-breaks-off-once-is-tried-again "2|1" "$(count_log '^apt-get install -y --no-install-recommends wget$')|$(count_log '^sleep 15$')"
# a key that is not the expected one is not fetched a second time
reset; FAKE_KEY=$T/keyB.asc; export FAKE_KEY
out=$(add --yes </dev/null 2>&1); rc=$?
check wrong-key-is-not-fetched-again "1|0" "$(grep -c . "$FAKE_NETLOG")|$(count_log '^sleep')"
reset
out=$(add --yes </dev/null 2>&1); rc=$?
check all-well-no-pause "0|0|0" "$rc|$(count_log '^sleep')|$(printf '%s\n' "$out" | grep -c 'trying once more')"

# files that were there before come back exactly as they were
reset
mkdir -p "$R/usr/share/keyrings" "$R/etc/apt/sources.list.d"
printf 'OLD KEY\n' > "$KEYFILE"
printf 'OLD SOURCE\n' > "$SRCFILE"
FAKE_FAIL_UPDATE=1; export FAKE_FAIL_UPDATE
out=$(add --yes </dev/null 2>&1); rc=$?
check restore-exit 5 "$rc"
check restore-key "OLD KEY" "$(cat "$KEYFILE")"
check restore-source "OLD SOURCE" "$(cat "$SRCFILE")"
check restore-nothing-else 2 "$(nfiles)"

# once Chrome is installed, a problem with the update rule must not take the
# source and key away from it
reset; FAKE_BREAK_CONF=1; export FAKE_BREAK_CONF
out=$(add --yes </dev/null 2>&1); rc=$?
check late-failure-exit 5 "$rc"
check late-failure-chrome-stays "yes" "$([ -e "$FAKE_STATE/chrome" ] && echo yes || echo no)"
check late-failure-source-and-key-stay "yes yes" "$([ -f "$SRCFILE" ] && echo yes) $([ -f "$KEYFILE" ] && echo yes)"

# ---- 7. --check ----------------------------------------------------------------

reset
before=$(listing)
out=$(add --check </dev/null 2>&1); rc=$?
check check-empty-exit 0 "$rc"
check_has check-empty-says "$out" 'not set up on this computer'
check check-empty-changes-nothing "$before" "$(listing)"

reset; add --yes </dev/null >/dev/null 2>&1
before=$(listing); sums=$(cat "$KEYFILE" "$SRCFILE" "$RULEFILE" | cksum)
out=$(add --check </dev/null 2>&1); rc=$?
check check-good-exit 0 "$rc"
check_has check-good-summary "$out" '^summary: 7 passed, 0 failed, 0 warnings'
for id in PACKAGE SOURCE SIGNEDBY SIGNATURE KEY UPDATES VERSION; do
  check_has "check-good-$id" "$out" "^PASS +$id "
done
check check-good-changes-nothing "$before $sums" "$(listing) $(cat "$KEYFILE" "$SRCFILE" "$RULEFILE" | cksum)"
UIDX=1000
out=$(add --check </dev/null 2>&1); rc=$?
check check-needs-no-root 0 "$rc"
check_has check-needs-no-root-summary "$out" '^summary: 7 passed'
UIDX=0

# something wrong: FAIL and exit 1
broken() { # name regex  (the scenario sets things up; this runs --check)
  out=$(add --check </dev/null 2>&1); rc=$?
  check "check-$1-exit" 1 "$rc"
  check_has "check-$1" "$out" "$2"
}
reset; add --yes </dev/null >/dev/null 2>&1; cp "$T/keyB.asc" "$T/keyB.copy"
gpgt --export "$FPR_B" > "$KEYFILE"
broken other-key-in-keyring '^FAIL +KEY '
reset; add --yes </dev/null >/dev/null 2>&1; rm -f "$KEYFILE"
broken key-missing '^FAIL +KEY .*missing'
reset; add --yes </dev/null >/dev/null 2>&1; printf 'Trusted: yes\n' >> "$SRCFILE"
broken trusted-yes '^FAIL +SIGNATURE '
reset; add --yes </dev/null >/dev/null 2>&1; sed -i 's#^URIs:.*#URIs: https://example.invalid/chrome/#' "$SRCFILE"
broken other-host '^FAIL +SOURCE .*example.invalid'
reset; add --yes </dev/null >/dev/null 2>&1; sed -i 's#^Signed-By:.*#Signed-By: /etc/apt/trusted.gpg#' "$SRCFILE"
broken other-signed-by '^FAIL +SIGNEDBY '
reset; add --yes </dev/null >/dev/null 2>&1; sed -i '/^Signed-By:/d' "$SRCFILE"
broken no-signed-by '^FAIL +SIGNEDBY '
reset; add --yes </dev/null >/dev/null 2>&1; rm -f "$SRCFILE"
broken source-missing '^FAIL +SOURCE .*missing'

# worth a look, not broken: WARN and exit 0
notice() { # name regex
  out=$(add --check </dev/null 2>&1); rc=$?
  check "check-$1-exit" 0 "$rc"
  check_has "check-$1" "$out" "$2"
}
reset; add --yes </dev/null >/dev/null 2>&1; rm -f "$RULEFILE"
notice no-update-rule '^WARN +UPDATES .*sudo apt-get update'
reset; add --yes </dev/null >/dev/null 2>&1; FAKE_CANDIDATE=159.0.1-1; export FAKE_CANDIDATE
notice newer-version '^WARN +VERSION .*159\.0\.1-1'
reset; add --yes </dev/null >/dev/null 2>&1
printf 'deb [arch=amd64] http://dl.google.com/linux/chrome/deb/ stable main\n' > "$R/etc/apt/sources.list.d/google-chrome.list"
notice old-style-source '^WARN +SOURCE .*google-chrome\.list'
reset; add --yes </dev/null >/dev/null 2>&1; rm -f "$FAKE_HELPERS/gpg"
notice no-gpg '^WARN +KEY .*gpg is not installed'
reset; add --yes </dev/null >/dev/null 2>&1; rm -f "$FAKE_STATE/chrome"
notice leftovers-without-chrome '^WARN +PACKAGE .*not installed'

# ---- 8. --remove ---------------------------------------------------------------

reset; add --yes </dev/null >/dev/null 2>&1; : > "$FAKE_LOG"
out=$(add --remove --yes </dev/null 2>&1); rc=$?
check remove-exit 0 "$rc"
check remove-files-gone 0 "$(nfiles)"
check remove-chrome-gone no "$([ -e "$FAKE_STATE/chrome" ] && echo yes || echo no)"
check remove-apt-order 'apt-get purge -y google-chrome-stable|apt-get update|' "$(applog)"
check_has remove-done "$out" '^Done\. Chrome, Google.s source and key are gone'
reset
out=$(add --remove --yes </dev/null 2>&1); rc=$?
check remove-nothing-exit 0 "$rc"
check_has remove-nothing-says "$out" '^Nothing to remove'
check remove-nothing-no-apt "no" "$(has_log 'apt-get')"
reset; add --yes </dev/null >/dev/null 2>&1; UIDX=1000
out=$(add --remove --yes </dev/null 2>&1); rc=$?
check remove-notroot-exit 6 "$rc"
check_has remove-notroot-says-sudo "$out" 'sudo personal-os-add-chrome --remove'
check remove-notroot-keeps-files 3 "$(nfiles)"
UIDX=0
out=$(printf 'n\n' | add --remove 2>&1); rc=$?
check remove-no-exit 7 "$rc"
check remove-no-keeps-files 3 "$(nfiles)"
FAKE_FAIL_PURGE=1; export FAKE_FAIL_PURGE
out=$(add --remove --yes </dev/null 2>&1); rc=$?
check remove-purge-fails-exit 5 "$rc"
check remove-purge-fails-keeps-files 3 "$(nfiles)"
unset FAKE_FAIL_PURGE
# only the configuration is left (Chrome itself was removed another way)
rm -f "$FAKE_STATE/chrome"; : > "$FAKE_LOG"
out=$(add --remove --yes </dev/null 2>&1); rc=$?
check remove-leftovers-exit 0 "$rc"
check remove-leftovers-gone 0 "$(nfiles)"
check remove-leftovers-no-purge "no" "$(has_log 'purge')"

# ---- 9. what the program must never do (read from its text) ---------------------

text=$(cat "$ADD")
check_lacks never-skips-certificate-check "$text" 'no-check-certificate|--insecure|curl .* -k '
check_lacks never-uses-apt-key "$text" 'apt-key|trusted\.gpg'
check_lacks never-allows-unsigned "$text" '[Aa]llow-?[Uu]nauthenticated|[Aa]llow-?[Ii]nsecure'
check_lacks never-pipes-into-a-shell "$text" '\| *(sh|bash)( |$)'
check_lacks never-uses-eval "$text" '(^|[;&| ])eval '
check_has always-limits-the-source-to-the-key "$text" '^Signed-By: \$KEYRING$'
check_has always-keeps-recommends-out "$text" 'install -y --no-install-recommends "\$PKG"'

# ---- 10. each safeguard really is what stops the bad outcome --------------------
# For each safeguard: break it in a copy of the program and expect the scenario
# to end differently from the real program.

oc_wrongkey() { reset; SUT=$1; out=$(add --yes </dev/null 2>&1); rc=$?; echo "rc=$rc files=$(nfiles)"; }
oc_secret()   { reset; SUT=$1; FAKE_KEY=$T/keyA-with-secret.asc; export FAKE_KEY; out=$(add --yes </dev/null 2>&1); rc=$?; echo "rc=$rc files=$(nfiles)"; }
oc_update()   { reset; SUT=$1; FAKE_FAIL_UPDATE=1; export FAKE_FAIL_UPDATE; out=$(add --yes </dev/null 2>&1); rc=$?; echo "rc=$rc files=$(nfiles)"; }
oc_recs()     { reset; SUT=$1; out=$(add --yes </dev/null 2>&1); echo "recs=$(grep -c -- '--no-install-recommends' "$FAKE_LOG")"; }
oc_ask()      { reset; SUT=$1; out=$(printf 'n\n' | add 2>&1); rc=$?; echo "rc=$rc files=$(nfiles)"; }
oc_signedby() { reset; SUT=$1; out=$(add --yes </dev/null 2>&1); echo "signedby=$(grep -c '^Signed-By: ' "$SRCFILE") trusted=$(grep -ci trusted "$SRCFILE")"; }
oc_late()     { reset; SUT=$1; FAKE_BREAK_CONF=1; export FAKE_BREAK_CONF; out=$(add --yes </dev/null 2>&1); echo "rc=$? keep=$([ -f "$SRCFILE" ] && [ -f "$KEYFILE" ] && echo yes || echo no)"; }

mutant() { # name  scenario  sed-expression  base-script
  _real=$("$2" "$4")
  sed "$3" "$4" > "$T/mutant"
  if cmp -s "$T/mutant" "$4"; then
    FAIL=$((FAIL + 1)); printf 'FAIL mutant-%s\n  the sed expression changed nothing: %s\n' "$1" "$3"
    return
  fi
  _broken=$("$2" "$T/mutant")
  if [ "$_real" != "$_broken" ]; then
    PASS=$((PASS + 1))
  else
    FAIL=$((FAIL + 1)); printf 'FAIL mutant-%s\n  breaking the safeguard made no difference: %s\n' "$1" "$_real"
  fi
}

check mutant-baseline-wrongkey   "rc=4 files=0"        "$(oc_wrongkey "$ADD")"
check mutant-baseline-secret     "rc=4 files=0"        "$(oc_secret "$GOOD")"
check mutant-baseline-update     "rc=5 files=0"        "$(oc_update "$GOOD")"
check mutant-baseline-recs       "recs=1"              "$(oc_recs "$GOOD")"
check mutant-baseline-ask        "rc=7 files=0"        "$(oc_ask "$GOOD")"
check mutant-baseline-signedby   "signedby=1 trusted=0" "$(oc_signedby "$GOOD")"
check mutant-baseline-late       "rc=5 keep=yes"       "$(oc_late "$GOOD")"

mutant skip-fingerprint-check oc_wrongkey 's/key_is_pinned "\$WORK\/key.asc" ||/true ||/; s/key_is_pinned "\$WORK\/keyring.gpg" ||/true ||/' "$ADD"
mutant no-rollback            oc_update   's/^      rm -f "\$_dest"$/      :/' "$GOOD"
mutant allow-recommends       oc_recs     's/--no-install-recommends//g' "$GOOD"
mutant never-ask              oc_ask      's/^  confirm || die 7.*$/  :/; s/^  confirm || die 7.*$//' "$GOOD"
mutant no-signed-by           oc_signedby '/^Signed-By: \$KEYRING$/d' "$GOOD"
mutant trusted-yes            oc_signedby 's/^Signed-By: \$KEYRING$/Signed-By: $KEYRING\nTrusted: yes/' "$GOOD"
mutant no-point-of-no-return  oc_late     '/a failure there must not take/{n;s/NTOUCH=0/:/;}' "$GOOD"

printf '%s passed, %s failed\n' "$PASS" "$FAIL"
[ "$FAIL" -eq 0 ]
