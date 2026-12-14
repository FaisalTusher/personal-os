#!/usr/bin/python3
"""Tests of personal-os-brightness with a made-up folder of backlights (what /sys/class/backlight holds), made-up
busctl, brightnessctl and notify-send, and a person who is not an administrator (so that a file that is not made
writable for everyone really refuses a write). Run by run-tests.sh:  python3 brightness-test.py PERSONAL-OS-BRIGHTNESS

Every line it prints is "ok NAME" or a line that says what was wrong ("FAIL NAME: ...")."""
import json
import os
import subprocess
import sys
import tempfile

PROGRAM = os.path.abspath(sys.argv[1])
TMP = tempfile.mkdtemp(prefix="brightness-test-")
os.chmod(TMP, 0o755)
LIGHTS = os.path.join(TMP, "backlight")
BIN = os.path.join(TMP, "bin")
LOG = os.path.join(TMP, "calls.log")
for folder in (LIGHTS, BIN):
    os.makedirs(folder)
    os.chmod(folder, 0o755)
PERSON = 30033 if os.geteuid() == 0 else None       # an ordinary account, when the checks run as the administrator


def script(name, text):
    path = os.path.join(BIN, name)
    with open(path, "w") as handle:
        handle.write("#!/bin/sh\n" + text)
    os.chmod(path, 0o755)


# the login service: writes what it is asked into the made-up backlight's own file for the number that the screen really has
script("busctl", '''echo "busctl $*" >> "%s"
[ -e "%s.no-busctl" ] && { echo "Access denied" >&2; exit 1; }
# call SERVICE PATH INTERFACE METHOD ssu backlight NAME VALUE
name=$8; value=$9
printf '%%s\\n' "$value" > "$PERSONAL_OS_BACKLIGHT_DIR/$name/actual_brightness"
''' % (LOG, LOG))
script("brightnessctl", '''echo "brightnessctl $*" >> "%s"
[ -e "%s.no-brightnessctl" ] && { echo "denied" >&2; exit 1; }
# -q -d NAME set VALUE
printf '%%s\\n' "$5" > "$PERSONAL_OS_BACKLIGHT_DIR/$3/actual_brightness"
''' % (LOG, LOG))
script("notify-send", 'echo "notify-send $*" >> "%s"\n' % LOG)


def light(name, kind, maximum, value, writable=True, with_actual=False):
    folder = os.path.join(LIGHTS, name)
    os.makedirs(folder, exist_ok=True)
    os.chmod(folder, 0o755)
    for file_name, text in (("max_brightness", str(maximum)), ("brightness", str(value)), ("type", kind)):
        path = os.path.join(folder, file_name)
        with open(path, "w") as handle:
            handle.write(text + "\n")
        os.chmod(path, 0o666 if file_name == "brightness" and writable else 0o644)
    if with_actual:
        path = os.path.join(folder, "actual_brightness")
        with open(path, "w") as handle:
            handle.write(str(value) + "\n")
        os.chmod(path, 0o666)


def reset(*lights):
    import shutil
    shutil.rmtree(LIGHTS, ignore_errors=True)
    os.makedirs(LIGHTS)
    os.chmod(LIGHTS, 0o755)
    for entry in os.listdir(TMP):
        if entry.startswith("calls.log"):
            os.unlink(os.path.join(TMP, entry))
    open(LOG, "w").close()
    os.chmod(LOG, 0o666)                    # the made-up programs write to it as the ordinary account
    for entry in lights:
        light(*entry[:4], **(entry[4] if len(entry) > 4 else {}))


def env(**more):
    base = {"PATH": BIN + ":/usr/bin:/bin", "PERSONAL_OS_BACKLIGHT_DIR": LIGHTS, "LANG": "C.UTF-8",
            "PERSONAL_OS_BRIGHTNESS_SETTLE": "0"}
    base.update(more)
    return base


def bright(*args, **more):
    done = subprocess.run([sys.executable, PROGRAM] + list(args), env=env(**more), capture_output=True, text=True,
                          timeout=60, user=PERSON)
    return done.returncode, done.stdout.strip(), done.stderr.strip()


def value(name, file_name="brightness"):
    with open(os.path.join(LIGHTS, name, file_name)) as handle:
        return int(handle.read().strip())


def calls():
    try:
        return open(LOG).read()
    except OSError:
        return ""


def check(name, expected, actual):
    if expected == actual:
        print("ok %s" % name)
    else:
        print("FAIL %s:\n  expected: %r\n  actual:   %r" % (name, expected, actual))


# ---- a laptop with the real backlight of its graphics chip and a firmware one ----------------------------------------------
reset(("acpi_video0", "firmware", 100, 40), ("intel_backlight", "raw", 96000, 48000))
rc, out, err = bright("status")
data = json.loads(out)
check("status-exit", 0, rc)
check("status-the-percentage-is-the-real-ones", 50, data["percent"])
check("status-says-both-backlights", [("acpi_video0", "firmware", 100, 40), ("intel_backlight", "raw", 96000, 50)],
      [(d["name"], d["type"], d["max"], d["percent"]) for d in data["devices"]])
check("status-present", True, data["present"])
rc, out, err = bright("get")
check("get-says-the-real-backlights-percentage", (0, "50"), (rc, out))

rc, out, err = bright("set", "80")
check("set-exit", 0, rc)
check("set-every-backlight-gets-the-percentage", (76800, 80), (value("intel_backlight"), value("acpi_video0")))
check("set-says-what-it-did", "brightness is now 80% (acpi_video0, intel_backlight; sysfs)", out)
check("set-asks-nothing-else-when-the-file-takes-it", "", calls())
rc, out, err = bright("set", "30%")
check("set-with-a-percent-sign", (28800, 30), (value("intel_backlight"), value("acpi_video0")))
rc, out, err = bright("set", "+10")
check("set-plus-is-brighter-by-that-much", (38400, 40), (value("intel_backlight"), value("acpi_video0")))
rc, out, err = bright("set", "-15%")
check("set-minus-is-darker-by-that-much", (24000, 25), (value("intel_backlight"), value("acpi_video0")))
rc, out, err = bright("up")
check("up-is-ten-more", (33600, 35), (value("intel_backlight"), value("acpi_video0")))
rc, out, err = bright("up", "5")
check("up-with-a-number", (38400, 40), (value("intel_backlight"), value("acpi_video0")))
rc, out, err = bright("down")
check("down-is-ten-less", (28800, 30), (value("intel_backlight"), value("acpi_video0")))
rc, out, err = bright("down", "20")
check("down-by-a-lot", (9600, 10), (value("intel_backlight"), value("acpi_video0")))
rc, out, err = bright("down", "20")
check("down-stops-at-5-percent", (4800, 5), (value("intel_backlight"), value("acpi_video0")))
rc, out, err = bright("down")
check("down-from-5-percent-stays", (4800, 5), (value("intel_backlight"), value("acpi_video0")))
rc, out, err = bright("set", "1")
check("set-1-is-the-darkest-and-never-0", (960, 1), (value("intel_backlight"), value("acpi_video0")))
rc, out, err = bright("set", "-50")
check("set-minus-below-1-is-1", (960, 1), (value("intel_backlight"), value("acpi_video0")))
rc, out, err = bright("down", "10")
check("down-from-below-5-percent-does-not-go-lower", True, value("intel_backlight") >= 960)
rc, out, err = bright("set", "100")
check("set-100", (96000, 100), (value("intel_backlight"), value("acpi_video0")))
rc, out, err = bright("up")
check("up-from-100-stays-100", (96000, 100), (value("intel_backlight"), value("acpi_video0")))

# ---- words that are not taken -------------------------------------------------------------------------------------------------
for name, args in (("zero", ("set", "0")), ("over-100", ("set", "101")), ("letters", ("set", "high")), ("empty", ("set", "")),
                   ("two-numbers", ("set", "10", "20")), ("shell-text", ("set", "10; reboot")), ("up-letters", ("up", "lots")),
                   ("up-negative", ("up", "-5")), ("no-number", ("set",)), ("unknown-command", ("fly",)), ("status-with-more", ("status", "x"))):
    reset(("intel_backlight", "raw", 96000, 48000))
    rc, out, err = bright(*args)
    check("bad-%s-refused" % name, (2, 48000), (rc, value("intel_backlight")))
rc, out, err = bright()
check("no-words-says-how-to-use-it", (2, True), (rc, "Usage: personal-os-brightness status" in out))
rc, out, err = bright("--help")
check("help-exit", (0, True), (rc, "Why this program and not only brightnessctl" in out))

# ---- the number is taken as a number of steps of each backlight: never 0, never more than the most ----------------------------
reset(("tiny", "raw", 7, 3), ("acpi_video0", "firmware", 15, 8))
rc, out, err = bright("set", "1")
check("a-backlight-with-few-steps-gets-at-least-1", (1, 1), (value("tiny"), value("acpi_video0")))
rc, out, err = bright("set", "100")
check("a-backlight-with-few-steps-gets-at-most-its-maximum", (7, 15), (value("tiny"), value("acpi_video0")))

# ---- a backlight that refuses: the login service takes it ----------------------------------------------------------------------
reset(("acpi_video0", "firmware", 100, 40, dict(writable=False, with_actual=True)), ("intel_backlight", "raw", 96000, 48000))
rc, out, err = bright("set", "60")
check("refusing-backlight-is-set-through-the-login-service", (0, 60, 57600), (rc, value("acpi_video0", "actual_brightness"), value("intel_backlight")))
check("refusing-backlight-says-both-ways", "brightness is now 60% (acpi_video0, intel_backlight; login service, sysfs)", out)
check("the-login-service-is-asked-for-the-right-thing", True,
      "busctl call org.freedesktop.login1 /org/freedesktop/login1/session/auto org.freedesktop.login1.Session SetBrightness ssu backlight acpi_video0 60" in calls())
check("the-one-that-took-it-is-not-asked-again", False, "intel_backlight" in calls())

# ---- ... and when the login service refuses too, brightnessctl does it -------------------------------------------------------------
reset(("acpi_video0", "firmware", 100, 40, dict(writable=False, with_actual=True)))
open(LOG + ".no-busctl", "w").close()
rc, out, err = bright("set", "70")
check("then-brightnessctl-is-asked", (0, 70), (rc, value("acpi_video0", "actual_brightness")))
check("brightnessctl-is-asked-for-that-backlight-only", True, "brightnessctl -q -d acpi_video0 set 70" in calls())
check("brightnessctl-says-itself", "brightness is now 70% (acpi_video0; brightnessctl)", out)

# ---- one backlight does nothing at all, the other works: it still worked ---------------------------------------------------------------
reset(("acpi_video0", "firmware", 100, 40, dict(writable=False, with_actual=True)), ("intel_backlight", "raw", 96000, 48000))
open(LOG + ".no-busctl", "w").close()
open(LOG + ".no-brightnessctl", "w").close()
rc, out, err = bright("set", "20")
check("one-that-works-is-enough", (0, 19200), (rc, value("intel_backlight")))
check("only-the-one-that-worked-is-named", "brightness is now 20% (intel_backlight; sysfs)", out)

# ---- nothing works: it says so, and why, once for each way -----------------------------------------------------------------------
reset(("acpi_video0", "firmware", 100, 40, dict(writable=False)))
open(LOG + ".no-busctl", "w").close()
open(LOG + ".no-brightnessctl", "w").close()
rc, out, err = bright("set", "20")
check("nothing-works-exit", 1, rc)
check("nothing-works-says-it-and-the-reasons", True, err.startswith("personal-os-brightness: the brightness could not be changed (acpi_video0: sysfs: permission denied; login service: Access denied; brightnessctl: denied)"))
check("nothing-works-no-notice-unasked", False, "notify-send" in calls())
rc, out, err = bright("set", "20", "--notify")
check("nothing-works-says-it-in-a-notice-when-asked", True, "notify-send -a Brightness -t 1500 -h string:x-canonical-private-synchronous:personal-os-brightness The brightness could not be changed acpi_video0: sysfs: permission denied" in calls())
# a program that is not there is not an excuse for a crash
reset(("acpi_video0", "firmware", 100, 40, dict(writable=False)))
rc, out, err = bright("set", "20", PATH="/nonexistent")
check("no-helper-programs-at-all-still-a-sentence", (1, True), (rc, "busctl is not installed" in err and "brightnessctl is not installed" in err))

# ---- a number that is not taken (the backlight keeps its own) is tried the other ways ---------------------------------------------------
reset(("stubborn", "firmware", 100, 40, dict(with_actual=True)))
# the file takes the write, but what the hardware shows (actual_brightness) stays: the login service sets that one
rc, out, err = bright("set", "55")
check("a-number-that-the-hardware-did-not-show-is-tried-the-other-ways", (0, 55), (rc, value("stubborn", "actual_brightness")))
check("it-says-which-way-worked", True, "login service" in out)

# ---- the notice ------------------------------------------------------------------------------------------------------------------------
reset(("intel_backlight", "raw", 96000, 48000))
rc, out, err = bright("up", "--notify")
check("the-key-says-the-new-brightness", True, "notify-send -a Brightness -t 1500 -h string:x-canonical-private-synchronous:personal-os-brightness Brightness 60%" in calls())
rc, out, err = bright("--notify", "down")
check("the-notice-flag-may-come-first", True, "Brightness 50%" in calls())

# ---- no backlight ----------------------------------------------------------------------------------------------------------------------
reset()
for args in (("status",), ("get",), ("set", "50"), ("up",)):
    rc, out, err = bright(*args)
    check("no-backlight-%s-exit" % args[0], 3, rc)
rc, out, err = bright("set", "50")
check("no-backlight-says-so", True, "has no backlight to change" in err)
rc, out, err = bright("status")
check("no-backlight-status-says-it-is-not-present", (False, None, []), tuple(json.loads(out)[k] for k in ("present", "percent", "devices")))
reset(("led:kbd", "leds", 1, 0), ("bad name;x", "raw", 100, 5), ("ok", "raw", 100, 5))
rc, out, err = bright("status")
check("devices-that-are-not-backlights-are-left-out", ["ok"], [d["name"] for d in json.loads(out)["devices"]])
check("a-folder-without-a-backlight-at-all", 3, subprocess.run([sys.executable, PROGRAM, "get"], env=env(PERSONAL_OS_BACKLIGHT_DIR=os.path.join(TMP, "nothing-here")),
                                                             capture_output=True, user=PERSON).returncode)

# ---- the chosen brightness is kept, and put back at the next start of the desktop --------------------------------------------------
import shutil
HOME = os.path.join(TMP, "home")


def fresh_home():
    shutil.rmtree(HOME, ignore_errors=True)
    os.makedirs(HOME)
    os.chmod(HOME, 0o777)                    # the ordinary account makes ~/.config/personal-os in it


def kept(home=None):
    try:
        with open(os.path.join(home or HOME, ".config", "personal-os", "brightness")) as handle:
            return handle.read()
    except OSError:
        return None


def mode_of(*parts):
    return oct(os.stat(os.path.join(HOME, *parts)).st_mode & 0o777)


two = (("acpi_video0", "firmware", 100, 40), ("intel_backlight", "raw", 96000, 48000))
reset(*two)
fresh_home()
rc, out, err = bright("restore", HOME=HOME)
check("restore-with-nothing-kept-does-nothing", (0, "", "", 48000, 40, calls()), (rc, out, err, value("intel_backlight"), value("acpi_video0"), ""))
check("restore-with-nothing-kept-makes-no-file", None, kept())
rc, out, err = bright("set", "35", HOME=HOME)
check("set-keeps-the-percentage", (0, "35\n"), (rc, kept()))
check("the-file-is-for-the-person-alone", ("0o600", "0o700"), (mode_of(".config", "personal-os", "brightness"), mode_of(".config", "personal-os")))
check("nothing-else-is-left-in-the-folder", ["brightness"], sorted(os.listdir(os.path.join(HOME, ".config", "personal-os"))))
check("set-says-nothing-on-the-error-channel-when-it-could-keep-it", "", err)
rc, out, err = bright("up", HOME=HOME)
check("up-keeps-the-new-percentage", (0, "45\n"), (rc, kept()))
rc, out, err = bright("down", "20", HOME=HOME)
check("down-keeps-the-new-percentage", (0, "25\n"), (rc, kept()))
rc, out, err = bright("set", "+5", HOME=HOME)
check("set-plus-keeps-the-result-and-not-the-word", "30\n", kept())
rc, out, err = bright("down", "40", HOME=HOME)
check("down-that-stops-at-5-keeps-5", "5\n", kept())

# the computer is started: the firmware (or the graphics driver) puts the screen at its own brightness, the file is still there
rc, out, err = bright("set", "35", HOME=HOME)
light("acpi_video0", "firmware", 100, 100)
light("intel_backlight", "raw", 96000, 96000)
rc, out, err = bright("restore", HOME=HOME)
check("restore-puts-the-chosen-brightness-back", (0, 33600, 35), (rc, value("intel_backlight"), value("acpi_video0")))
check("restore-says-what-it-did", "brightness put back to 35% (acpi_video0, intel_backlight)", out)
check("restore-does-not-change-the-file", "35\n", kept())
rc, out, err = bright("restore", HOME=HOME)
check("restore-again-when-it-is-there-already-says-and-does-nothing", (0, ""), (rc, out))
light("intel_backlight", "raw", 96000, 33000)                  # 34% of 96000 and 35 of 100: within what is the same
light("acpi_video0", "firmware", 100, 36)
rc, out, err = bright("restore", HOME=HOME)
check("restore-leaves-a-brightness-that-is-near-enough", (0, "", 33000, 36), (rc, out, value("intel_backlight"), value("acpi_video0")))
light("intel_backlight", "raw", 96000, 96000 * 5 // 100)
rc, out, err = bright("restore", HOME=HOME)
check("restore-puts-back-when-it-is-far-off", (0, 33600), (rc, value("intel_backlight")))

# the darkest brightness that a person chose is not put back darker than 5%
rc, out, err = bright("set", "1", HOME=HOME)
check("set-1-is-kept-as-1", "1\n", kept())
light("intel_backlight", "raw", 96000, 96000)
light("acpi_video0", "firmware", 100, 100)
rc, out, err = bright("restore", HOME=HOME)
check("restore-never-makes-the-screen-darker-than-5-percent", (0, 4800, 5), (rc, value("intel_backlight"), value("acpi_video0")))
check("restore-keeps-the-file-as-it-was", "1\n", kept())

# a brightness that could not be set is not kept
reset(("acpi_video0", "firmware", 100, 40, dict(writable=False)))
fresh_home()
open(LOG + ".no-busctl", "w").close()
open(LOG + ".no-brightnessctl", "w").close()
rc, out, err = bright("set", "20", HOME=HOME)
check("a-brightness-that-no-backlight-took-is-not-kept", (1, None), (rc, kept()))
# a computer without a backlight has nothing to keep and nothing to put back
reset()
rc, out, err = bright("set", "50", HOME=HOME)
check("no-backlight-keeps-nothing", (3, None), (rc, kept()))
rc, out, err = bright("restore", HOME=HOME)
check("no-backlight-restore-is-done-without-a-word", (0, "", ""), (rc, out, err))
reset(("acpi_video0", "firmware", 100, 40))
os.makedirs(os.path.join(HOME, ".config", "personal-os"), exist_ok=True)
with open(os.path.join(HOME, ".config", "personal-os", "brightness"), "w") as handle:
    handle.write("60\n")
os.chmod(os.path.join(HOME, ".config", "personal-os", "brightness"), 0o666)
rc, out, err = bright("restore", HOME=HOME)
check("a-computer-with-a-backlight-and-a-kept-file-puts-it-back", (0, 60), (rc, value("acpi_video0")))

# a restore that cannot be done says so (and still is not a crash)
reset(("acpi_video0", "firmware", 100, 100, dict(writable=False)))
open(LOG + ".no-busctl", "w").close()
open(LOG + ".no-brightnessctl", "w").close()
rc, out, err = bright("restore", HOME=HOME)
check("restore-that-no-backlight-takes-says-why", (1, True), (rc, err.startswith("personal-os-brightness: the brightness could not be put back (acpi_video0: sysfs: ")))

# a file that is not a number from 1 to 100 is not believed
for name, text in (("letters", "abc\n"), ("zero", "0\n"), ("over-100", "101\n"), ("minus", "-5\n"), ("two-words", "35 40\n"),
                   ("empty", ""), ("very-long", "1" * 100 + "\n"), ("decimal", "35.5\n"), ("shell-text", "35; reboot\n")):
    reset(("acpi_video0", "firmware", 100, 80))
    with open(os.path.join(HOME, ".config", "personal-os", "brightness"), "w") as handle:
        handle.write(text)
    os.chmod(os.path.join(HOME, ".config", "personal-os", "brightness"), 0o666)
    rc, out, err = bright("restore", HOME=HOME)
    check("a-kept-file-with-%s-is-not-believed" % name, (0, "", 80), (rc, out, value("acpi_video0")))

# where the file is: $XDG_CONFIG_HOME when it is a full path, else the home folder; no home at all: the brightness still changes
reset(("acpi_video0", "firmware", 100, 40))
fresh_home()
other = os.path.join(TMP, "xdg")
shutil.rmtree(other, ignore_errors=True)
os.makedirs(other)
os.chmod(other, 0o777)
rc, out, err = bright("set", "55", HOME=HOME, XDG_CONFIG_HOME=other)
check("a-full-xdg-folder-is-used", (0, "55\n", None), (rc, open(os.path.join(other, "personal-os", "brightness")).read(), kept()))
rc, out, err = bright("set", "65", HOME=HOME, XDG_CONFIG_HOME="relative/folder")
check("a-relative-xdg-folder-is-not-used", (0, "65\n"), (rc, kept()))
rc, out, err = bright("set", "75")
check("no-home-the-brightness-still-changes-and-says-why-it-is-not-kept", (0, 75, True), (rc, value("acpi_video0"), "there is no home folder" in err))
rc, out, err = bright("restore")
check("no-home-restore-does-nothing", (0, ""), (rc, out))

# a folder that cannot be made: the brightness changes all the same, and it is said that it was not kept
reset(("acpi_video0", "firmware", 100, 40))
fresh_home()
with open(os.path.join(HOME, ".config"), "w") as handle:
    handle.write("a file where the folder should be\n")
os.chmod(os.path.join(HOME, ".config"), 0o666)
rc, out, err = bright("set", "45", HOME=HOME)
check("a-folder-that-cannot-be-made-does-not-stop-the-brightness", (0, 45, True), (rc, value("acpi_video0"), "could not be kept for the next start" in err))

# restore takes no words
rc, out, err = bright("restore", "now", HOME=HOME)
check("restore-with-a-word-is-refused", (2, True), (rc, "not understood" in err))

import shutil
shutil.rmtree(TMP, ignore_errors=True)
