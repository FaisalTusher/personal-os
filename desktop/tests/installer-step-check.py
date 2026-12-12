#!/usr/bin/env python3
"""installer-step-check.py - the installer's disk step against the real tools and Debian's real later steps.

Run inside Debian 13 with calamares, calamares-settings-debian, fdisk, dosfstools, e2fsprogs and util-linux
installed (desktop/tests/installer-check.sh does that). It needs no root and no real disk:

  A. the partition tables that the step writes are written with the real sfdisk onto plain files, read back
     with sfdisk, and the file systems are made at the partitions' places with the real mkfs tools;
  B. the entries that the step leaves in the installer's shared store are given to Debian's own "mount" and
     "fstab" steps (the real files, with a made-up installer around them), which must mount the right device
     at the right place and write the right /etc/fstab.

Output: PASS or FAIL lines, then a count; exit status 1 when anything failed.
"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import types

sys.dont_write_bytecode = True
STEP = sys.argv[1] if len(sys.argv) > 1 else "image/config/includes.chroot/usr/lib/calamares/modules/personal-os-disk/main.py"
MODULES = "/usr/lib/x86_64-linux-gnu/calamares/modules"
SETTINGS = "/etc/calamares/modules"
GIB = 1 << 30
FAILED = []
COUNT = [0]


def check(name, ok, why=""):
    COUNT[0] += 1
    if ok:
        print("PASS", name)
    else:
        FAILED.append(name)
        print("FAIL %s: %s" % (name, why))


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ds = load(STEP, "personal_os_disk_step")


def tool(*command, **kw):
    return subprocess.run(command, capture_output=True, text=True, **kw)


# ---- A. real tools on plain files ---------------------------------------------------------------------
CASES = (("efi", 24 * GIB, 16, True), ("efi", 24 * GIB, 20, False), ("bios", 24 * GIB, 16, True),
         ("bios", 24 * GIB, 16, False), ("efi", 300 * GIB, 100, True), ("bios", 3 * 1024 * GIB, 500, True))
with tempfile.TemporaryDirectory() as folder:
    for firmware, size, system, second in CASES:
        name = "%s-%dg-%s" % (firmware, size // GIB, "two" if second else "one")
        image = os.path.join(folder, name + ".img")
        with open(image, "wb") as fh:
            fh.truncate(size)
        layout = ds.plan(firmware, size, 512, system, second)
        script = ds.sfdisk_script(layout)
        done = tool("sfdisk", "--wipe", "always", "--wipe-partitions", "always", image, input=script)
        check("sfdisk-writes-" + name, done.returncode == 0, (done.stdout + done.stderr)[-300:])
        verify = tool("sfdisk", "--verify", image)
        check("sfdisk-verifies-" + name, verify.returncode == 0, (verify.stdout + verify.stderr)[-300:])
        listing = json.loads(tool("sfdisk", "--json", image).stdout)["partitiontable"]
        check("table-kind-" + name, listing["label"] == layout["table"], listing["label"])
        got = [(p["start"], p["size"]) for p in listing["partitions"]]
        want = [(p["start"], p["size"]) for p in layout["partitions"]]
        check("table-places-" + name, got == want, "wanted %s, got %s" % (want, got))
        if layout["table"] == "gpt":
            check("table-names-" + name, [p.get("name") for p in listing["partitions"]] == [p["name"] for p in layout["partitions"]],
                  str([p.get("name") for p in listing["partitions"]]))
            check("table-types-" + name, [p["type"].upper() for p in listing["partitions"]] == [p["type"] for p in layout["partitions"]],
                  str([p["type"] for p in listing["partitions"]]))
        else:
            check("table-boot-flag-" + name, [bool(p.get("bootable")) for p in listing["partitions"]][:1] == [True],
                  str(listing["partitions"][:1]))
        if size > 100 * GIB:
            continue                        # file systems only on the small ones (the big ones would be slow files)
        for part in layout["partitions"]:
            if "fs" not in part:
                continue
            offset, length = part["start"] * 512, part["size"] * 512
            if part["fs"] == "fat32":
                command = ["mkfs.fat", "-F", "32", "-n", part["label"], "--offset", str(part["start"]), image, str(length // 1024)]
            else:
                command = ["mkfs.ext4", "-F", "-q", "-L", part["label"], "-E", "offset=%d" % offset, image, str(length // 1024)]
                if part["role"] == "files":
                    command[3:3] = ["-m", "1"]
            made = tool(*command)
            check("mkfs-%s-%s" % (part["role"], name), made.returncode == 0, (made.stdout + made.stderr)[-300:])
            probe = tool("blkid", "-p", "-O", str(offset), "-o", "export", image).stdout
            kind = dict(line.split("=", 1) for line in probe.split("\n") if "=" in line)
            label = kind.get("LABEL", "").replace("\\ ", " ")       # blkid writes a space in a name as "\ "
            check("fs-%s-%s" % (part["role"], name), kind.get("TYPE") == ("vfat" if part["fs"] == "fat32" else "ext4")
                  and label == part["label"], str(kind))

# ---- B. Debian's own "mount" and "fstab" steps on what the step leaves ---------------------------------


class Store:
    def __init__(self):
        self.values = {}

    def value(self, key):
        return self.values.get(key)

    def insert(self, key, value):
        self.values[key] = value

    def contains(self, key):
        return key in self.values

    def keys(self):
        return list(self.values)


def installer_around(store, configuration, mounts):
    lib = types.ModuleType("libcalamares")
    utils = types.ModuleType("libcalamares.utils")
    utils.debug = utils.warning = utils.error = lambda text: None
    utils.gettext_path = lambda: "/nonexistent"
    utils.gettext_languages = lambda: ["en"]
    utils.mount = lambda device, mountpoint, fstype, options: mounts.append((device, mountpoint, fstype, options)) or 0
    utils.check_target_env_call = lambda *a, **k: 0
    utils.target_env_call = lambda *a, **k: 0
    lib.utils = utils
    lib.globalstorage = store
    lib.job = types.SimpleNamespace(configuration=configuration, setprogress=lambda x: None)
    sys.modules["libcalamares"] = lib
    sys.modules["libcalamares.utils"] = utils
    return lib


def configuration(name):
    import yaml
    return yaml.safe_load(open(os.path.join(SETTINGS, name + ".conf"), encoding="utf-8"))


for firmware, size, system, second in (("efi", 24 * GIB, 16, True), ("bios", 24 * GIB, 16, True), ("efi", 24 * GIB, 16, False)):
    name = "%s-%s" % (firmware, "two" if second else "one")
    layout = ds.plan(firmware, size, 512, system, second)
    devices = {p["role"]: "/dev/sda%d" % n for n, p in enumerate(layout["partitions"], 1)}
    uuids = {p["role"]: "11111111-0000-4000-8000-%012d" % n for n, p in enumerate(layout["partitions"], 1) if "fs" in p}
    entries, loader = ds.store_entries(layout, devices, uuids, {r: "p-" + r for r in devices}, "/dev/sda", firmware)
    store = Store()
    store.insert("firmwareType", firmware)
    store.insert("efiSystemPartition", ds.EFI_MOUNT)
    store.insert("partitions", entries)
    store.insert("bootLoader", loader)
    mounts = []
    installer_around(store, configuration("mount"), mounts)
    try:
        mount_step = load(os.path.join(MODULES, "mount", "main.py"), "debian_mount_" + name)
        problem = mount_step.run()
        check("debian-mount-runs-" + name, problem is None, repr(problem))
        root = store.value("rootMountPoint")
        real = [m for m in mounts if m[0].startswith("/dev/sda")]
        got = [(m[0], "." if m[1] == root else os.path.relpath(m[1], root)) for m in real]
        want = {(e["device"], "." if e["mountPoint"] == "/" else e["mountPoint"].lstrip("/")) for e in entries}
        check("debian-mount-devices-and-places-" + name, set(got) == want and len(got) == len(want), "wanted %s, got %s" % (sorted(want), got))
        check("debian-mount-root-first-" + name, bool(got) and got[0][1] == ".", str(got))
        check("debian-mount-boot-is-vfat-" + name, all(m[2] == "vfat" for m in real if m[1].endswith("/boot/efi")) and
              all(m[2] == "ext4" for m in real if not m[1].endswith("/boot/efi")), str(real))
        # fstab, in the folder that mount made believe was the new system's root
        os.makedirs(os.path.join(root, "etc"), exist_ok=True)
        installer_around(store, configuration("fstab"), mounts)
        fstab_step = load(os.path.join(MODULES, "fstab", "main.py"), "debian_fstab_" + name)
        problem = fstab_step.run()
        check("debian-fstab-runs-" + name, problem is None, repr(problem))
        lines = [l.split() for l in open(os.path.join(root, "etc", "fstab")).read().split("\n") if l.strip() and not l.startswith("#")]
        by_place = {l[1]: l for l in lines}
        check("debian-fstab-root-" + name, by_place.get("/", [""])[0] == "UUID=" + uuids["system"] and by_place["/"][2] == "ext4",
              str(lines))
        if second:
            check("debian-fstab-home-" + name, by_place.get("/home", [""])[0] == "UUID=" + uuids["files"] and by_place["/home"][2] == "ext4",
                  str(lines))
        else:
            check("debian-fstab-no-home-" + name, "/home" not in by_place, str(lines))
        if firmware == "efi":
            check("debian-fstab-boot-" + name, by_place.get("/boot/efi", [""])[0] == "UUID=" + uuids["boot"] and by_place["/boot/efi"][2] == "vfat",
                  str(lines))
        else:
            check("debian-fstab-no-boot-" + name, "/boot/efi" not in by_place, str(lines))
        crypttab = os.path.join(root, "etc", "crypttab")
        crypt_lines = [l for l in open(crypttab).read().split("\n") if l.strip() and not l.lstrip().startswith("#")] if os.path.exists(crypttab) else []
        check("debian-fstab-no-swap-no-crypt-" + name, not any(l[2] in ("swap",) for l in lines) and not crypt_lines,
              str(lines) + " crypttab: " + str(crypt_lines))
        check("debian-fstab-root-pass-" + name, by_place["/"][5] == "1" and by_place["/"][3].startswith("defaults"), str(by_place["/"]))
        print("      the new /etc/fstab: " + " | ".join(" ".join(l) for l in lines))
    except Exception:                # a step that cannot even be read is a failure too
        import traceback
        check("debian-steps-" + name, False, traceback.format_exc()[-700:])

print("%d checks, %d failed" % (COUNT[0], len(FAILED)))
sys.exit(1 if FAILED else 0)
