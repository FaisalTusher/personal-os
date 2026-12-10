#!/bin/sh
# Tests of image/update/publish.sh: the program that signs an update and puts it in
# the release that computers read. The release is a folder (a made-up "gh" writes
# into it, and the "published address" is that folder), the keys are throw-away.
#
#   sh image/update/tests/publish-tests.sh
#
# Needs gpg, dpkg, dpkg-deb, xz and curl. Changes nothing outside a temporary folder.
# shellcheck disable=SC2012,SC2016  # ls lists names made here; the single-quoted words are text, not code
set -u

HERE=$(cd "$(dirname "$0")" && pwd)
UPD=$(cd "$HERE/.." && pwd)
PUBLISH=$UPD/publish.sh
T=$(mktemp -d "${TMPDIR:-/tmp}/personal-os-publish-tests.XXXXXX")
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
  if printf '%s\n' "$2" | grep -Eq -- "$3"; then fail=$((fail + 1)); printf 'FAIL %s\n  did not want a match for: %s\n' "$1" "$3"; else pass=$((pass + 1)); fi
}

for tool in gpg dpkg dpkg-deb xz curl sha256sum; do
  command -v "$tool" >/dev/null 2>&1 || { echo "$tool is needed"; exit 2; }
done

# ---- the world ----------------------------------------------------------------------------------
mkdir -p "$T/bin" "$T/debs" "$T/alt"
sh "$UPD/make-signing-key.sh" "$T/keyA" >/dev/null 2>&1
sh "$UPD/make-signing-key.sh" "$T/keyB" >/dev/null 2>&1
FPR_A=$(gpg --homedir "$T/keyA/home" --list-secret-keys --with-colons 2>/dev/null | awk -F: '$1 == "fpr" { print $10; exit }')
check keys-made yes "$([ -s "$T/keyA/secret-key.asc" ] && [ -s "$T/keyB/secret-key.asc" ] && [ -n "$FPR_A" ] && echo yes || echo no)"

mkpkg() { # VERSION OUTDIR [EXTRA-LINE]
  rm -rf "$T/tree"; mkdir -p "$T/tree/usr/local/bin"
  printf '#!/bin/sh\necho %s %s\n' "$1" "${3:-}" > "$T/tree/usr/local/bin/hello"; chmod 0755 "$T/tree/usr/local/bin/hello"
  printf 'Notes of %s.\n' "$1" > "$T/notes.txt"
  sh "$UPD/build-package.sh" --root "$T/tree" --version "$1" --out "$2" --notes "$T/notes.txt" >/dev/null 2>&1
}
mkpkg 0.2.0 "$T/debs"
mkpkg 0.2.1 "$T/debs"
mkpkg 0.2.1 "$T/alt" "other contents"
mkdir -p "$T/not/DEBIAN"
printf 'Package: something-else\nVersion: 1.0\nArchitecture: all\nMaintainer: x <x@example.invalid>\nDescription: not personal-os\n' > "$T/not/DEBIAN/control"
dpkg-deb --root-owner-group --build "$T/not" "$T/debs/something-else_1.0_all.deb" >/dev/null 2>&1
check packages-made yes "$([ -f "$T/debs/personal-os_0.2.0_all.deb" ] && [ -f "$T/debs/personal-os_0.2.1_all.deb" ] && [ -f "$T/alt/personal-os_0.2.1_all.deb" ] && echo yes || echo no)"

# a made-up gh: the release is a folder
PUB=$T/pub
cat > "$T/bin/gh" <<STANDIN
#!/bin/sh
echo "\$*" >> "$T/gh.log"
case "\$1 \$2" in
  "release view")
    [ -e "$T/release-exists" ] || exit 1
    case "\$*" in *--json*) ls "$PUB" 2>/dev/null ;; esac
    exit 0 ;;
  "release create") : > "$T/release-exists"; mkdir -p "$PUB"; exit 0 ;;
  "release upload")
    name=\$(basename "\$4")
    if [ -e "$T/fail-upload-of" ] && [ "\$name" = "\$(cat "$T/fail-upload-of")" ]; then echo "gh: made-up failure" >&2; exit 1; fi
    cp "\$4" "$PUB/\$name"
    if [ -e "$T/corrupt-upload-of" ] && [ "\$name" = "\$(cat "$T/corrupt-upload-of")" ]; then printf 'x' >> "$PUB/\$name"; fi
    exit 0 ;;
  "release delete-asset") rm -f "$PUB/\$4"; exit 0 ;;
esac
echo "made-up gh: \$*" >&2
exit 1
STANDIN
chmod 0755 "$T/bin/gh"

N=0
publish() { # DEB [more options...]: runs the program with key A; sets OUT and RC
  _deb=$1; shift
  N=$((N + 1))
  W=$T/work$N
  OUT=$(env UPDATE_SIGNING_KEY="$(cat "$T/keyA/secret-key.asc")" GH_TOKEN=made-up PATH="$T/bin:$PATH" \
    sh "$PUBLISH" --repo me/project --deb "$_deb" --public-key "$T/keyA/personal-os-archive.asc" --work "$W" \
    --published-url "file://$PUB/" --readback-tries 2 --readback-wait 0 "$@" 2>&1); RC=$?
}
reset_world() { rm -rf "$PUB" "$T/release-exists" "$T/gh.log" "$T/fail-upload-of" "$T/corrupt-upload-of"; : > "$T/gh.log"; }

# ---- 1. usage -----------------------------------------------------------------------------------------
reset_world
out=$(sh "$PUBLISH" 2>&1); rc=$?
check usage-nothing-exit 2 "$rc"
check_has usage-nothing-says "$out" 'needed'
out=$(sh "$PUBLISH" --help 2>&1); rc=$?
check help-exit 0 "$rc"
check_has help-says "$out" '^Usage: publish.sh --repo OWNER/REPO'
out=$(sh "$PUBLISH" --sideways 2>&1); rc=$?
check usage-unknown-option 2 "$rc"
for bad in 'a/b/c' 'ab' '/x' 'x/' 'a b/c' 'a;b/c' 'a/$(id)'; do
  publish "$T/debs/personal-os_0.2.0_all.deb" --repo "$bad"
  check "bad-repo-[$bad]" 2 "$RC"
done
for bad in '' '-x' 'a b' 'a/b' 'a;b'; do
  publish "$T/debs/personal-os_0.2.0_all.deb" --tag "$bad"
  check "bad-tag-[$bad]" 2 "$RC"
done
for bad in '' 'x' '1x' '-5'; do
  publish "$T/debs/personal-os_0.2.0_all.deb" --valid-days "$bad"
  check "bad-days-[$bad]" 2 "$RC"
done
for bad in '' 'x' '0' '-1'; do
  publish "$T/debs/personal-os_0.2.0_all.deb" --readback-tries "$bad"
  check "bad-readback-tries-[$bad]" 2 "$RC"
done
for bad in '' 'x' '-1'; do
  publish "$T/debs/personal-os_0.2.0_all.deb" --readback-wait "$bad"
  check "bad-readback-wait-[$bad]" 2 "$RC"
done
for bad in 'http://example.com/x/' 'ftp://example.com/' 'file:relative/' 'example.com'; do
  publish "$T/debs/personal-os_0.2.0_all.deb" --published-url "$bad"
  check "bad-url-[$bad]" 2 "$RC"
done
publish "$T/debs/nothing.deb"
check usage-missing-deb 2 "$RC"
N=$((N + 1)); out=$(env UPDATE_SIGNING_KEY="$(cat "$T/keyA/secret-key.asc")" PATH="$T/bin:$PATH" sh "$PUBLISH" --repo me/project \
  --deb "$T/debs/personal-os_0.2.0_all.deb" --public-key "$T/nothing.asc" --work "$T/work$N" 2>&1); rc=$?
check usage-missing-public-key 2 "$rc"
mkdir -p "$T/exists"
publish "$T/debs/personal-os_0.2.0_all.deb" --work "$T/exists"
check usage-work-exists 2 "$RC"
N=$((N + 1)); out=$(env -u UPDATE_SIGNING_KEY PATH="$T/bin:$PATH" sh "$PUBLISH" --repo me/project --deb "$T/debs/personal-os_0.2.0_all.deb" \
  --public-key "$T/keyA/personal-os-archive.asc" --work "$T/work$N" 2>&1); rc=$?
check usage-no-secret-key 2 "$rc"
check_has usage-no-secret-key-says "$out" 'UPDATE_SIGNING_KEY'
check usage-nothing-was-done "" "$(cat "$T/gh.log")"

# ---- 2. keys that must not be used -----------------------------------------------------------------------------
reset_world
N=$((N + 1)); W=$T/work$N
OUT=$(env UPDATE_SIGNING_KEY="$(cat "$T/keyB/secret-key.asc")" GH_TOKEN=x PATH="$T/bin:$PATH" sh "$PUBLISH" --repo me/project \
  --deb "$T/debs/personal-os_0.2.0_all.deb" --public-key "$T/keyA/personal-os-archive.asc" --work "$W" --published-url "file://$PUB/" 2>&1); RC=$?
check wrong-key-exit 1 "$RC"
check_has wrong-key-says "$OUT" 'not the key that the images trust'
check wrong-key-nothing-published "" "$(cat "$T/gh.log")"
check wrong-key-no-secret-left no "$([ -e "$W/gnupg" ] && echo yes || echo no)"
N=$((N + 1)); W=$T/work$N
OUT=$(env UPDATE_SIGNING_KEY="not a key at all" GH_TOKEN=x PATH="$T/bin:$PATH" sh "$PUBLISH" --repo me/project \
  --deb "$T/debs/personal-os_0.2.0_all.deb" --public-key "$T/keyA/personal-os-archive.asc" --work "$W" --published-url "file://$PUB/" 2>&1); RC=$?
check garbage-key-exit 1 "$RC"
check_has garbage-key-says "$OUT" 'secret key could not be read|there is no secret key'
N=$((N + 1)); W=$T/work$N
OUT=$(env UPDATE_SIGNING_KEY="$(cat "$T/keyA/secret-key.asc")" GH_TOKEN=x PATH="$T/bin:$PATH" sh "$PUBLISH" --repo me/project \
  --deb "$T/debs/personal-os_0.2.0_all.deb" --public-key "$T/keyA/secret-key.asc" --work "$W" --published-url "file://$PUB/" 2>&1); RC=$?
check secret-given-as-public-key-exit 1 "$RC"
check_has secret-given-as-public-key-says "$OUT" 'holds a SECRET key'
check secret-given-as-public-key-nothing-published "" "$(cat "$T/gh.log")"
cat "$T/keyA/personal-os-archive.asc" "$T/keyB/personal-os-archive.asc" > "$T/two.asc"
N=$((N + 1)); W=$T/work$N
OUT=$(env UPDATE_SIGNING_KEY="$(cat "$T/keyA/secret-key.asc")" GH_TOKEN=x PATH="$T/bin:$PATH" sh "$PUBLISH" --repo me/project \
  --deb "$T/debs/personal-os_0.2.0_all.deb" --public-key "$T/two.asc" --work "$W" --published-url "file://$PUB/" 2>&1); RC=$?
check two-public-keys-exit 1 "$RC"
check_has two-public-keys-says "$OUT" 'must hold exactly one key'
publish "$T/debs/something-else_1.0_all.deb"
check wrong-package-exit 1 "$RC"
check_has wrong-package-says "$OUT" 'is not the package personal-os'
check wrong-package-nothing-published "" "$(cat "$T/gh.log")"
N=$((N + 1)); printf 'not a package' > "$T/rubbish.deb"; publish "$T/rubbish.deb"
check rubbish-package-exit 1 "$RC"

# ---- 3. the first publication ---------------------------------------------------------------------------------------
reset_world
publish "$T/debs/personal-os_0.2.0_all.deb"
check first-exit 0 "$RC"
check_has first-says-first "$OUT" 'nothing is published yet; this is the first publication'
check_has first-says-published "$OUT" "published: Personal OS 0.2.0, signed with $FPR_A, valid for 365 days"
check first-files "InRelease Packages Packages.xz Release Release.gpg personal-os_0.2.0_all.deb" "$(ls "$PUB" | tr '\n' ' ' | sed 's/ $//')"
check first-release-made-once 1 "$(grep -c '^release create ' "$T/gh.log")"
check_has first-release-is-a-pre-release "$(grep '^release create ' "$T/gh.log")" ' --prerelease '
check_has first-release-name "$(grep '^release create ' "$T/gh.log")" '^release create update-stable --repo me/project '
check first-upload-order "personal-os_0.2.0_all.deb Packages Packages.xz Release Release.gpg InRelease" \
  "$(grep '^release upload ' "$T/gh.log" | awk '{ n = split($4, p, "/"); printf "%s ", p[n] }' | sed 's/ $//')"
check first-upload-clobbers 6 "$(grep '^release upload ' "$T/gh.log" | grep -c ' --clobber$')"
check first-no-secret-left no "$([ -e "$W/gnupg" ] || [ -e "$W/verify" ] && echo yes || echo no)"
check first-secret-never-printed 0 "$(printf '%s\n' "$OUT" | grep -c 'PRIVATE KEY')"
# a computer, given only the public key, trusts what was published
mkdir -p "$T/check-home"; chmod 700 "$T/check-home"
gpg --homedir "$T/check-home" --batch --import "$T/keyA/personal-os-archive.asc" >/dev/null 2>&1
check first-signature-good ok "$(gpg --homedir "$T/check-home" --batch --verify "$PUB/InRelease" >/dev/null 2>&1 && echo ok || echo bad)"
check first-detached-signature-good ok "$(gpg --homedir "$T/check-home" --batch --verify "$PUB/Release.gpg" "$PUB/Release" >/dev/null 2>&1 && echo ok || echo bad)"
check_has first-release-says-valid-until "$(cat "$PUB/Release")" '^Valid-Until: '
check_has first-list-says-version "$(cat "$PUB/Packages")" '^Version: 0\.2\.0$'
check first-package-is-the-one-given yes "$(cmp -s "$PUB/personal-os_0.2.0_all.deb" "$T/debs/personal-os_0.2.0_all.deb" && echo yes || echo no)"
# the days the signature is good for
valid=$(sed -n 's/^Valid-Until: //p' "$PUB/Release"); dated=$(sed -n 's/^Date: //p' "$PUB/Release")
check first-valid-for-a-year 365 "$(( ($(date -u -d "$valid" +%s) - $(date -u -d "$dated" +%s)) / 86400 ))"

# ---- 4. the next ones -----------------------------------------------------------------------------------------------------
publish "$T/debs/personal-os_0.2.1_all.deb"
check newer-exit 0 "$RC"
check_has newer-says "$OUT" 'published now: 0\.2\.0; publishing: 0\.2\.1'
check newer-files "InRelease Packages Packages.xz Release Release.gpg personal-os_0.2.1_all.deb" "$(ls "$PUB" | tr '\n' ' ' | sed 's/ $//')"
check newer-release-not-made-again 1 "$(grep -c '^release create ' "$T/gh.log")"
check_has newer-list-says-version "$(cat "$PUB/Packages")" '^Version: 0\.2\.1$'
check newer-signature-good ok "$(gpg --homedir "$T/check-home" --batch --verify "$PUB/InRelease" >/dev/null 2>&1 && echo ok || echo bad)"
publish "$T/debs/personal-os_0.2.1_all.deb"
check same-again-exit 0 "$RC"
check_has same-again-says "$OUT" 'published now: 0\.2\.1; publishing: 0\.2\.1'
publish "$T/alt/personal-os_0.2.1_all.deb"
check same-version-other-contents-exit 1 "$RC"
check_has same-version-other-contents-says "$OUT" 'is published already, with other contents'
check same-version-other-contents-nothing-changed yes "$(cmp -s "$PUB/personal-os_0.2.1_all.deb" "$T/debs/personal-os_0.2.1_all.deb" && echo yes || echo no)"
publish "$T/debs/personal-os_0.2.0_all.deb"
check older-exit 1 "$RC"
check_has older-says "$OUT" 'version 0\.2\.0 is older than the published 0\.2\.1'
check older-nothing-changed "InRelease Packages Packages.xz Release Release.gpg personal-os_0.2.1_all.deb" "$(ls "$PUB" | tr '\n' ' ' | sed 's/ $//')"
publish "$T/debs/personal-os_0.2.1_all.deb" --valid-days 30
check days-exit 0 "$RC"
valid=$(sed -n 's/^Valid-Until: //p' "$PUB/Release"); dated=$(sed -n 's/^Date: //p' "$PUB/Release")
check days-30 30 "$(( ($(date -u -d "$valid" +%s) - $(date -u -d "$dated" +%s)) / 86400 ))"

# ---- 5. when something goes wrong in the middle ----------------------------------------------------------------------------
reset_world
printf 'InRelease' > "$T/fail-upload-of"
publish "$T/debs/personal-os_0.2.0_all.deb"
check upload-failure-exit 1 "$RC"
check_has upload-failure-says "$OUT" 'InRelease could not be uploaded'
check_lacks upload-failure-no-success-line "$OUT" 'published: Personal OS'
check upload-failure-no-secret-left no "$([ -e "$W/gnupg" ] && echo yes || echo no)"
reset_world
printf 'Packages.xz' > "$T/corrupt-upload-of"
publish "$T/debs/personal-os_0.2.0_all.deb"
check corrupt-upload-exit 1 "$RC"
check_has corrupt-upload-says "$OUT" 'does not match the sum in Release|what is published does not check out|as another file than the one published'
check_lacks corrupt-upload-no-success-line "$OUT" 'published: Personal OS'
# the published source cannot be read: it must not be taken for "nothing is published"
reset_world
N=$((N + 1)); W=$T/work$N
OUT=$(env UPDATE_SIGNING_KEY="$(cat "$T/keyA/secret-key.asc")" GH_TOKEN=x PATH="$T/bin:$PATH" sh "$PUBLISH" --repo me/project \
  --deb "$T/debs/personal-os_0.2.0_all.deb" --public-key "$T/keyA/personal-os-archive.asc" --work "$W" --published-url "https://127.0.0.1:9/nothing/" 2>&1); RC=$?
check unreadable-exit 1 "$RC"
check_has unreadable-says "$OUT" 'the published source could not be read'
check unreadable-nothing-published "" "$(cat "$T/gh.log")"

# ---- 5b. reading back: GitHub may hand out "not found" or an older copy for a while after a file is put in ----------------------------------------
# a made-up cp that, for the read back of one file, gives nothing or an older copy a number of times first
cat > "$T/bin/cp" <<STANDIN
#!/bin/sh
for last; do :; done
if [ -e "$T/cp-file" ] && [ "\$last" = "$T/work\$(cat "$T/cp-work")/readback/\$(cat "$T/cp-file")" ]; then
  n=\$(cat "$T/cp-count" 2>/dev/null || echo 0)
  if [ "\$n" -lt "\$(cat "$T/cp-times")" ]; then
    echo \$((n + 1)) > "$T/cp-count"
    case \$(cat "$T/cp-mode") in
      stale) printf 'an older copy\n' > "\$last"; exit 0 ;;
      *) exit 1 ;;
    esac
  fi
fi
exec /bin/cp "\$@"
STANDIN
chmod 0755 "$T/bin/cp"
late() { # FILE MODE(stale|missing) TIMES -> publishes 0.2.0 with 3 tries; the file reads back wrongly TIMES times first
  reset_world; rm -f "$T/cp-count"
  printf '%s' "$1" > "$T/cp-file"; printf '%s' "$2" > "$T/cp-mode"; printf '%s' "$3" > "$T/cp-times"; printf '%s' "$((N + 1))" > "$T/cp-work"
  publish "$T/debs/personal-os_0.2.0_all.deb" --readback-tries 3
}
late Packages stale 1
check readback-stale-once-exit 0 "$RC"
check_has readback-stale-once-waits "$OUT" 'waiting for Packages to read back as published \(try 1 of 3\)'
check_has readback-stale-once-published "$OUT" 'published: Personal OS 0\.2\.0'
check readback-stale-once-the-real-file yes "$(cmp -s "$PUB/Packages" "$W/repo/Packages" && echo yes || echo no)"
late InRelease missing 2
check readback-missing-twice-exit 0 "$RC"
check_has readback-missing-twice-waits "$OUT" 'waiting for InRelease to read back as published \(try 2 of 3\)'
late Packages stale 99
check readback-always-stale-exit 1 "$RC"
check_has readback-always-stale-says "$OUT" 'Packages is read back from .* as another file than the one published'
check_lacks readback-always-stale-no-success-line "$OUT" 'published: Personal OS'
late Release.gpg missing 99
check readback-never-there-exit 1 "$RC"
check_has readback-never-there-says "$OUT" 'Release.gpg could not be read back'
check_lacks readback-never-there-no-success-line "$OUT" 'published: Personal OS'
rm -f "$T/bin/cp" "$T/cp-file"

# a made-up curl and an https address: the look at what is published now uses an address of its own (a cached "not found"
# must not be made at the real one), and the read back uses the real one
cat > "$T/bin/curl" <<STANDIN
#!/bin/sh
# like GitHub: a download that exists is answered with a redirect (302), and 200 only when the redirect is followed (-L)
out=; url=; follow=0
while [ \$# -gt 0 ]; do
  case \$1 in
    -o) out=\$2; shift ;;
    -w|--max-time) shift ;;
    --location|-[A-Za-z]*L*) follow=1 ;;
    -*) ;;
    *) url=\$1 ;;
  esac
  shift
done
echo "\$url" >> "$T/curl.log"
case \$url in
  *Packages\?fresh=*)
    if [ ! -f "$PUB/Packages" ]; then printf '404'
    elif [ "\$follow" = 1 ]; then /bin/cp "$PUB/Packages" "\$out"; printf '200'
    else : > "\$out"; printf '302'; fi
    exit 0 ;;
esac
[ -f "$PUB/\${url##*/}" ] || exit 22
/bin/cp "$PUB/\${url##*/}" "\$out"
STANDIN
chmod 0755 "$T/bin/curl"
reset_world; rm -f "$T/curl.log"
N=$((N + 1)); W=$T/work$N
OUT=$(env UPDATE_SIGNING_KEY="$(cat "$T/keyA/secret-key.asc")" GH_TOKEN=made-up PATH="$T/bin:$PATH" \
  sh "$PUBLISH" --repo me/project --deb "$T/debs/personal-os_0.2.0_all.deb" --public-key "$T/keyA/personal-os-archive.asc" --work "$W" \
  --published-url "https://example.invalid/update-stable/" --readback-tries 2 --readback-wait 0 2>&1); RC=$?
check https-publish-exit 0 "$RC"
check_has https-publish-first-publication "$OUT" 'nothing is published yet'
check https-look-uses-a-fresh-address 'https://example.invalid/update-stable/Packages?fresh=' "$(head -n 1 "$T/curl.log" | sed 's/[0-9]*$//')"
check https-read-back-uses-the-real-address 0 "$(tail -n +2 "$T/curl.log" | grep -c '?')"
check https-read-back-reads-every-file 6 "$(tail -n +2 "$T/curl.log" | wc -l | tr -d ' ')"
rm -f "$T/curl.log"
N=$((N + 1)); W=$T/work$N
OUT=$(env UPDATE_SIGNING_KEY="$(cat "$T/keyA/secret-key.asc")" GH_TOKEN=made-up PATH="$T/bin:$PATH" \
  sh "$PUBLISH" --repo me/project --deb "$T/debs/personal-os_0.2.1_all.deb" --public-key "$T/keyA/personal-os-archive.asc" --work "$W" \
  --published-url "https://example.invalid/update-stable/" --readback-tries 2 --readback-wait 0 2>&1); RC=$?
check https-second-publish-exit 0 "$RC"
check_has https-second-publish-sees-the-first "$OUT" 'published now: 0\.2\.0; publishing: 0\.2\.1'
check_has https-second-publish-list "$(cat "$PUB/Packages")" '^Version: 0\.2\.1$'
rm -f "$T/bin/curl"

# ---- 6. the program itself ------------------------------------------------------------------------------------------------------
check shellcheck-clean "" "$(command -v shellcheck >/dev/null 2>&1 && shellcheck -s sh "$PUBLISH" 2>&1 | head -n 5)"
check no-trace-of-the-key-in-the-code 0 "$(grep -c 'set -x\|echo "\$UPDATE_SIGNING_KEY\|echo \$UPDATE_SIGNING_KEY' "$PUBLISH")"
check the-key-only-goes-to-gpg 1 "$(grep -c 'UPDATE_SIGNING_KEY' "$PUBLISH" | awk '{ print ($1 >= 1 && $1 <= 6) ? 1 : 0 }')"

echo "publish tests: $pass passed, $fail failed"
[ "$fail" -eq 0 ]
