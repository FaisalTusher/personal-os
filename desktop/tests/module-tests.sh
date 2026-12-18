#!/bin/sh
# Tests for personal-os-module, the switch for the kinds of apps the computer
# can run. apt-get, dpkg and friends are stand-ins that write down how they
# were called; nothing is installed and nothing here needs root or a network.
# shellcheck disable=SC2016  # single-quoted text below is program code on purpose

set -u

HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)
MOD=$REPO/desktop/bin/personal-os-module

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
    printf 'FAIL %s\n  wanted a line matching: %s\n  got:\n%s\n' "$1" "$3" "$(printf '%s\n' "$2" | head -n 14 | sed 's/^/    /')"
  fi
}

check_lacks() { # name text regex
  if printf '%s\n' "$2" | grep -Eq -- "$3"; then
    FAIL=$((FAIL + 1))
    printf 'FAIL %s\n  did not want a line matching: %s\n' "$1" "$3"
  else
    PASS=$((PASS + 1))
  fi
}

# ---- a made-up computer ------------------------------------------------------

# The programs of this computer, but not the ones the layers look for: a computer that has Wine,
# QEMU, a film player or an office suite would otherwise show a layer as installed before the test has turned it on.
mkdir -p "$T/hostbin"
for _d in /usr/bin /bin; do
  for _f in "$_d"/*; do
    case ${_f##*/} in
      wine|wine64|wine32|waydroid|darling|qemu-system-x86_64|vlc|libreoffice|rustdesk) ;;
      *) [ -e "$T/hostbin/${_f##*/}" ] || ln -s "$_f" "$T/hostbin/${_f##*/}" ;;
    esac
  done
done

fresh() { # start over: an empty system with the layers Personal OS comes with
  rm -rf "${T:?}/root" "${T:?}/bin" "${T:?}/calls" "${T:?}/foreign" "${T:?}/fail" "${T:?}/web" "${T:?}/tools"
  mkdir -p "$T/root/usr/share/personal-os/modules" "$T/root/etc/personal-os/modules" "$T/bin" "$T/fail" "$T/web"
  cp "$REPO"/desktop/modules/*.module "$T/root/usr/share/personal-os/modules/"
  # The .exe layer's extra files have tests of their own (section 3b); the
  # tests around them are about its packages.
  sed -i -e '/^ADDON/d' -e '/^COMES_FROM=/d' "$T/root/usr/share/personal-os/modules/exe.module"
  mkdir -p "$T/root/etc/ssl/certs"
  echo "certificates" > "$T/root/etc/ssl/certs/ca-certificates.crt"
  : > "$T/calls"
  : > "$T/foreign"
  cat > "$T/bin/apt-get" <<EOF
#!/bin/sh
echo "apt-get \$*" >> "$T/calls"
case " \$* " in
  *" update "*)
    [ ! -e "$T/fail/update" ] || exit 100
    if [ -e "$T/fail/update-once" ]; then rm -f "$T/fail/update-once"; exit 100; fi ;;
  *" install "*)
    [ ! -e "$T/fail/install" ] || exit 100
    if [ -e "$T/fail/install-once" ]; then rm -f "$T/fail/install-once"; exit 100; fi
    # what the real packages bring: the layer's program
    case " \$* " in
      *" wine "*)       printf '#!/bin/sh\nexit 0\n' > "$T/bin/wine"; chmod +x "$T/bin/wine" ;;
      *" bigthing "*)   printf '#!/bin/sh\nexit 0\n' > "$T/bin/bigthing"; chmod +x "$T/bin/bigthing" ;;
      *" qemu-system-x86 "*) printf '#!/bin/sh\nexit 0\n' > "$T/bin/qemu-system-x86_64"; chmod +x "$T/bin/qemu-system-x86_64" ;;
      *" vlc "*)        printf '#!/bin/sh\nexit 0\n' > "$T/bin/vlc"; chmod +x "$T/bin/vlc" ;;
      *" libreoffice-writer "*) printf '#!/bin/sh\nexit 0\n' > "$T/bin/libreoffice"; chmod +x "$T/bin/libreoffice" ;;
    esac
    case " \$* " in
      *" wget "*)
        [ ! -e "$T/fail/wget" ] || exit 100
        cp "$T/wget.template" "$T/bin/wget"; chmod +x "$T/bin/wget" ;;
    esac
    case " \$* " in
      *" ca-certificates "*)  mkdir -p "$T/root/etc/ssl/certs"; echo "certificates" > "$T/root/etc/ssl/certs/ca-certificates.crt" ;;
    esac ;;
  *" purge "*)
    [ ! -e "$T/fail/purge" ] || exit 100
    case " \$* " in
      *" wget "*)       rm -f "$T/bin/wget" ;;
      *" vlc "*)        rm -f "$T/bin/vlc" ;;
      *" libreoffice-writer "*) rm -f "$T/bin/libreoffice" ;;
      *)                rm -f "$T/bin/wine" "$T/bin/bigthing" "$T/bin/qemu-system-x86_64" ;;
    esac ;;
esac
exit 0
EOF
  # a stand-in for wget: it serves what is in $T/web and writes every call down
  cat > "$T/wget.template" <<EOF
#!/bin/sh
out=
url=
for a in "\$@"; do
  case \$a in
    --output-document=*) out=\${a#--output-document=} ;;
    -*) ;;
    *) url=\$a ;;
  esac
done
echo "wget \$url" >> "$T/calls"
[ ! -e "$T/fail/fetch" ] || exit 4
[ -f "$T/web/\${url##*/}" ] || exit 8
cat "$T/web/\${url##*/}" > "\$out"
EOF
  cp "$T/wget.template" "$T/bin/wget"
  cat > "$T/bin/dpkg" <<EOF
#!/bin/sh
case \$1 in
  --print-architecture) echo "\$(cat "$T/arch" 2>/dev/null || echo amd64)" ;;
  --print-foreign-architectures) cat "$T/foreign" ;;
  --add-architecture) echo "dpkg \$*" >> "$T/calls"; echo "\$2" >> "$T/foreign" ;;
  --remove-architecture)
    echo "dpkg \$*" >> "$T/calls"
    [ ! -e "$T/fail/remove-arch" ] || exit 1
    grep -vx "\$2" "$T/foreign" > "$T/foreign.new"; mv "$T/foreign.new" "$T/foreign" ;;
esac
exit 0
EOF
  printf '#!/bin/sh\nexit 0\n' > "$T/bin/dpkg-query"
  printf '#!/bin/sh\necho "sleep $*" >> "%s/calls"\nexit 0\n' "$T" > "$T/bin/sleep"
  printf '#!/bin/sh\necho "pkill $*" >> "%s/calls"\nexit 0\n' "$T" > "$T/bin/pkill"
  # plenty of room on the disk unless a test says otherwise
  printf '#!/bin/sh\necho "Filesystem 1024-blocks Used Available Capacity Mounted on"\necho "/dev/sda2 30000000 2000000 $(cat "%s/freekb" 2>/dev/null || echo 28000000) 7%% /"\n' "$T" > "$T/bin/df"
  chmod +x "$T/bin"/*
  rm -f "$T/arch" "$T/freekb"
  mem 8000 6000
  echo "BOOT_IMAGE=/boot/vmlinuz root=UUID=1 ro quiet" > "$T/cmdline"
}

realtool() { # the program itself, not a wrapper some computers put in front of it
  for _d in /usr/bin /bin; do
    if [ -x "$_d/$1" ]; then printf '%s\n' "$_d/$1"; return; fi
  done
  command -v "$1"
}

make_tools() { # a folder with the ordinary tools and no wget, for a PATH that has nothing else in it
  mkdir -p "$T/tools"
  for c in sed head grep awk sort cut cat tr mkdir mv rm id sha256sum chmod rmdir cp find; do
    ln -sf "$(realtool "$c")" "$T/tools/$c"
  done
}

mem() { # TOTAL-MB FREE-MB
  printf 'MemTotal:       %s kB\nMemFree:        100 kB\nMemAvailable:   %s kB\n' "$(($1 * 1024))" "$(($2 * 1024))" > "$T/meminfo"
}

run() { # [as-user] ARGS... -> $OUT and $RC; answers come from $ANSWER
  _uid=0
  if [ "$1" = as-user ]; then _uid=1000; shift; fi
  OUT=$(printf '%s\n' "${ANSWER:-}" | PATH="$T/bin:$T/hostbin" PERSONAL_OS_ROOT="$T/root" PERSONAL_OS_TEST_UID=$_uid \
    PERSONAL_OS_MEMINFO="$T/meminfo" PERSONAL_OS_CMDLINE="$T/cmdline" sh "$MOD" "$@" 2>&1)
  RC=$?
}

field() { printf '%s\n' "$OUT" | sed -n "s/^$1=//p" | head -n 1; }
calls() { tr '\n' ';' < "$T/calls" | sed 's/;$//'; }
state_of() { cat "$T/root/var/lib/personal-os/modules/$1" 2>/dev/null || echo none; }

# ---- 1. listing and showing ----------------------------------------------------

fresh
run as-user list
check list-exit 0 "$RC"
check list "exe|off|light|PC programs (.exe)
films|off|light|Films and music (VLC)
office|off|light|Office documents (LibreOffice)
apk|off|heavy|Phone apps (.apk)
apple|planned|light|Apple-computer programs (.app)
vpc|off|heavy|Another system, in a virtual PC (.iso)
rustdesk|off|light|RustDesk (remote desktop)
ipa|impossible|light|Apple phone apps (.ipa)" "$OUT"
run as-user show exe
check show-exit 0 "$RC"
check show-fields "exe|PC programs (.exe)|off|no|light|wine wine64 wine32:i386 fonts-wine libgl1-mesa-dri:i386 mesa-vulkan-drivers mesa-vulkan-drivers:i386 libgl1:i386 libvulkan1 libvulkan1:i386|i386|ok|no" \
  "$(field name)|$(field title)|$(field state)|$(field installed)|$(field weight)|$(field packages)|$(field architectures)|$(field verdict)|$(field live)"
check show-memory "8000 6000" "$(field ram_total_mb) $(field ram_free_mb)"
run as-user show ipa
check show-impossible "impossible" "$(field state)"
check_has show-impossible-says-why "$(field note)" 'No PC can run them'
run as-user show nothing-like-this; check show-unknown 1 "$RC"
run as-user show ../../etc/passwd; check show-path-is-not-a-name 1 "$RC"
run as-user; check no-command 2 "$RC"
run as-user frobnicate exe; check unknown-command 2 "$RC"
run as-user on; check on-needs-a-name 2 "$RC"
run as-user on exe apk; check one-at-a-time 2 "$RC"
run as-user on exe --sideways; check unknown-option 2 "$RC"
run as-user --help; check help-option 0 "$RC"
run as-user help; check_has help-text "$OUT" '^Usage: personal-os-module list'
check nothing-called-so-far "" "$(calls)"

# ---- 2. turning the .exe layer on ---------------------------------------------

fresh
run as-user on exe -y
check on-not-root 6 "$RC"
check on-not-root-changes-nothing "|none" "$(calls)|$(state_of exe)"
run on exe -y
check on-exit 0 "$RC"
check on-calls "dpkg --add-architecture i386;apt-get update;apt-get install -y --no-install-recommends wine wine64 wine32:i386 fonts-wine libgl1-mesa-dri:i386 mesa-vulkan-drivers mesa-vulkan-drivers:i386 libgl1:i386 libvulkan1 libvulkan1:i386;apt-get clean" "$(calls)"
check on-state on "$(state_of exe)"
check_has on-says-plan "$OUT" "Install from the system's package archive: wine wine64 wine32:i386 fonts-wine"
check_has on-says-sizes "$OUT" 'about 490 MB to download, about 2240 MB on the disk'
check_has on-says-own-folder "$OUT" 'Each person who uses them needs about 1750 MB more'
check_has on-says-undo "$OUT" 'sudo personal-os-module off exe --remove'
check on-steps "Allowing i386 programs|Reading the package lists|Downloading and installing (this takes a few minutes)|done" \
  "$(printf '%s\n' "$OUT" | sed -n 's/^STEP: //p' | tr '\n' '|' | sed 's/|$//')"
check_lacks on-light-no-memory-talk "$OUT" 'memory'
run as-user list
check_has on-then-listed "$OUT" '^exe\|on\|light\|PC programs \(\.exe\)$'
run as-user show exe
check on-then-shown "on yes" "$(field state) $(field installed)"

# 32-bit programs were allowed before: that is left alone, now and when removing
fresh; echo i386 > "$T/foreign"
run on exe -y
check on-arch-already-there "apt-get update;apt-get install -y --no-install-recommends wine wine64 wine32:i386 fonts-wine libgl1-mesa-dri:i386 mesa-vulkan-drivers mesa-vulkan-drivers:i386 libgl1:i386 libvulkan1 libvulkan1:i386;apt-get clean" "$(calls)"
: > "$T/calls"; run off exe -y --remove
check_lacks off-keeps-an-arch-it-did-not-add "$(calls)" 'remove-architecture'

# asking first
fresh; ANSWER=n run on exe; ANSWER=
check on-answer-no 7 "$RC"
check on-answer-no-changes-nothing "|none" "$(calls)|$(state_of exe)"
fresh; ANSWER=y run on exe; ANSWER=
check on-answer-yes "0 on" "$RC $(state_of exe)"
fresh; run on exe </dev/null
check on-no-answer-is-no 7 "$RC"

# things that go wrong
fresh; : > "$T/fail/update"; run on exe -y
check on-update-fails 5 "$RC"
check on-update-fails-undoes-arch "dpkg --add-architecture i386;apt-get update;sleep 15;apt-get update;dpkg --remove-architecture i386;apt-get update" "$(calls)"
check_has on-update-fails-says-it-tried-again "$OUT" '^STEP: That did not finish; trying once more in a moment$'
check on-update-fails-state "none|" "$(state_of exe)|$(cat "$T/foreign")"
check_has on-update-fails-says "$OUT" 'could not read the package lists'
fresh; : > "$T/fail/install"; run on exe -y
check on-install-fails 5 "$RC"
check on-install-fails-state none "$(state_of exe)"
check_has on-install-fails-undoes-arch "$(calls)" 'dpkg --remove-architecture i386'
check on-install-fails-was-tried-twice "2 1" "$(grep -c '^apt-get install ' "$T/calls") $(grep -c '^sleep 15$' "$T/calls")"
check_has on-install-fails-says "$OUT" 'the installation did not finish. Try again later'
# a step that breaks off once (one download whose connection was reset, the package system held by another program for a
# moment) is tried a second time after a pause, and the layer is turned on
fresh; : > "$T/fail/install-once"; run on exe -y
check on-install-breaks-off-once "0 on" "$RC $(state_of exe)"
check on-install-breaks-off-once-is-tried-again "2 1" "$(grep -c '^apt-get install -y --no-install-recommends wine ' "$T/calls") $(grep -c '^sleep 15$' "$T/calls")"
check_has on-install-breaks-off-once-says-so "$OUT" '^STEP: That did not finish; trying once more in a moment$'
check_lacks on-install-breaks-off-once-undoes-nothing "$(calls)" 'dpkg --remove-architecture'
check_lacks on-install-breaks-off-once-no-failure-words "$OUT" 'did not finish. Try again later'
fresh; : > "$T/fail/update-once"; run on exe -y
check on-update-breaks-off-once "0 on" "$RC $(state_of exe)"
check on-update-breaks-off-once-is-tried-again "dpkg --add-architecture i386;apt-get update;sleep 15;apt-get update" "$(calls | cut -d ';' -f 1-4)"
check_lacks on-update-breaks-off-once-undoes-nothing "$(calls)" 'dpkg --remove-architecture'
# nothing waits and nothing is tried twice when all goes well
fresh; run on exe -y
check on-all-well-no-pause "0 0" "$(grep -c '^sleep' "$T/calls") $(printf '%s\n' "$OUT" | grep -c 'trying once more')"
check on-all-well-one-update-one-install "1 1" "$(grep -c '^apt-get update$' "$T/calls") $(grep -c '^apt-get install ' "$T/calls")"
fresh; echo 1500000 > "$T/freekb"; run on exe -y
check on-disk-full 5 "$RC"
check_has on-disk-full-says "$OUT" 'not enough free space: about 3990 MB is needed on the system drive and 1464 MB is free'
check on-disk-full-changes-nothing "" "$(calls)"
# room for the programs, but not for one person's .exe drive as well: still no
fresh; echo 3200000 > "$T/freekb"; run on exe -y
check on-disk-no-room-for-the-drive 5 "$RC"
fresh; echo 5000000 > "$T/freekb"; run on exe -y
check on-disk-room-for-both 0 "$RC"
run as-user show exe
check show-own-folder 1750 "$(field per_user_mb)"
fresh; echo arm64 > "$T/arch"; run on exe -y
check on-other-machine 3 "$RC"
# a system without apt: the everyday tools are there, apt-get is not
fresh; rm -f "$T/bin/apt-get"; mkdir -p "$T/tools"
for c in sed head grep awk sort cut cat tr mkdir mv rm id; do ln -sf "$(realtool "$c")" "$T/tools/$c"; done
OUT=$(PATH="$T/bin:$T/tools" PERSONAL_OS_ROOT="$T/root" PERSONAL_OS_TEST_UID=0 PERSONAL_OS_MEMINFO="$T/meminfo" PERSONAL_OS_CMDLINE="$T/cmdline" /bin/sh "$MOD" on exe -y 2>&1); RC=$?
check on-not-debian 3 "$RC"
check_has on-not-debian-says "$OUT" 'apt-get is not available'
# packages installed but the program is not there: not called "on"
fresh; sed -i 's/^PROBE="wine"$/PROBE="wine-that-is-not-there"/' "$T/root/usr/share/personal-os/modules/exe.module"; run on exe -y
check on-program-missing "5 none" "$RC $(state_of exe)"
# the live session: said plainly
fresh; echo "boot=live components quiet" > "$T/cmdline"; run on exe -y
check_has on-live-says "$OUT" 'This is the live session: what is installed now is kept in memory'
run as-user show exe; check show-live yes "$(field live)"

# layers that are not ready, or never will be
fresh
run on apple -y; check on-planned 4 "$RC"
check_has on-planned-says "$OUT" 'Apple-computer programs \(\.app\) are not ready in this version of Personal OS\. Darling'
run on ipa -y; check on-impossible 4 "$RC"
check_has on-impossible-says "$OUT" 'Apple phone apps \(\.ipa\) cannot be turned on\. They need Apple'
check on-not-ready-changes-nothing "" "$(calls)"
run on no-such-layer -y; check on-unknown 2 "$RC"

# ---- 3. turning it off, and on again ----------------------------------------------

fresh; run on exe -y; : > "$T/calls"
run as-user off exe -y; check off-not-root 6 "$RC"
run off exe -y
check off-exit 0 "$RC"
check off-calls "pkill -x wineserver;pkill -x wineserver64" "$(calls)"
check off-state off "$(state_of exe)"
check_has off-says-files-stay "$OUT" 'Their programs stay on'
run as-user show exe
check off-then-shown "off yes" "$(field state) $(field installed)"
# on again: only the switch, nothing is downloaded
: > "$T/calls"; run on exe -y
check on-again "0 on|" "$RC $(state_of exe)|$(calls)"
check_has on-again-says "$OUT" 'PC programs \(\.exe\) are on again'
# off and away
: > "$T/calls"; run off exe -y --remove
check remove-exit 0 "$RC"
check remove-calls "pkill -x wineserver;pkill -x wineserver64;apt-get purge -y wine wine64 wine32:i386 fonts-wine libgl1-mesa-dri:i386 mesa-vulkan-drivers mesa-vulkan-drivers:i386 libgl1:i386 libvulkan1 libvulkan1:i386;apt-get autoremove -y --purge;dpkg --remove-architecture i386" "$(calls)"
check remove-state "off|" "$(state_of exe)|$(cat "$T/foreign")"
check_has remove-says-own-files-stay "$OUT" 'Your own files stay where they are'
run as-user show exe
check remove-then-shown "off no" "$(field state) $(field installed)"
# other 32-bit programs are still there: that kind stays allowed, and that is said
fresh; run on exe -y; : > "$T/fail/remove-arch"; run off exe -y --remove
check remove-arch-in-use 0 "$RC"
check_has remove-arch-in-use-says "$OUT" 'other i386 programs are still installed'
fresh; run on exe -y; : > "$T/fail/purge"; run off exe -y --remove
check remove-purge-fails "5 off" "$RC $(state_of exe)"
fresh; run on exe -y; : > "$T/calls"; ANSWER=n run off exe; ANSWER=
check off-answer-no "7 on|" "$RC $(state_of exe)|$(calls)"
# a program installed by hand, without this switch, counts as on; off still switches it off
fresh; printf '#!/bin/sh\nexit 0\n' > "$T/bin/wine"; chmod +x "$T/bin/wine"
run as-user show exe; check by-hand-counts-as-on on "$(field state)"
run off exe -y; run as-user show exe; check by-hand-can-be-switched-off off "$(field state)"

# ---- 3b. extra files: fetched, checked against their fingerprint, put in place -------

addon_layer() { # a layer called addtest with two extra files that $T/web serves
  printf 'ALPHA-CONTENT' > "$T/web/alpha.msi"
  printf 'BETA-CONTENT' > "$T/web/beta-x86.msi"
  A=$(sha256sum "$T/web/alpha.msi" | cut -d' ' -f1)
  B=$(sha256sum "$T/web/beta-x86.msi" | cut -d' ' -f1)
  cat > "$T/root/etc/personal-os/modules/addtest.module" <<EOF
TITLE="Test apps"
SUMMARY="made up"
STATE="ready"
PACKAGES="bigthing"
PROBE="bigthing"
WEIGHT="light"
DOWNLOAD_MB="10"
DISK_MB="20"
ADDONS="ALPHA BETA"
ADDON_ALPHA="https://dl.winehq.org/wine/wine-mono/1.0/alpha.msi $A wine/mono/alpha.msi"
ADDON_BETA="https://dl.winehq.org/wine/wine-gecko/2.0/beta-x86.msi $B wine/gecko/beta-x86.msi"
EOF
}
there() { [ -f "$T/root/usr/share/wine/$1" ] && echo yes || echo no; }
fetches() { calls | tr ';' '\n' | grep '^wget' | tr '\n' ' ' | sed 's/ $//'; }
leftovers() { find "$T/root/usr/share" -name '*.new.*' 2>/dev/null | head -n 3; }
ALPHA_URL=https://dl.winehq.org/wine/wine-mono/1.0/alpha.msi
BETA_URL=https://dl.winehq.org/wine/wine-gecko/2.0/beta-x86.msi

fresh; addon_layer
run as-user show addtest
check addons-shown "ALPHA BETA" "$(field addons)"
run on addtest -y
check addons-on-exit 0 "$RC"
check addons-installed "ALPHA-CONTENT|BETA-CONTENT" "$(cat "$T/root/usr/share/wine/mono/alpha.msi")|$(cat "$T/root/usr/share/wine/gecko/beta-x86.msi")"
check addons-mode "644 644" "$(stat -c %a "$T/root/usr/share/wine/mono/alpha.msi") $(stat -c %a "$T/root/usr/share/wine/gecko/beta-x86.msi")"
check addons-calls "apt-get update;apt-get install -y --no-install-recommends bigthing;apt-get clean;wget $ALPHA_URL;wget $BETA_URL" "$(calls)"
check addons-state on "$(state_of addtest)"
check_has addons-plan-says "$OUT" 'Fetch these extra files, which the package archive does not have'
check_has addons-plan-names "$OUT" '^       alpha\.msi$'
check_has addons-plan-only-winehq "$OUT" 'only from dl\.winehq\.org'
check_has addons-plan-fingerprint "$OUT" 'must match a fingerprint'
check_has addons-steps "$OUT" '^STEP: Downloading alpha\.msi$'
check addons-no-leftovers "" "$(leftovers)"
check_lacks addons-all-there-no-complaint "$OUT" 'Not installed'

# a file that is not the one it should be is thrown away; the rest goes on
fresh; addon_layer; printf 'TAMPERED' > "$T/web/beta-x86.msi"
run on addtest -y
check addons-tampered-exit "0 on" "$RC $(state_of addtest)"
check addons-tampered-kept-out "yes no" "$(there mono/alpha.msi) $(there gecko/beta-x86.msi)"
check_has addons-tampered-says "$OUT" 'beta-x86\.msi was not the file it should be \(its fingerprint is different\); it was thrown away'
check_has addons-tampered-sums-up "$OUT" '^Not installed: beta-x86\.msi$'
check_has addons-tampered-how-to-retry "$OUT" 'To try again: sudo personal-os-module on addtest'
check addons-tampered-no-leftovers "" "$(leftovers)"
# put right, and run again: only the missing file is fetched
printf 'BETA-CONTENT' > "$T/web/beta-x86.msi"; : > "$T/calls"
run on addtest -y
check addons-retry-fetches-only-the-missing "wget $BETA_URL" "$(fetches)"
check addons-retry-done "yes yes" "$(there mono/alpha.msi) $(there gecko/beta-x86.msi)"
check_lacks addons-retry-no-complaint "$OUT" 'Not installed'
# nothing to fetch when everything is there and right
: > "$T/calls"; run on addtest -y
check addons-present-not-fetched "" "$(fetches)"
# a file that is there but is not the right one (damaged, or put there by hand) is fetched again
printf 'DAMAGED' > "$T/root/usr/share/wine/mono/alpha.msi"; : > "$T/calls"
run on addtest -y
check addons-damaged-fetched-again "wget $ALPHA_URL|ALPHA-CONTENT" "$(fetches)|$(cat "$T/root/usr/share/wine/mono/alpha.msi")"

# not on the maker's server, or no network at all
fresh; addon_layer; rm -f "$T/web/alpha.msi"
run on addtest -y
check addons-not-found "0 on" "$RC $(state_of addtest)"
check_has addons-not-found-says "$OUT" 'alpha\.msi could not be fetched \(the download program ended with status 8\)'
check addons-not-found-the-other-came "no yes" "$(there mono/alpha.msi) $(there gecko/beta-x86.msi)"
fresh; addon_layer; : > "$T/fail/fetch"
run on addtest -y
check addons-no-network "0 on" "$RC $(state_of addtest)"
check_has addons-no-network-says-status "$OUT" 'beta-x86\.msi could not be fetched \(the download program ended with status 4\)'
check_has addons-no-network-says-both "$OUT" '^Not installed: alpha\.msi beta-x86\.msi$'
check_has addons-no-network-still-works "$OUT" 'Test apps work without them'
# switched off and on again: that is when a file that was left out gets its other try
run off addtest -y; rm -f "$T/fail/fetch"; : > "$T/calls"
run on addtest -y
check addons-on-again-exit "0 on" "$RC $(state_of addtest)"
check addons-on-again-got-them "yes yes" "$(there mono/alpha.msi) $(there gecko/beta-x86.msi)"
check addons-on-again-fetched "wget $ALPHA_URL wget $BETA_URL" "$(fetches)"
check_has addons-on-again-says "$OUT" 'Test apps are on again'
check_lacks addons-on-again-no-complaint "$OUT" 'Not installed'

# off keeps them, off --remove takes them and their folders away
fresh; addon_layer; run on addtest -y
run off addtest -y
check addons-off-keeps-them "yes yes" "$(there mono/alpha.msi) $(there gecko/beta-x86.msi)"
run off addtest -y --remove
check addons-remove-exit 0 "$RC"
check addons-removed "no no" "$(there mono/alpha.msi) $(there gecko/beta-x86.msi)"
check addons-removed-folders "no no" "$([ -d "$T/root/usr/share/wine/mono" ] && echo yes || echo no) $([ -d "$T/root/usr/share/wine/gecko" ] && echo yes || echo no)"
# a folder with something else in it is left alone
fresh; addon_layer; run on addtest -y; : > "$T/root/usr/share/wine/mono/mine.txt"
run off addtest -y --remove
check addons-remove-keeps-others "no yes" "$(there mono/alpha.msi) $(there mono/mine.txt)"

# no download program on the computer: a small one is installed for the job and taken away after
fresh; addon_layer; rm -f "$T/bin/wget"; make_tools
OUT=$(printf 'y\n' | PATH="$T/bin:$T/tools" PERSONAL_OS_ROOT="$T/root" PERSONAL_OS_TEST_UID=0 PERSONAL_OS_MEMINFO="$T/meminfo" PERSONAL_OS_CMDLINE="$T/cmdline" /bin/sh "$MOD" on addtest -y 2>&1); RC=$?
check addons-no-fetcher-exit 0 "$RC"
check addons-no-fetcher-calls "apt-get update;apt-get install -y --no-install-recommends bigthing;apt-get clean;apt-get install -y --no-install-recommends wget ca-certificates;wget $ALPHA_URL;wget $BETA_URL;apt-get purge -y wget" "$(calls)"
check addons-no-fetcher-installed "yes yes" "$(there mono/alpha.msi) $(there gecko/beta-x86.msi)"
check addons-no-fetcher-taken-away "no" "$([ -e "$T/bin/wget" ] && echo yes || echo no)"

# no download program and none can be installed: said, nothing fetched, the layer stays on
fresh; addon_layer; rm -f "$T/bin/wget"; make_tools; : > "$T/fail/wget"
OUT=$(printf 'y\n' | PATH="$T/bin:$T/tools" PERSONAL_OS_ROOT="$T/root" PERSONAL_OS_TEST_UID=0 PERSONAL_OS_MEMINFO="$T/meminfo" PERSONAL_OS_CMDLINE="$T/cmdline" /bin/sh "$MOD" on addtest -y 2>&1); RC=$?
check addons-no-fetcher-possible-exit "0 on" "$RC $(state_of addtest)"
check_has addons-no-fetcher-possible-says "$OUT" 'no download program could be installed, so the extra files were not fetched'
check_has addons-no-fetcher-possible-lists "$OUT" '^Not installed: alpha\.msi beta-x86\.msi$'
check addons-no-fetcher-possible-nothing-fetched "" "$(fetches)"
# the list of certificate makers is missing: it is installed first, and kept
fresh; addon_layer; rm -f "$T/root/etc/ssl/certs/ca-certificates.crt"
run on addtest -y
check addons-no-certificates-calls "apt-get update;apt-get install -y --no-install-recommends bigthing;apt-get clean;apt-get install -y --no-install-recommends ca-certificates;wget $ALPHA_URL;wget $BETA_URL" "$(calls)"
check addons-no-certificates-done "0 yes yes" "$RC $(there mono/alpha.msi) $(there gecko/beta-x86.msi)"

# what a layer file may ask for: only https, only dl.winehq.org, only these folders, only a fingerprint
n=0
for bad in \
  'http://dl.winehq.org/wine/wine-mono/1.0/alpha.msi @A wine/mono/alpha.msi' \
  'https://example.org/wine/wine-mono/1.0/alpha.msi @A wine/mono/alpha.msi' \
  'https://dl.winehq.org.example.org/wine/wine-mono/1.0/alpha.msi @A wine/mono/alpha.msi' \
  'https://example.org/dl.winehq.org/wine/wine-mono/1.0/alpha.msi @A wine/mono/alpha.msi' \
  'https://dl.winehq.org/wine/wine-mono/1.0/alpha.msi?x=1 @A wine/mono/alpha.msi' \
  'https://dl.winehq.org/wine/wine-mono/1.0/alpha.exe @A wine/mono/alpha.msi' \
  'https://dl.winehq.org/wine/other/1.0/alpha.msi @A wine/mono/alpha.msi' \
  'https://dl.winehq.org/wine/wine-mono/../x/alpha.msi @A wine/mono/alpha.msi' \
  'https://dl.winehq.org/wine/wine-mono/1.0/alpha.msi 1234 wine/mono/alpha.msi' \
  'https://dl.winehq.org/wine/wine-mono/1.0/alpha.msi ABCDEF0123456789ABCDEF0123456789ABCDEF0123456789ABCDEF0123456789 wine/mono/alpha.msi' \
  'https://dl.winehq.org/wine/wine-mono/1.0/alpha.msi @A wine/mono/../../../etc/alpha.msi' \
  'https://dl.winehq.org/wine/wine-mono/1.0/alpha.msi @A /etc/alpha.msi' \
  'https://dl.winehq.org/wine/wine-mono/1.0/alpha.msi @A wine/other/alpha.msi' \
  'https://dl.winehq.org/wine/wine-mono/1.0/alpha.msi @A wine/mono/alpha.exe' \
  'https://dl.winehq.org/wine/wine-mono/1.0/alpha.msi @A wine/mono/alpha.msi extra' \
  'https://dl.winehq.org/wine/wine-mono/1.0/alpha.msi @A' \
  ''; do
  n=$((n + 1))
  fresh; addon_layer
  grep -v '^ADDON_ALPHA=' "$T/root/etc/personal-os/modules/addtest.module" > "$T/m"
  printf 'ADDON_ALPHA="%s"\n' "$(printf '%s' "$bad" | sed "s|@A|$A|")" >> "$T/m"
  mv "$T/m" "$T/root/etc/personal-os/modules/addtest.module"
  run on addtest -y
  check "addons-spec-refused-$n" "2 none|" "$RC $(state_of addtest)|$(calls)"
done
check_has addons-spec-refused-says "$OUT" 'names things this program does not accept: addon:ALPHA'
# a name with no line, or a name that is not plain
for names in 'ALPHA BETA GAMMA' 'ALPHA beta' 'ALPHA ../x' 'ALPHA B-ETA'; do
  fresh; addon_layer
  sed -i "s|^ADDONS=.*|ADDONS=\"$names\"|" "$T/root/etc/personal-os/modules/addtest.module"
  run on addtest -y
  check "addons-names-refused-$names" "2 none|" "$RC $(state_of addtest)|$(calls)"
done

# the .exe layer that comes with Personal OS: its line passes these rules, and
# the program goes to the right addresses (nothing real is fetched here)
fresh
cp "$REPO/desktop/modules/exe.module" "$T/root/etc/personal-os/modules/exe.module"
run as-user show exe
check windows-file-addons "MONO" "$(field addons)"
check_has windows-file-says-origin "$(field comes_from)" "One extra that the package sources do not have"
check_has windows-show-after-on "$(field after_on)" '^Open an \.exe or \.msi file from the file manager'
run on exe -y
check windows-file-accepted "0 on" "$RC $(state_of exe)"
check windows-file-fetches "wget https://dl.winehq.org/wine/wine-mono/9.4.0/wine-mono-9.4.0-x86.msi" "$(fetches)"
check_has windows-file-no-fakes-pass "$OUT" '^Not installed: wine-mono-9\.4\.0-x86\.msi$'
f=$REPO/desktop/modules/exe.module
check windows-file-one-fingerprint 1 "$(grep -c -E '^ADDON_[A-Z0-9]+="https://dl\.winehq\.org/[^ ]+\.msi [0-9a-f]{64} wine/(mono|gecko)/[^ /]+\.msi"$' "$f")"
check windows-file-versions-agree-with-the-addresses "" "$(sed -n 's|^ADDON_[A-Z0-9]*="https://dl\.winehq\.org/wine/wine-\(mono\|gecko\)/\([0-9.]*\)/\([^ ]*\) .* wine/\(mono\|gecko\)/\([^ ]*\)"$|\1 \2 \3 \4 \5|p' "$f" | awk '{ if ($3 != $5 || index($3, $2) == 0 || $1 != "wine-" && 0) print "wrong:", $0 }' | head -n 3)"

# ---- 4. memory: heavy layers warn, and stay off below their floor -----------------

heavy() { # a made-up heavy layer: needs 2000 MB, floor 3000 MB
  cat > "$T/root/etc/personal-os/modules/big.module" <<'EOF'
ORDER="5"
TITLE="Big apps"
SUMMARY="A made-up heavy layer."
STATE="ready"
PACKAGES="bigthing"
PROBE="bigthing"
WEIGHT="heavy"
RAM_NEED_MB="2000"
RAM_FLOOR_MB="3000"
DOWNLOAD_MB="900"
DISK_MB="2500"
EOF
}
verdict_for() { mem "$1" "$2"; run as-user show big; field verdict; }
fresh; heavy
check verdict-plenty ok "$(verdict_for 16000 12000)"
check verdict-tight tight "$(verdict_for 3800 3000)"
check verdict-busy busy "$(verdict_for 8000 1500)"
check verdict-tight-and-busy tight+busy "$(verdict_for 3800 900)"
check verdict-below-floor refuse "$(verdict_for 2900 2500)"
check verdict-exactly-the-floor tight "$(verdict_for 3000 2500)"
check verdict-just-enough ok "$(verdict_for 4000 2000)"
mem 3800 900; run as-user show big
check_has words-how-much "$OUT" '^memory_words=Big apps take about 2\.0 GB of memory while they run\. This computer has 3\.7 GB in all, and 900 MB of it is free right now\.$'
check_has words-slow-or-hang "$OUT" '^memory_words=That leaves little for everything else: the PC can become slow, or hang, while they run\.$'
check_has words-close-programs "$OUT" '^memory_words=Right now too little is free: close other programs'
mem 16000 12000; run as-user show big
check_lacks words-none-when-plenty "$OUT" '^memory_words='
check_has list-order-and-yours-first "$(run as-user list; printf '%s\n' "$OUT" | head -n 1)" '^big\|off\|heavy\|Big apps$'

# below the floor: not turned on, whatever is answered
fresh; heavy; mem 2900 2500
run on big -y
check floor-refuses 5 "$RC"
check floor-refuses-changes-nothing "|none" "$(calls)|$(state_of big)"
check_has floor-says-why "$OUT" 'Big apps need at least 2\.9 GB of memory in the computer\. This one has 2\.8 GB, so they stay off'
check_has floor-says-where "$OUT" 'RAM_FLOOR_MB in .*/etc/personal-os/modules/big\.module'
# tight: a warning and a question
fresh; heavy; mem 3800 3000
ANSWER=n run on big; ANSWER=
check tight-answer-no "7 none" "$RC $(state_of big)"
check_has tight-warns "$OUT" 'the PC can become slow, or hang, while they run'
run on big -y
check tight-yes-goes-on "0 on" "$RC $(state_of big)"
check_has tight-yes-still-warns "$OUT" 'the PC can become slow, or hang'
# plenty: no talk of memory
fresh; heavy; mem 16000 12000; run on big -y
check plenty-exit 0 "$RC"
check_lacks plenty-no-warning "$OUT" 'become slow|or hang|of memory'
# switched off and on again on a small computer: the warning comes again
fresh; heavy; mem 16000 12000; run on big -y; run off big -y; mem 3800 900
ANSWER=n run on big; ANSWER=
check on-again-tight-asks "7 off" "$RC $(state_of big)"
# a light layer never talks about memory, even on a small computer
fresh; mem 1900 300; run on exe -y
check light-on-small-computer "0 on" "$RC $(state_of exe)"
check_lacks light-small-no-memory-talk "$OUT" 'become slow|or hang|of memory'

# ---- 5. the files are read as text, and only plain things get through ----------------

fresh; heavy
sed -i 's/^PACKAGES="bigthing"$/PACKAGES="bigthing; rm -rf \/"/' "$T/root/etc/personal-os/modules/big.module"
run on big -y
check bad-package-refused 2 "$RC"
check bad-package-changes-nothing "" "$(calls)"
fresh; heavy
echo 'ARCHITECTURES="armhf"' >> "$T/root/etc/personal-os/modules/big.module"
run on big -y; check unknown-architecture-refused 2 "$RC"
fresh; heavy
printf 'TITLE="$(touch %s/ran-as-code)"\n' "$T" >> "$T/root/etc/personal-os/modules/big.module"
run as-user list; run as-user show big; run on big -y
check file-is-not-run no "$([ -e "$T/ran-as-code" ] && echo yes || echo no)"
# your file replaces the one Personal OS comes with
fresh
sed 's/^TITLE=.*/TITLE=".exe programs, my way"/' "$T/root/usr/share/personal-os/modules/exe.module" > "$T/root/etc/personal-os/modules/exe.module"
run as-user show exe
check yours-replaces-ours ".exe programs, my way" "$(field title)"
check_has yours-is-the-file "$(field file)" '/etc/personal-os/modules/exe\.module$'
# odd numbers fall back to nothing rather than to a shell error
fresh; heavy
sed -i 's/^RAM_NEED_MB=.*/RAM_NEED_MB="lots"/; s/^RAM_FLOOR_MB=.*/RAM_FLOOR_MB="-5"/' "$T/root/etc/personal-os/modules/big.module"
run as-user show big
check odd-numbers "0 0 0" "$RC $(field ram_need_mb) $(field ram_floor_mb)"

# ---- 6. the layers Personal OS comes with ---------------------------------------------

for f in "$REPO"/desktop/modules/*.module; do
  n=${f##*/}
  check "module-lines-$n" "" "$(grep -v '^#' "$f" | grep -v '^$' | grep -Ev '^[A-Z][A-Z0-9_]*="[^"$`\\]*"$' | head -n 2)"
  check "module-has-title-$n" 1 "$(grep -c '^TITLE="..*"$' "$f")"
  check "module-state-$n" 1 "$(grep -c -E '^STATE="(ready|planned|impossible)"$' "$f")"
done
# what is not ready says why, and installs nothing
for n in apple ipa; do
  f=$REPO/desktop/modules/$n.module
  check "module-not-ready-says-why-$n" 1 "$(grep -c '^NOTE="..*"$' "$f")"
  check "module-not-ready-no-packages-$n" 1 "$(grep -c '^PACKAGES=""$' "$f")"
done

# the virtual PC layer: ready, the system's packages, a heavy kind of app that asks for its memory
f=$REPO/desktop/modules/vpc.module
check pc-file-ready 1 "$(grep -c '^STATE="ready"$' "$f")"
check pc-file-packages 1 "$(grep -c '^PACKAGES="qemu-system-x86 qemu-system-gui qemu-utils ovmf swtpm swtpm-tools"$' "$f")"
check pc-file-probe 1 "$(grep -c '^PROBE="qemu-system-x86_64"$' "$f")"
check pc-file-heavy 1 "$(grep -c '^WEIGHT="heavy"$' "$f")"
check pc-file-no-helper 0 "$(grep -c '^HELPER=' "$f")"
check pc-file-no-extra-downloads 0 "$(grep -c '^ADDON' "$f")"
check pc-file-memory "4800 5500" "$(sed -n 's/^RAM_NEED_MB="\(.*\)"$/\1/p' "$f") $(sed -n 's/^RAM_FLOOR_MB="\(.*\)"$/\1/p' "$f")"
check pc-file-sizes "40 190 0" "$(sed -n 's/^DOWNLOAD_MB="\(.*\)"$/\1/p' "$f") $(sed -n 's/^DISK_MB="\(.*\)"$/\1/p' "$f") $(sed -n 's/^PER_USER_MB="\(.*\)"$/\1/p' "$f")"
check pc-file-says-own-licence 1 "$(grep -c 'you bring your own installation disc and licence' "$f")"
fresh
run as-user show vpc
check pc-show-fields "vpc|Another system, in a virtual PC (.iso)|off|no|heavy|qemu-system-x86 qemu-system-gui qemu-utils ovmf swtpm swtpm-tools||ok|no" \
  "$(field name)|$(field title)|$(field state)|$(field installed)|$(field weight)|$(field packages)|$(field architectures)|$(field verdict)|$(field live)"
check pc-show-memory "4800 5500" "$(field ram_need_mb) $(field ram_floor_mb)"
check_has pc-show-after-on "$(field after_on)" 'bring your own installation disc .an \.iso file. and licence'
check_has pc-show-after-on-says-how "$(field after_on)" 'Open the disc image from the file manager.*personal-os-vm open FILE\.iso'
run on vpc -y
check pc-on-exit 0 "$RC"
check pc-on-calls "apt-get update;apt-get install -y --no-install-recommends qemu-system-x86 qemu-system-gui qemu-utils ovmf swtpm swtpm-tools;apt-get clean" "$(calls)"
check pc-on-state on "$(state_of vpc)"
check_has pc-on-says-sizes "$OUT" 'about 40 MB to download, about 190 MB on the disk'
check_lacks pc-on-says-no-own-folder "$OUT" 'Each person who uses them needs'
check_has pc-on-says-undo "$OUT" 'sudo personal-os-module off vpc --remove'
check_lacks pc-on-no-32-bit "$(calls)" 'add-architecture'
run as-user list
check_has pc-on-then-listed "$OUT" '^vpc\|on\|heavy\|Another system, in a virtual PC \(\.iso\)$'
# off keeps the programs; the virtual PC program is told by the state file
: > "$T/calls"; run off vpc -y
check pc-off-exit 0 "$RC"
check pc-off-keeps-the-packages "" "$(calls)"
check pc-off-state off "$(state_of vpc)"
run as-user list
check_has pc-off-then-listed "$OUT" '^vpc\|off\|heavy\|'
check pc-off-programs-still-there yes "$([ -x "$T/bin/qemu-system-x86_64" ] && echo yes || echo no)"
run on vpc -y
check pc-on-again-no-download "0 on" "$RC $(state_of vpc)"
check pc-on-again-calls "" "$(calls)"
# a computer that is too small: it stays off, and says why; a small one is warned
fresh; mem 4000 3000
run on vpc -y
check pc-small-refuses 5 "$RC"
check pc-small-refuses-changes-nothing "|none" "$(calls)|$(state_of vpc)"
check_has pc-small-refuses-says "$OUT" 'need at least 5\.4 GB of memory in the computer\. This one has 3\.9 GB, so they stay off'
fresh; mem 6000 5000
run on vpc -y
check pc-tight-warns-and-goes-on "0 on" "$RC $(state_of vpc)"
check_has pc-tight-says "$OUT" 'take about 4\.7 GB of memory while they run\. This computer has 5\.9 GB in all'
check_has pc-tight-says-little-left "$OUT" 'That leaves little for everything else'
fresh; mem 8000 3000
run on vpc -y
check_has pc-busy-says "$OUT" 'Right now too little is free'
# remove: packages purged
fresh
run on vpc -y
: > "$T/calls"; run off vpc -y --remove
check pc-remove-calls "apt-get purge -y qemu-system-x86 qemu-system-gui qemu-utils ovmf swtpm swtpm-tools;apt-get autoremove -y --purge" "$(calls)"

# ---- 7. a layer that a helper program sets up (phone apps) -----------------------

helper() { # a made-up helper where the real one would be: it says what it was asked
  mkdir -p "$T/root/usr/local/bin"
  cat > "$T/root/usr/local/bin/personal-os-add-phone-apps" <<EOF
#!/bin/sh
echo "helper \$*" >> "$T/calls"
case " \$* " in
  *" --plan "*)   echo "the helper would do this and that"; exit 0 ;;
  *" --stop "*)   exit 0 ;;
  *" --remove "*) rm -f "$T/bin/waydroid"; exit 0 ;;
esac
[ ! -e "$T/fail/helper" ] || { echo "helper: it broke (made up)" >&2; exit 5; }
echo "STEP: Installing Waydroid"
printf '#!/bin/sh\nexit 0\n' > "$T/bin/waydroid"
chmod +x "$T/bin/waydroid"
EOF
  chmod +x "$T/root/usr/local/bin/personal-os-add-phone-apps"
}

fresh; helper
run as-user show apk
check helper-shown "personal-os-add-phone-apps|off|no|heavy" "$(field helper)|$(field state)|$(field installed)|$(field weight)"
check_has helper-shown-origin "$(field comes_from)" 'come from the Waydroid project.s servers, not from the system.s own package sources'
check_has helper-shown-after-on "$(field after_on)" '^Open an \.apk file from the file manager'
# every layer that can be turned on says what to do next
for f in "$REPO"/desktop/modules/*.module; do
  if grep -q '^STATE="ready"$' "$f"; then
    check "after-on-in-$(basename "$f" .module)" 1 "$(grep -c '^AFTER_ON="[^"]\{20,\}"$' "$f")"
  fi
done
run on apk -y
check helper-on-exit 0 "$RC"
check helper-on-calls "helper --plan;helper --yes" "$(calls)"
check helper-on-state on "$(state_of apk)"
check_has helper-on-shows-the-helpers-plan "$OUT" '^the helper would do this and that$'
check_has helper-on-says "$OUT" '^Phone apps \(\.apk\) are on\.$'
check helper-on-steps "Installing Waydroid|done" "$(printf '%s\n' "$OUT" | sed -n 's/^STEP: //p' | tr '\n' '|' | sed 's/|$//')"
check_lacks helper-on-enough-memory-no-warning "$OUT" 'memory'
# switched off: the helper stops things; on again: it starts them, nothing is asked twice
: > "$T/calls"; run off apk -y
check helper-off "0 off|helper --stop" "$RC $(state_of apk)|$(calls)"
: > "$T/calls"; run on apk -y
check helper-on-again "0 on|helper --yes" "$RC $(state_of apk)|$(calls)"
check_has helper-on-again-says "$OUT" 'Phone apps \(\.apk\) are on again'
# off and away
: > "$T/calls"; run off apk -y --remove
check helper-remove "0 off|helper --stop;helper --remove --yes" "$RC $(state_of apk)|$(calls)"
run as-user show apk; check helper-remove-then-shown "off no" "$(field state) $(field installed)"
# a 4 GB computer: the warning the layer file asks for, then the question
fresh; helper; mem 3800 3000
ANSWER=n run on apk; ANSWER=
check helper-tight-answer-no "7 none|helper --plan" "$RC $(state_of apk)|$(calls)"
check_has helper-tight-warns "$OUT" 'Phone apps \(\.apk\) take about 2\.0 GB of memory while they run\. This computer has 3\.7 GB in all'
check_has helper-tight-warns-hang "$OUT" 'the PC can become slow, or hang'
fresh; helper; mem 3800 1200; run as-user show apk
check helper-tight-and-busy "tight+busy" "$(field verdict)"
# too little memory for it at all: it stays off, and the helper is not even asked
fresh; helper; mem 2800 2000; run on apk -y
check helper-refused "5 none|" "$RC $(state_of apk)|$(calls)"
check_has helper-refused-says "$OUT" 'need at least 2\.9 GB of memory in the computer\. This one has 2\.7 GB, so they stay off'
# no room on the disk: said before anything is set up
fresh; helper; echo 2000000 > "$T/freekb"; run on apk -y
check helper-disk-full "5 none|helper --plan" "$RC $(state_of apk)|$(calls)"
# the helper is not there, or breaks
fresh; run on apk -y
check helper-missing "3 none|" "$RC $(state_of apk)|$(calls)"
check_has helper-missing-says "$OUT" 'personal-os-add-phone-apps\) is not on this computer'
fresh; helper; : > "$T/fail/helper"; run on apk -y
check helper-fails "5 none" "$RC $(state_of apk)"
check_has helper-fails-says "$OUT" 'Phone apps \(\.apk\) were not turned on'
check_has helper-fails-shows-its-words "$OUT" 'it broke \(made up\)'
# a layer file cannot name any program it likes as its helper
for bad in 'rm' '/bin/sh' '../../../bin/sh' 'personal-os-add-' 'personal-os-add-x y' 'personal-os-add-../../x' 'personal-os-add-X'; do
  fresh; helper
  sed "s|^HELPER=.*|HELPER=\"$bad\"|" "$REPO/desktop/modules/apk.module" > "$T/root/etc/personal-os/modules/apk.module"
  run on apk -y
  check "helper-name-refused-$bad" "2 none|" "$RC $(state_of apk)|$(calls)"
done
check_has helper-name-refused-says "$OUT" 'names things this program does not accept: helper:'
# the layer file that comes with Personal OS
f=$REPO/desktop/modules/apk.module
check android-file-helper 1 "$(grep -c '^HELPER="personal-os-add-phone-apps"$' "$f")"
check android-file-heavy 1 "$(grep -c '^WEIGHT="heavy"$' "$f")"
check android-file-no-debian-packages 1 "$(grep -c '^PACKAGES=""$' "$f")"
check android-file-says-origin 1 "$(grep -c '^COMES_FROM="..*not from the system.s own package sources' "$f")"

# the RustDesk layer that comes with Personal OS: a light layer that a helper sets up, and what its words must say
f=$REPO/desktop/modules/rustdesk.module
check rustdesk-file-helper 1 "$(grep -c '^HELPER="personal-os-add-rustdesk"$' "$f")"
check rustdesk-file-light 1 "$(grep -c '^WEIGHT="light"$' "$f")"
check rustdesk-file-no-system-packages 1 "$(grep -c '^PACKAGES=""$' "$f")"
check rustdesk-file-comes-after-the-others 1 "$(grep -c '^ORDER="50"$' "$f")"
check rustdesk-file-probe 1 "$(grep -c '^PROBE="rustdesk"$' "$f")"
check rustdesk-file-says-origin 1 "$(grep -c '^COMES_FROM="..*not from the system.s own package sources' "$f")"
check rustdesk-file-says-fingerprint 1 "$(grep -c '^COMES_FROM="..*SHA-256 fingerprint' "$f")"
check rustdesk-file-says-service 1 "$(grep -c '^COMES_FROM="..*background service' "$f")"
check rustdesk-file-says-no-self-update 1 "$(grep -c '^COMES_FROM="..*does not update itself' "$f")"
check rustdesk-file-says-what-was-not-tried 1 "$(grep -c '^AFTER_ON=".*may not work yet' "$f")"
# Settings shows the words about where a layer comes from only when it also has a download size and a disk size
check rustdesk-file-has-both-sizes 2 "$(grep -c -E '^(DOWNLOAD_MB|DISK_MB)="[1-9][0-9]*"$' "$f")"
check rustdesk-helper-is-shipped yes "$([ -x "$REPO/launcher/bin/personal-os-add-rustdesk" ] && echo yes || echo no)"
# the real layer file with a made-up helper
fresh
mkdir -p "$T/root/usr/local/bin"
cat > "$T/root/usr/local/bin/personal-os-add-rustdesk" <<EOF
#!/bin/sh
echo "rustdesk-helper \$*" >> "$T/calls"
case " \$* " in
  *" --plan "*)   echo "the RustDesk helper would do this"; exit 0 ;;
  *" --stop "*)   exit 0 ;;
  *" --remove "*) rm -f "$T/bin/rustdesk"; exit 0 ;;
esac
echo "STEP: Installing RustDesk"
printf '#!/bin/sh\nexit 0\n' > "$T/bin/rustdesk"
chmod +x "$T/bin/rustdesk"
EOF
chmod +x "$T/root/usr/local/bin/personal-os-add-rustdesk"
run as-user show rustdesk
check rustdesk-shown "personal-os-add-rustdesk|off|no|light|RustDesk (remote desktop)" "$(field helper)|$(field state)|$(field installed)|$(field weight)|$(field title)"
check_has rustdesk-shown-origin "$(field comes_from)" 'not from the system.s own package sources'
run on rustdesk -y
check rustdesk-on "0 on|rustdesk-helper --plan;rustdesk-helper --yes" "$RC $(state_of rustdesk)|$(calls)"
check_has rustdesk-on-shows-the-helpers-plan "$OUT" '^the RustDesk helper would do this$'
check rustdesk-on-steps "Installing RustDesk|done" "$(printf '%s\n' "$OUT" | sed -n 's/^STEP: //p' | tr '\n' '|' | sed 's/|$//')"
: > "$T/calls"; run off rustdesk -y
check rustdesk-off "0 off|rustdesk-helper --stop" "$RC $(state_of rustdesk)|$(calls)"
: > "$T/calls"; run off rustdesk -y --remove
check rustdesk-remove "0 off|rustdesk-helper --stop;rustdesk-helper --remove --yes" "$RC $(state_of rustdesk)|$(calls)"

# ---- the two switches for everyday files: the player for films and music, and the office programs -------------------
# They are layers like the others: packages of the system's own sources, a program that is there when they are on.
fresh; run on films -y
check films-on "0 on" "$RC $(state_of films)"
check films-on-calls "apt-get update;apt-get install -y --no-install-recommends vlc;apt-get clean" "$(calls)"
check_has films-on-says-so "$OUT" '^Films and music \(VLC\) are on\.$'
run as-user list
check_has films-on-list "$OUT" '^films\|on\|light\|Films and music \(VLC\)$'
check_has films-on-leaves-the-office-off "$OUT" '^office\|off\|light\|Office documents \(LibreOffice\)$'
run as-user show films
check films-show "on yes 50 170 vlc" "$(field state) $(field installed) $(field download_mb) $(field disk_mb) $(field packages)"
check_has films-show-what-next "$(field after_on)" '^Open a film or a piece of music from the file manager and it plays in VLC'
check_has films-show-where-from "$(field comes_from)" "^VLC comes from the system's package sources"
: > "$T/calls"; run off films -y
check films-off "0 off|" "$RC $(state_of films)|$(calls)"
check films-off-keeps-the-player yes "$([ -x "$T/bin/vlc" ] && echo yes || echo no)"
run as-user list
check_has films-off-list "$OUT" '^films\|off\|light\|Films and music \(VLC\)$'
run on films -y; : > "$T/calls"; run off films -y --remove
check films-remove "0 off|apt-get purge -y vlc;apt-get autoremove -y --purge" "$RC $(state_of films)|$(calls)"
check films-remove-takes-the-player no "$([ -x "$T/bin/vlc" ] && echo yes || echo no)"
fresh; run on office -y
check office-on "0 on" "$RC $(state_of office)"
check office-on-calls "apt-get update;apt-get install -y --no-install-recommends libreoffice-writer libreoffice-calc libreoffice-impress libreoffice-gtk3;apt-get clean" "$(calls)"
check_has office-on-says-so "$OUT" '^Office documents \(LibreOffice\) are on\.$'
run as-user show office
check office-show "on yes 120 430" "$(field state) $(field installed) $(field download_mb) $(field disk_mb)"
check_has office-show-what-next "$(field after_on)" '^Open a document, a spreadsheet or a presentation from the file manager and it opens in LibreOffice'
run as-user list
check_has office-on-leaves-the-player-off "$OUT" '^films\|off\|light\|Films and music \(VLC\)$'
: > "$T/calls"; run off office -y --remove
check office-remove "0 off|apt-get purge -y libreoffice-writer libreoffice-calc libreoffice-impress libreoffice-gtk3;apt-get autoremove -y --purge" "$RC $(state_of office)|$(calls)"
check office-remove-takes-the-program no "$([ -x "$T/bin/libreoffice" ] && echo yes || echo no)"
# a download that broke: tried once more, as for every layer
fresh; : > "$T/fail/install-once"; run on films -y
check films-on-after-one-broken-download "0 on" "$RC $(state_of films)"
# not as an ordinary user, and nothing is changed by trying
fresh; run as-user on office -y
check office-on-not-root "6|none" "$RC|$(state_of office)"
# the two files name nothing that the switch program does not accept, and no other system
for name in films office; do
  f=$REPO/desktop/modules/$name.module
  check "$name-file-lines" "" "$(grep -v -E '^(#.*)?$' "$f" | grep -v -E '^[A-Z][A-Z0-9_]*="[^"$`\\]*"$' | head -n 2)"
  check "$name-file-ready" 'STATE="ready"' "$(grep '^STATE=' "$f")"
  check "$name-file-no-helper-no-extras" "" "$(grep -E '^(HELPER|ADDONS|ARCHITECTURES)=' "$f" | grep -v '=""$')"
  check "$name-file-names-no-other-system" 0 "$(grep -Ec '(^|[^A-Za-z0-9_])(Debian|Ubuntu|Linux|GNU|Windows|Android|macOS|iOS|Fedora)([^A-Za-z0-9_]|$)' "$f")"
done

check syntax "" "$(sh -n "$MOD" 2>&1 | head -n 2)"
if command -v shellcheck >/dev/null 2>&1; then
  check shellcheck "" "$(shellcheck "$MOD" "$HERE/module-tests.sh" 2>&1 | head -n 12)"
fi

printf '%s passed, %s failed\n' "$PASS" "$FAIL"
[ "$FAIL" -eq 0 ]
