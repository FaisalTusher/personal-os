#!/usr/bin/python3
"""Opens the Look page of the Settings window on a virtual screen, with the real look tool working in a home
folder of its own, and checks what the page shows and what each kind of control does: a colour, a number, a
switch, a choice, a text, a list, a look to choose, Undo, "Reset", "Reset this part", "Original look". Every
change is looked for where it ends up: in the settings file and in the files made from it. Run by
run-tests.sh when GTK and Xvfb are there:
    xvfb-run -a python3 look-gui-test.py SETTINGS-PROGRAM WORK-FOLDER

WORK-FOLDER holds "home" (the account the look tool works in) and "pkexec.log" (what the made-up password
window was asked to start). Every line it prints is "ok NAME" or a line that says what was wrong."""
import importlib.machinery
import importlib.util
import json
import os
import re
import subprocess
import sys
import time

sys.dont_write_bytecode = True
settings_path, work = sys.argv[1:3]
home = os.path.join(work, "home")
pkexec_log = os.path.join(work, "pkexec.log")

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
    """-> True as soon as the condition holds (the window is kept running meanwhile), False when it never does"""
    end = time.time() + seconds
    while time.time() < end:
        pump(0.1)
        try:
            if condition():
                return True
        except Exception:                                            # a file that is not there yet
            pass
    return False


def settle():
    """let the look tool finish what the window asked it, and the window bring its controls up to date"""
    pump(0.3)
    until(lambda: not app.look_working and app.look_timer is None and not app.look_pending, 15)
    pump(0.4)
    until(lambda: not app.look_working, 10)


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


def row_of(box, name):
    for row in rows(box):
        if words(row)[:1] == [name]:
            return row
    return None


def control(name, kind):
    row = row_of(page, name)
    for part in walk(row) if row is not None else []:
        if isinstance(part, kind):
            return part
    return None


def button(box, label):
    for part in walk(box):
        if isinstance(part, Gtk.Button) and part.get_label() == label:
            return part
    return None


def hexed(rgba):
    return "#%02x%02x%02x" % tuple(int(round(value * 255)) for value in (rgba.red, rgba.green, rgba.blue))


def rgba_of(text):
    rgba = Gdk.RGBA()
    rgba.parse(text)
    return rgba


def read(*parts):
    try:
        with open(os.path.join(home, ".config", *parts), encoding="utf-8") as handle:
            return handle.read()
    except OSError:
        return ""


def chosen():
    """-> {setting: value} of what the settings file holds"""
    found = {}
    for line in read("personal-os", "look.conf").splitlines():
        if line.strip() and not line.startswith("#") and "=" in line:
            name, value = line.split("=", 1)
            found[name.strip()] = value
    return found


def look_json():
    done = subprocess.run([os.environ["PERSONAL_OS_LOOK"], "list", "--json"], capture_output=True, text=True, timeout=30)
    return json.loads(done.stdout)


app = s.Settings((Gtk, GLib, Gdk, GdkPixbuf, Pango), s.parse_arguments(["look"]))
pump(2.5)
page = app.page_boxes["look"]
told = []
app.tell = lambda title, text, warning=False: told.append((title, text, warning))
state = look_json()

# ---- what the page shows ------------------------------------------------------------------------------------------
check("looks-to-choose", ["dawn", "daylight", "midnight", "forest"], list(app.look_presets))
check("look-in-use-is-marked", ["dawn"], [n for n, b in app.look_presets.items() if b.get_active()])
folds = [part.get_label() for part in walk(page) if isinstance(part, Gtk.Expander)]
want = [g["title"] for g in state["groups"] if g["id"] not in ("desktop", "clock", "pointer") and any(k["group"] == g["id"] for k in state["keys"])]
check("a-fold-for-every-part", want + ["Your own additions"], folds)
check("every-setting-has-a-control", sorted(k["name"] for k in state["keys"] if k["name"] not in s.WALLPAPER_KEYS and not k["name"].startswith(("clock.", "pointer."))),
      sorted(app.look_widgets))
check("the-wallpaper-has-a-page-of-its-own", [], [row for row in ("Picture (JPEG or PNG)", "How the picture fills the screen")
                                                  if row_of(page, row) is not None])
check("the-look-page-has-the-button-to-it", True, button(page, "Change the wallpaper") is not None)
check("the-clock-has-a-page-of-its-own", [], [row for row in ("Colour of the hour (the short hand of the watch)", "Colour of the minutes (the long hand)",
                                                              "Colour of the seconds (the thin hand)", "Colour of the date", "Colour of AM or PM",
                                                              "Show the seconds") if row_of(page, row) is not None])
check("the-look-page-has-the-button-to-the-clock", True, button(page, "Change the clock") is not None)
shown = [w for w in words(page) if not w.startswith("[")]
check("no-other-systems-name-on-the-page", [], [w for w in shown if OTHER_SYSTEMS.search(w)])
check("page-keeps-the-buttons", True, all(button(page, label) is not None for label in (
    "Undo", "Original look", "Save as a file...", "Use a file...", "Open the folder")))

# ---- the Clock page (its rows are the ones of every other page) -------------------------------------------------------
look_page = page
button(look_page, "Change the clock").clicked()
check("the-button-opens-the-clock-page", True, until(lambda: app.stack.get_visible_child_name() == "clock"))
page = app.page_boxes["clock"]
check("clock-colours-are-there", [True] * 5, [row_of(page, n) is not None for n in (
    "Colour of the hour (the short hand of the watch)", "Colour of the minutes (the long hand)", "Colour of the seconds (the thin hand)",
    "Colour of the date", "Colour of AM or PM")])
check("hour-colour-shown", "#eef3fa", hexed(control("Colour of the hour (the short hand of the watch)", Gtk.ColorButton).get_rgba()))
check("unchanged-has-no-reset", False, app.look_widgets["clock.hour.color"]["reset"].get_visible())

# ---- a colour: the clock's hour ---------------------------------------------------------------------------------
picker = control("Colour of the hour (the short hand of the watch)", Gtk.ColorButton)
picker.set_rgba(rgba_of("#12ab34"))
picker.emit("color-set")
check("colour-reaches-the-settings-file", True, until(lambda: chosen().get("clock.hour.color") == "#12ab34"))
settle()
check("colour-reaches-the-rail", True, "#12ab34" in read("waybar", "style.css"))
check("changed-one-can-be-reset", True, app.look_widgets["clock.hour.color"]["reset"].get_visible())
check("control-shows-what-the-tool-holds", "#12ab34", hexed(control("Colour of the hour (the short hand of the watch)", Gtk.ColorButton).get_rgba()))
app.look_widgets["clock.hour.color"]["reset"].clicked()
check("reset-removes-the-choice", True, until(lambda: "clock.hour.color" not in chosen()))
settle()
check("reset-brings-the-original-back", "#eef3fa", hexed(control("Colour of the hour (the short hand of the watch)", Gtk.ColorButton).get_rgba()))
check("reset-hides-its-button", False, app.look_widgets["clock.hour.color"]["reset"].get_visible())
check("reset-takes-it-off-the-rail", False, "#12ab34" in read("waybar", "style.css"))

# ---- a number, a switch, a choice, a text -----------------------------------------------------------------------------
spin = control("Size of the digits (px); the watch is about twice as big", Gtk.SpinButton)
spin.set_value(21)
check("number-reaches-the-settings-file", True, until(lambda: chosen().get("clock.size") == "21"))
settle()
check("number-reaches-the-rail", True, "21px" in read("waybar", "style.css"))
switch = control("Show the seconds", Gtk.Switch)
switch.set_active(True)
check("switch-reaches-the-settings-file", True, until(lambda: chosen().get("clock.seconds") == "yes"))
settle()
check("switch-adds-the-seconds-to-the-rail", True, "clock#second" in read("waybar", "config"))
check("switch-stays-on", True, control("Show the seconds", Gtk.Switch).get_active())
combo = control("24 hours, or 12 with AM and PM", Gtk.ComboBoxText)
combo.set_active_id("12")
check("choice-reaches-the-settings-file", True, until(lambda: chosen().get("clock.hours") == "12"))
settle()
check("choice-stays", "12", control("24 hours, or 12 with AM and PM", Gtk.ComboBoxText).get_active_id())
check("rail-file-is-still-whole", True, bool(json.loads(read("waybar", "config"))))
entry = control("What the pointer resting on the clock shows", Gtk.Entry)
entry.set_text("%H:%M")
entry.emit("activate")
check("text-reaches-the-settings-file", True, until(lambda: chosen().get("clock.tooltip") == "%H:%M"))
settle()
check("no-complaint-so-far", [], told)
entry = control("What the pointer resting on the clock shows", Gtk.Entry)
entry.set_text('say "hi"')
entry.emit("activate")
check("a-text-that-cannot-be-used-is-told", True, until(lambda: len(told) == 1))
settle()
check("the-complaint-says-what-failed", True, len(told) == 1 and told[0][0] == "That did not work" and told[0][2])
check("the-refused-text-is-not-kept", "%H:%M", chosen().get("clock.tooltip"))
check("the-control-goes-back", "%H:%M", control("What the pointer resting on the clock shows", Gtk.Entry).get_text())
check("rail-file-is-whole-after-a-refusal", True, bool(json.loads(read("waybar", "config"))))
told.clear()
# back to the Look page for the rest
app.go_to("look")
check("the-look-page-is-shown-again", True, until(lambda: app.stack.get_visible_child_name() == "look"))
page = look_page

def on_the_rail():
    """-> everything that the rail shows: a bar along the bottom has a list at each end, a strip at the side one in the middle"""
    config = json.loads(read("waybar", "config"))
    return config.get("modules-left", []) + config.get("modules-center", []) + config.get("modules-right", [])


# ---- the accent colours, a list of what is on the rail ------------------------------------------------------------------
coral = [part for part in walk(page) if isinstance(part, Gtk.Button) and part.get_style_context().has_class("colour-coral")]
check("accent-buttons-are-there", 1, len(coral))
coral[0].clicked()
check("accent-reaches-the-settings-file", True, until(lambda: chosen().get("color.accent") == "#ff6f5e"))
settle()
check("accent-is-on-the-rail", True, "#ff6f5e" in read("waybar", "style.css"))
check("accent-shown-in-its-colour-button", "#ff6f5e", hexed(control("Accent colour (marks, chosen entries, buttons that confirm)", Gtk.ColorButton).get_rgba()))
power = [part for part in walk(row_of(page, "What is on the taskbar, in this order")) if isinstance(part, Gtk.CheckButton) and part.get_label() == "power"]
check("rail-list-has-the-power-button", 1, len(power))
check("rail-list-has-it-off-from-the-start", [False], [part.get_active() for part in power])
power[0].set_active(True)
check("rail-list-reaches-the-settings-file", True, until(lambda: "power" in chosen().get("rail.items", "").split(",")))
settle()
check("rail-list-puts-it-on-the-rail", True, "custom/power" in on_the_rail())
power = [part for part in walk(row_of(page, "What is on the taskbar, in this order")) if isinstance(part, Gtk.CheckButton) and part.get_label() == "power"]
check("rail-list-shows-it-on", [True], [part.get_active() for part in power])
power[0].set_active(False)
check("rail-list-takes-it-off-again", True, until(lambda: "rail.items" not in chosen()))        # the look's own list again: nothing to keep
settle()
check("rail-list-takes-it-off-the-rail", False, "custom/power" in on_the_rail())

# ---- a look to choose, Undo, "Reset this part", "Original look" ---------------------------------------------------------------
before = app.provider.to_string()
app.look_presets["daylight"].clicked()
check("look-reaches-the-settings-file", True, until(lambda: chosen().get("preset") == "daylight"))
settle()
check("look-is-marked", ["daylight"], [n for n, b in app.look_presets.items() if b.get_active()])
check("look-recolours-this-window", True, app.provider.to_string() != before)
check("look-takes-the-changes-away", False, "color.accent" in chosen())
check("look-changes-the-rail", True, "#ff6f5e" not in read("waybar", "style.css"))
button(page, "Undo").clicked()
check("undo-takes-the-look-back", True, until(lambda: chosen().get("preset", "dawn") == "dawn"))
settle()
check("undo-brings-the-changes-back", "#ff6f5e", chosen().get("color.accent"))
check("undo-marks-the-look", ["dawn"], [n for n, b in app.look_presets.items() if b.get_active()])
check("clock-settings-were-changed", True, any(name.startswith("clock.") for name in chosen()))
button(look_page, "Change the clock").clicked()
check("the-clock-page-for-its-reset", True, until(lambda: app.stack.get_visible_child_name() == "clock"))
button(app.page_boxes["clock"], "Reset this part").clicked()
check("reset-this-part-clears-the-clock", True, until(lambda: not any(name.startswith("clock.") for name in chosen())))
settle()
check("reset-this-part-keeps-the-rest", "#ff6f5e", chosen().get("color.accent"))
app.go_to("look")
check("the-look-page-is-shown-once-more", True, until(lambda: app.stack.get_visible_child_name() == "look"))
asked = []
app.ask = lambda title, text, **more: (asked.append(title), True)[1]
button(page, "Original look").clicked()
check("original-look-asks-first", True, until(lambda: len(asked) == 1))
check("original-look-clears-every-choice", True, until(lambda: set(chosen()) <= {"preset"} and chosen().get("preset", "dawn") == "dawn"))
settle()
check("original-look-puts-the-rail-back", True, "#ff6f5e" not in read("waybar", "style.css") and "clock#second" not in read("waybar", "config"))
app.ask = lambda title, text, **more: (asked.append(title), False)[1]
app.look_presets["midnight"].clicked()
check("a-look-chosen-again", True, until(lambda: chosen().get("preset") == "midnight"))
settle()
button(page, "Original look").clicked()
pump(1.0)
check("original-look-refused-changes-nothing", "midnight", chosen().get("preset"))
app.ask = lambda title, text, **more: (asked.append(title), True)[1]

# ---- the login screen and the folder for your own additions ---------------------------------------------------------------
login = [part for part in walk(page) if isinstance(part, Gtk.Expander) and part.get_label() == "Login screen"]
check("login-fold-is-there", 1, len(login))
button(login[0], "Use this look on the login screen").clicked()
check("login-asks-the-password-window", True, until(lambda: os.path.exists(pkexec_log) and open(pkexec_log).read().strip().endswith("login apply")))
check("login-says-so", True, until(lambda: any(t[0] in ("Login screen", "That did not work") for t in told)))
told.clear()
real_which = s.shutil.which
s.shutil.which = lambda name, *more, **kw: None            # nothing to open a folder with: the window says where it is
button(page, "Open the folder").clicked()
pump(1.5)
s.shutil.which = real_which
check("own-additions-folder-is-told", True, len(told) == 1 and told[0][0] == "Your own additions" and told[0][1].endswith("/personal-os/custom"))
check("own-additions-folder-exists", True, os.path.isdir(os.path.join(home, ".config", "personal-os", "custom")))
settle()
check("nothing-was-left-undone", False, app.look_working or bool(app.look_pending))
button(page, "Change the wallpaper").clicked()
check("the-button-opens-the-wallpaper-page", True, until(lambda: app.stack.get_visible_child_name() == "wallpaper"))
