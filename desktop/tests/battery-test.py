#!/usr/bin/python3
"""Tests of personal-os-battery with a made-up folder of power sources (what /sys/class/power_supply holds) and made-up
notify-send and personal-os-rail-poke. Run by run-tests.sh:  python3 battery-test.py PERSONAL-OS-BATTERY

Every line it prints is "ok NAME" or a line that says what was wrong ("FAIL NAME: ...")."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True                       # (nothing of the tree this runs from is written to)
PROGRAM = os.path.abspath(sys.argv[1])
HERE = os.path.dirname(os.path.abspath(__file__))
TMP = tempfile.mkdtemp(prefix="battery-test-")
SUPPLY = os.path.join(TMP, "power_supply")
BIN = os.path.join(TMP, "bin")
LOG = os.path.join(TMP, "calls.log")
ICONS = os.path.join(TMP, "icons")
os.makedirs(SUPPLY)
os.makedirs(BIN)
os.makedirs(ICONS)
# the pictures the program may name: for every tenth of the charge the plain one, the charging one, the one of a charger that
# gives nothing and the one of a charger that is too weak; and the one that is full, and the one for "not known yet"
STEPS = range(0, 101, 10)
PICTURES = ["battery", "battery-full"] + ["battery-%s%d" % (kind, step) for kind in ("", "chg-", "hold-", "weak-") for step in STEPS]
for name in PICTURES:
    open(os.path.join(ICONS, name + ".png"), "w").close()


def script(name, text):
    path = os.path.join(BIN, name)
    with open(path, "w") as handle:
        handle.write("#!/bin/sh\n" + text)
    os.chmod(path, 0o755)


# every call is one line: the program's name and its words, each ended by a bar (a word that holds spaces stays one word)
script("notify-send", '{ printf "notify|"; for a in "$@"; do printf "%%s|" "$a"; done; echo; } >> "%s"\n' % LOG)
# the program that tells the taskbar (the program under test must call this one, by its name, and never pkill)
script("personal-os-rail-poke", '{ printf "poke|"; for a in "$@"; do printf "%%s|" "$a"; done; echo; } >> "%s"\n' % LOG)
script("pkill", '{ printf "pkill|"; for a in "$@"; do printf "%%s|" "$a"; done; echo; } >> "%s"\n' % LOG)


def write(*parts):
    path = os.path.join(SUPPLY, *parts[:-1])
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as handle:
        handle.write(str(parts[-1]) + "\n")


def reset():
    shutil.rmtree(SUPPLY, ignore_errors=True)
    os.makedirs(SUPPLY)
    open(LOG, "w").close()


def power(**facts):
    """a laptop: one battery (BAT0) and one charger (AC). facts: status, percent, online, now, full, design, rate, extra files"""
    reset()
    write("BAT0", "type", "Battery")
    write("BAT0", "present", 1)
    write("BAT0", "status", facts.get("status", "Discharging"))
    if "percent" in facts:
        write("BAT0", "capacity", facts["percent"])
    if "full" in facts:
        write("BAT0", "energy_full", facts["full"])
        write("BAT0", "energy_now", facts.get("now", facts["full"] // 2))
    if "design" in facts:
        write("BAT0", "energy_full_design", facts["design"])
    if "rate" in facts:
        write("BAT0", "power_now", facts["rate"])
    for name, value in facts.get("extra", {}).items():
        write("BAT0", name, value)
    if facts.get("charger", True) is not None:
        write("AC", "type", "Mains")
        write("AC", "online", 1 if facts.get("online") else 0)


def env(**more):
    base = {"PATH": BIN + ":/usr/bin:/bin", "PERSONAL_OS_POWER_SUPPLY_DIR": SUPPLY, "LANG": "C.UTF-8", "PERSONAL_OS_SHELL_ICONS": ICONS,
            "PERSONAL_OS_BATTERY_LOCK": os.path.join(TMP, "lock"), "PERSONAL_OS_BATTERY_EVENTS": "none"}
    base.update(more)
    return base


def battery(*args, **more):
    done = subprocess.run([sys.executable, PROGRAM] + list(args), env=env(**more), capture_output=True, text=True, timeout=60)
    return done.returncode, done.stdout.strip(), done.stderr.strip()


def status(**more):
    return battery("status", "--json", **more)


def facts():
    return json.loads(status()[1])


def rail(*args):
    rc, out, err = battery("rail", *args)
    return json.loads(out) if rc == 0 else (rc, err)


def check(name, expected, actual):
    if expected == actual:
        print("ok %s" % name)
    else:
        print("FAIL %s:\n  expected: %r\n  actual:   %r" % (name, expected, actual))


def says(**kw):
    power(**kw)
    return battery("status")[1]


# ---- every state, in words --------------------------------------------------------------------------------------------
check("charging-with-its-own-time", "Charging: 57%. About 1 h 20 min until full.",
      says(status="Charging", percent=57, online=True, extra={"time_to_full_now": 4800}))
check("charging-time-counted-from-the-energy", "Charging: 57%. About 1 h 28 min until full.",
      says(status="Charging", percent=57, online=True, now=30000000, full=52000000, rate=15000000))
check("charging-without-a-time", "Charging: 57%.", says(status="Charging", percent=57, online=True))
check("charging-a-time-of-days-is-not-said", "Charging: 57%.",
      says(status="Charging", percent=57, online=True, now=1000, full=52000000, rate=100))
check("charging-an-hour-exactly", "Charging: 10%. About 2 h until full.", says(status="Charging", percent=10, online=True, extra={"time_to_full_now": 7200}))
check("charging-a-time-under-a-minute-is-not-said", "Charging: 99%.", says(status="Charging", percent=99, online=True, extra={"time_to_full_now": 30}))
check("full-and-plugged-in", "Fully charged: 100%. The charger is connected.", says(status="Full", percent=100, online=True))
check("full-and-the-charger-just-taken-out-is-on-battery", "On battery: 100%.", says(status="Full", percent=100, online=False))
check("not-charging-is-plugged-in-and-says-how-to-check", "Plugged in, but not charging: 57%. If it should be charging, check the charger and its cable.",
      says(status="Not charging", percent=57, online=True))
check("not-charging-at-the-limit-says-why", "Plugged in, but not charging: 80%. The battery stops at 80% to last longer.",
      says(status="Not charging", percent=80, online=True, extra={"charge_control_end_threshold": 80}))
check("not-charging-below-the-limit-does-not-blame-the-limit", True,
      "stops at" not in says(status="Not charging", percent=50, online=True, extra={"charge_control_end_threshold": 80}))
check("charger-and-still-going-down", "The charger is connected, but the battery is still going down: 57%. The charger may be too weak "
      "for this computer, or its cable loose.", says(status="Discharging", percent=57, online=True))
check("charger-and-going-down-but-full-is-full", "Fully charged: 99%. The charger is connected.", says(status="Discharging", percent=99, online=True))
check("charger-and-going-down-at-the-limit-is-the-limit", "Plugged in, but not charging: 80%. The battery stops at 80% to last longer.",
      says(status="Discharging", percent=80, online=True, extra={"charge_control_end_threshold": 80}))
check("on-battery-with-the-time", "On battery: 57%. About 2 h left.", says(status="Discharging", percent=57, online=False, now=30000000, full=52000000, rate=15000000))
check("on-battery-low", "On battery: 18%. Plug in the charger soon.", says(status="Discharging", percent=18, online=False))
check("on-battery-very-low", "On battery: 8%. Plug in the charger now.", says(status="Discharging", percent=8, online=False))
check("on-battery-low-with-time", "On battery: 15%. About 20 min left. Plug in the charger soon.",
      says(status="Discharging", percent=15, online=False, extra={"time_to_empty_now": 1200}))
check("unknown-word-with-the-charger-is-plugged-in", "Plugged in: 57%. The battery does not say whether it is charging.",
      says(status="Unknown", percent=57, online=True))
check("unknown-word-on-battery-is-just-the-percentage", "Battery: 57%.", says(status="Unknown", percent=57, online=False))
check("a-word-nobody-knows-is-unknown", "Battery: 57%.", says(status="Sleeping", percent=57, online=False))
check("not-charging-without-the-charger-is-just-the-percentage", "Battery: 57%.", says(status="Not charging", percent=57, online=False))
check("no-charger-listed-and-charging-says-charging", "Charging: 40%.", says(status="Charging", percent=40, charger=None))
check("no-charger-listed-and-discharging-is-on-battery", "On battery: 40%.", says(status="Discharging", percent=40, charger=None))
check("no-charger-listed-and-full-is-full", "Fully charged: 100%.", says(status="Full", percent=100, charger=None))

# ---- the facts ---------------------------------------------------------------------------------------------------------------
power(status="Charging", percent=57, online=True, now=30000000, full=52000000, design=57000000, rate=15000000, extra={"charge_control_end_threshold": 90})
data = facts()
check("json-state", ("charging", 57, True, True, "Charging", 88, 90, 91), (data["state"], data["percent"], data["charger"], data["plugged"],
                                                                         data["words"], data["minutes"], data["limit"], data["health"]))
check("json-has-the-sentence-and-the-parts", ("Charging: 57%. About 1 h 28 min until full.", "About 1 h 28 min until full.", "1 h 28 min"),
      (data["summary"], data["detail"], data["time"]))
check("json-says-it-is-there", True, data["present"])
check("a-limit-of-100-is-no-limit", None, (power(status="Charging", percent=57, online=True, extra={"charge_control_end_threshold": 100}), facts()["limit"])[1])
power(status="Discharging", percent=57, online=False)
data = facts()
check("json-without-sizes-has-no-health-and-no-time", (None, None, ""), (data["health"], data["minutes"], data["time"]))
check("json-has-one-line", 1, len(status()[1].splitlines()))

# capacity that the battery does not say is counted from what is in it
power(status="Discharging", online=False, now=26000000, full=52000000)
check("percent-is-counted-when-the-battery-does-not-say", 50, facts()["percent"])
# a battery that counts in charge and current (not in energy and power)
reset()
write("BAT0", "type", "Battery")
write("BAT0", "status", "Charging")
write("BAT0", "charge_now", 2000000)
write("BAT0", "charge_full", 4000000)
write("BAT0", "charge_full_design", 5000000)
write("BAT0", "current_now", -2000000)
write("AC", "type", "Mains")
write("AC", "online", 1)
data = facts()
check("battery-that-counts-in-charge", (50, 60, 80, "charging"), (data["percent"], data["minutes"], data["health"], data["state"]))
# a negative current (some report it so while discharging) counts as its size
write("BAT0", "status", "Discharging")
write("AC", "online", 0)
check("negative-current-is-counted-by-its-size", 60, facts()["minutes"])

# the battery that is not there, a mouse's battery, two batteries
reset()
write("AC", "type", "Mains")
write("AC", "online", 1)
check("no-battery-says-so", "This computer has no battery.", battery("status")[1])
check("no-battery-json", (False, "none"), (facts()["present"], facts()["state"]))
check("no-battery-the-rail-says-nothing", {"text": "", "class": ["none"], "tooltip": ""}, rail())
write("hidpp_battery_0", "type", "Battery")
write("hidpp_battery_0", "scope", "Device")
write("hidpp_battery_0", "status", "Discharging")
write("hidpp_battery_0", "capacity", 44)
check("the-battery-of-a-mouse-is-not-this-computers", False, facts()["present"])
reset()
check("no-folder-at-all-is-no-battery", False, json.loads(battery("status", "--json", PERSONAL_OS_POWER_SUPPLY_DIR=os.path.join(TMP, "nowhere"))[1])["present"])
power(status="Discharging", percent=57, online=False)
write("BAT0", "present", 0)
check("a-battery-that-is-not-in-is-no-battery", False, facts()["present"])
power(status="Discharging", percent=57, online=False)
write("BAT0", "capacity", 250)
check("a-percentage-over-100-is-no-battery", False, facts()["present"])
write("BAT0", "capacity", "many")
check("a-percentage-that-is-not-a-number-is-no-battery", False, facts()["present"])
power(status="Discharging", percent=57, online=False)
write("bad name;x", "type", "Battery")
write("bad name;x", "capacity", 5)
check("a-folder-with-a-bad-name-is-left-out", 57, facts()["percent"])

power(status="Discharging", percent=60, online=False, now=20000000, full=40000000, rate=10000000)
write("BAT1", "type", "Battery")
write("BAT1", "status", "Discharging")
write("BAT1", "energy_now", 10000000)
write("BAT1", "energy_full", 40000000)
write("BAT1", "power_now", 10000000)
data = facts()
check("two-batteries-are-one", ("BAT0+BAT1", 38, "discharging"), (data["name"], data["percent"], data["state"]))
check("two-batteries-time-is-counted-from-the-sums", 90, data["minutes"])
write("BAT1", "status", "Charging")
check("two-batteries-one-charging-is-charging", "charging", facts()["state"])
write("BAT0", "status", "Full")
write("BAT1", "status", "Full")
write("AC", "online", 1)
check("two-batteries-both-full-is-full", "full", facts()["state"])

# a charger that is a USB-C socket
power(status="Charging", percent=30, online=False)
write("AC", "type", "Mains")
write("AC", "online", 0)
write("ucsi-source-psy-USBC000:001", "type", "USB")
write("ucsi-source-psy-USBC000:001", "online", 1)
check("a-usb-socket-that-is-a-charger-counts", True, facts()["charger"])
write("ucsi-source-psy-USBC000:001", "online", 0)
check("no-charger-at-all-when-all-say-0", False, facts()["charger"])

# ---- the rail's button --------------------------------------------------------------------------------------------------------
power(status="Charging", percent=57, online=True, extra={"time_to_full_now": 4800})
check("rail-charging", {"text": "B", "class": ["charging", "lvl-60"], "percentage": 57, "tooltip": "Charging: 57%. About 1 h 20 min until full."}, rail())
# the step of the picture is the charge to the nearest tenth, red (20 or less) only for a charge of 20 or less (see the
# whole table below, for every percentage)
for percent, level in ((0, 0), (4, 0), (5, 10), (14, 10), (15, 20), (20, 20), (21, 30), (24, 30), (25, 30), (34, 30), (35, 40), (44, 40),
                       (45, 50), (54, 50), (55, 60), (64, 60), (65, 70), (74, 70), (75, 80), (84, 80), (85, 90), (94, 90), (95, 100), (100, 100)):
    power(status="Discharging", percent=percent, online=False)
    got = rail()["class"]
    check("rail-level-%d" % percent, "lvl-%d" % level, got[1])
power(status="Discharging", percent=20, online=False)
check("rail-low-is-a-warning", ["discharging", "lvl-20", "warning"], rail()["class"])
power(status="Discharging", percent=21, online=False)
check("rail-just-above-low-is-not", ["discharging", "lvl-30"], rail()["class"])
power(status="Discharging", percent=10, online=False)
check("rail-very-low-is-critical", ["discharging", "lvl-10", "critical"], rail()["class"])
power(status="Charging", percent=5, online=True)
check("rail-charging-at-5-is-not-critical", ["charging", "lvl-10"], rail()["class"])
power(status="Full", percent=100, online=True)
check("rail-full", ["full", "lvl-100"], rail()["class"])
power(status="Not charging", percent=80, online=True)
check("rail-plugged-not-charging", ["hold", "lvl-80"], rail()["class"])
power(status="Discharging", percent=57, online=True)
check("rail-connected-and-going-down", ["weak", "lvl-60"], rail()["class"])
power(status="Unknown", percent=57, online=True)
check("rail-plugged-unknown", ["plugged", "lvl-60"], rail()["class"])
power(status="Unknown", percent=57, online=False)
check("rail-unknown", ["unknown", "lvl-60"], rail()["class"])

# ---- the style sheet picks the picture that the program names ---------------------------------------------------------------------
# The program says a state and a step for the rail's button (its classes) and, apart from that, the name of the picture that this
# is (its "icon"); the style sheet of the look (desktop/data/look/rail.css.in) turns the classes into a picture by the usual rules:
# the more specific selector wins and, of two that are equally specific, the later one. The two were written by hand, one in the
# program and one in the style sheet, so this works the style sheet's rules out for every state and many charges and the picture
# must be the one that the program names: a state that one of them forgot would show a wrong picture on the button.
CSS_FILE = os.path.join(HERE, "..", "data", "look", "rail.css.in")


def battery_rules(path):
    """-> [(specificity, order, {classes}, picture name or "none")] for the rules of the battery's button that set a picture"""
    with open(path, encoding="utf-8") as handle:
        text = re.sub(r"/\*.*?\*/", "", handle.read(), flags=re.S)
    found = []
    for order, (selectors, body) in enumerate(re.findall(r"([^{}]+)\{([^{}]*)\}", text)):
        image = re.search(r"background-image:\s*([^;]+);", body + ";")
        if not image:
            continue
        value = image.group(1).strip()
        picture = re.search(r"/([A-Za-z0-9-]+)\.png", value).group(1) if "url(" in value else value
        for selector in selectors.split(","):
            match = re.fullmatch(r"\s*#custom-battery((?:\.[A-Za-z0-9_-]+)*)\s*", selector)
            if match:
                classes = set(filter(None, match.group(1).split(".")))
                found.append(((1, len(classes)), order, classes, picture))
    return found


def picture_of_classes(rules, classes):
    """the picture that the style sheet shows for a button with CLASSES: the winner of the rules whose classes are all there"""
    winners = [rule for rule in rules if rule[2] <= set(classes)]
    return max(winners, key=lambda rule: (rule[0], rule[1]))[3] if winners else None


RULES = battery_rules(CSS_FILE)
check("style-sheet-has-rules-for-the-battery-button", True, len(RULES) >= 4 * 11 + 3)
check("style-sheet-names-no-picture-that-the-program-cannot-name", [], sorted({rule[3] for rule in RULES} - set(PICTURES) - {"none"}))
check("style-sheet-has-a-picture-for-every-one-the-program-can-name", [], sorted(set(PICTURES) - {rule[3] for rule in RULES}))
SPREAD = (0, 1, 4, 5, 9, 10, 14, 15, 19, 20, 21, 24, 25, 29, 30, 34, 35, 45, 55, 65, 75, 85, 95, 97, 98, 99, 100)
wrong = []
for label, state_facts in (("discharging", dict(status="Discharging", online=False)), ("charging", dict(status="Charging", online=True)),
                           ("full", dict(status="Full", online=True)), ("hold", dict(status="Not charging", online=True)),
                           ("weak", dict(status="Discharging", online=True)), ("plugged", dict(status="Unknown", online=True)),
                           ("unknown", dict(status="Unknown", online=False))):
    for percent in (range(0, 101) if label in ("discharging", "charging") else SPREAD):
        power(percent=percent, **state_facts)
        classes = rail()["class"]
        named = facts()["icon"]
        shown = picture_of_classes(RULES, classes)
        if shown != named:
            wrong.append((label, percent, classes, named, shown))
check("style-sheet-shows-the-picture-that-the-program-names-for-every-state-and-charge", [], wrong[:5])

power(status="Charging", percent=57, online=True, extra={"time_to_full_now": 4800})
check("rail-words-of-your-own", "57% (Charging) 1 h 20 min - Charging: 57%. About 1 h 20 min until full.",
      rail("--tip", "[capacity]% ([state]) [time] - [summary]")["tooltip"])
check("rail-words-with-nothing-to-fill", "Battery", rail("--tip", "Battery")["tooltip"])
check("rail-empty-words-are-the-sentence", "Charging: 57%. About 1 h 20 min until full.", rail("--tip", "")["tooltip"])
check("rail-words-that-come-to-nothing-are-the-sentence", "On battery: 57%.", (power(status="Discharging", percent=57, online=False), rail("--tip", "[time]")["tooltip"])[1])
check("rail-markup-is-kept-out-of-the-tooltip", "a &amp; b &lt;c&gt; 57%", rail("--tip", "a & b <c> [capacity]%")["tooltip"])
check("rail-unknown-bracket-words-stay", "[nonsense] 57%", rail("--tip", "[nonsense] [capacity]%")["tooltip"])
check("rail-needs-words-after-tip", 2, battery("rail", "--tip")[0])
check("rail-takes-nothing-else", 2, battery("rail", "--now")[0])
check("rail-output-is-one-line-of-json", 1, len(battery("rail")[1].splitlines()))

# ---- words that are not taken -------------------------------------------------------------------------------------------------
check("no-words-says-how-to-use-it", 2, battery()[0])
check("help-says-what-it-does", (0, True), (battery("--help")[0], "Usage: personal-os-battery status" in battery("--help")[1]))
check("an-unknown-command", (2, True), (battery("fly")[0], "say one of: status, rail, watch" in battery("fly")[2]))
check("status-takes-only-json", 2, battery("status", "--yaml")[0])
check("watch-takes-nothing", 2, battery("watch", "now")[0])

# ---- watching: made-up sources that change, and what is told about it -------------------------------------------------------------
def calls():
    try:
        return open(LOG).read().splitlines()
    except OSError:
        return []


def notices():
    """-> [(urgency, title, text, icon file)] of the notices that were sent"""
    found = []
    for line in calls():
        if line.startswith("notify|"):
            words = line.split("|")[1:-1]
            urgency = [w for w in words if w.startswith("--urgency=")][0].split("=", 1)[1]
            icon = [os.path.basename(w[len("--icon="):]) for w in words if w.startswith("--icon=")]
            after = words[words.index("--") + 1:]
            found.append((urgency, after[0], after[1], icon[0] if icon else ""))
    return found


def refreshes():
    """the calls that tell the taskbar to look again (through the program that tells only a taskbar that listens)"""
    return [line for line in calls() if line.startswith("poke|")]


def plain_signals():
    """the calls of pkill: the program must not signal the taskbar by itself, a taskbar that starts is ended by a signal"""
    return [line for line in calls() if line.startswith("pkill|")]


def until(condition, seconds=15):
    end = time.time() + seconds
    while time.time() < end:
        if condition():
            return True
        time.sleep(0.05)
    return False


def watching(**more):
    return subprocess.Popen([sys.executable, PROGRAM, "watch"], env=env(PERSONAL_OS_BATTERY_POLL="0.15", PERSONAL_OS_BATTERY_SETTLE="0.6",
                                                                         PERSONAL_OS_BATTERY_WEAK_AFTER="0.8", **more),
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def stop(proc):
    proc.terminate()
    try:
        proc.wait(5)
    except subprocess.TimeoutExpired:
        proc.kill()


def quiet_for(seconds=0.8):
    before = len(notices())
    time.sleep(seconds)
    return len(notices()) == before


# no battery: it ends at once and says nothing
reset()
write("AC", "type", "Mains")
write("AC", "online", 1)
begin = time.time()
check("watch-without-a-battery-ends-at-once", (0, True), (battery("watch")[0], time.time() - begin < 5))
check("watch-without-a-battery-says-nothing", ([], []), (notices(), refreshes()))

# a charger that is connected and charging, when it starts: nothing to tell, and nobody is told to look again: the taskbar
# looks by itself when it starts, and one that is just starting must not be signalled at all (the desktop of a laptop once
# came up without its taskbar because the watch signalled it with pkill at that moment)
power(status="Charging", percent=57, online=True, extra={"time_to_full_now": 4800})
proc = watching()
check("watch-says-nothing-about-what-is-there-when-it-starts", True, quiet_for(1.0))
check("watch-does-not-signal-the-taskbar-when-it-starts", ([], []), (refreshes(), plain_signals()))
write("BAT0", "capacity", 58)
check("a-change-makes-the-button-look-again-through-the-poke-program", True,
      until(lambda: any(line == "poke|9|" for line in refreshes())))
check("a-change-never-uses-pkill", [], plain_signals())
write("BAT0", "capacity", 57)                       # (as it was, for the checks that follow)
until(lambda: len(refreshes()) >= 2)

# a second one, at the same time: it ends at once and tells nothing
begin = time.time()
check("a-second-watch-ends-at-once", (0, True), (battery("watch")[0], time.time() - begin < 5))
check("a-second-watch-tells-nothing", True, quiet_for(0.4))

# the charger is taken out
write("BAT0", "status", "Discharging")
write("AC", "online", 0)
write("BAT0", "time_to_empty_now", 7500)
check("taken-out-is-told", True, until(lambda: len(notices()) == 1))
check("taken-out-says-what-it-is-now", ("normal", "Charger taken out", "On battery: 57%. About 2 h 5 min left.", "battery-60.png"), notices()[0])
check("taken-out-is-not-told-twice", True, quiet_for(1.0))

# the charger is put in and the battery takes it
write("AC", "online", 1)
write("BAT0", "status", "Charging")
write("BAT0", "time_to_full_now", 3600)
check("put-in-is-told", True, until(lambda: len(notices()) == 2))
check("put-in-says-it-charges", ("normal", "Charging", "57%. About 1 h until full.", "battery-chg-60.png"), notices()[1])

# full
write("BAT0", "status", "Full")
write("BAT0", "capacity", 100)
check("full-is-told", True, until(lambda: len(notices()) == 3))
check("full-says-so", ("normal", "Fully charged", "100%. You can take the charger out.", "battery-full.png"), notices()[2])

# the charger is taken out and put in again, the battery stays at its limit
write("BAT0", "status", "Discharging")
write("AC", "online", 0)
write("BAT0", "capacity", 80)
check("taken-out-again-is-told", True, until(lambda: len(notices()) == 4))
write("BAT0", "charge_control_end_threshold", 80)
write("AC", "online", 1)
write("BAT0", "status", "Not charging")
check("put-in-at-the-limit-is-told", True, until(lambda: len(notices()) == 5))
check("put-in-at-the-limit-says-why-it-does-not-charge", ("normal", "Plugged in, but not charging", "80%. The battery stops at 80% to last longer.", "battery-hold-80.png"),
      notices()[4])
os.unlink(os.path.join(SUPPLY, "BAT0", "charge_control_end_threshold"))

# the charger is put in and the battery does not take it: said once it is sure, urgently
write("AC", "online", 0)
write("BAT0", "status", "Discharging")
write("BAT0", "capacity", 57)
check("taken-out-a-third-time-is-told", True, until(lambda: len(notices()) == 6))
write("AC", "online", 1)
check("put-in-and-going-down-is-told", True, until(lambda: len(notices()) == 7))
check("put-in-and-going-down-says-the-charger-is-the-trouble", ("critical", "The charger is connected, but the battery is not charging",
                                                                "57% and still going down. The charger may be too weak for this computer, or its cable loose.", "battery-weak-60.png"),
      notices()[6])
check("going-down-is-not-told-again-and-again", True, quiet_for(1.5))
# ... and when the trouble is over, that is told too
write("BAT0", "status", "Charging")
check("the-trouble-being-over-is-told", True, until(lambda: len(notices()) == 8))
check("the-trouble-being-over-says-it-charges", "Charging", notices()[7][1])

# charging, then the charger goes weak by itself (nothing was put in or taken out): told after a while
write("BAT0", "status", "Discharging")
check("going-weak-is-not-told-at-once", True, quiet_for(0.3))
check("going-weak-is-told-after-a-while", True, until(lambda: len(notices()) == 9))
check("going-weak-says-so", "The charger is connected, but the battery is not charging", notices()[8][1])
write("BAT0", "status", "Charging")
until(lambda: len(notices()) == 10)

# low: told at 20, 10, 5 (once each), and again after it was charged
write("AC", "online", 0)
write("BAT0", "status", "Discharging")
write("BAT0", "capacity", 25)
until(lambda: len(notices()) == 11)
check("taken-out-at-25-says-on-battery", "Charger taken out", notices()[10][1])
check("25-percent-is-not-low", True, quiet_for(0.6))
write("BAT0", "capacity", 19)
check("20-is-told", True, until(lambda: len(notices()) == 12))
check("20-says-low", ("normal", "Battery low", "19% left. Plug in the charger soon.", "battery-20.png"), notices()[11])
write("BAT0", "capacity", 18)
check("18-is-not-told-again", True, quiet_for(0.6))
write("BAT0", "capacity", 9)
check("10-is-told", True, until(lambda: len(notices()) == 13))
check("10-says-very-low-and-urgently", ("critical", "Battery very low", "9% left. Plug in the charger now, or save your work.", "battery-10.png"), notices()[12])
write("BAT0", "capacity", 4)
check("5-is-told", True, until(lambda: len(notices()) == 14))
check("5-says-save-your-work", ("critical", "Battery almost empty", "4% left. Save your work: the computer will switch off soon.", "battery-0.png"), notices()[13])
write("BAT0", "capacity", 3)
check("3-is-not-told-again", True, quiet_for(0.6))
write("AC", "online", 1)
write("BAT0", "status", "Charging")
write("BAT0", "capacity", 3)
until(lambda: len(notices()) == 15)
check("charger-after-low-is-told", "Charging", notices()[14][1])
write("AC", "online", 0)
write("BAT0", "status", "Discharging")
write("BAT0", "capacity", 3)
until(lambda: len(notices()) == 16)
check("charger-out-while-low-is-one-notice", True, quiet_for(0.8))
check("charger-out-while-low-says-the-charger-is-out", "Charger taken out", notices()[15][1])
check("charger-out-while-low-says-to-plug-in", True, "Plug in the charger now." in notices()[15][2])
# charged up past the level and low again: told again
write("AC", "online", 1)
write("BAT0", "status", "Charging")
write("BAT0", "capacity", 60)
until(lambda: len(notices()) == 17)
write("AC", "online", 0)
write("BAT0", "status", "Discharging")
until(lambda: len(notices()) == 18)
write("BAT0", "capacity", 19)
check("low-is-told-again-the-next-time", True, until(lambda: len(notices()) == 19))
check("low-the-next-time-says-low", "Battery low", notices()[18][1])
stop(proc)
check("watch-ends-when-asked", True, proc.poll() is not None)

# the battery's own pictures are named only when they are there
power(status="Charging", percent=57, online=False)
proc = watching(PERSONAL_OS_SHELL_ICONS=os.path.join(TMP, "no-icons"))
time.sleep(0.8)
write("AC", "online", 1)
write("BAT0", "status", "Discharging")
write("BAT0", "capacity", 57)
until(lambda: notices() and True)
stop(proc)
power(status="Discharging", percent=57, online=False)
proc = watching(PERSONAL_OS_SHELL_ICONS=os.path.join(TMP, "no-icons"))
time.sleep(0.8)
write("AC", "online", 1)
write("BAT0", "status", "Charging")
check("a-notice-without-the-pictures-is-still-sent", True, until(lambda: len(notices()) >= 1))
check("a-notice-without-the-pictures-has-no-icon-word", [""], [n[3] for n in notices()][:1])
stop(proc)

# a watcher ends when the screen server of the session is gone
power(status="Charging", percent=57, online=True)
gone = subprocess.Popen([sys.executable, PROGRAM, "watch"], env=env(PERSONAL_OS_BATTERY_POLL="0.15", XDG_RUNTIME_DIR=TMP, WAYLAND_DISPLAY="no-such-socket-0",
                                                                    PERSONAL_OS_BATTERY_LOCK=os.path.join(TMP, "lock-two")),
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    gone.wait(10)
except subprocess.TimeoutExpired:
    pass
check("watch-ends-when-the-screen-server-is-gone", 0, gone.poll())
if gone.poll() is None:
    gone.kill()
open(os.path.join(TMP, "socket-0"), "w").close()
alive = subprocess.Popen([sys.executable, PROGRAM, "watch"], env=env(PERSONAL_OS_BATTERY_POLL="0.15", XDG_RUNTIME_DIR=TMP, WAYLAND_DISPLAY="socket-0",
                                                                     PERSONAL_OS_BATTERY_LOCK=os.path.join(TMP, "lock-three")),
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(1.0)
check("watch-goes-on-while-the-screen-server-is-there", None, alive.poll())
stop(alive)

# the events: the program that says when a power source changes is used when there is one, and the clock when it ends
script("udevadm", 'echo "KERNEL[1.0] change   /devices/x/power_supply/AC (power_supply)"; sleep 1; echo "UDEV  [1.1] change   /devices/x/power_supply/AC (power_supply)"; sleep 30\n')
power(status="Charging", percent=57, online=True)
proc = subprocess.Popen([sys.executable, PROGRAM, "watch"], env=env(PERSONAL_OS_BATTERY_EVENTS="udevadm", PERSONAL_OS_BATTERY_POLL="30", PERSONAL_OS_BATTERY_SETTLE="0.6",
                                                                     PERSONAL_OS_BATTERY_LOCK=os.path.join(TMP, "lock-four")),
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(0.5)
write("BAT0", "status", "Discharging")
write("AC", "online", 0)
check("an-event-makes-it-look-at-once-not-after-the-poll", True, until(lambda: any(n[1] == "Charger taken out" for n in notices()), 8))
stop(proc)
os.unlink(os.path.join(BIN, "udevadm"))

shutil.rmtree(TMP, ignore_errors=True)
