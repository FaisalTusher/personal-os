#!/usr/bin/python3
"""Opens the Installed apps page of the Settings window on a virtual screen, with a made-up personal-os-pc-menu (the list of
installed PC programs), a made-up open-app (which takes a program away) and a made-up personal-os-pc-drive (what runs in the
.exe drive), and checks what the page shows, what each button asks of the programs and what is said afterwards.
Run by run-tests.sh when GTK and Xvfb are there:  xvfb-run -a python3 installed-gui-test.py SETTINGS-PROGRAM WORK-FOLDER

Every line it prints is "ok NAME" or a line that says what was wrong ("FAIL NAME: ...")."""
import importlib.machinery
import importlib.util
import os
import sys
import time

sys.dont_write_bytecode = True
settings_path, work = sys.argv[1:3]
log = os.environ["INSTALLED_GUI_LOG"]
listing = os.environ["INSTALLED_GUI_LIST"]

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
        if isinstance(part, Gtk.Button) and part.get_label() == label and part.get_sensitive():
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


LIST = ("RustDesk|RustDesk|1.5.5|RustDesk Pty Ltd|51200\n"
        "7-Zip|7-Zip 24.09 (x64)|24.09|Igor Pavlov|5400\n"
        "{2157AD4B-460A-4B49-8E6B-171B9ED27FA1}|Bench Tool|1.2.3|Bench Maker|0\n"
        "rubbish line\n"
        "bad key; touch pwned|Evil|1|x|1\n"
        "|No key|1|x|1\n")


def write_list(text):
    with open(listing, "w") as handle:
        handle.write(text)


def reset():
    for name in (log, log + ".fail", log + ".keep", log + ".drive", log + ".checkfail", log + ".checkslow", listing + ".fail"):
        try:
            os.remove(name)
        except OSError:
            pass
    write_list(LIST)


# ---- the functions that need no window --------------------------------------------------------------------------------------
parsed = s.installed_list(LIST)
check("list-keys", ["RustDesk", "7-Zip", "{2157AD4B-460A-4B49-8E6B-171B9ED27FA1}"], [e["key"] for e in parsed])
check("list-leaves-out-rubbish-and-unsafe-keys", 3, len(parsed))
check("words-version-maker-size", "Version 1.5.5, RustDesk Pty Ltd, about 50 MB", s.installed_words(parsed[0]))
check("words-small-size", "Version 24.09, Igor Pavlov, about 5 MB", s.installed_words(parsed[1]))
check("words-without-size", "Version 1.2.3, Bench Maker", s.installed_words(parsed[2]))
check("words-with-nothing", "", s.installed_words({"version": "", "publisher": "", "size": 0}))
check("drive-free", (False, []), s.drive_state("free\n"))
check("drive-nothing-said", (False, []), s.drive_state(""))
check("drive-busy-names", (True, ["rustdesk.exe", "Notepad"]), s.drive_state("busy\nprogram rustdesk.exe\nprogram Notepad\n"))
check("drive-busy-without-names", (True, []), s.drive_state("busy\n"))
check("drive-leaves-out-odd-names", (True, ["fine.exe"]), s.drive_state("busy\nprogram fine.exe\nprogram a;b|c\nprogram \n"))
question = s.uninstall_question({"name": "RustDesk"}, False, [])
check("question-free", ("Uninstall RustDesk?", "Uninstall"), (question[0], question[2]))
check("question-free-has-no-running-words", False, "running" in question[1])
question = s.uninstall_question({"name": "RustDesk"}, True, ["rustdesk.exe", "Notepad"])
check("question-busy-names-the-programs", True, "rustdesk.exe, Notepad" in question[1] and "lost" in question[1])
question = s.uninstall_question({"name": "RustDesk"}, True, [])
check("question-busy-without-names", True, "left running in the background" in question[1])

# ---- the page ----------------------------------------------------------------------------------------------------------------
reset()
check("page-is-listed-after-apps", ["apps", "installed", "pcs"], [p[0] for p in s.PAGES][:3])
check("page-has-a-title", ("installed", "Installed apps"), [(p[0], p[1]) for p in s.PAGES if p[0] == "installed"][0])
s.layer = lambda name: {"state": "on", "title": "PC programs (.exe)"}
app = s.Settings((Gtk, GLib, Gdk, GdkPixbuf, Pango), s.parse_arguments(["installed"]))
pump(1.5)
page = app.page_boxes["installed"]
check("page-is-the-one-asked-for", "installed", app.stack.get_visible_child_name())
shown = words(app.installed_box)
check("names-in-order", ["RustDesk", "7-Zip 24.09 (x64)", "Bench Tool"], [words(r)[0] for r in rows(app.installed_box)])
check("rubbish-left-out", False, any("rubbish" in w or "Evil" in w or "No key" in w for w in shown))
check("line-under-the-name", "Version 1.5.5, RustDesk Pty Ltd, about 50 MB", words(row_of(app.installed_box, "RustDesk"))[1])
check("every-row-has-a-button", ["[Uninstall]"] * 3, [w for w in shown if w.startswith("[")])
check("layer-on-no-notice", False, any("are off" in w for w in words(page)))
check("page-says-where-the-terminal-way-is", True, any("open-app --uninstall NAME" in w for w in words(page)))
check("page-says-what-stays", True, any("part of the system and stays" in w for w in words(page)))
check("nothing-asked-yet", [], calls())

# ---- a question that is answered with no -------------------------------------------------------------------------------------
questions = []
answer = [False]
app.ask = lambda title, text, **more: (questions.append((title, text, more.get("ok"), more.get("warning"))), answer[0])[1]
told = []
app.tell = lambda title, text, warning=False: told.append((title, text, warning))
check("uninstall-pressed", True, press(app.installed_box, "RustDesk", "Uninstall"))
pump(1.0)
check("asks-first", [("Uninstall RustDesk?", "Uninstall", True)], [(q[0], q[2], q[3]) for q in questions])
check("refused-does-nothing", False, any(line.startswith("open-app") or "--uninstall" in line for line in calls()))
check("refused-gives-the-buttons-back", ["[Uninstall]"] * 3, [w for w in words(app.installed_box) if w.startswith("[")])
check("refused-says-nothing", [], told)

# ---- yes: the program is taken away ---------------------------------------------------------------------------------------------
answer[0] = True
del questions[:]
check("uninstall-pressed-again", True, press(app.installed_box, "RustDesk", "Uninstall"))
check("asks-the-program", True, wait_for("--uninstall RustDesk"))
pump(1.5)
check("the-question-did-not-name-programs", True, "These PC programs are still running" not in questions[0][1])
check("not-replacing-when-the-drive-is-free", False, any("--replace" in line for line in calls()))
check("list-is-made-again", ["7-Zip 24.09 (x64)", "Bench Tool"], [words(r)[0] for r in rows(app.installed_box)])
check("says-it-is-gone", [("RustDesk was uninstalled", False)], [(t[0], t[2]) for t in told])
check("buttons-are-usable-again", ["[Uninstall]"] * 2, [w for w in words(app.installed_box) if w.startswith("[")])
check("progress-is-hidden-again", False, app.installed_progress.get_visible())
check("only-the-listing-and-the-uninstall-were-asked", True, all(line == "--uninstall RustDesk" for line in calls()))

# ---- the drive is taken by running programs: they are named, and closed first --------------------------------------------------
del questions[:], told[:]
os.remove(log)
with open(log + ".drive", "w") as handle:
    handle.write("busy\nprogram rustdesk.exe\n")
press(app.installed_box, "7-Zip 24.09 (x64)", "Uninstall")
pump(1.0)
check("busy-question-names-the-program", True, len(questions) == 1 and "rustdesk.exe" in questions[0][1] and "lost" in questions[0][1])
check("busy-question-is-a-warning", True, questions[0][3])
check("busy-asks-the-program-to-replace", True, wait_for("--replace --uninstall 7-Zip"))
pump(1.5)
check("busy-list-is-made-again", ["Bench Tool"], [words(r)[0] for r in rows(app.installed_box)])
os.remove(log + ".drive")

# ---- the uninstaller says no --------------------------------------------------------------------------------------------------
del questions[:], told[:]
os.remove(log)
write_list(LIST)
open(log + ".fail", "w").close()
app.load_installed()
pump(1.0)
press(app.installed_box, "Bench Tool", "Uninstall")
pump(1.5)
check("failure-is-told", True, len(told) == 1 and told[0][0] == "That did not work" and "made-up failure" in told[0][1] and told[0][2])
check("failure-keeps-the-list", ["RustDesk", "7-Zip 24.09 (x64)", "Bench Tool"], [words(r)[0] for r in rows(app.installed_box)])
check("failure-gives-the-buttons-back", ["[Uninstall]"] * 3, [w for w in words(app.installed_box) if w.startswith("[")])
os.remove(log + ".fail")

# ---- the uninstaller was closed without finishing: the program is still there -------------------------------------------------
del questions[:], told[:]
os.remove(log)
open(log + ".keep", "w").close()
press(app.installed_box, "RustDesk", "Uninstall")
pump(1.5)
check("unfinished-is-told", [("RustDesk is still installed", False)], [(t[0], t[2]) for t in told])
check("unfinished-keeps-the-list", ["RustDesk", "7-Zip 24.09 (x64)", "Bench Tool"], [words(r)[0] for r in rows(app.installed_box)])
os.remove(log + ".keep")

# ---- a second click while one is going is not taken -----------------------------------------------------------------------------
del questions[:], told[:]
os.remove(log)
app.installed_busy = "RustDesk"
app.on_uninstall(None, s.installed_list(LIST)[1])
pump(0.6)
check("second-click-is-not-taken", ([], []), (questions, calls()))
app.installed_busy = None

# ---- when the list cannot be read ---------------------------------------------------------------------------------------------
open(listing + ".fail", "w").close()
app.load_installed()
pump(1.5)
check("list-failure-is-said", True, any("could not be read" in w for w in words(app.installed_box)))
os.remove(listing + ".fail")
app.load_installed()
pump(1.5)
check("list-comes-back", True, row_of(app.installed_box, "RustDesk") is not None)

# ---- nothing installed -------------------------------------------------------------------------------------------------------------
write_list("")
app.load_installed()
pump(1.5)
check("empty-says-so", True, any("No PC program installed yet" in w for w in words(app.installed_box)))
write_list(LIST)

# ---- the same list is not built again --------------------------------------------------------------------------------------------
app.load_installed()
pump(1.0)
before = row_of(app.installed_box, "RustDesk")
app.load_installed()
pump(1.0)
check("same-list-is-not-built-again", True, before is not None and row_of(app.installed_box, "RustDesk") is before)

# ---- the check of PC programs ----------------------------------------------------------------------------------------------------
CHECK = ("ok|version|Personal OS version 0.3.8|\n"
         "ok|layer|PC programs are switched on|\n"
         "problem|busy|Something keeps the .exe drive busy, and takes no other program|Running now: tray.exe. Press Stop all PC programs.\n"
         "note|lastrun|What the last PC program said (3 minutes ago)|err:made up\n"
         "skip|one|Not tried|Left out (--quick).\n"
         "rubbish line\n"
         "bogus|key|A level that does not exist|x\n"
         "ok|BAD KEY|A key that is not a plain word|x\n"
         "problem|nothing||a step without words\n"
         "result|problems|One thing needs a look: Something keeps the .exe drive busy, and takes no other program.\n")
found, verdict = s.check_list(CHECK)
check("check-list-steps", ["version", "layer", "busy", "lastrun", "one"], [e["key"] for e in found])
check("check-list-levels", ["ok", "ok", "problem", "note", "skip"], [e["level"] for e in found])
check("check-list-detail", "Running now: tray.exe. Press Stop all PC programs.", found[2]["detail"])
check("check-list-verdict", ("problems", "One thing needs a look: Something keeps the .exe drive busy, and takes no other program."), verdict)
check("check-list-no-verdict", ([], None), s.check_list("nothing useful\n"))
check("check-list-an-odd-verdict-is-not-one", None, s.check_list("result|fine|x\n")[1])
check("check-list-cuts-long-words", (200, 700), (len(s.check_list("ok|version|%s|%s\n" % ("t" * 900, "d" * 900)) [0][0]["title"]),
                                            len(s.check_list("ok|version|%s|%s\n" % ("t" * 900, "d" * 900))[0][0]["detail"])))
check("check-chips-have-words-for-each-level", ["OK", "Look", "Problem", "Not tried"],
      [s.CHECK_CHIPS[level][0] for level in ("ok", "note", "problem", "skip")])


def button(label):
    for part in walk(app.page_boxes["installed"]):
        if isinstance(part, Gtk.Button) and part.get_label() == label:
            return part
    return None


def chips_of(box):
    """-> [(the words of the chip, its style classes)] of each row of the check"""
    found = []
    for row in rows(box):
        for part in walk(row):
            if isinstance(part, Gtk.Label):
                classes = [c for c in ("chip", "chip-note", "chip-bad", "chip-off", "chip-ready") if part.get_style_context().has_class(c)]
                if classes:
                    found.append((part.get_text(), classes[0]))
    return found


reset()
with open(log + ".check", "w") as handle:
    handle.write(CHECK)
write_list(LIST)
app.load_installed()
pump(1.0)
check("buttons-of-the-page", ["[Look again]", "[Check PC programs]", "[Stop all PC programs]"],
      [w for w in words(app.page_boxes["installed"]) if w in ("[Look again]", "[Check PC programs]", "[Stop all PC programs]")])
check("the-check-says-nothing-before-it-is-asked", [], rows(app.check_box))
check("the-check-progress-is-hidden-before", False, app.check_progress.get_visible())
check("the-check-explained-on-the-page", True, any("Check PC programs says why a PC program does not start" in w for w in words(app.page_boxes["installed"])))
check("the-check-is-for-the-terminal-too", True, any("personal-os-pc-check" in w for w in words(app.page_boxes["installed"])))
open(log + ".checkslow", "w").close()
button("Check PC programs").clicked()
pump(0.6)
check("while-it-checks-the-button-is-off", False, button("Check PC programs").get_sensitive())
check("while-it-checks-it-says-so", True, app.check_progress.get_visible() and "Looking at what PC programs need" in app.check_progress.get_text())
app.on_check(None)
pump(0.2)
check("a-second-check-is-not-started", 1, len([line for line in calls() if line.startswith("check")]))
pump(2.5)
check("the-check-was-asked-for-the-machine-words", True, "check --machine" in calls())
check("check-rows-in-order", ["Personal OS version 0.3.8", "PC programs are switched on",
                              "Something keeps the .exe drive busy, and takes no other program",
                              "What the last PC program said (3 minutes ago)", "Not tried"], [words(r)[0] for r in rows(app.check_box)])
check("check-chips", [("OK", "chip"), ("OK", "chip"), ("Problem", "chip-bad"), ("Look", "chip-note"), ("Not tried", "chip-off")], chips_of(app.check_box))
check("check-detail-under-the-title", "Running now: tray.exe. Press Stop all PC programs.", words(row_of(
    app.check_box, "Something keeps the .exe drive busy, and takes no other program"))[1])
check("check-rubbish-left-out", False, any("rubbish" in w or "A level that does not exist" in w or "BAD KEY" in w or "a step without words" in w
                                           for w in words(app.check_box)))
check("check-says-the-result", True, "One thing needs a look: Something keeps the .exe drive busy, and takes no other program." in words(app.check_box))
check("check-button-is-back", True, button("Check PC programs").get_sensitive())
check("check-progress-is-hidden-again", False, app.check_progress.get_visible())
os.remove(log + ".checkslow")
with open(log + ".check", "w") as handle:
    handle.write("ok|version|Personal OS version 0.3.8|\nresult|good|Everything that was tried works.\n")
button("Check PC programs").clicked()
pump(1.5)
check("a-new-check-replaces-the-old-one", (["Personal OS version 0.3.8"], True), ([words(r)[0] for r in rows(app.check_box)],
                                                                                 "Everything that was tried works." in words(app.check_box)))
open(log + ".checkfail", "w").close()
button("Check PC programs").clicked()
pump(1.5)
check("a-check-that-fails-is-said", True, any("The check could not be done" in w for w in words(app.check_box)))
check("a-check-that-fails-gives-the-button-back", True, button("Check PC programs").get_sensitive())
os.remove(log + ".checkfail")
with open(log + ".check", "w") as handle:
    handle.write("")
button("Check PC programs").clicked()
pump(1.5)
check("a-check-without-words-is-said", True, any("The check could not be done" in w for w in words(app.check_box)))

# ---- stop all PC programs ---------------------------------------------------------------------------------------------------------
reset()
questions = []
answer = [False]
told = []
app.ask = lambda title, text, **more: (questions.append((title, text, more.get("ok"), more.get("warning"))), answer[0])[1]
app.tell = lambda title, text, warning=False: told.append((title, text, warning))
button("Stop all PC programs").clicked()
pump(1.2)
check("stop-nothing-runs-says-so", [("Nothing runs", False)], [(t[0], t[2]) for t in told])
check("stop-nothing-runs-asks-nothing", ([], False), (questions, "--stop-exe" in calls()))
check("stop-nothing-runs-gives-the-button-back", True, button("Stop all PC programs").get_sensitive())
del told[:]
with open(log + ".drive", "w") as handle:
    handle.write("busy\nprogram rustdesk.exe\nprogram Notepad\n")
button("Stop all PC programs").clicked()
pump(1.2)
check("stop-asks-with-the-names", True, len(questions) == 1 and "rustdesk.exe, Notepad" in questions[0][1] and "lost" in questions[0][1])
check("stop-asks-as-a-warning", ("Stop all PC programs?", "Stop them", True), (questions[0][0], questions[0][2], questions[0][3]))
check("stop-no-does-nothing", ([], False), (told, "--stop-exe" in calls()))
check("stop-no-gives-the-button-back", True, button("Stop all PC programs").get_sensitive())
answer[0] = True
del questions[:]
button("Stop all PC programs").clicked()
check("stop-yes-asks-the-program", True, wait_for("--stop-exe"))
pump(1.0)
check("stop-yes-says-it-is-done", [("Stopped", False)], [(t[0], t[2]) for t in told])
check("stop-yes-gives-the-button-back", True, button("Stop all PC programs").get_sensitive())
del told[:]
open(log + ".fail", "w").close()
button("Stop all PC programs").clicked()
pump(2.0)
check("stop-failure-is-told", True, len(told) == 1 and told[0][0] == "That did not work" and "made-up failure" in told[0][1] and told[0][2])
check("stop-failure-gives-the-button-back", True, button("Stop all PC programs").get_sensitive())
os.remove(log + ".fail")
os.remove(log + ".drive")
del told[:], questions[:]
before = calls()
app.stop_busy = True
app.on_stop_all(None)
pump(0.6)
check("stop-a-second-click-is-not-taken", ([], before), (questions, calls()))
app.stop_busy = False
write_list(LIST)

# ---- the layer of PC programs is off ---------------------------------------------------------------------------------------------
s.layer = lambda name: {"state": "off", "title": "PC programs (.exe)"}
for entry in app.menu.get_children():
    if entry.page == "apps":
        app.menu.select_row(entry)
pump(0.5)
for entry in app.menu.get_children():
    if entry.page == "installed":
        app.menu.select_row(entry)
pump(1.5)
page = app.page_boxes["installed"]
check("off-says-so", True, any("are off. Turn them on under Apps to uninstall one." in w for w in words(page)))
check("off-still-lists", True, row_of(app.installed_box, "RustDesk") is not None)
check("off-buttons-cannot-be-pressed", ["[Uninstall](off)"] * 3, [w for w in words(app.installed_box) if w.startswith("[")])
check("off-stop-all-cannot-be-pressed-but-the-check-can", ["[Check PC programs]", "[Stop all PC programs](off)"],
      [w for w in words(page) if w.startswith("[Check") or w.startswith("[Stop")])
go = [part for part in walk(page) if isinstance(part, Gtk.Button) and part.get_label() == "Open Apps"]
check("off-has-a-way-to-apps", 1, len(go))
go[0].clicked()
pump(0.5)
check("open-apps-goes-there", "apps", app.stack.get_visible_child_name())
