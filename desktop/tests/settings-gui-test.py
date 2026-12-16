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
power_log = os.path.join(work, "power.log")
os.environ["PERSONAL_OS_POWER"] = os.path.join(work, "bin", "personal-os-power")      # a made-up one: it only writes down its word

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
open(os.path.join(work, "root/var/lib/personal-os/modules/vpc"), "w").write("off\n")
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

# ---- the Power page: Lock screen, Log out, Restart, Shut down - out of the front, each one's own question -----------------
for entry in app.menu.get_children():
    if entry.page == "power":
        app.menu.select_row(entry)
pump(1.0)
page = app.page_boxes["power"]
check("power-is-a-page-of-settings", ["apps", "installed", "pcs", "network", "bluetooth", "sound", "pointer", "wallpaper", "clock", "look", "updates", "power", "about"], [p[0] for p in s.PAGES])
check("power-page-is-shown", "power", app.stack.get_visible_child_name())
check("power-page-rows", ["Lock screen", "Log out", "Restart", "Shut down"], [words(r)[0] for r in rows(page)])
check("power-page-buttons", ["[Lock screen]", "[Log out]", "[Restart]", "[Shut down]"],
      [w for w in words(page) if w.startswith("[")])


def power_calls():
    try:
        return open(power_log).read().splitlines()
    except OSError:
        return []


def wait_for_power(line, seconds=6):
    end = time.time() + seconds
    while time.time() < end:
        pump(0.1)
        if line in power_calls():
            return True
    return False


questions = []
answer = [True]
app.ask = lambda title, text, **more: (questions.append((title, text, more.get("ok"), more.get("warning"))), answer[0])[1]
check("lock-pressed", True, press(page, "Lock screen", "Lock screen"))
check("lock-asks-the-program-at-once", True, wait_for_power("lock"))
check("lock-asks-no-question", [], questions)
for word, title, button in (("logout", "Log out", "Log out"), ("restart", "Restart", "Restart"), ("shutdown", "Shut down", "Shut down")):
    del questions[:]
    answer[0] = False
    check("%s-pressed" % word, True, press(page, title, button))
    pump(0.6)
    check("%s-asks-first" % word, [(title + " now?", button, True)], [(q[0], q[2], q[3]) for q in questions])
    check("%s-refused-does-nothing" % word, False, word in power_calls())
    answer[0] = True
    del questions[:]
    check("%s-pressed-again" % word, True, press(page, title, button))
    check("%s-asks-the-program" % word, True, wait_for_power(word))
check("power-page-asked-nothing-else", ["lock", "logout", "restart", "shutdown"], power_calls())

# ---- the About page: under the system's name stands who developed it ---------------------------------------------------
for entry in app.menu.get_children():
    if entry.page == "about":
        app.menu.select_row(entry)
pump(1.0)
page = app.page_boxes["about"]
check("about-page-is-shown", "about", app.stack.get_visible_child_name())
system_row = words(row_of(page, "System"))
check("about-system-row-has-two-lines", ["System", 2], [system_row[0], len(system_row[1].splitlines())] if len(system_row) > 1 else system_row)
check("about-developed-by-line", "Developed by FaisalTusher-info@faisaltusher.com", system_row[1].splitlines()[-1] if len(system_row) > 1 else "")


# ---- the "ask" window with a button of its own (--extra): exit status 0, 4 and 1 -------------------------------------------
def click_in_ask(label):
    """find the question window that is open and press the button with this label"""
    for top in Gtk.Window.list_toplevels():
        if isinstance(top, Gtk.MessageDialog) and top.get_visible():
            for part in walk(top):
                if isinstance(part, Gtk.Button) and part.get_label() == label:
                    part.clicked()
                    return True
    return False


def ask_with(extra, press_label):
    wanted = s.parse_arguments(["ask", "--title", "Use it?", "--text", "A question.", "--ok", "Yes", "--cancel", "Not now"] +
                               (["--extra", extra] if extra else []))
    GLib.timeout_add(500, lambda: (click_in_ask(press_label), False)[1])
    return s.ask_only((Gtk, GLib, Gdk, GdkPixbuf, Pango), wanted)


check("ask-first-button-exit-0", 0, ask_with("Never", "Yes"))
check("ask-extra-button-exit-4", 4, ask_with("Never", "Never"))
check("ask-other-button-exit-1", 1, ask_with("Never", "Not now"))
check("ask-without-extra-still-0", 0, ask_with("", "Yes"))
check("ask-without-extra-still-1", 1, ask_with("", "Not now"))


# ---- the Apps page: a kind of app that was asked for (--want) is pointed at ---------------------------------------------------
# (the window is made low, so that the row of RustDesk, far down the list, cannot be seen without scrolling)
def open_apps(want, file_name):
    app.wanted["want"], app.wanted["file"] = want, file_name
    for entry in app.menu.get_children():
        if entry.page == "apps":
            app.menu.select_row(entry)
            app.on_page(None, entry)
    pump(1.2)
    return app.page_boxes["apps"]


def place_of(line):
    """-> (top of a row within its page, its height, the part of the page that is shown: from, to)"""
    scroller = line.get_ancestor(Gtk.ScrolledWindow)
    inside = scroller.get_child()
    if isinstance(inside, Gtk.Viewport):
        inside = inside.get_child()
    top = line.translate_coordinates(inside, 0, 0)[1]
    turn = scroller.get_vadjustment()
    return top, line.get_allocated_height(), turn.get_value(), turn.get_value() + turn.get_page_size()


def in_view(line):
    top, height, start, end = place_of(line)
    return start <= top and top + height <= end


NOTE = 'Turn on "RustDesk (remote desktop)": its switch is in the list below.'
MARK = "This is the switch to turn on."
app.window.resize(940, 430)
pump(0.5)
page = open_apps("", "")
check("apps-nothing-asked-for-no-note", False, any("its switch is in the list below" in w or "have to be on" in w for w in words(page)))
check("apps-nothing-asked-for-no-mark", 0, words(page).count(MARK))
check("apps-the-row-is-there", True, row_of(page, "RustDesk (remote desktop)") is not None)
check("apps-low-window-the-row-is-out-of-sight", False, in_view(row_of(page, "RustDesk (remote desktop)")))
check("apps-rustdesk-has-a-switch", True, "rustdesk" in app.switches)

page = open_apps("rustdesk", "")
check("apps-wanted-note", 1, words(page).count(NOTE))
check("apps-wanted-note-comes-first", NOTE, words(page)[2])           # after the page's title and the line under it
row = row_of(page, "RustDesk (remote desktop)")
check("apps-wanted-row-is-marked", True, MARK in words(row))
check("apps-wanted-only-that-row-is-marked", 1, words(page).count(MARK))
check("apps-wanted-row-is-brought-into-view", True, in_view(row))
check("apps-wanted-the-page-was-scrolled", True, place_of(row)[2] > 0)
check("apps-wanted-switch-is-off", False, app.switches["rustdesk"].get_active())

# with a file: the note says what the file needs, and the row of that kind is marked
page = open_apps("vpc", "/home/me/Downloads/disc.iso")
check("apps-wanted-with-a-file-note", 1, words(page).count("To open disc.iso, Another system, in a virtual PC (.iso) have to be on."))
check("apps-wanted-with-a-file-row-is-marked", True, MARK in words(row_of(page, "Another system, in a virtual PC (.iso)")))
check("apps-wanted-with-a-file-only-that-row", 1, words(page).count(MARK))
check("apps-wanted-with-a-file-no-other-note", 0, words(page).count(NOTE))

# a kind that has no switch (it is not ready, or not possible): the note, and no row that says "turn on"
page = open_apps("apple", "/home/me/Downloads/Thing.app")
check("apps-wanted-without-a-switch-note", 1, words(page).count("To open Thing.app, Apple-computer programs (.app) have to be on."))
check("apps-wanted-without-a-switch-no-mark", 0, words(page).count(MARK))

# a kind that is on already, and a name that is no kind of app: nothing is pointed at
open(os.path.join(work, "root/var/lib/personal-os/modules/vpc"), "w").write("on\n")
page = open_apps("vpc", "")
check("apps-wanted-and-on-no-note", False, any("its switch is in the list below" in w or "have to be on" in w for w in words(page)))
check("apps-wanted-and-on-no-mark", 0, words(page).count(MARK))
page = open_apps("no-such-kind", "")
check("apps-unknown-kind-no-note", False, any("its switch is in the list below" in w or "have to be on" in w for w in words(page)))
check("apps-unknown-kind-no-mark", 0, words(page).count(MARK))

# turning the wanted kind on, here: the question, the work (a made-up pkexec that does none of it: it writes down how it was
# called, says two steps and makes the program of the layer "be there"), the words afterwards, and nothing points at the
# switch any more
made_up = os.path.join(work, "pkbin")
os.makedirs(made_up, exist_ok=True)
with open(os.path.join(made_up, "pkexec"), "w") as out:
    out.write("#!/bin/sh\n"
              "echo \"$*\" >> '%s/pkexec.log'\n"
              "echo 'STEP: Fetching RustDesk'\n"
              "printf '#!/bin/sh\\nexit 0\\n' > '%s/hostbin/rustdesk'\n"
              "chmod +x '%s/hostbin/rustdesk'\n"
              "echo 'STEP: Putting RustDesk in'\n"
              "exit 0\n" % (work, work, work))
os.chmod(os.path.join(made_up, "pkexec"), 0o755)
old_path = os.environ["PATH"]
os.environ["PATH"] = made_up + os.pathsep + old_path
page = open_apps("rustdesk", "")
notes = list(app.wanted_notes)
check("apps-turn-on-two-things-point-at-the-switch", [True, True], [note.get_visible() for note in notes])
del questions[:]
del told[:]
answer[0] = True                    # the question before the work is answered with its first button ("Turn on")
app.switches["rustdesk"].set_active(True)
end = time.time() + 15
while time.time() < end and not told:
    pump(0.2)
pump(0.5)
check("apps-turn-on-the-question", [("Turn RustDesk (remote desktop) on?", "Turn on")], [(q[0], q[2]) for q in questions])
check("apps-turn-on-the-question-says-the-sizes", True,
      any(q[1].startswith("This downloads about 90 MB and takes about 340 MB of disk space.") for q in questions))
check("apps-turn-on-the-work-is-asked-for", ["%s on rustdesk --yes" % os.environ["PERSONAL_OS_MODULE"]],
      open(os.path.join(work, "pkexec.log")).read().splitlines() if os.path.exists(os.path.join(work, "pkexec.log")) else [])
check("apps-turn-on-says-what-comes-next", [("Turned on: RustDesk (remote desktop)", False)], [(line[0], line[2]) for line in told])
check("apps-turn-on-says-where-rustdesk-is", True, any(line[1].startswith("Open RustDesk from the Start menu.") for line in told))
check("apps-turn-on-switch-is-on", True, app.switches["rustdesk"].get_active())
check("apps-turn-on-nothing-points-at-the-switch-any-more", [False, False], [note.get_visible() for note in notes])
check("apps-turn-on-the-wish-is-used-up", ("", ""), (app.wanted["want"], app.wanted["file"]))
page = open_apps("", "")
check("apps-turned-on-page-has-no-note", False, any("its switch is in the list below" in w for w in words(page)))
check("apps-turned-on-page-has-no-mark", 0, words(page).count(MARK))
# as it was, for the tests that come after this one
os.environ["PATH"] = old_path
os.remove(os.path.join(work, "hostbin", "rustdesk"))
open(os.path.join(work, "root/var/lib/personal-os/modules/vpc"), "w").write("off\n")
