#!/usr/bin/python3
"""Tries the part of personal-os-tasks that says where all of the memory is: the parts add up to the whole (100 %), what each
part is made of, and what happens when the kernel's numbers are missing or overlap. It works on made-up copies of the kernel's
files (folders of them that this test makes), and runs the program's --memory as well.
    python3 memory-test.py PERSONAL-OS-TASKS

Every line it prints is "ok NAME" or a line that says what was wrong."""
import importlib.machinery
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile
import types

sys.dont_write_bytecode = True
PROGRAM = os.path.abspath(sys.argv[1])
WORK = tempfile.mkdtemp(prefix="memory-test-")
MIB = 1048576
UID = os.getuid()
OTHER = UID + 1000                                  # somebody else
SYSTEM = 0 if UID != 0 else 1                       # another account than this one, too
FAILURES = []

OTHER_SYSTEMS = re.compile(r"(^|[^A-Za-z0-9_])(Debian|Ubuntu|Linux|GNU|Windows|Android|macOS|MacOS|iOS|iPadOS|iPhone|Fedora|"
                           r"openSUSE|FreeBSD|OpenBSD|NetBSD|ChromeOS|CentOS|LineageOS|Mac OS|OS X|Red Hat|Chrome OS)"
                           r"([^A-Za-z0-9_]|$)")


def check(name, expected, actual):
    if expected == actual:
        print("ok %s" % name)
    else:
        FAILURES.append(name)
        print("FAIL %s:\n  expected: %r\n  actual:   %r" % (name, expected, actual))


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


def meminfo(**mib):
    """a made-up /proc/meminfo; the sizes are given in MiB; "Mem_Total" is written as "MemTotal" (python names cannot hold
    all the kernel's names)"""
    lines = ["%s:%s%d kB" % (name.replace("_", ""), " " * 8, int(size * 1024)) for name, size in mib.items()]
    return "\n".join(lines) + "\nHugePages_Total:       0\nHugePages_Free:        0\n"


def process(proc_dir, pid, name, uid, anon):
    """a made-up /proc/PID/status of a program that holds ANON MiB of its own"""
    write(os.path.join(proc_dir, str(pid), "status"),
          "Name:\t%s\nUmask:\t0022\nUid:\t%d\t%d\t%d\t%d\nVmRSS:\t%d kB\nRssAnon:\t%d kB\nRssShmem:\t0 kB\n" % (
              name, uid, uid, uid, uid, anon * 1024 + 2048, anon * 1024))
    write(os.path.join(proc_dir, str(pid), "cmdline"), name)


def scope(root, name, pid, current, anon, file, shmem):
    """a made-up compartment of an app, with the numbers in MiB"""
    folder = os.path.join(root, "cg", "app-personalos-%s-%d.scope" % (name, pid))
    write(os.path.join(folder, "cgroup.procs"), "%d\n" % pid)
    write(os.path.join(folder, "memory.current"), "%d\n" % (current * MIB))
    write(os.path.join(folder, "memory.stat"), "anon %d\nfile %d\nshmem %d\nslab 1000\n" % (anon * MIB, file * MIB, shmem * MIB))
    write(os.path.join(folder, "memory.swap.current"), "0\n")
    write(os.path.join(folder, "cgroup.events"), "populated 1\nfrozen 0\n")
    write(os.path.join(folder, "cpu.weight"), "100\n")
    write(os.path.join(folder, "cpu.stat"), "usage_usec 100\n")
    process(os.path.join(root, "proc"), pid, name, UID, 999)    # (what an app's own programs hold is counted in the app)


def machine(root, facts=None, programs=None, blocks=True, zram=True):
    """a made-up computer in a folder, with 4096 MiB installed and 4000 MiB for use: the kernel's files, two apps and some
    other programs. The sizes the other tests expect from it:
        taken by the apps:  chromium 400 - (150 - 50) = 300,  foot 120 - (30 - 10) = 100       -> 400
        private memory not of the apps:  520 - (200 + 80) = 240;  of this person's own programs 110, of the system 130
        shared:  700 - (50 + 10) = 640     copies of files:  (1000 - 700) + 40 = 340     squeezed: 100
        used 4000 - 2080 = 1920, so the core and the drivers hold  1920 - (400+110+130+640+340+100) = 200;  set aside: 96"""
    base = dict(Mem_Total=4000, Mem_Free=2080, Mem_Available=2420, Buffers=40, Cached=1000, Shmem=700, AnonPages=520,
                SReclaimable=80, SUnreclaim=50, KernelStack=10, PageTables=20, Percpu=5, Zswap=0, Zswapped=0)
    base.update(facts or {})
    write(os.path.join(root, "meminfo"), meminfo(**base))
    os.makedirs(os.path.join(root, "cg"))
    os.makedirs(os.path.join(root, "proc"))
    scope(root, "chromium", 2101, 400, 200, 150, 50)
    scope(root, "foot", 2333, 120, 80, 30, 10)
    for pid, name, uid, anon in programs or ((300, "labwc", UID, 60), (301, "waybar", UID, 30), (302, "pipewire", UID, 20),
                                             (400, "NetworkManager", OTHER, 25), (401, "systemd-journal", OTHER, 40),
                                             (402, "polkitd", SYSTEM, 10)):
        process(os.path.join(root, "proc"), pid, name, uid, anon)
    if blocks:
        write(os.path.join(root, "blocks", "block_size_bytes"), "8000000\n")        # 128 MiB (the kernel writes it in hex)
        for number in range(32):
            write(os.path.join(root, "blocks", "memory%d" % number, "state"), "online\n")
    if zram:
        write(os.path.join(root, "zram", "zram0", "mm_stat"), "%d %d %d 0 0 0 0 0 0\n" % (300 * MIB, 90 * MIB, 100 * MIB))
    write(os.path.join(root, "mounts"), "")


M = os.path.join(WORK, "m")
machine(M)
os.environ.update({"PERSONAL_OS_MEMINFO": os.path.join(M, "meminfo"), "PERSONAL_OS_PROC": os.path.join(M, "proc"),
                   "PERSONAL_OS_CGROUP": os.path.join(M, "cg"), "PERSONAL_OS_PHONE_CGROUP": os.path.join(M, "no-phone"),
                   "PERSONAL_OS_ZRAM": os.path.join(M, "zram"), "PERSONAL_OS_MEMORY_BLOCKS": os.path.join(M, "blocks"),
                   "PERSONAL_OS_MOUNTS": os.path.join(M, "mounts"), "PERSONAL_OS_APPLICATIONS": os.path.join(WORK, "no-menu"),
                   "PATH": "/usr/bin:/bin"})
loader = importlib.machinery.SourceFileLoader("tasks", PROGRAM)
spec = importlib.util.spec_from_loader("tasks", loader)
t = importlib.util.module_from_spec(spec)
loader.exec_module(t)


def point(root):
    """aim the program at another made-up computer"""
    t.MEMINFO = os.path.join(root, "meminfo")
    t.PROC = os.path.join(root, "proc")
    t.ZRAM = os.path.join(root, "zram")
    t.MEMORY_BLOCKS = os.path.join(root, "blocks")
    t.MOUNTS = os.path.join(root, "mounts")
    t.PHONE = os.path.join(root, "no-phone")
    os.environ["PERSONAL_OS_CGROUP"] = os.path.join(root, "cg")


def rows_of(data):
    return {row["key"]: row for row in data["rows"]}


def folder(blocks, free, size=4096):
    """what statvfs tells about a folder"""
    return types.SimpleNamespace(f_blocks=blocks, f_bfree=free, f_frsize=size)


def mib(total, used):
    """what statvfs tells about a folder of TOTAL MiB of which USED MiB are used"""
    return folder(total * 256, (total - used) * 256)


# ---- exact shares ---------------------------------------------------------------------------------------------------------
check("split-three-equal-parts", [34, 33, 33], t.split_exact([1, 1, 1], 100))
check("split-zeros-stay-zero", [0, 100, 0], t.split_exact([0, 5, 0], 100))
check("split-nothing-to-divide", [0, 0], t.split_exact([0, 0], 100))
check("split-one-part-is-everything", [100], t.split_exact([123456789], 100))
check("split-adds-up-in-megabytes", 3000, sum(t.split_exact([1000123456, 999999999, 1000000001], 3000)))
check("split-biggest-fraction-gets-the-rest", [10, 3, 3, 16, 8, 2, 5, 51, 2],
      t.split_exact([400, 110, 130, 640, 340, 100, 200, 2080, 96], 100))
wrong = [(whole, values) for whole in (1, 7, 100, 4096, 16384)
         for values in ([1, 2, 3], [5] * 7, [1, 0, 0, 0, 9999], [7] * 13, [3, 1], [1] * 200)
         if sum(t.split_exact(values, whole)) != whole or min(t.split_exact(values, whole)) < 0]
check("split-always-adds-up", [], wrong)

# ---- reading the kernel's facts -------------------------------------------------------------------------------------------
facts = t.meminfo_bytes()
check("meminfo-in-bytes", (4000 * MIB, 700 * MIB), (facts["MemTotal"], facts["Shmem"]))
check("meminfo-counts-are-no-sizes", False, "HugePages_Total" in facts)
write(os.path.join(WORK, "odd-meminfo"), "MemTotal: 100 kB\nBad line\nCached: x kB\nShmem: 7 MB\nBuffers:   5 kB\n\n")
t.MEMINFO = os.path.join(WORK, "odd-meminfo")
check("meminfo-odd-lines-are-left-out", {"MemTotal": 102400, "Buffers": 5120}, t.meminfo_bytes())
t.MEMINFO = os.path.join(WORK, "no-such-meminfo")
check("meminfo-missing", {}, t.meminfo_bytes())
t.MEMINFO = os.path.join(M, "meminfo")

blocks = os.path.join(WORK, "blocks1")
write(os.path.join(blocks, "block_size_bytes"), "8000000\n")
for number in range(30):
    write(os.path.join(blocks, "memory%d" % number, "state"), "online\n")
write(os.path.join(blocks, "memory30", "state"), "offline\n")
write(os.path.join(blocks, "memory31", "state"), "going-offline\n")
write(os.path.join(blocks, "memoryx", "state"), "online\n")             # (not a piece of memory)
write(os.path.join(blocks, "power", "state"), "online\n")
t.MEMORY_BLOCKS = blocks
check("installed-counts-the-pieces-in-use", 30 * 128 * MIB, t.installed_bytes(3800 * MIB))
check("installed-is-never-less-than-the-total", 3900 * MIB, t.installed_bytes(3900 * MIB))
check("installed-an-odd-amount-more-is-not-believed", 2000 * MIB, t.installed_bytes(2000 * MIB))
write(os.path.join(blocks, "block_size_bytes"), "garbage\n")
check("installed-with-an-unreadable-block-size", 3800 * MIB, t.installed_bytes(3800 * MIB))
write(os.path.join(blocks, "block_size_bytes"), "0\n")
check("installed-with-a-block-size-of-nothing", 3800 * MIB, t.installed_bytes(3800 * MIB))
t.MEMORY_BLOCKS = os.path.join(WORK, "no-blocks")
check("installed-where-the-pieces-are-not-listed", 3800 * MIB, t.installed_bytes(3800 * MIB))
t.MEMORY_BLOCKS = os.path.join(M, "blocks")

zram = os.path.join(WORK, "zram1")
write(os.path.join(zram, "zram0", "mm_stat"), "%d 5 %d 0 0 0 0 0 0\n" % (300 * MIB, 100 * MIB))
write(os.path.join(zram, "zram1", "mm_stat"), "%d 5 %d 0 0 0 0 0 0\n" % (50 * MIB, 20 * MIB))
write(os.path.join(zram, "zram2", "mm_stat"), "1 2\n")
write(os.path.join(zram, "zram3", "mm_stat"), "x y z\n")
write(os.path.join(zram, "loop0", "mm_stat"), "%d 5 %d\n" % (999 * MIB, 999 * MIB))          # (not a squeezed store)
t.ZRAM = zram
check("squeezed-adds-the-devices", (350 * MIB, 120 * MIB), t.squeezed_bytes({}))
check("squeezed-adds-the-compressed-cache-of-swap", (350 * MIB + 7, 120 * MIB + 3), t.squeezed_bytes({"Zswapped": 7, "Zswap": 3}))
t.ZRAM = os.path.join(WORK, "no-zram")
check("squeezed-without-the-devices", (0, 0), t.squeezed_bytes({}))
t.ZRAM = os.path.join(M, "zram")

tree = os.path.join(WORK, "tree")
write(os.path.join(tree, "cgroup.procs"), "")
write(os.path.join(tree, "a", "cgroup.procs"), "11\n12\nx\n")
write(os.path.join(tree, "a", "b", "cgroup.procs"), "13\n")
write(os.path.join(tree, "a", "b", "c", "d", "e", "f", "g", "h", "cgroup.procs"), "99\n")     # (too deep to be looked at)
check("folder-pids-from-the-compartments-inside-too", {11, 12, 13}, t.folder_pids(tree))
check("folder-pids-where-there-is-nothing", set(), t.folder_pids(os.path.join(WORK, "none")))

# ---- the programs that are no app ------------------------------------------------------------------------------------------
P = os.path.join(WORK, "procs")
for pid, name, uid, anon in ((10, "labwc", UID, 60), (11, "labwc", UID, 15), (12, "waybar", UID, 30), (13, "Web Content", UID, 5),
                             (20, "NetworkManager", OTHER, 25), (21, "systemd", SYSTEM, 7), (22, "chromium", UID, 900)):
    process(P, pid, name, uid, anon)
write(os.path.join(P, "30", "status"), "Name:\tkthreadd\nUid:\t0\t0\t0\t0\n")                    # a part of the system's core
write(os.path.join(P, "31", "status"), "Name:\tbroken\nUid:\t0\t0\t0\t0\nRssAnon:\tmany kB\n")
os.makedirs(os.path.join(P, "32"))                                                                  # gone since it was listed
write(os.path.join(P, "self", "status"), "Name:\tself\nUid:\t0\t0\t0\t0\nRssAnon:\t1 kB\n")          # (not a number)
t.PROC = P
mine, others = t.process_memory({22})
check("programs-of-this-person", {"labwc": [75 * MIB, 2], "waybar": [30 * MIB, 1], "Web Content": [5 * MIB, 1]}, mine)
check("programs-of-the-system", {"NetworkManager": [25 * MIB, 1], "systemd": [7 * MIB, 1]}, others)
check("programs-of-an-app-are-skipped", False, "chromium" in {**mine, **others})
mine, others = t.process_memory(set())
check("without-a-skip-everything-is-counted", 900 * MIB, mine["chromium"][0])
t.PROC = os.path.join(WORK, "no-proc")
check("without-the-processes", ({}, {}), t.process_memory(set()))
t.PROC = os.path.join(M, "proc")

check("program-title-known", "Screen and windows", t.program_title("labwc", 1))
check("program-title-known-by-its-shortened-name", "Names of sites", t.program_title("systemd-resolved", 1))
check("program-title-of-a-family", "File helpers", t.program_title("gvfs-udisks2-vo", 1))
check("program-title-of-another-family", "Desktop helpers", t.program_title("xdg-desktop-por", 1))
check("program-title-count", "Sound (3 programs)", t.program_title("pipewire", 3))
check("program-label-says-what-it-is-for", "Screen and windows: draws every window and takes the mouse and the keys",
      t.program_label("labwc", 1))
check("program-label-with-a-count", "System log (2 programs): keeps the record of what happened", t.program_label("systemd-journal", 2))
check("program-label-of-an-unknown-program-is-its-name", "my-tool", t.program_label("my-tool", 1))
check("every-name-is-short-enough-to-be-one-the-system-keeps", [], [name for name in t.PROGRAM_NAMES if len(name) > 15])
check("every-known-program-has-a-title-and-a-purpose", [], [name for name, words in t.PROGRAM_NAMES.items()
                                                            if len(words) != 2 or not words[0] or len(words[1]) < 8])
check("program-title-unknown-keeps-its-name", "my-tool", t.program_title("my-tool", 1))
check("program-title-odd-characters", "a_b_c", t.program_title("a\x07b|c", 1))
check("program-title-long-is-cut", 30, len(t.program_title("x" * 200, 1)))

# ---- folders that live in memory -------------------------------------------------------------------------------------------
write(os.path.join(WORK, "mounts-list"), "\n".join([
    "sysfs /sys sysfs rw 0 0", "/dev/sda1 / ext4 rw 0 0", "tmpfs /run tmpfs rw 0 0", "tmpfs /run/live/overlay tmpfs rw 0 0",
    "tmpfs /tmp tmpfs rw 0 0", "tmpfs /dev/shm tmpfs rw 0 0", "tmpfs /run/user/1000 tmpfs rw 0 0", "tmpfs /run tmpfs rw 0 0",
    "tmpfs /with\\040space tmpfs rw 0 0", "tmpfs /gone tmpfs rw 0 0", "tmpfs /run/live/other tmpfs rw 0 0", "overlay /merged overlay rw 0 0",
    "ramfs /ram ramfs rw 0 0", "short", ""]))
SIZES = {"/run": mib(100, 40), "/run/live/overlay": mib(3000, 500), "/tmp": mib(200, 20), "/dev/shm": folder(256, 128),
         "/run/user/1000": folder(4, 1, 100), "/with space": mib(10, 3), "/run/live/other": mib(100, 10), "/ram": folder(0, 0)}


def fake_statvfs(path):
    if path not in SIZES:
        raise OSError("gone")
    return SIZES[path]


t.MOUNTS = os.path.join(WORK, "mounts-list")
folders = t.folders_in_memory(fake_statvfs)
check("folders-the-biggest-first-and-by-name",
      [(t.FOLDER_NAMES["/run/live/overlay"], 500 * MIB), (t.FOLDER_NAMES["/run"], 40 * MIB),
       (t.FOLDER_NAMES["/tmp"], 20 * MIB), ("Live session (/run/live/other)", 10 * MIB), ("/with space", 3 * MIB)], folders)
check("folders-the-same-one-is-listed-once", 1, [name for name, _size in folders].count(t.FOLDER_NAMES["/run"]))
check("folders-under-1-mb-are-left-out", False, any(name in (t.FOLDER_NAMES["/dev/shm"], "/run/user/1000") for name, _size in folders))
check("folders-that-are-not-memory-are-left-out", False, any(name in ("/", "/merged", "/ram", "/sys", "/gone") for name, _size in folders))
t.MOUNTS = os.path.join(WORK, "none")
check("folders-with-nothing-mounted", [], t.folders_in_memory(fake_statvfs))
t.MOUNTS = os.path.join(M, "mounts")

# ---- parts that fit --------------------------------------------------------------------------------------------------------
check("fit-leaves-out-the-empty", [("a", 5)], t.fit_parts([("a", 5), ("b", 0), ("c", -3)], 5))
check("fit-adds-what-is-left", [("a", 5), ("rest", 5)], t.fit_parts([("a", 5)], 10, "rest"))
check("fit-no-rest-where-nothing-is-left", [("a", 5)], t.fit_parts([("a", 5)], 5, "rest"))
check("fit-makes-them-smaller-by-the-same-share", [("a", 20), ("b", 10)], t.fit_parts([("a", 40), ("b", 20)], 30, "rest"))
check("fit-in-nothing", [], t.fit_parts([("a", 40)], 0, "rest"))
check("fit-of-nothing", [], t.fit_parts([], 0))
check("program-parts-the-biggest-first", [(t.program_label("labwc", 1), 60), (t.program_label("waybar", 1), 30), ("Smaller ones", 10)],
      t.program_parts({"labwc": [60, 1], "waybar": [30, 1]}, 100, "Smaller ones"))
check("program-parts-only-so-many", 3, len(t.program_parts({"p%d" % n: [100 - n, 1] for n in range(20)}, 10 ** 6, None, most=3)))

# ---- all of the memory -----------------------------------------------------------------------------------------------------
point(M)
write(os.path.join(M, "mounts"), "tmpfs /run/live/overlay tmpfs rw 0 0\ntmpfs /tmp tmpfs rw 0 0\ntmpfs /dev/shm tmpfs rw 0 0\n")
SIZES = {"/run/live/overlay": mib(3000, 500), "/tmp": mib(200, 20), "/dev/shm": mib(100, 10)}
data = t.breakdown(statvfs=fake_statvfs)
rows = rows_of(data)
check("all-the-parts-in-order", ["apps", "desktop", "services", "shared", "cache", "squeezed", "kernel", "free", "reserved"],
      [row["key"] for row in data["rows"]])
check("the-whole-is-what-is-installed", 4096 * MIB, data["total"])
check("the-parts-add-up-to-the-whole", 4096 * MIB, sum(row["bytes"] for row in data["rows"]))
check("the-shares-add-up-to-100", 100, sum(row["percent"] for row in data["rows"]))
check("the-sizes-add-up-in-megabytes", 4096, sum(row["mb"] for row in data["rows"]))
check("sizes-of-the-parts", {"apps": 400, "desktop": 110, "services": 130, "shared": 640, "cache": 340, "squeezed": 100,
                             "kernel": 200, "free": 2080, "reserved": 96}, {key: row["bytes"] // MIB for key, row in rows.items()})
check("megabytes", {"apps": 400, "desktop": 110, "services": 130, "shared": 640, "cache": 340, "squeezed": 100, "kernel": 200,
                    "free": 2080, "reserved": 96}, {key: row["mb"] for key, row in rows.items()})
check("percentages", {"apps": 10, "desktop": 3, "services": 3, "shared": 16, "cache": 8, "squeezed": 2, "kernel": 5, "free": 51,
                      "reserved": 2}, {key: row["percent"] for key, row in rows.items()})
check("nothing-is-hidden-when-all-is-known", [False] * 9, [row["hidden"] for row in data["rows"]])
check("available-is-what-the-kernel-says", 2420 * MIB, data["available"])
check("squeezed-from", 300 * MIB, data["squeezed_from"])
check("apps-in-their-part", [("Web browser", 300 * MIB), ("Terminal", 100 * MIB)], rows["apps"]["parts"])
check("desktop-parts", [(t.program_label("labwc", 1), 60 * MIB), (t.program_label("waybar", 1), 30 * MIB),
                        (t.program_label("pipewire", 1), 20 * MIB)], rows["desktop"]["parts"])
check("services-parts", [(t.program_label("systemd-journal", 1), 40 * MIB), (t.program_label("NetworkManager", 1), 25 * MIB),
                         (t.program_label("polkitd", 1), 10 * MIB), ("Smaller ones, and what cannot be told apart", 55 * MIB)],
      rows["services"]["parts"])
check("shared-parts", [(t.FOLDER_NAMES["/run/live/overlay"], 500 * MIB), (t.FOLDER_NAMES["/tmp"], 20 * MIB),
                       (t.FOLDER_NAMES["/dev/shm"], 10 * MIB),
                       ("Shared between programs and the graphics chip (pictures of windows, sound and the like)", 110 * MIB)],
      rows["shared"]["parts"])
check("cache-parts", [("Copies of files that were read", 300 * MIB), ("Disk buffers", 40 * MIB)], rows["cache"]["parts"])
check("core-parts", [("Data that the system keeps for itself", 50 * MIB),
                     ("Caches of file and folder names (given back when needed)", 80 * MIB),
                     ("Stacks of the running programs", 10 * MIB), ("Tables that say where each program's memory is", 20 * MIB),
                     ("Data of each processor", 5 * MIB), ("Drivers (screen, network, disks) and what is not told apart", 35 * MIB)],
      rows["kernel"]["parts"])
check("parts-of-a-part-add-up-to-it", [], [key for key, row in rows.items() if row["parts"] and key != "squeezed"
                                            and sum(size for _title, size in row["parts"]) != row["bytes"]])
check("every-part-says-what-it-is-for", [], [row["key"] for row in data["rows"] if len(row["about"]) < 30])
every_word = ([row["title"] + " " + row["about"] + " " + " ".join(title for title, _size in row["parts"]) for row in data["rows"]]
              + [" ".join(words) for words in t.PROGRAM_NAMES.values()] + list(t.FOLDER_NAMES.values())
              + [" ".join(words) for _start, words in t.PROGRAM_FAMILIES]
              + [title + " " + about for _key, title, about in t.MEMORY_PARTS])
check("no-other-systems-name-in-the-words", [], [words for words in every_word if OTHER_SYSTEMS.search(words)])

# where the memory facts cannot be read there is no answer (and no failure)
t.MEMINFO = os.path.join(WORK, "no-meminfo")
check("no-memory-facts-no-answer", None, t.breakdown())
t.MEMINFO = os.path.join(M, "meminfo")

# large pages that are kept back are told apart in the core
machine(os.path.join(WORK, "m-huge"), facts={"Hugetlb": 30, "Mem_Free": 2050})
point(os.path.join(WORK, "m-huge"))
huge = rows_of(t.breakdown(statvfs=fake_statvfs))
check("large-pages-are-a-part-of-the-core", ("Memory kept back as large pages", 30 * MIB), huge["kernel"]["parts"][-2])

# where the pieces and the compressed store cannot be read: those parts are left out, and the whole is the total
machine(os.path.join(WORK, "m2"), blocks=False, zram=False)
point(os.path.join(WORK, "m2"))
data = t.breakdown(statvfs=fake_statvfs)
rows = rows_of(data)
check("without-pieces-the-whole-is-the-total", 4000 * MIB, data["total"])
check("without-pieces-nothing-is-set-aside", (0, True), (rows["reserved"]["bytes"], rows["reserved"]["hidden"]))
check("without-a-compressed-store-it-is-left-out", (0, True), (rows["squeezed"]["bytes"], rows["squeezed"]["hidden"]))
check("without-those-the-shares-still-add-up", (100, 4000 * MIB), (sum(row["percent"] for row in data["rows"]),
                                                                   sum(row["bytes"] for row in data["rows"])))
check("without-those-the-core-has-what-the-compressed-store-had", 300, rows["kernel"]["bytes"] // MIB)

# the phone system is one of the apps: its programs are not counted twice, and what it holds is taken like an app's
machine(os.path.join(WORK, "m3"), facts={"Mem_Free": 1680, "Mem_Available": 2020, "Shmem": 720, "AnonPages": 820})
phone = os.path.join(WORK, "m3", "phone")
write(os.path.join(phone, "memory.current"), "%d\n" % (500 * MIB))
write(os.path.join(phone, "memory.stat"), "anon %d\nfile %d\nshmem %d\n" % (300 * MIB, 100 * MIB, 20 * MIB))
write(os.path.join(phone, "cgroup.procs"), "")
write(os.path.join(phone, "init.scope", "cgroup.procs"), "700\n701\n")
write(os.path.join(phone, "cpu.stat"), "usage_usec 1\n")
process(os.path.join(WORK, "m3", "proc"), 700, "phone-process", UID, 250)
process(os.path.join(WORK, "m3", "proc"), 701, "phone-other", OTHER, 40)
point(os.path.join(WORK, "m3"))
t.PHONE = phone
data = t.breakdown(statvfs=fake_statvfs)
rows = rows_of(data)
check("phone-system-is-one-of-the-apps", ["Phone system (with all its apps)", "Terminal", "Web browser"],
      sorted(title for title, _size in rows["apps"]["parts"]))
check("phone-processes-are-not-counted-twice", False, any("phone-" in title for title, _size in rows["desktop"]["parts"] + rows["services"]["parts"]))
check("phone-system-takes-what-it-holds-less-the-copies", (500 - 80) * MIB, dict(rows["apps"]["parts"])["Phone system (with all its apps)"])
check("with-the-phone-the-parts-still-add-up", (4096 * MIB, 100), (sum(row["bytes"] for row in data["rows"]), sum(row["percent"] for row in data["rows"])))
check("with-the-phone-sizes-of-the-parts", {"apps": 820, "desktop": 110, "services": 130, "shared": 640, "cache": 320,
                                              "squeezed": 100, "kernel": 200, "free": 1680, "reserved": 96},
      {key: row["bytes"] // MIB for key, row in rows.items()})

# numbers that overlap: what is only an estimate gives way, and everything still adds up
for name, changes in (("more-than-used", dict(Mem_Free=3500)), ("no-cache", dict(Buffers=0, Cached=0, Shmem=0)),
                      ("huge-shared", dict(Shmem=3000, Cached=3500)), ("anon-over-everything", dict(AnonPages=3900)),
                      ("free-over-total", dict(Mem_Free=9000))):
    root = os.path.join(WORK, "over-" + name)
    machine(root, facts=changes)
    point(root)
    data = t.breakdown(statvfs=fake_statvfs)
    parts = [row["bytes"] for row in data["rows"]]
    check("overlap-%s-adds-up" % name, (4096 * MIB, 100, True),
          (sum(parts), sum(row["percent"] for row in data["rows"]), all(part >= 0 for part in parts)))
point(os.path.join(WORK, "over-more-than-used"))
rows = rows_of(t.breakdown(statvfs=fake_statvfs))
check("overlap-the-estimates-give-way-first", (0, 0, 0, 0), (rows["kernel"]["bytes"], rows["cache"]["bytes"], rows["shared"]["bytes"],
                                                            rows["services"]["bytes"]))
check("overlap-the-free-part-is-kept", 3500 * MIB, rows["free"]["bytes"])
point(M)

# ---- the program itself: --memory ------------------------------------------------------------------------------------------


def run(*args, root=M):
    env = {"PATH": "/usr/bin:/bin", "HOME": WORK, "PERSONAL_OS_MEMINFO": os.path.join(root, "meminfo"),
           "PERSONAL_OS_PROC": os.path.join(root, "proc"), "PERSONAL_OS_CGROUP": os.path.join(root, "cg"),
           "PERSONAL_OS_PHONE_CGROUP": os.path.join(root, "no-phone"), "PERSONAL_OS_ZRAM": os.path.join(root, "zram"),
           "PERSONAL_OS_MEMORY_BLOCKS": os.path.join(root, "blocks"), "PERSONAL_OS_MOUNTS": os.path.join(root, "mounts"),
           "PERSONAL_OS_APPLICATIONS": os.path.join(WORK, "no-menu")}
    done = subprocess.run([sys.executable, PROGRAM] + list(args), env=env, capture_output=True, text=True, timeout=60)
    return done.returncode, done.stdout, done.stderr


write(os.path.join(M, "mounts"), "")
code, out, err = run("--memory")
lines = out.splitlines()
tops = [line for line in lines if not line.startswith("  ") and not line.startswith("total|")]
check("memory-text-exit", (0, ""), (code, err))
check("memory-text-the-parts", ["apps", "desktop", "services", "shared", "cache", "squeezed", "kernel", "free", "reserved"],
      [line.split("|")[0] for line in tops])
check("memory-text-a-line", "apps|Apps|400|10", lines[0])
check("memory-text-what-a-part-is-made-of", ["  Web browser|300", "  Terminal|100"], lines[1:3])
check("memory-text-the-whole", "total|All of the memory|4096|100", lines[-1])
check("memory-text-shares-add-up", 100, sum(int(line.split("|")[3]) for line in tops))
check("memory-text-sizes-add-up", 4096, sum(int(line.split("|")[2]) for line in tops))
check("memory-text-no-other-systems-name", [], [line for line in lines if OTHER_SYSTEMS.search(line)])
check("memory-text-no-line-breaks-the-format", [], [line for line in lines if line.count("|") not in (1, 3)])
code, out, err = run("--memory", root=os.path.join(WORK, "m2"))
check("memory-text-without-pieces-or-compressed-store", (0, False, False), (code, "reserved|" in out, "squeezed|" in out))
code, out, err = run("--memory", root=os.path.join(WORK, "no-such"))
check("memory-text-where-memory-cannot-be-read", (1, "", True), (code, out, "cannot be read" in err))
code, out, err = run("--memory", "extra")
check("memory-text-with-more-words-is-wrong-use", 2, code)
code, out, err = run("--help")
check("help-tells-about-it", (0, True, True), (code, "--memory" in out, "add up to 100" in out))
code, out, err = run("--list")
check("the-list-of-apps-is-as-before", ["app-personalos-chromium-2101.scope|Web browser|300|0|running",
                                         "app-personalos-foot-2333.scope|Terminal|100|0|running"], out.splitlines())

print("memory-test: %d failed" % len(FAILURES) if FAILURES else "memory-test: all passed")
shutil.rmtree(WORK, ignore_errors=True)
sys.exit(1 if FAILURES else 0)
