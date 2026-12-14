#!/usr/bin/python3
"""A made-up nmcli (NetworkManager's command line program) for the tests of personal-os-network and of the Network page of Settings.
It keeps what it was told in a file of its own (FAKE_NM_STATE, JSON), writes down every call (FAKE_NM_LOG, one line each), and
answers what the real program answers for the few commands that the programs use, in the same terse form: "-t", the fields in
the order asked for, a backslash before ":" and "\\" in a value. It also refuses what NetworkManager refuses (an address with
"method=auto", a manual method with no address, a gateway with no address, a name taken twice for a device) so that a wrong
set of properties is noticed.

It also answers what the Network page of Settings asks without the program (the radio, the list of Wi-Fi networks in reach,
connections named by "id NAME"): state["radio"] ("enabled"/"disabled") and state["wifi_list"] (a list of {"in_use", "ssid",
"signal", "security"}).

FAKE_NM_DOWN=1             the service is not running (exit 8)
FAKE_NM_FAIL=WORD          the command WORD (show, modify, add, up, down, delete, status) ends with an error
FAKE_NM_SLOW=SECONDS       "connection up" takes that long
FAKE_NM_DASHES=1           a value that is empty is written as "--" (the real program does that in some of its forms)
"""
import json
import os
import sys
import time
import uuid

STATE = os.environ["FAKE_NM_STATE"]
LOG = os.environ.get("FAKE_NM_LOG")


def load():
    with open(STATE, encoding="utf-8") as handle:
        return json.load(handle)


def save(state):
    with open(STATE + ".new", "w", encoding="utf-8") as handle:
        json.dump(state, handle)
    os.replace(STATE + ".new", STATE)


def fail(text, code=1):
    print("Error: " + text, file=sys.stderr)
    sys.exit(code)


def esc(value):
    if os.environ.get("FAKE_NM_DASHES") == "1" and value == "":
        return "--"
    return str(value).replace("\\", "\\\\").replace(":", "\\:")


def line(*values):
    print(":".join(esc(value) for value in values))


def family_property(connection, name):
    family, _, key = name.partition(".")
    data = connection[family]
    if key == "method":
        return data["method"]
    if key == "addresses":
        return ", ".join(data["addresses"])
    if key == "gateway":
        return data["gateway"]
    if key == "dns":
        return ",".join(data["dns"])
    if key == "ignore-auto-dns":
        return data["ignore-auto-dns"]
    fail("invalid field '%s'" % name, 2)


def get_property(connection, name):
    if name == "connection.id":
        return connection["name"]
    if name == "connection.uuid":
        return connection["uuid"]
    if name == "connection.type":
        return connection["type"]
    if name == "connection.interface-name":
        return connection.get("interface-name", "")
    if name == "connection.autoconnect":
        return connection.get("autoconnect", "yes")
    if name.startswith("ipv4.") or name.startswith("ipv6."):
        return family_property(connection, name)
    fail("invalid field '%s'" % name, 2)


def check_family(name, family, data):
    method = data["method"]
    if family == "ipv4" and method not in ("auto", "manual", "link-local", "shared", "disabled"):
        fail("Failed to modify connection: ipv4.method: invalid method '%s'" % method, 2)
    if family == "ipv6" and method not in ("auto", "dhcp", "manual", "link-local", "ignore", "disabled", "shared"):
        fail("Failed to modify connection: ipv6.method: invalid method '%s'" % method, 2)
    if method == "manual" and not data["addresses"]:
        fail("Failed to modify connection '%s': %s.addresses: this property cannot be empty for '%s.method=manual'" % (name, family, family), 2)
    if method in ("auto", "disabled", "ignore", "link-local", "dhcp") and data["addresses"]:
        fail("Failed to modify connection '%s': %s.addresses: this property is not allowed for '%s.method=%s'" % (name, family, family, method), 2)
    if data["gateway"] and not data["addresses"]:
        fail("Failed to modify connection '%s': %s.gateway: gateway cannot be set if there are no addresses configured" % (name, family), 2)
    if method in ("disabled", "ignore") and data["dns"]:
        fail("Failed to modify connection '%s': %s.dns: this property is not allowed for '%s.method=%s'" % (name, family, family, method), 2)


def set_properties(connection, pairs):
    for name, value in pairs:
        if name in ("ipv4.method", "ipv6.method"):
            connection[name[:4]]["method"] = value
        elif name in ("ipv4.addresses", "ipv6.addresses"):
            connection[name[:4]]["addresses"] = [part.strip() for part in value.replace(",", " ").split() if part.strip()]
        elif name in ("ipv4.gateway", "ipv6.gateway"):
            connection[name[:4]]["gateway"] = value
        elif name in ("ipv4.dns", "ipv6.dns"):
            connection[name[:4]]["dns"] = [part for part in value.replace(",", " ").split() if part]
        elif name in ("ipv4.ignore-auto-dns", "ipv6.ignore-auto-dns"):
            if value not in ("yes", "no"):
                fail("invalid value for ignore-auto-dns: '%s'" % value, 2)
            connection[name[:4]]["ignore-auto-dns"] = value
        elif name == "connection.autoconnect":
            connection["autoconnect"] = value
        elif name == "connection.interface-name":
            connection["interface-name"] = "" if value == "*" else value
        else:
            fail("invalid or not allowed setting '%s'" % name, 2)
    for family in ("ipv4", "ipv6"):
        check_family(connection["name"], family, connection[family])


def find(state, wanted):
    for connection in state["connections"]:
        if connection["uuid"] == wanted:
            return connection
    fail("Connection '%s' not found." % wanted, 10)


def find_by(state, words):
    """a connection named by its id (UUID) or by "id NAME" (what the Wi-Fi code of Settings does): -> (connection, the words after it)"""
    if words and words[0] == "id":
        for connection in state["connections"]:
            if connection["name"] == words[1]:
                return connection, words[2:]
        fail("unknown connection: %s" % words[1], 10)
    return find(state, words[0]), words[1:]


def main(arguments):
    command_failing = os.environ.get("FAKE_NM_FAIL", "")
    if LOG:
        with open(LOG, "a", encoding="utf-8") as handle:
            handle.write("nmcli|" + "|".join(arguments) + "\n")
    if os.environ.get("FAKE_NM_DOWN") == "1":
        fail("NetworkManager is not running.", 8)
    fields = None
    values_only = False
    words = []
    index = 0
    while index < len(arguments):
        word = arguments[index]
        if word in ("-t", "--terse"):
            pass
        elif word in ("-f", "--fields"):
            index += 1
            fields = arguments[index].split(",")
        elif word in ("-g", "--get-values"):           # the values only, one to a line
            index += 1
            fields = arguments[index].split(",")
            values_only = True
        elif word in ("--wait", "-w"):
            index += 1
        else:
            words.append(word)
        index += 1
    state = load()

    def failing(word):
        if command_failing == word:
            fail("Connection activation failed: (%s) it was made to fail by the test." % word, 4 if word == "up" else 1)

    if words[:2] == ["radio", "wifi"]:
        if len(words) == 3:
            state["radio"] = "enabled" if words[2] == "on" else "disabled"
            save(state)
        else:
            print(state.get("radio", "enabled"))
        return 0
    if words[:3] == ["device", "wifi", "list"]:
        failing("status")
        for network in state.get("wifi_list", []):
            row = {"IN-USE": "*" if network.get("in_use") else " ", "SSID": network["ssid"], "SIGNAL": network.get("signal", 50),
                   "SECURITY": network.get("security", "")}
            line(*[row[name] for name in fields])
        return 0
    if words[:2] == ["device", "status"]:
        failing("status")
        for device in state["devices"]:
            row = {"DEVICE": device["name"], "TYPE": device["type"], "STATE": device["state"], "CONNECTION": device["connection"]}
            line(*[row[name] for name in fields])
        return 0
    if words[:2] == ["device", "show"]:
        failing("show")
        matches = [device for device in state["devices"] if device["name"] == words[2]]
        if not matches:
            fail("Device '%s' not found." % words[2], 10)
        device = matches[0]
        for name in fields:
            if name == "GENERAL.STATE":
                print("GENERAL.STATE:%s" % ("100 (connected)" if device["state"].startswith("connected") else "30 (disconnected)"))
            elif name in ("IP4.ADDRESS", "IP6.ADDRESS", "IP4.DNS", "IP6.DNS"):
                values = device.get({"IP4.ADDRESS": "ip4", "IP6.ADDRESS": "ip6", "IP4.DNS": "dns4", "IP6.DNS": "dns6"}[name], [])
                for number, value in enumerate(values, 1):
                    print("%s[%d]:%s" % (name, number, esc(value)))
            elif name in ("IP4.GATEWAY", "IP6.GATEWAY"):
                print("%s:%s" % (name, esc(device.get("gw4" if name == "IP4.GATEWAY" else "gw6", "") or "")))
            elif name == "WIRED-PROPERTIES.CARRIER":
                if device["type"] == "ethernet":
                    print("WIRED-PROPERTIES.CARRIER:%s" % device.get("carrier", "on"))
            else:
                fail("invalid field '%s'" % name, 2)
        return 0
    if words == ["connection", "show"]:
        failing("show")
        for connection in state["connections"]:
            row = {"NAME": connection["name"], "UUID": connection["uuid"], "TYPE": connection["type"],
                   "DEVICE": connection.get("device", "") if connection.get("active") else "", "ACTIVE": "yes" if connection.get("active") else "no"}
            line(*[row[name] for name in fields])
        return 0
    if words[:2] == ["connection", "show"] and len(words) == 3:
        failing("show")
        connection = find(state, words[2])
        for name in fields:
            print(esc(get_property(connection, name)) if values_only else "%s:%s" % (name, esc(get_property(connection, name))))
        return 0
    if words[:2] == ["connection", "modify"] and len(words) >= 3:
        failing("modify")
        connection = find(state, words[2])
        rest = words[3:]
        if len(rest) % 2:
            fail("missing value for '%s'." % rest[-1], 2)
        set_properties(connection, list(zip(rest[0::2], rest[1::2])))
        save(state)
        return 0
    if words[:2] == ["connection", "add"]:
        failing("add")
        rest = words[2:]
        if len(rest) % 2:
            fail("missing value for '%s'." % rest[-1], 2)
        pairs = dict(zip(rest[0::2], rest[1::2]))
        if pairs.get("type") != "ethernet" or "con-name" not in pairs:
            fail("type and con-name are needed", 2)
        connection = {"name": pairs.pop("con-name"), "uuid": str(uuid.uuid4()), "type": "802-3-ethernet", "device": "", "active": False,
                      "autoconnect": "yes", "interface-name": "",
                      "ipv4": {"method": "auto", "addresses": [], "gateway": "", "dns": [], "ignore-auto-dns": "no"},
                      "ipv6": {"method": "auto", "addresses": [], "gateway": "", "dns": [], "ignore-auto-dns": "no"}}
        pairs.pop("type")
        ifname = pairs.pop("ifname", "*")
        pairs["connection.interface-name"] = ifname
        set_properties(connection, list(pairs.items()))
        state["connections"].append(connection)
        save(state)
        print("Connection '%s' (%s) successfully added." % (connection["name"], connection["uuid"]))
        return 0
    if words[:2] == ["connection", "up"] and len(words) >= 3:
        failing("up")
        connection, _rest = find_by(state, words[2:])
        time.sleep(float(os.environ.get("FAKE_NM_SLOW", "0")))
        wanted = connection.get("interface-name", "")
        candidates = [d for d in state["devices"] if d["type"] == ("ethernet" if connection["type"] == "802-3-ethernet" else "wifi")
                      and (not wanted or d["name"] == wanted)]
        if not candidates:
            fail("Connection activation failed: No suitable device found for this connection (device none not available).", 4)
        device = candidates[0]
        if device["type"] == "ethernet" and device.get("carrier") == "off":
            fail("Connection activation failed: The carrier is lost: no cable.", 4)
        for other in state["connections"]:
            if other.get("device") == device["name"]:
                other["active"] = False
                other["device"] = ""
        connection["active"] = True
        connection["device"] = device["name"]
        device["state"] = "connected"
        device["connection"] = connection["name"]
        v4 = connection["ipv4"]
        device["ip4"] = v4["addresses"] if v4["method"] == "manual" else ["192.168.1.20/24"]
        device["gw4"] = v4["gateway"] if v4["method"] == "manual" else "192.168.1.1"
        device["dns4"] = v4["dns"] if v4["dns"] else ["192.168.1.1"]
        save(state)
        print("Connection successfully activated (D-Bus active path: /org/freedesktop/NetworkManager/ActiveConnection/1)")
        return 0
    if words[:2] == ["connection", "down"] and len(words) >= 3:
        failing("down")
        connection, _rest = find_by(state, words[2:])
        for device in state["devices"]:
            if device["name"] == connection.get("device"):
                device["state"] = "disconnected"
                device["connection"] = ""
                device["ip4"] = []
        connection["active"] = False
        connection["device"] = ""
        save(state)
        print("Connection '%s' successfully deactivated" % connection["name"])
        return 0
    if words[:2] == ["connection", "delete"] and len(words) >= 3:
        failing("delete")
        connection, _rest = find_by(state, words[2:])
        state["connections"].remove(connection)
        save(state)
        print("Connection '%s' (%s) successfully deleted." % (connection["name"], connection["uuid"]))
        return 0
    fail("this made-up nmcli does not know: %s" % " ".join(words), 2)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
