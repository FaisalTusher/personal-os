#!/bin/sh
# Tests of personal-os-update, with the real package system (apt) working in a
# folder of its own: a fake root with a package "personal-os" installed, a
# signed update source made by image/update/make-repo.sh with a throw-away key,
# and a second, unsigned, source that stands for the base system's updates.
#
#   sh launcher/tests/update-tests.sh
#
# Needs apt-get, apt-cache, apt-config, dpkg, dpkg-deb, gpg, xz and flock; and
# apt of version 2.4 or newer (armoured keys in Signed-By). Changes nothing
# outside a temporary folder.
set -u

HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)
UPDATE=$REPO/launcher/bin/personal-os-update
MAKEREPO=$REPO/image/update/make-repo.sh
BUILDPKG=$REPO/image/update/build-package.sh
KEYMAKER=$REPO/image/update/make-signing-key.sh
T=$(mktemp -d "${TMPDIR:-/tmp}/personal-os-update-tests.XXXXXX")
trap 'rm -rf "$T"' EXIT INT TERM

pass=0
fail=0
check() { # NAME EXPECTED ACTUAL
  if [ "$2" = "$3" ]; then pass=$((pass + 1)); else fail=$((fail + 1)); printf 'FAIL %s\n  expected: %s\n  actual:   %s\n' "$1" "$2" "$3"; fi
}
check_has() { # NAME TEXT PATTERN
  if printf '%s\n' "$2" | grep -Eq -- "$3"; then pass=$((pass + 1)); else fail=$((fail + 1)); printf 'FAIL %s\n  wanted a match for: %s\n  in: %s\n' "$1" "$3" "$(printf '%s' "$2" | head -c 700)"; fi
}
check_lacks() { # NAME TEXT PATTERN
  if printf '%s\n' "$2" | grep -Eq -- "$3"; then fail=$((fail + 1)); printf 'FAIL %s\n  did not want a match for: %s\n  in: %s\n' "$1" "$3" "$(printf '%s' "$2" | head -c 700)"; else pass=$((pass + 1)); fi
}

for tool in apt-get apt-cache apt-config dpkg dpkg-deb gpg xz flock; do
  command -v "$tool" >/dev/null 2>&1 || { echo "$tool is needed"; exit 2; }
done

# ---- the world ---------------------------------------------------------------------------
W=$T/w                        # the person's computer, in pieces
A=$W/root                     # the package system's root folder
mkdir -p "$W/bin" "$T/debs"

# keys: the right one, and another that nobody trusts
sh "$KEYMAKER" "$T/key" >/dev/null 2>&1
FPR=$(gpg --homedir "$T/key/home" --list-secret-keys --with-colons 2>/dev/null | awk -F: '$1 == "fpr" { print $10; exit }')
sh "$KEYMAKER" "$T/otherkey" >/dev/null 2>&1
OTHER=$(gpg --homedir "$T/otherkey/home" --list-secret-keys --with-colons 2>/dev/null | awk -F: '$1 == "fpr" { print $10; exit }')
check keys-made yes "$([ -n "$FPR" ] && [ -n "$OTHER" ] && [ "$FPR" != "$OTHER" ] && echo yes || echo no)"

# packages: personal-os 0.2.0, 0.2.1, 0.2.2 and one that must never come from the source
mkpkg() { # VERSION NOTES-TEXT
  rm -rf "$T/tree"
  mkdir -p "$T/tree/usr/local/bin" "$T/tree/etc"
  printf '#!/bin/sh\necho %s\n' "$1" > "$T/tree/usr/local/bin/hello"
  chmod 0755 "$T/tree/usr/local/bin/hello"
  printf 'setting-%s\n' "$1" > "$T/tree/etc/thing.conf"
  printf '%s\n' "$2" > "$T/notes-$1.txt"
  sh "$BUILDPKG" --root "$T/tree" --version "$1" --out "$T/debs" --notes "$T/notes-$1.txt" --needs none >/dev/null 2>&1
}
mkpkg 0.2.0 "What is new in the first version."
mkpkg 0.2.1 "The clock has a new colour.

A second paragraph."
mkpkg 0.2.2 "Even newer."
mkdir -p "$T/evil/DEBIAN" "$T/evil/usr/bin"
printf 'Package: evil\nVersion: 9.9\nArchitecture: all\nMaintainer: x <x@example.invalid>\nDescription: must never be installed from the Personal OS source\n' > "$T/evil/DEBIAN/control"
printf '#!/bin/sh\necho bad\n' > "$T/evil/usr/bin/evil"; chmod 0755 "$T/evil/usr/bin/evil"
dpkg-deb --root-owner-group --build "$T/evil" "$T/debs/evil_9.9_all.deb" >/dev/null 2>&1
# base-system stand-ins: utility 1.0 (installed) -> 1.1 (a security fix), and thing 2 that conflicts with an installed package
for spec in "utility 1.0" "utility 1.1"; do
  # shellcheck disable=SC2086  # "name version" on purpose
  set -- $spec
  d=$T/pk-$1-$2; mkdir -p "$d/DEBIAN" "$d/usr/share/$1"
  printf 'Package: %s\nVersion: %s\nArchitecture: all\nMaintainer: x <x@example.invalid>\nDescription: stand-in\n' "$1" "$2" > "$d/DEBIAN/control"
  printf '%s\n' "$2" > "$d/usr/share/$1/version"
  dpkg-deb --root-owner-group --build "$d" "$T/debs/$1_$2_all.deb" >/dev/null 2>&1
done
d=$T/pk-oldthing; mkdir -p "$d/DEBIAN"; printf 'Package: oldthing\nVersion: 1.0\nArchitecture: all\nMaintainer: x <x@example.invalid>\nDescription: stand-in\n' > "$d/DEBIAN/control"
dpkg-deb --root-owner-group --build "$d" "$T/debs/oldthing_1.0_all.deb" >/dev/null 2>&1
d=$T/pk-newthing; mkdir -p "$d/DEBIAN"; printf 'Package: utility\nVersion: 2.0\nArchitecture: all\nConflicts: oldthing\nMaintainer: x <x@example.invalid>\nDescription: stand-in\n' > "$d/DEBIAN/control"
dpkg-deb --root-owner-group --build "$d" "$T/debs/utility_2.0_all.deb" >/dev/null 2>&1

# the update source (signed), in its states
sh "$MAKEREPO" --deb "$T/debs/personal-os_0.2.1_all.deb" --out "$T/repo" --sign "$FPR" --gnupghome "$T/key/home" >/dev/null 2>&1
check repo-made yes "$([ -f "$T/repo/InRelease" ] && echo yes || echo no)"

# a stand-in for dpkg that works in the fake root, and can be made to fail
cat > "$W/bin/dpkg-fake" <<STANDIN
#!/bin/sh
echo "\$*" >> "$W/dpkg-calls"
case "\$*" in
  *--unpack*personal-os_*) [ -e "$W/fail-install" ] && { echo "dpkg: error processing archive (stand-in failure)" >&2; exit 1; } ;;
esac
case "\$1" in
  --audit) [ -e "$W/dirty" ] && echo "The following packages are only half configured:"; exit 0 ;;
esac
exec dpkg --root="$A" --force-not-root --force-script-chrootless --force-depends --force-unsafe-io "\$@"
STANDIN
cat > "$W/bin/dpkg-query-fake" <<STANDIN
#!/bin/sh
exec dpkg-query --admindir="$A/var/lib/dpkg" "\$@"
STANDIN
chmod 0755 "$W/bin/dpkg-fake" "$W/bin/dpkg-query-fake"

new_world() {
  rm -rf "${W:?}/root" "${W:?}/state" "${W:?}/boot" "${W:?}/run" "${W:?}/power" "${W:?}/update.conf" "${W:?}/update.log" "${W:?}/dpkg-calls" \
    "${W:?}/fail-install" "${W:?}/dirty" "${W:?}/notify.log" "${W:?}/user-state" "${W:?}/release-notes.txt"
  mkdir -p "$A/etc/apt/sources.list.d" "$A/etc/apt/preferences.d" "$A/etc/apt/apt.conf.d" "$A/var/lib/apt/lists/partial" \
    "$A/var/cache/apt/archives/partial" "$A/var/lib/dpkg/info" "$A/var/lib/dpkg/updates" "$A/var/log" \
    "$W/state/current" "$W/boot" "$W/run" "$W/power"
  : > "$A/var/lib/dpkg/available"
  # the two programs that the package depends on, as if they were installed
  : > "$A/var/lib/dpkg/status"
  for _p in apt dpkg; do
    printf 'Package: %s\nStatus: install ok installed\nVersion: 9.9\nArchitecture: all\nMaintainer: x <x@example.invalid>\nDescription: stand-in\n\n' "$_p" >> "$A/var/lib/dpkg/status"
  done
  cp "$REPO/image/config/includes.chroot/etc/apt/preferences.d/personal-os" "$A/etc/apt/preferences.d/personal-os"
  cp "$T/key/personal-os-archive.asc" "$W/key.asc"
  dpkg --root="$A" --force-not-root --force-script-chrootless --force-depends --force-unsafe-io -i "$T/debs/personal-os_0.2.0_all.deb" >/dev/null 2>&1
  dpkg --root="$A" --force-not-root --force-script-chrootless --force-depends --force-unsafe-io -i "$T/debs/utility_1.0_all.deb" >/dev/null 2>&1
  cp "$T/debs/personal-os_0.2.0_all.deb" "$W/state/current/"
  printf 'MODE=notify\nSECURITY=yes\nSOURCE_URL=file://%s/\n' "$T/repo" > "$W/update.conf"
  rm -f "$A/etc/apt/sources.list.d/base.sources"
}
# the base system's own source (not signed: it only stands in)
base_source() { # REPO-FOLDER
  printf 'Types: deb\nURIs: file://%s/\nSuites: ./\nTrusted: yes\n' "$1" > "$A/etc/apt/sources.list.d/base.sources"
}
make_base_repo() { # FOLDER DEB...  (a security archive stand-in)
  _f=$1; shift
  _args=; for _d in "$@"; do _args="$_args --deb $T/debs/$_d"; done
  # shellcheck disable=SC2086
  sh "$MAKEREPO" $_args --out "$_f" >/dev/null 2>&1
  sed -i -e 's/^Origin: PersonalOS/Origin: Debian/' -e 's/^Label: .*/Label: Debian-Security/' -e 's/^Suite: .*/Suite: stable-security/' -e 's/^Codename: .*/Codename: stable-security/' "$_f/Release"
}

APT_OPTS="-o Dir=$A -o Dir::State::status=$A/var/lib/dpkg/status -o APT::Sandbox::User= -o Dir::Bin::dpkg=$W/bin/dpkg-fake -o APT::Architecture=amd64 -o Dir::Etc::trusted=/dev/null -o Dir::Etc::trustedparts=/dev/null"
export PERSONAL_OS_UPDATE_CONF="$W/update.conf"
export PERSONAL_OS_UPDATE_STATE="$W/state"
export PERSONAL_OS_UPDATE_KEY="$W/key.asc"
export PERSONAL_OS_UPDATE_SOURCES="$A/etc/apt/sources.list.d/personal-os.sources"
export PERSONAL_OS_UPDATE_APT_CONF="$A/etc/apt/apt.conf.d"
export PERSONAL_OS_UPDATE_NOTES="$W/release-notes.txt"
export PERSONAL_OS_UPDATE_BOOT="$W/boot"
export PERSONAL_OS_UPDATE_RUN="$W/run"
export PERSONAL_OS_UPDATE_POWER="$W/power"
export PERSONAL_OS_UPDATE_LOG="$W/update.log"
export PERSONAL_OS_UPDATE_APT_OPTS="$APT_OPTS"
export PERSONAL_OS_UPDATE_DPKG="$W/bin/dpkg-fake"
export PERSONAL_OS_UPDATE_DPKG_QUERY="$W/bin/dpkg-query-fake"
export PERSONAL_OS_UPDATE_AS_ROOT=1
export PERSONAL_OS_UPDATE_ALLOW_ANY_URL=1
export PERSONAL_OS_UPDATE_NOW=1800000000
export PERSONAL_OS_UPDATE_UNAME=6.12.1-amd64
export PERSONAL_OS_UPDATE_USER_STATE="$W/user-state"
export PERSONAL_OS_UPDATE_NOTIFY_SEND="$W/bin/notify-send-fake"
cat > "$W/bin/notify-send-fake" <<STANDIN
#!/bin/sh
printf '%s\n' "\$*" >> "$W/notify.log"
STANDIN
chmod 0755 "$W/bin/notify-send-fake"

up() { sh "$UPDATE" "$@"; }
st() { sh "$UPDATE" status --raw | sed -n "s/^$1=//p"; }
installed() { dpkg-query --admindir="$A/var/lib/dpkg" -W -f '${Version}' personal-os 2>/dev/null; }

# ---- 1. usage ------------------------------------------------------------------------------------
new_world
out=$(up 2>&1); rc=$?
check usage-nothing-exit 2 "$rc"
check_has usage-nothing-says "$out" 'Usage: personal-os-update COMMAND'
out=$(up frobnicate 2>&1); rc=$?
check usage-unknown-exit 2 "$rc"
check_has usage-unknown-says "$out" 'unknown command: frobnicate'
out=$(up --help 2>&1); rc=$?
check help-exit 0 "$rc"
check_has help-mentions-rollback "$out" 'rollback'
out=$(env -u PERSONAL_OS_UPDATE_AS_ROOT PATH="$W/bin:$PATH" sh -c 'printf "#!/bin/sh\necho 1000\n" > '"$W"'/bin/id; chmod +x '"$W"'/bin/id; sh '"$UPDATE"' check' 2>&1); rc=$?
check needs-root-exit 3 "$rc"
check_has needs-root-says "$out" 'needs the administrator'
rm -f "$W/bin/id"
for c in check apply rollback run "set mode auto"; do
  out=$(env -u PERSONAL_OS_UPDATE_AS_ROOT PATH="$W/bin:$PATH" sh -c 'printf "#!/bin/sh\necho 1000\n" > '"$W"'/bin/id; chmod +x '"$W"'/bin/id; sh '"$UPDATE"' '"$c" 2>&1); rc=$?
  check "needs-root-for-$(printf '%s' "$c" | tr ' ' '-')" 3 "$rc"
  rm -f "$W/bin/id"
done

# ---- 2. the settings file --------------------------------------------------------------------------
new_world
check mode-default auto "$(PERSONAL_OS_UPDATE_CONF=$W/none up status 2>&1 | sed -n 's/^Mode: \([a-z]*\)\..*/\1/p')"
printf 'SECURITY=yes\n' > "$W/update.conf"
check mode-no-line-is-auto auto "$(up status 2>&1 | sed -n 's/^Mode: \([a-z]*\)\..*/\1/p')"
for m in off auto notify; do
  printf 'MODE=%s\nSECURITY=yes\n' "$m" > "$W/update.conf"
  check "mode-$m" "$m" "$(up status 2>&1 | sed -n 's/^Mode: \([a-z]*\)\..*/\1/p')"
done
printf 'MODE=sometimes\n' > "$W/update.conf"
check mode-nonsense-is-notify notify "$(up status 2>&1 | sed -n 's/^Mode: \([a-z]*\)\..*/\1/p')"
printf 'MODE=off\nMODE=auto\n' > "$W/update.conf"
check mode-last-line-wins auto "$(up status 2>&1 | sed -n 's/^Mode: \([a-z]*\)\..*/\1/p')"
printf 'SECURITY=no\n' > "$W/update.conf"
check security-no "no" "$(up status 2>&1 | sed -n 's/.*Security fixes by themselves: \([a-z]*\)\./\1/p')"

# ---- 3. a check with no source at all ----------------------------------------------------------------
new_world
printf 'MODE=notify\nSOURCE_URL=\n' > "$W/update.conf"
out=$(up check 2>&1); rc=$?
check nosource-exit 0 "$rc"
check nosource-no-file no "$([ -f "$A/etc/apt/sources.list.d/personal-os.sources" ] && echo yes || echo no)"
check nosource-ok 1 "$(st ok)"
check nosource-source no "$(st source)"
check nosource-installed 0.2.0 "$(st installed)"
check nosource-candidate 0.2.0 "$(st candidate)"
check nosource-os-update 0 "$(st os_update)"
check_has nosource-says "$out" 'Personal OS 0\.2\.0 is the newest version'
# a source file that is there is taken away when there is no address any more
printf 'old\n' > "$A/etc/apt/sources.list.d/personal-os.sources"
up check >/dev/null 2>&1
check nosource-removes-old-file no "$([ -f "$A/etc/apt/sources.list.d/personal-os.sources" ] && echo yes || echo no)"
# no key: no source, even with an address
new_world
rm -f "$W/key.asc"
up check >/dev/null 2>&1
check nokey-no-file no "$([ -f "$A/etc/apt/sources.list.d/personal-os.sources" ] && echo yes || echo no)"
check nokey-source no "$(st source)"

# ---- 4. a check with the signed source -----------------------------------------------------------------------
new_world
out=$(up check 2>&1); rc=$?
check source-exit 0 "$rc"
check source-file-made yes "$([ -f "$A/etc/apt/sources.list.d/personal-os.sources" ] && echo yes || echo no)"
src=$(cat "$A/etc/apt/sources.list.d/personal-os.sources")
check_has source-file-uri "$src" "^URIs: file://$T/repo/\$"
check_has source-file-suite "$src" '^Suites: \./$'
check_has source-file-key "$src" "^Signed-By: $W/key.asc\$"
check source-ok 1 "$(st ok)"
check source-source yes "$(st source)"
check source-installed 0.2.0 "$(st installed)"
check source-candidate 0.2.1 "$(st candidate)"
check source-os-update 1 "$(st os_update)"
check source-checked-time 1800000000 "$(st checked)"
check source-nothing-installed-yet 0.2.0 "$(installed)"
check source-download-size-counted yes "$([ "$(st download_mb)" -ge 1 ] && echo yes || echo no)"
check_has source-says "$out" 'Personal OS 0\.2\.1 is ready \(this computer has 0\.2\.0\)'
notes=$(cat "$W/state/notes-ready")
check_has source-notes-first-line "$notes" '^The clock has a new colour\.$'
check_has source-notes-paragraph "$notes" '^A second paragraph\.$'
check source-status-readable-by-all 644 "$(stat -c %a "$W/state/status")"
# the same source file twice: not rewritten
before=$(stat -c %Y "$A/etc/apt/sources.list.d/personal-os.sources")
up check >/dev/null 2>&1
check source-file-stable "$before" "$(stat -c %Y "$A/etc/apt/sources.list.d/personal-os.sources")"
# addresses that are not accepted
for bad in 'http://example.com/x/' 'ftp://example.com/' 'https://exa mple.com/' 'https://example.com/;rm' 'file:///tmp/x/'; do
  printf 'SOURCE_URL=%s\n' "$bad" > "$W/update.conf"
  case $bad in
    file:*) env -u PERSONAL_OS_UPDATE_ALLOW_ANY_URL sh "$UPDATE" check >/dev/null 2>&1 ;;
    http:*) env -u PERSONAL_OS_UPDATE_ALLOW_ANY_URL sh "$UPDATE" check >/dev/null 2>&1 ;;
    *) up check >/dev/null 2>&1 ;;
  esac
  check "bad-address-$(printf '%s' "$bad" | tr -c 'A-Za-z0-9\n' '_')" no "$([ -f "$A/etc/apt/sources.list.d/personal-os.sources" ] && echo yes || echo no)"
done
# (a name that can never exist, so that the check below cannot reach any real server; and no proxy is
# asked either, so that nothing leaves the machine at all)
printf 'SOURCE_URL=https://updates.invalid/updates\n' > "$W/update.conf"
( unset HTTPS_PROXY https_proxy HTTP_PROXY http_proxy ALL_PROXY all_proxy; up check >/dev/null 2>&1 )
check good-address-gets-slash yes "$(grep -q '^URIs: https://updates.invalid/updates/$' "$A/etc/apt/sources.list.d/personal-os.sources" && echo yes || echo no)"

# ---- 5. a source that must not be believed -------------------------------------------------------------------
new_world
sh "$MAKEREPO" --deb "$T/debs/personal-os_0.2.1_all.deb" --out "$T/repo-unsigned" >/dev/null 2>&1
printf 'MODE=notify\nSOURCE_URL=file://%s/\n' "$T/repo-unsigned" > "$W/update.conf"
out=$(up check 2>&1); rc=$?
check unsigned-exit 1 "$rc"
check unsigned-not-ok 0 "$(st ok)"
check_has unsigned-says "$out" 'signature was not accepted'
check unsigned-no-update 0 "$(st os_update)"
check unsigned-candidate-not-offered 0.2.0 "$(st candidate)"
sh "$MAKEREPO" --deb "$T/debs/personal-os_0.2.1_all.deb" --out "$T/repo-other" --sign "$OTHER" --gnupghome "$T/otherkey/home" >/dev/null 2>&1
printf 'MODE=notify\nSOURCE_URL=file://%s/\n' "$T/repo-other" > "$W/update.conf"
out=$(up check 2>&1); rc=$?
check wrongkey-exit 1 "$rc"
check wrongkey-not-ok 0 "$(st ok)"
check_has wrongkey-says "$out" 'signature was not accepted'
check wrongkey-no-update 0 "$(st os_update)"
# a repo that went stale: valid for one day, then a check two days later
sh "$MAKEREPO" --deb "$T/debs/personal-os_0.2.1_all.deb" --out "$T/repo-old" --sign "$FPR" --gnupghome "$T/key/home" --valid-days 1 --now 1500000000 >/dev/null 2>&1
printf 'MODE=notify\nSOURCE_URL=file://%s/\n' "$T/repo-old" > "$W/update.conf"
out=$(up check 2>&1); rc=$?
check expired-exit 1 "$rc"
check expired-no-update 0 "$(st os_update)"
# a source made for a time that has not come: the computer's clock is wrong
sh "$MAKEREPO" --deb "$T/debs/personal-os_0.2.1_all.deb" --out "$T/repo-future" --sign "$FPR" --gnupghome "$T/key/home" --now "$(( $(date +%s) + 400000 ))" >/dev/null 2>&1
printf 'MODE=notify\nSOURCE_URL=file://%s/\n' "$T/repo-future" > "$W/update.conf"
out=$(up check 2>&1); rc=$?
check clock-wrong-exit 1 "$rc"
check_has clock-wrong-says "$out" 'The date or the time of this computer is not right'
check clock-wrong-no-update 0 "$(st os_update)"
# no way to reach it
printf 'MODE=notify\nSOURCE_URL=file:///nonexistent/place/\n' > "$W/update.conf"
out=$(up check 2>&1); rc=$?
check unreachable-exit 1 "$rc"
check unreachable-not-ok 0 "$(st ok)"
check_has unreachable-says "$out" 'Could not reach the update servers'
check_has unreachable-log "$(cat "$W/update.log")" 'apt-get update: exit [1-9]'
# the time of the last good check stays
new_world
up check >/dev/null 2>&1
check lastgood-first 1800000000 "$(st checked)"
printf 'MODE=notify\nSOURCE_URL=file:///nonexistent/place/\n' > "$W/update.conf"
PERSONAL_OS_UPDATE_NOW=1800009999 up check >/dev/null 2>&1
check lastgood-kept 1800000000 "$(st checked)"
check lastgood-updated-time 1800009999 "$(st updated)"

# ---- 6. the source may deliver the one package only --------------------------------------------------------------
new_world
sh "$MAKEREPO" --deb "$T/debs/personal-os_0.2.1_all.deb" --deb "$T/debs/evil_9.9_all.deb" --out "$T/repo-both" --sign "$FPR" --gnupghome "$T/key/home" >/dev/null 2>&1
printf 'MODE=notify\nSOURCE_URL=file://%s/\n' "$T/repo-both" > "$W/update.conf"
up check >/dev/null 2>&1
check pin-offers-personal-os 0.2.1 "$(st candidate)"
# shellcheck disable=SC2086
pol=$(apt-cache $APT_OPTS policy evil 2>&1)
check_has pin-evil-has-no-candidate "$pol" 'Candidate: \(none\)'
# shellcheck disable=SC2086
inst=$(apt-get $APT_OPTS -s install evil 2>&1); rc=$?
check pin-evil-install-refused-exit 100 "$rc"
check_lacks pin-evil-not-planned "$inst" '^Inst evil'

# ---- 7. installing ------------------------------------------------------------------------------------------------------
new_world
out=$(up apply 2>&1); rc=$?
check apply-exit 0 "$rc"
check apply-installed 0.2.1 "$(installed)"
check apply-program-new yes "$([ "$(cat "$A/usr/local/bin/hello")" = "$(printf '#!/bin/sh\necho 0.2.1')" ] && echo yes || echo no)"
check apply-previous-saved yes "$([ -f "$W/state/previous/personal-os_0.2.0_all.deb" ] && echo yes || echo no)"
check apply-current-is-new yes "$([ -f "$W/state/current/personal-os_0.2.1_all.deb" ] && [ ! -f "$W/state/current/personal-os_0.2.0_all.deb" ] && echo yes || echo no)"
check apply-status-installed 0.2.1 "$(st installed)"
check apply-status-no-update 0 "$(st os_update)"
check apply-status-result ok "$(st last_result)"
check apply-status-from 0.2.0 "$(st last_from)"
check apply-status-to 0.2.1 "$(st last_to)"
check apply-status-applied-time 1800000000 "$(st last_applied)"
check apply-can-rollback yes "$(st can_rollback)"
check_has apply-history "$(cat "$W/state/history")" '^1800000000\|installed\|Personal OS 0\.2\.0 -> 0\.2\.1$'
check_has apply-says "$out" 'Installing Personal OS 0\.2\.1'
out=$(up apply 2>&1); rc=$?
check apply-again-exit 0 "$rc"
check_has apply-again-says "$out" 'Everything is up to date'
check apply-again-nothing-new 0.2.1 "$(installed)"

# ---- 8. an installation that fails ----------------------------------------------------------------------------------------
new_world
: > "$W/fail-install"
out=$(up apply 2>&1); rc=$?
check fail-exit 1 "$rc"
check fail-still-old 0.2.0 "$(installed)"
check fail-saved-copy-back yes "$([ -f "$W/state/current/personal-os_0.2.0_all.deb" ] && [ ! -e "$W/state/previous/personal-os_0.2.0_all.deb" ] && echo yes || echo no)"
check fail-status-not-ok 0 "$(st ok)"
check fail-status-result failed "$(st last_result)"
check_has fail-says "$out" 'could not be installed. This computer still has 0\.2\.0'
check_has fail-history "$(cat "$W/state/history")" '\|failed\|installing 0\.2\.1$'
rm -f "$W/fail-install"
out=$(up apply 2>&1); rc=$?
check fail-then-ok-exit 0 "$rc"
check fail-then-ok-installed 0.2.1 "$(installed)"

# ---- 8b. the package asks for programs of the base system -------------------------------------------------------------------------
# The update that brings new programs asks for the tools that they call (image/update/needs.list, put into
# the package's "Depends" by build-package.sh). A computer whose image is older does not have the tools; the
# base system's source does. The real list is used here, with stand-ins for the tools.
NEEDLIST=$(sed -e 's/#.*//' "$REPO/image/update/needs.list" | tr -s ' \n' '  ')
check needs-list-has-names yes "$([ -n "$(printf '%s' "$NEEDLIST" | tr -d ' ')" ] && echo yes || echo no)"
NEEDDEBS=
for n in $NEEDLIST; do
  d=$T/pk-need-$n; mkdir -p "$d/DEBIAN" "$d/usr/bin"
  printf 'Package: %s\nVersion: 1.0\nArchitecture: all\nMaintainer: x <x@example.invalid>\nDescription: stand-in for a tool\n' "$n" > "$d/DEBIAN/control"
  printf '#!/bin/sh\necho %s\n' "$n" > "$d/usr/bin/$n"; chmod 0755 "$d/usr/bin/$n"
  dpkg-deb --root-owner-group --build "$d" "$T/debs/${n}_1.0_all.deb" >/dev/null 2>&1
  NEEDDEBS="$NEEDDEBS ${n}_1.0_all.deb"
done
rm -rf "$T/tree3"; mkdir -p "$T/tree3/usr/local/bin" "$T/tree3/etc" "$T/debs3"
printf '#!/bin/sh\necho 0.2.3\n' > "$T/tree3/usr/local/bin/hello"; chmod 0755 "$T/tree3/usr/local/bin/hello"
printf 'setting-0.2.3\n' > "$T/tree3/etc/thing.conf"
printf 'New programs that call tools.\n' > "$T/notes-0.2.3.txt"
sh "$BUILDPKG" --root "$T/tree3" --version 0.2.3 --out "$T/debs3" --notes "$T/notes-0.2.3.txt" >/dev/null 2>&1   # with the real list
check needs-package-built yes "$([ -f "$T/debs3/personal-os_0.2.3_all.deb" ] && echo yes || echo no)"
_dep=$(dpkg-deb -f "$T/debs3/personal-os_0.2.3_all.deb" Depends 2>/dev/null)
for n in $NEEDLIST; do check_has "needs-package-asks-for-$n" "$_dep" "(^|, )$n(,|$)"; done
sh "$MAKEREPO" --deb "$T/debs3/personal-os_0.2.3_all.deb" --out "$T/repo-needs" --sign "$FPR" --gnupghome "$T/key/home" >/dev/null 2>&1
check needs-repo-made yes "$([ -f "$T/repo-needs/InRelease" ] && echo yes || echo no)"
# the tools can be had from the base system's source: they come along with the update
new_world
printf 'MODE=notify\nSECURITY=yes\nSOURCE_URL=file://%s/\n' "$T/repo-needs" > "$W/update.conf"
# shellcheck disable=SC2086  # names on purpose
make_base_repo "$T/repo-base-tools" $NEEDDEBS
base_source "$T/repo-base-tools"
out=$(up apply 2>&1); rc=$?
check needs-with-source-exit 0 "$rc"
check needs-with-source-installed 0.2.3 "$(installed)"
_all=yes; for n in $NEEDLIST; do [ -x "$A/usr/bin/$n" ] || _all=no; done
check needs-with-source-tools-came-along yes "$_all"
check_has needs-with-source-history "$(cat "$W/state/history")" '\|installed\|Personal OS 0\.2\.0 -> 0\.2\.3$'
# the tools cannot be had (no base source): nothing is installed, the old version stays and is not lost
new_world
printf 'MODE=notify\nSECURITY=yes\nSOURCE_URL=file://%s/\n' "$T/repo-needs" > "$W/update.conf"
out=$(up apply 2>&1); rc=$?
check needs-without-source-exit 1 "$rc"
check needs-without-source-still-old 0.2.0 "$(installed)"
check_has needs-without-source-says "$out" 'could not be installed\. This computer still has 0\.2\.0'
check needs-without-source-saved-copy-back yes "$([ -f "$W/state/current/personal-os_0.2.0_all.deb" ] && [ ! -e "$W/state/previous/personal-os_0.2.0_all.deb" ] && echo yes || echo no)"
check needs-without-source-program-old yes "$([ "$(cat "$A/usr/local/bin/hello")" = "$(printf '#!/bin/sh\necho 0.2.0')" ] && echo yes || echo no)"
check_has needs-without-source-log "$(cat "$W/update.log")" 'unmet dependencies|Depends:'
check_has needs-without-source-history "$(cat "$W/state/history")" '\|failed\|installing 0\.2\.3$'
# only some of the tools can be had: still nothing is installed, not even the ones that could be
new_world
printf 'MODE=notify\nSECURITY=yes\nSOURCE_URL=file://%s/\n' "$T/repo-needs" > "$W/update.conf"
_first=$(printf '%s' "$NEEDDEBS" | awk '{ print $1 }')
make_base_repo "$T/repo-base-some" "$_first"
base_source "$T/repo-base-some"
out=$(up apply 2>&1); rc=$?
check needs-some-exit 1 "$rc"
check needs-some-still-old 0.2.0 "$(installed)"
check needs-some-nothing-installed no "$([ -x "$A/usr/bin/${_first%%_*}" ] && echo yes || echo no)"
# the computer has the tools already (an image that is new): the base source is not needed
tools_in_world() { # the stand-ins for the tools, installed in the made-up PC
  for _d in $NEEDDEBS; do
    dpkg --root="$A" --force-not-root --force-script-chrootless --force-depends --force-unsafe-io -i "$T/debs/$_d" >/dev/null 2>&1
  done
}
new_world
printf 'MODE=notify\nSECURITY=yes\nSOURCE_URL=file://%s/\n' "$T/repo-needs" > "$W/update.conf"
tools_in_world
out=$(up apply 2>&1); rc=$?
check needs-have-already-exit 0 "$rc"
check needs-have-already-installed 0.2.3 "$(installed)"

# ---- 9. a half-finished installation is repaired first -------------------------------------------------------------------------
new_world
: > "$W/dirty"
up apply >/dev/null 2>&1
check repair-called yes "$(grep -q -- '--configure -a' "$W/dpkg-calls" && echo yes || echo no)"
check repair-then-installed 0.2.1 "$(installed)"
new_world
up apply >/dev/null 2>&1
check no-repair-when-clean no "$(grep -q -- '--configure -a' "$W/dpkg-calls" && echo yes || echo no)"

# ---- 10. putting the earlier version back ---------------------------------------------------------------------------------------
new_world
up apply >/dev/null 2>&1
out=$(up rollback 2>&1); rc=$?
check rollback-exit 0 "$rc"
check rollback-installed 0.2.0 "$(installed)"
check_has rollback-says "$(printf '%s' "$out" | head -n 1)" 'Putting Personal OS 0\.2\.0 back \(this computer has 0\.2\.1\)'
check rollback-skip-written 0.2.1 "$(cat "$W/state/skip-version")"
check rollback-status-no-update 0 "$(st os_update)"
check rollback-status-skipped 1 "$(st skipped)"
check rollback-status-result rolled-back "$(st last_result)"
check rollback-current-restored yes "$([ -f "$W/state/current/personal-os_0.2.0_all.deb" ] && [ ! -e "$W/state/current/personal-os_0.2.1_all.deb" ] && echo yes || echo no)"
check rollback-previous-gone no "$([ -e "$W/state/previous/personal-os_0.2.0_all.deb" ] && echo yes || echo no)"
check rollback-cannot-again no "$(st can_rollback)"
out=$(up rollback 2>&1); rc=$?
check rollback-twice-exit 1 "$rc"
check_has rollback-twice-says "$out" 'no earlier version of Personal OS to put back'
up check >/dev/null 2>&1
check rollback-skipped-stays-skipped 0 "$(st os_update)"
out=$(up status 2>&1)
check_has rollback-status-words "$out" 'version 0\.2\.1 was put back on purpose and is skipped'
# a newer version than the skipped one is offered again
sh "$MAKEREPO" --deb "$T/debs/personal-os_0.2.2_all.deb" --out "$T/repo" --sign "$FPR" --gnupghome "$T/key/home" >/dev/null 2>&1
up check >/dev/null 2>&1
check rollback-newer-offered 1 "$(st os_update)"
check rollback-newer-candidate 0.2.2 "$(st candidate)"
up apply >/dev/null 2>&1
check rollback-newer-installed 0.2.2 "$(installed)"
check rollback-skip-forgotten no "$([ -e "$W/state/skip-version" ] && echo yes || echo no)"
sh "$MAKEREPO" --deb "$T/debs/personal-os_0.2.1_all.deb" --out "$T/repo" --sign "$FPR" --gnupghome "$T/key/home" >/dev/null 2>&1

# ---- 11. the base system's updates --------------------------------------------------------------------------------------------------
new_world
make_base_repo "$T/repo-base" utility_1.1_all.deb
base_source "$T/repo-base"
printf 'MODE=notify\nSOURCE_URL=\n' > "$W/update.conf"
out=$(up check 2>&1); rc=$?
check base-exit 0 "$rc"
check base-count 1 "$(st base_count)"
check base-security-count 1 "$(st security_count)"
check base-remove-count 0 "$(st remove_count)"
check base-os-update 0 "$(st os_update)"
check_has base-says "$out" '1 other update\(s\) are ready \(1 of them security fixes\)'
out=$(up apply 2>&1); rc=$?
check base-apply-exit 0 "$rc"
check base-apply-installed yes "$([ "$(cat "$A/usr/share/utility/version" 2>/dev/null)" = 1.1 ] && echo yes || echo no)"
check base-apply-count-after 0 "$(st base_count)"
check_has base-history "$(cat "$W/state/history")" '\|installed\|1 other update\(s\)$'
# both at once: Personal OS first, then the rest
new_world
make_base_repo "$T/repo-base" utility_1.1_all.deb
base_source "$T/repo-base"
up apply >/dev/null 2>&1
check both-os "0.2.1" "$(installed)"
check both-base yes "$([ "$(cat "$A/usr/share/utility/version" 2>/dev/null)" = 1.1 ] && echo yes || echo no)"
# an update that would take programs away is not installed
new_world
dpkg --root="$A" --force-not-root --force-script-chrootless --force-depends --force-unsafe-io -i "$T/debs/oldthing_1.0_all.deb" >/dev/null 2>&1
make_base_repo "$T/repo-base2" utility_2.0_all.deb
base_source "$T/repo-base2"
printf 'MODE=notify\nSOURCE_URL=\n' > "$W/update.conf"
up check >/dev/null 2>&1
check removal-counted 1 "$(st remove_count)"
out=$(up apply 2>&1); rc=$?
check removal-refused-exit 1 "$rc"
check_has removal-refused-says "$out" 'would remove programs'
check removal-nothing-changed "1.0" "$(dpkg-query --admindir="$A/var/lib/dpkg" -W -f '${Version}' utility)"
check_has removal-history "$(cat "$W/state/history")" '\|refused\|an update would remove programs$'

# ---- 12. settings --------------------------------------------------------------------------------------------------------------------------
new_world
out=$(up set mode auto 2>&1); rc=$?
check set-mode-exit 0 "$rc"
check set-mode-file "auto" "$(sed -n 's/^MODE=//p' "$W/update.conf")"
check set-keeps-other-lines yes "$(grep -q '^SECURITY=yes$' "$W/update.conf" && grep -q '^SOURCE_URL=file:' "$W/update.conf" && echo yes || echo no)"
check_has set-says "$out" 'Done: mode is now auto'
up check >/dev/null 2>&1
up set mode off >/dev/null 2>&1
check set-patches-status off "$(st mode)"
check set-status-kept-the-rest 0.2.1 "$(st candidate)"
check set-mode-once "1" "$(grep -c '^MODE=' "$W/update.conf")"
out=$(up set mode sometimes 2>&1); rc=$?
check set-mode-bad-exit 2 "$rc"
out=$(up set colour red 2>&1); rc=$?
check set-unknown-exit 2 "$rc"
out=$(up set mode 2>&1); rc=$?
check set-missing-value-exit 2 "$rc"
up set security no >/dev/null 2>&1
check set-security-file "no" "$(sed -n 's/^SECURITY=//p' "$W/update.conf")"
check_has set-security-apt-file "$(cat "$A/etc/apt/apt.conf.d/99personal-os-security")" 'APT::Periodic::Unattended-Upgrade "0";'
up set security yes >/dev/null 2>&1
check set-security-apt-file-removed no "$([ -e "$A/etc/apt/apt.conf.d/99personal-os-security" ] && echo yes || echo no)"
rm -f "$W/update.conf"
up set mode notify >/dev/null 2>&1
check set-makes-file notify "$(sed -n 's/^MODE=//p' "$W/update.conf")"

# ---- 13. what the daily timer does ----------------------------------------------------------------------------------------------------------
new_world
printf 'MODE=off\nSOURCE_URL=file://%s/\n' "$T/repo" > "$W/update.conf"
out=$(up run 2>&1); rc=$?
check run-off-exit 0 "$rc"
check_has run-off-says "$out" 'switched off'
check run-off-no-status no "$([ -f "$W/state/status" ] && echo yes || echo no)"
printf 'MODE=notify\nSOURCE_URL=file://%s/\n' "$T/repo" > "$W/update.conf"
up run >/dev/null 2>&1
check run-notify-looks 1 "$(st os_update)"
check run-notify-does-not-install 0.2.0 "$(installed)"
printf 'MODE=auto\nSOURCE_URL=file://%s/\n' "$T/repo" > "$W/update.conf"
up run >/dev/null 2>&1
check run-auto-installs 0.2.1 "$(installed)"
new_world
printf 'MODE=auto\nSOURCE_URL=file://%s/\n' "$T/repo" > "$W/update.conf"
mkdir -p "$W/power/BAT0"; printf 'Discharging\n' > "$W/power/BAT0/status"; printf '20\n' > "$W/power/BAT0/capacity"
out=$(up run 2>&1); rc=$?
check run-low-battery-exit 0 "$rc"
check run-low-battery-looks-only 1 "$(st os_update)"
check run-low-battery-does-not-install 0.2.0 "$(installed)"
check_has run-low-battery-log "$(cat "$W/update.log")" 'not installing now: the battery is nearly empty'
printf '90\n' > "$W/power/BAT0/capacity"
up run >/dev/null 2>&1
check run-good-battery-installs 0.2.1 "$(installed)"
new_world
printf 'MODE=auto\nSOURCE_URL=file://%s/\n' "$T/repo" > "$W/update.conf"
mkdir -p "$W/power/BAT0"; printf 'Discharging\n' > "$W/power/BAT0/status"; printf '20\n' > "$W/power/BAT0/capacity"
printf 'Charging\n' > "$W/power/BAT0/status"
up run >/dev/null 2>&1
check run-charging-installs 0.2.1 "$(installed)"

# no MODE line at all: the way Personal OS is delivered, it installs by itself
new_world
printf 'SOURCE_URL=file://%s/\n' "$T/repo" > "$W/update.conf"
up run >/dev/null 2>&1
check run-without-a-mode-line-installs 0.2.1 "$(installed)"
# a mode that is none of the three: the careful one, it only looks
new_world
printf 'MODE=whenever\nSOURCE_URL=file://%s/\n' "$T/repo" > "$W/update.conf"
up run >/dev/null 2>&1
check run-with-a-strange-mode-only-looks 0.2.0 "$(installed)"
check run-with-a-strange-mode-still-looks 1 "$(st os_update)"

# ---- 14. two at once -------------------------------------------------------------------------------------------------------------------------
new_world
mkdir -p "$W/state"
( flock "$W/state/lock" sleep 6 ) &
holder=$!
sleep 1
out=$(up check 2>&1); rc=$?
check busy-exit 75 "$rc"
check_has busy-says "$out" 'another update is running'
kill "$holder" 2>/dev/null; wait "$holder" 2>/dev/null

# ---- 15. a restart is needed ----------------------------------------------------------------------------------------------------------------------
new_world
touch "$W/boot/vmlinuz-6.12.1-amd64"
up check >/dev/null 2>&1
check reboot-same-kernel 0 "$(st reboot)"
touch "$W/boot/vmlinuz-6.12.2-amd64"
up check >/dev/null 2>&1
check reboot-newer-kernel 1 "$(st reboot)"
rm -f "$W/boot/vmlinuz-6.12.2-amd64"; touch "$W/boot/vmlinuz-6.11.9-amd64"
up check >/dev/null 2>&1
check reboot-older-kernel-installed 0 "$(st reboot)"
touch "$W/run/reboot-required"
up check >/dev/null 2>&1
check reboot-required-file 1 "$(st reboot)"
check_has reboot-says "$(up status 2>&1)" 'Restart the computer to finish updating'
rm -f "$W/run/reboot-required"

# ---- 16. telling the person --------------------------------------------------------------------------------------------------------------------------
new_world
up check >/dev/null 2>&1
up notify
n=$(cat "$W/notify.log" 2>/dev/null)
check notify-once 1 "$(printf '%s\n' "$n" | grep -c .)"
check_has notify-title "$n" 'Updates are ready'
check_has notify-text "$n" 'Personal OS 0\.2\.1 is ready\. Open Settings, Updates, to install\.'
check_has notify-app "$n" -- '--app-name=personal-os-update'
# not for ever: the notice has no expire time of its own, so the notices' own setting decides how long it stays
check_lacks notify-not-sticky "$n" 'expire-time|-t 0'
up notify
check notify-not-twice 1 "$(grep -c . "$W/notify.log")"
# Several at once (the file that starts them changes more than once during a check): one notice, whatever
# the order. The stand-in is slow on purpose, so that a second one would find the key not written yet.
new_world
up check >/dev/null 2>&1
cat > "$W/bin/notify-send-fake" <<STANDIN
#!/bin/sh
sleep 0.3
printf '%s\n' "\$*" >> "$W/notify.log"
STANDIN
for _i in 1 2 3 4 5 6 7 8; do up notify & done
wait
check notify-at-once-sends-one 1 "$(grep -c . "$W/notify.log")"
check notify-at-once-key-written yes "$([ -s "$W/user-state/update-notified" ] && echo yes || echo no)"
cat > "$W/bin/notify-send-fake" <<STANDIN
#!/bin/sh
printf '%s\n' "\$*" >> "$W/notify.log"
STANDIN
mkpkg 0.2.2 "Even newer." >/dev/null 2>&1
sh "$MAKEREPO" --deb "$T/debs/personal-os_0.2.2_all.deb" --out "$T/repo" --sign "$FPR" --gnupghome "$T/key/home" >/dev/null 2>&1
up check >/dev/null 2>&1
up notify
check notify-new-thing-again 2 "$(grep -c . "$W/notify.log")"
check_has notify-new-version "$(tail -n 1 "$W/notify.log")" 'Personal OS 0\.2\.2'
sh "$MAKEREPO" --deb "$T/debs/personal-os_0.2.1_all.deb" --out "$T/repo" --sign "$FPR" --gnupghome "$T/key/home" >/dev/null 2>&1
# auto: no "ready" notice (it installs by itself), a "done" notice after
new_world
printf 'MODE=auto\nSOURCE_URL=file://%s/\n' "$T/repo" > "$W/update.conf"
up check >/dev/null 2>&1
up notify
check notify-auto-ready-silent no "$([ -s "$W/notify.log" ] && echo yes || echo no)"
up apply >/dev/null 2>&1
up notify
check_has notify-auto-done "$(cat "$W/notify.log")" 'Your computer was updated'
check_has notify-auto-done-text "$(cat "$W/notify.log")" 'Personal OS is at version 0\.2\.1'
check_has notify-auto-done-says-log-out "$(cat "$W/notify.log")" 'Log out and in again to use everything that is new'
# an update of the other programs only: nothing about logging out
new_world
make_base_repo "$T/repo-base" utility_1.1_all.deb
base_source "$T/repo-base"
printf 'MODE=auto\nSOURCE_URL=\n' > "$W/update.conf"
up apply >/dev/null 2>&1
check notify-others-only-was-installed 1.1 "$(cat "$A/usr/share/utility/version" 2>/dev/null)"
up notify
check_has notify-others-only-says-updated "$(cat "$W/notify.log" 2>/dev/null)" 'Your computer was updated'
check_lacks notify-others-only-no-log-out "$(cat "$W/notify.log" 2>/dev/null)" 'Log out and in again'
# off: nothing
new_world
up check >/dev/null 2>&1
printf 'MODE=off\nSOURCE_URL=file://%s/\n' "$T/repo" > "$W/update.conf"
up notify
check notify-off-silent no "$([ -s "$W/notify.log" ] && echo yes || echo no)"
# restart
new_world
touch "$W/run/reboot-required"
up check >/dev/null 2>&1
up notify
check_has notify-restart "$(cat "$W/notify.log")" 'Restart to finish updating'
# failed
new_world
: > "$W/fail-install"
up apply >/dev/null 2>&1
up notify
check_has notify-failed "$(cat "$W/notify.log")" 'An update could not be installed'
# nothing known yet
new_world
up notify
check notify-no-status-silent no "$([ -s "$W/notify.log" ] && echo yes || echo no)"

# ---- 17. the mark on the panel --------------------------------------------------------------------------------------------------------------------------------
new_world
check badge-no-status '{"text":"","class":"none","tooltip":""}' "$(up badge)"
up check >/dev/null 2>&1
check badge-ready '{"text":"U","class":"ready","tooltip":"Updates are ready: Personal OS 0.2.1"}' "$(up badge)"
touch "$W/run/reboot-required"
up check >/dev/null 2>&1
check badge-restart '{"text":"R","class":"restart","tooltip":"Restart to finish updating"}' "$(up badge)"
rm -f "$W/run/reboot-required"
up apply >/dev/null 2>&1
check badge-nothing '{"text":"","class":"none","tooltip":""}' "$(up badge)"
new_world
make_base_repo "$T/repo-base" utility_1.1_all.deb
base_source "$T/repo-base"
up check >/dev/null 2>&1
check badge-both '{"text":"U","class":"ready","tooltip":"Updates are ready: Personal OS 0.2.1, 1 other"}' "$(up badge)"

# ---- 17b. the taskbar is told through the poke program, never with a plain signal ----------------------------------------------------------------------------------
# A signal reaches a taskbar that has not taken it over yet and ends it: personal-os-rail-poke tells only one that has. (The check
# can run as the desktop starts: the timer's catch-up after a computer was off at 3 in the morning does.)
new_world
rm -f "$W/poke.log"
cat > "$W/bin/personal-os-rail-poke" <<STANDIN
#!/bin/sh
printf '%s\n' "\$*" >> "$W/poke.log"
STANDIN
chmod 0755 "$W/bin/personal-os-rail-poke"
env PATH="$W/bin:$PATH" sh "$UPDATE" check >/dev/null 2>&1
check update-tells-the-taskbar-through-the-poke-program 8 "$(sort -u "$W/poke.log" 2>/dev/null | tr '\n' ' ' | sed 's/ $//')"
rm -f "$W/bin/personal-os-rail-poke" "$W/poke.log"
env PATH="$W/bin:$PATH" sh "$UPDATE" check >/dev/null 2>&1
check update-without-the-poke-program-still-ends-well 0 "$?"

# ---- 18. after the package is installed -----------------------------------------------------------------------------------------------------------------------------
new_world
printf 'What is new in 0.2.0: everything.\n' > "$W/release-notes.txt"
up after-install
check after-install-version 0.2.0 "$(cat "$W/state/installed-version")"
check after-install-notes yes "$(grep -q 'everything' "$W/state/notes" && echo yes || echo no)"
check after-install-first-no-history no "$([ -s "$W/state/history" ] && echo yes || echo no)"
check after-install-source-made yes "$([ -f "$A/etc/apt/sources.list.d/personal-os.sources" ] && echo yes || echo no)"
dpkg --root="$A" --force-not-root --force-script-chrootless --force-depends --force-unsafe-io -i "$T/debs/personal-os_0.2.1_all.deb" >/dev/null 2>&1
up after-install
check after-install-new-version 0.2.1 "$(cat "$W/state/installed-version")"
check_has after-install-history "$(cat "$W/state/history")" '\|installed\|Personal OS 0\.2\.0 -> 0\.2\.1$'
up check >/dev/null 2>&1
printf 'x=1\n' >> "$W/state/status"
dpkg --root="$A" --force-not-root --force-script-chrootless --force-depends --force-unsafe-io -i "$T/debs/personal-os_0.2.0_all.deb" >/dev/null 2>&1
up after-install
check after-install-patches-status 0.2.0 "$(st installed)"
check after-install-kept-count 0 "$(st kept)"
printf '/etc/a\n/etc/b\n' > "$W/state/kept-files"
up after-install
check after-install-kept-counted 2 "$(st kept)"

# ---- 19. the log and the state folder ------------------------------------------------------------------------------------------------------------------------------------------
new_world
up check >/dev/null 2>&1
check log-written yes "$([ -s "$W/update.log" ] && echo yes || echo no)"
leftover=; for f in "$W"/state/status.new*; do [ -e "$f" ] && leftover=$f; done
check status-has-no-temp-files "" "$leftover"

# ---- 20. the update part of the boot test, played in this made-up PC ---------------------------------------------------
# image/boot-test.py runs the whole way of an update inside the installed system: a source signed with a key that
# nobody trusts is refused, the right source is read, the notice and the mark appear, the update is installed,
# put back, and everything is left as it was. Here that same text is run against this made-up PC (only the paths
# and the address are changed), so that what it prints and what the judge of the boot test expects are known to
# agree before the long cloud test. Three runs: as it should be, a source that is signed with the wrong key, and
# an installation that fails; the last two must be caught.
BOOTTEST=$REPO/image/boot-test.py
if command -v python3 >/dev/null 2>&1; then
  S=$T/staged
  mkdir -p "$S/pkgroot/usr/local/bin" "$S/pkgroot/etc" "$S/pkgroot.deb"
  printf '#!/bin/sh\necho settings\n' > "$S/pkgroot/usr/local/bin/personal-os-settings"
  chmod 0755 "$S/pkgroot/usr/local/bin/personal-os-settings"
  printf 'setting\n' > "$S/pkgroot/etc/thing.conf"
  cp "$T/debs/personal-os_0.2.0_all.deb" "$S/pkgroot.deb/"
  cat > "$T/play-e2e.py" <<'PLAY'
import importlib.util, os, subprocess, sys

sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("bt", sys.argv[1])
bt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bt)
mode, staged, out = sys.argv[2:5]
W, A, UPDATE = os.environ["W"], os.environ["A"], os.environ["UPDATE"]
os.environ["PERSONAL_OS_STAGED"] = staged
serve, public, old, new, said = bt.update_test_source(out)
if not serve:
    print(mode + ": no source: " + said)
    sys.exit(0)
if mode == "wrong-key":                 # the good source is the one that nobody can verify, and the other way round
    os.rename(serve + "/good", serve + "/tmp")
    os.rename(serve + "/bad", serve + "/good")
    os.rename(serve + "/tmp", serve + "/bad")
if mode == "failing-install":
    open(W + "/fail-install", "w").close()
server, port = bt.serve_folder(serve)
if server is None:
    print(mode + ": the source could not be served")
    sys.exit(0)
stubs = os.path.join(W, "stubs")
os.makedirs(stubs, exist_ok=True)


def stub(name, body):
    path = os.path.join(stubs, name)
    with open(path, "w") as fh:
        fh.write("#!/bin/sh\n" + body + "\n")
    os.chmod(path, 0o755)


real_query = subprocess.run(["sh", "-c", "command -v dpkg-query"], capture_output=True, text=True).stdout.strip()
stub("personal-os-update", 'exec sh "%s" "$@"' % UPDATE)
stub("pgrep", "echo 1")
stub("sleep", "exit 0")
stub("pkill", "exit 0")                 # (the real one would match the text of this very script and end it)
stub("personal-os-settings", "exit 0")  # the page that the real run takes a picture of
stub("makoctl", 'cat "%s/notify.log" 2>/dev/null' % W)
stub("dpkg-query", 'exec "%s" --admindir="%s/var/lib/dpkg" "$@"' % (real_query, A))
text = bt.update_parts((public, port), "")[1]
for before, after in (("STATE=/var/lib/personal-os/update", "STATE=%s/state" % W),
                      ("MARK=/usr/share/personal-os/update-test-marker", "MARK=%s/usr/share/personal-os/update-test-marker" % A),
                      ("/usr/local/bin/personal-os-settings", "%s/usr/local/bin/personal-os-settings" % A),
                      ("/etc/apt/sources.list.d/personal-os.sources", "%s/etc/apt/sources.list.d/personal-os.sources" % A),
                      ("/etc/apt/sources.list /etc/apt/sources.list.d/*", "%s/etc/apt/sources.list %s/etc/apt/sources.list.d/*" % (A, A)),
                      # (the installer's files and the menus: those of this made-up system, not of the computer the test runs on)
                      ("for _f in /etc/calamares /usr/share/calamares /usr/local/bin/personal-os-install /usr/share/applications/personal-os-install.desktop /usr/local/share/applications/calamares-install-debian.desktop;",
                       "for _f in %s/etc/calamares %s/usr/share/calamares %s/usr/local/bin/personal-os-install %s/usr/share/applications/personal-os-install.desktop %s/usr/local/share/applications/calamares-install-debian.desktop;" % ((A,) * 5)),
                      ("cat /etc/skel/.config/labwc/menu.xml \"/home/$U/.config/labwc/menu.xml\"", "cat %s/etc/skel/.config/labwc/menu.xml %s/home/x/.config/labwc/menu.xml" % (A, A)),
                      ("/etc/personal-os/update.conf", "%s/system-update.conf" % W),
                      ("UD=/var/tmp/update-e2e", "UD=%s/ud" % W),
                      (r"10\.0\.2\.2", r"127\.0\.0\.1"),
                      ("10.0.2.2", "127.0.0.1")):
    assert before in text, before
    text = text.replace(before, after)
env = dict(os.environ, PATH=stubs + ":" + os.environ["PATH"])
env.pop("PERSONAL_OS_UPDATE_NOW", None)
try:
    done = subprocess.run(["sh", "-c", 'asuser() { "$@"; }\n' + text], env=env, capture_output=True, text=True, timeout=1200)
finally:
    server.kill()
with open(out + ".%s.txt" % mode, "w") as fh:
    fh.write(done.stdout + "\n--- errors:\n" + done.stderr)
static = ("update timer: enabled active\nupdate notice unit: enabled\nnotices program running: 1\n"
          "update settings of the image: MODE=auto SECURITY=yes \n"
          "update timer times: { OnCalendar=*-*-* 03:00:00 ; next_elapse=Sat 2026-12-12 03:04:00 UTC }; after the start: { OnBootSec=15min }\n"
          "update package: installed %s\nupdate client says: No check has been made yet.\n"
          'update client badge: {"text":"","class":"none","tooltip":""}\n'
          "update version kept for going back: personal-os_%s_all.deb \n" % (old, old))
problems = bt.judge_updates(static + done.stdout)
print(mode + ": " + ("ok" if not problems else "; ".join(problems)))
PLAY
  for mode in normal wrong-key failing-install; do
    new_world
    tools_in_world      # (the image has the tools; the boot test's own package asks for them, as the real one does)
    got=$(W=$W A=$A UPDATE=$UPDATE python3 -I "$T/play-e2e.py" "$BOOTTEST" "$mode" "$S" "$T/e2e" 2>&1 | tail -n 3)
    case $mode in
      normal) check "boot-update-$mode" "normal: ok" "$got" ;;
      *) check_has "boot-update-$mode-is-caught" "$got" "^$mode: update: " ;;
    esac
    # what was left behind
    check "boot-update-$mode-source-file-gone" no "$([ -f "$A/etc/apt/sources.list.d/personal-os.sources" ] && echo yes || echo no)"
    check "boot-update-$mode-folder-gone" no "$([ -e "$W/ud" ] && echo yes || echo no)"
    check "boot-update-$mode-ends-with-the-first-version" 0.2.0 "$(installed)"
  done
else
  echo "(python3 is missing: the update part of the boot test was not played)"
fi

# ---- 21. personal-os-update-now: the one way to update without a password ----------------------------------------------------------------------
# It runs as the administrator without a question (the system's password window says yes to a person who sits at the computer), so
# it must do nothing but start the update program with one of two words, and nothing of the caller's may reach it.
NOWPROG=$REPO/launcher/bin/personal-os-update-now
N=$T/now
# The program decides by who runs it (id -u), and nothing of the caller's may change that, so its cases for the
# administrator must be run by the administrator: here when the tests are run as root, otherwise (the cloud recipe
# runs them as a person) through sudo, which carries nothing over: the variables a case sets are given on the
# command line with "env", after sudo. Without either, the section is left out and says so.
if [ "$(id -u)" = 0 ]; then
  CAN_ADMIN=yes
elif command -v sudo >/dev/null 2>&1 && sudo -n true >/dev/null 2>&1; then
  CAN_ADMIN=yes
else
  CAN_ADMIN=no
fi
asroot() { # COMMAND...: the command, run as the administrator
  if [ "$(id -u)" = 0 ]; then "$@"; else sudo -n "$@"; fi
}
if [ "$CAN_ADMIN" = no ]; then
  echo "(neither the administrator nor sudo is here: the cases of personal-os-update-now were not played)"
else
rm -rf "$N"; mkdir -p "$N/bin" "$N/evil" "$N/alone"
cp "$NOWPROG" "$N/bin/personal-os-update-now"
cp "$NOWPROG" "$N/alone/personal-os-update-now"
cat > "$N/bin/personal-os-update" <<'STANDIN'
#!/bin/sh
# a made-up update program: writes down how it was started, and ends with the number in the file "rc"
here=$(dirname "$0")
{
  printf 'args:'; for a in "$@"; do printf ' [%s]' "$a"; done; printf '\n'
  printf 'umask: %s\n' "$(umask)"
  printf 'cwd: %s\n' "$(pwd)"
  env | sort
} > "$here/seen.txt"
exit "$(cat "$here/rc" 2>/dev/null || echo 0)"
STANDIN
for _n in id dirname env; do
  printf '#!/bin/sh\necho %s >> "%s/evil-called"\nexit 9\n' "$_n" "$N" > "$N/evil/$_n"
done
printf '#!/bin/sh\necho update >> "%s/evil-called"\nexit 9\n' "$N" > "$N/evil/personal-os-update"
printf '#!/bin/sh\nfor a in "$@"; do printf "[%%s] " "$a"; done > "%s/pk.txt"\nexit 0\n' "$N" > "$N/fakepk"
chmod 0755 "$N"/bin/* "$N"/alone/* "$N"/evil/* "$N/fakepk"
now() { rm -f "$N/bin/seen.txt" "$N/evil-called"; asroot sh "$N/bin/personal-os-update-now" "$@"; }
seen() { cat "$N/bin/seen.txt" 2>/dev/null; }

now apply >/dev/null 2>&1; rc=$?
check now-apply-exit 0 "$rc"
check now-apply-asks-for-apply "args: [apply]" "$(seen | sed -n 1p)"
now >/dev/null 2>&1
check now-default-is-apply "args: [apply]" "$(seen | sed -n 1p)"
now check >/dev/null 2>&1
check now-check-asks-for-check "args: [check]" "$(seen | sed -n 1p)"
for r in 1 4 75; do
  echo "$r" > "$N/bin/rc"
  now apply >/dev/null 2>&1; rc=$?
  check "now-passes-on-exit-$r" "$r" "$rc"
done
rm -f "$N/bin/rc"

# only the two words
for w in rollback set run notify status 'apply; id' 'check apply' -- -x '' APPLY /bin/sh '$(id)'; do
  out=$(now "$w" 2>&1); rc=$?
  check "now-refuses-[$w]-exit" 2 "$rc"
  check "now-refuses-[$w]-starts-nothing" no "$([ -e "$N/bin/seen.txt" ] && echo yes || echo no)"
done
for pair in "apply check" "check extra" "apply apply" "set mode off"; do
  # shellcheck disable=SC2086  # two words on purpose
  out=$(now $pair 2>&1); rc=$?
  check "now-refuses-two-words-[$pair]-exit" 2 "$rc"
  check "now-refuses-two-words-[$pair]-starts-nothing" no "$([ -e "$N/bin/seen.txt" ] && echo yes || echo no)"
done
check_has now-refusal-says "$(now rollback 2>&1)" 'unknown word: rollback \(apply or check\)'
out=$(now --help 2>&1); rc=$?
check now-help-exit 0 "$rc"
check_has now-help-says "$out" 'Usage: personal-os-update-now \[apply \| check\]'
check now-help-starts-nothing no "$([ -e "$N/bin/seen.txt" ] && echo yes || echo no)"

# nothing of the caller's reaches the update program, whatever the caller set
rm -f "$N/bin/seen.txt" "$N/evil-called"
(umask 077
 asroot env PERSONAL_OS_UPDATE_AS_ROOT=1 PERSONAL_OS_UPDATE_CONF=/x PERSONAL_OS_UPDATE_STATE=/x PERSONAL_OS_UPDATE_APT_GET=/evil/apt-get \
   PERSONAL_OS_UPDATE_KEY=/x PERSONAL_OS_UPDATE_SOURCES=/x PERSONAL_OS_UPDATE_ALLOW_ANY_URL=1 PERSONAL_OS_UPDATE_NOW=1 \
   PERSONAL_OS_PKEXEC=/x LD_PRELOAD=/x/evil.so LD_LIBRARY_PATH=/x BASH_ENV=/x ENV=/x IFS=x HOME=/x LANG=xx LC_ALL=xx \
   PATH="$N/evil:$PATH" sh "$N/bin/personal-os-update-now" apply) >/dev/null 2>&1
check now-env-ran-the-update-program yes "$([ -s "$N/bin/seen.txt" ] && echo yes || echo no)"
check now-env-no-test-variables 0 "$(seen | grep -c '^PERSONAL_OS_')"
check now-env-no-loader-or-shell-variables 0 "$(seen | grep -cE '^(LD_[A-Z_]*|BASH_ENV|ENV|IFS|HOME|LC_ALL)=')"
check now-env-lang C.UTF-8 "$(seen | sed -n 's/^LANG=//p')"
check now-env-path /usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin "$(seen | sed -n 's/^PATH=//p')"
check now-env-only-these "LANG PATH" "$(seen | sed -n '/^[A-Z_]*=/s/=.*//p' | grep -v '^PWD$' | tr '\n' ' ' | sed 's/ $//')"
check now-umask 0022 "$(seen | sed -n 's/^umask: //p')"
check now-works-from-the-root-folder / "$(seen | sed -n 's/^cwd: //p')"
check now-no-program-of-the-callers-was-run no "$([ -e "$N/evil-called" ] && echo yes || echo no)"
# the update program is the one next to it, not one that is found in the caller's path
rm -f "$N/bin/seen.txt" "$N/evil-called"
asroot env PATH="$N/evil:$PATH" sh "$N/bin/personal-os-update-now" check >/dev/null 2>&1
check now-uses-the-one-next-to-it "args: [check]" "$(seen | sed -n 1p)"
check now-did-not-run-the-other no no "$([ -e "$N/evil-called" ] && echo yes || echo no)"
out=$(asroot sh "$N/alone/personal-os-update-now" apply 2>&1); rc=$?
check now-alone-exit 1 "$rc"
check_has now-alone-says "$out" 'personal-os-update is not next to this program'
# the root folder's own ownership is not looked at here (the audit looks at who may change the files)

# started by a person in a terminal (not the administrator): it asks the system's password window, for this same program
if command -v setpriv >/dev/null 2>&1 && asroot setpriv --reuid=65534 --regid=65534 --clear-groups true 2>/dev/null; then
  chmod 0711 "$T"; chmod -R a+rX "$N" 2>/dev/null; chmod 0777 "$N"
  rm -f "$N/bin/seen.txt" "$N/pk.txt"
  asroot setpriv --reuid=65534 --regid=65534 --clear-groups env PERSONAL_OS_PKEXEC="$N/fakepk" sh "$N/bin/personal-os-update-now" check >/dev/null 2>&1; rc=$?
  check now-person-exit 0 "$rc"
  check now-person-asks-the-password-window-for-itself "[$N/bin/personal-os-update-now] [check] " "$(cat "$N/pk.txt" 2>/dev/null)"
  check now-person-starts-no-update-itself no "$([ -e "$N/bin/seen.txt" ] && echo yes || echo no)"
  out=$(asroot setpriv --reuid=65534 --regid=65534 --clear-groups env PERSONAL_OS_PKEXEC="$N/no-such-program" sh "$N/bin/personal-os-update-now" 2>&1); rc=$?
  check now-person-without-pkexec-exit 3 "$rc"
  check_has now-person-without-pkexec-says "$out" 'pkexec is not installed'
  chmod 0700 "$T"
else
  echo "(setpriv is missing, or cannot change user here: the terminal case of personal-os-update-now was not played)"
fi
# as the administrator the name of the program that asks is not looked at
rm -f "$N/bin/seen.txt" "$N/pk.txt"
asroot env PERSONAL_OS_PKEXEC="$N/fakepk" sh "$N/bin/personal-os-update-now" apply >/dev/null 2>&1
check now-administrator-does-not-ask-anybody no "$([ -e "$N/pk.txt" ] && echo yes || echo no)"
check now-administrator-runs-the-update "args: [apply]" "$(seen | sed -n 1p)"
# the password window's policy names exactly this program, and it is one the build installs
_polpath=$(sed -n '/<action id="org.personal-os.update-now">/,/<\/action>/ s#.*exec.path">\(.*\)</annotate>#\1#p' "$REPO/desktop/data/org.personal-os.policy")
check now-policy-program /usr/local/bin/personal-os-update-now "$_polpath"
check now-policy-program-is-in-the-launcher-folder yes "$([ -x "$REPO/launcher/bin/${_polpath##*/}" ] && echo yes || echo no)"
fi

echo "update tests: $pass passed, $fail failed"
[ "$fail" -eq 0 ]
