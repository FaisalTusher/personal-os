#!/usr/bin/python3
"""A made-up Bluetooth service for the tests of personal-os-bluetooth: it answers the way BlueZ does on a message bus of its own
(PERSONAL_OS_BLUEZ_BUS), with the radios, devices and pairing questions that a scenario file describes, and it writes down
everything it was asked. Usage: fake-bluez.py SCENARIO.json CONTROL-FOLDER

Scenario (JSON): {"adapters": [{"name": "hci0", "alias": "this-pc", "powered": false}],
                  "devices": [{"address": "AA:BB:CC:DD:EE:01", "alias": "Headset", "name": "Headset", "icon": "audio-headset",
                               "paired": true, "connected": false, "trusted": true, "rssi": -50, "battery": 80,
                               "nearby": false,            # true: only there once the adapter has looked for devices
                               "pair": "confirm",          # confirm | pin | passkey | display | justworks | fail | hang | stranger
                               "expect": "0000",           # the answer the pairing wants (pin and passkey)
                               "connect": "ok"}]}         # ok | fail

In the control folder: calls.log (one line for each call it got), state.json (what it holds now) and, for a radio switch, the
folder PERSONAL_OS_RFKILL_SYS/rfkill0 with the file "soft", and the pipe PERSONAL_OS_RFKILL_DEV that the radio switch events are
read from (a made-up kernel: an event that switches Bluetooth off turns the radios off and a later one lets them on again)."""
import json
import os
import struct
import sys

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

ADAPTER, DEVICE, BATTERY = "org.bluez.Adapter1", "org.bluez.Device1", "org.bluez.Battery1"
PROPS = "org.freedesktop.DBus.Properties"


def xml(name, methods):
    body = "".join('<method name="%s">%s</method>' % (method, "".join('<arg type="%s" direction="%s"/>' % arg for arg in args))
                   for method, args in methods.items())
    return Gio.DBusNodeInfo.new_for_xml('<node><interface name="%s">%s</interface></node>' % (name, body)).interfaces[0]


INFOS = {
    "om": xml("org.freedesktop.DBus.ObjectManager", {"GetManagedObjects": [("a{oa{sa{sv}}}", "out")]}),
    "manager": xml("org.bluez.AgentManager1", {"RegisterAgent": [("o", "in"), ("s", "in")], "UnregisterAgent": [("o", "in")],
                                                "RequestDefaultAgent": [("o", "in")]}),
    "adapter": xml(ADAPTER, {"StartDiscovery": [], "StopDiscovery": [], "RemoveDevice": [("o", "in")]}),
    "device": xml(DEVICE, {"Pair": [], "Connect": [], "Disconnect": [], "CancelPairing": []}),
    "props": xml(PROPS, {"Get": [("s", "in"), ("s", "in"), ("v", "out")], "Set": [("s", "in"), ("s", "in"), ("v", "in")],
                         "GetAll": [("s", "in"), ("a{sv}", "out")]}),
}


class Fake:
    def __init__(self, scenario, control):
        self.control = control
        self.conn = None
        self.agent = None                          # (sender, path) of the agent that asked to be registered
        self.blocked = bool(scenario.get("blocked"))
        self.discovering = False
        self.adapters = {}
        self.devices = {}
        self.registered = {}
        self.pending = {}                          # path -> invocation of a pairing that waits (pair "hang")
        for number, adapter in enumerate(scenario.get("adapters", [])):
            adapter = dict(adapter)
            adapter["path"] = "/org/bluez/%s" % adapter.get("name", "hci%d" % number)
            adapter.setdefault("powered", False)
            adapter.setdefault("alias", adapter.get("name", "hci0"))
            adapter.setdefault("address", "00:11:22:33:44:%02X" % (number + 1))
            self.adapters[adapter["path"]] = adapter
        first = next(iter(self.adapters), "/org/bluez/hci0")
        for device in scenario.get("devices", []):
            device = dict(device)
            device["address"] = device["address"].upper()
            device["path"] = "%s/dev_%s" % (first, device["address"].replace(":", "_"))
            device["adapter"] = first
            device.setdefault("paired", False)
            device.setdefault("connected", False)
            device.setdefault("trusted", False)
            device["visible"] = not device.get("nearby", False)
            self.devices[device["path"]] = device

    # ---- the record ---------------------------------------------------------------------------------------------------------
    def log(self, line):
        with open(os.path.join(self.control, "calls.log"), "a", encoding="utf-8") as handle:
            handle.write(line + "\n")
        state = {"adapters": {p: {k: a[k] for k in ("powered", "alias")} for p, a in self.adapters.items()},
                 "discovering": self.discovering, "blocked": self.blocked,
                 "devices": {d["address"]: {k: d.get(k) for k in ("paired", "connected", "trusted", "visible")} for d in self.devices.values()}}
        tmp = os.path.join(self.control, "state.json.new")
        with open(tmp, "w", encoding="utf-8") as handle:
            json.dump(state, handle)
        os.replace(tmp, os.path.join(self.control, "state.json"))

    # ---- what the objects hold ----------------------------------------------------------------------------------------------
    def managed(self):
        out = {}
        for path, adapter in self.adapters.items():
            out[path] = {ADAPTER: {"Address": GLib.Variant("s", adapter["address"]), "Alias": GLib.Variant("s", adapter["alias"]),
                                   "Name": GLib.Variant("s", adapter["alias"]), "Powered": GLib.Variant("b", adapter["powered"]),
                                   "Discovering": GLib.Variant("b", self.discovering)}}
        for path, device in self.devices.items():
            if not device["visible"]:
                continue
            props = {"Address": GLib.Variant("s", device["address"]), "Paired": GLib.Variant("b", device["paired"]),
                     "Connected": GLib.Variant("b", device["connected"]), "Trusted": GLib.Variant("b", device["trusted"]),
                     "Adapter": GLib.Variant("o", device["adapter"])}
            if device.get("alias") is not None:
                props["Alias"] = GLib.Variant("s", device["alias"])
            if device.get("name") is not None:
                props["Name"] = GLib.Variant("s", device["name"])
            if device.get("icon"):
                props["Icon"] = GLib.Variant("s", device["icon"])
            if device.get("rssi") is not None:
                props["RSSI"] = GLib.Variant("n", device["rssi"])
            out[path] = {DEVICE: props}
            if device.get("battery") is not None:
                out[path][BATTERY] = {"Percentage": GLib.Variant("y", device["battery"])}
        return out

    # ---- the bus -------------------------------------------------------------------------------------------------------------
    def serve(self, path, key, handler):
        self.registered[(path, key)] = self.conn.register_object(path, INFOS[key], handler, None, None)

    def serve_all(self):
        self.serve("/", "om", self.on_om)
        self.serve("/org/bluez", "manager", self.on_manager)
        for path in self.adapters:
            self.serve(path, "adapter", self.on_adapter)
            self.serve(path, "props", self.on_props)
        for path in self.devices:
            self.serve_device(path)

    def serve_device(self, path):
        self.serve(path, "device", self.on_device)
        self.serve(path, "props", self.on_props)

    def on_om(self, conn, sender, path, iface, method, params, inv):
        self.log("GetManagedObjects")
        inv.return_value(GLib.Variant("(a{oa{sa{sv}}})", (self.managed(),)))

    def on_manager(self, conn, sender, path, iface, method, params, inv):
        args = params.unpack()
        if method == "RegisterAgent":
            self.agent = (sender, args[0])
            self.log("RegisterAgent %s %s %s" % (sender, args[0], args[1]))
        elif method == "RequestDefaultAgent":
            self.log("RequestDefaultAgent %s" % args[0])
        elif method == "UnregisterAgent":
            self.log("UnregisterAgent %s" % args[0])
            self.agent = None
        inv.return_value(None)

    def on_props(self, conn, sender, path, iface, method, params, inv):
        args = params.unpack()
        if method == "Set":
            where, name, value = args
            if path in self.adapters and where == ADAPTER and name == "Powered":
                want = bool(value)
                self.log("Set %s Powered %s" % (path, str(want).lower()))
                if want and self.blocked:
                    inv.return_dbus_error("org.bluez.Error.Failed", "Blocked through rfkill")
                    return
                self.adapters[path]["powered"] = want
                self.log("Powered %s" % str(want).lower())
                inv.return_value(None)
                return
            if path in self.devices and where == DEVICE and name == "Trusted":
                self.devices[path]["trusted"] = bool(value)
                self.log("Set %s Trusted %s" % (self.devices[path]["address"], str(bool(value)).lower()))
                inv.return_value(None)
                return
            inv.return_dbus_error("org.bluez.Error.Failed", "read only or unknown")
            return
        inv.return_dbus_error("org.bluez.Error.NotSupported", "not made up")

    def on_adapter(self, conn, sender, path, iface, method, params, inv):
        adapter = self.adapters[path]
        if method == "StartDiscovery":
            if not adapter["powered"]:
                inv.return_dbus_error("org.bluez.Error.NotReady", "Resource Not Ready")
                return
            if self.discovering:
                inv.return_dbus_error("org.bluez.Error.InProgress", "Operation already in progress")
                return
            self.discovering = True
            for device in self.devices.values():
                device["visible"] = True
            self.log("StartDiscovery %s" % path)
        elif method == "StopDiscovery":
            if not self.discovering:
                inv.return_dbus_error("org.bluez.Error.Failed", "No discovery started")
                return
            self.discovering = False
            self.log("StopDiscovery %s" % path)
        elif method == "RemoveDevice":
            target = params.unpack()[0]
            if target not in self.devices:
                inv.return_dbus_error("org.bluez.Error.DoesNotExist", "Does Not Exist")
                return
            self.devices[target]["paired"] = False
            self.devices[target]["connected"] = False
            self.devices[target]["trusted"] = False
            self.devices[target]["visible"] = False
            self.log("RemoveDevice %s" % self.devices[target]["address"])
        inv.return_value(None)

    # ---- one device ---------------------------------------------------------------------------------------------------------
    def on_device(self, conn, sender, path, iface, method, params, inv):
        device = self.devices[path]
        if method == "Connect":
            self.log("Connect %s" % device["address"])
            if device.get("connect") == "fail":
                inv.return_dbus_error("org.bluez.Error.Failed", "Input/output error")
                return
            device["connected"] = True
            self.log("Connected %s" % device["address"])
        elif method == "Disconnect":
            self.log("Disconnect %s" % device["address"])
            if not device["connected"]:
                inv.return_dbus_error("org.bluez.Error.NotConnected", "Not Connected")
                return
            device["connected"] = False
            self.log("Disconnected %s" % device["address"])
        elif method == "CancelPairing":
            self.log("CancelPairing %s" % device["address"])
            waiting = self.pending.pop(path, None)
            if waiting is not None:
                waiting.return_dbus_error("org.bluez.Error.AuthenticationCanceled", "Authentication Canceled")
        elif method == "Pair":
            self.log("Pair %s %s" % (device["address"], device.get("pair", "justworks")))
            self.begin_pair(device, inv)
            return
        inv.return_value(None)

    def ask_agent(self, method, params, then):
        """Asks the agent that was registered a question; then(ok, result) is told what it said."""
        if self.agent is None:
            self.log("no agent")
            then(False, None)
            return
        sender, path = self.agent

        def done(source, result):
            try:
                value = source.call_finish(result)
            except GLib.Error as error:
                self.log("agent %s -> error %s" % (method, Gio.DBusError.get_remote_error(error)))
                then(False, None)
                return
            self.log("agent %s -> ok %s" % (method, json.dumps(value.unpack())))
            then(True, value.unpack())
        self.conn.call(sender, path, "org.bluez.Agent1", method, params, None, Gio.DBusCallFlags.NONE, 70000, None, done)

    def begin_pair(self, device, inv):
        mode = device.get("pair", "justworks")
        path = device["path"]

        def finish(ok):
            if not ok:
                inv.return_dbus_error("org.bluez.Error.AuthenticationRejected", "Authentication Rejected")
                return
            device["paired"] = True
            self.log("Paired %s" % device["address"])
            inv.return_value(None)

        def answered(expected):
            def then(ok, result):
                if ok and expected is not None and (result[0] if result else None) != expected:
                    self.log("wrong answer %s" % json.dumps(result))
                    inv.return_dbus_error("org.bluez.Error.AuthenticationFailed", "Authentication Failed")
                    return
                finish(ok)
            return then

        if mode == "fail":
            inv.return_dbus_error("org.bluez.Error.AuthenticationFailed", "Authentication Failed")
        elif mode == "justworks":
            finish(True)
        elif mode == "confirm":
            self.ask_agent("RequestConfirmation", GLib.Variant("(ou)", (path, 123456)), answered(None))
        elif mode == "pin":
            self.ask_agent("RequestPinCode", GLib.Variant("(o)", (path,)), answered(device.get("expect")))
        elif mode == "passkey":
            self.ask_agent("RequestPasskey", GLib.Variant("(o)", (path,)), answered(device.get("expect")))
        elif mode == "display":
            self.ask_agent("DisplayPasskey", GLib.Variant("(ouq)", (path, 654321, 0)), answered(None))
        elif mode == "stranger":
            stranger = "/org/bluez/hci0/dev_FF_FF_FF_FF_FF_FF"
            self.ask_agent("RequestConfirmation", GLib.Variant("(ou)", (stranger, 1)), lambda ok, result: finish(True))
        elif mode == "hang":
            self.pending[path] = inv

    # ---- the radio switch: a made-up kernel -----------------------------------------------------------------------------------
    def read_switch(self, fd, condition):
        try:
            data = os.read(fd, 64)
        except OSError:
            return True
        while len(data) >= 8:
            _index, kind, op, soft, _hard = struct.unpack("=IBBBB", data[:8])
            data = data[8:]
            if kind in (0, 2) and op == 3:
                self.blocked = bool(soft)
                where = os.environ.get("PERSONAL_OS_RFKILL_SYS")
                if where:
                    with open(os.path.join(where, "rfkill0", "soft"), "w", encoding="utf-8") as handle:
                        handle.write("%d\n" % soft)
                if self.blocked:
                    for adapter in self.adapters.values():
                        adapter["powered"] = False
                self.log("rfkill %s" % ("block" if soft else "unblock"))
        return True


def main():
    scenario = json.load(open(sys.argv[1], encoding="utf-8"))
    fake = Fake(scenario, sys.argv[2])
    flags = Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION
    fake.conn = Gio.DBusConnection.new_for_address_sync(os.environ["PERSONAL_OS_BLUEZ_BUS"], flags, None, None)
    fake.serve_all()
    pipe = os.environ.get("PERSONAL_OS_RFKILL_DEV")
    if pipe:
        if os.path.exists(pipe):
            os.unlink(pipe)
        os.mkfifo(pipe, 0o666)
        os.chmod(pipe, 0o666)
        fd = os.open(pipe, os.O_RDWR | os.O_NONBLOCK)
        GLib.io_add_watch(fd, GLib.PRIORITY_DEFAULT, GLib.IOCondition.IN, fake.read_switch)
    owner = Gio.bus_own_name_on_connection(fake.conn, "org.bluez", Gio.BusNameOwnerFlags.NONE, None, None)
    del owner
    with open(os.path.join(sys.argv[2], "ready"), "w", encoding="utf-8") as handle:
        handle.write("ready\n")
    fake.log("ready")
    GLib.MainLoop().run()


main()
