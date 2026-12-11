#!/usr/bin/python3
"""Opens the Updates page of the Settings window on a virtual screen, with a made-up personal-os-update and a
made-up password window (pkexec), and checks what the page shows and what each of its buttons asks of the
program. Run by run-tests.sh when GTK and Xvfb are there:
    xvfb-run -a python3 updates-gui-test.py SETTINGS-PROGRAM WORK-FOLDER

Every line it prints is "ok NAME" or a line that says what was wrong ("FAIL NAME: ...")."""
import importlib.machinery
import importlib.util
import os
import sys
import time

sys.dont_write_bytecode = True
settings_path, work = sys.argv[1:3]
log = os.path.join(work, "update.log")
state = os.path.join(work, "state")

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


def button(box, label):
    for part in walk(box):
        if isinstance(part, Gtk.Button) and part.get_label() == label:
            return part
    return None


def press(box, label):
    found = button(box, label)
    if found is not None:
        found.clicked()
    return found is not None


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


def write_status(text):
    os.makedirs(state, exist_ok=True)
    with open(os.path.join(state, "status"), "w") as handle:
        handle.write(text)


NOW = int(time.time())


def status(**more):
    base = {"updated": str(NOW), "checked": str(NOW - 300), "ok": "1", "error": "", "mode": "notify", "security": "yes",
            "source": "yes", "installed": "0.2.0", "candidate": "0.2.1", "os_update": "1", "skipped": "0", "base_count": "3",
            "security_count": "1", "remove_count": "0", "download_mb": "12", "reboot": "0", "kept": "0", "last_applied": "",
            "last_result": "", "last_from": "", "last_to": "", "can_rollback": "no"}
    base.update(more)
    return "".join("%s=%s\n" % item for item in base.items())


write_status(status())
with open(os.path.join(state, "notes-ready"), "w") as handle:
    handle.write("The clock has a new colour.\n\nA second paragraph.\n")
with open(os.path.join(state, "notes"), "w") as handle:
    handle.write("What is in the first version.\n")
with open(os.path.join(state, "history"), "w") as handle:
    handle.write("%d|installed|Personal OS 0.1.9 -> 0.2.0\n%d|failed|download of 0.2.0\n" % (NOW - 10000, NOW - 7300))

app = s.Settings((Gtk, GLib, Gdk, GdkPixbuf, Pango), s.parse_arguments(["updates"]))
pump(1.5)
page = app.page_boxes["updates"]

# ---- what the page shows -----------------------------------------------------------------------------------------------
shown = words(page)
check("title", "Updates", shown[0])
check("os-row", ["Personal OS", "Version 0.2.0. Version 0.2.1 is ready.", "Ready to install"], words(row_of(page, "Personal OS")))
check("others-row", ["Other programs", "3 updates for the programs of this computer, 1 of them security fixes."],
      words(row_of(page, "Other programs")))
check("last-looked-row", ["Last looked", "5 minutes ago.", "[Check now]"], words(row_of(page, "Last looked")))
check("update-now-row", ["Update now", "About 12 MB to download. Looks for updates and installs all of them right away. "
                             "No password is needed.", "[Update now]"], words(row_of(page, "Update now")))
check("no-password-is-asked-for-in-words", [], [w for w in shown if "password is asked" in w])
check("old-install-button-is-gone", None, button(page, "Install updates"))
check("no-restart-row", None, row_of(page, "Restart to finish"))
check("mode-row", ["When updates are found", "Every night at 3, and soon after the computer starts, Personal OS looks for "
                   "updates and tells you when something is ready. You press Update now to install.", "[Tell me]",
                   "[Install by themselves]", "[Off]"], words(row_of(page, "When updates are found")))
check("mode-chosen", ["Tell me"], [b.get_label() for b in walk(page) if isinstance(b, Gtk.RadioButton) and b.get_active()])
check("security-row-text", True, "Security fixes by themselves" in words(row_of(page, "Security fixes by themselves")))
switches = [part for part in walk(page) if isinstance(part, Gtk.Switch)]
check("security-switch-on", [True], [part.get_active() for part in switches])
check("new-notes-title", True, row_of(page, "What is new in Personal OS 0.2.1") is not None)
check("new-notes-text", True, any(w.startswith("The clock has a new colour.") and "A second paragraph." in w for w in shown))
check("no-put-back-row", None, row_of(page, "Go back one version"))
history = words(row_of(page, "What happened"))
check("history-newest-first", ["What happened", "Did not work: download of 0.2.0  \u2022  2 hours ago",
                               "Installed: Personal OS 0.1.9 \u2192 0.2.0  \u2022  2 hours ago"], history)
check("no-problem-notice", False, any(part.get_style_context().has_class("notice") for part in walk(page)))
check("page-keeps-a-timer", True, app.updates_timer is not None)
check("terminal-hint", True, any(w.startswith("From a terminal: personal-os-update status") for w in shown))
check("side-menu-has-the-page", True, "updates" in [entry.page for entry in app.menu.get_children()])

# ---- the buttons ------------------------------------------------------------------------------------------------------------
check("check-pressed", True, press(page, "Check now"))
check("check-asks-the-no-password-program", True, wait_for("now check"))
pump(1.0)
check("page-drawn-again-after-a-check", True, row_of(app.page_boxes["updates"], "Last looked") is not None)
check("not-busy-afterwards", None, app.update_busy)
check("install-pressed", True, press(app.page_boxes["updates"], "Update now"))
check("install-asks-the-no-password-program", True, wait_for("now apply"))
pump(0.8)
check("nothing-else-was-asked", ["now check", "now apply"], calls())

# ---- while it works, the page says so and cannot be pressed twice -------------------------------------------------------
open(log, "w").close()
open(log + ".slow", "w").close()
app.update_do(["check"], "Looking for updates...")
pump(0.8)
busy_page = app.page_boxes["updates"]
check("busy-says-what-it-does", True, any(w.startswith("Looking") for w in words(busy_page)))
check("busy-buttons-off", True, "[Check now](off)" in words(busy_page) and "[Update now](off)" in words(busy_page))
check("busy-mode-off", True, all(not b.get_sensitive() for b in walk(busy_page) if isinstance(b, Gtk.RadioButton)))
check("busy-switch-off", True, all(not b.get_sensitive() for b in walk(busy_page) if isinstance(b, Gtk.Switch)))
check("busy-has-a-state", True, app.update_busy is not None)
app.update_do(["apply"], "Installing...")
pump(0.5)
check("second-request-ignored", ["now check"], calls())
os.remove(log + ".slow")
pump(3.0)
check("busy-ends", None, app.update_busy)
check("busy-buttons-on-again", True, "[Check now]" in words(app.page_boxes["updates"]) and
      "[Update now]" in words(app.page_boxes["updates"]))
check("only-the-one-request-was-made", ["now check"], calls())

# ---- choices -------------------------------------------------------------------------------------------------------------------
open(log, "w").close()
page = app.page_boxes["updates"]
auto = [b for b in walk(page) if isinstance(b, Gtk.RadioButton) and b.get_label() == "Install by themselves"][0]
auto.set_active(True)
check("mode-asks-the-program", True, wait_for("set mode auto"))
write_status(status(mode="auto"))
pump(1.0)
app.updates_tick()
pump(0.5)
page = app.page_boxes["updates"]
check("mode-shown-after", ["Install by themselves"], [b.get_label() for b in walk(page) if isinstance(b, Gtk.RadioButton) and b.get_active()])
check("mode-words-follow", True, any(w.startswith("Every night at 3, and soon after the computer starts, Personal OS installs every "
                                      "update it finds") for w in words(page)))
switch = [part for part in walk(page) if isinstance(part, Gtk.Switch)][0]
switch.set_active(False)
check("security-asks-the-program", True, wait_for("set security no"))
write_status(status(mode="auto", security="no"))
pump(1.0)
app.updates_tick()
pump(0.5)
page = app.page_boxes["updates"]
check("security-shown-after", [False], [part.get_active() for part in walk(page) if isinstance(part, Gtk.Switch)])

# ---- when the program says no / the password window is closed --------------------------------------------------------------
told = []
app.tell = lambda title, text, warning=False: told.append((title, text, warning))
open(log + ".fail", "w").close()
press(page, "Check now")
pump(1.5)
check("failure-is-told", True, len(told) == 1 and told[0][0] == "That did not work" and "made-up failure" in told[0][1] and told[0][2])
os.remove(log + ".fail")
told.clear()
open(log + ".dismissed", "w").close()
press(app.page_boxes["updates"], "Check now")
pump(1.5)
check("closed-password-window-is-silent", [], told)
os.remove(log + ".dismissed")

# ---- a problem, a removal, kept files, restart, going back -----------------------------------------------------------------
write_status(status(ok="0", error="Could not reach the update servers. Is the network on?", os_update="0", base_count="0",
                    remove_count="2", kept="3", reboot="1", can_rollback="yes", last_from="0.2.0", installed="0.2.1",
                    candidate="0.2.1", last_result="ok"))
app.fill_updates(app.page_boxes["updates"])
app.page_boxes["updates"].show_all()
pump(0.5)
page = app.page_boxes["updates"]
shown = words(page)
check("problem-is-said", True, "Could not reach the update servers. Is the network on?" in shown)
check("removal-is-said", True, any(w.startswith("Some updates would take programs away") for w in shown))
check("os-chip-says-could-not-look", True, "Could not look" in words(row_of(page, "Personal OS")))
check("kept-is-said", True, any(w.startswith("Personal OS kept 3 of the files you had changed") for w in shown))
check("update-now-row-when-nothing-is-ready", ["Update now", "Looks for updates and installs all of them right away. "
                                                 "No password is needed.", "[Update now]"], words(row_of(page, "Update now")))
check("restart-row", ["Restart to finish", "Updates were installed. Some of them only work after the computer has started again.",
                      "[Restart now]"], words(row_of(page, "Restart to finish")))
check("put-back-row", ["Go back one version", "Puts Personal OS 0.2.0 back. Version 0.2.1 is not offered again until a newer "
                       "one comes.", "[Put the earlier version back]"], words(row_of(page, "Go back one version")))
check("notes-of-this-version", True, row_of(page, "What is in Personal OS 0.2.1") is not None)

questions = []
answer = [False]
app.ask = lambda title, text, **more: (questions.append((title, text, more.get("ok"), more.get("warning"))), answer[0])[1]
open(log, "w").close()
press(page, "Put the earlier version back")
pump(0.8)
check("put-back-asks-first", [("Go back one version?", "Put it back", True)], [(q[0], q[2], q[3]) for q in questions])
check("put-back-refused-does-nothing", [], calls())
answer[0] = True
press(app.page_boxes["updates"], "Put the earlier version back")
check("put-back-asks-the-program", True, wait_for("rollback"))
pump(1.0)

questions.clear()
answer[0] = False
press(app.page_boxes["updates"], "Restart now")
pump(0.8)
check("restart-asks-first", [("Restart now?", "Restart", True)], [(q[0], q[2], q[3]) for q in questions])
check("restart-refused-does-nothing", False, "restart" in calls())
answer[0] = True
press(app.page_boxes["updates"], "Restart now")
check("restart-runs-the-command", True, wait_for("restart"))

# ---- no status yet -------------------------------------------------------------------------------------------------------------
os.remove(os.path.join(state, "status"))
app.fill_updates(app.page_boxes["updates"])
app.page_boxes["updates"].show_all()
pump(0.5)
page = app.page_boxes["updates"]
check("nothing-known-os-row", ["Personal OS", "Nothing has been looked at yet.", "Not looked at"], words(row_of(page, "Personal OS")))
check("nothing-known-last-looked", ["Last looked", "Not yet.", "[Check now]"], words(row_of(page, "Last looked")))
check("nothing-known-update-now-row", ["Update now", "Looks for updates and installs all of them right away. No password is "
                                       "needed.", "[Update now]"], words(row_of(page, "Update now")))
check("nothing-known-mode-is-the-shipped-one", ["Install by themselves"],
      [b.get_label() for b in walk(page) if isinstance(b, Gtk.RadioButton) and b.get_active()])

# ---- a status without a mode says the one Personal OS is delivered with; a mode that is none of the three, the careful one --------------
def chosen():
    return [b.get_label() for b in walk(app.page_boxes["updates"]) if isinstance(b, Gtk.RadioButton) and b.get_active()]


def draw():
    app.fill_updates(app.page_boxes["updates"])
    app.page_boxes["updates"].show_all()
    pump(0.4)


write_status("".join(line for line in status().splitlines(True) if not line.startswith("mode=")))
draw()
check("no-mode-line-shows-install-by-themselves", ["Install by themselves"], chosen())
write_status(status(mode="banana"))
draw()
check("unknown-mode-shows-the-careful-one", ["Tell me"], chosen())

# ---- the status changes by itself ---------------------------------------------------------------------------------------------------
write_status(status(os_update="0", base_count="0", installed="0.2.1", candidate="0.2.1"))
before = app.page_boxes["updates"]
shown_before = words(before)
app.updates_tick()
pump(0.5)
check("tick-draws-again-when-the-status-changed", True, words(app.page_boxes["updates"]) != shown_before)
check("tick-says-up-to-date", ["Personal OS", "Version 0.2.1. This is the newest version.", "Up to date"],
      words(row_of(app.page_boxes["updates"], "Personal OS")))
rebuilt = row_of(app.page_boxes["updates"], "Personal OS")
app.updates_tick()
pump(0.3)
check("tick-leaves-the-page-when-nothing-changed", True, row_of(app.page_boxes["updates"], "Personal OS") is rebuilt)

# ---- leaving the page -------------------------------------------------------------------------------------------------------------------
for entry in app.menu.get_children():
    if entry.page == "apps":
        app.menu.select_row(entry)
pump(0.5)
check("leaving-ends-the-timer", None, app.updates_timer)
