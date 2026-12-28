#!/bin/sh
# Tests of the Personal OS package: how it is built (build-package.sh) and what
# it does to a computer that has other packages (package-overrides), in a
# fake root folder, with fake "other packages" that own some of the same files.
#
#   sh image/update/tests/package-tests.sh
#
# Needs dpkg-deb and a dpkg that knows --root and --force-script-chrootless
# (1.21.x or newer). Changes nothing outside a temporary folder.
set -u

HERE=$(cd "$(dirname "$0")" && pwd)
UPD=$(cd "$HERE/.." && pwd)
T=$(mktemp -d "${TMPDIR:-/tmp}/personal-os-package-tests.XXXXXX")
trap 'rm -rf "$T"' EXIT INT TERM

pass=0
fail=0
check() { # NAME EXPECTED ACTUAL
  if [ "$2" = "$3" ]; then pass=$((pass + 1)); else fail=$((fail + 1)); printf 'FAIL %s\n  expected: %s\n  actual:   %s\n' "$1" "$2" "$3"; fi
}
check_has() { # NAME TEXT PATTERN
  if printf '%s\n' "$2" | grep -Eq -- "$3"; then pass=$((pass + 1)); else fail=$((fail + 1)); printf 'FAIL %s\n  wanted a match for: %s\n  in: %s\n' "$1" "$3" "$(printf '%s' "$2" | head -c 600)"; fi
}
check_lacks() { # NAME TEXT PATTERN
  if printf '%s\n' "$2" | grep -Eq -- "$3"; then fail=$((fail + 1)); printf 'FAIL %s\n  did not want a match for: %s\n  in: %s\n' "$1" "$3" "$(printf '%s' "$2" | head -c 600)"; else pass=$((pass + 1)); fi
}

command -v dpkg-deb >/dev/null 2>&1 || { echo "dpkg-deb is needed"; exit 2; }

BUILD="sh $UPD/build-package.sh"
R=$T/root
# --force-unsafe-io: without it dpkg reopens every file it has unpacked, for writing, to sync it,
# and an ordinary user may not open for writing a file whose mode is read-only (the sudoers rules
# in the package are 0440). A root user may, so this only shows when the tests run as an ordinary
# user on a computer that does not already set unsafe-io. Nothing is lost: the files are in a
# temporary folder.
D="dpkg --root=$R --force-not-root --force-script-chrootless --force-depends --force-unsafe-io"
dpkg_q() { DPKG_ROOT=$R "$@"; }

# ---- fake packages of other makers -------------------------------------------
# fakeowner owns /etc/issue and /etc/nftables.conf (settings files) and
# /usr/lib/os-release (a plain file); version 2 changes the contents.
make_owner() { # VERSION
  _d=$T/owner$1
  rm -rf "$_d"
  mkdir -p "$_d/DEBIAN" "$_d/etc" "$_d/usr/lib"
  printf 'owner-issue-%s\n' "$1" > "$_d/etc/issue"
  printf 'owner-nft-%s\n' "$1" > "$_d/etc/nftables.conf"
  printf 'owner-osrelease-%s\n' "$1" > "$_d/usr/lib/os-release"
  printf '/etc/issue\n/etc/nftables.conf\n' > "$_d/DEBIAN/conffiles"
  printf 'Package: fakeowner\nVersion: %s\nArchitecture: all\nMaintainer: t <t@example.invalid>\nDescription: fake\n' "$1" > "$_d/DEBIAN/control"
  dpkg-deb --root-owner-group --build "$_d" "$T/fakeowner_$1_all.deb" >/dev/null 2>&1
}
make_owner 1
make_owner 2

# ---- the tree of Personal OS --------------------------------------------------
tree() { # VERSION  -> $T/tree with the contents of that version
  rm -rf "$T/tree"
  mkdir -p "$T/tree/usr/local/bin" "$T/tree/etc/personal-os/modules" "$T/tree/etc/sudoers.d" \
    "$T/tree/usr/lib" "$T/tree/usr/share/foo" "$T/tree/usr/share/personal-os" "$T/tree/etc/skel/.config/x"
  printf '#!/bin/sh\necho hello %s\n' "$1" > "$T/tree/usr/local/bin/hello"
  chmod 0755 "$T/tree/usr/local/bin/hello"
  printf 'ours-issue-%s\n' "$1" > "$T/tree/etc/issue"
  printf 'ours-nft-%s\n' "$1" > "$T/tree/etc/nftables.conf"
  printf 'ours-osrelease-%s\n' "$1" > "$T/tree/usr/lib/os-release"
  printf 'steady\n' > "$T/tree/usr/share/foo/steady"
  printf 'rules\n' > "$T/tree/etc/sudoers.d/10-personal-os"
  chmod 0440 "$T/tree/etc/sudoers.d/10-personal-os"
  printf 'start\n' > "$T/tree/etc/skel/.config/x/autostart"
  chmod 0755 "$T/tree/etc/skel/.config/x/autostart"
  printf 'plain-%s\n' "$1" > "$T/tree/usr/share/personal-os/plain.txt"
  case $1 in
    1) printf 'only-in-1\n' > "$T/tree/etc/only-in-1.conf" ;;
    2) printf 'new-in-2\n' > "$T/tree/etc/new-in-2.conf" ;;
  esac
}

# ---- 1. building ---------------------------------------------------------------
tree 1
mkdir -p "$T/out"
out=$($BUILD --root "$T/tree" --version 1.0.0 --out "$T/out" 2>&1); rc=$?
check build-exit 0 "$rc"
check_has build-says-file "$out" 'personal-os_1\.0\.0_all\.deb'
DEB1=$T/out/personal-os_1.0.0_all.deb
check build-file-exists yes "$([ -f "$DEB1" ] && echo yes || echo no)"
listing=$(dpkg-deb -c "$DEB1" | awk '{ print $6 }')
check_has build-plain-file-is-plain "$listing" '^\./usr/local/bin/hello$'
check_has build-plain-share-file "$listing" '^\./usr/share/personal-os/plain\.txt$'
check_lacks build-no-etc-file "$listing" '^\./etc/[^/]+'
check_lacks build-no-os-release-file "$listing" '^\./usr/lib/os-release$'
check_has build-override-etc "$listing" '^\./usr/share/personal-os/overrides/etc/issue$'
check_has build-override-lib "$listing" '^\./usr/share/personal-os/overrides/usr/lib/os-release$'
check_has build-override-share "$listing" '^\./usr/share/personal-os/overrides/usr/share/foo/steady$'
check_has build-ships-the-program "$listing" '^\./usr/share/personal-os/package-overrides$'
mkdir -p "$T/x1"; dpkg-deb -x "$DEB1" "$T/x1"
lst=$(cat "$T/x1/usr/share/personal-os/overrides.list")
check_has build-list-file-mode "$lst" '^f 0644 /etc/issue$'
check_has build-list-script-mode "$lst" '^f 0755 /etc/skel/\.config/x/autostart$'
check_has build-list-sudoers-mode "$lst" '^f 0440 /etc/sudoers\.d/10-personal-os$'
check_has build-list-empty-dir "$lst" '^d 0755 /etc/personal-os/modules$'
check_lacks build-list-no-plain-file "$lst" '/usr/local/bin/hello'
check build-list-complete 8 "$(printf '%s\n' "$lst" | wc -l | tr -d ' ')"
ctl=$(dpkg-deb -f "$DEB1")
check_has build-control-name "$ctl" '^Package: personal-os$'
check_has build-control-version "$ctl" '^Version: 1\.0\.0$'
check_has build-control-arch "$ctl" '^Architecture: all$'
check_lacks build-control-no-conffiles "$(dpkg-deb -e "$DEB1" "$T/ctl1" 2>&1; ls "$T/ctl1")" 'conffiles'
check_has build-postinst-there "$(ls "$T/ctl1")" 'postinst'
mode_postinst=$(stat -c %a "$T/ctl1/postinst")
check build-postinst-mode 755 "$mode_postinst"
md5=$(cat "$T/ctl1/md5sums")
check_has build-md5sums-has-override "$md5" 'usr/share/personal-os/overrides/etc/issue$'

# notes show in the description
printf 'First line.\n\nSecond paragraph.\n' > "$T/notes.txt"
$BUILD --root "$T/tree" --version 1.0.1 --out "$T/out" --notes "$T/notes.txt" >/dev/null 2>&1
desc=$(dpkg-deb -f "$T/out/personal-os_1.0.1_all.deb" Description)
check_has build-notes-in-description "$desc" 'What is new in 1\.0\.1'
check_has build-notes-text "$desc" 'First line\.'
check_has build-notes-blank-is-dot "$desc" '^ \.$'

# what the package asks for: apt, dpkg and, without --needs, the programs of needs.list
_needs=$(sed -e 's/#.*//' "$UPD/needs.list")
_want="apt, dpkg"
for _n in $_needs; do _want="$_want, $_n"; done
check build-depends-default "$_want" "$(dpkg-deb -f "$DEB1" Depends)"
check build-depends-the-tools "apt, dpkg, grim, slurp, wl-clipboard, wlr-randr, pulseaudio-utils, bluez, libspa-0.2-bluetooth, gir1.2-gtklayershell-0.1, wtype, libarchive-tools" "$(dpkg-deb -f "$DEB1" Depends)"
$BUILD --root "$T/tree" --version 1.0.7 --out "$T/out" --needs none >/dev/null 2>&1
check build-depends-none "apt, dpkg" "$(dpkg-deb -f "$T/out/personal-os_1.0.7_all.deb" Depends)"
$BUILD --root "$T/tree" --version 1.0.8 --out "$T/out" --needs "foo, bar baz,qux.2+x" >/dev/null 2>&1
check build-depends-given "apt, dpkg, foo, bar, baz, qux.2+x" "$(dpkg-deb -f "$T/out/personal-os_1.0.8_all.deb" Depends)"
$BUILD --root "$T/tree" --version 1.0.9 --out "$T/out" --needs "" >/dev/null 2>&1
check build-depends-empty "apt, dpkg" "$(dpkg-deb -f "$T/out/personal-os_1.0.9_all.deb" Depends)"
# every name in needs.list is a package of the image (dpkg, which installs the package at the end of the build, wants them there)
_list=$UPD/../config/package-lists/personal-os.list.chroot
for _n in $_needs; do
  check "needs-in-the-image-list-$_n" 1 "$(grep -cx -- "$_n" "$_list")"
done
check needs-list-not-empty yes "$([ -n "$(printf '%s' "$_needs" | tr -d ' \n')" ] && echo yes || echo no)"
# ... and each of them is something that a program of the package really calls
_bin=$UPD/../../desktop/bin
check needs-grim-is-called yes "$(grep -q 'grim' "$_bin/personal-os-shot" && echo yes || echo no)"
check needs-slurp-is-called yes "$(grep -q 'slurp' "$_bin/personal-os-shot" && echo yes || echo no)"
check needs-wl-clipboard-is-called yes "$(grep -q 'wl-copy' "$_bin/personal-os-shot" && echo yes || echo no)"
check needs-wlr-randr-is-called yes "$(grep -q 'wlr-randr' "$_bin/personal-os-screen" && echo yes || echo no)"
check needs-pulseaudio-utils-is-called yes "$(grep -q 'pactl' "$_bin/personal-os-idle" && echo yes || echo no)"
check needs-bluez-is-called yes "$(grep -q 'org.bluez' "$_bin/personal-os-bluetooth" && echo yes || echo no)"
check needs-gtklayershell-is-called yes "$(grep -q 'gi.require_version("GtkLayerShell", "0.1")' "$_bin/personal-os-terminal-menu" && echo yes || echo no)"
check needs-wtype-is-called yes "$(grep -q '"wtype"' "$_bin/personal-os-terminal-menu" && echo yes || echo no)"
check needs-bsdtar-is-called yes "$(grep -q '^UNPACKER=bsdtar$' "$UPD/../../launcher/bin/personal-os-unpack" && echo yes || echo no)"
# the plug-in is not called by name: it is what carries the sound of headphones, and the program says so
check needs-libspa-bluetooth-is-named yes "$(grep -q 'libspa-0.2-bluetooth' "$_bin/personal-os-bluetooth" && echo yes || echo no)"

# refusals
refuse() { # NAME EXPECTED-TEXT ARGS...
  _n=$1; _t=$2; shift 2
  _o=$($BUILD "$@" 2>&1); _rc=$?
  check "build-refuses-$_n-exit" 1 "$_rc"
  check_has "build-refuses-$_n-text" "$_o" "$_t"
}
refuse no-root 'is not a folder' --root "$T/none" --version 1.0.0 --out "$T/out"
refuse no-out '--out is needed' --root "$T/tree" --version 1.0.0
refuse bad-version-space 'not a package version' --root "$T/tree" --version '1.0 x' --out "$T/out"
refuse bad-version-letter 'must start with a digit' --root "$T/tree" --version 'x1' --out "$T/out"
refuse bad-version-slash 'not a package version' --root "$T/tree" --version '../1' --out "$T/out"
refuse unknown-option 'unknown option' --root "$T/tree" --version 1.0.0 --out "$T/out" --frob
refuse missing-value 'needs a value' --root "$T/tree" --version
refuse plain-needs-slash 'must end in a slash' --root "$T/tree" --version 1.0.0 --out "$T/out" --plain usr/foo
refuse plain-absolute 'without the first slash' --root "$T/tree" --version 1.0.0 --out "$T/out" --plain /usr/foo/
refuse notes-missing 'is not a file' --root "$T/tree" --version 1.0.0 --out "$T/out" --notes "$T/none.txt"
refuse needs-semicolon 'is not a package name' --root "$T/tree" --version 1.0.0 --out "$T/out" --needs 'x;y'
refuse needs-upper-case 'is not a package name' --root "$T/tree" --version 1.0.0 --out "$T/out" --needs 'Foo'
refuse needs-leading-dash 'is not a package name' --root "$T/tree" --version 1.0.0 --out "$T/out" --needs '-x'
refuse needs-version-range 'is not a package name' --root "$T/tree" --version 1.0.0 --out "$T/out" --needs 'foo(>=1)'
refuse needs-alternative 'is not a package name' --root "$T/tree" --version 1.0.0 --out "$T/out" --needs 'foo|bar'
refuse needs-missing-value 'needs a value' --root "$T/tree" --version 1.0.0 --out "$T/out" --needs
mkdir -p "$T/t-empty"
refuse empty-tree 'the tree is empty' --root "$T/t-empty" --version 1.0.0 --out "$T/out"
mkdir -p "$T/t-deb/DEBIAN" "$T/t-deb/usr/local/bin"; : > "$T/t-deb/usr/local/bin/a"
refuse debian-folder 'DEBIAN folder of its own' --root "$T/t-deb" --version 1.0.0 --out "$T/out"
mkdir -p "$T/t-link/etc"; ln -s /etc/passwd "$T/t-link/etc/evil"
refuse link-outside-plain 'a link outside the plain places' --root "$T/t-link" --version 1.0.0 --out "$T/out"
mkdir -p "$T/t-name/usr/local/bin"; : > "$T/t-name/usr/local/bin/a b"
refuse odd-name 'unusual character' --root "$T/t-name" --version 1.0.0 --out "$T/out"
mkdir -p "$T/t-name2/usr/local/bin"; : > "$T/t-name2/usr/local/bin/a;b"
refuse odd-name-semicolon 'unusual character' --root "$T/t-name2" --version 1.0.0 --out "$T/out"
# a link inside a plain place is allowed and stays a link
mkdir -p "$T/t-plainlink/usr/local/bin"; : > "$T/t-plainlink/usr/local/bin/real"; ln -s real "$T/t-plainlink/usr/local/bin/alias"
$BUILD --root "$T/t-plainlink" --version 1.0.0 --out "$T/out2" >/dev/null 2>&1
check build-plain-link-ok yes "$(dpkg-deb -c "$T/out2/personal-os_1.0.0_all.deb" 2>/dev/null | grep -q '\-> real' && echo yes || echo no)"
# loose modes in the work folder do not leak into the package
tree 1; chmod 0666 "$T/tree/usr/local/bin/hello"; chmod 0777 "$T/tree/usr/share/personal-os"
$BUILD --root "$T/tree" --version 1.0.2 --out "$T/out" >/dev/null 2>&1
check build-no-group-write "" "$(dpkg-deb -c "$T/out/personal-os_1.0.2_all.deb" | awk '{ print $1 }' | grep '^.....w' | head -1)"
# the source tree is left alone
check build-source-untouched yes "$([ -f "$T/tree/etc/issue" ] && [ -f "$T/tree/usr/local/bin/hello" ] && echo yes || echo no)"

# ---- 2. installing into a computer that has the other package ----------------------------
rm -rf "$R"; mkdir -p "$R/var/lib/dpkg/info" "$R/var/lib/dpkg/updates"; : > "$R/var/lib/dpkg/status"; : > "$R/var/lib/dpkg/available"
mkdir -p "$R/etc" "$R/usr/lib"
$D -i "$T/fakeowner_1_all.deb" >/dev/null 2>&1
check owner-installed "owner-issue-1" "$(cat "$R/etc/issue")"
printf 'made-by-the-build\n' > "$R/etc/only-in-1.conf"       # nobody's file: exists before the first install
out=$($D -i "$DEB1" 2>&1); rc=$?
check install-exit 0 "$rc"
check install-issue "ours-issue-1" "$(cat "$R/etc/issue")"
check install-nft "ours-nft-1" "$(cat "$R/etc/nftables.conf")"
check install-osrelease "ours-osrelease-1" "$(cat "$R/usr/lib/os-release")"
check install-steady "steady" "$(cat "$R/usr/share/foo/steady")"
check install-plain-file "plain-1" "$(cat "$R/usr/share/personal-os/plain.txt")"
check install-hello-mode 755 "$(stat -c %a "$R/usr/local/bin/hello")"
check install-sudoers-mode 440 "$(stat -c %a "$R/etc/sudoers.d/10-personal-os")"
check install-issue-mode 644 "$(stat -c %a "$R/etc/issue")"
check install-skel-mode 755 "$(stat -c %a "$R/etc/skel/.config/x/autostart")"
check install-empty-dir yes "$([ -d "$R/etc/personal-os/modules" ] && echo yes || echo no)"
check install-first-replaces-unowned "only-in-1" "$(cat "$R/etc/only-in-1.conf")"
check install-nothing-kept-beside "" "$(ls "$R"/etc/*.personal-os-new 2>/dev/null)"
check install-owner-issue-aside "owner-issue-1" "$(cat "$R/usr/share/personal-os/diverted/etc/issue")"
check install-owner-nft-aside "owner-nft-1" "$(cat "$R/usr/share/personal-os/diverted/etc/nftables.conf")"
check install-owner-osrelease-aside "owner-osrelease-1" "$(cat "$R/usr/share/personal-os/diverted/usr/lib/os-release")"
divs=$(dpkg_q dpkg-divert --list | sort)
check_has install-diverts-issue "$divs" 'diversion of /etc/issue to .*/diverted/etc/issue by personal-os'
check_has install-diverts-osrelease "$divs" 'diversion of /usr/lib/os-release to .*diverted/usr/lib/os-release by personal-os'
check install-three-diversions 3 "$(printf '%s\n' "$divs" | wc -l | tr -d ' ')"
check install-steady-not-diverted "" "$(printf '%s\n' "$divs" | grep 'foo/steady')"
check install-record-lines 7 "$(wc -l < "$R/var/lib/personal-os/overrides.md5" | tr -d ' ')"
check install-complete-marker yes "$([ -f "$R/var/lib/personal-os/overrides.complete" ] && echo yes || echo no)"
check install-no-kept-list "" "$(cat "$R/var/lib/personal-os/update/kept-files" 2>/dev/null)"
# shellcheck disable=SC2016  # ${Version} is dpkg-query's own field name
status=$(dpkg_q dpkg-query -W -f '${Version}' personal-os 2>/dev/null)
check install-package-version 1.0.0 "$status"
check install-owner-still-owns-names yes "$(dpkg_q dpkg-query -L fakeowner | grep -q '^/etc/issue$' && echo yes || echo no)"

# the same version again changes nothing
before=$(cd "$R" && find etc usr/lib var/lib/personal-os -type f ! -name 'overrides.complete' -exec md5sum {} + | sort -k2)
$D -i "$DEB1" >/dev/null 2>&1; rc=$?
after=$(cd "$R" && find etc usr/lib var/lib/personal-os -type f ! -name 'overrides.complete' -exec md5sum {} + | sort -k2)
check reinstall-exit 0 "$rc"
check reinstall-changes-nothing "$before" "$after"

# ---- 3. an update: a person's changed file stays ------------------------------------------
printf 'edited by a person\n' > "$R/etc/nftables.conf"
tree 2
$BUILD --root "$T/tree" --version 2.0.0 --out "$T/out" >/dev/null 2>&1
DEB2=$T/out/personal-os_2.0.0_all.deb
out=$($D -i "$DEB2" 2>&1); rc=$?
check update-exit 0 "$rc"
check update-person-keeps-file "edited by a person" "$(cat "$R/etc/nftables.conf")"
check update-new-beside "ours-nft-2" "$(cat "$R/etc/nftables.conf.personal-os-new")"
check update-kept-listed "/etc/nftables.conf" "$(cat "$R/var/lib/personal-os/update/kept-files")"
check update-untouched-file-replaced "ours-issue-2" "$(cat "$R/etc/issue")"
check update-osrelease-replaced "ours-osrelease-2" "$(cat "$R/usr/lib/os-release")"
check update-plain-file-replaced "plain-2" "$(cat "$R/usr/share/personal-os/plain.txt")"
check update-removed-file-gone no "$([ -e "$R/etc/only-in-1.conf" ] && echo yes || echo no)"
check update-new-file-there "new-in-2" "$(cat "$R/etc/new-in-2.conf")"
# shellcheck disable=SC2016  # ${Version} is dpkg-query's own field name
check update-version 2.0.0 "$(dpkg_q dpkg-query -W -f '${Version}' personal-os)"
check update-still-three-diversions 3 "$(dpkg_q dpkg-divert --list | wc -l | tr -d ' ')"

# when the person puts the file back as ours, it is no longer "kept"
cp "$R/etc/nftables.conf.personal-os-new" "$R/etc/nftables.conf"
$D -i "$DEB2" >/dev/null 2>&1
check update-resolved-not-kept "" "$(cat "$R/var/lib/personal-os/update/kept-files")"

# a file nobody knows, appearing after the first install, is not replaced
printf 'someone made this\n' > "$R/etc/new-in-3.conf"
tree 2; printf 'ours-3\n' > "$T/tree/etc/new-in-3.conf"
$BUILD --root "$T/tree" --version 3.0.0 --out "$T/out" >/dev/null 2>&1
$D -i "$T/out/personal-os_3.0.0_all.deb" >/dev/null 2>&1
check later-unknown-file-kept "someone made this" "$(cat "$R/etc/new-in-3.conf")"
check later-unknown-file-new-beside "ours-3" "$(cat "$R/etc/new-in-3.conf.personal-os-new")"
check later-unknown-file-listed "/etc/new-in-3.conf" "$(cat "$R/var/lib/personal-os/update/kept-files")"

# ---- 4. the other package is updated ----------------------------------------------------
$D -i "$T/fakeowner_2_all.deb" >/dev/null 2>&1; rc=$?
check owner-update-exit 0 "$rc"
check owner-update-ours-stays "ours-nft-2" "$(cat "$R/etc/nftables.conf")"
check owner-update-ours-issue-stays "ours-issue-2" "$(cat "$R/etc/issue")"
check owner-update-ours-osrelease-stays "ours-osrelease-2" "$(cat "$R/usr/lib/os-release")"
check owner-update-goes-aside "owner-osrelease-2" "$(cat "$R/usr/share/personal-os/diverted/usr/lib/os-release")"
check owner-update-issue-aside "owner-issue-2" "$(cat "$R/usr/share/personal-os/diverted/etc/issue")"

# ---- 5. a broken installation changes nothing --------------------------------------------
cp -a "$R" "$T/R-broken"
rm -f "$T/R-broken/usr/share/personal-os/overrides/etc/issue"
before=$(cd "$T/R-broken" && find etc usr/lib -type f -exec md5sum {} + | sort -k2)
out=$(DPKG_ROOT=$T/R-broken sh "$T/R-broken/usr/share/personal-os/package-overrides" install 2>&1); rc=$?
after=$(cd "$T/R-broken" && find etc usr/lib -type f -exec md5sum {} + | sort -k2)
check broken-exit 1 "$rc"
check_has broken-says-what "$out" 'overrides/etc/issue is missing'
check broken-changes-nothing "$before" "$after"
out=$(sh "$R/usr/share/personal-os/package-overrides" frob 2>&1); rc=$?
check usage-exit 2 "$rc"
check_has usage-text "$out" 'usage: package-overrides install\|remove'

# ---- 6. taking it away ---------------------------------------------------------------------
printf 'edited again\n' > "$R/etc/issue"
out=$($D -r personal-os 2>&1); rc=$?
check remove-exit 0 "$rc"
check remove-nft-back-to-owner "owner-nft-2" "$(cat "$R/etc/nftables.conf")"
check remove-osrelease-back "owner-osrelease-2" "$(cat "$R/usr/lib/os-release")"
check remove-edited-file-stays "edited again" "$(cat "$R/etc/issue")"
check_has remove-says-edited "$out" '/etc/issue was changed by a person; left where it is'
check remove-new-file-gone no "$([ -e "$R/etc/new-in-2.conf" ] && echo yes || echo no)"
check remove-skel-gone no "$([ -e "$R/etc/skel/.config/x/autostart" ] && echo yes || echo no)"
check remove-beside-copies-gone "" "$(ls "$R"/etc/*.personal-os-new 2>/dev/null)"
check remove-empty-dir-gone no "$([ -d "$R/etc/personal-os/modules" ] && echo yes || echo no)"
check remove-plain-gone no "$([ -e "$R/usr/local/bin/hello" ] && echo yes || echo no)"
check remove-diversions "1" "$(dpkg_q dpkg-divert --list | wc -l | tr -d ' ')"
check remove-record-empty 0 "$(wc -l < "$R/var/lib/personal-os/overrides.md5" | tr -d ' ')"
check remove-marker-gone no "$([ -f "$R/var/lib/personal-os/overrides.complete" ] && echo yes || echo no)"
check remove-unknown-file-stays "someone made this" "$(cat "$R/etc/new-in-3.conf")"
check remove-kept-list-gone no "$([ -f "$R/var/lib/personal-os/update/kept-files" ] && echo yes || echo no)"

# ---- 7. the hook for Windows programs started directly (binfmt_now in the postinst) -----------------------------
# The function is cut out of the postinst between its marks and run against a folder that stands in for
# /proc/sys/fs/binfmt_misc: "register" takes the line, and an entry that is there already is switched off first.
sed -n '/^# binfmt-begin/,/^# binfmt-end/p' "$UPD/postinst" > "$T/binfmt-fn.sh"
check binfmt-function-cut-out-whole 2 "$(grep -c '^# binfmt-' "$T/binfmt-fn.sh")"
BM=$T/binfmt_misc
bm_reset() { rm -rf "$BM"; mkdir -p "$BM"; : > "$BM/register"; }
# shellcheck source=/dev/null
bm_run() { # CONF-FILE
  ( PERSONAL_OS_BINFMT_DIR=$BM PERSONAL_OS_BINFMT_CONF=$1; export PERSONAL_OS_BINFMT_DIR PERSONAL_OS_BINFMT_CONF; . "$T/binfmt-fn.sh"; binfmt_now ); }
REALCONF=$UPD/../config/includes.chroot/etc/binfmt.d/personal-os-exe.conf
bm_reset
bm_run "$REALCONF"; rc=$?
check binfmt-real-conf-exit 0 "$rc"
check binfmt-real-conf-registers-its-line ':personal-os-exe:M::MZ::/usr/local/bin/open-app:' "$(cat "$BM/register")"
check binfmt-nothing-switched-off-when-not-there no "$([ -e "$BM/personal-os-exe" ] && echo yes || echo no)"
# an entry that is there is switched off first (writing -1 to it), then the line is registered again
bm_reset
printf 'enabled\n' > "$BM/personal-os-exe"
bm_run "$REALCONF"; rc=$?
check binfmt-again-exit 0 "$rc"
check binfmt-again-switches-the-old-one-off "-1" "$(cat "$BM/personal-os-exe")"
check binfmt-again-registers-its-line ':personal-os-exe:M::MZ::/usr/local/bin/open-app:' "$(cat "$BM/register")"
# a file with comments, blank lines and spaces first: the first line that is an entry is the one
bm_reset
printf '# a comment\n\n   \n; another\n:x:M::AB::/bin/true:\n:second:M::CD::/bin/true:\n' > "$T/binfmt-odd.conf"
bm_run "$T/binfmt-odd.conf"; rc=$?
check binfmt-odd-file-exit 0 "$rc"
check binfmt-odd-file-the-first-entry ':x:M::AB::/bin/true:' "$(cat "$BM/register")"
# nothing to register: no file, a file of comments only, an empty file
for _c in "$T/binfmt-none.conf" "$T/binfmt-comments.conf" "$T/binfmt-empty.conf"; do
  bm_reset
  printf '# only a comment\n\n' > "$T/binfmt-comments.conf"
  : > "$T/binfmt-empty.conf"
  bm_run "$_c"; rc=$?
  check "binfmt-nothing-to-register-exit-${_c##*/}" 0 "$rc"
  check "binfmt-nothing-to-register-writes-nothing-${_c##*/}" "" "$(cat "$BM/register")"
done
# the system has no such folder, or does not let it be written: the update goes on
rm -rf "$BM"
bm_run "$REALCONF"; rc=$?
check binfmt-no-folder-exit 0 "$rc"
mkdir -p "$BM"
bm_run "$REALCONF"; rc=$?
check binfmt-no-register-file-exit 0 "$rc"
check binfmt-no-register-file-makes-none no "$([ -e "$BM/register" ] && echo yes || echo no)"
if [ "$(id -u)" -ne 0 ]; then
  bm_reset
  chmod 444 "$BM/register"
  bm_run "$REALCONF"; rc=$?
  check binfmt-register-not-writable-exit 0 "$rc"
  check binfmt-register-not-writable-writes-nothing "" "$(cat "$BM/register")"
  chmod 644 "$BM/register"
fi
# the postinst calls it only on a real system (not into a folder for tests), after the system's own refresh, and never lets it stop the update
check_has binfmt-postinst-calls-it-quietly "$(cat "$UPD/postinst")" 'binfmt_now >/dev/null 2>&1 \|\| true'
check binfmt-postinst-calls-it-inside-the-real-system-branch 1 "$(awk '/if \[ -z "\$ROOT" \]; then/ {inside=1} inside && /binfmt_now >/ {n++} /^    fi ;;/ {inside=0} END {print n+0}' "$UPD/postinst")"
check binfmt-postinst-still-syntax-ok "" "$(sh -n "$UPD/postinst" 2>&1)"

# ---- 8. the mouse pointers as the system's own (cursor_now in the postinst, the removal in the prerm) ----------
# The function is cut out of the postinst between its marks and run with a stand-in for update-alternatives, which
# writes down what it is asked and changes nothing.
sed -n '/^# cursor-begin/,/^# cursor-end/p' "$UPD/postinst" > "$T/cursor-fn.sh"
check_has cursor-function-cut-out "$(cat "$T/cursor-fn.sh")" '^cursor_now\(\) \{'
CU="$T/cursor"
mkdir -p "$CU/bin" "$CU/empty"
cat > "$CU/bin/update-alternatives" <<'STUB'
#!/bin/sh
printf '%s\n' "$*" >> "$CU_LOG"
STUB
chmod +x "$CU/bin/update-alternatives"
cu_run() { # THEME-FILE [PATH]
  : > "$CU/log"
  CU_LOG="$CU/log" PATH="${2:-$CU/bin:/usr/bin:/bin}" PERSONAL_OS_CURSOR_THEME="$1" /bin/sh -c '. "$1"; cursor_now' sh "$T/cursor-fn.sh"
}
printf '[Icon Theme]\nName=Personal OS\nInherits=PersonalOS\n' > "$CU/cursor.theme"
cu_run "$CU/cursor.theme"; rc=$?
check cursor-register-exit 0 "$rc"
check cursor-register-asks "--install /usr/share/icons/default/index.theme x-cursor-theme $CU/cursor.theme 200" "$(cat "$CU/log")"
# the file is not there (the update did not carry it): nothing is registered, the update goes on
cu_run "$CU/not-there.theme"; rc=$?
check cursor-no-file-exit 0 "$rc"
check cursor-no-file-asks-nothing "" "$(cat "$CU/log")"
# the system has no such tool: the update goes on
cu_run "$CU/cursor.theme" "$CU/empty"; rc=$?
check cursor-no-tool-exit 0 "$rc"
# the priority is above the one of the plain set that came with the system (90)
cu_run "$CU/cursor.theme"
check cursor-priority-above-the-plain-set yes "$(awk '{ print ($NF + 0 > 90) ? "yes" : "no" }' "$CU/log")"
# the postinst asks only on a real system (not into a folder for tests) and never lets it stop the update
check_has cursor-postinst-calls-it-quietly "$(cat "$UPD/postinst")" 'cursor_now >/dev/null 2>&1 \|\| true'
check cursor-postinst-calls-it-inside-the-real-system-branch 1 "$(awk '/if \[ -z "\$ROOT" \]; then/ {inside=1} inside && /cursor_now >/ {n++} /^    fi ;;/ {inside=0} END {print n+0}' "$UPD/postinst")"
check cursor-postinst-still-syntax-ok "" "$(sh -n "$UPD/postinst" 2>&1)"
# the prerm takes the pointers out of the choice when the package is removed (not for an update), on a real system only
check_has cursor-prerm-removes-it "$(cat "$UPD/prerm")" 'update-alternatives --remove x-cursor-theme /usr/share/icons/PersonalOS/cursor\.theme'
check cursor-prerm-only-in-remove 1 "$(awk '/^  remove\|deconfigure\)/ {inside=1} inside && /update-alternatives --remove/ {n++} /^esac/ {inside=0} END {print n+0}' "$UPD/prerm")"
check cursor-prerm-real-system-only 1 "$(grep -c '^    if \[ -z "\$ROOT" \] && command -v update-alternatives' "$UPD/prerm")"
check cursor-prerm-still-syntax-ok "" "$(sh -n "$UPD/prerm" 2>&1)"

# ---- 9. the start-up menu is made again (grub_now in the postinst) ---------------------------------------------------
# Cut out of the postinst between its marks and run with a stand-in for update-grub that writes down that it was asked.
sed -n '/^# grub-begin/,/^# grub-end/p' "$UPD/postinst" > "$T/grub-fn.sh"
check_has grub-function-cut-out "$(cat "$T/grub-fn.sh")" '^grub_now\(\) \{'
GR="$T/grubnow"
mkdir -p "$GR/bin" "$GR/empty" "$GR/boot"
cat > "$GR/bin/update-grub" <<'STUB'
#!/bin/sh
echo "update-grub" >> "$GR_LOG"
exit "${GR_EXIT:-0}"
STUB
chmod +x "$GR/bin/update-grub"
: > "$GR/boot/grub.cfg"
printf '#!/bin/sh\n' > "$GR/original"; printf '#!/bin/sh\n' > "$GR/wrapper"; chmod +x "$GR/original" "$GR/wrapper"
gr_run() { # CFG ORIGINAL WRAPPER [PATH]
  : > "$GR/log"
  GR_LOG="$GR/log" PATH="${4:-$GR/bin:/usr/bin:/bin}" PERSONAL_OS_GRUB_CFG="$1" PERSONAL_OS_GRUB_ORIGINAL="$2" PERSONAL_OS_GRUB_WRAPPER="$3" \
    /bin/sh -c '. "$1"; grub_now' sh "$T/grub-fn.sh"
}
gr_run "$GR/boot/grub.cfg" "$GR/original" "$GR/wrapper"; rc=$?
check grub-installed-exit 0 "$rc"
check grub-installed-makes-the-menu-again 1 "$(grep -c '^update-grub$' "$GR/log")"
gr_run "$GR/boot/none.cfg" "$GR/original" "$GR/wrapper"; rc=$?
check grub-live-image-no-menu-exit 0 "$rc"
check grub-live-image-no-menu-asks-nothing "" "$(cat "$GR/log")"
gr_run "$GR/boot/grub.cfg" "$GR/none" "$GR/wrapper"; rc=$?
check grub-no-original-exit 0 "$rc"
check grub-no-original-asks-nothing "" "$(cat "$GR/log")"
printf '#!/bin/sh\n' > "$GR/original-not-runnable"
gr_run "$GR/boot/grub.cfg" "$GR/original-not-runnable" "$GR/wrapper"
check grub-original-not-runnable-asks-nothing "" "$(cat "$GR/log")"
gr_run "$GR/boot/grub.cfg" "$GR/original" "$GR/none"; rc=$?
check grub-no-wrapper-exit 0 "$rc"
check grub-no-wrapper-asks-nothing "" "$(cat "$GR/log")"
gr_run "$GR/boot/grub.cfg" "$GR/original" "$GR/wrapper" "$GR/empty"; rc=$?
check grub-no-tool-exit 0 "$rc"
# a menu that cannot be made does not stop the update (the postinst calls it with "|| true")
GR_EXIT=1 gr_run "$GR/boot/grub.cfg" "$GR/original" "$GR/wrapper"; rc=$?
check grub-tool-fails-is-passed-on-to-the-postinst 1 "$rc"
check_has grub-postinst-calls-it-quietly "$(cat "$UPD/postinst")" 'grub_now >/dev/null 2>&1 \|\| true'
check grub-postinst-calls-it-inside-the-real-system-branch 1 "$(awk '/if \[ -z "\$ROOT" \]; then/ {inside=1} inside && /grub_now >/ {n++} /^    fi ;;/ {inside=0} END {print n+0}' "$UPD/postinst")"
check grub-postinst-asks-after-the-files-are-in-place 1 "$(awk '/package-overrides" install/ {put=NR} /grub_now >/ {ask=NR} END {print (put && ask > put) ? 1 : 0}' "$UPD/postinst")"
check grub-postinst-still-syntax-ok "" "$(sh -n "$UPD/postinst" 2>&1)"

# ---- 10. the add-on for Google Chrome is packed again (addon_now in the postinst) -------------------------------------
sed -n '/^# addon-begin/,/^# addon-end/p' "$UPD/postinst" > "$T/addon-fn.sh"
check_has addon-function-cut-out "$(cat "$T/addon-fn.sh")" '^addon_now\(\) \{'
AD="$T/addonnow"
mkdir -p "$AD"
cat > "$AD/helper" <<'STUB'
#!/bin/sh
echo "helper $*" >> "$AD_LOG"
exit "${AD_EXIT:-0}"
STUB
chmod +x "$AD/helper"
printf '#!/bin/sh\necho "not to be run" >> "$AD_LOG"\n' > "$AD/helper-not-runnable"
ad_run() { # HELPER
  : > "$AD/log"
  AD_LOG="$AD/log" PERSONAL_OS_BROWSER_INSTALL="$1" /bin/sh -c '. "$1"; addon_now' sh "$T/addon-fn.sh"
}
ad_run "$AD/helper"; rc=$?
check addon-exit 0 "$rc"
check addon-asks-the-helper-for-the-add-on-only "helper --addon-only" "$(cat "$AD/log")"
ad_run "$AD/none"; rc=$?
check addon-no-helper-exit 0 "$rc"
check addon-no-helper-asks-nothing "" "$(cat "$AD/log")"
ad_run "$AD/helper-not-runnable"; rc=$?
check addon-helper-not-runnable-exit 0 "$rc"
check addon-helper-not-runnable-runs-nothing "" "$(cat "$AD/log")"
# a helper that fails does not stop the update (the postinst calls it with "|| true")
AD_EXIT=3 ad_run "$AD/helper"; rc=$?
check addon-helper-fails-is-passed-on-to-the-postinst 3 "$rc"
check_has addon-postinst-calls-it-quietly "$(cat "$UPD/postinst")" 'addon_now >/dev/null 2>&1 \|\| true'
check addon-postinst-calls-it-inside-the-real-system-branch 1 "$(awk '/if \[ -z "\$ROOT" \]; then/ {inside=1} inside && /addon_now >/ {n++} /^    fi ;;/ {inside=0} END {print n+0}' "$UPD/postinst")"
check addon-postinst-asks-after-the-files-are-in-place 1 "$(awk '/package-overrides" install/ {put=NR} /addon_now >/ {ask=NR} END {print (put && ask > put) ? 1 : 0}' "$UPD/postinst")"
check addon-the-update-only-ever-asks-for-the-add-on 1 "$(grep -c '^  "\$_helper" --addon-only$' "$UPD/postinst")"
check addon-postinst-never-asks-for-more-than-the-add-on "" "$(grep -n 'personal-os-browser-install' "$UPD/postinst" | grep -v -e 'addon-only' -e '^[0-9]*:#' -e 'PERSONAL_OS_BROWSER_INSTALL' )"
check addon-postinst-still-syntax-ok "" "$(sh -n "$UPD/postinst" 2>&1)"

# ---- 11. the words for kinds of files (mime_now in the postinst) ---------------------------------------------------
sed -n '/^# mime-begin/,/^# mime-end/p' "$UPD/postinst" > "$T/mime-fn.sh"
check_has mime-function-cut-out "$(cat "$T/mime-fn.sh")" '^mime_now\(\) \{'
MI="$T/mimenow"
mkdir -p "$MI/bin" "$MI/empty" "$MI/dir/packages" "$MI/nofile"
cat > "$MI/bin/update-mime-database" <<'STUB'
#!/bin/sh
echo "update-mime-database $*" >> "$MI_LOG"
exit "${MI_EXIT:-0}"
STUB
chmod +x "$MI/bin/update-mime-database"
: > "$MI/dir/packages/personal-os.xml"
mi_run() { # DIR [PATH]
  : > "$MI/log"
  MI_LOG="$MI/log" PATH="${2:-$MI/bin:/usr/bin:/bin}" PERSONAL_OS_MIME_DIR="$1" /bin/sh -c '. "$1"; mime_now' sh "$T/mime-fn.sh"
}
mi_run "$MI/dir"; rc=$?
check mime-exit 0 "$rc"
check mime-makes-the-list-of-its-own "update-mime-database $MI/dir" "$(cat "$MI/log")"
mi_run "$MI/nofile"; rc=$?
check mime-no-file-exit 0 "$rc"
check mime-no-file-asks-nothing "" "$(cat "$MI/log")"
mi_run "$MI/dir" "$MI/empty"; rc=$?
check mime-no-program-exit 0 "$rc"
# a list that cannot be made does not stop the update (the postinst calls it with "|| true")
MI_EXIT=1 mi_run "$MI/dir"; rc=$?
check mime-program-fails-is-passed-on-to-the-postinst 1 "$rc"
check_has mime-postinst-calls-it-quietly "$(cat "$UPD/postinst")" 'mime_now >/dev/null 2>&1 \|\| true'
check mime-postinst-calls-it-inside-the-real-system-branch 1 "$(awk '/if \[ -z "\$ROOT" \]; then/ {inside=1} inside && /mime_now >/ {n++} /^    fi ;;/ {inside=0} END {print n+0}' "$UPD/postinst")"
check mime-postinst-asks-after-the-files-are-in-place 1 "$(awk '/package-overrides" install/ {put=NR} /mime_now >/ {ask=NR} END {print (put && ask > put) ? 1 : 0}' "$UPD/postinst")"
check mime-postinst-still-syntax-ok "" "$(sh -n "$UPD/postinst" 2>&1)"
# with the real program: the list is made and the file manager's words are the ones of the file
if command -v update-mime-database >/dev/null 2>&1; then
  MR="$T/mimereal"; mkdir -p "$MR/packages"
  cp "$UPD/../config/includes.chroot/usr/local/share/mime/packages/personal-os.xml" "$MR/packages/personal-os.xml"
  PERSONAL_OS_MIME_DIR="$MR" /bin/sh -c '. "$1"; mime_now' sh "$T/mime-fn.sh" >/dev/null 2>&1; rc=$?
  check mime-real-program-exit 0 "$rc"
  check mime-real-program-made-the-list yes "$([ -f "$MR/mime.cache" ] && [ -f "$MR/application/x-msdownload.xml" ] && echo yes || echo no)"
  check_has mime-real-program-exe-is-a-pc-program "$(cat "$MR/application/x-msdownload.xml" 2>/dev/null)" '<comment>PC program</comment>'
  # asking again changes nothing
  before=$(cd "$MR" && find . -type f -exec cksum {} + 2>/dev/null | sort | cksum)
  PERSONAL_OS_MIME_DIR="$MR" /bin/sh -c '. "$1"; mime_now' sh "$T/mime-fn.sh" >/dev/null 2>&1
  after=$(cd "$MR" && find . -type f -exec cksum {} + 2>/dev/null | sort | cksum)
  check mime-real-program-again-changes-nothing "$before" "$after"
fi

# ---- 11b. the settings store's defaults (schemas_now in the postinst) -------------------------------------------------
# The file that gives the windows their minimize button is put in place from the package's overrides, which the system's own
# trigger for schemas does not see, so the postinst has to make the store's compiled list again.
sed -n '/^# schemas-begin/,/^# schemas-end/p' "$UPD/postinst" > "$T/schemas-fn.sh"
check_has schemas-function-cut-out "$(cat "$T/schemas-fn.sh")" '^schemas_now\(\) \{'
SC="$T/schemasnow"
mkdir -p "$SC/bin" "$SC/empty" "$SC/dir" "$SC/nofile"
cat > "$SC/bin/glib-compile-schemas" <<'STUB'
#!/bin/sh
echo "glib-compile-schemas $*" >> "$SC_LOG"
exit "${SC_EXIT:-0}"
STUB
chmod +x "$SC/bin/glib-compile-schemas"
: > "$SC/dir/90_personal-os.gschema.override"
sc_run() { # DIR [PATH]
  : > "$SC/log"
  SC_LOG="$SC/log" PATH="${2:-$SC/bin:/usr/bin:/bin}" PERSONAL_OS_SCHEMAS_DIR="$1" /bin/sh -c '. "$1"; schemas_now' sh "$T/schemas-fn.sh"
}
sc_run "$SC/dir"; rc=$?
check schemas-exit 0 "$rc"
check schemas-makes-the-list-again "glib-compile-schemas $SC/dir" "$(cat "$SC/log")"
sc_run "$SC/nofile"; rc=$?
check schemas-no-file-exit 0 "$rc"
check schemas-no-file-asks-nothing "" "$(cat "$SC/log")"
sc_run "$SC/dir" "$SC/empty"; rc=$?
check schemas-no-program-exit 0 "$rc"
# a list that cannot be made does not stop the update (the postinst calls it with "|| true")
SC_EXIT=1 sc_run "$SC/dir"; rc=$?
check schemas-program-fails-is-passed-on-to-the-postinst 1 "$rc"
check_has schemas-postinst-calls-it-quietly "$(cat "$UPD/postinst")" 'schemas_now >/dev/null 2>&1 \|\| true'
check schemas-postinst-calls-it-inside-the-real-system-branch 1 "$(awk '/if \[ -z "\$ROOT" \]; then/ {inside=1} inside && /schemas_now >/ {n++} /^    fi ;;/ {inside=0} END {print n+0}' "$UPD/postinst")"
check schemas-postinst-asks-after-the-files-are-in-place 1 "$(awk '/package-overrides" install/ {put=NR} /schemas_now >/ {ask=NR} END {print (put && ask > put) ? 1 : 0}' "$UPD/postinst")"
check schemas-postinst-still-syntax-ok "" "$(sh -n "$UPD/postinst" 2>&1)"
# with the real program, in a folder of its own: the compiled list holds the defaults of the file, and asking again changes nothing
if command -v glib-compile-schemas >/dev/null 2>&1 && command -v python3 >/dev/null 2>&1 \
   && [ -f /usr/share/glib-2.0/schemas/org.gnome.desktop.wm.preferences.gschema.xml ] \
   && [ -f /usr/share/glib-2.0/schemas/org.gnome.desktop.interface.gschema.xml ] \
   && [ -f /usr/share/glib-2.0/schemas/org.gnome.desktop.enums.xml ]; then
  SR="$T/schemasreal"; mkdir -p "$SR"
  cp /usr/share/glib-2.0/schemas/org.gnome.desktop.wm.preferences.gschema.xml /usr/share/glib-2.0/schemas/org.gnome.desktop.interface.gschema.xml \
     /usr/share/glib-2.0/schemas/org.gnome.desktop.enums.xml "$SR/"
  cp "$UPD/../config/includes.chroot/usr/share/glib-2.0/schemas/90_personal-os.gschema.override" "$SR/"
  PERSONAL_OS_SCHEMAS_DIR="$SR" /bin/sh -c '. "$1"; schemas_now' sh "$T/schemas-fn.sh" >/dev/null 2>&1; rc=$?
  check schemas-real-program-exit 0 "$rc"
  check schemas-real-program-made-the-list yes "$([ -s "$SR/gschemas.compiled" ] && echo yes || echo no)"
  if command -v /usr/bin/python3 >/dev/null 2>&1 && /usr/bin/python3 -c 'import gi' >/dev/null 2>&1; then
    check schemas-real-program-windows-get-minimize "appmenu:minimize,maximize,close" "$(GSETTINGS_SCHEMA_DIR="$SR" GSETTINGS_BACKEND=memory /usr/bin/python3 -c 'from gi.repository import Gio
print(Gio.Settings.new("org.gnome.desktop.wm.preferences").get_string("button-layout"))' 2>&1 | tail -n 1)"
  fi
  before=$(cksum < "$SR/gschemas.compiled")
  PERSONAL_OS_SCHEMAS_DIR="$SR" /bin/sh -c '. "$1"; schemas_now' sh "$T/schemas-fn.sh" >/dev/null 2>&1
  after=$(cksum < "$SR/gschemas.compiled")
  check schemas-real-program-again-changes-nothing "$before" "$after"
fi

# ---- 12. the virtual PC's device is opened to the person's programs (udev_now in the postinst) -------------------------
# Cut out of the postinst between its marks and run with a stand-in for udevadm that writes down what it was asked.
sed -n '/^# udev-begin/,/^# udev-end/p' "$UPD/postinst" > "$T/udev-fn.sh"
check_has udev-function-cut-out "$(cat "$T/udev-fn.sh")" '^udev_now\(\) \{'
UD="$T/udevnow"
mkdir -p "$UD/bin" "$UD/empty"
cat > "$UD/bin/udevadm" <<'STUB'
#!/bin/sh
echo "udevadm $*" >> "$UD_LOG"
case "$1" in
  control) exit "${UD_CONTROL_EXIT:-0}" ;;
  *) exit "${UD_EXIT:-0}" ;;
esac
STUB
chmod +x "$UD/bin/udevadm"
: > "$UD/rules"
ud_run() { # RULES [PATH]
  : > "$UD/log"
  UD_LOG="$UD/log" PATH="${2:-$UD/bin:/usr/bin:/bin}" PERSONAL_OS_UDEV_RULES="$1" /bin/sh -c '. "$1"; udev_now' sh "$T/udev-fn.sh"
}
ud_run "$UD/rules"; rc=$?
check udev-exit 0 "$rc"
check udev-reads-the-rules-and-then-gives-them-to-the-one-device "udevadm control --reload-rules
udevadm trigger --action=change --subsystem-match=misc --sysname-match=vboxuser" "$(cat "$UD/log")"
ud_run "$UD/none"; rc=$?
check udev-no-rule-file-exit 0 "$rc"
check udev-no-rule-file-asks-nothing "" "$(cat "$UD/log")"
ud_run "$UD/rules" "$UD/empty"; rc=$?
check udev-no-tool-exit 0 "$rc"
# rules that cannot be read now are read at the next start: nothing is given to the device, and the update goes on
UD_CONTROL_EXIT=1 ud_run "$UD/rules"; rc=$?
check udev-rules-not-read-exit 0 "$rc"
check udev-rules-not-read-asks-no-more "udevadm control --reload-rules" "$(cat "$UD/log")"
# a device that cannot be asked again does not stop the update (the postinst calls it with "|| true")
UD_EXIT=1 ud_run "$UD/rules"; rc=$?
check udev-tool-fails-is-passed-on-to-the-postinst 1 "$rc"
check_has udev-postinst-calls-it-quietly "$(cat "$UPD/postinst")" 'udev_now >/dev/null 2>&1 \|\| true'
check udev-postinst-calls-it-inside-the-real-system-branch 1 "$(awk '/if \[ -z "\$ROOT" \]; then/ {inside=1} inside && /udev_now >/ {n++} /^    fi ;;/ {inside=0} END {print n+0}' "$UPD/postinst")"
check udev-postinst-asks-after-the-files-are-in-place 1 "$(awk '/package-overrides" install/ {put=NR} /udev_now >/ {ask=NR} END {print (put && ask > put) ? 1 : 0}' "$UPD/postinst")"
# the update never asks all devices again, only the one
check udev-postinst-asks-for-one-device-only "" "$(grep -n 'udevadm trigger' "$UPD/postinst" | grep -v -e '--sysname-match=vboxuser' -e '^[0-9]*:#')"
check udev-postinst-asks-once 1 "$(grep -c '^  udevadm trigger ' "$UPD/postinst")"
check udev-postinst-still-syntax-ok "" "$(sh -n "$UPD/postinst" 2>&1)"

# ---- 12b. Bluetooth is switched off again by the update that first brings it (bluetooth_now in the postinst) ------------
# Cut out of the postinst between its marks; a stand-in for rfkill writes down what it was asked, and the version check is the real
# one of the packaging tools.
sed -n '/^# bluetooth-begin/,/^# bluetooth-end/p' "$UPD/postinst" > "$T/bluetooth-fn.sh"
check_has bluetooth-function-cut-out "$(cat "$T/bluetooth-fn.sh")" '^bluetooth_now\(\) \{'
BT="$T/bluenow"
mkdir -p "$BT/bin" "$BT/only-dpkg" "$BT/empty"
cat > "$BT/bin/rfkill" <<'STUB'
#!/bin/sh
echo "rfkill $*" >> "$BT_LOG"
exit "${BT_EXIT:-0}"
STUB
chmod +x "$BT/bin/rfkill"
ln -sf "$(command -v dpkg)" "$BT/only-dpkg/dpkg"
bt_run() { # VERSION-BEFORE [PATH]
  : > "$BT/log"
  BT_LOG="$BT/log" PATH="${2:-$BT/bin:/usr/bin:/bin}" /bin/sh -c '. "$1"; bluetooth_now "$2"' sh "$T/bluetooth-fn.sh" "$1"
}
bt_run 0.3.1; rc=$?
check bluetooth-older-update-switches-the-radios-off "rfkill block bluetooth" "$(cat "$BT/log")"
check bluetooth-older-update-exit 0 "$rc"
bt_run 0.2.9
check bluetooth-much-older-update-switches-them-off "rfkill block bluetooth" "$(cat "$BT/log")"
bt_run 0.3.2; rc=$?
check bluetooth-update-from-the-first-one-with-it-asks-nothing "" "$(cat "$BT/log")"
check bluetooth-update-from-the-first-one-with-it-exit 0 "$rc"
bt_run 0.3.10
check bluetooth-update-from-a-later-one-asks-nothing "" "$(cat "$BT/log")"
bt_run 1.0
check bluetooth-update-from-a-much-later-one-asks-nothing "" "$(cat "$BT/log")"
bt_run ""; rc=$?
check bluetooth-first-install-asks-nothing "" "$(cat "$BT/log")"
check bluetooth-first-install-exit 0 "$rc"
bt_run 0.3.1 "$BT/only-dpkg"; rc=$?
check bluetooth-no-switch-for-radios-exit 0 "$rc"
check bluetooth-no-switch-for-radios-asks-nothing "" "$(cat "$BT/log")"
bt_run 0.3.1 "$BT/empty"; rc=$?
check bluetooth-no-tools-exit 0 "$rc"
BT_EXIT=1 bt_run 0.3.1; rc=$?
check bluetooth-a-switch-that-fails-is-passed-on-to-the-postinst 1 "$rc"
check_has bluetooth-postinst-calls-it-quietly "$(cat "$UPD/postinst")" 'bluetooth_now "\$2" >/dev/null 2>&1 \|\| true'
check bluetooth-postinst-calls-it-inside-the-real-system-branch 1 "$(awk '/if \[ -z "\$ROOT" \]; then/ {inside=1} inside && /bluetooth_now "/ {n++} /^    fi ;;/ {inside=0} END {print n+0}' "$UPD/postinst")"
check bluetooth-postinst-asks-after-the-files-are-in-place 1 "$(awk '/package-overrides" install/ {put=NR} /bluetooth_now "/ {ask=NR} END {print (put && ask > put) ? 1 : 0}' "$UPD/postinst")"
# the update only ever blocks, never switches on, and only Bluetooth radios (not Wi-Fi or others)
check bluetooth-postinst-only-blocks-bluetooth "" "$(grep -n 'rfkill' "$UPD/postinst" | grep -v -e 'rfkill block bluetooth$' -e '^[0-9]*:#' -e 'command -v rfkill')"
check bluetooth-postinst-asks-once 1 "$(grep -c '^  rfkill block bluetooth$' "$UPD/postinst")"
check bluetooth-postinst-syntax-ok "" "$(sh -n "$UPD/postinst" 2>&1)"
# ---- 12c. the system's own description is the link to the one of Personal OS (osrelease_now in the postinst) ---------------
# Cut out of the postinst between its marks and run in made-up roots (the paths are given in the two variables of the function); a
# stand-in for the diversion tool writes down what it was asked and says whether a note is there, and one test uses the real tool in
# an admin folder of its own.
sed -n '/^# osrelease-begin/,/^# osrelease-end/p' "$UPD/postinst" > "$T/osrelease-fn.sh"
check_has osrelease-function-cut-out "$(cat "$T/osrelease-fn.sh")" '^osrelease_now\(\) \{'
OR="$T/osrel"
mkdir -p "$OR/bin" "$OR/nodivert"
cat > "$OR/bin/dpkg-divert" <<'STUB'
#!/bin/sh
echo "dpkg-divert $*" >> "$OR_LOG"
if [ "$1" = "--list" ] && [ -n "${OR_NOTE:-}" ]; then echo "local diversion of $2 to $2.debootstrap"; fi
exit "${OR_EXIT:-0}"
STUB
chmod +x "$OR/bin/dpkg-divert"
# (the real programs by their folders: where a stand-in for rm is first on the path, the one that "command -v" finds is not the real one)
for t in grep rm ln; do
  for d in /usr/bin /bin; do
    if [ -x "$d/$t" ]; then ln -sf "$d/$t" "$OR/nodivert/$t"; break; fi
  done
done
or_root() { # KIND OF /etc FILE (base | other | link | none), then KIND OF /usr/lib FILE (ours | base)
  rm -rf "$OR/root"; mkdir -p "$OR/root/etc" "$OR/root/usr/lib"
  if [ "${2:-ours}" = "ours" ]; then
    printf 'PRETTY_NAME="Personal OS 0.4.5"\nNAME="Personal OS"\nVERSION_ID="0.4.5"\nID=personal-os\nID_LIKE=debian\n' > "$OR/root/usr/lib/os-release"
  else
    printf 'PRETTY_NAME="Base 13"\nNAME="Base"\nVERSION_ID="13"\nID=debian\n' > "$OR/root/usr/lib/os-release"
  fi
  case "$1" in
    base) printf 'PRETTY_NAME="Base 13"\nNAME="Base"\nVERSION_ID="13"\nID=debian\n' > "$OR/root/etc/os-release" ;;
    other) printf 'PRETTY_NAME="Made by someone"\nNAME="Someone"\nVERSION_ID="7"\nID=someone\n' > "$OR/root/etc/os-release" ;;
    link) ln -s ../usr/lib/os-release "$OR/root/etc/os-release" ;;
  esac
}
or_run() { # [PATH]
  : > "$OR/log"
  OR_LOG="$OR/log" PATH="${1:-$OR/bin:/usr/bin:/bin}" PERSONAL_OS_OSRELEASE_ETC="$OR/root/etc/os-release" \
    PERSONAL_OS_OSRELEASE_LIB="$OR/root/usr/lib/os-release" /bin/sh -c '. "$1"; osrelease_now' sh "$T/osrelease-fn.sh"
}
# a plain copy of the base system's file, with the note: the note is taken away and the link is made
or_root base; OR_NOTE=1 or_run; rc=$?
check osrelease-with-note-exit 0 "$rc"
check osrelease-with-note-link-target "../usr/lib/os-release" "$(readlink "$OR/root/etc/os-release")"
check osrelease-with-note-reads-as-ours "Personal OS" "$(sed -n 's/^NAME=//p' "$OR/root/etc/os-release" | tr -d '"')"
check osrelease-with-note-asked-the-tool "dpkg-divert --list $OR/root/etc/os-release
dpkg-divert --quiet --local --remove --no-rename $OR/root/etc/os-release" "$(cat "$OR/log")"
or_run; rc=$?
check osrelease-again-changes-nothing "" "$(cat "$OR/log")"
check osrelease-again-exit 0 "$rc"
check osrelease-again-link-stays "../usr/lib/os-release" "$(readlink "$OR/root/etc/os-release")"
# the same without a note: the link is made, nothing is taken away
or_root base; or_run; rc=$?
check osrelease-without-note-link-target "../usr/lib/os-release" "$(readlink "$OR/root/etc/os-release")"
check osrelease-without-note-only-looked "dpkg-divert --list $OR/root/etc/os-release" "$(cat "$OR/log")"
check osrelease-without-note-exit 0 "$rc"
# a note that cannot be taken away does not stop the link
or_root base; OR_NOTE=1 OR_EXIT=1 or_run; rc=$?
check osrelease-note-that-stays-exit 0 "$rc"
check osrelease-note-that-stays-link-target "../usr/lib/os-release" "$(readlink "$OR/root/etc/os-release")"
# where the tool for notes is not there at all, the link is still made
or_root base; or_run "$OR/nodivert"; rc=$?
check osrelease-no-tool-exit 0 "$rc"
check osrelease-no-tool-link-target "../usr/lib/os-release" "$(readlink "$OR/root/etc/os-release")"
# a file that someone else made is left as it is, and nothing is asked
or_root other; OR_NOTE=1 or_run; rc=$?
check osrelease-other-file-exit 0 "$rc"
check osrelease-other-file-stays "Someone" "$(sed -n 's/^NAME=//p' "$OR/root/etc/os-release" | tr -d '"')"
check osrelease-other-file-is-no-link no "$([ -L "$OR/root/etc/os-release" ] && echo yes || echo no)"
check osrelease-other-file-asks-nothing "" "$(cat "$OR/log")"
# a link that is there already is left as it is, and nothing is asked
or_root link; OR_NOTE=1 or_run; rc=$?
check osrelease-link-exit 0 "$rc"
check osrelease-link-asks-nothing "" "$(cat "$OR/log")"
# where the file of Personal OS is not the one of Personal OS (the package is not in place), nothing is touched
or_root base base; OR_NOTE=1 or_run; rc=$?
check osrelease-not-ours-exit 0 "$rc"
check osrelease-not-ours-file-stays "Base" "$(sed -n 's/^NAME=//p' "$OR/root/etc/os-release" | tr -d '"')"
check osrelease-not-ours-asks-nothing "" "$(cat "$OR/log")"
# nothing at /etc/os-release: nothing is made (programs then read the one in /usr/lib)
or_root none; OR_NOTE=1 or_run; rc=$?
check osrelease-nothing-there-exit 0 "$rc"
check osrelease-nothing-there-stays-nothing no "$([ -e "$OR/root/etc/os-release" ] || [ -L "$OR/root/etc/os-release" ] && echo yes || echo no)"
# with the real tool for notes, in an admin folder of its own: the note is gone from the list afterwards
if command -v dpkg-divert >/dev/null 2>&1; then
  or_root base
  mkdir -p "$OR/admin/updates"; : > "$OR/admin/diversions"
  ln -s ../usr/lib/os-release "$OR/root/etc/os-release.debootstrap"
  DPKG_ADMINDIR="$OR/admin" dpkg-divert --quiet --local --divert "$OR/root/etc/os-release.debootstrap" --no-rename --add "$OR/root/etc/os-release" >/dev/null 2>&1
  check osrelease-real-tool-note-was-made 1 "$(DPKG_ADMINDIR="$OR/admin" dpkg-divert --list "$OR/root/etc/os-release" | grep -c 'os-release\.debootstrap')"
  DPKG_ADMINDIR="$OR/admin" PERSONAL_OS_OSRELEASE_ETC="$OR/root/etc/os-release" PERSONAL_OS_OSRELEASE_LIB="$OR/root/usr/lib/os-release" \
    /bin/sh -c '. "$1"; osrelease_now' sh "$T/osrelease-fn.sh"; rc=$?
  check osrelease-real-tool-exit 0 "$rc"
  check osrelease-real-tool-note-is-gone 0 "$(DPKG_ADMINDIR="$OR/admin" dpkg-divert --list "$OR/root/etc/os-release" | grep -c 'os-release\.debootstrap')"
  check osrelease-real-tool-link-target "../usr/lib/os-release" "$(readlink "$OR/root/etc/os-release")"
  check osrelease-real-tool-reads-as-ours "personal-os" "$(sed -n 's/^ID=//p' "$OR/root/etc/os-release")"
fi
# the postinst: asks quietly, in the branch of the real system, after the files are in place, and changes only the one file
check_has osrelease-postinst-calls-it-quietly "$(cat "$UPD/postinst")" 'osrelease_now >/dev/null 2>&1 \|\| true'
check osrelease-postinst-calls-it-inside-the-real-system-branch 1 "$(awk '/if \[ -z "\$ROOT" \]; then/ {inside=1} inside && /osrelease_now >/ {n++} /^    fi ;;/ {inside=0} END {print n+0}' "$UPD/postinst")"
check osrelease-postinst-asks-after-the-files-are-in-place 1 "$(awk '/package-overrides" install/ {put=NR} /osrelease_now >/ {ask=NR} END {print (put && ask > put) ? 1 : 0}' "$UPD/postinst")"
check osrelease-function-removes-only-the-one-file "rm -f \"\$_os_etc\" || return 0" "$(grep -n 'rm ' "$T/osrelease-fn.sh" | sed 's/^[0-9]*: *//')"
check osrelease-function-asks-the-tool-about-the-one-file-only 2 "$(grep -c 'dpkg-divert' "$T/osrelease-fn.sh" | tr -d ' ')"
check osrelease-postinst-syntax-ok "" "$(sh -n "$UPD/postinst" 2>&1)"
# the rule itself: one rule, for the small device of the virtual PC; the one for the system stays as it comes
RULE="$UPD/../config/includes.chroot/etc/udev/rules.d/61-personal-os-virtual-pc.rules"
check udev-rule-is-in-the-tree yes "$([ -f "$RULE" ] && echo yes || echo no)"
check udev-rule-is-one-line 1 "$(grep -v -e '^[[:space:]]*#' -e '^[[:space:]]*$' "$RULE" | wc -l | tr -d ' ')"
check udev-rule-opens-the-small-device 'KERNEL=="vboxuser", SUBSYSTEM=="misc", MODE="0666"' "$(grep -v -e '^[[:space:]]*#' -e '^[[:space:]]*$' "$RULE")"
check udev-rule-leaves-the-device-of-the-system-alone 0 "$(grep -v '^[[:space:]]*#' "$RULE" | grep -c 'vboxguest')"
check udev-rule-is-no-script 0 "$(grep -v '^[[:space:]]*#' "$RULE" | grep -c -e 'RUN' -e 'PROGRAM' -e 'IMPORT' -e 'GOTO')"
if command -v udevadm >/dev/null 2>&1 && udevadm verify --help >/dev/null 2>&1; then
  check udev-rule-passes-the-checker-of-the-system 0 "$(udevadm verify "$RULE" >/dev/null 2>&1; echo $?)"
fi

echo "package tests: $pass passed, $fail failed"
[ "$fail" -eq 0 ]
