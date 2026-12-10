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
            "PERSONAL_OS_SCREEN_SECONDS": "2"}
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
