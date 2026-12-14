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
    for name in (log, log + ".fail", log + ".removefail", log + ".keep", log + ".drive", log + ".checkfail", log + ".checkslow", listing + ".fail"):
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

question = s.remove_question({"name": "RustDesk"}, False, [])
check("remove-question-free", ("Remove RustDesk?", "Remove"), (question[0], question[2]))
check("remove-question-says-what-goes", True, "its folder in the .exe drive" in question[1] and "the shortcuts that start it" in question[1]
      and "Use this when Uninstall does not work" in question[1] and "stay in your own folders" in question[1])
check("remove-question-free-has-no-running-words", False, "running" in question[1])
question = s.remove_question({"name": "RustDesk"}, True, ["rustdesk.exe", "Notepad"])
check("remove-question-busy-names-the-programs", True, "rustdesk.exe, Notepad" in question[1] and "lost" in question[1])
question = s.remove_question({"name": "RustDesk"}, True, [])
check("remove-question-busy-without-names", True, "left running in the background" in question[1])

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
check("every-row-has-two-buttons", ["[Uninstall]", "[Remove]"] * 3, [w for w in shown if w.startswith("[")])
check("layer-on-no-notice", False, any("are off" in w for w in words(page)))
check("page-says-where-the-terminal-way-is", True, any("open-app --uninstall NAME" in w for w in words(page)))
check("page-says-where-the-terminal-way-to-remove-is", True, any("open-app --remove-exe-program NAME" in w for w in words(page)))
check("page-explains-both-buttons", True, any("Uninstall runs the program's own uninstaller; Remove takes a program away without it" in w
                                              for w in words(page)))
check("page-says-what-stays", True, any("part of the system and stays" in w for w in words(page)))
check("nothing-asked-yet", [], calls())

# ---- a question that is answered with no -------------------------------------------------------------------------------------
questions = []
answer = [False]
answers = []        # answers for the next questions, in order; when it is empty every question gets answer[0]
app.ask = lambda title, text, **more: (questions.append((title, text, more.get("ok"), more.get("warning"))),
                                       answers.pop(0) if answers else answer[0])[1]
told = []
app.tell = lambda title, text, warning=False: told.append((title, text, warning))
check("uninstall-pressed", True, press(app.installed_box, "RustDesk", "Uninstall"))
pump(1.0)
check("asks-first", [("Uninstall RustDesk?", "Uninstall", True)], [(q[0], q[2], q[3]) for q in questions])
check("refused-does-nothing", False, any(line.startswith("open-app") or "--uninstall" in line for line in calls()))
check("refused-gives-the-buttons-back", ["[Uninstall]", "[Remove]"] * 3, [w for w in words(app.installed_box) if w.startswith("[")])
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
check("buttons-are-usable-again", ["[Uninstall]", "[Remove]"] * 2, [w for w in words(app.installed_box) if w.startswith("[")])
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

# ---- the uninstaller says no: the window says why, and offers to take the program away without it (answered with no) ----
del questions[:], told[:]
os.remove(log)
write_list(LIST)
open(log + ".fail", "w").close()
app.load_installed()
pump(1.0)
answers[:] = [True, False]          # yes to Uninstall, no to the offer that comes after the failure
press(app.installed_box, "Bench Tool", "Uninstall")
pump(1.5)
check("failure-is-told-with-the-way-on", True, len(questions) == 2 and questions[1][0] == "That did not work" and "made-up failure" in questions[1][1])
check("failure-offer-says-what-goes", True, "its folder in the .exe drive" in questions[1][1] and "its entry in this list" in questions[1][1]
      and "its shortcuts" in questions[1][1] and "stay in your own folders" in questions[1][1])
check("failure-offer-has-its-own-words-and-is-a-warning", ("Remove it anyway", True), (questions[1][2], questions[1][3]))
check("failure-no-takes-nothing-away", False, any("--remove-exe-program" in line for line in calls()))
check("failure-says-nothing-else", [], told)
check("failure-keeps-the-list", ["RustDesk", "7-Zip 24.09 (x64)", "Bench Tool"], [words(r)[0] for r in rows(app.installed_box)])
check("failure-gives-the-buttons-back", ["[Uninstall]", "[Remove]"] * 3, [w for w in words(app.installed_box) if w.startswith("[")])
os.remove(log + ".fail")

# ---- the uninstaller was closed without finishing: the program is still there ----------------------------------------------------
del questions[:], told[:]
os.remove(log)
open(log + ".keep", "w").close()
answers[:] = [True, False]
press(app.installed_box, "RustDesk", "Uninstall")
pump(1.5)
check("unfinished-offers-the-way-on", [("RustDesk is still installed", "Remove it anyway", True)], [(q[0], q[2], q[3]) for q in questions[1:]])
check("unfinished-says-so", True, "still in the list" in questions[1][1] and "Press Uninstall to try again" in questions[1][1])
check("unfinished-keeps-the-list", ["RustDesk", "7-Zip 24.09 (x64)", "Bench Tool"], [words(r)[0] for r in rows(app.installed_box)])
check("unfinished-says-nothing-else", [], told)
os.remove(log + ".keep")

# ---- the offer is taken: the uninstaller says no, and the program is taken away without it ----------------------------------------
del questions[:], told[:]
os.remove(log)
open(log + ".fail", "w").close()
answer[0] = True
press(app.installed_box, "Bench Tool", "Uninstall")
check("taken-offer-asks-the-program-to-take-it-away", True, wait_for("--remove-exe-program {2157AD4B-460A-4B49-8E6B-171B9ED27FA1}"))
pump(1.5)
check("taken-offer-asked-two-things-in-order", ["--uninstall {2157AD4B-460A-4B49-8E6B-171B9ED27FA1}",
                                                "--remove-exe-program {2157AD4B-460A-4B49-8E6B-171B9ED27FA1}"], calls())
check("taken-offer-was-the-only-question-with-a-free-drive", 2, len(questions))
check("taken-offer-says-what-was-taken", [("Bench Tool was removed", False)], [(t[0], t[2]) for t in told])
check("taken-offer-shows-the-words-of-the-program", True, "Its folder is gone (3 files)." in told[0][1] and "Its entry is gone" in told[0][1])
check("taken-offer-makes-the-list-again", ["RustDesk", "7-Zip 24.09 (x64)"], [words(r)[0] for r in rows(app.installed_box)])
check("taken-offer-gives-the-buttons-back", ["[Uninstall]", "[Remove]"] * 2, [w for w in words(app.installed_box) if w.startswith("[")])
check("taken-offer-hides-the-progress", False, app.installed_progress.get_visible())
os.remove(log + ".fail")

# ---- the Remove button of a row: asks first (answered with no, then yes) ----------------------------------------------------------
write_list(LIST)
app.load_installed()
pump(1.0)
del questions[:], told[:]
os.remove(log)
answer[0] = False
check("remove-pressed", True, press(app.installed_box, "RustDesk", "Remove"))
pump(1.0)
check("remove-asks-first", [("Remove RustDesk?", "Remove", True)], [(q[0], q[2], q[3]) for q in questions])
check("remove-refused-does-nothing", ([], []), (told, calls()))
check("remove-refused-gives-the-buttons-back", ["[Uninstall]", "[Remove]"] * 3, [w for w in words(app.installed_box) if w.startswith("[")])
answer[0] = True
del questions[:]
check("remove-pressed-again", True, press(app.installed_box, "RustDesk", "Remove"))
check("remove-asks-the-program", True, wait_for("--remove-exe-program RustDesk"))
pump(1.5)
check("remove-is-the-only-thing-asked-with-a-free-drive", ["--remove-exe-program RustDesk"], calls())
check("remove-says-it-is-gone", [("RustDesk was removed", False)], [(t[0], t[2]) for t in told])
check("remove-list-is-made-again", ["7-Zip 24.09 (x64)", "Bench Tool"], [words(r)[0] for r in rows(app.installed_box)])
check("remove-buttons-are-usable-again", ["[Uninstall]", "[Remove]"] * 2, [w for w in words(app.installed_box) if w.startswith("[")])

# ---- the drive is taken by running programs: Remove names them and closes them first -----------------------------------------------
del questions[:], told[:]
os.remove(log)
with open(log + ".drive", "w") as handle:
    handle.write("busy\nprogram rustdesk.exe\n")
press(app.installed_box, "7-Zip 24.09 (x64)", "Remove")
pump(1.0)
check("remove-busy-question-names-the-program", True, len(questions) == 1 and "rustdesk.exe" in questions[0][1] and "lost" in questions[0][1])
check("remove-busy-asks-the-program-to-replace", True, wait_for("--replace --remove-exe-program 7-Zip"))
pump(1.5)
check("remove-busy-list-is-made-again", ["Bench Tool"], [words(r)[0] for r in rows(app.installed_box)])
os.remove(log + ".drive")
# after the offer of the failure window the programs that run are still asked about (they are closed)
write_list(LIST)
app.load_installed()
pump(1.0)
del questions[:], told[:]
os.remove(log)
open(log + ".fail", "w").close()
with open(log + ".drive", "w") as handle:
    handle.write("busy\nprogram tray.exe\n")
press(app.installed_box, "Bench Tool", "Uninstall")
check("offer-with-programs-running-asks-to-replace", True, wait_for("--replace --remove-exe-program {2157AD4B-460A-4B49-8E6B-171B9ED27FA1}"))
pump(1.5)
check("offer-with-programs-running-asks-three-questions", ["Uninstall Bench Tool?", "That did not work", "Remove Bench Tool?"], [q[0] for q in questions])
check("offer-with-programs-running-names-them", True, "tray.exe" in questions[2][1] and "lost" in questions[2][1])
os.remove(log + ".fail")
os.remove(log + ".drive")

# ---- taking it away does not work ------------------------------------------------------------------------------------------------
write_list(LIST)
app.load_installed()
pump(1.0)
del questions[:], told[:]
os.remove(log)
open(log + ".removefail", "w").close()
press(app.installed_box, "RustDesk", "Remove")
check("remove-failure-asked-the-program", True, wait_for("--remove-exe-program RustDesk"))
pump(1.5)
check("remove-failure-is-told", True, len(told) == 1 and told[0][0] == "That did not work" and "made-up failure" in told[0][1] and told[0][2])
check("remove-failure-keeps-the-list", ["RustDesk", "7-Zip 24.09 (x64)", "Bench Tool"], [words(r)[0] for r in rows(app.installed_box)])
check("remove-failure-gives-the-buttons-back", ["[Uninstall]", "[Remove]"] * 3, [w for w in words(app.installed_box) if w.startswith("[")])
os.remove(log + ".removefail")
# the program ended well, but the entry is still in the list: that is not "removed"
del questions[:], told[:]
os.remove(log)
open(log + ".keep", "w").close()
press(app.installed_box, "RustDesk", "Remove")
check("remove-unfinished-asked-the-program", True, wait_for("--remove-exe-program RustDesk"))
pump(1.5)
check("remove-unfinished-is-not-called-removed", [("That did not work", True)], [(t[0], t[2]) for t in told])
os.remove(log + ".keep")
write_list(LIST)
app.load_installed()
pump(1.0)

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
check("buttons-of-the-page", ["[Look again]", "[Check PC programs]", "[Stop all PC programs]", "[Reset .exe drive]"],
      [w for w in words(app.page_boxes["installed"]) if w in ("[Look again]", "[Check PC programs]", "[Stop all PC programs]", "[Reset .exe drive]")])
check("the-reset-is-explained-on-the-page", True, any("Reset .exe drive makes the drive of the PC programs new" in w and "open-app --reset-exe" in w
                                                      for w in words(app.page_boxes["installed"])))
check("the-reset-progress-is-hidden-before", False, app.reset_progress.get_visible())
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

# ---- reset the .exe drive -----------------------------------------------------------------------------------------------------------
reset()
questions = []
answer = [False]
told = []
app.ask = lambda title, text, **more: (questions.append((title, text, more.get("ok"), more.get("warning"))), answer[0])[1]
app.tell = lambda title, text, warning=False: told.append((title, text, warning))
button("Reset .exe drive").clicked()
pump(1.2)
check("reset-asks-first-as-a-warning", [("Make the .exe drive new?", "Make it new", True)], [(q[0], q[2], q[3]) for q in questions])
check("reset-says-what-goes-and-what-stays", True, "taken away, with everything that was installed in it" in questions[0][1]
      and "have to be installed again" in questions[0][1] and "stay in your own folders" in questions[0][1])
check("reset-free-drive-names-no-programs", False, "These run now" in questions[0][1])
check("reset-no-does-nothing", ([], False), (told, "--reset-exe" in " ".join(calls())))
check("reset-no-gives-the-button-back", True, button("Reset .exe drive").get_sensitive())
check("reset-no-hides-the-progress", False, app.reset_progress.get_visible())
# the drive is taken: the programs are named, and stopped first (the program is asked with --replace)
with open(log + ".drive", "w") as handle:
    handle.write("busy\nprogram rustdesk.exe\nprogram Notepad\n")
del questions[:]
button("Reset .exe drive").clicked()
pump(1.2)
check("reset-busy-names-the-programs", True, len(questions) == 1 and "These run now and are stopped first: rustdesk.exe, Notepad." in questions[0][1]
      and "lost" in questions[0][1])
os.remove(log + ".drive")
# yes: the program is asked, with the words that stop what runs first, and the person is told when the drive is new
answer[0] = True
del questions[:], told[:]
button("Reset .exe drive").clicked()
check("reset-yes-asks-the-program", True, wait_for("--reset-exe --replace"))
pump(1.0)
check("reset-yes-says-it-is-new", [("The .exe drive is new", False)], [(t[0], t[2]) for t in told])
check("reset-yes-gives-the-button-back", True, button("Reset .exe drive").get_sensitive())
check("reset-yes-hides-the-progress", False, app.reset_progress.get_visible())
# it fails: the words of the program are told
del told[:]
open(log + ".fail", "w").close()
button("Reset .exe drive").clicked()
pump(2.0)
check("reset-failure-is-told", True, len(told) == 1 and told[0][0] == "That did not work" and "made-up failure" in told[0][1] and told[0][2])
check("reset-failure-gives-the-button-back", True, button("Reset .exe drive").get_sensitive())
os.remove(log + ".fail")
# while it works the button is off, and the progress is shown; a second click is not taken
del told[:], questions[:]
before = calls()
app.reset_busy = True
app.on_reset_drive(None)
pump(0.6)
check("reset-a-second-click-is-not-taken", ([], before), (questions, calls()))
app.reset_busy = False
write_list(LIST)

# ---- "Find out why": the page asked for with --want check starts the check by itself -----------------------------------------------
reset()
with open(log + ".check", "w") as handle:
    handle.write(CHECK)
s.layer = lambda name: {"state": "on", "title": "PC programs (.exe)"}
app.wanted["want"] = "check"
for entry in app.menu.get_children():
    if entry.page == "apps":
        app.menu.select_row(entry)
pump(0.3)
for entry in app.menu.get_children():
    if entry.page == "installed":
        app.menu.select_row(entry)
pump(3.0)
check("want-check-starts-the-check", True, "check --machine" in calls())
check("want-check-shows-its-rows", True, len(rows(app.check_box)) > 0)
check("want-check-is-used-up", "", app.wanted["want"])
reset()
for entry in app.menu.get_children():
    if entry.page == "apps":
        app.menu.select_row(entry)
pump(0.3)
for entry in app.menu.get_children():
    if entry.page == "installed":
        app.menu.select_row(entry)
pump(2.0)
check("the-page-without-the-word-starts-no-check", False, "check --machine" in calls())
check("parse-installed-want-check", ("installed", "check"), (s.parse_arguments(["installed", "--want", "check"])["page"],
                                                           s.parse_arguments(["installed", "--want", "check"])["want"]))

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
check("off-buttons-cannot-be-pressed", ["[Uninstall](off)", "[Remove](off)"] * 3, [w for w in words(app.installed_box) if w.startswith("[")])
check("off-stop-all-cannot-be-pressed-but-the-check-can", ["[Check PC programs]", "[Stop all PC programs](off)"],
      [w for w in words(page) if w.startswith("[Check") or w.startswith("[Stop")])
go = [part for part in walk(page) if isinstance(part, Gtk.Button) and part.get_label() == "Open Apps"]
check("off-has-a-way-to-apps", 1, len(go))
go[0].clicked()
pump(0.5)
check("open-apps-goes-there", "apps", app.stack.get_visible_child_name())
