#!/usr/bin/python3
"""Tests of personal-os-screen with a made-up wlr-randr that keeps its state in a file, like a screen does.
Run by run-tests.sh:  python3 screen-test.py PERSONAL-OS-SCREEN

Every line it prints is "ok NAME" or a line that says what was wrong ("FAIL NAME: ...")."""
import errno
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import time

PROGRAM = os.path.abspath(sys.argv[1])
TMP = tempfile.mkdtemp(prefix="screen-test-")
HOME = os.path.join(TMP, "home")
RUN = os.path.join(TMP, "run")
BIN = os.path.join(TMP, "bin")
STATE = os.path.join(TMP, "state.json")
LOG = os.path.join(TMP, "randr.log")
for folder in (HOME, RUN, BIN):
    os.makedirs(folder)
os.chmod(RUN, 0o700)

FAKE = r'''#!/usr/bin/python3
import json, os, sys
state_path, log_path = os.environ["FAKE_STATE"], os.environ["FAKE_LOG"]
with open(log_path, "a") as log:
    log.write("wlr-randr " + " ".join(sys.argv[1:]) + "\n")
if os.path.exists(state_path + ".down"):
    print("failed to connect to a Wayland server", file=sys.stderr)
    sys.exit(1)
state = json.load(open(state_path))
args = sys.argv[1:]
if not args:
    for out in state["outputs"]:
        print('%s "%s"' % (out["name"], out["title"]))
        print("  Make: (null)")
        if out.get("mm"):
            print("  Physical size: %dx%d mm" % tuple(out["mm"]))
        print("  Enabled: %s" % ("yes" if out["enabled"] else "no"))
        print("  Modes:")
        for m in out["modes"]:
            flags = [f for f in ("preferred", "current") if m.get(f)]
            hz = ", %.6f Hz" % m["hz"] if m["hz"] else ""
            print("    %dx%d px%s%s" % (m["w"], m["h"], hz, " (%s)" % ", ".join(flags) if flags else ""))
        print("  Position: 0,0")
        print("  Transform: normal")
        print("  Scale: %.6f" % out.get("scale", 1.0))
    sys.exit(0)
name = args[args.index("--output") + 1]
out = [o for o in state["outputs"] if o["name"] == name][0]
def set_current(w, h, hz):
    for m in out["modes"]:
        m["current"] = False
    for m in out["modes"]:
        if m["w"] == w and m["h"] == h and (not hz or abs(m["hz"] - hz) < 0.5):
            m["current"] = True
            return True
    return False
if "--on" in args:
    out["enabled"] = True
if "--scale" in args:
    if os.path.exists(state_path + ".refuse-scale"):
        print("failed to apply the scale", file=sys.stderr)
        sys.exit(1)
    out["scale"] = float(args[args.index("--scale") + 1])
elif "--mode" in args or "--custom-mode" in args:
    custom = "--custom-mode" in args
    word = args[args.index("--custom-mode" if custom else "--mode") + 1]
    size, _at, hz = word.partition("@")
    w, h = (int(n) for n in size.split("x"))
    hz = float(hz) if hz else 0.0
    if os.path.exists(state_path + ".refuse-custom") and custom:
        print("failed to apply the mode", file=sys.stderr)
        sys.exit(1)
    if not custom and not any(m["w"] == w and m["h"] == h for m in out["modes"]):
        print("invalid mode %s" % word, file=sys.stderr)
        sys.exit(1)
    if custom:
        out["modes"] = [m for m in out["modes"] if not m.get("custom")]
        out["modes"].append({"w": w, "h": h, "hz": hz or 60.0, "custom": True})
    set_current(w, h, hz)
    if custom and os.path.exists(state_path + ".blank-on-custom"):
        out["enabled"] = False         # a screen that cannot show the size, and is switched off by it
elif "--preferred" in args:
    for m in out["modes"]:
        m["current"] = bool(m.get("preferred"))
# the file is written whole and then put in place, so that a reader (the test, or the next call of this program) never sees half of it
temporary = state_path + ".new%d" % os.getpid()
with open(temporary, "w") as handle:
    json.dump(state, handle)
os.replace(temporary, state_path)
'''
with open(os.path.join(BIN, "wlr-randr"), "w") as handle:
    handle.write(FAKE)
os.chmod(os.path.join(BIN, "wlr-randr"), 0o755)


def new_state(outputs=None):
    for leftover in (STATE + ".down", STATE + ".refuse-custom", STATE + ".refuse-scale", STATE + ".blank-on-custom"):
        if os.path.exists(leftover):
            os.unlink(leftover)
    outputs = outputs or [{"name": "VGA-1", "title": "Virtual screen", "enabled": True, "modes": [
        {"w": 1920, "h": 1080, "hz": 60.0}, {"w": 1280, "h": 720, "hz": 60.0}, {"w": 1280, "h": 720, "hz": 30.0},
        {"w": 1024, "h": 768, "hz": 60.0, "preferred": True, "current": True}, {"w": 800, "h": 600, "hz": 60.0}]}]
    with open(STATE, "w") as handle:
        json.dump({"outputs": outputs}, handle)
    for path in (LOG, os.path.join(HOME, ".config", "personal-os", "screen.conf")):
        if os.path.exists(path):
            os.unlink(path)
    for name in os.listdir(RUN):
        os.unlink(os.path.join(RUN, name))


def env(**more):
    base = {"HOME": HOME, "XDG_CONFIG_HOME": os.path.join(HOME, ".config"), "XDG_RUNTIME_DIR": RUN,
            "PATH": BIN + ":/usr/bin:/bin", "FAKE_STATE": STATE, "FAKE_LOG": LOG, "LANG": "C.UTF-8",
            "PERSONAL_OS_SCREEN_SECONDS": "2",
            # these checks do not depend on the computer they run on; the virtual PC has its own checks below
            "PERSONAL_OS_VIRTUAL": "no",
            # and they never touch the device that a VirtualBox virtual PC gives to its programs, if this is one
            "PERSONAL_OS_VBOX_DEVICE": os.path.join(TMP, "no-vbox-device")}
    base.update(more)
    return base


def screen(*args, **more):
    done = subprocess.run([sys.executable, PROGRAM] + list(args), env=env(**more), capture_output=True, text=True, timeout=60)
    return done.returncode, done.stdout.strip(), done.stderr.strip()


def check(name, expected, actual):
    if expected == actual:
        print("ok %s" % name)
    else:
        print("FAIL %s:\n  expected: %r\n  actual:   %r" % (name, expected, actual))


def current():
    for out in json.load(open(STATE))["outputs"]:
        for m in out["modes"]:
            if m.get("current"):
                return "%dx%d" % (m["w"], m["h"]), m["hz"]
    return None


def log():
    try:
        return open(LOG).read()
    except OSError:
        return ""


def conf():
    try:
        return open(os.path.join(HOME, ".config", "personal-os", "screen.conf")).read()
    except OSError:
        return None


def wait_for(condition, seconds=8.0):
    end = time.time() + seconds
    while time.time() < end:
        if condition():
            return True
        time.sleep(0.1)
    return condition()


# ---- list -----------------------------------------------------------------
new_state()
rc, out, err = screen("list")
data = json.loads(out)
check("list-exit", 0, rc)
check("list-one-screen", ["VGA-1"], [o["name"] for o in data["outputs"]])
screen_ = data["outputs"][0]
check("list-current", "1024x768", screen_["current"])
check("list-sizes-biggest-first", ["1920x1080", "1280x720", "1024x768", "800x600"], [m["size"] for m in screen_["sizes"]])
check("list-one-entry-per-size-with-the-best-rate", 60.0, [m for m in screen_["sizes"] if m["size"] == "1280x720"][0]["hz"])
check("list-preferred", ["1024x768"], [m["size"] for m in screen_["sizes"] if m["preferred"]])
check("list-nothing-chosen", "", screen_["chosen"])
check("list-title", "Virtual screen", screen_["title"])

# ---- set ------------------------------------------------------------------
rc, out, err = screen("set", "1280x720")
check("set-exit", 0, rc)
check("set-says", "VGA-1 is now 1280x720", out)
check("set-applied", ("1280x720", 60.0), current())
check_log = log()
check("set-uses-a-listed-mode", True, "--output VGA-1 --mode 1280x720" in check_log and "--custom-mode" not in check_log)
check("set-is-kept", "# Made by personal-os-screen: the size and the scale of each screen, as chosen in Settings.\nVGA-1=1280x720\n", conf())
rc, out, err = screen("list")
check("list-shows-the-choice", "1280x720", json.loads(out)["outputs"][0]["chosen"])
rc, out, err = screen("set", "1920x1080@60")
check("set-with-hertz", ("1920x1080", 60.0), current())
check("set-with-hertz-is-kept", True, "VGA-1=1920x1080@60" in conf())
rc, out, err = screen("set", "1366x768")
check("set-unlisted-size-of-a-real-screen-exit", 1, rc)
check("set-unlisted-size-of-a-real-screen-says-why", True, "did not take 1366x768: this screen takes only the sizes that it lists" in err)
check("set-unlisted-size-of-a-real-screen-is-never-asked-of-it", False, "--custom-mode" in log() or "1366x768" in log())
check("set-unlisted-size-of-a-real-screen-keeps-nothing", True, "1366x768" not in (conf() or ""))
check("set-unlisted-size-of-a-real-screen-changes-nothing", ("1920x1080", 60.0), current())
rc, out, err = screen("set", "1366x768", PERSONAL_OS_VIRTUAL="yes")
check("set-unlisted-size-exit", 0, rc)
check("set-unlisted-size-as-custom", True, "--custom-mode 1366x768" in log())
check("set-unlisted-size-applied", ("1366x768", 60.0), current())
check("set-sizes-listed-after-custom", True, "1366x768" in [m["size"] for m in json.loads(screen("list")[1])["outputs"][0]["sizes"]])
# refused by the screen: nothing is kept
new_state()
open(STATE + ".refuse-custom", "w").close()
rc, out, err = screen("set", "1366x768", PERSONAL_OS_VIRTUAL="yes")
check("set-refused-exit", 1, rc)
check("set-refused-says", True, "did not take 1366x768" in err)
check("set-refused-keeps-nothing", None, conf())
check("set-refused-changes-nothing", ("1024x768", 60.0), current())
# bad words
new_state()
for name, args in (("not-a-size", ("set", "big")), ("too-small", ("set", "100x100")), ("too-big", ("set", "99999x99999")),
                   ("shell-text", ("set", "1280x720; rm -rf /")), ("no-word", ("set",)), ("three-words", ("set", "1280x720", "VGA-1", "x")),
                   ("strange-output", ("set", "1280x720", "../x")), ("unknown-command", ("dance",)), ("list-with-more", ("list", "x"))):
    rc, out, err = screen(*args)
    check("bad-%s-exit" % name, 2, rc)
check("bad-nothing-was-asked-of-the-screen", "", log())
rc, out, err = screen("set", "1280x720", "NOPE-9")
check("set-unknown-screen-exit", 2, rc)
check("set-unknown-screen-says", True, "no screen called 'NOPE-9'" in err)
rc, out, err = screen("--help")
check("help-exit", 0, rc)
check("help-says", True, out.startswith("personal-os-screen - the size of the picture on the screen."))
rc, out, err = screen()
check("no-word-exit", 2, rc)

# ---- no desktop, no wlr-randr ------------------------------------------------
new_state()
open(STATE + ".down", "w").close()
rc, out, err = screen("list")
check("no-desktop-exit", 3, rc)
check("no-desktop-says", True, "did not answer" in err)
new_state()
rc, out, err = screen("list", PERSONAL_OS_RANDR="/nonexistent/wlr-randr")
check("no-randr-exit", 3, rc)
check("no-randr-says", True, "not installed" in err)

# ---- try, keep, revert ---------------------------------------------------------
new_state()
rc, out, err = screen("try", "1280x720")
check("try-exit", 0, rc)
check("try-applied", ("1280x720", 60.0), current())
check("try-says-when-it-goes-back", True, "goes back to 1024x768@60 in 2 seconds" in out)
check("try-keeps-nothing-yet", None, conf())
pending = os.path.join(RUN, "personal-os-screen-%d.pending" % os.getuid())
check("try-notes-what-was-before", True, os.path.exists(pending) and json.load(open(pending))["before"] == "1024x768@60")
check("try-note-is-private", 0o600, os.stat(pending).st_mode & 0o777)
check("try-goes-back-by-itself", True, wait_for(lambda: current() == ("1024x768", 60.0), 10))
check("try-note-is-removed-after-going-back", False, os.path.exists(pending))
check("try-went-back-nothing-kept", None, conf())
# kept
new_state()
screen("try", "1280x720")
rc, out, err = screen("keep")
check("keep-exit", 0, rc)
check("keep-says", "VGA-1 keeps 1280x720", out)
check("keep-saves-it", True, "VGA-1=1280x720" in (conf() or ""))
time.sleep(3.5)
check("keep-the-size-stays", ("1280x720", 60.0), current())
check("keep-note-is-removed", False, os.path.exists(pending))
rc, out, err = screen("keep")
check("keep-nothing-waiting-exit", 1, rc)
# reverted by hand
new_state()
screen("try", "800x600")
rc, out, err = screen("revert")
check("revert-exit", 0, rc)
check("revert-puts-it-back", ("1024x768", 60.0), current())
check("revert-says", "VGA-1 is back to 1024x768@60", out)
rc, out, err = screen("revert")
check("revert-nothing-was-tried-exit", 1, rc)
time.sleep(3)
check("revert-the-timer-finds-nothing-to-do", ("1024x768", 60.0), current())
# a second try while the first waits: the first is put back first, then the second goes
new_state()
screen("try", "1280x720")
screen("try", "800x600")
check("second-try-applied", ("800x600", 60.0), current())
rc, out, err = screen("revert")
check("second-try-goes-back-to-the-first-before", ("1024x768", 60.0), current())
# the timer of an older try must not undo a newer one that was kept
new_state()
screen("try", "1280x720")
time.sleep(0.5)
screen("revert")
screen("try", "800x600")
screen("keep")
time.sleep(3.5)
check("older-timer-does-not-touch-a-newer-size", ("800x600", 60.0), current())
# a try that the screen does not take
new_state()
open(STATE + ".refuse-custom", "w").close()
rc, out, err = screen("try", "1366x768")
check("try-refused-exit", 1, rc)
check("try-refused-no-note", False, os.path.exists(pending))
# going back to a size that is not taken any more: the screen's own
new_state()
screen("try", "1366x768")
screen("keep")
screen("try", "800x600")
open(STATE + ".refuse-custom", "w").close()
st = json.load(open(STATE))
for m in st["outputs"][0]["modes"]:
    m["custom"] = False
    if m["w"] == 1366:
        m["w"], m["h"] = 1367, 769            # the old custom size is gone from the list
json.dump(st, open(STATE, "w"))
screen("revert")
check("revert-to-a-lost-size-uses-the-screens-own", ("1024x768", 60.0), current())
# a damaged note is not used
new_state()
open(pending, "w").write("not json")
rc, out, err = screen("revert")
check("damaged-note-exit", 1, rc)
open(pending, "w").write(json.dumps({"output": "VGA-1", "before": "x; reboot", "size": "800x600", "token": "t"}))
rc, out, err = screen("revert")
check("note-with-a-bad-size-exit", 1, rc)
check("note-with-a-bad-size-asks-nothing", "", log())
os.path.exists(pending) and os.unlink(pending)

# ---- start -----------------------------------------------------------------------
new_state()
rc, out, err = screen("start")
check("start-nothing-chosen-exit", 0, rc)
check("start-nothing-chosen-changes-nothing-on-the-screen", False, "--output" in log())
screen("set", "1280x720")
st = json.load(open(STATE))
for m in st["outputs"][0]["modes"]:
    m["current"] = bool(m.get("preferred"))
json.dump(st, open(STATE, "w"))
open(LOG, "w").close()
rc, out, err = screen("start")
check("start-puts-the-choice-back", ("1280x720", 60.0), current())
open(LOG, "w").close()
screen("start")
check("start-leaves-a-screen-that-is-right-alone", False, "--mode" in log() or "--custom-mode" in log())
# a choice for a screen that is not there is left alone, and a damaged conf is read as far as it can be
os.makedirs(os.path.join(HOME, ".config", "personal-os"), exist_ok=True)
open(os.path.join(HOME, ".config", "personal-os", "screen.conf"), "w").write("GONE-3=800x600\nrubbish\nVGA-1=1280x720; x\nVGA-1=800x600\n=1\n")
open(LOG, "w").close()
screen("start")
check("start-follows-the-good-lines-only", ("800x600", 60.0), current())
check("start-ignores-a-screen-that-is-gone", False, "GONE-3" in log())

# a size that the screen does not list, kept earlier (by hand, in a virtual PC, or by an older program), is not asked of a
# real screen: it would show nothing at all, at every start of the desktop
new_state()
os.makedirs(os.path.join(HOME, ".config", "personal-os"), exist_ok=True)
open(os.path.join(HOME, ".config", "personal-os", "screen.conf"), "w").write("VGA-1=1366x768\n")
rc, out, err = screen("start")
check("start-does-not-ask-a-real-screen-for-a-size-it-does-not-list", (0, False, ("1024x768", 60.0)),
      (rc, "--custom-mode" in log() or "1366x768" in log(), current()))
open(os.path.join(HOME, ".config", "personal-os", "screen.conf"), "w").write("VGA-1=1366x768\n")
rc, out, err = screen("start", PERSONAL_OS_VIRTUAL="yes")
check("start-asks-a-virtual-screen-for-it", ("1366x768", 60.0), current())

# a size that is tried on a real screen and is not in its list is refused before the screen is touched
new_state()
rc, out, err = screen("try", "1366x768")
check("try-unlisted-size-of-a-real-screen-exit", 1, rc)
check("try-unlisted-size-of-a-real-screen-says-why", True, "this screen takes only the sizes that it lists" in err)
check("try-unlisted-size-of-a-real-screen-asks-nothing-of-it", False, "--output" in log())
check("try-unlisted-size-of-a-real-screen-leaves-no-note", False, os.path.exists(os.path.join(RUN, "personal-os-screen-%d.pending" % os.getuid())))


def switched_on():
    return [o for o in json.load(open(STATE))["outputs"]][0]["enabled"]


# a screen that a size has switched off is switched on again when the size goes back, by itself when nobody keeps the size
new_state()
open(STATE + ".blank-on-custom", "w").close()
rc, out, err = screen("try", "1366x768", PERSONAL_OS_VIRTUAL="yes")
check("try-a-size-that-switches-the-screen-off-exit", 0, rc)
check("try-a-size-that-switches-the-screen-off-has-done-it", False, switched_on())
check("the-screen-comes-back-on-by-itself", True, wait_for(switched_on))
check("the-screen-comes-back-at-its-old-size", ("1024x768", 60.0), current())
check("the-screen-is-asked-to-switch-on", True, "--mode 1024x768@60 --on" in log())
# by hand, with the Go back button
new_state()
open(STATE + ".blank-on-custom", "w").close()
rc, out, err = screen("try", "1366x768", PERSONAL_OS_VIRTUAL="yes")
rc, out, err = screen("revert", PERSONAL_OS_VIRTUAL="yes")
check("revert-exit", 0, rc)
check("revert-switches-the-screen-on", (True, ("1024x768", 60.0)), (switched_on(), current()))
# the old size that is not taken any more: the screen's own size, switched on too
new_state()
open(STATE + ".blank-on-custom", "w").close()
rc, out, err = screen("try", "1366x768", PERSONAL_OS_VIRTUAL="yes", PERSONAL_OS_SCREEN_SECONDS="30")
open(LOG, "w").close()
pending = os.path.join(RUN, "personal-os-screen-%d.pending" % os.getuid())
if os.path.exists(pending):
    data = json.load(open(pending))
    data["before"] = "1111x777"
    json.dump(data, open(pending, "w"))
rc, out, err = screen("revert")
check("revert-to-a-size-that-is-gone-uses-the-screens-own", (True, ("1024x768", 60.0)), (switched_on(), current()))
check("revert-to-a-size-that-is-gone-asks-for-the-preferred-one-switched-on", True, "--mode 1024x768@60 --on" in log())

# ---- reset -----------------------------------------------------------------------
new_state()
screen("set", "1280x720")
rc, out, err = screen("reset")
check("reset-exit", 0, rc)
check("reset-the-screens-own-size", ("1024x768", 60.0), current())
check("reset-forgets-the-choice", False, "VGA-1" in (conf() or ""))
rc, out, err = screen("reset", "NOPE-1")
check("reset-unknown-screen-exit", 2, rc)

# ---- two screens, and one that is off ------------------------------------------------
new_state([{"name": "OFF-1", "title": "Off", "enabled": False, "modes": [{"w": 800, "h": 600, "hz": 60.0, "preferred": True, "current": True}]},
           {"name": "HDMI-A-1", "title": "Second", "enabled": True, "modes": [{"w": 1920, "h": 1080, "hz": 60.0, "preferred": True, "current": True},
                                                                             {"w": 1280, "h": 720, "hz": 60.0}]},
           {"name": "DP-2", "title": "Third", "enabled": True, "modes": [{"w": 2560, "h": 1440, "hz": 60.0, "preferred": True, "current": True},
                                                                       {"w": 1920, "h": 1080, "hz": 60.0}]}])
rc, out, err = screen("set", "1280x720")
check("without-a-name-the-first-one-that-is-on", True, "--output HDMI-A-1 --mode 1280x720" in log())
rc, out, err = screen("set", "1920x1080", "DP-2")
check("with-a-name-that-one", True, "--output DP-2 --mode 1920x1080" in log())
check("each-screen-has-its-own-line", "DP-2=1920x1080\nHDMI-A-1=1280x720\n", "".join(conf().splitlines(True)[1:]))
data = json.loads(screen("list")[1])
check("list-two-screens-and-the-one-that-is-off", ["OFF-1", "HDMI-A-1", "DP-2"], [o["name"] for o in data["outputs"]])
check("list-says-which-is-off", [False, True, True], [o["enabled"] for o in data["outputs"]])
rc, out, err = screen("set", "auto", "DP-2")
check("auto-is-the-screens-own", True, "--output DP-2 --mode 2560x1440@60" in log() or "--output DP-2 --mode 2560x1440" in log())


# ---- scale: bigger text and buttons, sharp --------------------------------------------------------------------------
def panel(name="eDP-1", size=(1920, 1080), mm=(310, 174), scale=1.0, enabled=True):
    """a made-up real screen: one size, the width and height in millimetres it says it has, its scale now"""
    return {"name": name, "title": "Laptop screen", "enabled": enabled, "mm": list(mm) if mm else None, "scale": scale,
            "modes": [{"w": size[0], "h": size[1], "hz": 60.0, "preferred": True, "current": True}]}


def scale_now(name="eDP-1"):
    return [o for o in json.load(open(STATE))["outputs"] if o["name"] == name][0].get("scale", 1.0)


def scale_calls():
    return [line for line in log().splitlines() if "--scale" in line]


new_state([panel()])
data = json.loads(screen("list")[1])
laptop = data["outputs"][0]
check("scale-list-says-the-scale-now", 1.0, laptop["scale"])
check("scale-list-recommends-125-for-a-14-inch-full-hd-screen", 1.25, laptop["recommended_scale"])
check("scale-list-says-the-dots-per-inch", 157, laptop["dpi"])
check("scale-list-nothing-chosen", "", laptop["scale_chosen"])
check("scale-list-the-scales-that-a-full-hd-screen-has-room-for", ["1", "1.25", "1.5", "1.75", "2"], laptop["scales"])
for label, shape, wanted in (("13-inch-full-hd", dict(mm=(294, 165)), 1.5),
                             ("15-inch-full-hd", dict(mm=(344, 193)), 1.25),
                             ("24-inch-monitor", dict(mm=(527, 296)), 1.0),
                             ("27-inch-4k", dict(size=(3840, 2160), mm=(597, 336)), 1.25),
                             ("13-inch-4k-gets-no-more-than-triple", dict(size=(3840, 2160), mm=(294, 165)), 3.0),
                             ("16-inch-4k", dict(size=(3840, 2160), mm=(344, 193)), 2.5),
                             ("no-size-known", dict(mm=None), 1.0),
                             ("size-of-zero-is-not-believed", dict(mm=(0, 0)), 1.0),
                             ("a-tiny-size-is-not-believed", dict(mm=(16, 9)), 1.0),
                             ("a-huge-size-is-not-believed", dict(mm=(5000, 2800)), 1.0)):
    new_state([panel(**shape)])
    check("scale-recommended-for-" + label, wanted, json.loads(screen("list")[1])["outputs"][0]["recommended_scale"])
new_state([panel()])
check("scale-a-virtual-pc-is-never-recommended-more", 1.0,
      json.loads(screen("list", PERSONAL_OS_VIRTUAL="yes")[1])["outputs"][0]["recommended_scale"])
# a smaller size on the same screen has fewer dots per inch and needs less
new_state([panel()])
screen("set", "1920x1080")
st = json.load(open(STATE))
st["outputs"][0]["modes"].append({"w": 1280, "h": 720, "hz": 60.0})
json.dump(st, open(STATE, "w"))
screen("set", "1280x720")
check("scale-recommended-follows-the-size-in-use", 1.0, json.loads(screen("list")[1])["outputs"][0]["recommended_scale"])

new_state([panel()])
rc, out, err = screen("scale", "1.5")
check("scale-exit", 0, rc)
check("scale-says", "eDP-1 is now at 150%", out)
check("scale-applied", 1.5, scale_now())
check("scale-asks-the-screen-for-it", ["wlr-randr --output eDP-1 --scale 1.5"], scale_calls())
check("scale-is-kept", "# Made by personal-os-screen: the size and the scale of each screen, as chosen in Settings.\nscale.eDP-1=1.5\n", conf())
check("scale-list-shows-the-choice", "1.5", json.loads(screen("list")[1])["outputs"][0]["scale_chosen"])
rc, out, err = screen("set", "1920x1080")
check("scale-a-size-keeps-the-scale-line", True, "scale.eDP-1=1.5" in conf() and "eDP-1=1920x1080" in conf())
rc, out, err = screen("scale", "2")
check("scale-another-keeps-the-size-line", True, "eDP-1=1920x1080" in conf() and "scale.eDP-1=2" in conf() and "scale.eDP-1=1.5" not in conf())
rc, out, err = screen("reset")
check("scale-reset-of-the-size-keeps-the-scale", True, "scale.eDP-1=2" in conf() and "eDP-1=1920x1080" not in conf())
rc, out, err = screen("scale", "auto")
check("scale-auto-exit", 0, rc)
check("scale-auto-says", "eDP-1 is now at 125% (what suits it)", out)
check("scale-auto-applied", 1.25, scale_now())
check("scale-auto-keeps-no-line", False, "scale." in (conf() or ""))
rc, out, err = screen("scale", "1.25")
check("scale-125-is-kept-as-1.25", "1.25", json.loads(screen("list")[1])["outputs"][0]["scale_chosen"])
rc, out, err = screen("scale", "1.50")
check("scale-1.50-is-1.5", ("1.5", 1.5), (json.loads(screen("list")[1])["outputs"][0]["scale_chosen"], scale_now()))
rc, out, err = screen("scale", "1")
check("scale-100-percent-is-a-choice-too", ("1", 1.0), (json.loads(screen("list")[1])["outputs"][0]["scale_chosen"], scale_now()))
new_state([panel(), panel("HDMI-A-1", mm=(527, 296))])
rc, out, err = screen("scale", "1.75", "HDMI-A-1")
check("scale-with-a-name-that-screen", (True, 1.0, 1.75), ("--output HDMI-A-1 --scale 1.75" in log(), scale_now("eDP-1"), scale_now("HDMI-A-1")))
rc, out, err = screen("scale", "2", "NOPE-1")
check("scale-unknown-screen-exit", 2, rc)
# bad words
new_state([panel()])
for name, args in (("not-a-number", ("scale", "big")), ("between-two-steps", ("scale", "1.3")), ("too-small", ("scale", "0.5")),
                   ("too-big", ("scale", "4")), ("between-2-and-3", ("scale", "2.7")), ("negative", ("scale", "-1")), ("shell-text", ("scale", "1; rm -rf /")),
                   ("no-word", ("scale",)), ("three-words", ("scale", "1.5", "eDP-1", "x")),
                   ("bad-screen-name", ("scale", "1.5", "x; reboot")), ("nan", ("scale", "nan")), ("inf", ("scale", "inf"))):
    rc, out, err = screen(*args)
    check("scale-bad-%s-refused" % name, 2, rc)
check("scale-bad-words-ask-the-screen-for-nothing", [], scale_calls())
check("scale-bad-words-keep-nothing", None, conf())
# a scale that leaves the screen too small is not taken, whatever it asks: nobody is left with a screen that is too big for its own settings
new_state([panel()])
rc, out, err = screen("scale", "3")
check("scale-too-big-for-the-screen-exit", 2, rc)
check("scale-too-big-for-the-screen-says-why", True, "too small to use at 300%" in err and "up to 200%" in err)
check("scale-too-big-for-the-screen-asks-nothing", ([], None), (scale_calls(), conf()))
new_state([panel(size=(1366, 768), mm=(309, 174))])
check("scale-list-a-1366-screen-has-room-for-125-only", ["1", "1.25"], json.loads(screen("list")[1])["outputs"][0]["scales"])
check("scale-1.5-on-a-1366-screen-refused", 2, screen("scale", "1.5")[0])
check("scale-1.25-on-a-1366-screen-taken", 0, screen("scale", "1.25")[0])
new_state([panel(size=(1024, 768), mm=(309, 232))])
check("scale-list-a-1024-screen-has-room-for-100-only", ["1"], json.loads(screen("list")[1])["outputs"][0]["scales"])
check("scale-100-always-fits", 0, screen("scale", "1")[0])
new_state([panel()])
# refused by the screen: nothing is kept
open(STATE + ".refuse-scale", "w").close()
rc, out, err = screen("scale", "1.5")
check("scale-refused-exit", 1, rc)
check("scale-refused-says", True, "did not take the scale 1.5" in err)
check("scale-refused-keeps-nothing", None, conf())
os.unlink(STATE + ".refuse-scale")

# start: what was chosen, else what suits the screen
new_state([panel()])
rc, out, err = screen("start")
check("scale-start-gives-a-real-screen-what-suits-it", (0, 1.25), (rc, scale_now()))
open(LOG, "w").close()
screen("start")
check("scale-start-leaves-a-screen-that-is-right-alone", [], scale_calls())
new_state([panel()])
os.makedirs(os.path.join(HOME, ".config", "personal-os"), exist_ok=True)
open(os.path.join(HOME, ".config", "personal-os", "screen.conf"), "w").write("scale.eDP-1=1\n")
screen("start")
check("scale-start-keeps-what-was-chosen-even-100-percent", (1.0, []), (scale_now(), scale_calls()))
open(os.path.join(HOME, ".config", "personal-os", "screen.conf"), "w").write("scale.eDP-1=2\n")
screen("start")
check("scale-start-puts-the-choice-back", 2.0, scale_now())
new_state([panel()])
open(os.path.join(HOME, ".config", "personal-os", "screen.conf"), "w").write("scale.eDP-1=3\n")
screen("start")
check("scale-start-does-not-take-a-choice-that-leaves-too-little-room", 1.25, scale_now())
new_state([panel()])
open(os.path.join(HOME, ".config", "personal-os", "screen.conf"), "w").write("scale.eDP-1=auto\nscale.eDP-1=1.3\nscale.GONE-3=2\nscale.=2\nscale.eDP-1=2; x\n")
screen("start")
check("scale-start-reads-the-good-lines-only", (1.25, False), (scale_now(), "GONE-3" in log()))
new_state([panel(mm=None)])
screen("start")
check("scale-start-asks-nothing-of-a-screen-of-unknown-size", [], scale_calls())
new_state([panel()])
screen("start", PERSONAL_OS_VIRTUAL="yes")
check("scale-start-asks-nothing-of-a-virtual-pc-without-a-choice", [], scale_calls())
new_state([panel(enabled=False), panel("HDMI-A-1", mm=(344, 193))])
screen("start")
check("scale-start-leaves-a-screen-that-is-off-alone", (1.0, 1.25), (scale_now("eDP-1"), scale_now("HDMI-A-1")))
# a size that was chosen comes first: the scale follows the size that results
new_state([panel()])
st = json.load(open(STATE))
st["outputs"][0]["modes"].append({"w": 1280, "h": 720, "hz": 60.0})
json.dump(st, open(STATE, "w"))
open(os.path.join(HOME, ".config", "personal-os", "screen.conf"), "w").write("eDP-1=1280x720\n")
screen("start")
check("scale-start-follows-the-size-that-was-chosen", (("1280x720", 60.0), 1.0), (current(), scale_now()))
# a scale that the screen will not take is not fatal for the start
new_state([panel()])
open(STATE + ".refuse-scale", "w").close()
rc, out, err = screen("start")
check("scale-start-survives-a-screen-that-refuses", (0, 1.0), (rc, scale_now()))
os.unlink(STATE + ".refuse-scale")


# ---- a virtual PC: a screen that fell back to a small, squarish size is given a roomy wide one -------------------------
def virtual_screen(current_size, sizes, name="VGA-1", enabled=True):
    """one made-up screen: the current size is the preferred one, the others are only offered"""
    modes = []
    for text in sizes:
        w, h = (int(n) for n in text.split("x"))
        mode = {"w": w, "h": h, "hz": 60.0}
        if text == current_size:
            mode["preferred"] = mode["current"] = True
        modes.append(mode)
    return {"name": name, "title": "Virtual screen", "enabled": enabled, "modes": modes}


def started(outputs, conf_text=None, **more):
    new_state(outputs)
    if conf_text is not None:
        os.makedirs(os.path.join(HOME, ".config", "personal-os"), exist_ok=True)
        open(os.path.join(HOME, ".config", "personal-os", "screen.conf"), "w").write(conf_text)
    open(LOG, "w").close()
    return screen("start", **more)


WIDE = ["1920x1080", "1680x1050", "1280x800", "1280x720", "1024x768", "800x600", "640x480"]
for label, now in (("1024x768", "1024x768"), ("800x600", "800x600"), ("640x480", "640x480")):
    rc, out, err = started([virtual_screen(now, WIDE)], PERSONAL_OS_VIRTUAL="yes")
    check("virtual-%s-exit" % label, 0, rc)
    check("virtual-%s-is-given-1920x1080" % label, ("1920x1080", 60.0), current())
    check("virtual-%s-asks-for-a-listed-mode" % label, True, "--output VGA-1 --mode 1920x1080" in log() and "--custom-mode" not in log())
    check("virtual-%s-writes-no-choice" % label, None, conf())
    check("virtual-%s-says-nothing" % label, "", out + err)
# the first look of the same screen in the list: the program says whether the computer is a virtual one
check("list-says-virtual", True, json.loads(screen("list", PERSONAL_OS_VIRTUAL="yes")[1])["virtual"])
check("list-says-not-virtual", False, json.loads(screen("list")[1])["virtual"])
# a real computer's screen is left alone, and the screen is not even asked
rc, out, err = started([virtual_screen("1024x768", WIDE)])
check("real-computer-keeps-its-size", ("1024x768", 60.0), current())
check("real-computer-changes-nothing-on-the-screen", False, "--output" in log())
# 16:9 before 16:10, whatever the size; the most pixels up to 1920x1080
rc, out, err = started([virtual_screen("1024x768", ["1920x1200", "1680x1050", "1440x900", "1280x800", "1024x768"])], PERSONAL_OS_VIRTUAL="yes")
check("virtual-16-10-only-the-biggest-up-to-the-limit", ("1680x1050", 60.0), current())
rc, out, err = started([virtual_screen("1024x768", ["1680x1050", "1280x720", "1024x768"])], PERSONAL_OS_VIRTUAL="yes")
check("virtual-16-9-before-16-10", ("1280x720", 60.0), current())
rc, out, err = started([virtual_screen("800x600", ["2560x1440", "1920x1080", "1600x900", "800x600"])], PERSONAL_OS_VIRTUAL="yes")
check("virtual-never-above-1920x1080", ("1920x1080", 60.0), current())
rc, out, err = started([virtual_screen("800x600", ["2560x1440", "1600x900", "1366x768", "800x600"])], PERSONAL_OS_VIRTUAL="yes")
check("virtual-the-biggest-16-9-that-there-is", ("1600x900", 60.0), current())
# nothing wide to pick, nothing bigger to pick: nothing is done
rc, out, err = started([virtual_screen("800x600", ["1280x1024", "1024x768", "800x600", "640x480"])], PERSONAL_OS_VIRTUAL="yes")
check("virtual-no-wide-size-listed-nothing-done", ("800x600", 60.0), current())
check("virtual-no-wide-size-listed-no-mode-asked", False, "--mode" in log() or "--custom-mode" in log())
rc, out, err = started([virtual_screen("800x600", ["3840x2160", "2560x1440", "800x600"])], PERSONAL_OS_VIRTUAL="yes")
check("virtual-only-sizes-over-the-limit-nothing-done", ("800x600", 60.0), current())
# a screen that is already roomy or already wide, or not squarish, is left alone
for label, now, sizes in (("1280x720", "1280x720", WIDE), ("1366x768", "1366x768", WIDE + ["1366x768"]), ("1920x1080", "1920x1080", WIDE),
                          ("1280x1024", "1280x1024", WIDE + ["1280x1024"]), ("1024x576-wide-but-small", "1024x576", WIDE + ["1024x576"]),
                          ("2560x1440", "2560x1440", WIDE + ["2560x1440"])):
    started([virtual_screen(now, sizes)], PERSONAL_OS_VIRTUAL="yes")
    check("virtual-%s-left-alone" % label, (now, 60.0), current())
    check("virtual-%s-asks-no-mode" % label, False, "--mode" in log() or "--custom-mode" in log())
# a size that was chosen is the one that is used; "auto" is a choice too, and it is not made roomy
rc, out, err = started([virtual_screen("1024x768", WIDE)], "VGA-1=800x600\n", PERSONAL_OS_VIRTUAL="yes")
check("virtual-the-chosen-size-comes-first", ("800x600", 60.0), current())
rc, out, err = started([virtual_screen("1024x768", WIDE)], "VGA-1=auto\n", PERSONAL_OS_VIRTUAL="yes")
check("virtual-auto-chosen-is-the-screens-own", ("1024x768", 60.0), current())
# two screens: each on its own; one that is off is not touched; a choice for one leaves the other to the automatic pick
rc, out, err = started([virtual_screen("1024x768", WIDE, "VGA-1"), virtual_screen("800x600", WIDE, "VGA-2", enabled=False),
                        virtual_screen("800x600", WIDE, "VGA-3")], "VGA-1=1280x720\n", PERSONAL_OS_VIRTUAL="yes")
data = {o["name"]: [m for m in o["modes"] if m.get("current")] for o in json.load(open(STATE))["outputs"]}
check("virtual-two-screens-the-chosen-one", [(1280, 720)], [(m["w"], m["h"]) for m in data["VGA-1"]])
check("virtual-two-screens-the-one-that-is-off-is-not-touched", [(800, 600)], [(m["w"], m["h"]) for m in data["VGA-2"]])
check("virtual-two-screens-the-other-one-is-picked", [(1920, 1080)], [(m["w"], m["h"]) for m in data["VGA-3"]])
# the screen does not take it: nothing is said, nothing is kept, the size stays
new_state([virtual_screen("1024x768", WIDE)])
st = json.load(open(STATE))
json.dump(st, open(STATE, "w"))
fussy = os.path.join(BIN, "wlr-randr-fussy")
with open(fussy, "w") as handle:
    handle.write("#!/bin/sh\nif [ \"$#\" -gt 0 ]; then echo 'failed to apply the mode' >&2; exit 1; fi\nexec " + os.path.join(BIN, "wlr-randr") + "\n")
os.chmod(fussy, 0o755)
rc, out, err = screen("start", PERSONAL_OS_VIRTUAL="yes", PERSONAL_OS_RANDR=fussy)
check("virtual-screen-refuses-exit", 0, rc)
check("virtual-screen-refuses-size-stays", ("1024x768", 60.0), current())
check("virtual-screen-refuses-nothing-kept", None, conf())
# a screen that takes only small sizes (a virtual PC with little video memory): the sizes are tried from the best
# down, and the first one that is taken stays
small = os.path.join(BIN, "wlr-randr-small")
with open(small, "w") as handle:
    handle.write(r"""#!/usr/bin/python3
import os, subprocess, sys
args = sys.argv[1:]
limit = int(os.environ.get("FAKE_AREA_LIMIT", "0"))
if "--mode" in args:
    word = args[args.index("--mode") + 1]
    w, h = (int(n) for n in word.partition("@")[0].split("x"))
    with open(os.environ["FAKE_LOG"] + ".tries", "a") as tries:
        tries.write("%dx%d\n" % (w, h))
    if w * h > limit:
        print("failed to apply the mode", file=sys.stderr)
        sys.exit(1)
sys.exit(subprocess.run([os.path.join(os.path.dirname(os.path.abspath(__file__)), "wlr-randr")] + args).returncode)
""")
os.chmod(small, 0o755)


def small_start(now, sizes, limit, command="start", conf_text=None):
    new_state([virtual_screen(now, sizes)])
    if os.path.exists(LOG + ".tries"):
        os.unlink(LOG + ".tries")
    if conf_text is not None:
        os.makedirs(os.path.join(HOME, ".config", "personal-os"), exist_ok=True)
        open(os.path.join(HOME, ".config", "personal-os", "screen.conf"), "w").write(conf_text)
    result = screen(command, PERSONAL_OS_VIRTUAL="yes", PERSONAL_OS_RANDR=small, FAKE_AREA_LIMIT=str(limit))
    try:
        tries = open(LOG + ".tries").read().split()
    except OSError:
        tries = []
    return result, tries


SMALLER = ["1920x1080", "1600x900", "1366x768", "1280x720", "848x480", "1024x768", "800x600"]
(rc, out, err), tries = small_start("1024x768", SMALLER, 500000)
check("virtual-small-screen-exit", 0, rc)
check("virtual-small-screen-tries-from-the-best-down", ["1920x1080", "1600x900", "1366x768", "1280x720", "848x480"], tries)
check("virtual-small-screen-keeps-the-first-that-is-taken", ("848x480", 60.0), current())
check("virtual-small-screen-says-nothing", "", out + err)
check("virtual-small-screen-writes-no-choice", None, conf())
(rc, out, err), tries = small_start("1024x768", SMALLER, 1000000)
check("virtual-medium-screen-stops-at-the-first-that-is-taken", ["1920x1080", "1600x900", "1366x768", "1280x720"], tries)
check("virtual-medium-screen-size", ("1280x720", 60.0), current())
(rc, out, err), tries = small_start("1024x768", SMALLER, 100)
check("virtual-no-size-taken-exit", 0, rc)
check("virtual-no-size-taken-tried-them-all", ["1920x1080", "1600x900", "1366x768", "1280x720", "848x480"], tries)
check("virtual-no-size-taken-stays", ("1024x768", 60.0), current())
# no more than six are tried
MANY = ["1920x1080", "1600x900", "1440x810", "1366x768", "1280x720", "1152x648", "1024x576", "960x540", "848x480", "1024x768"]
(rc, out, err), tries = small_start("1024x768", MANY, 100)
check("virtual-no-more-than-six-are-tried", ["1920x1080", "1600x900", "1440x810", "1366x768", "1280x720", "1152x648"], tries)
# a wide size with fewer than half the pixels of the squarish one is no help; one with a little over half is
(rc, out, err), tries = small_start("1024x768", ["640x360", "800x450", "1024x768"], 10000000)
check("virtual-too-small-wide-sizes-are-not-tried", [], tries)
check("virtual-too-small-wide-sizes-stay", ("1024x768", 60.0), current())
(rc, out, err), tries = small_start("1024x768", ["640x360", "848x480", "1024x768"], 10000000)
check("virtual-a-little-over-half-is-tried", ["848x480"], tries)
check("virtual-a-little-over-half-is-taken", ("848x480", 60.0), current())
# a smaller wide size than the squarish one is a better picture (right shape) when nothing bigger is taken
(rc, out, err), tries = small_start("800x600", ["1920x1080", "848x480", "800x600"], 450000)
check("virtual-a-smaller-wide-size-after-the-bigger-ones-are-refused", ["1920x1080", "848x480"], tries)
check("virtual-a-smaller-wide-size-is-kept", ("848x480", 60.0), current())
# 16:9 sizes all come before the 16:10 ones, bigger as they may be; the 16:10 ones are the second choice
(rc, out, err), tries = small_start("1024x768", ["1680x1050", "1280x800", "1280x720", "848x480", "1024x768"], 500000)
check("virtual-16-9-before-16-10-when-refused", ["1280x720", "848x480"], tries)
(rc, out, err), tries = small_start("1024x768", ["1680x1050", "1440x900", "1280x800", "1024x768"], 1100000)
check("virtual-16-10-from-the-best-down", ["1680x1050", "1440x900", "1280x800"], tries)
check("virtual-16-10-size", ("1280x800", 60.0), current())
# "the screen's own size" in a virtual PC goes through the same search
(rc, out, err), tries = small_start("1024x768", SMALLER, 500000, command="reset", conf_text="VGA-1=1280x720\n")
check("virtual-reset-small-screen-exit", 0, rc)
check("virtual-reset-small-screen-size", ("848x480", 60.0), current())
check("virtual-reset-small-screen-forgets-the-choice", False, "VGA-1" in (conf() or ""))
# the desktop does not answer: the same word as before, and nothing else
new_state([virtual_screen("1024x768", WIDE)])
open(STATE + ".down", "w").close()
rc, out, err = screen("start", PERSONAL_OS_VIRTUAL="yes")
check("virtual-no-desktop-exit", 3, rc)
# "the screen's own size" in a virtual PC is the roomy one (the desktop does the same when it starts)
new_state([virtual_screen("1024x768", WIDE)])
screen("set", "1280x720")
check("virtual-reset-setup-chosen", ("1280x720", 60.0), current())
rc, out, err = screen("reset", PERSONAL_OS_VIRTUAL="yes")
check("virtual-reset-exit", 0, rc)
check("virtual-reset-gives-the-roomy-size", ("1920x1080", 60.0), current())
check("virtual-reset-forgets-the-choice", False, "VGA-1" in (conf() or ""))
check("virtual-reset-says-the-same", "the screen's own size is back", out)
new_state([virtual_screen("1024x768", WIDE)])
screen("set", "1280x720")
rc, out, err = screen("reset")
check("real-reset-gives-the-screens-own-size", ("1024x768", 60.0), current())
# the way a computer says that it is a virtual one (this computer's own answer is not used when a check says it)
for word, expected in (("yes", True), ("no", False)):
    check("virtual-word-%s" % word, expected, json.loads(screen("list", PERSONAL_OS_VIRTUAL=word)[1])["virtual"])


# ---- follow: the screen of a virtual PC takes the size of the window that shows it ---------------------------------------
# The kernel's list of sizes of a screen is made-up here (a folder like /sys/class/drm, with the size that the kernel
# recommends first); the program looks at it again every 0.2 seconds, instead of waiting for the kernel's messages.
import importlib.machinery
import importlib.util

DRM = os.path.join(TMP, "drm")
os.environ["PERSONAL_OS_DRM_DIR"] = DRM
_loader = importlib.machinery.SourceFileLoader("personal_os_screen", PROGRAM)
_spec = importlib.util.spec_from_loader("personal_os_screen", _loader)
module = importlib.util.module_from_spec(_spec)
_loader.exec_module(module)


def kernel_says(name, first, others=("1280x800", "1024x768", "800x600")):
    folder = os.path.join(DRM, "card0-" + name)
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "modes.new"), "w") as handle:
        handle.write("\n".join([first] + list(others)) + "\n")
    os.replace(os.path.join(folder, "modes.new"), os.path.join(folder, "modes"))


def safe_current():
    try:
        return current()
    except (ValueError, OSError):
        return None


def asked_for_a_size():
    return sum(1 for line in log().splitlines() if "--mode" in line or "--custom-mode" in line)


def follower(poll="0.2", **more):
    settings = {"PERSONAL_OS_VIRTUAL": "yes", "PERSONAL_OS_DRM_DIR": DRM}
    if poll:
        settings["PERSONAL_OS_SCREEN_POLL"] = poll
    settings.update(more)
    return subprocess.Popen([sys.executable, PROGRAM, "follow"], env=env(**settings), stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True)


def stop(process):
    if process.poll() is None:
        process.terminate()
    try:
        process.communicate(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.communicate()


def lists():
    """how often the screens were listed (wlr-randr with no word after it)"""
    return sum(1 for line in log().splitlines() if line.strip() == "wlr-randr")


def listed_twice():
    return lists() >= 2


# what the kernel's own messages are read as, and what the kernel's list of sizes is read as
screen_change = b"change@/devices/pci0000:00/0000:00:02.0/drm/card0\0ACTION=change\0DEVPATH=/devices/pci0000:00/0000:00:02.0/drm/card0\0SUBSYSTEM=drm\0HOTPLUG=1\0SEQNUM=77\0"
check("follow-a-screen-change-is-one", True, module.drm_event(screen_change))
check("follow-a-new-screen-is-one", True, module.drm_event(b"add@/x/drm/card0-Virtual-1\0ACTION=add\0SUBSYSTEM=drm\0"))
check("follow-a-disk-is-not", False, module.drm_event(b"change@/devices/x/block/sda\0ACTION=change\0SUBSYSTEM=block\0"))
check("follow-a-screen-that-goes-is-not", False, module.drm_event(b"remove@/x/drm/card0-Virtual-1\0ACTION=remove\0SUBSYSTEM=drm\0"))
check("follow-no-message-is-not-one", False, module.drm_event(b""))
check("follow-no-kernel-list-says-nothing", "", module.kernel_size("NOT-THERE-1"))
kernel_says("VGA-1", "1752x902")
check("follow-the-first-size-of-the-kernel", "1752x902", module.kernel_size("VGA-1"))
kernel_says("VGA-1", "1920x1080i")
check("follow-a-size-with-a-letter-after-it", "1920x1080", module.kernel_size("VGA-1"))
kernel_says("VGA-1", "wide")
check("follow-rubbish-says-nothing", "", module.kernel_size("VGA-1"))
kernel_says("VGA-1", "99999x99999")
check("follow-a-size-over-the-limit-says-nothing", "", module.kernel_size("VGA-1"))
check("follow-a-name-with-glob-characters-says-nothing", "", module.kernel_size("[a-z]*"))
check("follow-the-screens-own-size-without-a-recommendation", "", module.preferred_size({"modes": [{"size": "800x600", "preferred": False}]}))

# not a virtual PC: nothing is done, and the screen is not even asked
new_state()
rc, out, err = screen("follow")
check("follow-real-computer-exit", 0, rc)
check("follow-real-computer-asks-nothing", "", log())
# a virtual PC and no desktop to follow
new_state([virtual_screen("1024x768", WIDE)])
open(STATE + ".down", "w").close()
rc, out, err = screen("follow", PERSONAL_OS_VIRTUAL="yes", PERSONAL_OS_SCREEN_POLL="0.2")
check("follow-no-desktop-ends-at-once", 0, rc)
# it stops by itself after the number of looks that a check asks for
new_state([virtual_screen("1024x768", WIDE)])
kernel_says("VGA-1", "1024x768")
rc, out, err = screen("follow", PERSONAL_OS_VIRTUAL="yes", PERSONAL_OS_SCREEN_POLL="0.1", PERSONAL_OS_SCREEN_FOLLOW_STEPS="3")
check("follow-stops-after-the-looks-asked-for", 0, rc)
check("follow-looked-once-at-the-start-and-three-times-after", 4, lists())
check("follow-nothing-changed-nothing-was-asked", 0, asked_for_a_size())

# the window is made bigger, smaller, and back to a size that the screen lists
new_state([virtual_screen("1024x768", WIDE)])
kernel_says("VGA-1", "1024x768")
process = follower()
check("follow-the-first-look-changes-nothing", True, wait_for(listed_twice) and asked_for_a_size() == 0)
kernel_says("VGA-1", "1752x902")
check("follow-a-bigger-window-gives-its-size", True, wait_for(lambda: safe_current() == ("1752x902", 60.0)))
check("follow-a-size-the-screen-does-not-list-is-asked-for-as-it-is", True, "--output VGA-1 --custom-mode 1752x902" in log())
check("follow-writes-no-choice", None, conf())
kernel_says("VGA-1", "1280x720")
check("follow-a-smaller-window-gives-its-size", True, wait_for(lambda: safe_current() == ("1280x720", 60.0)))
check("follow-a-listed-size-is-asked-for-as-a-listed-one", True, "--output VGA-1 --mode 1280x720" in log())
before = asked_for_a_size()
kernel_says("VGA-1", "1280x720")
time.sleep(1.0)
check("follow-the-same-size-again-asks-nothing", before, asked_for_a_size())
check("follow-keeps-running", True, process.poll() is None)
stop(process)

# a window size that the kernel knew only after the compositor found the screen is taken at the first look
new_state([virtual_screen("1024x768", WIDE)])
kernel_says("VGA-1", "1752x902")
process = follower()
check("follow-a-newer-window-size-is-taken-at-the-first-look", True, wait_for(lambda: safe_current() == ("1752x902", 60.0)))
stop(process)
# the same when the screen of the first look is a roomy one that "start" gave it: the kernel's own list does not say a new size
new_state([virtual_screen("1024x768", WIDE)])
kernel_says("VGA-1", "1024x768")
screen("start", PERSONAL_OS_VIRTUAL="yes")
check("follow-start-gave-a-roomy-size", ("1920x1080", 60.0), safe_current())
process = follower()
wait_for(listed_twice)
time.sleep(1.0)
check("follow-leaves-the-roomy-size-of-start-alone", ("1920x1080", 60.0), safe_current())
stop(process)

# a size that was chosen in Settings stays; "auto" follows
new_state([virtual_screen("1024x768", WIDE)], )
os.makedirs(os.path.join(HOME, ".config", "personal-os"), exist_ok=True)
open(os.path.join(HOME, ".config", "personal-os", "screen.conf"), "w").write("VGA-1=1280x720\n")
kernel_says("VGA-1", "1024x768")
process = follower()
wait_for(listed_twice)
kernel_says("VGA-1", "1752x902")
time.sleep(1.5)
check("follow-a-chosen-size-stays", ("1024x768", 60.0), safe_current())
check("follow-a-chosen-size-asks-for-no-size", 0, asked_for_a_size())
stop(process)
new_state([virtual_screen("1024x768", WIDE)])
os.makedirs(os.path.join(HOME, ".config", "personal-os"), exist_ok=True)
open(os.path.join(HOME, ".config", "personal-os", "screen.conf"), "w").write("VGA-1=auto\n")
kernel_says("VGA-1", "1024x768")
process = follower()
wait_for(listed_twice)
kernel_says("VGA-1", "1752x902")
check("follow-auto-follows", True, wait_for(lambda: safe_current() == ("1752x902", 60.0)))
stop(process)

# a size that is being tried is not touched; when it is kept or taken back, the change is looked at again
new_state([virtual_screen("1024x768", WIDE)])
kernel_says("VGA-1", "1024x768")
pending_note = os.path.join(RUN, "personal-os-screen-%d.pending" % os.getuid())
process = follower()
wait_for(listed_twice)
open(pending_note, "w").write("{}")
kernel_says("VGA-1", "1752x902")
time.sleep(1.2)
check("follow-leaves-a-size-that-is-tried-alone", ("1024x768", 60.0), safe_current())
os.unlink(pending_note)
check("follow-takes-the-change-up-when-nothing-is-tried-any-more", True, wait_for(lambda: safe_current() == ("1752x902", 60.0)))
stop(process)

# a screen that does not take the size: no storm of tries, and the next change is followed
new_state([virtual_screen("1024x768", WIDE)])
kernel_says("VGA-1", "1024x768")
open(STATE + ".refuse-custom", "w").close()
process = follower()
wait_for(listed_twice)
kernel_says("VGA-1", "1752x902")
wait_for(lambda: asked_for_a_size() >= 1)
time.sleep(1.5)
check("follow-a-refused-size-is-asked-for-once", 1, asked_for_a_size())
check("follow-a-refused-size-leaves-the-screen-as-it-was", ("1024x768", 60.0), safe_current())
check("follow-a-refused-size-keeps-running", True, process.poll() is None)
os.unlink(STATE + ".refuse-custom")
kernel_says("VGA-1", "1600x900")
check("follow-the-next-change-is-followed", True, wait_for(lambda: safe_current() == ("1600x900", 60.0)))
stop(process)

# two screens: each one follows its own size, one that is off is left alone
new_state([virtual_screen("1024x768", WIDE, "VGA-1"), virtual_screen("800x600", WIDE, "VGA-2", enabled=False),
           virtual_screen("1024x768", WIDE, "VGA-3")])
kernel_says("VGA-1", "1024x768")
kernel_says("VGA-2", "800x600")
kernel_says("VGA-3", "1024x768")
process = follower()
wait_for(listed_twice)
kernel_says("VGA-1", "1752x902")
kernel_says("VGA-2", "1000x700")
wait_for(lambda: "--output VGA-1 --custom-mode 1752x902" in log())
time.sleep(0.6)
modes_now = {o["name"]: [(m["w"], m["h"]) for m in o["modes"] if m.get("current")] for o in json.load(open(STATE))["outputs"]}
check("follow-two-screens-the-one-that-changed", [(1752, 902)], modes_now["VGA-1"])
check("follow-two-screens-the-one-that-is-off-is-left-alone", [(800, 600)], modes_now["VGA-2"])
check("follow-two-screens-the-one-that-did-not-change", [(1024, 768)], modes_now["VGA-3"])
stop(process)

# only one at a time
new_state([virtual_screen("1024x768", WIDE)])
kernel_says("VGA-1", "1024x768")
process = follower()
wait_for(listed_twice)
second = subprocess.run([sys.executable, PROGRAM, "follow"], env=env(PERSONAL_OS_VIRTUAL="yes", PERSONAL_OS_DRM_DIR=DRM, PERSONAL_OS_SCREEN_POLL="0.2"),
                        capture_output=True, text=True, timeout=10)
check("follow-a-second-one-ends-at-once", 0, second.returncode)
check("follow-the-first-one-is-still-there", True, process.poll() is None)
stop(process)

# it ends by itself when the desktop is gone
new_state([virtual_screen("1024x768", WIDE)])
kernel_says("VGA-1", "1024x768")
socket_path = os.path.join(RUN, "wayland-test")
open(socket_path, "w").close()
process = follower(WAYLAND_DISPLAY="wayland-test")
wait_for(listed_twice)
check("follow-stays-while-the-desktop-is-there", True, process.poll() is None)
os.unlink(socket_path)
check("follow-ends-when-the-desktop-is-gone", True, wait_for(lambda: process.poll() is not None, 10))
check("follow-ends-in-peace", 0, process.returncode)
stop(process)

# with the kernel's messages (no polling): the program waits and asks nothing of the screen until the kernel says something
if module.open_kernel_messages() is None:
    print("ok follow-waits-for-the-kernel-skipped (this computer gives no messages of the kernel)")
else:
    new_state([virtual_screen("1024x768", WIDE)])
    kernel_says("VGA-1", "1024x768")
    process = follower(poll="")
    wait_for(lambda: lists() >= 1)
    time.sleep(2.6)
    check("follow-waits-for-the-kernel-and-does-not-poll", 1, lists())
    check("follow-waits-in-peace", True, process.poll() is None)
    stop(process)


# ---- the graphics ability: VirtualBox sends the size of its window only to a system that has said it can use it ----------
# The request that says it is made on a device that only a VirtualBox virtual PC has, so these checks put a stand-in
# for the kernel's answer in its place and look at what was asked.
NO_DEVICE = os.path.join(TMP, "no-vbox-device")
device = os.path.join(TMP, "vboxuser")
open(device, "w").close()


class Recorder:
    """stands in for the request on the device: writes down what was asked (and how many screens had been looked at by
    then), and fails with the errors it was given, one for each request, 0 for none"""

    def __init__(self, *errors):
        self.calls, self.looked, self.errors = [], [], list(errors)

    def __call__(self, handle, request, argument):
        self.calls.append((handle, request, bytes(argument)))
        self.looked.append(lists())
        if self.errors:
            code = self.errors.pop(0)
            if code:
                raise OSError(code, os.strerror(code))
        return 0


def is_open(handle):
    try:
        os.fstat(handle)
    except OSError:
        return False
    return True


ioctl = Recorder()
ability = module.Ability(device, ioctl)
check("ability-is-not-asked-for-before-it-is-asked", ("new", 0), (ability.state, len(ioctl.calls)))
check("ability-asked-is-held", "held", ability.ask())
handle, request, payload = ioctl.calls[0]
check("ability-asks-the-kernel-once", 1, len(ioctl.calls))
check("ability-request-number-is-the-kernels", 0xC024560D, request)
check("ability-request-is-36-bytes", 36, len(payload))
# size in, version, kind, answer, size of the answer, nothing; then flags 0, the ability to take (graphics, 4), nothing to give up
check("ability-request-says-graphics-and-nothing-else", (36, 0x10001, 0, 0, 24, 0, 0, 4, 0), struct.unpack("=9I", payload))
check("ability-keeps-the-device-open", True, is_open(handle))
check("ability-held-asks-nothing-more", ("held", 1), (ability.ask(), len(ioctl.calls)))
ability.close()
check("ability-closed-gives-the-device-up", (False, "new"), (is_open(handle), ability.state))

ioctl = Recorder()
ability = module.Ability(NO_DEVICE, ioctl)
check("ability-no-device-is-none", "none", ability.ask())
check("ability-no-device-asks-nothing", [], ioctl.calls)
check("ability-no-device-is-not-tried-again", "none", ability.ask())

# a device that this account may not use (yet): it is tried again later
real_open = os.open


def refused(path, flags, *more):
    raise PermissionError(errno.EACCES, os.strerror(errno.EACCES))


os.open = refused
try:
    ability = module.Ability(device, Recorder())
    check("ability-device-not-allowed-waits", "waiting", ability.ask())
finally:
    os.open = real_open
ioctl = Recorder()
ability.ioctl = ioctl
check("ability-allowed-later-is-held", ("held", 1), (ability.ask(), len(ioctl.calls)))
ability.close()

# somebody else holds it: the device is given back at once, and the ability is asked for again later
ioctl = Recorder(errno.EBUSY, errno.EBUSY, 0)
ability = module.Ability(device, ioctl)
check("ability-busy-waits", ("waiting", None), (ability.ask(), ability.handle))
check("ability-busy-leaves-no-device-open", False, is_open(ioctl.calls[0][0]))
check("ability-busy-asks-again", "waiting", ability.ask())
check("ability-busy-then-free-is-held", "held", ability.ask())
check("ability-busy-was-asked-three-times", 3, len(ioctl.calls))
ability.close()

# a kernel that does not know the request, or a device that is not the one: never again
for code in (errno.ENOTTY, errno.EINVAL):
    ioctl = Recorder(code)
    ability = module.Ability(device, ioctl)
    check("ability-%s-is-none" % errno.errorcode[code], ("none", False), (ability.ask(), is_open(ioctl.calls[0][0])))
    check("ability-%s-is-not-asked-again" % errno.errorcode[code], ("none", 1), (ability.ask(), len(ioctl.calls)))


def follow_here(ioctl, steps="3", where=None, virtual="yes"):
    """the follower, run inside this process for a few looks, with the answers of the kernel made up -> its exit status"""
    settings = {"PERSONAL_OS_VIRTUAL": virtual, "XDG_RUNTIME_DIR": RUN, "XDG_CONFIG_HOME": os.path.join(HOME, ".config"),
                "PERSONAL_OS_SCREEN_POLL": "0.1", "PERSONAL_OS_SCREEN_FOLLOW_STEPS": steps, "FAKE_STATE": STATE, "FAKE_LOG": LOG}
    before = {name: os.environ.get(name) for name in settings}
    saved = (module.VBOX_DEVICE, module.RANDR, module.fcntl.ioctl)
    os.environ.update(settings)
    module.VBOX_DEVICE, module.RANDR, module.fcntl.ioctl = where or device, os.path.join(BIN, "wlr-randr"), ioctl
    try:
        return module.cmd_follow()
    finally:
        module.VBOX_DEVICE, module.RANDR, module.fcntl.ioctl = saved
        for name, value in before.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


new_state([virtual_screen("1024x768", WIDE)])
kernel_says("VGA-1", "1024x768")
open(LOG, "w").close()
ioctl = Recorder()
check("follow-asks-exit", 0, follow_here(ioctl))
check("follow-asks-for-the-ability-once", 1, len(ioctl.calls))
check("follow-asks-before-it-looks-at-the-screens", [0], ioctl.looked)
check("follow-looked-at-the-screens-after-asking", True, lists() >= 2)
check("follow-gives-the-ability-up-when-it-ends", False, is_open(ioctl.calls[0][0]))

open(LOG, "w").close()
ioctl = Recorder(errno.EBUSY, errno.EBUSY, 0)
follow_here(ioctl, steps="5")
check("follow-asks-again-while-somebody-else-holds-it-and-stops-asking-when-it-has-it", 3, len(ioctl.calls))
check("follow-busy-looked-at-the-screens-in-the-meantime", True, lists() >= 4)
check("follow-busy-gives-the-device-up-in-the-end", False, is_open(ioctl.calls[-1][0]))

ioctl = Recorder(errno.ENOTTY)
follow_here(ioctl, steps="4")
check("follow-a-kernel-that-says-no-is-asked-once", 1, len(ioctl.calls))

ioctl = Recorder()
follow_here(ioctl, where=NO_DEVICE)
check("follow-no-device-asks-nothing", [], ioctl.calls)
ioctl = Recorder()
check("follow-real-computer-asks-nothing-of-the-device-exit", 0, follow_here(ioctl, virtual="no"))
check("follow-real-computer-asks-nothing-of-the-device", [], ioctl.calls)

# by hand, with PERSONAL_OS_SCREEN_VERBOSE=1, it says what came of the request
new_state([virtual_screen("1024x768", WIDE)])
kernel_says("VGA-1", "1024x768")
rc, out, err = screen("follow", PERSONAL_OS_VIRTUAL="yes", PERSONAL_OS_DRM_DIR=DRM, PERSONAL_OS_SCREEN_POLL="0.1", PERSONAL_OS_SCREEN_FOLLOW_STEPS="1",
                      PERSONAL_OS_VBOX_DEVICE=NO_DEVICE, PERSONAL_OS_SCREEN_VERBOSE="1")
check("follow-says-there-is-no-device", True, rc == 0 and "personal-os-screen: the virtual PC's device " in err and "No such file" in err)
rc, out, err = screen("follow", PERSONAL_OS_VIRTUAL="yes", PERSONAL_OS_DRM_DIR=DRM, PERSONAL_OS_SCREEN_POLL="0.1", PERSONAL_OS_SCREEN_FOLLOW_STEPS="1",
                      PERSONAL_OS_VBOX_DEVICE=device, PERSONAL_OS_SCREEN_VERBOSE="1")
check("follow-says-the-kernel-did-not-give-it", True, rc == 0 and "the graphics ability was not given" in err)
rc, out, err = screen("follow", PERSONAL_OS_VIRTUAL="yes", PERSONAL_OS_DRM_DIR=DRM, PERSONAL_OS_SCREEN_POLL="0.1", PERSONAL_OS_SCREEN_FOLLOW_STEPS="1",
                      PERSONAL_OS_VBOX_DEVICE=NO_DEVICE)
check("follow-says-nothing-when-nobody-asked-it-to", ("", 0), (err, rc))


# ---- video memory: a screen of a virtual card is never bigger than the card holds ----------------------------------------
def card(driver="vboxvideo", megabytes=8, resource=None):
    """a made-up graphics card for the screens: its driver, and the size of its first address range (its video memory)"""
    folder = os.path.join(DRM, "card0", "device")
    shutil.rmtree(os.path.join(DRM, "card0"), ignore_errors=True)
    os.makedirs(folder)
    os.symlink("../../../bus/pci/drivers/" + driver, os.path.join(folder, "driver"))
    start = 0xE0000000
    if resource is None:
        resource = ("0x%016x 0x%016x 0x000000000014220c\n0x0000000000000000 0x0000000000000000 0x0000000000000000\n"
                    % (start, start + megabytes * 1024 * 1024 - 1))
    with open(os.path.join(folder, "resource"), "w") as handle:
        handle.write(resource)


kernel_says("VGA-1", "1024x768")
# (video memory - 1 MB) / 16 bytes: four pictures of the whole screen, four bytes to a point
for megabytes, pixels in ((8, 458752), (16, 983040), (32, 2031616), (64, 4128768), (128, 8323072)):
    card("vboxvideo", megabytes)
    check("video-%d-mb-holds-%d-points" % (megabytes, pixels), pixels, module.video_pixels("VGA-1"))
card("bochs-drm", 8)
check("video-another-card-has-no-limit", 0, module.video_pixels("VGA-1"))
card("virtio_gpu", 8)
check("video-a-card-of-the-host-has-no-limit", 0, module.video_pixels("VGA-1"))
card("vboxvideo", 8, resource="")
check("video-an-empty-list-of-ranges-has-no-limit", 0, module.video_pixels("VGA-1"))
card("vboxvideo", 8, resource="rubbish\n")
check("video-rubbish-for-ranges-has-no-limit", 0, module.video_pixels("VGA-1"))
card("vboxvideo", 8, resource="0x0000000000000000 0x0000000000000000 0x0\n")
check("video-no-memory-in-the-first-range-has-no-limit", 0, module.video_pixels("VGA-1"))
card("vboxvideo", 8)
check("video-a-screen-that-is-not-there-has-no-limit", 0, module.video_pixels("VGA-9"))
check("video-a-name-with-glob-characters-has-no-limit", 0, module.video_pixels("[A-Z]*"))
shutil.rmtree(os.path.join(DRM, "card0"))
check("video-no-card-files-has-no-limit", 0, module.video_pixels("VGA-1"))

# the biggest size of the same shape that fits
card("vboxvideo", 8)
check("video-8-mb-takes-1920x1080-down-to", (896, 504), module.fit_video("VGA-1", 1920, 1080))
check("video-8-mb-takes-1024x768-down-to", (776, 582), module.fit_video("VGA-1", 1024, 768))
check("video-8-mb-leaves-what-fits-alone", (800, 450), module.fit_video("VGA-1", 800, 450))
check("video-8-mb-leaves-exactly-what-fits-alone", (896, 512), module.fit_video("VGA-1", 896, 512))
card("vboxvideo", 16)
check("video-16-mb-takes-1920x1080-down-to", (1320, 742), module.fit_video("VGA-1", 1920, 1080))
card("vboxvideo", 64)
check("video-64-mb-leaves-2048x1130-alone", (2048, 1130), module.fit_video("VGA-1", 2048, 1130))
check("video-64-mb-takes-3840x2160-down-to", (2704, 1520), module.fit_video("VGA-1", 3840, 2160))
card("bochs-drm", 8)
check("video-no-limit-leaves-1920x1080-alone", (1920, 1080), module.fit_video("VGA-1", 1920, 1080))
wrong = []
for megabytes in (4, 8, 16, 32, 64):
    card("vboxvideo", megabytes)
    most = module.video_pixels("VGA-1")
    for width in range(640, 4097, 64):
        for shape in (16 / 9, 16 / 10, 4 / 3, 21 / 9, 3 / 2):
            height = int(round(width / shape))
            got = module.fit_video("VGA-1", width, height)
            ok = got[0] * got[1] <= most or got[0] <= 320
            ok = ok and (got == (width, height) or got[0] % 8 == 0)
            ok = ok and got[0] <= width and got[1] <= height and abs((got[0] / got[1]) / (width / height) - 1) < 0.02
            if not ok:
                wrong.append((megabytes, width, height, got))
check("video-every-fitted-size-fits-and-keeps-its-shape", [], wrong[:5])


# the follower gives the screen the fitted size, and not the one that the kernel recommends
def one_screen_follows(kernel_size_text, expected, listed_as_such, megabytes=8, driver="vboxvideo", chosen=None):
    card(driver, megabytes)
    new_state([virtual_screen("1024x768", WIDE)])
    kernel_says("VGA-1", "1024x768")
    if chosen is None:
        if os.path.exists(os.path.join(HOME, ".config", "personal-os", "screen.conf")):
            os.unlink(os.path.join(HOME, ".config", "personal-os", "screen.conf"))
    else:
        os.makedirs(os.path.join(HOME, ".config", "personal-os"), exist_ok=True)
        open(os.path.join(HOME, ".config", "personal-os", "screen.conf"), "w").write(chosen)
    open(LOG, "w").close()
    process = follower()
    wait_for(listed_twice)
    kernel_says("VGA-1", kernel_size_text)
    reached = wait_for(lambda: safe_current() == expected)
    time.sleep(0.6)
    now, asked = safe_current(), log()
    stop(process)
    return reached, now, asked


reached, now, asked = one_screen_follows("1920x1080", ("896x504", 60.0), False, megabytes=8)
check("video-8-mb-follow-gives-the-fitted-size", True, reached)
check("video-8-mb-follow-asks-for-it-as-a-size-the-screen-does-not-list", True, "--custom-mode 896x504" in asked)
check("video-8-mb-follow-never-asks-for-the-size-that-does-not-fit", False, "1920x1080" in asked)
reached, now, asked = one_screen_follows("1920x1080", ("1920x1080", 60.0), True, megabytes=64)
check("video-64-mb-follow-gives-the-size-of-the-window", True, reached)
check("video-64-mb-follow-asks-for-it-as-a-listed-size", True, "--mode 1920x1080" in asked)
reached, now, asked = one_screen_follows("1920x1080", ("1920x1080", 60.0), True, megabytes=8, driver="bochs-drm")
check("video-another-card-follow-gives-the-size-of-the-window", True, reached)
reached, now, asked = one_screen_follows("1920x1080", ("1024x768", 60.0), False, megabytes=8, chosen="VGA-1=1024x768\n")
check("video-a-chosen-size-is-not-touched", ("1024x768", 60.0), now)
check("video-a-chosen-size-asks-for-no-size", 0, sum(1 for line in asked.splitlines() if "--mode" in line or "--custom-mode" in line))

# a screen that is already too big when the follower first looks (the compositor took the recommended size)
card("vboxvideo", 8)
new_state([virtual_screen("1920x1080", WIDE)])
kernel_says("VGA-1", "1920x1080")
if os.path.exists(os.path.join(HOME, ".config", "personal-os", "screen.conf")):
    os.unlink(os.path.join(HOME, ".config", "personal-os", "screen.conf"))
open(LOG, "w").close()
process = follower()
check("video-8-mb-follow-makes-a-screen-that-is-too-big-smaller-at-the-first-look", True, wait_for(lambda: safe_current() == ("896x504", 60.0)))
time.sleep(0.8)
check("video-8-mb-follow-asks-once-and-stays", 1, asked_for_a_size())
stop(process)

# start: a screen that is too big is made smaller, and a small squarish one gets a wide size that fits
for label, now, sizes, megabytes, expected in (
        ("wide-too-big", "1920x1080", WIDE, 8, ("896x504", 60.0)),
        ("wide-fits", "1920x1080", WIDE, 64, ("1920x1080", 60.0)),
        ("squarish-with-a-wide-size-that-fits", "1024x768", SMALLER, 8, ("848x480", 60.0)),
        ("squarish-without-one", "1024x768", WIDE, 8, ("776x582", 60.0)),
        ("squarish-with-room", "1024x768", WIDE, 64, ("1920x1080", 60.0))):
    card("vboxvideo", megabytes)
    kernel_says("VGA-1", now)
    rc, out, err = started([virtual_screen(now, sizes)], PERSONAL_OS_VIRTUAL="yes", PERSONAL_OS_DRM_DIR=DRM)
    check("video-start-%s-exit" % label, 0, rc)
    check("video-start-%s" % label, expected, current())
    if label == "wide-fits":
        check("video-start-wide-fits-asks-for-no-size", 0, asked_for_a_size())
card("vboxvideo", 8)
rc, out, err = started([virtual_screen("1920x1080", WIDE)], "VGA-1=1920x1080\n", PERSONAL_OS_VIRTUAL="yes", PERSONAL_OS_DRM_DIR=DRM)
check("video-start-a-chosen-size-is-not-touched", ("1920x1080", 60.0), current())
shutil.rmtree(os.path.join(DRM, "card0"), ignore_errors=True)
