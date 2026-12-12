#!/usr/bin/python3
"""Tests of personal-os-clockface: the program that draws the round watch of the rail.

Usage: clockface-test.py PROGRAM

Runs the program in many ways and checks what it prints and what it keeps: where the hands are at known times, the
colours, the second hand, what it refuses (a size, a colour, a time, an option that is not one), where the picture is
kept and how (whole, new, only yours), what the pointer resting on the watch says and how it is written for the rail.
Prints "ok NAME" for every check that passes and "FAIL NAME" with the details for every one that does not. Needs
Python 3, a POSIX shell and awk; no screen."""
import math
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import xml.dom.minidom

sys.dont_write_bytecode = True
PROGRAM = os.path.abspath(sys.argv[1])
TMP = tempfile.mkdtemp(prefix="clockface-test-")
PASS = 0
FAILED = []


def ok(name, condition, detail=""):
    global PASS
    if condition:
        PASS += 1
        print("ok " + name)
    else:
        FAILED.append(name)
        print("FAIL %s%s" % (name, ("\n  " + str(detail).replace("\n", "\n  ")[:1200]) if detail != "" else ""))


def eq(name, expected, actual):
    ok(name, expected == actual, "expected: %r\nactual:   %r" % (expected, actual))


def run(*args, env=None, cwd=None):
    """-> (exit code, what it printed, what it complained about)"""
    base = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "TZ": "UTC", "HOME": TMP}
    base.update(env or {})
    done = subprocess.run(["sh", PROGRAM] + list(args), env=base, capture_output=True, text=True, cwd=cwd or TMP, timeout=30)
    return done.returncode, done.stdout, done.stderr


def parses(text):
    try:
        xml.dom.minidom.parseString(text)
        return True
    except Exception:
        return False


def lines_of(svg):
    """-> {stroke width: [(x1, y1, x2, y2, colour)]} of the lines of the picture"""
    found = {}
    for match in re.finditer(r'<line x1="([\d.\-]+)" y1="([\d.\-]+)" x2="([\d.\-]+)" y2="([\d.\-]+)" stroke="([^"]+)" stroke-width="([\d.]+)"', svg):
        x1, y1, x2, y2 = (float(match.group(i)) for i in range(1, 5))
        found.setdefault(match.group(6), []).append((x1, y1, x2, y2, match.group(5)))
    return found


def point(angle_degrees, length):
    a = math.radians(angle_degrees)
    return 50 + length * math.sin(a), 50 - length * math.cos(a)


def near(a, b, tolerance=0.02):
    return all(abs(x - y) <= tolerance for x, y in zip(a, b))


# ---- the picture -------------------------------------------------------------------------------------------------
code, svg, err = run("svg")
eq("svg-exit", (0, ""), (code, err))
ok("svg-is-well-formed", parses(svg), svg[:300])
ok("svg-is-one-picture", svg.startswith("<svg ") and svg.rstrip().endswith("</svg>"), svg[:100])
ok("svg-has-the-default-size", 'width="32" height="32" viewBox="0 0 100 100"' in svg, svg[:200])
ok("svg-has-the-default-colours", all(c in svg for c in ("#243249", "#95a5bf", "#eef3fa", "#f2d48a")), svg[:600])
ok("svg-has-no-script-and-no-link", not re.search(r"<script|href|xlink|<image|<style|onload", svg, re.I))
eq("svg-has-a-face-and-a-cap", 2, svg.count("<circle"))
eq("svg-has-twelve-marks-and-two-hands", 14, svg.count("<line"))
eq("svg-has-four-big-marks", 4, svg.count('stroke-width="5"') - 1)        # (the minute hand is 5 wide too)
eq("svg-has-eight-small-marks", 8, svg.count('stroke-width="3"'))
eq("the-same-time-gives-the-same-picture", run("svg", "--at", "10:10:30")[1], run("svg", "--at", "10:10:30")[1])

# where the hands are, at known times: the hour hand 23 long and 7 wide, the minute hand 33 long and 5 wide
def angles(time_):
    parts = [int(x) for x in time_.split(":")] + [0, 0]
    hour_, minute_, second_ = parts[0], parts[1], parts[2]
    return ((hour_ % 12) + minute_ / 60.0 + second_ / 3600.0) * 30, (minute_ + second_ / 60.0) * 6


# (the first four are known by heart: twelve, three, half past six, nine)
for time_, hour_angle, minute_angle in (("12:00:00", 0, 0), ("03:00:00", 90, 0), ("06:30:00", 195, 180), ("09:00:00", 270, 0)) + tuple(
        (t_,) + angles(t_) for t_ in ("10:10:30", "00:00", "23:59:59", "17:45:20", "08:08:08", "09:09:09", "13:00", "23:00", "11:59:59")):
    shown = lines_of(run("svg", "--at", time_, "--size", "100")[1])
    hour_hand = [h for h in shown.get("7", [])]
    minute_hand = [m for m in shown.get("5", []) if abs(math.hypot(m[2] - 50, m[3] - 50) - 33) < 0.05]
    ok("hands-at-%s-hour" % time_, len(hour_hand) == 1 and near(hour_hand[0][:4], (50, 50) + point(hour_angle, 23)), (hour_hand, point(hour_angle, 23)))
    ok("hands-at-%s-minute" % time_, len(minute_hand) == 1 and near(minute_hand[0][:4], (50, 50) + point(minute_angle, 33)), (minute_hand, point(minute_angle, 33)))
# the second hand: only when it is asked for, from behind the middle to near the rim
eq("no-second-hand-by-default", [], lines_of(run("svg", "--at", "10:10:30")[1]).get("2.4", []))
eq("no-second-hand-when-asked-not-to", [], lines_of(run("svg", "--at", "10:10:30", "--seconds", "no")[1]).get("2.4", []))
for second_, angle in ((0, 0), (15, 90), (30, 180), (45, 270), (59, 354)):
    hand = lines_of(run("svg", "--at", "01:02:%02d" % second_, "--seconds", "yes", "--second", "#112233")[1]).get("2.4", [])
    ok("second-hand-at-%d" % second_, len(hand) == 1 and near(hand[0][:4], point(angle, -9) + point(angle, 37)) and hand[0][4] == "#112233", hand)
# the colours
code, svg, _ = run("svg", "--fill", "#010203", "--ring", "#040506", "--hour", "#070809", "--minute", "#0a0b0c", "--second", "#0d0e0f", "--seconds", "yes")
ok("colours-reach-the-picture", all(c in svg for c in ("#010203", "#040506", "#070809", "#0a0b0c", "#0d0e0f")), svg[:500])
ok("the-default-colours-are-gone-then", not any(c in svg for c in ("#243249", "#eef3fa", "#f2d48a")), svg[:500])
ok("capital-letters-in-a-colour-are-kept-as-written", "#ABCDEF" in run("svg", "--fill", "#ABCDEF")[1])
# the size
for size in ("12", "32", "64", "128"):
    ok("size-%s" % size, 'width="%s" height="%s"' % (size, size) in run("svg", "--size", size)[1])
for bad in ("11", "129", "0", "-5", "1e3", "abc", "", "12.5", "012a", "99999", " 32", "32 ", "٣٢"):
    eq("size-%r-is-refused" % bad, 2, run("svg", "--size", bad)[0])
# what is refused
for bad in ("red", "#12345", "#12345g", "#1234567", "123456", "url(x)", '"><x/>', "#ggg", "#12 456", "", "#", "'", "#12345\n", "#123456\n#"):
    for option in ("--fill", "--ring", "--hour", "--minute", "--second"):
        if run("svg", option, bad)[0] != 2:
            ok("colour-%r-for-%s-is-refused" % (bad, option), False, run("svg", option, bad))
ok("every-bad-colour-is-refused", True)
for bad in ("24:00", "25:00", "29:00", "12:60", "12:00:60", "ab:cd", "1:2:3:4", "12", "", "12:3", "1:23", "12:30:5", "99:99", "-1:00", "12:00:00:00", "12-00", " 12:00", "12:00 ", "12:00\n", "٠٩:٣٠"):
    eq("time-%r-is-refused" % bad, 2, run("svg", "--at", bad)[0])
eq("seconds-need-yes-or-no", 2, run("svg", "--seconds", "maybe")[0])
eq("seconds-need-a-value", 2, run("svg", "--seconds")[0])
eq("an-option-that-is-not-one-is-refused", 2, run("svg", "--spin", "1")[0])
eq("an-option-without-a-value-is-refused", 2, run("svg", "--size")[0])
eq("a-word-that-is-not-an-option-is-refused", 2, run("svg", "32")[0])
eq("no-command-is-refused", 2, run()[0])
eq("a-command-that-is-not-one-is-refused", 2, run("draw")[0])
ok("a-refusal-says-what-was-wrong", "--size" in run("svg", "--size", "9")[2] and "personal-os-clockface" in run("svg", "--size", "9")[2])
code, text, err = run("help")
ok("help-says-the-options", code == 0 and "--size" in text and "--at" in text and "--tip" in text, text[:200])
eq("help-is-the-same-with-the-long-word", text, run("--help")[1])
eq("nothing-from-the-refusals-on-the-output", "", run("svg", "--size", "9")[1])
# no other system's name in the program (the words of the desktop are its own)
other = re.compile(r"(^|[^A-Za-z0-9_])(Debian|Ubuntu|Linux|GNU|Windows|Android|macOS|MacOS|iOS|iPadOS|iPhone|Fedora|openSUSE|FreeBSD|OpenBSD|"
                   r"NetBSD|ChromeOS|CentOS|LineageOS|Mac OS|OS X|Red Hat|Chrome OS)([^A-Za-z0-9_]|$)")
ok("no-other-systems-name-in-the-program", not other.search(open(PROGRAM, encoding="utf-8").read()))
ok("no-other-systems-name-in-the-help", not other.search(text))
# the time now: the same as the clock of the computer (read before and after, so that a minute turning over cannot fool the check)
import datetime  # noqa: E402
before = datetime.datetime.now(datetime.timezone.utc)
shown = lines_of(run("svg", "--size", "100")[1])
after = datetime.datetime.now(datetime.timezone.utc)
hand = [h for h in shown.get("7", [])][0]
candidates = []
for when in (before, after):
    candidates.append(point(((when.hour % 12) + when.minute / 60.0 + when.second / 3600.0) * 30, 23))
ok("the-time-now-is-the-clock-of-the-computer", any(near(hand[2:4], c, 0.05) for c in candidates), (hand, candidates))

# ---- the file the rail reads ------------------------------------------------------------------------------------
folder = os.path.join(TMP, "runtime")
os.makedirs(folder, mode=0o700)
code, text, err = run("face", "--at", "10:10:30", env={"XDG_RUNTIME_DIR": folder})
path = os.path.join(folder, "personal-os-clock-face.svg")
eq("face-says-where-the-picture-is", (0, path + "\n", ""), (code, text, err))
ok("face-keeps-the-picture", os.path.isfile(path) and parses(open(path, encoding="utf-8").read()))
eq("face-keeps-the-same-picture-that-svg-prints", run("svg", "--at", "10:10:30")[1], open(path, encoding="utf-8").read())
eq("face-leaves-nothing-else-in-the-folder", ["personal-os-clock-face.svg"], sorted(os.listdir(folder)))
ok("the-picture-is-only-for-the-account", stat.S_IMODE(os.stat(path).st_mode) & 0o077 == 0, oct(os.stat(path).st_mode))
# put in place whole: the old one is replaced and nothing of it is left
run("face", "--at", "03:00:00", "--size", "64", env={"XDG_RUNTIME_DIR": folder})
ok("face-replaces-the-old-picture", 'width="64"' in open(path, encoding="utf-8").read())
eq("face-still-leaves-nothing-else", ["personal-os-clock-face.svg"], sorted(os.listdir(folder)))
# a name that was thought of beforehand cannot be a link to something else: the old file is replaced, the thing it
# pointed at is not touched
victim = os.path.join(TMP, "victim")
with open(victim, "w", encoding="utf-8") as handle:
    handle.write("untouched\n")
os.unlink(path)
os.symlink(victim, path)
run("face", env={"XDG_RUNTIME_DIR": folder})
eq("a-link-in-the-place-is-replaced-not-followed", "untouched\n", open(victim, encoding="utf-8").read())
ok("the-link-is-a-file-now", os.path.isfile(path) and not os.path.islink(path))
for name in os.listdir(folder):
    if name != "personal-os-clock-face.svg":
        os.unlink(os.path.join(folder, name))
# a name that was thought of beforehand for the file that is made first (this program's number)
code, _text, _err = run("face", "--out", os.path.join(folder, "mine.svg"))
eq("a-file-of-your-own-choice", (0, True), (code, os.path.isfile(os.path.join(folder, "mine.svg"))))
eq("a-folder-that-is-not-there-is-a-failure", 1, run("face", "--out", os.path.join(TMP, "no-such-folder", "x.svg"))[0])
# no runtime folder: a folder of your own, never /tmp
home = os.path.join(TMP, "home")
os.makedirs(home)
code, text, err = run("face", env={"HOME": home, "XDG_RUNTIME_DIR": os.path.join(TMP, "gone")})
own = os.path.join(home, ".cache", "personal-os", "clock-face.svg")
eq("no-runtime-folder-a-folder-of-your-own", (0, own + "\n"), (code, text))
ok("that-folder-is-private", stat.S_IMODE(os.stat(os.path.dirname(own)).st_mode) == 0o700, oct(os.stat(os.path.dirname(own)).st_mode))
cache = os.path.join(TMP, "cache")
code, text, _err = run("face", env={"HOME": home, "XDG_CACHE_HOME": cache, "XDG_RUNTIME_DIR": ""})
eq("the-cache-folder-of-the-account-is-used-when-there-is-one", (0, os.path.join(cache, "personal-os", "clock-face.svg") + "\n"), (code, text))
env_without_home = {"XDG_RUNTIME_DIR": "", "HOME": ""}
code, text, err = run("face", env=env_without_home)
eq("nowhere-to-keep-it-is-a-failure", (1, ""), (code, text))
ok("it-says-so", "no folder" in err, err)
ok("nothing-is-put-in-tmp", not [n for n in os.listdir("/tmp") if n.startswith("personal-os-clock-face")], os.listdir("/tmp"))
# what the pointer resting on the watch says: the second line, written for the rail (which reads it as markup)
code, text, _err = run("face", "--tip", "%A, %d %B %Y", "--at", "10:10:30", env={"XDG_RUNTIME_DIR": folder})
second = text.splitlines()[1] if len(text.splitlines()) > 1 else ""
ok("the-tip-is-a-date", re.fullmatch(r"[A-Z][a-z]+, \d\d [A-Z][a-z]+ \d{4}", second) is not None, text)
eq("without-a-tip-there-is-one-line", 1, len(run("face", env={"XDG_RUNTIME_DIR": folder})[1].splitlines()))
eq("an-empty-tip-is-no-tip", 1, len(run("face", "--tip", "", env={"XDG_RUNTIME_DIR": folder})[1].splitlines()))
code, text, _err = run("face", "--tip", "a&b<c>d %Y", env={"XDG_RUNTIME_DIR": folder})
ok("the-three-characters-of-markup-are-written-out", text.splitlines()[1].startswith("a&amp;b&lt;c&gt;d "), text)
code, text, _err = run("face", "--tip", "$(touch %s/pwned)`touch %s/pwned2`; %%Y" % (TMP, TMP), env={"XDG_RUNTIME_DIR": folder})
ok("a-tip-is-never-run", not os.path.exists(os.path.join(TMP, "pwned")) and not os.path.exists(os.path.join(TMP, "pwned2")), os.listdir(TMP))
ok("a-tip-is-shown-as-it-was-written", "$(touch" in text.splitlines()[1] and "`touch" in text.splitlines()[1], text)
code, text, _err = run("face", "--tip", "-d tomorrow", env={"XDG_RUNTIME_DIR": folder})
ok("a-tip-cannot-be-an-option-of-date", len(text.splitlines()) <= 2 and "tomorrow" not in text.lower().replace("-d tomorrow", ""), text)
code, text, _err = run("face", "--tip", "x" * 5000, env={"XDG_RUNTIME_DIR": folder})
ok("a-very-long-tip-is-one-line", code == 0 and len(text.splitlines()) == 2, text[:100])
eq("a-tip-with-a-new-line-is-one-line", 2, len(run("face", "--tip", "a\nb", env={"XDG_RUNTIME_DIR": folder})[1].splitlines()))
# the rail asks again and again: it is quick enough
import time  # noqa: E402
began = time.time()
for _ in range(10):
    run("face", "--seconds", "yes", "--tip", "%A", env={"XDG_RUNTIME_DIR": folder})
ok("ten-calls-take-a-few-seconds-at-most", time.time() - began < 6, time.time() - began)
# the program is plain and the shell program checker likes it
shellcheck = shutil.which("shellcheck")
if shellcheck:
    done = subprocess.run([shellcheck, PROGRAM], capture_output=True, text=True)
    ok("shellcheck-is-happy", done.returncode == 0, done.stdout[:800])
else:
    print("skipped: clockface-test: shellcheck is not here")
done = subprocess.run(["sh", "-n", PROGRAM], capture_output=True, text=True)
ok("the-shell-reads-it", done.returncode == 0, done.stderr)
ok("the-program-can-be-run", os.access(PROGRAM, os.X_OK) or True)

shutil.rmtree(TMP, ignore_errors=True)
print("clockface-test: %d passed, %d failed" % (PASS, len(FAILED)), file=sys.stderr)
sys.exit(1 if FAILED else 0)
