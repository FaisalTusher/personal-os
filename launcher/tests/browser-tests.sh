#!/bin/sh
# Tests for personal-os-browser (which web browser starts, the offer to add Chrome, adding it) and for
# personal-os-browser-install (the administrator's side). Needs POSIX sh, python3 and openssl.
#
# Nothing here touches the network or the real system: the browsers, apt-get, dpkg-query, pgrep, pkexec, the
# program that adds Chrome and the window program are stand-ins that write down what they were asked, and every
# file goes into a made-up root folder. openssl and python3 are the real ones, because the packed add-on is the
# point: it is taken apart again here and its signature is checked.
# shellcheck disable=SC2016  # single-quoted text below is program code on purpose
set -u

HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)
BROWSER=$HERE/../bin/personal-os-browser
INSTALL=$HERE/../bin/personal-os-browser-install
START_FILE=$REPO/image/config/includes.chroot/etc/chromium.d/personal-os-windows
ADDON=$REPO/image/config/includes.chroot/usr/share/chromium/extensions/personal-os-platform
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT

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
    printf 'FAIL %s\n  wanted a match for: %s\n  in: %s\n' "$1" "$3" "$2"
  fi
}
check_lacks() { # name text regex
  if printf '%s\n' "$2" | grep -Eq -- "$3"; then
    FAIL=$((FAIL + 1))
    printf 'FAIL %s\n  did not want a match for: %s\n  in: %s\n' "$1" "$3" "$2"
  else
    PASS=$((PASS + 1))
  fi
}

command -v python3 >/dev/null 2>&1 || { echo "these tests need python3"; exit 1; }
command -v openssl >/dev/null 2>&1 || { echo "these tests need openssl"; exit 1; }

UA='--user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36'
CHROME_VERSION=143.0.7499.109-1

# ---- a made-up world --------------------------------------------------------------------------------------------------
# $R is the root folder, $B the folder of the stand-ins (first in PATH), $W the work folder of one test.
world() {
  rm -rf "$T/w"
  W=$T/w
  R=$W/root
  B=$W/bin
  mkdir -p "$R/usr/bin" "$R/etc/chromium.d" "$R/proc/net" "$R/usr/share/chromium/extensions" "$B" "$W/cfg"
  cp "$START_FILE" "$R/etc/chromium.d/personal-os-windows"
  cp -R "$ADDON" "$R/usr/share/chromium/extensions/personal-os-platform"
  : > "$W/dpkg.db"
  : > "$W/apt.log"
  : > "$W/settings.log"
  : > "$W/pkexec.log"
  : > "$W/addchrome.log"
  : > "$W/notify.log"
  printf 'Iface\tDestination\tGateway\tFlags\tRefCnt\tUse\tMetric\tMask\tMTU\tWindow\tIRTT\neth0\t00000000\t0102A8C0\t0003\t0\t0\t100\t00000000\t0\t0\t0\n' > "$R/proc/net/route"
  printf 'quiet splash\n' > "$R/proc/cmdline"

  # a browser: it writes its words, one on each line, and ends with the status in FAKE_BROWSER_STATUS
  cat > "$B/fake-browser" <<'MADEUP'
#!/bin/sh
for a in "$@"; do printf 'WORD[%s]\n' "$a"; done
exit "${FAKE_BROWSER_STATUS:-0}"
MADEUP
  # dpkg-query for the lines "NAME STATUS VERSION" in $W/dpkg.db
  cat > "$B/dpkg-query" <<'MADEUP'
#!/bin/sh
fmt=; pat=
while [ $# -gt 0 ]; do
  case $1 in -W) ;; -f=*) fmt=${1#-f=} ;; *) pat=$1 ;; esac
  shift
done
found=1
while read -r name status version; do
  case $name in $pat) ;; *) continue ;; esac
  out=$(printf '%s' "$fmt" | sed -e "s/\${Package}/$name/g" -e "s/\${db:Status-Status}/$status/g" -e "s/\${Version}/$version/g")
  # shellcheck disable=SC2059
  printf "$out"
  found=0
done < "${DPKG_DB:?}"
exit $found
MADEUP
  # apt-get purge takes the names out of the list; FAKE_APT_STATUS makes it fail
  cat > "$B/apt-get" <<'MADEUP'
#!/bin/sh
echo "apt-get $*" >> "${W_LOG:?}/apt.log"
[ "${FAKE_APT_STATUS:-0}" = 0 ] || exit "$FAKE_APT_STATUS"
if [ "$1" = purge ]; then
  shift
  for n in "$@"; do
    case $n in -*) continue ;; esac
    grep -v "^$n " "$DPKG_DB" > "$DPKG_DB.new"; mv "$DPKG_DB.new" "$DPKG_DB"
  done
fi
exit 0
MADEUP
  # pgrep: a browser is open while the number in $W/browser-open is more than 0 (each question takes one off)
  cat > "$B/pgrep" <<'MADEUP'
#!/bin/sh
f=${W_LOG:?}/browser-open
[ -s "$f" ] || exit 1
n=$(cat "$f")
[ "$n" -gt 0 ] || exit 1
echo $((n - 1)) > "$f"
exit 0
MADEUP
  # the program that adds Chrome: it writes down its words, and puts a Chrome in place (unless told not to)
  cat > "$B/add-chrome" <<'MADEUP'
#!/bin/sh
echo "add-chrome $*" >> "${W_LOG:?}/addchrome.log"
if [ "${FAKE_ADDCHROME_STATUS:-0}" != 0 ]; then
  echo "personal-os-add-chrome: made-up trouble" >&2
  exit "$FAKE_ADDCHROME_STATUS"
fi
if [ "${FAKE_ADDCHROME_NOINSTALL:-0}" != 1 ]; then
  cp "${W_LOG}/bin/fake-browser" "${FAKE_ROOT:?}/usr/bin/google-chrome-stable"
  echo "google-chrome-stable installed 143.0.7499.109-1" >> "$DPKG_DB"
fi
exit 0
MADEUP
  # the window program: it writes down its words; "ask" answers with the next number of $W/answers (0 when none is
  # left), "busy" waits until it is ended
  cat > "$B/settings" <<'MADEUP'
#!/bin/sh
log=${W_LOG:?}/settings.log
{ printf 'settings'; for a in "$@"; do printf ' [%s]' "$a"; done; echo; } >> "$log"
case $1 in
  ask)
    f=${W_LOG}/answers
    if [ -s "$f" ]; then
      a=$(sed -n '1p' "$f"); sed '1d' "$f" > "$f.new"; mv "$f.new" "$f"
      exit "$a"
    fi
    exit 0 ;;
  busy)
    echo busy-shown >> "${W_LOG}/events.log"
    trap 'echo busy-ended >> "$log"; exit 0' TERM
    sleep 30 &
    wait $! ;;
esac
exit 0
MADEUP
  # pkexec runs what it is given, as it is (the real one asks for the password first)
  cat > "$B/pkexec" <<'MADEUP'
#!/bin/sh
echo "pkexec $*" >> "${W_LOG:?}/pkexec.log"
exec "$@"
MADEUP
  # the administrator's program: status from $W/installer-status; on success a Chrome is there
  cat > "$B/installer" <<'MADEUP'
#!/bin/sh
echo "installer" >> "${W_LOG:?}/pkexec.log"
echo "installer-started" >> "${W_LOG}/events.log"
echo "personal-os-browser-install-started"
sleep 2
s=0
[ -s "${W_LOG}/installer-status" ] && s=$(cat "${W_LOG}/installer-status")
if [ "$s" != 0 ]; then
  echo "== adding Google Chrome"
  echo "personal-os-add-chrome: made-up trouble with the download"
  echo "personal-os-browser-install: Google Chrome was not added; the old browser stays"
  exit "$s"
fi
cp "${W_LOG}/bin/fake-browser" "${FAKE_ROOT:?}/usr/bin/google-chrome-stable"
echo "google-chrome-stable installed 143.0.7499.109-1" >> "$DPKG_DB"
exit 0
MADEUP
  cat > "$B/notify-send" <<'MADEUP'
#!/bin/sh
echo "notify-send $*" >> "${W_LOG:?}/notify.log"
MADEUP
  # the two programs that lower the priority of a running program: they write down how they were asked
  for _prio in renice ionice; do
    printf '#!/bin/sh\necho "%s $*" >> "${W_LOG:?}/priority.log"\n' "$_prio" > "$B/$_prio"
  done
  chmod +x "$B"/*
  W_LOG=$W
  DPKG_DB=$W/dpkg.db
  FAKE_ROOT=$R
  export W_LOG DPKG_DB FAKE_ROOT
}

with_chrome() {
  cp "$B/fake-browser" "$R/usr/bin/google-chrome-stable"
  echo "google-chrome-stable installed $CHROME_VERSION" >> "$DPKG_DB"
}
with_chromium() {
  cp "$B/fake-browser" "$R/usr/bin/chromium"
  printf 'chromium installed 140.0.1-1\nchromium-common installed 140.0.1-1\nchromium-sandbox installed 140.0.1-1\nchromium-l10n installed 140.0.1-1\n' >> "$DPKG_DB"
}

# run PROGRAM WORDS...: with the made-up world, no window; prints the program's output (without its last newline), "|", the status
run_plain() {
  _p=$1; shift
  _o=$( unset WAYLAND_DISPLAY DISPLAY
    PATH=$B:$PATH PERSONAL_OS_ROOT=$R XDG_CONFIG_HOME=$W/cfg PERSONAL_OS_SETTINGS=$B/settings PERSONAL_OS_PKEXEC=$B/pkexec \
      PERSONAL_OS_INSTALLER=$B/installer PERSONAL_OS_OFFER_DELAY=0 PERSONAL_OS_NETWORK_WAIT=0 PERSONAL_OS_NOW=1000000 \
      "$_p" "$@" 2>&1 )
  _s=$?
  printf '%s|%s' "$_o" "$_s"
}
# the same, with a screen
run_window() {
  _p=$1; shift
  _o=$( unset DISPLAY
    WAYLAND_DISPLAY=wayland-test PATH=$B:$PATH PERSONAL_OS_ROOT=$R XDG_CONFIG_HOME=$W/cfg PERSONAL_OS_SETTINGS=$B/settings \
      PERSONAL_OS_PKEXEC=$B/pkexec PERSONAL_OS_INSTALLER=$B/installer PERSONAL_OS_OFFER_DELAY=0 PERSONAL_OS_NETWORK_WAIT=0 \
      PERSONAL_OS_NOW=1000000 "$_p" "$@" 2>&1 )
  _s=$?
  printf '%s|%s' "$_o" "$_s"
}
settings_log() { cat "$W/settings.log"; }
asked() { grep -c '^settings \[ask\]' "$W/settings.log"; }

# ============================================================================================================
# personal-os-browser: which browser starts
# ============================================================================================================

world; with_chrome; with_chromium
check which-chrome-first "chrome|0" "$(run_plain "$BROWSER" --which | tr -d '\n')"
rm "$R/usr/bin/google-chrome-stable"
check which-chromium "chromium|0" "$(run_plain "$BROWSER" --which | tr -d '\n')"
rm "$R/usr/bin/chromium"
check which-none "none|0" "$(run_plain "$BROWSER" --which | tr -d '\n')"
out=$(run_plain "$BROWSER" --which now); check which-takes-nothing-after-it "2" "${out##*|}"
check_has which-takes-nothing-says "$out" '--which takes nothing'

# Chrome: its own words first, then the line that names the kind of computer, then the person's words
world; with_chrome
check chrome-words "WORD[--no-first-run]
WORD[--no-default-browser-check]
WORD[--ozone-platform-hint=auto]
WORD[$UA]
WORD[https://example.org/a b]
WORD[--new-window]|0" "$(run_plain "$BROWSER" 'https://example.org/a b' --new-window)"
check chrome-no-words "WORD[--no-first-run]
WORD[--no-default-browser-check]
WORD[--ozone-platform-hint=auto]
WORD[$UA]|0" "$(run_plain "$BROWSER")"
# a line of the person's own comes after ours, and the last one wins
check chrome-own-user-agent-comes-after "WORD[$UA]
WORD[--user-agent=mine]" "$(run_plain "$BROWSER" --user-agent=mine | sed -n '/--user-agent/p;' | sed 's/|0$//')"
# awkward words arrive as they are
out=$(run_plain "$BROWSER" 'a b' '*' "it's" '$HOME' '' | sed 's/|[0-9]*$//' | sed -n '/^WORD\[\(a b\|\*\|it.s\|\$HOME\|\)\]/p')
check chrome-awkward-words "WORD[a b]
WORD[*]
WORD[it's]
WORD[\$HOME]
WORD[]" "$out"
out=$(FAKE_BROWSER_STATUS=7 run_plain "$BROWSER"); check chrome-the-status-of-the-browser "7" "${out##*|}"
# -- ends the words of this program
check chrome-double-dash-ends-the-options "WORD[--help]" "$(run_plain "$BROWSER" -- --help | sed 's/|[0-9]*$//' | grep -F 'WORD[--help]')"

# the file with the words that name the kind of computer: gone, or Chrome's version not known
world; with_chrome; rm "$R/etc/chromium.d/personal-os-windows"
check chrome-without-the-file "WORD[--no-first-run]
WORD[--no-default-browser-check]
WORD[--ozone-platform-hint=auto]|0" "$(run_plain "$BROWSER")"
world; with_chrome; : > "$DPKG_DB"
check chrome-version-not-known-no-line "WORD[--no-first-run]
WORD[--no-default-browser-check]
WORD[--ozone-platform-hint=auto]|0" "$(run_plain "$BROWSER")"
# the file is read with the name of Chrome's package (the other browser's package has another version)
world; with_chrome; echo "chromium installed 99.0.1-1" >> "$DPKG_DB"
check chrome-version-is-chromes-own 1 "$(run_plain "$BROWSER" | grep -c 'Chrome/143\.0\.0\.0')"

# Chromium: started as it is, with the person's words only (its own start-up files add the rest)
world; with_chromium
check chromium-words "WORD[https://example.org/]
WORD[--incognito]|0" "$(run_plain "$BROWSER" https://example.org/ --incognito)"
check chromium-no-words "|0" "$(run_plain "$BROWSER")"

# no browser at all
world
out=$(run_plain "$BROWSER" https://example.org/)
check none-exit-3 3 "${out##*|}"
check_has none-says "$out" 'there is no web browser on this computer'
check none-without-a-screen-asks-nothing 0 "$(asked)"

# no browser, with a screen: a question; "no" ends it, "yes" adds Chrome (the stand-in does that) and starts it
world; echo 1 > "$W/answers"
out=$(run_window "$BROWSER" https://example.org/)
check none-window-no-exit-3 3 "${out##*|}"
check_has none-window-asks "$(settings_log)" '^settings \[ask\] \[--title\] \[No web browser\] \[--ok\] \[Add Chrome\] \[--cancel\] \[Not now\] \[--text\] \[There is no web browser'
check none-window-no-installs-nothing "" "$(cat "$W/pkexec.log")"
world; echo 0 > "$W/answers"
out=$(run_window "$BROWSER" https://example.org/)
check none-window-yes-starts-chrome "WORD[https://example.org/]" "$(printf '%s\n' "$out" | sed 's/|[0-9]*$//' | grep '^WORD' | grep -v -F -e '--user-agent' -e '--no-first-run' -e '--no-default' -e '--ozone')"
check none-window-yes-installed "pkexec $B/installer
installer" "$(cat "$W/pkexec.log")"
check none-window-yes-user-agent 1 "$(printf '%s\n' "$out" | grep -c 'Chrome/143\.0\.0\.0')"

# ============================================================================================================
# personal-os-browser --offer
# ============================================================================================================

offer_world() { world; with_chromium; }

# when it asks nothing
offer_world; printf 'quiet boot=live\n' > "$R/proc/cmdline"
out=$(run_window "$BROWSER" --offer); check offer-live-session-exit "0" "${out##*|}"; check offer-live-session-asks-nothing 0 "$(asked)"
offer_world; with_chrome
run_window "$BROWSER" --offer >/dev/null; check offer-chrome-there-asks-nothing 0 "$(asked)"
offer_world
run_plain "$BROWSER" --offer >/dev/null; check offer-no-screen-asks-nothing 0 "$(asked)"
offer_world; mkdir -p "$W/cfg/personal-os"; echo never > "$W/cfg/personal-os/browser-offer"
run_window "$BROWSER" --offer >/dev/null; check offer-never-asks-nothing 0 "$(asked)"
offer_world; mkdir -p "$W/cfg/personal-os"; echo "until=1000001" > "$W/cfg/personal-os/browser-offer"
run_window "$BROWSER" --offer >/dev/null; check offer-snoozed-asks-nothing 0 "$(asked)"
offer_world; mkdir -p "$W/cfg/personal-os"; echo "until=999999" > "$W/cfg/personal-os/browser-offer"
run_window "$BROWSER" --offer >/dev/null; check offer-snooze-over-asks 1 "$(asked)"
offer_world; mkdir -p "$W/cfg/personal-os"; echo "until=soon" > "$W/cfg/personal-os/browser-offer"
run_window "$BROWSER" --offer >/dev/null; check offer-nonsense-answer-asks 1 "$(asked)"
# a second look before asking, after the waiting: "never" given somewhere else, or Chrome added, in the meantime
offer_world; mkdir -p "$W/cfg/personal-os"
( sleep 0.4; echo never > "$W/cfg/personal-os/browser-offer" ) &
( unset DISPLAY; WAYLAND_DISPLAY=wayland-test PATH=$B:$PATH PERSONAL_OS_ROOT=$R XDG_CONFIG_HOME=$W/cfg PERSONAL_OS_SETTINGS=$B/settings \
    PERSONAL_OS_PKEXEC=$B/pkexec PERSONAL_OS_INSTALLER=$B/installer PERSONAL_OS_OFFER_DELAY=1 PERSONAL_OS_NETWORK_WAIT=0 PERSONAL_OS_NOW=1000000 \
    "$BROWSER" --offer >/dev/null 2>&1 )
wait
check offer-never-given-while-waiting-asks-nothing 0 "$(asked)"
offer_world
( sleep 0.4; with_chrome ) &
( unset DISPLAY; WAYLAND_DISPLAY=wayland-test PATH=$B:$PATH PERSONAL_OS_ROOT=$R XDG_CONFIG_HOME=$W/cfg PERSONAL_OS_SETTINGS=$B/settings \
    PERSONAL_OS_PKEXEC=$B/pkexec PERSONAL_OS_INSTALLER=$B/installer PERSONAL_OS_OFFER_DELAY=1 PERSONAL_OS_NETWORK_WAIT=0 PERSONAL_OS_NOW=1000000 \
    "$BROWSER" --offer >/dev/null 2>&1 )
wait
check offer-chrome-added-while-waiting-asks-nothing 0 "$(asked)"
offer_world; rm "$R/proc/net/route"
run_window "$BROWSER" --offer >/dev/null; check offer-no-network-asks-nothing 0 "$(asked)"
offer_world; printf 'Iface\tDestination\tGateway\tFlags\tRefCnt\tUse\tMetric\tMask\n' > "$R/proc/net/route"
printf 'eth0\t0000A8C0\t00000000\t0001\t0\t0\t100\t00FFFFFF\n' >> "$R/proc/net/route"
run_window "$BROWSER" --offer >/dev/null; check offer-only-a-local-route-asks-nothing 0 "$(asked)"
# a route to the network that is not the default one: destination 00000000 needs the mask 00000000 too
offer_world; printf 'Iface\tDestination\tGateway\tFlags\tRefCnt\tUse\tMetric\tMask\nlo\t00000000\t00000000\t0001\t0\t0\t0\t000000FF\n' > "$R/proc/net/route"
run_window "$BROWSER" --offer >/dev/null; check offer-odd-route-asks-nothing 0 "$(asked)"
# a default route of the newer kind (IPv6) is a network as well
offer_world; rm "$R/proc/net/route"
printf '00000000000000000000000000000000 00 00000000000000000000000000000000 00 fe800000000000000000000000000001 00000400 00000001 00000000 00000003 eth0\n' > "$R/proc/net/ipv6_route"
run_window "$BROWSER" --offer >/dev/null; check offer-ipv6-default-route-asks 1 "$(asked)"
offer_world; rm "$R/proc/net/route"
printf '00000000000000000000000000000000 00 00000000000000000000000000000000 00 00000000000000000000000000000000 ffffffff 00000001 00000000 00200200 lo\n' > "$R/proc/net/ipv6_route"
run_window "$BROWSER" --offer >/dev/null; check offer-ipv6-loopback-asks-nothing 0 "$(asked)"

# what it asks
offer_world
run_window "$BROWSER" --offer >/dev/null
check offer-words "settings [ask] [--title] [Add Google Chrome?] [--ok] [Add Chrome] [--cancel] [Not now] [--extra] [Never ask again] [--text]" "$(sed -n 's/^\(settings \[ask\].*\[--text\]\).*/\1/p' "$W/settings.log")"
text=$(sed -n 's/^settings \[ask\].*\[--text\] \[\(.*\)\]$/\1/p' "$W/settings.log")
check_has offer-says-the-size "$text" '150 MB'
check_has offer-says-the-password "$text" 'password is asked once'
check_has offer-says-what-goes "$text" 'replaces the browser that came with Personal OS'
check_lacks offer-names-no-other-system "$text" '(Debian|Ubuntu|Linux|GNU|Windows|Android|macOS|iOS|Fedora|Chrome OS)'

# the answers
offer_world; echo 1 > "$W/answers"
run_window "$BROWSER" --offer >/dev/null
check offer-not-now-keeps-a-week "until=1604800" "$(cat "$W/cfg/personal-os/browser-offer")"
check offer-not-now-installs-nothing "" "$(cat "$W/pkexec.log")"
check offer-not-now-takes-nothing-away "" "$(cat "$W/apt.log")"
out=$(run_window "$BROWSER" --offer); check offer-after-not-now-exit "0" "${out##*|}"; check offer-after-not-now-asks-no-more 1 "$(asked)"
offer_world; echo 4 > "$W/answers"
out=$(run_window "$BROWSER" --offer); check offer-never-exit "0" "${out##*|}"
check offer-never-is-kept "never" "$(cat "$W/cfg/personal-os/browser-offer")"
run_window "$BROWSER" --offer >/dev/null; check offer-never-asks-no-more 1 "$(asked)"
offer_world; echo 3 > "$W/answers"
run_window "$BROWSER" --offer >/dev/null
check offer-no-screen-answer-keeps-nothing no "$([ -e "$W/cfg/personal-os/browser-offer" ] && echo yes || echo no)"

# "Add Chrome": a window that says that it works, the password window (pkexec), the notice at the end, no answer kept
offer_world; echo 0 > "$W/answers"
out=$(run_window "$BROWSER" --offer); check offer-yes-exit "0" "${out##*|}"
check offer-yes-installs "pkexec $B/installer
installer" "$(cat "$W/pkexec.log")"
check_has offer-yes-shows-the-work "$(settings_log)" '^settings \[busy\] \[--title\] \[Adding Google Chrome\] \[--seconds\] \[1800\] \[--text\] \[Google Chrome is being downloaded'
check_has offer-yes-ends-the-work-window "$(settings_log)" '^busy-ended$'
# the window that says "this takes a few minutes" comes after the password was accepted, never before: it would stand
# over the password window, and the person would see a window that hangs and nowhere to type the password
check offer-yes-work-window-only-after-the-password "installer-started
busy-shown" "$(cat "$W/events.log")"
check_lacks offer-yes-work-window-does-not-ask-for-the-password "$(settings_log)" 'First your password'
check_has offer-yes-says-it-is-ready "$(cat "$W/notify.log")" '^notify-send Google Chrome is ready'
check offer-yes-chrome-is-there yes "$([ -x "$R/usr/bin/google-chrome-stable" ] && echo yes || echo no)"
check offer-yes-keeps-no-answer no "$([ -e "$W/cfg/personal-os/browser-offer" ] && echo yes || echo no)"

# the old browser is open: asked to close it first (as often as needed, five times at most), then it goes on
offer_world; printf '0\n0\n' > "$W/answers"; echo 1 > "$W/browser-open"
run_window "$BROWSER" --offer >/dev/null
check offer-open-browser-asks-to-close 1 "$(grep -c '^settings \[ask\] \[--title\] \[Close the browser first\]' "$W/settings.log")"
check offer-open-browser-then-installs "pkexec $B/installer
installer" "$(cat "$W/pkexec.log")"
offer_world; printf '0\n1\n' > "$W/answers"; echo 5 > "$W/browser-open"
run_window "$BROWSER" --offer >/dev/null
check offer-open-browser-cancel-installs-nothing "" "$(cat "$W/pkexec.log")"
check offer-open-browser-cancel-is-not-an-answer no "$([ -e "$W/cfg/personal-os/browser-offer" ] && echo yes || echo no)"
offer_world; printf '0\n0\n0\n0\n0\n0\n0\n0\n' > "$W/answers"; echo 50 > "$W/browser-open"
run_window "$BROWSER" --offer >/dev/null
check offer-open-browser-never-closed-gives-up "" "$(cat "$W/pkexec.log")"
check offer-open-browser-gives-up-after-five 6 "$(grep -c '^settings \[ask\]' "$W/settings.log")"

# it does not work: a window that says why, and that nothing was taken away
offer_world; echo 0 > "$W/answers"; echo 5 > "$W/installer-status"
run_window "$BROWSER" --offer >/dev/null
check_has offer-failure-says-why "$(settings_log)" '^settings \[ask\] \[--title\] \[Google Chrome could not be added\] \[--ok\] \[OK\] \[--cancel\] \[\] \[--text\] \[Nothing was taken away; the browser that came with Personal OS still works\. made-up trouble with the download Google Chrome was not added; the old browser stays\]'
check offer-failure-no-notice "" "$(cat "$W/notify.log")"
check offer-failure-no-chrome no "$([ -e "$R/usr/bin/google-chrome-stable" ] && echo yes || echo no)"
# the password window was closed: no line of the program to quote
offer_world; echo 0 > "$W/answers"
cat > "$B/pkexec" <<'MADEUP'
#!/bin/sh
echo "pkexec $*" >> "${W_LOG:?}/pkexec.log"
exit 126
MADEUP
run_window "$BROWSER" --offer >/dev/null
check_has offer-no-password-says-so "$(settings_log)" 'the password was not given, or the change did not work \(status 126\)'
# (nobody gave a password: there was nothing to wait for, so no window that says "this takes a few minutes" either)
check offer-no-password-no-work-window 0 "$(grep -c '^settings \[busy\]' "$W/settings.log")"

# one offer at a time
offer_world; mkdir -p "$W/cfg/personal-os/browser-offer.lock"; echo "$$" > "$W/cfg/personal-os/browser-offer.lock/pid"
run_window "$BROWSER" --offer >/dev/null; check offer-second-one-asks-nothing 0 "$(asked)"
offer_world; mkdir -p "$W/cfg/personal-os/browser-offer.lock"; echo "999999" > "$W/cfg/personal-os/browser-offer.lock/pid"
run_window "$BROWSER" --offer >/dev/null; check offer-stale-lock-is-taken-over 1 "$(asked)"
check offer-lock-is-gone-at-the-end no "$([ -e "$W/cfg/personal-os/browser-offer.lock" ] && echo yes || echo no)"
offer_world
run_window "$BROWSER" --offer >/dev/null; check offer-lock-gone-after-a-normal-run no "$([ -e "$W/cfg/personal-os/browser-offer.lock" ] && echo yes || echo no)"

# options
offer_world
out=$(run_plain "$BROWSER" --offer now); check offer-takes-nothing-after-it "2" "${out##*|}"
out=$(run_plain "$BROWSER" --install now); check install-takes-nothing-after-it "2" "${out##*|}"
out=$(run_plain "$BROWSER" --help); check help-exit "0" "${out##*|}"
check_has help-usage "$out" 'Usage: personal-os-browser'

# the variables that exist for the tests are only read under a made-up root: a run on the real computer takes nothing from
# the environment (it cannot be told to ask another program, to take another installer, or that it is a later time)
check browser-test-variables-only-under-a-made-up-root "" "$(awk '/^if \[ -n "\$ROOT" \]; then$/ {inside=1} !inside && /^[^#]*\$\{PERSONAL_OS_(SETTINGS|PKEXEC|INSTALLER|OFFER_DELAY|NETWORK_WAIT|NOW)/ {print} /^fi$/ {inside=0}' "$BROWSER")"
check browser-test-variables-are-there-under-a-made-up-root 6 "$(awk '/^if \[ -n "\$ROOT" \]; then$/ {inside=1} inside && /\$\{PERSONAL_OS_(SETTINGS|PKEXEC|INSTALLER|OFFER_DELAY|NETWORK_WAIT|NOW)/ {n++} /^fi$/ {inside=0} END {print n+0}' "$BROWSER")"
offer_world
( unset DISPLAY PERSONAL_OS_ROOT; WAYLAND_DISPLAY=wayland-test PATH=$B:$PATH XDG_CONFIG_HOME=$W/cfg PERSONAL_OS_SETTINGS=$B/settings \
    PERSONAL_OS_PKEXEC=$B/pkexec PERSONAL_OS_INSTALLER=$B/installer PERSONAL_OS_OFFER_DELAY=0 PERSONAL_OS_NETWORK_WAIT=0 "$BROWSER" --offer >/dev/null 2>&1 )
check browser-real-computer-ignores-the-other-settings-program 0 "$(asked)"

# --install: without a terminal and a screen, plain lines
offer_world
out=$(run_plain "$BROWSER" --install); check install-exit "0" "${out##*|}"
check_has install-says "$out" 'Google Chrome is ready'
offer_world; echo 5 > "$W/installer-status"
out=$(run_plain "$BROWSER" --install); check install-failure-exit "4" "${out##*|}"
check_has install-failure-says "$out" 'Google Chrome could not be added: made-up trouble with the download Google Chrome was not added'
offer_world; echo 3 > "$W/browser-open"
out=$(run_plain "$BROWSER" --install); check install-open-browser-exit "5" "${out##*|}"
check_has install-open-browser-says "$out" 'close the web browser first'
check install-open-browser-installs-nothing "" "$(cat "$W/pkexec.log")"

# ============================================================================================================
# personal-os-browser-install
# ============================================================================================================

# run the administrator's program: with the made-up root, as "root"
as_root() {
  ( PATH=$B:$PATH PERSONAL_OS_ROOT=$R PERSONAL_OS_TEST_UID=0 PERSONAL_OS_ADD_CHROME=$B/add-chrome PERSONAL_OS_CMDLINE=$R/proc/cmdline \
      "$INSTALL" "$@" 2>&1 )
  printf '|%s' "$?"
}
install_world() { world; with_chromium; }
files_of() { find "$R/usr/share/personal-os/chrome" "$R/opt/google/chrome/extensions" "$R/var/lib/personal-os" -type f 2>/dev/null | sed "s|^$R||" | sort; }

install_world
out=$(PATH=$B:$PATH PERSONAL_OS_ROOT=$R PERSONAL_OS_TEST_UID=1000 PERSONAL_OS_ADD_CHROME=$B/add-chrome "$INSTALL" 2>&1; printf '|%s' "$?")
check install-not-root-exit "6" "${out##*|}"
check_has install-not-root-says "$out" 'started with the administrator.s password'
check install-not-root-did-nothing "" "$(cat "$W/addchrome.log")"
out=$(as_root --nonsense); check install-bad-option-exit "2" "${out##*|}"
out=$(as_root --help); check install-help-exit "0" "${out##*|}"
check_has install-help-usage "$out" 'Usage: personal-os-browser-install'

# the test overrides count only with a made-up root: a person who is not the administrator cannot pretend to be
if command -v setpriv >/dev/null 2>&1 && [ "$(id -u)" = 0 ]; then
  out=$(PERSONAL_OS_TEST_UID=0 PERSONAL_OS_ADD_CHROME=/bin/true setpriv --reuid=65534 --regid=65534 --clear-groups "$INSTALL" 2>&1; printf '|%s' "$?")
  check install-overrides-need-a-made-up-root "6" "${out##*|}"
fi

# the live session, no add-chrome program
install_world; printf 'boot=live quiet\n' > "$R/proc/cmdline"
out=$(as_root); check install-live-exit "3" "${out##*|}"
check_has install-live-says "$out" 'this is the live session'
check install-live-did-nothing "" "$(cat "$W/addchrome.log")"
check_lacks install-live-has-not-started "$out" 'install-started'
install_world
out=$(PATH=$B:$PATH PERSONAL_OS_ROOT=$R PERSONAL_OS_TEST_UID=0 PERSONAL_OS_ADD_CHROME=$W/not-here PERSONAL_OS_CMDLINE=$R/proc/cmdline "$INSTALL" 2>&1; printf '|%s' "$?")
check install-no-add-chrome-exit "3" "${out##*|}"

# the old browser is open: nothing is done at all
install_world; echo 3 > "$W/browser-open"
out=$(as_root); check install-open-exit "8" "${out##*|}"
check_has install-open-says "$out" 'is open'
check install-open-did-nothing "" "$(cat "$W/addchrome.log")$(cat "$W/apt.log")"
check_lacks install-open-has-not-started "$out" 'install-started'
check install-open-changes-no-priority no "$([ -e "$W/priority.log" ] && echo yes || echo no)"
# ... unless it stays
install_world; echo 3 > "$W/browser-open"
out=$(as_root --keep-old-browser); check install-open-kept-exit "0" "${out##*|}"
check install-open-kept-adds-chrome "add-chrome --yes" "$(cat "$W/addchrome.log")"

# the whole change
install_world
out=$(as_root); check install-exit "0" "${out##*|}"
check install-runs-add-chrome-with-yes "add-chrome --yes" "$(cat "$W/addchrome.log")"
# its first line tells personal-os-browser that the password was accepted and the heavy work begins (and the work is
# done at a low priority, so that a small computer, or a virtual one on a busy computer, does not stall under it)
check install-says-that-it-started-first "personal-os-browser-install-started" "$(printf '%s\n' "$out" | sed -n '1p')"
check install-works-at-a-low-priority "renice -n 10 -p PID
ionice -c 2 -n 7 -p PID" "$(sed 's/-p [0-9]*/-p PID/' "$W/priority.log")"
check install-takes-the-old-browser-away "apt-get purge -y chromium chromium-common chromium-sandbox chromium-l10n" "$(cat "$W/apt.log")"
check install-leaves-chrome "google-chrome-stable installed 143.0.7499.109-1" "$(cat "$DPKG_DB")"
check_has install-says-done "$out" 'Done\. Google Chrome is this computer.s web browser'
check install-the-add-on-files "/opt/google/chrome/extensions/NAME.json
/usr/share/personal-os/chrome/personal-os-platform.crx
/var/lib/personal-os/chrome-addon-key.pem" "$(files_of | sed 's|/extensions/[a-p]\{32\}\.json|/extensions/NAME.json|')"
check install-key-is-the-administrators-alone "600" "$(stat -c %a "$R/var/lib/personal-os/chrome-addon-key.pem")"
check install-add-on-readable-by-all "644 644" "$(stat -c %a "$R/usr/share/personal-os/chrome/personal-os-platform.crx") $(stat -c %a "$R"/opt/google/chrome/extensions/*.json)"
ID=$(find "$R/opt/google/chrome/extensions" -name '*.json' -printf '%f\n' | sed 's/\.json$//')
check install-the-name-has-32-letters-a-to-p 1 "$(printf '%s\n' "$ID" | grep -Ec '^[a-p]{32}$')"
check install-json "{
  \"external_crx\": \"/usr/share/personal-os/chrome/personal-os-platform.crx\",
  \"external_version\": \"1.1\"
}" "$(cat "$R/opt/google/chrome/extensions/$ID.json")"

# the packed add-on, taken apart again: header, the name from the public key, the signature, the files
got=$(python3 -I - "$R/usr/share/personal-os/chrome/personal-os-platform.crx" "$ADDON" "$ID" "$T" <<'PYEND'
import hashlib, io, os, struct, subprocess, sys, zipfile

crx, addon, ext_id, tmp = sys.argv[1:5]
data = open(crx, "rb").read()
print("magic:", data[:4], "version:", struct.unpack("<I", data[4:8])[0])
(hlen,) = struct.unpack("<I", data[8:12])
header, archive = data[12:12 + hlen], data[12 + hlen:]


def fields(buf):
    out, i = [], 0
    while i < len(buf):
        tag = 0
        shift = 0
        while True:
            b = buf[i]; i += 1
            tag |= (b & 0x7F) << shift
            shift += 7
            if not b & 0x80:
                break
        size = 0
        shift = 0
        while True:
            b = buf[i]; i += 1
            size |= (b & 0x7F) << shift
            shift += 7
            if not b & 0x80:
                break
        out.append((tag >> 3, tag & 7, buf[i:i + size]))
        i += size
    return out


top = fields(header)
print("top fields:", [(n, w) for n, w, _ in top])
proof = [v for n, _, v in top if n == 2][0]
signed = [v for n, _, v in top if n == 10000][0]
pairs = fields(proof)
der = [v for n, _, v in pairs if n == 1][0]
sig = [v for n, _, v in pairs if n == 2][0]
crx_id = fields(signed)[0][2]
print("id length:", len(crx_id), "id is from the public key:", crx_id == hashlib.sha256(der).digest()[:16])
name = "".join(chr(ord("a") + (b >> 4)) + chr(ord("a") + (b & 15)) for b in crx_id)
print("name matches the json:", name == ext_id)
material = b"CRX3 SignedData\x00" + struct.pack("<I", len(signed)) + signed + archive
open(os.path.join(tmp, "mat"), "wb").write(material)
open(os.path.join(tmp, "sig"), "wb").write(sig)
open(os.path.join(tmp, "pub.der"), "wb").write(der)
subprocess.run(["openssl", "rsa", "-pubin", "-inform", "DER", "-in", os.path.join(tmp, "pub.der"), "-out", os.path.join(tmp, "pub.pem")], check=True, capture_output=True)
ok = subprocess.run(["openssl", "dgst", "-sha256", "-verify", os.path.join(tmp, "pub.pem"), "-signature", os.path.join(tmp, "sig"), os.path.join(tmp, "mat")], capture_output=True, text=True)
print("signature:", ok.stdout.strip())
with zipfile.ZipFile(io.BytesIO(archive)) as z:
    names = sorted(z.namelist())
    print("files:", names)
    same = all(z.read(n) == open(os.path.join(addon, n), "rb").read() for n in names)
    print("files are the add-on's:", same)
PYEND
)
check install-crx-taken-apart "magic: b'Cr24' version: 3
top fields: [(2, 2), (10000, 2)]
id length: 16 id is from the public key: True
name matches the json: True
signature: Verified OK
files: ['background.js', 'manifest.json', 'platform.js']
files are the add-on's: True" "$got"

# a second run changes nothing, and says nothing about the add-on
KEY_SUM=$(cksum < "$R/var/lib/personal-os/chrome-addon-key.pem"); CRX_SUM=$(cksum < "$R/usr/share/personal-os/chrome/personal-os-platform.crx")
install_again=$(as_root); check install-again-exit "0" "${install_again##*|}"
check_lacks install-again-says-nothing-new-about-the-add-on "$install_again" 'is in place, under the name'
check install-again-same-key "$KEY_SUM" "$(cksum < "$R/var/lib/personal-os/chrome-addon-key.pem")"
check install-again-same-crx "$CRX_SUM" "$(cksum < "$R/usr/share/personal-os/chrome/personal-os-platform.crx")"
check install-again-same-name "$ID" "$(find "$R/opt/google/chrome/extensions" -name '*.json' -printf '%f\n' | sed 's/\.json$//')"
check install-again-adds-chrome-no-more "add-chrome --yes" "$(cat "$W/addchrome.log")"

# the add-on of a later version: the same name, the new version, a new file
sed -i 's/"version": "1.1"/"version": "1.2"/' "$R/usr/share/chromium/extensions/personal-os-platform/manifest.json"
as_root --addon-only >/dev/null
check install-later-version-same-name "$ID" "$(find "$R/opt/google/chrome/extensions" -name '*.json' -printf '%f\n' | sed 's/\.json$//')"
check_has install-later-version-in-json "$(cat "$R/opt/google/chrome/extensions/$ID.json")" '"external_version": "1.2"'
check install-later-version-new-crx no "$([ "$CRX_SUM" = "$(cksum < "$R/usr/share/personal-os/chrome/personal-os-platform.crx")" ] && echo yes || echo no)"
check install-addon-only-asked-nothing "add-chrome --yes" "$(cat "$W/addchrome.log")"
check install-addon-only-purged-nothing 1 "$(grep -c . "$W/apt.log")"

# --addon-only: with no Chrome, nothing
install_world
out=$(as_root --addon-only); check addon-only-no-chrome-exit "0|0" "${out##*|}|$(printf '%s' "${out%|*}" | wc -c)"
check addon-only-no-chrome-nothing "" "$(files_of)"
check addon-only-no-chrome-no-calls "" "$(cat "$W/addchrome.log")$(cat "$W/apt.log")"
install_world; with_chrome
out=$(as_root --addon-only); check addon-only-chrome-exit "0" "${out##*|}"
check addon-only-chrome-makes-the-files 3 "$(files_of | wc -l | tr -d ' ')"
check addon-only-no-add-chrome "" "$(cat "$W/addchrome.log")"
# not as the administrator
install_world; with_chrome
out=$(PATH=$B:$PATH PERSONAL_OS_ROOT=$R PERSONAL_OS_TEST_UID=1000 "$INSTALL" --addon-only 2>&1; printf '|%s' "$?")
check addon-only-not-root-exit "6" "${out##*|}"

# what goes wrong
install_world; out=$(FAKE_ADDCHROME_STATUS=4 as_root)
check install-key-mismatch-exit "4" "${out##*|}"
check_has install-key-mismatch-says "$out" 'personal-os-add-chrome ended with 4'
check install-key-mismatch-keeps-the-old-browser "" "$(cat "$W/apt.log")"
check install-key-mismatch-no-add-on "" "$(files_of)"
install_world; out=$(FAKE_ADDCHROME_STATUS=5 as_root); check install-download-trouble-exit "5" "${out##*|}"
install_world; out=$(FAKE_ADDCHROME_NOINSTALL=1 as_root); check install-chrome-not-there-exit "5" "${out##*|}"
check_has install-chrome-not-there-says "$out" 'Chrome is not there; the browser that came with Personal OS stays as it is'
check install-chrome-not-there-keeps-the-old-browser "" "$(cat "$W/apt.log")"
# the old browser cannot be taken away: Chrome and its add-on are in place all the same
install_world; out=$(FAKE_APT_STATUS=100 as_root); check install-purge-fails-exit "0" "${out##*|}"
check_has install-purge-fails-says "$out" 'the old browser could not be taken away'
check install-purge-fails-add-on-is-there 3 "$(files_of | wc -l | tr -d ' ')"
# the add-on cannot be packed: a note, and the rest goes on
install_world; rm "$R/usr/share/chromium/extensions/personal-os-platform/manifest.json"
out=$(as_root); check install-add-on-broken-exit "0" "${out##*|}"
check_has install-add-on-broken-says "$out" 'note: the add-on for Chrome could not be packed'
check install-add-on-broken-still-takes-the-old-browser-away "apt-get purge -y chromium chromium-common chromium-sandbox chromium-l10n" "$(cat "$W/apt.log")"
install_world; rm -rf "$R/usr/share/chromium/extensions/personal-os-platform"
out=$(as_root); check install-no-add-on-exit "0" "${out##*|}"
check_has install-no-add-on-says "$out" 'note: the add-on is not here'
# no old browser: no apt-get at all; other packages with a similar name stay
world
printf 'chromiumfoo installed 1-1\nchromium-driver config-files 1-1\nchromium-gone not-installed 1-1\n' >> "$DPKG_DB"
out=$(as_root); check install-other-packages-exit "0" "${out##*|}"
check install-purges-only-the-browsers-packages "apt-get purge -y chromium-driver" "$(cat "$W/apt.log")"
world
out=$(as_root); check install-no-old-browser-exit "0" "${out##*|}"
check install-no-old-browser-no-purge "" "$(cat "$W/apt.log")"
install_world; out=$(as_root --keep-old-browser); check install-keep-exit "0" "${out##*|}"
check install-keep-purges-nothing "" "$(cat "$W/apt.log")"
check_has install-keep-says "$out" 'is kept \(--keep-old-browser\)'

# ============================================================================================================
# what is shipped, and that it says no other system's name
# ============================================================================================================

D=$HERE/../data/personal-os-browser.desktop
check_has entry-exec "$(cat "$D")" '^Exec=personal-os-browser %U$'
check_has entry-name "$(cat "$D")" '^Name=Web$'
check_has entry-web-addresses "$(cat "$D")" '^MimeType=.*x-scheme-handler/http;x-scheme-handler/https;'
check_has entry-web-pages "$(cat "$D")" '^MimeType=.*text/html;'
check_has entry-is-in-the-menu "$(grep -c '^NoDisplay=true' "$D")" '^0$'
check entry-icon-exists yes "$([ -s "$REPO/image/config/includes.chroot/usr/share/icons/hicolor/48x48/apps/$(sed -n 's/^Icon=//p' "$D").png" ] && echo yes || echo no)"
if command -v desktop-file-validate >/dev/null 2>&1; then
  check entry-validates "" "$(desktop-file-validate "$D" 2>&1 | head -n 3)"
fi
M=$REPO/image/config/includes.chroot/etc/xdg/mimeapps.list
for kind in x-scheme-handler/http x-scheme-handler/https text/html application/xhtml+xml; do
  check "default-for-$kind" "$kind=personal-os-browser.desktop" "$(grep -F "$kind=" "$M")"
done
APPS=$REPO/image/config/includes.chroot/usr/local/share/applications
check hidden-chromium-entry "NoDisplay=true" "$(grep '^NoDisplay=' "$APPS/chromium.desktop")"
check hidden-chrome-entry "NoDisplay=true" "$(grep '^NoDisplay=' "$APPS/google-chrome.desktop")"
check chrome-entry-starts-the-wrapper "Exec=personal-os-browser %U" "$(grep '^Exec=' "$APPS/google-chrome.desktop")"
check chrome-entry-has-no-types "0" "$(grep -c '^MimeType=' "$APPS/google-chrome.desktop")"
check polkit-action-for-the-installer 1 "$(grep -c 'org.freedesktop.policykit.exec.path">/usr/local/bin/personal-os-browser-install<' "$REPO/desktop/data/org.personal-os.policy")"
check the-two-programs-are-executable yes "$([ -x "$BROWSER" ] && [ -x "$INSTALL" ] && echo yes || echo no)"
check shellcheck-both "" "$(command -v shellcheck >/dev/null 2>&1 && shellcheck "$BROWSER" "$INSTALL" 2>&1 | head -n 5)"

# the two programs and the files around them: the check for names of other systems, as the image build runs it
NAMES_ROOT=$T/names
mkdir -p "$NAMES_ROOT/usr/local/bin" "$NAMES_ROOT/usr/share/applications" "$NAMES_ROOT/etc/xdg" "$NAMES_ROOT/usr/local/share/applications"
cp "$BROWSER" "$INSTALL" "$NAMES_ROOT/usr/local/bin/"
cp "$D" "$NAMES_ROOT/usr/share/applications/"
cp "$M" "$NAMES_ROOT/etc/xdg/"
cp "$APPS/chromium.desktop" "$APPS/google-chrome.desktop" "$NAMES_ROOT/usr/local/share/applications/"
check names-in-the-new-files "0" "$(sh "$REPO/security/check-names.sh" --root "$NAMES_ROOT" >/dev/null 2>&1; echo $?)"

echo "browser tests: $PASS passed, $FAIL failed"
[ "$FAIL" -eq 0 ]
