#!/usr/bin/python3
"""Opens the Power page of the Settings window on a virtual screen, with a made-up personal-os-battery whose answer this
test changes, and checks the battery card: what it says (the state in words, the percentage, the time, the picture, the
health and the limit), that it follows the battery while the page is open, that it stops when the page is left, and that
a computer without a battery has no card at all. Run by run-tests.sh when GTK and Xvfb are there:
    xvfb-run -a python3 battery-gui-test.py SETTINGS-PROGRAM WORK-FOLDER

Every line it prints is "ok NAME" or a line that says what was wrong."""
import importlib.machinery
import importlib.util
import json
import os
import re
import stat
import sys
import time

sys.dont_write_bytecode = True
settings_path, work = sys.argv[1:3]
answer = os.path.join(work, "answer.json")

program = os.path.join(work, "the-battery")
with open(program, "w") as handle:
    handle.write('#!/bin/sh\nif [ "$1 $2" = "status --json" ]; then cat "%s"; else echo "unexpected: $*" >&2; exit 2; fi\n' % answer)
os.chmod(program, os.stat(program).st_mode | stat.S_IXUSR)
os.environ["PERSONAL_OS_BATTERY"] = program

loader = importlib.machinery.SourceFileLoader("settings", settings_path)
spec = importlib.util.spec_from_loader("settings", loader)
s = importlib.util.module_from_spec(spec)
loader.exec_module(s)

import gi  # noqa: E402

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, Pango  # noqa: E402

OTHER_SYSTEMS = re.compile(r"(^|[^A-Za-z0-9_])(Debian|Ubuntu|Linux|GNU|Windows|Android|macOS|MacOS|iOS|iPadOS|iPhone|Fedora|openSUSE|"
                           r"FreeBSD|OpenBSD|NetBSD|ChromeOS|CentOS|LineageOS|Mac OS|OS X|Red Hat|Chrome OS)([^A-Za-z0-9_]|$)")


def check(name, expected, actual):
    if expected == actual:
        print("ok %s" % name)
    else:
        print("FAIL %s:\n  expected: %r\n  actual:   %r" % (name, expected, actual))


def pump(seconds):
    end = time.time() + seconds
    while time.time() < end:
        while Gtk.events_pending():
            Gtk.main_iteration()
        time.sleep(0.02)


def until(condition, seconds=10):
    end = time.time() + seconds
    while time.time() < end:
        pump(0.1)
        try:
            if condition():
                return True
        except Exception:
            pass
    return False


def walk(widget):
    yield widget
    if isinstance(widget, Gtk.Container):
        for child in widget.get_children():
            yield from walk(child)


def words(widget):
    found = []
    for part in walk(widget):
        if isinstance(part, Gtk.Button) and not isinstance(part, (Gtk.ToggleButton, Gtk.CheckButton, Gtk.ColorButton, Gtk.FontButton)):
            found.append("[%s]" % part.get_label())
        elif isinstance(part, Gtk.Label) and part.get_text() and part.get_visible() and not isinstance(part.get_parent(), Gtk.Button):
            found.append(part.get_text())
    return found


def rows(widget):
    return [part for part in walk(widget) if isinstance(part, Gtk.Box) and part.get_style_context().has_class("row")]


def say(**facts):
    base = {"present": True, "percent": 57, "words": "Charging", "detail": "About 1 h 20 min until full.", "summary": "Charging: 57%.",
            "time": "1 h 20 min", "icon": "battery-charging", "health": None, "limit": None, "state": "charging"}
    base.update(facts)
    tmp = answer + ".new"
    with open(tmp, "w") as handle:
        handle.write(json.dumps(base) + "\n")
    os.replace(tmp, answer)


def select(page):
    for entry in app.menu.get_children():
        if entry.page == page:
            app.menu.select_row(entry)
    pump(1.2)


# ---- what is taken as the program's answer (no window needed) ---------------------------------------------------------------
good = json.dumps({"present": True, "percent": 57, "words": "Charging", "detail": "x", "summary": "y", "time": "z", "icon": "battery-50",
                   "health": 91, "limit": 80})
check("answer-is-taken", {"percent": 57, "words": "Charging", "detail": "x", "summary": "y", "time": "z", "icon": "battery-50",
                          "health": 91, "limit": 80}, s.battery_facts(good))
check("answer-of-no-battery-is-nothing", None, s.battery_facts(json.dumps({"present": False, "summary": "none"})))
check("answer-that-is-not-json-is-nothing", [None, None, None], [s.battery_facts(t) for t in ("", "no battery", "[1]")])
check("answer-without-the-percentage-is-nothing", None, s.battery_facts(json.dumps({"present": True, "words": "x"})))
for bad in (101, -1, "57", 57.5, True, None):
    check("answer-with-the-percentage-%r-is-nothing" % (bad,), None, s.battery_facts(json.dumps({"present": True, "percent": bad, "words": "x"})))
check("answer-without-words-is-nothing", None, s.battery_facts(json.dumps({"present": True, "percent": 5})))
check("answer-with-words-that-are-not-text-is-nothing", None, s.battery_facts(json.dumps({"present": True, "percent": 5, "words": ["x"]})))
check("answer-with-a-control-character-is-nothing", None, s.battery_facts(json.dumps({"present": True, "percent": 5, "words": "a\x07b"})))
check("answer-with-very-long-words-is-nothing", None, s.battery_facts(json.dumps({"present": True, "percent": 5, "words": "a" * 301})))
check("a-picture-name-that-is-not-a-name-is-the-plain-battery", "battery",
      s.battery_facts(json.dumps({"present": True, "percent": 5, "words": "x", "icon": "../../etc/passwd"}))["icon"])
check("health-and-limit-out-of-range-are-left-out", (None, None),
      tuple(s.battery_facts(json.dumps({"present": True, "percent": 5, "words": "x", "health": 500, "limit": -3}))[k] for k in ("health", "limit")))
check("present-must-be-true-and-nothing-else", None, s.battery_facts(json.dumps({"present": "yes", "percent": 5, "words": "x"})))

# ---- a computer without a battery has no card -----------------------------------------------------------------------------------
with open(answer, "w") as handle:
    handle.write(json.dumps({"present": False, "summary": "This computer has no battery.", "state": "none"}) + "\n")
app = s.Settings((Gtk, GLib, Gdk, GdkPixbuf, Pango), s.parse_arguments(["power"]))
pump(2.0)
page = app.page_boxes["power"]
check("without-a-battery-the-rows-are-the-four", ["Lock screen", "Log out", "Restart", "Shut down"], [words(r)[0] for r in rows(page)])
check("without-a-battery-there-is-no-battery-heading", False, "Battery" in words(page))
check("without-a-battery-there-is-no-timer", None, app.power_timer)

# ---- a laptop ------------------------------------------------------------------------------------------------------------------------
say(health=91, limit=80)
select("look")
select("power")
page = app.page_boxes["power"]
shown = words(page)
check("the-page-has-a-battery-heading", True, "Battery" in shown)
check("the-battery-card-comes-first", ["Charging", "Lock screen", "Log out", "Restart", "Shut down"], [words(r)[0] for r in rows(page)])
check("the-card-says-the-state", True, "Charging" in shown)
check("the-card-says-the-time", True, "About 1 h 20 min until full." in shown)
check("the-card-says-the-percentage", True, "57%" in shown)
check("the-card-says-the-health", True, any("The battery holds 91% of what it held when it was new." in w for w in shown))
check("the-card-says-the-limit", True, any("It is set to charge only up to 80%, to last longer." in w for w in shown))
check("the-page-has-a-second-heading-for-the-buttons", True, "Leave this session, or switch off" in shown)
check("the-buttons-are-all-still-there", ["[Lock screen]", "[Log out]", "[Restart]", "[Shut down]"], [w for w in shown if w.startswith("[")])
check("no-other-systems-name-on-the-page", [], [w for w in shown if OTHER_SYSTEMS.search(w)])
check("the-card-has-a-picture", True, any(isinstance(part, Gtk.Image) and part.get_pixbuf() is not None for part in walk(rows(page)[0])))
check("there-is-one-timer", True, app.power_timer is not None)
parts = app.power_parts
check("the-picture-shown-is-the-charging-one", "battery-charging", parts["icon"])

# it follows the battery while the page is open
say(percent=100, words="Fully charged", detail="The charger is connected.", icon="battery-full", health=91, limit=80)
check("the-card-follows-the-battery", True, until(lambda: "Fully charged" in words(app.page_boxes["power"]), 14))
shown = words(app.page_boxes["power"])
check("the-card-follows-the-percentage", True, "100%" in shown)
check("the-card-follows-the-detail", True, "The charger is connected." in shown and "About 1 h 20 min until full." not in shown)
check("the-card-follows-the-picture", "battery-full", app.power_parts["icon"])
check("the-card-is-made-once-and-kept", True, app.power_parts is parts)
say(percent=40, words="On battery", detail="", icon="battery-50", health=None, limit=None)
check("a-state-with-no-detail-hides-the-line-under-it", True, until(lambda: "On battery" in words(app.page_boxes["power"]), 14))
shown = words(app.page_boxes["power"])
check("no-detail-no-line", False, "The charger is connected." in shown)
check("no-health-no-line", False, any(w.startswith("The battery holds") for w in shown))
check("no-limit-no-line", False, any(w.startswith("It is set to charge only") for w in shown))
say(percent=39, words="On battery", detail="About 2 h left.", icon="battery-50")
check("a-detail-that-comes-later-is-shown", True, until(lambda: "About 2 h left." in words(app.page_boxes["power"]), 14))

# a program that says nonsense does not change the card
with open(answer, "w") as handle:
    handle.write("this is not what it says\n")
pump(6.5)
shown = words(app.page_boxes["power"])
check("nonsense-leaves-the-card-as-it-was", True, "On battery" in shown and "About 2 h left." in shown)

# leaving the page ends the timer, coming back makes one
select("about")
check("leaving-ends-the-timer", None, app.power_timer)
say(percent=12, words="On battery", detail="About 25 min left. Plug in the charger soon.", icon="battery-warn")
select("power")
check("coming-back-shows-what-it-is-now", True, "12%" in words(app.page_boxes["power"]))
check("coming-back-has-one-timer", True, app.power_timer is not None)
select("power")
select("about")
select("power")
check("going-in-and-out-leaves-one-timer", True, app.power_timer is not None)

# the card is gone when the battery is
with open(answer, "w") as handle:
    handle.write(json.dumps({"present": False}) + "\n")
select("about")
select("power")
check("a-battery-taken-out-takes-the-card-away", ["Lock screen", "Log out", "Restart", "Shut down"], [words(r)[0] for r in rows(app.page_boxes["power"])])
check("a-battery-taken-out-ends-the-timer", None, app.power_timer)

# no program at all
saved = s.BATTERY
s.BATTERY = [os.path.join(work, "no-such-program")]
select("about")
select("power")
check("no-program-no-card", ["Lock screen", "Log out", "Restart", "Shut down"], [words(r)[0] for r in rows(app.page_boxes["power"])])
s.BATTERY = saved
