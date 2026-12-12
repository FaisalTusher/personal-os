#!/usr/bin/env python3
# Personal OS installer: the disk step.
#
# The installer's own partition page is replaced by a page of ours (drives.qml in the installer's
# look): the person picks a disk, says how big drive C (the system) should be, and whether the rest is
# drive D (their files). That page only writes the choice into a small file (choice.ini, in the folder that
# the launcher makes for the installer). This file is the step that acts on it, in the part of the
# installation that changes the disk:
#
#   1. read the choice and check it against the disks that are really there; the disk that the
#      installer itself runs from is refused whatever the choice says,
#   2. let go of whatever from that disk is mounted or used as swap,
#   3. write a new partition table and make the file systems,
#   4. tell the later steps (mount, fstab, boot loader) what is where, in the form they read.
#
# Layout. A PC that starts with UEFI: a 512 MB boot partition (FAT32), then C (ext4, mounted at /),
# then D (ext4, mounted at /home) when asked for; the partition table is GPT. An older PC
# (BIOS): C, then D, in a classic (MBR) table, or a GPT table with a boot gap partition when the disk
# is larger than that table can address. Nothing is encrypted and there is no swap partition (the
# system swaps into compressed memory).
#
# The same file is read by the program that starts the installer (personal-os-install), which writes
# the disk list for the page (--qml), and by the tests (plan, script, entries and parsing are plain
# functions). Outside the installer it never changes anything.
#
# Usage:  main.py --qml [--sample]    write the data file of the disk page to standard output
#         main.py --disks             the list of disks, as JSON
#         main.py --plan FIRMWARE BYTES SECTOR SYSTEM_GB SECOND   the plan for one disk, as JSON

import configparser
import json
import os
import re
import subprocess
import sys
import time

try:
    import libcalamares
except ImportError:          # the launcher and the tests
    libcalamares = None

MIB = 1 << 20
GIB = 1 << 30

CHOICE_FILE = "/run/personal-os-install/choice.ini"   # written by the page about drives

BOOT_BYTES = 512 * MIB            # the boot partition of a UEFI PC
GAP_BYTES = 1 * MIB               # the boot gap of a BIOS PC with a GPT table
START_BYTES = 1 * MIB             # where the first partition starts (aligned for every disk)
END_BYTES = 1 * MIB               # kept free at the end of the disk (the table's backup)
MIN_SYSTEM_GIB = 16               # the smallest drive C
MIN_FILES_GIB = 2                 # the smallest drive D
MIN_DISK_BYTES = BOOT_BYTES + START_BYTES + END_BYTES + MIN_SYSTEM_GIB * GIB
MBR_SECTORS = 0xFFFFFFFF          # the most sectors a classic table can address
SPLIT_FROM_GIB = 60               # on a disk with this much room drive D is on by default
EFI_MOUNT = "/boot/efi"

# The disks that may be offered: the real ones. (Not memory disks, not loop devices, not mapped devices.)
DISK_NAME = re.compile(r"^(sd[a-z]+|vd[a-z]+|xvd[a-z]+|hd[a-z]+|nvme[0-9]+n[0-9]+|mmcblk[0-9]+)$")
# Where the medium that the live session runs from is mounted.
LIVE_MOUNTS = ("/run/live", "/lib/live", "/usr/lib/live", "/cdrom", "/run/initramfs/live")

# Partition types (GPT).
TYPE_BOOT = "C12A7328-F81F-11D2-BA4B-00A0C93EC93B"
TYPE_GAP = "21686148-6449-6E6F-744E-656564454649"
TYPE_DATA = "0FC63DAF-8483-4772-8E79-3D69D8477DE4"


class DiskError(Exception):
    """Something that has to stop the installation; the text is shown to the person."""

    def __init__(self, title, text):
        Exception.__init__(self, text)
        self.title = title
        self.text = text


# ---- what the person is told ----------------------------------------------------------------------

def say(kind, text):
    if libcalamares is not None:
        getattr(libcalamares.utils, kind)(text)
    else:
        sys.stderr.write("personal-os-disk: %s\n" % text)


def gib_text(nbytes):
    """The size as people read it on a drive: whole gigabytes (1024 x 1024 x 1024 bytes)."""
    return "%d GB" % int(nbytes / GIB + 0.5)


# ---- the disks that are there --------------------------------------------------------------------

def _int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _text(value):
    """Text from the disk's own labels, cut down to what is safe to show and to write into a data file."""
    return re.sub(r"\s+", " ", re.sub(r"[^A-Za-z0-9 ._+/()-]", " ", str(value or ""))).strip()[:48]


def _nodes(node):
    yield node
    for child in node.get("children") or []:
        yield from _nodes(child)


def read_blocks(runner=None):
    """-> the parsed output of lsblk, or raises DiskError"""
    run = runner or subprocess.run
    try:
        done = run(["lsblk", "-J", "-b", "-o", "NAME,KNAME,PATH,TYPE,SIZE,RO,RM,HOTPLUG,TRAN,VENDOR,MODEL,"
                    "FSTYPE,LABEL,MOUNTPOINTS,PKNAME,LOG-SEC,PARTN,PARTUUID,PARTLABEL,PARTTYPE"],
                   capture_output=True, text=True, timeout=60)
        return json.loads(done.stdout)
    except (OSError, ValueError, subprocess.SubprocessError) as problem:
        raise DiskError("The disks cannot be read",
                        "The installer could not list the disks of this computer (%s)." % problem)


def list_disks(blocks):
    """-> the disks that can be offered, best first. Each is a dict:
         path, size (bytes), sector (bytes), model, bus, removable, parts (what is on it now),
         ok (can be chosen), why (when it cannot)."""
    disks = []
    for node in blocks.get("blockdevices") or []:
        name = node.get("kname") or node.get("name") or ""
        if node.get("type") != "disk" or not DISK_NAME.match(name):
            continue
        size = _int(node.get("size"))
        if size <= 0:
            continue                                  # an empty card reader
        live = any(str(mount).startswith(LIVE_MOUNTS)
                   for sub in _nodes(node) for mount in (sub.get("mountpoints") or []) if mount)
        vendor = _text(node.get("vendor"))
        if vendor.upper() == "ATA":
            vendor = ""                                   # what every SATA disk reports; says nothing
        model = _text("%s %s" % (vendor, _text(node.get("model")))) or "Disk"
        bus = _text(node.get("tran")).lower()
        removable = bool(node.get("rm")) or bus == "usb"
        parts = []
        for sub in node.get("children") or []:
            if sub.get("type") == "part" and _int(sub.get("size")) > 0:
                parts.append({"size": _int(sub.get("size")), "fs": _text(sub.get("fstype")),
                              "label": _text(sub.get("label"))})
        why = ""
        if live:
            why = "the installer is running from this one"
        elif node.get("ro"):
            why = "it is read-only"
        elif size < MIN_DISK_BYTES:
            why = "too small (it needs at least %s)" % gib_text(MIN_DISK_BYTES + GIB // 2)
        disks.append({"path": node.get("path") or "/dev/" + name, "size": size,
                      "sector": _int(node.get("log-sec"), 512) or 512, "model": model, "bus": bus,
                      "removable": removable, "parts": parts, "ok": not why, "why": why})
    disks.sort(key=lambda d: (not d["ok"], d["removable"], d["path"]))
    return disks


# ---- the layout ----------------------------------------------------------------------------------

def firmware_type():
    return "efi" if os.path.isdir("/sys/firmware/efi/efivars") else "bios"


def uses_gpt(firmware, disk_bytes, sector):
    return firmware == "efi" or disk_bytes // sector > MBR_SECTORS


def room_bytes(firmware, disk_bytes, sector):
    """-> (where drive C may start, where the last drive must end), in bytes"""
    start = START_BYTES
    if firmware == "efi":
        start += BOOT_BYTES
    elif uses_gpt(firmware, disk_bytes, sector):
        start += GAP_BYTES
    end = (disk_bytes - END_BYTES) // MIB * MIB
    return start, end


def limits(firmware, disk_bytes, sector):
    """What the disk page needs to know about one disk: the room in whole gigabytes, the smallest and
    the largest drive C when there is a drive D, the drive C it starts with, and whether drive D is on."""
    start, end = room_bytes(firmware, disk_bytes, sector)
    room = max(0, end - start)
    room_gib = room // GIB
    top = (room - MIN_FILES_GIB * GIB) // GIB            # the largest drive C that leaves room for D
    can_split = top >= MIN_SYSTEM_GIB
    if can_split:
        want = int(round(room / GIB * 0.4 / 5.0)) * 5     # two fifths, in steps of 5
        start_with = min(max(want, MIN_SYSTEM_GIB), top)
    else:
        start_with = MIN_SYSTEM_GIB
    return {"room": room_gib, "min": MIN_SYSTEM_GIB, "max": max(top, MIN_SYSTEM_GIB), "split": can_split,
            "system": start_with, "second": can_split and room_gib >= SPLIT_FROM_GIB}


def plan(firmware, disk_bytes, sector, system_gib, second_drive):
    """-> the layout of one disk as a dict (table, sector, partitions); partitions are in order, with
    role, start and size in sectors, and what to make of them. Raises DiskError when it cannot be done."""
    if firmware not in ("efi", "bios"):
        raise DiskError("Drives cannot be set up", "The kind of start-up of this computer is not known.")
    if sector not in (512, 1024, 2048, 4096) or disk_bytes < MIN_DISK_BYTES:
        raise DiskError("Drives cannot be set up", "The disk is too small for Personal OS (it needs at least %s)."
                        % gib_text(MIN_DISK_BYTES + GIB // 2))
    start, end = room_bytes(firmware, disk_bytes, sector)
    table = "gpt" if uses_gpt(firmware, disk_bytes, sector) else "dos"
    parts = []

    def add(role, at, size, **more):
        item = {"role": role, "start": at // sector, "size": size // sector}
        item.update(more)
        parts.append(item)

    at = START_BYTES
    if firmware == "efi":
        add("boot", at, BOOT_BYTES, type=TYPE_BOOT, name="Boot", fs="fat32", label="EFI", mount=EFI_MOUNT)
        at += BOOT_BYTES
    elif table == "gpt":
        add("gap", at, GAP_BYTES, type=TYPE_GAP, name="Boot gap")
        at += GAP_BYTES
    if second_drive:
        system = int(system_gib) * GIB
        if system < MIN_SYSTEM_GIB * GIB:
            raise DiskError("Drives cannot be set up", "Drive C needs at least %d GB." % MIN_SYSTEM_GIB)
        if end - at - system < MIN_FILES_GIB * GIB:
            raise DiskError("Drives cannot be set up", "With drive C of %d GB there is not enough room left "
                            "for drive D (it needs at least %d GB)." % (system_gib, MIN_FILES_GIB))
        add("system", at, system, type=TYPE_DATA, name="Personal OS", fs="ext4", label="Personal OS", mount="/")
        add("files", at + system, end - at - system, type=TYPE_DATA, name="Files", fs="ext4", label="Files",
            mount="/home")
    else:
        if end - at < MIN_SYSTEM_GIB * GIB:
            raise DiskError("Drives cannot be set up", "The disk is too small for Personal OS.")
        add("system", at, end - at, type=TYPE_DATA, name="Personal OS", fs="ext4", label="Personal OS", mount="/")
    if table == "dos":
        parts[0]["bootable"] = True
    return {"table": table, "sector": sector, "partitions": parts}


def sfdisk_script(layout):
    """-> the text that sfdisk reads to write the partition table"""
    lines = ["label: " + layout["table"], "unit: sectors", ""]
    for part in layout["partitions"]:
        if layout["table"] == "gpt":
            fields = ["start=%d" % part["start"], "size=%d" % part["size"], "type=" + part["type"],
                      'name="%s"' % part["name"]]
        else:
            fields = ["start=%d" % part["start"], "size=%d" % part["size"], "type=83"]
            if part.get("bootable"):
                fields.append("bootable")
        lines.append(", ".join(fields))
    return "\n".join(lines) + "\n"


def format_command(part, device):
    if part["fs"] == "fat32":
        return ["mkfs.fat", "-F", "32", "-n", part["label"], device]
    command = ["mkfs.ext4", "-F", "-q"]
    if part["role"] == "files":
        command += ["-m", "1"]                  # one percent kept for the system, not five, on a big data drive
    return command + ["-L", part["label"], device]


def store_entries(layout, devices, fs_ids, part_ids, disk_path, firmware):
    """-> (partitions, boot loader) the way the later steps of the installer read them from the shared store.
    devices, fs_ids and part_ids map a partition's role to its device node, file system id and partition id."""
    entries, boot_device = [], disk_path
    for part in layout["partitions"]:
        if part["role"] == "gap":
            continue
        entries.append({"device": devices[part["role"]], "partlabel": part.get("name", ""),
                        "partuuid": part_ids.get(part["role"], ""), "mountPoint": part["mount"],
                        "fsName": part["fs"], "fs": part["fs"], "parttype": part.get("type", ""),
                        "partattrs": 0, "features": {}, "uuid": fs_ids[part["role"]], "claimed": True})
        if part["role"] == "boot":
            boot_device = devices["boot"]
    return entries, {"installPath": boot_device}


# ---- the page's data file ---------------------------------------------------------------------------

def qml_data(disks, firmware):
    """-> the text of a small QML file that holds the disks for the page. (The page loads it from a file the
    launcher wrote; QML has no other way to ask the computer what disks it has.)"""
    shown = []
    for disk in disks:
        item = {"path": disk["path"], "size": disk["size"], "model": disk["model"], "bus": disk["bus"],
                "removable": disk["removable"], "ok": disk["ok"], "why": disk["why"],
                "parts": [{"size": p["size"], "fs": p["fs"], "label": p["label"]} for p in disk["parts"][:8]],
                "name": "%s, %s" % (disk["model"], gib_text(disk["size"]))}
        if disk["ok"]:
            item.update(limits(firmware, disk["size"], disk["sector"]))
        shown.append(item)
    return ("import QtQuick\n\nQtObject {\n    property string firmware: %s\n    property var disks: %s\n}\n"
            % (json.dumps(firmware), json.dumps(shown, ensure_ascii=True, indent=4).replace("\n", "\n    ")))


SAMPLE = {"blockdevices": [
    {"name": "sda", "kname": "sda", "path": "/dev/sda", "type": "disk", "size": 512110190592, "ro": False,
     "rm": False, "hotplug": False, "tran": "sata", "vendor": "ATA", "model": "Samsung SSD 860 EVO 500GB",
     "log-sec": 512, "mountpoints": [None],
     "children": [{"name": "sda1", "type": "part", "size": 548864, "fstype": "vfat", "label": "SYSTEM", "mountpoints": [None]},
                  {"name": "sda2", "type": "part", "size": 511000000000, "fstype": "ntfs", "label": "OS", "mountpoints": [None]}]},
    {"name": "sdb", "kname": "sdb", "path": "/dev/sdb", "type": "disk", "size": 32017047552, "ro": False,
     "rm": True, "hotplug": True, "tran": "usb", "vendor": "Kingston", "model": "DataTraveler 3.0",
     "log-sec": 512, "mountpoints": [None],
     "children": [{"name": "sdb1", "type": "part", "size": 3000000000, "fstype": "iso9660", "label": "PERSONAL-OS",
                   "mountpoints": ["/run/live/medium"]}]},
    {"name": "nvme0n1", "kname": "nvme0n1", "path": "/dev/nvme0n1", "type": "disk", "size": 256060514304,
     "ro": False, "rm": False, "hotplug": False, "tran": "nvme", "vendor": None, "model": "WDC PC SN730 256GB",
     "log-sec": 512, "mountpoints": [None], "children": []},
]}


# ---- the step itself ---------------------------------------------------------------------------------

class Doer:
    """Runs the commands of the step and says what it is doing. A command that fails stops the step."""

    def __init__(self, runner=None):
        self.runner = runner or subprocess.run

    def __call__(self, command, text=None, check=True, timeout=900, what=""):
        say("debug", "disk step: " + " ".join(command))
        try:
            done = self.runner(command, input=text, capture_output=True, text=True, timeout=timeout)
        except (OSError, subprocess.SubprocessError) as problem:
            raise DiskError("The disk could not be set up", "%s (%s: %s)" % (what or "A command failed", command[0], problem))
        if check and done.returncode != 0:
            tail = " ".join((done.stderr or done.stdout or "").split())[-400:]
            raise DiskError("The disk could not be set up", "%s (%s said: %s)" % (what or "A command failed", command[0], tail))
        return done


def progress(value):
    if libcalamares is not None:
        libcalamares.job.setprogress(value)


def let_go_of(disk, do):
    """Unmount whatever is mounted from the disk, switch off its swap, and check that nothing is left."""
    for _ in range(3):
        blocks = read_blocks(do.runner)
        mounts, swaps = [], []
        for node in blocks.get("blockdevices") or []:
            if node.get("path") != disk:
                continue
            for sub in _nodes(node):
                for mount in sub.get("mountpoints") or []:
                    if mount == "[SWAP]":
                        swaps.append(sub.get("path"))
                    elif mount:
                        mounts.append(mount)
        if not mounts and not swaps:
            return
        for device in swaps:
            do(["swapoff", device], check=False)
        for mount in sorted(set(mounts), key=len, reverse=True):
            do(["umount", mount], check=False)
        time.sleep(1)
    raise DiskError("The disk is in use", "Something from %s is still in use (mounted or used as swap), so it "
                    "cannot be set up. Close the programs that use it, then start the installation again." % disk)


def partition_paths(disk, count, do, wait=60):
    """-> {number: device node} of the partitions that the disk has now, once all `count` are there"""
    found = {}
    for _ in range(wait):
        do(["udevadm", "settle", "--timeout=10"], check=False, timeout=30)
        for node in read_blocks(do.runner).get("blockdevices") or []:
            if node.get("path") == disk:
                found = {}
                for sub in node.get("children") or []:
                    number = _int(sub.get("partn"))
                    if sub.get("type") == "part" and number:
                        found[number] = sub.get("path")
        if len(found) >= count and all(os.path.exists(p) for p in found.values()):
            return found
        time.sleep(1)
    raise DiskError("The disk could not be set up", "The new drives did not show up on %s." % disk)


def read_choice(path):
    """-> (device, system GB, second drive?, the disk's size in bytes) from the file the page writes, or None
    when the file is missing or does not say them. (Qt writes it in the usual settings form: [drives]
    device=... diskSize=... systemGiB=... secondDrive=true; a word may be in quotation marks. The size is what the
    page showed for that disk: the step refuses a disk that is not that size now, so that a disk which got
    another name since the page was shown is never taken for the one that was chosen.)"""
    try:
        with open(path, encoding="utf-8") as handle:
            text = handle.read(20000)
    except OSError:
        return None
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    parser.optionxform = str.lower
    try:
        parser.read_string(text)
    except configparser.Error:
        return None
    if not parser.has_section("drives"):
        return None
    values = {key: value.strip().strip('"') for key, value in parser.items("drives")}
    device = values.get("device", "")
    if not device or not values.get("systemgib", "").strip().lstrip("-").isdigit():
        return None
    size = values.get("disksize", "").strip()
    if not size.isascii() or not size.isdigit() or int(size) <= 0:
        return None
    return device, int(values["systemgib"]), values.get("seconddrive", "").lower() in ("true", "1", "yes"), int(size)


def run():
    """The step. Returns None when it worked, or (title, text) when it did not."""
    gs = libcalamares.globalstorage
    try:
        do = Doer()
        choice = read_choice(CHOICE_FILE)
        if choice is None:
            raise DiskError("No disk was chosen", "The page about drives was not filled in, so nothing was changed. "
                            "Go back to the page about drives and choose a disk.")
        device, system_gib, second, chosen_bytes = choice
        disks = {d["path"]: d for d in list_disks(read_blocks())}
        disk = disks.get(device)
        if disk is None:
            raise DiskError("The disk is not there", "The disk you chose (%s) is not in this computer any more." % _text(device))
        if disk["size"] != chosen_bytes:
            raise DiskError("The disk is not the one you chose",
                            "%s is not the disk you chose: it is %s now, and the page showed %s. Nothing was changed. "
                            "Go back to the page about drives and choose the disk again."
                            % (_text(device), gib_text(disk["size"]), gib_text(chosen_bytes)))
        if not disk["ok"]:
            raise DiskError("This disk cannot be used", "%s cannot be used: %s." % (device, disk["why"]))
        firmware = firmware_type()
        layout = plan(firmware, disk["size"], disk["sector"], system_gib, second)
        say("debug", "disk step: %s, %s, %s, plan %s" % (device, gib_text(disk["size"]), firmware, json.dumps(layout)))
        progress(0.05)
        let_go_of(device, do)
        progress(0.15)
        do(["wipefs", "--all", "--force", device], what="The old contents of the disk could not be cleared.")
        do(["sfdisk", "--wipe", "always", "--wipe-partitions", "always", "--lock", device], text=sfdisk_script(layout),
           what="The new drives could not be written to the disk.")
        progress(0.35)
        nodes = partition_paths(device, len(layout["partitions"]), do)
        devices = {part["role"]: nodes[number] for number, part in enumerate(layout["partitions"], 1)}
        fs_ids, part_ids = {}, {}
        for number, part in enumerate(layout["partitions"], 1):
            if "fs" not in part:
                continue
            what = "Drive %s could not be formatted." % {"boot": "(boot)", "system": "C", "files": "D"}[part["role"]]
            for attempt in range(4):
                try:
                    do(format_command(part, devices[part["role"]]), what=what)
                    break
                except DiskError:
                    if attempt == 3:
                        raise
                    time.sleep(2)            # the system is still looking at the new drive
            progress(0.35 + 0.5 * number / len(layout["partitions"]))
            do(["udevadm", "settle", "--timeout=10"], check=False, timeout=30)
            fs_ids[part["role"]] = do(["blkid", "-p", "-s", "UUID", "-o", "value", devices[part["role"]]],
                                      what=what).stdout.strip()
            part_ids[part["role"]] = do(["lsblk", "-no", "PARTUUID", devices[part["role"]]], check=False).stdout.strip()
            if not fs_ids[part["role"]]:
                raise DiskError("The disk could not be set up", what)
        entries, boot_loader = store_entries(layout, devices, fs_ids, part_ids, device, firmware)
        gs.insert("firmwareType", firmware)
        gs.insert("efiSystemPartition", EFI_MOUNT)
        gs.insert("partitions", entries)
        gs.insert("bootLoader", boot_loader)
        progress(1.0)
        say("debug", "disk step: done, %d partitions in the store" % len(entries))
        return None
    except DiskError as problem:
        say("error", "disk step: %s" % problem.text)
        return (problem.title, problem.text)


def pretty_name():
    return "Setting up the drives"


# ---- the command line --------------------------------------------------------------------------------

def main(argv):
    if len(argv) >= 2 and argv[1] == "--qml":
        if "--sample" in argv:
            blocks, firmware = SAMPLE, "efi"
        else:
            blocks, firmware = read_blocks(), firmware_type()
        sys.stdout.write(qml_data(list_disks(blocks), firmware))
        return 0
    if len(argv) >= 2 and argv[1] == "--disks":
        sys.stdout.write(json.dumps(list_disks(read_blocks()), indent=2) + "\n")
        return 0
    if len(argv) == 7 and argv[1] == "--plan":
        layout = plan(argv[2], int(argv[3]), int(argv[4]), int(argv[5]), argv[6] == "1")
        sys.stdout.write(json.dumps(layout, indent=2) + "\n" + sfdisk_script(layout))
        return 0
    sys.stderr.write("usage: main.py --qml [--sample] | --disks | --plan FIRMWARE BYTES SECTOR SYSTEM_GB SECOND\n")
    return 2


# The installer runs this file as a script whose name is "__main__" too, with libcalamares there; only a start from
# the command line (the launcher, the tests) may act as a program.
if __name__ == "__main__" and libcalamares is None:
    sys.exit(main(sys.argv))
