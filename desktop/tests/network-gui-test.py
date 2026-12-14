#!/usr/bin/python3
"""Opens the Network page of the Settings window on a virtual screen, with the real personal-os-network and a made-up nmcli
(fake-nmcli.py: a state in a file), and checks what the page shows (the cable, the saved cable and Wi-Fi connections, their
addresses), what the window of the address settings holds and refuses, what each button asks for, and what the made-up network
holds afterwards. Run by run-tests.sh when GTK and Xvfb are there:
    xvfb-run -a python3 network-gui-test.py SETTINGS-PROGRAM NETWORK-PROGRAM WORK-FOLDER

Every line it prints is "ok NAME" or a line that says what was wrong ("FAIL NAME: ...")."""
import importlib.machinery
import importlib.util
import json
import os
import sys
import time

sys.dont_write_bytecode = True
settings_path, network_path, work = sys.argv[1:4]
os.makedirs(os.path.join(work, "bin"), exist_ok=True)
STATE = os.path.join(work, "state.json")
LOG = os.path.join(work, "calls.log")
HERE = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(work, "bin", "nmcli"), "w") as handle:
    handle.write('#!/bin/sh\nexec "%s" -B "%s" "$@"\n' % (sys.executable, os.path.join(HERE, "fake-nmcli.py")))
os.chmod(os.path.join(work, "bin", "nmcli"), 0o755)
os.environ["PATH"] = os.path.join(work, "bin") + ":" + os.environ["PATH"]
os.environ["FAKE_NM_STATE"] = STATE
os.environ["FAKE_NM_LOG"] = LOG
os.environ["PERSONAL_OS_NETWORK"] = "%s -B %s" % (sys.executable, network_path)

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

U_WIRED = "11111111-1111-4111-8111-111111111111"
U_OFFICE = "22222222-2222-4222-8222-222222222222"
U_WIFI = "33333333-3333-4333-8333-333333333333"
U_TWO = "66666666-6666-4666-8666-666666666666"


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


def wait_until(test, seconds=12):
    end = time.time() + seconds
    while time.time() < end:
        pump(0.1)
        if test():
            return True
    return False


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


def button(box, label):
    for part in walk(box):
        if isinstance(part, Gtk.Button) and part.get_label() == label:
            return part
    return None


def family(method="auto", addresses=(), gateway="", dns=(), ignore="no"):
    return {"method": method, "addresses": list(addresses), "gateway": gateway, "dns": list(dns), "ignore-auto-dns": ignore}


def start(**changes):
    """a computer with a cable (plugged in and in use), Wi-Fi (in use) with three networks in reach, a saved office connection"""
    state = {
        "radio": "enabled",
        "wifi_list": [{"in_use": True, "ssid": "HomeWiFi", "signal": 80, "security": "WPA2"},
                      {"in_use": False, "ssid": "Neighbour", "signal": 40, "security": "WPA2"},
                      {"in_use": False, "ssid": "CafeFree", "signal": 60, "security": ""}],
        "devices": [
            {"name": "enp3s0", "type": "ethernet", "state": "connected", "connection": "Wired connection 1", "carrier": "on",
             "ip4": ["192.168.1.20/24"], "gw4": "192.168.1.1", "dns4": ["192.168.1.1"], "ip6": [], "gw6": "", "dns6": []},
            {"name": "wlp2s0", "type": "wifi", "state": "connected", "connection": "HomeWiFi", "ip4": ["192.168.1.30/24"],
             "gw4": "192.168.1.1", "dns4": ["192.168.1.1"], "ip6": [], "gw6": "", "dns6": []},
            {"name": "lo", "type": "loopback", "state": "connected (externally)", "connection": "lo", "ip4": ["127.0.0.1/8"]}],
        "connections": [
            {"name": "Wired connection 1", "uuid": U_WIRED, "type": "802-3-ethernet", "device": "enp3s0", "active": True, "autoconnect": "yes",
             "interface-name": "", "ipv4": family(), "ipv6": family()},
            {"name": "Office", "uuid": U_OFFICE, "type": "802-3-ethernet", "device": "", "active": False, "autoconnect": "yes",
             "interface-name": "enp3s0", "ipv4": family("manual", ["10.0.0.5/24"], "10.0.0.1", ["10.0.0.2", "10.0.0.3"], "yes"),
             "ipv6": family("disabled")},
            {"name": "HomeWiFi", "uuid": U_WIFI, "type": "802-11-wireless", "device": "wlp2s0", "active": True, "autoconnect": "yes",
             "interface-name": "", "ipv4": family(), "ipv6": family()},
            {"name": "Work VPN", "uuid": "44444444-4444-4444-8444-444444444444", "type": "vpn", "device": "", "active": False,
             "autoconnect": "no", "interface-name": "", "ipv4": family(), "ipv6": family()}]}
    state.update(changes)
    save(state)
    open(LOG, "w").close()
    return state


def save(state):
    with open(STATE, "w") as handle:
        json.dump(state, handle)


def state():
    with open(STATE) as handle:
        return json.load(handle)


def connection(name):
    found = [c for c in state()["connections"] if c["name"] == name]
    return found[0] if found else None


def changes():
    """-> the calls to nmcli that changed something"""
    with open(LOG) as handle:
        return [line for line in handle.read().splitlines() if any("|%s|" % w in line for w in (
            "connection|modify", "connection|add", "connection|up", "connection|down", "connection|delete"))]


def reload(rescan=False):
    """looks at the network again and waits until the page was drawn from the new answer"""
    before = app.net_result
    app.load_network(rescan)
    wait_until(lambda: app.net_result is not before)
    pump(0.3)


def drive(*actions):
    """Runs ACTIONS one after another inside the window of the address settings once it is open: each is called with the window."""
    pending = list(actions)

    def tick():
        dialog = app.ip_open
        if dialog is None:
            return True
        if not pending:
            return False
        pending.pop(0)(dialog)
        return bool(pending)
    GLib.timeout_add(150, tick)


def fill(entry, text):
    entry.set_text(text)


def go(dialog):
    dialog.ip["go"].clicked()


def cancel(dialog):
    dialog.response(Gtk.ResponseType.CANCEL)


# ---- the functions that need no window -------------------------------------------------------------------------------------------
sample = {"ok": True, "devices": [
    {"device": "enp3s0", "kind": "wired", "state": "connected", "connected": True, "connection": "Wired connection 1", "cable": True,
     "address": "192.168.1.20/24", "gateway": "192.168.1.1", "dns": ["192.168.1.1"]},
    {"device": "wlp2s0", "kind": "wifi", "state": "disconnected", "connected": False, "connection": "", "cable": None, "address": "",
     "gateway": "", "dns": []}],
    "connections": [
    {"id": U_WIRED, "name": "Wired connection 1", "kind": "wired", "active": True, "device": "enp3s0",
     "ipv4": {"mode": "auto", "address": "", "more": 0, "gateway": "", "dns": []},
     "ipv6": {"mode": "auto", "address": "", "more": 0, "gateway": "", "dns": []}},
    {"id": U_OFFICE, "name": "Office", "kind": "wired", "active": False, "device": "",
     "ipv4": {"mode": "manual", "address": "10.0.0.5/24", "more": 1, "gateway": "10.0.0.1", "dns": ["10.0.0.2", "10.0.0.3"]},
     "ipv6": {"mode": "off", "address": "", "more": 0, "gateway": "", "dns": []}}]}
facts = s.network_facts(json.dumps(sample))
check("facts-devices", ["enp3s0", "wlp2s0"], [d["device"] for d in facts["devices"]])
check("facts-connections", ["Wired connection 1", "Office"], [c["name"] for c in facts["connections"]])
check("facts-a-cable-that-is-plugged-in", (True, True, "192.168.1.20/24"), (facts["devices"][0]["cable"], facts["devices"][0]["connected"], facts["devices"][0]["address"]))
check("facts-wifi-has-no-cable-fact", None, facts["devices"][1]["cable"])
check("facts-the-device-of-a-connection", ("enp3s0", ""), (facts["connections"][0]["device"], facts["connections"][1]["device"]))
check("facts-an-address-and-more", (("manual", "10.0.0.5/24", 1), ["10.0.0.2", "10.0.0.3"]),
      ((facts["connections"][1]["ipv4"]["mode"], facts["connections"][1]["ipv4"]["address"], facts["connections"][1]["ipv4"]["more"]), facts["connections"][1]["ipv4"]["dns"]))
check("facts-not-json", None, s.network_facts("not json"))
check("facts-a-list-is-no-answer", None, s.network_facts("[]"))
check("facts-not-ok", None, s.network_facts(json.dumps(dict(sample, ok=False))))
check("facts-no-devices-key", None, s.network_facts(json.dumps({"ok": True, "connections": []})))
check("facts-too-many-connections", None, s.network_facts(json.dumps(dict(sample, connections=[sample["connections"][0]] * 401))))
check("facts-too-many-devices", None, s.network_facts(json.dumps(dict(sample, devices=[sample["devices"][0]] * 65))))
bad = json.loads(json.dumps(sample))
bad["connections"] += [
    dict(sample["connections"][0], id="not-an-id", name="Bad id"),
    dict(sample["connections"][0], id=U_TWO, name="A vpn", kind="vpn"),
    dict(sample["connections"][0], id=U_TWO, name="", kind="wired"),
    dict(sample["connections"][0], id=U_TWO, name="Bad mode", ipv4={"mode": "shared", "address": "", "more": 0, "gateway": "", "dns": []}),
    dict(sample["connections"][0], id=U_TWO, name="No family", ipv6=None),
    dict(sample["connections"][0], id=U_TWO, name="Odd\x1b[31m\x07 name", device="bad device", ipv4={"mode": "manual", "address": "1.2.3.4/24\x1b", "more": True, "gateway": 5, "dns": "x"}),
    "rubbish", None, 5]
bad["devices"] += [dict(sample["devices"][0], device="a;b"), dict(sample["devices"][0], kind="bluetooth"), "rubbish", None]
odd = s.network_facts(json.dumps(bad))
check("facts-rubbish-is-left-out", ["Wired connection 1", "Office", "Odd[31m name"], [c["name"] for c in odd["connections"]])
check("facts-rubbish-devices-are-left-out", ["enp3s0", "wlp2s0"], [d["device"] for d in odd["devices"]])
oddest = odd["connections"][2]
check("facts-an-odd-connection-is-made-safe", ("", "1.2.3.4/24", 0, "", []),
      (oddest["device"], oddest["ipv4"]["address"], oddest["ipv4"]["more"], oddest["ipv4"]["gateway"], oddest["ipv4"]["dns"]))
check("facts-dns-is-cut-to-three", ["1", "2", "3"], s.net_family({"mode": "manual", "dns": ["1", "2", "3", "4"]})["dns"])
check("facts-a-family-without-a-way-is-no-family", None, s.net_family({"address": "x"}))

auto4 = {"mode": "auto", "address": "", "gateway": "", "dns": [], "more": 0}
check("words-automatic", "IPv4 automatic (DHCP)", s.net_family_words(auto4, "IPv4"))
check("words-automatic-ipv6", "IPv6 automatic", s.net_family_words(auto4, "IPv6"))
check("words-automatic-with-dns", "IPv4 automatic, DNS 9.9.9.9", s.net_family_words(dict(auto4, mode="auto-dns", dns=["9.9.9.9"]), "IPv4"))
check("words-by-hand", "IPv4 10.0.0.5/24, gateway 10.0.0.1, DNS 10.0.0.2, 10.0.0.3", s.net_family_words(facts["connections"][1]["ipv4"], "IPv4").replace(" and 1 more address", ""))
check("words-by-hand-with-more", True, s.net_family_words(facts["connections"][1]["ipv4"], "IPv4").endswith(" and 1 more address"))
check("words-by-hand-with-more-than-one-more", True, s.net_family_words(dict(auto4, mode="manual", address="1.2.3.4/24", more=3), "IPv4").endswith(" and 3 more addresses"))
check("words-by-hand-with-nothing", "IPv4 no address", s.net_family_words(dict(auto4, mode="manual"), "IPv4"))
check("words-off", "IPv6 off", s.net_family_words(dict(auto4, mode="off"), "IPv6"))
check("words-another-way", "IPv4 another way", s.net_family_words(dict(auto4, mode="other"), "IPv4"))
check("words-connection-in-use", "In use \u00b7 IPv4 automatic (DHCP)", s.net_connection_words(facts["connections"][0]))
check("words-connection-with-ipv6-off", "IPv4 10.0.0.5/24, gateway 10.0.0.1, DNS 10.0.0.2, 10.0.0.3 and 1 more address \u00b7 IPv6 off", s.net_connection_words(facts["connections"][1]))
check("words-cable-in-use", "Connected \u00b7 192.168.1.20/24 \u00b7 gateway 192.168.1.1 \u00b7 DNS 192.168.1.1", s.net_device_words(facts["devices"][0]))
check("words-cable-unplugged", "No cable plugged in", s.net_device_words(dict(facts["devices"][0], cable=False, connected=False)))
check("words-cable-plugged-in-not-connected", "Cable plugged in, not connected", s.net_device_words(dict(facts["devices"][0], connected=False, state="disconnected")))
check("words-cable-connecting", "Connecting...", s.net_device_words(dict(facts["devices"][0], connected=False, state="connecting (getting IP configuration)")))
check("words-cable-unknown", "Not connected", s.net_device_words(dict(facts["devices"][1])))
check("name-new", "Cable connection", s.net_new_name(set()))
check("name-new-when-taken", "Cable connection 2", s.net_new_name({"Cable connection"}))
check("name-new-when-two-taken", "Cable connection 3", s.net_new_name({"Cable connection", "Cable connection 2"}))
check("mask-of-an-address", ("10.0.0.5", "255.255.255.0"), s.net_mask_words("10.0.0.5/24"))
check("mask-of-a-small-network", ("10.0.0.5", "255.255.255.252"), s.net_mask_words("10.0.0.5/30"))
check("mask-of-nothing", ("", ""), s.net_mask_words(""))
check("mask-of-rubbish", ("rubbish", ""), s.net_mask_words("rubbish"))
check("problem-words-lose-the-programs-name", "the gateway is wrong", s.net_problem_words("personal-os-network: the gateway is wrong"))
check("problem-words-are-one-line", "a b", s.net_problem_words("a\n\nb"))
check("problem-words-of-nothing", "", s.net_problem_words(""))

# ---- the page ------------------------------------------------------------------------------------------------------------------------
start()
check("the-page-is-listed", ("network", "Network"), [(p[0], p[1]) for p in s.PAGES if p[0] == "network"][0])
app = s.Settings((Gtk, GLib, Gdk, GdkPixbuf, Pango), s.parse_arguments(["network"]))
check("the-page-is-the-one-asked-for", True, wait_until(lambda: app.net_result is not None))
pump(0.5)
box = app.net_box
check("page-shows-the-cable-and-the-wifi-headings", True, all(h in words(box) for h in ("Cable (Ethernet)", "Wi-Fi")))
check("page-the-cable", "Connected \u00b7 192.168.1.20/24 \u00b7 gateway 192.168.1.1 \u00b7 DNS 192.168.1.1", words(row_of(box, "Cable"))[1])
check("page-the-cable-is-on", True, "On" in words(row_of(box, "Cable")))
check("page-the-connection-in-use", ["Wired connection 1", "In use \u00b7 IPv4 automatic (DHCP)", "[IP settings...]", "[Disconnect]", "[Forget]"], words(row_of(box, "Wired connection 1")))
check("page-the-other-connection", ["Office", "IPv4 10.0.0.5/24, gateway 10.0.0.1, DNS 10.0.0.2, 10.0.0.3 \u00b7 IPv6 off", "[IP settings...]", "[Connect]", "[Forget]"], words(row_of(box, "Office")))
check("page-has-no-vpn", None, row_of(box, "Work VPN"))
check("page-has-a-button-to-add-a-connection", True, button(box, "Add wired connection...") is not None)
check("page-the-wifi-line", "Connected to HomeWiFi \u00b7 192.168.1.30/24 \u00b7 gateway 192.168.1.1 \u00b7 DNS 192.168.1.1", words(row_of(box, "Wi-Fi"))[1])
check("page-the-networks-in-reach", ["HomeWiFi", "CafeFree", "Neighbour"], [words(r)[0] for r in rows(box) if words(r)[0] in ("HomeWiFi", "CafeFree", "Neighbour")])
check("page-a-saved-wifi-has-ip-settings", ["HomeWiFi", "Connected", "[IP settings...]", "[Forget]"], words(row_of(box, "HomeWiFi")))
check("page-a-wifi-that-is-not-saved-has-none", ["Neighbour", "[Connect]"], words(row_of(box, "Neighbour")))
check("page-says-where-the-terminal-way-is", True, any("personal-os-network list, show, set and add-wired" in w for w in words(app.page_boxes["network"])))
check("page-nothing-was-changed-by-looking", [], changes())

# ---- the window of the address settings: what it holds ---------------------------------------------------------------------------------
entry_of = {c["name"]: c for c in app.net_facts["connections"]}
dialog = app.build_ip_dialog("IP settings: Office", entry_of["Office"])
dialog.show_all()
dialog.ip["sync"]()
parts = dialog.ip
check("window-office-way", "manual", parts["mode4"].get_active_id())
check("window-office-address-and-mask", ("10.0.0.5", "255.255.255.0"), (parts["address4"].get_text(), parts["mask4"].get_text()))
check("window-office-gateway-and-dns", ("10.0.0.1", ["10.0.0.2", "10.0.0.3"]), (parts["gateway4"].get_text(), [e.get_text() for e in parts["dns4"]]))
check("window-office-fields-are-shown", True, all(w.get_visible() for key in ("address", "mask", "gateway") for w in parts["rows4"][key]) and all(w.get_visible() for w in parts["dns4_rows"]))
check("window-office-ipv6-is-off-and-open", ("off", True), (parts["mode6"].get_active_id(), parts["expander6"].get_expanded()))
check("window-office-ipv6-fields-are-hidden", False, any(w.get_visible() for key in ("address", "gateway") for w in parts["rows6"][key]))
check("window-office-nothing-is-locked", (False, False, False, False), (parts["locked4"], parts["locked6"], parts["note4"].get_visible(), parts["note6"].get_visible()))
check("window-office-save-button", ("Save", True), (parts["go"].get_label(), parts["go"].get_sensitive()))
check("window-office-nothing-changed-no-options", [], app.ip_options(dialog))
parts["mode4"].set_active_id("auto")
check("window-automatic-hides-the-fields", False, any(w.get_visible() for key in ("address", "mask", "gateway") for w in parts["rows4"][key]) or any(w.get_visible() for w in parts["dns4_rows"]))
check("window-automatic-options", ["--ipv4", "auto"], app.ip_options(dialog))
parts["mode4"].set_active_id("auto-dns")
check("window-own-dns-shows-only-dns", (False, True), (any(w.get_visible() for key in ("address", "mask", "gateway") for w in parts["rows4"][key]), all(w.get_visible() for w in parts["dns4_rows"])))
check("window-own-dns-options", ["--ipv4", "auto-dns", "--dns", "10.0.0.2,10.0.0.3"], app.ip_options(dialog))
parts["mode4"].set_active_id("manual")
fill(parts["address4"], " 10.0.0.9 ")
fill(parts["gateway4"], "")
fill(parts["dns4"][1], "")
check("window-manual-options-are-trimmed", ["--ipv4", "manual", "--address", "10.0.0.9", "--mask", "255.255.255.0", "--dns", "10.0.0.2"], app.ip_options(dialog))
parts["mode6"].set_active_id("manual")
check("window-ipv6-manual-shows-its-fields", True, all(w.get_visible() for key in ("address", "gateway") for w in parts["rows6"][key]))
fill(parts["address6"], "2001:db8::10/64")
fill(parts["gateway6"], "fe80::1")
fill(parts["dns6"][0], "2606:4700:4700::1111")
check("window-ipv6-options", ["--ipv6", "manual", "--address6", "2001:db8::10/64", "--gateway6", "fe80::1", "--dns6", "2606:4700:4700::1111"],
      app.ip_options(dialog)[app.ip_options(dialog).index("--ipv6"):])
parts["mode6"].set_active_id("auto")
check("window-ipv6-automatic-options", ["--ipv6", "auto"], app.ip_options(dialog)[-2:])
dialog.destroy()

dialog = app.build_ip_dialog("IP settings: Wired connection 1", entry_of["Wired connection 1"], current=app.net_facts["devices"][0])
dialog.show_all()
dialog.ip["sync"]()
parts = dialog.ip
check("window-automatic-connection", ("auto", "auto", False), (parts["mode4"].get_active_id(), parts["mode6"].get_active_id(), parts["expander6"].get_expanded()))
check("window-automatic-connection-hides-the-fields", False, any(w.get_visible() for key in ("address", "mask", "gateway") for w in parts["rows4"][key]))
parts["mode4"].set_active_id("manual")
check("window-by-hand-starts-from-what-the-connection-has-now", ("192.168.1.20", "255.255.255.0", "192.168.1.1", "192.168.1.1"),
      (parts["address4"].get_text(), parts["mask4"].get_text(), parts["gateway4"].get_text(), parts["dns4"][0].get_text()))
check("window-by-hand-options-from-what-it-has-now", ["--ipv4", "manual", "--address", "192.168.1.20", "--mask", "255.255.255.0", "--gateway", "192.168.1.1", "--dns", "192.168.1.1"], app.ip_options(dialog))
fill(parts["address4"], "")
parts["mode4"].set_active_id("auto")
parts["mode4"].set_active_id("manual")
check("window-by-hand-does-not-overwrite-what-was-typed", ("", "255.255.255.0"), (parts["address4"].get_text(), parts["mask4"].get_text()))
dialog.destroy()

# a connection that is not in use has nothing to start from
dialog = app.build_ip_dialog("IP settings: x", dict(entry_of["Office"], ipv4=dict(entry_of["Office"]["ipv4"], mode="auto", address="", gateway="", dns=[], more=0)))
dialog.show_all()
dialog.ip["mode4"].set_active_id("manual")
check("window-by-hand-with-nothing-to-start-from-is-empty", ("", "", ""), (dialog.ip["address4"].get_text(), dialog.ip["mask4"].get_text(), dialog.ip["gateway4"].get_text()))
dialog.destroy()

# two addresses, or another way of getting one: this window does not touch them
two = dict(entry_of["Office"], ipv4=dict(entry_of["Office"]["ipv4"], more=1), ipv6=dict(entry_of["Office"]["ipv6"], mode="other"))
dialog = app.build_ip_dialog("IP settings: two", two)
dialog.show_all()
dialog.ip["sync"]()
parts = dialog.ip
check("window-locked-both", (True, True), (parts["locked4"], parts["locked6"]))
check("window-locked-notes-are-shown", (True, True), (parts["note4"].get_visible(), parts["note6"].get_visible()))
check("window-locked-fields-cannot-be-used", [False, False], [parts["address4"].get_sensitive(), parts["mode6"].get_sensitive()])
check("window-locked-ipv6-says-another-way", "other", parts["mode6"].get_active_id())
check("window-locked-save-cannot-be-pressed", False, parts["go"].get_sensitive())
fill(parts["address4"], "10.9.9.9")
check("window-locked-nothing-is-asked-for", [], app.ip_options(dialog))
dialog.destroy()
one = dict(entry_of["Office"], ipv4=dict(entry_of["Office"]["ipv4"], more=1))
dialog = app.build_ip_dialog("IP settings: one", one)
dialog.show_all()
dialog.ip["sync"]()
check("window-locked-one-family-leaves-save-usable", (True, True, False), (dialog.ip["locked4"], dialog.ip["go"].get_sensitive(), dialog.ip["locked6"]))
dialog.ip["mode6"].set_active_id("auto")
check("window-locked-one-family-the-other-can-change", ["--ipv6", "auto"], app.ip_options(dialog))
dialog.destroy()

# the window that adds a cable connection
devices = [d for d in app.net_facts["devices"] if d["kind"] == "wired"]
dialog = app.build_ip_dialog("Add a wired connection", None, devices, "Cable connection")
dialog.show_all()
dialog.ip["sync"]()
parts = dialog.ip
check("add-window-has-a-name", ("Cable connection", True), (parts["name"].get_text(), parts["name"].get_visible()))
check("add-window-has-the-devices", (["", "enp3s0"], ["Any cable device", "enp3s0"]),
      ([row[1] for row in parts["device"].get_model()], [row[0] for row in parts["device"].get_model()]))
check("add-window-starts-with-any-device", "", parts["device"].get_active_id())
check("add-window-starts-automatic", ("auto", "auto"), (parts["mode4"].get_active_id(), parts["mode6"].get_active_id()))
check("add-window-button", ("Add", True), (parts["go"].get_label(), parts["go"].get_sensitive()))
check("add-window-ipv6-is-folded", False, parts["expander6"].get_expanded())
check("add-window-nothing-changed-no-options", [], app.ip_options(dialog))
dialog.destroy()
state_nocable = start()
state_nocable["devices"][0].update(carrier="off", state="unavailable", connection="")
save(state_nocable)
dialog = app.build_ip_dialog("Add a wired connection", None, [dict(devices[0], cable=False)], "x")
check("add-window-says-when-a-device-has-no-cable", (["", "enp3s0"], "enp3s0 (no cable plugged in)"),
      ([row[1] for row in dialog.ip["device"].get_model()], [row[0] for row in dialog.ip["device"].get_model()][1]))
dialog.destroy()

# ---- using the window ----------------------------------------------------------------------------------------------------------------
start()
reload()
wait_until(lambda: row_of(app.net_box, "Office") is not None)
pump(0.5)
entry_of = {c["name"]: c for c in app.net_facts["connections"]}
seen = {}

# cancelled
drive(cancel)
check("cancelled-returns-nothing", None, app.ip_window("IP settings: Office", entry_of["Office"]))
check("cancelled-changes-nothing", [], changes())
# nothing changed: the window closes and nothing is asked
drive(go)
check("nothing-changed-returns-nothing", None, app.ip_window("IP settings: Office", entry_of["Office"]))
check("nothing-changed-asks-nothing", [], changes())
# a right answer
drive(lambda d: fill(d.ip["address4"], "10.0.0.7"), go)
answer = app.ip_window("IP settings: Office", entry_of["Office"])
check("right-answer-is-given", {"options": ["--ipv4", "manual", "--address", "10.0.0.7", "--mask", "255.255.255.0", "--gateway", "10.0.0.1", "--dns", "10.0.0.2,10.0.0.3"], "name": None, "device": ""}, answer)
check("right-answer-changes-nothing-itself", [], changes())
# the program finds it wrong: the window stays open and says why, and the person puts it right
drive(lambda d: fill(d.ip["address4"], "999.1.1.1"), go,
      lambda d: (seen.update(first=d.ip["problem"].get_text(), shown=d.ip["problem"].get_visible()), fill(d.ip["address4"], "10.0.0.7"),
                 fill(d.ip["gateway4"], "192.168.7.1"), go(d)),
      lambda d: (seen.update(second=d.ip["problem"].get_text()), fill(d.ip["gateway4"], "10.0.0.1"), go(d)))
answer = app.ip_window("IP settings: Office", entry_of["Office"])
check("wrong-address-is-said", True, "is not an IPv4 address" in seen.get("first", ""))
check("wrong-address-is-said-in-the-window", True, seen.get("shown"))
check("wrong-address-does-not-name-the-program", False, "personal-os-network" in seen.get("first", ""))
check("gateway-in-another-network-is-said", True, "is not in the same network" in seen.get("second", ""))
check("the-window-gave-the-answer-when-it-was-right", ["--ipv4", "manual", "--address", "10.0.0.7", "--mask", "255.255.255.0", "--gateway", "10.0.0.1", "--dns", "10.0.0.2,10.0.0.3"], answer["options"])
check("refusals-changed-nothing", [], changes())
check("the-window-is-gone-afterwards", None, app.ip_open)
# a few more things that the program refuses
for label, actions, words_ in (
        ("a-mask-that-is-no-mask", [lambda d: fill(d.ip["mask4"], "255.0.255.0")], "is not a subnet mask"),
        ("no-address", [lambda d: fill(d.ip["address4"], "")], "the IP address is empty"),
        ("four-dns-servers", [lambda d: fill(d.ip["dns4"][0], "1.1.1.1, 8.8.8.8, 9.9.9.9, 8.8.4.4")], "at most 3 DNS servers"),
        ("a-dns-name", [lambda d: fill(d.ip["dns4"][0], "dns.example.com")], "is not the address of a DNS server"),
        ("the-network-itself", [lambda d: fill(d.ip["address4"], "10.0.0.0")], "name of the whole network"),
        ("the-gateway-is-the-computer", [lambda d: fill(d.ip["gateway4"], "10.0.0.5"), lambda d: fill(d.ip["address4"], "10.0.0.5")], "the computer's own address"),
        ("an-ipv6-address-without-a-prefix", [lambda d: d.ip["mode6"].set_active_id("manual"), lambda d: fill(d.ip["address6"], "2001:db8::10")], "needs its prefix length"),
        ("own-dns-without-dns", [lambda d: d.ip["mode4"].set_active_id("auto-dns"), lambda d: (fill(d.ip["dns4"][0], ""), fill(d.ip["dns4"][1], ""))], "needs the DNS servers")):
    seen.clear()
    drive(lambda d, a=actions: [x(d) for x in a], go, lambda d: (seen.update(text=d.ip["problem"].get_text()), cancel(d)))
    check("refused-%s-returns-nothing" % label, None, app.ip_window("IP settings: Office", entry_of["Office"]))
    check("refused-%s-says-why" % label, True, words_ in seen.get("text", ""))
check("every-refusal-changed-nothing", [], changes())

# the add window: a name that is taken, a name that is no name, a device that is not there is not even offered
seen.clear()
drive(lambda d: fill(d.ip["name"], "Office"), go,
      lambda d: (seen.update(taken=d.ip["problem"].get_text()), fill(d.ip["name"], "a;b"), go(d)),
      lambda d: (seen.update(odd=d.ip["problem"].get_text()), fill(d.ip["name"], "Lab"), d.ip["device"].set_active_id("enp3s0"),
                 d.ip["mode4"].set_active_id("manual"), fill(d.ip["address4"], "172.16.0.9"), fill(d.ip["mask4"], "16"), go(d)))
answer = app.ip_window("Add a wired connection", None, devices, "Cable connection")
check("add-a-name-that-is-taken-is-said", True, "saved already" in seen.get("taken", ""))
check("add-a-name-that-is-no-name-is-said", True, "has to start with a letter" in seen.get("odd", ""))
check("add-answer", {"options": ["--ipv4", "manual", "--address", "172.16.0.9", "--mask", "16"], "name": "Lab", "device": "enp3s0"}, answer)
check("add-changed-nothing-itself", [], changes())
drive(go)
answer = app.ip_window("Add a wired connection", None, devices, "Cable connection")
check("add-answer-with-the-defaults", {"options": [], "name": "Cable connection", "device": ""}, answer)

# ---- the buttons ----------------------------------------------------------------------------------------------------------------------
# "IP settings..." of a connection that is not in use: saved, not started
start()
reload()
wait_until(lambda: row_of(app.net_box, "Office") is not None)
told = []
app.tell = lambda title, text, warning=False: told.append((title, text, warning))
questions = []
yes = [True]
app.ask = lambda title, text, **more: (questions.append((title, text, more.get("ok"), more.get("warning"))), yes[0])[1]
drive(lambda d: fill(d.ip["address4"], "10.0.0.7"), go)
check("settings-button-of-office", True, press(app.net_box, "Office", "IP settings..."))
check("settings-saved", True, wait_until(lambda: (connection("Office") or {}).get("ipv4", {}).get("addresses") == ["10.0.0.7/24"]))
check("settings-saved-the-rest-stays", ("manual", "10.0.0.1", ["10.0.0.2", "10.0.0.3"], "no"),
      (connection("Office")["ipv4"]["method"], connection("Office")["ipv4"]["gateway"], connection("Office")["ipv4"]["dns"], connection("Office")["ipv4"]["ignore-auto-dns"]))
check("settings-saved-ipv6-was-not-touched", "disabled", connection("Office")["ipv6"]["method"])
check("settings-saved-and-not-started", ["nmcli|connection|modify|%s|ipv4.method|manual|ipv4.addresses|10.0.0.7/24|ipv4.gateway|10.0.0.1|ipv4.dns|10.0.0.2,10.0.0.3|ipv4.ignore-auto-dns|no" % U_OFFICE], changes())
check("settings-the-page-says-so", True, wait_until(lambda: any("Office: Saved. It is used the next time this connection is used." in w for w in words(app.net_box))))
check("settings-the-page-shows-the-new-address", True, wait_until(lambda: any("IPv4 10.0.0.7/24" in w for w in words(row_of(app.net_box, "Office")) )))
check("settings-nothing-was-said-in-a-window", [], told)

# a connection that is in use: saved and started again; "Set by hand" starts from what it has now
start()
reload()
wait_until(lambda: row_of(app.net_box, "Wired connection 1") is not None)
drive(lambda d: d.ip["mode4"].set_active_id("manual"), lambda d: fill(d.ip["address4"], "192.168.1.50"), lambda d: fill(d.ip["dns4"][1], "8.8.8.8"), go)
press(app.net_box, "Wired connection 1", "IP settings...")
check("in-use-saved-and-started", True, wait_until(lambda: any("|up|" in line for line in changes())))
check("in-use-asked-in-this-order", ["modify", "up"], [("modify" if "|modify|" in c else "up") for c in changes()])
check("in-use-modify-asks-exactly-this", "nmcli|connection|modify|%s|ipv4.method|manual|ipv4.addresses|192.168.1.50/24|ipv4.gateway|192.168.1.1|ipv4.dns|192.168.1.1,8.8.8.8|ipv4.ignore-auto-dns|no" % U_WIRED, changes()[0])
check("in-use-the-page-says-so", True, wait_until(lambda: any("Wired connection 1: Saved and in use." in w for w in words(app.net_box))))
check("in-use-the-cable-has-the-new-address", True, wait_until(lambda: "192.168.1.50/24" in " ".join(words(row_of(app.net_box, "Cable") or app.net_box))))
check("in-use-the-connection-line", True, wait_until(lambda: any("IPv4 192.168.1.50/24, gateway 192.168.1.1, DNS 192.168.1.1, 8.8.8.8" in w for w in words(row_of(app.net_box, "Wired connection 1")))))

# Connect and Disconnect
start()
reload()
wait_until(lambda: row_of(app.net_box, "Office") is not None)
check("connect-pressed", True, press(app.net_box, "Office", "Connect"))
check("connect-asked", True, wait_until(lambda: connection("Office")["active"]))
check("connect-asked-with-the-id", ["nmcli|--wait|45|connection|up|%s" % U_OFFICE], changes())
check("connect-the-page-says-so", True, wait_until(lambda: any("Office: connected." in w for w in words(app.net_box))))
check("connect-the-buttons-change", True, wait_until(lambda: "[Disconnect]" in words(row_of(app.net_box, "Office"))))
check("connect-the-other-connection-is-not-in-use-any-more", ["[Connect]"], [w for w in words(row_of(app.net_box, "Wired connection 1")) if w == "[Connect]"] if wait_until(lambda: "[Connect]" in words(row_of(app.net_box, "Wired connection 1"))) else [])
check("disconnect-pressed", True, press(app.net_box, "Office", "Disconnect"))
check("disconnect-asked", True, wait_until(lambda: not connection("Office")["active"]))
check("disconnect-says-so", True, wait_until(lambda: any("Office: disconnected." in w for w in words(app.net_box))))
# no cable: Connect cannot be pressed
state_c = start()
state_c["devices"][0].update(carrier="off", state="unavailable", connection="")
state_c["connections"][0].update(active=False, device="")
save(state_c)
reload()
check("no-cable-the-device-says-so", True, wait_until(lambda: row_of(app.net_box, "Cable") is not None and words(row_of(app.net_box, "Cable"))[1:2] == ["No cable plugged in"]))
check("no-cable-connect-cannot-be-pressed", ["[Connect](off)"], [w for w in words(row_of(app.net_box, "Office")) if w.startswith("[Connect")])
# a cable that is not plugged in, and a connection that fails when it is started
start()
reload()
wait_until(lambda: row_of(app.net_box, "Office") is not None)
os.environ["FAKE_NM_FAIL"] = "up"
del told[:]
press(app.net_box, "Office", "Connect")
check("connect-failure-is-told", True, wait_until(lambda: len(told) == 1))
check("connect-failure-is-told-with-the-reason", ("That did not work", True, True), (told[0][0], "it was made to fail by the test" in told[0][1], told[0][2]))
check("connect-failure-does-not-name-the-program", False, "personal-os-network:" in told[0][1])
check("connect-failure-keeps-the-state", False, connection("Office")["active"])
check("connect-failure-leaves-no-note", True, wait_until(lambda: not any("Connecting" in w for w in words(app.net_box))))
del os.environ["FAKE_NM_FAIL"]

# Forget: asks first
start()
reload()
wait_until(lambda: row_of(app.net_box, "Office") is not None)
del questions[:]
yes[0] = False
press(app.net_box, "Office", "Forget")
pump(0.5)
check("forget-asks-first", [("Forget Office?", "Forget", None)], [(q[0], q[2], q[3]) for q in questions])
check("forget-no-changes-nothing", ([], 1), (changes(), 1 if connection("Office") else 0))
yes[0] = True
press(app.net_box, "Office", "Forget")
check("forget-yes-takes-it-away", True, wait_until(lambda: connection("Office") is None))
check("forget-asked-with-the-id", ["nmcli|connection|delete|%s" % U_OFFICE], changes())
check("forget-the-row-is-gone", True, wait_until(lambda: row_of(app.net_box, "Office") is None))
check("forget-leaves-the-others", True, row_of(app.net_box, "Wired connection 1") is not None)

# the add window through the button
start()
reload()
wait_until(lambda: row_of(app.net_box, "Office") is not None)
drive(lambda d: (fill(d.ip["name"], "Lab"), d.ip["device"].set_active_id("enp3s0"), d.ip["mode4"].set_active_id("manual"),
                 fill(d.ip["address4"], "172.16.0.9"), fill(d.ip["mask4"], "255.255.255.0"), fill(d.ip["gateway4"], "172.16.0.1"),
                 fill(d.ip["dns4"][0], "172.16.0.2"), go(d)))
button(app.net_box, "Add wired connection...").clicked()
check("add-is-saved", True, wait_until(lambda: connection("Lab") is not None))
lab = connection("Lab")
check("add-is-saved-as-asked", ("802-3-ethernet", "enp3s0", "manual", ["172.16.0.9/24"], "172.16.0.1", ["172.16.0.2"]),
      (lab["type"], lab["interface-name"], lab["ipv4"]["method"], lab["ipv4"]["addresses"], lab["ipv4"]["gateway"], lab["ipv4"]["dns"]))
check("add-is-asked-with-this-call", "nmcli|connection|add|type|ethernet|con-name|Lab|ifname|enp3s0|connection.autoconnect|yes|ipv4.method|manual|ipv4.addresses|172.16.0.9/24|ipv4.gateway|172.16.0.1|ipv4.dns|172.16.0.2|ipv4.ignore-auto-dns|no", changes()[0])
check("add-is-in-use-at-once", True, wait_until(lambda: connection("Lab")["active"]))
check("add-the-page-says-so", True, wait_until(lambda: any("Lab: Saved and in use." in w for w in words(app.net_box))))
check("add-the-row-is-there", True, wait_until(lambda: row_of(app.net_box, "Lab") is not None))
# the window for a cable connection starts with a name that is free
drive(cancel)
button(app.net_box, "Add wired connection...").clicked()
pump(0.8)
check("add-cancelled-adds-nothing", 1, len([c for c in state()["connections"] if c["name"] == "Lab"]))

# Wi-Fi: the settings of a saved network
start()
reload()
wait_until(lambda: row_of(app.net_box, "HomeWiFi") is not None)
drive(lambda d: d.ip["mode4"].set_active_id("manual"), lambda d: fill(d.ip["address4"], "192.168.1.31"), go)
check("wifi-settings-pressed", True, press(app.net_box, "HomeWiFi", "IP settings..."))
check("wifi-settings-saved-by-its-id", True, wait_until(lambda: connection("HomeWiFi")["ipv4"]["method"] == "manual"))
check("wifi-settings-saved-started-again", True, wait_until(lambda: any(("|up|%s" % U_WIFI) in c for c in changes())))
check("wifi-settings-the-row-says-so", True, wait_until(lambda: any("IPv4 192.168.1.31/24" in w for w in words(row_of(app.net_box, "HomeWiFi")))))

# ---- when things are not there -------------------------------------------------------------------------------------------------------
# the program that knows the addresses is missing: what nmcli says is all there is
start()
real_network = s.NETWORK
s.NETWORK = ["/nonexistent/personal-os-network"]
reload()
check("no-program-the-page-still-shows-the-cable", True, wait_until(lambda: row_of(app.net_box, "Cable") is not None and "Connected" in words(row_of(app.net_box, "Cable"))))
check("no-program-says-so", True, any("does not answer" in w for w in words(app.net_box)))
check("no-program-has-no-add-button", None, button(app.net_box, "Add wired connection..."))
check("no-program-wifi-still-works", True, row_of(app.net_box, "HomeWiFi") is not None and "[Connect]" in words(row_of(app.net_box, "Neighbour")))
check("no-program-no-ip-buttons", False, any(w == "[IP settings...]" for w in words(app.net_box)))
s.NETWORK = real_network
# the network service is not running
os.environ["FAKE_NM_DOWN"] = "1"
reload()
check("service-down-is-said", True, wait_until(lambda: any("The network service does not answer" in w for w in words(app.net_box))))
check("service-down-shows-no-rows", [], rows(app.net_box))
del os.environ["FAKE_NM_DOWN"]
reload()
check("service-back-the-page-comes-back", True, wait_until(lambda: row_of(app.net_box, "Office") is not None))
# no cable device, and Wi-Fi off
state_n = start()
state_n["devices"] = [d for d in state_n["devices"] if d["type"] != "ethernet"]
state_n["connections"] = [c for c in state_n["connections"] if c["type"] != "802-3-ethernet"]
state_n["radio"] = "disabled"
[d for d in state_n["devices"] if d["name"] == "wlp2s0"][0].update(state="unavailable", connection="")
save(state_n)
reload()
check("no-cable-device-says-so", True, wait_until(lambda: row_of(app.net_box, "Cable") is not None and "No cable (Ethernet) device was found" in words(row_of(app.net_box, "Cable"))[1]))
check("no-cable-device-the-add-button-is-still-there", True, button(app.net_box, "Add wired connection...") is not None)
check("wifi-off-says-so", True, wait_until(lambda: words(row_of(app.net_box, "Wi-Fi"))[1:2] == ["Off"]))
check("wifi-off-lists-no-networks", None, row_of(app.net_box, "Neighbour"))
# two cable devices: each is named
state_t = start()
state_t["devices"].insert(1, dict(state_t["devices"][0], name="enx0011", state="disconnected", connection="", carrier="off", ip4=[], gw4="", dns4=[]))
save(state_t)
reload()
check("two-cables-are-named", True, wait_until(lambda: row_of(app.net_box, "Cable (enp3s0)") is not None and row_of(app.net_box, "Cable (enx0011)") is not None))
check("two-cables-the-one-without-a-cable-says-so", "No cable plugged in", words(row_of(app.net_box, "Cable (enx0011)"))[1])
check("two-cables-connect-can-be-pressed-when-one-has-a-cable", "[Connect]", [w for w in words(row_of(app.net_box, "Office")) if w.startswith("[Connect")][0])
# names that a network or a person made up are shown without control signs
state_h = start()
state_h["connections"].append({"name": "Evil\x1b[31m name\x07", "uuid": U_TWO, "type": "802-3-ethernet", "device": "", "active": False, "autoconnect": "yes",
                               "interface-name": "", "ipv4": family(), "ipv6": family()})
save(state_h)
reload()
check("hostile-names-are-shown-without-control-signs", True, wait_until(lambda: row_of(app.net_box, "Evil [31m name") is not None))

# ---- the same page is not a new page every time --------------------------------------------------------------------------------------
check("the-page-stops-looking-when-it-is-left", True, app.wifi_timer is not None)
app.on_page(None, [e for e in app.menu.get_children() if e.page == "look"][0])
check("the-timer-ends-when-the-page-is-left", None, app.wifi_timer)
