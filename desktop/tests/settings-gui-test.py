#!/usr/bin/python3
"""Opens the Virtual PCs page of the Settings window on a virtual screen, with a made-up personal-os-vm, and
checks what the page shows and what each of its buttons asks of the program. Run by run-tests.sh when GTK
and Xvfb are there:  xvfb-run -a python3 settings-gui-test.py SETTINGS-PROGRAM WORK-FOLDER

Every line it prints is "ok NAME" or a line that says what was wrong ("FAIL NAME: ...")."""
import importlib.machinery
import importlib.util
import os
import sys
import time

sys.dont_write_bytecode = True
settings_path, work = sys.argv[1:3]
log = os.path.join(work, "vm.log")
os.environ["VM_GUI_LOG"] = log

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


def walk(widget):
    yield widget
    if isinstance(widget, Gtk.Container):
        for child in widget.get_children():
            yield from walk(child)


def words(widget):
    """-> every text in a widget: its labels, and its buttons as [Name] (or [Name](off) when they cannot be pressed)"""
    found = []
    for part in walk(widget):
        if isinstance(part, Gtk.Button):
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


def press(box, name, label):
    row = row_of(box, name)
    for part in walk(row) if row is not None else []:
        if isinstance(part, Gtk.Button) and part.get_label() == label:
            part.clicked()
            return True
    return False


def calls():
    try:
        return open(log).read().splitlines()
    except OSError:
        return []


def wait_for(line, seconds=6):
    end = time.time() + seconds
    while time.time() < end:
        pump(0.1)
        if line in calls():
            return True
    return False


app = s.Settings((Gtk, GLib, Gdk, GdkPixbuf, Pango), s.parse_arguments(["pcs"]))
pump(1.5)
page = app.page_boxes["pcs"]

# ---- what the page shows -----------------------------------------------------------------------------------------
shown = words(app.pcs_box)
check("shows-the-virtual-pcs", ["win", "test", "Ubuntu-24.04"], [w for w in shown if w in ("win", "test", "Ubuntu-24.04")])
check("rubbish-line-left-out", False, any("rubbish" in w for w in shown))
check("running-one-says-so", True, "Running" in words(row_of(app.pcs_box, "win")))
check("running-one-buttons", ["[Shut down]", "[Switch off]"], [w for w in words(row_of(app.pcs_box, "win")) if w.startswith("[")])
check("stopped-one-buttons", ["[Start]", "[Delete]"], [w for w in words(row_of(app.pcs_box, "test")) if w.startswith("[")])
check("line-under-the-name", "2.0 GB of memory, 2 processors, 812 MB on the disk", words(row_of(app.pcs_box, "test"))[1])
check("line-says-the-disc", True, "disc: Win11.iso" in words(row_of(app.pcs_box, "win"))[1])
check("layer-on-no-notice", False, any("Turn it on under Apps first" in w for w in words(page)))
new = [part for part in walk(page) if isinstance(part, Gtk.Button) and part.get_label() == "New from a disc image..."]
check("new-pc-button-usable", [True], [part.get_sensitive() for part in new])
check("page-keeps-a-timer", True, app.pcs_timer is not None)

# ---- what the buttons ask for ---------------------------------------------------------------------------------------
check("start-pressed", True, press(app.pcs_box, "test", "Start"))
check("start-asks-the-program", True, wait_for("start test"))
check("shut-down-pressed", True, press(app.pcs_box, "win", "Shut down"))
check("shut-down-asks-the-program", True, wait_for("stop win"))
questions = []
answer = [False]
app.ask = lambda title, text, **more: (questions.append((title, text, more.get("ok"), more.get("warning"))), answer[0])[1]
check("switch-off-pressed", True, press(app.pcs_box, "win", "Switch off"))
pump(1.0)
check("switch-off-asks-first", [("Switch win off at once?", "Switch off", True)], [(q[0], q[2], q[3]) for q in questions])
check("switch-off-refused-does-nothing", False, "stop win --force" in calls())
answer[0] = True
press(app.pcs_box, "win", "Switch off")
check("switch-off-asks-the-program", True, wait_for("stop win --force"))
questions.clear()
answer[0] = False
press(app.pcs_box, "test", "Delete")
pump(1.0)
check("delete-asks-first", True, len(questions) == 1 and "Delete test?" == questions[0][0] and "812 MB" in questions[0][1])
check("delete-refused-does-nothing", False, "delete test --yes" in calls())
answer[0] = True
press(app.pcs_box, "test", "Delete")
check("delete-asks-the-program", True, wait_for("delete test --yes"))
app.pc_launch([s.VM, "open", "/home/user/Downloads/Win11.iso"])
check("a-disc-image-is-opened", True, wait_for("open /home/user/Downloads/Win11.iso"))
check("nothing-else-was-asked", True, all(line == "list" or line.split()[0] in ("start", "stop", "delete", "open") for line in calls()))

# ---- when the program says no -------------------------------------------------------------------------------------
told = []
app.tell = lambda title, text, warning=False: told.append((title, text, warning))
open(log + ".fail", "w").close()
press(app.pcs_box, "win", "Shut down")
pump(1.5)
check("failure-is-told", True, len(told) == 1 and told[0][0] == "That did not work" and "made-up failure" in told[0][1] and told[0][2])
os.remove(log + ".fail")
open(log + ".nolist", "w").close()
app.load_pcs(True)
pump(1.5)
check("list-failure-is-said", True, any("could not be read" in w and "made-up failure" in w for w in words(app.pcs_box)))
os.remove(log + ".nolist")
app.load_pcs(True)
pump(1.5)
check("list-comes-back", True, row_of(app.pcs_box, "win") is not None)

# ---- leaving the page ---------------------------------------------------------------------------------------------------
before = row_of(app.pcs_box, "test")
app.load_pcs(False)
pump(1.0)
check("same-list-is-not-built-again", True, before is not None and row_of(app.pcs_box, "test") is before)
for entry in app.menu.get_children():
    if entry.page == "apps":
        app.menu.select_row(entry)
pump(0.5)
check("leaving-ends-the-timer", True, app.pcs_timer is None)

# ---- the layer is off -----------------------------------------------------------------------------------------------------
open(os.path.join(work, "root/var/lib/personal-os/modules/windows-pc"), "w").write("off\n")
for entry in app.menu.get_children():
    if entry.page == "pcs":
        app.menu.select_row(entry)
pump(1.5)
page = app.page_boxes["pcs"]
check("off-says-so", True, any("is off. Turn it on under Apps first." in w for w in words(page)))
new = [part for part in walk(page) if isinstance(part, Gtk.Button) and part.get_label() == "New from a disc image..."]
check("off-new-pc-button-not-usable", [False], [part.get_sensitive() for part in new])
check("off-still-lists", True, row_of(app.pcs_box, "win") is not None)
go = [part for part in walk(page) if isinstance(part, Gtk.Button) and part.get_label() == "Open Apps"]
check("off-has-a-way-to-apps", 1, len(go))
go[0].clicked()
pump(0.5)
check("open-apps-goes-there", "apps", app.stack.get_visible_child_name())
