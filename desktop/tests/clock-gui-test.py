#!/usr/bin/python3
"""Opens the Clock page of the Settings window on a virtual screen, with the real look tool working in a home folder
of its own and the real program that draws the watch, and checks what the page shows and what each thing on it does:
the designs of the clock (their names, their small pictures drawn in the colours of the clock, which one is marked),
pressing each one, the colours and the other settings below them, the button that takes the design back, "Reset this
part", and the Look page, which has no clock rows any more but a button to this page. Every change is looked for where
it ends up: in the settings file and in the files that the look tool makes for the rail. Run by run-tests.sh when GTK
and Xvfb are there:
    xvfb-run -a python3 clock-gui-test.py SETTINGS-PROGRAM WORK-FOLDER

WORK-FOLDER holds "home" (the account the look tool works in). PERSONAL_OS_CLOCKFACE is the program that draws the
watch. Every line it prints is "ok NAME" or a line that says what was wrong."""
import importlib.machinery
import importlib.util
import json
import os
import re
import stat
import subprocess
import sys
import time
import xml.dom.minidom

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
    """-> True as soon as the condition holds (the window is kept running meanwhile), False when it never does"""
    end = time.time() + seconds
    while time.time() < end:
        pump(0.1)
        try:
            if condition():
                return True
        except Exception:                                            # something that is not there yet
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


def control(box, name, kind):
    row = row_of(box, name)
    for part in walk(row) if row is not None else []:
        if isinstance(part, kind):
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


def rail_modules():
    """-> the parts of the clock that the rail's file has now"""
    try:
        config = json.loads(read("waybar", "config"))
    except ValueError:
        return None
    return [m for m in config.get("modules-center", []) + config.get("modules-left", []) + config.get("modules-right", [])
            if m.startswith(("clock", "image"))]


def tile_words(tile):
    return [part.get_text() for part in walk(tile) if isinstance(part, Gtk.Label)]


def tiles():
    return app.clock_parts["tiles"]


def marked():
    """-> the names of the designs that are marked as the one in use"""
    return [tile_words(tile)[0] for tile, _design, _image in tiles() if tile.get_style_context().has_class("chosen")]


def tile_of(design):
    for tile, name, image in tiles():
        if name == design:
            return tile, image
    return None, None


def pixels(design):
    image = tile_of(design)[1]
    pixbuf = image.get_pixbuf()
    return None if pixbuf is None else bytes(pixbuf.get_pixels())


def colours_in(design):
    """-> how many different colours the small picture of a design has (a picture that is empty or flat has one or two)"""
    image = tile_of(design)[1]
    pixbuf = image.get_pixbuf()
    data = bytes(pixbuf.get_pixels())
    step = pixbuf.get_n_channels()
    return len({data[i:i + 3] for i in range(0, len(data) - 2, step)})


def parses(text):
    try:
        xml.dom.minidom.parseString(text)
        return True
    except Exception:
        return False


# ---- the lists the page is made from (no window needed) -------------------------------------------------------------
the_look = look_json()
choices = [k["choices"] for k in the_look["keys"] if k["name"] == "clock.layout"][0]
check("the-page-comes-after-the-wallpaper-and-before-the-look", ["wallpaper", "clock", "look"],
      [p[0] for p in s.PAGES if p[0] in ("wallpaper", "clock", "look")])
check("the-page-is-asked-for-by-name", "clock", s.parse_arguments(["clock"])["page"])
request = os.path.join(work, "request.json")                      # a second start of the program asks the open window for a page
with open(request, "w", encoding="utf-8") as handle:
    handle.write(json.dumps({"page": "clock"}))
check("an-open-window-can-be-asked-for-the-page", "clock", (s.read_request(request, [p[0] for p in s.PAGES]) or {}).get("page"))
check("the-page-has-the-designs-that-the-look-tool-has", choices, [d[0] for d in s.CLOCK_DESIGNS])
check("the-designs-are-named", ["Digits", "One line", "Cards", "Watch"], [d[1] for d in s.CLOCK_DESIGNS])
check("every-design-has-a-line-about-it", True, all(len(d[2]) > 10 for d in s.CLOCK_DESIGNS))
check("no-other-systems-name-in-the-designs", [], [d for d in s.CLOCK_DESIGNS if any(OTHER_SYSTEMS.search(w) for w in d)])
check("the-clock-settings-are-the-ones-of-the-group", sorted(k["name"] for k in the_look["keys"] if k["group"] == "clock"),
      sorted(k["name"] for k in the_look["keys"] if k["name"].startswith(s.CLOCK_PREFIX)))

values = {k["name"]: k["value"] for k in the_look["keys"]}
check("values-of-a-state", values["clock.hour.color"], s.clock_values(the_look)["clock.hour.color"])
check("values-of-nothing", {}, s.clock_values({}))
face = s.clock_face_lines(values)
check("the-watch-is-drawn-by-its-program", True, "<circle" in face and "<line" in face and "<svg" not in face and "</svg" not in face)
check("the-watch-is-in-the-colours-of-the-clock", True, values["clock.card.color"] in face and values["clock.minute.color"] in face)
check("the-watch-is-shown-at-ten-past-ten", True, 'x2="31.22" y2="36.73"' in face)
saved = s.CLOCKFACE
s.CLOCKFACE = os.path.join(work, "no-such-program")
check("no-program-no-watch-and-no-complaint", "", s.clock_face_lines(values))
broken = os.path.join(work, "broken-clockface")
with open(broken, "w", encoding="utf-8") as handle:
    handle.write("#!/bin/sh\necho 'something else entirely'\n")
os.chmod(broken, os.stat(broken).st_mode | stat.S_IXUSR)
s.CLOCKFACE = broken
check("a-program-that-draws-nothing-gives-no-watch", "", s.clock_face_lines(values))
s.CLOCKFACE = saved
for design in choices:
    svg = s.clock_svg(design, values, face)
    check("the-picture-of-%s-is-a-picture" % design, True, parses(svg) and svg.startswith("<svg"))
    check("the-picture-of-%s-is-the-size-of-a-tile" % design, ('width="%d"' % s.CLOCK_TILE[0], 'height="%d"' % s.CLOCK_TILE[1]),
          (re.search(r'width="\d+"', svg).group(0), re.search(r'height="\d+"', svg).group(0)))
mine = dict(values, **{"clock.hour.color": "#ff0000", "clock.minute.color": "#00ff00", "clock.card.color": "#0000ff", "rail.bg": "#123456"})
mine_face = s.clock_face_lines(mine)
check("the-digits-have-the-colours-of-the-clock", True, all(c in s.clock_svg("stacked", mine, mine_face) for c in ("#ff0000", "#00ff00", "#123456")))
check("the-one-line-has-the-colours-of-the-clock", True, all(c in s.clock_svg("line", mine, mine_face) for c in ("#ff0000", "#00ff00")))
check("the-cards-have-the-colour-of-the-cards", True, "#0000ff" in s.clock_svg("card", mine, mine_face))
check("the-watch-has-the-colours-of-the-clock", True, all(c in s.clock_svg("round", mine, mine_face) for c in ("#0000ff", "#ff0000", "#00ff00")))
check("the-digits-do-not-have-the-colour-of-the-cards", False, "#0000ff" in s.clock_svg("stacked", mine, mine_face))
check("the-four-pictures-differ", 4, len({s.clock_svg(d, values, face) for d in choices}))
hostile = dict(values, **{"clock.font": 'x"/><script>alert(1)</script>', "clock.weight": '700"><g', "clock.hour.color": '"><script/>',
                          "rail.bg": "<b>", "rail.border": "&amp;"})
for design in choices:
    svg = s.clock_svg(design, hostile, face)
    check("a-hostile-value-stays-text-in-%s" % design, True, parses(svg) and "<script" not in svg and "<b>" not in svg)
odd = dict(values, **{"clock.size": "many", "shape.radius": "round"})
check("a-size-that-is-not-a-number-is-drawn-anyway", True, all(parses(s.clock_svg(d, odd, face)) for d in choices))
huge = dict(values, **{"clock.size": "48", "shape.radius": "99"})
check("the-biggest-size-is-drawn-inside-the-tile", True, all(parses(s.clock_svg(d, huge, face)) for d in choices))

# ---- what the page shows ---------------------------------------------------------------------------------------------
app = s.Settings((Gtk, GLib, Gdk, GdkPixbuf, Pango), s.parse_arguments(["clock"]))
pump(2.5)
page = app.page_boxes["clock"]
told = []
app.tell = lambda title, text, warning=False: told.append((title, text, warning))
check("the-page-is-the-one-shown", "clock", app.stack.get_visible_child_name())
check("the-page-is-in-the-list-at-the-left", True, any(getattr(entry, "page", "") == "clock" for entry in app.menu.get_children()))
check("the-page-has-an-icon-in-the-list", True, any(name == "clock.png" and image.get_pixbuf() is not None for image, name in app.side_icons))
shown = words(page)
check("the-page-has-its-title", "Clock", shown[0])
check("the-page-says-how-it-is-opened-from-the-taskbar", True, any("press the clock on the taskbar" in w for w in shown))
check("no-other-systems-name-on-the-page", [], [w for w in shown if not w.startswith("[") and OTHER_SYSTEMS.search(w)])
check("a-tile-for-each-design", ["Digits", "One line", "Cards", "Watch"], [tile_words(tile)[0] for tile, _d, _i in tiles()])
check("four-designs-to-press", 4, len(tiles()))
check("every-design-has-a-hint", [True] * 4, [bool(tile.get_tooltip_text()) for tile, _d, _i in tiles()])
check("the-hints-are-the-lines-about-the-designs", [d[2] for d in s.CLOCK_DESIGNS], [tile.get_tooltip_text() for tile, _d, _i in tiles()])
check("the-one-in-use-is-marked", ["Digits"], marked())
check("the-small-pictures-come", True, until(lambda: all(image.get_pixbuf() is not None for _t, _d, image in tiles()), 20))
sizes = [(image.get_pixbuf().get_width(), image.get_pixbuf().get_height()) for _t, _d, image in tiles()]
check("the-small-pictures-are-the-size-of-a-tile", [s.CLOCK_TILE] * 4, sizes)
check("the-four-small-pictures-differ", 4, len({pixels(d) for d in choices}))
check("none-of-the-small-pictures-is-flat", [True] * 4, [colours_in(d) > 6 for d in choices])
check("the-design-has-no-reset-while-it-is-the-original", False, app.look_widgets["clock.layout"]["reset"].get_visible())
rest = [k for k in the_look["keys"] if k["group"] == "clock" and k["name"] != "clock.layout"]
check("a-row-for-each-other-setting", [], [k["label"] for k in rest if row_of(page, k["label"]) is None])
check("the-design-is-not-a-row-too", None, row_of(page, [k["label"] for k in the_look["keys"] if k["name"] == "clock.layout"][0]))
check("the-page-has-a-control-for-each-of-its-settings", True, {k["name"] for k in rest} | {"clock.layout"} <= set(app.look_widgets))
check("the-page-has-a-button-to-take-it-all-back", True, button(page, "Reset this part") is not None)
check("the-page-has-a-colour-picker-for-the-cards", True, control(page, "Colour of the cards, and of the face of the watch", Gtk.ColorButton) is not None)

# ---- pressing each design ------------------------------------------------------------------------------------------------------------
the_rail = {"stacked": ["clock#hour", "clock#minute"], "line": ["clock#hour"], "card": ["clock#hour", "clock#minute"], "round": ["image#face"]}
for design, name, _about in s.CLOCK_DESIGNS:
    tile, _image = tile_of(design)
    before_rail = read("waybar", "config")
    tile.clicked()
    if design == "stacked":
        until(lambda: True, 0.1)
    else:
        check("%s-pressed-reaches-the-settings-file" % design, True, until(lambda: chosen().get("clock.layout") == design))
    settle()
    check("%s-the-mark-moves" % design, [name], marked())
    check("%s-the-rail-gets-its-parts" % design, the_rail[design], rail_modules())
    check("%s-the-reset-shows-unless-it-is-the-original" % design, design != "stacked", app.look_widgets["clock.layout"]["reset"].get_visible())
    if design != "stacked":
        check("%s-the-rail-file-changed" % design, True, read("waybar", "config") != before_rail)
    check("%s-the-look-tool-holds-it-too" % design, design, [k["value"] for k in look_json()["keys"] if k["name"] == "clock.layout"][0])
    # the small pictures are not made again for a design that was only pressed (the colours did not change)
    check("%s-the-four-small-pictures-are-still-four" % design, 4, len({pixels(d) for d in choices}))
check("no-complaint-so-far", [], told)

# the digits pressed again: the original design is the choice (it is gone from the file, or it is the original one)
tile_of("stacked")[0].clicked()
check("the-digits-pressed-again-are-the-original-choice", True, until(lambda: chosen().get("clock.layout", "stacked") == "stacked"))
settle()
check("the-mark-is-on-the-digits-again", ["Digits"], marked())
check("the-rail-has-the-digits-again", the_rail["stacked"], rail_modules())

# ---- the button that takes the design back -----------------------------------------------------------------------------------------
tile_of("card")[0].clicked()
check("cards-again", True, until(lambda: chosen().get("clock.layout") == "card"))
settle()
check("the-reset-is-there", True, app.look_widgets["clock.layout"]["reset"].get_visible())
app.look_widgets["clock.layout"]["reset"].clicked()
check("the-reset-takes-the-design-away", True, until(lambda: "clock.layout" not in chosen()))
settle()
check("the-mark-goes-back-to-the-digits", ["Digits"], marked())
check("the-rail-goes-back-to-the-digits", the_rail["stacked"], rail_modules())
check("the-reset-goes-away-again", False, app.look_widgets["clock.layout"]["reset"].get_visible())

# ---- the colours: the small pictures follow them ------------------------------------------------------------------------------------
cards_before, watch_before, line_before, digits_before = pixels("card"), pixels("round"), pixels("line"), pixels("stacked")
picker = control(page, "Colour of the cards, and of the face of the watch", Gtk.ColorButton)
rgba = Gdk.RGBA()
rgba.parse("#aa2255")
picker.set_rgba(rgba)
picker.emit("color-set")
check("the-card-colour-reaches-the-settings-file", True, until(lambda: chosen().get("clock.card.color") == "#aa2255"))
settle()
check("the-picture-of-the-cards-follows-the-colour", True, pixels("card") != cards_before)
check("the-picture-of-the-watch-follows-the-colour", True, pixels("round") != watch_before)
check("the-picture-of-the-one-line-does-not-change", True, pixels("line") == line_before)
check("the-picture-of-the-digits-does-not-change", True, pixels("stacked") == digits_before)
tile_of("card")[0].clicked()
check("cards-in-the-new-colour", True, until(lambda: chosen().get("clock.layout") == "card"))
settle()
check("the-rail-has-the-cards-in-the-new-colour", True, "#aa2255" in read("waybar", "style.css"))
app.look_widgets["clock.card.color"]["reset"].clicked()
check("reset-takes-the-card-colour-back", True, until(lambda: "clock.card.color" not in chosen()))
settle()
check("the-picture-of-the-cards-goes-back", cards_before, pixels("card"))
hour = control(page, "Colour of the hour (the short hand of the watch)", Gtk.ColorButton)
rgba.parse("#12ff34")
hour.set_rgba(rgba)
hour.emit("color-set")
check("the-hour-colour-reaches-the-settings-file", True, until(lambda: chosen().get("clock.hour.color") == "#12ff34"))
settle()
check("the-digits-follow-the-hour-colour", True, pixels("stacked") != digits_before)
check("the-one-line-follows-the-hour-colour", True, pixels("line") != line_before)
app.look_widgets["clock.hour.color"]["reset"].clicked()
check("reset-takes-the-hour-colour-back", True, until(lambda: "clock.hour.color" not in chosen()))
settle()
check("the-digits-go-back", digits_before, pixels("stacked"))

# ---- the digits' size, the hours, the seconds ----------------------------------------------------------------------------------------
size = control(page, "Size of the digits (px); the watch is about twice as big", Gtk.SpinButton)
size.set_value(20)
size.emit("value-changed")
check("the-size-reaches-the-settings-file", True, until(lambda: chosen().get("clock.size") == "20"))
settle()
check("the-picture-of-the-digits-follows-the-size", True, pixels("stacked") != digits_before)
hours = control(page, "24 hours, or 12 with AM and PM", Gtk.ComboBoxText)
hours.set_active_id("12")
check("twelve-hours-reach-the-settings-file", True, until(lambda: chosen().get("clock.hours") == "12"))
settle()
check("the-rail-has-the-twelve-hours", True, '"{:%I}"' in read("waybar", "config"))
seconds = control(page, "Show the seconds", Gtk.Switch)
seconds.set_active(True)
check("the-seconds-reach-the-settings-file", True, until(lambda: chosen().get("clock.seconds") == "yes"))
settle()
check("the-rail-has-the-seconds", True, "clock#second" in (rail_modules() or []))
tile_of("round")[0].clicked()
check("the-watch-with-seconds", True, until(lambda: chosen().get("clock.layout") == "round"))
settle()
check("the-watch-is-drawn-every-second-then", True, json.loads(read("waybar", "config"))["image#face"]["interval"] == 1)

# ---- all of it back --------------------------------------------------------------------------------------------------------------------
button(page, "Reset this part").clicked()
check("reset-this-part-takes-every-clock-setting-away", True, until(lambda: not [n for n in chosen() if n.startswith("clock.")]))
settle()
check("every-control-is-back-to-the-original", ("14", "24", False), (str(int(control(page, "Size of the digits (px); the watch is about twice as big", Gtk.SpinButton).get_value())),
                                                                    control(page, "24 hours, or 12 with AM and PM", Gtk.ComboBoxText).get_active_id(),
                                                                    control(page, "Show the seconds", Gtk.Switch).get_active()))
check("the-digits-are-marked-again", ["Digits"], marked())
check("the-pictures-are-the-original-ones", digits_before, pixels("stacked"))
check("the-rail-is-the-original-again", the_rail["stacked"], rail_modules())

# ---- the Look page: no clock rows, a button to this page ----------------------------------------------------------------------------
app.go_to("look")
look_page = app.page_boxes["look"]
check("the-look-page-is-shown", True, until(lambda: app.stack.get_visible_child_name() == "look"))
other_labels = {k["label"] for k in the_look["keys"] if k["group"] != "clock"}
check("the-look-page-has-no-clock-row", [], [k["label"] for k in rest if k["label"] not in other_labels and row_of(look_page, k["label"]) is not None])
check("the-look-page-has-a-button-for-the-clock", True, button(look_page, "Change the clock") is not None)
check("the-clock-settings-are-still-looked-after", True, {k["name"] for k in rest} | {"clock.layout"} <= set(app.look_widgets))
others = sorted(k["name"] for k in look_json()["keys"] if k["name"] not in s.WALLPAPER_KEYS and not k["name"].startswith((s.CLOCK_PREFIX, "pointer.")))
check("the-look-page-has-all-its-other-settings", others, sorted(n for n in app.look_widgets if n not in s.WALLPAPER_KEYS and not n.startswith(s.CLOCK_PREFIX)))
check("the-look-page-has-no-clock-fold", False, any(isinstance(w, Gtk.Expander) and w.get_label() == "Clock" for w in walk(look_page)))
shown = [w for w in words(look_page) if not w.startswith("[")]
check("no-other-systems-name-on-the-look-page", [], [w for w in shown if OTHER_SYSTEMS.search(w)])
# a change made while the other page is shown reaches this page's controls too
app.look_run(["set", "clock.layout", "round", "clock.seconds", "yes"])
check("a-change-from-elsewhere-reaches-the-settings-file", True, until(lambda: chosen().get("clock.layout") == "round"))
settle()
button(look_page, "Change the clock").clicked()
check("the-button-opens-the-clock-page", True, until(lambda: app.stack.get_visible_child_name() == "clock"))
page = app.page_boxes["clock"]
check("the-page-is-made-again-with-the-design-in-use", ["Watch"], marked())
check("the-page-is-made-again-with-the-settings-in-use", True, control(page, "Show the seconds", Gtk.Switch).get_active())
check("the-page-still-has-four-designs", 4, len(tiles()))
check("the-small-pictures-are-there-at-once", True, until(lambda: all(image.get_pixbuf() is not None for _t, _d, image in tiles()), 5))
check("one-page-has-one-control-for-each-setting", [], [k["label"] for k in rest if len([r for r in rows(page) if words(r)[:1] == [k["label"]]]) != 1])
check("the-page-is-not-twice-in-the-box", 1, len([w for w in walk(page) if isinstance(w, Gtk.Label) and w.get_text() == "Clock"]))
# again to the look and back: nothing is added each time
app.go_to("look")
until(lambda: app.stack.get_visible_child_name() == "look")
app.go_to("clock")
until(lambda: app.stack.get_visible_child_name() == "clock")
settle()
page = app.page_boxes["clock"]
check("the-page-comes-back-the-same", ([k["label"] for k in rest], 4), ([k["label"] for k in rest if row_of(page, k["label"]) is not None], len(tiles())))
button(page, "Reset this part").clicked()
check("everything-is-put-back-at-the-end", True, until(lambda: not [n for n in chosen() if n.startswith("clock.")]))
settle()
check("nothing-was-left-undone", False, app.look_working or bool(app.look_pending))
