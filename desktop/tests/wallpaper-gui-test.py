#!/usr/bin/python3
"""Opens the Wallpaper page of the Settings window on a virtual screen, with the real look tool working in a home
folder of its own, and checks what the page shows and what each thing on it does: the ready-made pictures (their
names, their small pictures, which one is marked), pressing one, going back to the Personal OS picture, a picture
of your own, a file that is not a picture, a picture that is not there any more, the colour behind the picture and
the way it fills the screen; also the Look page, which has no wallpaper rows any more but a button to this page.
Every change is looked for where it ends up: in the settings file. Run by run-tests.sh when GTK and Xvfb are there:
    xvfb-run -a python3 wallpaper-gui-test.py SETTINGS-PROGRAM WORK-FOLDER

WORK-FOLDER holds "home" (the account the look tool works in). PERSONAL_OS_WALLPAPERS is the folder of the ready-made
pictures. Every line it prints is "ok NAME" or a line that says what was wrong."""
import importlib.machinery
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import time

sys.dont_write_bytecode = True
settings_path, work = sys.argv[1:3]
home = os.path.join(work, "home")
pictures_folder = os.environ["PERSONAL_OS_WALLPAPERS"]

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


def tile_words(tile):
    return [part.get_text() for part in walk(tile) if isinstance(part, Gtk.Label)]


def marked():
    """-> the titles of the pictures that are marked as the one in use"""
    return [tile_words(tile)[0] for tile, _path, _image in app.wallpaper_parts["tiles"] if tile.get_style_context().has_class("chosen")]


def tile_of(title):
    for tile, path, _image in app.wallpaper_parts["tiles"]:
        if tile_words(tile)[0] == title:
            return tile, path
    return None, None


def picture_file(path, width=64, height=36):
    pixbuf = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, width, height)
    pixbuf.fill(0x336699ff)
    pixbuf.savev(path, "png", [], [])


# ---- the lists the page is made from (no window needed) -------------------------------------------------------------
index = [line.split("|") for line in open(os.path.join(pictures_folder, "index.txt"), encoding="utf-8").read().splitlines()
         if line and not line.startswith("#")]
titles = [title for _name, title, _about in index]
listed = s.wallpaper_list(pictures_folder)
check("list-follows-the-index", [os.path.join(pictures_folder, name) for name, _t, _a in index], [path for path, _t, _a in listed])
check("list-has-the-titles-and-lines", [(t, a) for _n, t, a in index], [(t, a) for _p, t, a in listed])
check("there-are-eleven-ready-made-pictures", 11, len(listed))
check("every-picture-is-a-jpeg-of-2560-by-1440", [("jpeg", 2560, 1440)] * len(listed),
      [(GdkPixbuf.Pixbuf.get_file_info(path)[0].get_name(), GdkPixbuf.Pixbuf.get_file_info(path)[1], GdkPixbuf.Pixbuf.get_file_info(path)[2])
       for path, _t, _a in listed])
check("the-pictures-are-small", True, sum(os.path.getsize(path) for path, _t, _a in listed) < 1500000)
check("no-two-pictures-are-the-same", len(listed), len({open(path, "rb").read() for path, _t, _a in listed}))
check("no-other-systems-name-in-the-list", [], [t for _p, t, a in listed if OTHER_SYSTEMS.search(t) or OTHER_SYSTEMS.search(a)])

tmp = os.path.join(work, "lists")
shutil.rmtree(tmp, ignore_errors=True)                           # (so that the test can be run again in the same folder)
os.makedirs(tmp)
for name in ("one.jpg", "two.png", "three.jpg", "real.jpg"):
    picture_file(os.path.join(tmp, name))
os.symlink(os.path.join(tmp, "real.jpg"), os.path.join(tmp, "link.jpg"))
with open(os.path.join(tmp, "index.txt"), "w", encoding="utf-8") as handle:
    handle.write("# a comment\n"
                 "two.png|Second|The second one\n"
                 "one.jpg|First|The first one\n"
                 "missing.jpg|Missing|There is no such file\n"
                 "link.jpg|Link|A link is not used\n"
                 "../one.jpg|Away|Out of the folder\n"
                 "three.jpg|Only two words\n"
                 "three.jpg|" + "T" * 50 + "|" + "L" * 120 + "\n"
                 "not-a-picture.txt|Text|Not a picture\n"
                 "\n")
got = s.wallpaper_list(tmp)
check("list-keeps-the-order-of-the-index", ["two.png", "one.jpg", "three.jpg"], [os.path.basename(p) for p, _t, _a in got])
check("list-leaves-out-what-is-not-right", ["Second", "First"], [t for _p, t, _a in got][:2])
check("list-cuts-long-titles-and-lines", (30, 80), (len(got[2][1]), len(got[2][2])))
os.unlink(os.path.join(tmp, "index.txt"))
got = s.wallpaper_list(tmp)
check("list-without-an-index-has-the-pictures-by-name", ["one.jpg", "real.jpg", "three.jpg", "two.png"], [os.path.basename(p) for p, _t, _a in got])
check("list-without-an-index-makes-titles", ["One", "Real", "Three", "Two"], [t for _p, t, _a in got])
check("list-of-no-folder-is-empty", [], s.wallpaper_list(os.path.join(work, "no-such-folder")))
check("words-of-the-original", ("Personal OS", "the original"), s.wallpaper_words("", [("/a/default.jpg", "Personal OS", "the original"), ("/b/x.jpg", "X", "an x")]))
check("words-of-a-ready-made-one", ("X", "an x"), s.wallpaper_words("/b/x.jpg", [("/a/default.jpg", "Personal OS", "the original"), ("/b/x.jpg", "X", "an x")]))
check("words-of-a-picture-of-your-own", ("me.png", "A picture of your own, from /home/me"),
      s.wallpaper_words("/home/me/me.png", [("/a/default.jpg", "Personal OS", "the original")]))
check("words-of-a-picture-at-the-top", "A picture of your own, from /", s.wallpaper_words("/me.png", [("/a/d.jpg", "P", "o")])[1])
check("the-page-comes-before-the-look", ["wallpaper", "look"], [p[0] for p in s.PAGES if p[0] in ("wallpaper", "look")])
check("the-page-is-asked-for-by-name", "wallpaper", s.parse_arguments(["wallpaper"])["page"])
request = os.path.join(work, "request.json")                      # a second start of the program asks the open window for a page
with open(request, "w", encoding="utf-8") as handle:
    handle.write(json.dumps({"page": "wallpaper"}))
check("an-open-window-can-be-asked-for-the-page", "wallpaper", (s.read_request(request, [p[0] for p in s.PAGES]) or {}).get("page"))

# ---- what the page shows ---------------------------------------------------------------------------------------------
opened = []
s.Settings.on_wallpaper = lambda self, *_: opened.append(True)      # the file chooser is made up: it says that it was asked for
app = s.Settings((Gtk, GLib, Gdk, GdkPixbuf, Pango), s.parse_arguments(["wallpaper"]))
pump(2.5)
page = app.page_boxes["wallpaper"]
told = []
app.tell = lambda title, text, warning=False: told.append((title, text, warning))
check("the-page-is-the-one-shown", "wallpaper", app.stack.get_visible_child_name())
check("the-page-is-in-the-list-at-the-left", True, any(getattr(entry, "page", "") == "wallpaper" for entry in app.menu.get_children()))
check("the-page-has-an-icon-in-the-list", True, any(name == "wallpaper.png" and image.get_pixbuf() is not None for image, name in app.side_icons))
empty = os.path.join(work, "no-icons")
os.makedirs(empty, exist_ok=True)
saved_icons, app.icons = app.icons, empty                      # a look that has not made its own copy of the new icon yet
check("an-icon-the-look-has-no-copy-of-comes-from-the-system", True, app.picture("wallpaper.png", 22).get_pixbuf() is not None)
check("an-icon-nobody-has-is-empty", None, app.picture("no-such-icon.png", 22).get_pixbuf())
check("an-icon-asked-for-in-a-folder-is-not-looked-for-elsewhere", None, app.picture("wallpaper.png", 22, folder=empty).get_pixbuf())
app.icons = saved_icons
shown = words(page)
check("the-page-has-its-title", "Wallpaper", shown[0])
check("no-other-systems-name-on-the-page", [], [w for w in shown if not w.startswith("[") and OTHER_SYSTEMS.search(w)])
parts = app.wallpaper_parts
tiles = parts["tiles"]
check("a-picture-for-each-and-the-one-that-came-with-the-system", ["Personal OS"] + titles, [tile_words(tile)[0] for tile, _p, _i in tiles])
check("twelve-pictures-to-press", 12, len(tiles))
check("the-first-picture-is-the-one-that-came-with-the-system", look_json()["default_wallpaper"], tiles[0][1])
check("the-rest-are-the-ready-made-ones", [path for path, _t, _a in listed], [path for _tile, path, _i in tiles[1:]])
check("the-one-in-use-is-marked", ["Personal OS"], marked())
check("the-name-of-the-one-in-use", "Personal OS", parts["title"].get_text())
check("the-line-about-the-one-in-use", "The picture that came with the system", parts["about"].get_text())
check("the-small-pictures-come", True, until(lambda: all(image.get_pixbuf() is not None for _t, _p, image in tiles), 20))
sizes = [(image.get_pixbuf().get_width(), image.get_pixbuf().get_height()) for _t, _p, image in tiles]
check("the-small-pictures-fit-their-place", True, all(0 < w <= s.WALLPAPER_TILE[0] and 0 < h <= s.WALLPAPER_TILE[1] for w, h in sizes))
check("the-ready-made-ones-are-in-proportion", {(176, 99)}, set(sizes[1:]))
check("the-preview-comes", True, until(lambda: parts["preview"].get_pixbuf() is not None, 20))
check("the-preview-fits-its-place", True, parts["preview"].get_pixbuf().get_width() <= s.WALLPAPER_PREVIEW[0]
      and parts["preview"].get_pixbuf().get_height() <= s.WALLPAPER_PREVIEW[1])
check("every-picture-has-a-hint", [True] * 12, [bool(tile.get_tooltip_text()) for tile, _p, _i in tiles])
check("the-picture-of-your-own-button-is-there", True, button(page, "Choose a picture of your own...") is not None)
check("the-two-other-settings-are-there", [True, True], [row_of(page, n) is not None for n in ("Colour behind the picture", "How the picture fills the screen")])
check("the-old-picture-row-is-not-here-twice", None, row_of(page, "Picture (JPEG or PNG)"))
check("the-page-has-a-control-for-each-of-its-settings", True, set(s.WALLPAPER_KEYS) <= set(app.look_widgets))

# ---- the button for a picture of your own opens the chooser (which is made up here) ------------------------------------
check("the-chooser-is-not-opened-by-itself", [], opened)
button(page, "Choose a picture of your own...").clicked()
check("the-button-for-a-picture-of-your-own-opens-the-chooser", [True], opened)

# ---- pressing a ready-made picture ----------------------------------------------------------------------------------------
dusk, dusk_path = tile_of("Dusk")
dusk.clicked()
check("a-picture-pressed-reaches-the-settings-file", True, until(lambda: chosen().get("wallpaper") == dusk_path))
settle()
check("the-chosen-one-is-the-one-in-the-ready-made-folder", pictures_folder, os.path.dirname(chosen().get("wallpaper", "")))
check("the-mark-moves", ["Dusk"], marked())
check("the-name-follows", "Dusk", parts["title"].get_text())
check("the-line-follows", "Purple sky, a peach sun low at the left", parts["about"].get_text())
check("the-preview-is-asked-for-the-new-picture", dusk_path, parts["loaded"])
check("the-look-tool-holds-it-too", dusk_path, [k["value"] for k in look_json()["keys"] if k["name"] == "wallpaper"][0])
check("no-complaint-so-far", [], told)
midnight, midnight_path = tile_of("Midnight")
midnight.clicked()
check("another-picture-replaces-it", True, until(lambda: chosen().get("wallpaper") == midnight_path))
settle()
check("only-the-new-one-is-marked", ["Midnight"], marked())

# ---- how it fills the screen, and the colour behind it -----------------------------------------------------------------------
combo = control(page, "How the picture fills the screen", Gtk.ComboBoxText)
check("the-way-it-fills-is-fill", "fill", combo.get_active_id())
combo.set_active_id("fit")
check("the-way-it-fills-reaches-the-settings-file", True, until(lambda: chosen().get("wallpaper.mode") == "fit"))
settle()
check("the-way-it-fills-stays", "fit", control(page, "How the picture fills the screen", Gtk.ComboBoxText).get_active_id())
check("the-picture-stays-when-the-way-changes", midnight_path, chosen().get("wallpaper"))
check("the-changed-way-can-be-reset", True, app.look_widgets["wallpaper.mode"]["reset"].get_visible())
app.look_widgets["wallpaper.mode"]["reset"].clicked()
check("reset-takes-the-way-back", True, until(lambda: "wallpaper.mode" not in chosen()))
settle()
check("reset-shows-fill-again", "fill", control(page, "How the picture fills the screen", Gtk.ComboBoxText).get_active_id())
picker = control(page, "Colour behind the picture", Gtk.ColorButton)
rgba = Gdk.RGBA()
rgba.parse("#12ab34")
picker.set_rgba(rgba)
picker.emit("color-set")
check("the-colour-behind-reaches-the-settings-file", True, until(lambda: chosen().get("wallpaper.color") == "#12ab34"))
settle()
check("the-picture-stays-when-the-colour-changes", midnight_path, chosen().get("wallpaper"))
app.look_widgets["wallpaper.color"]["reset"].clicked()
check("reset-takes-the-colour-back", True, until(lambda: "wallpaper.color" not in chosen()))
settle()

# ---- back to the picture that came with the system ----------------------------------------------------------------------------
original, original_path = tile_of("Personal OS")
original.clicked()
check("the-original-picture-takes-the-choice-away", True, until(lambda: "wallpaper" not in chosen()))
settle()
check("the-mark-goes-back", ["Personal OS"], marked())
check("the-name-goes-back", "Personal OS", parts["title"].get_text())
check("the-preview-is-asked-for-the-original", original_path, parts["loaded"])

# ---- a picture of your own ----------------------------------------------------------------------------------------------------------
own_folder = os.path.join(work, "my pictures")
os.makedirs(own_folder, exist_ok=True)
own = os.path.join(own_folder, "me on the beach.png")
picture_file(own, 200, 100)
app.look_run(["wallpaper", own])                          # what the chooser asks for when a picture is chosen
check("a-picture-of-your-own-reaches-the-settings-file", True, until(lambda: chosen().get("wallpaper") == own))
settle()
check("no-ready-made-picture-is-marked-for-it", [], marked())
check("its-name-is-the-file-name", "me on the beach.png", parts["title"].get_text())
check("its-line-says-where-it-is-from", "A picture of your own, from %s" % own_folder, parts["about"].get_text())
check("its-preview-is-asked-for", own, parts["loaded"])
check("its-preview-shows-it-in-proportion", True, until(lambda: parts["preview"].get_pixbuf() is not None
                                                         and (parts["preview"].get_pixbuf().get_width(), parts["preview"].get_pixbuf().get_height()) == (320, 160)))
check("the-look-tool-holds-it-too", own, [k["value"] for k in look_json()["keys"] if k["name"] == "wallpaper"][0])

# ---- a file that is not a picture ------------------------------------------------------------------------------------------------------
text_file = os.path.join(own_folder, "notes.txt")
with open(text_file, "w", encoding="utf-8") as handle:
    handle.write("not a picture\n")
told.clear()
app.look_run(["wallpaper", text_file])
check("a-file-that-is-not-a-picture-is-told", True, until(lambda: len(told) == 1))
settle()
check("the-complaint-says-so", True, len(told) == 1 and told[0][0] == "That did not work" and told[0][2] and "not a JPEG or PNG" in told[0][1])
check("the-refused-file-is-not-kept", own, chosen().get("wallpaper"))
check("the-page-still-shows-the-picture-of-your-own", "me on the beach.png", parts["title"].get_text())
told.clear()

# ---- a picture that is not there any more (a stick that was taken out) -------------------------------------------------------------------------
os.rename(own, own + ".away")
app.look_refresh()
check("a-missing-picture-shows-the-original", True, until(lambda: parts["title"].get_text() == "Personal OS"))
check("a-missing-picture-is-kept-as-the-choice", own, chosen().get("wallpaper"))
check("the-original-is-marked-meanwhile", ["Personal OS"], marked())
os.rename(own + ".away", own)
app.look_refresh()
check("the-picture-is-used-again-when-it-is-back", True, until(lambda: parts["title"].get_text() == "me on the beach.png"))

# ---- the Look page: no wallpaper rows, a button to this page ---------------------------------------------------------------------------------
app.go_to("look")
look_page = app.page_boxes["look"]
check("the-look-page-is-shown", True, until(lambda: app.stack.get_visible_child_name() == "look"))
check("the-look-page-has-no-picture-row", None, row_of(look_page, "Picture (JPEG or PNG)"))
check("the-look-page-has-no-fill-row", None, row_of(look_page, "How the picture fills the screen"))
check("the-look-page-has-a-button-for-the-wallpaper", True, button(look_page, "Change the wallpaper") is not None)
check("the-wallpaper-settings-are-still-looked-after", True, set(s.WALLPAPER_KEYS) <= set(app.look_widgets))
check("the-look-page-has-all-its-other-settings",
      sorted(k["name"] for k in look_json()["keys"] if k["name"] not in s.WALLPAPER_KEYS and not k["name"].startswith((s.CLOCK_PREFIX, "pointer."))),
      sorted(n for n in app.look_widgets if n not in s.WALLPAPER_KEYS and not n.startswith(s.CLOCK_PREFIX)))
check("the-look-page-has-no-wallpaper-fold", False, any(isinstance(w, Gtk.Expander) and w.get_label() == "Wallpaper" for w in walk(look_page)))
shown = [w for w in words(look_page) if not w.startswith("[")]
check("no-other-systems-name-on-the-look-page", [], [w for w in shown if OTHER_SYSTEMS.search(w)])
# a change made while the other page is shown reaches this page's controls too
app.look_run(["wallpaper", dusk_path])
check("a-change-from-elsewhere-reaches-the-settings-file", True, until(lambda: chosen().get("wallpaper") == dusk_path))
settle()
check("the-wallpaper-page-follows-it", ("Dusk", ["Dusk"]), (parts["title"].get_text(), marked()))
button(look_page, "Change the wallpaper").clicked()
check("the-button-opens-the-wallpaper-page", True, until(lambda: app.stack.get_visible_child_name() == "wallpaper"))
page = app.page_boxes["wallpaper"]
parts = app.wallpaper_parts
check("the-page-is-made-again-with-the-picture-in-use", ("Dusk", ["Dusk"]), (parts["title"].get_text(), marked()))
check("the-small-pictures-are-kept-and-shown-at-once", True, all(image.get_pixbuf() is not None for _t, _p, image in parts["tiles"]))
check("one-page-still-has-one-control-for-each-setting", True, all(row_of(page, n) is not None for n in
                                                                  ("Colour behind the picture", "How the picture fills the screen")))
check("the-old-picture-row-is-still-not-here", None, row_of(page, "Picture (JPEG or PNG)"))
settle()
check("nothing-was-left-undone", False, app.look_working or bool(app.look_pending))
