#!/usr/bin/env python3
"""Tests of the installer's disk step (image/config/includes.chroot/usr/lib/calamares/modules/personal-os-disk/main.py).

They run without a disk, without root and without the installer: the layout is plain arithmetic, and the
step itself is run against a made-up computer (a fake lsblk and fake tools, a fake shared store).
Output: one line per check ("ok NAME" or "FAIL NAME: why"), then "N checks, M failed". Exit status 1 when any failed.
"""
import importlib.util
import json
import os
import sys
import tempfile
import types
from unittest import mock

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
STEP = os.path.join(HERE, "..", "config", "includes.chroot", "usr", "lib", "calamares", "modules",
                    "personal-os-disk", "main.py")

MIB, GIB = 1 << 20, 1 << 30
FAILED = []
COUNT = [0]


def check(name, ok, why=""):
    COUNT[0] += 1
    if ok:
        print("ok", name)
    else:
        FAILED.append(name)
        print("FAIL %s: %s" % (name, why))


def same(name, got, want):
    check(name, got == want, "wanted %r, got %r" % (want, got))


# ---- the made-up installer: a shared store and a log -------------------------------------------------
class Store:
    def __init__(self, **values):
        self.values = dict(values)

    def value(self, key):
        return self.values.get(key)

    def insert(self, key, value):
        self.values[key] = value

    def contains(self, key):
        return key in self.values


def fake_installer(store):
    module = types.ModuleType("libcalamares")
    module.globalstorage = store
    module.messages = []
    module.progress = []
    module.utils = types.SimpleNamespace(debug=lambda t: module.messages.append(("debug", t)),
                                         warning=lambda t: module.messages.append(("warning", t)),
                                         error=lambda t: module.messages.append(("error", t)))
    module.job = types.SimpleNamespace(setprogress=module.progress.append)
    return module


def load(fake=None):
    if fake is not None:
        sys.modules["libcalamares"] = fake
    else:
        sys.modules.pop("libcalamares", None)
    spec = importlib.util.spec_from_file_location("personal_os_disk_step", STEP)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ds = load()


# ---- a made-up computer ---------------------------------------------------------------------------
class Done:
    def __init__(self, code=0, out="", err=""):
        self.returncode, self.stdout, self.stderr = code, out, err


class Computer:
    """lsblk, sfdisk, mkfs... as far as the step uses them. One disk (sda); others can be added."""

    def __init__(self, size=24 * GIB, mounted=(), live=False, sector=512, extra=()):
        self.size, self.sector, self.live = size, sector, live
        self.disks = {"sda": {"size": size, "children": []}}
        self.mounted = list(mounted)            # [(device, mountpoint)]
        self.table = None
        self.commands = []
        self.formatted = {}
        self.extra = list(extra)
        self.fail = {}                          # program -> exit status to answer with

    def blocks(self):
        devices = []
        for name, disk in sorted(self.disks.items()):
            children = [{"name": c["name"], "kname": c["name"], "path": "/dev/" + c["name"], "type": "part",
                         "size": c["size"], "partn": c["partn"], "fstype": c.get("fs"), "label": None,
                         "mountpoints": [m for d, m in self.mounted if d == "/dev/" + c["name"]] or [None]}
                        for c in disk["children"]]
            devices.append({"name": name, "kname": name, "path": "/dev/" + name, "type": "disk", "size": disk["size"],
                            "ro": False, "rm": False, "hotplug": False, "tran": "sata", "vendor": "ATA",
                            "model": "Test Disk", "log-sec": self.sector, "mountpoints": [None], "children": children})
        devices += self.extra
        return {"blockdevices": devices}

    def run(self, command, input=None, capture_output=True, text=True, timeout=None):
        self.commands.append(list(command))
        program = command[0]
        if self.fail.get(program):
            return Done(self.fail[program], "", "%s: made-up failure" % program)
        if program == "lsblk" and "-J" in command:
            return Done(0, json.dumps(self.blocks()))
        if program == "lsblk":
            return Done(0, "11111111-2222-3333-4444-%012d\n" % len(self.commands))
        if program == "umount":
            self.mounted = [(d, m) for d, m in self.mounted if m != command[1]]
        elif program == "swapoff":
            self.mounted = [(d, m) for d, m in self.mounted if d != command[1]]
        elif program == "sfdisk":
            self.table = input
            rows = [line for line in input.splitlines() if line.startswith("start=")]
            self.disks["sda"]["children"] = [{"name": "sda%d" % n, "size": int(r.split("size=")[1].split(",")[0]) * self.sector,
                                              "partn": n} for n, r in enumerate(rows, 1)]
        elif program.startswith("mkfs"):
            self.formatted[command[-1]] = command
            for child in self.disks["sda"]["children"]:
                if "/dev/" + child["name"] == command[-1]:
                    child["fs"] = "vfat" if program == "mkfs.fat" else "ext4"
        elif program == "blkid":
            return Done(0, "UUID-OF-%s\n" % command[-1].split("/")[-1])
        return Done(0)

    def changed_the_disk(self):
        return any(c[0] in ("wipefs", "sfdisk") or c[0].startswith("mkfs") for c in self.commands)


def run_step(computer, choice, firmware="efi"):
    fake = fake_installer(Store())
    step = load(fake)
    with tempfile.TemporaryDirectory() as folder:
        step.CHOICE_FILE = os.path.join(folder, "choice.ini")
        if choice is not None:
            with open(step.CHOICE_FILE, "w", encoding="utf-8") as handle:
                handle.write(choice)
        with mock.patch("subprocess.run", computer.run), mock.patch("time.sleep", lambda s: None), \
             mock.patch.object(step.os.path, "exists", lambda p: True), \
             mock.patch.object(step, "firmware_type", lambda: firmware):
            result = step.run()
    return result, fake


def choice(device="/dev/sda", system=16, second=False, size=24 * GIB):
    """the file the page writes (Qt's settings form): the disk, the size the page showed for it, drive C and D"""
    return "[drives]\ndevice=%s\ndiskSize=%d\nsecondDrive=%s\nsystemGiB=%d\n" % (device, size, "true" if second else "false", system)


# ---- 1. the disks that are offered ----------------------------------------------------------------
disks = ds.list_disks(ds.SAMPLE)
same("disks-order", [d["path"] for d in disks], ["/dev/nvme0n1", "/dev/sda", "/dev/sdb"])
same("disks-ok", [d["ok"] for d in disks], [True, True, False])
check("disks-live-stick-refused", "installer is running" in disks[2]["why"], disks[2]["why"])
check("disks-vendor-ata-dropped", disks[1]["model"] == "Samsung SSD 860 EVO 500GB", disks[1]["model"])
same("disks-parts-listed", [p["fs"] for p in disks[1]["parts"]], ["vfat", "ntfs"])
check("disks-usb-is-removable", disks[2]["removable"] and not disks[0]["removable"])


def block(name, size=100 * GIB, kind="disk", **more):
    node = {"name": name, "kname": name, "path": "/dev/" + name, "type": kind, "size": size, "log-sec": 512,
            "mountpoints": [None]}
    node.update(more)
    return node


odd = {"blockdevices": [block("zram0"), block("loop0", kind="loop"), block("sr0", kind="rom"), block("dm-0", kind="lvm"),
                        block("sdc", 0), block("sdd", 4 * GIB), block("sde", ro=True), block("vda"),
                        block("sdf", mountpoints=[None], children=[block("sdf1", 5 * GIB, "part",
                                                                         mountpoints=["/run/live/medium"])])]}
odd_disks = {d["path"]: d for d in ds.list_disks(odd)}
same("disks-only-real-ones", sorted(odd_disks), ["/dev/sdd", "/dev/sde", "/dev/sdf", "/dev/vda"])
check("disks-small", not odd_disks["/dev/sdd"]["ok"] and "too small" in odd_disks["/dev/sdd"]["why"])
check("disks-read-only", not odd_disks["/dev/sde"]["ok"] and "read-only" in odd_disks["/dev/sde"]["why"])
check("disks-live-by-partition", not odd_disks["/dev/sdf"]["ok"], "a partition mounted at /run/live/medium")
check("disks-plain-one-ok", odd_disks["/dev/vda"]["ok"] and odd_disks["/dev/vda"]["why"] == "")
hostile = {"blockdevices": [block("sda", model='x"; evil(); //  <b>', vendor="‮")]}
check("disks-hostile-name-cleaned", all(c not in ds.list_disks(hostile)[0]["model"] for c in '"<>; ‮'),
      ds.list_disks(hostile)[0]["model"])

# ---- 2. the room and the layout ---------------------------------------------------------------------
same("limits-24gib", ds.limits("efi", 24 * GIB, 512),
     {"room": 23, "min": 16, "max": 21, "split": True, "system": 16, "second": False})
same("limits-120gb", ds.limits("efi", 120_000_000_000, 512),
     {"room": 111, "min": 16, "max": 109, "split": True, "system": 45, "second": True})
same("limits-500gb", ds.limits("bios", 512_110_190_592, 512)["system"], 190)
check("limits-too-small-for-two", ds.limits("efi", 18 * GIB, 512)["split"] is False)
check("limits-no-nonsense", all(ds.limits(fw, size, 512)["min"] <= ds.limits(fw, size, 512)["system"]
                                 <= ds.limits(fw, size, 512)["max"]
                                 for fw in ("efi", "bios") for size in (19 * GIB, 24 * GIB, 64 * GIB, 2000 * GIB)))


def invariants(name, layout, disk_bytes):
    sector = layout["sector"]
    parts = layout["partitions"]
    ends = [p["start"] + p["size"] for p in parts]
    check(name + "-aligned", all(p["start"] * sector % MIB == 0 and p["size"] * sector % MIB == 0 for p in parts))
    check(name + "-in-order", all(parts[i]["start"] + parts[i]["size"] <= parts[i + 1]["start"] for i in range(len(parts) - 1)))
    check(name + "-starts-at-one-mib", parts[0]["start"] * sector == MIB)
    check(name + "-keeps-the-end-free", ends[-1] * sector <= disk_bytes - MIB, "ends at %d of %d" % (ends[-1] * sector, disk_bytes))
    check(name + "-wastes-nothing", disk_bytes - ends[-1] * sector < 2 * MIB, "%d bytes left over" % (disk_bytes - ends[-1] * sector))


for fw, sector, size, second, c_gib in (("efi", 512, 24 * GIB, False, 16), ("efi", 512, 24 * GIB, True, 16),
                                         ("bios", 512, 24 * GIB, True, 16), ("bios", 512, 24 * GIB, False, 16),
                                         ("efi", 4096, 1_000_204_886_016, True, 200), ("bios", 512, 4_000_787_030_016, True, 100),
                                         ("efi", 512, 512_110_190_592, True, 190)):
    layout = ds.plan(fw, size, sector, c_gib, second)
    invariants("plan-%s-%d-%s-%d" % (fw, size // GIB, "two" if second else "one", sector), layout, size)

efi_two = ds.plan("efi", 24 * GIB, 512, 16, True)
same("plan-efi-roles", [p["role"] for p in efi_two["partitions"]], ["boot", "system", "files"])
same("plan-efi-mounts", [p["mount"] for p in efi_two["partitions"]], ["/boot/efi", "/", "/home"])
same("plan-efi-table", efi_two["table"], "gpt")
same("plan-efi-boot-size", efi_two["partitions"][0]["size"] * 512, 512 * MIB)
same("plan-c-size-exact", efi_two["partitions"][1]["size"] * 512, 16 * GIB)
check("plan-d-is-the-rest", efi_two["partitions"][2]["size"] * 512 == 24 * GIB - 514 * MIB - 16 * GIB,
      efi_two["partitions"][2]["size"] * 512)
efi_one = ds.plan("efi", 24 * GIB, 512, 99, False)
same("plan-one-drive-roles", [p["role"] for p in efi_one["partitions"]], ["boot", "system"])
check("plan-one-drive-ignores-the-size", efi_one["partitions"][1]["size"] * 512 > 20 * GIB)
bios = ds.plan("bios", 24 * GIB, 512, 16, True)
same("plan-bios-table", bios["table"], "dos")
same("plan-bios-roles", [p["role"] for p in bios["partitions"]], ["system", "files"])
check("plan-bios-bootable", bios["partitions"][0].get("bootable") is True and not bios["partitions"][1].get("bootable"))
big = ds.plan("bios", 4_000_787_030_016, 512, 100, True)
same("plan-bios-big-disk-is-gpt", big["table"], "gpt")
same("plan-bios-big-disk-roles", [p["role"] for p in big["partitions"]], ["gap", "system", "files"])
same("plan-bios-4k-disk-is-dos", ds.plan("bios", 4_000_787_030_016, 4096, 100, True)["table"], "dos")
for name, args, words in (("c-too-small", ("efi", 24 * GIB, 512, 8, True), "at least 16"),
                          ("no-room-for-d", ("efi", 24 * GIB, 512, 22, True), "not enough room"),
                          ("disk-too-small", ("efi", 10 * GIB, 512, 16, False), "too small"),
                          ("odd-sector", ("efi", 24 * GIB, 520, 16, False), "too small"),
                          ("unknown-firmware", ("arm", 24 * GIB, 512, 16, False), "start-up")):
    try:
        ds.plan(*args)
        check("plan-refuses-" + name, False, "no error")
    except ds.DiskError as problem:
        check("plan-refuses-" + name, words in problem.text, problem.text)

same("script-efi", ds.sfdisk_script(efi_two),
     "label: gpt\nunit: sectors\n\n"
     "start=2048, size=1048576, type=C12A7328-F81F-11D2-BA4B-00A0C93EC93B, name=\"Boot\"\n"
     "start=1050624, size=33554432, type=0FC63DAF-8483-4772-8E79-3D69D8477DE4, name=\"Personal OS\"\n"
     "start=34605056, size=15724544, type=0FC63DAF-8483-4772-8E79-3D69D8477DE4, name=\"Files\"\n")
same("script-bios", ds.sfdisk_script(bios),
     "label: dos\nunit: sectors\n\nstart=2048, size=33554432, type=83, bootable\nstart=33556480, size=16773120, type=83\n")
same("format-boot", ds.format_command(efi_two["partitions"][0], "/dev/sda1"), ["mkfs.fat", "-F", "32", "-n", "EFI", "/dev/sda1"])
same("format-system", ds.format_command(efi_two["partitions"][1], "/dev/sda2"), ["mkfs.ext4", "-F", "-q", "-L", "Personal OS", "/dev/sda2"])
same("format-files", ds.format_command(efi_two["partitions"][2], "/dev/sda3"),
     ["mkfs.ext4", "-F", "-q", "-m", "1", "-L", "Files", "/dev/sda3"])

# ---- 3. what the later steps read -----------------------------------------------------------------------
devices = {"boot": "/dev/sda1", "system": "/dev/sda2", "files": "/dev/sda3"}
entries, loader = ds.store_entries(efi_two, devices, {r: "uuid-" + r for r in devices}, {r: "pu-" + r for r in devices}, "/dev/sda", "efi")
same("entries-mounts", [e["mountPoint"] for e in entries], ["/boot/efi", "/", "/home"])
same("entries-file-systems", [e["fs"] for e in entries], ["fat32", "ext4", "ext4"])
same("entries-ids", [e["uuid"] for e in entries], ["uuid-boot", "uuid-system", "uuid-files"])
check("entries-have-every-key", all(set(e) >= {"device", "partlabel", "partuuid", "mountPoint", "fsName", "fs", "parttype",
                                                "partattrs", "features", "uuid", "claimed"} for e in entries))
check("entries-claimed-and-plain", all(e["claimed"] is True and "luksMapperName" not in e for e in entries))
same("loader-efi-is-the-boot-partition", loader, {"installPath": "/dev/sda1"})
entries2, loader2 = ds.store_entries(big, {"system": "/dev/sda2", "files": "/dev/sda3"}, {"system": "u1", "files": "u2"}, {}, "/dev/sda", "bios")
same("loader-bios-is-the-disk", loader2, {"installPath": "/dev/sda"})
same("entries-gap-left-out", [e["device"] for e in entries2], ["/dev/sda2", "/dev/sda3"])

# ---- 4. the data file of the page -------------------------------------------------------------------------
text = ds.qml_data(disks, "efi")
check("qml-starts-right", text.startswith("import QtQuick\n\nQtObject {\n"))
body = text.split("property var disks: ", 1)[1].rsplit("\n}", 1)[0]
parsed = json.loads(body)
same("qml-disks-are-json", [d["path"] for d in parsed], ["/dev/nvme0n1", "/dev/sda", "/dev/sdb"])
check("qml-limits-only-for-usable", "room" in parsed[0] and "room" not in parsed[2])
check("qml-ascii-only", text.isascii())
hostile_data = json.loads(ds.qml_data(ds.list_disks(hostile), "efi").split("property var disks: ", 1)[1].rsplit("\n}", 1)[0])
check("qml-hostile-name-cleaned", all(c not in hostile_data[0]["name"] + hostile_data[0]["model"] for c in '"<>;\u2028'),
      hostile_data[0]["name"])

# ---- 5. the step, on a made-up computer ---------------------------------------------------------------------
pc = Computer()
result, fake = run_step(pc, choice(second=True))
same("run-works", result, None)
programs = [c[0] for c in pc.commands]
check("run-order", programs.index("wipefs") < programs.index("sfdisk") < programs.index("mkfs.fat") < programs.index("mkfs.ext4"),
      " ".join(programs))
check("run-script-sent", pc.table == ds.sfdisk_script(ds.plan("efi", 24 * GIB, 512, 16, True)), pc.table)
check("run-formats-all-three", sorted(pc.formatted) == ["/dev/sda1", "/dev/sda2", "/dev/sda3"], str(sorted(pc.formatted)))
store = fake.globalstorage
same("run-store-firmware", store.value("firmwareType"), "efi")
same("run-store-efi-mount", store.value("efiSystemPartition"), "/boot/efi")
same("run-store-mounts", [p["mountPoint"] for p in store.value("partitions")], ["/boot/efi", "/", "/home"])
same("run-store-devices", [p["device"] for p in store.value("partitions")], ["/dev/sda1", "/dev/sda2", "/dev/sda3"])
check("run-store-ids-read-back", all(p["uuid"].startswith("UUID-OF-sda") for p in store.value("partitions")))
same("run-store-loader", store.value("bootLoader"), {"installPath": "/dev/sda1"})
check("run-progress-ends-at-one", fake.progress[-1] == 1.0 and fake.progress == sorted(fake.progress), str(fake.progress))

pc = Computer(mounted=[("/dev/sda1", "/media/user/OS"), ("/dev/sda2", "[SWAP]")])
pc.disks["sda"]["children"] = [{"name": "sda1", "size": GIB, "partn": 1, "fs": "ntfs"}, {"name": "sda2", "size": GIB, "partn": 2}]
result, _ = run_step(pc, choice())
same("run-lets-go-first", result, None)
check("run-unmounts-before-writing", [c[0] for c in pc.commands if c[0] in ("umount", "swapoff", "wipefs")][:3] ==
      ["swapoff", "umount", "wipefs"], str([c[0] for c in pc.commands]))

pc = Computer(size=30 * GIB, sector=4096)
result, fake = run_step(pc, choice(system=20, second=True, size=30 * GIB), firmware="bios")
same("run-bios-works", result, None)
check("run-bios-no-boot-partition", len(fake.globalstorage.value("partitions")) == 2 and pc.table.startswith("label: dos"), pc.table)
same("run-bios-store-loader", fake.globalstorage.value("bootLoader"), {"installPath": "/dev/sda"})
same("run-bios-store-firmware", fake.globalstorage.value("firmwareType"), "bios")

# refusals: none of them may touch the disk
live = Computer(extra=[block("sdb", 32 * GIB, children=[block("sdb1", 3 * GIB, "part", mountpoints=["/run/live/medium"])])])
for name, args in (("no-choice", None), ("incomplete", "[drives]\ndevice=/dev/sda\n"), ("garbage", "not a settings file\n"),
                   ("another-group", "[other]\ndevice=/dev/sda\ndiskSize=%d\nsystemGiB=16\n" % (24 * GIB)),
                   ("no-device", "[drives]\ndevice=\ndiskSize=%d\nsystemGiB=16\n" % (24 * GIB)),
                   ("not-a-number", "[drives]\ndevice=/dev/sda\ndiskSize=%d\nsystemGiB=big\n" % (24 * GIB)),
                   ("no-size", "[drives]\ndevice=/dev/sda\nsystemGiB=16\n"),
                   ("size-not-a-number", "[drives]\ndevice=/dev/sda\ndiskSize=big\nsystemGiB=16\n"),
                   ("size-empty", "[drives]\ndevice=/dev/sda\ndiskSize=\nsystemGiB=16\n"),
                   ("size-zero", choice(size=0)), ("size-negative", "[drives]\ndevice=/dev/sda\ndiskSize=-5\nsystemGiB=16\n"),
                   ("disk-is-another-size", choice(size=25 * GIB)), ("disk-is-a-little-smaller", choice(size=24 * GIB - 1)),
                   ("not-a-disk", choice("/dev/sdz")), ("a-partition", choice("/dev/sda1")),
                   ("not-a-path", choice("sda; rm -rf /")), ("live-stick", choice("/dev/sdb", size=32 * GIB)),
                   ("c-too-small", choice(system=4, second=True)), ("no-room-for-d", choice(system=23, second=True))):
    pc = Computer(extra=live.extra)
    result, fake = run_step(pc, args)
    check("refuses-" + name, isinstance(result, tuple) and len(result) == 2 and not pc.changed_the_disk()
          and fake.globalstorage.value("partitions") is None, "result %r, commands %r" % (result, [c[0] for c in pc.commands]))
check("refuses-live-stick-says-why", "installer is running" in run_step(Computer(extra=live.extra), choice("/dev/sdb", size=32 * GIB))[0][1])
result, _ = run_step(Computer(), choice(size=48 * GIB))
check("refuses-another-size-says-why", isinstance(result, tuple) and "not the disk you chose" in result[1] and "Nothing was changed" in result[1], repr(result))

for tool in ("sfdisk", "mkfs.ext4", "mkfs.fat"):
    pc = Computer()
    pc.fail[tool] = 1
    result, fake = run_step(pc, choice(second=True))
    check("fails-when-%s-fails" % tool, isinstance(result, tuple) and fake.globalstorage.value("partitions") is None, repr(result))
pc = Computer(mounted=[("/dev/sda1", "/media/stuck")])
pc.disks["sda"]["children"] = [{"name": "sda1", "size": GIB, "partn": 1}]
pc.run_orig = pc.run
pc.run = lambda command, **kw: (pc.commands.append(list(command)) or Done(0)) if command[0] == "umount" else pc.run_orig(command, **kw)
result, _ = run_step(pc, choice())
check("refuses-when-something-stays-mounted", isinstance(result, tuple) and "still in use" in result[1] and not pc.changed_the_disk(), repr(result))

# reading the page's file (Qt's settings form)
with tempfile.TemporaryDirectory() as folder:
    def read(text):
        path = os.path.join(folder, "c.ini")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        return ds.read_choice(path)
    same("choice-plain", read(choice("/dev/nvme0n1", 95, True, 256060514304)), ("/dev/nvme0n1", 95, True, 256060514304))
    same("choice-false", read(choice("/dev/sda", 40, False)), ("/dev/sda", 40, False, 24 * GIB))
    same("choice-quoted", read('[drives]\ndevice="/dev/sda"\ndiskSize="512110190592"\nsystemGiB="30"\nsecondDrive="true"\n'),
         ("/dev/sda", 30, True, 512110190592))
    same("choice-no-second-key", read("[drives]\ndevice=/dev/sda\ndiskSize=1000\nsystemGiB=30\n"), ("/dev/sda", 30, False, 1000))
    same("choice-extra-keys-and-groups", read("[General]\nx=1\n[drives]\nfuture=2\ndevice=/dev/sda\ndiskSize=7\nsystemGiB=30\n"),
         ("/dev/sda", 30, False, 7))
    same("choice-no-size", read("[drives]\ndevice=/dev/sda\nsystemGiB=30\n"), None)
    same("choice-size-with-point", read("[drives]\ndevice=/dev/sda\ndiskSize=5.12e+11\nsystemGiB=30\n"), None)
    same("choice-size-not-ascii-digits", read("[drives]\ndevice=/dev/sda\ndiskSize=\u0665\u0665\nsystemGiB=30\n"), None)
    same("choice-missing-file", ds.read_choice(os.path.join(folder, "nothing")), None)
    same("choice-empty-file", read(""), None)
    same("choice-binary-junk", read("\x00\x01\x02"), None)
    same("choice-duplicate-keys-ok", read("[drives]\ndevice=/dev/sda\ndevice=/dev/sdb\ndiskSize=9\nsystemGiB=30\n")[1], 30)

# the installer runs the file as a script called "__main__" with libcalamares in place: that must not act as the program
fake = fake_installer(Store())
source = open(STEP, encoding="utf-8").read()
with mock.patch.dict(sys.modules, {"libcalamares": fake, "libcalamares.utils": fake.utils}):
    try:
        scope = {"__name__": "__main__", "__file__": STEP}
        exec(compile(source, STEP, "exec"), scope)
        loaded = callable(scope.get("run")) and callable(scope.get("pretty_name"))
    except SystemExit as stop:
        loaded = "the file stopped the installer with SystemExit(%s)" % stop.code
check("loaded-the-way-the-installer-does", loaded is True, str(loaded))

# the launcher's way in
sample = os.popen("%s %s --qml --sample" % (sys.executable, STEP)).read()
check("command-line-qml", sample.startswith("import QtQuick") and "nvme0n1" in sample)
same("command-line-plan", json.loads(os.popen("%s %s --plan efi %d 512 16 1" % (sys.executable, STEP, 24 * GIB)).read().split("\nlabel:")[0])["table"], "gpt")

print("%d checks, %d failed" % (COUNT[0], len(FAILED)))
sys.exit(1 if FAILED else 0)
