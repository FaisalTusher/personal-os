#!/usr/bin/python3
"""Opens the Mouse and touchpad page of the Settings window on a virtual screen, with the real look tool working in a
home folder of its own, and checks what the page shows and what each thing on it does: the two sliders (a mouse, a
touchpad), the number each starts at (what the look tool says), moving one of them (the look tool is asked once, for the
number it rests on, and the number lands in the settings file and in rc.xml), both at a time, the button that puts the
speeds back, a look tool that is not there, and that the Look page does not repeat these settings. Run by run-tests.sh
when GTK and Xvfb are there:
    xvfb-run -a python3 pointer-gui-test.py SETTINGS-PROGRAM WORK-FOLDER

WORK-FOLDER holds "home" (the account the look tool works in). Every line it prints is "ok NAME" or a line that says what
was wrong."""
import importlib.machinery
import importlib.util
import os
import re
import sys
import time

sys.dont_write_bytecode = True
settings_path, work = sys.argv[1:3]
home = os.path.join(work, "home")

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
            found.append("[%s]%s" % (part.get_label(), "" if part.get_sensitive() else "(off)"))
        elif isinstance(part, Gtk.Label) and part.get_text() and not isinstance(part.get_parent(), Gtk.Button):
            found.append(part.get_text())
    return found


def rows(widget):
    return [part for part in walk(widget) if isinstance(part, Gtk.Box) and part.get_style_context().has_class("row")]


def scale_of(box, name):
    for row in rows(box):
        if words(row)[:1] == [name]:
            for part in walk(row):
                if isinstance(part, Gtk.Scale):
                    return part
    return None


def button(box, label):
    for part in walk(box):
        if isinstance(part, Gtk.Button) and part.get_label() == label:
            return part
    return None


def read(*parts):
    try:
        with open(os.path.join(home, ".config", *parts), encoding="utf-8") as handle:
            return handle.read()
    except OSError:
        return ""


def chosen():
    found = {}
    for line in read("personal-os", "look.conf").splitlines():
        if line.strip() and not line.startswith("#") and "=" in line:
            name, value = line.split("=", 1)
            found[name.strip()] = value
    return found


def speeds():
    return re.findall(r'<device category="(default|touchpad)">\s*<pointerSpeed>([^<]*)</pointerSpeed>', read("labwc", "rc.xml"))


# ---- what the number of a setting is made of (no window needed) -------------------------------------------------------
check("speed-of-a-number", [0.0, -0.4, 0.75, 1.0, -1.0], [s.pointer_speed(t) for t in ("0\n", "-0.4", "0.75\n", "1", "-1")])
check("speed-out-of-range-is-held-at-the-end", [1.0, -1.0], [s.pointer_speed("7"), s.pointer_speed("-7")])
check("speed-that-is-not-a-number-is-0", [0.0, 0.0, 0.0, 0.0], [s.pointer_speed(t) for t in ("", "fast", "nan", "\n\n")])
check("speed-is-the-last-line", 0.5, s.pointer_speed("a note\n0.5"))
check("the-page-is-in-the-list", True, ("pointer", "Mouse and touchpad", "mouse") in s.PAGES)
check("the-page-follows-sound-and-screen", ["sound", "pointer", "wallpaper"], [p[0] for p in s.PAGES if p[0] in ("sound", "pointer", "wallpaper")])
check("the-page-is-asked-for-by-name", "pointer", s.parse_arguments(["pointer"])["page"])
check("the-icon-of-the-page-is-there", True, os.path.isfile(os.path.join(s.SHARE, "shell", "mouse.png")))
check("no-other-systems-name-in-the-rows", [], [t for _n, t, b in s.Settings.POINTER_ROWS if OTHER_SYSTEMS.search(t) or OTHER_SYSTEMS.search(b)])

# ---- what the page shows ---------------------------------------------------------------------------------------------------
app = s.Settings((Gtk, GLib, Gdk, GdkPixbuf, Pango), s.parse_arguments(["pointer"]))
pump(2.0)
page = app.page_boxes["pointer"]
check("the-page-is-shown", "pointer", app.stack.get_visible_child_name())
check("the-page-is-in-the-menu-at-the-left", True, any(getattr(entry, "page", "") == "pointer" for entry in app.menu.get_children()))
shown = words(page)
check("the-page-has-its-title", "Mouse and touchpad", shown[0])
check("the-rows-are-a-mouse-and-a-touchpad", ["Mouse", "Touchpad"], [words(r)[0] for r in rows(page)])
check("each-row-says-slower-and-faster", [True, True], [("Slower" in words(r) and "Faster" in words(r)) for r in rows(page)])
check("the-sliders-go-from-minus-1-to-1", [(-1.0, 1.0), (-1.0, 1.0)],
      [(scale_of(page, n).get_adjustment().get_lower(), scale_of(page, n).get_adjustment().get_upper()) for n in ("Mouse", "Touchpad")])
check("the-sliders-start-at-the-middle-for-a-new-account", [0.0, 0.0], [scale_of(page, n).get_value() for n in ("Mouse", "Touchpad")])
check("the-reset-button-is-there", True, button(page, "Use the speed that each device suggests") is not None)
check("no-other-systems-name-on-the-page", [], [w for w in shown if OTHER_SYSTEMS.search(w)])
check("opening-the-page-changes-nothing", ({}, [("default", "0"), ("touchpad", "0")]), (
    {k: v for k, v in chosen().items() if k.startswith("pointer.")}, speeds()))

# ---- moving a slider ------------------------------------------------------------------------------------------------------------
mouse = scale_of(page, "Mouse")
for step in (-0.1, -0.2, -0.3, -0.4):                                # a drag says many numbers
    mouse.set_value(step)
    pump(0.05)
check("a-drag-is-sent-once-for-the-number-it-rests-on", True,
      until(lambda: chosen().get("pointer.mouse.speed") == "-0.4", 15))
check("the-number-lands-in-rc-xml", [("default", "-0.4"), ("touchpad", "0")], until(lambda: speeds() == [("default", "-0.4"), ("touchpad", "0")], 10) and speeds())
check("the-touchpad-was-not-touched", None, chosen().get("pointer.touchpad.speed"))
touchpad = scale_of(page, "Touchpad")
touchpad.set_value(0.7)
check("the-touchpad-number-lands-in-the-file", True, until(lambda: chosen().get("pointer.touchpad.speed") == "0.7", 15))
until(lambda: speeds() == [("default", "-0.4"), ("touchpad", "0.7")], 10)
check("both-are-in-rc-xml", [("default", "-0.4"), ("touchpad", "0.7")], speeds())
check("the-page-says-nothing-when-it-worked", [], [w for w in words(page) if w.startswith("The speed")])

# both at a time: one look tool run, not two (a run at a time is what keeps the settings file whole)
mouse.set_value(0.3)
touchpad.set_value(-0.6)
check("both-at-a-time-both-land", True, until(lambda: chosen().get("pointer.mouse.speed") == "0.3" and chosen().get("pointer.touchpad.speed") == "-0.6", 15))
until(lambda: speeds() == [("default", "0.3"), ("touchpad", "-0.6")], 10)
check("both-at-a-time-in-rc-xml", [("default", "0.3"), ("touchpad", "-0.6")], speeds())

# ---- coming back to the page shows what was kept --------------------------------------------------------------------------------
for entry in app.menu.get_children():
    if entry.page == "wallpaper":
        app.menu.select_row(entry)
pump(1.0)
for entry in app.menu.get_children():
    if entry.page == "pointer":
        app.menu.select_row(entry)
pump(1.5)
page = app.page_boxes["pointer"]
check("the-sliders-show-what-was-kept", [0.3, -0.6], [round(scale_of(page, n).get_value(), 1) for n in ("Mouse", "Touchpad")])
check("opening-the-page-again-changes-nothing", ("0.3", "-0.6"), (chosen().get("pointer.mouse.speed"), chosen().get("pointer.touchpad.speed")))

# ---- the Look page does not repeat these settings ---------------------------------------------------------------------------------
for entry in app.menu.get_children():
    if entry.page == "look":
        app.menu.select_row(entry)
pump(2.5)
look_words = words(app.page_boxes["look"])
check("the-look-page-has-no-pointer-speed-rows", [], [w for w in look_words if w.startswith("Speed of a")])
check("the-look-page-has-no-pointer-group", [], [w for w in look_words if w == "Mouse and touchpad"])

# ---- the button that puts the speeds back ------------------------------------------------------------------------------------------
for entry in app.menu.get_children():
    if entry.page == "pointer":
        app.menu.select_row(entry)
pump(1.5)
page = app.page_boxes["pointer"]
button(page, "Use the speed that each device suggests").clicked()
check("reset-puts-both-back-in-the-file", True, until(lambda: "pointer.mouse.speed" not in chosen() and "pointer.touchpad.speed" not in chosen(), 15))
until(lambda: speeds() == [("default", "0"), ("touchpad", "0")], 10)
check("reset-puts-both-back-in-rc-xml", [("default", "0"), ("touchpad", "0")], speeds())
pump(1.0)
page = app.page_boxes["pointer"]
check("reset-puts-both-sliders-in-the-middle", [0.0, 0.0], [scale_of(page, n).get_value() for n in ("Mouse", "Touchpad")])
check("reset-leaves-the-page-with-two-rows", ["Mouse", "Touchpad"], [words(r)[0] for r in rows(page)])
check("a-slider-moved-after-a-reset-still-works", True, (scale_of(page, "Mouse").set_value(0.5) or True) and until(lambda: chosen().get("pointer.mouse.speed") == "0.5", 15))

# a move that was not sent yet is not sent after a reset (the reset is the last word)
page = app.page_boxes["pointer"]
scale_of(page, "Touchpad").set_value(0.9)
button(page, "Use the speed that each device suggests").clicked()
pump(2.5)
check("a-move-not-yet-sent-is-forgotten-by-a-reset", (None, None), (chosen().get("pointer.touchpad.speed"), chosen().get("pointer.mouse.speed")))

# ---- a look tool that is not there: the sliders say so and do nothing ---------------------------------------------------------------
saved = s.LOOK
s.LOOK = os.path.join(work, "no-such-look-tool")
app.fill_pointer(app.page_boxes["pointer"])
app.page_boxes["pointer"].show_all()
pump(0.5)
page = app.page_boxes["pointer"]
check("no-look-tool-the-sliders-are-off", [False, False], [scale_of(page, n).get_sensitive() for n in ("Mouse", "Touchpad")])
check("no-look-tool-the-page-says-so", True, any("could not be asked" in w for w in words(page)))
s.LOOK = saved
app.fill_pointer(app.page_boxes["pointer"])
app.page_boxes["pointer"].show_all()
pump(0.5)
check("the-look-tool-back-the-sliders-are-on", [True, True], [scale_of(app.page_boxes["pointer"], n).get_sensitive() for n in ("Mouse", "Touchpad")])
