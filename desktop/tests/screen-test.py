#!/usr/bin/python3
"""Tests of personal-os-screen with a made-up wlr-randr that keeps its state in a file, like a screen does.
Run by run-tests.sh:  python3 screen-test.py PERSONAL-OS-SCREEN

Every line it prints is "ok NAME" or a line that says what was wrong ("FAIL NAME: ...")."""
import json
import os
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
        print("  Enabled: %s" % ("yes" if out["enabled"] else "no"))
        print("  Modes:")
        for m in out["modes"]:
            flags = [f for f in ("preferred", "current") if m.get(f)]
            hz = ", %.6f Hz" % m["hz"] if m["hz"] else ""
            print("    %dx%d px%s%s" % (m["w"], m["h"], hz, " (%s)" % ", ".join(flags) if flags else ""))
        print("  Position: 0,0")
        print("  Scale: 1.000000")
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
if "--mode" in args or "--custom-mode" in args:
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
elif "--preferred" in args:
    for m in out["modes"]:
        m["current"] = bool(m.get("preferred"))
json.dump(state, open(state_path, "w"))
'''
with open(os.path.join(BIN, "wlr-randr"), "w") as handle:
    handle.write(FAKE)
os.chmod(os.path.join(BIN, "wlr-randr"), 0o755)


def new_state(outputs=None):
    for leftover in (STATE + ".down", STATE + ".refuse-custom"):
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
            "PERSONAL_OS_VIRTUAL": "no"}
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
check("set-is-kept", "# Made by personal-os-screen: the size of each screen, as chosen in Settings.\nVGA-1=1280x720\n", conf())
rc, out, err = screen("list")
check("list-shows-the-choice", "1280x720", json.loads(out)["outputs"][0]["chosen"])
rc, out, err = screen("set", "1920x1080@60")
check("set-with-hertz", ("1920x1080", 60.0), current())
check("set-with-hertz-is-kept", True, "VGA-1=1920x1080@60" in conf())
rc, out, err = screen("set", "1366x768")
check("set-unlisted-size-exit", 0, rc)
check("set-unlisted-size-as-custom", True, "--custom-mode 1366x768" in log())
check("set-unlisted-size-applied", ("1366x768", 60.0), current())
check("set-sizes-listed-after-custom", True, "1366x768" in [m["size"] for m in json.loads(screen("list")[1])["outputs"][0]["sizes"]])
# refused by the screen: nothing is kept
new_state()
open(STATE + ".refuse-custom", "w").close()
rc, out, err = screen("set", "1366x768")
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
check("start-nothing-chosen-asks-nothing-of-the-screen", "", log())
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
check("real-computer-asks-nothing-of-the-screen", "", log())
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
