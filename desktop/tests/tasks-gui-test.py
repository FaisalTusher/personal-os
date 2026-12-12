#!/usr/bin/python3
"""Opens the Apps and memory window on a virtual screen, on a made-up computer (made-up copies of the kernel's files in a
folder), and checks that it shows all of the memory in parts that add up to 100 %: the nine parts and what each is for,
the apps one by one inside the first part, the buttons that open the parts, that it follows the computer while it is open,
and that a part that cannot be worked out never stops the list of apps. Run by run-tests.sh when GTK and Xvfb are there:
    xvfb-run -a python3 tasks-gui-test.py TASKS-PROGRAM WORK-FOLDER

Every line it prints is "ok NAME" or a line that says what was wrong."""
import importlib.machinery
import importlib.util
import os
import re
import sys
import time
import types

sys.dont_write_bytecode = True
tasks_path, work = sys.argv[1:3]
MIB = 1048576
UID = os.getuid()
OTHER = UID + 1000
SYSTEM = 0 if UID != 0 else 1
DOT = "\u00b7"


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


def process(root, pid, name, uid, anon):
    write(os.path.join(root, "proc", str(pid), "status"),
          "Name:\t%s\nUid:\t%d\t%d\t%d\t%d\nRssAnon:\t%d kB\n" % (name, uid, uid, uid, uid, anon * 1024))
    write(os.path.join(root, "proc", str(pid), "cmdline"), name)


def scope(root, name, pid, current, anon, file, shmem):
    folder = os.path.join(root, "cg", "app-personalos-%s-%d.scope" % (name, pid))
    write(os.path.join(folder, "cgroup.procs"), "%d\n" % pid)
    write(os.path.join(folder, "memory.current"), "%d\n" % (current * MIB))
    write(os.path.join(folder, "memory.stat"), "anon %d\nfile %d\nshmem %d\n" % (anon * MIB, file * MIB, shmem * MIB))
    write(os.path.join(folder, "memory.swap.current"), "0\n")
    write(os.path.join(folder, "cgroup.events"), "populated 1\nfrozen 0\n")
    write(os.path.join(folder, "cpu.weight"), "100\n")
    write(os.path.join(folder, "cpu.stat"), "usage_usec 100\n")
    process(root, pid, name, UID, 5)


def meminfo(root, **mib):
    base = dict(MemTotal=4000, MemFree=2080, MemAvailable=2420, Buffers=40, Cached=1000, Shmem=700, AnonPages=520,
                SReclaimable=80, SUnreclaim=50, KernelStack=10, PageTables=20, Percpu=5, Zswap=0, Zswapped=0)
    base.update(mib)
    write(os.path.join(root, "meminfo"), "".join("%s: %d kB\n" % (name, int(size * 1024)) for name, size in base.items()))


# A made-up computer with 4096 MiB (4000 for use). What it holds (the same as in memory-test.py):
#   apps 300 + 100 = 400, desktop 110, system programs 130, shared 640, copies of files 340, squeezed 100, core 200,
#   free 2080, set aside 96
M = os.path.join(work, "m")
meminfo(M)
scope(M, "chromium", 2101, 400, 200, 150, 50)
scope(M, "foot", 2333, 120, 80, 30, 10)
for pid, name, uid, anon in ((300, "labwc", UID, 60), (301, "waybar", UID, 30), (302, "pipewire", UID, 20),
                             (400, "NetworkManager", OTHER, 25), (401, "systemd-journal", OTHER, 40), (402, "polkitd", SYSTEM, 10)):
    process(M, pid, name, uid, anon)
write(os.path.join(M, "blocks", "block_size_bytes"), "8000000\n")
for number in range(32):
    write(os.path.join(M, "blocks", "memory%d" % number, "state"), "online\n")
write(os.path.join(M, "zram", "zram0", "mm_stat"), "%d %d %d 0 0 0 0 0 0\n" % (300 * MIB, 90 * MIB, 100 * MIB))
write(os.path.join(M, "mounts"), "tmpfs /run/live/overlay tmpfs rw 0 0\ntmpfs /tmp tmpfs rw 0 0\ntmpfs /dev/shm tmpfs rw 0 0\n")
os.makedirs(os.path.join(M, "no-phone"), exist_ok=True)
os.environ.update({"PERSONAL_OS_MEMINFO": os.path.join(M, "meminfo"), "PERSONAL_OS_PROC": os.path.join(M, "proc"),
                   "PERSONAL_OS_CGROUP": os.path.join(M, "cg"), "PERSONAL_OS_PHONE_CGROUP": os.path.join(M, "no-phone"),
                   "PERSONAL_OS_ZRAM": os.path.join(M, "zram"), "PERSONAL_OS_MEMORY_BLOCKS": os.path.join(M, "blocks"),
                   "PERSONAL_OS_MOUNTS": os.path.join(M, "mounts"), "PERSONAL_OS_APPLICATIONS": os.path.join(work, "no-menu")})

loader = importlib.machinery.SourceFileLoader("tasks", tasks_path)
spec = importlib.util.spec_from_loader("tasks", loader)
t = importlib.util.module_from_spec(spec)
loader.exec_module(t)

import gi  # noqa: E402

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

OTHER_SYSTEMS = re.compile(r"(^|[^A-Za-z0-9_])(Debian|Ubuntu|Linux|GNU|Windows|Android|macOS|MacOS|iOS|iPadOS|iPhone|Fedora|openSUSE|"
                           r"FreeBSD|OpenBSD|NetBSD|ChromeOS|CentOS|LineageOS|Mac OS|OS X|Red Hat|Chrome OS)([^A-Za-z0-9_]|$)")
FAILED = []


def check(name, expected, actual):
    if expected == actual:
        print("ok %s" % name)
    else:
        FAILED.append(name)
        print("FAIL %s:\n  expected: %r\n  actual:   %r" % (name, expected, actual))


def pump(seconds):
    end = time.time() + seconds
    while time.time() < end:
        while Gtk.events_pending():
            Gtk.main_iteration()
        time.sleep(0.02)


def walk(widget):
    yield widget
    if isinstance(widget, Gtk.Container):
        for child in widget.get_children():
            yield from walk(child)


def texts(widget):
    """every word that the window shows or holds: labels and buttons"""
    found = []
    for part in walk(widget):
        if isinstance(part, Gtk.Button):
            found.append(part.get_label() or "")
        elif isinstance(part, Gtk.Label):
            found.append(part.get_text())
    return found


def mib(total, used):
    return types.SimpleNamespace(f_blocks=total * 256, f_bfree=(total - used) * 256, f_frsize=4096)


FOLDERS = {"/run/live/overlay": mib(3000, 500), "/tmp": mib(200, 20), "/dev/shm": mib(100, 10)}


def fake_statvfs(path):
    if path not in FOLDERS:
        raise OSError("gone")
    return FOLDERS[path]


original_breakdown = t.breakdown
t.breakdown = lambda listed=None, statvfs=None: original_breakdown(listed, fake_statvfs)

if not Gtk.init_check(None)[0]:
    print("FAIL no screen to show a window on")
    sys.exit(1)
w = t.Tasks((Gtk, GLib, Gdk), None)
pump(0.5)
KEYS = ["apps", "desktop", "services", "shared", "cache", "squeezed", "kernel", "free", "reserved"]
R = w.memory_rows


def shown(row):
    return row.box.get_mapped()


def size_text(key):
    return R[key].size.get_text()


def percent(key):
    found = re.search(r"(\d+) %$", size_text(key))
    return int(found.group(1)) if found else None


def parts_lines(key):
    return [[label.get_text() for label in line.get_children()] for line in R[key].parts_box.get_children()]


def click(button):
    button.emit("clicked")
    pump(0.2)


# ---- the window ----------------------------------------------------------------------------------------------------------
check("title", "Apps and memory", w.window.get_title())
check("window-is-shown", True, w.window.get_mapped())
check("the-nine-parts-in-order", KEYS, list(R))
check("every-part-is-shown", [True] * 9, [shown(R[key]) for key in KEYS])
check("every-part-shows-its-name-and-what-it-is-for", [], [key for key in KEYS if not (R[key].about.get_mapped() and R[key].about.get_text()
                                                                                      and R[key].size.get_mapped())])
check("the-names-of-the-parts", [title for _key, title, _about in t.MEMORY_PARTS],
      [row.box.get_children()[0].get_children()[0].get_text() for row in R.values()])
check("every-part-has-a-bar", [True] * 9, [R[key].bar.get_mapped() for key in KEYS])
check("the-list-of-apps-is-inside-the-first-part", (True, True), (w.list.get_parent() is R["apps"].parts_box,
                                                                   R["apps"].parts_box.get_parent() is R["apps"].box))
check("the-list-has-the-style-that-lets-it-be-seen-on-the-card", True, w.list.get_style_context().has_class("apps-list"))
check("the-first-part-is-open-at-first", (True, True, "Hide"), (R["apps"].parts_box.get_mapped(), w.list.get_mapped(), R["apps"].button.get_label()))
check("the-other-parts-are-closed-at-first", [False] * 8, [R[key].parts_box.get_mapped() for key in KEYS[1:]])
check("parts-that-have-something-to-tell-have-a-button", {"desktop": True, "services": True, "shared": True, "cache": True,
                                                            "squeezed": False, "kernel": True, "free": False, "reserved": False},
      {key: R[key].button.get_visible() for key in KEYS[1:]})
check("the-buttons-say-details", ["Details"] * 5, [R[key].button.get_label() for key in ("desktop", "services", "shared", "cache", "kernel")])

# ---- the apps in the first part --------------------------------------------------------------------------------------------
check("two-apps-in-the-list", ["Web browser", "Terminal"], [row.parts[0].get_text() for row in w.list.get_children()])
check("the-apps-are-shown", [True, True], [row.get_mapped() for row in w.list.get_children()])
check("what-an-app-takes", ["300 MB of memory, 0 % of the processor", "100 MB of memory, 0 % of the processor"],
      [row.parts[1].get_text() for row in w.list.get_children()])
check("an-app-has-its-buttons", [["Sleep", "Make fast", "Close"]] * 2,
      [[button.get_label() for button in row.parts[2:] if button.get_visible()] for row in w.list.get_children()])

# ---- the numbers -----------------------------------------------------------------------------------------------------------
check("sizes-and-shares", {"apps": "400 MB %s 10 %%" % DOT, "desktop": "110 MB %s 3 %%" % DOT, "services": "130 MB %s 3 %%" % DOT,
                           "shared": "640 MB %s 16 %%" % DOT, "cache": "340 MB %s 8 %%" % DOT, "squeezed": "100 MB %s 2 %%" % DOT,
                           "kernel": "200 MB %s 5 %%" % DOT, "free": "2.0 GB %s 51 %%" % DOT, "reserved": "96 MB %s 2 %%" % DOT},
      {key: size_text(key) for key in KEYS})
check("the-shares-shown-add-up-to-100", 100, sum(percent(key) for key in KEYS))
check("the-top-line", "1.6 GB of 4.0 GB of memory in use, 2.4 GB available", w.summary.get_text())
check("the-bar-on-top-is-what-is-in-use", True, abs(w.level.get_value() - 100.0 * (4096 - 2420) / 4096) < 0.5)
check("the-bars-of-the-parts-are-their-shares-of-the-whole", True,
      all(abs(R[key].bar.get_value() - {"apps": 400, "desktop": 110, "services": 130, "shared": 640, "cache": 340, "squeezed": 100,
                                        "kernel": 200, "free": 2080, "reserved": 96}[key] * 100.0 / 4096) < 0.5 for key in KEYS))
check("free-says-what-is-available", True, "Available to programs: 2.4 GB" in R["free"].about.get_text())
check("the-compressed-store-says-what-is-in-it", True, "Right now it holds 300 MB, squeezed into 100 MB of memory." in R["squeezed"].about.get_text())
check("the-bottom-line-says-that-the-parts-add-up", True, "add up to the whole" in w.note.get_text())

# ---- the buttons ------------------------------------------------------------------------------------------------------------
click(R["shared"].button)
check("a-part-opens", (True, "Hide"), (R["shared"].parts_box.get_mapped(), R["shared"].button.get_label()))
shared_lines = parts_lines("shared")
check("what-the-shared-part-is-made-of", [t.FOLDER_NAMES["/run/live/overlay"], t.FOLDER_NAMES["/tmp"], t.FOLDER_NAMES["/dev/shm"],
                                          "Shared between programs and the graphics chip (pictures of windows, sound and the like)"],
      [line[0] for line in shared_lines])
check("and-how-much", ["500 MB", "20 MB", "10 MB", "110 MB"], [line[1] for line in shared_lines])
check("the-lines-are-shown", True, all(label.get_mapped() for line in R["shared"].parts_box.get_children() for label in line.get_children()))
click(R["shared"].button)
check("a-part-closes", (False, "Details"), (R["shared"].parts_box.get_mapped(), R["shared"].button.get_label()))
click(R["apps"].button)
check("the-first-part-closes-with-its-list", (False, False, "Details"), (R["apps"].parts_box.get_mapped(), w.list.get_mapped(), R["apps"].button.get_label()))
click(R["apps"].button)
check("and-opens-again", (True, True, "Hide"), (R["apps"].parts_box.get_mapped(), w.list.get_mapped(), R["apps"].button.get_label()))
for key in ("desktop", "services", "cache", "kernel", "shared"):
    click(R[key].button)
check("what-the-desktop-is-made-of", [(t.program_label("labwc", 1), "60 MB"), (t.program_label("waybar", 1), "30 MB"),
                                       (t.program_label("pipewire", 1), "20 MB")], [tuple(line) for line in parts_lines("desktop")])
check("what-the-system-programs-are-made-of", [(t.program_label("systemd-journal", 1), "40 MB"), (t.program_label("NetworkManager", 1), "25 MB"),
                                                (t.program_label("polkitd", 1), "10 MB"), ("Smaller ones, and what cannot be told apart", "55 MB")],
      [tuple(line) for line in parts_lines("services")])
check("what-the-copies-of-files-are", [("Copies of files that were read", "300 MB"), ("Disk buffers", "40 MB")],
      [tuple(line) for line in parts_lines("cache")])
check("what-the-core-is-made-of", ["50 MB", "80 MB", "10 MB", "20 MB", "5 MB", "35 MB"], [line[1] for line in parts_lines("kernel")])
check("each-part-adds-up-to-the-part", [], [key for key in ("desktop", "services", "cache", "kernel", "shared")
                                           if sum(int(re.match(r"(\d+) MB", line[1]).group(1)) for line in parts_lines(key))
                                           != int(re.match(r"(\d+) MB", size_text(key)).group(1))])
words = texts(w.window)
check("no-other-systems-name-in-the-window", [], [line for line in words if OTHER_SYSTEMS.search(line)])
check("nothing-in-the-window-says-none", [], [line for line in words if "None" in line.split()])

# ---- a part grows, an app goes ---------------------------------------------------------------------------------------------
before = [len(R[key].parts_box.get_children()) for key in KEYS]
w.refresh()
w.refresh()
check("looking-again-does-not-repeat-the-lines", before, [len(R[key].parts_box.get_children()) for key in KEYS])
meminfo(M, MemFree=1080, MemAvailable=1420, Cached=2000, Shmem=1700)
os.rename(os.path.join(M, "cg", "app-personalos-foot-2333.scope"), os.path.join(work, "foot-away"))
w.refresh()
pump(0.2)
check("a-grown-part-shows-its-new-size", "1.6 GB %s 40 %%" % DOT, size_text("shared"))
check("an-app-that-ends-leaves-the-list", ["Web browser"], [row.parts[0].get_text() for row in w.list.get_children()])
check("and-the-first-part-takes-less", True, size_text("apps").startswith("300 MB"))
check("the-shares-still-add-up-to-100", 100, sum(percent(key) for key in KEYS))
check("the-top-line-follows", "2.6 GB of 4.0 GB of memory in use, 1.4 GB available", w.summary.get_text())
check("the-shared-lines-follow", ["500 MB", "20 MB", "10 MB", "1.1 GB"], [line[1] for line in parts_lines("shared")])
os.rename(os.path.join(work, "foot-away"), os.path.join(M, "cg", "app-personalos-foot-2333.scope"))
meminfo(M)
w.refresh()
check("an-app-that-comes-back-is-listed-again", ["Web browser", "Terminal"], [row.parts[0].get_text() for row in w.list.get_children()])
check("and-the-parts-are-as-before", ("400 MB %s 10 %%" % DOT, "640 MB %s 16 %%" % DOT), (size_text("apps"), size_text("shared")))

# ---- the phone system is one more line in the list --------------------------------------------------------------------------
phone = os.path.join(work, "phone")
write(os.path.join(phone, "memory.current"), "%d\n" % (500 * MIB))
write(os.path.join(phone, "memory.stat"), "anon %d\nfile %d\nshmem %d\n" % (300 * MIB, 100 * MIB, 20 * MIB))
write(os.path.join(phone, "cgroup.procs"), "")
write(os.path.join(phone, "cpu.stat"), "usage_usec 1\n")
t.PHONE = phone
meminfo(M, MemFree=1660, MemAvailable=2000, Shmem=720, AnonPages=820, Cached=1020)
w.refresh()
check("the-phone-system-is-one-of-the-apps", ["Phone system (with all its apps)", "Terminal", "Web browser"],
      sorted(row.parts[0].get_text() for row in w.list.get_children()))
phone_row = next(row for row in w.list.get_children() if row.parts[0].get_text().startswith("Phone"))
check("the-phone-system-can-only-be-stopped", ["Stop"], [button.get_label() for button in phone_row.parts[2:] if button.get_visible()])
check("the-first-part-holds-the-phone-system-too", True, size_text("apps").startswith("820 MB"))
t.PHONE = os.path.join(M, "no-phone")
meminfo(M)
w.refresh()
check("the-phone-system-leaves-the-list", ["Web browser", "Terminal"], [row.parts[0].get_text() for row in w.list.get_children()])

# ---- computers that cannot tell everything ----------------------------------------------------------------------------------
t.MEMORY_BLOCKS = os.path.join(work, "no-blocks")
t.ZRAM = os.path.join(work, "no-zram")
w.refresh()
pump(0.2)
check("without-pieces-and-a-compressed-store-those-parts-are-not-shown", [True, True, True, True, True, False, True, True, False],
      [shown(R[key]) for key in KEYS])
check("and-the-rest-still-adds-up-to-100", 100, sum(percent(key) for key in KEYS if shown(R[key])))
check("and-the-whole-is-what-the-system-can-count", "1.5 GB of 3.9 GB of memory in use, 2.4 GB available", w.summary.get_text())
t.MEMORY_BLOCKS = os.path.join(M, "blocks")
t.ZRAM = os.path.join(M, "zram")
w.refresh()
check("they-come-back-when-the-computer-tells", [True] * 9, [shown(R[key]) for key in KEYS])

# nothing can be read of the memory: only the apps are shown, and nothing fails
t.MEMINFO = os.path.join(work, "no-meminfo")
problem = ""
try:
    w.refresh()
except Exception as error:      # noqa: BLE001
    problem = repr(error)
pump(0.2)
check("without-the-memory-facts-the-window-does-not-fail", "", problem)
check("and-shows-only-the-apps", [True] + [False] * 8, [shown(R[key]) for key in KEYS])
check("and-the-apps-are-still-listed", ["Web browser", "Terminal"], [row.parts[0].get_text() for row in w.list.get_children()])
t.MEMINFO = os.path.join(M, "meminfo")
w.refresh()
check("the-parts-come-back", [True] * 9, [shown(R[key]) for key in KEYS])

# one part that cannot be worked out must not stop the list of apps
def broken(listed=None, statvfs=None):
    raise ValueError("a made-up fault")


t.breakdown = broken
os.rename(os.path.join(M, "cg", "app-personalos-foot-2333.scope"), os.path.join(work, "foot-away"))
problem = ""
try:
    w.refresh()
except Exception as error:      # noqa: BLE001
    problem = repr(error)
check("a-fault-in-the-parts-does-not-fail-the-window", "", problem)
check("the-list-of-apps-still-follows", ["Web browser"], [row.parts[0].get_text() for row in w.list.get_children()])
check("and-the-note-says-what-happened", True, "could not be shown: a made-up fault" in w.note.get_text())
check("and-only-the-apps-are-shown", [True] + [False] * 8, [shown(R[key]) for key in KEYS])
check("and-the-top-line-is-still-there", True, "of memory in use" in w.summary.get_text())
os.rename(os.path.join(work, "foot-away"), os.path.join(M, "cg", "app-personalos-foot-2333.scope"))
t.breakdown = lambda listed=None, statvfs=None: original_breakdown(listed, fake_statvfs)
w.refresh()
check("when-it-works-again-the-parts-are-back", [True] * 9, [shown(R[key]) for key in KEYS])

# ---- a computer whose memory is mostly files kept in memory (a live session that has been written to) ---------------------------
# Here a part that is big is open when the window opens, so that the answer to "where is my memory?" is on the screen at once.
B = os.path.join(work, "big")
meminfo(B, MemFree=100, MemAvailable=500, Cached=3100, Shmem=2900, AnonPages=520)
scope(B, "chromium", 2101, 400, 200, 150, 50)
scope(B, "foot", 2333, 120, 80, 30, 10)
for pid, name, uid, anon in ((300, "labwc", UID, 60), (301, "waybar", UID, 30), (302, "pipewire", UID, 20),
                             (400, "NetworkManager", OTHER, 25), (401, "systemd-journal", OTHER, 40), (402, "polkitd", SYSTEM, 10)):
    process(B, pid, name, uid, anon)
write(os.path.join(B, "blocks", "block_size_bytes"), "8000000\n")
for number in range(32):
    write(os.path.join(B, "blocks", "memory%d" % number, "state"), "online\n")
write(os.path.join(B, "zram", "zram0", "mm_stat"), "%d %d %d 0 0 0 0 0 0\n" % (300 * MIB, 90 * MIB, 100 * MIB))
write(os.path.join(B, "mounts"), "tmpfs /run/live/overlay tmpfs rw 0 0\n")
FOLDERS["/run/live/overlay"] = mib(3000, 2000)
t.MEMINFO, t.PROC = os.path.join(B, "meminfo"), os.path.join(B, "proc")
t.ZRAM, t.MEMORY_BLOCKS, t.MOUNTS = os.path.join(B, "zram"), os.path.join(B, "blocks"), os.path.join(B, "mounts")
os.environ["PERSONAL_OS_CGROUP"] = os.path.join(B, "cg")
w2 = t.Tasks((Gtk, GLib, Gdk), None)
pump(0.5)
R = w2.memory_rows
check("big-computer-the-shared-part-is-most-of-it", ("2.8 GB %s 69 %%" % DOT, "69 %"), (size_text("shared"), size_text("shared")[-4:]))
check("big-computer-the-big-part-is-open-at-first", (True, "Hide"), (R["shared"].parts_box.get_mapped(), R["shared"].button.get_label()))
check("big-computer-and-says-what-is-in-it", [t.FOLDER_NAMES["/run/live/overlay"], "Shared between programs and the graphics chip (pictures of windows, sound and the like)"],
      [line[0] for line in parts_lines("shared")])
check("big-computer-and-how-much", ["2.0 GB", "840 MB"], [line[1] for line in parts_lines("shared")])
check("big-computer-the-small-parts-stay-closed", [False] * 4, [R[key].parts_box.get_mapped() for key in ("desktop", "services", "cache", "kernel")])
check("big-computer-the-apps-are-open", True, R["apps"].parts_box.get_mapped())
check("big-computer-the-shares-add-up-to-100", 100, sum(percent(key) for key in KEYS))
check("big-computer-nothing-is-left-over", True, "available" in w2.summary.get_text() and "3.5 GB of 4.0 GB" in w2.summary.get_text())
w2.refresh()
click(R["shared"].button)
check("big-computer-a-part-that-was-open-closes-and-stays-closed", (False, "Details"), (R["shared"].parts_box.get_mapped(), R["shared"].button.get_label()))
w2.refresh()
check("big-computer-and-looking-again-does-not-open-it", False, R["shared"].parts_box.get_mapped())

print("tasks-gui-test: %d failed" % len(FAILED) if FAILED else "tasks-gui-test: all passed")
sys.exit(1 if FAILED else 0)
