#!/usr/bin/python3
"""Tests of personal-os-network with a made-up nmcli (fake-nmcli.py): what it finds, what it refuses before anything is changed
(every address, mask, gateway and DNS server that is not right), exactly what it asks nmcli to change, and what it says when
nmcli does not work. Run by run-tests.sh:  python3 network-test.py PROGRAM

Every line it prints is "ok NAME" or a line that says what was wrong ("FAIL NAME: ...")."""
import json
import os
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
PROGRAM = os.path.abspath(sys.argv[1])
HERE = os.path.dirname(os.path.abspath(__file__))
FAKE = os.path.join(HERE, "fake-nmcli.py")
TMP = tempfile.mkdtemp(prefix="network-test-")
BIN = os.path.join(TMP, "bin")
STATE = os.path.join(TMP, "state.json")
LOG = os.path.join(TMP, "log")
os.makedirs(BIN)
with open(os.path.join(BIN, "nmcli"), "w") as handle:
    handle.write('#!/bin/sh\nexec "%s" -B "%s" "$@"\n' % (sys.executable, FAKE))
os.chmod(os.path.join(BIN, "nmcli"), 0o755)

U_WIRED = "11111111-1111-4111-8111-111111111111"
U_OFFICE = "22222222-2222-4222-8222-222222222222"
U_WIFI = "33333333-3333-4333-8333-333333333333"
U_VPN = "44444444-4444-4444-8444-444444444444"


def family(method="auto", addresses=(), gateway="", dns=(), ignore="no"):
    return {"method": method, "addresses": list(addresses), "gateway": gateway, "dns": list(dns), "ignore-auto-dns": ignore}


def start(**changes):
    """a computer with a cable (plugged in and in use), Wi-Fi (in use), a saved office connection, a VPN and the loopback"""
    state = {
        "devices": [
            {"name": "enp3s0", "type": "ethernet", "state": "connected", "connection": "Wired connection 1", "carrier": "on",
             "ip4": ["192.168.1.20/24"], "gw4": "192.168.1.1", "dns4": ["192.168.1.1"],
             "ip6": ["fe80::1234/64", "2001:db8::5/64"], "gw6": "fe80::1", "dns6": []},
            {"name": "wlp2s0", "type": "wifi", "state": "connected", "connection": "HomeWiFi", "ip4": ["192.168.1.30/24"],
             "gw4": "192.168.1.1", "dns4": ["192.168.1.1"], "ip6": [], "gw6": "", "dns6": []},
            {"name": "lo", "type": "loopback", "state": "connected (externally)", "connection": "lo", "ip4": ["127.0.0.1/8"]},
            {"name": "p2p-dev-wlp2s0", "type": "wifi-p2p", "state": "disconnected", "connection": ""},
        ],
        "connections": [
            {"name": "Wired connection 1", "uuid": U_WIRED, "type": "802-3-ethernet", "device": "enp3s0", "active": True, "autoconnect": "yes",
             "interface-name": "", "ipv4": family(), "ipv6": family()},
            {"name": "Office", "uuid": U_OFFICE, "type": "802-3-ethernet", "device": "", "active": False, "autoconnect": "yes",
             "interface-name": "enp3s0", "ipv4": family("manual", ["10.0.0.5/24"], "10.0.0.1", ["10.0.0.2", "10.0.0.3"], "yes"), "ipv6": family("disabled")},
            {"name": "HomeWiFi", "uuid": U_WIFI, "type": "802-11-wireless", "device": "wlp2s0", "active": True, "autoconnect": "yes",
             "interface-name": "", "ipv4": family(), "ipv6": family()},
            {"name": "Work VPN", "uuid": U_VPN, "type": "vpn", "device": "", "active": False, "autoconnect": "no", "interface-name": "",
             "ipv4": family(), "ipv6": family()},
            {"name": "lo", "uuid": "55555555-5555-4555-8555-555555555555", "type": "loopback", "device": "lo", "active": True,
             "autoconnect": "no", "interface-name": "lo", "ipv4": family("manual", ["127.0.0.1/8"]), "ipv6": family("ignore")},
        ]}
    state.update(changes)
    with open(STATE, "w") as handle:
        json.dump(state, handle)
    open(LOG, "w").close()
    return state


def state():
    with open(STATE) as handle:
        return json.load(handle)


def connection(name):
    return [c for c in state()["connections"] if c["name"] == name][0]


def run(*args, **env):
    environment = {"PATH": BIN + ":/usr/bin:/bin", "FAKE_NM_STATE": STATE, "FAKE_NM_LOG": LOG, "HOME": TMP, "LANG": "en_US.UTF-8"}
    environment.update(env)
    done = subprocess.run([sys.executable, "-B", PROGRAM] + list(args), env=environment, capture_output=True, text=True, timeout=60)
    return done.returncode, done.stdout.strip(), done.stderr.strip()


def calls(word=None):
    """-> the calls to nmcli since the last time the log was emptied, that change something (or that hold WORD)"""
    with open(LOG) as handle:
        lines = handle.read().splitlines()
    if word is None:
        return [line for line in lines if any("|%s|" % w in line for w in ("connection|modify", "connection|add", "connection|up", "connection|down", "connection|delete"))]
    return [line for line in lines if word in line]


def empty_log():
    open(LOG, "w").close()


def check(name, expected, actual):
    if expected == actual:
        print("ok %s" % name)
    else:
        print("FAIL %s:\n  expected: %r\n  actual:   %r" % (name, expected, actual))


def check_has(name, text, *needles):
    missing = [needle for needle in needles if needle not in text]
    if not missing:
        print("ok %s" % name)
    else:
        print("FAIL %s: %r is not in %r" % (name, missing, text))


# ---- what it finds ---------------------------------------------------------------------------------------------------------------
start()
code, out, err = run("list", "--json")
data = json.loads(out)
check("list-exit", (0, ""), (code, err))
check("list-the-devices-are-the-cable-and-the-wifi-ones", [("enp3s0", "wired"), ("wlp2s0", "wifi")], [(d["device"], d["kind"]) for d in data["devices"]])
check("list-the-connections-are-the-cable-and-the-wifi-ones-cable-first-then-in-use-first",
      ["Wired connection 1", "Office", "HomeWiFi"], [c["name"] for c in data["connections"]])
check("list-no-vpn-and-no-loopback", True, all(c["kind"] in ("wired", "wifi") for c in data["connections"]))
wired = data["devices"][0]
check("list-the-cable-is-in-use", (True, "connected", "Wired connection 1", True), (wired["connected"], wired["state"], wired["connection"], wired["cable"]))
check("list-the-cable-has-an-address", ("192.168.1.20/24", "192.168.1.1", ["192.168.1.1"]), (wired["address"], wired["gateway"], wired["dns"]))
check("list-the-ipv6-address-is-not-the-link-local-one", ("2001:db8::5/64", "fe80::1"), (wired["address6"], wired["gateway6"]))
check("list-wifi-has-no-cable-fact", None, data["devices"][1]["cable"])
office = data["connections"][1]
check("list-a-manual-connection", ("manual", "10.0.0.5/24", "10.0.0.1", ["10.0.0.2", "10.0.0.3"], 0), (office["ipv4"]["mode"], office["ipv4"]["address"], office["ipv4"]["gateway"], office["ipv4"]["dns"], office["ipv4"]["more"]))
# the same, when nmcli writes "--" where a value is empty (it does that in some of its forms): nothing is taken for a name or an address
start()
normal_list = json.loads(run("list", "--json")[1])
dashed_list = json.loads(run("list", "--json", FAKE_NM_DASHES="1")[1])
check("list-the-same-when-empty-values-are-written-as-dashes", normal_list, dashed_list)
check("show-the-same-when-empty-values-are-written-as-dashes", json.loads(run("show", U_OFFICE, "--json")[1]), json.loads(run("show", U_OFFICE, "--json", FAKE_NM_DASHES="1")[1]))
check("list-no-dash-is-taken-for-a-device", [""], sorted({c["device"] for c in dashed_list["connections"] if not c["active"]}))
# a cable that is not plugged in has no connection: nothing is made of the dashes there either
state_unplugged = start()
state_unplugged["devices"][0].update({"state": "unavailable", "connection": "", "carrier": "off", "ip4": [], "gw4": "", "dns4": [], "ip6": [], "gw6": ""})
state_unplugged["connections"][0]["active"] = False
state_unplugged["connections"][0]["device"] = ""
with open(STATE, "w") as handle:
    json.dump(state_unplugged, handle)
unplugged = json.loads(run("list", "--json", FAKE_NM_DASHES="1")[1])
check("list-a-cable-with-no-connection-is-the-same-when-empty-values-are-written-as-dashes", json.loads(run("list", "--json")[1]), unplugged)
check("list-a-cable-with-no-connection-has-no-name-in-it", ("", "", False), (unplugged["devices"][0]["connection"], unplugged["devices"][0]["address"], unplugged["devices"][0]["connected"]))
state_dns = start()
state_dns["connections"][0]["ipv4"] = family("auto", [], "", ["9.9.9.9"], "yes")
with open(STATE, "w") as handle:
    json.dump(state_dns, handle)
check("list-a-connection-with-its-own-dns-is-auto-dns", ("auto-dns", ["9.9.9.9"]), (json.loads(run("list", "--json")[1])["connections"][0]["ipv4"]["mode"], json.loads(run("list", "--json")[1])["connections"][0]["ipv4"]["dns"]))
state_dns["connections"][0]["ipv4"] = family("auto", [], "", ["9.9.9.9"], "no")
with open(STATE, "w") as handle:
    json.dump(state_dns, handle)
check("list-dns-the-network-may-replace-is-still-auto", "auto", json.loads(run("list", "--json")[1])["connections"][0]["ipv4"]["mode"])
state_other = start()
state_other["connections"][0]["ipv4"] = family("link-local")
with open(STATE, "w") as handle:
    json.dump(state_other, handle)
check("list-another-method-is-called-other", "other", json.loads(run("list", "--json")[1])["connections"][0]["ipv4"]["mode"])
check_has("list-another-method-is-said-in-words", run("list")[1], "IPv4 another way (see nmtui)")
start()
check("list-ipv6-off-is-off", "off", office["ipv6"]["mode"])
check("list-an-automatic-connection", ("auto", "", "", []), tuple(data["connections"][0]["ipv4"][k] for k in ("mode", "address", "gateway", "dns")))
check("list-the-device-of-a-connection-in-use", ("enp3s0", True, "wlp2s0", True), (data["connections"][0]["device"], data["connections"][0]["active"], data["connections"][2]["device"], data["connections"][2]["active"]))
check("list-the-id-is-the-uuid", [U_WIRED, U_OFFICE, U_WIFI], [c["id"] for c in data["connections"]])
check("list-kinds", ["wired", "wired", "wifi"], [c["kind"] for c in data["connections"]])
check("list-the-device-bound-to", ("", "enp3s0"), (data["connections"][0]["bound_to"], data["connections"][1]["bound_to"]))

code, out, err = run("list")
check("list-words-exit", (0, ""), (code, err))
check_has("list-words-name-the-cable", out, "Cable (enp3s0): connected, 192.168.1.20/24, gateway 192.168.1.1, DNS 192.168.1.1", "Wi-Fi (wlp2s0): connected")
check_has("list-words-name-the-connections", out, "Wired connection 1 (in use)", "Office  [cable]", "IPv4 set by hand: 10.0.0.5/24, gateway 10.0.0.1, DNS 10.0.0.2, 10.0.0.3", "IPv6 off")

# the order: cable before Wi-Fi, in use before the rest, then by name (capitals and small letters alike)
state_order = start()
base = state_order["connections"]
state_order["connections"] = [base[2],
                              dict(base[1], name="zeta", uuid="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"),
                              dict(base[1], name="Alpha", uuid="bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"),
                              dict(base[1], name="beta", uuid="cccccccc-cccc-4ccc-8ccc-cccccccccccc"),
                              base[0]]
with open(STATE, "w") as handle:
    json.dump(state_order, handle)
check("list-is-in-order", ["Wired connection 1", "Alpha", "beta", "zeta", "HomeWiFi"], [c["name"] for c in json.loads(run("list", "--json")[1])["connections"]])

# a cable that is not plugged in, a computer with no network device, a service that does not run
state_a = start()
state_a["devices"][0].update(state="unavailable", connection="", carrier="off", ip4=[], gw4="", dns4=[], ip6=[])
state_a["connections"][0].update(active=False, device="")
with open(STATE, "w") as handle:
    json.dump(state_a, handle)
data = json.loads(run("list", "--json")[1])
check("list-a-cable-that-is-not-plugged-in", (False, False), (data["devices"][0]["connected"], data["devices"][0]["cable"]))
check_has("list-words-say-no-cable", run("list")[1], "Cable (enp3s0): unavailable (no cable plugged in)")
start(devices=[], connections=[])
check("list-no-devices", (0, True), (run("list", "--json")[0], json.loads(run("list", "--json")[1])["devices"] == []))
check("list-words-no-devices", "no cable or Wi-Fi device was found", run("list")[1])
start()
code, out, err = run("list", FAKE_NM_DOWN="1")
check("list-service-down-exit", (3, ""), (code, out))
check_has("list-service-down-says-so", err, "the network service (NetworkManager) is not running")
code, out, err = run("list", PATH="/nonexistent")
check("list-no-nmcli-exit", (3, ""), (code, out))
check_has("list-no-nmcli-says-so", err, "the network program (nmcli) is not installed")
code, out, err = run("list", FAKE_NM_FAIL="status")
check("list-nmcli-fails-exit", (1, ""), (code, out))
check_has("list-nmcli-fails-says-why", err, "it was made to fail by the test")

# show
start()
code, out, err = run("show", "Office", "--json")
check("show-by-name", (0, "Office", U_OFFICE), (code, json.loads(out)["name"], json.loads(out)["id"]))
check("show-by-id", "Office", json.loads(run("show", U_OFFICE.upper(), "--json")[1])["name"])
check_has("show-words", run("show", "Office")[1], "Office  [cable]", "IPv4 set by hand: 10.0.0.5/24")
for label, name in (("an-unknown-name", "Nothing"), ("a-vpn", "Work VPN"), ("the-loopback", "lo"), ("a-name-with-a-different-case", "office"), ("an-unknown-id", "99999999-9999-4999-8999-999999999999")):
    code, out, err = run("show", name)
    check("show-%s-is-not-found" % label, (1, ""), (code, out))
    check_has("show-%s-says-so" % label, err, "no saved connection of a cable or of Wi-Fi is called")
code, out, err = run("show")
check("show-needs-a-name", 2, code)
code, out, err = run("show", "a", "b")
check("show-takes-one-name", 2, code)
state_b = start()
state_b["connections"].append(dict(state_b["connections"][1], uuid="66666666-6666-4666-8666-666666666666"))
with open(STATE, "w") as handle:
    json.dump(state_b, handle)
code, out, err = run("show", "Office")
check("show-two-with-the-same-name-is-not-guessed", (1, ""), (code, out))
check_has("show-two-with-the-same-name-says-use-the-id", err, "2 connections are called 'Office': use the id")
check("show-two-with-the-same-name-by-id", 0, run("show", "66666666-6666-4666-8666-666666666666")[0])

# ---- what it refuses before anything is changed ----------------------------------------------------------------------------------
start()


def refused(label, *args, words=None, code_wanted=2):
    empty_log()
    code, out, err = run(*args)
    check("refuse-%s-exit" % label, (code_wanted, ""), (code, out))
    check("refuse-%s-changes-nothing" % label, [], calls())
    if words:
        check_has("refuse-%s-says-why" % label, err, words)


def accepted(label, *args):
    code, out, err = run("check", *args)
    check("accept-%s" % label, (0, ""), (code, err))
    return json.loads(out)["settings"] if code == 0 else None


good = accepted("a-manual-address-with-a-prefix", "--ipv4", "manual", "--address", "192.168.1.10/24", "--gateway", "192.168.1.1", "--dns", "1.1.1.1,8.8.8.8")
check("accept-the-settings-are-normalized", {"mode": "manual", "address": "192.168.1.10/24", "gateway": "192.168.1.1", "dns": ["1.1.1.1", "8.8.8.8"], "ignore_auto_dns": False}, good["ipv4"])
check("accept-ipv6-is-not-named-so-it-is-not-changed", None, good["ipv6"])
check("accept-a-mask-in-the-address", "192.168.1.10/24", accepted("a-mask-in-the-address", "--ipv4", "manual", "--address", "192.168.1.10/255.255.255.0")["ipv4"]["address"])
check("accept-a-mask-of-its-own", "10.1.2.3/8", accepted("a-mask-of-its-own", "--ipv4", "manual", "--address", "10.1.2.3", "--mask", "255.0.0.0")["ipv4"]["address"])
check("accept-a-prefix-of-its-own", "172.16.5.9/20", accepted("a-prefix-of-its-own", "--ipv4", "manual", "--address", "172.16.5.9", "--mask", "20")["ipv4"]["address"])
check("accept-a-prefix-with-a-slash-of-its-own", "172.16.5.9/20", accepted("a-prefix-with-a-slash", "--ipv4", "manual", "--address", "172.16.5.9", "--mask", "/20")["ipv4"]["address"])
check("accept-no-gateway", "", accepted("no-gateway", "--ipv4", "manual", "--address", "192.168.5.5/24")["ipv4"]["gateway"])
check("accept-no-dns", [], accepted("no-dns", "--ipv4", "manual", "--address", "192.168.5.5/24")["ipv4"]["dns"])
check("accept-dns-with-spaces-and-doubles", ["1.1.1.1", "9.9.9.9"], accepted("dns-with-spaces", "--ipv4", "manual", "--address", "192.168.5.5/24", "--dns", "1.1.1.1, 9.9.9.9 1.1.1.1")["ipv4"]["dns"])
check("accept-a-loopback-dns-server-for-a-resolver-on-the-computer", ["127.0.0.53"], accepted("loopback-dns", "--ipv4", "manual", "--address", "192.168.5.5/24", "--dns", "127.0.0.53")["ipv4"]["dns"])
check("accept-a-network-of-two-addresses", "192.168.7.4/31", accepted("a-network-of-two", "--ipv4", "manual", "--address", "192.168.7.4/31", "--gateway", "192.168.7.5")["ipv4"]["address"])
check("accept-one-address-only-no-gateway-needed", "192.168.7.4/32", accepted("a-network-of-one", "--ipv4", "manual", "--address", "192.168.7.4/32")["ipv4"]["address"])
check("accept-link-local-address", "169.254.3.4/16", accepted("link-local", "--ipv4", "manual", "--address", "169.254.3.4/16")["ipv4"]["address"])
check("accept-auto", {"mode": "auto", "address": "", "gateway": "", "dns": [], "ignore_auto_dns": False}, accepted("auto", "--ipv4", "auto")["ipv4"])
check("accept-auto-with-own-dns", {"mode": "auto-dns", "address": "", "gateway": "", "dns": ["9.9.9.9"], "ignore_auto_dns": True}, accepted("auto-dns", "--ipv4", "auto-dns", "--dns", "9.9.9.9")["ipv4"])
v6 = accepted("a-manual-ipv6-address", "--ipv6", "manual", "--address6", "2001:db8::10/64", "--gateway6", "fe80::1", "--dns6", "2606:4700:4700::1111")["ipv6"]
check("accept-ipv6-normalized", {"mode": "manual", "address": "2001:db8::10/64", "gateway": "fe80::1", "dns": ["2606:4700:4700::1111"], "ignore_auto_dns": False}, v6)
check("accept-ipv6-long-form-is-shortened", "2001:db8::10/64", accepted("long-ipv6", "--ipv6", "manual", "--address6", "2001:0db8:0000:0000:0000:0000:0000:0010/64")["ipv6"]["address"])
check("accept-ipv6-auto", "auto", accepted("ipv6-auto", "--ipv6", "auto")["ipv6"]["mode"])
check("accept-ipv6-off", "off", accepted("ipv6-off", "--ipv6", "off")["ipv6"]["mode"])
both = accepted("both-families", "--ipv4", "auto", "--ipv6", "off")
check("accept-both-families", ("auto", "off"), (both["ipv4"]["mode"], both["ipv6"]["mode"]))

M = ["--ipv4", "manual"]
for label, args, words in (
        ("no-address", M, "the IP address is empty"),
        ("a-text-for-the-address", M + ["--address", "hello/24"], "is not an IPv4 address"),
        ("an-address-over-255", M + ["--address", "300.1.1.1/24"], "is not an IPv4 address"),
        ("an-address-of-three-numbers", M + ["--address", "1.1.1/24"], "is not an IPv4 address"),
        ("an-address-with-a-leading-zero", M + ["--address", "192.168.01.10/24"], "is not an IPv4 address"),
        ("an-address-with-spaces", M + ["--address", "192.168. 1.10/24"], "is not an IPv4 address"),
        ("an-address-with-a-comma", M + ["--address", "192,168,1,10/24"], "is not an IPv4 address"),
        ("an-ipv6-address-in-the-ipv4-place", M + ["--address", "2001:db8::1/64"], "is not an IPv4 address"),
        ("no-network", M + ["--address", "192.168.1.10"], "the network of 192.168.1.10 is missing"),
        ("a-prefix-of-0", M + ["--address", "192.168.1.10/0"], "from 1 to 32"),
        ("a-prefix-of-33", M + ["--address", "192.168.1.10/33"], "from 1 to 32"),
        ("a-prefix-of-three-numbers", M + ["--address", "192.168.1.10/124"], "is not a subnet mask"),
        ("a-mask-with-a-hole", M + ["--address", "192.168.1.10/255.0.255.0"], "is not a subnet mask"),
        ("a-mask-of-text", M + ["--address", "192.168.1.10", "--mask", "wide"], "is not a subnet mask"),
        ("a-mask-of-0.0.0.0", M + ["--address", "192.168.1.10", "--mask", "0.0.0.0"], "from 1 to 32"),
        ("a-negative-prefix", M + ["--address", "192.168.1.10", "--mask", "-8"], "is not a subnet mask"),
        ("the-network-given-twice", M + ["--address", "192.168.1.10/24", "--mask", "24"], "given twice"),
        ("the-address-of-the-network", M + ["--address", "192.168.1.0/24"], "name of the whole network 192.168.1.0/24"),
        ("the-address-of-all-of-the-network", M + ["--address", "192.168.1.255/24"], "reaches the whole network"),
        ("zero-address", M + ["--address", "0.0.0.0/24"], "cannot be the address of a computer"),
        ("loopback-address", M + ["--address", "127.0.0.1/8"], "cannot be the address of a computer"),
        ("multicast-address", M + ["--address", "224.0.0.5/24"], "cannot be the address of a computer"),
        ("reserved-address", M + ["--address", "240.0.0.5/24"], "cannot be the address of a computer"),
        ("the-limited-broadcast-address", M + ["--address", "255.255.255.255/24"], "cannot be the address of a computer"),
        ("a-gateway-in-another-network", M + ["--address", "192.168.1.10/24", "--gateway", "10.0.0.1"], "is not in the same network"),
        ("a-gateway-that-is-the-computer", M + ["--address", "192.168.1.10/24", "--gateway", "192.168.1.10"], "the computer's own address"),
        ("a-gateway-that-is-the-network", M + ["--address", "192.168.1.10/24", "--gateway", "192.168.1.0"], "is not the address of a computer in the network"),
        ("a-gateway-that-is-the-broadcast", M + ["--address", "192.168.1.10/24", "--gateway", "192.168.1.255"], "is not the address of a computer in the network"),
        ("a-gateway-of-text", M + ["--address", "192.168.1.10/24", "--gateway", "router"], "is not an address of a gateway"),
        ("a-gateway-of-zero", M + ["--address", "192.168.1.10/24", "--gateway", "0.0.0.0"], "cannot be a gateway"),
        ("a-gateway-of-loopback", M + ["--address", "127.0.0.1/8", "--gateway", "127.0.0.2"], "cannot be the address of a computer"),
        ("an-ipv6-gateway-in-the-ipv4-place", M + ["--address", "192.168.1.10/24", "--gateway", "fe80::1"], "is not an IPv4 address"),
        ("four-dns-servers", M + ["--address", "192.168.1.10/24", "--dns", "1.1.1.1,8.8.8.8,9.9.9.9,8.8.4.4"], "at most 3 DNS servers"),
        ("a-dns-server-of-text", M + ["--address", "192.168.1.10/24", "--dns", "dns.example.com"], "is not the address of a DNS server"),
        ("a-dns-server-of-zero", M + ["--address", "192.168.1.10/24", "--dns", "0.0.0.0"], "cannot be a DNS server"),
        ("a-multicast-dns-server", M + ["--address", "192.168.1.10/24", "--dns", "224.0.0.1"], "cannot be a DNS server"),
        ("an-ipv6-dns-server-in-the-ipv4-place", M + ["--address", "192.168.1.10/24", "--dns", "2001:db8::1"], "is not an IPv4 address"),
        ("an-option-given-twice", M + ["--address", "192.168.1.10/24", "--address", "192.168.1.11/24"], "given twice"),
        ("a-value-with-a-shell-sign", M + ["--address", "192.168.1.10/24;reboot"], "is not a subnet mask"),
        ("a-value-with-a-newline", M + ["--address", "192.168.1.10/24\nipv4.method manual"], "is not a subnet mask"),
        ("an-unknown-mode", ["--ipv4", "shared"], "is auto, auto-dns or manual"),
        ("auto-with-an-address", ["--ipv4", "auto", "--address", "192.168.1.10/24"], "takes no address"),
        ("auto-with-a-gateway", ["--ipv4", "auto", "--gateway", "192.168.1.1"], "takes no address"),
        ("auto-with-dns", ["--ipv4", "auto", "--dns", "1.1.1.1"], "takes no address"),
        ("auto-dns-without-dns", ["--ipv4", "auto-dns"], "needs the DNS servers"),
        ("auto-dns-with-an-address", ["--ipv4", "auto-dns", "--dns", "1.1.1.1", "--address", "192.168.1.10/24"], "takes no address or gateway"),
        ("an-address-without-a-mode", ["--address", "192.168.1.10/24"], "needs --ipv4 manual"),
        ("a-gateway-without-a-mode", ["--gateway", "192.168.1.1"], "needs --ipv4 manual"),
        ("dns-without-a-mode", ["--dns", "1.1.1.1"], "needs --ipv4 manual"),
        ("nothing-at-all", [], "nothing to look at"),
        ("an-ipv6-address-without-a-prefix", ["--ipv6", "manual", "--address6", "2001:db8::10"], "needs its prefix length"),
        ("an-ipv6-address-with-a-big-prefix", ["--ipv6", "manual", "--address6", "2001:db8::10/129"], "from 1 to 128"),
        ("an-ipv6-address-with-prefix-0", ["--ipv6", "manual", "--address6", "2001:db8::10/0"], "from 1 to 128"),
        ("an-ipv6-address-of-text", ["--ipv6", "manual", "--address6", "hello/64"], "is not an IPv6 address"),
        ("an-ipv4-address-in-the-ipv6-place", ["--ipv6", "manual", "--address6", "192.168.1.1/24"], "is not an IPv6 address"),
        ("an-ipv6-loopback", ["--ipv6", "manual", "--address6", "::1/128"], "cannot be the address of a computer"),
        ("an-ipv6-multicast", ["--ipv6", "manual", "--address6", "ff02::1/64"], "cannot be the address of a computer"),
        ("an-ipv6-zero", ["--ipv6", "manual", "--address6", "::/64"], "cannot be the address of a computer"),
        ("an-ipv6-manual-with-no-address", ["--ipv6", "manual"], "the IPv6 address is empty"),
        ("an-ipv6-gateway-of-the-wrong-family", ["--ipv6", "manual", "--address6", "2001:db8::10/64", "--gateway6", "192.168.1.1"], "is not an IPv6 address"),
        ("an-ipv6-gateway-that-is-the-computer", ["--ipv6", "manual", "--address6", "2001:db8::10/64", "--gateway6", "2001:db8::10"], "the computer's own address"),
        ("an-ipv6-dns-of-the-wrong-family", ["--ipv6", "manual", "--address6", "2001:db8::10/64", "--dns6", "1.1.1.1"], "is not an IPv6 address"),
        ("an-ipv6-mode-that-does-not-exist", ["--ipv6", "shared"], "is auto, manual or off"),
        ("ipv6-off-with-an-address", ["--ipv6", "off", "--address6", "2001:db8::10/64"], "takes no address"),
        ("ipv6-auto-with-dns", ["--ipv6", "auto", "--dns6", "2001:db8::1"], "takes no address"),
        ("an-ipv6-address-without-a-mode", ["--address6", "2001:db8::10/64"], "needs --ipv6 manual"),
        ("an-option-that-does-not-exist", ["--ipv4", "auto", "--force"], "is not an option"),
        ("an-option-without-a-value", ["--ipv4"], "needs a value"),
        ("an-option-of-another-command", ["--ipv4", "auto", "--no-apply"], "does not belong to this command"),
        ("a-word-that-is-no-option", ["--ipv4", "auto", "extra"], "check takes only options")):
    code, out, err = run("check", *args)
    check("refuse-check-%s" % label, (2, ""), (code, out))
    check_has("refuse-check-%s-says-why" % label, err, words)
check("refuse-no-mode-no-address-changes-nothing", [], calls())

# check also looks at the name and the device of a new cable connection, the way add-wired does
start()
code, out, err = run("check", "--name", "Lab", "--device", "enp3s0")
check("check-a-new-connection-is-fine", (0, ""), (code, err))
check("check-a-new-connection-says-ok", True, json.loads(out)["ok"])
code, out, err = run("check", "--name", "Lab")
check("check-a-name-alone-is-fine", (0, ""), (code, err))
code, out, err = run("check", "--device", "enp3s0")
check("check-a-device-alone-is-fine", (0, ""), (code, err))
code, out, err = run("check", "--name", "Lab", "--ipv4", "manual", "--address", "172.16.0.9/16")
check("check-a-name-with-settings-is-fine", (0, ""), (code, err))
for label, args, words, wanted in (
        ("a-name-that-is-saved", ["--name", "Office"], "saved already", 1),
        ("a-bad-name", ["--name", "a;b"], "has to start with a letter", 2),
        ("an-empty-name", ["--name", ""], "has to start with a letter", 2),
        ("a-device-that-is-not-there", ["--name", "Lab", "--device", "eth9"], "is not a cable device of this computer", 2),
        ("the-wifi-device", ["--device", "wlp2s0"], "is not a cable device of this computer", 2),
        ("a-good-name-with-bad-settings", ["--name", "Lab", "--ipv4", "manual", "--address", "999.1.1.1/24"], "is not an IPv4 address", 2)):
    empty_log()
    code, out, err = run("check", *args)
    check("check-refuses-%s" % label, (wanted, ""), (code, out))
    check_has("check-refuses-%s-says-why" % label, err, words)
    check("check-refuses-%s-changes-nothing" % label, [], calls())

# ---- what it asks nmcli to change ------------------------------------------------------------------------------------------------
start()
empty_log()
code, out, err = run("set", "Wired connection 1", "--ipv4", "manual", "--address", "192.168.1.10/24", "--gateway", "192.168.1.1", "--dns", "1.1.1.1,8.8.8.8")
check("set-manual-exit", (0, ""), (code, err))
check("set-manual-says-so", "Wired connection 1: Saved and in use.", out)
check("set-manual-asks-nmcli-for-exactly-this", [
    "nmcli|connection|modify|%s|ipv4.method|manual|ipv4.addresses|192.168.1.10/24|ipv4.gateway|192.168.1.1|ipv4.dns|1.1.1.1,8.8.8.8|ipv4.ignore-auto-dns|no" % U_WIRED,
    "nmcli|--wait|30|connection|up|%s" % U_WIRED], calls())
saved = connection("Wired connection 1")
check("set-manual-is-saved", ("manual", ["192.168.1.10/24"], "192.168.1.1", ["1.1.1.1", "8.8.8.8"]), (saved["ipv4"]["method"], saved["ipv4"]["addresses"], saved["ipv4"]["gateway"], saved["ipv4"]["dns"]))
check("set-manual-is-in-use-with-the-new-address", ["192.168.1.10/24"], [d for d in state()["devices"] if d["name"] == "enp3s0"][0]["ip4"])
check("set-manual-leaves-ipv6-alone", ("auto", []), (saved["ipv6"]["method"], saved["ipv6"]["addresses"]))
data = json.loads(run("show", "Wired connection 1", "--json")[1])
check("set-manual-is-read-back", ("manual", "192.168.1.10/24", "192.168.1.1", ["1.1.1.1", "8.8.8.8"]), (data["ipv4"]["mode"], data["ipv4"]["address"], data["ipv4"]["gateway"], data["ipv4"]["dns"]))

empty_log()
code, out, err = run("set", "Wired connection 1", "--ipv4", "auto")
check("set-back-to-auto-exit", (0, ""), (code, err))
check("set-back-to-auto-clears-what-was-set", ["nmcli|connection|modify|%s|ipv4.method|auto|ipv4.addresses||ipv4.gateway||ipv4.dns||ipv4.ignore-auto-dns|no" % U_WIRED,
                                                "nmcli|--wait|30|connection|up|%s" % U_WIRED], calls())
saved = connection("Wired connection 1")
check("set-back-to-auto-is-saved", ("auto", [], "", []), (saved["ipv4"]["method"], saved["ipv4"]["addresses"], saved["ipv4"]["gateway"], saved["ipv4"]["dns"]))

empty_log()
code, out, err = run("set", U_WIRED, "--ipv4", "auto-dns", "--dns", "9.9.9.9,1.1.1.1")
check("set-auto-dns-exit", (0, ""), (code, err))
check("set-auto-dns-asks", "nmcli|connection|modify|%s|ipv4.method|auto|ipv4.addresses||ipv4.gateway||ipv4.dns|9.9.9.9,1.1.1.1|ipv4.ignore-auto-dns|yes" % U_WIRED, calls()[0])
check("set-auto-dns-is-read-back-as-auto-dns", ("auto-dns", ["9.9.9.9", "1.1.1.1"]), (json.loads(run("show", U_WIRED, "--json")[1])["ipv4"]["mode"], json.loads(run("show", U_WIRED, "--json")[1])["ipv4"]["dns"]))

empty_log()
code, out, err = run("set", "Wired connection 1", "--ipv6", "manual", "--address6", "2001:db8::10/64", "--gateway6", "fe80::1", "--dns6", "2606:4700:4700::1111")
check("set-ipv6-manual-exit", (0, ""), (code, err))
check("set-ipv6-manual-asks", "nmcli|connection|modify|%s|ipv6.method|manual|ipv6.addresses|2001:db8::10/64|ipv6.gateway|fe80::1|ipv6.dns|2606:4700:4700::1111|ipv6.ignore-auto-dns|no" % U_WIRED, calls()[0])
check("set-ipv6-manual-leaves-ipv4-alone", ("auto", [], ""), (connection("Wired connection 1")["ipv4"]["method"], connection("Wired connection 1")["ipv4"]["addresses"], connection("Wired connection 1")["ipv4"]["gateway"]))
empty_log()
code, out, err = run("set", "Wired connection 1", "--ipv6", "off")
check("set-ipv6-off-asks-for-disabled", "nmcli|connection|modify|%s|ipv6.method|disabled|ipv6.addresses||ipv6.gateway||ipv6.dns||ipv6.ignore-auto-dns|no" % U_WIRED, calls()[0])
check("set-ipv6-off-is-read-back-as-off", "off", json.loads(run("show", U_WIRED, "--json")[1])["ipv6"]["mode"])
empty_log()
code, out, err = run("set", "Wired connection 1", "--ipv6", "auto")
check("set-ipv6-auto-asks", "nmcli|connection|modify|%s|ipv6.method|auto|ipv6.addresses||ipv6.gateway||ipv6.dns||ipv6.ignore-auto-dns|no" % U_WIRED, calls()[0])
empty_log()
code, out, err = run("set", "Wired connection 1", "--ipv4", "manual", "--address", "192.168.1.11/24", "--ipv6", "off")
check("set-both-families-in-one-change", 2, len(calls()) if code == 0 else -1)
check("set-both-families-is-one-modify", 1, len([c for c in calls() if "|modify|" in c]))
check("set-both-families-names-both", True, "ipv4.method|manual" in calls()[0] and "ipv6.method|disabled" in calls()[0])

# a connection that is not in use is saved, and not started
start()
empty_log()
code, out, err = run("set", "Office", "--ipv4", "manual", "--address", "10.0.0.7/24", "--gateway", "10.0.0.1")
check("set-not-in-use-exit", (0, ""), (code, err))
check("set-not-in-use-says-so", "Office: Saved. It is used the next time this connection is used.", out)
check("set-not-in-use-is-not-started", ["nmcli|connection|modify|%s|ipv4.method|manual|ipv4.addresses|10.0.0.7/24|ipv4.gateway|10.0.0.1|ipv4.dns||ipv4.ignore-auto-dns|no" % U_OFFICE], calls())
empty_log()
code, out, err = run("set", "Wired connection 1", "--ipv4", "manual", "--address", "192.168.1.12/24", "--no-apply")
check("set-no-apply-says-saved", ("Wired connection 1: Saved.", 1), (out, len(calls())))
check("set-no-apply-only-modifies", True, "|modify|" in calls()[0])
# a wifi connection
empty_log()
code, out, err = run("set", "HomeWiFi", "--ipv4", "manual", "--address", "192.168.1.31/24", "--gateway", "192.168.1.1", "--dns", "192.168.1.1")
check("set-a-wifi-connection", (0, ""), (code, err))
check("set-a-wifi-connection-asks-for-its-id", True, ("modify|%s|" % U_WIFI) in calls()[0] and ("up|%s" % U_WIFI) in calls()[1])

# what is refused changes nothing, and nothing is asked of nmcli but looking
for label, args, code_wanted in (
        ("a-bad-address", ["Office", "--ipv4", "manual", "--address", "999.1.1.1/24"], 2),
        ("a-name-that-is-not-there", ["Nothing", "--ipv4", "auto"], 1),
        ("a-vpn", ["Work VPN", "--ipv4", "auto"], 1),
        ("nothing-to-change", ["Office"], 2),
        ("no-name", ["--ipv4", "auto"], 2),
        ("two-names", ["Office", "HomeWiFi", "--ipv4", "auto"], 2),
        ("an-option-of-add-wired", ["Office", "--ipv4", "auto", "--device", "enp3s0"], 2)):
    start()
    empty_log()
    code, out, err = run("set", *args)
    check("set-refuses-%s" % label, (code_wanted, ""), (code, out))
    check("set-refuses-%s-and-changes-nothing" % label, [], calls())

# nmcli refuses, or the service goes away
start()
code, out, err = run("set", "Office", "--ipv4", "auto", FAKE_NM_FAIL="modify")
check("set-nmcli-refuses-exit", (1, ""), (code, out))
check_has("set-nmcli-refuses-says-why", err, "it was made to fail by the test")
check("set-nmcli-refuses-keeps-the-old-settings", "manual", connection("Office")["ipv4"]["method"])
code, out, err = run("set", "Wired connection 1", "--ipv4", "auto", FAKE_NM_FAIL="up")
check("set-the-connection-cannot-be-started-exit", (1, ""), (code, out))
check_has("set-the-connection-cannot-be-started-says-why", err, "it was made to fail by the test")
code, out, err = run("set", "Office", "--ipv4", "auto", FAKE_NM_DOWN="1")
check("set-service-down-exit", (3, ""), (code, out))

# ---- a new cable connection ------------------------------------------------------------------------------------------------------
start()
empty_log()
code, out, err = run("add-wired", "Lab", "--device", "enp3s0", "--ipv4", "manual", "--address", "172.16.0.9/16", "--gateway", "172.16.0.1", "--dns", "172.16.0.2")
check("add-wired-exit", (0, ""), (code, err))
check("add-wired-says-in-use", "Lab: Saved and in use.", out)
adds = [c for c in calls() if "|add|" in c]
check("add-wired-asks-nmcli-for-exactly-this", ["nmcli|connection|add|type|ethernet|con-name|Lab|ifname|enp3s0|connection.autoconnect|yes|ipv4.method|manual|ipv4.addresses|172.16.0.9/16|ipv4.gateway|172.16.0.1|ipv4.dns|172.16.0.2|ipv4.ignore-auto-dns|no"], adds)
lab = connection("Lab")
check("add-wired-is-saved", ("802-3-ethernet", "enp3s0", "manual", ["172.16.0.9/16"]), (lab["type"], lab["interface-name"], lab["ipv4"]["method"], lab["ipv4"]["addresses"]))
check("add-wired-is-started-with-its-id", True, any(("|up|%s" % lab["uuid"]) in c for c in calls()))
check("add-wired-takes-the-place-of-the-connection-in-use", (True, False), (lab["active"], connection("Wired connection 1")["active"]))

start()
empty_log()
code, out, err = run("add-wired", "Any cable")
check("add-wired-for-any-device-exit", (0, ""), (code, err))
check("add-wired-for-any-device-asks-for-any-interface", ["nmcli|connection|add|type|ethernet|con-name|Any cable|ifname|*|connection.autoconnect|yes|ipv4.method|auto|ipv4.addresses||ipv4.gateway||ipv4.dns||ipv4.ignore-auto-dns|no"], [c for c in calls() if "|add|" in c])
check("add-wired-without-settings-is-automatic", "auto", connection("Any cable")["ipv4"]["method"])
check("add-wired-for-any-device-has-no-device-bound", "", connection("Any cable")["interface-name"])
start()
code, out, err = run("add-wired", "বাসা", "--ipv4", "auto-dns", "--dns", "9.9.9.9")
check("add-wired-a-name-in-bengali", (0, ""), (code, err))
check("add-wired-a-name-in-bengali-is-saved", "auto", connection("বাসা")["ipv4"]["method"])
start()
code, out, err = run("add-wired", "Lab", "--no-apply", "--device", "enp3s0")
check("add-wired-no-apply", ("Lab: Saved. It is used when a cable is plugged in.", [], True), (out, [c for c in calls() if "|up|" in c], "|add|" in "".join(calls())))
state_c = start()
state_c["devices"][0].update(carrier="off", state="unavailable", connection="")
state_c["connections"][0].update(active=False, device="")
with open(STATE, "w") as handle:
    json.dump(state_c, handle)
empty_log()
code, out, err = run("add-wired", "Lab", "--device", "enp3s0")
check("add-wired-when-no-cable-is-plugged-in", ("Lab: Saved. It is used when a cable is plugged in.", []), (out, [c for c in calls() if "|up|" in c]))
state_d = start()
state_d["devices"][0].update(carrier="off", state="unavailable", connection="")
state_d["connections"][0].update(active=False, device="")
with open(STATE, "w") as handle:
    json.dump(state_d, handle)
code, out, err = run("add-wired", "Anywhere")
check("add-wired-for-any-device-with-no-cable-says-it-is-not-in-use", True, out.startswith("Anywhere: Saved. It is not in use yet"))

for label, args, words, wanted in (
        ("a-name-already-saved", ["Office"], "saved already", 1),
        ("an-empty-name", [""], "has to start with a letter", 2),
        ("a-name-with-a-leading-dash", ["-rf"], "is not an option", 2),
        ("a-name-with-a-leading-space", [" lab"], "has to start with a letter", 2),
        ("a-name-with-a-newline", ["a\nb"], "has to start with a letter", 2),
        ("a-name-with-a-colon", ["a:b"], "has to start with a letter", 2),
        ("a-name-with-a-semicolon", ["a;b"], "has to start with a letter", 2),
        ("a-name-with-a-quote", ["a'b"], "has to start with a letter", 2),
        ("a-name-with-a-control-sign", ["a\x07b"], "has to start with a letter", 2),
        ("a-name-of-65-signs", ["a" * 65], "has to start with a letter", 2),
        ("no-name", [], "takes the name for the new connection", 2),
        ("two-names", ["a", "b"], "takes the name for the new connection", 2),
        ("a-device-that-is-not-there", ["Lab", "--device", "eth9"], "is not a cable device of this computer (enp3s0)", 2),
        ("the-wifi-device", ["Lab", "--device", "wlp2s0"], "is not a cable device of this computer", 2),
        ("a-device-with-a-bad-name", ["Lab", "--device", "a;b"], "is not a cable device of this computer", 2),
        ("a-device-with-a-leading-dash", ["Lab", "--device", "-x"], "is not a cable device of this computer", 2),
        ("a-bad-address", ["Lab", "--ipv4", "manual", "--address", "1.2.3.4/40"], "from 1 to 32", 2)):
    start()
    empty_log()
    code, out, err = run("add-wired", *args)
    check("add-wired-refuses-%s" % label, (wanted, ""), (code, out))
    check_has("add-wired-refuses-%s-says-why" % label, err, words)
    check("add-wired-refuses-%s-and-adds-nothing" % label, [], [c for c in calls() if "|add|" in c])
start()
check("add-wired-a-name-of-64-signs", 0, run("add-wired", "a" * 64, "--no-apply")[0])
check("add-wired-a-name-with-dots-brackets-and-dashes", 0, run("add-wired", "Lab (2nd floor) v1.2-b_3", "--no-apply")[0])
check("add-wired-a-name-with-a-joiner-of-the-bengali-script", 0, run("add-wired", "র\u200d্যাব", "--no-apply")[0])
check("add-wired-the-joiner-is-kept-when-the-name-is-read-back", True, any(c["name"] == "র\u200d্যাব" for c in json.loads(run("list", "--json")[1])["connections"]))
code, out, err = run("add-wired", "Lab", FAKE_NM_FAIL="add")
check("add-wired-nmcli-refuses", (1, ""), (code, out))
code, out, err = run("add-wired", "Lab", FAKE_NM_DOWN="1")
check("add-wired-service-down", (3, ""), (code, out))

# ---- connect, disconnect, forget -------------------------------------------------------------------------------------------------
start()
empty_log()
code, out, err = run("up", "Office")
check("up-exit", (0, "Office: connected."), (code, out))
check("up-asks-nmcli-with-the-id", ["nmcli|--wait|45|connection|up|%s" % U_OFFICE], calls())
check("up-the-other-connection-of-the-device-is-not-in-use-any-more", (True, False), (connection("Office")["active"], connection("Wired connection 1")["active"]))
code, out, err = run("up", "Office", FAKE_NM_FAIL="up")
check("up-nmcli-refuses", (1, ""), (code, out))
check_has("up-nmcli-refuses-says-why", err, "it was made to fail by the test")
code, out, err = run("up", "Work VPN")
check("up-a-vpn-is-not-ours", (1, ""), (code, out))
start()
state_e = state()
state_e["devices"][0].update(carrier="off")
with open(STATE, "w") as handle:
    json.dump(state_e, handle)
code, out, err = run("up", "Office")
check("up-with-no-cable-says-why", (1, ""), (code, out))
check_has("up-with-no-cable-says-the-words-of-nmcli", err, "no cable")
start()
empty_log()
code, out, err = run("down", "Wired connection 1")
check("down-exit", (0, "Wired connection 1: disconnected."), (code, out))
check("down-asks-nmcli-with-the-id", ["nmcli|connection|down|%s" % U_WIRED], calls())
empty_log()
code, out, err = run("down", "Office")
check("down-a-connection-that-is-not-in-use-is-left-alone", ("Office: was not connected.", []), (out, calls()))
start()
code, out, err = run("down", "Wired connection 1", FAKE_NM_FAIL="down")
check("down-nmcli-refuses", (1, True), (code, connection("Wired connection 1")["active"]))
start()
empty_log()
code, out, err = run("forget", "Office")
check("forget-exit", (0, "Office: taken away."), (code, out))
check("forget-asks-nmcli-with-the-id", ["nmcli|connection|delete|%s" % U_OFFICE], calls())
check("forget-it-is-gone", [], [c for c in state()["connections"] if c["name"] == "Office"])
code, out, err = run("forget", "Office")
check("forget-twice-is-not-found", (1, ""), (code, out))
code, out, err = run("forget", "Work VPN")
check("forget-a-vpn-is-not-ours", (1, ""), (code, out))
check("forget-a-vpn-leaves-it", 1, len([c for c in state()["connections"] if c["name"] == "Work VPN"]))
code, out, err = run("forget", "Wired connection 1", FAKE_NM_FAIL="delete")
check("forget-nmcli-refuses", 1, code)
for word in ("up", "down", "forget"):
    check("%s-needs-a-name" % word, 2, run(word)[0])
    check("%s-takes-no-options" % word, 2, run(word, "Office", "--json")[0])

# ---- how it is called ------------------------------------------------------------------------------------------------------------
code, out, err = run("--help")
check("help-exit", 0, code)
check_has("help-names-the-commands", out, "personal-os-network list", "add-wired", "forget", "--ipv4 auto-dns")
check("no-words-says-how", (2, "personal-os-network - the cable"), (run()[0], run()[1][:31]))
code, out, err = run("explode")
check("an-unknown-command-exit", (2, ""), (code, out))
check_has("an-unknown-command-says-so", err, "'explode' is not a command")
check("list-takes-nothing-more", 2, run("list", "Office")[0])
check("list-takes-no-address-options", 2, run("list", "--ipv4", "auto")[0])
check("check-takes-no-name", 2, run("check", "Office", "--ipv4", "auto")[0])

# ---- what nmcli may say: nothing that is believed -----------------------------------------------------------------------------------
state_f = start()
state_f["connections"].append({"name": "Odd: name\\ with \x1b[31mcolour\x07", "uuid": "77777777-7777-4777-8777-777777777777", "type": "802-3-ethernet", "device": "",
                               "active": False, "autoconnect": "yes", "interface-name": "", "ipv4": family(), "ipv6": family()})
state_f["connections"].append({"name": "Bad id", "uuid": "not-an-id; reboot", "type": "802-3-ethernet", "device": "", "active": False,
                               "autoconnect": "yes", "interface-name": "", "ipv4": family(), "ipv6": family()})
state_f["connections"].append({"name": "x" * 300, "uuid": "88888888-8888-4888-8888-888888888888", "type": "802-3-ethernet", "device": "bad device name",
                               "active": True, "autoconnect": "yes", "interface-name": "", "ipv4": family(), "ipv6": family()})
with open(STATE, "w") as handle:
    json.dump(state_f, handle)
code, out, err = run("list", "--json")
data = json.loads(out)
names = [c["name"] for c in data["connections"]]
check("odd-names-colons-and-backslashes-are-read-right", True, any(name.startswith("Odd: name\\ with ") for name in names))
check("odd-names-have-no-control-signs", True, all(all(ord(sign) >= 32 for sign in name) for name in names))
check("odd-names-are-cut", True, all(len(name) <= 80 for name in names))
check("an-id-that-is-no-id-is-left-out", False, "Bad id" in names)
check("a-device-name-that-is-no-name-is-not-kept", True, all(c["device"] == "" or len(c["device"]) <= 15 for c in data["connections"]))
check("odd-names-the-words-have-no-control-signs", True, all(ord(sign) >= 32 or sign == "\n" for sign in run("list")[1]))
state_g = start()
state_g["connections"] = [dict(state_g["connections"][0], uuid="%08d-0000-4000-8000-%012d" % (n, n), name="c%d" % n) for n in range(1, 400)]
with open(STATE, "w") as handle:
    json.dump(state_g, handle)
check("the-number-of-connections-has-a-limit", 200, len(json.loads(run("list", "--json")[1])["connections"]))
state_h = start()
state_h["devices"] = [dict(state_h["devices"][0], name="eth%d" % n) for n in range(60)]
with open(STATE, "w") as handle:
    json.dump(state_h, handle)
check("the-number-of-devices-has-a-limit", 32, len(json.loads(run("list", "--json")[1])["devices"]))
state_i = start()
state_i["devices"][0]["name"] = "enp3s0;reboot"
with open(STATE, "w") as handle:
    json.dump(state_i, handle)
check("a-device-with-a-bad-name-is-left-out", ["wlp2s0"], [d["device"] for d in json.loads(run("list", "--json")[1])["devices"]])

shutil.rmtree(TMP, ignore_errors=True)
