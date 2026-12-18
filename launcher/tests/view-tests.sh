#!/bin/sh
# Tests for personal-os-view (the viewer for pictures, PDF documents, films and music, and the way to the player and
# the office programs), for its menu entry and for the file kinds that are given to it. Needs POSIX sh and python3.
#
# Nothing here starts a browser, a player or an office program: they, the window program and the list of the switches
# of Settings are stand-ins that write down what they were asked. python3 is the real one: it says how the address of
# a file has to be written, and the viewer has to agree.
# shellcheck disable=SC2016  # single-quoted text below is program code on purpose
set -u

HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)
VIEW=$HERE/../bin/personal-os-view
ENTRY=$HERE/../data/personal-os-view.desktop
MIME=$REPO/image/config/includes.chroot/etc/xdg/mimeapps.list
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

# ---- stand-ins ------------------------------------------------------------------------------------------------------
BIN=$T/bin
mkdir -p "$BIN" "$T/home"
# The everyday tools of this computer and nothing else of it: where the computer that runs the tests has a film player
# or an office suite of its own, these tests must not find it (a broken viewer could start it for real).
TOOLS=$T/tools
mkdir -p "$TOOLS"
for tool in sh sed tr awk cut cat head wc grep; do ln -s "$(command -v "$tool")" "$TOOLS/$tool"; done
cat > "$BIN/browser" <<'EOF'
#!/bin/sh
# writes down each word that it was given on a line of its own, and ends as FAKE_BROWSER_EXIT says
for word in "$@"; do printf '%s\n' "$word"; done > "$FAKE_LOG/browser"
printf '%s\n' "${LC_ALL-unset}" > "$FAKE_LOG/browser-lc"
exit "${FAKE_BROWSER_EXIT:-0}"
EOF
cat > "$BIN/settings" <<'EOF'
#!/bin/sh
printf '%s\n' "$*" >> "$FAKE_LOG/windows"
exit 0
EOF
cat > "$BIN/runner" <<'EOF'
#!/bin/sh
# writes down what it was asked to start, and starts it
for word in "$@"; do printf '%s\n' "$word"; done > "$FAKE_LOG/runner"
exec "$@"
EOF
cat > "$BIN/module" <<'EOF'
#!/bin/sh
# the list of the switches of Settings, Apps, as personal-os-module prints it; FAKE_FILMS and FAKE_OFFICE say on or off
[ "${1-}" = list ] || exit 2
[ "${FAKE_MODULE_BROKEN:-0}" = 1 ] && exit 1
printf 'exe|on|light|PC programs (.exe)\n'
[ "${FAKE_FILMS:-off}" = none ] || printf 'films|%s|light|Films and music (VLC)\n' "${FAKE_FILMS:-off}"
printf 'office|%s|light|Office documents (LibreOffice)\n' "${FAKE_OFFICE:-off}"
EOF
# the player and the office program, in a folder that is on the path only where a test says so
PROGRAMS=$T/programs
mkdir -p "$PROGRAMS"
for program in vlc libreoffice; do
  cat > "$PROGRAMS/$program" <<'EOF'
#!/bin/sh
for word in "$@"; do printf '%s\n' "$word"; done > "$FAKE_LOG/${0##*/}"
exit "${FAKE_PROGRAM_EXIT:-0}"
EOF
done
chmod +x "$BIN/browser" "$BIN/settings" "$BIN/runner" "$BIN/module" "$PROGRAMS/vlc" "$PROGRAMS/libreoffice"
FAKE_LOG=$T/log
mkdir -p "$FAKE_LOG"
export FAKE_LOG

view() { # runs the viewer with the stand-ins, with a screen, and without the program that starts apps
  env PERSONAL_OS_ROOT="$T" PERSONAL_OS_BROWSER="$BIN/browser" PERSONAL_OS_SETTINGS="$BIN/settings" PERSONAL_OS_RUNNER="" \
    PERSONAL_OS_MODULE="$BIN/module" WAYLAND_DISPLAY=test-0 HOME="$T/home" PATH="$TOOLS" sh "$VIEW" "$@"
}
with_programs() { # the same, with the player and the office program on the path
  env PERSONAL_OS_ROOT="$T" PERSONAL_OS_BROWSER="$BIN/browser" PERSONAL_OS_SETTINGS="$BIN/settings" PERSONAL_OS_RUNNER="" \
    PERSONAL_OS_MODULE="$BIN/module" WAYLAND_DISPLAY=test-0 HOME="$T/home" PATH="$PROGRAMS:$TOOLS" sh "$VIEW" "$@"
}
quiet() { # the same without a screen
  env -u WAYLAND_DISPLAY -u DISPLAY PERSONAL_OS_ROOT="$T" PERSONAL_OS_BROWSER="$BIN/browser" PERSONAL_OS_RUNNER="" \
    PERSONAL_OS_MODULE="$BIN/module" PERSONAL_OS_SETTINGS="$BIN/settings" HOME="$T/home" PATH="$TOOLS" sh "$VIEW" "$@"
}
through() { # with a stand-in for the program that starts apps
  env PERSONAL_OS_ROOT="$T" PERSONAL_OS_BROWSER="$BIN/browser" PERSONAL_OS_SETTINGS="$BIN/settings" \
    PERSONAL_OS_MODULE="$BIN/module" PERSONAL_OS_RUNNER="$BIN/runner" WAYLAND_DISPLAY=test-0 HOME="$T/home" PATH="$PROGRAMS:$TOOLS" sh "$VIEW" "$@"
}
reset_log() { rm -f "$FAKE_LOG"/*; }
address() { # what python says the address of a file is
  python3 -I -c 'import pathlib, sys; print(pathlib.PurePosixPath(sys.argv[1]).as_uri())' "$1"
}

F=$T/files
mkdir -p "$F"
REAL=$(cd "$F" && pwd -P)

# ---- usage ----------------------------------------------------------------------------------------------------------
check_has help-says-what-it-is "$(view --help 2>&1)" 'personal-os-view - open an everyday file'
check help-ends-well 0 "$(view -h >/dev/null 2>&1; echo $?)"
check nothing-given 2 "$(view >/dev/null 2>&1; echo $?)"
check an-empty-name 2 "$(view '' >/dev/null 2>&1; echo $?)"
check two-files 2 "$(: > "$F/a.png"; : > "$F/b.png"; view "$F/a.png" "$F/b.png" >/dev/null 2>&1; echo $?)"
check unknown-option 2 "$(view --loud "$F/a.png" >/dev/null 2>&1; echo $?)"
check_has unknown-option-says-so "$(view --loud "$F/a.png" 2>&1)" 'unknown option: --loud'
check kinds-with-more 2 "$(view --kinds more >/dev/null 2>&1; echo $?)"
check kinds-lines "pictures|documents|films|music|more films|more music|office" "$(view --kinds | sed 's/:.*//' | tr '\n' '|' | sed 's/|$//')"
check_has kinds-has-pdf "$(view --kinds)" '^documents: pdf$'
check usage-starts-no-browser no "$([ -e "$FAKE_LOG/browser" ] && echo yes || echo no)"

# ---- every ending that the header promises is shown, as the right kind ----------------------------------------------
for pair in picture:jpg picture:jpeg picture:jpe picture:jfif picture:png picture:apng picture:gif picture:webp \
            picture:bmp picture:ico picture:svg picture:avif document:pdf film:mp4 film:m4v film:webm film:ogv film:mkv \
            music:mp3 music:m4a music:aac music:ogg music:oga music:opus music:flac music:wav music:weba; do
  kind=${pair%%:*}
  end=${pair#*:}
  : > "$F/sample.$end"
  check "plan-$end-kind" "$kind" "$(view --plan "$F/sample.$end" 2>&1 | sed -n 1p)"
  check "plan-$end-address" "--app=file://$REAL/sample.$end" "$(view --plan "$F/sample.$end" 2>&1 | sed -n 3p)"
  check_has "header-names-$end" "$(sed -n '2,/^$/p' "$VIEW")" "^#   [a-z]+ .*\\b$end\\b"
done
check kinds-count 75 "$(view --kinds | sed 's/^[a-z ]*: //' | wc -w | tr -d ' ')"
check no-ending-twice "" "$(view --kinds | sed 's/^[a-z ]*: //' | tr ' ' '\n' | sort | uniq -d | tr '\n' ' ')"
check plan-names-the-browser "$BIN/browser" "$(view --plan "$F/sample.png" | sed -n 2p)"
check plan-three-lines 3 "$(view --plan "$F/sample.png" | wc -l | tr -d ' ')"
check plan-starts-nothing no "$([ -e "$FAKE_LOG/browser" ] && echo yes || echo no)"
# big letters, and a name with more than one dot
: > "$F/HOLIDAY.JPG"; : > "$F/Report.Final.PDF"; : > "$F/song.Mp3"
check big-letters-picture picture "$(view --plan "$F/HOLIDAY.JPG" | sed -n 1p)"
check big-letters-document document "$(view --plan "$F/Report.Final.PDF" | sed -n 1p)"
check mixed-letters-music music "$(view --plan "$F/song.Mp3" | sed -n 1p)"

# ---- showing a file -------------------------------------------------------------------------------------------------
reset_log
check show-ends-as-the-browser 0 "$(view "$F/sample.png" >/dev/null 2>&1; echo $?)"
check show-one-word 1 "$(wc -l < "$FAKE_LOG/browser" | tr -d ' ')"
check show-the-word "--app=file://$REAL/sample.png" "$(cat "$FAKE_LOG/browser")"
check show-no-window no "$([ -e "$FAKE_LOG/windows" ] && echo yes || echo no)"
reset_log
check the-browser-keeps-its-language unset "$( (unset LC_ALL; view "$F/sample.png" >/dev/null 2>&1); cat "$FAKE_LOG/browser-lc")"
reset_log
check the-language-that-was-set-is-kept "bn_BD.UTF-8" "$(LC_ALL=bn_BD.UTF-8 view "$F/sample.png" >/dev/null 2>&1; cat "$FAKE_LOG/browser-lc")"
check show-passes-the-exit-code-on 7 "$(FAKE_BROWSER_EXIT=7 view "$F/sample.pdf" >/dev/null 2>&1; echo $?)"
reset_log
check after-two-dashes 0 "$(view -- "$F/sample.gif" >/dev/null 2>&1; echo $?)"
check after-two-dashes-shown "--app=file://$REAL/sample.gif" "$(cat "$FAKE_LOG/browser")"
# through the program that starts apps, when it is here: it gets the browser and the one word, and its exit code comes back
reset_log
check through-the-runner 0 "$(through "$F/sample.png" >/dev/null 2>&1; echo $?)"
check through-the-runner-words "$BIN/browser --app=file://$REAL/sample.png" "$(tr '\n' ' ' < "$FAKE_LOG/runner" | sed 's/ $//')"
check through-the-runner-the-browser-got "--app=file://$REAL/sample.png" "$(cat "$FAKE_LOG/browser")"
check through-the-runner-exit-code 7 "$(FAKE_BROWSER_EXIT=7 through "$F/sample.png" >/dev/null 2>&1; echo $?)"
check through-the-runner-plan "picture $BIN/runner $BIN/browser --app=file://$REAL/sample.png" "$(through --plan "$F/sample.png" | tr '\n' ' ' | sed 's/ $//')"
reset_log
check a-runner-that-is-not-there 0 "$(env PERSONAL_OS_ROOT="$T" PERSONAL_OS_BROWSER="$BIN/browser" PERSONAL_OS_RUNNER="$BIN/no-such-runner" HOME="$T/home" PATH="$TOOLS" sh "$VIEW" "$F/sample.png" >/dev/null 2>&1; echo $?)"
check a-runner-that-is-not-there-goes-straight "--app=file://$REAL/sample.png" "$(cat "$FAKE_LOG/browser")"
reset_log
: > "$F/pack-for-the-runner.zip"
check another-kind-with-the-runner 4 "$(through "$F/pack-for-the-runner.zip" >/dev/null 2>&1; echo $?)"
check another-kind-never-reaches-the-runner no "$([ -e "$FAKE_LOG/runner" ] && echo yes || echo no)"
# a name given from its own folder, and through a link to the folder: the real place is handed over
reset_log
(cd "$F" && view sample.webp >/dev/null 2>&1)
check bare-name "--app=file://$REAL/sample.webp" "$(cat "$FAKE_LOG/browser")"
ln -s "$F" "$T/link-to-files"
reset_log
view "$T/link-to-files/sample.bmp" >/dev/null 2>&1
check through-a-link-to-the-folder "--app=file://$REAL/sample.bmp" "$(cat "$FAKE_LOG/browser")"
reset_log
(cd "$T" && view ./files/../files/sample.ico >/dev/null 2>&1)
check dots-in-the-path "--app=file://$REAL/sample.ico" "$(cat "$FAKE_LOG/browser")"

# ---- names that an address would read as something else -------------------------------------------------------------
n=0
for name in 'two words.png' 'a#b.png' 'what?.png' '100%.png' '50%41.png' 'a&b=c.png' "it's.png" 'say "hi".png' \
            'semi;colon.png' 'plus+plus.png' 'star*.png' '[1].png' 'back\slash.png' 'dollar$HOME.png' \
            'tick`id`.png' 'ছবি.png' 'café.png' '日本.png' '-dash.png' 'tab	in.png' 'a:b.png' 'at@home.png' \
            '~wave.png' 'under_score-1.2.png' '{curly}.png' 'pipe|.png' 'less<more>.png' 'caret^.png' 'bang!.png'; do
  n=$((n + 1))
  : > "$F/$name"
  reset_log
  view "$F/$name" >/dev/null 2>&1
  check "odd-name-$n" "--app=$(address "$REAL/$name")" "$(cat "$FAKE_LOG/browser" 2>/dev/null)"
  check "odd-name-$n-one-word" 1 "$(cat "$FAKE_LOG/browser" 2>/dev/null | wc -l | tr -d ' ')"
done
check_has odd-names-space "$(view --plan "$F/two words.png" | sed -n 3p)" 'two%20words\.png$'
check_has odd-names-hash "$(view --plan "$F/a#b.png" | sed -n 3p)" 'a%23b\.png$'
check_has odd-names-question "$(view --plan "$F/what?.png" | sed -n 3p)" 'what%3F\.png$'
check_has odd-names-percent "$(view --plan "$F/50%41.png" | sed -n 3p)" '50%2541\.png$'
check_has odd-names-letters-of-another-script "$(view --plan "$F/ছবি.png" | sed -n 3p)" '/%E0%A6%9B%E0%A6%AC%E0%A6%BF\.png$'
# a folder with such a name
mkdir -p "$F/My Photos #1"
: > "$F/My Photos #1/x y.jpg"
reset_log
view "$F/My Photos #1/x y.jpg" >/dev/null 2>&1
check odd-folder "--app=$(address "$REAL/My Photos #1/x y.jpg")" "$(cat "$FAKE_LOG/browser")"
# a line break in a name stays in the one word
BREAK="$F/two
lines.png"
: > "$BREAK"
check_has line-break-in-a-name "$(view --plan "$BREAK" | sed -n 3p)" 'two%0Alines\.png$'
check line-break-plan-is-three-lines 3 "$(view --plan "$BREAK" | wc -l | tr -d ' ')"

# ---- what it does not show ------------------------------------------------------------------------------------------
for name in pack.zip pack.7z pack.rar disc.iso book.epub tool.exe notes.txt page.html script.sh sheet.csv \
            noending .hidden .png 'odd.p n g' picture.png.bak trailing. archive.tar.gz film.m2v letter.dot words.pot; do
  : > "$F/$name"
  reset_log
  check "other-$name-exit" 4 "$(view "$F/$name" >/dev/null 2>&1; echo $?)"
  check "other-$name-no-browser" no "$([ -e "$FAKE_LOG/browser" ] && echo yes || echo no)"
  check "other-$name-plan-exit" 4 "$(view --plan "$F/$name" >/dev/null 2>&1; echo $?)"
done
# a line break after the ending is not that ending
TRAIL="$F/trail.png
"
: > "$TRAIL"
check other-line-break-after-the-ending 4 "$(view "$TRAIL" >/dev/null 2>&1; echo $?)"
reset_log
out=$(view "$F/pack.zip" 2>&1)
check_has other-says-the-name "$out" 'pack\.zip cannot be opened: there is no program on this computer yet that opens a \.zip file\.$'
check_has other-window-asked "$(cat "$FAKE_LOG/windows")" '^ask --title No program for this file --text pack\.zip cannot be opened.* --ok OK --cancel $'
check other-one-window 1 "$(wc -l < "$FAKE_LOG/windows" | tr -d ' ')"
check_has other-without-an-ending "$(view "$F/noending" 2>&1)" 'opens a file of this kind\.'
reset_log
check other-no-screen-exit 4 "$(quiet "$F/pack.zip" >/dev/null 2>&1; echo $?)"
check other-no-screen-no-window no "$([ -e "$FAKE_LOG/windows" ] && echo yes || echo no)"
check_has other-no-screen-still-says-it "$(quiet "$F/pack.zip" 2>&1)" 'pack\.zip cannot be opened'
reset_log
check other-window-kept-away 4 "$(PERSONAL_OS_NO_WINDOW=1 view "$F/pack.zip" >/dev/null 2>&1; echo $?)"
check other-window-kept-away-none no "$([ -e "$FAKE_LOG/windows" ] && echo yes || echo no)"

# ---- films, music and office documents: the two switches of Settings, Apps ------------------------------------------
# every ending of the three longer lists is known, as the right kind, and named in the header
for pair in film:avi film:divx film:mov film:qt film:wmv film:asf film:flv film:f4v film:mpg film:mpeg film:mpe film:vob \
            film:ts film:m2ts film:mts film:3gp film:3g2 film:rm film:rmvb music:wma music:amr music:ac3 music:dts \
            music:mka music:aif music:aiff music:ape office:docx office:doc office:docm office:dotx office:odt office:ott \
            office:rtf office:xlsx office:xls office:xlsm office:xltx office:ods office:ots office:pptx office:ppt \
            office:pptm office:ppsx office:pps office:potx office:odp office:otp; do
  kind=${pair%%:*}
  end=${pair#*:}
  : > "$F/more.$end"
  check "more-$end-kind" "$kind" "$(view --plan "$F/more.$end" 2>&1 | sed -n 1p)"
  check_has "header-names-more-$end" "$(sed -n '2,/^$/p' "$VIEW")" "^#   [a-z]+ .*\\b$end\\b"
done
: > "$F/Holiday Film #1.AVI"; : > "$F/clip.mp4"; : > "$F/song.mp3"; : > "$F/song.wma"; : > "$F/Letter to you.DOCX"; : > "$F/sheet.xlsx"
FILM="$REAL/Holiday Film #1.AVI"
LETTER="$REAL/Letter to you.DOCX"
# the switch for films is off, there is a screen: Settings opens at the switch, and says which file needs it
reset_log
check film-off-exit 0 "$(view "$F/Holiday Film #1.AVI" >/dev/null 2>&1; echo $?)"
check film-off-settings "apps --want films --file $FILM" "$(cat "$FAKE_LOG/windows")"
check film-off-no-browser no "$([ -e "$FAKE_LOG/browser" ] && echo yes || echo no)"
check film-off-plan "film|$BIN/settings|apps|--want|films|--file|$FILM" "$(view --plan "$F/Holiday Film #1.AVI" | tr '\n' '|' | sed 's/|$//')"
reset_log
view --plan "$F/Holiday Film #1.AVI" >/dev/null 2>&1
check film-off-plan-starts-nothing no "$([ -e "$FAKE_LOG/windows" ] && echo yes || echo no)"
reset_log
check music-off-settings "apps --want films --file $REAL/song.wma" "$(view "$F/song.wma" >/dev/null 2>&1; cat "$FAKE_LOG/windows")"
# ... and the program is on the disk all the same (switched off, its programs kept): still the switch
reset_log
with_programs "$F/Holiday Film #1.AVI" >/dev/null 2>&1
check film-off-but-on-the-disk "apps --want films --file $FILM" "$(cat "$FAKE_LOG/windows" 2>/dev/null)"
check film-off-but-on-the-disk-not-played no "$([ -e "$FAKE_LOG/vlc" ] && echo yes || echo no)"
# no screen: said on the terminal, with the name of the switch and the command for it
reset_log
check film-off-no-screen-exit 5 "$(quiet "$F/Holiday Film #1.AVI" >/dev/null 2>&1; echo $?)"
check_has film-off-no-screen-says "$(quiet "$F/Holiday Film #1.AVI" 2>&1)" '^personal-os-view: Holiday Film #1\.AVI needs a program that is not on this computer yet\. Turn on "Films and music \(VLC\)" in Settings, under Apps \(or: sudo personal-os-module on films\)\.$'
check film-off-no-screen-no-window no "$([ -e "$FAKE_LOG/windows" ] && echo yes || echo no)"
check film-off-window-kept-away 5 "$(PERSONAL_OS_NO_WINDOW=1 view "$F/Holiday Film #1.AVI" >/dev/null 2>&1; echo $?)"
check_has film-switch-unknown-says-its-name "$(FAKE_FILMS=none quiet "$F/Holiday Film #1.AVI" 2>&1)" 'Turn on "films" in Settings'
check film-list-cannot-be-had 5 "$(FAKE_MODULE_BROKEN=1 quiet "$F/Holiday Film #1.AVI" >/dev/null 2>&1; echo $?)"
# a film that the browser can play, with the switch off: the viewer, as before
reset_log
view "$F/clip.mp4" >/dev/null 2>&1
check film-in-the-browser-when-off "--app=file://$REAL/clip.mp4" "$(cat "$FAKE_LOG/browser")"
reset_log
FAKE_MODULE_BROKEN=1 view "$F/clip.mp4" >/dev/null 2>&1
check film-in-the-browser-when-the-list-cannot-be-had "--app=file://$REAL/clip.mp4" "$(cat "$FAKE_LOG/browser")"
# the switch is on and the player is there: every film and every piece of music goes to the player, as one word
reset_log
check film-on-exit 0 "$(FAKE_FILMS=on with_programs "$F/Holiday Film #1.AVI" >/dev/null 2>&1; echo $?)"
check film-on-player "--started-from-file|$FILM" "$(tr '\n' '|' < "$FAKE_LOG/vlc" | sed 's/|$//')"
check film-on-no-settings no "$([ -e "$FAKE_LOG/windows" ] && echo yes || echo no)"
reset_log
FAKE_FILMS=on with_programs "$F/clip.mp4" >/dev/null 2>&1
check film-on-also-what-the-browser-could-play "--started-from-file|$REAL/clip.mp4" "$(tr '\n' '|' < "$FAKE_LOG/vlc" | sed 's/|$//')"
check film-on-no-browser no "$([ -e "$FAKE_LOG/browser" ] && echo yes || echo no)"
reset_log
FAKE_FILMS=on with_programs "$F/song.mp3" >/dev/null 2>&1
check music-on-player "--started-from-file|$REAL/song.mp3" "$(tr '\n' '|' < "$FAKE_LOG/vlc" | sed 's/|$//')"
check film-on-exit-code-comes-back 9 "$(FAKE_FILMS=on FAKE_PROGRAM_EXIT=9 with_programs "$F/clip.mp4" >/dev/null 2>&1; echo $?)"
check film-on-plan "film|vlc|--started-from-file|$FILM" "$(FAKE_FILMS=on with_programs --plan "$F/Holiday Film #1.AVI" | tr '\n' '|' | sed 's/|$//')"
# pictures and PDF documents stay with the viewer, whatever the switches say
reset_log
FAKE_FILMS=on FAKE_OFFICE=on with_programs "$F/sample.png" >/dev/null 2>&1
check picture-stays-with-the-viewer "--app=file://$REAL/sample.png" "$(cat "$FAKE_LOG/browser")"
reset_log
FAKE_FILMS=on FAKE_OFFICE=on with_programs "$F/sample.pdf" >/dev/null 2>&1
check document-stays-with-the-viewer "--app=file://$REAL/sample.pdf" "$(cat "$FAKE_LOG/browser")"
# the switch says on, but the player is not on the disk: as if it were off
reset_log
FAKE_FILMS=on view "$F/clip.mp4" >/dev/null 2>&1
check film-on-without-the-player-browser "--app=file://$REAL/clip.mp4" "$(cat "$FAKE_LOG/browser")"
reset_log
FAKE_FILMS=on view "$F/Holiday Film #1.AVI" >/dev/null 2>&1
check film-on-without-the-player-switch "apps --want films --file $FILM" "$(cat "$FAKE_LOG/windows")"
# office documents: the same with their switch and their program; the switch for films does not count for them
reset_log
view "$F/Letter to you.DOCX" >/dev/null 2>&1
check office-off-settings "apps --want office --file $LETTER" "$(cat "$FAKE_LOG/windows")"
reset_log
FAKE_FILMS=on with_programs "$F/Letter to you.DOCX" >/dev/null 2>&1
check office-off-although-films-on "apps --want office --file $LETTER" "$(cat "$FAKE_LOG/windows")"
check office-off-no-program no "$([ -e "$FAKE_LOG/libreoffice" ] && echo yes || echo no)"
check office-off-no-screen 5 "$(quiet "$F/sheet.xlsx" >/dev/null 2>&1; echo $?)"
check_has office-off-no-screen-says "$(quiet "$F/sheet.xlsx" 2>&1)" 'sheet\.xlsx needs a program that is not on this computer yet\. Turn on "Office documents \(LibreOffice\)" in Settings, under Apps \(or: sudo personal-os-module on office\)\.$'
reset_log
check office-on-exit 0 "$(FAKE_OFFICE=on with_programs "$F/Letter to you.DOCX" >/dev/null 2>&1; echo $?)"
check office-on-program "$LETTER" "$(cat "$FAKE_LOG/libreoffice")"
check office-on-one-word 1 "$(wc -l < "$FAKE_LOG/libreoffice" | tr -d ' ')"
check office-on-no-browser no "$([ -e "$FAKE_LOG/browser" ] && echo yes || echo no)"
reset_log
FAKE_OFFICE=on with_programs "$F/Holiday Film #1.AVI" >/dev/null 2>&1
check film-off-although-office-on "apps --want films --file $FILM" "$(cat "$FAKE_LOG/windows")"
check office-on-plan "office|libreoffice|$LETTER" "$(FAKE_OFFICE=on with_programs --plan "$F/Letter to you.DOCX" | tr '\n' '|' | sed 's/|$//')"
# through the program that starts apps: the player and the office program too, the way to the switch not
reset_log
FAKE_FILMS=on through "$F/clip.mp4" >/dev/null 2>&1
check player-through-the-runner "vlc|--started-from-file|$REAL/clip.mp4" "$(tr '\n' '|' < "$FAKE_LOG/runner" | sed 's/|$//')"
reset_log
FAKE_OFFICE=on through "$F/sheet.xlsx" >/dev/null 2>&1
check office-through-the-runner "libreoffice|$REAL/sheet.xlsx" "$(tr '\n' '|' < "$FAKE_LOG/runner" | sed 's/|$//')"
reset_log
through "$F/sheet.xlsx" >/dev/null 2>&1
check the-switch-not-through-the-runner no "$([ -e "$FAKE_LOG/runner" ] && echo yes || echo no)"
check the-switch-with-the-runner-here "apps --want office --file $REAL/sheet.xlsx" "$(cat "$FAKE_LOG/windows")"
# a name that starts with a dash is still one word for the program, behind its whole path
: > "$F/-rf.docx"
reset_log
FAKE_OFFICE=on with_programs "$F/-rf.docx" >/dev/null 2>&1
check office-a-name-with-a-dash "$REAL/-rf.docx" "$(cat "$FAKE_LOG/libreoffice")"
# the real computer takes the list of switches from nowhere else either
reset_log
env -u PERSONAL_OS_ROOT PERSONAL_OS_MODULE="$BIN/module" FAKE_FILMS=on PATH="$PROGRAMS:$TOOLS" HOME="$T/home" \
  PERSONAL_OS_NO_WINDOW=1 sh "$VIEW" "$F/Holiday Film #1.AVI" >/dev/null 2>&1
check no-root-the-stand-in-list-is-not-asked no "$([ -e "$FAKE_LOG/vlc" ] && echo yes || echo no)"

# ---- files that are not there ---------------------------------------------------------------------------------------
reset_log
check missing-exit 3 "$(view "$F/gone.png" >/dev/null 2>&1; echo $?)"
check_has missing-says-so "$(view "$F/gone.png" 2>&1)" 'gone\.png is not there, or it cannot be read\.'
check missing-no-browser no "$([ -e "$FAKE_LOG/browser" ] && echo yes || echo no)"
check a-folder-is-not-a-file 3 "$(mkdir -p "$F/folder.png"; view "$F/folder.png" >/dev/null 2>&1; echo $?)"
if [ "$(id -u)" != 0 ]; then
  : > "$F/locked.png"; chmod 000 "$F/locked.png"
  check unreadable-exit 3 "$(view "$F/locked.png" >/dev/null 2>&1; echo $?)"
  chmod 600 "$F/locked.png"
else
  PASS=$((PASS + 1))
fi
# a link to a file is shown under the name of the link (its ending decides), in the real folder of the link
ln -s "$F/sample.png" "$F/shortcut.jpg"
reset_log
view "$F/shortcut.jpg" >/dev/null 2>&1
check a-link-to-a-file "--app=file://$REAL/shortcut.jpg" "$(cat "$FAKE_LOG/browser")"
ln -s "$F/nowhere.png" "$F/broken.png"
check a-broken-link 3 "$(view "$F/broken.png" >/dev/null 2>&1; echo $?)"

# ---- the real computer takes nothing from the environment -----------------------------------------------------------
reset_log
mkdir -p "$T/path"
cat > "$T/path/personal-os-browser" <<'EOF'
#!/bin/sh
printf 'the real one: %s\n' "$*" > "$FAKE_LOG/real"
EOF
chmod +x "$T/path/personal-os-browser"
env -u PERSONAL_OS_ROOT PERSONAL_OS_BROWSER="$BIN/browser" PATH="$T/path:$TOOLS" HOME="$T/home" sh "$VIEW" "$F/sample.png" >/dev/null 2>&1
check no-root-no-stand-in no "$([ -e "$FAKE_LOG/browser" ] && echo yes || echo no)"
check no-root-the-one-of-the-path "the real one: --app=file://$REAL/sample.png" "$(cat "$FAKE_LOG/real" 2>/dev/null)"
# and with the program that starts apps on the path, it goes through that one (PERSONAL_OS_RUNNER is not read either)
cat > "$T/path/personal-os-run" <<'EOF'
#!/bin/sh
printf 'run: %s\n' "$*" > "$FAKE_LOG/real-run"
exec "$@"
EOF
chmod +x "$T/path/personal-os-run"
reset_log
env -u PERSONAL_OS_ROOT PERSONAL_OS_RUNNER="" PATH="$T/path:$TOOLS" HOME="$T/home" sh "$VIEW" "$F/sample.png" >/dev/null 2>&1
check no-root-through-the-runner-of-the-path "run: personal-os-browser --app=file://$REAL/sample.png" "$(cat "$FAKE_LOG/real-run" 2>/dev/null)"
check no-root-and-on-to-the-browser "the real one: --app=file://$REAL/sample.png" "$(cat "$FAKE_LOG/real" 2>/dev/null)"
check no-root-plan "picture personal-os-run personal-os-browser --app=file://$REAL/sample.png" "$(env -u PERSONAL_OS_ROOT PATH="$T/path:$TOOLS" HOME="$T/home" sh "$VIEW" --plan "$F/sample.png" | tr '\n' ' ' | sed 's/ $//')"

# ---- the menu entry and the kinds of file that it gets --------------------------------------------------------------
check entry-starts-the-viewer "Exec=personal-os-view %f" "$(grep '^Exec=' "$ENTRY")"
check entry-not-in-the-menu "NoDisplay=true" "$(grep '^NoDisplay=' "$ENTRY")"
check entry-no-terminal "Terminal=false" "$(grep '^Terminal=' "$ENTRY")"
check entry-name "Name=Viewer" "$(grep '^Name=' "$ENTRY")"
if command -v desktop-file-validate >/dev/null 2>&1; then
  check entry-validates "" "$(desktop-file-validate "$ENTRY" 2>&1 | head -n 3)"
fi
TYPES=$(sed -n 's/^MimeType=//p' "$ENTRY" | tr ';' '\n' | sed '/^$/d' | sort)
check entry-ends-with-a-semicolon yes "$(sed -n 's/^MimeType=//p' "$ENTRY" | grep -q ';$' && echo yes || echo no)"
check entry-no-type-twice "" "$(printf '%s\n' "$TYPES" | uniq -d)"
check_lacks entry-no-web-pages "$TYPES" '^text/|html|^application/xml|x-scheme-handler'
check_lacks entry-no-programs "$TYPES" 'executable|msdownload|x-msi|x-bat|x-sh|package|archive|zip'
check_has entry-only-four-families "$(printf '%s\n' "$TYPES" | sed 's#/.*##' | sort -u | tr '\n' ' ')" '^application audio image video $'
check entry-application-types-are-documents "" "$(printf '%s\n' "$TYPES" | grep '^application/' | grep -v -E '^application/(pdf|rtf|msword|vnd\.ms-asf|vnd\.rn-realmedia|vnd\.(openxmlformats-officedocument|oasis\.opendocument|ms-word|ms-excel|ms-powerpoint)[A-Za-z0-9.-]*)$')"
check entry-count 62 "$(printf '%s\n' "$TYPES" | wc -l | tr -d ' ')"
# every type of the entry is a default in the list of this computer, and the list gives the viewer nothing else
DEFAULTS=$(sed -n 's/=personal-os-view\.desktop$//p' "$MIME" | sort)
check defaults-are-the-types-of-the-entry "$TYPES" "$DEFAULTS"
for type in application/pdf image/jpeg image/png image/gif image/webp image/bmp image/svg+xml video/mp4 video/webm \
            audio/mpeg audio/mp4 audio/flac audio/x-wav audio/x-vorbis+ogg video/vnd.avi video/quicktime video/x-ms-wmv \
            audio/x-ms-wma application/msword application/vnd.ms-excel application/vnd.ms-powerpoint application/rtf \
            application/vnd.openxmlformats-officedocument.wordprocessingml.document \
            application/vnd.openxmlformats-officedocument.spreadsheetml.sheet \
            application/vnd.openxmlformats-officedocument.presentationml.presentation \
            application/vnd.oasis.opendocument.text; do
  check "default-for-$type" "$type=personal-os-view.desktop" "$(grep -F "$type=" "$MIME")"
done
check defaults-all-under-the-one-heading 1 "$(grep -c '^\[' "$MIME")"
check programs-still-go-to-open-app "application/x-msdownload=personal-os-open.desktop" "$(grep -F 'application/x-msdownload=' "$MIME")"
check web-pages-still-go-to-the-browser "text/html=personal-os-browser.desktop" "$(grep -F 'text/html=' "$MIME")"

# ---- the code itself ------------------------------------------------------------------------------------------------
check script-syntax 0 "$(sh -n "$VIEW" >/dev/null 2>&1; echo $?)"
if command -v shellcheck >/dev/null 2>&1; then
  check shellcheck-view "" "$(shellcheck -s sh "$VIEW" 2>&1 | grep -E '\((error|warning)\)' | head -n 5)"
  check shellcheck-tests "" "$(shellcheck -s sh "$0" 2>&1 | grep -E '\((error|warning)\)' | head -n 5)"
fi
NAMES_ROOT=$T/names
mkdir -p "$NAMES_ROOT/usr/local/bin" "$NAMES_ROOT/usr/share/applications" "$NAMES_ROOT/etc/xdg"
cp "$VIEW" "$NAMES_ROOT/usr/local/bin/"
cp "$ENTRY" "$NAMES_ROOT/usr/share/applications/"
cp "$MIME" "$NAMES_ROOT/etc/xdg/"
check names-in-the-new-files "0" "$(sh "$REPO/security/check-names.sh" --root "$NAMES_ROOT" >/dev/null 2>&1; echo $?)"

echo "view tests: $PASS passed, $FAIL failed"
[ "$FAIL" -eq 0 ]
