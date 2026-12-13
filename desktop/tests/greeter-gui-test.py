#!/usr/bin/python3
"""Opens the login screen (the real program, in its demo mode, in an ordinary window on a virtual screen) and sends
keys to it the way the toolkit hands them over, to check what the password box does with a key that is held down:
a letter, a digit or Enter counts once for each time its key goes down and up, however many times the toolkit repeats
it in between (a virtual PC that stops for a moment lets one tap look like a long press, and one tap then typed a
dozen letters), while the keys that delete or move (BackSpace, Delete, the arrows) go on repeating. It also checks
that Escape still starts over, that a key held in one place and let go in another does not stay "down" for good, and
the same rules on their own (the program's HeldKeys). And the Restart and Shut down buttons in the corner: a first
press only says "press again" (and takes the word back after a while, or on Escape), the second one gives the order,
and a refusal of the login service is shown with its own words. Run by run-tests.sh when GTK and Xvfb are there:
    xvfb-run -a python3 greeter-gui-test.py LOGIN-SCREEN-PROGRAM

Every line it prints is "ok NAME" or a line that says what was wrong."""
import contextlib
import importlib.machinery
import importlib.util
import io
import subprocess
import sys
import time

sys.dont_write_bytecode = True
greeter_path = sys.argv[1]

loader = importlib.machinery.SourceFileLoader("greeter", greeter_path)
spec = importlib.util.spec_from_loader("greeter", loader)
g = importlib.util.module_from_spec(spec)
loader.exec_module(g)

import gi  # noqa: E402

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk  # noqa: E402


def check(name, expected, actual):
    if expected == actual:
        print("ok %s" % name)
    else:
        print("FAIL %s:\n  expected: %r\n  actual:   %r" % (name, expected, actual))


def pump(rounds=6):
    for _ in range(rounds):
        while Gtk.events_pending():
            Gtk.main_iteration()
        time.sleep(0.005)


# ---- the rules on their own ---------------------------------------------------------------------------------------

held = g.HeldKeys()
seen = []


def press(code, name):
    seen.append("%s:%s" % (name, "dropped" if held.press(code, name) else "kept"))


press(38, "a")
press(38, "a")
press(38, "a")
held.release(38)
press(38, "a")
held.release(38)
check("rules-a-letter-counts-once-for-each-time-its-key-goes-down", "a:kept a:dropped a:dropped a:kept", " ".join(seen))

seen.clear()
press(22, "BackSpace")
press(22, "BackSpace")
press(119, "Delete")
press(119, "Delete")
press(113, "Left")
press(113, "Left")
press(114, "Right")
press(114, "Right")
held.release(22)
held.release(119)
held.release(113)
held.release(114)
check("rules-the-keys-that-delete-or-move-go-on-repeating",
      "BackSpace:kept BackSpace:kept Delete:kept Delete:kept Left:kept Left:kept Right:kept Right:kept", " ".join(seen))

seen.clear()
press(36, "Return")
press(36, "Return")
held.release(36)
press(36, "Return")
held.release(36)
press(10, "1")
press(11, "2")
press(11, "2")
press(10, "1")
held.release(10)
held.release(11)
check("rules-enter-and-digits-count-once-and-two-keys-held-together-each-count-once",
      "Return:kept Return:dropped Return:kept 1:kept 2:kept 2:dropped 1:dropped", " ".join(seen))

seen.clear()
press(0, "x")
press(0, "x")
check("rules-a-key-without-a-place-on-the-keyboard-is-never-dropped", "x:kept x:kept", " ".join(seen))

seen.clear()
press(38, "a")
held.reset()
press(38, "a")
held.release(38)
check("rules-forgetting-all-keys-at-once", "a:kept a:kept", " ".join(seen))

held.release(99)        # a key that was never down
check("rules-letting-go-of-a-key-that-was-not-down-is-harmless", False, held.press(99, "q"))
held.release(99)

# ---- the version that stands beside the name ------------------------------------------------------------------------

import os  # noqa: E402
import tempfile  # noqa: E402


def version_of(description):
    with tempfile.NamedTemporaryFile("w", suffix=".os-release", delete=False, encoding="utf-8") as handle:
        handle.write(description)
    try:
        return g.system_version(handle.name)
    finally:
        os.unlink(handle.name)


check("version-is-read-from-the-systems-description", "0.3.4", version_of('PRETTY_NAME="Personal OS 0.3.4"\nVERSION_ID="0.3.4"\n'))
check("version-may-stand-without-quotation-marks", "0.3.4", version_of("VERSION_ID=0.3.4\n"))
check("version-with-more-than-a-number-is-not-shown", "", version_of('VERSION_ID="0.3.4; reboot"\n'))
check("version-with-letters-is-not-shown", "", version_of('VERSION_ID="trixie"\n'))
check("version-too-long-is-not-shown", "", version_of('VERSION_ID="' + "1" * 30 + '"\n'))
check("version-that-the-description-does-not-have-is-not-shown", "", version_of('NAME="Personal OS"\n'))
check("version-of-a-description-that-is-not-there-is-not-shown", "", g.system_version("/nonexistent/os-release"))

# ---- the real window ----------------------------------------------------------------------------------------------

screen = g.Screen(Gtk, GLib, Gdk, GdkPixbuf, g.DemoGreetd(), g.read_conf(), False, True)
window = screen.window
window.show_all()
pump(20)
screen.entry.grab_focus()
pump(10)


def words_on(widget, found=None):
    """-> the text of every label in the window"""
    found = [] if found is None else found
    if isinstance(widget, Gtk.Label):
        found.append(widget.get_text())
    if isinstance(widget, Gtk.Container):
        for child in widget.get_children():
            words_on(child, found)
    return found


_version = g.system_version()
check("window-the-name-has-the-version-of-the-system-beside-it", True,
      ("Personal OS" + (" " + _version if _version else "")) in words_on(window))
gdk_window = window.get_window()
display = Gdk.Display.get_default()
keyboard = display.get_default_seat().get_keyboard()
keymap = Gdk.Keymap.get_for_display(display)
now = [1000]


def send(kind, name):
    """One key event, as the toolkit's own backend would hand it over."""
    keyval = Gdk.keyval_from_name(name)
    found, keys = keymap.get_entries_for_keyval(keyval)
    event = Gdk.Event.new(kind)
    event.window = gdk_window
    event.send_event = True
    now[0] += 5
    event.time = now[0]
    event.state = 0
    event.keyval = keyval
    event.hardware_keycode = keys[0].keycode if found else 0
    event.group = 0
    event.set_device(keyboard)
    Gtk.main_do_event(event)
    pump(3)


DOWN, UP = Gdk.EventType.KEY_PRESS, Gdk.EventType.KEY_RELEASE


def tap(name):
    send(DOWN, name)
    send(UP, name)


def text():
    return screen.entry.get_text()


def clear():
    screen.entry.set_text("")
    screen.held.reset()


send(DOWN, "a")
check("window-a-key-that-goes-down-types-its-letter", "a", text())
send(DOWN, "a")
send(DOWN, "a")
send(DOWN, "a")
check("window-the-same-key-repeated-while-it-is-down-types-nothing-more", "a", text())
send(UP, "a")
send(DOWN, "a")
send(UP, "a")
check("window-after-it-is-let-go-the-key-types-again", "aa", text())

clear()
send(DOWN, "x")
send(DOWN, "y")
for _ in range(6):
    send(DOWN, "x")
    send(DOWN, "y")
send(UP, "x")
send(UP, "y")
check("window-two-keys-held-together-type-one-letter-each", "xy", text())

clear()
for name in ("a", "b", "c", "d", "e"):
    tap(name)
check("window-letters-typed-one-after-the-other", "abcde", text())
for _ in range(3):
    send(DOWN, "BackSpace")
send(UP, "BackSpace")
check("window-backspace-held-down-goes-on-deleting", "ab", text())

clear()
for name in ("a", "b", "c", "d"):
    tap(name)
send(DOWN, "Left")
send(DOWN, "Left")
send(DOWN, "Left")
send(UP, "Left")
send(DOWN, "x")
send(UP, "x")
check("window-an-arrow-held-down-goes-on-moving", "axbcd", text())

clear()
tap("1")
send(DOWN, "2")
for _ in range(5):
    send(DOWN, "2")
send(UP, "2")
tap("3")
check("window-a-digit-held-down-types-once", "123", text())

clear()
tap("a")
tap("b")
tap("Escape")
check("window-escape-still-starts-over", "", text())

clear()
send(DOWN, "a")
focus = Gdk.Event.new(Gdk.EventType.FOCUS_CHANGE)
focus.window = gdk_window
focus.send_event = True
focus.in_ = 0
focus.set_device(keyboard)
window.emit("focus-out-event", focus)
pump(3)
send(DOWN, "a")
check("window-leaving-the-window-forgets-the-keys-that-were-down", "aa", text())
send(UP, "a")



# ---- the buttons in the corner ------------------------------------------------------------------------------------

clear()
screen.say("")
restart, shut = screen.power["reboot"], screen.power["poweroff"]
check("buttons-their-words", "Restart|Shut down", "%s|%s" % (restart.get_label(), shut.get_label()))

restart.emit("clicked")
pump(3)
check("buttons-a-first-press-only-asks-for-another", "Restart: press again|Shut down|Press Restart again to restart this PC.|reboot",
      "%s|%s|%s|%s" % (restart.get_label(), shut.get_label(), screen.message.get_text(), screen.armed))

shut.emit("clicked")
pump(3)
check("buttons-a-first-press-on-the-other-one-moves-it", "Restart|Shut down: press again|Press Shut down again to shut this PC down.|poweroff",
      "%s|%s|%s|%s" % (restart.get_label(), shut.get_label(), screen.message.get_text(), screen.armed))

screen.time_is_up("poweroff", screen.presses - 1)
check("buttons-an-old-timer-does-not-undo-a-newer-press", "Shut down: press again|poweroff", "%s|%s" % (shut.get_label(), screen.armed))
screen.time_is_up("poweroff", screen.presses)
check("buttons-after-a-while-the-first-press-is-taken-back", "Shut down||", "%s|%s|%s" % (shut.get_label(), screen.armed or "", screen.message.get_text()))

restart.emit("clicked")
pump(3)
tap("Escape")
check("buttons-escape-takes-a-first-press-back", "Restart||", "%s|%s|%s" % (restart.get_label(), screen.armed or "", screen.message.get_text()))

seen_out = io.StringIO()
restart.emit("clicked")
with contextlib.redirect_stdout(seen_out):
    restart.emit("clicked")
pump(3)
check("buttons-the-second-press-gives-the-order", "would run: systemctl reboot\n|Restart|Restarting...", "%s|%s|%s" % (seen_out.getvalue(), restart.get_label(), screen.message.get_text()))

# the real thing, with a made-up systemctl that answers as the login service does
asked = []


def made_up_run(argument, **_):
    asked.append(argument)
    return subprocess.CompletedProcess(argument, made_up_run.status, "", made_up_run.said)


real_run = subprocess.run
subprocess.run = made_up_run
screen.demo = False
screen.say("")
made_up_run.status = 1
made_up_run.said = ("Failed to reboot system via logind: Interactive authentication required.\n"
                    "Failed to start reboot.target: Interactive authentication required.\n"
                    "See system logs and 'systemctl status reboot.target' for details.\n")
restart.emit("clicked")
restart.emit("clicked")
pump(40)
check("buttons-a-refusal-is-shown-with-its-first-line", "That did not work: Failed to reboot system via logind: Interactive authentication required.",
      screen.message.get_text())
check("buttons-after-a-refusal-they-can-be-pressed-again", "True|True|False", "%s|%s|%s" % (restart.get_sensitive(), shut.get_sensitive(), screen.power_busy))
check("buttons-the-order-was-reboot-without-a-shell", [["systemctl", "reboot"]], asked)

made_up_run.status = 0
made_up_run.said = ""
del asked[:]
screen.say("")
shut.emit("clicked")
shut.emit("clicked")
pump(40)
check("buttons-an-accepted-order-leaves-the-words-and-the-buttons-as-they-are", "Shutting down...|False|False|True",
      "%s|%s|%s|%s" % (screen.message.get_text(), restart.get_sensitive(), shut.get_sensitive(), screen.power_busy))
check("buttons-the-order-was-poweroff", [["systemctl", "poweroff"]], asked)
restart.emit("clicked")
pump(3)
check("buttons-no-new-press-while-the-order-is-being-given", "Restart", restart.get_label())


def no_such_program(argument, **_):
    raise FileNotFoundError(2, "No such file or directory: 'systemctl'")


subprocess.run = no_such_program
screen.power_busy = False
for each in (restart, shut):
    each.set_sensitive(True)
shut.emit("clicked")
shut.emit("clicked")
pump(40)
check("buttons-a-missing-program-is-told-in-words", "That did not work: [Errno 2] No such file or directory: 'systemctl'", screen.message.get_text())
subprocess.run = real_run
