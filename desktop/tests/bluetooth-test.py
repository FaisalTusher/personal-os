#!/usr/bin/python3
"""Tests of personal-os-bluetooth against a made-up Bluetooth service (fake-bluez.py) on a message bus of its own, with a made-up
radio switch and a made-up list of the computer's radios. Needs the toolkit's Python (gi) and dbus-daemon.
Usage: bluetooth-test.py PROGRAM
Every line it prints is "ok NAME" or a line that says what was wrong."""
import importlib.machinery
import importlib.util
import json
import os
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True
PROGRAM = os.path.abspath(sys.argv[1])
HERE = os.path.dirname(os.path.abspath(__file__))
FAKE = os.path.join(HERE, "fake-bluez.py")
WORK = tempfile.mkdtemp(prefix="bluetooth-test.", dir=os.environ.get("PERSONAL_OS_TEST_TMP") or None)
SYS_BT = os.path.join(WORK, "sys-bluetooth")
SYS_KILL = os.path.join(WORK, "sys-rfkill")
SWITCH = os.path.join(WORK, "rfkill-pipe")
CONF = os.path.join(WORK, "home", "bluetooth.conf")
CONTROL = os.path.join(WORK, "control")
INSTALLED = os.path.join(WORK, "installed-marker")
PYTHON = sys.executable
FAILED = []


def check(name, expected, actual):
    if expected == actual:
        print("ok %s" % name)
    else:
        FAILED.append(name)
        print("FAIL %s:\n  expected: %r\n  actual:   %r" % (name, expected, actual))


def contains(name, text, part):
    if part in text:
        print("ok %s" % name)
    else:
        FAILED.append(name)
        print("FAIL %s: %r is not in %r" % (name, part, text))


# ---- the made-up world ----------------------------------------------------------------------------------------------------------
os.makedirs(os.path.join(SYS_BT, "hci0"))
os.makedirs(os.path.join(SYS_KILL, "rfkill0"))
os.makedirs(CONTROL)
for name, value in (("type", "bluetooth"), ("soft", "0"), ("hard", "0")):
    with open(os.path.join(SYS_KILL, "rfkill0", name), "w", encoding="utf-8") as handle:
        handle.write(value + "\n")
with open(INSTALLED, "w", encoding="utf-8") as handle:
    handle.write("here\n")

NASTY = "Evil\u202e\u0007 name\n\twith \u200b tricks " + "x" * 100
SCENARIO = {
    "adapters": [{"name": "hci0", "alias": "this-pc", "powered": False}],
    "devices": [
        {"address": "AA:BB:CC:DD:EE:01", "alias": "Headset", "name": "Headset", "icon": "audio-headset", "paired": True,
         "trusted": True, "rssi": -50, "battery": 80},
        {"address": "AA:BB:CC:DD:EE:02", "alias": "Mouse", "name": "Mouse", "icon": "input-mouse", "paired": True,
         "connected": True, "trusted": True, "battery": 60},
        {"address": "AA:BB:CC:DD:EE:03", "alias": "Phone", "name": "Phone", "icon": "phone", "rssi": -60, "nearby": True,
         "pair": "confirm"},
        {"address": "AA:BB:CC:DD:EE:04", "alias": "AA-BB-CC-DD-EE-04", "rssi": -70, "nearby": True},
        {"address": "AA:BB:CC:DD:EE:05", "alias": NASTY, "name": NASTY, "icon": "input-keyboard", "rssi": -40, "nearby": True,
         "pair": "pin", "expect": "0000"},
        {"address": "AA:BB:CC:DD:EE:06", "alias": "Keyboard", "name": "Keyboard", "icon": "input-keyboard", "nearby": True,
         "pair": "passkey", "expect": 4711},
        {"address": "AA:BB:CC:DD:EE:07", "alias": "Speaker", "name": "Speaker", "icon": "audio-card", "nearby": True,
         "pair": "display"},
        {"address": "AA:BB:CC:DD:EE:08", "alias": "Earbuds", "name": "Earbuds", "icon": "audio-headphones", "nearby": True,
         "pair": "justworks"},
        {"address": "AA:BB:CC:DD:EE:09", "alias": "Broken", "name": "Broken", "nearby": True, "pair": "fail"},
        {"address": "AA:BB:CC:DD:EE:0A", "alias": "Slow", "name": "Slow", "nearby": True, "pair": "hang"},
        {"address": "AA:BB:CC:DD:EE:0B", "alias": "Sneaky", "name": "Sneaky", "nearby": True, "pair": "stranger"},
        {"address": "AA:BB:CC:DD:EE:0C", "alias": "Stubborn", "name": "Stubborn", "paired": True, "connect": "fail"},
        {"address": "AA:BB:CC:DD:EE:0D", "alias": "Desktop", "name": "Desktop", "icon": "computer", "paired": True},
        {"address": "AA:BB:CC:DD:EE:0E", "alias": "Pad", "name": "Pad", "icon": "input-gaming", "nearby": True},
    ],
}

daemon = None
bus_address = None
fake = None


def start_bus():
    global daemon, bus_address
    daemon = subprocess.Popen(["dbus-daemon", "--session", "--nofork", "--print-address=1"], stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, text=True)
    bus_address = daemon.stdout.readline().strip()


def env(extra=None):
    base = dict(os.environ)
    base.update({
        "PERSONAL_OS_BLUEZ_BUS": bus_address,
        "PERSONAL_OS_BLUEZ_FILES": INSTALLED,
        "PERSONAL_OS_BLUETOOTH_SYS": SYS_BT,
        "PERSONAL_OS_RFKILL_DEV": SWITCH,
        "PERSONAL_OS_RFKILL_SYS": SYS_KILL,
        "PERSONAL_OS_BLUETOOTH_CONF": CONF,
        "PERSONAL_OS_BLUETOOTH_POWER_WAIT": "2",
        "PERSONAL_OS_BLUETOOTH_CONNECT_WAIT": "10",
        "PERSONAL_OS_BLUETOOTH_PAIR_WAIT": "30",
        "PERSONAL_OS_BLUETOOTH_ANSWER_WAIT": "20",
    })
    base.update(extra or {})
    return base


def start_fake(scenario):
    """(Re)starts the made-up service with a scenario; the radios are on or off as the scenario says."""
    global fake
    stop_fake()
    shutil.rmtree(CONTROL, ignore_errors=True)
    os.makedirs(CONTROL)
    with open(os.path.join(WORK, "scenario.json"), "w", encoding="utf-8") as handle:
        json.dump(scenario, handle)
    with open(os.path.join(SYS_KILL, "rfkill0", "soft"), "w", encoding="utf-8") as handle:
        handle.write("1\n" if scenario.get("blocked") else "0\n")
    fake = subprocess.Popen([PYTHON, FAKE, os.path.join(WORK, "scenario.json"), CONTROL], env=env(), stderr=subprocess.PIPE)
    end = time.time() + 15
    while not os.path.exists(os.path.join(CONTROL, "ready")):
        if time.time() > end or fake.poll() is not None:
            print("FAIL the made-up service did not start: %s" % (fake.stderr.read().decode("utf-8", "replace") if fake.poll() is not None else "late"))
            sys.exit(1)
        time.sleep(0.05)


def stop_fake():
    global fake
    if fake is not None:
        fake.terminate()
        try:
            fake.wait(5)
        except subprocess.TimeoutExpired:
            fake.kill()
        fake = None


def calls():
    try:
        with open(os.path.join(CONTROL, "calls.log"), encoding="utf-8") as handle:
            return handle.read().splitlines()
    except OSError:
        return []


def state():
    with open(os.path.join(CONTROL, "state.json"), encoding="utf-8") as handle:
        return json.load(handle)


def run(args, extra=None, timeout=60):
    done = subprocess.run([PYTHON, PROGRAM] + args, env=env(extra), capture_output=True, text=True, timeout=timeout)
    return done.returncode, done.stdout, done.stderr


def facts(extra=None):
    code, out, err = run(["status", "--json"], extra)
    return json.loads(out)


def device(listing, address):
    for item in listing["devices"]:
        if item["address"] == address:
            return item
    return None


def wait_for(line_start, since=0, seconds=15):
    """Waits until the made-up service has written a line that starts so (after the first SINCE lines of its record)."""
    end = time.time() + seconds
    while time.time() < end:
        if any(line.startswith(line_start) for line in calls()[since:]):
            return True
        time.sleep(0.05)
    return False


def settle():
    """The made-up kernel handles a radio switch event a moment after it was written."""
    time.sleep(0.4)


# ---- the program as a module: the small pieces ---------------------------------------------------------------------------
loader = importlib.machinery.SourceFileLoader("bluetooth_program", PROGRAM)
spec = importlib.util.spec_from_loader("bluetooth_program", loader)
mod = importlib.util.module_from_spec(spec)
loader.exec_module(mod)

check("clean-keeps-plain-words", "Sony WH-1000XM4", mod.clean("Sony WH-1000XM4"))
check("clean-takes-out-control-characters", "ab", mod.clean("a\x07\x1bb"))
check("clean-makes-white-space-single", "a b c", mod.clean("a\n\t  b\r\nc"))
check("clean-takes-out-text-direction-tricks", "evil name", mod.clean("evil\u202e \u2066name\u2069"))
check("clean-takes-out-zero-width-characters", "ab", mod.clean("a\u200bb\ufeff"))
check("clean-cuts-at-the-limit", 60, len(mod.clean("x" * 500)))
check("clean-cuts-at-a-chosen-limit", "abc", mod.clean("abcdef", 3))
check("clean-keeps-other-scripts", "\u09ac\u09cd\u09b2\u09c1\u099f\u09c1\u09a5", mod.clean("\u09ac\u09cd\u09b2\u09c1\u099f\u09c1\u09a5"))
check("clean-of-what-is-not-text-is-nothing", ["", "", ""], [mod.clean(None), mod.clean(5), mod.clean(b"x")])
check("kinds", ["audio", "audio", "keyboard", "mouse", "mouse", "gamepad", "phone", "computer", "other", "other"],
      [mod.kind_of(i) for i in ("audio-headset", "audio-card", "input-keyboard", "input-mouse", "input-tablet", "input-gaming",
                                 "phone", "computer", "printer", None)])
check("unnamed-device-has-no-name", "", mod.device_facts("/x", {"org.bluez.Device1": {"Address": "aa:bb:cc:dd:ee:04", "Alias": "AA-BB-CC-DD-EE-04"}})["name"])
check("address-is-upper-case", "AA:BB:CC:DD:EE:04", mod.device_facts("/x", {"org.bluez.Device1": {"Address": "aa:bb:cc:dd:ee:04"}})["address"])
check("rssi-must-be-a-number", None, mod.device_facts("/x", {"org.bluez.Device1": {"Address": "aa:bb:cc:dd:ee:04", "RSSI": "loud"}})["rssi"])
check("battery-out-of-range-is-nothing", [None, None, 50],
      [mod.device_facts("/x", {"org.bluez.Device1": {"Address": "A"}, "org.bluez.Battery1": {"Percentage": p}})["battery"] for p in (101, "x", 50)])

# ---- nothing there ---------------------------------------------------------------------------------------------------------------
start_bus()
try:
    code, out, err = run(["status", "--json"], {"PERSONAL_OS_BLUEZ_FILES": os.path.join(WORK, "nothing-here")})
    found = json.loads(out)
    check("not-installed-says-so", (0, False, "not-installed", []), (code, found["present"], found["reason"], found["devices"]))
    contains("not-installed-has-words", found["summary"], "not installed")
    check("not-installed-text", (0, "Bluetooth is not installed on this computer.\n"),
          run(["status"], {"PERSONAL_OS_BLUEZ_FILES": os.path.join(WORK, "nothing-here")})[:2])
    for command in (["power", "on"], ["scan", "1"], ["connect", "AA:BB:CC:DD:EE:01"], ["pair", "AA:BB:CC:DD:EE:01"],
                    ["disconnect", "AA:BB:CC:DD:EE:01"], ["remove", "AA:BB:CC:DD:EE:01"]):
        code, out, err = run(command, {"PERSONAL_OS_BLUEZ_FILES": os.path.join(WORK, "nothing-here")})
        check("not-installed-%s-is-refused-with-3" % command[0], (3, "", "Bluetooth is not installed on this computer.\n"), (code, out, err))
    empty = os.path.join(WORK, "empty-sys")
    os.makedirs(os.path.join(empty, "hci0:256"))
    code, out, err = run(["status", "--json"], {"PERSONAL_OS_BLUETOOTH_SYS": empty})
    found = json.loads(out)
    check("no-radio-says-so", (0, False, "no-adapter"), (code, found["present"], found["reason"]))
    check("no-radio-power-is-refused-with-3", (3, "This computer has no Bluetooth.\n"), run(["power", "on"], {"PERSONAL_OS_BLUETOOTH_SYS": empty})[::2])
    found = json.loads(run(["status", "--json"])[1])
    check("service-not-running-says-so", (False, "service"), (found["present"], found["reason"]))
    check("no-service-restore-does-nothing", (0, False), (run(["restore"])[0], os.path.exists(CONF)))

    # ---- the service is there, Bluetooth is off ----------------------------------------------------------------------------------
    start_fake(dict(SCENARIO, blocked=True))
    listing = facts()
    check("off-is-said", (True, False, "soft", False, "this-pc"), (listing["present"], listing["powered"], listing["blocked"],
                                                                 listing["discovering"], listing["name"]))
    check("off-summary", "Bluetooth is off.", listing["summary"])
    check("status-text-is-the-summary", (0, "Bluetooth is off.\n"), run(["status"])[:2])
    check("only-known-devices-are-listed-before-a-scan", ["AA:BB:CC:DD:EE:02", "AA:BB:CC:DD:EE:01", "AA:BB:CC:DD:EE:0D", "AA:BB:CC:DD:EE:0C"],
          [d["address"] for d in listing["devices"]])
    mouse = device(listing, "AA:BB:CC:DD:EE:02")
    check("mouse-facts", ("Mouse", "mouse", True, True, True, 60, None), (mouse["name"], mouse["kind"], mouse["paired"], mouse["connected"],
                                                                         mouse["trusted"], mouse["battery"], mouse["rssi"]))
    headset = device(listing, "AA:BB:CC:DD:EE:01")
    check("headset-facts", ("Headset", "audio", True, False, 80, -50),
          (headset["name"], headset["kind"], headset["paired"], headset["connected"], headset["battery"], headset["rssi"]))
    check("connected-first-then-paired", [True, False, False, False], [d["connected"] for d in listing["devices"]])
    check("the-list-is-plain-ascii-json", True, all(ord(c) < 128 for c in run(["status", "--json"])[1]))

    # a radio that is switched off by the system: the request to switch on lets it on
    code, out, err = run(["power", "on"])
    check("power-on-says-so", (0, "Bluetooth is on.\n", ""), (code, out, err))
    check("power-on-let-the-radio-on-first", True, "rfkill unblock" in calls() and calls().index("rfkill unblock") < calls().index("Powered true"))
    check("power-on-is-seen", (True, "none"), (facts()["powered"], facts()["blocked"]))
    check("power-on-is-remembered", "power=on\n", open(CONF, encoding="utf-8").read())
    check("the-choice-file-is-private", 0o600, os.stat(CONF).st_mode & 0o777)
    check("summary-names-the-connected-device", "Bluetooth is on. Connected: Mouse.", facts()["summary"])
    code, out, err = run(["power", "on"])
    check("power-on-again-changes-nothing", (0, "Bluetooth is on.\n"), (code, out))
    check("power-on-again-does-not-switch-the-radio-again", 1, calls().count("rfkill unblock"))

    # looking for devices
    code, out, err = run(["scan", "1"])
    found = json.loads(out)
    check("scan-works", (0, ""), (code, err))
    check("scan-looked-and-stopped", True, any(c.startswith("StartDiscovery") for c in calls()) and any(c.startswith("StopDiscovery") for c in calls()))
    check("scan-ends-with-the-looking-over", False, found["discovering"])
    addresses = [d["address"] for d in found["devices"]]
    check("scan-finds-the-nearby-ones", True, all("AA:BB:CC:DD:EE:%02X" % n in addresses for n in range(1, 15)))
    check("scan-lists-the-paired-ones-first", ["AA:BB:CC:DD:EE:02", "AA:BB:CC:DD:EE:01"], addresses[:2])
    nasty = device(found, "AA:BB:CC:DD:EE:05")["name"]
    check("a-name-from-a-stranger-is-made-safe", True, len(nasty) <= 60 and nasty.startswith("Evil name with tricks x") and
          all(ord(c) >= 32 and c not in "\u202e\u200b" for c in nasty))
    check("an-unnamed-device-has-no-name", "", device(found, "AA:BB:CC:DD:EE:04")["name"])
    check("the-nearby-are-by-signal", ["AA:BB:CC:DD:EE:05", "AA:BB:CC:DD:EE:03", "AA:BB:CC:DD:EE:04"],
          [a for a in addresses if a in ("AA:BB:CC:DD:EE:03", "AA:BB:CC:DD:EE:04", "AA:BB:CC:DD:EE:05")])
    phone = device(found, "AA:BB:CC:DD:EE:03")
    check("phone-facts", ("Phone", "phone", False, False, False, -60), (phone["name"], phone["kind"], phone["paired"], phone["connected"],
                                                                         phone["trusted"], phone["rssi"]))
    for bad in (["abc"], ["0"], ["61"], ["1", "2"], ["-3"]):
        code, out, err = run(["scan"] + bad)
        check("scan-%s-is-not-understood" % "-".join(bad), (2, ""), (code, out))
    # a scan that is stopped from outside ends well and stops looking
    before = calls().count("StopDiscovery /org/bluez/hci0")
    proc = subprocess.Popen([PYTHON, PROGRAM, "scan", "40"], env=env(), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        # (the earlier scan left the devices visible; wait for the second StartDiscovery)
        end = time.time() + 15
        while calls().count("StartDiscovery /org/bluez/hci0") < 2 and time.time() < end:
            time.sleep(0.05)
        proc.send_signal(signal.SIGTERM)
        out, err = proc.communicate(timeout=20)
    finally:
        if proc.poll() is None:
            proc.kill()
    check("scan-stopped-from-outside-ends-with-an-answer", (0, True), (proc.returncode, json.loads(out)["present"]))
    check("scan-stopped-from-outside-stops-looking", before + 1, calls().count("StopDiscovery /org/bluez/hci0"))

    # connect, disconnect, forget
    code, out, err = run(["connect", "AA:BB:CC:DD:EE:01"])
    check("connect-works", (0, "Connected to Headset.\n", ""), (code, out, err))
    check("connect-is-seen", True, device(facts(), "AA:BB:CC:DD:EE:01")["connected"])
    check("connect-takes-a-lower-case-address", 0, run(["connect", "aa:bb:cc:dd:ee:0d"])[0])
    code, out, err = run(["connect", "AA:BB:CC:DD:EE:03"])
    check("connect-of-an-unpaired-device-is-refused", (1, "", "Phone is not paired yet. Pair it first.\n"), (code, out, err))
    code, out, err = run(["connect", "AA:BB:CC:DD:EE:0C"])
    check("connect-that-fails-says-why", (1, "Bluetooth could not do that (Input/output error).\n"), (code, err))
    code, out, err = run(["connect", "AA:BB:CC:DD:EE:99"])
    check("connect-of-an-unknown-device", (1, "That device is not in the list. Look for devices again.\n"), (code, err))
    problems = []
    for bad in (["nonsense"], ["AA:BB:CC:DD:EE"], ["AA:BB:CC:DD:EE:ZZ"], [], ["AA:BB:CC:DD:EE:01", "x"], ["AA:BB:CC:DD:EE:01;id"]):
        for command in ("connect", "disconnect", "remove", "pair"):
            code, out, err = run([command] + bad)
            if code != 2 or out:
                problems.append((command, bad, code, out))
    check("bad-addresses-are-not-understood", [], problems)
    code, out, err = run(["disconnect", "AA:BB:CC:DD:EE:01"])
    check("disconnect-works", (0, "Disconnected from Headset.\n"), (code, out))
    check("disconnect-is-seen", False, device(facts(), "AA:BB:CC:DD:EE:01")["connected"])
    code, out, err = run(["disconnect", "AA:BB:CC:DD:EE:01"])
    check("disconnect-of-a-device-that-is-not-connected", (1, "This device is not connected.\n"), (code, err))
    code, out, err = run(["remove", "AA:BB:CC:DD:EE:0D"])
    check("remove-works", (0, "Forgot Desktop.\n"), (code, out))
    check("remove-is-seen", (True, False), ("AA:BB:CC:DD:EE:0D" in state()["devices"], state()["devices"]["AA:BB:CC:DD:EE:0D"]["paired"]))
    check("a-forgotten-device-is-not-listed-as-known", None, device(facts(), "AA:BB:CC:DD:EE:0D"))

    # ---- pairing --------------------------------------------------------------------------------------------------------------------
    def pairing(address, answers=None, extra=None, close_after=None, signal_after=None, wait_for_pair=False):
        """Runs "pair", answers the questions it writes (answers: {event: line}), and returns (exit code, events)."""
        since = len(calls())
        proc = subprocess.Popen([PYTHON, PROGRAM, "pair", address], env=env(extra), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE)
        events = []
        answers = answers or {}
        try:
            if wait_for_pair:
                wait_for("Pair %s" % address, since)
                time.sleep(0.2)
                if close_after:
                    proc.stdin.close()
                elif signal_after:
                    proc.send_signal(signal_after)
                else:
                    proc.stdin.write(b"cancel\n")
                    proc.stdin.flush()
            end = time.time() + 40
            buffer = b""
            while time.time() < end:
                ready, _, _ = select.select([proc.stdout], [], [], 0.2)
                if ready:
                    chunk = os.read(proc.stdout.fileno(), 4096)
                    if not chunk:
                        break
                    buffer += chunk
                    while b"\n" in buffer:
                        line, buffer = buffer.split(b"\n", 1)
                        event = json.loads(line)
                        events.append(event)
                        reply = answers.get(event.get("event"))
                        if reply is not None and event.get("event") != "done":
                            for item in (reply if isinstance(reply, list) else [reply]):
                                proc.stdin.write(item.encode() + b"\n")
                                proc.stdin.flush()
                elif proc.poll() is not None:
                    break
            proc.wait(timeout=20)
        finally:
            if proc.poll() is None:
                proc.kill()
        return proc.returncode, events, proc.stderr.read().decode("utf-8", "replace")

    code, events, err = pairing("AA:BB:CC:DD:EE:03", {"confirm": "yes"})
    check("pair-confirm-yes-events", ["confirm", "done"], [e["event"] for e in events])
    check("pair-confirm-shows-the-number", "123456", events[0]["code"])
    check("pair-confirm-yes-works", (0, True, True, "Paired with Phone and connected."), (code, events[-1]["ok"], events[-1]["connected"], events[-1]["message"]))
    check("pair-confirm-yes-is-seen", (True, True, True), tuple(state()["devices"]["AA:BB:CC:DD:EE:03"][k] for k in ("paired", "trusted", "connected")))
    log = calls()
    check("pair-registers-an-agent-that-can-show-and-type", True, any(line.endswith("/org/personalos/bluetooth/agent KeyboardDisplay") for line in log))
    check("pair-asks-to-be-the-default-agent", True, "RequestDefaultAgent /org/personalos/bluetooth/agent" in log)
    check("pair-lets-go-of-the-agent", True, "UnregisterAgent /org/personalos/bluetooth/agent" in log)
    check("pair-said-yes-to-the-service", True, 'agent RequestConfirmation -> ok []' in log)
    code, events, err = pairing("AA:BB:CC:DD:EE:03")
    check("pair-of-a-paired-device-is-refused", (1, []), (code, events))
    contains("pair-of-a-paired-device-says-so", err, "Phone is already paired.")

    run(["remove", "AA:BB:CC:DD:EE:03"])
    run(["scan", "1"])
    code, events, err = pairing("AA:BB:CC:DD:EE:03", {"confirm": "no"})
    check("pair-confirm-no-fails", (1, ["confirm", "done"], False, "The numbers did not match, so nothing was paired."),
          (code, [e["event"] for e in events], events[-1]["ok"], events[-1]["message"]))
    check("pair-confirm-no-pairs-nothing", False, state()["devices"]["AA:BB:CC:DD:EE:03"]["paired"])
    check("pair-confirm-an-answer-that-is-neither-is-not-an-answer", (1, "Nobody answered in time."),
          (lambda r: (r[0], r[1][-1]["message"]))(pairing("AA:BB:CC:DD:EE:03", {"confirm": ["maybe", "perhaps"]}, {"PERSONAL_OS_BLUETOOTH_ANSWER_WAIT": "1"})))

    code, events, err = pairing("AA:BB:CC:DD:EE:05", {"pin": "0000"})
    check("pair-pin-works", (0, ["pin", "done"], True), (code, [e["event"] for e in events], events[-1]["ok"]))
    check("pair-pin-names-the-device-safely", True, "Evil name with tricks" in events[-1]["message"] and
          all(ord(c) >= 32 for c in events[-1]["message"]))
    run(["remove", "AA:BB:CC:DD:EE:05"])
    run(["scan", "1"])
    code, events, err = pairing("AA:BB:CC:DD:EE:05", {"pin": "1111"})
    check("pair-wrong-pin-is-not-accepted-by-the-device", (1, False, "The other device did not accept the pairing. Check the code and try again."),
          (code, events[-1]["ok"], events[-1]["message"]))
    run(["scan", "1"])
    code, events, err = pairing("AA:BB:CC:DD:EE:05", {"pin": ["", "x" * 17, "\x01\x02", "0000"]})
    check("pair-pin-that-is-empty-or-too-long-or-not-text-is-ignored-until-a-good-one", (0, True), (code, events[-1]["ok"]))

    code, events, err = pairing("AA:BB:CC:DD:EE:06", {"passkey": ["abc", "-1", "1234567", "4711"]})
    check("pair-passkey-works", (0, ["passkey", "done"], True), (code, [e["event"] for e in events], events[-1]["ok"]))
    check("pair-passkey-was-the-number-given", True, 'agent RequestPasskey -> ok [4711]' in calls())

    code, events, err = pairing("AA:BB:CC:DD:EE:07")
    check("pair-display-shows-the-code-to-type", (0, ["show", "done"], "654321"), (code, [e["event"] for e in events], events[0]["code"]))
    code, events, err = pairing("AA:BB:CC:DD:EE:08")
    check("pair-justworks-has-no-questions", (0, ["done"], "Paired with Earbuds and connected."), (code, [e["event"] for e in events], events[-1]["message"]))
    code, events, err = pairing("AA:BB:CC:DD:EE:09")
    check("pair-that-fails-says-why", (1, False, "The other device did not accept the pairing. Check the code and try again."),
          (code, events[-1]["ok"], events[-1]["message"]))
    check("pair-that-fails-lets-go-of-the-agent", True, calls().count("UnregisterAgent /org/personalos/bluetooth/agent") >= 3)

    code, events, err = pairing("AA:BB:CC:DD:EE:0B")
    check("pair-refuses-to-answer-for-another-device", True, 'agent RequestConfirmation -> error org.bluez.Error.Rejected' in calls())
    check("pair-with-a-stranger-asking-still-pairs-the-right-one", (0, ["done"]), (code, [e["event"] for e in events]))

    run(["scan", "1"])
    code, events, err = pairing("AA:BB:CC:DD:EE:0A", wait_for_pair=True)
    check("pair-cancel-says-cancelled", (1, False, "The pairing was cancelled."), (code, events[-1]["ok"], events[-1]["message"]))
    check("pair-cancel-tells-the-service", True, "CancelPairing AA:BB:CC:DD:EE:0A" in calls())
    run(["scan", "1"])
    code, events, err = pairing("AA:BB:CC:DD:EE:0A", wait_for_pair=True, close_after=True)
    check("pair-closing-the-input-cancels", (1, "The pairing was cancelled."), (code, events[-1]["message"]))
    run(["scan", "1"])
    code, events, err = pairing("AA:BB:CC:DD:EE:0A", wait_for_pair=True, signal_after=signal.SIGTERM)
    check("pair-a-stop-signal-cancels", (1, "The pairing was cancelled."), (code, events[-1]["message"]))

    # somebody that is not the Bluetooth service cannot answer for the agent
    import gi
    gi.require_version("Gio", "2.0")
    from gi.repository import Gio, GLib
    run(["scan", "1"])
    since = len(calls())
    proc = subprocess.Popen([PYTHON, PROGRAM, "pair", "AA:BB:CC:DD:EE:0A"], env=env(), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        wait_for("Pair AA:BB:CC:DD:EE:0A", since)
        owner = [line.split()[1] for line in calls() if line.startswith("RegisterAgent")][-1]
        flags = Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION
        stranger = Gio.DBusConnection.new_for_address_sync(bus_address, flags, None, None)
        errors = []
        for method, params in (("RequestConfirmation", GLib.Variant("(ou)", ("/org/bluez/hci0/dev_AA_BB_CC_DD_EE_0A", 1))),
                               ("RequestPinCode", GLib.Variant("(o)", ("/org/bluez/hci0/dev_AA_BB_CC_DD_EE_0A",))),
                               ("RequestAuthorization", GLib.Variant("(o)", ("/org/bluez/hci0/dev_AA_BB_CC_DD_EE_0A",)))):
            try:
                stranger.call_sync(owner, "/org/personalos/bluetooth/agent", "org.bluez.Agent1", method, params, None, Gio.DBusCallFlags.NONE, 5000, None)
                errors.append("answered")
            except GLib.Error as error:
                errors.append(Gio.DBusError.get_remote_error(error))
        check("the-agent-answers-only-the-service", ["org.bluez.Error.Rejected"] * 3, errors)
        proc.stdin.write(b"cancel\n")
        proc.stdin.flush()
        out, err = proc.communicate(timeout=20)
    finally:
        if proc.poll() is None:
            proc.kill()
    check("the-agent-did-not-ask-the-person-for-a-stranger", False, b'"confirm"' in out or b'"pin"' in out)

    # ---- off ------------------------------------------------------------------------------------------------------------------------------
    code, out, err = run(["power", "off"])
    settle()
    check("power-off-says-so", (0, "Bluetooth is off.\n", ""), (code, out, err))
    check("power-off-turns-the-radio-off", False, state()["adapters"]["/org/bluez/hci0"]["powered"])
    check("power-off-switches-the-radio-off-for-the-next-start", True, state()["blocked"] and "rfkill block" in calls())
    check("power-off-is-remembered", "power=off\n", open(CONF, encoding="utf-8").read())
    check("the-radio-switch-file-follows", "1", open(os.path.join(SYS_KILL, "rfkill0", "soft"), encoding="utf-8").read().strip())
    check("power-off-is-seen", (False, "soft"), (facts()["powered"], facts()["blocked"]))
    code, out, err = run(["scan", "1"])
    check("scan-while-off-is-refused", (1, "", "Bluetooth is off. Switch it on first.\n"), (code, out, err))
    code, out, err = run(["pair", "AA:BB:CC:DD:EE:03"])
    check("pair-while-off-is-refused", (1, "Bluetooth is off. Switch it on first.\n"), (code, err))
    check("power-on-again-after-off", (0, True), (run(["power", "on"])[0], facts()["powered"]))
    run(["power", "off"])
    settle()

    # a switch that is a key on the computer
    with open(os.path.join(SYS_KILL, "rfkill0", "hard"), "w", encoding="utf-8") as handle:
        handle.write("1\n")
    code, out, err = run(["power", "on"])
    check("hard-switch-is-said", (1, "Bluetooth is switched off by a switch or a key on the computer (often the aeroplane key). Switch it on there first.\n"), (code, err))
    listing = facts()
    check("hard-switch-is-in-the-facts", ("hard", "Bluetooth is switched off by a switch or a key on the computer."), (listing["blocked"], listing["summary"]))
    with open(os.path.join(SYS_KILL, "rfkill0", "hard"), "w", encoding="utf-8") as handle:
        handle.write("0\n")

    # a radio switch that cannot be reached: the service itself says no, and that is said
    code, out, err = run(["power", "on"], {"PERSONAL_OS_RFKILL_DEV": os.path.join(WORK, "no-such-pipe"), "PERSONAL_OS_BLUETOOTH_POWER_WAIT": "1"})
    check("switch-that-cannot-be-reached-and-a-service-that-refuses", (1, "Bluetooth is switched off by the system. Switch it on first.\n"), (code, err))
    check("switch-that-cannot-be-reached-remembers-nothing-new", "power=off\n", open(CONF, encoding="utf-8").read())

    # words of errors
    quark = Gio.io_error_quark()

    class Words(mod.Bus):
        def __init__(self):
            self.Gio, self.GLib = Gio, GLib

    words = Words()
    for remote, expected in (("org.bluez.Error.AuthenticationTimeout", "The other device did not answer in time. Put it in pairing mode and try again."),
                             ("org.bluez.Error.ConnectionAttemptFailed", "The device could not be reached. Is it switched on, and close by?"),
                             ("org.freedesktop.DBus.Error.AccessDenied", "You are not allowed to use Bluetooth on this computer."),
                             ("org.freedesktop.DBus.Error.NoReply", "Bluetooth did not answer in time."),
                             ("org.bluez.Error.Failed", "Bluetooth could not do that.")):
        error = GLib.Error.new_literal(quark, "GDBus.Error:%s: %s" % (remote, "" if remote.endswith("Failed") else "x"), Gio.IOErrorEnum.DBUS_ERROR)
        check("words-of-%s" % remote, expected, words.words_of(error))
    error = GLib.Error.new_literal(quark, "GDBus.Error:org.bluez.Error.Failed: Blocked through rfkill", Gio.IOErrorEnum.DBUS_ERROR)
    check("words-of-a-radio-that-is-switched-off", "Bluetooth is switched off by the system. Switch it on first.", words.words_of(error))
    error = GLib.Error.new_literal(quark, "GDBus.Error:org.bluez.Error.Failed: bad \x07 thing \u202e " + "y" * 200, Gio.IOErrorEnum.DBUS_ERROR)
    said = words.words_of(error)
    check("words-of-an-odd-failure-are-made-safe", True, said.startswith("Bluetooth could not do that (bad thing") and len(said) < 120 and
          all(ord(c) >= 32 and c != "\u202e" for c in said))
    check("words-of-a-timeout", "Bluetooth did not answer in time.", words.words_of(GLib.Error.new_literal(quark, "Timeout was reached", Gio.IOErrorEnum.TIMED_OUT)))
    check("words-of-a-service-that-is-gone", "Bluetooth is not answering.", words.words_of(GLib.Error.new_literal(quark, "gone", Gio.IOErrorEnum.FAILED)))

    # ---- what happens at the first login ---------------------------------------------------------------------------------------------------
    stop_fake()
    start_fake(dict(SCENARIO, adapters=[{"name": "hci0", "alias": "this-pc", "powered": True}]))
    os.remove(CONF)
    code = run(["restore"])[0]
    settle()
    check("restore-the-first-time-switches-off", (0, False, True), (code, state()["adapters"]["/org/bluez/hci0"]["powered"], state()["blocked"]))
    check("restore-the-first-time-remembers", "power=off\n", open(CONF, encoding="utf-8").read())
    with open(CONF, "w", encoding="utf-8") as handle:
        handle.write("power=on\n")
    run(["power", "on"])
    settle()
    seen = len(calls())
    check("restore-after-a-choice-does-nothing", (0, seen, "power=on\n"), (run(["restore"])[0], len(calls()), open(CONF, encoding="utf-8").read()))
    os.remove(CONF)
    empty = os.path.join(WORK, "no-radio-sys")
    os.makedirs(empty, exist_ok=True)
    quick = {"PERSONAL_OS_BLUETOOTH_RESTORE_WAIT": "1"}
    began = time.time()
    check("restore-without-a-radio-does-nothing", (0, False), (run(["restore"], dict(quick, PERSONAL_OS_BLUETOOTH_SYS=empty))[0], os.path.exists(CONF)))
    check("restore-without-a-radio-waits-a-little-for-one", True, time.time() - began >= 0.9)
    late = os.path.join(WORK, "late-radio-sys")
    os.makedirs(late, exist_ok=True)
    runner = subprocess.Popen([PYTHON, PROGRAM, "restore"], env=env(dict(PERSONAL_OS_BLUETOOTH_SYS=late, PERSONAL_OS_BLUETOOTH_RESTORE_WAIT="20")),
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    time.sleep(1.2)
    check("restore-keeps-waiting-while-there-is-no-radio", (None, False), (runner.poll(), os.path.exists(CONF)))
    os.makedirs(os.path.join(late, "hci0"), exist_ok=True)
    try:
        runner.wait(timeout=15)
    except subprocess.TimeoutExpired:
        runner.kill()
        runner.wait()
    settle()
    check("restore-does-its-work-when-the-radio-comes-late", (0, False, "power=off\n"),
          (runner.returncode, state()["adapters"]["/org/bluez/hci0"]["powered"], open(CONF, encoding="utf-8").read() if os.path.exists(CONF) else None))
    os.remove(CONF)
    began = time.time()
    check("restore-without-the-service-installed-does-nothing", (0, False),
          (run(["restore"], {"PERSONAL_OS_BLUEZ_FILES": os.path.join(WORK, "none")})[0], os.path.exists(CONF)))
    check("restore-without-the-service-installed-does-not-wait", True, time.time() - began < 5)
    stop_fake()
    check("restore-while-the-service-does-not-answer-does-nothing", (0, False), (run(["restore"], quick)[0], os.path.exists(CONF)))
    code, out, err = run(["restore", "extra"])
    check("restore-with-words-is-not-understood", 2, code)

    # ---- help and wrong use ----------------------------------------------------------------------------------------------------------
    code, out, err = run(["--help"])
    check("help-works", (0, True, True), (code, "Usage: personal-os-bluetooth status" in out, "pair" in out))
    check("no-words-is-wrong-use", (2, True), (lambda r: (r[0], "Usage:" in r[1]))(run([])))
    check("unknown-command-is-wrong-use", (2, ""), run(["frobnicate"])[:2])
    check("power-needs-on-or-off", (2, 2, 2), (run(["power"])[0], run(["power", "maybe"])[0], run(["power", "on", "off"])[0]))
    check("status-with-odd-words-is-wrong-use", 2, run(["status", "--xml"])[0])
finally:
    stop_fake()
    if daemon is not None:
        daemon.terminate()
        try:
            daemon.wait(5)
        except subprocess.TimeoutExpired:
            daemon.kill()
    shutil.rmtree(WORK, ignore_errors=True)

if FAILED:
    print("FAILED: %s" % ", ".join(FAILED))
    sys.exit(1)
