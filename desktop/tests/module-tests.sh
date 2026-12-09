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

fresh() { # start over: an empty system with the layers Personal OS comes with
  rm -rf "${T:?}/root" "${T:?}/bin" "${T:?}/calls" "${T:?}/foreign" "${T:?}/fail"
  mkdir -p "$T/root/usr/share/personal-os/modules" "$T/root/etc/personal-os/modules" "$T/bin" "$T/fail"
  cp "$REPO"/desktop/modules/*.module "$T/root/usr/share/personal-os/modules/"
  : > "$T/calls"
  : > "$T/foreign"
  cat > "$T/bin/apt-get" <<EOF
#!/bin/sh
echo "apt-get \$*" >> "$T/calls"
case " \$* " in
  *" update "*)   [ ! -e "$T/fail/update" ] || exit 100 ;;
  *" install "*)
    [ ! -e "$T/fail/install" ] || exit 100
    # what the real packages bring: the layer's program
    case " \$* " in
      *" wine "*)       printf '#!/bin/sh\nexit 0\n' > "$T/bin/wine"; chmod +x "$T/bin/wine" ;;
      *" bigthing "*)   printf '#!/bin/sh\nexit 0\n' > "$T/bin/bigthing"; chmod +x "$T/bin/bigthing" ;;
    esac ;;
  *" purge "*)
    [ ! -e "$T/fail/purge" ] || exit 100
    rm -f "$T/bin/wine" "$T/bin/bigthing" ;;
esac
exit 0
EOF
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
  printf '#!/bin/sh\necho "pkill $*" >> "%s/calls"\nexit 0\n' "$T" > "$T/bin/pkill"
  # plenty of room on the disk unless a test says otherwise
  printf '#!/bin/sh\necho "Filesystem 1024-blocks Used Available Capacity Mounted on"\necho "/dev/sda2 30000000 2000000 $(cat "%s/freekb" 2>/dev/null || echo 28000000) 7%% /"\n' "$T" > "$T/bin/df"
  chmod +x "$T/bin"/*
  rm -f "$T/arch" "$T/freekb"
  mem 8000 6000
  echo "BOOT_IMAGE=/boot/vmlinuz root=UUID=1 ro quiet" > "$T/cmdline"
}

mem() { # TOTAL-MB FREE-MB
  printf 'MemTotal:       %s kB\nMemFree:        100 kB\nMemAvailable:   %s kB\n' "$(($1 * 1024))" "$(($2 * 1024))" > "$T/meminfo"
}

run() { # [as-user] ARGS... -> $OUT and $RC; answers come from $ANSWER
  _uid=0
  if [ "$1" = as-user ]; then _uid=1000; shift; fi
  OUT=$(printf '%s\n' "${ANSWER:-}" | PATH="$T/bin:/usr/bin:/bin" PERSONAL_OS_ROOT="$T/root" PERSONAL_OS_TEST_UID=$_uid \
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
check list "windows|off|light|Windows apps
android|off|heavy|Android apps
mac|planned|light|Mac apps
windows-pc|planned|heavy|Windows itself, in a virtual PC
iphone|impossible|light|iPhone apps" "$OUT"
run as-user show windows
check show-exit 0 "$RC"
check show-fields "windows|Windows apps|off|no|light|wine wine64 wine32:i386 fonts-wine libgl1-mesa-dri:i386 mesa-vulkan-drivers mesa-vulkan-drivers:i386 libgl1:i386 libvulkan1 libvulkan1:i386|i386|ok|no" \
  "$(field name)|$(field title)|$(field state)|$(field installed)|$(field weight)|$(field packages)|$(field architectures)|$(field verdict)|$(field live)"
check show-memory "8000 6000" "$(field ram_total_mb) $(field ram_free_mb)"
run as-user show iphone
check show-impossible "impossible" "$(field state)"
check_has show-impossible-says-why "$(field note)" 'No PC can run them'
run as-user show nothing-like-this; check show-unknown 1 "$RC"
run as-user show ../../etc/passwd; check show-path-is-not-a-name 1 "$RC"
run as-user; check no-command 2 "$RC"
run as-user frobnicate windows; check unknown-command 2 "$RC"
run as-user on; check on-needs-a-name 2 "$RC"
run as-user on windows android; check one-at-a-time 2 "$RC"
run as-user on windows --sideways; check unknown-option 2 "$RC"
run as-user --help; check help-option 0 "$RC"
run as-user help; check_has help-text "$OUT" '^Usage: personal-os-module list'
check nothing-called-so-far "" "$(calls)"

# ---- 2. turning the Windows layer on ---------------------------------------------

fresh
run as-user on windows -y
check on-not-root 6 "$RC"
check on-not-root-changes-nothing "|none" "$(calls)|$(state_of windows)"
run on windows -y
check on-exit 0 "$RC"
check on-calls "dpkg --add-architecture i386;apt-get update;apt-get install -y --no-install-recommends wine wine64 wine32:i386 fonts-wine libgl1-mesa-dri:i386 mesa-vulkan-drivers mesa-vulkan-drivers:i386 libgl1:i386 libvulkan1 libvulkan1:i386;apt-get clean" "$(calls)"
check on-state on "$(state_of windows)"
check_has on-says-plan "$OUT" "Install from Debian.s archive: wine wine64 wine32:i386 fonts-wine"
check_has on-says-sizes "$OUT" 'about 405 MB to download, about 2150 MB on the disk'
check_has on-says-own-folder "$OUT" 'Each person who uses them needs about 1400 MB more'
check_has on-says-undo "$OUT" 'sudo personal-os-module off windows --remove'
check on-steps "Allowing i386 programs|Reading the package lists|Downloading and installing (this takes a few minutes)|done" \
  "$(printf '%s\n' "$OUT" | sed -n 's/^STEP: //p' | tr '\n' '|' | sed 's/|$//')"
check_lacks on-light-no-memory-talk "$OUT" 'memory'
run as-user list
check_has on-then-listed "$OUT" '^windows\|on\|light\|Windows apps$'
run as-user show windows
check on-then-shown "on yes" "$(field state) $(field installed)"

# 32-bit programs were allowed before: that is left alone, now and when removing
fresh; echo i386 > "$T/foreign"
run on windows -y
check on-arch-already-there "apt-get update;apt-get install -y --no-install-recommends wine wine64 wine32:i386 fonts-wine libgl1-mesa-dri:i386 mesa-vulkan-drivers mesa-vulkan-drivers:i386 libgl1:i386 libvulkan1 libvulkan1:i386;apt-get clean" "$(calls)"
: > "$T/calls"; run off windows -y --remove
check_lacks off-keeps-an-arch-it-did-not-add "$(calls)" 'remove-architecture'

# asking first
fresh; ANSWER=n run on windows; ANSWER=
check on-answer-no 7 "$RC"
check on-answer-no-changes-nothing "|none" "$(calls)|$(state_of windows)"
fresh; ANSWER=y run on windows; ANSWER=
check on-answer-yes "0 on" "$RC $(state_of windows)"
fresh; run on windows </dev/null
check on-no-answer-is-no 7 "$RC"

# things that go wrong
fresh; : > "$T/fail/update"; run on windows -y
check on-update-fails 5 "$RC"
check on-update-fails-undoes-arch "dpkg --add-architecture i386;apt-get update;dpkg --remove-architecture i386;apt-get update" "$(calls)"
check on-update-fails-state "none|" "$(state_of windows)|$(cat "$T/foreign")"
check_has on-update-fails-says "$OUT" 'could not read Debian.s package lists'
fresh; : > "$T/fail/install"; run on windows -y
check on-install-fails 5 "$RC"
check on-install-fails-state none "$(state_of windows)"
check_has on-install-fails-undoes-arch "$(calls)" 'dpkg --remove-architecture i386'
fresh; echo 1500000 > "$T/freekb"; run on windows -y
check on-disk-full 5 "$RC"
check_has on-disk-full-says "$OUT" 'not enough free space: about 3550 MB is needed on the system drive and 1464 MB is free'
check on-disk-full-changes-nothing "" "$(calls)"
# room for the programs, but not for one person's Windows drive as well: still no
fresh; echo 3200000 > "$T/freekb"; run on windows -y
check on-disk-no-room-for-the-drive 5 "$RC"
fresh; echo 5000000 > "$T/freekb"; run on windows -y
check on-disk-room-for-both 0 "$RC"
run as-user show windows
check show-own-folder 1400 "$(field per_user_mb)"
fresh; echo arm64 > "$T/arch"; run on windows -y
check on-other-machine 3 "$RC"
# a system without apt: the everyday tools are there, apt-get is not
fresh; rm -f "$T/bin/apt-get"; mkdir -p "$T/tools"
for c in sed head grep awk sort cut cat tr mkdir mv rm id; do ln -sf "$(command -v "$c")" "$T/tools/$c"; done
OUT=$(PATH="$T/bin:$T/tools" PERSONAL_OS_ROOT="$T/root" PERSONAL_OS_TEST_UID=0 PERSONAL_OS_MEMINFO="$T/meminfo" PERSONAL_OS_CMDLINE="$T/cmdline" /bin/sh "$MOD" on windows -y 2>&1); RC=$?
check on-not-debian 3 "$RC"
check_has on-not-debian-says "$OUT" 'apt-get is not available'
# packages installed but the program is not there: not called "on"
fresh; sed -i 's/^PROBE="wine"$/PROBE="wine-that-is-not-there"/' "$T/root/usr/share/personal-os/modules/windows.module"; run on windows -y
check on-program-missing "5 none" "$RC $(state_of windows)"
# the live session: said plainly
fresh; echo "boot=live components quiet" > "$T/cmdline"; run on windows -y
check_has on-live-says "$OUT" 'This is the live session: what is installed now is kept in memory'
run as-user show windows; check show-live yes "$(field live)"

# layers that are not ready, or never will be
fresh
run on mac -y; check on-planned 4 "$RC"
check_has on-planned-says "$OUT" 'Mac apps are not ready in this version of Personal OS\. Darling'
run on iphone -y; check on-impossible 4 "$RC"
check_has on-impossible-says "$OUT" 'iPhone apps cannot be turned on\. They need Apple'
check on-not-ready-changes-nothing "" "$(calls)"
run on no-such-layer -y; check on-unknown 2 "$RC"

# ---- 3. turning it off, and on again ----------------------------------------------

fresh; run on windows -y; : > "$T/calls"
run as-user off windows -y; check off-not-root 6 "$RC"
run off windows -y
check off-exit 0 "$RC"
check off-calls "pkill -x wineserver;pkill -x wineserver64" "$(calls)"
check off-state off "$(state_of windows)"
check_has off-says-files-stay "$OUT" 'Their programs stay on'
run as-user show windows
check off-then-shown "off yes" "$(field state) $(field installed)"
# on again: only the switch, nothing is downloaded
: > "$T/calls"; run on windows -y
check on-again "0 on|" "$RC $(state_of windows)|$(calls)"
check_has on-again-says "$OUT" 'Windows apps are on again'
# off and away
: > "$T/calls"; run off windows -y --remove
check remove-exit 0 "$RC"
check remove-calls "pkill -x wineserver;pkill -x wineserver64;apt-get purge -y wine wine64 wine32:i386 fonts-wine libgl1-mesa-dri:i386 mesa-vulkan-drivers mesa-vulkan-drivers:i386 libgl1:i386 libvulkan1 libvulkan1:i386;apt-get autoremove -y --purge;dpkg --remove-architecture i386" "$(calls)"
check remove-state "off|" "$(state_of windows)|$(cat "$T/foreign")"
check_has remove-says-own-files-stay "$OUT" 'Your own files stay where they are'
run as-user show windows
check remove-then-shown "off no" "$(field state) $(field installed)"
# other 32-bit programs are still there: that kind stays allowed, and that is said
fresh; run on windows -y; : > "$T/fail/remove-arch"; run off windows -y --remove
check remove-arch-in-use 0 "$RC"
check_has remove-arch-in-use-says "$OUT" 'other i386 programs are still installed'
fresh; run on windows -y; : > "$T/fail/purge"; run off windows -y --remove
check remove-purge-fails "5 off" "$RC $(state_of windows)"
fresh; run on windows -y; : > "$T/calls"; ANSWER=n run off windows; ANSWER=
check off-answer-no "7 on|" "$RC $(state_of windows)|$(calls)"
# a program installed by hand, without this switch, counts as on; off still switches it off
fresh; printf '#!/bin/sh\nexit 0\n' > "$T/bin/wine"; chmod +x "$T/bin/wine"
run as-user show windows; check by-hand-counts-as-on on "$(field state)"
run off windows -y; run as-user show windows; check by-hand-can-be-switched-off off "$(field state)"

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
fresh; mem 1900 300; run on windows -y
check light-on-small-computer "0 on" "$RC $(state_of windows)"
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
sed 's/^TITLE=.*/TITLE="Windows programs, my way"/' "$T/root/usr/share/personal-os/modules/windows.module" > "$T/root/etc/personal-os/modules/windows.module"
run as-user show windows
check yours-replaces-ours "Windows programs, my way" "$(field title)"
check_has yours-is-the-file "$(field file)" '/etc/personal-os/modules/windows\.module$'
# odd numbers fall back to nothing rather than to a shell error
fresh; heavy
sed -i 's/^RAM_NEED_MB=.*/RAM_NEED_MB="lots"/; s/^RAM_FLOOR_MB=.*/RAM_FLOOR_MB="-5"/' "$T/root/etc/personal-os/modules/big.module"
run as-user show big
check odd-numbers "0 0 0" "$RC $(field ram_need_mb) $(field ram_floor_mb)"

# ---- 6. the layers Personal OS comes with ---------------------------------------------

for f in "$REPO"/desktop/modules/*.module; do
  n=${f##*/}
  check "module-lines-$n" "" "$(grep -v '^#' "$f" | grep -v '^$' | grep -Ev '^[A-Z_]+="[^"$`\\]*"$' | head -n 2)"
  check "module-has-title-$n" 1 "$(grep -c '^TITLE="..*"$' "$f")"
  check "module-state-$n" 1 "$(grep -c -E '^STATE="(ready|planned|impossible)"$' "$f")"
done
# what is not ready says why, and installs nothing
for n in mac windows-pc iphone; do
  f=$REPO/desktop/modules/$n.module
  check "module-not-ready-says-why-$n" 1 "$(grep -c '^NOTE="..*"$' "$f")"
  check "module-not-ready-no-packages-$n" 1 "$(grep -c '^PACKAGES=""$' "$f")"
done

# ---- 7. a layer that a helper program sets up (Android apps) -----------------------

helper() { # a made-up helper where the real one would be: it says what it was asked
  mkdir -p "$T/root/usr/local/bin"
  cat > "$T/root/usr/local/bin/personal-os-add-android" <<EOF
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
  chmod +x "$T/root/usr/local/bin/personal-os-add-android"
}

fresh; helper
run as-user show android
check helper-shown "personal-os-add-android|off|no|heavy" "$(field helper)|$(field state)|$(field installed)|$(field weight)"
check_has helper-shown-origin "$(field comes_from)" 'come from the Waydroid project.s servers, not from Debian'
run on android -y
check helper-on-exit 0 "$RC"
check helper-on-calls "helper --plan;helper --yes" "$(calls)"
check helper-on-state on "$(state_of android)"
check_has helper-on-shows-the-helpers-plan "$OUT" '^the helper would do this and that$'
check_has helper-on-says "$OUT" '^Android apps are on\.$'
check helper-on-steps "Installing Waydroid|done" "$(printf '%s\n' "$OUT" | sed -n 's/^STEP: //p' | tr '\n' '|' | sed 's/|$//')"
check_lacks helper-on-enough-memory-no-warning "$OUT" 'memory'
# switched off: the helper stops things; on again: it starts them, nothing is asked twice
: > "$T/calls"; run off android -y
check helper-off "0 off|helper --stop" "$RC $(state_of android)|$(calls)"
: > "$T/calls"; run on android -y
check helper-on-again "0 on|helper --yes" "$RC $(state_of android)|$(calls)"
check_has helper-on-again-says "$OUT" 'Android apps are on again'
# off and away
: > "$T/calls"; run off android -y --remove
check helper-remove "0 off|helper --stop;helper --remove --yes" "$RC $(state_of android)|$(calls)"
run as-user show android; check helper-remove-then-shown "off no" "$(field state) $(field installed)"
# a 4 GB computer: the warning the layer file asks for, then the question
fresh; helper; mem 3800 3000
ANSWER=n run on android; ANSWER=
check helper-tight-answer-no "7 none|helper --plan" "$RC $(state_of android)|$(calls)"
check_has helper-tight-warns "$OUT" 'Android apps take about 2\.0 GB of memory while they run\. This computer has 3\.7 GB in all'
check_has helper-tight-warns-hang "$OUT" 'the PC can become slow, or hang'
fresh; helper; mem 3800 1200; run as-user show android
check helper-tight-and-busy "tight+busy" "$(field verdict)"
# too little memory for it at all: it stays off, and the helper is not even asked
fresh; helper; mem 2800 2000; run on android -y
check helper-refused "5 none|" "$RC $(state_of android)|$(calls)"
check_has helper-refused-says "$OUT" 'need at least 2\.9 GB of memory in the computer\. This one has 2\.7 GB, so they stay off'
# no room on the disk: said before anything is set up
fresh; helper; echo 2000000 > "$T/freekb"; run on android -y
check helper-disk-full "5 none|helper --plan" "$RC $(state_of android)|$(calls)"
# the helper is not there, or breaks
fresh; run on android -y
check helper-missing "3 none|" "$RC $(state_of android)|$(calls)"
check_has helper-missing-says "$OUT" 'personal-os-add-android\) is not on this computer'
fresh; helper; : > "$T/fail/helper"; run on android -y
check helper-fails "5 none" "$RC $(state_of android)"
check_has helper-fails-says "$OUT" 'Android apps were not turned on'
check_has helper-fails-shows-its-words "$OUT" 'it broke \(made up\)'
# a layer file cannot name any program it likes as its helper
for bad in 'rm' '/bin/sh' '../../../bin/sh' 'personal-os-add-' 'personal-os-add-x y' 'personal-os-add-../../x' 'personal-os-add-X'; do
  fresh; helper
  sed "s|^HELPER=.*|HELPER=\"$bad\"|" "$REPO/desktop/modules/android.module" > "$T/root/etc/personal-os/modules/android.module"
  run on android -y
  check "helper-name-refused-$bad" "2 none|" "$RC $(state_of android)|$(calls)"
done
check_has helper-name-refused-says "$OUT" 'names things this program does not accept: helper:'
# the layer file that comes with Personal OS
f=$REPO/desktop/modules/android.module
check android-file-helper 1 "$(grep -c '^HELPER="personal-os-add-android"$' "$f")"
check android-file-heavy 1 "$(grep -c '^WEIGHT="heavy"$' "$f")"
check android-file-no-debian-packages 1 "$(grep -c '^PACKAGES=""$' "$f")"
check android-file-says-origin 1 "$(grep -c '^COMES_FROM="..*not from Debian' "$f")"

check syntax "" "$(sh -n "$MOD" 2>&1 | head -n 2)"
if command -v shellcheck >/dev/null 2>&1; then
  check shellcheck "" "$(shellcheck "$MOD" "$HERE/module-tests.sh" 2>&1 | head -n 12)"
fi

printf '%s passed, %s failed\n' "$PASS" "$FAIL"
[ "$FAIL" -eq 0 ]
