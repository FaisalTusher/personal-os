#!/usr/bin/python3
"""Opens the Bluetooth page of the Settings window on a virtual screen, with a made-up personal-os-bluetooth that this test steers (what
it says, what it does when it is asked), and checks what the page shows and what it asks the program to do: the switch, the lists, the
look for devices, connect, disconnect and forget, and the window of a pairing with its questions. Run by run-tests.sh when GTK and
Xvfb are there:
    xvfb-run -a python3 bluetooth-gui-test.py SETTINGS-PROGRAM WORK-FOLDER

Every line it prints is "ok NAME" or a line that says what was wrong."""
import importlib.machinery
import importlib.util
import json
import os
import re
import stat
import sys
import time

sys.dont_write_bytecode = True
settings_path, work = sys.argv[1:3]
state_file = os.path.join(work, "state.json")
log_file = os.path.join(work, "commands.log")

PROGRAM = '''#!/usr/bin/python3
import json, os, sys, time
work = %r
args = sys.argv[1:]
with open(os.path.join(work, "commands.log"), "a") as log:
    log.write(" ".join(args) + "\\n")

def load():
    with open(os.path.join(work, "state.json")) as handle:
        return json.load(handle)

def save(state):
    with open(os.path.join(work, "state.json.new"), "w") as handle:
        json.dump(state, handle)
    os.replace(os.path.join(work, "state.json.new"), os.path.join(work, "state.json"))

def exists(name):
    return os.path.exists(os.path.join(work, name))

def find(state, address):
    for device in state["devices"]:
        if device["address"] == address:
            return device
    return None

if args[:2] == ["status", "--json"]:
    if exists("status-garbage"):
        print("this is not JSON")
    elif exists("status-fails"):
        sys.exit(1)
    else:
        sys.stdout.write(open(os.path.join(work, "state.json")).read())
elif args[:1] == ["power"]:
    if exists("fail-power"):
        sys.stderr.write("Bluetooth is switched off by the system. Switch it on first.\\n")
        sys.exit(1)
    state = load()
    state["powered"] = args[1] == "on"
    save(state)
    print("done")
elif args[:1] == ["scan"]:
    state = load()
    state["discovering"] = True
    save(state)
    stop = []
    import signal
    signal.signal(signal.SIGTERM, lambda *_: stop.append(1))
    seconds = float(open(os.path.join(work, "scan-seconds")).read()) if exists("scan-seconds") else 1.0
    end = time.time() + seconds
    while time.time() < end and not stop:
        time.sleep(0.05)
    state = load()
    state["discovering"] = False
    for device in json.load(open(os.path.join(work, "nearby.json"))):
        if not find(state, device["address"]):
            state["devices"].append(device)
    save(state)
    print("{}")
elif args[:1] in (["connect"], ["disconnect"], ["remove"]):
    if exists("fail-action"):
        sys.stderr.write("The device could not be reached. Is it switched on, and close by?\\n")
        sys.exit(1)
    state = load()
    device = find(state, args[1])
    if args[0] == "remove":
        state["devices"] = [d for d in state["devices"] if d["address"] != args[1]]
    elif device:
        device["connected"] = args[0] == "connect"
    save(state)
    print("done")
elif args[:1] == ["pair"]:
    steps = json.load(open(os.path.join(work, "pair-steps.json")))
    for step in steps:
        if "emit" in step:
            sys.stdout.write(json.dumps(step["emit"]) + "\\n")
            sys.stdout.flush()
        if "crash" in step:
            sys.stderr.write(step["crash"] + "\\n")
            sys.exit(1)
        if "expect" in step:
            line = sys.stdin.readline().strip()
            with open(os.path.join(work, "answers.log"), "a") as answers:
                answers.write(line + "\\n")
            if line == "cancel":
                print(json.dumps({"event": "done", "ok": False, "connected": False, "message": "The pairing was cancelled."}))
                sys.exit(1)
        if "wait" in step:
            line = sys.stdin.readline().strip()
            with open(os.path.join(work, "answers.log"), "a") as answers:
                answers.write(line + "\\n")
            if line == "cancel":
                print(json.dumps({"event": "done", "ok": False, "connected": False, "message": "The pairing was cancelled."}))
                sys.exit(1)
        if step.get("pair"):
            state = load()
            device = find(state, args[1])
            device["paired"] = True
            device["connected"] = True
            save(state)
else:
    sys.exit(2)
''' % work

program = os.path.join(work, "the-bluetooth")
with open(program, "w") as handle:
    handle.write(PROGRAM)
os.chmod(program, os.stat(program).st_mode | stat.S_IXUSR)
os.environ["PERSONAL_OS_BLUETOOTH"] = program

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
            if part.get_visible():
                found.append("[%s]" % part.get_label())
        elif isinstance(part, Gtk.Label) and part.get_text() and part.get_visible() and not isinstance(part.get_parent(), Gtk.Button):
            found.append(part.get_text())
    return found


def buttons(widget, label):
    return [part for part in walk(widget) if isinstance(part, Gtk.Button) and part.get_label() == label and part.get_visible()]


def rows(widget):
    return [part for part in walk(widget) if isinstance(part, Gtk.Box) and part.get_style_context().has_class("row")]


def switches(widget):
    return [part for part in walk(widget) if isinstance(part, Gtk.Switch)]


def commands():
    try:
        with open(log_file, encoding="utf-8") as handle:
            return handle.read().splitlines()
    except OSError:
        return []


def device(address, name, kind="other", paired=False, connected=False, trusted=False, rssi=None, battery=None):
    return {"address": address, "name": name, "kind": kind, "paired": paired, "connected": connected, "trusted": trusted,
            "rssi": rssi, "battery": battery}


def say(powered=True, blocked="none", devices=None, present=True, **more):
    state = {"present": present, "powered": powered, "blocked": blocked, "discovering": False, "name": "this-pc", "summary": "x",
             "devices": devices if devices is not None else []}
    state.update(more)
    tmp = state_file + ".new"
    with open(tmp, "w", encoding="utf-8") as handle:
        handle.write(json.dumps(state) + "\n")
    os.replace(tmp, state_file)


def flag(name, on=True):
    path = os.path.join(work, name)
    if on:
        open(path, "w").close()
    elif os.path.exists(path):
        os.remove(path)


def select(page):
    for entry in app.menu.get_children():
        if entry.page == page:
            app.menu.select_row(entry)
    pump(1.5)


def page():
    return app.page_boxes["bluetooth"]


def steps(*items):
    with open(os.path.join(work, "pair-steps.json"), "w", encoding="utf-8") as handle:
        json.dump(list(items), handle)
    for name in ("answers.log",):
        if os.path.exists(os.path.join(work, name)):
            os.remove(os.path.join(work, name))


def answers():
    try:
        with open(os.path.join(work, "answers.log"), encoding="utf-8") as handle:
            return handle.read().splitlines()
    except OSError:
        return []


# ---- what is taken as the program's answer (no window needed) ---------------------------------------------------------------
HEADSET = device("AA:BB:CC:DD:EE:01", "Headset", "audio", True, False, True, -50, 80)
MOUSE = device("AA:BB:CC:DD:EE:02", "Mouse", "mouse", True, True, True, None, 60)
PHONE = device("AA:BB:CC:DD:EE:03", "Phone", "phone", False, False, False, -60)
UNNAMED = device("AA:BB:CC:DD:EE:04", "", "other", False, False, False, -70)
FACTS = {"present": True, "powered": True, "blocked": "none", "discovering": False, "name": "pc", "summary": "ok",
         "devices": [HEADSET, MOUSE, PHONE, UNNAMED]}
got = s.bluetooth_facts(json.dumps(FACTS))
check("facts-are-taken", (True, True, "none", 4, "pc"), (got["present"], got["powered"], got["blocked"], len(got["devices"]), got["name"]))
check("facts-keep-the-devices-as-said", HEADSET, got["devices"][0])
check("facts-of-no-bluetooth", {"present": False, "reason": "no-adapter", "summary": "none"},
      s.bluetooth_facts(json.dumps({"present": False, "reason": "no-adapter", "summary": "none"})))
check("facts-of-no-bluetooth-with-an-odd-reason", "service", s.bluetooth_facts(json.dumps({"present": False, "reason": "?", "summary": ""}))["reason"])
check("facts-that-are-not-json", [None, None, None, None], [s.bluetooth_facts(t) for t in ("", "no", "[1]", "{}")])
for what, change in (("powered-missing", {"powered": None}), ("powered-not-a-bool", {"powered": 1}), ("discovering-not-a-bool", {"discovering": "no"}),
                     ("blocked-unknown", {"blocked": "maybe"}), ("devices-not-a-list", {"devices": {}}), ("too-many-devices", {"devices": [HEADSET] * 301})):
    bad = dict(FACTS)
    bad.update(change)
    if change.get("powered", 0) is None:
        del bad["powered"]
    check("facts-with-%s-are-nothing" % what, None, s.bluetooth_facts(json.dumps(bad)))
odd = dict(FACTS, devices=[dict(HEADSET, address="aa:bb"), dict(HEADSET, address="aa:bb:cc:dd:ee:01"), "x", dict(HEADSET, kind="toaster", name="a\x07b\u202ec"),
                           dict(HEADSET, battery=500, rssi="loud", paired="yes")])
got = s.bluetooth_facts(json.dumps(odd))
check("devices-with-a-bad-address-are-left-out", 2, len(got["devices"]))
check("an-unknown-kind-is-other", "other", got["devices"][0]["kind"])
check("a-name-is-made-safe", "abc", got["devices"][0]["name"])
check("a-battery-or-signal-that-is-not-sane-is-nothing", (None, None, False), (got["devices"][1]["battery"], got["devices"][1]["rssi"], got["devices"][1]["paired"]))
check("plain-cuts-and-cleans", ("a b", 5, ""), (s.plain("a\n\tb"), len(s.plain("x" * 99, 5)), s.plain(None)))
check("signal-words", ["", "Very close", "Close", "Far away"], [s.signal_words(v) for v in (None, -40, -65, -90)])
_names = [p[0] for p in s.PAGES]
check("the-page-is-after-network", ["network", "bluetooth", "sound"], _names[_names.index("network"):_names.index("network") + 3])

# ---- the program does not answer ----------------------------------------------------------------------------------------------
nearby = [PHONE, UNNAMED, device("AA:BB:CC:DD:EE:05", "<b>Bold</b> & co", "keyboard", rssi=-80)]
with open(os.path.join(work, "nearby.json"), "w") as handle:
    json.dump(nearby, handle)
say()
flag("status-garbage")
app = s.Settings((Gtk, GLib, Gdk, GdkPixbuf, Pango), s.parse_arguments(["bluetooth"]))
pump(2.0)
shown = words(page())
check("garbage-answer-is-said", True, "The Bluetooth program does not answer. Try this page again in a moment." in shown)
check("garbage-answer-has-no-switch", 0, len(switches(page())))
flag("status-garbage", False)
flag("status-fails")
select("look")
select("bluetooth")
check("failing-program-is-said", True, "The Bluetooth program does not answer. Try this page again in a moment." in words(page()))
flag("status-fails", False)

# ---- no Bluetooth ---------------------------------------------------------------------------------------------------------------
for reason, summary in (("not-installed", "Bluetooth is not installed on this computer."), ("no-adapter", "This computer has no Bluetooth."),
                        ("service", "Bluetooth is not running."), ("access", "You are not allowed to use Bluetooth on this computer.")):
    say(present=False, reason=reason, summary=summary)
    select("look")
    select("bluetooth")
    shown = words(page())
    check("absent-%s-says-so" % reason, (True, True), (summary in shown, s.BT_ABSENT[reason] in shown))
    check("absent-%s-has-no-switch-and-no-lists" % reason, (0, False), (len(switches(page())), "Your devices" in shown))
check("no-other-systems-name-on-the-page", [], [w for w in words(page()) if OTHER_SYSTEMS.search(w)])

# ---- off ---------------------------------------------------------------------------------------------------------------------------
say(powered=False, devices=[HEADSET, MOUSE])
select("look")
select("bluetooth")
shown = words(page())
check("off-has-the-switch-off", [False], [sw.get_active() for sw in switches(page())])
check("off-says-off", True, "Off" in shown)
check("off-shows-no-devices", (False, False), ("Your devices" in shown, "Headset" in shown))
check("there-is-one-timer", True, app.bt_timer is not None)

# a hard switch
say(powered=False, blocked="hard")
select("look")
select("bluetooth")
check("hard-switch-makes-the-switch-unusable", [False], [sw.get_sensitive() for sw in switches(page())])
check("hard-switch-is-said", True, any("Switch it on there first." in w for w in words(page())))

# ---- the switch --------------------------------------------------------------------------------------------------------------------
say(powered=False, devices=[HEADSET, MOUSE])
select("look")
select("bluetooth")
before = len(commands())
switches(page())[0].set_active(True)
check("switch-on-asks-the-program", True, until(lambda: "power on" in commands()[before:]))
check("switch-on-shows-the-lists", True, until(lambda: "Your devices" in words(page()), 12))
shown = words(page())
check("on-says-it-cannot-be-seen", True, "On. This computer cannot be seen by other devices." in shown)
check("on-shows-the-switch-on-and-usable", ([True], [True]), ([sw.get_active() for sw in switches(page())], [sw.get_sensitive() for sw in switches(page())]))

# a switch that fails
say(powered=False)
select("look")
select("bluetooth")
flag("fail-power")
switches(page())[0].set_active(True)
check("failing-switch-says-why", True, until(lambda: any("Bluetooth is switched off by the system." in w for w in words(page())), 12))
check("failing-switch-stays-off", [False], [sw.get_active() for sw in switches(page())])
flag("fail-power", False)

# ---- the lists ---------------------------------------------------------------------------------------------------------------------
say(powered=True, devices=[HEADSET, MOUSE, dict(PHONE), UNNAMED, device("AA:BB:CC:DD:EE:05", "<b>Bold</b> & co", "keyboard", rssi=-80)])
select("look")
select("bluetooth")
shown = words(page())
check("lists-have-the-headings", (True, True), ("Your devices" in shown, "Add a device" in shown))
check("a-connected-device", True, "Connected \u00b7 Mouse" in shown)
check("a-device-that-is-not-connected", True, "Not connected \u00b7 Headphones or speaker" in shown)
check("a-battery-is-shown", True, "Battery 60%" in shown)
check("a-nearby-device-says-its-kind-and-distance", True, "Phone \u00b7 Close" in shown)
check("names-are-plain-text", True, "<b>Bold</b> & co" in shown)
check("unnamed-devices-are-counted-not-listed", True, "1 more nearby device has no name, so it is not shown." in shown)
check("buttons", (True, True, True, 2), ("[Disconnect]" in shown, "[Connect]" in shown, "[Look for devices]" in shown, shown.count("[Pair]")))
check("forget-for-each-paired", 2, shown.count("[Forget]"))
check("the-order-is-the-programs-then-the-nearby", True, shown.index("Headset") < shown.index("Mouse") < shown.index("Add a device") < shown.index("Phone"))
check("every-row-has-a-picture", True, all(any(isinstance(p, Gtk.Image) and p.get_pixbuf() is not None for p in walk(r)) for r in rows(page())[1:]))
check("no-other-systems-name-in-the-lists", [], [w for w in shown if OTHER_SYSTEMS.search(w)])

# connect, disconnect, forget
before = len(commands())
buttons(page(), "Connect")[0].clicked()
check("connect-asks-the-program", True, until(lambda: "connect AA:BB:CC:DD:EE:01" in commands()[before:]))
check("connect-is-shown", True, until(lambda: "[Connect]" not in words(page()), 12))
before = len(commands())
buttons(page(), "Disconnect")[0].clicked()
check("disconnect-asks-the-program", True, until(lambda: any(c.startswith("disconnect ") for c in commands()[before:])))
check("disconnect-is-shown", (True, 1), (until(lambda: words(page()).count("[Connect]") == 1 and words(page()).count("[Disconnect]") == 1, 12), words(page()).count("[Connect]")))
flag("fail-action")
buttons(page(), "Connect")[0].clicked()
check("failing-connect-says-why", True, until(lambda: any("The device could not be reached." in w for w in words(page())), 12))
flag("fail-action", False)
asked = []
app.ask = lambda title, text, **kw: (asked.append((title, text)), False)[1]
before = len(commands())
buttons(page(), "Forget")[0].clicked()
pump(0.5)
check("forget-asks-first", True, len(asked) == 1 and asked[0][0].startswith("Forget ") and "paired again" in asked[0][1])
check("forget-that-is-not-agreed-does-nothing", before, len(commands()))
app.ask = lambda title, text, **kw: True
buttons(page(), "Forget")[0].clicked()
check("forget-asks-the-program", True, until(lambda: any(c.startswith("remove ") for c in commands()[before:])))
check("forget-is-shown", True, until(lambda: words(page()).count("[Forget]") == 1, 12))

# ---- looking for devices -----------------------------------------------------------------------------------------------------------
say(powered=True, devices=[MOUSE])
flag("scan-seconds", False)
with open(os.path.join(work, "scan-seconds"), "w") as handle:
    handle.write("2.5")
select("look")
select("bluetooth")
check("before-a-look-there-are-no-nearby-devices", False, "Phone" in words(page()))
before = len(commands())
buttons(page(), "Look for devices")[0].clicked()
check("look-asks-the-program-for-15-seconds", True, until(lambda: "scan 15" in commands()[before:]))
check("while-looking-the-button-says-so", True, until(lambda: "[Looking...]" in words(page()), 8))
check("while-looking-the-button-cannot-be-used", [False], [b.get_sensitive() for b in walk(page()) if isinstance(b, Gtk.Button) and b.get_label() == "Looking..."])
check("after-the-look-the-nearby-devices-are-shown", True, until(lambda: "Phone \u00b7 Close" in words(page()), 14))
check("after-the-look-the-button-is-back", True, until(lambda: "[Look for devices]" in words(page()), 6))
check("a-look-ends-the-looking-state", False, app.bt_scanning)

# a look that is cut short by leaving the page
say(powered=True, devices=[MOUSE])
with open(os.path.join(work, "scan-seconds"), "w") as handle:
    handle.write("30")
select("look")
select("bluetooth")
buttons(page(), "Look for devices")[0].clicked()
check("a-long-look-starts", True, until(lambda: app.bt_scan_proc is not None and app.bt_scan_proc.poll() is None, 10))
proc = app.bt_scan_proc
select("look")
check("leaving-the-page-stops-the-look", True, until(lambda: proc.poll() is not None, 10))
check("leaving-the-page-ends-the-timer", None, app.bt_timer)
os.remove(os.path.join(work, "scan-seconds"))

# ---- pairing ---------------------------------------------------------------------------------------------------------------------------
def start_pairing(name="Phone"):
    say(powered=True, devices=[MOUSE, dict(PHONE)])
    select("look")
    select("bluetooth")
    buttons(page(), "Pair")[0].clicked()
    check("the-pairing-window-opens-%s" % name, True, until(lambda: app.bt_pair_dialog is not None, 10))
    return app.bt_pair_dialog


def dialog_words(dialog):
    return [w for w in words(dialog) if w]


def the_dialog_is_gone(dialog):
    return until(lambda: not dialog.get_visible() or dialog.get_window() is None, 10)


told = []
app.tell = lambda title, text, warning=False: told.append((title, text))

steps({"emit": {"event": "confirm", "code": "123456"}, "expect": "yes"},
      {"emit": {"event": "done", "ok": True, "connected": True, "message": "Paired with Phone and connected."}, "pair": True})
before = len(commands())
dialog = start_pairing("confirm")
check("pair-asks-the-program-for-this-device", True, until(lambda: "pair AA:BB:CC:DD:EE:03" in commands()[before:]))
check("pair-confirm-shows-the-number", True, until(lambda: any("123456" in w for w in dialog_words(dialog)), 10))
check("pair-confirm-asks-whether-it-matches", True, any("Does Phone show this number?" in w for w in dialog_words(dialog)))
shown = dialog_words(dialog)
check("pair-confirm-buttons", (True, True, True), ("[Yes, they match]" in shown, "[No, they differ]" in shown, "[Cancel]" in shown))
check("pair-confirm-has-no-entry", False, dialog.bt_parts["entry"].get_visible())
check("while-pairing-the-other-buttons-cannot-be-used", True, all(not b.get_sensitive() for b in buttons(page(), "Pair")) and
      all(not b.get_sensitive() for b in buttons(page(), "Look for devices")))
dialog.bt_parts["ok"].clicked()
check("pair-confirm-yes-is-sent", ["yes"], (until(lambda: answers() == ["yes"]) and answers()) or answers())
check("pair-done-closes-the-window", True, the_dialog_is_gone(dialog))
check("pair-done-is-shown", True, until(lambda: words(page()).count("[Forget]") == 2, 12))
check("pair-done-says-so", True, "Paired with Phone and connected." in words(page()))
check("pair-done-tells-nothing-of-failure", [], told)
check("pairing-is-over", None, app.bt_pairing)

steps({"emit": {"event": "confirm", "code": "654321"}, "expect": "no"},
      {"emit": {"event": "done", "ok": False, "connected": False, "message": "The numbers did not match, so nothing was paired."}})
dialog = start_pairing("no")
check("pair-no-shows-the-number", True, until(lambda: any("654321" in w for w in dialog_words(dialog)), 10))
dialog.bt_parts["no"].clicked()
check("pair-no-is-sent", True, until(lambda: answers() == ["no"]))
check("pair-no-closes-the-window", True, the_dialog_is_gone(dialog))
check("pair-no-tells-why", True, until(lambda: len(told) == 1, 6) and told[0][0] == "Could not pair with Phone" and
      told[0][1] == "The numbers did not match, so nothing was paired.")
del told[:]

steps({"emit": {"event": "pin"}, "expect": "pin"}, {"emit": {"event": "done", "ok": True, "connected": False, "message": "Paired with Phone, but it did not connect."}, "pair": True})
dialog = start_pairing("pin")
check("pair-pin-shows-an-entry", True, until(lambda: dialog.bt_parts["entry"].get_visible(), 10))
check("pair-pin-says-what-to-type", True, any("Type the code of Phone (often 0000 or 1234)." in w for w in dialog_words(dialog)))
check("pair-pin-has-no-yes-no", (False, True), (dialog.bt_parts["no"].get_visible(), dialog.bt_parts["ok"].get_visible()))
dialog.bt_parts["ok"].clicked()
pump(0.5)
check("pair-pin-empty-is-not-sent", [], answers())
dialog.bt_parts["entry"].set_text("0000")
dialog.bt_parts["ok"].clicked()
check("pair-pin-is-sent", True, until(lambda: answers() == ["0000"]))
check("pair-pin-closes-the-window", True, the_dialog_is_gone(dialog))
check("pair-pin-done-says-the-words", True, "Paired with Phone, but it did not connect." in words(page()))

steps({"emit": {"event": "passkey"}, "expect": "passkey"}, {"emit": {"event": "done", "ok": True, "connected": True, "message": "Paired."}, "pair": True})
dialog = start_pairing("passkey")
check("pair-passkey-shows-an-entry-for-six-digits", (True, 6), (until(lambda: dialog.bt_parts["entry"].get_visible(), 10), dialog.bt_parts["entry"].get_max_length()))
dialog.bt_parts["entry"].set_text("4711")
dialog.bt_parts["ok"].clicked()
check("pair-passkey-is-sent", True, until(lambda: answers() == ["4711"]))
check("pair-passkey-closes-the-window", True, the_dialog_is_gone(dialog))

steps({"emit": {"event": "show", "code": "999000"}, "wait": True},
      {"emit": {"event": "done", "ok": True, "connected": True, "message": "Paired."}, "pair": True})
dialog = start_pairing("show")
check("pair-show-tells-what-to-type-on-the-device", True, until(lambda: any("999000" in w for w in dialog_words(dialog)), 10))
check("pair-show-has-only-cancel", (False, False, False), (dialog.bt_parts["entry"].get_visible(), dialog.bt_parts["ok"].get_visible(), dialog.bt_parts["no"].get_visible()))
dialog.bt_parts["cancel"].clicked()
check("pair-cancel-is-sent", True, until(lambda: answers() == ["cancel"]))
check("pair-cancel-closes-the-window", True, the_dialog_is_gone(dialog))
check("pair-cancel-is-not-an-error", [], told)
check("pair-cancel-leaves-it-unpaired", False, [d for d in json.load(open(state_file))["devices"] if d["address"] == PHONE["address"]][0]["paired"])

steps({"emit": {"event": "show", "code": "1"}, "crash": "The program stopped: Bluetooth is not running."})
dialog = start_pairing("crash")
check("a-program-that-stops-ends-the-pairing-with-what-it-said", True, until(lambda: len(told) == 1, 10) and told[0][0] == "Could not pair with Phone" and
      "Bluetooth is not running." in told[0][1])
check("a-program-that-stops-closes-the-window", True, the_dialog_is_gone(dialog))
del told[:]

# the window closed with the cross
steps({"emit": {"event": "confirm", "code": "111111"}, "expect": "yes"})
dialog = start_pairing("close")
check("the-cross-shows-the-question-first", True, until(lambda: any("111111" in w for w in dialog_words(dialog)), 10))
dialog.response(Gtk.ResponseType.DELETE_EVENT)
check("the-cross-cancels", True, until(lambda: answers() == ["cancel"]))
check("the-cross-closes-the-window", True, the_dialog_is_gone(dialog))
check("the-cross-is-not-an-error", [], told)

# a pairing whose program cannot be started
say(powered=True, devices=[MOUSE, dict(PHONE)])
select("look")
select("bluetooth")
pair_button = buttons(page(), "Pair")[0]
saved = s.BLUETOOTH
s.BLUETOOTH = [os.path.join(work, "no-such-program")]
pair_button.clicked()
pump(0.5)
s.BLUETOOTH = saved
check("a-program-that-cannot-start-is-said", True, len(told) == 1 and told[0][0] == "Could not pair with Phone" and "could not be started" in told[0][1])
check("a-program-that-cannot-start-leaves-no-pairing", None, app.bt_pairing)
del told[:]

# leaving the page
select("bluetooth")
check("the-page-has-a-timer", True, app.bt_timer is not None)
select("look")
check("the-timer-goes-when-the-page-is-left", None, app.bt_timer)
select("bluetooth")
check("the-timer-is-back-when-the-page-is-back", True, app.bt_timer is not None)
check("coming-back-shows-the-lists-again", True, until(lambda: "Your devices" in words(page()), 12))
