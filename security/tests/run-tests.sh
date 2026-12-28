#!/bin/sh
# Tests for the security tools and the image scripts:
#   - the audit (personal-os-audit) on the staged overlay, on a made-up image and
#     on a made-up running system, each with deliberate breakage that it must catch
#   - personal-os-firstboot-harden, on a made-up installed system
#   - verify-iso.sh, on a small made-up ISO
#   - run-vm.sh (command line only) and check-packages.sh
#   - build.sh --stage-only, and the real build path with stand-ins for live-build
#
# Needs: POSIX sh, GNU sed, xorriso, mksquashfs. Optional: gpg, pgrep.
# Nothing here needs root, a network or a Debian machine.
# shellcheck disable=SC2016  # single-quoted text below is program code on purpose

set -u

HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)
AUDIT=$REPO/security/personal-os-audit
FIRST=$REPO/security/personal-os-firstboot-harden
BUILD=$REPO/image/build.sh
VERIFY=$REPO/image/verify-iso.sh
RUNVM=$REPO/image/run-vm.sh
CHECKPKG=$REPO/image/check-packages.sh
LISTS=$REPO/image/config/package-lists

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

# check_has NAME TEXT REGEX -> TEXT must match the extended regular expression
check_has() {
  if printf '%s\n' "$2" | grep -Eq -- "$3"; then
    PASS=$((PASS + 1))
  else
    FAIL=$((FAIL + 1))
    printf 'FAIL %s\n  wanted a line matching: %s\n  got:\n%s\n' "$1" "$3" "$(printf '%s\n' "$2" | head -n 12 | sed 's/^/    /')"
  fi
}

check_lacks() {
  if printf '%s\n' "$2" | grep -Eq -- "$3"; then
    FAIL=$((FAIL + 1))
    printf 'FAIL %s\n  did not want a line matching: %s\n  got:\n%s\n' "$1" "$3" "$(printf '%s\n' "$2" | grep -E -- "$3" | head -n 5 | sed 's/^/    /')"
  else
    PASS=$((PASS + 1))
  fi
}

# run_audit ARGS... -> $OUT (everything printed) and $RC (exit status)
run_audit() {
  OUT=$(sh "$AUDIT" "$@" 2>&1)
  RC=$?
}

# ---- 1. the staged overlay ---------------------------------------------------

WORK=$T/work sh "$BUILD" --stage-only >"$T/stage.log" 2>&1
check stage-exit 0 "$?"
OV=$T/work/pkgroot
[ -d "$OV" ] || { echo "cannot continue: the overlay was not staged"; cat "$T/stage.log"; exit 1; }

# $OV is what the package holds. What only the live session has (the installer and its menu entry, see
# image/live-only.list) is put in the image beside it; $ALL is the two together, as the image's files are
# when the build is done: the installer's files at their places, and the desktop menu with its entry.
LIVEDIR=$T/work/config/includes.chroot_after_packages
ALL=$T/all-files
rm -rf "$ALL"; mkdir -p "$ALL"
cp -R "$OV/." "$ALL/"
cp -R "$LIVEDIR/." "$ALL/"
chmod -R u+rwX "$ALL"
cp "$LIVEDIR/usr/share/personal-os-build/menu.xml.live" "$ALL/etc/skel/.config/labwc/menu.xml"
rm -rf "$ALL/usr/share/personal-os-build"

# What the desktop shows (the rail, the launcher, the notices, the programs' style) is made at every start
# by the look tool from its templates, into the account's own folder; the new-account folder holds none of
# it. So the checks below that look at those files look at what the staged tool makes for a new account.
# Nothing real is signalled or started: stand-ins take the place of the programs it would tell.
RH=$T/new-account
STUBS=$T/stubs
mkdir -p "$RH" "$STUBS"
for c in pkill makoctl labwc swaybg swayidle; do
  printf '#!/bin/sh\nexit 0\n' > "$STUBS/$c"
  chmod +x "$STUBS/$c"
done
cp -R "$OV/etc/skel/." "$RH/"
look_for_new_account() {
  env -u XDG_CONFIG_HOME -u XDG_CACHE_HOME -u WAYLAND_DISPLAY \
    HOME="$RH" PATH="$STUBS:/usr/bin:/bin" LANG=C.UTF-8 PERSONAL_OS_LOOK_ALLOW_ROOT=1 \
    PERSONAL_OS_SHARE="$OV/usr/share/personal-os" PERSONAL_OS_CMDLINE=/dev/null \
    python3 "$OV/usr/local/bin/personal-os-look" "$@"
}
look_for_new_account apply >"$T/new-account.log" 2>&1
check look-makes-a-new-accounts-files-exit 0 "$?"
missing=
for f in waybar/config waybar/style.css fuzzel/fuzzel.ini mako/config foot/foot.ini swaylock/config gtk-3.0/gtk.css gtk-3.0/settings.ini gtk-4.0/settings.ini; do
  [ -s "$RH/.config/$f" ] || missing="$missing $f"
done
check look-makes-a-new-accounts-files "" "$missing"
# The files that come with the system are what the tool makes for the original look (the hook that builds
# the image checks the same on the real thing).
check look-shipped-files-are-the-original-look "" "$(env -u XDG_CONFIG_HOME PERSONAL_OS_SHARE="$OV/usr/share/personal-os" \
  PERSONAL_OS_DEFAULT_WALLPAPER=/usr/share/personal-os/wallpaper.jpg PERSONAL_OS_LOOK_ALLOW_ROOT=1 \
  python3 "$OV/usr/local/bin/personal-os-look" render --check "$OV" 2>&1)"
RAIL=$RH/.config/waybar/config
RAILCSS=$RH/.config/waybar/style.css
# The tool read its pictures from the staged folder: the folder's name is cut from the paths, to read
# them as they are on the computer (/usr/share/personal-os/shell/...).
sed -i "s|$OV||g" "$RAIL" "$RAILCSS" "$RH/.config/fuzzel/fuzzel.ini" "$RH/.config/gtk-3.0/gtk.css"

run_audit --profile overlay --root "$OV"
check overlay-exit 0 "$RC"
check_has overlay-summary "$OUT" '^summary: [0-9]+ passed, 0 failed, 0 warnings'
check_lacks overlay-no-fail "$OUT" '^FAIL'
passed=$(printf '%s\n' "$OUT" | sed -n 's/^summary: \([0-9][0-9]*\) passed.*/\1/p')
check overlay-many-checks yes "$([ "${passed:-0}" -ge 60 ] && echo yes || echo "no ($passed)")"

# the same tree through a relative path and with a trailing slash
(cd "$OV/.." && run_audit --profile overlay --root pkgroot/)
check overlay-trailing-slash 0 "$RC"

# No other system's name in anything that goes onto the computer
NAMES=$REPO/security/check-names.sh
out=$(sh "$NAMES" --root "$OV" 2>&1); rc=$?
check names-staged-tree-exit 0 "$rc"
check_has names-staged-tree-says-ok "$out" 'no other system.s name in [0-9]+ files'
check names-checks-many-files yes "$([ "$(printf '%s\n' "$out" | sed -n 's/.* in \([0-9][0-9]*\) files.*/\1/p')" -ge 60 ] && echo yes || echo no)"
mkdir -p "$T/names/etc" "$T/names/usr/bin" "$T/names/etc/grub.d"
printf 'a harmless line\n# a comment about Windows programs\n' > "$T/names/etc/comment-hit"
out=$(sh "$NAMES" --root "$T/names" 2>&1); rc=$?
check names-comment-hit-exit 1 "$rc"
check_has names-comment-hit-names-file-and-line "$out" '^etc/comment-hit:2:# a comment about Windows programs$'
check_has names-hit-summary "$out" 'written in 1 file\(s\)'
rm -f "$T/names/etc/comment-hit"
for word in Debian Ubuntu Linux GNU Windows Android macOS iOS iPhone Fedora FreeBSD ChromeOS "Mac OS" "OS X" "Red Hat" LineageOS; do
  printf 'Name=Opens %s files\n' "$word" > "$T/names/usr/bin/x"
  sh "$NAMES" --root "$T/names" >/dev/null 2>&1; rc=$?
  check "names-finds-$(printf '%s' "$word" | tr ' ' '-')" 1 "$rc"
done
for ok in 'binder_linux module' 'debian_version' 'EFI/debian' 'windowsill' 'Linuxlike' 'Androids' 'the linux-image package' 'GNUlike' 'drive_c/windows/mono'; do
  printf '%s\n' "$ok" > "$T/names/usr/bin/x"
  sh "$NAMES" --root "$T/names" >/dev/null 2>&1; rc=$?
  check "names-ignores-$(printf '%s' "$ok" | tr ' /' '__')" 0 "$rc"
done
printf '"origin=Debian,codename=${distro_codename}-security,label=Debian-Security";\n' > "$T/names/usr/bin/x"
sh "$NAMES" --root "$T/names" >/dev/null 2>&1; check names-allows-security-origin 0 "$?"
printf 'GRUB_DISTRIBUTOR="Debian"\n' > "$T/names/usr/bin/x"
sh "$NAMES" --root "$T/names" >/dev/null 2>&1; check names-allows-grub-distributor 0 "$?"
printf 'x "$f/Contents/MacOS/$name"\n# AndroidManifest.xml\n' > "$T/names/usr/bin/x"
sh "$NAMES" --root "$T/names" >/dev/null 2>&1; check names-allows-app-and-manifest 0 "$?"
printf 'GNU/Linux\n' > "$T/names/etc/grub.d/10_linux"; : > "$T/names/usr/bin/x"
sh "$NAMES" --root "$T/names" >/dev/null 2>&1; check names-exempts-the-boot-menu-wrapper 0 "$?"
printf 'GNU/Linux\n' > "$T/names/etc/grub.d/20_other"
sh "$NAMES" --root "$T/names" >/dev/null 2>&1; check names-exempts-only-that-wrapper 1 "$?"
rm -f "$T/names/etc/grub.d/20_other"
printf '[Desktop Entry]\nName=Files\nKeywords=files;windows;folders;\n' > "$T/names/usr/bin/entry.desktop"; : > "$T/names/usr/bin/x"
out=$(sh "$NAMES" --root "$T/names" 2>&1); rc=$?
check names-finds-small-letter-search-word-exit 1 "$rc"
check_has names-finds-small-letter-search-word-text "$out" 'entry\.desktop:3:Keywords=files;windows;folders;'
printf '[Desktop Entry]\nName=Files\nKeywords=files;folders;exe;apk;\n' > "$T/names/usr/bin/entry.desktop"
sh "$NAMES" --root "$T/names" >/dev/null 2>&1; check names-search-words-without-names-pass 0 "$?"
rm -f "$T/names/usr/bin/entry.desktop"
printf 'Debian\n' > "$T/names/usr/bin/x"; printf '\000\001Debian\000' > "$T/names/usr/bin/blob"
out=$(sh "$NAMES" --root "$T/names" 2>&1)
check_lacks names-skips-binary-files "$out" 'blob'
out=$(sh "$NAMES" --root "$T/nothing" 2>&1); rc=$?
check names-missing-root-exit 2 "$rc"
out=$(sh "$NAMES" --frob 2>&1); rc=$?
check names-bad-option-exit 2 "$rc"
out=$(sh "$NAMES" 2>&1); rc=$?
check names-needs-root-exit 2 "$rc"

# The web browser is told to say that it is a PC that runs .exe programs, so that download pages offer those first.
# That needs the word of the other system in exactly two kinds of place, and the check for names lets only those
# through: the one line of the start file (the words of the User-Agent line) and the word in quotes in the add-on's
# files. Anything else in the same files, and the same words anywhere else, is still found.
BR=$T/names-browser
UA_LINE='set -- "--user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36" "$@"'
rm -rf "$BR"; mkdir -p "$BR/etc/chromium.d" "$BR/usr/share/chromium/extensions/personal-os-platform" "$BR/usr/bin"
printf '# a start file\n%s\n' "$UA_LINE" > "$BR/etc/chromium.d/personal-os-windows"
sh "$NAMES" --root "$BR" >/dev/null 2>&1; check names-allows-the-user-agent-line-in-the-start-file 0 "$?"
printf '# a start file about Windows\n%s\n' "$UA_LINE" > "$BR/etc/chromium.d/personal-os-windows"
sh "$NAMES" --root "$BR" >/dev/null 2>&1; check names-the-start-file-allows-only-the-line 1 "$?"
printf '# a start file\n%s\nexport X="Windows"\n' "$UA_LINE" > "$BR/etc/chromium.d/personal-os-windows"
sh "$NAMES" --root "$BR" >/dev/null 2>&1; check names-the-start-file-does-not-allow-the-quoted-word 1 "$?"
rm -f "$BR/etc/chromium.d/personal-os-windows"
printf '%s\n' "$UA_LINE" > "$BR/usr/bin/x"
sh "$NAMES" --root "$BR" >/dev/null 2>&1; check names-the-user-agent-line-is-allowed-nowhere-else 1 "$?"
printf '%s\n' "$UA_LINE" > "$BR/etc/chromium.d/other-file"
sh "$NAMES" --root "$BR" >/dev/null 2>&1; check names-the-user-agent-line-is-allowed-in-no-other-start-file 1 "$?"
rm -f "$BR/usr/bin/x" "$BR/etc/chromium.d/other-file"
AD=$BR/usr/share/chromium/extensions/personal-os-platform
printf 'var NAME = "Windows";\nvar json = "[\\"Windows\\"]";\n' > "$AD/platform.js"
sh "$NAMES" --root "$BR" >/dev/null 2>&1; check names-allows-the-quoted-word-in-the-add-on 0 "$?"
printf 'var NAME = "Windows";\n// a comment about Windows\n' > "$AD/platform.js"
sh "$NAMES" --root "$BR" >/dev/null 2>&1; check names-the-add-on-allows-only-the-quoted-word 1 "$?"
printf '{ "value": "\\"Windows\\"" }\n' > "$AD/rules.json"; printf 'var NAME = "Windows";\n' > "$AD/platform.js"
sh "$NAMES" --root "$BR" >/dev/null 2>&1; check names-allows-the-quoted-word-in-the-add-on-rules 0 "$?"
printf '{ "description": "for a Windows PC" }\n' > "$AD/manifest.json"
sh "$NAMES" --root "$BR" >/dev/null 2>&1; check names-the-add-on-manifest-allows-no-bare-word 1 "$?"
printf 'var RULE = { value: "\\"Windows\\"" };\n' > "$AD/background.js"; rm -f "$AD/manifest.json"
sh "$NAMES" --root "$BR" >/dev/null 2>&1; check names-allows-the-quoted-word-in-the-add-on-background-script 0 "$?"
printf 'var RULE = { value: "\\"Windows\\"" };\n// the rule for a Windows site\n' > "$AD/background.js"
sh "$NAMES" --root "$BR" >/dev/null 2>&1; check names-the-add-on-background-script-allows-only-the-quoted-word 1 "$?"
rm -f "$AD/manifest.json" "$AD/rules.json" "$AD/platform.js" "$AD/background.js"
printf 'var NAME = "Windows";\n' > "$BR/usr/bin/x"
sh "$NAMES" --root "$BR" >/dev/null 2>&1; check names-the-quoted-word-is-allowed-nowhere-else 1 "$?"
mkdir -p "$BR/usr/share/chromium/extensions/other"
rm -f "$BR/usr/bin/x"; printf 'var NAME = "Windows";\n' > "$BR/usr/share/chromium/extensions/other/a.js"
sh "$NAMES" --root "$BR" >/dev/null 2>&1; check names-the-quoted-word-is-allowed-in-no-other-add-on 1 "$?"
rm -rf "$BR"

# What is shipped for the web browser (the files themselves; the browser's behaviour was seen in the cloud, see desktop/tests/chromium-check.sh)
CHD=$OV/etc/chromium.d
CHX=$OV/usr/share/chromium/extensions/personal-os-platform
check chromium-start-file-shipped yes "$([ -f "$CHD/personal-os-windows" ] && echo yes || echo no)"
check chromium-start-file-syntax "" "$(sh -n "$CHD/personal-os-windows" 2>&1)"
check chromium-start-file-puts-the-line-first-in-the-words 1 "$(grep -c '^  set -- "--user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) .*" "\$@"$' "$CHD/personal-os-windows")"
check chromium-start-file-leaves-nothing-behind 1 "$(grep -c '^unset _pos_version$' "$CHD/personal-os-windows")"
check chromium-start-file-makes-no-network-call 0 "$(grep -cE 'curl|wget|nc |/dev/tcp' "$CHD/personal-os-windows")"
check chromium-start-file-does-not-run-as-a-program yes "$([ ! -x "$CHD/personal-os-windows" ] && echo yes || echo no)"
check chromium-wayland-file-still-there yes "$([ -f "$CHD/personal-os-wayland" ] && echo yes || echo no)"
PREF=$OV/etc/chromium/master_preferences
check chromium-preferences-shipped yes "$([ -f "$PREF" ] && echo yes || echo no)"
check chromium-preferences-are-json "" "$(python3 -c 'import json, sys; json.load(open(sys.argv[1]))' "$PREF" 2>&1 | tail -n 1)"
check chromium-preferences-import-no-bookmarks False "$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["distribution"].get("import_bookmarks"))' "$PREF" 2>&1)"
check chromium-preferences-name-no-bookmark-file 0 "$(grep -c 'import_bookmarks_from_file' "$PREF")"
check chromium-preferences-name-no-home-page 0 "$(grep -cE '"homepage"[[:space:]]*:' "$PREF")"
check chromium-preferences-opens-the-new-tab-page True "$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["homepage_is_newtabpage"])' "$PREF" 2>&1)"
check chromium-preferences-name-no-web-address 0 "$(grep -cE 'https?://' "$PREF")"
check chromium-add-on-manifest-is-json "" "$(python3 -c 'import json, sys; json.load(open(sys.argv[1]))' "$CHX/manifest.json" 2>&1 | tail -n 1)"
check chromium-add-on-manifest-version 3 "$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["manifest_version"])' "$CHX/manifest.json" 2>&1)"
check chromium-add-on-asks-for-one-permission "['declarativeNetRequest']" "$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["permissions"])' "$CHX/manifest.json" 2>&1)"
check chromium-add-on-reaches-every-page "['<all_urls>']" "$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["host_permissions"])' "$CHX/manifest.json" 2>&1)"
check chromium-add-on-background-is-one-service-worker "{'service_worker': 'background.js'}" "$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["background"])' "$CHX/manifest.json" 2>&1)"
check chromium-add-on-needs-no-storage-or-tabs-or-cookies 0 "$(grep -cE '"(storage|tabs|cookies|history|webRequest|downloads|nativeMessaging|scripting)"' "$CHX/manifest.json")"
check chromium-add-on-script-runs-in-the-page-before-the-page "main document_start" "$(python3 -c 'import json, sys; c = json.load(open(sys.argv[1]))["content_scripts"][0]; print(c["world"].lower(), c["run_at"])' "$CHX/manifest.json" 2>&1)"
# The rule must not be written in a file of the add-on (a "static rule"): the browser then writes an index of it into
# the add-on's own folder, which belongs to the administrator and cannot be written by the person using the browser,
# and the add-on does not load at all (the fault of 0.2.2; desktop/tests/chromium-addon-check.sh shows it in the cloud).
check chromium-add-on-keeps-no-rule-file no "$([ -e "$CHX/rules.json" ] && echo yes || echo no)"
check chromium-add-on-names-no-rule-resources 0 "$(grep -c 'declarative_net_request\|rule_resources' "$CHX/manifest.json")"
check chromium-add-on-rule-is-a-session-rule 1 "$(grep -c 'updateSessionRules' "$CHX/background.js")"
check chromium-add-on-rule-is-not-kept-in-the-profile 0 "$(grep -c 'updateDynamicRules\|updateEnabledRulesets' "$CHX/background.js")"
check chromium-add-on-scripts-send-nothing 0 "$(grep -cE 'fetch|XMLHttpRequest|WebSocket|sendBeacon|eval\(|new Function|importScripts|document\.write|localStorage|cookie' "$CHX/platform.js" "$CHX/background.js" | awk -F: '{ n += $NF } END { print n + 0 }')"
check chromium-add-on-scripts-compile-as-plain-code "" "$(command -v node >/dev/null 2>&1 && { node --check "$CHX/platform.js" 2>&1 | head -n 2; node --check "$CHX/background.js" 2>&1 | head -n 2; } || true)"
check chromium-add-on-only-these-files "background.js manifest.json platform.js" "$(find "$CHX" -type f -printf '%f\n' | sort | tr '\n' ' ' | sed 's/ $//')"
# What the background script does when the browser runs it: one rule, one header, set again at each start.
if command -v node >/dev/null 2>&1; then
  check chromium-add-on-background-does-what-it-says "calls=1 remove=[1] add=1 header=sec-ch-ua-platform op=set after-start=2 after-install=3" "$(node -e '
    const fs = require("fs");
    let calls = [], onStart = null, onInstall = null;
    global.chrome = {
      declarativeNetRequest: { updateSessionRules: (o, cb) => { calls.push(o); if (cb) cb(); } },
      runtime: { lastError: undefined, onStartup: { addListener: f => { onStart = f; } }, onInstalled: { addListener: f => { onInstall = f; } } },
    };
    eval(fs.readFileSync(process.argv[1], "utf8"));
    const first = calls[0], h = first.addRules[0].action.requestHeaders[0];
    const out = ["calls=" + calls.length, "remove=" + JSON.stringify(first.removeRuleIds), "add=" + first.addRules.length, "header=" + h.header, "op=" + h.operation];
    onStart(); out.push("after-start=" + calls.length);
    onInstall(); out.push("after-install=" + calls.length);
    console.log(out.join(" "));
  ' "$CHX/background.js" 2>&1 | tail -n 1)"
fi

# ---- 2. breaking the overlay -------------------------------------------------
# mutated NAME ID REGEX FUNCTION [PROFILE]: copy the tree, break it with
# FUNCTION (which sees the copy as $M), and expect exit status 1 and a FAIL
# line for ID that matches REGEX.

M=
mutated() {
  _name=$1; _id=$2; _re=$3; _fn=$4; _prof=${5:-overlay}
  _base=$OV
  [ "$_prof" = overlay ] || _base=$T/image
  rm -rf "$T/m"
  cp -R "$_base" "$T/m"
  chmod -R u+rwX "$T/m"
  M=$T/m
  "$_fn"
  run_audit --profile "$_prof" --root "$T/m"
  _line=$(printf '%s\n' "$OUT" | grep -E "^FAIL +$_id " | grep -E -- "$_re" | head -n 1)
  if [ "$RC" -eq 1 ] && [ -n "$_line" ]; then
    PASS=$((PASS + 1))
  else
    FAIL=$((FAIL + 1))
    printf 'FAIL %s\n  wanted exit 1 and a FAIL %s line matching: %s\n  got exit %s:\n%s\n' \
      "$_name" "$_id" "$_re" "$RC" "$(printf '%s\n' "$OUT" | grep -E '^(FAIL|WARN)' | head -n 4 | sed 's/^/    /')"
  fi
}

# warned NAME ID REGEX FUNCTION [PROFILE]: expect exit 0 and a WARN line
warned() {
  _name=$1; _id=$2; _re=$3; _fn=$4; _prof=${5:-overlay}
  _base=$OV
  [ "$_prof" = overlay ] || _base=$T/image
  rm -rf "$T/m"
  cp -R "$_base" "$T/m"
  chmod -R u+rwX "$T/m"
  M=$T/m
  "$_fn"
  run_audit --profile "$_prof" --root "$T/m"
  _line=$(printf '%s\n' "$OUT" | grep -E "^WARN +$_id " | grep -E -- "$_re" | head -n 1)
  if [ "$RC" -eq 0 ] && [ -n "$_line" ]; then
    PASS=$((PASS + 1))
  else
    FAIL=$((FAIL + 1))
    printf 'FAIL %s\n  wanted exit 0 and a WARN %s line matching: %s\n  got exit %s:\n%s\n' \
      "$_name" "$_id" "$_re" "$RC" "$(printf '%s\n' "$OUT" | grep -E '^(FAIL|WARN)' | head -n 4 | sed 's/^/    /')"
  fi
}

# clean NAME FUNCTION [PROFILE]: after the change there must still be no FAIL and no WARN
clean() {
  _name=$1; _fn=$2; _prof=${3:-overlay}
  _base=$OV
  [ "$_prof" = overlay ] || _base=$T/image
  rm -rf "$T/m"
  cp -R "$_base" "$T/m"
  chmod -R u+rwX "$T/m"
  M=$T/m
  "$_fn"
  run_audit --profile "$_prof" --root "$T/m"
  if [ "$RC" -eq 0 ] && ! printf '%s\n' "$OUT" | grep -Eq '^(FAIL|WARN)'; then
    PASS=$((PASS + 1))
  else
    FAIL=$((FAIL + 1))
    printf 'FAIL %s\n  wanted a clean result, got exit %s:\n%s\n' \
      "$_name" "$RC" "$(printf '%s\n' "$OUT" | grep -E '^(FAIL|WARN)' | head -n 4 | sed 's/^/    /')"
  fi
}

SYSCTL=etc/sysctl.d/90-personal-os-hardening.conf
MODPROBE=etc/modprobe.d/personal-os-hardening.conf

# kernel settings
m_kptr()        { sed -i 's/^kernel.kptr_restrict.*/kernel.kptr_restrict = 0/' "$M/$SYSCTL"; }
m_sysrq_gone()  { sed -i '/^kernel.sysrq/d' "$M/$SYSCTL"; }
m_later_file()  { printf 'kernel.dmesg_restrict = 0\n' > "$M/etc/sysctl.d/99-zz.conf"; }
m_sysctl_conf() { printf 'kernel.sysrq = 1\n' > "$M/etc/sysctl.conf"; }
m_core_pattern(){ sed -i 's#^kernel.core_pattern.*#kernel.core_pattern = core#' "$M/$SYSCTL"; }
m_mmap_low()    { sed -i 's/^vm.mmap_min_addr.*/vm.mmap_min_addr = 4096/' "$M/$SYSCTL"; }
m_higher_ok()   { sed -i 's/^kernel.kptr_restrict.*/kernel.kptr_restrict = 3/; s/^fs.protected_fifos.*/fs.protected_fifos=2/' "$M/$SYSCTL"; }
mutated sysctl-wrong-value   SYSCTL 'kernel.kptr_restrict is 0'      m_kptr
mutated sysctl-key-removed   SYSCTL 'kernel.sysrq is not set'        m_sysrq_gone
mutated sysctl-later-file    SYSCTL 'kernel.dmesg_restrict is 0'     m_later_file
mutated sysctl-conf-wins     SYSCTL 'kernel.sysrq is 1'              m_sysctl_conf
mutated sysctl-core-pattern  SYSCTL 'kernel.core_pattern'            m_core_pattern
mutated sysctl-mmap-too-low  SYSCTL 'vm.mmap_min_addr is 4096'       m_mmap_low
clean   sysctl-stricter-ok   m_higher_ok

# kernel modules
m_mod_dccp()    { sed -i '/^install dccp /d' "$M/$MODPROBE"; }
m_mod_comment() { sed -i 's/^install sctp/# install sctp/' "$M/$MODPROBE"; }
m_mod_true()    { sed -i 's#^install firewire-core /bin/false#install firewire-core /bin/true#' "$M/$MODPROBE"; }
m_mod_underscore() { sed -i 's/^install firewire-core /install firewire_core /' "$M/$MODPROBE"; }
m_mod_nofile()  { rm -f "$M/$MODPROBE"; }
m_mod_lookalike() { sed -i 's/^install hfs /install hfsplus /' "$M/$MODPROBE"; }
mutated modules-line-removed MODULES 'dccp'     m_mod_dccp
mutated modules-commented    MODULES 'sctp'     m_mod_comment
mutated modules-file-gone    MODULES 'dccp'     m_mod_nofile
mutated modules-hfs-vs-hfsplus MODULES 'hfs is' m_mod_lookalike
clean   modules-true-accepted    m_mod_true
clean   modules-underscore-accepted m_mod_underscore

# firewall
m_nft_input()   { sed -i '/chain input/,/}/ s/policy drop/policy accept/' "$M/etc/nftables.conf"; }
m_nft_forward() { sed -i '/chain forward/,/}/ s/policy drop/policy accept/' "$M/etc/nftables.conf"; }
m_nft_table()   { sed -i 's/personal_os/something_else/g' "$M/etc/nftables.conf"; }
m_nft_gone()    { rm -f "$M/etc/nftables.conf"; }
m_nft_flush()   { printf 'flush ruleset\n' >> "$M/etc/nftables.conf"; }
m_nft_commented_flush() { printf '# flush ruleset\n' >> "$M/etc/nftables.conf"; }
mutated firewall-input-accept   FIREWALL 'input chain policy is .accept' m_nft_input
mutated firewall-forward-accept FIREWALL 'forward chain policy is .accept' m_nft_forward
mutated firewall-table-renamed  FIREWALL 'does not define table'  m_nft_table
mutated firewall-file-gone      FIREWALL 'is missing'             m_nft_gone
warned  firewall-flush-warns    FIREWALL 'flushes the whole ruleset' m_nft_flush
clean   firewall-commented-flush-ok m_nft_commented_flush

# sudo
m_sudo_nopasswd() { printf 'user ALL=(ALL) NOPASSWD: ALL\n' >> "$M/etc/sudoers.d/10-personal-os"; }
m_sudo_nopty()    { sed -i '/use_pty/d' "$M/etc/sudoers.d/10-personal-os"; }
m_sudo_long()     { sed -i 's/timestamp_timeout=5/timestamp_timeout=60/' "$M/etc/sudoers.d/10-personal-os"; }
m_sudo_gone()     { rm -f "$M/etc/sudoers.d/10-personal-os"; }
m_sudo_other()    { printf 'alice ALL=(ALL) NOPASSWD: ALL\n' > "$M/etc/sudoers.d/90-extra"; }
m_sudo_other_comment() { printf '# alice ALL=(ALL) NOPASSWD: ALL\n' > "$M/etc/sudoers.d/90-extra"; }
m_sudo_timeout_15() { sed -i 's/timestamp_timeout=5/timestamp_timeout=15/' "$M/etc/sudoers.d/10-personal-os"; }
m_sudo_timeout_150() { sed -i 's/timestamp_timeout=5/timestamp_timeout=150/' "$M/etc/sudoers.d/10-personal-os"; }
mutated sudo-nopasswd-in-ours  SUDO 'without a password' m_sudo_nopasswd
m_sudo_noauth_ours()  { printf 'Defaults !authenticate\n' >> "$M/etc/sudoers.d/10-personal-os"; }
m_sudo_noauth_other() { printf 'Defaults:alice !authenticate\n' > "$M/etc/sudoers.d/90-extra"; }
m_sudo_noauth_comment() { printf '# Defaults !authenticate\n' > "$M/etc/sudoers.d/90-extra"; }
mutated sudo-noauth-in-ours    SUDO 'without a password' m_sudo_noauth_ours
warned  sudo-noauth-other      SUDO '90-extra switches off the sudo password' m_sudo_noauth_other
clean   sudo-noauth-commented-ok m_sudo_noauth_comment
mutated sudo-pty-removed       SUDO 'use_pty'            m_sudo_nopty
mutated sudo-timeout-long      SUDO 'timestamp_timeout'  m_sudo_long
mutated sudo-timeout-150       SUDO 'timestamp_timeout'  m_sudo_timeout_150
mutated sudo-file-gone         SUDO 'is missing'         m_sudo_gone
warned  sudo-other-nopasswd    SUDO '90-extra allows sudo without a password' m_sudo_other
clean   sudo-other-commented-ok m_sudo_other_comment
clean   sudo-timeout-15-ok      m_sudo_timeout_15

# package sources and updates
m_apt_trusted()  { mkdir -p "$M/etc/apt/sources.list.d"; echo 'deb [trusted=yes] https://example.invalid/ x main' > "$M/etc/apt/sources.list.d/x.list"; }
m_apt_trusted2() { mkdir -p "$M/etc/apt/sources.list.d"; printf 'Types: deb\nURIs: https://example.invalid/\nSuites: x\nComponents: main\nTrusted: yes\n' > "$M/etc/apt/sources.list.d/x.sources"; }
m_apt_unauth()   { echo 'APT::Get::AllowUnauthenticated "true";' > "$M/etc/apt/apt.conf.d/99x"; }
m_apt_insecure() { echo 'Acquire::AllowInsecureRepositories "true";' > "$M/etc/apt/apt.conf.d/99x"; }
m_apt_unauth_off() { echo 'APT::Get::AllowUnauthenticated "false";' > "$M/etc/apt/apt.conf.d/99x"; }
m_apt_validuntil() { echo 'Acquire::Check-Valid-Until "false";' > "$M/etc/apt/apt.conf.d/99x"; }
m_apt_http()     { echo 'deb http://deb.debian.org/debian trixie main' > "$M/etc/apt/sources.list"; }
m_upd_off()      { rm -f "$M/etc/apt/apt.conf.d/20auto-upgrades"; }
m_upd_zero()     { sed -i 's/Unattended-Upgrade "1"/Unattended-Upgrade "0"/' "$M/etc/apt/apt.conf.d/20auto-upgrades"; }
m_upd_nosec()    { sed -i 's/-security/-updates/g' "$M/etc/apt/apt.conf.d/52personal-os-unattended"; }
mutated apt-trusted-yes        APT 'trusted=yes'         m_apt_trusted
mutated apt-trusted-deb822     APT 'trusted=yes'         m_apt_trusted2
mutated apt-allow-unauth       APT 'without a valid signature' m_apt_unauth
mutated apt-allow-insecure     APT 'without a valid signature' m_apt_insecure
mutated updates-switched-off   UPDATES 'not set up'      m_upd_off
mutated updates-zero           UPDATES 'not set up'      m_upd_zero
mutated updates-not-security   UPDATES 'not set up'      m_upd_nosec
warned  apt-valid-until-warns  APT 'how fresh'           m_apt_validuntil
clean   apt-unauth-false-ok    m_apt_unauth_off
clean   apt-http-fine-in-overlay m_apt_http
m_apt_google()   { mkdir -p "$M/etc/apt/sources.list.d"; printf 'Types: deb\nURIs: https://dl.google.com/linux/chrome-stable/deb/\nSuites: stable\nComponents: main\nSigned-By: /usr/share/keyrings/google-chrome.gpg\n' > "$M/etc/apt/sources.list.d/google-chrome.sources"; }
m_apt_oldstyle() { mkdir -p "$M/etc/apt/sources.list.d"; echo 'deb [arch=amd64 signed-by=/etc/apt/keyrings/x.gpg] https://example.invalid/ x main' > "$M/etc/apt/sources.list.d/x.list"; }
m_apt_debkey()   { mkdir -p "$M/etc/apt/sources.list.d"; printf 'Types: deb\nURIs: https://deb.debian.org/debian/\nSuites: trixie\nComponents: main\nSigned-By: /usr/share/keyrings/debian-archive-keyring.gpg\n' > "$M/etc/apt/sources.list.d/debian.sources"; }
warned  apt-other-signer-warns APT 'signed by /usr/share/keyrings/google-chrome.gpg, not by the key that came with the system' m_apt_google
warned  apt-other-signer-oldstyle APT 'signed by /etc/apt/keyrings/x.gpg, not by the key that came with the system' m_apt_oldstyle
clean   apt-debian-signer-ok   m_apt_debkey

# package sources that may be unsigned in other spellings, and https checks off
m_apt_allow_insecure() { mkdir -p "$M/etc/apt/sources.list.d"; echo 'deb [allow-insecure=yes] https://example.invalid/ x main' > "$M/etc/apt/sources.list.d/x.list"; }
m_apt_allow_weak822()  { mkdir -p "$M/etc/apt/sources.list.d"; printf 'Types: deb\nURIs: https://example.invalid/\nSuites: x\nComponents: main\nAllow-Weak: yes\n' > "$M/etc/apt/sources.list.d/x.sources"; }
m_apt_downgrade()      { mkdir -p "$M/etc/apt/sources.list.d"; echo 'deb [arch=amd64 allow-downgrade-to-insecure=yes] https://example.invalid/ x main' > "$M/etc/apt/sources.list.d/x.list"; }
m_apt_weakrepo()       { echo 'Acquire::AllowWeakRepositories "true";' > "$M/etc/apt/apt.conf.d/99x"; }
m_apt_nopeer()         { echo 'Acquire::https::Verify-Peer "false";' > "$M/etc/apt/apt.conf.d/99x"; }
m_apt_nohost()         { echo 'Acquire::https::example.invalid::Verify-Host "false";' > "$M/etc/apt/apt.conf.d/99x"; }
m_apt_peer_on()        { echo 'Acquire::https::Verify-Peer "true";' > "$M/etc/apt/apt.conf.d/99x"; }
mutated apt-allow-insecure-source APT 'weak or missing signature' m_apt_allow_insecure
mutated apt-allow-weak-deb822     APT 'weak or missing signature' m_apt_allow_weak822
mutated apt-allow-downgrade       APT 'weak or missing signature' m_apt_downgrade
mutated apt-allow-weak-repos      APT 'without a valid signature' m_apt_weakrepo
mutated apt-verify-peer-off       APT 'not to check which server' m_apt_nopeer
mutated apt-verify-host-off       APT 'not to check which server' m_apt_nohost
clean   apt-verify-peer-on-ok     m_apt_peer_on

# which origins update by themselves
D50='Unattended-Upgrade::Origins-Pattern {\n//      "origin=Debian,codename=${distro_codename}-updates";\n        "origin=Debian,codename=${distro_codename},label=Debian";\n        "origin=Debian,codename=${distro_codename}-security,label=Debian-Security";\n};\n'
m_uu_debian_default() { printf '%b' "$D50" > "$M/etc/apt/apt.conf.d/50unattended-upgrades"; }
m_uu_extra_later()    { printf 'Unattended-Upgrade::Origins-Pattern {\n        "origin=Example,codename=anything";\n};\n' > "$M/etc/apt/apt.conf.d/60extra"; }
m_uu_extra_append()   { printf 'Unattended-Upgrade::Origins-Pattern:: "site=example.invalid";\n' > "$M/etc/apt/apt.conf.d/60extra.conf"; }
m_uu_clear_later()    { printf '#clear Unattended-Upgrade::Origins-Pattern;\nUnattended-Upgrade::Origins-Pattern { "origin=Example"; };\n' > "$M/etc/apt/apt.conf.d/90clear"; }
m_uu_no_clear()       { m_uu_debian_default; sed -i '/^#clear/d' "$M/etc/apt/apt.conf.d/52personal-os-unattended"; }
m_uu_google()         { printf 'Unattended-Upgrade::Origins-Pattern {\n        "origin=Google LLC,codename=stable,label=Google";\n};\n' > "$M/etc/apt/apt.conf.d/53personal-os-chrome"; }
m_uu_ignored_name()   { printf 'Unattended-Upgrade::Origins-Pattern { "origin=Example"; };\n' > "$M/etc/apt/apt.conf.d/60extra.dpkg-old"; }
m_uu_commented()      { printf '// Unattended-Upgrade::Origins-Pattern:: "origin=Example";\n' > "$M/etc/apt/apt.conf.d/60extra"; }
clean   updates-debian-default-cleared-ok m_uu_debian_default
warned  updates-extra-origin      UPDATES 'also installed by themselves from: origin=Example,codename=anything' m_uu_extra_later
warned  updates-extra-origin-appended UPDATES 'also installed by themselves from: site=example.invalid' m_uu_extra_append
mutated updates-cleared-by-later-file UPDATES 'not set up' m_uu_clear_later
warned  updates-debian-default-not-cleared UPDATES 'from: origin=Debian,codename=\$\{distro_codename\},label=Debian$' m_uu_no_clear
clean   updates-chrome-origin-ok  m_uu_google
clean   updates-ignored-file-name-ok m_uu_ignored_name
clean   updates-commented-origin-ok m_uu_commented

# administrator rights without a password (polkit)
m_polkit_yes()     { mkdir -p "$M/etc/polkit-1/rules.d"; printf 'polkit.addRule(function(action, subject) {\n  if (subject.isInGroup("users")) { return polkit.Result.YES; }\n});\n' > "$M/etc/polkit-1/rules.d/49-all.rules"; }
m_polkit_trick()   { m_polkit_yes; printf '// action.id is not looked at here\n' >> "$M/etc/polkit-1/rules.d/49-all.rules"; }
m_polkit_scoped()  { mkdir -p "$M/etc/polkit-1/rules.d"; printf 'polkit.addRule(function(action, subject) {\n  if (action.id == "org.example.one" && subject.isInGroup("users")) { return polkit.Result.YES; }\n});\n' > "$M/etc/polkit-1/rules.d/49-one.rules"; }
m_polkit_no()      { mkdir -p "$M/etc/polkit-1/rules.d"; printf 'polkit.addRule(function(action, subject) { return polkit.Result.AUTH_ADMIN; });\n' > "$M/etc/polkit-1/rules.d/49-strict.rules"; }
mutated polkit-everything-without-password POLKIT '49-all.rules gives administrator rights' m_polkit_yes
mutated polkit-comment-does-not-hide-it    POLKIT '49-all.rules gives administrator rights' m_polkit_trick
clean   polkit-named-action-ok  m_polkit_scoped
clean   polkit-stricter-rule-ok m_polkit_no

# what the password window of Personal OS itself lets through without a password: only the button Update now
POLF=usr/share/polkit-1/actions/org.personal-os.policy
m_pol_update_open()  { sed -i '/<action id="org.personal-os.update">/,/<\/action>/ s#<allow_active>auth_admin</allow_active>#<allow_active>yes</allow_active>#' "$M/$POLF"; }
m_pol_look_any()     { sed -i '/<action id="org.personal-os.look">/,/<\/action>/ s#<allow_any>auth_admin</allow_any>#<allow_any>yes</allow_any>#' "$M/$POLF"; }
m_pol_now_any()      { sed -i '/<action id="org.personal-os.update-now">/,/<\/action>/ s#<allow_any>auth_admin</allow_any>#<allow_any>yes</allow_any>#' "$M/$POLF"; }
m_pol_now_inactive() { sed -i '/<action id="org.personal-os.update-now">/,/<\/action>/ s#<allow_inactive>auth_admin</allow_inactive>#<allow_inactive>yes</allow_inactive>#' "$M/$POLF"; }
m_pol_now_program()  { sed -i 's#/usr/local/bin/personal-os-update-now</annotate>#/usr/local/bin/personal-os-update</annotate>#' "$M/$POLF"; }
m_pol_now_closed()   { sed -i '/<action id="org.personal-os.update-now">/,/<\/action>/ s#<allow_active>yes</allow_active>#<allow_active>auth_admin</allow_active>#' "$M/$POLF"; }
m_pol_hidden_in_comment() { sed -i 's#^<!-- Personal OS: what#<!-- <allow_active>yes</allow_active> Personal OS: what#' "$M/$POLF"; }
mutated polkit-update-for-everyone     POLKIT 'org.personal-os.update can be used without a password \(active\)' m_pol_update_open
mutated polkit-other-action-open       POLKIT 'org.personal-os.look can be used without a password \(any\)' m_pol_look_any
mutated polkit-update-now-from-anywhere POLKIT 'org.personal-os.update-now can be used without a password \(any\)' m_pol_now_any
mutated polkit-update-now-when-away    POLKIT 'org.personal-os.update-now can be used without a password \(inactive\)' m_pol_now_inactive
mutated polkit-update-now-other-program POLKIT 'update-now .* is for /usr/local/bin/personal-os-update, not for' m_pol_now_program
clean   polkit-update-now-with-password-ok m_pol_now_closed
clean   polkit-yes-in-a-comment-is-not-read m_pol_hidden_in_comment

# who may change the files that decide who may do what
m_perm_sudoers_group() { chmod 0460 "$M/etc/sudoers.d/10-personal-os"; }
m_perm_script_world()  { chmod 0757 "$M/usr/local/bin/open-app"; }
m_perm_update_now()    { chmod 0775 "$M/usr/local/bin/personal-os-update-now"; }
m_perm_audit_group()   { chmod 0775 "$M/usr/local/sbin/personal-os-audit"; }
m_perm_link()          { echo x > "$M/usr/local/loose"; chmod 0666 "$M/usr/local/loose"; ln -s ../loose "$M/usr/local/bin/extra-tool"; }
m_perm_sysctl()        { chmod 0664 "$M/etc/sysctl.d/90-personal-os-hardening.conf"; }
m_perm_session()       { chmod 0646 "$M/etc/profile.d/personal-os-session.sh"; }
mutated perms-sudo-rules-group-writable PERMS '/etc/sudoers.d/10-personal-os can be changed' m_perm_sudoers_group
mutated perms-launcher-world-writable   PERMS '/usr/local/bin/open-app can be changed' m_perm_script_world
mutated perms-update-now-group-writable PERMS '/usr/local/bin/personal-os-update-now can be changed' m_perm_update_now
mutated perms-audit-group-writable      PERMS '/usr/local/sbin/personal-os-audit can be changed' m_perm_audit_group
mutated perms-link-to-loose-file        PERMS '/usr/local/bin/extra-tool can be changed' m_perm_link
mutated perms-kernel-settings-writable  PERMS '90-personal-os-hardening.conf can be changed' m_perm_sysctl
mutated perms-session-script-writable   PERMS 'personal-os-session.sh can be changed' m_perm_session

# the login screen: no automatic login, no rights for the screen, settings only root can change
m_login_auto()    { printf '\n[initial_session]\ncommand = "personal-os-desktop"\nuser = "tester"\n' >> "$M/etc/greetd/config.toml"; }
m_login_root()    { sed -i 's/^user = "_greetd"$/user = "root"/' "$M/etc/greetd/config.toml"; }
m_login_nouser()  { sed -i '/^user = "_greetd"$/d' "$M/etc/greetd/config.toml"; }
m_login_perm()    { chmod 0666 "$M/etc/greetd/config.toml"; }
m_login_css()     { chmod 0664 "$M/usr/share/personal-os/greeter.css"; }
m_login_conf()    { chmod 0646 "$M/etc/personal-os/greeter.conf"; }
mutated login-automatic                 LOGIN 'logged in automatically, without a password' m_login_auto
mutated login-screen-as-root            LOGIN "the login screen runs as 'root'" m_login_root
mutated login-screen-as-nobody-named    LOGIN "the login screen runs as 'nobody named'" m_login_nouser
mutated login-settings-writable         PERMS '/etc/greetd/config.toml can be changed' m_login_perm
mutated login-style-writable            PERMS 'greeter.css can be changed' m_login_css
mutated login-conf-writable             PERMS 'greeter.conf can be changed' m_login_conf
# what a kind of app is made of, and what the password window may be asked for
m_layer_perm()    { chmod 0666 "$M/usr/share/personal-os/modules/exe.module"; }
m_layer_own()     { printf 'TITLE="x"\n' > "$M/etc/personal-os/modules/extra.module"; chmod 0606 "$M/etc/personal-os/modules/extra.module"; }
m_policy_perm()   { chmod 0646 "$M/usr/share/polkit-1/actions/org.personal-os.policy"; }
mutated layer-file-writable             PERMS 'exe.module can be changed' m_layer_perm
mutated layer-own-file-writable         PERMS 'extra.module can be changed' m_layer_own
mutated policy-writable                 PERMS 'org.personal-os.policy can be changed' m_policy_perm
# what is loaded into the desktop program itself
m_patient_perm() { mkdir -p "$M/usr/lib/personal-os"; : > "$M/usr/lib/personal-os/patient-desktop.so"; chmod 664 "$M/usr/lib/personal-os/patient-desktop.so"; }
mutated desktop-library-writable        PERMS 'patient-desktop.so can be changed' m_patient_perm
# the Restart and Shut down buttons of the login screen: one polkit rule, for the screen's account and four actions
LPR=usr/share/polkit-1/rules.d/50-personal-os-login-power.rules
m_lpr_more()      { sed -i 's/action.id === "org.freedesktop.login1.power-off" ||/action.id === "org.freedesktop.login1.power-off" || action.id === "org.freedesktop.login1.suspend" ||/' "$M/$LPR"; }
m_lpr_all_login() { sed -i 's/action.id === "org.freedesktop.login1.reboot" ||/action.id.indexOf("org.freedesktop.login1.") === 0 ||/' "$M/$LPR"; }
m_lpr_everybody() { sed -i 's/subject.user === "_greetd"/subject.isInGroup("users")/' "$M/$LPR"; }
m_lpr_nobody()    { sed -i 's/subject.user === "_greetd"/subject.user === "nobody"/' "$M/$LPR"; }
m_lpr_or_user()   { sed -i 's/subject.user === "_greetd" \&\&/subject.user === "_greetd" || subject.user === "user" \&\&/' "$M/$LPR"; }
m_lpr_ignore()    { sed -i 's/action.id === "org.freedesktop.login1.power-off" ||/action.id === "org.freedesktop.login1.power-off" || action.id === "org.freedesktop.login1.power-off-ignore-inhibit" ||/' "$M/$LPR"; }
m_lpr_block()     { printf '/* a second rule\n*/\npolkit.addRule(function(a, s) { return polkit.Result.YES; });\n' >> "$M/$LPR"; }
m_lpr_second()    { printf 'polkit.addRule(function(action, subject) {\n  if (action.id === "org.freedesktop.systemd1.manage-units") { return polkit.Result.YES; }\n});\n' >> "$M/$LPR"; }
m_lpr_gone()      { rm -f "$M/$LPR"; }
m_lpr_perm()      { chmod 0666 "$M/$LPR"; }
m_lpr_otheruser() { sed -i 's/^user = "_greetd"$/user = "greeter"/' "$M/etc/greetd/config.toml"; }
mutated login-power-rule-more-actions      LOGIN 'gives more than restarting and shutting down' m_lpr_more
mutated login-power-rule-all-login-actions LOGIN 'gives more than restarting and shutting down' m_lpr_all_login
mutated login-power-rule-for-everybody     LOGIN 'gives more than restarting and shutting down' m_lpr_everybody
mutated login-power-rule-for-somebody-else LOGIN 'gives more than restarting and shutting down' m_lpr_nobody
mutated login-power-rule-for-two-accounts  LOGIN 'gives more than restarting and shutting down' m_lpr_or_user
mutated login-power-rule-past-inhibitors   LOGIN 'gives more than restarting and shutting down' m_lpr_ignore
mutated login-power-rule-hidden-block      LOGIN 'gives more than restarting and shutting down' m_lpr_block
mutated login-power-rule-second-rule       LOGIN 'gives more than restarting and shutting down' m_lpr_second
mutated login-power-rule-writable          PERMS '50-personal-os-login-power.rules can be changed' m_lpr_perm
warned  login-power-rule-missing           LOGIN 'buttons of the login screen are not allowed to work' m_lpr_gone
warned  login-power-rule-for-another-screen-account LOGIN "is for the account _greetd, but the login screen runs as 'greeter'" m_lpr_otheruser
run_audit --profile overlay --root "$OV"
check_has login-good-no-auto "$OUT" '^PASS +LOGIN +nobody is logged in automatically'
check_has login-good-account "$OUT" '^PASS +LOGIN +the login screen runs as the account _greetd'
check_has login-good-not-live "$OUT" '^PASS +LOGIN +the login screen stays out of the live session'
check_has login-good-power-rule "$OUT" "^PASS +LOGIN +the login screen's account may restart and shut down the computer, and nothing else without a password"
rm -rf "$T/m"; cp -R "$OV" "$T/m"; chmod -R u+rwX "$T/m"; rm -rf "$T/m/etc/greetd"
run_audit --profile overlay --root "$T/m"
check_has login-none-is-skipped "$OUT" '^SKIP +LOGIN +no login screen in this system'
check login-none-exit 0 "$RC"
rm -rf "$T/m"; cp -R "$OV" "$T/m"; chmod -R u+rwX "$T/m"; rm -f "$T/m/etc/systemd/system/greetd.service.d/personal-os.conf"
run_audit --profile overlay --root "$T/m"
check_has login-in-live-session-warned "$OUT" '^WARN +LOGIN +nothing keeps the login screen out of the live session'

# sudo ignores files with a dot or a ~ in the name
m_sudo_dotname()  { printf 'Defaults passwd_tries=3\n' > "$M/etc/sudoers.d/20-extra.conf"; }
m_sudo_tilde()    { printf 'Defaults passwd_tries=3\n' > "$M/etc/sudoers.d/20-extra~"; }
warned  sudo-ignored-dot-name   SUDO 'sudo ignores 20-extra.conf' m_sudo_dotname
warned  sudo-ignored-tilde-name SUDO 'sudo ignores 20-extra~' m_sudo_tilde

# kernel command line
GRUBCFG=etc/default/grub.d/50-personal-os.cfg
m_boot_forbidden() { sed -i 's/"$/ mitigations=off"/' "$M/$GRUBCFG"; }
m_boot_missing()   { sed -i 's/ slab_nomerge//' "$M/$GRUBCFG"; }
m_boot_nocfg()     { rm -f "$M/$GRUBCFG"; }
m_boot_default()   { mkdir -p "$M/etc/default"; echo 'GRUB_CMDLINE_LINUX_DEFAULT="quiet nokaslr"' > "$M/etc/default/grub"; }
m_boot_lookalike() { sed -i 's/ slab_nomerge/ slab_nomerge_not/' "$M/$GRUBCFG"; }
m_boot_noenv()     { rm -f "$M/usr/share/personal-os/settings.sh"; }
mutated boot-forbidden-word    BOOT 'mitigations=off'    m_boot_forbidden
mutated boot-word-missing      BOOT 'without slab_nomerge' m_boot_missing
mutated boot-file-missing      BOOT '50-personal-os.cfg is missing' m_boot_nocfg
mutated boot-forbidden-in-default-grub BOOT 'nokaslr'    m_boot_default
mutated boot-lookalike-word    BOOT 'without slab_nomerge' m_boot_lookalike
run_audit --profile overlay --root "$OV" --settings "$T/nowhere.sh"
check_has boot-no-settings-skips "$OUT" '^SKIP +BOOT '

# core dumps and network privacy
m_core_gone()   { rm -f "$M/etc/security/limits.d/10-personal-os-coredump.conf"; }
m_core_soft()   { sed -i 's/ hard core / soft core /' "$M/etc/security/limits.d/10-personal-os-coredump.conf"; }
m_nm_scan()     { sed -i 's/scan-rand-mac-address=yes/scan-rand-mac-address=no/' "$M/etc/NetworkManager/conf.d/90-personal-os.conf"; }
m_nm_clone()    { sed -i '/wifi.cloned-mac-address/d' "$M/etc/NetworkManager/conf.d/90-personal-os.conf"; }
m_nm_clone_perm() { sed -i 's/wifi.cloned-mac-address=stable/wifi.cloned-mac-address=permanent/' "$M/etc/NetworkManager/conf.d/90-personal-os.conf"; }
m_nm_clone_random() { sed -i 's/wifi.cloned-mac-address=stable/wifi.cloned-mac-address=random/' "$M/etc/NetworkManager/conf.d/90-personal-os.conf"; }
m_nm_ipv6()     { sed -i '/ip6-privacy/d' "$M/etc/NetworkManager/conf.d/90-personal-os.conf"; }
mutated coredump-limit-gone   COREDUMP 'no .hard core 0' m_core_gone
mutated coredump-only-soft    COREDUMP 'no .hard core 0' m_core_soft
mutated network-scan-mac      NETWORK 'scanning'          m_nm_scan
mutated network-clone-missing NETWORK 'real hardware address' m_nm_clone
mutated network-clone-permanent NETWORK 'real hardware address' m_nm_clone_perm
mutated network-ipv6-privacy  NETWORK 'IPv6'              m_nm_ipv6
clean   network-clone-random-ok m_nm_clone_random

# ---- 3. the audit itself is safe and well-behaved ----------------------------

run_audit --profile bogus --root "$OV"
check profile-bogus 2 "$RC"
run_audit --profile overlay --root "$T/does-not-exist"
check root-missing 2 "$RC"
run_audit --nope
check option-unknown 2 "$RC"
run_audit --profile
check option-needs-value 2 "$RC"
run_audit -h
check help-exit 0 "$RC"
check_has help-text "$OUT" 'Usage: personal-os-audit'

run_audit -q --profile overlay --root "$OV"
check quiet-exit 0 "$RC"
check_lacks quiet-hides-pass "$OUT" '^PASS'
check_has quiet-keeps-summary "$OUT" '^summary:'

# Nothing found in the tree may be run. Hostile values sit where the audit reads.
rm -rf "$T/m"; cp -R "$OV" "$T/m"; chmod -R u+rwX "$T/m"
printf 'kernel.kptr_restrict = $(touch %s/pwned1)\n' "$T" >> "$T/m/etc/sysctl.d/99-hostile.conf"
printf 'kernel.sysrq = `touch %s/pwned2`\n' "$T" >> "$T/m/etc/sysctl.d/99-hostile.conf"
printf 'install dccp /bin/false; touch %s/pwned3\n' "$T" >> "$T/m/etc/modprobe.d/zz.conf"
printf 'KERNEL_PARAMS="$(touch %s/pwned4)"\nFORBIDDEN_PARAMS="`touch %s/pwned5`"\n' "$T" "$T" > "$T/hostile-settings.sh"
run_audit --profile overlay --root "$T/m" --settings "$T/hostile-settings.sh"
n=0
for f in "$T"/pwned*; do [ -e "$f" ] && n=$((n + 1)); done
check hostile-tree-not-executed 0 "$n"
check hostile-tree-still-checked 1 "$RC"

# a made-up file name with spaces and newlines in the tree
rm -rf "$T/m"; cp -R "$OV" "$T/m"; chmod -R u+rwX "$T/m"
: > "$T/m/etc/sysctl.d/odd name.conf"
mkdir -p "$T/m/etc/apt/sources.list.d"
: > "$T/m/etc/apt/sources.list.d/new
line.list"
run_audit --profile overlay --root "$T/m"
check odd-file-names-fine 0 "$RC"

# ---- 4. the package lists agree with the audit --------------------------------

REQUIRED="apparmor nftables unattended-upgrades earlyoom bubblewrap sudo libpam-systemd polkitd network-manager systemd-zram-generator shim-signed grub-efi-amd64-signed"
FORBIDDEN="openssh-server telnetd rsh-server avahi-daemon cups cups-browsed rpcbind nfs-kernel-server samba vsftpd proftpd-basic apache2 nginx exim4-daemon-light postfix"

sh "$CHECKPKG" --list > "$T/pkgs.txt"
check checkpkg-list-exit 0 "$?"
for pkg in $REQUIRED; do
  if grep -qxF -- "$pkg" "$T/pkgs.txt"; then PASS=$((PASS + 1)); else
    FAIL=$((FAIL + 1)); printf 'FAIL required-package-in-lists\n  the audit requires %s but no package list names it\n' "$pkg"
  fi
  if grep -qF -- " $pkg " "$AUDIT" || grep -qF -- " $pkg" "$AUDIT"; then PASS=$((PASS + 1)); else
    FAIL=$((FAIL + 1)); printf 'FAIL required-package-in-audit\n  %s is in this test but not in the audit\n' "$pkg"
  fi
done
for pkg in $FORBIDDEN; do
  if grep -qxF -- "$pkg" "$T/pkgs.txt"; then
    FAIL=$((FAIL + 1)); printf 'FAIL forbidden-package-in-lists\n  %s is in a package list but the audit forbids it\n' "$pkg"
  else
    PASS=$((PASS + 1))
  fi
done
# The image is built without "recommended" packages, so whatever the live
# session, the desktop and the installer cannot work without has to be named.
# Each name here was found necessary by reading the real Debian packages (for
# example: live-config only recommends user-setup, yet creates no user without
# it; systemd only recommends systemd-cryptsetup; the installer needs xhost).
for pkg in live-boot live-config live-config-systemd user-setup sudo locales \
           keyboard-configuration console-setup dbus-user-session libpam-systemd \
           wpasupplicant wireless-regdb xwayland x11-xserver-utils \
           calamares calamares-settings-debian rsync squashfs-tools dosfstools os-prober \
           cryptsetup cryptsetup-initramfs systemd-cryptsetup \
           grub-efi-amd64 grub-pc-bin efibootmgr alsa-ucm-conf zstd util-linux-extra; do
  check "needed-package-listed-$pkg" yes "$(grep -qxF -- "$pkg" "$T/pkgs.txt" && echo yes || echo no)"
done
bad_names=$(grep -Ev '^[a-z0-9][a-z0-9+.-]+$' "$T/pkgs.txt")
check package-names-well-formed "" "$bad_names"
dups=$(cat "$LISTS"/*.list.chroot | sed -e 's/#.*//' -e 's/[[:space:]]//g' -e '/^$/d' | sort | uniq -d)
check package-names-unique "" "$dups"
# the firmware that real laptops need is in the lists (Wi-Fi, sound, Bluetooth chips)
for pkg in firmware-iwlwifi firmware-realtek firmware-atheros firmware-brcm80211 \
           firmware-mediatek firmware-sof-signed amd64-microcode intel-microcode; do
  check "firmware-listed-$pkg" yes "$(grep -qxF -- "$pkg" "$T/pkgs.txt" && echo yes || echo no)"
done

# check-packages.sh with an apt-cache that does not know one name
mkdir -p "$T/fakeapt"
cat > "$T/fakeapt/apt-cache" <<'EOF'
#!/bin/sh
# fake: "apt-cache policy NAME"; knows everything except "labwc"
printf '%s:\n' "$2"
if [ "$2" = labwc ]; then
  printf '  Installed: (none)\n  Candidate: (none)\n'
else
  printf '  Installed: (none)\n  Candidate: 1.0\n'
fi
EOF
chmod +x "$T/fakeapt/apt-cache"
out=$(PATH="$T/fakeapt:$PATH" sh "$CHECKPKG" 2>&1); rc=$?
check checkpkg-missing-exit 1 "$rc"
check_has checkpkg-missing-name "$out" '^MISSING labwc$'
check_has checkpkg-missing-count "$out" ' 1 missing$'
cp "$T/fakeapt/apt-cache" "$T/fakeapt/apt-cache.real"
sed -i 's/= labwc/= nothing-has-this-name/' "$T/fakeapt/apt-cache"
out=$(PATH="$T/fakeapt:$PATH" sh "$CHECKPKG" 2>&1); rc=$?
check checkpkg-all-found-exit 0 "$rc"
check_has checkpkg-all-found-text "$out" ' 0 missing$'
sh "$CHECKPKG" --bogus >/dev/null 2>&1
check checkpkg-usage 2 "$?"
# Firmware names on a machine whose own package sources lack the firmware area
# (found by the first real cloud build): not looked up is not the same as missing.
cat > "$T/fakeapt/apt-cache" <<'EOF'
#!/bin/sh
# fake: knows no firmware package; lists its sources when asked without a name
if [ $# -eq 1 ]; then
  echo " 500 http://deb.debian.org/debian trixie/main amd64 Packages"
  [ "${FAKE_FW_AREA:-0}" = 1 ] && echo " 500 http://deb.debian.org/debian trixie/non-free-firmware amd64 Packages"
  exit 0
fi
printf '%s:\n' "$2"
case $2 in
  firmware-*|*-microcode) printf '  Installed: (none)\n  Candidate: (none)\n' ;;
  *) printf '  Installed: (none)\n  Candidate: 1.0\n' ;;
esac
EOF
out=$(PATH="$T/fakeapt:$PATH" sh "$CHECKPKG" 2>&1); rc=$?
check checkpkg-firmware-area-absent-exit 0 "$rc"
check_has checkpkg-firmware-area-absent-says "$out" '^NOT CHECKED firmware-iwlwifi$'
check_has checkpkg-firmware-area-absent-note "$out" 'do not include the non-free-firmware area'
check_lacks checkpkg-firmware-area-absent-no-missing "$out" '^MISSING'
out=$(PATH="$T/fakeapt:$PATH" FAKE_FW_AREA=1 sh "$CHECKPKG" 2>&1); rc=$?
check checkpkg-firmware-area-present-exit 1 "$rc"
check_has checkpkg-firmware-area-present-missing "$out" '^MISSING firmware-iwlwifi$'
check_has checkpkg-firmware-area-present-count "$out" ' 10 missing$'
cp "$T/fakeapt/apt-cache.real" "$T/fakeapt/apt-cache"
sed -i 's/= labwc/= nothing-has-this-name/' "$T/fakeapt/apt-cache"

# EXTRA_PACKAGES: listed, checked, and refused when it is not a plain name
out=$(EXTRA_PACKAGES="bluez libspa-0.2-bluetooth" sh "$CHECKPKG" --list 2>&1)
check_has checkpkg-list-extra-1 "$out" '^bluez$'
check_has checkpkg-list-extra-2 "$out" '^libspa-0\.2-bluetooth$'
out=$(PATH="$T/fakeapt:$PATH" EXTRA_PACKAGES="nothing-has-this-name" sh "$CHECKPKG" 2>&1); rc=$?
check checkpkg-extra-missing-exit 1 "$rc"
check_has checkpkg-extra-missing-name "$out" '^MISSING nothing-has-this-name$'
out=$(EXTRA_PACKAGES='bluez;reboot' sh "$CHECKPKG" --list 2>&1); rc=$?
check checkpkg-extra-bad-exit 2 "$rc"
check_has checkpkg-extra-bad-text "$out" "not a plain package name"
out=$(EXTRA_PACKAGES='Bluez' sh "$CHECKPKG" --list 2>&1); rc=$?
check checkpkg-extra-uppercase-exit 2 "$rc"
# (run in a folder whose files have plain names: if "*" were expanded they would be accepted)
mkdir -p "$T/globdir"; : > "$T/globdir/aaa"; : > "$T/globdir/bbb"
ORIG=$(pwd)
cd "$T/globdir" || exit 1
out=$(EXTRA_PACKAGES='*' sh "$CHECKPKG" --list 2>&1); rc=$?
cd "$ORIG" || exit 1
check checkpkg-extra-glob-exit 2 "$rc"
check_has checkpkg-extra-glob-text "$out" "'\*' is not a plain package name"
# a "*" inside a package list is looked up as it is, never expanded to file names
mkdir -p "$T/starlists"
printf '*\n' > "$T/starlists/star.list.chroot"
cd "$T/globdir" || exit 1
out=$(LISTS="$T/starlists" PATH="$T/fakeapt:$PATH" sh "$CHECKPKG" 2>&1); rc=$?
cd "$ORIG" || exit 1
check_has checkpkg-list-glob-not-expanded "$out" '^1 packages checked, 0 missing$'

# an empty package index must not be reported as "every package is missing"
mkdir -p "$T/emptyapt"
cat > "$T/emptyapt/apt-cache" <<'EOF'
#!/bin/sh
printf '%s:\n  Installed: (none)\n  Candidate: (none)\n' "$2"
EOF
chmod +x "$T/emptyapt/apt-cache"
out=$(PATH="$T/emptyapt:$PATH" sh "$CHECKPKG" 2>&1); rc=$?
check checkpkg-empty-index-exit 3 "$rc"
check_has checkpkg-empty-index-text "$out" 'apt update'
check_lacks checkpkg-empty-index-no-missing-list "$out" '^MISSING '

# ---- 5. a made-up image: the overlay plus a package database, accounts ------

mkstatus() { # FILE PACKAGE...
  _f=$1; shift
  : > "$_f"
  for _p in "$@"; do
    printf 'Package: %s\nStatus: install ok installed\nVersion: 1\n\n' "$_p" >> "$_f"
  done
}

IMG=$T/image
rm -rf "$IMG"
cp -R "$ALL" "$IMG"
chmod -R u+rwX "$IMG"
mkdir -p "$IMG/var/lib/dpkg" "$IMG/etc/systemd/system/multi-user.target.wants" "$IMG/etc/systemd/system/getty@tty1.service.d"
# shellcheck disable=SC2086  # a word list on purpose
mkstatus "$IMG/var/lib/dpkg/status" $REQUIRED qml6-module-qtcore
printf 'root:x:0:0:root:/root:/bin/sh\nalice:x:1000:1000::/home/alice:/bin/sh\n' > "$IMG/etc/passwd"
printf 'root:!:19000:0:99999:7:::\nalice:$6$x$y:19000:0:99999:7:::\n' > "$IMG/etc/shadow"
printf 'root:x:0:\nsudo:x:27:alice\n' > "$IMG/etc/group"
for u in nftables apparmor NetworkManager earlyoom; do : > "$IMG/etc/systemd/system/multi-user.target.wants/$u.service"; done
chmod 0640 "$IMG/etc/shadow"
mkdir -p "$IMG/etc/systemd/system/timers.target.wants"
: > "$IMG/etc/systemd/system/timers.target.wants/apt-daily.timer"
: > "$IMG/etc/systemd/system/timers.target.wants/apt-daily-upgrade.timer"
: > "$IMG/etc/systemd/system/timers.target.wants/personal-os-update.timer"
ln -s /dev/null "$IMG/etc/systemd/system/ctrl-alt-del.target"
printf 'Defaults env_reset\nroot ALL=(ALL:ALL) ALL\n%%sudo ALL=(ALL:ALL) ALL\n@includedir /etc/sudoers.d\n' > "$IMG/etc/sudoers"
chmod 0440 "$IMG/etc/sudoers"
mkdir -p "$IMG/usr/share/polkit-1/rules.d" "$IMG/etc/polkit-1/rules.d"
# the word list of the installer's password check (comes with cracklib-runtime)
mkdir -p "$IMG/var/cache/cracklib"
echo words > "$IMG/var/cache/cracklib/cracklib_dict.pwd"
# the tools an installation runs (they come with packages)
mkdir -p "$IMG/usr/sbin" "$IMG/usr/bin"
for tool in mkfs.ext4 e2fsck mkfs.fat sfdisk grub-install update-initramfs wipefs blkid; do : > "$IMG/usr/sbin/$tool"; done
for tool in rsync unsquashfs lsblk udevadm; do : > "$IMG/usr/bin/$tool"; done
# the installer's settings as they are after the image's own build step:
# Debian's two files with our branding named and no link buttons
# a step of Debian's installer as it is after the build's hook: it wants nothing before it
mkdir -p "$IMG/usr/lib/x86_64-linux-gnu/calamares/modules/bootloader"
printf -- '---\ntype:       "job"\nname:       "bootloader"\ninterface:  "python"\nrequiredModules: []\nscript:     "main.py"\n' > "$IMG/usr/lib/x86_64-linux-gnu/calamares/modules/bootloader/module.desc"
printf -- '---\nmodules-search: [ local, /usr/lib/calamares/modules ]\nsequence:\n- show:\n  - welcome\n  - notesqml@drives\n  - users\n- exec:\n  - personal-os-disk\n  - mount\nbranding: personal-os\nprompt-install: true\n\ninstances:\n- id:       drives\n  module:   notesqml\n  config:   drives.conf\n' > "$IMG/etc/calamares/settings.conf"
printf -- '---\nshowSupportUrl:         false\nshowKnownIssuesUrl:     false\nshowReleaseNotesUrl:    false\nrequirements:\n    requiredStorage:    15\n' > "$IMG/etc/calamares/modules/welcome.conf"
# a rule as Debian ships them: "yes" only for named actions
printf 'polkit.addRule(function(action, subject) {\n  if (action.id.indexOf("org.freedesktop.NetworkManager.") == 0 && subject.isInGroup("netdev")) {\n    return polkit.Result.YES;\n  }\n});\n' > "$IMG/usr/share/polkit-1/rules.d/org.freedesktop.NetworkManager.rules"

run_audit --profile image --root "$IMG"
check image-exit 0 "$RC"
check_has image-summary "$OUT" '^summary: [0-9]+ passed, 0 failed, 0 warnings'
check_has image-checks-packages "$OUT" '^PASS +PACKAGES +every package the security design relies on'
check_has image-checks-accounts "$OUT" '^PASS +ACCOUNTS +the root account has no usable password'
check_has image-checks-services "$OUT" '^PASS +SERVICES +nftables.service is enabled'

# the installer's account page
check_has image-installer-strong-passwords "$OUT" '^PASS +INSTALLER +the installer refuses weak passwords'
check_has image-installer-word-list "$OUT" '^PASS +INSTALLER +the word list the installer checks passwords against is present'
check_has image-installer-tools "$OUT" '^PASS +INSTALLER +the tools an installation needs are present'
check_has image-installer-drives "$OUT" '^PASS +INSTALLER +the page about drives and the installer.s disk step are complete'
check_has image-installer-drives-settings-module "$OUT" '^PASS +INSTALLER +the page about drives can keep its choice'
check_has image-installer-no-lonely-requirement "$OUT" '^PASS +INSTALLER +no step of the installer waits for a partition step'
m_no_mkfs()        { rm -f "$M/usr/sbin/mkfs.ext4" "$M/usr/sbin/e2fsck"; }
m_no_rsync()       { rm -f "$M/usr/bin/rsync"; }
mutated installer-no-file-system-tools INSTALLER 'these tools are missing: mkfs.ext4 \(package e2fsprogs\) e2fsck \(package e2fsprogs\)$' m_no_mkfs image
mutated installer-no-copy-tool         INSTALLER 'these tools are missing: rsync \(package rsync\)$' m_no_rsync image
m_no_wipefs()      { rm -f "$M/usr/sbin/wipefs"; }
m_no_lsblk()       { rm -f "$M/usr/bin/lsblk"; }
mutated installer-no-wipe-tool         INSTALLER 'these tools are missing: wipefs \(package util-linux\)$' m_no_wipefs image
mutated installer-no-disk-list-tool    INSTALLER 'these tools are missing: lsblk \(package util-linux\)$' m_no_lsblk image
m_no_drives_qml()  { rm -f "$M/etc/calamares/branding/personal-os/drives.qml"; }
m_no_drives_conf() { rm -f "$M/etc/calamares/modules/drives.conf"; }
m_no_disk_step()   { rm -f "$M/usr/lib/calamares/modules/personal-os-disk/main.py"; }
m_no_disk_desc()   { : > "$M/usr/lib/calamares/modules/personal-os-disk/module.desc"; }
m_no_instance()    { sed -i '/id:.*drives/d' "$M/etc/calamares/settings.conf"; }
m_no_qtcore() {
  # shellcheck disable=SC2086
  mkstatus "$M/var/lib/dpkg/status" $REQUIRED
}
m_wants_partition() { sed -i 's/^requiredModules:.*/requiredModules: [ "partition" ]/' "$M/usr/lib/x86_64-linux-gnu/calamares/modules/bootloader/module.desc"; }
m_wants_partition_block() { sed -i 's/^requiredModules:.*/requiredModules:\n  - partition/' "$M/usr/lib/x86_64-linux-gnu/calamares/modules/bootloader/module.desc"; }
mutated installer-step-wants-partition INSTALLER 'these steps need the partition step before them, and its sequence has none: bootloader$' m_wants_partition image
mutated installer-step-wants-partition-block INSTALLER 'these steps need the partition step before them, and its sequence has none: bootloader$' m_wants_partition_block image
mutated installer-drives-page-missing  INSTALLER 'these are missing: drives\.qml$' m_no_drives_qml image
mutated installer-drives-conf-missing  INSTALLER 'these are missing: drives\.conf$' m_no_drives_conf image
mutated installer-disk-step-missing    INSTALLER 'these are missing: main\.py$' m_no_disk_step image
mutated installer-disk-step-no-desc    INSTALLER 'these are missing: module\.desc$' m_no_disk_desc image
mutated installer-drives-no-instance   INSTALLER 'these are missing: \(the instance named drives in settings\.conf\)$' m_no_instance image
mutated installer-no-settings-module   INSTALLER 'qml6-module-qtcore is not installed' m_no_qtcore image
m_no_wordlist()    { rm -rf "$M/var/cache/cracklib"; }
m_empty_wordlist() { : > "$M/var/cache/cracklib/cracklib_dict.pwd"; }
m_weak_allowed()   { sed -i 's/^allowWeakPasswords:.*/allowWeakPasswords: true/' "$M/etc/calamares/modules/users.conf"; }
m_weak_default()   { sed -i 's/^allowWeakPasswordsDefault:.*/allowWeakPasswordsDefault: true/' "$M/etc/calamares/modules/users.conf"; }
m_no_dictcheck()   { sed -i 's/^\( *\)- minclass=0/\1- minclass=0\n\1- dictcheck=0/' "$M/etc/calamares/modules/users.conf"; }
m_no_installer()   { rm -rf "$M/etc/calamares"; }
check_has image-installer-look "$OUT" '^PASS +INSTALLER +the installer.s names and pictures are complete \(personal-os\)$'
check_has image-installer-no-links "$OUT" '^PASS +INSTALLER +the installer.s first page has no link buttons$'
m_no_logo()        { rm -f "$M/etc/calamares/branding/personal-os/logo.png"; }
m_empty_slide()    { : > "$M/etc/calamares/branding/personal-os/show.qml"; }
m_other_brand()    { sed -i 's/^branding:.*/branding: debian/' "$M/etc/calamares/settings.conf"; }
m_no_brand()       { sed -i '/^branding:/d' "$M/etc/calamares/settings.conf"; }
m_link_button()    { sed -i 's/^showSupportUrl:.*/showSupportUrl: true/' "$M/etc/calamares/modules/welcome.conf"; }
mutated installer-picture-missing   INSTALLER 'cannot start, its look \(personal-os\) lacks: logo.png$' m_no_logo image
mutated installer-slideshow-empty   INSTALLER 'cannot start, its look \(personal-os\) lacks: show.qml$' m_empty_slide image
mutated installer-look-not-there    INSTALLER 'cannot start, its look \(debian\) lacks: branding.desc$' m_other_brand image
mutated installer-look-not-named    INSTALLER 'cannot start, its look \(not named\) lacks: branding.desc$' m_no_brand image
mutated installer-link-button       INSTALLER 'first page has link buttons' m_link_button image
mutated installer-no-word-list    INSTALLER 'would refuse every password' m_no_wordlist image
mutated installer-empty-word-list INSTALLER 'would refuse every password' m_empty_wordlist image
mutated installer-weak-allowed    INSTALLER 'accepts weak passwords' m_weak_allowed image
mutated installer-weak-by-default INSTALLER 'accepts weak passwords' m_weak_default image
warned  installer-no-dictcheck    INSTALLER 'does not compare new passwords with a word list' m_no_dictcheck image
rm -rf "$T/m"; cp -R "$IMG" "$T/m"; chmod -R u+rwX "$T/m"; M=$T/m; m_no_installer
run_audit --profile image --root "$T/m"
check_has installer-absent-skips "$OUT" '^SKIP +INSTALLER +no installer settings here'
check installer-absent-exit 0 "$RC"
run_audit --profile overlay --root "$ALL"
check_has installer-overlay-skips-word-list "$OUT" '^SKIP +INSTALLER +the installer.s word list is not checked in the overlay profile'
check_has installer-overlay-skips-tools "$OUT" '^SKIP +INSTALLER +the installer.s tools are not checked in the overlay profile'
check_has installer-overlay-skips-look "$OUT" '^SKIP +INSTALLER +the installer.s look and first page are not checked here'
for p in e2fsprogs fdisk initramfs-tools dosfstools rsync squashfs-tools cracklib-runtime qml6-module-qtquick qml6-module-qtquick-window; do
  check "installer-package-listed-$p" 1 "$(grep -cx "$p" "$REPO"/image/config/package-lists/personal-os.list.chroot)"
done
check_has installer-overlay-strong-passwords "$OUT" '^PASS +INSTALLER +the installer refuses weak passwords'

# accounts
m_root_unlocked() { sed -i 's/^root:!:/root:$6$abc$def:/' "$M/etc/shadow"; }
m_root_empty()    { sed -i 's/^root:!:/root::/' "$M/etc/shadow"; }
m_root_star()     { sed -i 's/^root:!:/root:*:/' "$M/etc/shadow"; }
m_extra_root()    { echo 'toor:x:0:0::/root:/bin/sh' >> "$M/etc/passwd"; echo 'toor:!:19000:0:99999:7:::' >> "$M/etc/shadow"; }
m_user_nopw()     { sed -i 's/^alice:[^:]*:/alice::/' "$M/etc/shadow"; }
m_no_shadow()     { rm -f "$M/etc/shadow"; }
mutated accounts-root-unlocked ACCOUNTS 'root has a password' m_root_unlocked image
mutated accounts-root-empty    ACCOUNTS 'root has an empty password' m_root_empty image
mutated accounts-second-root   ACCOUNTS 'toor has user id 0' m_extra_root image
mutated accounts-empty-password ACCOUNTS 'alice has an empty password' m_user_nopw image
clean   accounts-root-star-ok  m_root_star image
rm -rf "$T/m"; cp -R "$IMG" "$T/m"; chmod -R u+rwX "$T/m"; M=$T/m; m_no_shadow
run_audit --profile image --root "$T/m"
check_has accounts-no-shadow-skips "$OUT" '^SKIP +ACCOUNTS '

# packages
m_pkg_ssh()     { printf 'Package: openssh-server\nStatus: install ok installed\nVersion: 1\n\n' >> "$M/var/lib/dpkg/status"; }
m_pkg_cups()    { printf 'Package: cups\nStatus: install ok installed\nVersion: 1\n\n' >> "$M/var/lib/dpkg/status"; }
m_pkg_apparmor_gone() {
  # shellcheck disable=SC2046,SC2086
  mkstatus "$M/var/lib/dpkg/status" $(printf '%s\n' $REQUIRED | grep -vx apparmor)
}
m_pkg_ssh_removed() { printf 'Package: openssh-server\nStatus: deinstall ok config-files\nVersion: 1\n\n' >> "$M/var/lib/dpkg/status"; }
m_pkg_apparmor_halfway() {
  sed -i '/^Package: apparmor$/{n;s/install ok installed/install ok half-configured/}' "$M/var/lib/dpkg/status"
}
m_pkg_lookalike() { printf 'Package: openssh-server-extras\nStatus: install ok installed\nVersion: 1\n\n' >> "$M/var/lib/dpkg/status"; }
mutated packages-ssh-installed     PACKAGES 'openssh-server is installed' m_pkg_ssh image
mutated packages-cups-installed    PACKAGES 'cups is installed' m_pkg_cups image
mutated packages-apparmor-missing  PACKAGES 'apparmor is not installed' m_pkg_apparmor_gone image
mutated packages-half-configured   PACKAGES 'apparmor is not installed' m_pkg_apparmor_halfway image
clean   packages-removed-ssh-ok    m_pkg_ssh_removed image
clean   packages-lookalike-name-ok m_pkg_lookalike image

# services
W=etc/systemd/system/multi-user.target.wants
m_svc_ssh()     { : > "$M/$W/ssh.service"; }
m_svc_avahi()   { : > "$M/$W/avahi-daemon.service"; }
m_svc_nft_gone(){ rm -f "$M/$W/nftables.service"; }
m_svc_aa_gone() { rm -f "$M/$W/apparmor.service"; }
mutated services-ssh-enabled   SERVICES 'ssh.service is enabled' m_svc_ssh image
mutated services-avahi-enabled SERVICES 'avahi-daemon.service is enabled' m_svc_avahi image
mutated services-nftables-off  SERVICES 'nftables.service is not enabled' m_svc_nft_gone image
mutated services-apparmor-off  SERVICES 'apparmor.service is not enabled' m_svc_aa_gone image
# A masked unit never starts, even when a "wants" link is still there.
m_svc_nft_masked() { ln -sf /dev/null "$M/etc/systemd/system/nftables.service"; }
m_svc_ssh_masked() { : > "$M/$W/ssh.service"; ln -sf /dev/null "$M/etc/systemd/system/ssh.service"; }
# A unit file that merely lies in /etc/systemd/system is not switched on.
m_svc_file_only() { rm -f "$M/$W/earlyoom.service"; : > "$M/etc/systemd/system/earlyoom.service"; }
m_svc_requires()  { rm -f "$M/$W/earlyoom.service"; mkdir -p "$M/etc/systemd/system/basic.target.requires"; : > "$M/etc/systemd/system/basic.target.requires/earlyoom.service"; }
mutated services-nftables-masked SERVICES 'nftables.service is not enabled' m_svc_nft_masked image
mutated services-file-not-enabled SERVICES 'earlyoom.service is not enabled' m_svc_file_only image
clean   services-ssh-masked-ok   m_svc_ssh_masked image
clean   services-requires-link-ok m_svc_requires image

# the update timers, Ctrl+Alt+Delete, the password file, sudo's main file
m_tmr_gone()      { rm -f "$M/etc/systemd/system/timers.target.wants/apt-daily-upgrade.timer"; }
m_tmr_masked()    { ln -sf /dev/null "$M/etc/systemd/system/apt-daily.timer"; }
m_cad_unmasked()  { rm -f "$M/etc/systemd/system/ctrl-alt-del.target"; }
m_cad_other()     { rm -f "$M/etc/systemd/system/ctrl-alt-del.target"; ln -s /usr/lib/systemd/system/reboot.target "$M/etc/systemd/system/ctrl-alt-del.target"; }
m_shadow_open()   { chmod 0644 "$M/etc/shadow"; }
m_sudoers_noinc() { printf 'root ALL=(ALL:ALL) ALL\n' > "$M/etc/sudoers"; chmod 0440 "$M/etc/sudoers"; }
m_sudoers_oldinc(){ printf 'root ALL=(ALL:ALL) ALL\n#includedir /etc/sudoers.d\n' > "$M/etc/sudoers"; chmod 0440 "$M/etc/sudoers"; }
m_sudoers_loose() { chmod 0464 "$M/etc/sudoers"; }
m_img_polkit()    { printf 'polkit.addRule(function(action, subject) {\n  if (subject.isInGroup("sudo")) { return polkit.Result.YES; }\n});\n' > "$M/usr/share/polkit-1/rules.d/sudo_on_live.rules"; }
m_usr_world()     { mkdir -p "$M/usr/share/thing"; : > "$M/usr/share/thing/data"; chmod 0666 "$M/usr/share/thing/data"; }
mutated updates-timer-gone      UPDATES 'apt-daily-upgrade.timer is not switched on' m_tmr_gone image
mutated updates-timer-masked    UPDATES 'apt-daily.timer is not switched on' m_tmr_masked image
# the update program's own timer, and the person's switch for security updates
m_utmr_gone()     { rm -f "$M/etc/systemd/system/timers.target.wants/personal-os-update.timer"; }
m_utmr_masked()   { ln -sf /dev/null "$M/etc/systemd/system/personal-os-update.timer"; }
m_sec_off()       { printf 'APT::Periodic::Unattended-Upgrade "0";\n' > "$M/etc/apt/apt.conf.d/99personal-os-security"; }
m_sec_off_early() { printf 'APT::Periodic::Unattended-Upgrade "0";\n' > "$M/etc/apt/apt.conf.d/10early"; }
m_sec_off_dotted(){ printf 'APT::Periodic::Unattended-Upgrade "0";\n' > "$M/etc/apt/apt.conf.d/99personal-os-security.disabled"; }
mutated updates-own-timer-gone   UPDATES 'personal-os-update.timer is not switched on' m_utmr_gone image
mutated updates-own-timer-masked UPDATES 'personal-os-update.timer is not switched on' m_utmr_masked image
warned  updates-security-switched-off UPDATES 'security updates do not install by themselves' m_sec_off image
clean   updates-security-off-in-an-earlier-file-is-overridden m_sec_off_early image
clean   updates-security-off-in-a-file-apt-does-not-read m_sec_off_dotted image
# the source of Personal OS's own updates: its key is the system's own only with the pin that limits it
m_own_source() {
  mkdir -p "$M/etc/apt/sources.list.d" "$M/usr/share/keyrings"
  printf 'Types: deb\nURIs: https://example.invalid/updates/\nSuites: ./\nSigned-By: /usr/share/keyrings/personal-os-archive.asc\n' > "$M/etc/apt/sources.list.d/personal-os.sources"
  : > "$M/usr/share/keyrings/personal-os-archive.asc"
  chmod 0644 "$M/usr/share/keyrings/personal-os-archive.asc" "$M/etc/apt/sources.list.d/personal-os.sources"
}
m_own_source_nopin()    { m_own_source; rm -f "$M/etc/apt/preferences.d/personal-os"; }
m_own_source_openpin()  { m_own_source; sed -i 's/Pin-Priority: -1/Pin-Priority: 500/' "$M/etc/apt/preferences.d/personal-os"; }
m_own_source_nostar()   { m_own_source; sed -i '/^Package: \*$/,/^$/d' "$M/etc/apt/preferences.d/personal-os"; }
m_own_source_extra()    { m_own_source; printf '\nPackage: evil\nPin: release o=PersonalOS\nPin-Priority: 990\n' >> "$M/etc/apt/preferences.d/personal-os"; }
m_own_source_twice()    { m_own_source; printf '\nPackage: *\nPin: release o=PersonalOS\nPin-Priority: 990\n' > "$M/etc/apt/preferences.d/zz-more"; }
m_own_source_zero()     { m_own_source; sed -i 's/Pin-Priority: 990/Pin-Priority: 0/' "$M/etc/apt/preferences.d/personal-os"; }
m_other_source()        { mkdir -p "$M/etc/apt/sources.list.d"; printf 'Types: deb\nURIs: https://example.invalid/other/\nSuites: ./\nSigned-By: /usr/share/keyrings/someone-else.asc\n' > "$M/etc/apt/sources.list.d/other.sources"; }
clean   updates-own-source-with-its-pin-ok       m_own_source image
mutated updates-own-source-without-its-pin       APT 'not limited to the package personal-os' m_own_source_nopin image
mutated updates-own-source-with-an-open-pin      APT 'not limited to the package personal-os' m_own_source_openpin image
mutated updates-own-source-without-the-star-rule APT 'not limited to the package personal-os' m_own_source_nostar image
mutated updates-own-source-with-a-second-package APT 'not limited to the package personal-os' m_own_source_extra image
mutated updates-own-source-with-a-wider-rule     APT 'not limited to the package personal-os' m_own_source_twice image
mutated updates-own-source-with-no-way-in        APT 'not limited to the package personal-os' m_own_source_zero image
warned  updates-another-key-is-still-shown       APT 'signed by /usr/share/keyrings/someone-else.asc' m_other_source image
# who may change the settings of the update program and its saved status
m_upd_conf_open() { mkdir -p "$M/etc/personal-os"; [ -f "$M/etc/personal-os/update.conf" ] || printf 'MODE=notify\n' > "$M/etc/personal-os/update.conf"; chmod 0666 "$M/etc/personal-os/update.conf"; }
m_upd_status_open() { mkdir -p "$M/var/lib/personal-os/update"; printf 'ok=1\n' > "$M/var/lib/personal-os/update/status"; chmod 0666 "$M/var/lib/personal-os/update/status"; }
m_upd_key_open() { m_own_source; chmod 0666 "$M/usr/share/keyrings/personal-os-archive.asc"; }
mutated perms-update-settings-writable PERMS '/etc/personal-os/update.conf can be changed' m_upd_conf_open image
mutated perms-update-status-writable   PERMS '/var/lib/personal-os/update/status can be changed' m_upd_status_open image
mutated perms-update-key-writable      PERMS '/usr/share/keyrings/personal-os-archive.asc can be changed' m_upd_key_open image
mutated services-ctrl-alt-del   SERVICES 'Ctrl\+Alt\+Delete on a text console restarts' m_cad_unmasked image
mutated services-ctrl-alt-del-other-link SERVICES 'Ctrl\+Alt\+Delete on a text console restarts' m_cad_other image
mutated perms-shadow-readable   PERMS '/etc/shadow .* can be read by everyone' m_shadow_open image
mutated sudo-main-file-skips-folder SUDO 'does not read /etc/sudoers.d' m_sudoers_noinc image
clean   sudo-old-include-spelling-ok m_sudoers_oldinc image
mutated perms-sudo-main-file-writable PERMS '/etc/sudoers can be changed' m_sudoers_loose image
mutated polkit-live-rule-in-image POLKIT 'sudo_on_live.rules gives administrator rights' m_img_polkit image
mutated perms-world-writable-in-usr PERMS '/usr/share/thing/data can be changed by every user' m_usr_world image
if [ "$(id -u)" -eq 0 ] && id nobody >/dev/null 2>&1; then
  m_owner_other() { chown nobody "$M/usr/local/bin/open-app"; }
  mutated perms-launcher-not-roots PERMS '/usr/local/bin/open-app does not belong to the administrator' m_owner_other image
else
  echo "SKIP owner check: needs administrator rights to give a file to another user"
fi

# set-user-id programs
m_suid_odd()    { mkdir -p "$M/usr/bin"; : > "$M/usr/bin/oddtool"; chmod 4755 "$M/usr/bin/oddtool"; }
m_sgid_odd()    { mkdir -p "$M/usr/bin"; : > "$M/usr/bin/oddtool2"; chmod 2755 "$M/usr/bin/oddtool2"; }
m_suid_sudo()   { mkdir -p "$M/usr/bin"; : > "$M/usr/bin/sudo"; chmod 4755 "$M/usr/bin/sudo"; }
warned  suid-unknown-program  SUID 'usr/bin/oddtool runs with extra privileges' m_suid_odd image
warned  sgid-unknown-program  SUID 'usr/bin/oddtool2 runs with extra privileges' m_sgid_odd image
clean   suid-sudo-allowed     m_suid_sudo image
m_suid_chrome() { mkdir -p "$M/opt/google/chrome"; : > "$M/opt/google/chrome/chrome-sandbox"; chmod 4755 "$M/opt/google/chrome/chrome-sandbox"; }
m_suid_chrome_other() { mkdir -p "$M/opt/google/chrome"; : > "$M/opt/google/chrome/other"; chmod 4755 "$M/opt/google/chrome/other"; }
clean   suid-chrome-sandbox-allowed m_suid_chrome image
warned  suid-chrome-other-warns SUID 'opt/google/chrome/other runs with extra privileges' m_suid_chrome_other image

# sudo rules left over from the live session
m_live_sudo()   { printf 'user ALL=(ALL) NOPASSWD: ALL\n' > "$M/etc/sudoers.d/live"; }
warned  image-live-sudo-warns SUDO 'live allows sudo without a password' m_live_sudo image
warned  apt-http-in-image     APT 'plain http' m_apt_http image

# ---- 6. a made-up running system (fake sysctl, nft, ss, mokutil) --------------

LIVE=$T/live
FAKEBIN=$T/fakebin
mkdir -p "$FAKEBIN"
sed -e 's/#.*//' -e '/^[[:space:]]*$/d' "$IMG/$SYSCTL" > "$T/sysctl.values"

cat > "$FAKEBIN/sysctl" <<'EOF'
#!/bin/sh
# fake "sysctl -n KEY": values come from the file named in FAKE_SYSCTL_FILE
[ "$1" = -n ] && shift
awk -v k="$1" '{
  n = index($0, "="); key = substr($0, 1, n - 1); val = substr($0, n + 1)
  gsub(/^[ \t]+|[ \t]+$/, "", key); gsub(/^[ \t]+|[ \t]+$/, "", val)
  if (key == k) { print val; found = 1; exit }
} END { exit !found }' "$FAKE_SYSCTL_FILE"
EOF
cat > "$FAKEBIN/nft" <<'EOF'
#!/bin/sh
# fake "nft list table inet personal_os": prints the file named in FAKE_NFT_FILE
[ "$1 $2 $3 $4" = "list table inet personal_os" ] || exit 1
[ -f "$FAKE_NFT_FILE" ] || exit 1
cat "$FAKE_NFT_FILE"
EOF
cat > "$FAKEBIN/ss" <<'EOF'
#!/bin/sh
# fake "ss -H -tuln": prints the file named in FAKE_SS_FILE
cat "$FAKE_SS_FILE"
EOF
cat > "$FAKEBIN/mokutil" <<'EOF'
#!/bin/sh
# fake "mokutil --sb-state"
printf '%s\n' "$FAKE_SB_STATE"
EOF
chmod +x "$FAKEBIN"/*

mklive() {
  rm -rf "$LIVE"
  cp -R "$IMG" "$LIVE"
  chmod -R u+rwX "$LIVE"
  mkdir -p "$LIVE/proc" "$LIVE/sys/module/apparmor/parameters" "$LIVE/sys/firmware/efi" "$LIVE/sys/kernel/security"
  echo Y > "$LIVE/sys/module/apparmor/parameters/enabled"
  echo 'none [integrity] confidentiality' > "$LIVE/sys/kernel/security/lockdown"
  kp=$(sed -n 's/^KERNEL_PARAMS="\(.*\)"/\1/p' "$REPO/image/settings.sh")
  echo "BOOT_IMAGE=/live/vmlinuz boot=live components quiet $kp" > "$LIVE/proc/cmdline"
  cp "$T/sysctl.values" "$T/live.sysctl"
  cp "$IMG/etc/nftables.conf" "$T/live.nft"
  printf 'udp UNCONN 0 0 0.0.0.0:68 0.0.0.0:*\ntcp LISTEN 0 4096 127.0.0.1:631 0.0.0.0:*\ntcp LISTEN 0 4096 [::1]:631 [::]:*\n' > "$T/live.ss"
  FAKE_SB_STATE="SecureBoot enabled"
}

# run_live -> the audit's live profile against $LIVE with the fake commands
run_live() {
  OUT=$(PATH="$FAKEBIN:$PATH" PERSONAL_OS_AUDIT_RUNTIME=1 FAKE_SYSCTL_FILE="$T/live.sysctl" \
        FAKE_NFT_FILE="$T/live.nft" FAKE_SS_FILE="$T/live.ss" FAKE_SB_STATE="$FAKE_SB_STATE" \
        sh "$AUDIT" --profile live --root "$LIVE" 2>&1)
  RC=$?
}

mklive
run_live
check live-exit 0 "$RC"
check_has live-reads-kernel "$OUT" '^PASS +SYSCTL +kernel.kptr_restrict = 2'
check_has live-firewall-loaded "$OUT" '^PASS +FIREWALL +loaded: input chain drops by default'
check_has live-apparmor "$OUT" '^PASS +RUNTIME +AppArmor is active'
check_has live-secure-boot "$OUT" '^PASS +RUNTIME +Secure Boot is on'
check_has live-lockdown "$OUT" '^PASS +RUNTIME +kernel lockdown is on'
check_has live-cmdline "$OUT" '^PASS +BOOT +this system was started with slab_nomerge'
check_has live-nothing-listens "$OUT" '^PASS +LISTEN +nothing listens'
check_has live-summary "$OUT" '^summary: [0-9]+ passed, 0 failed, 0 warnings'

# without PERSONAL_OS_AUDIT_RUNTIME the audit must not ask the real kernel about a fake tree
OUT=$(PATH="$FAKEBIN:$PATH" FAKE_SYSCTL_FILE="$T/live.sysctl" FAKE_NFT_FILE="$T/live.nft" FAKE_SS_FILE="$T/live.ss" \
      FAKE_SB_STATE=x sh "$AUDIT" --profile live --root "$LIVE" 2>&1)
check_has live-fake-root-reads-files "$OUT" '^PASS +SYSCTL +kernel.kptr_restrict = 2'
check_lacks live-fake-root-no-kernel-ask "$OUT" 'running kernel'

# the running kernel disagrees with the files
mklive; sed -i 's/^kernel.kptr_restrict.*/kernel.kptr_restrict = 0/' "$T/live.sysctl"; run_live
check live-kernel-differs-exit 1 "$RC"
check_has live-kernel-differs "$OUT" '^FAIL +SYSCTL +kernel.kptr_restrict is 0, want ge 2 \(the running kernel\)'
mklive; sed -i '/^kernel.io_uring_disabled/d' "$T/live.sysctl"; run_live
check_has live-key-absent-skips "$OUT" '^SKIP +SYSCTL +kernel.io_uring_disabled is not present in this kernel'
check live-key-absent-exit 0 "$RC"

# the loaded firewall is open
mklive; sed -i '/chain input/,/}/ s/policy drop/policy accept/' "$T/live.nft"; run_live
check_has live-firewall-open "$OUT" '^FAIL +FIREWALL +loaded: input chain policy is .accept'
mklive; rm -f "$T/live.nft"; run_live
check_has live-firewall-unreadable "$OUT" '^WARN +FIREWALL +could not read the loaded firewall'

# started without the hardening words, or with one that switches protection off
mklive; sed -i 's/ slab_nomerge//' "$LIVE/proc/cmdline"; run_live
check_has live-cmdline-missing-word "$OUT" '^FAIL +BOOT +this system was started without slab_nomerge'
mklive; echo "boot=live nokaslr $(cat "$LIVE/proc/cmdline")" > "$LIVE/proc/cmdline"; run_live
check_has live-cmdline-forbidden "$OUT" '^FAIL +BOOT +the kernel command line contains nokaslr'

# AppArmor off, Secure Boot off or unreadable, lockdown off
mklive; echo N > "$LIVE/sys/module/apparmor/parameters/enabled"; run_live
check_has live-apparmor-off "$OUT" '^FAIL +RUNTIME +AppArmor is not active'
mklive; FAKE_SB_STATE="SecureBoot disabled"; run_live
check_has live-secure-boot-off "$OUT" '^WARN +RUNTIME +Secure Boot is off'
check live-secure-boot-off-exit 0 "$RC"
mklive; FAKE_SB_STATE="EFI variables are not supported on this system"; run_live
check_has live-secure-boot-unknown "$OUT" '^SKIP +RUNTIME +could not read the Secure Boot state'
mklive; rmdir "$LIVE/sys/firmware/efi"; run_live
check_has live-bios-boot "$OUT" '^SKIP +RUNTIME +started in old BIOS mode'
mklive; echo '[none] integrity confidentiality' > "$LIVE/sys/kernel/security/lockdown"; run_live
check_has live-lockdown-off "$OUT" '^WARN +RUNTIME +kernel lockdown is off'

# something listens on the network
mklive; printf 'tcp LISTEN 0 128 0.0.0.0:22 0.0.0.0:*\n' >> "$T/live.ss"; run_live
check_has live-listener "$OUT" '^WARN +LISTEN +something is listening on tcp 0.0.0.0:22'
check live-listener-exit 0 "$RC"
mklive; printf 'udp UNCONN 0 0 [::]:546 [::]:*\ntcp LISTEN 0 128 [::]:8080 [::]:*\n' >> "$T/live.ss"; run_live
check_has live-listener-v6 "$OUT" '^WARN +LISTEN +something is listening on tcp \[::\]:8080'
check_lacks live-dhcp-ignored "$OUT" 'on udp .*:546'

# the live session's passwordless sudo is explained, not alarming
mklive; printf 'user ALL=(ALL) NOPASSWD: ALL\n' > "$LIVE/etc/sudoers.d/live"; run_live
check_has live-session-sudo "$OUT" '^WARN +SUDO +the live session lets its user use sudo without a password; an installed system does not get this rule'
check live-session-sudo-exit 0 "$RC"

# The live session's "everything without a password" rules are expected there
# and are a failure anywhere else.
LIVERULE='polkit.addRule(function(action, subject) {\n  if (subject.local && subject.active && subject.user === "user" && subject.isInGroup("sudo")) {\n    return polkit.Result.YES;\n  }\n});\n'
mklive; printf '%b' "$LIVERULE" > "$LIVE/usr/share/polkit-1/rules.d/sudo_on_live.rules"; run_live
check_has live-session-polkit "$OUT" '^WARN +POLKIT +the live session lets its user do anything as administrator without a password'
check live-session-polkit-exit 0 "$RC"
check_has live-session-disk-skipped "$OUT" '^SKIP +DISK +live session'
mkinstalled() { # a running system that was installed: no boot=live, root on a disk
  mklive
  sed -i 's/ boot=live components//; s#/live/vmlinuz#/boot/vmlinuz#' "$LIVE/proc/cmdline"
  printf 'sysfs /sys sysfs rw 0 0\n/dev/sda2 / ext4 rw,noatime 0 0\n' > "$LIVE/proc/mounts"
}
mkinstalled; run_live
check installed-clean-exit 0 "$RC"
check_has installed-disk-not-encrypted "$OUT" '^WARN +DISK +the system disk is not encrypted'
mkinstalled; printf 'user ALL=(ALL) NOPASSWD: ALL\n' > "$LIVE/etc/sudoers.d/live"; run_live
check_has installed-live-sudo-left-over "$OUT" '^FAIL +SUDO +the live session.s rule for sudo without a password is still here'
check installed-live-sudo-left-over-exit 1 "$RC"
mkinstalled; printf '%b' "$LIVERULE" > "$LIVE/usr/share/polkit-1/rules.d/sudo_on_live.rules"; run_live
check_has installed-live-polkit-left-over "$OUT" '^FAIL +POLKIT +/usr/share/polkit-1/rules.d/sudo_on_live.rules gives administrator rights'
check installed-live-polkit-left-over-exit 1 "$RC"
# disk encryption as the kernel reports it
dm() { # NUMBER NAME UUID [SLAVE-NUMBER]
  mkdir -p "$LIVE/sys/block/dm-$1/dm" "$LIVE/sys/block/dm-$1/slaves"
  echo "$2" > "$LIVE/sys/block/dm-$1/dm/name"; echo "$3" > "$LIVE/sys/block/dm-$1/dm/uuid"
  [ -z "${4:-}" ] || ln -s "../../dm-$4" "$LIVE/sys/block/dm-$1/slaves/dm-$4"
}
mkinstalled; printf '/dev/mapper/luks-1234 / ext4 rw 0 0\n' > "$LIVE/proc/mounts"; dm 0 luks-1234 CRYPT-LUKS2-abcdef-luks-1234; run_live
check_has installed-disk-encrypted "$OUT" '^PASS +DISK +the system disk is encrypted'
mkinstalled; printf '/dev/mapper/vg-root / ext4 rw 0 0\n' > "$LIVE/proc/mounts"; dm 0 cryptpv CRYPT-LUKS2-abcdef-cryptpv; dm 1 vg-root LVM-xyz 0; run_live
check_has installed-disk-encrypted-under-lvm "$OUT" '^PASS +DISK +the system disk is encrypted'
mkinstalled; printf '/dev/mapper/vg-root / ext4 rw 0 0\n' > "$LIVE/proc/mounts"; dm 0 vg-root LVM-xyz; dm 1 other CRYPT-LUKS2-zzz-other; run_live
check_has installed-disk-lvm-without-encryption "$OUT" '^WARN +DISK +the system disk is not encrypted'
mkinstalled; rm -f "$LIVE/proc/mounts"; run_live
check_has installed-disk-unknown "$OUT" '^SKIP +DISK +could not tell'

# smoke test on the machine running the tests: it is not Personal OS, so FAILs are
# expected, but the tool must finish, print a summary and exit with 0 or 1
OUT=$(sh "$AUDIT" --profile live 2>&1)
rc=$?
check smoke-exit-code "ok" "$([ "$rc" -eq 0 ] || [ "$rc" -eq 1 ] && echo ok || echo "bad: $rc")"
check_has smoke-summary "$OUT" '^summary: [0-9]+ passed, [0-9]+ failed, [0-9]+ warnings, [0-9]+ skipped'

# ---- 7. first boot after installing ------------------------------------------

mkfirst() { # DIR
  rm -rf "$1"
  mkdir -p "$1/etc/sudoers.d" "$1/etc/systemd/system/getty@tty1.service.d" "$1/etc/live" "$1/var/lib" "$1/var/log"
  printf 'user ALL=(ALL) NOPASSWD: ALL\n' > "$1/etc/sudoers.d/live"
  # live-config's own file goes; an automatic login somebody set up by hand stays
  printf '[Service]\nExecStart=\nExecStart=-/sbin/agetty --autologin user --noclear %%I $TERM\n' > "$1/etc/systemd/system/getty@tty1.service.d/live-config_autologin.conf"
  mkdir -p "$1/etc/systemd/system/getty@.service.d"
  cp "$1/etc/systemd/system/getty@tty1.service.d/live-config_autologin.conf" "$1/etc/systemd/system/getty@.service.d/live-config_autologin.conf"
  printf '[Service]\nExecStart=\nExecStart=-/sbin/agetty --autologin alice --noclear %%I $TERM\n' > "$1/etc/systemd/system/getty@tty1.service.d/autologin.conf"
  # the live session's "everything without a password" rule (polkit)
  mkdir -p "$1/usr/share/polkit-1/rules.d" "$1/etc/polkit-1/rules.d"
  echo 'polkit.addRule(function(a, s) { return polkit.Result.YES; });' > "$1/usr/share/polkit-1/rules.d/sudo_on_live.rules"
  cp "$1/usr/share/polkit-1/rules.d/sudo_on_live.rules" "$1/etc/polkit-1/rules.d/sudo_on_live.rules"
  echo '// another rule' > "$1/usr/share/polkit-1/rules.d/50-default.rules"
  # the installer's entries, which only work in the live session
  mkdir -p "$1/usr/share/applications" "$1/usr/local/bin" "$1/etc/skel/.config/labwc" "$1/home/alice/.config/labwc" "$1/home/bob/.config/labwc"
  : > "$1/usr/share/applications/personal-os-install.desktop"; : > "$1/usr/share/applications/other.desktop"
  : > "$1/usr/local/bin/personal-os-install"; : > "$1/usr/local/bin/open-app"
  cp "$ALL/etc/skel/.config/labwc/menu.xml" "$1/etc/skel/.config/labwc/menu.xml"
  cp "$ALL/etc/skel/.config/labwc/menu.xml" "$1/home/alice/.config/labwc/menu.xml"
  chmod 0600 "$1/home/alice/.config/labwc/menu.xml"
  printf '<openbox_menu><menu id="root-menu"><item label="Mine"><action name="Exit" /></item></menu></openbox_menu>\n' > "$1/home/bob/.config/labwc/menu.xml"
  printf '[Service]\nEnvironment=KEEP=me\n' > "$1/etc/systemd/system/getty@tty1.service.d/other.conf"
  # what this image added for the installer (the installer's own package is gone by now)
  mkdir -p "$1/etc/calamares/branding/personal-os" "$1/etc/calamares/modules" "$1/usr/share/calamares/helpers" "$1/usr/lib/calamares/modules/personal-os-disk" "$1/usr/local/share/applications" "$1/usr/bin"
  : > "$1/etc/calamares/modules/users.conf"; : > "$1/etc/calamares/branding/personal-os/logo.png"
  : > "$1/usr/lib/calamares/modules/personal-os-disk/main.py"
  : > "$1/usr/share/calamares/helpers/calamares-sources-final"
  : > "$1/usr/local/share/applications/calamares-install-debian.desktop"; : > "$1/usr/local/share/applications/foot.desktop"
  echo "LIVE_USERNAME=user" > "$1/etc/live/config.conf"
  printf 'root:x:0:0:root:/root:/bin/sh\nalice:x:1000:1000::/home/alice:/bin/sh\nsvc:x:999:999::/:/usr/sbin/nologin\n' > "$1/etc/passwd"
  printf 'root:$6$abc$def:19000:0:99999:7:::\nalice:$6$x$y:19000:0:99999:7:::\nsvc:!:19000::::::\n' > "$1/etc/shadow"
  printf 'root:x:0:\nsudo:x:27:alice\n' > "$1/etc/group"
  chmod 0640 "$1/etc/shadow"
}

F=$T/first
mkfirst "$F"
out=$(PERSONAL_OS_AUDIT="$AUDIT" sh "$FIRST" --root "$F" 2>&1); rc=$?
check first-exit 0 "$rc"
check first-live-sudo-removed no "$([ -e "$F/etc/sudoers.d/live" ] && echo yes || echo no)"
check first-autologin-removed "no no" "$([ -e "$F/etc/systemd/system/getty@tty1.service.d/live-config_autologin.conf" ] && echo yes || echo no) $([ -e "$F/etc/systemd/system/getty@.service.d/live-config_autologin.conf" ] && echo yes || echo no)"
check first-live-polkit-rule-removed "no no" "$([ -e "$F/usr/share/polkit-1/rules.d/sudo_on_live.rules" ] && echo yes || echo no) $([ -e "$F/etc/polkit-1/rules.d/sudo_on_live.rules" ] && echo yes || echo no)"
check first-other-polkit-rule-kept yes "$([ -e "$F/usr/share/polkit-1/rules.d/50-default.rules" ] && echo yes || echo no)"
check first-own-autologin-kept yes "$([ -e "$F/etc/systemd/system/getty@tty1.service.d/autologin.conf" ] && echo yes || echo no)"
check first-installer-entries-removed "no no" "$([ -e "$F/usr/share/applications/personal-os-install.desktop" ] && echo yes || echo no) $([ -e "$F/usr/local/bin/personal-os-install" ] && echo yes || echo no)"
check first-other-programs-kept "yes yes" "$([ -e "$F/usr/share/applications/other.desktop" ] && echo yes || echo no) $([ -e "$F/usr/local/bin/open-app" ] && echo yes || echo no)"
check first-installer-settings-removed "no no no no" "$([ -e "$F/etc/calamares" ] && echo yes || echo no) $([ -e "$F/usr/share/calamares" ] && echo yes || echo no) $([ -e "$F/usr/lib/calamares" ] && echo yes || echo no) $([ -e "$F/usr/local/share/applications/calamares-install-debian.desktop" ] && echo yes || echo no)"
check first-other-launcher-entries-kept yes "$([ -e "$F/usr/local/share/applications/foot.desktop" ] && echo yes || echo no)"
check_has first-says-installer-settings "$out" 'removed /etc/calamares$'
check_has first-says-installer-disk-step "$out" 'removed /usr/lib/calamares$'
# ... but while the installer itself is still there, its settings stay with it
mkfirst "$T/first-kept"; : > "$T/first-kept/usr/bin/calamares"
PERSONAL_OS_AUDIT="$AUDIT" sh "$FIRST" --root "$T/first-kept" >/dev/null 2>&1
check first-installer-settings-kept-with-installer "yes yes yes" "$([ -e "$T/first-kept/etc/calamares/modules/users.conf" ] && echo yes || echo no) $([ -e "$T/first-kept/usr/share/calamares/helpers/calamares-sources-final" ] && echo yes || echo no) $([ -e "$T/first-kept/usr/lib/calamares/modules/personal-os-disk/main.py" ] && echo yes || echo no)"
for m in "$F/etc/skel/.config/labwc/menu.xml" "$F/home/alice/.config/labwc/menu.xml"; do
  check "first-menu-installer-gone-$(basename "$(dirname "$(dirname "$(dirname "$m")")")")" 0 "$(grep -c 'Install Personal OS\|personal-os-install' "$m")"
  check "first-menu-rest-kept-$(basename "$(dirname "$(dirname "$(dirname "$m")")")")" "6 0" "$(grep -c '<item ' "$m") $(grep -c '<separator' "$m")"
  if command -v xmllint >/dev/null 2>&1; then
    check "first-menu-still-xml-$(basename "$(dirname "$(dirname "$(dirname "$m")")")")" "" "$(xmllint --noout "$m" 2>&1 | head -n 2)"
  fi
done
check first-menu-keeps-permissions 600 "$(stat -c %a "$F/home/alice/.config/labwc/menu.xml")"
# The menu an installed system has after its first start is exactly the one in the package (the entry for the
# installer is not in the package), so that an update finds nothing of the user's in it and replaces it, and
# does not leave a "kept" copy beside it (the first cloud build with updates found one).
check first-menu-is-the-packages-menu same "$(cmp -s "$F/etc/skel/.config/labwc/menu.xml" "$OV/etc/skel/.config/labwc/menu.xml" && echo same || echo different)"
check first-menu-of-an-account-is-the-packages-menu same "$(cmp -s "$F/home/alice/.config/labwc/menu.xml" "$OV/etc/skel/.config/labwc/menu.xml" && echo same || echo different)"
# ... and everything the build keeps out of the package is taken away by it
mkfirst "$T/first-list"
LIVELIST=$(grep -v '^#' "$REPO/image/live-only.list" | grep -v '^$')
for p in $LIVELIST; do
  mkdir -p "$T/first-list/$(dirname "$p")"
  [ -e "$T/first-list/$p" ] || : > "$T/first-list/$p"
done
PERSONAL_OS_AUDIT="$AUDIT" sh "$FIRST" --root "$T/first-list" >/dev/null 2>&1
check first-takes-away-everything-live-only "" "$(for p in $LIVELIST; do [ -e "$T/first-list/$p" ] && echo "$p"; done)"
check first-own-menu-untouched 1 "$(grep -c 'label="Mine"' "$F/home/bob/.config/labwc/menu.xml")"
check first-no-temp-files "" "$(find "$F" -name '*personal-os-tmp*' | head -n 1)"
check first-other-dropin-kept yes "$([ -e "$F/etc/systemd/system/getty@tty1.service.d/other.conf" ] && echo yes || echo no)"
check first-live-folder-removed no "$([ -e "$F/etc/live" ] && echo yes || echo no)"
check first-root-locked '!$6$abc$def' "$(awk -F: '$1 == "root" { print $2 }' "$F/etc/shadow")"
check first-user-untouched '$6$x$y' "$(awk -F: '$1 == "alice" { print $2 }' "$F/etc/shadow")"
check first-marker yes "$([ -s "$F/var/lib/personal-os/firstboot-done" ] && echo yes || echo no)"
check_has first-log-written "$(cat "$F/var/log/personal-os-audit.log" 2>/dev/null)" '^summary: '
check_has first-says-locked "$out" 'locked the root password'

# running it again changes nothing more
sh "$FIRST" --root "$F" >/dev/null 2>&1
check first-second-run-exit 0 "$?"
check first-root-locked-once '!$6$abc$def' "$(awk -F: '$1 == "root" { print $2 }' "$F/etc/shadow")"
out=$(PERSONAL_OS_AUDIT="$AUDIT" sh "$FIRST" --root "$F" 2>&1)
check_has first-already-locked "$out" 'already locked'

# nobody can use sudo yet: root must stay usable
mkfirst "$F"; printf 'root:x:0:\nsudo:x:27:\n' > "$F/etc/group"
out=$(sh "$FIRST" --root "$F" 2>&1)
check first-no-admin-root-kept '$6$abc$def' "$(awk -F: '$1 == "root" { print $2 }' "$F/etc/shadow")"
check_has first-no-admin-says "$out" 'no regular user can use sudo yet'
# a system account in the sudo group does not count as a person
mkfirst "$F"; printf 'root:x:0:\nsudo:x:27:svc\n' > "$F/etc/group"
sh "$FIRST" --root "$F" >/dev/null 2>&1
check first-system-account-not-admin '$6$abc$def' "$(awk -F: '$1 == "root" { print $2 }' "$F/etc/shadow")"
# a sudo member who is not in passwd does not count either
mkfirst "$F"; printf 'root:x:0:\nsudo:x:27:ghost\n' > "$F/etc/group"
sh "$FIRST" --root "$F" >/dev/null 2>&1
check first-ghost-not-admin '$6$abc$def' "$(awk -F: '$1 == "root" { print $2 }' "$F/etc/shadow")"
# several members, one real
mkfirst "$F"; printf 'root:x:0:\nsudo:x:27:svc,alice\n' > "$F/etc/group"
sh "$FIRST" --root "$F" >/dev/null 2>&1
check first-second-member-counts '!$6$abc$def' "$(awk -F: '$1 == "root" { print $2 }' "$F/etc/shadow")"
# an empty root password gets locked too
mkfirst "$F"; sed -i 's/^root:[^:]*:/root::/' "$F/etc/shadow"
sh "$FIRST" --root "$F" >/dev/null 2>&1
check first-empty-root-locked '!' "$(awk -F: '$1 == "root" { print $2 }' "$F/etc/shadow")"

# the audit tool is missing: still finishes and says so
mkfirst "$F"
out=$(PERSONAL_OS_AUDIT="$T/no-such-audit" sh "$FIRST" --root "$F" 2>&1); rc=$?
check first-no-audit-exit 0 "$rc"
check_has first-no-audit-says "$out" 'audit tool was not found'
check first-no-audit-marker yes "$([ -s "$F/var/lib/personal-os/firstboot-done" ] && echo yes || echo no)"

sh "$FIRST" --root >/dev/null 2>&1
check first-root-needs-value 2 "$?"
sh "$FIRST" --nope >/dev/null 2>&1
check first-unknown-option 2 "$?"
sh "$FIRST" -h >/dev/null 2>&1

# ---- the name in the computer's own start-up list (UEFI) -----------------------------
# Stand-ins: efibootmgr keeps its entries in a file; findmnt and lsblk say where the
# system partition is; /sys/class/block/vda1/partition says which one it is.
EFI=$T/efi
mkdir -p "$EFI/bin" "$EFI/sys/vda1" "$EFI/uefi"
cat > "$EFI/bin/efibootmgr" <<'STANDIN'
#!/bin/sh
# state file: ID<TAB>LABEL<TAB>WHERE ; calls are written to $EFI_CALLS
S=$EFI_STATE
echo "$*" >> "$EFI_CALLS"
case "$1" in
  -v) i=0
      while IFS="$(printf '\t')" read -r id label where; do
        printf 'Boot%s* %s\t%s\n' "$id" "$label" "$where"
      done < "$S"
      echo "BootCurrent: 0001" ;;
  -c) [ -z "${EFI_FAIL_CREATE:-}" ] || exit 1
      d=; p=; L=; l=
      shift
      while [ $# -gt 0 ]; do case $1 in -d) d=$2; shift ;; -p) p=$2; shift ;; -L) L=$2; shift ;; -l) l=$2; shift ;; esac; shift; done
      [ -z "${EFI_WRONG_LABEL:-}" ] || L="something else"
      printf '0009\t%s\tHD(%s,GPT,GUID1,0x800,0x100000)/File(%s)\n' "$L" "$p" "$l" >> "$S" ;;
  -B) [ -z "${EFI_FAIL_DELETE:-}" ] || exit 1
      awk -F'\t' -v i="$3" '$1 != i' "$S" > "$S.new" && mv "$S.new" "$S" ;;
esac
exit 0
STANDIN
cat > "$EFI/bin/findmnt" <<'STANDIN'
#!/bin/sh
[ -z "${EFI_NO_ESP:-}" ] || exit 1
echo /dev/vda1
STANDIN
cat > "$EFI/bin/lsblk" <<'STANDIN'
#!/bin/sh
echo vda
STANDIN
chmod 0755 "$EFI/bin/"*
efi_run() { # runs the first-boot step against the stand-ins; STATE is given as text
  : > "$EFI/calls"
  printf '%b' "$1" > "$EFI/state"
  printf '1\n' > "$EFI/sys/vda1/partition"
  rm -rf "$T/first-efi"; mkfirst "$T/first-efi"
  EFI_STATE="$EFI/state" EFI_CALLS="$EFI/calls" PATH="$EFI/bin:$PATH" \
    PERSONAL_OS_EFIBOOTMGR="$EFI/bin/efibootmgr" PERSONAL_OS_EFI_DIR="${2:-$EFI/uefi}" \
    PERSONAL_OS_SYS_BLOCK="$EFI/sys" PERSONAL_OS_AUDIT="$AUDIT" \
    sh "$FIRST" --root "$T/first-efi" 2>&1
}
OLD='0001\tdebian\tHD(1,GPT,GUID1,0x800,0x100000)/File(\\EFI\\debian\\shimx64.efi)\n0002\tUEFI Other\tPciRoot(0x0)/Pci(0x1,0x0)\n'
out=$(efi_run "$OLD"); rc=$?
check efi-exit 0 "$rc"
check_has efi-says-renamed "$out" 'start-up list: entry 0001 renamed to Personal OS \(new entry 0009\)'
check efi-new-entry-made "Personal OS" "$(awk -F'\t' '$1 == "0009" { print $2 }' "$EFI/state")"
check efi-new-entry-same-place "$(awk -F'\t' '$1 == "0001" { print $3 }' <<EOF2
$(printf '%b' "$OLD")
EOF2
)" "$(awk -F'\t' '$1 == "0009" { print $3 }' "$EFI/state")"
check efi-old-entry-gone "" "$(awk -F'\t' '$1 == "0001"' "$EFI/state")"
check efi-other-entry-kept "UEFI Other" "$(awk -F'\t' '$1 == "0002" { print $2 }' "$EFI/state")"
check_has efi-create-call "$(cat "$EFI/calls")" '^-c -d /dev/vda -p 1 -L Personal OS -l \\EFI\\debian\\shimx64\.efi$'
check_has efi-delete-call "$(cat "$EFI/calls")" '^-B -b 0001$'
# again: nothing to do, nothing made
cp "$EFI/state" "$EFI/state.after"
out=$(efi_run "$(sed 's/$/\\n/' "$EFI/state.after" | tr -d '\n')"); rc=$?
check efi-second-run-exit 0 "$rc"
check efi-second-run-makes-nothing "" "$(grep -E '^-[cB]' "$EFI/calls")"
# no "debian" entry at all
out=$(efi_run '0002\tUEFI Other\tPciRoot(0x0)/Pci(0x1,0x0)\n')
check efi-none-makes-nothing "" "$(grep -E '^-[cB]' "$EFI/calls")"
# the new entry could not be made: the old one stays
out=$(EFI_FAIL_CREATE=1 efi_run "$OLD")
check_has efi-create-fails-says "$out" 'the new entry could not be made; left as it is'
check efi-create-fails-keeps-old "debian" "$(awk -F'\t' '$1 == "0001" { print $2 }' "$EFI/state")"
check efi-create-fails-no-delete "" "$(grep -E '^-B' "$EFI/calls")"
# the new entry is not what was meant: the old one stays
out=$(EFI_WRONG_LABEL=1 efi_run "$OLD")
check_has efi-wrong-says "$out" 'the new entry is not what was meant; the old one is kept'
check efi-wrong-keeps-old "debian" "$(awk -F'\t' '$1 == "0001" { print $2 }' "$EFI/state")"
check efi-wrong-no-delete "" "$(grep -E '^-B' "$EFI/calls")"
# the partition is not the one named
printf '2\n' > "$EFI/sys/vda1/partition"
out=$(: > "$EFI/calls"; printf '%b' "$OLD" > "$EFI/state"; rm -rf "$T/first-efi"; mkfirst "$T/first-efi"
  EFI_STATE="$EFI/state" EFI_CALLS="$EFI/calls" PATH="$EFI/bin:$PATH" PERSONAL_OS_EFIBOOTMGR="$EFI/bin/efibootmgr" \
  PERSONAL_OS_EFI_DIR="$EFI/uefi" PERSONAL_OS_SYS_BLOCK="$EFI/sys" PERSONAL_OS_AUDIT="$AUDIT" sh "$FIRST" --root "$T/first-efi" 2>&1)
check_has efi-other-partition-says "$out" 'is not the one the entry names; left as it is'
check efi-other-partition-makes-nothing "" "$(grep -E '^-[cB]' "$EFI/calls")"
# the system partition is not mounted
out=$(EFI_NO_ESP=1 efi_run "$OLD")
check_has efi-not-mounted-says "$out" '/boot/efi is not mounted; left as it is'
check efi-not-mounted-makes-nothing "" "$(grep -E '^-[cB]' "$EFI/calls")"
# an entry that names no loader file
out=$(efi_run '0001\tdebian\tPciRoot(0x0)/Pci(0x1,0x0)\n')
check_has efi-no-loader-says "$out" 'does not name a loader file and a partition; left as it is'
# not a UEFI start
out=$(efi_run "$OLD" "$EFI/not-there")
check efi-bios-makes-nothing "" "$(grep -E '^-[cB]|^-v' "$EFI/calls")"
# two old entries: both go, one new one is made
out=$(efi_run "$OLD"'0003\tDebian\tHD(1,GPT,GUID1,0x800,0x100000)/File(\\EFI\\debian\\shimx64.efi)\n')
check efi-two-old-one-new 1 "$(grep -c '^-c' "$EFI/calls")"
check efi-two-old-both-deleted 2 "$(grep -c '^-B' "$EFI/calls")"
# the new name is already there: only the old entry is taken away
out=$(efi_run "$OLD"'0005\tPersonal OS\tHD(1,GPT,GUID1,0x800,0x100000)/File(\\EFI\\debian\\shimx64.efi)\n')
check efi-already-new-makes-none 0 "$(grep -c '^-c' "$EFI/calls")"
check_has efi-already-new-deletes-old "$out" 'entry 0001 renamed to Personal OS \(new entry 0005\)'
# deleting fails: no complaint, nothing else happens
out=$(EFI_FAIL_DELETE=1 efi_run "$OLD"); rc=$?
check efi-delete-fails-exit 0 "$rc"
check_lacks efi-delete-fails-says-nothing-false "$out" 'renamed to'
# the usual run, without the stand-ins, on a made-up file tree, does not touch the start-up list
out=$(PERSONAL_OS_AUDIT="$AUDIT" sh "$FIRST" --root "$T/first-plain" 2>&1 || true)
check_lacks efi-plain-run-silent "$out" 'start-up list'

check first-help 0 "$?"

# the service file
unit=$REPO/security/personal-os-firstboot.service
check_has unit-not-in-live "$(cat "$unit")" '^ConditionKernelCommandLine=!boot=live'
check_has unit-once "$(cat "$unit")" '^ConditionPathExists=!/var/lib/personal-os/firstboot-done'
check_has unit-before-login "$(cat "$unit")" '^Before=.*systemd-user-sessions.service'
if command -v systemd-analyze >/dev/null 2>&1; then
  ua=$(systemd-analyze verify "$unit" 2>&1 | grep -v -e 'personal-os-firstboot-harden' -e 'is not executable' -e 'Command .* not found' | grep -i -e 'unknown key' -e 'unknown section' -e 'invalid' -e 'failed to parse' | head -n 3)
  check unit-parses "" "$ua"
fi

# ---- 8. checking a finished image --------------------------------------------

mkiso() { # NAME  (uses $T/image as the file system; writes $T/iso-NAME/os.iso)
  _d=$T/iso-$1
  rm -rf "$_d"
  mkdir -p "$_d/tree/live" "$_d/tree/EFI/boot"
  mksquashfs "$T/image" "$_d/tree/live/filesystem.squashfs" -noappend -quiet >/dev/null 2>&1
  printf 'boot' > "$_d/tree/EFI/boot/bootx64.efi"
  printf 'grub' > "$_d/tree/EFI/boot/grubx64.efi"
  xorriso -as mkisofs -R -J -quiet -o "$_d/os.iso" "$_d/tree" >/dev/null 2>&1
  (cd "$_d" && sha256sum os.iso > SHA256SUMS)
}

if command -v xorriso >/dev/null 2>&1 && command -v mksquashfs >/dev/null 2>&1 && command -v unsquashfs >/dev/null 2>&1; then
  mkiso good
  out=$(PERSONAL_OS_AUDIT="$AUDIT" sh "$VERIFY" "$T/iso-good/os.iso" 2>&1); rc=$?
  check verify-good-exit 0 "$rc"
  check_has verify-checksum "$out" '^PASS +CHECKSUM +matches SHA256SUMS'
  check_has verify-bootfiles "$out" '^PASS +BOOTFILES +/EFI/boot/bootx64.efi is on the image'
  check_has verify-unsigned-warns "$out" '^WARN +SIGNATURE +the image is not signed'
  check_has verify-audit-ran "$out" '^summary: [0-9]+ passed, 0 failed'
  check_has verify-final "$out" 'verify-iso: all checks passed'

  # a changed image no longer matches its checksum
  printf 'tampered' >> "$T/iso-good/os.iso"
  out=$(PERSONAL_OS_AUDIT="$AUDIT" sh "$VERIFY" "$T/iso-good/os.iso" 2>&1); rc=$?
  check verify-tampered-exit 1 "$rc"
  check_has verify-tampered "$out" '^FAIL +CHECKSUM '

  # no checksum file
  mkiso nosum; rm -f "$T/iso-nosum/SHA256SUMS"
  out=$(PERSONAL_OS_AUDIT="$AUDIT" sh "$VERIFY" "$T/iso-nosum/os.iso" 2>&1)
  check_has verify-no-checksum-warns "$out" '^WARN +CHECKSUM +no SHA256SUMS'

  # a checksum file that lists another image
  mkiso other; (cd "$T/iso-other" && sha256sum os.iso | sed 's/os.iso/another.iso/' > SHA256SUMS)
  out=$(PERSONAL_OS_AUDIT="$AUDIT" sh "$VERIFY" "$T/iso-other/os.iso" 2>&1); rc=$?
  check verify-unlisted-exit 1 "$rc"
  check_has verify-unlisted "$out" '^FAIL +CHECKSUM '

  # missing boot files
  mkiso noboot
  xorriso -dev "$T/iso-noboot/os.iso" -rm /EFI/boot/bootx64.efi -commit >/dev/null 2>&1
  (cd "$T/iso-noboot" && sha256sum os.iso > SHA256SUMS)
  out=$(PERSONAL_OS_AUDIT="$AUDIT" sh "$VERIFY" "$T/iso-noboot/os.iso" 2>&1); rc=$?
  check verify-no-bootfile-exit 1 "$rc"
  check_has verify-no-bootfile "$out" '^FAIL +BOOTFILES +/EFI/boot/bootx64.efi is missing'

  # no file system
  mkiso nofs
  xorriso -dev "$T/iso-nofs/os.iso" -rm /live/filesystem.squashfs -commit >/dev/null 2>&1
  (cd "$T/iso-nofs" && sha256sum os.iso > SHA256SUMS)
  out=$(PERSONAL_OS_AUDIT="$AUDIT" sh "$VERIFY" "$T/iso-nofs/os.iso" 2>&1); rc=$?
  check verify-no-fs-exit 1 "$rc"
  check_has verify-no-fs "$out" '^FAIL +FILESYSTEM +/live/filesystem.squashfs is missing'

  # a file system that breaks a promise (the firewall accepts everything)
  cp -R "$T/image" "$T/image-good"
  sed -i '/chain input/,/}/ s/policy drop/policy accept/' "$T/image/etc/nftables.conf"
  mkiso weak
  rm -rf "$T/image"; mv "$T/image-good" "$T/image"
  out=$(PERSONAL_OS_AUDIT="$AUDIT" sh "$VERIFY" "$T/iso-weak/os.iso" 2>&1); rc=$?
  check verify-weak-fs-exit 1 "$rc"
  check_has verify-weak-fs "$out" '^FAIL +FIREWALL +input chain policy is .accept'

  # a signature: good, then wrong
  if command -v gpg >/dev/null 2>&1; then
    GH=$T/gnupg
    mkdir -m 700 "$GH"
    if GNUPGHOME=$GH gpg --batch --passphrase '' --quick-gen-key 'Test <test@example.invalid>' ed25519 sign never >/dev/null 2>&1; then
      mkiso signed
      GNUPGHOME=$GH gpg --batch --yes --armor --detach-sign --output "$T/iso-signed/SHA256SUMS.asc" "$T/iso-signed/SHA256SUMS" >/dev/null 2>&1
      out=$(GNUPGHOME=$GH PERSONAL_OS_AUDIT="$AUDIT" sh "$VERIFY" "$T/iso-signed/os.iso" 2>&1); rc=$?
      check verify-signed-exit 0 "$rc"
      check_has verify-signed "$out" '^PASS +SIGNATURE +SHA256SUMS is signed'
      # same signature, but the checksum file changed afterwards
      printf '# changed\n' >> "$T/iso-signed/SHA256SUMS"
      out=$(GNUPGHOME=$GH PERSONAL_OS_AUDIT="$AUDIT" sh "$VERIFY" "$T/iso-signed/os.iso" 2>&1); rc=$?
      check verify-bad-signature-exit 1 "$rc"
      check_has verify-bad-signature "$out" '^FAIL +SIGNATURE '
      # a signature from a key this keyring does not know
      mkdir -m 700 "$T/gnupg-other"
      out=$(GNUPGHOME=$T/gnupg-other PERSONAL_OS_AUDIT="$AUDIT" sh "$VERIFY" "$T/iso-signed/os.iso" 2>&1)
      check_has verify-unknown-key "$out" '^FAIL +SIGNATURE '
    else
      echo "SKIP signature tests: gpg could not make a test key here"
    fi
  else
    echo "SKIP signature tests: gpg is not installed"
  fi

  # --keep leaves the unpacked file system behind
  mkiso keep
  out=$(PERSONAL_OS_AUDIT="$AUDIT" sh "$VERIFY" --keep "$T/iso-keep/os.iso" 2>&1)
  keepdir=$(printf '%s\n' "$out" | sed -n 's/^unpacked files stay in //p')
  check verify-keep-folder yes "$([ -n "$keepdir" ] && [ -d "$keepdir/root/etc" ] && echo yes || echo no)"
  [ -z "$keepdir" ] || rm -rf "$keepdir"
else
  echo "SKIP image-check tests: xorriso and squashfs-tools are needed"
fi

sh "$VERIFY" >/dev/null 2>&1
check verify-usage 2 "$?"
sh "$VERIFY" "$T/not-there.iso" >/dev/null 2>&1
check verify-missing-file 2 "$?"
sh "$VERIFY" --nope >/dev/null 2>&1
check verify-unknown-option 2 "$?"

# ---- 9. the virtual machine command line -------------------------------------

OVMF=$T/ovmf
mkdir -p "$OVMF"
for f in OVMF_CODE_4M.secboot.fd OVMF_VARS_4M.ms.fd OVMF_CODE_4M.fd OVMF_VARS_4M.fd; do : > "$OVMF/$f"; done
: > "$T/some.iso"
vm() { PERSONAL_OS_OVMF_DIR="$OVMF" sh "$RUNVM" --dry-run "$@" 2>&1; }

out=$(vm "$T/some.iso")
check_has vm-ram-default "$out" "'-m' '4096'"
check_has vm-secure-firmware "$out" 'OVMF_CODE_4M.secboot.fd'
check_has vm-secure-smm "$out" 'q35,smm=on'
check_has vm-secure-pflash "$out" 'secure,value=on'
check_has vm-cdrom "$out" "'file=$T/some.iso,media=cdrom,readonly=on'"
check_has vm-firmware-readonly "$out" 'OVMF_CODE_4M.secboot.fd,readonly=on'
out=$(vm --ram 2048 "$T/some.iso")
check_has vm-ram-custom "$out" "'-m' '2048'"
out=$(vm --no-secure-boot "$T/some.iso")
check_has vm-plain-uefi "$out" 'OVMF_CODE_4M.fd'
check_lacks vm-plain-uefi-no-secboot "$out" 'secboot|smm=on'
out=$(vm --bios "$T/some.iso")
check_lacks vm-bios-no-firmware "$out" 'pflash|OVMF'
check_has vm-bios-machine "$out" "'q35'"
: > "$T/odd,name.iso"
out=$(vm "$T/odd,name.iso")
check_has vm-comma-in-name-doubled "$out" "'file=$T/odd,,name.iso,media=cdrom,readonly=on'"
vm --ram abc "$T/some.iso" >/dev/null
check vm-bad-ram 2 "$?"
vm --ram "" "$T/some.iso" >/dev/null
check vm-empty-ram 2 "$?"
vm --ram >/dev/null
check vm-ram-needs-value 2 "$?"
vm >/dev/null
check vm-needs-image 2 "$?"
vm "$T/no-such.iso" >/dev/null
check vm-missing-image 2 "$?"
vm --nope "$T/some.iso" >/dev/null
check vm-unknown-option 2 "$?"
out=$(PERSONAL_OS_OVMF_DIR="$T/no-ovmf" sh "$RUNVM" --dry-run "$T/some.iso" 2>&1); rc=$?
check vm-no-firmware-exit 3 "$rc"
check_has vm-no-firmware-says "$out" 'apt install ovmf'

# a file name with spaces and a quote arrives as one argument; the fake qemu writes
# the arguments it received, one per line
mkdir -p "$T/fakeqemu"
cat > "$T/fakeqemu/qemu-system-x86_64" <<'EOF'
#!/bin/sh
for a in "$@"; do printf '%s\n' "$a"; done > "$FAKE_QEMU_LOG"
EOF
chmod +x "$T/fakeqemu/qemu-system-x86_64"
cp "$T/some.iso" "$T/it's a test.iso"
PATH="$T/fakeqemu:$PATH" FAKE_QEMU_LOG="$T/qemu.log" PERSONAL_OS_OVMF_DIR="$OVMF" sh "$RUNVM" "$T/it's a test.iso" >/dev/null 2>&1
check vm-real-run-exit 0 "$?"
check_has vm-odd-name-one-argument "$(cat "$T/qemu.log")" "^file=$T/it's a test.iso,media=cdrom,readonly=on\$"
leftover=$(sed -n 's/^.*file=\(.*personal-os-vars[^,]*\),readonly.*$/\1/p' "$T/qemu.log" | head -n 1)
check vm-vars-copy-removed "" "$(for f in /tmp/personal-os-vars.*; do [ -e "$f" ] && echo "$f"; done | head -n 1)"
: "$leftover"
# A PC without QEMU: every program of this machine except QEMU itself.
mkdir -p "$T/noqemu"
for f in /usr/bin/* /bin/*; do
  case ${f##*/} in
    qemu-system-*) ;;
    *) [ -e "$T/noqemu/${f##*/}" ] || ln -s "$f" "$T/noqemu/${f##*/}" ;;
  esac
done
out=$(PATH="$T/noqemu" PERSONAL_OS_OVMF_DIR="$OVMF" sh "$RUNVM" "$T/some.iso" 2>&1); rc=$?
check vm-no-qemu-exit 3 "$rc"
check_has vm-no-qemu-says "$out" 'qemu is not installed'
rm -f /tmp/personal-os-vars.* 2>/dev/null

# ---- 10. the build script, stage only ----------------------------------------

check build-grub-words yes "$(
  cfg=$OV/etc/default/grub.d/50-personal-os.cfg
  kp=$(sed -n 's/^KERNEL_PARAMS="\(.*\)"/\1/p' "$REPO/image/settings.sh")
  ok=yes
  for w in $kp; do grep -qF -- " $w" "$cfg" || grep -qF -- "$w\"" "$cfg" || ok=no; done
  echo $ok
)"
check build-settings-copied yes "$(cmp -s "$REPO/image/settings.sh" "$OV/usr/share/personal-os/settings.sh" && echo yes || echo no)"
for f in open-app personal-os-sandbox personal-os-vm exe-prompt apple-shell phone-system personal-os-add-phone-apps personal-os-add-rustdesk; do
  check "build-launcher-$f" 755 "$(stat -c %a "$OV/usr/local/bin/$f" 2>/dev/null)"
done
check build-audit-installed 755 "$(stat -c %a "$OV/usr/local/sbin/personal-os-audit" 2>/dev/null)"
check build-firstboot-installed 755 "$(stat -c %a "$OV/usr/local/sbin/personal-os-firstboot-harden" 2>/dev/null)"
check build-unit-installed 644 "$(stat -c %a "$OV/etc/systemd/system/personal-os-firstboot.service" 2>/dev/null)"
check build-sudoers-mode 440 "$(stat -c %a "$OV/etc/sudoers.d/10-personal-os")"
not_exec=0
n_hooks=0
for h in "$T"/work/config/hooks/live/*personal-os*.hook.chroot; do
  n_hooks=$((n_hooks + 1))
  [ -x "$h" ] || not_exec=$((not_exec + 1))
done
check build-hooks-found yes "$([ "$n_hooks" -ge 4 ] && echo yes || echo "no ($n_hooks)")"
check build-hooks-executable 0 "$not_exec"
check build-no-world-writable "" "$(find "$T/work/config" -perm -0002 ! -type l 2>/dev/null | head -n 1)"
check build-browser-list yes "$([ -f "$T/work/config/package-lists/browser.list.chroot" ] && echo yes || echo no)"

WORK=$T/work2 WITH_BROWSER=0 KEEP_DOCS=1 sh "$BUILD" --stage-only >/dev/null 2>&1
check build-no-browser-list no "$([ -f "$T/work2/config/package-lists/browser.list.chroot" ] && echo yes || echo no)"
check build-keep-docs-hook no "$([ -f "$T/work2/config/hooks/live/5400-personal-os-trim.hook.chroot" ] && echo yes || echo no)"
check build-keep-docs-nodoc no "$([ -f "$T/work2/pkgroot/etc/dpkg/dpkg.cfg.d/01-personal-os-nodoc" ] && echo yes || echo no)"
check build-default-trim-hook yes "$([ -f "$T/work/config/hooks/live/5400-personal-os-trim.hook.chroot" ] && echo yes || echo no)"

# EXTRA_PACKAGES becomes one more package list, and only plain names get in
check build-no-extra-list no "$([ -f "$T/work/config/package-lists/extra.list.chroot" ] && echo yes || echo no)"
WORK=$T/work5 EXTRA_PACKAGES="bluez   libspa-0.2-bluetooth" sh "$BUILD" --stage-only >/dev/null 2>&1
check build-extra-exit 0 "$?"
check build-extra-list "bluez libspa-0.2-bluetooth" \
  "$(grep -v '^#' "$T/work5/config/package-lists/extra.list.chroot" | tr '\n' ' ' | sed 's/ $//')"
WORK=$T/work5 sh "$BUILD" --stage-only >/dev/null 2>&1
check build-extra-removed-on-restage no "$([ -f "$T/work5/config/package-lists/extra.list.chroot" ] && echo yes || echo no)"
n=0
ORIG=$(pwd)
cd "$T/globdir" || exit 1   # holds files with plain names: if "*" were expanded they would be accepted
for bad in 'bluez;reboot' 'Bluez' '*' '$(id)' '../x' 'a' '-x' 'bluez=1.0' 'ok bad!'; do
  n=$((n + 1))
  out=$(WORK=$T/work6 EXTRA_PACKAGES="$bad" sh "$BUILD" --stage-only 2>&1); rc=$?
  check "build-extra-refuses-$n-exit" 1 "$rc"
  check_has "build-extra-refuses-$n-text" "$out" 'not a plain package name'
  check "build-extra-refuses-$n-nothing-written" no "$([ -f "$T/work6/config/package-lists/extra.list.chroot" ] && echo yes || echo no)"
done
out=$(WORK=$T/work6 EXTRA_PACKAGES='*' sh "$BUILD" --stage-only 2>&1)
check_has build-extra-glob-not-expanded "$out" "'\*' is not a plain package name"
cd "$ORIG" || exit 1

# restaging replaces our files and leaves live-build's own alone
mkdir -p "$T/work/config/package-lists" "$T/work/config/hooks/live"
echo foo > "$T/work/config/package-lists/live.list.chroot"
echo "stale" > "$T/work/pkgroot/etc/stale-file"
# live-build refuses to build when the folder with the old name holds files too
mkdir -p "$T/work/config/includes.chroot/etc"; echo "old" > "$T/work/config/includes.chroot/etc/left-over"
WORK=$T/work sh "$BUILD" --stage-only >/dev/null 2>&1
check build-restage-keeps-lb-files yes "$([ -f "$T/work/config/package-lists/live.list.chroot" ] && echo yes || echo no)"
check build-restage-drops-stale no "$([ -e "$T/work/pkgroot/etc/stale-file" ] && echo yes || echo no)"
check build-restage-empties-old-name no "$([ -e "$T/work/config/includes.chroot" ] && echo yes || echo no)"
# What live-build is given to copy in: the package, the desktop menu of the live session, and the files that
# image/live-only.list names (the installer): nothing else. An installed system must not get any of the
# latter back from an update, so none of them is in the package.
INC=$T/work/config/includes.chroot_after_packages
LIST=$(grep -v '^#' "$REPO/image/live-only.list" | grep -v '^$')
check build-live-only-list-is-not-empty yes "$([ -n "$LIST" ] && echo yes || echo no)"
check build-include-folder-holds-the-package-and-the-live-menu \
  "usr/share/personal-os-build/menu.xml.live usr/share/personal-os-build/personal-os.deb" \
  "$(find "$INC/usr/share/personal-os-build" -type f -printf 'usr/share/personal-os-build/%f\n' | sort | tr '\n' ' ' | sed 's/ $//')"
check build-include-folder-holds-nothing-else "" "$(cd "$INC" && find . \( -type f -o -type l \) | sed 's|^\./||' |
  grep -v '^usr/share/personal-os-build/\(personal-os\.deb\|menu\.xml\.live\)$' | while read -r f; do
    ok=no
    for p in $LIST; do case $f in "$p"|"$p"/*) ok=yes ;; esac; done
    [ $ok = yes ] || echo "$f"
  done)"
check build-live-only-paths-are-staged "" "$(for p in $LIST; do [ -e "$INC/$p" ] || echo "$p"; done)"
check build-live-only-paths-are-not-in-the-package "" "$(for p in $LIST; do [ -e "$OV/$p" ] && echo "$p"; done)"
# a path in the list that is not in the tree stops the build, and so does a missing list
printf 'usr/share/nothing-here\n' > "$T/live-only-bad.list"
out=$(WORK=$T/work7 PERSONAL_OS_LIVE_ONLY_LIST="$T/live-only-bad.list" sh "$BUILD" --stage-only 2>&1); rc=$?
check build-live-only-bad-path-exit 1 "$rc"
check_has build-live-only-bad-path-says "$out" 'usr/share/nothing-here is not in the tree'
out=$(WORK=$T/work7 PERSONAL_OS_LIVE_ONLY_LIST="$T/no-such.list" sh "$BUILD" --stage-only 2>&1); rc=$?
check build-live-only-missing-list-exit 1 "$rc"
check_has build-live-only-missing-list-says "$out" 'list of what only the live session needs is missing'
check build-package-has-no-installer-files "" "$(find "$OV" \( -path '*/calamares*' -o -name 'personal-os-install*' -o -name 'calamares-*' \) | head -n 3)"
check build-package-menu-has-no-installer-entry 0 "$(grep -c 'Install Personal OS\|personal-os-install' "$OV/etc/skel/.config/labwc/menu.xml")"
check build-live-menu-has-the-installer-entry 1 "$(grep -c '<item label="Install Personal OS">' "$INC/usr/share/personal-os-build/menu.xml.live")"
check build-live-menu-is-the-package-menu-with-the-entry yes "$(
  sed '/<item label="Install Personal OS">/,/<\/item>/d' "$INC/usr/share/personal-os-build/menu.xml.live" | cmp -s - "$OV/etc/skel/.config/labwc/menu.xml" && echo yes || echo no)"
# the hook reads the package from where the build script puts it, and that is not a folder that
# live-build empties (its own hook 8070 empties /tmp and /var/tmp before the hooks of ours run: the
# first cloud build with the package found its file gone)
HOOKDEB=$(sed -n 's|^DEB=||p' "$REPO/image/config/hooks/live/0500-personal-os-package.hook.chroot")
check build-hook-reads-where-the-package-is-put yes "$([ -f "$INC$HOOKDEB" ] && echo yes || echo no)"
HOOKMENU=$(sed -n 's|^LIVE_MENU=||p' "$REPO/image/config/hooks/live/0500-personal-os-package.hook.chroot")
check build-hook-reads-where-the-live-menu-is-put yes "$([ -n "$HOOKMENU" ] && [ -f "$INC$HOOKMENU" ] && echo yes || echo no)"
case $HOOKDEB in /tmp/*|/var/tmp/*) _emptied=yes ;; *) _emptied=no ;; esac
check build-package-not-in-a-folder-live-build-empties no "$_emptied"
check build-hook-removes-the-staged-package yes "$(grep -q '^rm -rf /usr/share/personal-os-build$' "$REPO/image/config/hooks/live/0500-personal-os-package.hook.chroot" && echo yes || echo no)"
OSV=$(sed -n 's/^OS_VERSION="\(.*\)"$/\1/p' "$REPO/image/settings.sh")
check build-package-is-in-the-staging-folder yes "$([ -f "$T/work/pkgroot.deb/personal-os_${OSV}_all.deb" ] && echo yes || echo no)"
check build-package-version-set no "$([ -z "$OSV" ] && echo yes || echo no)"

# refusing to delete a folder that is not the build folder
mkdir -p "$T/precious"; echo keep > "$T/precious/file"
WORK=$T/precious sh "$BUILD" --clean --stage-only >/dev/null 2>&1
check build-clean-refuses 1 "$?"
check build-clean-kept-file yes "$([ -f "$T/precious/file" ] && echo yes || echo no)"
sh "$BUILD" --nope >/dev/null 2>&1
check build-unknown-option 1 "$?"
WORK=$T/work3 DEBIAN_SNAPSHOT=yesterday sh "$BUILD" --stage-only >/dev/null 2>&1
check build-bad-snapshot 1 "$?"
WORK=$T/work3 DEBIAN_SNAPSHOT=20261201T000000Z sh "$BUILD" --stage-only >/dev/null 2>&1
check build-good-snapshot 0 "$?"
sh "$BUILD" -h >/dev/null 2>&1
check build-help 0 "$?"

# the real build must refuse to start here: not root, or not Debian
. /etc/os-release 2>/dev/null
if [ "$(id -u)" -ne 0 ]; then
  out=$(WORK=$T/work4 sh "$BUILD" 2>&1); rc=$?
  check build-needs-root-exit 1 "$rc"
  check_has build-needs-root "$out" 'run this as root'
elif [ "${ID:-}" != debian ]; then
  out=$(WORK=$T/work4 sh "$BUILD" 2>&1); rc=$?
  check build-needs-debian-exit 1 "$rc"
  check_has build-needs-debian "$out" 'build on Debian 13'
else
  echo "SKIP build refusal test: this is Debian and root, so the real build would start"
fi

# ---- 11. the configuration files can be read by the programs that use them -----
# Each check is skipped when the tool that judges it is not installed here.

for f in $(find "$OV" -name '*.xml' | sort); do
  rel=${f#"$OV"/}
  if command -v xmllint >/dev/null 2>&1; then
    check "xml-wellformed-$rel" "" "$(xmllint --noout "$f" 2>&1 | head -n 3)"
  fi
done

if command -v python3 >/dev/null 2>&1; then
  check json-waybar "" "$(python3 -c 'import json,sys; json.load(open(sys.argv[1]))' "$RAIL" 2>&1 | tail -n 1)"
  check json-waybar-is-not-empty yes "$([ -s "$RAIL" ] && echo yes || echo no)"
fi

if command -v desktop-file-validate >/dev/null 2>&1; then
  for f in "$OV"/usr/share/applications/*.desktop "$REPO"/launcher/data/*.desktop; do
    check "desktop-file-$(basename "$f")" "" "$(desktop-file-validate "$f" 2>&1 | head -n 3)"
  done
fi

if command -v visudo >/dev/null 2>&1; then
  for f in "$OV"/etc/sudoers.d/*; do
    out=$(visudo -cf "$f" 2>&1); rc=$?
    check "sudoers-syntax-$(basename "$f")" 0 "$rc"
  done
fi

if command -v nft >/dev/null 2>&1; then
  nft -c -f "$OV/etc/nftables.conf" >"$T/nft.out" 2>&1
  rc=$?
  if [ "$rc" -eq 0 ]; then
    PASS=$((PASS + 1))
  elif grep -qiE 'operation not permitted|permission denied' "$T/nft.out"; then
    echo "SKIP nft syntax check: this account may not use the firewall tool"
  else
    FAIL=$((FAIL + 1))
    printf 'FAIL nft-syntax\n%s\n' "$(head -n 6 "$T/nft.out" | sed 's/^/    /')"
  fi
fi

# every script we ship has valid shell syntax
for f in "$OV"/usr/local/bin/* "$OV"/usr/local/sbin/* "$OV"/etc/skel/.config/labwc/autostart \
         "$OV"/etc/skel/.config/labwc/environment "$OV"/etc/profile.d/*.sh \
         "$T"/work/config/hooks/live/*.hook.chroot; do
  [ -f "$f" ] || continue
  case $(head -n 1 "$f") in
    *python3*) check "python-syntax-${f##*/}" "" "$(python3 -c 'import ast, sys; ast.parse(open(sys.argv[1]).read())' "$f" 2>&1 | tail -n 1)" ;;
    *)         check "shell-syntax-${f##*/}" "" "$(sh -n "$f" 2>&1 | head -n 2)" ;;
  esac
done

# hooks stop on the first error, and every hook has a shebang
for f in "$T"/work/config/hooks/live/*personal-os*.hook.chroot; do
  check "hook-shebang-${f##*/}" '#!/bin/sh' "$(head -n 1 "$f")"
  check "hook-stops-on-error-${f##*/}" yes "$(grep -Eq '^set -[a-z]*e' "$f" && echo yes || echo no)"
done

# nothing in the overlay is writable by everyone, and nothing is set-user-id
check overlay-no-setuid "" "$(find "$OV" -type f \( -perm -4000 -o -perm -2000 \) | head -n 1)"

# A Windows program started directly (a file with its "execute" mark: from a USB stick, say) goes to open-app, and
# the Windows file types always open with open-app (not with the program that the .exe layer brings along)
BF=$OV/etc/binfmt.d/personal-os-exe.conf
check binfmt-file-there yes "$([ -f "$BF" ] && echo yes || echo no)"
BFLINE=$(grep -v '^[#;]' "$BF" 2>/dev/null | grep -v '^$')
check binfmt-one-line 1 "$(printf '%s\n' "$BFLINE" | grep -c .)"
check binfmt-line ':personal-os-exe:M::MZ::/usr/local/bin/open-app:' "$BFLINE"
# no flags: nothing held open (F), no extra permission taken from the file (C), no changed first word (P)
check binfmt-no-flags "" "$(printf '%s' "$BFLINE" | awk -F: '{ print $8 }')"
check binfmt-interpreter-is-shipped yes "$([ -x "$REPO/launcher/bin/$(basename "$(printf '%s' "$BFLINE" | awk -F: '{ print $7 }')")" ] && echo yes || echo no)"
check binfmt-interpreter-is-open-app open-app "$(basename "$(printf '%s' "$BFLINE" | awk -F: '{ print $7 }')")"
MA=$OV/etc/xdg/mimeapps.list
check mimeapps-file-there yes "$([ -f "$MA" ] && echo yes || echo no)"
check mimeapps-only-the-default-list "[Default Applications]" "$(grep '^\[' "$MA" | tr '\n' ' ' | sed 's/ $//')"
for t in application/vnd.microsoft.portable-executable application/x-msdownload application/x-ms-dos-executable application/x-msi application/x-bat; do
  check "mimeapps-$t" "personal-os-open.desktop" "$(sed -n "s#^$t=##p" "$MA")"
  # a file type may only be pinned to an entry that lists it
  check "open-entry-lists-$t" 1 "$(grep -c "^MimeType=.*$t;" "$REPO/launcher/data/personal-os-open.desktop")"
done
# the web addresses and web pages go to the Web entry (personal-os-browser: Google Chrome when it is here, else the
# browser that comes with the system), whose own entry lists those types
for t in x-scheme-handler/http x-scheme-handler/https text/html application/xhtml+xml; do
  check "mimeapps-$t" "personal-os-browser.desktop" "$(sed -n "s#^$t=##p" "$MA")"
  check "browser-entry-lists-$t" 1 "$(grep -c "^MimeType=.*$t;" "$REPO/launcher/data/personal-os-browser.desktop")"
done
# pictures, PDF documents, films, music and office documents go to personal-os-view (the viewer: a window of the
# browser without tabs; the player and the office programs when their switches are on; else the way to the switch),
# whose own entry lists exactly those types; it gets nothing that can run
VIEW_TYPES=$(sed -n 's/^MimeType=//p' "$REPO/launcher/data/personal-os-view.desktop" | tr ';' '\n' | sed '/^$/d')
check viewer-entry-count 62 "$(printf '%s\n' "$VIEW_TYPES" | wc -l | tr -d ' ')"
for t in $VIEW_TYPES; do
  check "mimeapps-$t" "personal-os-view.desktop" "$(sed -n "s#^$t=##p" "$MA")"
done
check viewer-gets-nothing-else 62 "$(grep -c '=personal-os-view\.desktop$' "$MA")"
check viewer-gets-no-program "" "$(grep '=personal-os-view\.desktop$' "$MA" | grep -E 'executable|msdownload|x-msi|x-bat|shellscript|x-sh=|package|html|^text/' | head -n 3)"
check viewer-entry-out-of-the-menu "NoDisplay=true" "$(grep '^NoDisplay=' "$REPO/launcher/data/personal-os-view.desktop")"
check viewer-entry-starts-the-viewer "Exec=personal-os-view %f" "$(grep '^Exec=' "$REPO/launcher/data/personal-os-view.desktop")"
check viewer-is-shipped yes "$([ -x "$REPO/launcher/bin/personal-os-view" ] && echo yes || echo no)"
# text files go to Notepad, whose entry lists that type and is in the menu
check mimeapps-text/plain "personal-os-notepad.desktop" "$(sed -n 's#^text/plain=##p' "$MA")"
check notepad-entry-lists-text 1 "$(grep -c '^MimeType=text/plain;$' "$REPO/desktop/data/personal-os-notepad.desktop")"
check notepad-entry-starts-notepad "Exec=personal-os-notepad %f" "$(grep '^Exec=' "$REPO/desktop/data/personal-os-notepad.desktop")"
check notepad-is-shipped yes "$([ -x "$REPO/desktop/bin/personal-os-notepad" ] && echo yes || echo no)"
# packed folders (.zip, .rar, .7z and the like) go to personal-os-unpack, which unpacks one into a new folder and starts
# nothing that is in it; its entry lists exactly those kinds and is not in the menu
UNPACK_TYPES=$(sed -n 's/^MimeType=//p' "$REPO/launcher/data/personal-os-unpack.desktop" | tr ';' '\n' | sed '/^$/d')
for t in $UNPACK_TYPES; do
  check "mimeapps-$t" "personal-os-unpack.desktop" "$(sed -n "s#^$t=##p" "$MA")"
done
check unpack-gets-nothing-else 10 "$(grep -c '=personal-os-unpack\.desktop$' "$MA")"
check unpack-gets-no-program "" "$(grep '=personal-os-unpack\.desktop$' "$MA" | grep -E 'executable|msdownload|x-msi|x-bat|shellscript|x-sh=|debian|android|java-archive|iso9660|html|^text/' | head -n 3)"
check unpack-entry-out-of-the-menu "NoDisplay=true" "$(grep '^NoDisplay=' "$REPO/launcher/data/personal-os-unpack.desktop")"
check unpack-entry-starts-it "Exec=personal-os-unpack %f" "$(grep '^Exec=' "$REPO/launcher/data/personal-os-unpack.desktop")"
check unpack-is-shipped yes "$([ -x "$REPO/launcher/bin/personal-os-unpack" ] && echo yes || echo no)"
# it never lets a name lead out of the new folder (bsdtar's -P), never keeps the owner or the special rights of the packed
# folder, asks for no password on a terminal, and starts nothing but the window program and the file manager
check unpack-never-the-way-out "" "$(grep -n -E '"\$UNPACKER" [^|]*-(P|-absolute-paths|-insecure)' "$REPO/launcher/bin/personal-os-unpack")"
check unpack-without-the-owner 1 "$(grep -c '"\$UNPACKER" -x --no-same-owner -f "\$ABS"' "$REPO/launcher/bin/personal-os-unpack")"
check unpack-takes-special-rights-off 1 "$(grep -c 'chmod u+rwX,go-w,ug-s,a-t' "$REPO/launcher/bin/personal-os-unpack")"
check unpack-asks-on-no-terminal 2 "$(grep -c 'quiet env LC_ALL=C.UTF-8 "\$UNPACKER"' "$REPO/launcher/bin/personal-os-unpack")"
check unpack-starts-nothing-of-the-folder "" "$(grep -n -E 'open-app|wine|eval |curl|wget' "$REPO/launcher/bin/personal-os-unpack" | grep -v '^[0-9]*:#')"
check mimeapps-nothing-else 82 "$(grep -c '=' "$MA")"
# The image test clicks switches on the Apps page of Settings. It finds a switch between the title of its row and the title
# of the next row, so it has to know every row by its title: a row that it does not know moves its click onto another switch
# (0.5.3: two new rows above "Phone apps" made it turn on the film player in place of PC programs).
check boot-test-knows-every-row-of-the-apps-page "" "$(for f in "$REPO"/desktop/modules/*.module; do
  t=$(sed -n 's/^TITLE="\([^"(,]*\).*/\1/p' "$f" | sed 's/ *$//')
  grep -q "\"$t\"" "$REPO/image/boot-test.py" || echo "$t"
done)"
check boot-test-row-titles-count 8 "$(ls "$REPO"/desktop/modules/*.module | wc -l | tr -d ' ')"
# the two browsers' own entries stay out of the menu and out of the choice of programs (the Web entry is the way in)
for hidden in chromium google-chrome; do
  check "mimeapps-hidden-$hidden-no-types" "" "$(sed -n 's/^MimeType=//p' "$OV/usr/local/share/applications/$hidden.desktop")"
  check "mimeapps-hidden-$hidden-not-shown" "NoDisplay=true" "$(grep '^NoDisplay=' "$OV/usr/local/share/applications/$hidden.desktop")"
done

# ---- 12. the real build path, with stand-ins for live-build and its helpers ----
# build.sh calls lb, debootstrap, mksquashfs, xorriso and gpg. Here they are
# small stand-ins that record what they were asked to do, so every step around
# them runs for real: the options, staging after "lb config", the package check,
# the checksum, the signature, verify-iso.sh, and the refusals. None of this
# proves that live-build itself accepts those options; only a real build does.

FB=$T/fakebin
mkdir -p "$FB"
cat > "$FB/lb" <<'EOF'
#!/bin/sh
# stand-in for live-build: record the call, make the files it would make
echo "$*" >> "$FAKE_LOG"
case $1 in
  config) mkdir -p config/package-lists config/hooks/live
          echo live-builds-own-file > config/package-lists/live.list.chroot ;;
  build)  printf 'pretend iso\n' > live-image-amd64.hybrid.iso ;;
esac
exit 0
EOF
for t in debootstrap mksquashfs xorriso; do printf '#!/bin/sh\nexit 0\n' > "$FB/$t"; done
cat > "$FB/gpg" <<'EOF'
#!/bin/sh
# stand-in: records its arguments; "gpg ... --output FILE ..." creates FILE
echo "gpg $*" >> "$FAKE_LOG"
while [ $# -gt 0 ]; do
  if [ "$1" = --output ]; then printf 'signature\n' > "$2"; fi
  shift
done
exit 0
EOF
cat > "$FB/apt-cache" <<'EOF'
#!/bin/sh
# stand-in: knows every package except the one named in FAKE_APT_UNKNOWN
printf '%s:\n' "$2"
if [ "$2" = "${FAKE_APT_UNKNOWN:-}" ]; then
  printf '  Installed: (none)\n  Candidate: (none)\n'
else
  printf '  Installed: (none)\n  Candidate: 1.0\n'
fi
EOF
chmod +x "$FB"/*
printf 'ID=debian\nVERSION_ID=13\nVERSION_CODENAME=trixie\n' > "$T/os-trixie"
printf 'ID=ubuntu\nVERSION_ID=24.04\nVERSION_CODENAME=noble\n' > "$T/os-ubuntu"

# fakebuild [NAME=VALUE...] -> $OUT_B (everything printed) and $RC_B (exit status)
fakebuild() {
  rm -f "$T/lb.log"
  OUT_B=$(env FAKE_LOG="$T/lb.log" PATH="$FB:$PATH" PERSONAL_OS_TEST_UID=0 \
    PERSONAL_OS_OS_RELEASE="$T/os-trixie" WORK="$T/rw" OUT="$T/rout" \
    "$@" sh "$BUILD" --no-verify 2>&1)
  RC_B=$?
}

rm -rf "$T/rw" "$T/rout"
fakebuild
check fakebuild-exit 0 "$RC_B"
iso=
for f in "$T"/rout/personal-os-*-amd64.iso; do [ -f "$f" ] && iso=$f; done
check fakebuild-iso-moved yes "$([ -n "$iso" ] && [ -f "$iso" ] && echo yes || echo no)"
check fakebuild-iso-name yes "$(case ${iso##*/} in personal-os-[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]-amd64.iso) echo yes ;; *) echo no ;; esac)"
check fakebuild-sums-verify 0 "$(cd "$T/rout" && sha256sum -c SHA256SUMS >/dev/null 2>&1; echo $?)"
check_has fakebuild-unsigned-note "$OUT_B" 'SHA256SUMS is not signed'
check fakebuild-no-sig-file no "$([ -f "$T/rout/SHA256SUMS.asc" ] && echo yes || echo no)"
check_has fakebuild-pkgcheck-ran "$OUT_B" 'packages checked, 0 missing'

first=$(sed -n 1p "$T/lb.log")
check_has fakebuild-apt-retries "$first" '--apt-options --yes -o Acquire::Retries=5 '
check_has fakebuild-lb-config "$first" '^config '
check fakebuild-lb-build build "$(sed -n 2p "$T/lb.log")"
for opt in '--distribution trixie' '--architecture amd64' '--archive-areas main non-free-firmware' \
           '--debootstrap-options --variant=minbase' '--uefi-secure-boot enable' '--apt-recommends false' \
           '--apt-secure true' '--debian-installer none' '--binary-image iso-hybrid' \
           '--bootloaders syslinux,grub-efi' '--checksums sha256' '--initsystem systemd' \
           '--chroot-squashfs-compression-type xz' '--security true' '--backports false' \
           '--iso-volume PERSONAL_OS' '--firmware-chroot false'; do
  check_has "fakebuild-opt-$opt" "$first" "$opt"
done
check_has fakebuild-bootappend "$first" '--bootappend-live boot=live components hostname=personal-os username=user apparmor=1 security=apparmor init_on_alloc=1 slab_nomerge'
check fakebuild-lb-own-file-kept yes "$([ -f "$T/rw/config/package-lists/live.list.chroot" ] && echo yes || echo no)"
check fakebuild-our-lists-staged yes "$([ -f "$T/rw/config/package-lists/personal-os.list.chroot" ] && echo yes || echo no)"
check fakebuild-our-hooks-staged yes "$([ -f "$T/rw/config/hooks/live/5100-personal-os-permissions.hook.chroot" ] && echo yes || echo no)"

fakebuild SIGNING_KEY=TESTKEY
check fakebuild-signed-exit 0 "$RC_B"
check_has fakebuild-signed-note "$OUT_B" 'signed SHA256SUMS with key TESTKEY'
check fakebuild-sig-file yes "$([ -f "$T/rout/SHA256SUMS.asc" ] && echo yes || echo no)"
check_has fakebuild-gpg-key "$(cat "$T/lb.log")" '^gpg .*--detach-sign .*--local-user TESTKEY '
check_has fakebuild-gpg-output "$(cat "$T/lb.log")" '--output .*/rout/SHA256SUMS\.asc .*/rout/SHA256SUMS$'

fakebuild EXTRA_PACKAGES="bluez libspa-0.2-bluetooth"
check fakebuild-extra-exit 0 "$RC_B"
check fakebuild-extra-list "bluez libspa-0.2-bluetooth" \
  "$(grep -v '^#' "$T/rw/config/package-lists/extra.list.chroot" | tr '\n' ' ' | sed 's/ $//')"
fakebuild EXTRA_PACKAGES="bluez" FAKE_APT_UNKNOWN=bluez
check fakebuild-extra-unknown-exit 1 "$RC_B"
check_has fakebuild-extra-unknown-name "$OUT_B" '^MISSING bluez$'
check_has fakebuild-extra-unknown-text "$OUT_B" 'package check failed'
check fakebuild-extra-unknown-lb-not-run no "$([ -f "$T/lb.log" ] && echo yes || echo no)"
fakebuild FAKE_APT_UNKNOWN=labwc
check fakebuild-base-unknown-exit 1 "$RC_B"
check_has fakebuild-base-unknown-name "$OUT_B" '^MISSING labwc$'

# other computers: refused unless asked, and the package check is skipped
out=$(env FAKE_LOG="$T/lb.log" PATH="$FB:$PATH" PERSONAL_OS_TEST_UID=0 PERSONAL_OS_OS_RELEASE="$T/os-ubuntu" \
  WORK="$T/rw2" OUT="$T/rout2" sh "$BUILD" --no-verify 2>&1); rc=$?
check fakebuild-ubuntu-refused-exit 1 "$rc"
check_has fakebuild-ubuntu-refused "$out" 'build on Debian 13'
rm -f "$T/lb.log"
out=$(env FAKE_LOG="$T/lb.log" PATH="$FB:$PATH" PERSONAL_OS_TEST_UID=0 PERSONAL_OS_OS_RELEASE="$T/os-ubuntu" \
  ALLOW_OTHER_HOST=1 WORK="$T/rw2" OUT="$T/rout2" sh "$BUILD" --no-verify 2>&1); rc=$?
check fakebuild-ubuntu-allowed-exit 0 "$rc"
check_has fakebuild-ubuntu-skips-pkgcheck "$out" "skipping the package-name check: this machine is 'noble', not trixie"
out=$(env FAKE_LOG="$T/lb.log" PATH="$FB:$PATH" PERSONAL_OS_TEST_UID=1000 PERSONAL_OS_OS_RELEASE="$T/os-trixie" \
  WORK="$T/rw3" OUT="$T/rout3" sh "$BUILD" --no-verify 2>&1); rc=$?
check fakebuild-not-root-exit 1 "$rc"
check_has fakebuild-not-root "$out" 'run this as root'

# without --no-verify, build.sh runs verify-iso.sh on the finished file, and a
# failed check makes the whole build fail (a copy of the repository holds a stand-in)
rm -rf "$T/repocopy"
cp -R "$REPO" "$T/repocopy"
cat > "$T/repocopy/image/verify-iso.sh" <<'EOF'
#!/bin/sh
echo "verify called with: $1" >> "$FAKE_LOG"
[ -f "$1" ] || exit 9
exit "${FAKE_VERIFY_RC:-0}"
EOF
rm -f "$T/lb.log"
out=$(env FAKE_LOG="$T/lb.log" PATH="$FB:$PATH" PERSONAL_OS_TEST_UID=0 PERSONAL_OS_OS_RELEASE="$T/os-trixie" \
  WORK="$T/rw4" OUT="$T/rout4" sh "$T/repocopy/image/build.sh" 2>&1); rc=$?
check fakebuild-verify-exit 0 "$rc"
check_has fakebuild-verify-called "$(cat "$T/lb.log")" '^verify called with: .*/rout4/personal-os-[0-9]{8}-amd64\.iso$'
out=$(env FAKE_LOG="$T/lb.log" FAKE_VERIFY_RC=1 PATH="$FB:$PATH" PERSONAL_OS_TEST_UID=0 PERSONAL_OS_OS_RELEASE="$T/os-trixie" \
  WORK="$T/rw4" OUT="$T/rout4" sh "$T/repocopy/image/build.sh" 2>&1); rc=$?
check fakebuild-verify-failure-propagates 1 "$rc"

# ---- 13. the cloud-build recipe ----------------------------------------------
# Static rules only (see check-workflow.py). The recipe has never run.

WF=$REPO/.github/workflows/build-iso.yml
check workflow-exists yes "$([ -f "$WF" ] && echo yes || echo no)"
if command -v python3 >/dev/null 2>&1 && python3 -I -c 'import yaml' 2>/dev/null; then
  CHK=$HERE/check-workflow.py
  check workflow-rules-hold "" "$(python3 -I "$CHK" "$WF" 2>&1)"
  # the checker must be able to fail: each copy below breaks one rule
  breakit() { # NAME SED-EXPRESSION REGEX-FOR-THE-COMPLAINT
    sed "$2" "$WF" > "$T/wf-$1.yml"
    check_has "workflow-checker-catches-$1" "$(python3 -I "$CHK" "$T/wf-$1.yml" 2>&1)" "$3"
  }
  breakit pull-request 's/^  workflow_dispatch:$/  pull_request:\n  workflow_dispatch:/' 'started by something other than a person'
  breakit push-any-branch "s/^      - build-iso\$/      - '**'/" 'started by something other than a person'
  breakit push-second-branch 's/^      - build-iso$/      - build-iso\n      - main/' 'started by something other than a person'
  breakit push-tags 's/^    branches:$/    tags: ["*"]\n    branches:/' 'started by something other than a person'
  breakit no-button '/^  workflow_dispatch:$/,/^        type: boolean$/d' 'started by something other than a person'
  breakit write-permission 's/^  contents: read$/  contents: write/' 'permissions must be exactly'
  breakit third-party 's#uses: actions/upload-artifact@v7#uses: someone/else@v1#' 'not published by GitHub'
  breakit unversioned 's#uses: actions/checkout@v7#uses: actions/checkout#' 'without a version'
  breakit injection 's#^          ls -l dist$#          echo ${{ inputs.extra_packages }}#' 'expression inside a script'
  breakit no-privileged 's/ --privileged//' '--privileged'
  breakit secrets 's#^          df -h /$#          echo ${{ secrets.TOKEN }}#' 'uses secrets'
  breakit no-timeout '/timeout-minutes/d' 'needs a timeout'
  breakit wrong-image 's#debian:trixie#debian:bookworm#' 'inside debian:trixie'
  breakit no-iso-upload 's#dist/\*\.iso#dist/nothing#' 'ISO is not uploaded'
  breakit input-not-from-env 's#EXTRA_PACKAGES: ${{ inputs.extra_packages }}#EXTRA_PACKAGES: nothing#' 'must come from the extra_packages input'
else
  echo "SKIP workflow checks: python3 with PyYAML is not available"
fi

# ---- 13b. the recipe that publishes the image as a release --------------------------
# The only recipe that may write to the repository. Its rules (check-publish-workflow.py), and what its
# script does, with a stand-in for the gh program that answers like GitHub would.

PWF=$REPO/.github/workflows/publish-release.yml
check publish-workflow-exists yes "$([ -f "$PWF" ] && echo yes || echo no)"
if command -v python3 >/dev/null 2>&1 && python3 -I -c 'import yaml' 2>/dev/null && command -v bash >/dev/null 2>&1; then
  PCHK=$HERE/check-publish-workflow.py
  check publish-workflow-rules-hold "" "$(python3 -I "$PCHK" "$PWF" 2>&1)"
  pbreak() { # NAME SED-EXPRESSION REGEX-FOR-THE-COMPLAINT
    sed "$2" "$PWF" > "$T/pwf-$1.yml"
    check_has "publish-workflow-checker-catches-$1" "$(python3 -I "$PCHK" "$T/pwf-$1.yml" 2>&1)" "$3"
  }
  pbreak on-push 's/^  workflow_dispatch:$/  push:\n  workflow_dispatch:/' 'something other than the button'
  pbreak on-schedule 's/^  workflow_dispatch:$/  schedule:\n    - cron: "0 3 * * *"\n  workflow_dispatch:/' 'something other than the button'
  pbreak more-actions 's/^  actions: read.*$/  actions: write/' 'permissions must be exactly'
  pbreak more-packages 's/^  contents: write.*$/  contents: write\n  packages: write/' 'permissions must be exactly'
  pbreak read-only 's/^  contents: write.*$/  contents: read/' 'permissions must be exactly'
  pbreak a-secret 's#github.token#secrets.PERSONAL_TOKEN#' 'a secret other than the token'
  pbreak third-party 's#^    steps:$#    steps:\n      - uses: someone/else@v1#' 'not published by GitHub'
  pbreak unversioned 's#^    steps:$#    steps:\n      - uses: actions/checkout#' 'without a version'
  pbreak injection 's#^          set -eu$#          echo ${{ inputs.tag }}#' 'expression inside a script'
  pbreak tag-typed-in-text 's#TAG: ${{ inputs.tag }}#TAG: v1#' 'TAG must come from'
  pbreak no-repository '/^          GH_REPO:/d' 'GH_REPO must be the repository'
  pbreak no-prerelease 's/flags=--prerelease; fi/flags=; fi/' 'marked as a pre-release'
  pbreak box-comes-unticked 's/^        default: true$/        default: false/' 'comes ticked'
  pbreak box-not-checked '/^          case \$PRERELEASE in /d' 'box for the pre-release must be checked'
  pbreak box-typed-in-text 's#PRERELEASE: ${{ inputs.prerelease }}#PRERELEASE: false#' 'PRERELEASE must come from'
  pbreak name-not-the-version '/^          \[ "\$TAG" = "v\$osv" \]/d' 'called v and the version'
  pbreak version-not-read 's#contents/image/settings.sh?ref=#contents/README.md?ref=#' 'read from image/settings.sh'
  pbreak no-checksum 's#^          sha256sum -c SHA256SUMS$#          true#' 'SHA256SUMS before'
  pbreak any-workflow 's#build-iso.yml#other.yml#g' 'build recipe may be published'
  pbreak any-conclusion 's#\[ "\$conclusion" = success \]#true#' 'went green'
  pbreak no-timeout '/timeout-minutes/d' 'needs a timeout'
  pbreak third-box 's#^      tag:$#      sneaky:\n        required: false\n        type: string\n      tag:#' 'exactly run_id, tag and prerelease'

  # what the script does: its text is taken out of the recipe and run with a stand-in for gh
  python3 -I - "$PWF" "$T/pub-step.sh" "$T/pub-repo" <<'EOF'
import sys, yaml
doc = yaml.safe_load(open(sys.argv[1], encoding="utf-8"))
step = doc["jobs"]["publish"]["steps"][0]
open(sys.argv[2], "w", encoding="utf-8").write(step["run"])
# what the recipe gives gh to read the repository from (the test's repository is x/y)
open(sys.argv[3], "w", encoding="utf-8").write("x/y" if "github.repository" in str(step["env"].get("GH_REPO", "")) else "")
EOF
  PGHREPO=$(cat "$T/pub-repo")
  check publish-recipe-gives-gh-its-repository "x/y" "$PGHREPO"
  PB=$T/pubbin
  mkdir -p "$PB"
  cat > "$PB/gh" <<'EOF'
#!/bin/sh
echo "gh $*" >> "$FAKE_LOG"
# like the real gh: outside a copy of the repository it must be told which repository is meant
case "$1" in release|run)
  [ -n "${GH_REPO:-}" ] || { echo "failed to run git: fatal: not a git repository (or any of the parent directories): .git" >&2; exit 1; } ;;
esac
case "$1 $2" in
  "api repos/x/y/actions/runs/123") printf 'completed\tsuccess\t.github/workflows/build-iso.yml\tabc123\n' ;;
  "api repos/x/y/actions/runs/124") printf 'completed\tfailure\t.github/workflows/build-iso.yml\tabc123\n' ;;
  "api repos/x/y/actions/runs/125") printf 'completed\tsuccess\t.github/workflows/other.yml\tabc123\n' ;;
  "api repos/x/y/actions/runs/126") printf 'in_progress\t\t.github/workflows/build-iso.yml\tabc123\n' ;;
  "api repos/x/y/contents/image/settings.sh?ref=abc123")
    case "${FAKE_OSV:-0.1.0}" in none) echo "gh: Not Found (HTTP 404)" >&2; exit 1 ;; esac
    printf '#!/bin/sh\n# image settings\nIMAGE_NAME="personal-os"\nOS_VERSION="%s"\nUPDATE_URL="https://example.invalid/"\n' "${FAKE_OSV:-0.1.0}" ;;
  "release view") [ "$3" = v9.9.9 ] ;;
  "run download")
    while [ "$#" -gt 0 ]; do [ "$1" = --dir ] && d=$2; shift; done
    if [ "${FAKE_DOWNLOAD:-good}" != none ]; then
      echo "the image" > "$d/personal-os-1-amd64.iso"
      (cd "$d" && sha256sum personal-os-1-amd64.iso > SHA256SUMS)
    fi
    [ "${FAKE_DOWNLOAD:-good}" != corrupt ] || echo "changed" > "$d/personal-os-1-amd64.iso"
    [ "${FAKE_DOWNLOAD:-good}" != two ] || echo "more" > "$d/personal-os-2-amd64.iso"
    exit 0 ;;
  "release create") echo "created" ;;
  *) echo "stand-in gh: not expected: $*" >&2; exit 9 ;;
esac
EOF
  chmod +x "$PB/gh"
  pubrun() { # RUN_ID TAG [HOW THE DOWNLOAD GOES] [VERSION INSIDE THE IMAGE] [PRERELEASE BOX] -> $OUT, $RC, $PLOG (what the stand-in was asked), $PDIR
    PDIR=$(mktemp -d "$T/pubrun.XXXXXX")
    PLOG=$PDIR/gh.log
    : > "$PLOG"
    OUT=$(cd "$PDIR" && env PATH="$PB:$PATH" GH_TOKEN=x GH_REPO="$PGHREPO" GITHUB_REPOSITORY=x/y RUN_ID="$1" TAG="$2" \
      PRERELEASE="${5-true}" FAKE_OSV="${4:-0.1.0}" FAKE_DOWNLOAD="${3:-good}" FAKE_LOG="$PLOG" bash -e "$T/pub-step.sh" 2>&1); RC=$?
  }
  made() { grep -c '^gh release create' "$PLOG"; }

  pubrun 123 v0.1.0
  check publish-good-exit 0 "$RC"
  check_has publish-good-says "$OUT" '^Published: v0\.1\.0$'
  check publish-good-made-one 1 "$(made)"
  check_has publish-good-pre-release "$(grep '^gh release create' "$PLOG")" \
    '^gh release create v0\.1\.0 personal-os-0\.1\.0-amd64\.iso SHA256SUMS --target abc123 --prerelease --title Personal OS v0\.1\.0 --notes-file notes\.md$'
  check publish-image-has-the-version-in-its-name yes "$([ -f "$PDIR/image/personal-os-0.1.0-amd64.iso" ] && [ ! -f "$PDIR/image/personal-os-1-amd64.iso" ] && echo yes || echo no)"
  check_has publish-sums-name-the-new-file "$(cat "$PDIR/image/SHA256SUMS")" '^[0-9a-f]{64}  personal-os-0\.1\.0-amd64\.iso$'
  check publish-sums-match-the-new-file "personal-os-0.1.0-amd64.iso: OK" "$(cd "$PDIR/image" && sha256sum -c SHA256SUMS 2>&1)"
  check_has publish-notes-say-the-version "$(cat "$PDIR/image/notes.md")" 'Version inside this image: 0\.1\.0'
  check_has publish-notes-say-pre-release "$(cat "$PDIR/image/notes.md")" 'This is a pre-release\.'
  check_has publish-notes-say-what-was-not-tried "$(cat "$PDIR/image/notes.md")" 'Not tested:\*\* real computers'
  check_has publish-notes-give-the-sum "$(cat "$PDIR/image/notes.md")" 'SHA-256 of the image file: `[0-9a-f]{64}`'
  pubrun 123 v0.1.0 good 0.1.0 false
  check publish-normal-exit 0 "$RC"
  check_has publish-normal-says "$OUT" '^Published: v0\.1\.0$'
  check_has publish-normal-release "$(grep '^gh release create' "$PLOG")" \
    '^gh release create v0\.1\.0 personal-os-0\.1\.0-amd64\.iso SHA256SUMS --target abc123 --title Personal OS v0\.1\.0 --notes-file notes\.md$'
  check_lacks publish-normal-release-is-not-marked "$(grep '^gh release create' "$PLOG")" 'prerelease'
  check_lacks publish-normal-notes-are-not-pre-release "$(cat "$PDIR/image/notes.md")" 'This is a pre-release'
  check_has publish-normal-notes-say-so "$(cat "$PDIR/image/notes.md")" 'This is a normal release'
  check_has publish-normal-notes-keep-the-warning "$(cat "$PDIR/image/notes.md")" 'erases the disk that you choose'
  pubrun 123 v0.9.0
  check publish-other-name-than-version-exit 1 "$RC"
  check_has publish-other-name-than-version-says "$OUT" 'must be called v0\.1\.0'
  check publish-other-name-than-version-nothing-made 0 "$(made)"
  pubrun 123 v0.1.0 good none
  check publish-version-unreadable-exit 1 "$RC"
  check_has publish-version-unreadable-says "$OUT" 'Could not read OS_VERSION'
  check publish-version-unreadable-nothing-made 0 "$(made)"
  pubrun 123 v0.1.0 good 0.1.0 maybe
  check publish-box-not-yes-no-exit 1 "$RC"
  check_has publish-box-not-yes-no-says "$OUT" 'must be true or false'
  check publish-box-not-yes-no-asked-nothing 0 "$(wc -l < "$PLOG" | tr -d ' ')"
  pubrun 123 v0.1.0 good 0.1.0 'true;touch pwned'
  check publish-box-with-semicolon-exit 1 "$RC"
  check publish-box-with-semicolon-ran-nothing no "$([ -e "$PDIR/pwned" ] && echo yes || echo no)"
  pubrun 123 v0.1.0 good 0.1.0 ''
  check publish-box-empty-exit 1 "$RC"
  _repo=$PGHREPO; PGHREPO=
  pubrun 123 v0.1.0
  PGHREPO=$_repo
  check publish-without-repository-exit 1 "$RC"
  check_has publish-without-repository-says "$OUT" 'not a git repository'
  check publish-without-repository-nothing-made 0 "$(made)"
  pubrun 124 v0.1.0
  check publish-failed-build-exit 1 "$RC"
  check_has publish-failed-build-says "$OUT" 'did not go green'
  check publish-failed-build-nothing-made 0 "$(made)"
  pubrun 126 v0.1.0
  check publish-running-build-exit 1 "$RC"
  check publish-running-build-nothing-made 0 "$(made)"
  pubrun 125 v0.1.0
  check publish-other-recipe-exit 1 "$RC"
  check_has publish-other-recipe-says "$OUT" 'not a build of the image'
  check publish-other-recipe-nothing-made 0 "$(made)"
  pubrun 12a v0.1.0
  check publish-letters-in-number-exit 1 "$RC"
  check publish-letters-in-number-asked-nothing 0 "$(wc -l < "$PLOG" | tr -d ' ')"
  pubrun '' v0.1.0
  check publish-no-number-exit 1 "$RC"
  pubrun 123 ''
  check publish-no-name-exit 1 "$RC"
  pubrun 123 -v1
  check publish-name-with-dash-first-exit 1 "$RC"
  pubrun 123 'v1;touch pwned'
  check publish-name-with-semicolon-exit 1 "$RC"
  check publish-name-with-semicolon-ran-nothing no "$([ -e "$PDIR/pwned" ] && echo yes || echo no)"
  pubrun 123 'v1$(touch pwned)'
  check publish-name-with-substitution-exit 1 "$RC"
  check publish-name-with-substitution-ran-nothing no "$([ -e "$PDIR/pwned" ] && echo yes || echo no)"
  pubrun 123 'v1 two'
  check publish-name-with-space-exit 1 "$RC"
  pubrun 123 "$(printf 'x%.0s' $(seq 1 41))"
  check publish-long-name-exit 1 "$RC"
  check_has publish-long-name-says "$OUT" 'too long'
  pubrun 123 v9.9.9 good 9.9.9
  check publish-taken-name-exit 1 "$RC"
  check_has publish-taken-name-says "$OUT" 'exists already'
  check publish-taken-name-nothing-made 0 "$(made)"
  pubrun 123 v0.1.0 corrupt
  check publish-changed-image-exit 1 "$RC"
  check_has publish-changed-image-says "$OUT" 'FAILED'
  check publish-changed-image-nothing-made 0 "$(made)"
  pubrun 123 v0.1.0 two
  check publish-two-images-exit 1 "$RC"
  check_has publish-two-images-says "$OUT" 'exactly one image'
  check publish-two-images-nothing-made 0 "$(made)"
  pubrun 123 v0.1.0 none
  check publish-no-image-exit 1 "$RC"
  check publish-no-image-nothing-made 0 "$(made)"
else
  echo "SKIP publish workflow checks: python3 with PyYAML, or bash, is not available"
fi

# ---- 13c. the recipe that publishes an update of Personal OS --------------------------
# It holds the most dangerous secret of the project (the key that signs updates), so its rules
# (check-update-workflow.py) are strict, and the step that guards the build is run with stand-ins.

UWF=$REPO/.github/workflows/publish-update.yml
check update-workflow-exists yes "$([ -f "$UWF" ] && echo yes || echo no)"
if command -v python3 >/dev/null 2>&1 && python3 -I -c 'import yaml' 2>/dev/null; then
  UCHK=$HERE/check-update-workflow.py
  check update-workflow-rules-hold "" "$(python3 -I "$UCHK" "$UWF" 2>&1)"
  ubreak() { # NAME SED-EXPRESSION REGEX-FOR-THE-COMPLAINT
    sed "$2" "$UWF" > "$T/uwf-$1.yml"
    check_has "update-workflow-checker-catches-$1" "$(python3 -I "$UCHK" "$T/uwf-$1.yml" 2>&1)" "$3"
  }
  ubreak on-push 's/^  workflow_dispatch:$/  push:\n  workflow_dispatch:/' 'something other than the button'
  ubreak on-schedule 's/^  workflow_dispatch:$/  schedule:\n    - cron: "0 3 * * *"\n  workflow_dispatch:/' 'something other than the button'
  ubreak on-release 's/^  workflow_dispatch:$/  release:\n  workflow_dispatch:/' 'something other than the button'
  ubreak more-permissions 's/^  contents: write.*$/  contents: write\n  packages: write/' 'permissions must be exactly'
  ubreak id-token 's/^  contents: write.*$/  contents: write\n  id-token: write/' 'permissions must be exactly'
  ubreak read-only 's/^  contents: write.*$/  contents: read/' 'permissions must be exactly'
  ubreak another-secret 's#github.token#secrets.PERSONAL_TOKEN#' 'a secret other than UPDATE_SIGNING_KEY'
  ubreak key-twice 's#^          GH_TOKEN: ${{ github.token }}#          GH_TOKEN: ${{ github.token }}\n          OTHER: ${{ secrets.UPDATE_SIGNING_KEY }}#' 'named exactly once'
  ubreak key-in-the-text 's#^          set -eu$#          echo ${{ secrets.UPDATE_SIGNING_KEY }}#' 'named exactly once|expression inside a script'
  ubreak key-in-the-wrong-step 's#UPDATE_SIGNING_KEY: ${{ secrets.UPDATE_SIGNING_KEY }}#UPDATE_SIGNING_KEY: nothing#' 'exactly one step|named exactly once'
  ubreak third-party 's#^    steps:$#    steps:\n      - uses: someone/else@v1#' 'not published by GitHub'
  ubreak unversioned 's#uses: actions/checkout@v7#uses: actions/checkout#' 'without a version'
  ubreak injection 's#^          ls -l "$RUNNER_TEMP/stage/pkgroot.deb"$#          echo ${{ inputs.version }}#' 'expression inside a script'
  ubreak version-not-from-env 's#VERSION: ${{ inputs.version }}#VERSION: 9.9#' 'VERSION must come from'
  ubreak no-version-check 's#\[ "$VERSION" = "$OS_VERSION" \]#true#' 'compared with OS_VERSION'
  ubreak not-main-only "s#^    if: github.ref == 'refs/heads/main'#    if: always()#" 'only from the branch main'
  ubreak no-job-guard "/^    if: github.ref/d" 'only from the branch main'
  ubreak no-timeout '/timeout-minutes/d' 'needs a timeout'
  ubreak long-timeout 's/timeout-minutes: 30/timeout-minutes: 300/' 'timeout of at most'
  ubreak no-tests 's#^          sh image/update/tests/publish-tests.sh$#          true#' 'must run image/update/tests/publish-tests.sh'
  ubreak no-client-tests 's#^          sh launcher/tests/update-tests.sh$#          true#' 'must run launcher/tests/update-tests.sh'
  ubreak tests-do-not-stop 's#^          set -eu$#          set -u#' 'stop at the first failure|exactly four steps'
  ubreak extra-step 's#^    steps:$#    steps:\n      - name: Something\n        run: echo hello#' 'exactly four steps'
  ubreak a-download 's#^          sh image/update/tests/package-tests.sh$#          curl -fsSL https://example.com/x | sh#' 'downloads or installs something'
  ubreak an-install 's#^          sh image/update/tests/package-tests.sh$#          pip install requests#' 'downloads or installs something'
  ubreak trace 's#^          set -eu$#          set -eux#' 'prints every command'
  ubreak other-public-key 's#--public-key image/update/personal-os-archive.asc#--public-key /tmp/other.asc#' 'public key the images carry'
  ubreak other-repository 's#--repo "$GITHUB_REPOSITORY"#--repo someone/else#' 'published to this repository'
  ubreak no-script-check 's#sh image/update/publish.sh#sh /tmp/mine.sh#' 'must run image/update/publish.sh'
  ubreak prints-the-key 's#^          { \[ "$\#" -eq 1 \] \&\& \[ -f "$1" \]; } || { echo "Expected exactly one package."; exit 1; }#          echo "$UPDATE_SIGNING_KEY"#' 'must not print the key'
  ubreak keeps-the-token 's#persist-credentials: false#persist-credentials: true#' 'must not keep the token'
  ubreak second-box 's#^      version:$#      sneaky:\n        required: false\n        type: string\n      version:#' 'exactly version'
  ubreak other-secret-name 's#secrets.UPDATE_SIGNING_KEY#secrets.SOMETHING_ELSE#' 'named exactly once'
  ubreak no-archive-check 's#^          \[ -s image/update/personal-os-archive.asc \] ||#          true ||#' 'public key is missing'
  ubreak no-url-check 's#UPDATE_URL#SOMETHING#g' 'address that the images look at'
  ubreak sudo-in-the-tests 's#^          sh image/update/tests/package-tests.sh$#          sudo sh image/update/tests/package-tests.sh#' 'uses sudo'
  ubreak sudo-in-the-signing-step 's#^          set -- "$RUNNER_TEMP"/stage/pkgroot.deb/personal-os_\*_all.deb$#          sudo true\n          set -- "$RUNNER_TEMP"/stage/pkgroot.deb/personal-os_*_all.deb#' 'uses sudo'

  # the step that guards the build: its text is taken out of the recipe and run with a stand-in for image/build.sh
  python3 -I - "$UWF" "$T/upd-build-step.sh" <<'EOF'
import sys, yaml
doc = yaml.safe_load(open(sys.argv[1], encoding="utf-8"))
steps = doc["jobs"]["publish"]["steps"]
open(sys.argv[2], "w", encoding="utf-8").write([s for s in steps if "--stage-only" in str(s.get("run", ""))][0]["run"])
EOF
  ubuild() { # VERSION OS_VERSION UPDATE_URL HAVE-KEY -> $OUT, $RC, $UDIR
    UDIR=$(mktemp -d "$T/updbuild.XXXXXX")
    mkdir -p "$UDIR/image/update" "$UDIR/tmp"
    printf 'OS_VERSION="%s"\nUPDATE_URL="%s"\n' "$2" "$3" > "$UDIR/image/settings.sh"
    if [ "$4" = yes ]; then echo "public key" > "$UDIR/image/update/personal-os-archive.asc"; fi
    printf '#!/bin/sh\necho "build.sh $*" >> "%s/calls"\nmkdir -p "$WORK/pkgroot.deb"\n' "$UDIR" > "$UDIR/image/build.sh"
    OUT=$(cd "$UDIR" && env VERSION="$1" RUNNER_TEMP="$UDIR/tmp" GITHUB_REPOSITORY=me/project bash -e "$T/upd-build-step.sh" 2>&1); RC=$?
  }
  GOODURL=https://github.com/me/project/releases/download/update-stable/
  ubuild 0.2.0 0.2.0 "$GOODURL" yes
  check update-build-good-exit 0 "$RC"
  check update-build-good-ran-the-build "build.sh --stage-only" "$(cat "$UDIR/calls" 2>/dev/null)"
  ubuild 0.2.1 0.2.0 "$GOODURL" yes
  check update-build-other-version-exit 1 "$RC"
  check_has update-build-other-version-says "$OUT" 'is not OS_VERSION'
  check update-build-other-version-built-nothing no "$([ -e "$UDIR/calls" ] && echo yes || echo no)"
  ubuild 0.2.0 0.2.0 https://github.com/other/place/releases/download/update-stable/ yes
  check update-build-other-address-exit 1 "$RC"
  check_has update-build-other-address-says "$OUT" 'not the address of this repository'
  ubuild 0.2.0 0.2.0 "$GOODURL" no
  check update-build-no-public-key-exit 1 "$RC"
  check_has update-build-no-public-key-says "$OUT" 'is missing'
  for bad in '' 'v0.2.0' '0.2.0;touch pwned' '0.2.0 x' '$(touch pwned)' '-1'; do
    ubuild "$bad" 0.2.0 "$GOODURL" yes
    check "update-build-bad-version-[$bad]-exit" 1 "$RC"
    check "update-build-bad-version-[$bad]-ran-nothing" no "$([ -e "$UDIR/pwned" ] || [ -e "$UDIR/calls" ] && echo yes || echo no)"
  done
else
  echo "SKIP update workflow checks: python3 with PyYAML is not available"
fi

# ---- 13d. the recipe that looks at the desktop, the web browser and Wine in the cloud -----------
# A throw-away tool: it may only read the repository, uses no secret, and runs plain Debian 13 containers.
# (check-desktop-workflow.py); each copy below breaks one rule and the checker must say so.

DWF=$REPO/.github/workflows/desktop-check.yml
check desktop-workflow-exists yes "$([ -f "$DWF" ] && echo yes || echo no)"
if command -v python3 >/dev/null 2>&1 && python3 -I -c 'import yaml' 2>/dev/null; then
  DCHK=$HERE/check-desktop-workflow.py
  check desktop-workflow-rules-hold "" "$(python3 -I "$DCHK" "$DWF" 2>&1)"
  dbreak() { # NAME SED-EXPRESSION REGEX-FOR-THE-COMPLAINT
    sed "$2" "$DWF" > "$T/dwf-$1.yml"
    check_has "desktop-workflow-checker-catches-$1" "$(python3 -I "$DCHK" "$T/dwf-$1.yml" 2>&1)" "$3"
  }
  dbreak pull-request 's/^  workflow_dispatch:$/  pull_request:\n  workflow_dispatch:/' 'something other than the button or a push'
  dbreak schedule 's/^  workflow_dispatch:$/  schedule:\n    - cron: "0 3 * * *"\n  workflow_dispatch:/' 'something other than the button or a push'
  dbreak no-button 's/^  workflow_dispatch:$//' 'something other than the button or a push'
  dbreak push-main 's/^      - desktop-check$/      - main/' 'only on the branch desktop-check'
  dbreak push-second-branch 's/^      - desktop-check$/      - desktop-check\n      - main/' 'only on the branch desktop-check'
  dbreak push-any-branch "s/^      - desktop-check\$/      - '**'/" 'only on the branch desktop-check'
  dbreak push-tags 's/^    branches:$/    tags: ["*"]\n    branches:/' 'only on the branch desktop-check'
  dbreak push-paths 's/^    branches:$/    paths: ["x"]\n    branches:/' 'only on the branch desktop-check'
  dbreak an-input 's/^  workflow_dispatch:$/  workflow_dispatch:\n    inputs:\n      x:\n        type: string/' 'must ask for nothing'
  dbreak write-permission 's/^  contents: read$/  contents: write/' "permissions must be exactly"
  dbreak more-permissions 's/^  contents: read$/  contents: read\n  packages: write/' "permissions must be exactly"
  dbreak a-secret 's#^          mkdir -p out$#          echo ${{ secrets.TOKEN }}#' 'uses secrets'
  dbreak the-token 's#^          persist-credentials: false$#          persist-credentials: false\n          token: ${{ github.token }}#' 'uses the token of the run'
  dbreak third-party 's#uses: actions/upload-artifact@v7#uses: someone/else@v1#' 'not published by GitHub'
  dbreak unversioned 's#uses: actions/checkout@v7#uses: actions/checkout#' 'without a version'
  dbreak keeps-the-token 's#persist-credentials: false#persist-credentials: true#' 'must not keep the token'
  dbreak no-timeout '/timeout-minutes/d' 'needs a timeout'
  dbreak long-timeout 's/timeout-minutes: 30/timeout-minutes: 600/' 'timeout of at most'
  dbreak not-ubuntu 's/runs-on: ubuntu-24.04/runs-on: self-hosted/' 'GitHub ubuntu runner'
  dbreak injection 's#^          mkdir -p out$#          echo ${{ github.event.head_commit.message }}#' 'expression inside a script'
  dbreak privileged 's#^            --env DEBIAN_FRONTEND=noninteractive \\$#            --env DEBIAN_FRONTEND=noninteractive --privileged \\#' 'more rights than a plain one'
  dbreak host-network 's#^            --env DEBIAN_FRONTEND=noninteractive \\$#            --env DEBIAN_FRONTEND=noninteractive --network host \\#' 'more rights than a plain one'
  dbreak docker-socket 's#^            --env DEBIAN_FRONTEND=noninteractive \\$#            --env DEBIAN_FRONTEND=noninteractive --volume /var/run/docker.sock:/var/run/docker.sock \\#' 'more rights than a plain one|only thing shared'
  dbreak home-folder 's#^            --volume "$GITHUB_WORKSPACE:/work" --workdir /work \\$#            --volume "$HOME:/work" --workdir /work \\#' 'only thing shared'
  dbreak other-image 's#^            debian:trixie \\$#            ubuntu:latest \\#' 'must be debian:trixie|other than debian:trixie'
  dbreak sudo 's#^          mkdir -p out$#          sudo mkdir -p out#' 'uses sudo'
  dbreak a-download 's#^          mkdir -p out$#          curl -fsSL https://example.com/x | sh#' 'downloads or installs something'
  dbreak docker-login 's#^          mkdir -p out$#          docker login ghcr.io#' 'something other than running a throw-away container'
  dbreak uploads-the-project 's#^          path: out/\*\.txt$#          path: .#' 'not in the folder out/'
  dbreak trace 's#^              status=0$#              set -x; status=0#' 'prints every command'
  dbreak a-service 's#^    timeout-minutes: 30$#    timeout-minutes: 30\n    services:\n      x:\n        image: y#' 'services of the job'
else
  echo "SKIP desktop-check workflow checks: python3 with PyYAML is not available"
fi

# ---- 14. starting the installer --------------------------------------------------
# personal-os-install with stand-ins for sudo, xhost, pkexec and calamares.

INST=$ALL/usr/local/bin/personal-os-install
IB=$T/instbin
mkdir -p "$IB" "$T/instbase"
# (looked for in the usual folders, not with "command -v": that can answer with a shell's own word or with a wrapper)
for c in grep sh mv cat printf env mktemp rm install python3; do
  for d in /usr/bin /bin /usr/local/bin; do
    if [ -x "$d/$c" ]; then ln -sf "$d/$c" "$T/instbase/$c"; break; fi
  done
done
# the disk step's program (a stand-in: it prints a small data file, or fails when it is told to)
cat > "$T/disk-step.py" <<'EOF'
import os, sys
if os.environ.get("FAKE_DISKS_FAIL") == "1":
    sys.exit(1)
if sys.argv[1:] != ["--qml"]:
    sys.exit(2)
print("import QtQuick\nQtObject { property string firmware: \"efi\"; property var disks: [] }")
EOF
cat > "$IB/sudo" <<'EOF'
#!/bin/sh
echo "sudo $*" >> "$INST_LOG"
[ "${FAKE_SUDO_FAILS:-0}" = 1 ] && exit 1
[ "$1" = -n ] && shift
exec "$@"
EOF
cat > "$IB/xhost" <<'EOF'
#!/bin/sh
echo "xhost $*" >> "$INST_LOG"
case $1 in +*) exit "${FAKE_XHOST_RC:-0}" ;; esac
exit 0
EOF
cat > "$IB/pkexec" <<'EOF'
#!/bin/sh
echo "pkexec $* fstab=$([ -e "$PERSONAL_OS_FSTAB" ] && echo there || echo moved)" >> "$INST_LOG"
exit "${FAKE_PKEXEC_RC:-0}"
EOF
printf '#!/bin/sh\nexit 0\n' > "$IB/calamares"
chmod 0755 "$IB"/*
echo "BOOT_IMAGE=/live/vmlinuz boot=live components" > "$T/cmdline.live"
echo "BOOT_IMAGE=/vmlinuz root=/dev/sda2 ro" > "$T/cmdline.disk"

inst() { # runs the launcher; extra environment comes first, then its arguments
  : > "$T/inst.log"
  printf 'overlay / overlay rw 0 0\n' > "$T/fstab"
  rm -f "$T/fstab.orig.calamares"
  [ -n "${INST_KEEP_RUN:-}" ] || rm -rf "$T/run"
  rm -rf "$T/inst-tmp"
  mkdir -p "$T/inst-tmp"
  OUT_I=$(env INST_LOG="$T/inst.log" PATH="$IB:$T/instbase" DISPLAY=:0 TMPDIR="$T/inst-tmp" \
    PERSONAL_OS_CMDLINE="$T/cmdline.live" PERSONAL_OS_FSTAB="$T/fstab" \
    PERSONAL_OS_DISK_STEP="$T/disk-step.py" PERSONAL_OS_RUN_DIR="$T/run" "$@" 2>&1)
  RC_I=$?
}
# what the launcher asked of sudo and the others, one line each, without the two lines that write the disks' data file
# (their temporary file name is not the same each time; the tests below look at those lines on their own)
instlog() { tr '\n' '|' < "$T/inst.log" | sed 's#^sudo -n install -d -m 0755 [^|]*|sudo -n rm -f -- [^|]*|sudo -n install -m 0644 [^|]*|##'; }
instlog_all() { tr '\n' '|' < "$T/inst.log"; }

inst sh "$INST"
check install-exit 0 "$RC_I"
check install-steps-in-order \
  "sudo -n mv -- $T/fstab $T/fstab.orig.calamares|xhost +si:localuser:root|pkexec calamares fstab=moved|xhost -si:localuser:root|sudo -n mv -- $T/fstab.orig.calamares $T/fstab|" \
  "$(instlog)"
check install-fstab-back "overlay / overlay rw 0 0" "$(cat "$T/fstab")"
check install-no-fstab-copy-left no "$([ -e "$T/fstab.orig.calamares" ] && echo yes || echo no)"
# the disks' data file for the page about drives: written first, by the administrator's sudo, where only that account can change it
check_has install-disk-list-lines "$(instlog_all)" "^sudo -n install -d -m 0755 $T/run\|sudo -n rm -f -- $T/run/choice\.ini\|sudo -n install -m 0644 [^|]* $T/run/disks\.qml\|sudo -n mv"
check install-disk-list-written "import QtQuick
QtObject { property string firmware: \"efi\"; property var disks: [] }" "$(cat "$T/run/disks.qml")"
# a choice that the page made in an earlier try is taken away before the installer starts
INST_KEEP_RUN=1
mkdir -p "$T/run" && echo "[drives]" > "$T/run/choice.ini"
inst sh "$INST"
INST_KEEP_RUN=
check install-old-choice-taken-away no "$([ -e "$T/run/choice.ini" ] && echo yes || echo no)"
check install-old-choice-taken-away-and-goes-on 0 "$RC_I"
check install-disk-list-folder-mode 755 "$(stat -c %a "$T/run")"
check install-disk-list-file-mode 644 "$(stat -c %a "$T/run/disks.qml")"
check install-disk-list-no-temporary-left 0 "$(find "$T/inst-tmp" -type f | wc -l)"
inst FAKE_PKEXEC_RC=7 sh "$INST"
check install-passes-installer-status 7 "$RC_I"
check_has install-still-undoes-after-failure "$(instlog)" 'xhost -si:localuser:root\|sudo -n mv -- .*fstab\.orig\.calamares .*fstab\|$'
inst FAKE_PKEXEC_RC=126 sh "$INST"
check install-not-authorised-status 126 "$RC_I"
check_has install-not-authorised-says "$OUT_I" 'administrator rights were not given'
inst sh "$INST" -d
check_has install-passes-arguments "$(instlog)" 'pkexec calamares -d '

inst PERSONAL_OS_CMDLINE="$T/cmdline.disk" sh "$INST"
check install-refuses-installed-system 1 "$RC_I"
check install-refuses-installed-system-untouched "" "$(instlog)"
inst DISPLAY= sh "$INST"
check install-needs-desktop 2 "$RC_I"
check_has install-needs-desktop-says "$OUT_I" 'from the desktop'
check install-needs-desktop-untouched "" "$(instlog)"
inst FAKE_XHOST_RC=1 sh "$INST"
check install-xhost-fails 3 "$RC_I"
check_lacks install-xhost-fails-no-installer "$(instlog)" 'pkexec'
check install-xhost-fails-fstab-back "overlay / overlay rw 0 0" "$(cat "$T/fstab")"
check_lacks install-xhost-fails-no-revoke "$(instlog)" 'xhost -si'
# sudo refuses (should not happen in the live session): the page would have no disks, so the installer does not start
inst FAKE_SUDO_FAILS=1 sh "$INST"
check install-sudo-refused 3 "$RC_I"
check_has install-sudo-refused-says "$OUT_I" 'could not write the list of disks'
check_lacks install-sudo-refused-no-installer "$(instlog_all)" 'pkexec'
check_lacks install-sudo-refused-no-xhost "$(instlog_all)" 'xhost'
check install-sudo-refused-no-temporary-left 0 "$(find "$T/inst-tmp" -type f | wc -l)"
# the program that lists the disks fails, or is not there
inst FAKE_DISKS_FAIL=1 sh "$INST"
check install-disk-program-fails 3 "$RC_I"
check_has install-disk-program-fails-says "$OUT_I" 'could not read the list of disks'
check install-disk-program-fails-untouched "" "$(instlog_all)"
check install-disk-program-fails-no-temporary-left 0 "$(find "$T/inst-tmp" -type f | wc -l)"
inst PERSONAL_OS_DISK_STEP="$T/not-there.py" sh "$INST"
check install-disk-program-missing 3 "$RC_I"
check_has install-disk-program-missing-says "$OUT_I" "disk step is missing"
check install-disk-program-missing-untouched "" "$(instlog_all)"
for missing in calamares pkexec xhost sudo; do
  mv "$IB/$missing" "$T/$missing.away"
  inst sh "$INST"
  mv "$T/$missing.away" "$IB/$missing"
  check "install-missing-$missing" 3 "$RC_I"
  check_has "install-missing-$missing-says" "$OUT_I" "'$missing' is not on this image"
done
mv "$T/instbase/python3" "$T/python3.away"
inst sh "$INST"
mv "$T/python3.away" "$T/instbase/python3"
check install-missing-python3 3 "$RC_I"
check_has install-missing-python3-says "$OUT_I" "'python3' is not on this image"
# the menu entry and the launcher agree on the name
check install-menu-entry 1 "$(grep -c '<command>personal-os-install</command>' "$ALL/etc/skel/.config/labwc/menu.xml")"

# ---- 15. the installer's settings -------------------------------------------------

# Debian's list uses "remove", which fails the whole installation when apt does
# not know one name; ours must use try_remove and take the installer off too.
PKGCONF=$ALL/etc/calamares/modules/packages.conf
if command -v python3 >/dev/null 2>&1 && python3 -I -c 'import yaml' 2>/dev/null; then
  got=$(python3 -I -c '
import sys, yaml
d = yaml.safe_load(open(sys.argv[1]))
ops = d["operations"]
keys = sorted(k for op in ops for k in op)
names = [n for op in ops for v in op.values() for n in v]
print(d["backend"], ",".join(keys), " ".join(names))' "$PKGCONF" 2>&1)
  check installer-removal-list \
    "apt try_remove live-boot live-boot-initramfs-tools live-config live-config-systemd live-tools user-setup calamares-settings-debian calamares qml6-module-qtquick-window qml6-module-qtquick qml6-module-qtcore x11-xserver-utils cpp cpp-14 cpp-x86-64-linux-gnu cpp-14-x86-64-linux-gnu" \
    "$got"
  # Qt parts the package list names for the installer alone leave with it:
  # named packages are not cleaned up by themselves.
  missing=
  grep -E '^(qml6?-|x11-xserver-utils$)' "$REPO"/image/config/package-lists/personal-os.list.chroot > "$T/qt-parts"
  while read -r p; do
    case " $got " in *" $p "*) ;; *) missing="$missing $p" ;; esac
  done < "$T/qt-parts"
  check installer-takes-its-qt-parts-along "" "$missing"
  check installer-qt-parts-listed 4 "$(wc -l < "$T/qt-parts" | tr -d ' ')"
else
  echo "SKIP installer removal list: python3 with PyYAML is not available"
fi

# The account rules: Debian's file, with a minimum length for the password.
USERSCONF=$ALL/etc/calamares/modules/users.conf
if command -v python3 >/dev/null 2>&1 && python3 -I -c 'import yaml' 2>/dev/null; then
  got=$(python3 -I -c '
import sys, yaml
d = yaml.safe_load(open(sys.argv[1]))
r = d["passwordRequirements"]
print(r.get("nonempty"), r["minLength"], ",".join(r["libpwquality"]), d["allowWeakPasswords"], d["allowWeakPasswordsDefault"],
      d["setRootPassword"], d["sudoersGroup"], "sudo" in d["defaultGroups"], "autologin" in d["defaultGroups"])' "$USERSCONF" 2>&1)
  check installer-password-rules "None 8 minlen=8,minclass=0 False False False sudo True False" "$got"
fi
check_has guard-hook-checks-users-conf "$(cat "$T/work/config/hooks/live/5150-personal-os-installer.hook.chroot")" '^owned /etc/calamares/modules/users\.conf$'

# The last package-source step: keep the image's own list, never write plain http.
SF=$ALL/usr/share/calamares/helpers/calamares-sources-final
check sources-final-executable yes "$([ -x "$SF" ] && echo yes || echo no)"
check_lacks sources-final-no-http "$(grep -v '^[[:space:]]*#' "$SF")" 'http://|backports|deb-src'
check_lacks sources-final-no-placeholders "$(cat "$SF")" '@[A-Z]+@'
SB2=$T/sfbin
mkdir -p "$SB2"
printf '#!/bin/sh\necho "proc on %s/proc type proc (rw)"\necho "sysfs on /sys type sysfs (rw)"\n' "$T/calamares-root-x" > "$SB2/mount"
chmod 0755 "$SB2/mount"
sf() { PATH="$SB2:$PATH" sh "$SF"; }
rm -rf "$T/calamares-root-x"; mkdir -p "$T/calamares-root-x/etc/apt/sources.list.d"
printf 'deb https://example.invalid/debian trixie main\n' > "$T/calamares-root-x/etc/apt/sources.list"
sf; check sources-final-exit 0 "$?"
check sources-final-keeps-list "deb https://example.invalid/debian trixie main" "$(cat "$T/calamares-root-x/etc/apt/sources.list")"
rm -f "$T/calamares-root-x/etc/apt/sources.list"
sf
check sources-final-writes-when-missing \
  "deb https://deb.debian.org/debian/ trixie main non-free-firmware|deb https://deb.debian.org/debian/ trixie-updates main non-free-firmware|deb https://deb.debian.org/debian-security/ trixie-security main non-free-firmware|" \
  "$(tr '\n' '|' < "$T/calamares-root-x/etc/apt/sources.list")"
rm -f "$T/calamares-root-x/etc/apt/sources.list"
printf 'Types: deb\n' > "$T/calamares-root-x/etc/apt/sources.list.d/debian.sources"
sf
check sources-final-respects-other-format no "$([ -e "$T/calamares-root-x/etc/apt/sources.list" ] && echo yes || echo no)"
# the installer's mount is not there: nothing may be written anywhere
printf '#!/bin/sh\necho "proc on /proc type proc (rw)"\n' > "$SB2/mount"
rm -rf "$T/calamares-root-x"
sf; check sources-final-no-target-exit 0 "$?"
check sources-final-no-target-writes-nothing no "$([ -e "$T/calamares-root-x" ] && echo yes || echo no)"
# a mirror with odd characters must not reach the generated file
out=$(sed 's|^IMAGE_MIRROR=.*|IMAGE_MIRROR="https://x/$(id)/"|' "$REPO/image/settings.sh" > "$T/bad-settings.sh"; \
      rm -rf "$T/badrepo"; mkdir -p "$T/badrepo"; cp -R "$REPO/image" "$REPO/launcher" "$REPO/security" "$T/badrepo/"; \
      cp "$T/bad-settings.sh" "$T/badrepo/image/settings.sh"; WORK="$T/badwork" sh "$T/badrepo/image/build.sh" --stage-only 2>&1); rc=$?
check build-refuses-odd-mirror 1 "$rc"
check_has build-refuses-odd-mirror-says "$out" 'may hold only letters'

# The build stops if Debian moves the two files we replace.
GUARD=$T/work/config/hooks/live/5150-personal-os-installer.hook.chroot
check guard-hook-staged yes "$([ -x "$GUARD" ] && echo yes || echo no)"
check_has guard-hook-checks-packages-conf "$(cat "$GUARD")" '^owned /etc/calamares/modules/packages\.conf$'
check_has guard-hook-checks-helper "$(cat "$GUARD")" '^owned /usr/share/calamares/helpers/calamares-sources-final$'

# ---- 16. desktop and firewall details found by running the real programs ----------

check_has desktop-background-colour-has-hash "$(cat "$OV/etc/skel/.config/labwc/autostart")" "^ *swaybg -c '#[0-9a-f]{6}' "
check_has desktop-keeps-x11-helper "$(tr -d ' \n' < "$OV/etc/skel/.config/labwc/rc.xml")" '<core>.*<xwaylandPersistence>yes</xwaylandPersistence>.*</core>'

# Scroll bars are always shown: set for programs started from the desktop
# (environment) and for all others, such as ones started as administrator.
check_has desktop-scroll-bars-shown-env "$(cat "$OV/etc/skel/.config/labwc/environment")" '^GTK_OVERLAY_SCROLLING=0$'
for v in 3.0 4.0; do
  check_has "desktop-scroll-bars-shown-gtk-$v" "$(cat "$OV/etc/gtk-$v/settings.ini" 2>&1)" '^gtk-overlay-scrolling *= *false$'
  check "desktop-gtk-$v-settings-section" "[Settings]" "$(grep -v '^#' "$OV/etc/gtk-$v/settings.ini" 2>&1 | head -n 1)"
done

# ---- the look ("Dawn"): wallpaper, rail, window theme, icons, names ---------------
AUTOSTART=$OV/etc/skel/.config/labwc/autostart
WALL=$OV/usr/share/personal-os/wallpaper.jpg
check_has look-wallpaper-line "$(cat "$AUTOSTART")" "^ *swaybg -c '#[0-9a-f]{6}' -i /usr/share/personal-os/wallpaper\.jpg -m fill "
# the picture chosen in Settings comes first; the line above is what is left without that helper
check_has look-wallpaper-chosen-first "$(cat "$AUTOSTART")" '^  personal-os-look start$'
check look-wallpaper-is-jpeg ffd8ff "$(od -An -tx1 -N3 "$WALL" 2>/dev/null | tr -d ' \n')"
check look-wallpaper-is-small yes "$([ "$(wc -c < "$WALL")" -lt 400000 ] && echo yes || echo no)"

# every picture the rail's style asks for is in the image
sed -n 's/.*url("\([^"]*\)").*/\1/p' "$RAILCSS" | sort -u > "$T/rail-pictures"
check look-rail-has-a-style-sheet yes "$([ -s "$T/rail-pictures" ] && echo yes || echo no)"
missing=
while read -r u; do
  [ -s "$OV$u" ] || missing="$missing $u"
done < "$T/rail-pictures"
check look-rail-pictures-present "" "$missing"
check_has look-rail-has-pictures "$(grep -c 'url("/usr/share/personal-os/shell/' "$RAILCSS")" '^[1-9][0-9]$'

# what the rail starts is either in the package lists or a program of ours
sed -n 's/.*"on-click": "\([^" ]*\).*/\1/p' "$RAIL" | sort -u > "$T/rail-programs"
check look-rail-starts-programs yes "$([ -s "$T/rail-programs" ] && echo yes || echo no)"
missing=
while read -r c; do
  case $c in
    activate|close) ;;                       # things the window list does itself
    wpctl) grep -qx wireplumber "$REPO"/image/config/package-lists/*.list.chroot || missing="$missing $c" ;;
    personal-os-*) [ -x "$OV/usr/local/bin/$c" ] || missing="$missing $c" ;;
    *) grep -qx "$c" "$REPO"/image/config/package-lists/*.list.chroot || missing="$missing $c" ;;
  esac
done < "$T/rail-programs"
check look-rail-programs-exist "" "$missing"
# what the desktop's keyboard shortcuts and its right-click menu start is in
# the package lists too, or a program of ours (the desktop's built-in sound
# keys call amixer, which is not in the image: ours must not)
missing=
for f in rc.xml menu.xml; do
  sed -n 's/.*<command>\([^ <]*\).*/\1/p' "$OV/etc/skel/.config/labwc/$f"
done | sort -u > "$T/desktop-programs"
while read -r c; do
  case $c in
    wpctl) grep -qx wireplumber "$REPO"/image/config/package-lists/*.list.chroot || missing="$missing $c" ;;
    systemctl) ;;                            # part of the base system
    personal-os-*) [ -x "$OV/usr/local/bin/$c" ] || missing="$missing $c" ;;
    *) grep -qx "$c" "$REPO"/image/config/package-lists/*.list.chroot || missing="$missing $c" ;;
  esac
done < "$T/desktop-programs"
check desktop-shortcut-programs-exist "" "$missing"
check desktop-sound-keys-are-ours 0 "$(grep -c '<command>.*\(amixer\|bemenu\)' "$OV/etc/skel/.config/labwc/rc.xml" | tr -d ' ')"
for key in XF86_AudioRaiseVolume XF86_AudioLowerVolume XF86_AudioMute XF86_MonBrightnessUp XF86_MonBrightnessDown C-A-Delete C-w; do
  check "desktop-key-$key" 1 "$(grep -c "<keybind key=\"$key\">" "$OV/etc/skel/.config/labwc/rc.xml")"
done
# The rail the way it comes is a bar along the bottom of the screen, as a taskbar is: no width of its own (it takes the screen's),
# and a list at each end (the launcher and the open windows at the left; the network, the sound and the clock at the right)
check_has look-rail-is-at-the-bottom "$(cat "$RAIL")" '"position": "bottom"'
check look-rail-bar-takes-the-whole-width 0 "$(grep -c '"width"' "$RAIL" | tr -d ' ')"
check look-rail-bar-keeps-the-edge-clear 1 "$(grep -c '"margin-bottom": 0,' "$RAIL" | tr -d ' ')"

# The clock: the hour over the minutes, as two parts. Each text has to begin
# with a time code right after "{:"; the panel on the image (0.12) shows
# nothing at all for a text such as "{:<span>%H</span>}".
# the window that asks for the password is a dialog, not a program to switch to
check_has look-rail-leaves-out-password-window "$(tr -d ' \n' < "$RAIL")" '"ignore-list":\["lxpolkit"\]'
check look-rail-clock-parts "clock#hour clock#minute {:%H} {:%M}" "$(python3 - "$RAIL" <<'EOF'
import json, sys
rail = json.load(open(sys.argv[1]))
clocks = [m for key in ("modules-left", "modules-center", "modules-right") for m in rail.get(key, []) if m.split("#")[0] == "clock"]
print(" ".join(clocks), " ".join(rail[m]["format"] for m in clocks))
EOF
)"
check look-rail-time-texts-start-with-a-code "" "$(python3 - "$RAIL" <<'EOF'
import json, re, sys
rail = json.load(open(sys.argv[1]))
for name, part in rail.items():
    if name.split("#")[0] != "clock":
        continue
    for key, text in part.items():
        if "format" in key:
            for spec in re.findall(r"\{:([^}]*)\}", text):
                if not spec.startswith("%"):
                    print(name, key, text)
EOF
)"

# Window names the rail maps to one of our menu entries (the installer calls
# its window "io.calamares.calamares"): the entry has to be in the image, and
# so has the program it starts, or the entry counts as not there at all.
check look-rail-mapped-windows "" "$(python3 - "$ALL" "$RAIL" <<'EOF'
import json, os, re, sys
root = sys.argv[1]
rail = json.load(open(sys.argv[2]))
mapping = rail["wlr/taskbar"].get("app_ids-mapping", {})
if "io.calamares.calamares" not in mapping:
    print("the installer's window is not mapped")
for window, entry in sorted(mapping.items()):
    paths = [root + "/usr/share/applications/%s.desktop" % entry, root + "/usr/local/share/applications/%s.desktop" % entry]
    found = [p for p in paths if os.path.isfile(p)]
    if not found:
        print(window, "-> no menu entry", entry)
        continue
    text = open(found[0]).read()
    program = re.search(r"^Exec=(\S+)", text, re.M)
    icon = re.search(r"^Icon=(\S+)", text, re.M)
    if not program or not os.access(root + "/usr/local/bin/" + program.group(1), os.X_OK):
        print(window, "-> the entry's program is not in the image")
    if not icon or not os.path.isfile(root + "/usr/share/icons/hicolor/48x48/apps/%s.png" % icon.group(1)):
        print(window, "-> the entry's icon is not in the image")
EOF
)"

# the window theme: named in the desktop's settings, with all its button pictures
THEME=$OV/usr/share/themes/PersonalOS/labwc
check_has look-theme-chosen "$(tr -d ' \n' < "$OV/etc/skel/.config/labwc/rc.xml")" '<theme>.*<name>PersonalOS</name>.*<layout>menu:iconify,max,close</layout>.*</theme>'
missing=
for b in close close_hover max max_hover max_toggled max_toggled_hover iconify iconify_hover; do
  for st in active inactive; do
    [ "$(od -An -tx1 -N4 "$THEME/$b-$st.png" 2>/dev/null | tr -d ' \n')" = 89504e47 ] || missing="$missing $b-$st"
  done
done
check look-theme-buttons-present "" "$missing"
check look-theme-lines-wellformed "" "$(grep -v '^#' "$THEME/themerc" | grep -v '^$' | grep -Ev '^[a-z][a-zA-Z.-]*: (#[0-9a-f]{6}([0-9a-f]{2})?|[0-9]+|center|left|right|yes|no)$' | head -n 3)"

# program icons, in three sizes, and the general names that point to them
missing=
for size in 48 64 128; do
  for n in personal-os personal-os-files personal-os-terminal personal-os-web personal-os-settings personal-os-usb system-file-manager utilities-terminal; do
    [ -s "$OV/usr/share/icons/hicolor/${size}x${size}/apps/$n.png" ] || missing="$missing $size/$n"
  done
done
check look-program-icons-present "" "$missing"

# friendlier names in the launcher, and nothing there that is not for people
APPS=$ALL/usr/local/share/applications
check look-files-name "Name=Files" "$(grep '^Name=' "$APPS/pcmanfm.desktop")"
check look-terminal-name "Name=Terminal" "$(grep '^Name=' "$APPS/foot.desktop")"
for hidden in footclient foot-server pcmanfm-desktop-pref htop calamares-install-debian; do
  check "look-hidden-$hidden" "NoDisplay=true" "$(grep '^NoDisplay=' "$APPS/$hidden.desktop" 2>&1)"
done
if command -v desktop-file-validate >/dev/null 2>&1; then
  for f in "$APPS"/*.desktop; do
    check "look-desktop-file-$(basename "$f")" "" "$(desktop-file-validate "$f" 2>&1 | head -n 3)"
  done
fi
missing=
for f in "$APPS"/*.desktop "$ALL"/usr/share/applications/*.desktop; do
  icon=$(sed -n 's/^Icon=//p' "$f")
  [ -z "$icon" ] || [ -s "$OV/usr/share/icons/hicolor/48x48/apps/$icon.png" ] || missing="$missing $icon"
done
check look-launcher-icons-exist "" "$missing"

# the system font: installed (variable form), and named the same everywhere
check look-font-in-package-list 1 "$(grep -cx fonts-inter-variable "$REPO"/image/config/package-lists/personal-os.list.chroot)"
# (the rule's file name has to sort before Debian's first rule for plain fonts, 57-dejavu-sans.conf)
check look-font-rule-comes-first "56-personal-os.conf" "$(cd "$OV/etc/fonts/conf.d" && for f in *personal-os*.conf; do printf '%s\n' "$f"; done | tr '\n' ' ' | sed 's/ $//')"
check_has look-font-rule "$(tr -d ' \n' < "$OV/etc/fonts/conf.d/56-personal-os.conf")" '<family>Inter</family><prefer><family>InterVariable</family>'
check look-font-gtk "gtk-font-name = Inter Variable 10.5" "$(grep '^gtk-font-name' "$OV/etc/gtk-3.0/settings.ini")"
check_has look-font-launcher "$(cat "$RH/.config/fuzzel/fuzzel.ini")" '^font=Inter Variable:size=[0-9]+$'
check_has look-gtk-dark "$(cat "$OV/etc/gtk-3.0/settings.ini")" '^gtk-application-prefer-dark-theme = true$'
check look-gtk-colours-there yes "$([ "$(grep -c '@pos_sun' "$RH/.config/gtk-3.0/gtk.css")" -gt 5 ] && echo yes || echo no)"

# the power button's list, with stand-ins: each choice does its one thing
mkdir -p "$T/powbin"
for c in swaylock labwc systemctl; do
  printf '#!/bin/sh\necho "%s $*" >> "$POWLOG"\n' "$c" > "$T/powbin/$c"
  chmod +x "$T/powbin/$c"
done
POWER=$OV/usr/local/bin/personal-os-power
for choice in "Lock" "Log out" "Restart" "Shut down" "" "Something else"; do
  if [ -n "$choice" ]; then
    printf '#!/bin/sh\ncat >/dev/null\necho "%s"\n' "$choice" > "$T/powbin/fuzzel"
  else
    printf '#!/bin/sh\ncat >/dev/null\nexit 1\n' > "$T/powbin/fuzzel"     # closed without choosing
  fi
  chmod +x "$T/powbin/fuzzel"
  : > "$T/pow.log"
  POWLOG="$T/pow.log" PATH="$T/powbin:/usr/bin:/bin" sh "$POWER"; rc=$?
  case $choice in
    Lock)        want="swaylock -f" ;;
    "Log out")   want="labwc --exit" ;;
    Restart)     want="systemctl reboot" ;;
    "Shut down") want="systemctl poweroff" ;;
    *)           want="" ;;
  esac
  check "look-power-$(printf '%s' "${choice:-none}" | tr ' ' '-')" "0 $want" "$rc $(cat "$T/pow.log")"
done
rm -f "$T/powbin/fuzzel"
POWLOG="$T/pow.log" PATH="$T/powbin" /bin/sh "$POWER" 2>/dev/null; check look-power-needs-launcher 3 "$?"
check look-power-offers-four "Lock Log out Restart Shut down" "$(sed -n "s/^choice=\$(printf '\(.*\)\\\\n' |\$/\1/p" "$POWER" | sed 's/\\n/ /g')"
# the Start menu opens at the bottom (the look's file says so); this short list stays in the middle of the screen
check_has look-power-list-stays-in-the-middle "$(cat "$POWER")" 'fuzzel --dmenu .*--anchor center'
# With a word it does that one thing at once, with no list and no launcher (the Power page of Settings asks first and then
# calls it this way); more than one word, or a word that is none of the four, does nothing and says so.
for w in lock logout restart shutdown; do
  : > "$T/pow.log"
  POWLOG="$T/pow.log" PATH="$T/powbin:/usr/bin:/bin" sh "$POWER" "$w"; rc=$?
  case $w in
    lock) want="swaylock -f" ;; logout) want="labwc --exit" ;; restart) want="systemctl reboot" ;; shutdown) want="systemctl poweroff" ;;
  esac
  check "look-power-word-$w" "0 $want" "$rc $(cat "$T/pow.log")"
done
for bad in reboot Lock "Shut down" ""; do
  : > "$T/pow.log"
  POWLOG="$T/pow.log" PATH="$T/powbin:/usr/bin:/bin" sh "$POWER" "$bad" 2>/dev/null; rc=$?
  check "look-power-word-[$bad]-is-refused" "2 " "$rc $(cat "$T/pow.log")"
done
: > "$T/pow.log"
POWLOG="$T/pow.log" PATH="$T/powbin:/usr/bin:/bin" sh "$POWER" lock logout 2>/dev/null; rc=$?
check look-power-two-words-are-refused "2 " "$rc $(cat "$T/pow.log")"
check_has look-power-refusal-says "$(POWLOG="$T/pow.log" PATH="$T/powbin:/usr/bin:/bin" sh "$POWER" reboot 2>&1 >/dev/null)" 'say one of: lock, logout, restart, shutdown'

# the drawings can be made again: the generator names every picture that is kept
if command -v python3 >/dev/null 2>&1; then
  check look-art-generator-compiles "" "$(python3 -I -c 'import ast,sys; ast.parse(open(sys.argv[1]).read())' "$REPO/image/art/make-art.py" 2>&1 | tail -n 1)"
  check look-art-names-match "" "$(python3 -I - "$REPO/image/art/make-art.py" "$OV" <<'EOF' 2>&1
import importlib.util, os, sys
spec = importlib.util.spec_from_file_location("art", sys.argv[1]); art = importlib.util.module_from_spec(spec); spec.loader.exec_module(art)
root = sys.argv[2]
want = {"usr/share/personal-os/shell/%s.png" % n for n in art.SHELL}
want |= {"usr/share/themes/PersonalOS/labwc/%s-%s.png" % (n, st) for n in art.BUTTONS for st in ("active", "inactive")}
want |= {"usr/share/icons/hicolor/%dx%d/apps/%s.png" % (sz, sz, n) for sz in (48, 64, 128) for n in list(art.APPS) + list(art.ALIASES)}
have = set()
for top in ("usr/share/personal-os/shell", "usr/share/themes/PersonalOS/labwc", "usr/share/icons/hicolor"):
    for folder, _, files in os.walk(os.path.join(root, top)):
        have |= {os.path.relpath(os.path.join(folder, f), root) for f in files if f.endswith(".png")}
for name in sorted(want ^ have)[:6]:
    print(("not drawn: " if name in want else "not from the generator: ") + name)
EOF
)"
fi

# The start-up file, run with stand-ins: the screen locks by itself on an
# installed system but not in the live session, whose password is public. The
# look tool (the staged one) starts the wallpaper and the lock timer, and tells
# the live session from an installed system by the kernel's command line.
mkdir -p "$T/autobin" "$T/autohome"
for c in swaybg waybar lxpolkit mako swayidle; do
  printf '#!/bin/sh\necho "%s $*" >> "$AUTOLOG"\n' "$c" > "$T/autobin/$c"
  chmod +x "$T/autobin/$c"
done
for c in pkill makoctl labwc xdg-user-dirs-update; do
  printf '#!/bin/sh\nexit 0\n' > "$T/autobin/$c"
  chmod +x "$T/autobin/$c"
done
printf '#!/bin/sh\nexec python3 "%s" "$@"\n' "$OV/usr/local/bin/personal-os-look" > "$T/autobin/personal-os-look"
chmod +x "$T/autobin/personal-os-look"
# the program that keeps the screen unlocked while a song or a video plays: the staged one is what the lock timer calls
printf '#!/bin/sh\nexec sh "%s" "$@"\n' "$OV/usr/local/bin/personal-os-idle" > "$T/autobin/personal-os-idle"
chmod +x "$T/autobin/personal-os-idle"
printf 'BOOT_IMAGE=/live/vmlinuz boot=live quiet splash\n' > "$T/cmdline.live"
printf 'BOOT_IMAGE=/boot/vmlinuz-6.12 root=UUID=1234 ro quiet splash\n' > "$T/cmdline.installed"
for mode in live installed; do
  if [ "$mode" = live ]; then want=4; else want=5; fi
  : > "$T/auto.$mode.log"
  rm -rf "$T/autohome/$mode"
  mkdir -p "$T/autohome/$mode"
  cp -R "$OV/etc/skel/." "$T/autohome/$mode/"
  env -u XDG_CONFIG_HOME -u XDG_CACHE_HOME HOME="$T/autohome/$mode" WAYLAND_DISPLAY=wayland-test AUTOLOG="$T/auto.$mode.log" \
    PERSONAL_OS_LOOK_ALLOW_ROOT=1 PERSONAL_OS_SHARE="$OV/usr/share/personal-os" PERSONAL_OS_CMDLINE="$T/cmdline.$mode" \
    PATH="$T/autobin:/usr/bin:/bin" sh "$AUTOSTART" >"$T/auto.$mode.out" 2>&1
  n=0
  while [ "$n" -lt 80 ] && [ "$(grep -vc '^pkill' "$T/auto.$mode.log")" -lt "$want" ]; do sleep 0.1; n=$((n + 1)); done
  sleep 0.3
done
check desktop-live-starts-four "lxpolkit mako swaybg waybar" "$(cut -d' ' -f1 "$T/auto.live.log" | sort | tr '\n' ' ' | sed 's/ $//')"
check desktop-installed-starts-five "lxpolkit mako swaybg swayidle waybar" "$(cut -d' ' -f1 "$T/auto.installed.log" | sort | tr '\n' ' ' | sed 's/ $//')"
check_has desktop-wallpaper-is-shown "$(cat "$T/auto.installed.log")" "^swaybg -c #[0-9a-f]{6} -i $OV/usr/share/personal-os/wallpaper\.jpg -m fill\$"
check desktop-starts-without-complaint "" "$(cat "$T/auto.live.out" "$T/auto.installed.out")"
# The locked screen shows the wallpaper and a ring that is always there: a
# plain dark screen looks like a PC that has stopped.
LOCK=$OV/etc/swaylock/config
check lock-screen-picture-exists yes "$(f=$(sed -n 's/^image=//p' "$LOCK"); [ -n "$f" ] && [ -s "$OV$f" ] && echo yes || echo no)"
check lock-screen-ring-always-there 1 "$(grep -cx 'indicator-idle-visible' "$LOCK")"
check lock-screen-fallback-colour 1 "$(grep -cx 'color=0d1522' "$LOCK")"
check lock-screen-lines-wellformed "" "$(grep -v '^#' "$LOCK" | grep -v '^$' | grep -Ev '^[a-z-]+(=[A-Za-z0-9 /._-]+)?$' | head -n 3)"
# the system's log has a size of its own: a program that logs a great deal cannot fill the disk
# (or the memory, in the live session, where the log is kept)
JOURNAL=$OV/etc/systemd/journald.conf.d/50-personal-os.conf
check_has journal-disk-cap "$(cat "$JOURNAL" 2>&1)" '^SystemMaxUse=100M$'
check_has journal-memory-cap "$(cat "$JOURNAL" 2>&1)" '^RuntimeMaxUse=32M$'
check_has journal-has-its-section "$(cat "$JOURNAL" 2>&1)" '^\[Journal\]$'
check_has desktop-installed-locks-after-5-minutes "$(cat "$T/auto.installed.log")" '^swayidle -w timeout 300 personal-os-idle lock resume personal-os-idle resume before-sleep swaylock -f$'
# menu entries and icons: this system's own (/usr/local/share) before Debian's,
# unless something (Flatpak, say) has already set the list
check_has desktop-own-entries-first "$(cat "$OV/usr/local/bin/personal-os-desktop")" '^export XDG_DATA_DIRS="\$\{XDG_DATA_DIRS:-/usr/local/share:/usr/share\}"$'
# the password prompt program: in the package list, and started with the desktop
check desktop-password-prompt-listed 1 "$(grep -cx lxpolkit "$REPO"/image/config/package-lists/personal-os.list.chroot)"
check_has desktop-password-prompt-started "$(cat "$AUTOSTART")" '^lxpolkit >/dev/null 2>&1 &$'
check_has desktop-lock-asks-the-kernel-line "$(cat "$OV/usr/local/bin/personal-os-look")" '"boot=live" in text\.split\(\)'
check_has firewall-answers-group-queries "$(cat "$OV/etc/nftables.conf")" 'icmpv6 type \{[^}]*mld-listener-query'

# The installer's look: the hook that changes two of Debian's settings files in
# place, run for real against made-up copies (inside bubblewrap).
LOOKHOOK=$T/work/config/hooks/live/5160-personal-os-installer-look.hook.chroot
check installer-look-hook-staged yes "$([ -x "$LOOKHOOK" ] && echo yes || echo no)"
BRAND=$ALL/etc/calamares/branding/personal-os
check_has installer-brand-name "$(cat "$BRAND/branding.desc")" '^    productName: +Personal OS$'
# The installed system is called Personal OS; the boot loader's folder on the
# EFI partition is kept "debian" by the hook below and by the start-up menu's
# settings, not by this name any more.
check_has installer-brand-system-name "$(cat "$BRAND/branding.desc")" '^    bootloaderEntryName: +Personal OS$'
# The image's copy names the version of the system that it puts on the disk (the build stamps it; the file in the
# tree stays valid as it is): the first page then reads "Welcome to the Personal OS 0.3.4 installer".
_osv=$(sed -n 's/^OS_VERSION="\([0-9][0-9.]*\)"$/\1/p' "$REPO/image/settings.sh" | head -n 1)
_osv_re=$(printf '%s' "$_osv" | sed 's/\./\\./g')
check_has installer-brand-says-the-version "$(cat "$BRAND/branding.desc")" '^    version: +"'"$_osv_re"'"$'
check_has installer-brand-says-the-short-version "$(cat "$BRAND/branding.desc")" '^    shortVersion: +"'"$_osv_re"'"$'
check_has installer-brand-says-the-versioned-name "$(cat "$BRAND/branding.desc")" '^    versionedName: +"Personal OS '"$_osv_re"'"$'
check_has installer-brand-says-the-short-versioned-name "$(cat "$BRAND/branding.desc")" '^    shortVersionedName: +"Personal OS '"$_osv_re"'"$'
check installer-brand-tree-file-keeps-its-plain-form 1 "$(grep -c '^    versionedName: *Personal OS$' "$REPO/image/config/includes.chroot/etc/calamares/branding/personal-os/branding.desc")"
check installer-brand-no-link "" "$(grep -E '^ +[a-zA-Z]+Url:' "$BRAND/branding.desc" | grep -v '""$')"
missing=
for f in logo.png welcome.png slide1.png show.qml; do [ -s "$BRAND/$f" ] || missing="$missing $f"; done
check installer-brand-files-present "" "$missing"
# The installer's style sheet: well-formed, with the "go on" button in the
# system's colour and the sidebar's list of steps left in the sidebar's colours
# (it is a list like any other, and turned white without its own rule).
QSS=$BRAND/stylesheet.qss
check installer-style-braces "ok" "$(python3 - "$QSS" <<'EOF'
import re, sys
text = re.sub(r"/\*.*?\*/", "", open(sys.argv[1]).read(), flags=re.S)
depth = 0
for ch in text:
    depth += ch == "{"
    depth -= ch == "}"
    if depth not in (0, 1):
        print("braces do not match"); break
else:
    rules = re.findall(r"([^{}]+)\{([^{}]*)\}", text)
    bad = [d.strip() for _, body in rules for d in body.split(";") if d.strip() and not re.match(r"^[a-z-]+\s*:\s*[^:;{}]+$", d.strip())]
    print("ok" if depth == 0 and rules and not bad else "not well-formed: %s" % bad[:2])
EOF
)"
check_has installer-style-next-button "$(cat "$QSS")" '^#view-button-next \{ background-color: #6cc4ff;'
check_has installer-style-keeps-sidebar "$(cat "$QSS")" '^#sidebarApp QListView \{ background-color: transparent;'
check installer-style-no-outside-files "" "$(grep -n 'url(' "$QSS")"
check installer-no-copied-settings "" "$(find "$ALL/etc/calamares" -maxdepth 1 -name settings.conf; find "$ALL/etc/calamares/modules" -name welcome.conf)"
if command -v bwrap >/dev/null 2>&1 && bwrap --ro-bind / / true 2>/dev/null; then
  mkcal() {     # a made-up /etc/calamares as Debian ships it, plus our branding folder
    rm -rf "$T/caletc"; mkdir -p "$T/caletc/calamares/modules" "$T/caletc/calamares/branding"
    ln -sfn caletc/calamares "$T/cal"
    cp -R "$BRAND" "$T/cal/branding/personal-os"
    printf '# Debian settings\n---\nsequence:\n- show:\n  - welcome\n- exec:\n  - partition\n  - a-new-debian-step\nbranding: debian\nprompt-install: false\n' > "$T/cal/settings.conf"
    printf '%s\n' '---' 'showSupportUrl:         true' 'showKnownIssuesUrl:     true' 'showReleaseNotesUrl:    true' 'requirements:' '    requiredStorage:    15' > "$T/cal/modules/welcome.conf"
    # as Debian 13 ships it (read from a real image on 9 December 2026)
    printf '%s\n' '---' 'efiBootLoader: "grub"' 'kernel: "/vmlinuz-linux"' 'timeout: "10"' 'grubInstall: "grub-install"' 'grubMkconfig: "grub-mkconfig"' 'grubCfg: "/boot/grub/grub.cfg"' 'installEFIFallback: true' > "$T/cal/modules/bootloader.conf"
  }
  lookhook() { bwrap --ro-bind / / --bind "$T/caletc" /etc --dev /dev sh "$LOOKHOOK" >"$T/look.out" 2>&1; }
  mkcal; lookhook
  check installer-look-exit 0 "$?"
  check installer-look-branding "branding: personal-os" "$(grep '^branding' "$T/cal/settings.conf")"
  check installer-look-keeps-debians-steps 1 "$(grep -c 'a-new-debian-step' "$T/cal/settings.conf")"
  check installer-look-no-links "false false false" "$(sed -n 's/^show[A-Za-z]*Url: *//p' "$T/cal/modules/welcome.conf" | tr '\n' ' ' | sed 's/ $//')"
  check installer-look-keeps-requirements 1 "$(grep -c 'requiredStorage:    15' "$T/cal/modules/welcome.conf")"
  check installer-look-internet-check-address '    internetCheckUrl: "https://deb.debian.org/"' "$(grep 'internetCheckUrl' "$T/cal/modules/welcome.conf")"
  check installer-look-internet-check-address-is-in-requirements "requirements: internetCheckUrl: requiredStorage:" "$(grep -A2 '^requirements:' "$T/cal/modules/welcome.conf" | sed 's/^ *//; s/ .*//' | tr '\n' ' ' | sed 's/ $//')"
  if python3 -I -c 'import yaml' 2>/dev/null; then
    check installer-look-welcome-still-yaml "15 https://deb.debian.org/ False" "$(python3 -I -c '
import sys, yaml
d = yaml.safe_load(open(sys.argv[1]))
print(d["requirements"]["requiredStorage"], d["requirements"]["internetCheckUrl"], d["showSupportUrl"])' "$T/cal/modules/welcome.conf" 2>&1)"
  fi
  check installer-look-leaves-nothing-behind "" "$(find "$T/cal/modules" -mindepth 1 -maxdepth 1 ! -name welcome.conf ! -name bootloader.conf -printf '%f\n')"
  check installer-look-efi-folder-stays-debian 'efiBootloaderId: "debian"' "$(grep '^efiBootloaderId' "$T/cal/modules/bootloader.conf")"
  check installer-look-keeps-debians-boot-settings 7 "$(grep -c -E '^(efiBootLoader|kernel|timeout|grubInstall|grubMkconfig|grubCfg|installEFIFallback):' "$T/cal/modules/bootloader.conf")"
  check installer-look-boot-settings-still-yaml ok "$(python3 - "$T/cal/modules/bootloader.conf" <<'EOF'
import re, sys
keys = [m.group(1) for line in open(sys.argv[1]) if (m := re.match(r"^([A-Za-z]+): \S", line))]
print("ok" if len(keys) == 8 and len(set(keys)) == 8 else "keys: %s" % keys)
EOF
)"
  mkcal; lookhook; lookhook
  check installer-look-twice-is-fine "0 1 1" "$? $(grep -c '^branding: personal-os$' "$T/cal/settings.conf") $(grep -c '^efiBootloaderId: "debian"$' "$T/cal/modules/bootloader.conf")"
  check installer-look-twice-one-internet-address 1 "$(grep -c 'internetCheckUrl' "$T/cal/modules/welcome.conf")"
  mkcal; sed -i 's|^    requiredStorage:|    internetCheckUrl: http://example.com\n    requiredStorage:|' "$T/cal/modules/welcome.conf"; lookhook
  check installer-look-internet-address-of-debian-is-replaced "0 1 1" "$? $(grep -c 'internetCheckUrl: "https://deb.debian.org/"' "$T/cal/modules/welcome.conf") $(grep -c 'internetCheckUrl' "$T/cal/modules/welcome.conf")"
  mkcal; printf '%s\n' '---' 'showSupportUrl: true' 'requirements: {}' > "$T/cal/modules/welcome.conf"; lookhook
  check installer-look-unknown-welcome-form-is-left-alone "0 0" "$? $(grep -c 'internetCheckUrl' "$T/cal/modules/welcome.conf")"
  mkcal; printf '%s\n' '---' 'showSupportUrl: true' 'requirements:' 'check: [ ram ]' > "$T/cal/modules/welcome.conf"; lookhook
  check installer-look-requirements-without-indent-is-left-alone "0 0" "$? $(grep -c 'internetCheckUrl' "$T/cal/modules/welcome.conf")"
  mkcal; printf '%s\n' '---' 'showSupportUrl: true' 'requirements:' '  # a note first' '  requiredStorage: 15' > "$T/cal/modules/welcome.conf"; lookhook
  check installer-look-two-space-form "0 1 1 15" "$? $(grep -c '^  internetCheckUrl: "https://deb.debian.org/"$' "$T/cal/modules/welcome.conf") $(grep -c 'internetCheckUrl' "$T/cal/modules/welcome.conf") $(sed -n 's/^  requiredStorage: //p' "$T/cal/modules/welcome.conf")"
  mkcal; echo 'efiBootloaderId: "something-else"' >> "$T/cal/modules/bootloader.conf"; lookhook
  check installer-look-efi-folder-set-right "0 1" "$? $(grep -c '^efiBootloaderId: "debian"$' "$T/cal/modules/bootloader.conf")"
  mkcal; rm -f "$T/cal/modules/bootloader.conf"; lookhook
  check installer-look-no-boot-settings-stops 1 "$?"
  check_has installer-look-no-boot-settings-says "$(cat "$T/look.out")" 'boot loader settings .* are not in the image'
  mkcal; sed -i '/^branding:/d' "$T/cal/settings.conf"; lookhook
  check installer-look-no-branding-line-stops 1 "$?"
  check_has installer-look-no-branding-line-says "$(cat "$T/look.out")" 'could not set the installer.s branding'
  mkcal; rm -rf "$T/cal/branding/personal-os"; lookhook
  check installer-look-no-branding-folder-stops 1 "$?"
  mkcal; echo 'showDonateUrl: true   # new' >> "$T/cal/modules/welcome.conf"; lookhook
  check installer-look-unknown-link-line-stops 1 "$?"
  check_has installer-look-unknown-link-says "$(cat "$T/look.out")" 'still has a link button'
else
  echo "SKIP installer look hook run: bubblewrap cannot be used here"
fi

# The trim hook, run for real against a made-up /usr/share (inside bubblewrap,
# so the real folder is never touched).
TRIM=$T/work/config/hooks/live/5400-personal-os-trim.hook.chroot
check_lacks trim-keeps-man-folders-text "$(cat "$TRIM")" 'rm -rf /usr/share/man'
if command -v bwrap >/dev/null 2>&1 && bwrap --ro-bind / / true 2>/dev/null; then
  FS=$T/fakeshare
  rm -rf "$FS"
  mkdir -p "$FS/doc/pkg" "$FS/doc/empty" "$FS/man/man1" "$FS/man/de/man1" "$FS/man/man3" "$FS/info" "$FS/lintian/overrides" "$FS/groff/1.23" "$FS/keep"
  : > "$FS/doc/pkg/copyright"; : > "$FS/doc/pkg/changelog.gz"; : > "$FS/doc/empty/README"
  : > "$FS/man/man1/ls.1.gz"; ln -s ls.1.gz "$FS/man/man1/dir.1.gz"; : > "$FS/man/de/man1/ls.1.gz"; : > "$FS/man/man3/x.3.gz"
  : > "$FS/info/dir"; : > "$FS/lintian/overrides/x"; : > "$FS/groff/1.23/f"; : > "$FS/keep/me"
  bwrap --ro-bind / / --bind "$FS" /usr/share --dev /dev sh "$TRIM" >"$T/trim.out" 2>&1
  check trim-exit 0 "$?"
  check trim-man-pages-gone 0 "$(find "$FS/man" \( -type f -o -type l \) | wc -l | tr -d ' ')"
  check trim-man-folders-kept "man1 man2 man3 man4 man5 man6 man7 man8" "$(find "$FS/man" -mindepth 1 -maxdepth 1 -printf '%f\n' | sort | tr '\n' ' ' | sed 's/ $//')"
  check trim-licence-kept yes "$([ -f "$FS/doc/pkg/copyright" ] && echo yes || echo no)"
  check trim-other-doc-gone "no no" "$([ -e "$FS/doc/pkg/changelog.gz" ] && echo yes || echo no) $([ -e "$FS/doc/empty" ] && echo yes || echo no)"
  check trim-info-lintian-groff-gone 0 "$(find "$FS/info" "$FS/lintian" "$FS/groff" -mindepth 1 | wc -l | tr -d ' ')"
  check trim-leaves-the-rest yes "$([ -f "$FS/keep/me" ] && echo yes || echo no)"
  # what the kept folders are for: a later package can link a manual page there
  if command -v update-alternatives >/dev/null 2>&1; then
    mkdir -p "$T/alt/a" "$T/alt/d" "$T/alt/bin" "$T/alt/jvm"
    printf '#!/bin/sh\n' > "$T/alt/jvm/java"; chmod 0755 "$T/alt/jvm/java"; : > "$T/alt/jvm/java.1.gz"
    update-alternatives --altdir "$T/alt/a" --admindir "$T/alt/d" --install "$T/alt/bin/java" java "$T/alt/jvm/java" 10 \
      --slave "$FS/man/man1/java.1.gz" java.1.gz "$T/alt/jvm/java.1.gz" >/dev/null 2>&1
    check trim-later-manual-link-works 0 "$?"
  fi
else
  echo "SKIP trim hook run: bubblewrap cannot be used here"
fi

# ---- 17. our reading of apt's settings agrees with apt's own ------------------------
# The audit reads the update origins as text. Where apt-config is installed,
# compare that reading with what apt itself makes of the same folders.
if command -v apt-config >/dev/null 2>&1; then
  uu_ours() { # TREE -> our list, sorted
    sed -n '/^uu_patterns() {$/,/^}$/p' "$AUDIT" > "$T/uu-fn.sh"
    # shellcheck disable=SC1091,SC2329  # the file is written just above; p is used by the function in it
    ( ROOT=$1; p() { printf '%s%s' "${ROOT%/}" "$1"; }; . "$T/uu-fn.sh"; uu_patterns ) | sort
  }
  uu_apts() { # TREE -> apt's list, sorted
    printf 'Dir::Etc::parts "%s/etc/apt/apt.conf.d";\nDir::Etc::main "/dev/null";\n' "$1" > "$T/apt-root.conf"
    APT_CONFIG="$T/apt-root.conf" apt-config dump 2>/dev/null |
      sed -n 's/^Unattended-Upgrade::\(Origins-Pattern\|Allowed-Origins\):: "\(.*\)";$/\2/p' | sort
  }
  n=0
  for fn in : m_uu_debian_default m_uu_extra_later m_uu_extra_append m_uu_clear_later m_uu_no_clear m_uu_google m_uu_ignored_name m_uu_commented; do
    n=$((n + 1))
    rm -rf "$T/m"; cp -R "$OV" "$T/m"; chmod -R u+rwX "$T/m"; M=$T/m
    "$fn"
    check "apt-agrees-on-origins-$n-${fn#m_uu_}" "$(uu_apts "$M")" "$(uu_ours "$M")"
  done
else
  echo "SKIP apt cross-check: apt-config is not installed"
fi

# ---- 18. the boot test's own parts -------------------------------------------------
# The boot test needs a built image and QEMU, so it runs in the cloud build.
# Its building blocks are checked here.
BT=$REPO/image/boot-test.py
if command -v python3 >/dev/null 2>&1; then
  got=$(python3 -I - "$BT" "$T/bt" <<'EOF' 2>&1
import contextlib, importlib.util, io, sys, zlib
spec = importlib.util.spec_from_file_location("bt", sys.argv[1]); bt = importlib.util.module_from_spec(spec); spec.loader.exec_module(bt)
print(" ".join(bt.keyname(c) for c in "sudo sh /dev/vda\n"))
w, h = 400, 300
night = bytes((20, 24, 44)) * (w * h)

def paint(picture, x0, y0, x1, y1, colour, round_=False):
    for y in range(y0, y1):
        for x in range(x0, x1):
            if not round_ or (x - (x0 + x1) // 2) ** 2 + (y - (y0 + y1) // 2) ** 2 <= ((x1 - x0) // 2) ** 2:
                picture[(y * w + x) * 3:(y * w + x) * 3 + 3] = bytes(colour)

bare = bytearray(night)                      # the sun button alone, as on a boot menu
paint(bare, 20, 40, 61, 81, (240, 201, 111), True)
img = bytearray(night)                       # the rail with its sun button
paint(img, 10, 20, 70, 190, bt.RAIL)
paint(img, 20, 40, 61, 81, (240, 201, 111), True)
marked = bytearray(img)                      # ... and the mark of the window in use, further down
paint(marked, 18, 150, 21, 190, (108, 196, 255))
wide = bytearray(img)                        # a band of gold is not the button
paint(wide, 10, 40, 78, 81, (240, 201, 111))
img = bytes(img)
print(bt.desktop_is_up(w, h, img), bt.desktop_is_up(w, h, bytes(marked)), bt.desktop_is_up(w, h, bytes(bare)),
      bt.desktop_is_up(w, h, bytes(wide)), bt.desktop_is_up(w, h, night), bt.desktop_is_up(w, h, bytes(w * h * 3)),
      bt.desktop_is_up(w, h, bytes((255, 255, 255)) * (w * h)))
# a picture whose first bytes look like white space must come through whole
tricky = bytes([10, 32, 9]) * (4 * 2)
print(bt.read_ppm(b"P6\n4 2\n255\n" + tricky) == (4, 2, tricky), bt.read_ppm(b"junk"), bt.read_ppm(b"P6\n4 2\n255\nshort"))
bt.save_png(sys.argv[2] + ".test.png", 4, 2, tricky)
data = open(sys.argv[2] + ".test.png", "rb").read()
print(data[:8] == b"\x89PNG\r\n\x1a\n", len(zlib.decompress(data[data.index(b"IDAT") + 4:-16])))
lines = bt.sketch(w, h, img).splitlines()
print(len(lines), sum(line.count("A") for line in lines), max(lines, key=lambda line: line.count("A"))[:16])
# a window appearing changes the screen; nothing happening does not
window = bytearray(img)
for y in range(40, 200):
    for x in range(100, 380):
        window[(y * w + x) * 3:(y * w + x) * 3 + 3] = b"\x24\x24\x24"
print(bt.changed((w, h, img), (w, h, img)), round(bt.changed((w, h, img), (w, h, bytes(window))), 2),
      bt.changed((w, h, img), (w + 1, h, img)), bt.changed((0, 0, b""), (w, h, img)))
print(bt.esc("/a,b/c.iso"))
# the wallpaper: sky blue towards the top left, the pale gold sun in the bottom right corner
sunny = bytearray(img)
for y in range(0, 60):
    for x in range(80, 200):
        sunny[(y * w + x) * 3:(y * w + x) * 3 + 3] = bytes((29, 78, 144))
for y in range(220, 300):
    for x in range(300, 400):
        sunny[(y * w + x) * 3:(y * w + x) * 3 + 3] = bytes((246, 221, 154))
print(bt.wallpaper_shown(w, h, bytes(sunny)), bt.wallpaper_shown(w, h, img), bt.wallpaper_shown(w, h, bytes(w * h * 3)),
      bt.wallpaper_shown(w, h, bytes((246, 221, 154)) * (w * h)), bt.wallpaper_shown(0, 0, b""))
good = """kernel: 6.12.1-amd64  firmware: uefi
user: uid=1000(user) gid=1000(user) groups=1000(user),27(sudo)
secure boot: on  lockdown: none [integrity] confidentiality
running labwc: 1
running waybar: 1
running the password prompt program: 1
desktop belongs to: user tty1  display: :0
system state: running
WARN  SUDO-5  the live session lets its user become administrator without a password
apt-get update: exit status 0 after 1 tries
chromium page: <html><head></head><body><p>page-ok</p></body></html>
sandbox: inside-ok 
web browser program says: chromium
web addresses open with: personal-os-browser.desktop; web pages: personal-os-browser.desktop
the Web entry starts: personal-os-browser %U; the browsers' own entries are out of the menu: 2 of 2
everyday files open with: the viewer and Notepad for 21 of 21; a program still with: personal-os-open.desktop
Notepad with a text file on the screen: status 124; without a screen: status 3; the bytes of the file after it: 61 20 6e 6f 74 65 0d 0a
the viewer would start: picture personal-os-run personal-os-browser --app=file:///tmp/viewer-check/A%20picture%20%231%20100%25.png; a kind that it does not show: status 4
the browser shows what the viewer hands it: picture: shown; document: shown; music: shown
the Web button of the rail: personal-os-run personal-os-browser
words for kinds of files: PC program / PC installer package / Phone app package / Software package / PC shortcut; kinds that name another system: 0 of 971
adding Chrome needs the administrator: personal-os-browser-install: this changes the system; it is started with the administrator's pass; the password action: org.personal-os.browser-install; the add-on for Chrome: background.js manifest.json platform.js 
the offer to add Chrome, in the live session or after an answer: status 0
window buttons in the settings store: appmenu:minimize,maximize,close
USB stick maker program: exit status 0
USB sticks offered: 1 usable, 0 not usable; disks that are no sticks offered: 0
USB stick listed: ok|/dev/sda|134217728|QEMU QEMU HARDDISK
writing the test image on /dev/sda: exit status 0; last line: DONE
the stick holds the image: yes
the stick's boot sector: 55aa
refusal of a disk that is no stick: personal-os-usb-write: /dev/vda is not the name of a whole USB stick or SD card (such as /dev/sdb or /dev/mmcblk0)
password action for writing sticks: org.personal-os.usb-write; the window's program: /usr/local/bin/personal-os-usb
the system's description: link ../usr/lib/os-release; name Personal OS; version 0.2.0; notes left: 0
the Command Prompt says: Personal OS [Version 0.4.4]
the Command Prompt lists the person's folder: Directory of C:\\Users\\user
the Command Prompt puts commands together: one,two
the Command Prompt entry: 1 window command; the picture: there; found by cmd: 1
the Start menu program with no Start menu open: exit status 0; menus open afterwards: 0
the Start menu settings of the person: the launcher reads them, exit status 0; 1 on-demand line
the desktop's keys and mouse use the Start menu program: 5 close lines, 2 key lines; the round button: 1
running calamares: 1
login manager: inactive; text login on the first console: active
start-up files hold: our picture 1, drivers that should stay out 0; graphics drivers in all 30, early ones for Intel, Radeon and Nvidia 3
start-up picture: active; it stays until the next screen draws: 1
command line: BOOT_IMAGE=/live/vmlinuz boot=live components hostname=personal-os username=user apparmor=1 security=apparmor init_on_alloc=1 slab_nomerge page_alloc.shuffle=1 randomize_kstack_offset=on vsyscall=none quiet splash loglevel=3 vt.global_cursor_default=0 systemd.show_status=0
screen locked: 0
screen size program: exit status 0; 1 screen(s), the first now at 1280x800 (the screen itself asks for 1280x800), offers 14 size(s), says it is a virtual PC: True
picture of the screen: exit status 0; 89504e470d0a1a0a; 51234 bytes
locking while something plays, with nothing playing: exit status 1 (1 means that nothing plays)
update timer: enabled active
update notice unit: enabled
update settings of the image: MODE=auto SECURITY=yes 
update timer times: { OnCalendar=*-*-* 03:00:00 ; next_elapse=Sat 2026-12-12 03:04:00 UTC }; after the start: { OnBootSec=15min }
notices program running: 1
update package: installed 0.2.0
update client says: No check has been made yet.
update client badge: {"text":"","class":"none","tooltip":""}
update version kept for going back: personal-os_0.2.0_all.deb """
chrome = good + """
add-chrome: exit status 0
chrome page: <html><head></head><body><p>page-ok</p></body></html>"""
print("good:", bt.judge(good, True, False, True), bt.judge(chrome, False, True, True))
print("bios needs no secure boot:", bt.judge(good.replace("secure boot: on", "secure boot: not known"), False, False, True))
for what, report, uefi, with_chrome, finished in (
        ("unfinished", good, True, False, False),
        ("secure boot off", good.replace("secure boot: on", "secure boot: off"), True, False, True),
        ("no desktop", good.replace("running labwc: 1", "running labwc: 0"), True, False, True),
        ("two panels", good.replace("running waybar: 1", "running waybar: 2"), True, False, True),
        ("no password prompt", good.replace("prompt program: 1", "prompt program: 0"), True, False, True),
        ("no user", good.replace("uid=1000(user)", "id: 'user': no such user"), True, False, True),
        ("root desktop", good.replace("belongs to: user tty1", "belongs to: root tty1"), True, False, True),
        ("no updates", good.replace("exit status 0 after 1", "exit status 100 after 3"), True, False, True),
        ("no page", good.replace("<p>page-ok</p>", ""), True, False, True),
        ("no sandbox", good.replace("sandbox: inside-ok", "sandbox: bwrap: no permission"), True, False, True),
        ("leaky sandbox", good.replace("inside-ok ", "inside-ok sees-home "), True, False, True),
        ("audit", good + "\nFAIL  FW-1  the firewall is not loaded", True, False, True),
        ("unit", good + "\nfailed unit: nftables.service loaded failed failed nftables", True, False, True),
        ("no installer", good.replace("calamares: 1", "calamares: 0"), True, False, True),
        ("rail part fails", good + "\nrail problem: [error] clock#hour: invalid format", True, False, True),
        ("rail part not made", good + "\nrail problem: [warning] module wlr/taskbar: no protocol", True, False, True),
        ("rail other words", good + "\nrail problem: [error] Can't open RFKILL control device\nrail: Task (1) setting app_id to foot", True, False, True),
        ("locked", good.replace("screen locked: 0", "screen locked: 1"), True, False, True),
        ("no list of screen sizes", good.replace("exit status 0; 1 screen(s), the first now at 1280x800 (the screen itself asks for 1280x800), offers 14 size(s), says it is a virtual PC: True", "exit status 3; unreadable: Expecting value: line 1 column 1"), True, False, True),
        ("screen size list without a size", good.replace("offers 14 size(s)", "offers 0 size(s)"), True, False, True),
        ("a virtual PC that the screen program does not know", good.replace("says it is a virtual PC: True", "says it is a virtual PC: False"), True, False, True),
        ("the browser program finds no browser", good.replace("web browser program says: chromium", "web browser program says: No web browser"), True, False, True),
        ("web pages open with another entry", good.replace("web pages: personal-os-browser.desktop", "web pages: chromium.desktop"), True, False, True),
        ("a browser's own entry stays in the menu", good.replace("out of the menu: 2 of 2", "out of the menu: 1 of 2"), True, False, True),
        ("a picture has no program", good.replace("the viewer and Notepad for 21 of 21", "the viewer and Notepad for 20 of 21 (x.jpg (image/jpeg): nothing)"), True, False, True),
        ("a film opens with the browser's own entry", good.replace("the viewer and Notepad for 21 of 21", "the viewer and Notepad for 20 of 21 (x.mp4 (video/mp4): chromium.desktop)"), True, False, True),
        ("the list of kinds cannot be read", good.replace("the viewer and Notepad for 21 of 21", "unreadable: No module named gi"), True, False, True),
        ("a text opens with nothing", good.replace("the viewer and Notepad for 21 of 21", "the viewer and Notepad for 20 of 21 (x.txt (text/plain): nothing)"), True, False, True),
        ("Notepad does not start", good.replace("on the screen: status 124", "on the screen: status 1"), True, False, True),
        ("Notepad opens without a screen", good.replace("without a screen: status 3", "without a screen: status 124"), True, False, True),
        ("Notepad changed the file by opening it", good.replace("the bytes of the file after it: 61 20 6e 6f 74 65 0d 0a", "the bytes of the file after it: 61 20 6e 6f 74 65 0a"), True, False, True),
        ("a program opens with the viewer", good.replace("a program still with: personal-os-open.desktop", "a program still with: personal-os-view.desktop"), True, False, True),
        ("the viewer hands a name over as it stands", good.replace("A%20picture%20%231%20100%25.png", "A picture #1 100%.png"), True, False, True),
        ("the viewer hands the file over as a tab", good.replace("personal-os-browser --app=file:///tmp/viewer-check", "personal-os-browser file:///tmp/viewer-check"), True, False, True),
        ("the viewer starts the browser outside the rules for apps", good.replace("picture personal-os-run personal-os-browser --app=", "picture personal-os-browser --app="), True, False, True),
        ("the viewer takes a kind that it cannot show", good.replace("a kind that it does not show: status 4", "a kind that it does not show: status 0"), True, False, True),
        ("the viewer is not there", good.replace("the viewer would start: picture personal-os-run personal-os-browser --app=file:///tmp/viewer-check/A%20picture%20%231%20100%25.png", "the viewer would start: runuser: failed to execute personal-os-view: No such file or directory"), True, False, True),
        ("the browser does not show the picture", good.replace("picture: shown; document: shown", "picture: NOT SHOWN (0 bytes); document: shown"), True, False, True),
        ("the browser does not show the document", good.replace("document: shown; music: shown", "document: NOT SHOWN (0 bytes); music: shown"), True, False, True),
        ("the browser does not play the sound", good.replace("document: shown; music: shown", "document: shown; music: NOT SHOWN (212 bytes)"), True, False, True),
        ("the rail's Web button starts Chromium itself", good.replace("the Web button of the rail: personal-os-run personal-os-browser", "the Web button of the rail: personal-os-run chromium"), True, False, True),
        ("no password action for adding Chrome", good.replace("the password action: org.personal-os.browser-install", "the password action: "), True, False, True),
        ("the offer to add Chrome speaks in the live session", good.replace("after an answer: status 0", "after an answer: status 1"), True, False, True),
        ("the settings store gives the windows only a close button", good.replace("settings store: appmenu:minimize,maximize,close", "settings store: appmenu:close"), True, False, True),
        ("the settings schema is missing", good.replace("settings store: appmenu:minimize,maximize,close", "settings store: no schema"), True, False, True),
        ("the stick program does not run", good.replace("USB stick maker program: exit status 0", "USB stick maker program: exit status 1"), True, False, True),
        ("no stick is offered", good.replace("USB sticks offered: 1 usable", "USB sticks offered: 0 usable"), True, False, True),
        ("a disk that is no stick is offered", good.replace("disks that are no sticks offered: 0", "disks that are no sticks offered: 1"), True, False, True),
        ("the stick is listed as unusable", good.replace("USB stick listed: ok|", "USB stick listed: no|"), True, False, True),
        ("the test image does not arrive", good.replace("exit status 0; last line: DONE", "exit status 5; last line: personal-os-usb-write: Writing failed"), True, False, True),
        ("the stick does not hold the image", good.replace("the stick holds the image: yes", "the stick holds the image: NO"), True, False, True),
        ("the boot sector is missing", good.replace("boot sector: 55aa", "boot sector: 0000"), True, False, True),
        ("a disk that is no stick is not refused", good.replace("refusal of a disk that is no stick: personal-os-usb-write: /dev/vda is not the name of a whole USB stick or SD card (such as /dev/sdb or /dev/mmcblk0)", "refusal of a disk that is no stick: DONE"), True, False, True),
        ("no password action for sticks", good.replace("password action for writing sticks: org.personal-os.usb-write", "password action for writing sticks: "), True, False, True),
        ("no window program for sticks", good.replace("the window's program: /usr/local/bin/personal-os-usb", "the window's program: "), True, False, True),
        ("the prompt does not start", good.replace("the Command Prompt says: Personal OS [Version 0.4.4]", "the Command Prompt says: "), True, False, True),
        ("the prompt does not list the person's folder", good.replace("lists the person's folder: Directory of", "lists the person's folder: File Not Found"), True, False, True),
        ("the prompt does not put commands together", good.replace("together: one,two", "together: one"), True, False, True),
        ("the prompt has no entry or picture", good.replace("entry: 1 window command; the picture: there", "entry: 0 window command; the picture: missing"), True, False, True),
        ("the prompt cannot be found by its short name", good.replace("found by cmd: 1", "found by cmd: 0"), True, False, True),
        ("the description is the plain file of the base system", good.replace("description: link ../usr/lib/os-release;", "description: link ;"), True, False, True),
        ("the description names another system", good.replace("; name Personal OS; version 0.2.0;", "; name Base; version 0.2.0;"), True, False, True),
        ("the description says the base system's number", good.replace("version 0.2.0; notes", "version 13; notes"), True, False, True),
        ("the description says another version than the package", good.replace("version 0.2.0; notes", "version 0.2.1; notes"), True, False, True),
        ("the note of the base system is still there", good.replace("notes left: 0", "notes left: 1"), True, False, True),
        ("the description is not told at all", good.replace("the system's description: link ../usr/lib/os-release; name Personal OS; version 0.2.0; notes left: 0\n", ""), True, False, True),
        ("the Start menu program starts a menu", good.replace("menus open afterwards: 0", "menus open afterwards: 1"), True, False, True),
        ("the Start menu program does not run", good.replace("no Start menu open: exit status 0", "no Start menu open: exit status 127"), True, False, True),
        ("the launcher refuses the settings", good.replace("the launcher reads them, exit status 0", "the launcher reads them, exit status 1"), True, False, True),
        ("the settings keep the keyboard", good.replace("1 on-demand line", "0 on-demand line"), True, False, True),
        ("the keys do not use the Start menu program", good.replace("2 key lines", "0 key lines"), True, False, True),
        ("the mouse does not close the Start menu for a window", good.replace("5 close lines", "2 close lines"), True, False, True),
        ("the round button does not use the Start menu program", good.replace("the round button: 1", "the round button: 0"), True, False, True),
        ("the file manager says another word for a program", good.replace("words for kinds of files: PC program /", "words for kinds of files: Windows or DOS program /"), True, False, True),
        ("a kind of file still names another system", good.replace("name another system: 0 of 971", "name another system: 3 of 971 (application/x-ms-ne-executable, message/x-gnu-rmail)"), True, False, True),
        ("no picture of the screen", good.replace("exit status 0; 89504e470d0a1a0a;", "exit status 1; ;"), True, False, True),
        ("a picture that is not a PNG", good.replace("89504e470d0a1a0a", "ffd8ffe000104a46"), True, False, True),
        ("the lock thinks that something plays", good.replace("with nothing playing: exit status 1", "with nothing playing: exit status 0"), True, False, True),
        ("no word about what plays", good.replace("locking while something plays, with nothing playing: exit status 1 (1 means that nothing plays)\n", ""), True, False, True),
        ("login screen in the live session", good.replace("login manager: inactive", "login manager: active"), True, False, True),
        ("no text login in the live session", good.replace("console: active", "console: inactive"), True, False, True),
        ("picture not in the start-up files", good.replace("our picture 1", "our picture 0"), True, False, True),
        ("big drivers in the start-up files", good.replace("should stay out 0", "should stay out 14"), True, False, True),
        ("picture gives way to text", good.replace("screen draws: 1", "screen draws: 0"), True, False, True),
        ("no start-up picture program", good.replace("start-up picture: active", "start-up picture: inactive"), True, False, True),
        ("the cursor is not hidden at the start", good.replace("vt.global_cursor_default=0", "vt.global_cursor_default=1"), True, False, True),
        ("update timer off", good.replace("update timer: enabled active", "update timer: disabled inactive"), True, False, True),
        ("updates not set to install by themselves", good.replace("MODE=auto", "MODE=notify"), True, False, True),
        ("update timer not at three", good.replace("03:00:00", "04:00:00"), True, False, True),
        ("no update notice unit", good.replace("update notice unit: enabled", "update notice unit: disabled"), True, False, True),
        ("no notices program", good.replace("notices program running: 1", "notices program running: 0"), True, False, True),
        ("no update package", good.replace("update package: installed 0.2.0", "update package: not-installed "), True, False, True),
        ("update client silent", good.replace('update client badge: {"text":"","class":"none","tooltip":""}', "update client badge: "), True, False, True),
        ("no version kept for going back", good.replace("personal-os_0.2.0_all.deb ", ""), True, False, True),
        ("the installer reports an error at its start", good.replace("running calamares: 1\n", "running calamares: 1\ninstaller says: 11:06:52 [1]: bool Calamares::ModuleManager::checkModuleDependencies(const Calamares::Module&)\ninstaller says:     ERROR: Module \"bootloader\" requires \"partition\" before it in sequence. \ninstaller log: 2026-12-12 - 11:06:52 [2]:     WARNING: No config file for \"locale\" found anywhere at \n"), True, False, True),
        ("a warning of the installer is not an error", good.replace("running calamares: 1\n", "running calamares: 1\ninstaller log: 2026-12-12 - 11:06:52 [2]:     WARNING: No config file for \"locale\" found anywhere at \ninstaller says: WARNING: Running setxkbmap against an Xwayland server\n"), True, False, True),
        ("chrome missing", good, False, True, True),
        ("chrome failed", chrome.replace("add-chrome: exit status 0", "add-chrome: exit status 5"), False, True, True)):
    print(what + ":", "; ".join(bt.judge(report, uefi, with_chrome, finished)))
for name, with_chrome in (("guest-no", False), ("guest-yes", True)):
    open("%s.%s.sh" % (sys.argv[2], name), "w").write(bt.guest_script(with_chrome))
with contextlib.redirect_stdout(io.StringIO()):
    with_update = bt.install_script(sys.argv[2] + ".probe", ("-----BEGIN PGP PUBLIC KEY BLOCK-----\n\nabc\n-----END PGP PUBLIC KEY BLOCK-----", 4321), "")
    without_update = bt.install_script(sys.argv[2] + ".probe", None, "no staged package; it said: the 'x' tool is missing")
open(sys.argv[2] + ".install.sh", "w").write(with_update)
open(sys.argv[2] + ".install-no-update.sh", "w").write(without_update)
print("fits the script disk with room to spare:", len(with_update.encode()) < bt.SCRIPT_DISK - 8192, len(without_update.encode()) < bt.SCRIPT_DISK - 8192)
print("@" in bt.guest_script(True).replace("@CHROME@", "").split("WITH_CHROME=")[1].split("\n")[0],
      "WITH_CHROME=yes\n" in bt.guest_script(True), "WITH_CHROME=no\n" in bt.guest_script(False))
EOF
)
  check boot-test-parts "s u d o spc s h spc slash d e v slash v d a ret
True True False False False False False
True (0, 0, b'') (0, 0, b'')
True 26
32 34 -----AAAAAAAAAA-
0.0 0.37 1.0 1.0
/a,,b/c.iso
True False False False False
good: [] []
bios needs no secure boot: []
unfinished: the checks inside the system did not finish
secure boot off: Secure Boot is not on inside the system
no desktop: not seen: running labwc: 1
two panels: not seen: running waybar: 1
no password prompt: not seen: running the password prompt program: 1
no user: not seen: uid=1000(user)
root desktop: not seen: desktop belongs to: user tty1
no updates: not seen: apt-get update: exit status 0
no page: Chromium did not show a test page
no sandbox: not seen: sandbox: inside-ok
leaky sandbox: the app sandbox showed files it should hide
audit: audit: FAIL FW-1 the firewall is not loaded
unit: failed unit: nftables.service
no installer: the installer did not open
rail part fails: the rail cannot show its part \"clock#hour\"
rail part not made: the rail cannot show its part \"wlr/taskbar\"
rail other words: 
locked: the live session locked its screen, and its password is public
no list of screen sizes: the program for the screen's size gave no list of sizes
screen size list without a size: the program for the screen's size gave no list of sizes
a virtual PC that the screen program does not know: the program for the screen's size does not know that this is a virtual PC
the browser program finds no browser: web browser: the web browser program does not find the browser that comes with the system
web pages open with another entry: web browser: web addresses and web pages do not open with the Web entry
a browser's own entry stays in the menu: web browser: the Web entry or the hiding of the browsers' own entries is wrong
a picture has no program: web browser: pictures, PDF documents, films, music or texts do not open with the viewer and Notepad (or a program no longer opens with open-app)
a film opens with the browser's own entry: web browser: pictures, PDF documents, films, music or texts do not open with the viewer and Notepad (or a program no longer opens with open-app)
the list of kinds cannot be read: web browser: pictures, PDF documents, films, music or texts do not open with the viewer and Notepad (or a program no longer opens with open-app)
a text opens with nothing: web browser: pictures, PDF documents, films, music or texts do not open with the viewer and Notepad (or a program no longer opens with open-app)
Notepad does not start: web browser: Notepad does not stay open with a text file, or opens without a screen, or changed the file by opening it
Notepad opens without a screen: web browser: Notepad does not stay open with a text file, or opens without a screen, or changed the file by opening it
Notepad changed the file by opening it: web browser: Notepad does not stay open with a text file, or opens without a screen, or changed the file by opening it
a program opens with the viewer: web browser: pictures, PDF documents, films, music or texts do not open with the viewer and Notepad (or a program no longer opens with open-app)
the viewer hands a name over as it stands: web browser: the viewer does not hand a picture to the browser as it should (as an app of its own, in a window without tabs), or takes a kind that it cannot show
the viewer hands the file over as a tab: web browser: the viewer does not hand a picture to the browser as it should (as an app of its own, in a window without tabs), or takes a kind that it cannot show
the viewer starts the browser outside the rules for apps: web browser: the viewer does not hand a picture to the browser as it should (as an app of its own, in a window without tabs), or takes a kind that it cannot show
the viewer takes a kind that it cannot show: web browser: the viewer does not hand a picture to the browser as it should (as an app of its own, in a window without tabs), or takes a kind that it cannot show
the viewer is not there: web browser: the viewer does not hand a picture to the browser as it should (as an app of its own, in a window without tabs), or takes a kind that it cannot show
the browser does not show the picture: web browser: the browser of this system does not show a picture, a PDF document or a sound file that the viewer hands it
the browser does not show the document: web browser: the browser of this system does not show a picture, a PDF document or a sound file that the viewer hands it
the browser does not play the sound: web browser: the browser of this system does not show a picture, a PDF document or a sound file that the viewer hands it
the rail's Web button starts Chromium itself: web browser: the rail's Web button does not start the web browser program
no password action for adding Chrome: web browser: adding Chrome is not set up (password action or add-on missing)
the offer to add Chrome speaks in the live session: web browser: the offer to add Chrome did not stay quiet
the settings store gives the windows only a close button: web browser: the settings store does not give the windows a minimize and a maximize button (the schema or its override is missing)
the settings schema is missing: web browser: the settings store does not give the windows a minimize and a maximize button (the schema or its override is missing)
the stick program does not run: USB stick maker: the program that lists the sticks does not run
no stick is offered: USB stick maker: the list is wrong: the stick that was plugged in is not the one usable stick, or a disk that is no stick is offered
a disk that is no stick is offered: USB stick maker: the list is wrong: the stick that was plugged in is not the one usable stick, or a disk that is no stick is offered
the stick is listed as unusable: USB stick maker: the stick is not listed as one that can be written
the test image does not arrive: USB stick maker: writing the test image on the stick did not end well
the stick does not hold the image: USB stick maker: the stick does not hold the test image after it was written
the boot sector is missing: USB stick maker: the boot sector of the test image is not on the stick
a disk that is no stick is not refused: USB stick maker: a disk that is no stick was not refused
no password action for sticks: USB stick maker: the password action or the window's program of the stick maker is missing
no window program for sticks: USB stick maker: the password action or the window's program of the stick maker is missing
the prompt does not start: Command Prompt: it does not start or does not say which system it is
the prompt does not list the person's folder: Command Prompt: it does not list the person's own folder
the prompt does not put commands together: Command Prompt: it does not run two commands that are put together with &
the prompt has no entry or picture: Command Prompt: the entry of the Start menu, its way of being found by cmd or its picture is missing
the prompt cannot be found by its short name: Command Prompt: the entry of the Start menu, its way of being found by cmd or its picture is missing
the description is the plain file of the base system: system description: /etc/os-release is not the link to the file of Personal OS (a plain file)
the description names another system: system description: it names 'Base' and not Personal OS
the description says the base system's number: system description: its version is not a number such as 0.4.5 (13)
the description says another version than the package: system description: it says version 0.2.1, the installed update package is 0.2.0
the note of the base system is still there: system description: the note of the base system about /etc/os-release is still there
the description is not told at all: system description: not seen
the Start menu program starts a menu: Start menu: the program that closes it does not end well when no Start menu is open, or it started one
the Start menu program does not run: Start menu: the program that closes it does not end well when no Start menu is open, or it started one
the launcher refuses the settings: Start menu: the real launcher does not accept the settings of the person, or they do not let the keyboard go to another window
the settings keep the keyboard: Start menu: the real launcher does not accept the settings of the person, or they do not let the keyboard go to another window
the keys do not use the Start menu program: Start menu: the keys or the mouse of the desktop, or the round button of the taskbar, do not use the program of the Start menu
the mouse does not close the Start menu for a window: Start menu: the keys or the mouse of the desktop, or the round button of the taskbar, do not use the program of the Start menu
the round button does not use the Start menu program: Start menu: the keys or the mouse of the desktop, or the round button of the taskbar, do not use the program of the Start menu
the file manager says another word for a program: web browser: the file manager's words for kinds of files are not Personal OS's, or a kind still names another system
a kind of file still names another system: web browser: the file manager's words for kinds of files are not Personal OS's, or a kind still names another system
no picture of the screen: the program for a picture of the screen made no picture
a picture that is not a PNG: the program for a picture of the screen made no picture
the lock thinks that something plays: the lock thinks that something plays when nothing does
no word about what plays: the lock thinks that something plays when nothing does
login screen in the live session: not seen: login manager: inactive
no text login in the live session: not seen: text login on the first console: active
picture not in the start-up files: not seen: start-up files hold: our picture 1, drivers that should stay out 0;
big drivers in the start-up files: not seen: start-up files hold: our picture 1, drivers that should stay out 0;
picture gives way to text: not seen: start-up picture: active; it stays until the next screen draws: 1
no start-up picture program: not seen: start-up picture: active; it stays until the next screen draws: 1
the cursor is not hidden at the start: not seen: quiet splash loglevel=3 vt.global_cursor_default=0 systemd.show_status=0
update timer off: not seen: update timer: enabled active
updates not set to install by themselves: updates are not set to install by themselves on the image: update settings of the image: MODE=notify SECURITY=yes 
update timer not at three: the update timer does not look at 3 at night: update timer times: { OnCalendar=*-*-* 04:00:00 ; next_elapse=Sat 2026-12-12 03:04:00 UTC }; after the start: { OnBootSec=15min }
no update notice unit: not seen: update notice unit: enabled
no notices program: not seen: notices program running: 1
no update package: the package personal-os is not installed
update client silent: the update client does not answer for the rail's mark: update client badge: 
no version kept for going back: the version of Personal OS that came with the image is not kept for going back
the installer reports an error at its start: the installer reported an error when it started: installer says: ERROR: Module \"bootloader\" requires \"partition\" before it in sequence.
a warning of the installer is not an error: 
chrome missing: not seen: add-chrome: exit status 0; Google Chrome did not show a test page
chrome failed: not seen: add-chrome: exit status 0
fits the script disk with room to spare: True True
False True True" "$got"
  for g in guest-no guest-yes install install-no-update; do
    check "boot-test-$g-syntax" "" "$(sh -n "$T/bt.$g.sh" 2>&1)"
    if command -v shellcheck >/dev/null 2>&1; then
      check "boot-test-$g-shellcheck" "" "$(shellcheck -s sh "$T/bt.$g.sh" 2>&1 | head -n 8)"
    fi
  done

  # The lines of the boot test's scenes of the system's own description and of the Command Prompt, run against the real program (the
  # paths of the image replaced by those of this tree and of a made-up root with the link that the update makes, the person's folder
  # and the system's description made up), and what they print given to the judges. A line that the real program prints in another
  # form than the judge reads is found here and not in the cloud: the listing's line starts with a space, which the sample of the
  # cases above did not have, and the build of the cloud would have failed an image that was good.
  got=$(python3 -I - "$BT" "$REPO" "$T" <<'EOF' 2>&1
import importlib.util, os, subprocess, sys
sys.dont_write_bytecode = True
os.environ.pop("GITHUB_ACTIONS", None)
spec = importlib.util.spec_from_file_location("bt", sys.argv[1]); bt = importlib.util.module_from_spec(spec); spec.loader.exec_module(bt)
repo, tmp = sys.argv[2], sys.argv[3]
root = os.path.join(tmp, "cmd-scene")
home = os.path.join(root, "user")
os.makedirs(os.path.join(home, "Documents"), exist_ok=True)
os.makedirs(os.path.join(root, "etc"), exist_ok=True)
os.makedirs(os.path.join(root, "usr", "lib"), exist_ok=True)
with open(os.path.join(root, "usr", "lib", "os-release"), "w", encoding="utf-8") as handle:
    handle.write('PRETTY_NAME="Personal OS 0.4.5"\nNAME="Personal OS"\nVERSION_ID="0.4.5"\nID=personal-os\nID_LIKE=debian\n')
link = os.path.join(root, "etc", "os-release")
if not os.path.islink(link):
    os.symlink("../usr/lib/os-release", link)
scene = bt.OSREL_LINES + bt.CMD_LINES
scene = scene.replace("/etc/os-release", link)
scene = scene.replace("/usr/share/applications/personal-os-cmd.desktop", os.path.join(repo, "desktop/data/personal-os-cmd.desktop"))
scene = scene.replace("/usr/share/icons/hicolor/48x48/apps/personal-os-cmd.png",
                      os.path.join(repo, "image/config/includes.chroot/usr/share/icons/hicolor/48x48/apps/personal-os-cmd.png"))
script = 'asuser() { env HOME="$FAKE_HOME" PERSONAL_OS_CMD_OS_RELEASE="$FAKE_RELEASE" PERSONAL_OS_CMD_MEDIA="" "$@"; }\n' + scene
env = {"PATH": os.path.join(repo, "desktop/bin") + ":/usr/local/bin:/usr/bin:/bin", "FAKE_HOME": home, "FAKE_RELEASE": link, "LANG": "C.UTF-8"}
done = subprocess.run(["sh", "-c", script], env=env, capture_output=True, text=True, timeout=120)
print("exit %d | stderr:%s" % (done.returncode, (" " + done.stderr.strip()[:200]) if done.stderr.strip() else ""))
for line in done.stdout.replace(link, "/etc/os-release").splitlines():
    print(line)
print("judge:", bt.judge_osrelease(done.stdout) + bt.judge_cmd(done.stdout))
EOF
)
  check "boot-test-system-description-and-command-prompt-lines-run-for-real" "exit 0 | stderr:
--- the system's own description
the system's description: link ../usr/lib/os-release; name Personal OS; version 0.4.5; notes left: 0
--- the Command Prompt
the Command Prompt says: Personal OS [Version 0.4.5]
the Command Prompt lists the person's folder: Directory of C:\\Users\\user
the Command Prompt puts commands together: one,two
the Command Prompt entry: 1 window command; the picture: there; found by cmd: 1
judge: []" "$got"

  # The install test: reading the screen's words, and working through the
  # installer's pages, tried against a made-up installer.
  got=$(python3 -I - "$BT" <<'EOF' 2>&1
import importlib.util, os, sys
os.environ.pop("GITHUB_ACTIONS", None)      # these checks do not depend on where they run
spec = importlib.util.spec_from_file_location("bt", sys.argv[1]); bt = importlib.util.module_from_spec(spec); spec.loader.exec_module(bt)
STEPS = """update test, an unknown key: exit status 1; accepted: 0; update offered: 0; it said: The update source could not be checked (its signature was not accepted).
update test, the right source: exit status 0; accepted: 1; installed: 0.2.0; offered: 0.2.1; update offered: 1
update test, the mark on the rail: {"text":"U","class":"ready","tooltip":"Updates are ready: Personal OS 0.2.1"}
update test, notices shown by the notices program: 1
update test, install: exit status 0; now installed: 0.2.1; marker of the new version: present; last result: ok; can go back: yes; restart needed: 0
update test, install said: Downloading Personal OS 0.2.1 ...;Installing Personal OS 0.2.1 ...;Personal OS 0.2.1 is the newest version.
update test, after the install: labwc 1, waybar 1, mako 1; settings program present; files kept instead of replaced: 0; version kept for going back: personal-os_0.2.0_all.deb 
update test, the same again: Everything is up to date.
update test, the installer after the install: files back: 0; entry in the menus: 0
update test, going back: exit status 0; now installed: 0.2.0; marker: absent; skipped: 0.2.1
update test, after going back: update offered: 0; skipped: 1; was installed before: 0.2.0; files kept instead of replaced: 0
update test, the installer after going back: files back: 0; entry in the menus: 0
update test, left as it was: the test's address in the package sources: 0; in the settings: 0; folder of the test: absent
"""
table = "level\tpage\tblock\tpar\tline\tword\tleft\ttop\twidth\theight\tconf\ttext\n" \
        "4\t1\t1\t1\t1\t0\t20\t40\t300\t30\t-1\t\n" \
        "5\t1\t1\t1\t1\t1\t20\t40\t100\t30\t96\tErase\n" \
        "5\t1\t1\t1\t1\t2\t130\t40\t80\t30\t95\tdisk.\n" \
        "5\t1\t1\t1\t2\t1\t20\t90\t100\t30\t91\tErase\n" \
        "5\t1\t2\t1\t1\t1\t400\t90\t80\t30\t91\tdisk\n" \
        "5\t1\t3\t1\t1\t1\t20\t400\t60\t30\t90\t \n" \
        "5\t1\t3\t1\t1\t2\t20\t400\t90\t30\t90\tlogin:\n"
words = bt.read_words(table, 2)
print(len(words), words[0][:5], bt.find_text(words, "erase DISK"), bt.find_text(words, "disk"), bt.find_text(words, "erase login"))
print(bt.as_lines(words))

def line(text, x, y, name):
    return [(t, x + 70 * i, y, 60, 14, name) for i, t in enumerate(text.split())]

SIDE = sum((line(t, 300, 200 + 30 * i, "s%d" % i) for i, t in enumerate(
    "Welcome Location Keyboard Drives Users Summary Install Finish".split())), [])
NEXT, SWITCH = (830, 647), (655, 367)

class Installer:
    """a made-up installer: the pages in order, and what a click or typing does"""
    def __init__(self, read_button=True, fail=False, deaf=False, hidden=(), needs=None, slide=True, cancel="Cancel",
                 stiff_switch=False):
        self.page, self.second, self.typed, self.clicks, self.looks = "welcome", False, "", [], 0
        self.stiff_switch = stiff_switch    # the switch for a drive D does not react
        self.slide = slide                  # is the page shown while copying drawn, or empty?
        self.cancel = cancel                # how the reader spells the Cancel button
        self.read_button, self.fail, self.deaf, self.hidden, self.out = read_button, fail, deaf, hidden, None
        self.needs = needs                  # the only way buttons react to, if any
    def screen(self, label):
        return (1280, 800, b"")
    def command(self, text):
        self.clicks.append(text)
    def type(self, text):
        self.typed += text
    def key(self, name):
        self.clicks.append("key")
        want = {"summary": "alt-i", "done": "alt-d"}.get(self.page, "alt-n")
        if name == want and self.needs in (None, "keyboard") and not self.deaf:
            self.go_on()
    def click(self, x, y, width, height, twice=False):
        near = lambda spot: abs(x - spot[0]) < 40 and abs(y - spot[1]) < 12
        self.clicks.append("next" if near(NEXT) else "switch" if near(SWITCH) else "other")
        if self.deaf:
            return
        if near(SWITCH) and self.page == "drives":
            if not self.stiff_switch:
                self.second = not self.second       # a switch: each click turns it the other way
        elif near(NEXT) and (self.needs is None or self.needs == "two clicks" and twice):
            self.go_on()
    def go_on(self):
        if True:
            order = ["welcome", "locale", "keyboard", "drives", "users", "summary", "copying"]
            if self.page == "users" and not self.typed:
                return
            if self.page in order[:-1]:
                self.page = order[order.index(self.page) + 1]
            elif self.page == "done":
                self.page = "gone"
    def words(self):
        self.looks += 1
        if self.page == "copying" and self.looks > 30:
            self.page = "failed" if self.fail else "done"
        if self.page == "gone":
            return line("user@personal-os:~$", 100, 100, "t")
        body = {"welcome": "Welcome to the Debian GNU/Linux installer", "locale": "Region: America Zone: New York",
                "keyboard": "Type here to test your keyboard",
                "drives": "Where should Personal OS go? Make a separate drive D: for my files " + (
                    "Drive D: gets what is left. " if self.second else "Turn this on to keep. ") +
                    "Everything on QEMU HARDDISK will be erased when you click Install.",
                "users": "What is your name?", "summary": "This is an overview of what will happen once you start",
                "copying": "Personal OS is being put on this computer." if self.slide else "63%",
                "done": "All done.", "failed": "Installation Failed"}[self.page]
        button = {"summary": "Install", "done": "Done", "copying": "", "failed": ""}.get(self.page, "Next")
        row = line("Back", 760, 640, "b")
        if button and (self.read_button or button == "Next") and self.page not in self.hidden:
            row += line(button, 800, 640, "b")
        if self.page != "done":
            row += line(self.cancel, 900, 640, "b")
        where = 360 if self.page == "drives" else 300
        return SIDE + line(body, 100, where, "m") + row

# the button finder: the start of a label is enough, only in the lowest row of the lower part
screen = (line("Install Personal OS on new ext4", 390, 620, "t") + line("Back", 760, 660, "b") + line("Insta", 830, 660, "b")
          + line("Canc", 900, 661, "b") + line("Install", 300, 380, "s") + line("Ne", 100, 660, "x") + line("Nextcloud", 100, 300, "y"))
print("buttons:", sorted(bt.button_spots(screen, 800).items()), bt.button_spots(line("Install", 300, 380, "s"), 800),
      sorted(bt.button_spots(line("Nex", 800, 700, "b") + line("Done", 900, 705, "b"), 800)))

clock = [0.0]
bt.time.sleep = lambda seconds: clock.__setitem__(0, clock[0] + seconds)
bt.time.time = lambda: clock[0]
bt.show_text = lambda *a, **k: None
import contextlib, io
bt.print_picture = lambda *a, **k: None
for name, options in (("plain", {}), ("button word not read", {"read_button": False}),
                      ("Next not read on two pages", {"hidden": ("locale", "users")}),
                      ("buttons want two clicks", {"needs": "two clicks"}),
                      ("buttons want the keyboard", {"needs": "keyboard"}),
                      ("empty slide", {"slide": False}),
                      ("Cancel read as Canc", {"cancel": "Canc"}),
                      ("no button is ever read", {"read_button": False, "cancel": "x",
                                                  "hidden": ("welcome", "locale", "keyboard", "drives", "users")}),
                      ("fails", {"fail": True}), ("clicks do nothing", {"deaf": True}),
                      ("a drive D is wanted", {"want_second": True}),
                      ("a drive D is wanted, buttons want two clicks", {"want_second": True, "needs": "two clicks"}),
                      ("a drive D is wanted, the switch does not react", {"want_second": True, "stiff_switch": True})):
    want_second = options.pop("want_second", False)
    installer = Installer(**options)
    bt.read_screen = lambda *a, **k: installer.words()
    bt.read_twice = lambda *a, **k: installer.words()
    clock[0] = 0.0
    with contextlib.redirect_stdout(io.StringIO()):
        problems, took = bt.operate_installer(installer, 1, second_drive=want_second)
    print("%s: %s | copying took %s | typed %r | drive D %s | slide %s | %s" % (
        name, problems or "ok", took and int(took), installer.typed == "tester\t\t\t%s\t%s" % ((bt.TEST_PASSWORD,) * 2),
        "on" if installer.second else "off",
        "seen" if getattr(installer, "slide_seen", False) else "not seen",
        " ".join("%s x%d" % (c, installer.clicks.count(c)) for c in dict.fromkeys(installer.clicks))))

# The Restart button of the login screen, tried against a made-up PC: it restarts at once and the PC is back at its login
# screen after 3 seconds (less than two readings of the screen take), after 10, after 60; it never comes back; it does nothing;
# it says that it did not work; the screen shows no login screen at the start.
def words(*texts):
    return [(text, 10 * i, 5, 8 * len(text), 12, (2, "1", "1", str(i // 2))) for i, text in enumerate(texts)]

login = words("Personal", "OS", "tester", "Passfword", "00:34", "", "Restart", "", "Shut", "down")

class Restarter:
    def __init__(self, mode, dark=10):
        self.mode, self.dark, self.out, self.clicks, self.resets, self.reset_at = mode, dark, "/tmp", 0, 0, None
    def screen(self, label):
        if self.mode == "says it failed" and self.clicks:
            return (1, 1, b"failed")
        if self.mode == "no login screen":
            return (1, 1, b"black")
        gone = self.reset_at is not None and clock[0] - self.reset_at < self.dark
        return (1, 1, b"dark" if gone else b"login")
    def click(self, x, y, width, height, twice=False):
        self.clicks += 1
        if self.mode == "restarts" and self.reset_at is None:
            self.reset_at = clock[0] + 0.4
    def guest_resets(self):
        return 1 if self.reset_at is not None and clock[0] >= self.reset_at else 0

def reading(width, height, pixels, folder=None):
    if pixels == b"login":
        return login
    if pixels == b"failed":
        return words("Personal", "OS", "tester", "Restart", "Shut", "down", "That", "did not work")
    return words("BdsDxe:", "starting", "Boot0004") if pixels == b"dark" else words("nothing")

bt.read_twice = reading
bt.show = lambda *a, **k: None
for name, mode, dark in (("restarts, back after 10 seconds", "restarts", 10), ("restarts, back after 3 seconds", "restarts", 3),
                         ("restarts, back after 60 seconds", "restarts", 60), ("restarts, never comes back", "restarts", 10 ** 6),
                         ("does nothing", "does nothing", 10), ("says that it did not work", "says it failed", 10),
                         ("no login screen", "no login screen", 10)):
    pc = Restarter(mode, dark)
    clock[0] = 0.0
    problems = bt.login_power_test(pc, 1, "t-")
    print("restart button, %s: %s | clicks %d" % (name, "; ".join(problems) if problems else "ok", pc.clicks))

good = """kernel: 6.12.63+deb13-amd64  firmware: uefi
command line: BOOT_IMAGE=/boot/vmlinuz-6.12.1-amd64 root=UUID=1 ro quiet apparmor=1 security=apparmor init_on_alloc=1 slab_nomerge page_alloc.shuffle=1 randomize_kstack_offset=on vsyscall=none quiet splash loglevel=3 vt.global_cursor_default=0 systemd.show_status=0
started from: /dev/vda2 ext4  live words on the command line: 0
drive layout: table gpt; mounts / /dev/sda2 ext4;/boot/efi /dev/sda1 vfat;/home /dev/sda3 ext4;
drive sizes: sda=25769803776;sda1=536870912;sda2=17179869184;sda3=8050966528;
fstab entries: uuid /boot/efi vfat;uuid / ext4;uuid /home ext4;
the account's home is on: /dev/sda3; a file can be written there: ok
secure boot: on  lockdown: none [integrity] confidentiality
user: uid=1000(tester) gid=1000(tester) groups=1000(tester),27(sudo)
live user: id: 'user': no such user
administrator account: root L
sudo without a password: sudo: a password is required
package live-boot: not-installed
package live-config: config-files
package calamares: not-installed
tools kept: .
an automatic clean-up would remove: libkpmcore12 libqt6widgets6 .
left of the installer's own libraries (Qt, KDE): 0
first-start hardening: success active; marker: 2026-12-08T19:00:00Z
automatic login left over: 
sudo rules: 10-personal-os README 
polkit rules: 49-polkit-pkla-compat.rules org.freedesktop.NetworkManager.rules 
installer left over: 
installer in the menus: 0
deb https://deb.debian.org/debian/ trixie main non-free-firmware
running labwc: 1
running waybar: 1
running swayidle: 1
idle watcher: swayidle -w timeout 300 personal-os-idle lock resume personal-os-idle resume before-sleep swaylock -f
running the password prompt program: 1
desktop belongs to: tester tty1  display: :0
services: firewall=active apparmor=active updates=enabled timers=active active 
WARN  DISK  the system disk is not encrypted
apt-get update: exit status 0 after 1 tries
chromium page: <html><head></head><body><p>page-ok</p></body></html>
sandbox: inside-ok 
web browser program says: chromium
web addresses open with: personal-os-browser.desktop; web pages: personal-os-browser.desktop
the Web entry starts: personal-os-browser %U; the browsers' own entries are out of the menu: 2 of 2
everyday files open with: the viewer and Notepad for 21 of 21; a program still with: personal-os-open.desktop
Notepad with a text file on the screen: status 124; without a screen: status 3; the bytes of the file after it: 61 20 6e 6f 74 65 0d 0a
the viewer would start: picture personal-os-run personal-os-browser --app=file:///tmp/viewer-check/A%20picture%20%231%20100%25.png; a kind that it does not show: status 4
the browser shows what the viewer hands it: picture: shown; document: shown; music: shown
the Web button of the rail: personal-os-run personal-os-browser
words for kinds of files: PC program / PC installer package / Phone app package / Software package / PC shortcut; kinds that name another system: 0 of 971
adding Chrome needs the administrator: personal-os-browser-install: this changes the system; it is started with the administrator's pass; the password action: org.personal-os.browser-install; the add-on for Chrome: background.js manifest.json platform.js 
the offer to add Chrome, in the live session or after an answer: status 0
window buttons in the settings store: appmenu:minimize,maximize,close
login manager: active; its screen still running: 0; text login on the first console: inactive
start-up files hold: our picture 1, drivers that should stay out 0; graphics drivers in all 30, early ones for Intel, Radeon and Nvidia 3
start-up picture: active; it stays until the next screen draws: 1
screen locked: 0 after 85 seconds of checks
password window open (a request is waiting): 1
update timer: enabled active
update notice unit: enabled
update settings of the image: MODE=auto SECURITY=yes 
update timer times: { OnCalendar=*-*-* 03:00:00 ; next_elapse=Sat 2026-12-12 03:04:00 UTC }; after the start: { OnBootSec=15min }
polkit, for the person at the screen: Update now exit 0; changing the update settings exit 3; session: Active=yes Remote=no Type=wayland 
polkit, for the login screen's account: restart exit 0; shut down exit 0; restart with others logged in exit 0; shut down with others logged in exit 0; managing the system's services exit 3; suspending exit 3; restarting past what blocks it exit 3; asked from: /system.slice/personal-os-test-_greetd.service
polkit, for another account in the same place: restart exit 3; shut down exit 3; restart with others logged in exit 3; shut down with others logged in exit 3; asked from: /system.slice/personal-os-test-nobody.service
notices program running: 1
update package: installed 0.2.0
update client says: No check has been made yet.
update client badge: {"text":"","class":"none","tooltip":""}
update version kept for going back: personal-os_0.2.0_all.deb
""" + STEPS
print("installed, good:", bt.judge_installed(good, True))
login_line = next(line for line in good.splitlines(True) if line.startswith("polkit, for the login screen's account: "))
other_line = next(line for line in good.splitlines(True) if line.startswith("polkit, for another account in the same place: "))
for what, old, new in (
        ("drives: no GPT table", "table gpt;", "table dos;"),
        ("drives: D is not /home", "/home /dev/sda3 ext4;", ""),
        ("drives: D is not the third partition", "/home /dev/sda3 ext4;", "/home /dev/sda4 ext4;"),
        ("drives: C is not 16 GB", "sda2=17179869184", "sda2=10737418240"),
        ("drives: the boot partition is not 512 MB", "sda1=536870912", "sda1=268435456"),
        ("drives: D is not the rest", "sda3=8050966528", "sda3=1073741824"),
        ("drives: no table entry for /home", "uuid /home ext4;", ""),
        ("drives: the table names a disk, not an id", "uuid / ext4;", "other / ext4;"),
        ("drives: the account's home is not on D", "the account's home is on: /dev/sda3", "the account's home is on: /dev/sda2"),
        ("drives: the home cannot be written", "a file can be written there: ok", "a file can be written there: sh: Permission denied"),
        ("drives: the layout line is missing", "drive layout: table gpt; mounts / /dev/sda2 ext4;/boot/efi /dev/sda1 vfat;/home /dev/sda3 ext4;\n", "")):
    assert old in good, old
    print(what + ":", "; ".join(bt.judge_installed(good.replace(old, new), True))[:130])
older = (good.replace("firmware: uefi", "firmware: bios").replace("secure boot: on  lockdown", "secure boot: not known  lockdown")
         .replace("table gpt; mounts / /dev/sda2 ext4;/boot/efi /dev/sda1 vfat;/home /dev/sda3 ext4;", "table dos; mounts / /dev/sda1 ext4;")
         .replace("sda=25769803776;sda1=536870912;sda2=17179869184;sda3=8050966528;", "sda=25769803776;sda1=25768755200;")
         .replace("fstab entries: uuid /boot/efi vfat;uuid / ext4;uuid /home ext4;", "fstab entries: uuid / ext4;")
         .replace("is on: /dev/sda3;", "is on: /dev/sda1;"))
print("installed, good, an older PC with one drive:", bt.judge_installed(older, True, "bios-one"))
for what, old, new in (
        ("older PC: a GPT table", "table dos;", "table gpt;"),
        ("older PC: a second partition", "sda1=25768755200;", "sda1=25768755200;sda2=1048576;"),
        ("older PC: not all the room", "sda1=25768755200;", "sda1=10737418240;"),
        ("older PC: a drive D mounted", "mounts / /dev/sda1 ext4;", "mounts / /dev/sda1 ext4;/home /dev/sda2 ext4;"),
        ("older PC: a boot partition mounted", "mounts / /dev/sda1 ext4;", "mounts / /dev/sda1 ext4;/boot/efi /dev/sda2 vfat;"),
        ("older PC: it started with UEFI", "firmware: bios", "firmware: uefi")):
    assert old in older, old
    print(what + ":", "; ".join(bt.judge_installed(older.replace(old, new), True, "bios-one"))[:130])
print("a PC with UEFI judged by the older PC's layout:", "; ".join(bt.judge_installed(good, True, "bios-one"))[:130])
for what, old, new in (
        ("still live", "command line: 0", "command line: 1"),
        ("the cursor is not hidden at the start", "vt.global_cursor_default=0", "vt.global_cursor_default=1"),
        ("no secure boot", "secure boot: on", "secure boot: off"),
        ("live user kept", "id: 'user': no such user", "uid=1001(user) gid=1001(user)"),
        ("root open", "root L", "root P"),
        ("free sudo", "sudo: a password is required", ""),
        ("live tools kept", "package live-boot: not-installed", "package live-boot: installed"),
        ("installer kept", "package calamares: not-installed", "package calamares: installed"),
        ("hardening failed", "hardening: success", "hardening: exit-code"),
        ("tools gone", "tools kept: .", "tools kept: MISSING:fsck.ext4 MISSING:update-initramfs ."),
        ("clean-up takes too much", "remove: libkpmcore12 libqt6widgets6 .", "remove: libkpmcore12 initramfs-tools e2fsprogs ."),
        ("auto login", "automatic login left over: ", "automatic login left over: /etc/systemd/system/getty@tty1.service.d "),
        ("live sudo rule", "10-personal-os README", "10-personal-os live README"),
        ("live polkit rule", "49-polkit", "sudo_on_live.rules 49-polkit"),
        ("installer files", "installer left over: ", "installer left over: /usr/bin/calamares "),
        ("installer in menu", "installer in the menus: 0", "installer in the menus: 2"),
        ("plain http", "deb https://deb.debian.org", "deb http://deb.debian.org"),
        ("no lock watcher", "running swayidle: 1", "running swayidle: 0"),
        ("lock watcher without the idle program", "timeout 300 personal-os-idle lock resume personal-os-idle resume before-sleep", "timeout 300 swaylock -f before-sleep"),
        ("lock watcher with another time", "timeout 300 personal-os-idle", "timeout 900 personal-os-idle"),
        ("lock watcher not seen", "idle watcher: swayidle -w timeout 300 personal-os-idle lock resume personal-os-idle resume before-sleep swaylock -f\n", ""),
        ("locked early", "screen locked: 0 after 85", "screen locked: 1 after 85"),
        ("locked after its time", "screen locked: 0 after 85", "screen locked: 1 after 312"),
        ("lock line missing", "screen locked: 0 after 85 seconds of checks", ""),
        ("no password prompt program", "prompt program: 1", "prompt program: 0"),
        ("no password window", "is waiting): 1", "is waiting): 0"),
        ("firewall off", "firewall=active", "firewall=inactive"),
        ("no updates", "updates=enabled", "updates=disabled"),
        ("no login manager", "login manager: active", "login manager: inactive"),
        ("login screen left running", "still running: 0", "still running: 2"),
        ("text login beside the login screen", "first console: inactive", "first console: active"),
        ("picture not in the start-up files", "our picture 1", "our picture 0"),
        ("big drivers in the start-up files", "should stay out 0", "should stay out 14"),
        ("audit", "WARN  DISK", "FAIL  DISK"),
        ("update timer off", "update timer: enabled active", "update timer: disabled inactive"),
        ("updates not set to install by themselves", "MODE=auto", "MODE=notify"),
        ("Update now asks for a password", "Update now exit 0;", "Update now exit 3;"),
        ("the update settings need no password", "update settings exit 3;", "update settings exit 0;"),
        ("polkit not tried", "polkit, for the person at the screen: Update now exit 0; changing the update settings exit 3; session: Active=yes Remote=no Type=wayland \n", "polkit, for the person at the screen: not tried (no pkcheck, or no desktop)\n"),
        ("login screen may not restart", "account: restart exit 0;", "account: restart exit 3;"),
        ("login screen may not shut down", "shut down exit 0;", "shut down exit 3;"),
        ("login screen may not restart with others logged in", "restart with others logged in exit 0;", "restart with others logged in exit 3;"),
        ("login screen may not shut down with others logged in", "shut down with others logged in exit 0;", "shut down with others logged in exit 3;"),
        ("login screen manages the services", "services exit 3;", "services exit 0;"),
        ("login screen suspends", "suspending exit 3;", "suspending exit 0;"),
        ("login screen restarts past what blocks it", "blocks it exit 3;", "blocks it exit 0;"),
        ("login screen asked from a session", "asked from: /system.slice/personal-os-test-_greetd.service", "asked from: /user.slice/user-1000.slice/session-2.scope"),
        ("pkcheck cannot run for the login screen", "suspending exit 3;", "suspending exit 126;"),
        ("another account restarts", "restart exit 3;", "restart exit 0;"),
        ("another account shuts down", "shut down exit 3;", "shut down exit 0;"),
        ("another account restarts with others logged in", "restart with others logged in exit 3;", "restart with others logged in exit 0;"),
        ("another account shuts down with others logged in", "shut down with others logged in exit 3;", "shut down with others logged in exit 0;"),
        ("another account asked from a session", "asked from: /system.slice/personal-os-test-nobody.service", "asked from: /user.slice/user-1000.slice/session-2.scope"),
        ("pkcheck cannot run for another account", "in the same place: restart exit 3;", "in the same place: restart exit 126;"),
        ("login screen's polkit not tried", login_line, "polkit, for the login screen's account: not tried (no pkcheck, systemd-run or account)\n"),
        ("login screen's polkit silent", login_line, ""),
        ("another account's polkit not tried", other_line, "polkit, for another account in the same place: not tried (no pkcheck, systemd-run or account)\n"),
        ("another account's polkit silent", other_line, ""),
        ("no notices program", "notices program running: 1", "notices program running: 0"),
        ("no version kept for going back", "personal-os_0.2.0_all.deb\n", "\n"),
        ("installer back after an update", "the installer after the install: files back: 0", "the installer after the install: files back: 3"),
        ("update test silent", STEPS, ""),
        ("update test not run", STEPS, "update test: not run (no staged package in build)\n"),
        ("update install fails", "now installed: 0.2.1; marker of the new version: present; last result: ok", "now installed: 0.2.0; marker of the new version: absent; last result: failed")):
    assert old in good, old
    print(what + ":", "; ".join(bt.judge_installed(good.replace(old, new), True))[:110])
print("unfinished:", "; ".join(bt.judge_installed(good, False)))

class LockPC:
    """a made-up installed PC for the screen-lock test: what the lock does with keys"""
    def __init__(self, ready=True, locks=True, opens_for_wrong=False, opens_for_right=True):
        self.serial = "PERSONAL-OS-TEST-END\n" + ("PERSONAL-OS-LOCK-READY\n" if ready else "")
        self.locks, self.opens_for_wrong, self.opens_for_right = locks, opens_for_wrong, opens_for_right
        self.locked, self.box, self.tried = False, "", []
    def key(self, name):
        if name == "meta_l-l" and self.locks:
            self.locked = True
            self.serial += "PERSONAL-OS-LOCK-ON\n"
        elif name == "esc":
            self.box = ""
    def type(self, text):
        for ch in text:
            if ch != "\n":
                self.box += ch
                continue
            if self.locked:
                self.tried.append(self.box == bt.TEST_PASSWORD)
                if self.opens_for_right if self.box == bt.TEST_PASSWORD else self.opens_for_wrong:
                    self.locked = False
                    self.serial += "PERSONAL-OS-LOCK-OPENED\n"
            self.box = ""
    def serial_text(self):
        return self.serial
    def screen(self, label):
        return (0, 0, b"")

class PicPC:
    """a made-up installed PC whose checks ask for two pictures while they run"""
    def __init__(self):
        self.calls, self.names = 0, []
    def serial_text(self):
        self.calls += 1
        text = "PERSONAL-OS-PICTURE before-the-report\nPERSONAL-OS-TEST-BEGIN\nx\nPERSONAL-OS-PICTURE one\n"
        if self.calls > 2:
            text += "y\nPERSONAL-OS-PICTURE two\nPERSONAL-OS-PICTURE half-a-li"
        if self.calls > 4:
            text += "ne\nPERSONAL-OS-TEST-END\n"
        return text
    def screen(self, label):
        self.names.append(label)
        return (0, 0, b"")

pic = PicPC()
shown = []
bt.print_picture = lambda label, *a, **k: shown.append(label)
clock[0] = 0.0
text = bt.wait_for_serial_with_pictures(pic, "PERSONAL-OS-TEST-END", 600, 1)
print("pictures on the way:", shown, "| asked for the screen:", pic.names, "| it ended:", "PERSONAL-OS-TEST-END" in text)
for name, options in (("works", {}), ("checks did not get there", {"ready": False}), ("never locks", {"locks": False}),
                      ("opens for anything", {"opens_for_wrong": True}), ("stays shut", {"opens_for_right": False})):
    pc = LockPC(**options)
    clock[0] = 0.0
    with contextlib.redirect_stdout(io.StringIO()):
        problems = bt.lock_test(pc, 1)
    print("lock, %s: %s | passwords tried: %s" % (name, "; ".join(problems) or "ok", pc.tried))
EOF
)
  check boot-test-install-parts "5 ('Erase', 10, 20, 50, 15) [(57, 27)] [(85, 27), (220, 52)] []
['Erase disk.', 'Erase', 'disk', 'login:']
buttons: [('back', [(790, 667)]), ('cancel', [(930, 668)]), ('install', [(860, 667)])] {} ['done', 'next']
plain: ok | copying took 69 | typed True | drive D off | slide seen | next x7
button word not read: ok | copying took 54 | typed True | drive D off | slide seen | next x7
Next not read on two pages: ok | copying took 45 | typed True | drive D off | slide seen | next x7
buttons want two clicks: ok | copying took 3 | typed True | drive D off | slide not seen | next x14 key x7
buttons want the keyboard: ok | copying took 33 | typed True | drive D off | slide seen | next x7 key x7
empty slide: ok | copying took 69 | typed True | drive D off | slide not seen | next x7
Cancel read as Canc: ok | copying took 69 | typed True | drive D off | slide seen | next x7
no button is ever read: ok | copying took 3 | typed True | drive D off | slide not seen | key x6 system_reset x1
fails: ['the installer says: Installation Failed (its messages are in the report below)'] | copying took None | typed True | drive D off | slide seen | next x6
clicks do nothing: ['the installer stayed on one page (its text is above)'] | copying took None | typed False | drive D off | slide not seen | next x54 key x27
a drive D is wanted: ok | copying took 66 | typed True | drive D on | slide seen | next x7 switch x1
a drive D is wanted, buttons want two clicks: ok | copying took 3 | typed True | drive D on | slide not seen | next x14 key x7 switch x1
a drive D is wanted, the switch does not react: [\"the switch for a drive D on the installer's page about drives could not be pressed\"] | copying took None | typed False | drive D off | slide not seen | next x3 switch x5
the PC restarted by itself within 3 seconds after the two presses of Restart
the login screen was back 11 seconds after the PC restarted
restart button, restarts, back after 10 seconds: ok | clicks 1
the PC restarted by itself within 3 seconds after the two presses of Restart
the login screen was back 7 seconds after the PC restarted
restart button, restarts, back after 3 seconds: ok | clicks 1
the PC restarted by itself within 3 seconds after the two presses of Restart
the login screen was back 59 seconds after the PC restarted
restart button, restarts, back after 60 seconds: ok | clicks 1
the PC restarted by itself within 3 seconds after the two presses of Restart
restart button, restarts, never comes back: the PC went down after the Restart button of the login screen, but did not come back to a login screen | clicks 1
restart button, does nothing: two presses of the Restart button of the login screen did not restart the PC (150 seconds later the PC had not reset itself) | clicks 1
restart button, says that it did not work: the Restart button of the login screen did not restart the PC: That did not work | clicks 1
restart button, no login screen: the Restart button of the login screen was not found on the screen | clicks 0
installed, good: []
drives: no GPT table: the disk of a PC with UEFI does not have a GPT table: dos
drives: D is not /home: the drives are not mounted as asked (boot partition, C, D as /home): / /dev/sda2 ext4;/boot/efi /dev/sda1 vfat;
drives: D is not the third partition: the drives are not mounted as asked (boot partition, C, D as /home): / /dev/sda2 ext4;/boot/efi /dev/sda1 vfat;/home /dev/sda4 ext
drives: C is not 16 GB: drive C is not the 16 GB the page offered: 10737418240
drives: the boot partition is not 512 MB: the boot partition is not 512 MB: 268435456
drives: D is not the rest: drive D is not the rest of the disk (about 7.5 GB): 1073741824
drives: no table entry for /home: the file system table does not have uuid /home ext4;: fstab entries: uuid /boot/efi vfat;uuid / ext4;
drives: the table names a disk, not an id: the file system table does not have uuid / ext4;: fstab entries: uuid /boot/efi vfat;other / ext4;uuid /home ext4;
drives: the account's home is not on D: the account's home is not on drive D, or cannot be written to: the account's home is on: /dev/sda2; a file can be written there: o
drives: the home cannot be written: the account's home is not on drive D, or cannot be written to: the account's home is on: /dev/sda3; a file can be written there: s
drives: the layout line is missing: the report does not say how the disk is laid out: drive layout: missing
installed, good, an older PC with one drive: []
older PC: a GPT table: the disk of an older PC does not have a classic table: gpt
older PC: a second partition: there is a second partition that was not asked for
older PC: not all the room: drive C does not have all the room: 10737418240
older PC: a drive D mounted: the one drive is not mounted as it should be: / /dev/sda1 ext4;/home /dev/sda2 ext4;
older PC: a boot partition mounted: the one drive is not mounted as it should be: / /dev/sda1 ext4;/boot/efi /dev/sda2 vfat;
older PC: it started with UEFI: not seen: firmware: bios
a PC with UEFI judged by the older PC's layout: not seen: firmware: bios; the disk of an older PC does not have a classic table: gpt; the one drive is not mounted as it should be
still live: not seen: live words on the command line: 0
the cursor is not hidden at the start: not seen: quiet splash loglevel=3 vt.global_cursor_default=0 systemd.show_status=0
no secure boot: not seen: secure boot: on
live user kept: the live session's user is still there
root open: not seen: administrator account: root L
free sudo: sudo did not ask for a password
live tools kept: still installed: live-boot
installer kept: still installed: calamares
hardening failed: not seen: first-start hardening: success
tools gone: tools the installed system needs are gone: MISSING:fsck.ext4 MISSING:update-initramfs
clean-up takes too much: an automatic clean-up would remove needed packages: e2fsprogs initramfs-tools
auto login: left over from the live session: automatic login
live sudo rule: left over from the live session: its sudo rule
live polkit rule: left over from the live session: its polkit rule
installer files: left over from the live session: files of the installer
installer in menu: not seen: installer in the menus: 0
plain http: a package source that is not https: deb http://deb.debian.org/debian/ trixie main non-free-firmware
no lock watcher: not seen: running swayidle: 1
lock watcher without the idle program: the screen is not locked by the program that waits for a song or a video: idle watcher: swayidle -w timeout 30
lock watcher with another time: the screen is not locked by the program that waits for a song or a video: idle watcher: swayidle -w timeout 90
lock watcher not seen: the screen is not locked by the program that waits for a song or a video: idle watcher: not reported
locked early: the screen locked itself after 85 seconds, long before its 5 minutes
locked after its time: 
lock line missing: not seen: screen locked
no password prompt program: not seen: running the password prompt program: 1
no password window: not seen: password window open (a request is waiting): 1
firewall off: not seen: firewall=active
no updates: not seen: updates=enabled
no login manager: not seen: login manager: active; its screen still running: 0; text login on the first console: inactive
login screen left running: not seen: login manager: active; its screen still running: 0; text login on the first console: inactive
text login beside the login screen: not seen: login manager: active; its screen still running: 0; text login on the first console: inactive
picture not in the start-up files: not seen: start-up files hold: our picture 1, drivers that should stay out 0;
big drivers in the start-up files: not seen: start-up files hold: our picture 1, drivers that should stay out 0;
audit: audit: FAIL DISK the system disk is not encrypted
update timer off: not seen: update timer: enabled active
updates not set to install by themselves: updates are not set to install by themselves on the image: update settings of the image: MODE=notify SECURITY=
Update now asks for a password: polkit does not let the person at the screen press Update now without a password: polkit, for the person at th
the update settings need no password: polkit lets the person at the screen change the update settings without a password: polkit, for the person at 
polkit not tried: polkit does not let the person at the screen press Update now without a password: polkit, for the person at th
login screen may not restart: polkit does not let the login screen's account restart the computer without a password, so its button cannot w
login screen may not shut down: polkit does not let the login screen's account shut the computer down without a password, so its button cannot
login screen may not restart with others logged in: polkit does not let the login screen's account restart the computer with others logged in without a password, 
login screen may not shut down with others logged in: polkit does not let the login screen's account shut the computer down with others logged in without a password
login screen manages the services: polkit lets the account of the login screen manage the system's services without a password: polkit, for the l
login screen suspends: polkit lets the account of the login screen suspend the computer without a password: polkit, for the login scr
login screen restarts past what blocks it: polkit lets the account of the login screen restart the computer although something blocks it without a passwo
login screen asked from a session: polkit was asked from inside somebody's session, which says nothing about the login screen: polkit, for the lo
pkcheck cannot run for the login screen: polkit's check program could not answer for the account of the login screen: polkit, for the login screen's ac
another account restarts: polkit lets an account that is not the login screen's restart the computer without a password: polkit, for ano
another account shuts down: polkit lets an account that is not the login screen's shut the computer down without a password: polkit, for a
another account restarts with others logged in: polkit lets an account that is not the login screen's restart the computer with others logged in without a pas
another account shuts down with others logged in: polkit lets an account that is not the login screen's shut the computer down with others logged in without a p
another account asked from a session: polkit was asked from inside somebody's session, which says nothing about another account: polkit, for another
pkcheck cannot run for another account: polkit's check program could not answer for another account: polkit, for another account in the same place: re
login screen's polkit not tried: polkit was not asked what the account of the login screen may do: polkit, for the login screen's account: not 
login screen's polkit silent: polkit was not asked what the account of the login screen may do: no answer
another account's polkit not tried: polkit was not asked what another account may do where the login screen is: polkit, for another account in the
another account's polkit silent: polkit was not asked what another account may do where the login screen is: no answer
no notices program: not seen: notices program running: 1
no version kept for going back: the version of Personal OS that came with the image is not kept for going back
installer back after an update: update: after the installation the installer's files, or its entry in the menu, are back: update test, the ins
update test silent: the update test did not print anything
update test not run: 
update install fails: update: the installation did not go as it should: update test, install: exit status 0; now installed: 0.2.0; m
unfinished: the checks inside the installed system did not finish
pictures on the way: ['one', 'two', 'half-a-line'] | asked for the screen: ['one', 'two', 'half-a-line'] | it ended: True
lock, works: ok | passwords tried: [False, True]
lock, checks did not get there: the screen lock could not be tried (the checks inside did not get that far) | passwords tried: []
lock, never locks: the screen did not lock with the Windows key + L shortcut | passwords tried: []
lock, opens for anything: the locked screen opened for a wrong password | passwords tried: [False]
lock, stays shut: the locked screen did not open for the right password | passwords tried: [False, True]" "$got"
fi

# ---- 18b. the boot test's judge of the updates -----------------------------------------------
# The whole way of an update inside the installed system (a source signed by an unknown key is refused, the
# right one is read, the notice and the mark appear, the update is installed and put back, and everything is
# left as it was) is judged from what the checks inside print. Here the judge is tried on the words of a good run
# (the same words that launcher/tests/update-tests.sh gets from the real update program) and on broken ones.
if command -v python3 >/dev/null 2>&1; then
  got=$(python3 -I - "$BT" <<'EOF' 2>&1
import importlib.util, os, sys
os.environ.pop("GITHUB_ACTIONS", None)      # these checks do not depend on where they run
spec = importlib.util.spec_from_file_location("bt", sys.argv[1]); bt = importlib.util.module_from_spec(spec); spec.loader.exec_module(bt)
static = """update timer: enabled active
update notice unit: enabled
update settings of the image: MODE=auto SECURITY=yes 
update timer times: { OnCalendar=*-*-* 03:00:00 ; next_elapse=Sat 2026-12-12 03:04:00 UTC }; after the start: { OnBootSec=15min }
notices program running: 1
update package: installed 0.2.0
update client says: No check has been made yet.
update client badge: {"text":"","class":"none","tooltip":""}
update version kept for going back: personal-os_0.2.0_all.deb 
"""
steps = """update test, an unknown key: exit status 1; accepted: 0; update offered: 0; it said: The update source could not be checked (its signature was not accepted).
update test, the right source: exit status 0; accepted: 1; installed: 0.2.0; offered: 0.2.1; update offered: 1
update test, the mark on the rail: {"text":"U","class":"ready","tooltip":"Updates are ready: Personal OS 0.2.1"}
update test, notices shown by the notices program: 1
update test, install: exit status 0; now installed: 0.2.1; marker of the new version: present; last result: ok; can go back: yes; restart needed: 0
update test, install said: Downloading Personal OS 0.2.1 ...;Installing Personal OS 0.2.1 ...;Personal OS 0.2.1 is the newest version.
update test, after the install: labwc 1, waybar 1, mako 1; settings program present; files kept instead of replaced: 0; version kept for going back: personal-os_0.2.0_all.deb 
update test, the same again: Everything is up to date.
update test, the installer after the install: files back: 0; entry in the menus: 0
update test, going back: exit status 0; now installed: 0.2.0; marker: absent; skipped: 0.2.1
update test, after going back: update offered: 0; skipped: 1; was installed before: 0.2.0; files kept instead of replaced: 0
update test, the installer after going back: files back: 0; entry in the menus: 0
update test, left as it was: the test's address in the package sources: 0; in the settings: 0; folder of the test: absent
"""
good = static + steps
print("good:", bt.judge_updates(good))
print("live session, static part only:", bt.judge_updates(static))
for what, old, new in (
        ("unknown key accepted", "an unknown key: exit status 1; accepted: 0; update offered: 0;", "an unknown key: exit status 0; accepted: 1; update offered: 1;"),
        ("unknown key refused for another reason", "signature was not accepted", "network is unreachable"),
        ("right source not accepted", "exit status 0; accepted: 1; installed: 0.2.0; offered: 0.2.1; update offered: 1", "exit status 1; accepted: 0; installed: 0.2.0; offered: 0.2.0; update offered: 0"),
        ("no newer version seen", "offered: 0.2.1; update offered: 1", "offered: 0.2.0; update offered: 0"),
        ("no mark on the rail", '"class":"ready"', '"class":"none"'),
        ("no notice", "notices program: 1", "notices program: 0"),
        ("install failed", "exit status 0; now installed: 0.2.1; marker of the new version: present; last result: ok; can go back: yes", "exit status 1; now installed: 0.2.0; marker of the new version: absent; last result: failed; can go back: no"),
        ("install without the marker", "marker of the new version: present", "marker of the new version: absent"),
        ("install asks for a restart", "can go back: yes; restart needed: 0", "can go back: yes; restart needed: 1"),
        ("no desktop after install", "labwc 1, waybar 1", "labwc 0, waybar 1"),
        ("no notices program after install", "waybar 1, mako 1", "waybar 1, mako 0"),
        ("settings program gone", "settings program present", "settings program absent"),
        ("files kept after install", "replaced: 0; version kept for going back: personal-os_0.2.0", "replaced: 2; version kept for going back: personal-os_0.2.0"),
        ("no copy kept for going back", "kept for going back: personal-os_0.2.0_all.deb \nupdate test, the same", "kept for going back: \nupdate test, the same"),
        ("second install not idle", "Everything is up to date", "Downloading Personal OS 0.2.1"),
        ("going back failed", "going back: exit status 0; now installed: 0.2.0; marker: absent; skipped: 0.2.1", "going back: exit status 1; now installed: 0.2.1; marker: present; skipped: "),
        ("marker stays after going back", "marker: absent;", "marker: present;"),
        ("skipped version offered again", "update offered: 0; skipped: 1; was installed", "update offered: 1; skipped: 0; was installed"),
        ("files kept after going back", "was installed before: 0.2.0; files kept instead of replaced: 0", "was installed before: 0.2.0; files kept instead of replaced: 4"),
        ("installer back after the install", "the installer after the install: files back: 0;", "the installer after the install: files back: 3;"),
        ("installer's menu entry back after the install", "after the install: files back: 0; entry in the menus: 0", "after the install: files back: 0; entry in the menus: 1"),
        ("installer back after going back", "the installer after going back: files back: 0;", "the installer after going back: files back: 2;"),
        ("installer line missing", "update test, the installer after going back: files back: 0; entry in the menus: 0\n", ""),
        ("test address left in the package sources", "package sources: 0;", "package sources: 1;"),
        ("test address left in the settings", "in the settings: 0;", "in the settings: 1;"),
        ("test folder left", "folder of the test: absent", "folder of the test: present")):
    assert old in good, old
    print(what + ":", "; ".join(bt.judge_updates(good.replace(old, new)))[:150])
skipped = static + "update test: not run (no staged package in build)\n"
print("not run, on a developer's computer:", bt.judge_updates(skipped))
os.environ["GITHUB_ACTIONS"] = "true"
print("not run, in the cloud build:", bt.judge_updates(skipped))
print("cut short:", bt.judge_updates(static + steps.split("\n")[0] + "\n")[:1])
EOF
)
  check boot-test-update-judge "good: []
live session, static part only: []
unknown key accepted: update: a source signed by an unknown key was not refused as it should be: update test, an unknown key: exit status 0; accepted: 1; update offered: 1;
unknown key refused for another reason: update: a source signed by an unknown key was not refused as it should be: update test, an unknown key: exit status 1; accepted: 0; update offered: 0;
right source not accepted: update: the signed source was not accepted, or no newer version was seen: update test, the right source: exit status 1; accepted: 0; installed: 0.2.0;
no newer version seen: update: the signed source was not accepted, or no newer version was seen: update test, the right source: exit status 0; accepted: 1; installed: 0.2.0;
no mark on the rail: update: the rail's mark did not say that an update is ready
no notice: update: the notice \"Updates are ready\" was not shown by the notices program
install failed: update: the installation did not go as it should: update test, install: exit status 1; now installed: 0.2.0; marker of the new version: absent; last r
install without the marker: update: the installation did not go as it should: update test, install: exit status 0; now installed: 0.2.1; marker of the new version: absent; last r
install asks for a restart: update: the installation did not go as it should: update test, install: exit status 0; now installed: 0.2.1; marker of the new version: present; last 
no desktop after install: update: after the installation the desktop, or what it keeps, is not as it should be: update test, after the install: labwc 0, waybar 1, mako 1; setti
no notices program after install: update: after the installation the desktop, or what it keeps, is not as it should be: update test, after the install: labwc 1, waybar 1, mako 0; setti
settings program gone: update: after the installation the desktop, or what it keeps, is not as it should be: update test, after the install: labwc 1, waybar 1, mako 1; setti
files kept after install: update: after the installation the desktop, or what it keeps, is not as it should be: update test, after the install: labwc 1, waybar 1, mako 1; setti
no copy kept for going back: update: after the installation the desktop, or what it keeps, is not as it should be: update test, after the install: labwc 1, waybar 1, mako 1; setti
second install not idle: update: a second installation did not say that everything is up to date
going back failed: update: going back to the earlier version did not work: update test, going back: exit status 1; now installed: 0.2.1; marker: present; skipped: 
marker stays after going back: update: going back to the earlier version did not work: update test, going back: exit status 0; now installed: 0.2.0; marker: present; skipped: 0.2.1
skipped version offered again: update: after going back the skipped version is offered again, or files were kept: update test, after going back: update offered: 1; skipped: 0; was i
files kept after going back: update: after going back the skipped version is offered again, or files were kept: update test, after going back: update offered: 0; skipped: 1; was i
installer back after the install: update: after the installation the installer's files, or its entry in the menu, are back: update test, the installer after the install: files back: 3;
installer's menu entry back after the install: update: after the installation the installer's files, or its entry in the menu, are back: update test, the installer after the install: files back: 0;
installer back after going back: update: after going back the installer's files, or its entry in the menu, are back: update test, the installer after going back: files back: 2; entry 
installer line missing: update: after going back the installer's files, or its entry in the menu, are back: 
test address left in the package sources: update: the test did not leave the system as it was: update test, left as it was: the test's address in the package sources: 1; in the settings: 0; fo
test address left in the settings: update: the test did not leave the system as it was: update test, left as it was: the test's address in the package sources: 0; in the settings: 1; fo
test folder left: update: the test did not leave the system as it was: update test, left as it was: the test's address in the package sources: 0; in the settings: 0; fo
not run, on a developer's computer: []
not run, in the cloud build: ['the update test did not run: no staged package in build']
cut short: ['update: the signed source was not accepted, or no newer version was seen: ']" "$got"
fi

# ---- 19. the boot test's judge of the kinds of apps ---------------------------------

got=$(python3 - "$REPO/image/boot-test.py" <<'EOF'
import importlib.util, sys
sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("bt", sys.argv[1])
bt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bt)
good = """kinds of apps: exe|off|light|PC programs (.exe);apk|planned|heavy|Phone apps (.apk);
Settings window open: 1
turning PC programs on: exit status 0 after 141 seconds
apt says: 0 upgraded, 187 newly installed, 0 to remove and 0 not upgraded.
kinds of apps now: exe|on|light|PC programs (.exe)
wine: wine-10.0 (Debian 10.0~repack-6); 32-bit programs allowed: i386 
the .exe drive: exit status 0 after 38 seconds; Your .exe drive is ready.; 151 MB
the drive's marks: the engine's set-up mark there; ours there; fonts done there; the first files: .update-timestamp dosdevices drive_c system.reg user.reg userdef.reg 
the fonts replaced: 5
finishing a drive that has no marks: exit status 0 after 41 seconds; marks: engine there, ours there; says: 2 note(s) about finishing, Your .exe drive is ready.
a program in the finished drive: Microsoft Windows 10.0.19045
7-Zip package: 1888526 bytes, sha256 abc, seen as msi
the package's window program running: 1
the package installed without questions: exit status 0 after 52 seconds; the program: installed; says: 7-Zip installed.;
the package's program says: 7-Zip 24.09 (x64) : Copyright (c) 1999-2024 Igor Pavlov : 2024-11-29
the package taken away again: exit status 0; the program: gone
the package installed again: its key: {23170F69-40C1-2702-2409-000001000000}; the program: installed; kind: msi
the package taken away through the launcher: exit status 0 after 6 seconds; its folder: gone; in the list: 0 time(s); says: open-app: warning: starting this .exe program without the sandbox.;
the package taken away the quick way: exit status 0 after 3 seconds; its folder: gone; in the list: 0 time(s); the installer's record: 0 line(s); says: 7-Zip 24.09 (x64 edition) was taken away.|Its folder is gone (31 files).|Its entry is gone from the list of installed programs.|The installer's record of it is gone.|
the package installed once more after the quick way: its key: {23170F69-40C1-2702-2409-000001000000}; the program: installed
the package taken away at the end: its folder: gone
the drive made new: exit status 0 after 63 seconds; the old file: gone; the new drive: there; marks: ours there, fonts there; says: Your .exe drive is new.
a program in the new drive: Microsoft Windows 10.0.19045
a 64-bit .exe program says: Microsoft Windows 10.0.19045
a 32-bit .exe program says: Microsoft Windows 10.0.19045
a .exe program and a private file: could not read it
a program in a folder of its own: its file: part-of-the-program; below: part-below; the folder above: hidden; written next to it: no
a program in a main folder: its part: main-part; another file: hidden
the two switches at first: films|off|light|Films and music (VLC);office|off|light|Office documents (LibreOffice);
files that need a switch open with: the viewer for 16 of 16
with the switches off: a film that the browser cannot play: film personal-os-settings apps --want films --file /tmp/switch-check/A film #1.avi; one that it can: film personal-os-run personal-os-browser; a letter: office personal-os-settings apps --want office --file /tmp/switch-check/letter.docx
Settings opened at the switch for that film: 1
turning films and music on: status 0 after 41 seconds; the player: /usr/bin/vlc; it says: VLC version 3.0.24 Vetinari (3.
with films and music on: the switch: films|on|light|Films and music (VLC); the film: film personal-os-run vlc --started-from-file /tmp/switch-check/A film #1.avi; the one that the browser can play: film personal-os-run vlc --started-from-file /tmp/switch-check/clip.mp4; a letter: office personal-os-settings apps --want office
the player plays a sound file to the end: status 0
turning films and music off, with its programs: status 0; the player: gone; the switch: films|off|light|Films and music (VLC); the film again: film personal-os-settings apps --want films
Notepad running: 1
the hook for programs started directly: enabled interpreter /usr/local/bin/open-app 
a program with the execute mark, started directly: running: 1
a program left something running in the background: notepad.exe running: 1
the drive says: busy|program notepad.exe|
the next program, started next to the one that stays: exit status 0 after 3 seconds; says: 
a batch file of the drive, next to it: exit status 4 after 4 seconds; the mark it left: joined; says: 
a program from outside the drive and one of the drive, started together next to it: exit status 0 and 0 after 5 seconds; says: 
the copy of the outside program in the drive: 1 folder(s); 1 file(s) with its name; the original is still there: yes
still running after that: notepad.exe running: 1; the drive: busy|program notepad.exe|
the next program while the drive is taken: exit status 5 after 0 seconds; says: open-app: Another PC program is still running in your .exe drive, and only one can run there at a time. Running now: notepad.exe. Run this again with --replace to stop it first, or close it (Settings, Apps and memory).
the same with --replace: exit status 0 after 2 seconds; says: VM
after that: notepad.exe running: 0; the drive: free|
six programs opened in the same moment: running: 6 after 31 seconds; the drive: busy; says: 
the check of PC programs: exit status 0 after 74 seconds; 12 good, 0 to look at, 0 problems, 1 not tried; result|good|Everything that was tried works.
the check says: skip|lastrun|Not tried|The last PC program that was opened said nothing, which is fine.
the check, one program: ok A test program ran; several: ok 4 test programs ran at the same moment
the check left in the drive: 0 file(s); the drive: free
7-Zip installer: 1589510 bytes, sha256 abc, seen as exe
7-Zip installer window running: 1
7-Zip installed without questions: exit status 0
7-Zip says: 7-Zip 24.09 (x64) : Copyright (c) 1999-2024 Igor Pavlov : 2024-11-29
7-Zip window program running: 1
7-Zip shortcuts that the installer made: users/user/AppData/Roaming/Microsoft/Windows/Start Menu/Programs/7-Zip/7-Zip File Manager.lnk|users/user/AppData/Roaming/Microsoft/Windows/Start Menu/Programs/7-Zip/7-Zip Help.lnk|
the Start menu program says: 1 PC program(s) in the Start menu, 1 entry made or changed
Start menu list: 4f2a9c01b7de|7-Zip File Manager|users/user/AppData/Roaming/Microsoft/Windows/Start Menu/Programs/7-Zip/7-Zip File Manager.lnk|C:\\Program Files\\7-Zip\\7zFM.exe
Start menu entries: 1; names: 7-Zip File Manager|
7-Zip shortcut starts the program itself: Program Files/7-Zip/7zFM.exe
shortcuts that Wine wrote: with nothing added starts: Program Files/7-Zip/7zFM.exe; with words added starts: nothing
Start menu entry of 7-Zip: Exec=personal-os-pc-menu run 4f2a9c01b7de; Icon=personal-os-pc-program; rights 644
7-Zip started from its Start menu entry: running: 1
the programs that can be uninstalled: PersonalOSBootTest|Boot Test Program|1.2.3|Test Maker|5120;7-Zip|7-Zip 24.09 (x64)|24.09|Igor Pavlov|5800;
uninstalling it: exit status 0 after 6 seconds; its mark: gone; says: 
the programs that can be uninstalled afterwards: 7-Zip|7-Zip 24.09 (x64)|24.09|Igor Pavlov|5800;
uninstalling it a second time: exit status 2; says: open-app: no PC program with the name 'PersonalOSBootTest' is installed in your .exe drive (see: personal-os-pc-menu installed).
extras on the disk: wine-mono-9.4.0-x86.msi 
the layer said: 
the .exe drive before the first .NET program: 1386 MB; the runtime in it: 
the first .NET program took 9 seconds; the .exe drive is now 1712 MB; the runtime in the drive: mono-2.0 
the launcher said: open-app: setting up .NET in your .exe drive (once, a few seconds);
the .NET program says: PROBE-NET ok version=4.0.30319.42000 bits=64 sum=338350 file=ok runtime=\"Mono 9.4.0\"
the .NET program says: PROBE-SOUND devices=1 open=0 prepare=0 write=0 played=yes asked_ms=600 took_ms=640
a second .NET program, runs: 1
a second .NET program took 3 seconds; the launcher said: 
sound cards in the kernel: 1
a .exe program plays a tone: PROBE-SOUND devices=1 open=0 prepare=0 write=0 played=yes asked_ms=8000 took_ms=8030
a .NET program with a window, in the desktop's list of windows: 9 of 10 looks: personal-os-probe-window.exe|shown
a .NET program with a window says: PROBE-WINDOW shown at 420,320 size 456x199 on a screen of 1280x800 PROBE-WINDOW closed after_ms=25003
a .NET program with a window, tries: 1; the first try had it in the desktop's list at 9 of 10 looks
switched off: exit status 0; exe|off|light|PC programs (.exe); open-app then says: open-app: the .exe layer is switched off. Turn it on in Settings, under
switched on again: exit status 0; exe|on|light|PC programs (.exe)
look check: Nothing wrong with the look.
look settings count: 235; changed to begin with: 0
making the look's files again takes (ms): 120
look set the clock: exit status 0; 
after the change: waybar 1, mako 1, labwc 1; the hour's colour in the rail's style: 1; the minutes': 1; seconds on the rail: 2
the toolkit reads the watch's picture: yes; the one that draws the watch: /usr/local/bin/personal-os-clockface
clock design round: exit status 0; rails running: 1; a new rail: yes; the watch is in the rail's list: 1; the picture of the watch: made
clock design card: exit status 0; rails running: 1; a new rail: yes; the watch is in the rail's list: 0; the picture of the watch: made
clock design line: exit status 0; rails running: 1; a new rail: yes; the watch is in the rail's list: 0; the picture of the watch: made
clock design stacked: exit status 0; rails running: 1; a new rail: yes; the watch is in the rail's list: 0; the picture of the watch: made
the clock is back to the digits: exit status 0; rails running: 1; the watch is in the rail's list: 0
look preset daylight: exit status 0; 
after the light look: waybar 1, mako 1, labwc 1; the notices program has the light look: 1
look back to the original: exit status 0; changed settings left: 0
after going back: waybar 1, mako 1, labwc 1; the hour's colour is gone from the rail's style: 0
before the click: exe|off|light|PC programs (.exe)
after a click on the switch, the question and the password: exe|on|light|PC programs (.exe)
the network program lists: exit status 0; 
the cable connection in use: Wired connection 1 on enp0s2
the network now: address 10.0.2.15/24, gateway 10.0.2.2, name server 10.0.2.3
as the system keeps it before: method auto, address '', gateway '', dns ''
set by hand: exit status 0; says: Wired connection 1: Saved and in use.
set by hand, as the system keeps it: method manual, address '10.0.2.15/24', gateway '10.0.2.2', dns '10.0.2.3'
set by hand, as the computer has it: address 10.0.2.15/24, gateway 10.0.2.2, name server 10.0.2.3
set by hand, the network works (said, not judged): a name is found: yes; a web site is reached: yes
given back to the network: exit status 0; says: Wired connection 1: Saved and in use.
given back, as the system keeps it: method auto, address '', gateway '', dns ''
given back, as the computer has it: address 10.0.2.15/24, from the network: yes
a gateway outside the network: exit status 2; says: personal-os-network: the gateway 203.0.113.1 is not in the same network as 10.0.2.15 (10.0.2.0/24): the computer could not reach it; the connection is still: method auto
IPv6 off, saved only: exit status 0; as the system keeps it: disabled
IPv6 from the network again, saved only: exit status 0; as the system keeps it: auto
a new cable connection, saved only: exit status 0; says: Test cable: Saved. It is used when a cable is plugged in.
the new one, as the system keeps it: type 802-3-ethernet, method manual, address '192.168.50.5/24', gateway '192.168.50.1', dns '192.168.50.1'
taken away again: exit status 0; connections with that name left: 0
Wi-Fi after connecting through Settings: wlan0:wifi:connected:Dawn Test wlan1:wifi:unmanaged: 
password files left behind: 0"""
print("apps, good:", bt.judge_apps(good, True))
for what, old, new in (
        ("was on before", "kinds of apps: exe|off|", "kinds of apps: exe|on|"),
        ("no settings window", "Settings window open: 1", "Settings window open: 0"),
        ("install failed", "on: exit status 0 after", "on: exit status 5 after"),
        ("not on after", "apps now: exe|on|", "apps now: exe|off|"),
        ("no wine", "wine: wine-10.0 (Debian 10.0~repack-6)", "wine: sh: 1: wine: not found"),
        ("no 32-bit side", "allowed: i386", "allowed: "),
        ("no drive", "drive: exit status 0", "drive: exit status 5"),
        ("64-bit does not run", "64-bit .exe program says: Microsoft Windows 10.0.19045", "64-bit .exe program says: "),
        ("32-bit does not run", "32-bit .exe program says: Microsoft Windows 10.0.19045", "32-bit .exe program says: "),
        ("sandbox leaks", "could not read it", "IT READ THE FILE"),
        ("a program does not get its folder", "its file: part-of-the-program;", "its file: nothing;"),
        ("a program does not start in its folder", "below: part-below;", "below: nothing;"),
        ("a program reads the folder above its own", "the folder above: hidden;", "the folder above: IT READ THE FILE;"),
        ("a program writes next to itself", "written next to it: no", "written next to it: YES"),
        ("no line about a program's folder", "a program in a folder of its own:", "a programme in a folder of its own:"),
        ("a program in a main folder does not get its part", "its part: main-part;", "its part: nothing;"),
        ("a program in a main folder reads another file", "another file: hidden", "another file: IT READ THE FILE"),
        ("the two switches are missing", "the two switches at first: films|off|light|Films and music (VLC);office|off|light|Office documents (LibreOffice);", "the two switches at first: "),
        ("the switch for films is on at first", "the two switches at first: films|off|light|Films and music (VLC);office|off|light|Office documents (LibreOffice);", "the two switches at first: films|on|light|Films and music (VLC);office|off|light|Office documents (LibreOffice);"),
        ("an office document opens with nothing", "files that need a switch open with: the viewer for 16 of 16", "files that need a switch open with: the viewer for 15 of 16 (x.docx (application/vnd.openxmlformats-officedocument.wordprocessingml.document): nothing)"),
        ("a film is not sent to its switch", "with the switches off: a film that the browser cannot play: film personal-os-settings apps --want films --file /tmp/switch-check/A film #1.avi; one that it can: film personal-os-run personal-os-browser; a letter: office personal-os-settings apps --want office --file /tmp/switch-check/letter.docx", "with the switches off: a film that the browser cannot play: film personal-os-run personal-os-browser --app=file /tmp/switch-check/A film #1.avi; one that it can: film personal-os-run personal-os-browser; a letter: office personal-os-settings apps --want office --file /tmp/switch-check/letter.docx"),
        ("a letter is sent to the switch for films", "with the switches off: a film that the browser cannot play: film personal-os-settings apps --want films --file /tmp/switch-check/A film #1.avi; one that it can: film personal-os-run personal-os-browser; a letter: office personal-os-settings apps --want office --file /tmp/switch-check/letter.docx", "with the switches off: a film that the browser cannot play: film personal-os-settings apps --want films --file /tmp/switch-check/A film #1.avi; one that it can: film personal-os-run personal-os-browser; a letter: office personal-os-settings apps --want films --file /tmp/switch-check/letter.docx"),
        ("Settings does not open at the switch", "Settings opened at the switch for that film: 1", "Settings opened at the switch for that film: 0"),
        ("the switch for films cannot be turned on", "turning films and music on: status 0 after 41 seconds; the player: /usr/bin/vlc; it says: VLC version 3.0.24 Vetinari (3.", "turning films and music on: status 5 after 41 seconds; the player: /usr/bin/vlc; it says: VLC version 3.0.24 Vetinari (3."),
        ("the player is not there after turning on", "turning films and music on: status 0 after 41 seconds; the player: /usr/bin/vlc; it says: VLC version 3.0.24 Vetinari (3.", "turning films and music on: status 0 after 41 seconds; the player: not there; it says: "),
        ("a film stays away from the player that is on", "with films and music on: the switch: films|on|light|Films and music (VLC); the film: film personal-os-run vlc --started-from-file /tmp/switch-check/A film #1.avi; the one that the browser can play: film personal-os-run vlc --started-from-file /tmp/switch-check/clip.mp4; a letter: office personal-os-settings apps --want office", "with films and music on: the switch: films|on|light|Films and music (VLC); the film: film personal-os-settings apps --want films --file /tmp/switch-check/A film #1.avi; the one that the browser can play: film personal-os-run vlc --started-from-file /tmp/switch-check/clip.mp4; a letter: office personal-os-settings apps --want office"),
        ("the player does not play", "the player plays a sound file to the end: status 0", "the player plays a sound file to the end: status 124"),
        ("the player stays after turning off with its programs", "turning films and music off, with its programs: status 0; the player: gone; the switch: films|off|light|Films and music (VLC); the film again: film personal-os-settings apps --want films", "turning films and music off, with its programs: status 0; the player: /usr/bin/vlc; the switch: films|off|light|Films and music (VLC); the film again: film personal-os-settings apps --want films"),
        ("the switch stays on after turning off", "turning films and music off, with its programs: status 0; the player: gone; the switch: films|off|light|Films and music (VLC); the film again: film personal-os-settings apps --want films", "turning films and music off, with its programs: status 0; the player: gone; the switch: films|on|light|Films and music (VLC); the film again: film personal-os-settings apps --want films"),
        ("no window", "Notepad running: 1", "Notepad running: 0"),
        ("the drive is not marked as set up", "; ours there; fonts done there;", "; ours MISSING; fonts done there;"),
        ("the fonts are not marked as done", "; ours there; fonts done there;", "; ours there; fonts done MISSING;"),
        ("no marks line", "the drive's marks:", "the drive: "),
        ("no fonts were replaced", "the fonts replaced: 5", "the fonts replaced: 0"),
        ("a drive without marks is not finished", "finishing a drive that has no marks: exit status 0", "finishing a drive that has no marks: exit status 5"),
        ("finishing leaves no mark of ours", "marks: engine there, ours there; says: 2", "marks: engine there, ours MISSING; says: 2"),
        ("the engine's own mark after finishing is only printed", "marks: engine there, ours there; says: 2", "marks: engine MISSING, ours there; says: 2"),
        ("finishing is not said in words", "says: 2 note(s)", "says: 0 note(s)"),
        ("finishing takes too long", "has no marks: exit status 0 after 41 seconds", "has no marks: exit status 0 after 401 seconds"),
        ("no program runs after finishing", "a program in the finished drive: Microsoft Windows 10.0.19045", "a program in the finished drive: "),
        ("the package does not install", "the package installed without questions: exit status 0", "the package installed without questions: exit status 1603"),
        ("the package leaves no program", "after 52 seconds; the program: installed;", "after 52 seconds; the program: MISSING;"),
        ("the package takes too long", "after 52 seconds; the program: installed;", "after 501 seconds; the program: installed;"),
        ("no line about the package", "the package installed without questions:", "the package: "),
        ("the package is not installed again", "the package installed again: its key: {23170F69-40C1-2702-2409-000001000000}; the program: installed; kind: msi",
         "the package installed again: its key: none; the program: MISSING; kind: other"),
        ("the launcher does not know the package as a package", "the program: installed; kind: msi", "the program: installed; kind: other"),
        ("no line about installing the package again", "the package installed again:", "the package: "),
        ("the package is not taken away through the launcher", "the package taken away through the launcher: exit status 0",
         "the package taken away through the launcher: exit status 1"),
        ("the folder stays after the launcher took the package away", "after 6 seconds; its folder: gone;", "after 6 seconds; its folder: STILL THERE;"),
        ("the package stays in the list after the launcher took it away", "its folder: gone; in the list: 0 time(s); says: open-app",
         "its folder: gone; in the list: 1 time(s); says: open-app"),
        ("taking the package away through the launcher takes too long", "through the launcher: exit status 0 after 6 seconds",
         "through the launcher: exit status 0 after 451 seconds"),
        ("no line about taking the package away through the launcher", "the package taken away through the launcher:", "the package: "),
        ("the quick way fails", "the package taken away the quick way: exit status 0", "the package taken away the quick way: exit status 5"),
        ("the quick way leaves the folder", "after 3 seconds; its folder: gone;", "after 3 seconds; its folder: STILL THERE;"),
        ("the quick way leaves the package in the list", "its folder: gone; in the list: 0 time(s); the installer's record", "its folder: gone; in the list: 1 time(s); the installer's record"),
        ("the quick way leaves the record of the installer", "the installer's record: 0 line(s);", "the installer's record: 2 line(s);"),
        ("the quick way takes too long", "the quick way: exit status 0 after 3 seconds", "the quick way: exit status 0 after 201 seconds"),
        ("no line about the quick way", "the package taken away the quick way:", "the package: "),
        ("the package is not installed again after the quick way", "the package installed once more after the quick way: its key: {23170F69-40C1-2702-2409-000001000000}; the program: installed",
         "the package installed once more after the quick way: its key: none; the program: MISSING"),
        ("no line about installing the package once more", "the package installed once more after the quick way:", "the package: "),
        ("the drive is not made new", "the drive made new: exit status 0", "the drive made new: exit status 1"),
        ("the old file is still there after the new drive", "the old file: gone;", "the old file: STILL THERE;"),
        ("the new drive is missing", "the new drive: there;", "the new drive: MISSING;"),
        ("the new drive is not marked", "marks: ours there, fonts there; says: Your", "marks: ours MISSING, fonts there; says: Your"),
        ("the new drive has no fonts mark", "marks: ours there, fonts there; says: Your", "marks: ours there, fonts MISSING; says: Your"),
        ("the new drive takes too long", "the drive made new: exit status 0 after 63 seconds", "the drive made new: exit status 0 after 801 seconds"),
        ("no program runs in the new drive", "a program in the new drive: Microsoft Windows 10.0.19045", "a program in the new drive: "),
        ("no line about the new drive", "the drive made new:", "the drive: "),
        ("no hook", "enabled interpreter /usr/local/bin/open-app", "disabled"),
        ("direct start does not run", "started directly: running: 1", "started directly: running: 0"),
        ("nothing stays in the background", "left something running in the background: notepad.exe running: 1",
         "left something running in the background: notepad.exe running: 0"),
        ("the program that stays is not named", "the drive says: busy|program notepad.exe|", "the drive says: busy|"),
        ("the drive is not taken", "the drive says: busy|program notepad.exe|", "the drive says: free|"),
        ("the next program is started next to it, not refused", "next to the one that stays: exit status 0 after 3 seconds",
         "next to the one that stays: exit status 5 after 3 seconds"),
        ("the next program is slow to join", "next to the one that stays: exit status 0 after 3 seconds",
         "next to the one that stays: exit status 0 after 400 seconds"),
        ("the next program is asked about", "next to the one that stays: exit status 0 after 3 seconds; says: ",
         "next to the one that stays: exit status 0 after 3 seconds; says: A PC program is still running (notepad.exe). Running now: notepad.exe."),
        ("the next program blames the program", "next to the one that stays: exit status 0 after 3 seconds; says: ",
         "next to the one that stays: exit status 0 after 3 seconds; says: ended after 0 second(s), with the code 5"),
        ("no line about the next program", "the next program, started next to the one that stays:", "the next program, going on:"),
        ("the batch file's number is lost", "exit status 4 after 4 seconds", "exit status 0 after 4 seconds"),
        ("the batch file left no mark", "the mark it left: joined", "the mark it left: cat: joined.txt: No such file"),
        ("no line about the batch file", "a batch file of the drive, next to it:", "a batch file, there:"),
        ("one of the two together fails", "exit status 0 and 0 after 5 seconds", "exit status 0 and 5 after 5 seconds"),
        ("the one from outside fails", "exit status 0 and 0 after 5 seconds", "exit status 1 and 0 after 5 seconds"),
        ("the two together refused in words", "exit status 0 and 0 after 5 seconds; says: ",
         "exit status 0 and 0 after 5 seconds; says: open-app: Another PC program is still running. Running now: notepad.exe."),
        ("no copy of the outside program", "in the drive: 1 folder(s); 1 file(s)", "in the drive: 0 folder(s); 0 file(s)"),
        ("the copy has another name", "1 folder(s); 1 file(s) with its name", "1 folder(s); 0 file(s) with its name"),
        ("the original is gone", "the original is still there: yes", "the original is still there: no"),
        ("joining stopped the one that stays", "still running after that: notepad.exe running: 1;", "still running after that: notepad.exe running: 0;"),
        ("the one that stays is no longer named", "still running after that: notepad.exe running: 1; the drive: busy|program notepad.exe|",
         "still running after that: notepad.exe running: 1; the drive: free|"),
        ("the next program is not refused", "drive is taken: exit status 5 after 0 seconds", "drive is taken: exit status 0 after 0 seconds"),
        ("the refusal does not name the program", "Running now: notepad.exe.", "Running now: nothing."),
        ("the refusal blames the program", "only one can run there at a time.", "ended after 0 second(s), with the code 5."),
        ("the refusal does not say how to go on", "Run this again with --replace to stop it first", "Try again later"),
        ("--replace fails", "the same with --replace: exit status 0", "the same with --replace: exit status 5"),
        ("the program stays after --replace", "after that: notepad.exe running: 0;", "after that: notepad.exe running: 1;"),
        ("the drive is still taken after --replace", "the drive: free|", "the drive: busy|"),
        ("only one of six programs runs", "the same moment: running: 6 after 31 seconds", "the same moment: running: 1 after 31 seconds"),
        ("the others of six are refused", "the drive: busy; says: ", "the drive: busy; says: ended after 0 second(s), with the code 5"),
        ("the others of six are asked about", "the drive: busy; says: ", "the drive: busy; says: Running now: notepad.exe."),
        ("six programs are slow to start", "running: 6 after 31 seconds", "running: 6 after 400 seconds"),
        ("the drive is not taken by six", "the drive: busy; says: ", "the drive: free; says: "),
        ("no line about six programs", "six programs opened in the same moment:", "some programs were opened:"),
        ("the check does not finish", "the check of PC programs: exit status 0", "the check of PC programs: exit status 124"),
        ("the check finds a problem", "0 problems, 1 not tried", "2 problems, 1 not tried"),
        ("the check tries too little", "exit status 0 after 74 seconds; 12 good", "exit status 0 after 74 seconds; 3 good"),
        ("the check does not call it good", "result|good|Everything", "result|problems|One thing needs a look"),
        ("the check takes too long", "after 74 seconds; 12 good", "after 900 seconds; 12 good"),
        ("one test program does not run", "ok A test program ran", "problem A test program did not start"),
        ("four test programs do not run together", "ok 4 test programs ran at the same moment", "problem 2 of 4 test programs did not start"),
        ("no line about the check", "the check of PC programs: exit", "the checking: exit"),
        ("the check leaves files", "the check left in the drive: 0 file(s)", "the check left in the drive: 3 file(s)"),
        ("the check leaves a program", "0 file(s); the drive: free", "0 file(s); the drive: busy"),
        ("the program of the installer is not listed", "PersonalOSBootTest|Boot Test Program|1.2.3|Test Maker|5120;7-Zip", "7-Zip"),
        ("the listed program has lost its name", "|Boot Test Program|1.2.3|", "||1.2.3|"),
        ("the program's own command did not run", "its mark: gone", "its mark: still there"),
        ("uninstalling fails", "uninstalling it: exit status 0", "uninstalling it: exit status 5"),
        ("uninstalling is slow", "exit status 0 after 6 seconds; its mark", "exit status 0 after 500 seconds; its mark"),
        ("uninstalling blames the program", "its mark: gone; says: ", "its mark: gone; says: the uninstaller of PersonalOSBootTest ended with the code 3."),
        ("the program is still listed afterwards", "uninstalled afterwards: 7-Zip", "uninstalled afterwards: PersonalOSBootTest|Boot Test Program|1.2.3|Test Maker|5120;7-Zip"),
        ("no line about the list afterwards", "the programs that can be uninstalled afterwards:", "the programs now:"),
        ("an unknown program is not turned away", "a second time: exit status 2;", "a second time: exit status 0;"),
        ("an unknown program is turned away without words", "no PC program with the name", "something happened to"),
        ("installer does not open", "installer window running: 1", "installer window running: 0"),
        ("7-Zip does not run", "7-Zip says: 7-Zip 24.09", "7-Zip says: "),
        ("7-Zip window missing", "window program running: 1", "window program running: 0"),
        ("no Start menu entry", "Start menu entries: 1; names: 7-Zip File Manager|", "Start menu entries: 0; names: "),
        ("no Start menu line", "Start menu entries: 1; names: 7-Zip File Manager|", "Start menu: nothing"),
        ("the wrong program in the Start menu", "names: 7-Zip File Manager|", "names: Notepad|"),
        ("uninstall in the Start menu", "Start menu entries: 1; names: 7-Zip File Manager|",
         "Start menu entries: 2; names: 7-Zip File Manager|Uninstall 7-Zip|"),
        ("help in the Start menu", "Start menu entries: 1; names: 7-Zip File Manager|",
         "Start menu entries: 2; names: 7-Zip File Manager|7-Zip Help|"),
        ("shortcut of the installer is not read at all", "7-Zip shortcut starts the program itself: Program Files/7-Zip/7zFM.exe",
         "7-Zip shortcut starts the program itself: Traceback (most recent call last):"),
        ("shortcut of the installer takes the old way", "7-Zip shortcut starts the program itself: Program Files/7-Zip/7zFM.exe",
         "7-Zip shortcut starts the program itself: nothing"),
        ("no line about the shortcut", "7-Zip shortcut starts the program itself: Program Files/7-Zip/7zFM.exe",
         "7-Zip shortcut: nothing said"),
        ("a Wine shortcut with nothing added is not a plain start", "with nothing added starts: Program Files/7-Zip/7zFM.exe;",
         "with nothing added starts: nothing;"),
        ("a Wine shortcut with words added is taken as plain", "with words added starts: nothing",
         "with words added starts: Program Files/7-Zip/7zFM.exe"),
        ("no line about the Wine shortcuts", "shortcuts that Wine wrote: with nothing added", "shortcuts that Wine made: with nothing added"),
        ("Wine's script host could not be used", "shortcuts that Wine wrote: with nothing added starts: Program Files/7-Zip/7zFM.exe; with words added starts: nothing",
         "shortcuts that Wine wrote: not made (wine: cannot find wscript.exe)"),
        ("entry does not start 7-Zip", "from its Start menu entry: running: 1", "from its Start menu entry: running: 0"),
        ("no entry to start", "from its Start menu entry: running: 1", "from its Start menu entry: no entry"),
        ("off does not stop", "the .exe layer is switched off", "Notepad started"),
        ("off fails", "switched off: exit status 0; exe|off|", "switched off: exit status 5; exe|on|"),
        ("on again fails", "switched on again: exit status 0; exe|on|", "switched on again: exit status 0; exe|off|"),
        ("click did nothing", "the password: exe|on|", "the password: exe|off|"),
        ("on before the click", "before the click: exe|off|", "before the click: exe|on|"),
        ("Wi-Fi not connected", "wlan0:wifi:connected:Dawn Test", "wlan0:wifi:disconnected:"),
        ("look has a problem", "look check: Nothing wrong with the look.", "look check: look.conf line 1: bad"),
        ("look is slow", "takes (ms): 120", "takes (ms): 9000"),
        ("clock colour not on the rail", "rail's style: 1; the minutes", "rail's style: 0; the minutes"),
        ("rail stops after the light look", "after the light look: waybar 1", "after the light look: waybar 0"),
        ("look does not go back", "changed settings left: 0", "changed settings left: 3"),
        ("toolkit cannot read the watch", "the toolkit reads the watch's picture: yes", "the toolkit reads the watch's picture: no"),
        ("two rails after a design", "clock design card: exit status 0; rails running: 1", "clock design card: exit status 0; rails running: 2"),
        ("the rail was not started again", "clock design line: exit status 0; rails running: 1; a new rail: yes",
         "clock design line: exit status 0; rails running: 1; a new rail: no"),
        ("no watch in the rail's list", "a new rail: yes; the watch is in the rail's list: 1; the picture of the watch: made",
         "a new rail: yes; the watch is in the rail's list: 0; the picture of the watch: made"),
        ("no picture of the watch", "the watch is in the rail's list: 1; the picture of the watch: made",
         "the watch is in the rail's list: 1; the picture of the watch: none"),
        ("the design does not change", "clock design stacked: exit status 0", "clock design stacked: exit status 3"),
        ("the watch stays after going back", "the clock is back to the digits: exit status 0; rails running: 1; the watch is in the rail's list: 0",
         "the clock is back to the digits: exit status 0; rails running: 1; the watch is in the rail's list: 1"),
        ("extras not there", "extras on the disk: wine-mono-9.4.0-x86.msi", "extras on the disk: "),
        (".NET does not run", "PROBE-NET ok", "PROBE-NET failed"),
        (".NET gives a wrong sum", "sum=338350", "sum=1"),
        ("launcher did not set up .NET", "setting up .NET in your .exe drive", "nothing to say"),
        ("runtime not in the drive", "the runtime in the drive: mono-2.0", "the runtime in the drive: "),
        ("second .NET does not run", "a second .NET program, runs: 1", "a second .NET program, runs: 0"),
        ("runtime put in twice", "took 3 seconds; the launcher said: ",
         "took 3 seconds; the launcher said: open-app: setting up .NET in your .exe drive (once, a few seconds);"),
        ("no sound card", "sound cards in the kernel: 1", "sound cards in the kernel: 0"),
        ("no sound devices", "PROBE-SOUND devices=1 open=0 prepare=0 write=0 played=yes asked_ms=8000",
         "PROBE-SOUND devices=0 played=no"),
        ("tone not played", "played=yes asked_ms=8000", "played=no asked_ms=8000"),
        ("no .NET window", "PROBE-WINDOW closed", "PROBE-WINDOW failed"),
        ("window not in the list", "windows: 9 of 10 looks", "windows: 0 of 10 looks"),
        ("window at a later try", "a .NET program with a window, in the desktop's list of windows: 9 of 10 looks: personal-os-probe-window.exe|shown\na .NET program with a window says: PROBE-WINDOW shown at 420,320 size 456x199 on a screen of 1280x800 PROBE-WINDOW closed after_ms=25003\na .NET program with a window, tries: 1; the first try had it in the desktop's list at 9 of 10 looks",
         "try 1, a .NET program with a window, in the desktop's list of windows: 0 of 10 looks: \ntry 1, the desktop's list of windows at that time: foot|front \n"
         "try 1, a .NET program with a window says: PROBE-WINDOW shown at 420,320 size 456x199 on a screen of 1280x800 PROBE-WINDOW closed after_ms=25003\n"
         "a .NET program with a window, in the desktop's list of windows: 10 of 10 looks: personal-os-probe-window.exe|front \n"
         "a .NET program with a window says: PROBE-WINDOW shown at 420,320 size 456x199 on a screen of 1280x800 PROBE-WINDOW closed after_ms=25003\n"
         "a .NET program with a window, tries: 2; the first try had it in the desktop's list at 0 of 10 looks"),
        ("window in no try", "a .NET program with a window, in the desktop's list of windows: 9 of 10 looks: personal-os-probe-window.exe|shown\na .NET program with a window says: PROBE-WINDOW shown at 420,320 size 456x199 on a screen of 1280x800 PROBE-WINDOW closed after_ms=25003\na .NET program with a window, tries: 1; the first try had it in the desktop's list at 9 of 10 looks",
         "a .NET program with a window, in the desktop's list of windows: 0 of 10 looks: \n"
         "a .NET program with a window says: PROBE-WINDOW shown at 420,320 size 456x199 on a screen of 1280x800 PROBE-WINDOW closed after_ms=25003\n"
         "a .NET program with a window, tries: 3; the first try had it in the desktop's list at 0 of 10 looks"),
        ("window of a failed try only", "a .NET program with a window, in the desktop's list of windows: 9 of 10 looks: personal-os-probe-window.exe|shown\na .NET program with a window says: PROBE-WINDOW shown at 420,320 size 456x199 on a screen of 1280x800 PROBE-WINDOW closed after_ms=25003\na .NET program with a window, tries: 1; the first try had it in the desktop's list at 9 of 10 looks",
         "try 1, a .NET program with a window, in the desktop's list of windows: 0 of 10 looks: \n"
         "try 1, a .NET program with a window says: PROBE-WINDOW shown at 420,320 size 456x199 on a screen of 1280x800 PROBE-WINDOW closed after_ms=25003\n"
         "a .NET program with a window, tries: 2; the first try had it in the desktop's list at 0 of 10 looks"),
        ("test program not built", "extras on the disk:",
         "the .NET test program: was not built on the test computer, so this part was not tried\nextras on the disk:"),
        ("Wi-Fi password left", "left behind: 0", "left behind: 1"),
        ("no radios to try", "Wi-Fi after connecting through Settings: wlan0:wifi:connected:Dawn Test",
         "Wi-Fi: the kernel's test driver (mac80211_hwsim) could not be loaded, so this part was not tried"),
        ("the network program does not list",
         "the network program lists: exit status 0;",
         "the network program lists: exit status 3;"),
        ("no cable connection in use",
         "the cable connection in use: Wired connection 1 on enp0s2",
         "the cable connection in use:  on none"),
        ("the address could not be tried",
         "the network now: address 10.0.2.15/24",
         "the address was not tried: no cable connection\nthe network now: address 10.0.2.15/24"),
        ("no line about the network now",
         "the network now:",
         "the network then:"),
        ("setting by hand fails",
         "set by hand: exit status 0;",
         "set by hand: exit status 1;"),
        ("the system keeps another address",
         "set by hand, as the system keeps it: method manual, address '10.0.2.15/24'",
         "set by hand, as the system keeps it: method manual, address '10.0.2.99/24'"),
        ("the system keeps no gateway",
         "gateway '10.0.2.2', dns '10.0.2.3'",
         "gateway '', dns '10.0.2.3'"),
        ("the system keeps no name server",
         "gateway '10.0.2.2', dns '10.0.2.3'",
         "gateway '10.0.2.2', dns ''"),
        ("the system keeps the address by hand as automatic",
         "set by hand, as the system keeps it: method manual",
         "set by hand, as the system keeps it: method auto"),
        ("the computer has another address",
         "set by hand, as the computer has it: address 10.0.2.15/24",
         "set by hand, as the computer has it: address 10.0.2.77/24"),
        ("the computer lost its router",
         "set by hand, as the computer has it: address 10.0.2.15/24, gateway 10.0.2.2",
         "set by hand, as the computer has it: address 10.0.2.15/24, gateway "),
        ("giving back fails",
         "given back to the network: exit status 0;",
         "given back to the network: exit status 1;"),
        ("an address is left after giving back",
         "given back, as the system keeps it: method auto, address ''",
         "given back, as the system keeps it: method auto, address '10.0.2.15/24'"),
        ("a gateway is left after giving back",
         "given back, as the system keeps it: method auto, address '', gateway ''",
         "given back, as the system keeps it: method auto, address '', gateway '10.0.2.2'"),
        ("name servers are left after giving back",
         "given back, as the system keeps it: method auto, address '', gateway '', dns ''",
         "given back, as the system keeps it: method auto, address '', gateway '', dns '10.0.2.3'"),
        ("the address does not come from the network",
         "from the network: yes",
         "from the network: no"),
        ("a gateway outside the network is taken",
         "a gateway outside the network: exit status 2;",
         "a gateway outside the network: exit status 0;"),
        ("a gateway outside the network is refused for another reason",
         "a gateway outside the network: exit status 2;",
         "a gateway outside the network: exit status 3;"),
        ("the refusal said nothing",
         "exit status 2; says: personal-os-network: the gateway 203.0.113.1 is not in the same network as 10.0.2.15 (10.0.2.0/24): the computer could not reach it;",
         "exit status 2; says: ;"),
        ("the refusal changed the connection",
         "; the connection is still: method auto",
         "; the connection is still: method manual"),
        ("IPv6 does not go off",
         "IPv6 off, saved only: exit status 0; as the system keeps it: disabled",
         "IPv6 off, saved only: exit status 0; as the system keeps it: auto"),
        ("IPv6 off fails",
         "IPv6 off, saved only: exit status 0;",
         "IPv6 off, saved only: exit status 1;"),
        ("IPv6 does not come back",
         "IPv6 from the network again, saved only: exit status 0; as the system keeps it: auto",
         "IPv6 from the network again, saved only: exit status 0; as the system keeps it: disabled"),
        ("a new connection is not saved",
         "a new cable connection, saved only: exit status 0;",
         "a new cable connection, saved only: exit status 1;"),
        ("the new connection has another address",
         "address '192.168.50.5/24'",
         "address '192.168.50.9/24'"),
        ("the new connection is no cable connection",
         "type 802-3-ethernet",
         "type 802-11-wireless"),
        ("the new connection has no name server",
         "gateway '192.168.50.1', dns '192.168.50.1'",
         "gateway '192.168.50.1', dns ''"),
        ("the new connection stays",
         "connections with that name left: 0",
         "connections with that name left: 1"),
        ("taking the new connection away fails",
         "taken away again: exit status 0;",
         "taken away again: exit status 1;")):
    assert old in good, old
    print(what + ":", "; ".join(bt.judge_apps(good.replace(old, new), True))[:105])
no_look = "\n".join(l for l in good.splitlines() if not l.startswith(("look ", "after the ", "after going back", "making the look")))
no_clock = "\n".join(l for l in good.splitlines() if not l.startswith(("clock design", "the clock is back", "the toolkit reads")))
print("no clock lines at all:", "; ".join(bt.judge_apps(no_clock, True))[:105])
print("no look lines at all:", "; ".join(bt.judge_apps(no_look, True))[:105])
# telling the screens apart by the words read from them
def words(*texts):
    return [(text, 10 * i, 5, 8 * len(text), 12, (2, "1", "1", str(i // 2))) for i, text in enumerate(texts)]
login = words("Personal", "OS", "tester", "Passfword", "00:34", "", "Restart", "", "Shut", "down")
print("login screen:", bt.login_screen(login), bt.login_screen(words("Personal", "OS")),
      bt.login_screen(words("Lock", "", "Restart", "")), bt.login_screen([]))
print("start-up picture:", bt.is_startup_picture("Personal OS / a)"), bt.is_startup_picture("Personal OS / Personal OS (safe graphics) / Enter: start"),
      bt.is_startup_picture("Personal OS / tester / Password / Restart / Shut down"), bt.is_startup_picture("Debian GNU/Linux"), bt.is_startup_picture(""))
# no way to the 7-Zip site: that part is skipped, the rest still counts
offline = "\n".join(line for line in good.splitlines() if not line.startswith(("7-Zip", "Start menu", "the Start menu", "shortcuts that Wine", "the package"))) + "\n7-Zip installer: could not be downloaded, so this part was not tried\n7-Zip package: could not be downloaded, so this part was not tried"
print("offline:", bt.judge_apps(offline, True))
print("unfinished:", bt.judge_apps(good, False))
print("nothing:", len(bt.judge_apps("", False)))
EOF
)
check boot-test-apps-parts "apps, good: []
was on before: PC programs were not off (or not listed) before they were turned on
no settings window: not seen: Settings window open: 1
install failed: not seen: turning PC programs on: exit status 0
not on after: not seen: kinds of apps now: exe|on|light|PC programs (.exe)
no wine: Wine, or its 32-bit side, is not there after turning PC programs on
no 32-bit side: Wine, or its 32-bit side, is not there after turning PC programs on
no drive: the .exe drive could not be set up
64-bit does not run: a 64-bit .exe program did not run
32-bit does not run: a 32-bit .exe program did not run
sandbox leaks: not seen: a .exe program and a private file: could not read it
a program does not get its folder: a PC program in a folder of its own was not given that folder to read, or was given more (a program in a 
a program does not start in its folder: a PC program in a folder of its own was not given that folder to read, or was given more (a program in a 
a program reads the folder above its own: a PC program in a folder of its own was not given that folder to read, or was given more (a program in a 
a program writes next to itself: a PC program in a folder of its own was not given that folder to read, or was given more (a program in a 
no line about a program's folder: a PC program in a folder of its own was not given that folder to read, or was given more (no line)
a program in a main folder does not get its part: a PC program in a main folder was not given its part, or was given another file (a program in a main fold
a program in a main folder reads another file: a PC program in a main folder was not given its part, or was given another file (a program in a main fold
the two switches are missing: the switches for films and music and for office documents are not there, or not off, at first (the two sw
the switch for films is on at first: the switches for films and music and for office documents are not there, or not off, at first (the two sw
an office document opens with nothing: films or office documents that need a switch do not open with the viewer, which knows the switch (files t
a film is not sent to its switch: with the switches off, a film or a letter is not sent to its switch, or a film that the browser can play 
a letter is sent to the switch for films: with the switches off, a film or a letter is not sent to its switch, or a film that the browser can play 
Settings does not open at the switch: Settings did not open at the switch when a film needed it (Settings opened at the switch for that film: 0
the switch for films cannot be turned on: the switch for films and music could not be turned on, or the player is not there afterwards (turning fil
the player is not there after turning on: the switch for films and music could not be turned on, or the player is not there afterwards (turning fil
a film stays away from the player that is on: with films and music on, a film does not go to the player (or a letter no longer goes to its own switch) 
the player does not play: the player does not play a sound file to the end (the player plays a sound file to the end: status 124)
the player stays after turning off with its programs: the switch for films and music could not be turned off with its programs, or a film is not sent to the sw
the switch stays on after turning off: the switch for films and music could not be turned off with its programs, or a film is not sent to the sw
no window: a .exe program with a window (Notepad) did not start
the drive is not marked as set up: the .exe drive was not marked as set up to the end, or the fonts were not put on it (the drive's marks: t
the fonts are not marked as done: the .exe drive was not marked as set up to the end, or the fonts were not put on it (the drive's marks: t
no marks line: the .exe drive was not marked as set up to the end, or the fonts were not put on it (no line)
no fonts were replaced: the fonts that this system does not have were not put on Liberation Sans in the .exe drive (the fonts rep
a drive without marks is not finished: a .exe drive without the marks of a finished set-up was not finished by the launcher (finishing a drive t
finishing leaves no mark of ours: a .exe drive without the marks of a finished set-up was not finished by the launcher (finishing a drive t
the engine's own mark after finishing is only printed: 
finishing is not said in words: a .exe drive without the marks of a finished set-up was not finished by the launcher (finishing a drive t
finishing takes too long: a .exe drive without the marks of a finished set-up was not finished by the launcher (finishing a drive t
no program runs after finishing: a program did not run in the .exe drive after its set-up was finished
the package does not install: an installer package (.msi) was not installed without questions through the launcher (the package install
the package leaves no program: an installer package (.msi) was not installed without questions through the launcher (the package install
the package takes too long: an installer package (.msi) was not installed without questions through the launcher (the package install
no line about the package: an installer package (.msi) was not installed without questions through the launcher (no line; 7-Zip pack
the package is not installed again: an installer package (.msi) was not installed again for taking it away, or the launcher did not know it a
the launcher does not know the package as a package: an installer package (.msi) was not installed again for taking it away, or the launcher did not know it a
no line about installing the package again: an installer package (.msi) was not installed again for taking it away, or the launcher did not know it a
the package is not taken away through the launcher: an installer package (.msi) was not taken away by the launcher by its key in the list (the package taken 
the folder stays after the launcher took the package away: an installer package (.msi) was not taken away by the launcher by its key in the list (the package taken 
the package stays in the list after the launcher took it away: an installer package (.msi) was not taken away by the launcher by its key in the list (the package taken 
taking the package away through the launcher takes too long: an installer package (.msi) was not taken away by the launcher by its key in the list (the package taken 
no line about taking the package away through the launcher: an installer package (.msi) was not taken away by the launcher by its key in the list (no line)
the quick way fails: an installer package (.msi) was not taken away completely the quick way (the package taken away the quick
the quick way leaves the folder: an installer package (.msi) was not taken away completely the quick way (the package taken away the quick
the quick way leaves the package in the list: an installer package (.msi) was not taken away completely the quick way (the package taken away the quick
the quick way leaves the record of the installer: an installer package (.msi) was not taken away completely the quick way (the package taken away the quick
the quick way takes too long: an installer package (.msi) was not taken away completely the quick way (the package taken away the quick
no line about the quick way: an installer package (.msi) was not taken away completely the quick way (no line)
the package is not installed again after the quick way: an installer package (.msi) was not installed again after the quick way took it away (the package install
no line about installing the package once more: an installer package (.msi) was not installed again after the quick way took it away (no line)
the drive is not made new: the .exe drive was not made new when that was asked for (the drive made new: exit status 1 after 63 secon
the old file is still there after the new drive: the .exe drive was not made new when that was asked for (the drive made new: exit status 0 after 63 secon
the new drive is missing: the .exe drive was not made new when that was asked for (the drive made new: exit status 0 after 63 secon
the new drive is not marked: the .exe drive was not made new when that was asked for (the drive made new: exit status 0 after 63 secon
the new drive has no fonts mark: the .exe drive was not made new when that was asked for (the drive made new: exit status 0 after 63 secon
the new drive takes too long: the .exe drive was not made new when that was asked for (the drive made new: exit status 0 after 801 seco
no program runs in the new drive: a program did not run in the .exe drive after it was made new
no line about the new drive: the .exe drive was not made new when that was asked for (no line)
no hook: the system does not hand a started-directly Windows program to open-app (the hook for programs started di
direct start does not run: a Windows program with its execute mark set did not start when it was started directly (no word from open
nothing stays in the background: the test could not leave a program running in the background of the .exe drive (a program left something 
the program that stays is not named: the program that looks into the .exe drive did not name the program that stays (the drive says: busy|)
the drive is not taken: the program that looks into the .exe drive did not name the program that stays (the drive says: free|)
the next program is started next to it, not refused: a program opened while another one stays in the drive was not started next to it (the next program, start
the next program is slow to join: a program opened while another one stays in the drive was not started next to it (the next program, start
the next program is asked about: a program opened while another one stays in the drive was not started next to it (the next program, start
the next program blames the program: a program opened while another one stays in the drive was not started next to it (the next program, start
no line about the next program: a program opened while another one stays in the drive was not started next to it (no line)
the batch file's number is lost: a batch file started next to the program that stays did not run in the same sandbox, or its number was lo
the batch file left no mark: a batch file started next to the program that stays did not run in the same sandbox, or its number was lo
no line about the batch file: a batch file started next to the program that stays did not run in the same sandbox, or its number was lo
one of the two together fails: a program from outside the drive and one of the drive, started together next to the one that stays, were 
the one from outside fails: a program from outside the drive and one of the drive, started together next to the one that stays, were 
the two together refused in words: a program from outside the drive and one of the drive, started together next to the one that stays, were 
no copy of the outside program: the program from outside was not copied into the drive under its own name, or the original was touched (t
the copy has another name: the program from outside was not copied into the drive under its own name, or the original was touched (t
the original is gone: the program from outside was not copied into the drive under its own name, or the original was touched (t
joining stopped the one that stays: the program that stays was stopped, or no longer named, by the programs started next to it (still running
the one that stays is no longer named: the program that stays was stopped, or no longer named, by the programs started next to it (still running
the next program is not refused: a program opened while another one stays in the drive was not refused in words that name it (the next pro
the refusal does not name the program: a program opened while another one stays in the drive was not refused in words that name it (the next pro
the refusal blames the program: a program opened while another one stays in the drive was not refused in words that name it (the next pro
the refusal does not say how to go on: a program opened while another one stays in the drive was not refused in words that name it (the next pro
--replace fails: --replace did not stop the program that stays and open the next one (the same with --replace: exit status
the program stays after --replace: after --replace the program that stays was still running, or the drive still taken (after that: notepad.e
the drive is still taken after --replace: after --replace the program that stays was still running, or the drive still taken (after that: notepad.e
only one of six programs runs: six PC programs that were opened in the same moment were not all started, or one was refused (six program
the others of six are refused: six PC programs that were opened in the same moment were not all started, or one was refused (six program
the others of six are asked about: six PC programs that were opened in the same moment were not all started, or one was refused (six program
six programs are slow to start: six PC programs that were opened in the same moment were not all started, or one was refused (six program
the drive is not taken by six: six PC programs that were opened in the same moment were not all started, or one was refused (six program
no line about six programs: six PC programs that were opened in the same moment were not all started, or one was refused (no line)
the check does not finish: the check of PC programs did not finish, or found something wrong on a system where PC programs work (the
the check finds a problem: the check of PC programs did not finish, or found something wrong on a system where PC programs work (the
the check tries too little: the check of PC programs did not finish, or found something wrong on a system where PC programs work (the
the check does not call it good: the check of PC programs did not finish, or found something wrong on a system where PC programs work (the
the check takes too long: the check of PC programs did not finish, or found something wrong on a system where PC programs work (the
one test program does not run: the check of PC programs did not run one test program and then four together (the check, one program: pro
four test programs do not run together: the check of PC programs did not run one test program and then four together (the check, one program: ok 
no line about the check: the check of PC programs did not finish, or found something wrong on a system where PC programs work (no 
the check leaves files: the check of PC programs left files in the .exe drive, or left a program running (the check left in the d
the check leaves a program: the check of PC programs left files in the .exe drive, or left a program running (the check left in the d
the program of the installer is not listed: a program that was registered the way an installer does it is not in the list of programs that can be uni
the listed program has lost its name: a program that was registered the way an installer does it is not in the list of programs that can be uni
the program's own command did not run: a PC program was not taken away with its own uninstall command (uninstalling it: exit status 0 after 6 se
uninstalling fails: a PC program was not taken away with its own uninstall command (uninstalling it: exit status 5 after 6 se
uninstalling is slow: a PC program was not taken away with its own uninstall command (uninstalling it: exit status 0 after 500 
uninstalling blames the program: a PC program was not taken away with its own uninstall command (uninstalling it: exit status 0 after 6 se
the program is still listed afterwards: the program that was taken away is still in the list of programs that can be uninstalled (the programs th
no line about the list afterwards: the program that was taken away is still in the list of programs that can be uninstalled (no line)
an unknown program is not turned away: a program that is not in the list was not turned away in words (uninstalling it a second time: exit statu
an unknown program is turned away without words: a program that is not in the list was not turned away in words (uninstalling it a second time: exit statu
installer does not open: the 7-Zip installer (a program from outside) did not open
7-Zip does not run: 7-Zip, installed by its own installer, did not run
7-Zip window missing: 7-Zip's window program did not start
no Start menu entry: the Start menu has no entry for 7-Zip, a program that was installed by its own installer (Start menu entr
no Start menu line: the Start menu has no entry for 7-Zip, a program that was installed by its own installer (no line)
the wrong program in the Start menu: the Start menu has no entry for 7-Zip, a program that was installed by its own installer (Start menu entr
uninstall in the Start menu: the Start menu holds entries that are no programs (uninstall, help, notes): Start menu entries: 2; names:
help in the Start menu: the Start menu holds entries that are no programs (uninstall, help, notes): Start menu entries: 2; names:
shortcut of the installer is not read at all: the answer for the shortcut that 7-Zip's installer made is neither a program nor the word nothing (7-Zip 
shortcut of the installer takes the old way: 
no line about the shortcut: the answer for the shortcut that 7-Zip's installer made is neither a program nor the word nothing (no lin
a Wine shortcut with nothing added is not a plain start: a shortcut that Wine wrote was not read right: with nothing added it has to start the program, with words
a Wine shortcut with words added is taken as plain: a shortcut that Wine wrote was not read right: with nothing added it has to start the program, with words
no line about the Wine shortcuts: a shortcut that Wine wrote was not read right: with nothing added it has to start the program, with words
the Windows shortcuts: the test could not make shortcuts with Wine's script host, so how they are read was not tried
Wine's script host could not be used: 
entry does not start 7-Zip: 7-Zip did not start from its entry in the Start menu (7-Zip started from its Start menu entry: running: 0
no entry to start: 7-Zip did not start from its entry in the Start menu (7-Zip started from its Start menu entry: no entry)
off does not stop: switching PC programs off did not stop them from being used
off fails: switching PC programs off did not stop them from being used
on again fails: PC programs could not be switched on again
click did nothing: the switch in Settings, clicked, with its question and the password window, did not turn PC programs on
on before the click: the switch in Settings, clicked, with its question and the password window, did not turn PC programs on
Wi-Fi not connected: connecting to a Wi-Fi network in Settings (name, password) did not work
look has a problem: the look tool found something wrong with the look of a new system: look check: look.conf line 1: bad
look is slow: making the look's files takes too long or did not run: making the look's files again takes (ms): 9000
clock colour not on the rail: a change of the clock's colours did not reach the rail, or something stopped: after the change: waybar 1,
rail stops after the light look: the light look did not reach the running desktop, or something stopped: after the light look: waybar 0, m
look does not go back: the look did not go back to the original: look back to the original: exit status 0; changed settings left
toolkit cannot read the watch: the toolkit cannot read the picture that the program of the watch makes (SVG): the toolkit reads the watc
two rails after a design: the clock did not take the design card, or the rail did not start again as one new rail: clock design car
the rail was not started again: the clock did not take the design line, or the rail did not start again as one new rail: clock design lin
no watch in the rail's list: the clock did not take the design round, or the rail did not start again as one new rail: clock design ro
no picture of the watch: the watch design was chosen, but the picture of the watch was not made: clock design round: exit status 0
the design does not change: the clock did not take the design stacked, or the rail did not start again as one new rail: clock design 
the watch stays after going back: the clock did not go back to the digits: the clock is back to the digits: exit status 0; rails running: 1
extras not there: the .NET runtime was not put on the disk when PC programs were turned on (the layer said: )
.NET does not run: a .NET program did not run in the .exe drive
.NET gives a wrong sum: a .NET program did not run in the .exe drive
launcher did not set up .NET: opening the first .NET program did not put the .NET runtime into the .exe drive (the launcher said: open-
runtime not in the drive: the .NET runtime is not in the .exe drive after the first .NET program
second .NET does not run: a second .NET program did not run at once, or the .NET runtime was put in a second time
runtime put in twice: a second .NET program did not run at once, or the .NET runtime was put in a second time
no sound card: the virtual PC's sound card was not seen by the system
no sound devices: a .exe program could not play a sound
tone not played: a .exe program could not play a sound
no .NET window: a .NET program could not show a window and close it
window not in the list: the window of a .NET program was never in the desktop's list of windows
window at a later try: 
window in no try: the window of a .NET program was never in the desktop's list of windows, in any of the 3 tries
window of a failed try only: a .NET program could not show a window and close it
the Windows extras: the .NET test program was not built on the test computer, so .NET and sound were not tried
test program not built: 
Wi-Fi password left: the Wi-Fi password was left behind in a file
no radios to try: 
the network program does not list: the network program does not list the connections (the network program lists: exit status 3; )
no cable connection in use: the network program finds no cable connection in use (the cable connection in use:  on none)
the address could not be tried: the address of a cable connection could not be tried: there is no cable connection in use, or it has no a
no line about the network now: the address, router and name server of the cable connection are not known (no line)
setting by hand fails: the address could not be set by hand (set by hand: exit status 1; says: Wired connection 1: Saved and in 
the system keeps another address: the system does not keep the address that was set by hand (set by hand, as the system keeps it: method ma
the system keeps no gateway: the system does not keep the address that was set by hand (set by hand, as the system keeps it: method ma
the system keeps no name server: the system does not keep the address that was set by hand (set by hand, as the system keeps it: method ma
the system keeps the address by hand as automatic: the system does not keep the address that was set by hand (set by hand, as the system keeps it: method au
the computer has another address: the computer does not have the address that was set by hand (set by hand, as the computer has it: address
the computer lost its router: the computer does not have the address that was set by hand (set by hand, as the computer has it: address
giving back fails: the connection could not be given back to the network (given back to the network: exit status 1; says: Wi
an address is left after giving back: after it was given back to the network the system still keeps an address, a gateway or name servers (give
a gateway is left after giving back: after it was given back to the network the system still keeps an address, a gateway or name servers (give
name servers are left after giving back: after it was given back to the network the system still keeps an address, a gateway or name servers (give
the address does not come from the network: after it was given back the computer does not get its address from the network (given back, as the comput
a gateway outside the network is taken: a gateway outside the network was not turned away, or the connection was changed by it (a gateway outside
a gateway outside the network is refused for another reason: a gateway outside the network was not turned away, or the connection was changed by it (a gateway outside
the refusal said nothing: a gateway outside the network was not turned away, or the connection was changed by it (a gateway outside
the refusal changed the connection: a gateway outside the network was not turned away, or the connection was changed by it (a gateway outside
IPv6 does not go off: IPv6 could not be switched off (IPv6 off, saved only: exit status 0; as the system keeps it: auto)
IPv6 off fails: IPv6 could not be switched off (IPv6 off, saved only: exit status 1; as the system keeps it: disabled)
IPv6 does not come back: IPv6 could not be given back to the network (IPv6 from the network again, saved only: exit status 0; as t
a new connection is not saved: a new cable connection could not be saved (a new cable connection, saved only: exit status 1; says: Test 
the new connection has another address: the new cable connection is not kept as it was given (the new one, as the system keeps it: type 802-3-eth
the new connection is no cable connection: the new cable connection is not kept as it was given (the new one, as the system keeps it: type 802-11-wi
the new connection has no name server: the new cable connection is not kept as it was given (the new one, as the system keeps it: type 802-3-eth
the new connection stays: the new cable connection was not taken away (taken away again: exit status 0; connections with that name 
taking the new connection away fails: the new cable connection was not taken away (taken away again: exit status 1; connections with that name 
no clock lines at all: the toolkit cannot read the picture that the program of the watch makes (SVG): ; the program that draws t
no look lines at all: the look tool found something wrong with the look of a new system: ; the list of settings is not as expec
login screen: True False False False
start-up picture: True False False False False
offline: []
unfinished: ['the part about the kinds of apps did not finish']
nothing: 82" "$got"

# ---- 19b. the boot test's judge of the settings that stay after a restart -------------------

got=$(python3 - "$REPO/image/boot-test.py" <<'EOF'
import importlib.util, sys
sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("bt", sys.argv[1])
bt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bt)
good = """before the restart, the look: lock after 7 minutes, pointer speed -0.4
before the restart, the brightness (a made-up backlight): set to 35: exit status 0; says: brightness is now 35% (fake_backlight; sysfs); it holds 35; kept in the home folder: 35
before the restart, the cable connection set by hand: exit status 0; as the system keeps it: method manual, address '10.0.2.15/24'
before the restart, the kinds of apps: exe|on|light|PC programs (.exe);apk|off|heavy|Phone apps (.apk);
before the restart, the choices for updates: mode=notify;security=yes;
before the restart, the volume (said, not judged): Volume: 0.37
after the restart: the system has been up for 143 seconds
after the restart, the look: lock after 7 minutes, pointer speed -0.4
after the restart, the brightness (a made-up backlight): the firmware started it at 100; put back: exit status 0; says: brightness put back to 35% (fake_backlight); it holds 35
after the restart, the cable connection as the system keeps it: method manual, address '10.0.2.15/24'; the computer has: 10.0.2.15/24
the cable connection given back to the network: exit status 0; method auto
after the restart, the kinds of apps: exe|on|light|PC programs (.exe);apk|off|heavy|Phone apps (.apk);
after the restart, the choices for updates: mode=notify;security=yes;
after the restart, the volume (said, not judged): Volume: 0.37"""
print("restart, good:", bt.judge_restart(good, True))
for what, old, new in (
        ("not restarted", "has been up for 143 seconds", "has been up for 5200 seconds"),
        ("no uptime line", "after the restart: the system has been up for 143 seconds", "after the restart: uptime unknown"),
        ("look not set", "before the restart, the look: lock after 7 minutes", "before the restart, the look: lock after 5 minutes"),
        ("look lost", "after the restart, the look: lock after 7 minutes, pointer speed -0.4", "after the restart, the look: lock after 5 minutes, pointer speed 0"),
        ("no look line after", "after the restart, the look:", "after the restart, the lookk:"),
        ("brightness not kept", "kept in the home folder: 35", "kept in the home folder: "),
        ("brightness not set", "set to 35: exit status 0;", "set to 35: exit status 1;"),
        ("brightness not put back", "put back: exit status 0; says: brightness put back to 35% (fake_backlight); it holds 35",
         "put back: exit status 0; says: ; it holds 100"),
        ("restore fails", "put back: exit status 0;", "put back: exit status 1;"),
        ("no brightness line after", "the firmware started it at 100", "the firmware started it at 90"),
        ("cable not set by hand", "exit status 0; as the system keeps it: method manual, address '10.0.2.15/24'",
         "exit status 1; as the system keeps it: method auto, address ''"),
        ("cable lost its address", "after the restart, the cable connection as the system keeps it: method manual, address '10.0.2.15/24';",
         "after the restart, the cable connection as the system keeps it: method auto, address '';"),
        ("computer lacks the address", "the computer has: 10.0.2.15/24", "the computer has: "),
        ("not given back", "given back to the network: exit status 0; method auto", "given back to the network: exit status 0; method manual"),
        ("no give back line", "the cable connection given back to the network", "the cable connection kept"),
        ("an app layer was lost", "after the restart, the kinds of apps: exe|on|", "after the restart, the kinds of apps: exe|off|"),
        ("no line about the kinds of apps before", "before the restart, the kinds of apps: exe|on|", "before the restart, the kinds of apps: nothing|on|"),
        ("no line about the kinds of apps after", "after the restart, the kinds of apps:", "after the restart, the apps:"),
        ("the updating mode changed", "after the restart, the choices for updates: mode=notify;", "after the restart, the choices for updates: mode=off;"),
        ("no line about the updating mode", "before the restart, the choices for updates:", "before the restart, the updates:")):
    print("%s:" % what, bt.judge_restart(good.replace(old, new), True))
print("unfinished:", bt.judge_restart(good, False))
print("nothing:", len(bt.judge_restart("", True)))
untried = good.replace("before the restart, the cable connection set by hand: exit status 0; as the system keeps it: method manual, address '10.0.2.15/24'", "before the restart, the cable connection was not tried: there is no cable connection in use, or it has no address, router or name server")
print("cable not tried:", bt.judge_restart(untried, True))
EOF
)
check boot-test-restart-parts "restart, good: []
not restarted: ['the check after the restart ran on a system that had been up for 5200 seconds: it was not restarted']
no uptime line: ['not seen: after the restart: the system has been up for N seconds']
look not set: ['the look settings were not set before the restart (lock.timeout 7, pointer.mouse.speed -0.4): 5, -0.4', 'the look settings did not stay after the restart: 5 minutes and speed -0.4 became 7 minutes and speed -0.4']
look lost: ['the look settings did not stay after the restart: 7 minutes and speed -0.4 became 5 minutes and speed 0']
no look line after: ['not seen: after the restart, the look: lock after N minutes, pointer speed X']
brightness not kept: ['the brightness was not set and kept before the restart (the program said exit status, the backlight held, the home folder kept): 0, 35, ']
brightness not set: ['the brightness was not set and kept before the restart (the program said exit status, the backlight held, the home folder kept): 1, 35, 35']
brightness not put back: ['the brightness that was chosen was not put back after the restart: exit status 0, the backlight holds 100 (35 was chosen)']
restore fails: ['the brightness that was chosen was not put back after the restart: exit status 1, the backlight holds 35 (35 was chosen)']
no brightness line after: ['not seen: after the restart, the brightness (a made-up backlight): the firmware started it at 100; put back: ...']
cable not set by hand: [\"the cable connection was not set by hand before the restart: exit status 1, method auto, address ''\", \"the fixed address of the cable connection did not stay after the restart: before method manual, address ''; after method manual, address '10.0.2.15/24'\"]
cable lost its address: [\"the fixed address of the cable connection did not stay after the restart: before method manual, address '10.0.2.15/24'; after method auto, address ''\"]
computer lacks the address: [\"the computer did not have the fixed address after the restart: it should have 10.0.2.15/24 and has ''\"]
not given back: ['the cable connection could not be given back to the network after the check: 0, manual']
no give back line: ['the cable connection could not be given back to the network after the check: no line about it']
an app layer was lost: ['the kinds of apps that are on or off did not stay as they were over the restart: before exe|on|light|PC programs (.exe);apk|off|heavy|Phone apps (.apk);; after exe|off|light|PC programs (.exe);apk|off|heavy|Phone apps (.apk);']
no line about the kinds of apps before: ['not seen: before the restart, the kinds of apps: exe|...']
no line about the kinds of apps after: ['not seen: after the restart, the kinds of apps: ...']
the updating mode changed: ['the choices for updates did not stay as they were over the restart: before mode=notify;security=yes;; after mode=off;security=yes;']
no line about the updating mode: ['not seen: the choices for updates, before and after the restart']
unfinished: ['the check of the settings after a restart did not finish']
nothing: 8
(the cable connection was not tried before the restart: nothing to judge)
cable not tried: []" "$got"

# ---- 19c. the boot test's look at every picture on the way up ---------------------------------

got=$(python3 - "$REPO/image/boot-test.py" <<'EOF'
import importlib.util, sys
sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("bt", sys.argv[1])
bt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bt)
W, H = 320, 200
navy = bytes([13, 21, 34]) * (W * H)
black = bytes(W * H * 3)

def paint(frame, x0, y0, x1, y1, colour):
    img = bytearray(frame)
    for y in range(y0, y1):
        for x in range(x0, x1):
            img[(y * W + x) * 3:(y * W + x) * 3 + 3] = bytes(colour)
    return bytes(img)

def lines_of_text(frame, rows):
    img = frame
    for y0 in rows:
        for y in range(y0, y0 + 16):
            for x in range(20, 140, 6):
                img = paint(img, x, y, x + 2, y + 1, (200, 200, 200))
    return img

box = paint(navy, 40, 25, 280, 175, (0, 0, 0))                 # a black window in a picture (45% of it)
small = paint(navy, 10, 10, 60, 40, (0, 0, 0))                 # a small black patch (3%)
logo = paint(black, 130, 90, 190, 110, (230, 230, 250))        # a logo on black, as the firmware shows
print("black window:", [bt.black_window(W, H, f) for f in (navy, black, box, small, logo)], bt.black_window(0, 0, b""))
print("black share of the box picture:", round(bt.black_share(W, H, box), 2), "of the navy one:", bt.black_share(W, H, navy))
text = lines_of_text(navy, (40, 70))
more = lines_of_text(text, (100,))
spinner = paint(navy, 150, 150, 170, 154, (100, 180, 255))
print("text bands:", sorted(bt.text_bands(W, H, text)), sorted(bt.text_bands(W, H, more)),
      sorted(bt.text_bands(W, H, navy)), sorted(bt.text_bands(W, H, spinner)), sorted(bt.text_bands(W, H, black)),
      sorted(bt.text_bands(W, H, paint(text, 150, 150, 170, 154, (100, 180, 255)))) == sorted(bt.text_bands(W, H, text)))
for what, text_of_screen in (
        ("the menu", "Personal OS / Personal OS (safe graphics) / Firmware settings / Enter: start e: change how it starts"),
        ("the start-up picture", "Personal OS"),
        ("the login screen", "Personal OS 0.3.9 / tester / Password / Log in / Restart / Shut down"),
        ("a text menu", "GNU GRUB version 2.12 / Personal OS / Use the keys to select which entry is highlighted."),
        ("GRUB's first line", "Welcome to GRUB!"),
        ("GRUB's first block in an old BIOS start", "SeaBIOS (version 1.16.3-debian-1.16.3-2) / iPXE (https://ipxe.org) 00:02.0 CA00 PCI2.10 PnP PMM+7EFCAC00+7EF0AC00 CA00 / Booting from Hard Disk... / GRUB loading."),
        ("GRUB's first block, then a line of the system", "GRUB loading. / Loading initial ramdisk ..."),
        ("the firmware's logo", "TianoCore / Open Platform Firmware Development"),
        ("the firmware's own lines", "BdsDxe: loading Boot0001 UEFI QEMU DVD-ROM QM00001 from PciRoot(0x0)/Pci(0x1F,0x2) / BdsDxe: starting Boot0001 UEFI QEMU DVD-ROM QM00001"),
        ("kernel lines", "Loading Linux 6.12.1-amd64 ... / Loading initial ramdisk ..."),
        ("service lines", "[  OK  ] Started systemd-udevd.service - Rule-based Manager for Device Events"),
        ("a failed service", "[FAILED] Failed to start Network Manager"),
        ("the login prompt", "Debian GNU/Linux 13 tty1 / login:"),
        ("a BIOS and the loader", "SeaBIOS (version 1.16.3) / Booting from DVD/CD... / Loading /live/vmlinuz... ready."),
        ("a BIOS only", "SeaBIOS (version 1.16.3) / iPXE (https://ipxe.org) / Booting from DVD/CD..."),
        ("GRUB's own error", "error: file '/boot/grub/x86_64-efi/normal.mod' not found. / grub rescue>"),
        ("a word that only looks like one", "Linuxy Unloading kernels")):
    print("%s: %s" % (what, bt.leaked_words(text_of_screen)))

# the album: every picture is looked at, a screen with the same text is read once
shown, said = [], {"calls": 0, "text": ""}
bt.print_picture = lambda label, *a, **k: shown.append(label)
bt.shutil.which = lambda name: "/usr/bin/" + name
def fake_read(width, height, pixels, folder=None, scale=2):
    said["calls"] += 1
    return [line for line in said["text"].split(" / ")]
bt.read_screen = fake_read
bt.as_lines = lambda words: words
album = bt.Album("start-uefi")
said["text"] = "Personal OS"
for frame in (black, navy, navy, text, text, text):
    album.check((W, H, frame))
print("a screen with text is read once: %d reading, leaks %s, black windows %d, problems: %s" % (said["calls"], album.leaks, album.windows, "; ".join(album.problems()) or "none"))
said["text"] = "Loading Linux 6.12.1-amd64 ... / Loading initial ramdisk ..."
album.check((W, H, more))
album.check((W, H, more))
print("a new screen with words from the insides: %d readings, leaks %s" % (said["calls"], album.leaks))
print("; ".join(album.problems()))
album.check((W, H, box))
album.check((W, H, box))
album.check((W, H, box))
print("a black window, three times: windows %d, pictures printed %s" % (album.windows, shown))
print("; ".join(album.problems()))
print(album.summary())
clean = bt.Album("installed-start")
said["text"] = "Welcome to GRUB!"
for frame in (black, logo, text, navy):
    clean.check((W, H, frame))
print("clean:", "; ".join(clean.problems()) or "none", "|", clean.summary())
none = bt.Album("start-bios")
none.check((0, 0, b""))
print("no picture:", "; ".join(none.problems()) or "none", len(none.read_bands), none.windows)
# not more than READ_MOST screens are read
many = bt.Album("many")
said["calls"], said["text"] = 0, "Personal OS"
for i in range(20):
    many.check((W, H, lines_of_text(navy, (8 * (i % 9) + 2, 8 * ((i * 3) % 9) + 3, i * 2 + 1))))
print("many screens: read %d of at most %d" % (said["calls"], bt.READ_MOST))
# without tesseract nothing is read, and nothing is claimed
bt.shutil.which = lambda name: None
off = bt.Album("off")
off.check((W, H, text))
print("no tesseract:", off.summary())
EOF
)
check boot-test-silent-start-parts "black window: [False, False, True, False, False] False
black share of the box picture: 0.54 of the navy one: 0.0
text bands: [5, 6, 8, 9, 10] [5, 6, 8, 9, 10, 12, 13, 14] [] [] [] True
the menu: []
the start-up picture: []
the login screen: []
a text menu: ['gnu']
GRUB's first line: []
GRUB's first block in an old BIOS start: []
GRUB's first block, then a line of the system: ['loading', 'ramdisk']
the firmware's logo: []
the firmware's own lines: []
kernel lines: ['linux', 'loading', 'ramdisk']
service lines: ['systemd', '[  ok  ]']
a failed service: ['[failed]']
the login prompt: ['linux', 'debian', 'gnu', 'login:']
a BIOS and the loader: ['loading', 'vmlinuz']
a BIOS only: []
GRUB's own error: ['error:', 'grub rescue>']
a word that only looks like one: []
a screen with text is read once: 1 reading, leaks [], black windows 0, problems: none
words from the system's insides on the way up (start-uefi): linux, loading, ramdisk; the screen said: Loading Linux 6.12.1-amd64 ... / Loading initial ramdisk ...
a new screen with words from the insides: 2 readings, leaks ['linux', 'loading', 'ramdisk']
on the way up (start-uefi) the screen showed words from the system's insides: linux, loading, ramdisk
a black window, three times: windows 3, pictures printed ['start-uefi-black-window-1', 'start-uefi-black-window-2']
on the way up (start-uefi) the screen showed words from the system's insides: linux, loading, ramdisk; on the way up (start-uefi) the screen showed a black window in the picture (3 pictures, up to 54% black)
screens with text read: 2; words from the system's insides: linux, loading, ramdisk; a black window in the picture: 3 pictures (up to 54% black)
clean: none | screens with text read: 1; words from the system's insides: none; a black window in the picture: none
no picture: none 0 0
many screens: read 12 of at most 12
no tesseract: screens with text read: 0; words from the system's insides: none; a black window in the picture: none" "$got"

# ---- 20. the boot test's judge of phone apps -------------------------------------

got=$(python3 - "$REPO/image/boot-test.py" <<'EOF'
import importlib.util, sys
sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("bt", sys.argv[1])
bt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bt)
good = """kinds of apps: exe|on|light|PC programs (.exe);apk|off|heavy|Phone apps (.apk);apple|planned|light|Apple-computer programs (.app);
the switch in Settings started the set-up: 1
turning phone apps on: finished 95 seconds after the click
kinds of apps now: apk|on|heavy|Phone apps (.apk)
its own check: summary: 9 passed, 0 failed, 0 warnings
where apt would take things from: waydroid 1 line(s) from Waydroid's source; lxc: 1:6.0.4-4+b3
an app from outside, F-Droid: 12774751 bytes, sha256 abc, seen as apk
Android's list of apps has it: 1, 52 seconds after the double-click
Android started for the app: 1
audit with phone apps on: summary: 95 passed, 0 failed, 3 warnings, 1 skipped
switched off: exit status 0; apk|off|heavy|Phone apps (.apk); open-app then says: open-app: the phone-app layer is switched off. Turn it on in Settings
after switching off: Android running 0, its service inactive"""
print("android, good:", bt.judge_android(good, True))
for what, old, new in (
        ("was on before", "apk|off|heavy|Phone apps (.apk);apple", "apk|on|heavy|Phone apps (.apk);apple"),
        ("click did nothing", "started the set-up: 1", "started the set-up: 0"),
        ("not on after", "apps now: apk|on|", "apps now: apk|off|"),
        ("own check fails", "9 passed, 0 failed, 0 warnings", "8 passed, 1 failed, 0 warnings"),
        ("not from its source", "waydroid 1 line(s)", "waydroid 0 line(s)"),
        ("app not installed", "apps has it: 1", "apps has it: 0"),
        ("Android not started", "started for the app: 1", "started for the app: 0"),
        ("audit fails", "95 passed, 0 failed, 3 warnings", "94 passed, 1 failed, 3 warnings"),
        ("off fails", "switched off: exit status 0; apk|off|", "switched off: exit status 5; apk|on|"),
        ("off does not stop", "the phone-app layer is switched off", "F-Droid opened"),
        ("still running", "Android running 0", "Android running 1")):
    assert old in good, old
    print(what + ":", "; ".join(bt.judge_android(good.replace(old, new), True)))
# the other project's servers do not answer: said, the rest not tried, and not held against the image
down = good.replace("apps now: apk|on|", "apps now: apk|off|") + "\nswitch says: personal-os-add-phone-apps: the phone system could not be fetched (the whole report is in ...)"
print("servers down:", bt.judge_android(down, True))
no_app = "\n".join(line for line in good.splitlines() if not line.startswith(("Android's list", "Android started", "audit with", "an app from")))
no_app += "\nan app from outside, F-Droid: not tried (phone apps are not on, or the file could not be downloaded)"
print("no app file:", bt.judge_android(no_app, True))
print("unfinished:", bt.judge_android(good, False))
print("nothing:", len(bt.judge_android("", False)))
EOF
)
check boot-test-android-parts "android, good: []
was on before: phone apps were not listed as off before they were turned on
click did nothing: the switch in Settings, clicked, with its warning about memory and the password window, did not start turning phone apps on
not on after: turning phone apps on did not work
own check fails: the Android set-up's own check found something wrong
not from its source: apt does not see Waydroid in its makers' source
app not installed: a phone app file, opened like a double-click, was not installed
Android not started: opening a phone app file did not start Android
audit fails: the audit reports a failure while phone apps are on
off fails: switching phone apps off did not stop them from being used
off does not stop: switching phone apps off did not stop them from being used
still running: Android was still running after its kind of app was switched off
phone apps: a download did not work this time, so the rest of this part was not tried
servers down: []
no app file: []
unfinished: ['the part about phone apps did not finish']
nothing: 4" "$got"

# ---- 21. the boot test's judge of virtual PCs ----------------------------------------

got=$(python3 - "$REPO/image/boot-test.py" <<'EOF'
import importlib.util, sys
sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("bt", sys.argv[1])
bt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bt)
one = """[{n}] making it: exit status 0; made
[{n}] it started: yes, control socket after 3 seconds; it said: starting the virtual PC
[{n}] its compartment: app-personalos-personal_os_sandbox-2345.scope; memory.high (MB) 1824, memory.max (MB) 2262, swap.max (MB) 600
[{n}] its status: {{"return": {{"status": "running", "running": true}}}}
[{n}] its TPM: {{"return": [{{"model": "tpm-crb", "id": "tpm0"}}]}}
[{n}] TPM programs running: 1
[{n}] doors to the network: listening TCP doors 0, UDP sockets 0
[{n}] named in Apps and memory: {n} (virtual PC)|400|0|running;
[{n}] its safety cage: powers 0000000000000000; no-new-privs 1; own namespaces: mnt pid ipc uts user cgroup; shared namespaces: net; files in its home: ./.local/share/personal-os/vm/{n}/OVMF_VARS.fd ./.local/share/personal-os/vm/{n}/disk.qcow2 ; session folder: personal-os-vm pipewire-0 ; virtual PC folders there: {n} ; settings visible: no; tpm folder visible: no; graphics card: no; /dev/kvm in it: no; other programs in it: 3; canaries of the real home it sees: 0; its own font cache there: 8 files
[{n}] its cage's notes, outside: {n}.cage.json {n}.swtpm.pid 
[{n}] stopping it by force: exit status 0; stopped
[{n}] afterwards: QEMU left 0, TPM programs left 0, files in its runtime folder: 0, its notes left: 0, its start program left: 0
[{n}] the list of virtual PCs after that: {n}|stopped|4096|2|12|;"""
good = """this computer: processors with hardware help for virtual PCs: 0; /dev/kvm: stat: cannot statx '/dev/kvm': No such file or directory; this user may use it: no
turned on at 4 GB: exit status 5; it said: personal-os-module: need at least 5.4 GB of memory
QEMU there after that: no
turned on, told that the computer has 8 GB: exit status 0 after 70 seconds
the layer now: vpc|on|heavy|the other system itself, in a virtual PC
QEMU: QEMU emulator version 10.0.13; swtpm: TPM emulator version 0.7.1
firmware files: OVMF_CODE_4M.fd OVMF_CODE_4M.ms.fd OVMF_CODE_4M.secboot.fd OVMF_VARS_4M.fd OVMF_VARS_4M.ms.fd
TPM cards QEMU has: name "tpm-crb" name "tpm-tis"
tools for a test disc: exit status 0
the test disc: exit status 0, 5000000 bytes, the launcher sees it as: disc-image
""" + one.format(n="sectest") + "\n" + one.format(n="plaintest") + """
Settings, page Virtual PCs: window open: 1; the list it shows: plaintest|running|1024|1|1|/tmp/vmpc-test.iso;sectest|stopped|1024|1|1|/tmp/vmpc-test.iso;
a disc image opened like a double-click, on this computer: exit status 5; it said: personal-os-vm: this computer has 3883 MB of memory in all, too little for a virtual PC with 4096 MB (use --ram, or --force).; the virtual PC made by it: none
deleting the first: exit status 0; its folder is gone; its menu entry is gone
files left of them: 0
taking the layer away: exit status 0 after 20 seconds; QEMU there afterwards: no
a virtual PC cannot be made without the layer: exit status 3; the virtual PC layer is not on"""
print("virtual PCs, good:", bt.judge_vmpc(good, True))
for what, old, new in (
        ("refused at 4 GB", "turned on at 4 GB: exit status 5", "turned on at 4 GB: exit status 0"),
        ("QEMU there after the refusal", "QEMU there after that: no", "QEMU there after that: /usr/bin/qemu-system-x86_64"),
        ("not turned on", "8 GB: exit status 0", "8 GB: exit status 100"),
        ("layer not on", "vpc|on|", "vpc|off|"),
        ("no TPM program", "swtpm: TPM emulator version 0.7.1", "swtpm: sh: swtpm: not found"),
        ("no secure boot firmware", "OVMF_CODE_4M.secboot.fd ", ""),
        ("no TPM card", 'name "tpm-crb" ', ""),
        ("no hardware help for the user", "No such file or directory; this user may use it: no", "crw-rw---- root:kvm; this user may use it: no"),
        ("no test disc", "the test disc: exit status 0", "the test disc: exit status 1"),
        ("not made", "[sectest] making it: exit status 0", "[sectest] making it: exit status 5"),
        ("did not start", "[plaintest] it started: yes", "[plaintest] it started: NO"),
        ("not running", '"status": "running"', '"status": "paused"'),
        ("no compartment", "app-personalos-personal_os_sandbox-2345.scope", "user@1000.service"),
        ("too little room", "memory.high (MB) 1824", "memory.high (MB) 900"),
        ("not named", "plaintest (virtual PC)", "qemu-system-x86_64"),
        ("no TPM", '"model": "tpm-crb"', '"model": "none"'),
        ("two TPM programs", "TPM programs running: 1", "TPM programs running: 2"),
        ("a door", "listening TCP doors 0", "listening TCP doors 1"),
        ("cage with powers", "powers 0000000000000000;", "powers 000001ffffffffff;"),
        ("cage shares the processes", "own namespaces: mnt pid ipc", "own namespaces: mnt ipc"),
        ("cage shares the files", "own namespaces: mnt pid", "own namespaces: pid"),
        ("cage without a network", "shared namespaces: net;", "shared namespaces:;"),
        ("settings seen", "settings visible: no;", "settings visible: YES;"),
        ("TPM folder seen", "tpm folder visible: no;", "tpm folder visible: YES;"),
        ("graphics card given", "graphics card: no;", "graphics card: YES;"),
        ("a key in the home folder", "disk.qcow2 ; session folder", "disk.qcow2 ./.ssh/id_ed25519 ; session folder"),
        ("another disk in the home folder", "disk.qcow2 ; session folder", "disk.qcow2 ./.local/share/personal-os/vm/other/disk.qcow2 ; session folder"),
        ("no folder for the sockets", "session folder: personal-os-vm pipewire-0 ;", "session folder: pipewire-0 ;"),
        ("the session bus", "session folder: personal-os-vm pipewire-0 ;", "session folder: bus personal-os-vm pipewire-0 ;"),
        ("the notes in the folder it sees", "virtual PC folders there: sectest ;", "virtual PC folders there: .private sectest ;"),
        ("another virtual PC seen", "virtual PC folders there: sectest ;", "virtual PC folders there: other sectest ;"),
        ("many programs seen", "other programs in it: 3", "other programs in it: 90"),
        ("the real home seen", "canaries of the real home it sees: 0", "canaries of the real home it sees: 2"),
        ("no page of Settings", "Settings, page Virtual PCs: window open: 1;", "Settings, page Virtual PCs: window open: 0;"),
        ("double-click said nothing", "too little for a virtual PC", "is fine"),
        ("double-click made one", "the virtual PC made by it: none", "the virtual PC made by it: YES"),
        ("canary count not given", "; canaries of the real home it sees: 0", ""),
        ("notes not kept apart", "sectest.cage.json sectest.swtpm.pid", "sectest.swtpm.pid"),
        ("not stopped", "stopping it by force: exit status 0", "stopping it by force: exit status 5"),
        ("something left", "QEMU left 0", "QEMU left 1"),
        ("a note left", "its notes left: 0", "its notes left: 1"),
        ("not listed as stopped", "sectest|stopped|", "sectest|running|"),
        ("the cage is the reason", "the test disc: exit status 0,", "[basetest] it started: yes, control socket after 3 seconds; it said: x\nthe test disc: exit status 0,"),
        ("delete left files", "its folder is gone", "its folder is THERE"),
        ("files left", "files left of them: 0", "files left of them: 4"),
        ("layer not taken away", "QEMU there afterwards: no", "QEMU there afterwards: /usr/bin/qemu-system-x86_64"),
        ("made without the layer", "exit status 3; the virtual PC layer is not on", "exit status 0; made")):
    assert old in good, old
    print(what + ":", "; ".join(bt.judge_vmpc(good.replace(old, new, 1), True))[:120])
print("unfinished:", bt.judge_vmpc(good, False))
print("nothing:", len(bt.judge_vmpc("", False)))
EOF
)
check boot-test-vmpc-parts "virtual PCs, good: []
refused at 4 GB: the virtual PC layer was not refused on a computer with 4 GB of memory
QEMU there after the refusal: the virtual PC layer was not refused on a computer with 4 GB of memory
not turned on: the virtual PC layer could not be turned on
layer not on: the virtual PC layer is not on after it was turned on
no TPM program: QEMU or the program for the TPM is missing after the layer was turned on
no secure boot firmware: the firmware file OVMF_CODE_4M.secboot.fd is missing after the layer was turned on
no TPM card: this QEMU has no TPM card of the kind that Windows 11 asks for (tpm-crb)
no hardware help for the user: the person using the desktop may not use /dev/kvm, so a virtual PC would be very slow
no test disc: the test disc could not be made, so the virtual PCs were not tried with one
not made: a virtual PC could not be made (sectest)
did not start: the virtual PC plaintest did not start
not running: the virtual PC sectest was not running
no compartment: the virtual PC sectest did not get an app compartment of its own (named after its cage)
too little room: the compartment of the virtual PC sectest does not have room for its memory and a little more
not named: the virtual PC plaintest is not named in Apps and memory
no TPM: the virtual PC sectest has no TPM
two TPM programs: the virtual PC sectest does not have exactly one TPM program running
a door: the virtual PC sectest listens on a port of this computer
cage with powers: QEMU of the virtual PC sectest has powers of an administrator in its cage
cage shares the processes: QEMU of the virtual PC sectest shares the pid namespace of this computer, so its cage is not shut
cage shares the files: QEMU of the virtual PC sectest shares the mnt namespace of this computer, so its cage is not shut
cage without a network: QEMU of the virtual PC sectest has a network of its own, so its network card leads nowhere
settings seen: QEMU of the virtual PC sectest can see its settings from inside the cage
TPM folder seen: QEMU of the virtual PC sectest can see its TPM folder from inside the cage
graphics card given: QEMU of the virtual PC sectest can see its graphics card from inside the cage
a key in the home folder: QEMU of the virtual PC sectest sees ./.ssh/id_ed25519 in its home folder
another disk in the home folder: QEMU of the virtual PC sectest sees ./.local/share/personal-os/vm/other/disk.qcow2 in its home folder
no folder for the sockets: the cage of the virtual PC sectest does not show the folder of its sockets
the session bus: QEMU of the virtual PC sectest sees bus of the desktop session
the notes in the folder it sees: QEMU of the virtual PC sectest sees .private of the desktop session; QEMU of the virtual PC sectest sees more of the fol
another virtual PC seen: QEMU of the virtual PC sectest sees more of the folder of the virtual PCs than its own
many programs seen: QEMU of the virtual PC sectest sees many programs of this computer from its cage
the real home seen: QEMU of the virtual PC sectest sees files of the real home folder from its cage
no page of Settings: the Settings page for virtual PCs did not open while a virtual PC ran
double-click said nothing: a disc image opened like a double-click on a computer with 4 GB did not say that the virtual PC is too big for it (a dis
double-click made one: a disc image opened like a double-click on a computer with 4 GB made a virtual PC that does not fit
canary count not given: QEMU of the virtual PC sectest sees files of the real home folder from its cage
notes not kept apart: the notes of the virtual PC sectest about its cage and its TPM were not kept outside the folder the cage shows
not stopped: the virtual PC sectest could not be stopped by force
something left: something of the virtual PC sectest was left after it was stopped
a note left: something of the virtual PC sectest was left after it was stopped
not listed as stopped: the virtual PC sectest was not listed as stopped after it was stopped
the cage is the reason: a virtual PC started without the safety cage but not in it, so the cage is the reason (see what the start said)
delete left files: deleting a virtual PC left something of it
files left: files of the virtual PCs were left after they were deleted
layer not taken away: the virtual PC layer could not be taken away
made without the layer: a virtual PC could be made, or failed in another way, without the layer
unfinished: ['the part about the virtual PC did not finish']
nothing: 18" "$got"

# ---- 21b. the boot test's judge of greedy apps, sleeping apps and the memory in parts ---------------------------
# (the lines are those that a real run printed in the cloud, run 49026918985; the memory lines are in this report and
# not in the one of the live session: the first version of the check looked in the wrong one and failed a good image)

got=$(python3 - "$REPO/image/boot-test.py" <<'EOF'
import importlib.util, sys
sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("bt", sys.argv[1])
bt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bt)
good = """memory: Mem: 3883 577 2213 8 1363 3306; compressed store: /dev/zram0 1.9G 32.2M;
the terminal this runs in (opened with the desktop's shortcut) is an app of its own: app-personalos-foot-1014.scope
the desktop's library for slow programs: in the desktop program 5 times, in the rail 0, in this terminal 0
afterwards: its process is there: 1, its window is there: 1, connections the desktop ended: 0
all of the memory, in parts:
  apps|Apps|476|12
  free|Free|1666|41
  total|All of the memory|4096|100
all of the memory in parts: exit status 0; 9 parts, 100 percent, 4096 MB; whole: 4096 100
this computer counts 3883 MB for programs; the parts say the whole is 4096 MB
the browser asleep: 20 MB in memory, 331 MB in the compressed store; stopped: 1; free memory went from 2899 to 3149 MB
after its window was called back: stopped: 0, about 79 ms after the call
the browser awake again: 80 MB in memory, 14 processes, still there: 13; its window: chromium|front
a click on the dial at the left of a window's title opened Apps and memory: 1 window
greedy for memory, as an app: desktop still the same: yes
greedy for memory, limits taken away: desktop still the same: yes"""
print("smooth, good:", bt.judge_smooth(good, True))
for what, old, new in (
        ("memory lines missing", "all of the memory in parts: exit status 0; 9 parts, 100 percent, 4096 MB; whole: 4096 100\n", ""),
        ("computer's count missing", "this computer counts 3883 MB for programs; the parts say the whole is 4096 MB", ""),
        ("the program failed", "parts: exit status 0;", "parts: exit status 3;"),
        ("too few parts", "9 parts, 100 percent", "5 parts, 100 percent"),
        ("parts not 100 percent", "9 parts, 100 percent", "9 parts, 99 percent"),
        ("parts not the whole", "100 percent, 4096 MB;", "100 percent, 4090 MB;"),
        ("whole not 100", "whole: 4096 100", "whole: 4096 99"),
        ("whole too big", "the whole is 4096 MB", "the whole is 9000 MB"),
        ("whole too small", "the whole is 4096 MB", "the whole is 3000 MB"),
        ("whole differs from the sum", "the whole is 4096 MB", "the whole is 4000 MB")):
    assert old in good, old
    print(what + ":", "; ".join(bt.judge_smooth(good.replace(old, new), True)))
print("unfinished:", bt.judge_smooth(good, False))
EOF
)
check boot-test-smooth-parts "smooth, good: []
memory lines missing: Apps and memory did not tell all of the memory in parts
computer's count missing: Apps and memory did not tell all of the memory in parts
the program failed: the parts of the memory in Apps and memory do not add up: all of the memory in parts: exit status 3; 9 parts, 100 percent, 4096 MB; whole: 4096 100
too few parts: the parts of the memory in Apps and memory do not add up: all of the memory in parts: exit status 0; 5 parts, 100 percent, 4096 MB; whole: 4096 100
parts not 100 percent: the parts of the memory in Apps and memory do not add up: all of the memory in parts: exit status 0; 9 parts, 99 percent, 4096 MB; whole: 4096 100
parts not the whole: the parts of the memory in Apps and memory do not add up: all of the memory in parts: exit status 0; 9 parts, 100 percent, 4090 MB; whole: 4096 100
whole not 100: the parts of the memory in Apps and memory do not add up: all of the memory in parts: exit status 0; 9 parts, 100 percent, 4096 MB; whole: 4096 99
whole too big: the whole of the memory in Apps and memory is not what this computer has: this computer counts 3883 MB for programs; the parts say the whole is 9000 MB
whole too small: the whole of the memory in Apps and memory is not what this computer has: this computer counts 3883 MB for programs; the parts say the whole is 3000 MB
whole differs from the sum: the whole of the memory in Apps and memory is not what this computer has: this computer counts 3883 MB for programs; the parts say the whole is 4000 MB
unfinished: ['the part about greedy apps and sleeping apps did not finish']" "$got"

# ---- 22. the boot test's judge of the desktop: a bar along the bottom, or a strip at the side -----------------
# desktop_is_up looks at a picture of the screen (raw dots, no library) for the round button of the rail with the
# rail's own colour around it. The pictures here are drawn in the test: a wallpaper that is a blue of the mark's kind
# at the bottom left too (as the real one is), and a rail of either shape. Only the bar and the strip are "up".

got=$(python3 - "$REPO/image/boot-test.py" <<'EOF'
import importlib.util, sys
sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("bt", sys.argv[1])
bt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bt)

RAIL = (19, 29, 45)


class Screen:
    def __init__(self, width, height):
        self.w, self.h = width, height
        self.dots = bytearray(width * height * 3)
        for y in range(height):
            for x in range(width):
                # the wallpaper: a deep blue down to two thirds of the screen, then a lighter blue (a blue of the mark's
                # kind, as at the real wallpaper's bottom left), and pale gold at the lower right
                blue = 125 + 20 * y // height + max(0, 60 * (10 * y - 7 * height) // (3 * height))
                self.put(x, y, (25 + 15 * x // width + (190 * x * y // (width * height)), 80 + 30 * y // height, blue))

    def put(self, x, y, colour):
        if 0 <= x < self.w and 0 <= y < self.h:
            i = (y * self.w + x) * 3
            self.dots[i:i + 3] = bytes(colour)

    def box(self, left, top, right, bottom, colour):
        for y in range(top, bottom):
            for x in range(left, right):
                self.put(x, y, colour)

    def button(self, cx, cy, size=30):
        """the round button: sky blue above, light gold below"""
        r = size // 2
        for y in range(cy - r, cy + r):
            for x in range(cx - r, cx + r):
                if (x - cx) ** 2 + (y - cy) ** 2 <= r * r:
                    self.put(x, y, (120, 197, 253) if y < cy + 3 else (240, 205, 120))

    def icons(self, cx, cy, count, gap=38):
        for i in range(count):
            self.box(cx + i * gap - 6, cy - 6, cx + i * gap + 6, cy + 6, (225, 228, 235))

    def strip(self, left=6, top=222):
        self.box(left, top, left + 44, top + 356, RAIL)
        self.button(left + 22, top + 26)
        self.icons(left + 22, top + 66, 1)
        for i in range(1, 8):
            self.box(left + 16, top + 40 + 40 * i, left + 28, top + 52 + 40 * i, (225, 228, 235))

    def bar(self, height=44, button=True, to=None):
        top = self.h - height
        self.box(0, top, self.w if to is None else to, self.h, RAIL)
        self.box(0, top, self.w if to is None else to, top + 1, (44, 59, 85))      # the line along its edge
        if button:
            self.button(25, top + height // 2)
        for i in range(3):
            self.box(60 + 38 * i - 6, top + 16, 60 + 38 * i + 6, top + 28, (225, 228, 235))
        if to is None:
            for i in range(4):                  # at the other end: the network, the sound, the clock
                x = self.w - 170 + 34 * i
                self.box(x - 6, top + 16, x + 6, top + 28, (225, 228, 235))

    def shot(self):
        return (self.w, self.h, bytes(self.dots))


def up(screen):
    return bt.desktop_is_up(*screen.shot())


results = []
for size in ((1280, 800), (1024, 768), (1920, 1080)):
    w, h = size
    name = "%dx%d" % size
    s = Screen(w, h); s.bar()
    results.append("%s bar: %s" % (name, up(s)))
    s = Screen(w, h); s.strip()
    results.append("%s strip: %s" % (name, up(s)))
    s = Screen(w, h)
    results.append("%s nothing but the wallpaper: %s" % (name, up(s)))
    s = Screen(w, h); s.bar(button=False)
    results.append("%s bar without its button: %s" % (name, up(s)))
    s = Screen(w, h); s.bar(to=70)
    results.append("%s the button and a stub of a bar, no bar along the screen: %s" % (name, up(s)))
    s = Screen(w, h); s.box(0, 0, w, h, (0, 0, 0))
    results.append("%s black: %s" % (name, up(s)))
# a window button of the same colours as the mark, next to the round button: the round button is still the first
s = Screen(1280, 800); s.bar(); s.button(190, 778, 26)
results.append("bar with the mark of a window beside the button: %s" % up(s))
# the buttons of seven windows after the buttons of the rail (each one 38 dots wide): the middle of the bar is still bare
s = Screen(1280, 800); s.bar()
for i in range(7):
    s.box(170 + 38 * i, 764, 170 + 38 * i + 36, 794, (60, 80, 110))
results.append("bar with seven window buttons: %s" % up(s))
# a bar and a button, but something that is not the rail's colour touches the button: at its left, at its right, above, below
# (the button of 1280x800 is at columns 10..40, rows 763..793; the judge looks 3 dots beside it, 4 above and below)
for where, spot in (("left of", (6, 774, 10, 782)), ("right of", (41, 774, 46, 782)), ("above", (22, 757, 28, 761)), ("below", (22, 795, 28, 799))):
    s = Screen(1280, 800); s.bar(); s.box(*spot, (225, 228, 235))
    results.append("bar with something else %s the button: %s" % (where, up(s)))
# the button in the middle of a plain wallpaper, as a boot menu might have it
s = Screen(1280, 800); s.button(25, 778)
results.append("the button alone on the wallpaper: %s" % up(s))
# a screen that is too small
results.append("too small: %s" % bt.desktop_is_up(100, 100, bytes(100 * 100 * 3)))
print("\n".join(results))
EOF
)
check boot-test-desktop-judge "1280x800 bar: True
1280x800 strip: True
1280x800 nothing but the wallpaper: False
1280x800 bar without its button: False
1280x800 the button and a stub of a bar, no bar along the screen: False
1280x800 black: False
1024x768 bar: True
1024x768 strip: True
1024x768 nothing but the wallpaper: False
1024x768 bar without its button: False
1024x768 the button and a stub of a bar, no bar along the screen: False
1024x768 black: False
1920x1080 bar: True
1920x1080 strip: True
1920x1080 nothing but the wallpaper: False
1920x1080 bar without its button: False
1920x1080 the button and a stub of a bar, no bar along the screen: False
1920x1080 black: False
bar with the mark of a window beside the button: True
bar with seven window buttons: True
bar with something else left of the button: False
bar with something else right of the button: False
bar with something else above the button: False
bar with something else below the button: False
the button alone on the wallpaper: False
too small: False" "$got"

# ---- 23. the installer's disk step -----------------------------------------------------------------------
# image/tests/disk-step-test.py: the step that sets up the drives, run on a made-up computer (no disk, no root, no
# installer): the layout for newer and older PCs, what it refuses, the data it gives the page, and the file the page
# leaves for it. The number of checks must not shrink without somebody noticing.
out=$(python3 -I "$REPO/image/tests/disk-step-test.py" 2>&1); rc=$?
check installer-disk-step-tests-exit 0 "$rc"
check_has installer-disk-step-tests-summary "$out" '^[0-9]+ checks, 0 failed$'
check_lacks installer-disk-step-tests-no-failure "$out" '^FAIL '
n=$(printf '%s\n' "$out" | sed -n 's/^\([0-9][0-9]*\) checks, .*/\1/p' | tail -n 1)
check installer-disk-step-tests-count "yes" "$([ "${n:-0}" -ge 140 ] && echo yes || echo "only ${n:-0}")"

printf '%s passed, %s failed\n' "$PASS" "$FAIL"
[ "$FAIL" -eq 0 ]
