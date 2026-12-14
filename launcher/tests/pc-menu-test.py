#!/usr/bin/python3
"""Tests of personal-os-pc-menu (the Start menu of the PC programs that were installed in the .exe drive) with a made-up
.exe drive: shortcuts as Wine's own shell writes them, and hostile ones (odd names, links in the place of files and
folders, too big, too small, not shortcuts at all, damaged ones). Run by run-tests.sh:
python3 pc-menu-test.py PERSONAL-OS-PC-MENU

Every line it prints is "ok NAME" or a line that says what was wrong ("FAIL NAME: ...")."""
import importlib.machinery
import importlib.util
import os
import random
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True     # the program is read from the tree that is made into the image: no cache folder next to it
PROGRAM = os.path.abspath(sys.argv[1])
TMP = tempfile.mkdtemp(prefix="pc-menu-test-")
os.chmod(TMP, 0o755)
BIN = os.path.join(TMP, "bin")
os.makedirs(BIN)
LOGS = os.path.join(TMP, "logs")
os.makedirs(LOGS)

loader = importlib.machinery.SourceFileLoader("pcmenu", PROGRAM)
spec = importlib.util.spec_from_loader("pcmenu", loader)
pcmenu = importlib.util.module_from_spec(spec)
loader.exec_module(pcmenu)

HEADER = pcmenu.HEADER
PROGRAMS = "ProgramData/Microsoft/Windows/Start Menu/Programs"    # the real folder names that Wine makes


def check(name, expected, actual):
    if expected == actual:
        print("ok %s" % name)
    else:
        print("FAIL %s: expected %r, got %r" % (name, expected, actual))


def script(name, text):
    path = os.path.join(BIN, name)
    with open(path, "w") as handle:
        handle.write("#!/bin/sh\n" + text)
    os.chmod(path, 0o755)


# stand-ins: the program that opens a shortcut (it writes down what it was asked), the notice program, and the program
# itself under the name that the entries use
script("open-app", 'printf "%s\\n" "$*" >> "%s/open-app.log"\n' % ("%s", LOGS))
script("notify-send", 'printf "%s\\n" "$*" >> "%s/notify.log"\n' % ("%s", LOGS))
os.symlink(PROGRAM, os.path.join(BIN, "personal-os-pc-menu"))


def log(name):
    try:
        with open(os.path.join(LOGS, name)) as handle:
            return handle.read()
    except OSError:
        return ""


def forget(name):
    try:
        os.unlink(os.path.join(LOGS, name))
    except OSError:
        pass


class Place:
    """one made-up home: a .exe drive, the folder of the entries and the list next to the drive"""
    counter = 0

    def __init__(self):
        Place.counter += 1
        self.home = os.path.join(TMP, "home%d" % Place.counter)
        self.data = os.path.join(self.home, ".local", "share")
        self.drive = os.path.join(self.data, "personal-os", "wine", "default")
        self.apps = os.path.join(self.data, "applications")
        os.makedirs(os.path.join(self.drive, "drive_c"))
        self.c = os.path.join(self.drive, "drive_c")

    def env(self, **more):
        env = {"PATH": BIN + ":/usr/bin:/bin", "HOME": self.home, "XDG_DATA_HOME": self.data,
               "PERSONAL_OS_PC_DRIVE": self.drive, "PERSONAL_OS_PC_APPLICATIONS": self.apps,
               "PERSONAL_OS_TEST_UID": "1000", "PERSONAL_OS_NO_NOTICE": "1",
               "PERSONAL_OS_OPEN_APP": os.path.join(BIN, "open-app")}
        env.update(more)
        return env

    def run(self, *args, **more):
        timeout = more.pop("timeout", 60)
        return subprocess.run([sys.executable, PROGRAM, *args], env=self.env(**more), capture_output=True, text=True,
                              timeout=timeout)

    def write(self, relative, data=b"", mode=0o644):
        path = os.path.join(self.c, relative)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as handle:
            handle.write(data)
        os.chmod(path, mode)
        return path

    def exe(self, relative):
        return self.write(relative, b"MZ" + bytes(60))

    def entries(self):
        """-> {file name: text} of the entries of the Start menu"""
        out = {}
        try:
            names = sorted(os.listdir(self.apps))
        except OSError:
            return out
        for name in names:
            with open(os.path.join(self.apps, name)) as handle:
                out[name] = handle.read()
        return out

    def names(self):
        found = []
        for text in self.entries().values():
            for line in text.split("\n"):
                if line.startswith("Name="):
                    found.append(line[5:])
        return sorted(found)


def link_info(target, wide=False, flags_value=1, suffix=""):
    """the part of a shortcut that tells where the program is, laid out as the format describes it (Wine's shell writes it
    with the short header)"""
    volume = struct.pack("<IIII", 17, 3, 0x1234abcd, 16) + b"\0"
    header_size = 36 if wide else 28
    base_ansi = target.encode("latin-1", "replace") + b"\0"
    suffix_ansi = suffix.encode("latin-1", "replace") + b"\0"
    volume_at = header_size
    base_at = volume_at + len(volume)
    suffix_at = base_at + len(base_ansi)
    position = suffix_at + len(suffix_ansi)
    wide_part = b""
    base_wide_at = suffix_wide_at = 0
    if wide:
        base_wide = target.encode("utf-16-le") + b"\0\0"
        suffix_wide = suffix.encode("utf-16-le") + b"\0\0"
        base_wide_at = position
        suffix_wide_at = position + len(base_wide)
        wide_part = base_wide + suffix_wide
    total = position + len(wide_part)
    head = struct.pack("<IIIIIII", total, header_size, flags_value, volume_at, base_at, 0, suffix_at)
    if wide:
        head += struct.pack("<II", base_wide_at, suffix_wide_at)
    return head + volume + base_ansi + suffix_ansi + wide_part


TEXT_FLAGS = (("name", 0x04), ("relative", 0x08), ("folder", 0x10), ("arguments", 0x20), ("icon", 0x40))


def lnk(target=None, wide=False, link_flags=1, idlist=b"\x14\x00\x1f\x50" + bytes(16) + b"\x00\x00", suffix="", extra=b"",
        texts=None, unicode_texts=True):
    """texts: the texts that follow the part that tells where the program is ("folder", "arguments", ...), each written with the
    number of its signs in front (a text that ends with a zero sign counts it, as Wine's shell writes them)"""
    header = bytearray(76)
    header[:20] = HEADER
    flags = 0x80 if unicode_texts else 0           # the strings are Unicode
    body = b""
    if idlist is not None:
        flags |= 1
        body += struct.pack("<H", len(idlist)) + idlist
    if target is not None:
        flags |= 2
        body += link_info(target, wide, link_flags, suffix)
    for name, bit in TEXT_FLAGS:
        if texts and name in texts:
            flags |= bit
    for name, bit in TEXT_FLAGS:
        if texts and name in texts:
            raw = texts[name].encode("utf-16-le") if unicode_texts else texts[name].encode("latin-1", "replace")
            body += struct.pack("<H", len(raw) // (2 if unicode_texts else 1)) + raw
    header[20:24] = struct.pack("<I", flags)
    return bytes(header) + body + extra


# ---- what a shortcut says ------------------------------------------------------------------------------------------
check("target-short-header", "C:\\Program Files\\7-Zip\\7zFM.exe", pcmenu.target_of(lnk("C:\\Program Files\\7-Zip\\7zFM.exe")))
check("target-long-header-unicode", "C:\\Programme\\Übung\\tool.exe", pcmenu.target_of(lnk("C:\\Programme\\Übung\\tool.exe", wide=True)))
check("target-with-the-suffix-part", "C:\\Program Files\\App\\app.exe",
      pcmenu.target_of(lnk("C:\\Program Files\\App\\", suffix="app.exe")))
check("target-flag-zero-still-read", "C:\\a\\b.exe", pcmenu.target_of(lnk("C:\\a\\b.exe", link_flags=0)))
check("target-none-without-the-part", None, pcmenu.target_of(lnk(None)))
check("target-none-without-a-list-either", None, pcmenu.target_of(lnk(None, idlist=None)))
check("target-without-a-list-of-places", "C:\\x\\y.exe", pcmenu.target_of(lnk("C:\\x\\y.exe", idlist=None)))
check("target-none-for-a-text", None, pcmenu.target_of(b"hello" * 40))
check("target-none-for-the-header-alone", None, pcmenu.target_of(bytes(HEADER) + bytes(56)))
check("target-control-signs-are-dropped", "C:\\a\\b.exe", pcmenu.target_of(lnk("C:\\a\\\x07\x1bb.exe")))
check("target-parts", ["Program Files", "7-Zip", "7zFM.exe"], pcmenu.windows_parts("C:\\Program Files\\7-Zip\\7zFM.exe"))
check("target-parts-lower-case-drive-and-slashes", ["a", "b.exe"], pcmenu.windows_parts("c:/a//b.exe"))
check("target-parts-other-drive", None, pcmenu.windows_parts("D:\\a\\b.exe"))
check("target-parts-no-drive", None, pcmenu.windows_parts("a\\b.exe"))
check("target-parts-dotdot", None, pcmenu.windows_parts("C:\\a\\..\\..\\etc\\passwd"))
check("target-parts-dot", None, pcmenu.windows_parts("C:\\a\\.\\b.exe"))
check("target-parts-root-only", None, pcmenu.windows_parts("C:\\"))
check("target-parts-nothing", None, pcmenu.windows_parts(None))

# damaged shortcuts: whatever is wrong, the answer is "none" or a text, never a crash
rng = random.Random(20261213)
good = lnk("C:\\Program Files\\7-Zip\\7zFM.exe", wide=True)
crashed = 0
for round_number in range(3000):
    data = bytearray(good)
    kind = round_number % 4
    if kind == 0:
        for _ in range(rng.randint(1, 8)):
            data[rng.randrange(len(data))] = rng.randrange(256)
    elif kind == 1:
        data = data[:rng.randrange(len(data))]
    elif kind == 2:
        data[76 + rng.randrange(40):] = bytes(rng.randrange(256) for _ in range(rng.randint(0, 60)))
    else:
        at = 76 + rng.randrange(0, 60)
        data[at:at + 4] = struct.pack("<I", rng.choice([0, 1, 0xffffffff, 0x7fffffff, 28, 36, 200, 65536, rng.randrange(2 ** 32)]))
    try:
        found = pcmenu.target_of(bytes(data))
        if found is not None and not isinstance(found, str):
            crashed += 1
    except Exception:
        crashed += 1
check("target-3000-damaged-shortcuts-no-crash", 0, crashed)
check("target-a-text-without-end-sign", None, pcmenu.target_of(lnk("C:\\a\\b.exe")[:-6]))
very_long = pcmenu.target_of(lnk("C:\\" + "a" * 5000 + ".exe"))
check("target-very-long-is-cut-or-refused", True, very_long is None or len(very_long) <= 1024)

# ---- names -----------------------------------------------------------------------------------------------------------
clean = pcmenu.clean_name
check("name-plain", "7-Zip File Manager", clean("7-Zip File Manager"))
check("name-newline", "A B", clean("A\nB"))
check("name-carriage-return-and-tab", "A B C", clean("A\rB\tC"))
check("name-escape-sign", "A [31mB", clean("A\x1b[31mB"))
check("name-right-to-left-override", "A B", clean("A\u202eB"))
check("name-zero-width-space", "A B", clean("A\u200bB"))
check("name-line-separator", "A B", clean("A\u2028B"))
check("name-next-line-sign", "A B", clean("A\x85B"))
check("name-backslash", "A B", clean("A\\B"))
check("name-only-spaces", "", clean("   \u00a0 "))
check("name-cut-at-60", 60, len(clean("x" * 300)))
check("name-letters-of-other-languages-stay", "প্রোগ্রাম Übung 日本語", clean("প্রোগ্রাম  Übung\u3000日本語"))
check("name-percent-and-dollar-stay-in-the-name", "%f $(x) `y` 'z' \"w\" ;", clean("%f $(x) `y` 'z' \"w\" ;"))
check("name-private-use-and-unassigned", "A B C", clean("A\ue000B\U000e0001C"))

# ---- the entries -------------------------------------------------------------------------------------------------------
place = Place()
place.exe("Program Files/7-Zip/7zFM.exe")
place.write(PROGRAMS + "/7-Zip/7-Zip File Manager.lnk", lnk("C:\\Program Files\\7-Zip\\7zFM.exe"))
result = place.run("update")
check("update-exit", 0, result.returncode)
check("update-says-what-it-did", "1 PC program(s) in the Start menu, 1 entry made or changed\n", result.stdout)
found = place.entries()
check("one-entry", 1, len(found))
entry_name, text = next(iter(found.items()))
identifier = entry_name[len("personal-os-pc-"):-len(".desktop")]
check("entry-file-name-is-the-number", True, len(identifier) == 12 and all(sign in "0123456789abcdef" for sign in identifier))
check("entry-text", "\n".join([
    "[Desktop Entry]", "Type=Application", "Version=1.0", "Name=7-Zip File Manager",
    "Comment=A PC program. It runs in the sandbox.", "Exec=personal-os-pc-menu run " + identifier,
    "Icon=personal-os-pc-program", "Terminal=false", "StartupNotify=false", "Keywords=pc;program;exe;",
    "X-Personal-OS-PC-Menu=1", ""]), text)
check("entry-file-is-an-ordinary-file-for-everyone-to-read", 0o644, stat.S_IMODE(os.stat(os.path.join(place.apps, entry_name)).st_mode))
index = os.path.join(place.data, "personal-os", "wine", "menu.index")
check("list-of-entries-is-next-to-the-drive-not-in-it", True, os.path.exists(index) and not os.path.exists(os.path.join(place.drive, "menu.index")))
check("list-of-entries-is-private", 0o600, stat.S_IMODE(os.stat(index).st_mode))
result = place.run("list")
check("list-says-id-name-shortcut-program", "%s|7-Zip File Manager|drive_c/%s/7-Zip/7-Zip File Manager.lnk|C:\\Program Files\\7-Zip\\7zFM.exe\n"
      % (identifier, PROGRAMS), result.stdout)
check("list-changes-nothing", 1, len(place.entries()))

# a second update changes nothing
before = os.stat(os.path.join(place.apps, entry_name)).st_mtime_ns
time.sleep(0.02)
result = place.run("update")
check("second-update-says-nothing-changed", "1 PC program(s) in the Start menu, 0 entries made or changed\n", result.stdout)
check("second-update-leaves-the-file-alone", before, os.stat(os.path.join(place.apps, entry_name)).st_mtime_ns)

# the entry is made again when it was taken away
os.unlink(os.path.join(place.apps, entry_name))
place.run("update")
check("entry-is-made-again", 1, len(place.entries()))

# what the entry does: its own Exec line, as the menu runs it
forget("open-app.log")
exec_line = [line for line in place.entries()[entry_name].split("\n") if line.startswith("Exec=")][0][5:]
result = subprocess.run(["sh", "-c", exec_line], env=place.env(), capture_output=True, text=True, timeout=30)
check("entry-runs-the-shortcut-through-open-app", "-- %s/drive_c/%s/7-Zip/7-Zip File Manager.lnk\n" % (place.drive, PROGRAMS), log("open-app.log"))
check("entry-run-exit", 0, result.returncode)

# the program goes: so does the entry
os.unlink(os.path.join(place.c, PROGRAMS, "7-Zip", "7-Zip File Manager.lnk"))
result = place.run("update")
check("removed-program-says-none", "0 PC program(s) in the Start menu, 0 entries made or changed\n", result.stdout)
check("removed-program-removes-its-entry", [], list(place.entries()))
forget("open-app.log")
result = place.run("run", identifier)
check("removed-program-entry-run-exit", 4, result.returncode)
check("removed-program-entry-run-says-so", True, "is not there any more" in result.stderr)
check("removed-program-entry-run-starts-nothing", "", log("open-app.log"))

# ---- what is left out ----------------------------------------------------------------------------------------------------
place = Place()
place.exe("Program Files/Good/good.exe")
place.exe("Program Files/Good/unins000.exe")
good_target = lnk("C:\\Program Files\\Good\\good.exe")
for folder in ("Accessories", "Wine", "Startup", "System Tools", "Administrative Tools", "accessories"):
    place.write("%s/%s/Hidden %s.lnk" % (PROGRAMS, folder, folder), good_target)
place.write(PROGRAMS + "/Good/Good.lnk", good_target)
place.write(PROGRAMS + "/Good/Uninstall Good.lnk", lnk("C:\\Program Files\\Good\\unins000.exe"))
place.write(PROGRAMS + "/Good/Remove it.lnk", lnk("C:\\Program Files\\Good\\unins000.exe"))
place.write(PROGRAMS + "/Good/Good Help.lnk", lnk("C:\\Program Files\\Good\\good.chm"))
place.write(PROGRAMS + "/Good/Good Website.lnk", lnk("C:\\Program Files\\Good\\site.html"))
place.write(PROGRAMS + "/Good/Notepad.lnk", lnk("C:\\windows\\system32\\notepad.exe"))
place.write(PROGRAMS + "/Good/Control.lnk", lnk("C:\\WINDOWS\\system32\\control.exe"))
place.write(PROGRAMS + "/Good/Remove via the installer.lnk", lnk("C:\\windows\\system32\\msiexec.exe"))
# the name decides when the shortcut does not say what it starts
place.write(PROGRAMS + "/Other/Read me.lnk", lnk(None))
place.write(PROGRAMS + "/Other/Uninstall Other.lnk", lnk(None))
place.write(PROGRAMS + "/Other/Other Help.lnk", lnk(None))
place.write(PROGRAMS + "/Other/Other.lnk", lnk(None))
# a name with the letters of a word in it is not that word
place.exe("Program Files/Helper/helper.exe")
place.write(PROGRAMS + "/Helper/Helper Tool.lnk", lnk("C:\\Program Files\\Helper\\helper.exe"))
place.write(PROGRAMS + "/Helper/Manual Labor.lnk", lnk("C:\\Program Files\\Helper\\helper.exe"))
place.run("update")
check("what-is-left-out", ["Good", "Helper Tool", "Manual Labor", "Other"], place.names())

# one entry for each name; the first place in the order wins
place = Place()
place.exe("Program Files/Two/two.exe")
place.write(PROGRAMS + "/Two/Two.lnk", lnk("C:\\Program Files\\Two\\two.exe"))
place.write("users/me/Desktop/Two.lnk", lnk("C:\\Program Files\\Two\\two.exe"))
place.write("users/me/Desktop/TWO.lnk", lnk("C:\\Program Files\\Two\\two.exe"))
place.write("users/me/AppData/Roaming/Microsoft/Windows/Start Menu/Programs/Two Mine.lnk", lnk("C:\\Program Files\\Two\\two.exe"))
place.write("Documents and Settings/All Users/Start Menu/Programs/Three.lnk", lnk("C:\\Program Files\\Two\\two.exe"))
place.run("update")
check("one-entry-for-each-name", ["Three", "Two", "Two Mine"], place.names())

# letter case of the folders is the PC program's own
place = Place()
place.exe("Program Files/Case/case.exe")
place.write("programdata/MICROSOFT/windows/start menu/programs/Case.lnk", lnk("C:\\Program Files\\Case\\case.exe"))
place.run("update")
check("folders-in-any-letter-case", ["Case"], place.names())
forget("open-app.log")
found = place.entries()
exec_line = [line for line in next(iter(found.values())).split("\n") if line.startswith("Exec=")][0][5:]
subprocess.run(["sh", "-c", exec_line], env=place.env(), capture_output=True, text=True, timeout=30)
check("entry-of-a-folder-in-other-letter-case-runs-it", "-- %s/drive_c/programdata/MICROSOFT/windows/start menu/programs/Case.lnk\n" % place.drive, log("open-app.log"))

# ---- hostile names ------------------------------------------------------------------------------------------------------
place = Place()
place.exe("Program Files/X/x.exe")
target = lnk("C:\\Program Files\\X\\x.exe")
hostile = [
    "Evil\nExec=touch %s/pwned-newline" % TMP,
    "Evil\r\nExec=touch %s/pwned-crlf" % TMP,
    "Evil\n[Desktop Action Quit]\nExec=touch %s/pwned-group" % TMP,
    "$(touch %s/pwned-dollar)" % TMP,
    "`touch %s/pwned-tick`" % TMP,
    "%f %U %k",
    "a;b&c|d>e<f",
    "quote'quote\"quote",
    "Gov\u202e.lnk.exe",
    "  leading and trailing  ",
    "y" * 250,
    "\x1b[2Jescape",
]
for number, name in enumerate(hostile):
    place.write("%s/Hostile %d/%s.lnk" % (PROGRAMS, number, name), target)
result = place.run("update")
check("hostile-names-exit", 0, result.returncode)
check("hostile-names-all-have-an-entry", len(hostile), len(place.entries()))
problems = []
for entry_name, text in place.entries().items():
    lines = text.split("\n")
    kinds = [line.split("=", 1)[0] for line in lines if line]
    if kinds != ["[Desktop Entry]", "Type", "Version", "Name", "Comment", "Exec", "Icon", "Terminal", "StartupNotify", "Keywords", "X-Personal-OS-PC-Menu"]:
        problems.append("%s: the lines are %r" % (entry_name, kinds))
    if len([line for line in lines if line.startswith("Exec=")]) != 1:
        problems.append("%s: more than one Exec" % entry_name)
    if len(lines) != 12 or lines[-1] != "":
        problems.append("%s: %d lines" % (entry_name, len(lines)))
    if not lines[5].startswith("Exec=personal-os-pc-menu run ") or len(lines[5]) != len("Exec=personal-os-pc-menu run ") + 12:
        problems.append("%s: Exec line is %r" % (entry_name, lines[5]))
    if any(sign in text for sign in ("\r", "\x1b", "\u202e", "\u2028")):
        problems.append("%s: a control sign" % entry_name)
    if sum(1 for line in lines if line.startswith("[")) != 1:
        problems.append("%s: more than one group" % entry_name)
    if len(lines[3]) > len("Name=") + 60:
        problems.append("%s: name too long" % entry_name)
check("hostile-names-entries-keep-their-shape", [], problems)
check("hostile-names-nothing-was-run", [], [name for name in os.listdir(TMP) if name.startswith("pwned")])
for entry_name, text in place.entries().items():
    exec_line = [line for line in text.split("\n") if line.startswith("Exec=")][0][5:]
    subprocess.run(["sh", "-c", exec_line], env=place.env(), capture_output=True, text=True, timeout=30)
check("hostile-names-nothing-was-run-by-the-entries-either", [], [name for name in os.listdir(TMP) if name.startswith("pwned")])

# ---- links and other things that are not shortcuts -------------------------------------------------------------------------
place = Place()
place.exe("Program Files/Y/y.exe")
target = lnk("C:\\Program Files\\Y\\y.exe")
outside = os.path.join(TMP, "outside")
os.makedirs(os.path.join(outside, "Programs"))
for name in ("Outside Link Target.lnk",):
    with open(os.path.join(outside, name), "wb") as handle:
        handle.write(target)
with open(os.path.join(outside, "Programs", "Inside The Outside.lnk"), "wb") as handle:
    handle.write(target)
programs = os.path.join(place.c, PROGRAMS)
os.makedirs(programs)
os.symlink(os.path.join(outside, "Outside Link Target.lnk"), os.path.join(programs, "Symlinked Shortcut.lnk"))
os.symlink(os.path.join(outside, "Programs"), os.path.join(programs, "Symlinked Folder"))
os.symlink("/etc/passwd", os.path.join(programs, "Passwd.lnk"))
os.symlink(".", os.path.join(programs, "Loop"))
os.mkfifo(os.path.join(programs, "Fifo.lnk"))
os.makedirs(os.path.join(programs, "Folder.lnk"))
with open(os.path.join(programs, "Not A Shortcut.lnk"), "wb") as handle:
    handle.write(b"hello, I am text" * 20)
with open(os.path.join(programs, "Too Small.lnk"), "wb") as handle:
    handle.write(bytes(HEADER) + bytes(10))
with open(os.path.join(programs, "Too Big.lnk"), "wb") as handle:
    handle.write(target + bytes(65537 - len(target)))
with open(os.path.join(programs, "Just Big Enough.lnk"), "wb") as handle:
    handle.write(target + bytes(65536 - len(target)))
with open(os.path.join(programs, "Wrong Header.lnk"), "wb") as handle:
    handle.write(b"\x4d\x5a" + target[2:])
with open(os.path.join(programs, "Ordinary.Lnk"), "wb") as handle:
    handle.write(target)
with open(os.path.join(programs, "Not A Shortcut By Name"), "wb") as handle:
    handle.write(target)
os.makedirs(os.path.join(place.c, "users", "me", "AppData", "Roaming", "Microsoft", "Windows", "Start Menu"))
os.symlink(outside, os.path.join(place.c, "users", "me", "Desktop"))
os.symlink(os.path.join(outside, "Programs"), os.path.join(place.c, "users", "me", "AppData", "Roaming", "Microsoft", "Windows", "Start Menu", "Programs"))
started = time.time()
result = place.run("update", timeout=30)
check("odd-files-exit", 0, result.returncode)
check("odd-files-no-hang", True, time.time() - started < 20)
check("odd-files-only-the-real-shortcuts", ["Just Big Enough", "Ordinary"], place.names())

# a place that is itself a link is not entered
place = Place()
place.exe("Program Files/Y/y.exe")
os.makedirs(os.path.join(place.c, "ProgramData", "Microsoft"))
os.symlink(outside, os.path.join(place.c, "ProgramData", "Microsoft", "Windows"))
place.run("update")
check("a-start-menu-that-is-a-link-is-not-entered", [], place.names())
place = Place()
os.rmdir(place.c)
os.symlink(outside, place.c)
result = place.run("update")
check("a-drive-c-that-is-a-link-is-not-entered", [], place.names())
check("a-drive-c-that-is-a-link-exit", 0, result.returncode)

# an update that finds another one at work leaves it to that one
place = Place()
place.exe("Program Files/Y/y.exe")
place.write(PROGRAMS + "/Y.lnk", lnk("C:\\Program Files\\Y\\y.exe"))
import fcntl
busy = open(os.path.join(place.data, "personal-os", "wine", "menu.index.lock"), "a")
fcntl.flock(busy, fcntl.LOCK_EX)
result = place.run("update")
check("update-while-another-works-does-nothing", (0, [], ""), (result.returncode, list(place.entries()), result.stdout))
fcntl.flock(busy, fcntl.LOCK_UN)
busy.close()
result = place.run("update")
check("update-when-the-other-is-done-works", ["Y"], place.names())

# ---- limits ---------------------------------------------------------------------------------------------------------------------------
place = Place()
place.exe("Program Files/Z/z.exe")
target = lnk("C:\\Program Files\\Z\\z.exe")
for number in range(400):
    place.write("%s/App %03d.lnk" % (PROGRAMS, number), target)
started = time.time()
result = place.run("update", timeout=60)
check("many-shortcuts-are-cut-at-300", 300, len(place.entries()))
check("many-shortcuts-are-quick", True, time.time() - started < 30)
place = Place()
place.exe("Program Files/Z/z.exe")
deep = PROGRAMS + "/a/b/c/d/e/f/g/h"
place.write(PROGRAMS + "/a/b/Level 2.lnk", target)
place.write(PROGRAMS + "/a/b/c/d/e/Level 5.lnk", target)
place.write(PROGRAMS + "/a/b/c/d/e/f/Level 6.lnk", target)
place.write(deep + "/Level 8.lnk", target)
place.run("update")
check("folders-below-the-fifth-are-not-entered", ["Level 2", "Level 5"], place.names())

# ---- what is not ours, and what is --------------------------------------------------------------------------------------------------
place = Place()
place.exe("Program Files/Q/q.exe")
place.write(PROGRAMS + "/Q.lnk", lnk("C:\\Program Files\\Q\\q.exe"))
os.makedirs(place.apps)
with open(os.path.join(place.apps, "mine.desktop"), "w") as handle:
    handle.write("[Desktop Entry]\nName=Mine\n")
with open(os.path.join(place.apps, "personal-os-pc-000000000000.desktop"), "w") as handle:
    handle.write("[Desktop Entry]\nName=Looks like ours but has no mark\n")
os.symlink(os.path.join(place.apps, "mine.desktop"), os.path.join(place.apps, "personal-os-pc-111111111111.desktop"))
with open(os.path.join(place.apps, "personal-os-pc-222222222222.desktop"), "w") as handle:
    handle.write("[Desktop Entry]\nName=Old one of ours\nX-Personal-OS-PC-Menu=1\n")
place.run("update")
check("update-keeps-the-files-that-are-not-ours", ["Looks like ours but has no mark", "Mine", "Mine", "Q"], place.names())
check("update-removes-its-own-old-entries", False, os.path.exists(os.path.join(place.apps, "personal-os-pc-222222222222.desktop")))
check("update-leaves-a-link-with-its-name-alone", True, os.path.islink(os.path.join(place.apps, "personal-os-pc-111111111111.desktop")))
check("update-does-not-write-through-a-link-with-its-name", "[Desktop Entry]\nName=Mine\n", open(os.path.join(place.apps, "mine.desktop")).read())
place.run("clear")
check("clear-removes-all-of-its-own", ["Looks like ours but has no mark", "Mine", "Mine"], place.names())
check("clear-removes-the-list", False, os.path.exists(os.path.join(place.data, "personal-os", "wine", "menu.index")))

# no drive: nothing is made, and what is left over from a drive that is gone goes
place = Place()
shutil.rmtree(place.drive)
result = place.run("update")
check("no-drive-update-exit", 0, result.returncode)
check("no-drive-no-entries-folder-made", False, os.path.exists(place.apps))
place = Place()
place.exe("Program Files/Q/q.exe")
place.write(PROGRAMS + "/Q.lnk", lnk("C:\\Program Files\\Q\\q.exe"))
place.run("update")
shutil.rmtree(place.drive)
place.run("update")
check("drive-gone-entries-go", [], place.names())

# ---- running an entry ------------------------------------------------------------------------------------------------------------------
place = Place()
place.exe("Program Files/R/r.exe")
shortcut = place.write(PROGRAMS + "/R/R.lnk", lnk("C:\\Program Files\\R\\r.exe"))
place.run("update")
identifier = next(iter(place.entries()))[len("personal-os-pc-"):-len(".desktop")]
forget("open-app.log")
result = place.run("run", identifier)
check("run-opens-the-shortcut", "-- %s\n" % shortcut, log("open-app.log"))
check("run-path-is-absolute-and-after-the-two-dashes", True, log("open-app.log").startswith("-- /"))
for wrong in ("", "zzzzzzzzzzzz", "../../etc/passwd", "0123456789ab", "0123456789ABCDEF"[:12], identifier + "0", identifier[:-1], "-" + identifier[1:], identifier + " x", "$(id)"):
    forget("open-app.log")
    result = place.run("run", wrong)
    check("run-refuses-%r" % wrong[:20], (4, ""), (result.returncode, log("open-app.log")))
result = place.run("run")
check("run-needs-a-number", 2, result.returncode)
result = place.run("run", identifier, "more")
check("run-with-more-words-is-refused", 2, result.returncode)
# the shortcut is looked at again when the entry is used
os.unlink(shortcut)
with open(shortcut, "w") as handle:
    handle.write("not a shortcut any more " * 10)
forget("open-app.log")
result = place.run("run", identifier)
check("run-looks-again-text-instead-of-a-shortcut", (4, ""), (result.returncode, log("open-app.log")))
os.unlink(shortcut)
os.symlink(os.path.join(outside, "Outside Link Target.lnk"), shortcut)
result = place.run("run", identifier)
check("run-looks-again-link-instead-of-a-shortcut", (4, ""), (result.returncode, log("open-app.log")))
os.unlink(shortcut)
with open(shortcut, "wb") as handle:
    handle.write(lnk("C:\\Program Files\\R\\r.exe"))
result = place.run("run", identifier)
check("run-works-again-with-a-real-shortcut", ("-- %s\n" % shortcut, 0), (log("open-app.log"), result.returncode))
folder = os.path.join(place.c, PROGRAMS, "R")
os.rename(folder, folder + "-real")
os.symlink(folder + "-real", folder)
forget("open-app.log")
result = place.run("run", identifier)
check("run-looks-again-folder-that-became-a-link", (4, ""), (result.returncode, log("open-app.log")))
os.unlink(folder)
os.rename(folder + "-real", folder)
# a list that was changed to lead elsewhere
index = os.path.join(place.data, "personal-os", "wine", "menu.index")
for rel in ("drive_c/../../../../../../etc/passwd", "/etc/passwd", "etc/passwd", "drive_c/", "drive_c//x.lnk", "drive_c/a/../b.lnk", ""):
    with open(index, "w") as handle:
        handle.write('{"version": 1, "entries": {"%s": {"name": "x", "rel": "%s"}}}' % (identifier, rel))
    forget("open-app.log")
    result = place.run("run", identifier)
    check("run-refuses-a-list-that-leads-elsewhere-%r" % rel[:24], (4, ""), (result.returncode, log("open-app.log")))
for broken in ("", "not json", "[]", "{}", '{"entries": []}', '{"entries": {"%s": 5}}' % identifier, '{"entries": {"%s": {"rel": 5, "name": 6}}}' % identifier):
    with open(index, "w") as handle:
        handle.write(broken)
    result = place.run("run", identifier)
    check("run-with-a-broken-list-%r" % broken[:16], 4, result.returncode)
    result = place.run("update")
    check("update-with-a-broken-list-%r" % broken[:16], 0, result.returncode)
os.unlink(index)
result = place.run("update")
check("update-makes-the-list-again", True, os.path.exists(index))

# ---- the program that opens it is missing ---------------------------------------------------------------------------------------------
result = place.run("run", identifier, PERSONAL_OS_OPEN_APP=os.path.join(TMP, "no-such-program"))
check("run-without-open-app", 5, result.returncode)

# ---- the administrator -------------------------------------------------------------------------------------------------------------------
place = Place()
place.exe("Program Files/R/r.exe")
place.write(PROGRAMS + "/R/R.lnk", lnk("C:\\Program Files\\R\\r.exe"))
for word in ("update", "clear"):
    result = place.run(word, PERSONAL_OS_TEST_UID="0")
    check("administrator-refused-%s" % word, 6, result.returncode)
result = place.run("run", "0123456789ab", PERSONAL_OS_TEST_UID="0")
check("administrator-refused-run", 6, result.returncode)
check("administrator-nothing-written", False, os.path.exists(place.apps))
result = place.run("list", PERSONAL_OS_TEST_UID="0")
check("administrator-may-look", 0, result.returncode)

# ---- the notice ----------------------------------------------------------------------------------------------------------------------------
place = Place()
place.exe("Program Files/N/n.exe")
place.write(PROGRAMS + "/N/Nice Program.lnk", lnk("C:\\Program Files\\N\\n.exe"))
forget("notify.log")
place.run("update", "--notify", PERSONAL_OS_NO_NOTICE="0")
check("notice-for-one-new-program", "--app-name=open-app --icon=personal-os-pc-program PC program added Nice Program is in the Start menu now.\n", log("notify.log"))
forget("notify.log")
place.run("update", "--notify", PERSONAL_OS_NO_NOTICE="0")
check("no-second-notice-for-the-same-program", "", log("notify.log"))
place.write(PROGRAMS + "/N/Another One.lnk", lnk("C:\\Program Files\\N\\n.exe"))
place.write(PROGRAMS + "/N/Third One.lnk", lnk("C:\\Program Files\\N\\n.exe"))
forget("notify.log")
place.run("update", "--notify", PERSONAL_OS_NO_NOTICE="0")
check("notice-for-several-new-programs", "--app-name=open-app --icon=personal-os-pc-program PC program added 2 PC programs are in the Start menu now.\n", log("notify.log"))
place.write(PROGRAMS + "/N/Fourth One.lnk", lnk("C:\\Program Files\\N\\n.exe"))
forget("notify.log")
place.run("update", PERSONAL_OS_NO_NOTICE="0")
check("no-notice-when-it-was-not-asked-for", "", log("notify.log"))
place.write(PROGRAMS + "/N/Fifth One.lnk", lnk("C:\\Program Files\\N\\n.exe"))
forget("notify.log")
place.run("update", "--notify")
check("no-notice-when-switched-off", "", log("notify.log"))

# ---- the program of a shortcut -------------------------------------------------------------------------------------------------------------
place = Place()
exe = place.exe("Program Files/Net App/NetApp.exe")
shortcut = place.write("x/a.lnk", lnk("C:\\program files\\NET APP\\netapp.EXE"))
result = place.run("target", shortcut)
check("target-in-any-letter-case", ("%s\n" % exe, 0), (result.stdout, result.returncode))
shortcut = place.write("x/wide.lnk", lnk("C:\\Program Files\\Net App\\NetApp.exe", wide=True))
check("target-unicode-part", "%s\n" % exe, place.run("target", shortcut).stdout)
for name, data in (("other-drive", lnk("D:\\Program Files\\Net App\\NetApp.exe")),
                   ("not-there", lnk("C:\\Program Files\\Net App\\Missing.exe")),
                   ("not-an-exe", lnk("C:\\Program Files\\Net App\\readme.txt")),
                   ("dotdot", lnk("C:\\Program Files\\..\\..\\..\\etc\\passwd.exe")),
                   ("nothing-to-find", lnk(None)),
                   ("not-a-shortcut", b"nothing" * 30)):
    shortcut = place.write("x/%s.lnk" % name, data)
    result = place.run("target", shortcut)
    check("target-says-nothing-for-%s" % name, ("", 0), (result.stdout, result.returncode))
os.symlink("/bin/sh", os.path.join(place.c, "Program Files", "Net App", "Linked.exe"))
shortcut = place.write("x/linked.lnk", lnk("C:\\Program Files\\Net App\\Linked.exe"))
check("target-does-not-follow-a-link-to-a-program", "", place.run("target", shortcut).stdout)
os.rename(os.path.join(place.c, "Program Files"), os.path.join(place.c, "Program Files real"))
os.symlink(os.path.join(place.c, "Program Files real"), os.path.join(place.c, "Program Files"))
shortcut = place.write("x/folderlink.lnk", lnk("C:\\Program Files\\Net App\\NetApp.exe"))
check("target-does-not-go-through-a-link-to-a-folder", "", place.run("target", shortcut).stdout)
os.unlink(os.path.join(place.c, "Program Files"))
os.rename(os.path.join(place.c, "Program Files real"), os.path.join(place.c, "Program Files"))
check("target-of-a-file-that-is-not-there", ("", 0), (place.run("target", os.path.join(TMP, "nothing-here.lnk")).stdout, place.run("target", os.path.join(TMP, "nothing-here.lnk")).returncode))
check("target-of-a-folder", "", place.run("target", place.c).stdout)
check("target-of-a-link", "", place.run("target", os.path.join(programs, "Symlinked Shortcut.lnk")).stdout)
result = place.run("target")
check("target-needs-a-file", 2, result.returncode)
os.makedirs(os.path.join(place.c, "Program Files", "Net App", "sub"), exist_ok=True)
place.write("Program Files/Net App/sub/NetApp.exe", b"MZ")
fifo = os.path.join(TMP, "target-fifo.lnk")
os.mkfifo(fifo)
started = time.time()
result = place.run("target", fifo, timeout=20)
check("target-of-a-fifo-does-not-wait", True, time.time() - started < 10 and result.stdout == "")
big = place.write("x/big.lnk", lnk("C:\\Program Files\\Net App\\NetApp.exe", extra=bytes(70000)))
check("target-of-a-too-big-file", "", place.run("target", big).stdout)

# ---- a shortcut that adds nothing to its program: "launch" ------------------------------------------------------------------------------------
# Wine's own "start" does not wait for what a shortcut starts and answers 4 at once, so open-app opens the program itself when the
# shortcut adds nothing to it: the texts of a shortcut are read for that.
check("strings-none-there", {}, pcmenu.strings_of(lnk("C:\\a\\b.exe")))
check("strings-folder-and-arguments", {"folder": "C:\\a", "arguments": '-x "y z"'},
      pcmenu.strings_of(lnk("C:\\a\\b.exe", texts={"folder": "C:\\a", "arguments": '-x "y z"'})))
check("strings-all-five", {"name": "n", "relative": "r", "folder": "f", "arguments": "a", "icon": "i"},
      pcmenu.strings_of(lnk("C:\\a\\b.exe", texts={"icon": "i", "name": "n", "arguments": "a", "relative": "r", "folder": "f"})))
check("strings-the-zero-sign-wine-writes-is-cut", {"folder": "C:\\a", "arguments": ""},
      pcmenu.strings_of(lnk("C:\\a\\b.exe", texts={"folder": "C:\\a\0", "arguments": "\0"})))
check("strings-one-byte-signs", {"arguments": "-x"}, pcmenu.strings_of(lnk("C:\\a\\b.exe", texts={"arguments": "-x"}, unicode_texts=False)))
check("strings-unicode-signs", {"arguments": "\u00fcbung"}, pcmenu.strings_of(lnk("C:\\a\\b.exe", texts={"arguments": "\u00fcbung"})))
check("strings-without-a-list-of-places", {"arguments": "-x"},
      pcmenu.strings_of(lnk("C:\\a\\b.exe", idlist=None, texts={"arguments": "-x"})))
check("strings-without-the-part-that-tells-where", {"arguments": "-x"},
      pcmenu.strings_of(lnk(None, texts={"arguments": "-x"})))
check("strings-none-for-a-text", None, pcmenu.strings_of(b"hello" * 40))
check("strings-none-when-cut-short", None, pcmenu.strings_of(lnk("C:\\a\\b.exe", texts={"arguments": "abcdef"})[:-3]))
check("strings-none-when-the-number-is-too-big", None,
      pcmenu.strings_of(lnk("C:\\a\\b.exe", texts={"arguments": "x" * 2100})))
check("strings-none-when-the-link-part-is-cut", None, pcmenu.strings_of(lnk("C:\\a\\b.exe")[:90]))

place = Place()
exe = place.exe("Program Files/Net App/NetApp.exe")
NAME = "C:\\Program Files\\Net App\\NetApp.exe"


def launch_of(name, data):
    shortcut = place.write("x/%s.lnk" % name, data)
    result = place.run("launch", shortcut)
    return (result.stdout, result.returncode, result.stderr)


check("launch-a-plain-shortcut", ("%s\n" % exe, 0, ""), launch_of("plain", lnk(NAME)))
check("launch-in-the-folder-of-the-program", ("%s\n" % exe, 0, ""),
      launch_of("folder", lnk(NAME, texts={"folder": "C:\\Program Files\\Net App"})))
check("launch-in-the-folder-in-any-letter-case-and-with-a-sign-at-its-end", ("%s\n" % exe, 0, ""),
      launch_of("folder2", lnk(NAME, texts={"folder": "c:/PROGRAM FILES/net app\\"})))
check("launch-with-the-zero-signs-wine-writes", ("%s\n" % exe, 0, ""),
      launch_of("zeros", lnk(NAME, texts={"folder": "C:\\Program Files\\Net App\0", "arguments": "\0", "name": "Net App\0"})))
check("launch-with-only-spaces-as-words", ("%s\n" % exe, 0, ""), launch_of("spaces", lnk(NAME, texts={"arguments": "  "})))
check("launch-with-a-name-and-an-icon", ("%s\n" % exe, 0, ""), launch_of("name", lnk(NAME, texts={"name": "Net App", "icon": "x.ico"})))
check("launch-not-with-words", ("", 0, ""), launch_of("words", lnk(NAME, texts={"arguments": "--tray"})))
check("launch-not-with-words-and-the-folder", ("", 0, ""),
      launch_of("words2", lnk(NAME, texts={"folder": "C:\\Program Files\\Net App", "arguments": "/s"})))
check("launch-not-in-another-folder", ("", 0, ""), launch_of("other", lnk(NAME, texts={"folder": "C:\\Users\\x\\Documents"})))
check("launch-not-in-a-folder-that-only-starts-the-same", ("", 0, ""),
      launch_of("start", lnk(NAME, texts={"folder": "C:\\Program Files\\Net"})))
check("launch-not-in-a-folder-with-a-variable", ("", 0, ""), launch_of("variable", lnk(NAME, texts={"folder": "%ProgramFiles%\\Net App"})))
for name, data in (("other-drive", lnk("D:\\Program Files\\Net App\\NetApp.exe")),
                   ("not-there", lnk("C:\\Program Files\\Net App\\Missing.exe")),
                   ("not-an-exe", lnk("C:\\Program Files\\Net App\\readme.txt")),
                   ("dotdot", lnk("C:\\Program Files\\..\\..\\..\\etc\\passwd.exe")),
                   ("nothing-to-find", lnk(None)),
                   ("not-a-shortcut", b"nothing" * 30),
                   ("texts-cut-short", lnk(NAME, texts={"arguments": "abcdef"})[:-3])):
    check("launch-says-nothing-for-%s" % name, ("", 0, ""), launch_of("n-" + name, data))
os.symlink("/bin/sh", os.path.join(place.c, "Program Files", "Net App", "Linked.exe"))
check("launch-does-not-follow-a-link-to-a-program", ("", 0, ""), launch_of("linked", lnk("C:\\Program Files\\Net App\\Linked.exe")))
missing = place.run("launch", os.path.join(TMP, "nothing-here.lnk"))
check("launch-of-a-file-that-is-not-there", ("", 0, ""), (missing.stdout, missing.returncode, missing.stderr))
check("launch-of-a-folder", "", place.run("launch", place.c).stdout)
result = place.run("launch")
check("launch-needs-a-file", 2, result.returncode)
fifo = os.path.join(TMP, "launch-fifo.lnk")
os.mkfifo(fifo)
started = time.time()
result = place.run("launch", fifo, timeout=20)
check("launch-of-a-fifo-does-not-wait", True, time.time() - started < 10 and result.stdout == "")
big = place.write("x/big2.lnk", lnk(NAME, extra=bytes(70000)))
check("launch-of-a-too-big-file", "", place.run("launch", big).stdout)
good = lnk(NAME, wide=True, texts={"folder": "C:\\Program Files\\Net App"})
crashed = 0
for round_number in range(2000):
    data = bytearray(good)
    kind = round_number % 4
    if kind == 0:
        for _ in range(rng.randint(1, 8)):
            data[rng.randrange(len(data))] = rng.randrange(256)
    elif kind == 1:
        data = data[:rng.randrange(len(data))]
    elif kind == 2:
        data[76 + rng.randrange(40):] = bytes(rng.randrange(256) for _ in range(rng.randint(0, 60)))
    else:
        at = 76 + rng.randrange(0, 60)
        data[at:at + 4] = struct.pack("<I", rng.choice([0, 1, 0xffffffff, 0x7fffffff, 28, 36, 200, 65536, rng.randrange(2 ** 32)]))
    try:
        found = pcmenu.launch_of(bytes(data))
        if found is not None and not isinstance(found, str):
            crashed += 1
    except Exception:
        crashed += 1
check("launch-2000-damaged-shortcuts-no-crash", 0, crashed)

# ---- 300 damaged shortcuts in a drive ------------------------------------------------------------------------------------------------------------
place = Place()
place.exe("Program Files/Net App/NetApp.exe")
good = lnk("C:\\Program Files\\Net App\\NetApp.exe", wide=True)
whole = 0
for number in range(300):
    data = bytearray(good)
    if number % 3 == 0:
        for _ in range(rng.randint(1, 10)):
            data[rng.randrange(len(data))] = rng.randrange(256)
    elif number % 3 == 1:
        data = data[:rng.randrange(76, len(data))]
    else:
        data[76:] = bytes(rng.randrange(256) for _ in range(rng.randint(0, 80)))
    place.write("%s/Damaged %03d.lnk" % (PROGRAMS, number), bytes(data))
    whole += bytes(data[:20]) == bytes(HEADER)
result = place.run("update", timeout=60)
check("damaged-shortcuts-exit", 0, result.returncode)
check("damaged-shortcuts-no-traceback", "", result.stderr)
# the ones that still begin like a shortcut are taken (but a name of a program that was damaged to something that is
# not a program is not): between half of them and all of them
check("damaged-shortcuts-entries-are-the-ones-that-still-begin-like-one", True, whole // 2 <= len(place.entries()) <= whole)
result = place.run("list", timeout=60)
check("damaged-shortcuts-list-exit", (0, ""), (result.returncode, result.stderr))

# ---- "installed": the programs that can be taken away again ------------------------------------------------------------------------------------------
# The list is read from the two registry files of the drive, which a program can write whatever it likes into.
UNINSTALL = "Software\\\\Microsoft\\\\Windows\\\\CurrentVersion\\\\Uninstall"
WOW = "Software\\\\Wow6432Node\\\\Microsoft\\\\Windows\\\\CurrentVersion\\\\Uninstall"


def program(key, values, base=UNINSTALL):
    """one section of a registry file, as Wine writes it: VALUES is a list of (name, text) or (name, number)"""
    lines = ["[%s\\\\%s] 1700000000" % (base, key), "#time=1db4e5a2f1d8d3a"]
    for name, value in values:
        if isinstance(value, int):
            lines.append('"%s"=dword:%08x' % (name, value))
        else:
            lines.append('"%s"="%s"' % (name, value))
    return "\n".join(lines) + "\n\n"


def registry(*sections, head="WINE REGISTRY Version 2\n;; All keys relative to \\\\Machine\n\n#arch=win64\n\n"):
    return (head + "".join(sections)).encode("utf-8")


def drive_files(place, system=None, user=None):
    for name, data in (("system.reg", system), ("user.reg", user)):
        if data is not None:
            with open(os.path.join(place.drive, name), "wb") as handle:
                handle.write(data)


def listing(place, **more):
    result = place.run("installed", **more)
    return result.returncode, result.stdout.splitlines(), result.stderr


GOOD = [("DisplayName", "7-Zip 23.01 (x64)"), ("DisplayVersion", "23.01"), ("Publisher", "Igor Pavlov"),
        ("UninstallString", "C:\\\\Program Files\\\\7-Zip\\\\Uninstall.exe"), ("EstimatedSize", 0x16a8)]
place = Place()
place.exe("Program Files/7-Zip/Uninstall.exe")
drive_files(place, system=registry(program("7-Zip", GOOD)))
check("installed-one-program", (0, ["7-Zip|7-Zip 23.01 (x64)|23.01|Igor Pavlov|5800"], ""), listing(place))
check("installed-needs-no-shortcut-files", [], os.listdir(place.apps) if os.path.isdir(place.apps) else [])

# a program that was taken away can leave its entry behind (7-Zip does, in the real Wine): an entry whose uninstaller is not there
# any more is not listed, because it cannot be taken away. Only a sure answer hides an entry.
def entry(command, name="Some tool"):
    return [("DisplayName", name), ("UninstallString", command)]


def listed(place, command, key="Some"):
    drive_files(place, system=registry(program(key, entry(command))))
    return listing(place)[1]


place = Place()
check("installed-gone-a-quoted-command-whose-program-is-not-there", [], listed(place, '\\"C:\\\\Program Files\\\\Gone\\\\Uninstall.exe\\" /S'))
place = Place()
check("installed-gone-an-unquoted-command-whose-program-is-not-there", [], listed(place, "C:\\\\Program Files\\\\Gone\\\\unins000.exe /SILENT"))
place = Place()
check("installed-gone-a-command-with-nothing-after-the-program", [], listed(place, "C:\\\\Gone\\\\u.exe"))
place = Place()
check("installed-gone-the-folder-is-not-there-either", [], listed(place, '\\"C:\\\\Program Files\\\\Gone\\\\Deeper\\\\Still\\\\u.exe\\"'))
place = Place()
place.exe("Program Files/Here/Uninstall.exe")
check("installed-here-a-quoted-command-whose-program-is-there", ["Some|Some tool|||0"], listed(place, '\\"C:\\\\Program Files\\\\Here\\\\Uninstall.exe\\" /S'))
place = Place()
place.exe("Program Files/Here/Uninstall.exe")
check("installed-here-an-unquoted-command-whose-program-is-there", ["Some|Some tool|||0"], listed(place, "C:\\\\Program Files\\\\Here\\\\Uninstall.exe /S"))
place = Place()
place.exe("Program Files/Here/Uninstall.exe")
check("installed-here-letter-case-and-slashes-do-not-matter", ["Some|Some tool|||0"], listed(place, "c:/PROGRAM FILES/here/UNINSTALL.EXE /S"))
place = Place()
place.exe("Program Files/Two Words/Uninstall.exe")
check("installed-here-the-program-may-be-the-longer-one-of-two-guesses", ["Some|Some tool|||0"], listed(place, "C:\\\\Program Files\\\\Two Words\\\\Uninstall.exe"))
place = Place()
place.exe("Program Files/a.exe files/u.exe")
check("installed-here-a-folder-that-ends-in-exe-does-not-hide-it", ["Some|Some tool|||0"], listed(place, "C:\\\\Program Files\\\\a.exe files\\\\u.exe /S"))
place = Place()
place.exe("Program Files/a.exe")
check("installed-here-the-shortest-guess-is-enough", ["Some|Some tool|||0"], listed(place, "C:\\\\Program Files\\\\a.exe files\\\\u.exe /S"))
place = Place()
check("installed-gone-none-of-the-guesses-is-there", [], listed(place, "C:\\\\Program Files\\\\a.exe files\\\\u.exe /S"))
place = Place()
os.makedirs(os.path.join(place.c, "Program Files", "Folder", "u.exe"))
check("installed-gone-a-folder-in-the-place-of-the-program-is-no-program", [], listed(place, "C:\\\\Program Files\\\\Folder\\\\u.exe"))
place = Place()
os.makedirs(os.path.join(place.c, "Program Files", "Link"))
os.symlink("/bin/sh", os.path.join(place.c, "Program Files", "Link", "u.exe"))
check("installed-gone-a-link-in-the-place-of-the-program-is-not-followed", [], listed(place, "C:\\\\Program Files\\\\Link\\\\u.exe"))

place = Place()
check("installed-gone-the-ending-is-read-in-capital-letters-too", [], listed(place, "C:\\\\Gone\\\\U.EXE /S"))
place = Place()
place.exe("Program Files/a.exe")
check("installed-gone-a-name-that-only-starts-with-the-ending-is-no-guess", [], listed(place, "C:\\\\Program Files\\\\a.exe2\\\\u.exe /S"))

# what cannot be told stays in the list
for label, command in (
        ("another-drive", '\\"D:\\\\Tools\\\\u.exe\\" /S'), ("the-unix-drive", "Z:\\\\home\\\\me\\\\u.exe"),
        ("a-variable", "%ProgramFiles%\\\\Tool\\\\u.exe"), ("a-variable-in-quotes", '\\"%windir%\\\\u.exe\\" /x'),
        ("a-short-name", "C:\\\\PROGRA~1\\\\Tool\\\\u.exe /S"), ("a-variable-inside-the-path", "C:\\\\%APPDATA%\\\\Tool\\\\u.exe /S"), ("no-path-at-all", "x"), ("a-program-without-a-path", "MsiExec.exe /X{ABC-1}"),
        ("the-command-interpreter", "cmd /c del C:\\\\gone.txt"), ("a-batch-file", "C:\\\\gone\\\\u.bat"),
        ("a-path-that-goes-up", "C:\\\\a\\\\..\\\\..\\\\u.exe"), ("a-path-with-a-dot", "C:\\\\a\\\\.\\\\u.exe"),
        ("the-installer-service", '\\"C:\\\\windows\\\\system32\\\\msiexec.exe\\" /x {ABC-1}'),
        ("the-installer-service-of-32-bit-programs", "C:\\\\Windows\\\\SysWOW64\\\\msiexec.exe /x {ABC-1}"),
        ("an-open-quote", '\\"C:\\\\Gone\\\\u.exe /S'), ("an-empty-quote", '\\"\\" /S'),
        ("a-very-long-text", "A" * 8000), ("a-very-long-text-with-exe-in-it", ".exe " * 1500)):
    place = Place()
    check("installed-unknown-%s-stays-in-the-list" % label, ["Some|Some tool|||0"], listed(place, command))

# the first file says it: a program that is gone in the computer's list is gone, also when the person's list has the key again
place = Place()
place.exe("Program Files/Here/Uninstall.exe")
drive_files(place, system=registry(program("Some", entry("C:\\\\Program Files\\\\Gone\\\\u.exe"))),
            user=registry(program("Some", entry("C:\\\\Program Files\\\\Here\\\\Uninstall.exe"))))
check("installed-gone-the-first-file-says-it", [], listing(place)[1])
place = Place()
place.exe("Program Files/Here/Uninstall.exe")
drive_files(place, system=registry(program("Some", entry("C:\\\\Program Files\\\\Here\\\\Uninstall.exe"))),
            user=registry(program("Some", entry("C:\\\\Program Files\\\\Gone\\\\u.exe"))))
check("installed-here-the-first-file-says-it", ["Some|Some tool|||0"], listing(place)[1])
# the 32-bit view and the other file are looked at the same way
place = Place()
drive_files(place, system=registry(program("Old32", entry("C:\\\\Gone\\\\u.exe"), base=WOW)),
            user=registry(program("Mine", entry("C:\\\\Gone\\\\v.exe"))))
check("installed-gone-in-the-32-bit-view-and-the-other-file", [], listing(place)[1])
# the other programs stay
place = Place()
place.exe("Program Files/Here/Uninstall.exe")
drive_files(place, system=registry(program("Gone", entry("C:\\\\Gone\\\\u.exe", "A gone one")), program("Here", entry("C:\\\\Program Files\\\\Here\\\\Uninstall.exe", "A here one")),
                                   program("Other", entry("x", "No path"))))
check("installed-only-the-ones-that-are-gone-leave", ["Here|A here one|||0", "Other|No path|||0"], listing(place)[1])
# a drive without a C drive: nothing can be told, nothing is hidden
place = Place()
os.rmdir(place.c)
drive_files(place, system=registry(program("Some", entry("C:\\\\Gone\\\\u.exe"))))
check("installed-unknown-a-drive-without-a-c-drive-hides-nothing", ["Some|Some tool|||0"], listing(place)[1])
# the helper itself
fd_c = os.open(Place().c, os.O_RDONLY | os.O_DIRECTORY)
check("installed-gone-helper-paths-of-a-quoted-command", ["C:\\Program Files\\A B\\u.exe"], pcmenu.program_paths('"C:\\Program Files\\A B\\u.exe" /S'))
check("installed-gone-helper-paths-of-an-unquoted-command", ["C:\\Program Files\\a.exe", "C:\\Program Files\\a.exe files\\u.exe"],
      pcmenu.program_paths("C:\\Program Files\\a.exe files\\u.exe /S"))
check("installed-gone-helper-paths-of-an-unquoted-command-with-one-program", ["C:\\Program Files\\u.exe"], pcmenu.program_paths("C:\\Program Files\\u.exe /S"))
check("installed-gone-helper-paths-without-a-program-name", [], pcmenu.program_paths("cmd /c del x"))
check("installed-gone-helper-paths-are-at-most", pcmenu.MAX_CANDIDATES, len(pcmenu.program_paths(".exe " * 50)))
check("installed-gone-helper-nothing-from-nothing", ([], [], []), (pcmenu.program_paths(None), pcmenu.program_paths(""), pcmenu.program_paths('"')))
check("installed-gone-helper-no-drive-says-no", False, pcmenu.uninstaller_is_gone(None, "C:\\Gone\\u.exe"))
check("installed-gone-helper-says-yes", True, pcmenu.uninstaller_is_gone(fd_c, "C:\\Gone\\u.exe"))
os.close(fd_c)

place = Place()
drive_files(place, system=registry(
    program("zeta", [("DisplayName", "zeta tool"), ("UninstallString", "x")]),
    program("Alpha", [("DisplayName", "Alpha Tool"), ("UninstallString", "x")]),
    program("beta", [("DisplayName", "beta Tool"), ("UninstallString", "x")])))
check("installed-sorted-by-name-without-looking-at-the-case", ["Alpha|Alpha Tool|||0", "beta|beta Tool|||0", "zeta|zeta tool|||0"], listing(place)[1])

# both files: the computer's own list, then this person's; the same key once; the 32-bit view too
place = Place()
drive_files(place,
            system=registry(program("Both", [("DisplayName", "From the system file"), ("UninstallString", "x")]),
                            program("Old32", [("DisplayName", "A 32-bit program"), ("UninstallString", "x")], base=WOW)),
            user=registry(program("Both", [("DisplayName", "From the user file"), ("UninstallString", "x")]),
                          program("Mine", [("DisplayName", "Only in the user file"), ("UninstallString", "x")])))
check("installed-both-files-and-the-32-bit-view",
      ["Old32|A 32-bit program|||0", "Both|From the system file|||0", "Mine|Only in the user file|||0"], listing(place)[1])

# what is not a program that can be taken away
NAME = ("DisplayName", "A program")
CMD = ("UninstallString", "x")
cases = [
    ("no-name", [CMD]), ("empty-name", [("DisplayName", ""), CMD]), ("blank-name", [("DisplayName", "   "), CMD]),
    ("no-uninstall-command", [NAME]), ("blank-uninstall-command", [NAME, ("UninstallString", "  ")]),
    ("a-system-component", [NAME, CMD, ("SystemComponent", 1)]), ("cannot-be-removed", [NAME, CMD, ("NoRemove", 1)]),
    ("an-update-of-another", [NAME, CMD, ("ParentKeyName", "Other")]), ("an-update-of-another-by-name", [NAME, CMD, ("ParentDisplayName", "Other")]),
    ("a-hotfix", [NAME, CMD, ("ReleaseType", "Hotfix")]), ("an-update", [NAME, CMD, ("ReleaseType", "Update")]),
    ("a-security-update", [NAME, CMD, ("ReleaseType", "Security Update")]), ("a-service-pack", [NAME, CMD, ("ReleaseType", "Service Pack")]),
    ("a-part-of-the-layer", [("DisplayName", "Wine Mono Windows Support"), CMD]),
    ("by-the-layers-maker", [NAME, CMD, ("Publisher", "The Wine Project")]),
]
for label, values in cases:
    place = Place()
    drive_files(place, system=registry(program("Candidate", values)))
    check("installed-leaves-out-%s" % label, (0, [], ""), listing(place))
# ... while the same with a value that does not matter is a program
place = Place()
drive_files(place, system=registry(program("Candidate", [NAME, CMD, ("SystemComponent", 0), ("NoRemove", 0), ("ReleaseType", "Application")])))
check("installed-the-flags-that-are-off-do-not-matter", ["Candidate|A program|||0"], listing(place)[1])

# keys whose letters are not plain are never handed on (the key is what open-app --uninstall is given)
for label, key in (("a-bar", "a|b"), ("a-leading-space", " lead"), ("a-leading-dot", ".hidden"), ("a-leading-minus", "-rf"),
                   ("a-semicolon", "a;b"), ("a-dollar", "a$(b)"), ("a-quote", "a'b"), ("a-star", "a*"), ("a-slash", "a/b"),
                   ("too-long", "x" * 121)):
    place = Place()
    drive_files(place, system=registry(program(key, [NAME, CMD])))
    check("installed-leaves-out-a-key-with-%s" % label, [], listing(place)[1])
place = Place()
drive_files(place, system=registry(program("x" * 120, [NAME, CMD]), program("{GUID-1}_is1", [NAME, CMD]), program("Some Program 2", [NAME, CMD])))
check("installed-keeps-plain-keys", sorted(["x" * 120, "{GUID-1}_is1", "Some Program 2"]), sorted(line.split("|")[0] for line in listing(place)[1]))
place = Place()
drive_files(place, system=registry(program("a\\x0Ab", [NAME, CMD]), program("a\\x00b", [NAME, CMD])))
check("installed-leaves-out-a-key-with-a-line-end-or-a-zero-sign", [], listing(place)[1])

# only the keys right below the Uninstall key
place = Place()
drive_files(place, system=registry(
    "[%s] 1700000000\n#time=1db4e5a2f1d8d3a\n\"DisplayName\"=\"The key itself\"\n\"UninstallString\"=\"x\"\n\n" % UNINSTALL,
    program("Outer\\\\Inner", [NAME, CMD]),
    program("Other", [NAME, CMD], base="Software\\\\Microsoft\\\\Windows\\\\CurrentVersion\\\\Run"),
    program("Other2", [NAME, CMD], base="Software\\\\Classes\\\\Uninstall"),
    program("Below", [NAME, CMD], base="System\\\\" + UNINSTALL),
    program("Real", [("DisplayName", "The real one"), CMD])))
check("installed-only-the-keys-right-below-the-uninstall-key", ["Real|The real one|||0"], listing(place)[1])
place = Place()
drive_files(place, system=registry("[%s\\\\Real] 1700000000\n#time=1db4e5a2f1d8d3a\n\"DisplayName\"=\"First\"\n\"UninstallString\"=\"x\"\n\n[Elsewhere] 1\n"
                                   "\"DisplayName\"=\"Not mine\"\n\n" % UNINSTALL))
check("installed-values-of-another-key-are-not-mixed-in", ["Real|First|||0"], listing(place)[1])
place = Place()
drive_files(place, system=registry("[%s\\\\Real] 1700000000\n#time=1db4e5a2f1d8d3a\n\"DisplayName\"=\"First\"\n\"UninstallString\"=\"x\"\n"
                                   "[%s\\\\Other] 1700000000\n#time=1db4e5a2f1d8d3a\n\"UninstallString\"=\"y\"\n\n" % (UNINSTALL, UNINSTALL)))
check("installed-a-new-section-ends-the-old-one", ["Real|First|||0"], listing(place)[1])

# the words: plain, no bars, no backslashes, cut
place = Place()
drive_files(place, system=registry(program("Words", [
    ("DisplayName", "Name | with bars \\\\ and\\x0Aa line end and " + "long " * 30), ("DisplayVersion", "1.0 | beta " + "9" * 40),
    ("Publisher", "Maker | " + "m" * 80), CMD, ("EstimatedSize", 0xffffffff)])))
rows = listing(place)[1]
check("installed-words-one-line", 1, len(rows))
fields = rows[0].split("|")
check("installed-words-five-fields", 5, len(fields))
check("installed-words-name-is-cut", True, len(fields[1]) <= 80 and "\\" not in fields[1] and "\n" not in fields[1])
check("installed-words-version-is-cut", True, len(fields[2]) <= 30)
check("installed-words-publisher-is-cut", True, len(fields[3]) <= 50)
check("installed-words-the-size-is-a-number", True, fields[4].isdigit() and int(fields[4]) <= 2 ** 31)
place = Place()
drive_files(place, system=registry(program("Plain", [("DisplayName", "Name\\x07with\\x1b[31m signs"), CMD])))
check("installed-words-no-control-signs", True, all(32 <= ord(sign) or sign == "" for sign in listing(place)[1][0]))

# the files themselves
place = Place()
drive_files(place, user=registry(program("OnlyUser", [NAME, CMD])))
check("installed-one-file-is-enough", ["OnlyUser|A program|||0"], listing(place)[1])
place = Place()
check("installed-no-registry-files-no-programs", (0, [], ""), listing(place))
place = Place()
shutil.rmtree(place.drive)
check("installed-no-drive-no-programs", (0, [], ""), listing(place))
place = Place()
other = os.path.join(TMP, "linked-registry.reg")
with open(other, "wb") as handle:
    handle.write(registry(program("Linked", [NAME, CMD])))
os.symlink(other, os.path.join(place.drive, "system.reg"))
code, rows, err = listing(place)
check("installed-a-linked-file-is-not-read", (0, []), (code, rows))
check("installed-a-linked-file-is-said", True, "system.reg (not an ordinary file)" in err)
place = Place()
os.mkdir(os.path.join(place.drive, "system.reg"))
code, rows, err = listing(place)
check("installed-a-folder-is-not-read", (0, [], True), (code, rows, "system.reg (not an ordinary file)" in err))
place = Place()
os.mkfifo(os.path.join(place.drive, "system.reg"))
code, rows, err = listing(place, timeout=20)
check("installed-a-pipe-is-not-read-and-does-not-hold-it-up", (0, [], True), (code, rows, "not an ordinary file" in err))
place = Place()
with open(os.path.join(place.drive, "system.reg"), "wb") as handle:
    handle.truncate(pcmenu.MAX_REGISTRY + 1)
code, rows, err = listing(place)
check("installed-a-file-that-is-too-big-is-not-read", (0, [], True), (code, rows, "system.reg (too big)" in err))
place = Place()
drive_files(place, system=registry(program("Cut", [NAME, CMD])), user=b"")
with open(os.path.join(place.drive, "user.reg"), "wb") as handle:
    handle.truncate(pcmenu.MAX_REGISTRY + 1)
code, rows, err = listing(place)
check("installed-the-other-file-is-still-read", (0, ["Cut|A program|||0"], True), (code, rows, "user.reg (too big)" in err))

# hostile lines
place = Place()
drive_files(place, system=registry(
    "[%s\\\\Long] 1700000000\n#time=1db4e5a2f1d8d3a\n\"DisplayName\"=\"%s\"\n\"UninstallString\"=\"x\"\n\n" % (UNINSTALL, "L" * (pcmenu.MAX_REGISTRY_LINE + 5)),
    program("Fine", [NAME, CMD])))
check("installed-a-line-that-is-too-long-is-not-read", ["Fine|A program|||0"], listing(place)[1])
place = Place()
drive_files(place, system=registry(
    program("Binary", [NAME, CMD]).replace("A program", "\\x0001\\xD800 text").replace("\n", "\r\n"), head="\ufeffnot a registry file\n"))
code, rows, err = listing(place)
check("installed-lines-with-carriage-returns-and-damage-do-not-break-it", (0, ""), (code, err))
place = Place()
with open(os.path.join(place.drive, "system.reg"), "wb") as handle:
    handle.write(os.urandom(200000))
code, rows, err = listing(place)
check("installed-random-bytes-are-no-programs", (0, [], ""), (code, rows, err))
place = Place()
drive_files(place, system=registry(*[program("P%03d" % number, [("DisplayName", "Program %03d" % number), CMD]) for number in range(330)]))
check("installed-the-list-has-a-limit", pcmenu.MAX_PROGRAMS, len(listing(place)[1]))

# how it is called
place = Place()
result = place.run("installed", "more")
check("installed-with-more-words-exit-2", 2, result.returncode)
check("installed-with-more-words-says-so", True, "installed takes nothing more" in result.stderr)
check("installed-the-administrator-may-look", 0, place.run("installed", PERSONAL_OS_TEST_UID="0").returncode)
result = subprocess.run([sys.executable, PROGRAM, "--help"], capture_output=True, text=True)
check("help-names-installed", True, "personal-os-pc-menu installed" in result.stdout)

# ---- "remove": a program is taken away without its own uninstaller ----------------------------------------------------------------------------------
# What goes is chosen from what the program's own entry in the registry says, and a program writes whatever it likes there. So it
# is only a folder of one of the places for programs, never one that belongs to the system or that another entry uses, never through
# a link, and the list of programs changes by the bytes of that program's sections only.
OTHER = [("DisplayName", "Other tool"), ("DisplayVersion", "1.0"), ("UninstallString", "C:\\\\Program Files\\\\Other\\\\unins000.exe")]
FONTS = "[Software\\\\Wine\\\\Fonts] 1700000000\n#time=1db4e5a2f1d8d3a\n\"Replacement\"=\"x\"\n\n"     # a section that is no program's


def removal(place, *words, **more):
    result = place.run("remove", *words, **more)
    return result.returncode, result.stdout.splitlines(), result.stderr


def drive_bytes(place, name="system.reg"):
    with open(os.path.join(place.drive, name), "rb") as handle:
        return handle.read()


def there(place, relative):
    return os.path.lexists(os.path.join(place.c, relative))


def outside_folder(place):
    """a folder outside the drive, with a file in it that must stay whatever happens inside the drive"""
    folder = os.path.join(TMP, "outside%d" % Place.counter)
    os.makedirs(folder)
    with open(os.path.join(folder, "precious.txt"), "w") as handle:
        handle.write("keep me")
    return folder


def zip_place():
    """a drive with 7-Zip (three files) and another program"""
    place = Place()
    place.exe("Program Files/7-Zip/Uninstall.exe")
    place.exe("Program Files/7-Zip/7zFM.exe")
    place.write("Program Files/7-Zip/Lang/en.txt", b"words")
    place.exe("Program Files/Other/unins000.exe")
    drive_files(place, system=registry(program("7-Zip", GOOD), program("Other", OTHER), FONTS))
    return place


place = zip_place()
mode_before = os.stat(os.path.join(place.drive, "system.reg")).st_mode & 0o777
check("remove-one-program", (0, ["7-Zip 23.01 (x64) was taken away.", "Its folder is gone (3 files).",
                                 "Its entry is gone from the list of installed programs."], ""), removal(place, "7-Zip"))
check("remove-its-folder-is-gone", False, there(place, "Program Files/7-Zip"))
check("remove-the-folder-of-the-other-program-stays", True, there(place, "Program Files/Other/unins000.exe"))
check("remove-the-list-is-the-same-bytes-without-its-sections", registry(program("Other", OTHER), FONTS), drive_bytes(place))
check("remove-the-list-shows-the-other-one-only", ["Other|Other tool|1.0||0"], listing(place)[1])
code, lines, err = removal(place, "7-Zip")
check("remove-the-second-time-it-is-not-in-the-list", (4, [], True), (code, lines, "is not in the list of installed programs" in err))
check("remove-the-second-time-changes-nothing", registry(program("Other", OTHER), FONTS), drive_bytes(place))
check("remove-leaves-no-temporary-file", ["system.reg"], [name for name in os.listdir(place.drive) if name.endswith(".reg") or ".new" in name])
check("remove-leaves-the-rights-of-the-list", mode_before, os.stat(os.path.join(place.drive, "system.reg")).st_mode & 0o777)

place = Place()
place.exe("Program Files/Solo/Uninstall.exe")
drive_files(place, system=registry(program("Solo", [("DisplayName", "Solo"), ("UninstallString", "C:\\\\Program Files\\\\Solo\\\\Uninstall.exe")])))
check("remove-one-file-is-said-in-the-singular", (0, ["Solo was taken away.", "Its folder is gone (1 file).",
                                                       "Its entry is gone from the list of installed programs."]), removal(place, "Solo")[:2])

# the 32-bit view, a section below the key, the key in both files
place = Place()
place.exe("Program Files (x86)/Tool/u.exe")
COMMAND = "C:\\\\Program Files (x86)\\\\Tool\\\\u.exe"
drive_files(place, system=registry(program("Other", OTHER), program("Tool", [("DisplayName", "Tool 2"), ("UninstallString", COMMAND)], base=WOW),
                                   program("Tool\\\\Extra", [("Note", "below the key")], base=WOW), FONTS),
            user=registry(program("Tool", [("DisplayName", "Tool 2"), ("UninstallString", COMMAND)])))
code, lines, err = removal(place, "Tool")
check("remove-in-the-32-bit-view-and-in-both-files", (0, "Tool 2 was taken away.", False), (code, lines[0], there(place, "Program Files (x86)/Tool")))
check("remove-the-section-below-the-key-goes-with-it", registry(program("Other", OTHER), FONTS), drive_bytes(place))
check("remove-the-other-file-has-no-section-left", registry(), drive_bytes(place, "user.reg"))
check("remove-says-the-entry-once", 1, len([line for line in lines if line.startswith("Its entry")]))

# only the entry of a program that was named, and only one that can be taken away with its uninstaller
for label, values in (("a-hidden-one", [("DisplayName", "Hidden"), ("UninstallString", "C:\\\\Program Files\\\\Solo\\\\u.exe"), ("SystemComponent", 1)]),
                      ("one-that-cannot-be-removed", [("DisplayName", "Fixed"), ("UninstallString", "C:\\\\Program Files\\\\Solo\\\\u.exe"), ("NoRemove", 1)]),
                      ("an-update", [("DisplayName", "Update"), ("UninstallString", "C:\\\\Program Files\\\\Solo\\\\u.exe"), ("ParentKeyName", "Solo")]),
                      ("one-without-a-name", [("UninstallString", "C:\\\\Program Files\\\\Solo\\\\u.exe")]),
                      ("one-without-a-command", [("DisplayName", "No command")]),
                      ("a-part-of-the-layer", [("DisplayName", "Wine Mono Runtime"), ("UninstallString", "C:\\\\Program Files\\\\Solo\\\\u.exe")])):
    place = Place()
    place.exe("Program Files/Solo/u.exe")
    drive_files(place, system=registry(program("Solo", values)))
    before = drive_bytes(place)
    code, lines, err = removal(place, "Solo")
    check("remove-%s-is-not-taken" % label, (4, [], before, True), (code, lines, drive_bytes(place), there(place, "Program Files/Solo/u.exe")))

# names that are no names of programs
for label, words in (("nothing", ()), ("two-names", ("7-Zip", "Other")), ("an-empty-name", ("",)), ("a-leading-space", (" 7-Zip",)),
                     ("a-trailing-space", ("7-Zip ",)), ("a-path", ("../7-Zip",)), ("a-bar", ("7-Zip|x",)), ("a-new-line", ("7-Zip\nOther",)),
                     ("a-quote", ('7-Zip"',)), ("a-name-that-is-too-long", ("x" * 121,)), ("an-option", ("--help",))):
    place = zip_place()
    before = drive_bytes(place)
    code, lines, err = removal(place, *words)
    check("remove-%s-is-refused" % label, (2, [], True, before, True),
          (code, lines, "remove needs the name of a program" in err or "usage" in err.lower(), drive_bytes(place), there(place, "Program Files/7-Zip/Uninstall.exe")))
check("remove-a-name-of-the-longest-length-is-read", True, pcmenu.KEY_NAME.fullmatch("x" * 120) is not None)

# the administrator does not work in a person's drive
place = zip_place()
result = place.run("remove", "7-Zip", PERSONAL_OS_TEST_UID="0")
check("remove-refuses-the-administrator", (6, True, True), (result.returncode, "refusing to work for the administrator" in result.stderr,
                                                            there(place, "Program Files/7-Zip/Uninstall.exe")))

# no drive, no C drive, no list
place = Place()
shutil.rmtree(place.drive)
code, lines, err = removal(place, "7-Zip")
check("remove-without-a-drive-says-so", (2, [], True), (code, lines, "there is no .exe drive" in err))
place = zip_place()
shutil.rmtree(place.c)
code, lines, err = removal(place, "7-Zip")
check("remove-without-a-c-drive-takes-the-entry-and-says-so", (0, True, registry(program("Other", OTHER), FONTS)),
      (code, "The C drive of the .exe drive is not there, so no folder was taken away." in lines, drive_bytes(place)))
place = zip_place()
os.unlink(os.path.join(place.drive, "system.reg"))
code, lines, err = removal(place, "7-Zip")
check("remove-without-a-list-it-is-not-in-the-list", (4, True), (code, "is not in the list of installed programs" in err))

# a program is running in the drive: nothing is touched
place = zip_place()
before = drive_bytes(place)
holder = os.open(place.drive + ".lock", os.O_RDWR | os.O_CREAT, 0o600)
fcntl.flock(holder, fcntl.LOCK_EX)
code, lines, err = removal(place, "7-Zip")
check("remove-while-a-program-runs-touches-nothing", (5, [], True, before, True),
      (code, lines, "a PC program is running in the .exe drive" in err, drive_bytes(place), there(place, "Program Files/7-Zip/Uninstall.exe")))
os.close(holder)
check("remove-when-the-program-ended-it-goes-ahead", 0, removal(place, "7-Zip")[0])

# links: never followed, taken away as links
place = zip_place()
outside = outside_folder(place)
inside = os.path.join(place.c, "Program Files/7-Zip")
os.symlink(outside, os.path.join(inside, "link-to-a-folder"))
os.symlink(os.path.join(outside, "precious.txt"), os.path.join(inside, "link-to-a-file"))
os.symlink("/nonexistent-folder/x", os.path.join(inside, "link-to-nothing"))
code, lines, err = removal(place, "7-Zip")
check("remove-links-in-the-folder-go-as-links", (0, False, True, "Its folder is gone (6 files)."),
      (code, there(place, "Program Files/7-Zip"), os.path.exists(os.path.join(outside, "precious.txt")), lines[1]))
place = Place()
outside = outside_folder(place)
os.makedirs(os.path.join(outside, "7-Zip"))
with open(os.path.join(outside, "7-Zip", "Uninstall.exe"), "w") as handle:
    handle.write("MZ")
os.makedirs(os.path.join(place.c, "Program Files"))
os.symlink(os.path.join(outside, "7-Zip"), os.path.join(place.c, "Program Files", "7-Zip"))
drive_files(place, system=registry(program("7-Zip", GOOD)))
code, lines, err = removal(place, "7-Zip")
check("remove-a-link-in-the-place-of-the-folder-goes-as-a-link", (0, False, True, True, "Its folder is gone (1 file)."),
      (code, there(place, "Program Files/7-Zip"), os.path.exists(os.path.join(outside, "7-Zip", "Uninstall.exe")),
       os.path.exists(os.path.join(outside, "precious.txt")), lines[1]))
place = Place()
outside = outside_folder(place)
os.makedirs(os.path.join(outside, "7-Zip"))
with open(os.path.join(outside, "7-Zip", "Uninstall.exe"), "w") as handle:
    handle.write("MZ")
os.symlink(outside, os.path.join(place.c, "Program Files"))
drive_files(place, system=registry(program("7-Zip", GOOD)))
code, lines, err = removal(place, "7-Zip")
check("remove-a-link-in-the-place-of-programs-is-not-gone-through", (0, True, True, "Its folder was not there any more."),
      (code, os.path.exists(os.path.join(outside, "7-Zip", "Uninstall.exe")), os.path.exists(os.path.join(outside, "precious.txt")), lines[1]))
place = Place()
outside = outside_folder(place)
os.makedirs(os.path.join(outside, "Program Files", "7-Zip"))
with open(os.path.join(outside, "Program Files", "7-Zip", "Uninstall.exe"), "w") as handle:
    handle.write("MZ")
shutil.rmtree(place.c)
os.symlink(outside, place.c)
drive_files(place, system=registry(program("7-Zip", GOOD)))
code, lines, err = removal(place, "7-Zip")
check("remove-a-link-in-the-place-of-the-c-drive-is-not-gone-through", (0, True, True, "The C drive of the .exe drive is not there, so no folder was taken away."),
      (code, os.path.exists(os.path.join(outside, "Program Files", "7-Zip", "Uninstall.exe")), os.path.exists(os.path.join(outside, "precious.txt")), lines[1]))
# a list that is a link is not read, and nothing at all is taken away before it is
place = zip_place()
other = os.path.join(TMP, "linked-list.reg")
os.rename(os.path.join(place.drive, "system.reg"), other)
os.symlink(other, os.path.join(place.drive, "system.reg"))
code, lines, err = removal(place, "7-Zip")
check("remove-a-list-that-is-a-link-stops-before-anything-goes", (5, [], True, True),
      (code, lines, "system.reg (not an ordinary file)" in err, there(place, "Program Files/7-Zip/Uninstall.exe")))
place = zip_place()
with open(os.path.join(place.drive, "user.reg"), "wb") as handle:
    handle.truncate(pcmenu.MAX_REGISTRY + 1)
before = drive_bytes(place)
code, lines, err = removal(place, "7-Zip")
check("remove-a-list-that-is-too-big-stops-before-anything-goes", (5, True, before, True),
      (code, "user.reg (too big)" in err, drive_bytes(place), there(place, "Program Files/7-Zip/Uninstall.exe")))

# the places and the folders of the system
for label, parts, ok in (("a-programs-own-folder", ["Program Files", "Tool"], True),
                         ("a-programs-folder-in-the-32-bit-place", ["Program Files (x86)", "Tool"], True),
                         ("a-folder-deeper-in", ["Program Files", "Tool", "bin"], True),
                         ("the-place-itself", ["Program Files"], False), ("the-c-drive", [], False),
                         ("the-systems-own-folder", ["Windows", "System32", "x"], False),
                         ("common-files", ["Program Files", "Common Files"], False),
                         ("common-files-in-capitals", ["PROGRAM FILES", "COMMON FILES", "x"], False),
                         ("windows-nt", ["Program Files", "Windows NT"], False),
                         ("a-system-folder-in-the-32-bit-place", ["Program Files (x86)", "Internet Explorer"], False),
                         ("the-folder-of-the-layer", ["Program Files", "Wine"], False),
                         ("the-documents", ["users", "user", "Documents", "Tool"], False),
                         ("the-desktop", ["users", "user", "Desktop", "Tool"], False), ("the-account", ["users", "user"], False),
                         ("the-local-data-itself", ["users", "user", "AppData", "Local"], False),
                         ("a-program-in-the-local-data", ["users", "user", "AppData", "Local", "Tool"], True),
                         ("a-program-in-the-local-programs", ["users", "user", "AppData", "Local", "Programs", "Tool"], True),
                         ("the-local-programs-itself", ["users", "user", "AppData", "Local", "Programs"], False),
                         ("the-roaming-data", ["users", "user", "AppData", "Roaming", "Tool"], False),
                         ("the-temporary-files", ["users", "user", "AppData", "Local", "Temp", "x"], False),
                         ("microsofts-own-folder-in-the-local-data", ["users", "user", "AppData", "Local", "Microsoft", "x"], False),
                         ("the-installer-folder", ["users", "user", "AppData", "Local", "Package Cache", "x"], False),
                         ("folders-inside-folders-too-deep", ["Program Files"] + ["d"] * 12, False)):
    check("remove-folder-check-%s" % label, ok, pcmenu.valid_folder(parts))
FOLDER_TOOL = ["Program Files", "Tool"]
for label, values, others, expected in (
        ("the-install-location", {"installlocation": "C:\\Program Files\\Tool\\"}, [], (FOLDER_TOOL, "")),
        ("slashes-in-the-install-location", {"installlocation": "C:/Program Files/Tool"}, [], (FOLDER_TOOL, "")),
        ("quotes-in-the-install-location", {"installlocation": '"C:\\Program Files\\Tool"'}, [], (FOLDER_TOOL, "")),
        ("the-install-location-wins-over-the-icon", {"installlocation": "C:\\Program Files\\Tool", "displayicon": "C:\\Program Files\\Other\\o.exe,0"}, [], (FOLDER_TOOL, "")),
        ("the-icon-when-the-location-is-the-systems", {"installlocation": "C:\\Windows\\System32", "displayicon": '"C:\\Program Files\\Tool\\tool.exe",0'}, [], (FOLDER_TOOL, "")),
        ("the-icon-alone-with-a-number", {"displayicon": '"C:\\Program Files\\Tool\\bin\\tool.exe",0'}, [], (FOLDER_TOOL, "")),
        ("the-uninstall-command", {"uninstallstring": '"C:\\Program Files\\Tool\\bin\\u.exe" /S'}, [], (FOLDER_TOOL, "")),
        ("a-deeper-folder-when-another-entry-is-in-the-first", {"displayicon": '"C:\\Program Files\\Tool\\bin\\tool.exe",0'},
         ["program files\\tool\\u.exe"], (FOLDER_TOOL + ["bin"], "")),
        ("nothing-when-another-entry-is-in-the-same-folder", {"displayicon": '"C:\\Program Files\\Tool\\bin\\tool.exe",0'},
         ["program files\\tool\\bin\\o.exe"], (None, "another program is in the same folder, so the folder was kept")),
        ("nothing-when-another-entry-is-in-the-install-location", {"installlocation": "C:\\Program Files\\Tool"},
         ["program files\\tool\\o.exe"], (None, "another program is in the same folder, so the folder was kept")),
        ("a-folder-that-only-starts-with-the-same-letters-is-another-folder", {"installlocation": "C:\\Program Files\\Tool"},
         ["program files\\tool 2\\o.exe"], (FOLDER_TOOL, "")),
        ("nothing-for-the-installer-of-the-system", {"uninstallstring": "C:\\Windows\\system32\\msiexec.exe /x {GUID}"}, [],
         (None, "its folder was not found in the usual places, so no folder was taken away")),
        ("nothing-for-another-drive", {"installlocation": "D:\\Program Files\\Tool"}, [],
         (None, "its folder was not found in the usual places, so no folder was taken away")),
        ("nothing-for-a-path-with-two-dots", {"installlocation": "C:\\Program Files\\Tool\\..\\Other"}, [],
         (None, "its folder was not found in the usual places, so no folder was taken away")),
        ("nothing-for-the-documents", {"installlocation": "C:\\users\\user\\Documents\\Tool"}, [],
         (None, "its folder was not found in the usual places, so no folder was taken away")),
        ("nothing-for-a-number", {"installlocation": 5}, [], (None, "its folder was not found in the usual places, so no folder was taken away")),
        ("nothing-without-a-word", {}, [], (None, "its folder was not found in the usual places, so no folder was taken away"))):
    check("remove-choice-%s" % label, expected, pcmenu.choose_folder(values, others))

# the places and the folders, through the whole command
for label, values, files, kept in (
        ("the-folder-of-the-system-is-kept", [("DisplayName", "Sneaky"), ("InstallLocation", "C:\\\\Windows\\\\system32"),
                                              ("UninstallString", "C:\\\\Windows\\\\system32\\\\msiexec.exe /x")], ["Windows/system32/kernel32.dll"],
         "Windows/system32/kernel32.dll"),
        ("common-files-are-kept", [("DisplayName", "Sneaky"), ("InstallLocation", "C:\\\\Program Files\\\\Common Files"),
                                   ("UninstallString", "C:\\\\Program Files\\\\Common Files\\\\x\\\\u.exe")], ["Program Files/Common Files/x/u.exe"],
         "Program Files/Common Files/x/u.exe"),
        ("the-documents-are-kept", [("DisplayName", "Sneaky"), ("InstallLocation", "C:\\\\users\\\\user\\\\Documents"),
                                    ("UninstallString", "C:\\\\users\\\\user\\\\Documents\\\\u.exe")], ["users/user/Documents/letter.txt"],
         "users/user/Documents/letter.txt"),
        ("the-whole-c-drive-is-kept", [("DisplayName", "Sneaky"), ("InstallLocation", "C:\\\\"), ("UninstallString", "C:\\\\u.exe")],
         ["u.exe", "Program Files/Other/o.exe"], "Program Files/Other/o.exe"),
        ("the-place-for-programs-is-kept", [("DisplayName", "Sneaky"), ("InstallLocation", "C:\\\\Program Files"),
                                            ("UninstallString", "C:\\\\Program Files\\\\u.exe")], ["Program Files/Other/o.exe"],
         "Program Files/Other/o.exe"),
        ("a-path-with-two-dots-is-kept", [("DisplayName", "Sneaky"), ("InstallLocation", "C:\\\\Program Files\\\\Tool\\\\..\\\\Other"),
                                          ("UninstallString", "x")], ["Program Files/Other/o.exe"], "Program Files/Other/o.exe")):
    place = Place()
    for name in files:
        place.exe(name)
    drive_files(place, system=registry(program("Sneaky", values)))
    code, lines, err = removal(place, "Sneaky")
    check("remove-%s" % label, (0, True, True), (code, there(place, kept),
                                                 any(line.startswith("Its folder was not found in the usual places") or line.startswith("Another program is in") for line in lines)))
    check("remove-%s-and-the-entry-goes-all-the-same" % label, registry(), drive_bytes(place))

# a program that shares its folder with another one
place = Place()
place.exe("Program Files/Suite/A/u.exe")
place.exe("Program Files/Suite/B/u.exe")
drive_files(place, system=registry(program("A", [("DisplayName", "Suite A"), ("UninstallString", "C:\\\\Program Files\\\\Suite\\\\A\\\\u.exe")]),
                                   program("B", [("DisplayName", "Suite B"), ("UninstallString", "C:\\\\Program Files\\\\Suite\\\\B\\\\u.exe")])))
code, lines, err = removal(place, "A")
check("remove-takes-the-deeper-folder-when-another-entry-is-in-the-first", (0, False, True), (code, there(place, "Program Files/Suite/A"), there(place, "Program Files/Suite/B/u.exe")))
place = Place()
place.exe("Program Files/Suite/u.exe")
same = [("UninstallString", "C:\\\\Program Files\\\\Suite\\\\u.exe")]
drive_files(place, system=registry(program("A", [("DisplayName", "Suite A")] + same), program("B", [("DisplayName", "Suite B")] + same)))
code, lines, err = removal(place, "A")
check("remove-keeps-a-folder-that-two-entries-use", (0, True, True), (code, there(place, "Program Files/Suite/u.exe"),
                                                                      "Another program is in the same folder, so the folder was kept." in lines))
check("remove-keeps-the-other-entry-of-that-folder", ["B|Suite B|||0"], listing(place)[1])
# the other key may be in the other file, and in the other view
place = Place()
place.exe("Program Files/Suite/u.exe")
drive_files(place, system=registry(program("A", [("DisplayName", "Suite A")] + same)), user=registry(program("B", [("DisplayName", "Suite B")] + same, base=WOW)))
check("remove-keeps-a-folder-that-an-entry-of-the-other-file-uses", (0, True), (removal(place, "A")[0], there(place, "Program Files/Suite/u.exe")))

# letter case, other spellings of the place, the user's own places
place = Place()
place.exe("Program Files/7-Zip/Uninstall.exe")
drive_files(place, system=registry(program("7-Zip", [("DisplayName", "7-Zip"), ("InstallLocation", "c:/PROGRAM FILES/7-zip/"), ("UninstallString", "x")])))
check("remove-letter-case-and-slashes-do-not-matter", (0, False), (removal(place, "7-Zip")[0], there(place, "Program Files/7-Zip")))
place = Place()
place.exe("Program Files/Tool/bin/tool.exe")
drive_files(place, system=registry(program("Tool", [("DisplayName", "Tool"), ("UninstallString", "x"),
                                                     ("DisplayIcon", '\\"C:\\\\Program Files\\\\Tool\\\\bin\\\\tool.exe\\",0')])))
check("remove-the-icon-with-quotes-and-a-number-names-the-folder", (0, False), (removal(place, "Tool")[0], there(place, "Program Files/Tool")))
place = Place()
place.exe("users/user/AppData/Local/Programs/Tool/tool.exe")
place.exe("users/user/AppData/Local/Programs/Other/o.exe")
drive_files(place, system=registry(program("Tool", [("DisplayName", "Tool"), ("UninstallString", "x"),
                                                     ("InstallLocation", "C:\\\\users\\\\user\\\\AppData\\\\Local\\\\Programs\\\\Tool")])))
check("remove-a-program-in-the-users-own-place", (0, False, True), (removal(place, "Tool")[0], there(place, "users/user/AppData/Local/Programs/Tool"),
                                                                    there(place, "users/user/AppData/Local/Programs/Other/o.exe")))
place = Place()
place.exe("Program Files/Tool/tool.exe")
drive_files(place, system=registry(program("Tool", [("DisplayName", "Tool"), ("UninstallString", "x"), ("InstallLocation", "C:\\\\Program Files\\\\Tool")])))
shutil.rmtree(os.path.join(place.c, "Program Files", "Tool"))
code, lines, err = removal(place, "Tool")
check("remove-a-folder-that-is-gone-already-is-said-and-the-entry-goes", (0, True, registry()), (code, "Its folder was not there any more." in lines, drive_bytes(place)))

# a folder without rights inside, and one with many levels
place = zip_place()
locked = place.write("Program Files/7-Zip/locked/secret.txt", b"x")
os.chmod(os.path.dirname(locked), 0o000)
code, lines, err = removal(place, "7-Zip")
check("remove-a-folder-without-rights-is-taken-away-too", (0, False), (code, there(place, "Program Files/7-Zip")))
place = zip_place()
deep = os.path.join(place.c, "Program Files/7-Zip", *["d%d" % number for number in range(pcmenu.MAX_REMOVE_DEPTH + 5)])
os.makedirs(deep)
before = drive_bytes(place)
code, lines, err = removal(place, "7-Zip")
check("remove-folders-that-go-too-deep-are-said-and-the-entry-stays", (5, "7-Zip 23.01 (x64) was not taken away completely.", True, before),
      (code, lines[0], any("could not be taken away completely" in line for line in lines), drive_bytes(place)))
check("remove-the-other-program-is-untouched-after-a-failure", True, there(place, "Program Files/Other/unins000.exe"))

# the shortcuts that start it
place = zip_place()
outside = outside_folder(place)
target = "C:\\Program Files\\7-Zip\\7zFM.exe"
place.write(PROGRAMS + "/7-Zip/7-Zip File Manager.lnk", lnk(target))
place.write(PROGRAMS + "/7-Zip/Help.lnk", lnk("C:\\Program Files\\7-Zip\\7-zip.chm"))
place.write(PROGRAMS + "/Other tool.lnk", lnk("C:\\Program Files\\Other\\other.exe"))
place.write(PROGRAMS + "/Extra.lnk", lnk("C:\\Program Files\\7-Zip Extra\\extra.exe"))
place.write(PROGRAMS + "/Suite/7-Zip again.lnk", lnk("c:\\program files\\7-zip\\7zFM.exe"))
place.write(PROGRAMS + "/Suite/Other in the suite.lnk", lnk("C:\\Program Files\\Other\\other.exe"))
place.write("users/user/Desktop/7-Zip.lnk", lnk(target))
place.write("users/user/AppData/Roaming/Microsoft/Windows/Start Menu/Programs/7-Zip User.lnk", lnk(target))
os.rename(place.write("outside-shortcut.lnk", lnk(target)), os.path.join(outside, "linked.lnk"))
os.symlink(os.path.join(outside, "linked.lnk"), os.path.join(place.c, PROGRAMS, "Linked.lnk"))
code, lines, err = removal(place, "7-Zip")
check("remove-says-how-many-shortcuts-went", (0, "5 shortcuts are gone."), (code, lines[2]))
check("remove-the-shortcuts-of-the-program-are-gone", [False] * 5, [there(place, name) for name in (
    PROGRAMS + "/7-Zip/7-Zip File Manager.lnk", PROGRAMS + "/7-Zip/Help.lnk", PROGRAMS + "/Suite/7-Zip again.lnk", "users/user/Desktop/7-Zip.lnk",
    "users/user/AppData/Roaming/Microsoft/Windows/Start Menu/Programs/7-Zip User.lnk")])
check("remove-the-folder-of-the-start-menu-it-emptied-is-gone", False, there(place, PROGRAMS + "/7-Zip"))
check("remove-the-folder-of-the-start-menu-with-another-shortcut-stays", [True, True], [there(place, PROGRAMS + "/Suite"), there(place, PROGRAMS + "/Suite/Other in the suite.lnk")])
check("remove-the-shortcuts-of-other-programs-stay", [True, True], [there(place, PROGRAMS + "/Other tool.lnk"), there(place, PROGRAMS + "/Extra.lnk")])
check("remove-a-shortcut-that-is-a-link-stays-as-it-is", (True, True), (there(place, PROGRAMS + "/Linked.lnk"), os.path.exists(os.path.join(outside, "linked.lnk"))))
place = Place()
place.exe("Program Files/Solo/u.exe")
drive_files(place, system=registry(program("Solo", [("DisplayName", "Solo"), ("UninstallString", "C:\\\\Program Files\\\\Solo\\\\u.exe")])))
place.write(PROGRAMS + "/Solo.lnk", lnk("C:\\Program Files\\Solo\\u.exe"))
check("remove-says-one-shortcut-in-the-singular", "1 shortcut is gone.", removal(place, "Solo")[1][2])
place = Place()
place.exe("Program Files/Solo/u.exe")
drive_files(place, system=registry(program("Solo", [("DisplayName", "Solo"), ("UninstallString", "C:\\\\Program Files\\\\Solo\\\\u.exe")])))
check("remove-says-nothing-of-shortcuts-when-there-are-none", [], [line for line in removal(place, "Solo")[1] if "shortcut" in line])
place = zip_place()
place.write(PROGRAMS + "/Other tool.lnk", lnk("C:\\Program Files\\Other\\other.exe"))
place.write(PROGRAMS + "/Broken.lnk", b"this is no shortcut" * 20)
check("remove-shortcuts-that-start-nothing-of-it-and-broken-ones-stay", (0, [True, True]),
      (removal(place, "7-Zip")[0], [there(place, PROGRAMS + "/Other tool.lnk"), there(place, PROGRAMS + "/Broken.lnk")]))

# it works while the Start menu has its own entries: it does not touch them (open-app does that afterwards)
place = zip_place()
os.makedirs(place.apps)
with open(os.path.join(place.apps, "personal-os-pc-0123456789ab.desktop"), "w") as handle:
    handle.write("[Desktop Entry]\nName=Mine\n")
removal(place, "7-Zip")
check("remove-leaves-the-entries-of-the-start-menu-to-update", ["personal-os-pc-0123456789ab.desktop"], sorted(os.listdir(place.apps)))

# what goes out of the list, as the function that does it sees it: the sections of that program and of the keys below it, nothing else
def section(key, base=UNINSTALL):
    return program(key, [("DisplayName", key)], base=base)


MORE = FONTS.replace("Fonts", "More")
text = registry(FONTS, section("A"), section("A B"), section("A\\\\Sub"), section("a"), section("A", base=WOW), MORE)
check("remove-drop-takes-the-sections-of-the-key-and-below-it-only", (registry(FONTS, section("A B"), section("a"), MORE), 3),
      pcmenu.drop_program_sections(text, "A"))
check("remove-drop-with-carriage-returns", (registry(FONTS, section("A B"), section("a"), MORE).replace(b"\n", b"\r\n"), 3),
      pcmenu.drop_program_sections(text.replace(b"\n", b"\r\n"), "A"))
check("remove-drop-a-key-that-is-not-there-changes-nothing", (text, 0), pcmenu.drop_program_sections(text, "Z"))
check("remove-drop-nothing-from-nothing", (b"", 0), pcmenu.drop_program_sections(b"", "A"))
check("remove-drop-the-last-section-without-a-blank-line-after-it", (registry(FONTS)[:-1], 1),      # the blank line before it ends the file
      pcmenu.drop_program_sections(registry(FONTS) + section("A").rstrip("\n").encode(), "A"))
check("remove-drop-a-section-that-is-followed-by-another-without-a-blank-line", (registry(FONTS, section("B")), 1),
      pcmenu.drop_program_sections(registry(FONTS) + section("A").rstrip("\n").encode() + b"\n" + section("B").encode(), "A"))
check("remove-drop-leaves-lines-after-the-blank-line", (registry(section("B")) + b"stray line\n", 1),
      pcmenu.drop_program_sections(registry(section("A"), section("B")) + b"stray line\n", "A"))

# ---- a program from an installer package (.msi) ------------------------------------------------------------------------------------------------------
# It has no folder in its entry (its key is the package's product code, and its uninstall command is the installer service's), so
# its files are found from the installer service's record of the package in the registry files, and that record goes with the
# entry: left behind, the same package would be taken for one that is installed already.
PRODUCT = "{23170F69-40C1-2702-2409-000001000000}"
OTHER_PRODUCT = "{F1C3AF50-8B56-4A69-A00C-00773FE42F30}"
SQUASHED = pcmenu.squash_guid(PRODUCT)
OTHER_SQUASHED = pcmenu.squash_guid(OTHER_PRODUCT)
SERVICE = "Software\\\\Microsoft\\\\Windows\\\\CurrentVersion\\\\Installer\\\\UserData\\\\S-1-5-18"
CLASSES = "Software\\\\Classes\\\\Installer"
UPGRADES = "Software\\\\Microsoft\\\\Windows\\\\CurrentVersion\\\\Installer\\\\UpgradeCodes"       # where the installer service lists the products of an upgrade code
PERSONAL_UPGRADES = "Software\\\\Microsoft\\\\Installer\\\\UpgradeCodes"
UPGRADE_A = "5D6A720F0E0B4F9B0A5D7A2EA1B3C4D5"
UPGRADE_B = "1F2E3D4C5B6A79880123456789ABCDEF"


def reg_section(header, values=()):
    lines = ["[%s] 1700000000" % header, "#time=1db4e5a2f1d8d3a"] + ['"%s"="%s"' % pair for pair in values]
    return "\n".join(lines) + "\n\n"


def squash_reference(guid):
    """Wine's own way to write a code GUID in the registry, written out again, differently"""
    digits = guid.strip("{}").replace("-", "")
    return "".join([digits[7 - at] for at in range(8)] + [digits[11 - at] for at in range(4)] + [digits[15 - at] for at in range(4)]
                   + [digits[16 + 2 * at + 1 - side] for at in range(8) for side in range(2)]).upper()


for guid in (PRODUCT, OTHER_PRODUCT, "{00000000-0000-0000-0000-000000000000}", "{ABCDEF01-2345-6789-abcd-ef0123456789}"):
    check("msi-squash-%s" % guid, squash_reference(guid), pcmenu.squash_guid(guid))
check("msi-squash-known-value", "05FA3C1F65B896A40AC00077F34EF203", pcmenu.squash_guid(OTHER_PRODUCT))
check("msi-the-squashed-code-is-32-letters", 32, len(SQUASHED))

for label, key, values, expected in (
        ("a-product-code-with-the-flag", PRODUCT, {"windowsinstaller": 1}, True),
        ("a-product-code-with-the-installer-service-as-the-command", PRODUCT, {"uninstallstring": "MsiExec.exe /I%s" % PRODUCT}, True),
        ("a-product-code-with-the-service-by-its-path", PRODUCT, {"uninstallstring": '"C:\\Windows\\system32\\msiexec.exe" /x %s' % PRODUCT}, True),
        ("a-product-code-with-the-service-in-capitals-and-slashes", PRODUCT, {"uninstallstring": "C:/WINDOWS/SYSTEM32/MSIEXEC /x %s" % PRODUCT}, True),
        ("the-command-that-is-only-the-service", PRODUCT, {"uninstallstring": "msiexec"}, True),
        ("a-product-code-with-another-command", PRODUCT, {"uninstallstring": "C:\\Program Files\\X\\unins000.exe"}, False),
        ("a-command-that-only-ends-like-the-service", PRODUCT, {"uninstallstring": "C:\\Program Files\\X\\notmsiexec.exe /x"}, False),
        ("a-flag-that-is-off", PRODUCT, {"windowsinstaller": 0, "uninstallstring": "x"}, False),
        ("a-flag-that-is-a-text", PRODUCT, {"windowsinstaller": "1"}, False),
        ("a-name-that-is-no-product-code", "Some Program", {"windowsinstaller": 1}, False),
        ("a-product-code-with-letters-added", PRODUCT[:-1] + "x}", {"windowsinstaller": 1}, False),
        ("a-product-code-without-braces", PRODUCT[1:-1], {"windowsinstaller": 1}, False),
        ("a-product-code-with-more-after-it", PRODUCT + "_is1", {"windowsinstaller": 1}, False),
        ("nothing", PRODUCT, {}, False)):
    check("msi-is-%s" % label, expected, pcmenu.is_msi(key, values))

# which sections are the record of a product
RECORD = SQUASHED.lower()
for label, header, expected in (
        ("the-product", CLASSES + "\\\\Products\\\\" + SQUASHED, "section"),
        ("below-the-product", CLASSES + "\\\\Products\\\\" + SQUASHED + "\\\\SourceList\\\\Net", "section"),
        ("the-features", CLASSES + "\\\\Features\\\\" + SQUASHED, "section"),
        ("the-product-of-one-person", "Software\\\\Microsoft\\\\Installer\\\\Products\\\\" + SQUASHED, "section"),
        ("the-features-of-one-person", "Software\\\\Microsoft\\\\Installer\\\\Features\\\\" + SQUASHED, "section"),
        ("the-data-of-the-product", SERVICE + "\\\\Products\\\\" + SQUASHED + "\\\\InstallProperties", "section"),
        ("the-data-of-the-product-itself", SERVICE + "\\\\Products\\\\" + SQUASHED, "section"),
        ("the-data-in-small-letters", SERVICE.lower() + "\\\\products\\\\" + RECORD + "\\\\features", "section"),
        ("the-data-of-one-person", SERVICE.replace("S-1-5-18", "S-1-5-21-0-0-0-1000") + "\\\\Products\\\\" + SQUASHED + "\\\\Features", "section"),
        ("the-managed-product", "Software\\\\Microsoft\\\\Windows\\\\CurrentVersion\\\\Installer\\\\Managed\\\\S-1-5-18\\\\Installer\\\\Products\\\\" + SQUASHED, "section"),
        ("the-list-of-files", SERVICE + "\\\\Components\\\\" + "A" * 32, "values"),
        ("the-products-of-an-upgrade-code", UPGRADES + "\\\\" + UPGRADE_A, "values"),
        ("the-products-of-an-upgrade-code-in-the-classes", CLASSES + "\\\\UpgradeCodes\\\\" + UPGRADE_A, "values"),
        ("the-products-of-an-upgrade-code-of-one-person", PERSONAL_UPGRADES + "\\\\" + UPGRADE_A, "values"),
        ("the-products-of-an-upgrade-code-in-small-letters", UPGRADES.lower() + "\\\\" + UPGRADE_A.lower(), "values"),
        ("the-upgrade-codes-as-a-whole", UPGRADES, None),
        ("the-upgrade-codes-as-a-whole-in-the-classes", CLASSES + "\\\\UpgradeCodes", None),
        ("below-an-upgrade-code", UPGRADES + "\\\\" + UPGRADE_A + "\\\\More", None),
        ("an-upgrade-code-that-is-no-code", UPGRADES + "\\\\" + "Z" * 32, None),
        ("an-upgrade-code-that-is-short", UPGRADES + "\\\\" + UPGRADE_A[:31], None),
        ("an-upgrade-code-below-the-data-of-a-person", SERVICE + "\\\\UpgradeCodes\\\\" + UPGRADE_A, None),
        ("another-product", CLASSES + "\\\\Products\\\\" + OTHER_SQUASHED, None),
        ("another-product-below-the-service", SERVICE + "\\\\Products\\\\" + OTHER_SQUASHED + "\\\\InstallProperties", None),
        ("a-product-code-that-only-starts-like-it", CLASSES + "\\\\Products\\\\" + SQUASHED + "0", None),
        ("the-list-of-products", CLASSES + "\\\\Products", None),
        ("the-list-of-files-as-a-whole", SERVICE + "\\\\Components", None),
        ("a-list-of-files-with-a-short-name", SERVICE + "\\\\Components\\\\" + "A" * 31, None),
        ("below-a-list-of-files", SERVICE + "\\\\Components\\\\" + "A" * 32 + "\\\\More", None),
        ("a-person-who-is-no-account", SERVICE.replace("S-1-5-18", "Someone") + "\\\\Products\\\\" + SQUASHED, None),
        ("a-program-key", "Software\\\\Microsoft\\\\Windows\\\\CurrentVersion\\\\Uninstall\\\\" + PRODUCT, None),
        ("something-else-with-the-code-in-it", "Software\\\\Vendor\\\\" + SQUASHED, None),
        ("nothing", "", None)):
    check("msi-record-section-%s" % label, expected, pcmenu.msi_section_mode(header, RECORD))


def package_records(product_squashed):
    """what the installer service writes for a package: the product, its features, and its data"""
    return (reg_section(CLASSES + "\\\\Products\\\\" + product_squashed, [("ProductName", "Pack")])
            + reg_section(CLASSES + "\\\\Products\\\\" + product_squashed + "\\\\SourceList", [("PackageName", "pack.msi")])
            + reg_section(CLASSES + "\\\\Features\\\\" + product_squashed, [("Complete", "x")])
            + reg_section(SERVICE + "\\\\Products\\\\" + product_squashed + "\\\\InstallProperties", [("DisplayName", "Pack")])
            + reg_section(SERVICE + "\\\\Products\\\\" + product_squashed + "\\\\Features", [("Complete", "")]))


def upgrade_records(product_squashed, upgrade_squashed):
    """what the installer service writes about the upgrade code of a package: the package is one of the products that stand for it,
    in two places"""
    return (reg_section(UPGRADES + "\\\\" + upgrade_squashed, [(product_squashed, "")])
            + reg_section(CLASSES + "\\\\UpgradeCodes\\\\" + upgrade_squashed, [(product_squashed, "")]))


def components(*lists):
    """the lists of files: one for each file, whose lines are named for the products that have it. LISTS: [(name, [(product, path)])]"""
    return "".join(reg_section(SERVICE + "\\\\Components\\\\" + name, values) for name, values in lists)


COMP_EXE, COMP_DAT, COMP_LNK, COMP_DLL, COMP_OTHER = ["A000000000000000000000000000000%d" % number for number in (1, 2, 3, 4)] + ["B0000000000000000000000000000001"]
PACK_EXE = "C:\\\\Program Files\\\\Pack\\\\pack.exe"
PACK_DAT = "C:\\\\Program Files\\\\Pack\\\\data\\\\x.dat"
PACK_LNK = "C:\\\\ProgramData\\\\Microsoft\\\\Windows\\\\Start Menu\\\\Programs\\\\Pack\\\\Pack.lnk"
SHARED_DLL = "C:\\\\windows\\\\system32\\\\pack.dll"            # a file that two packages have
OTHER_EXE = "C:\\\\Program Files\\\\Other Pack\\\\o.exe"


def single(path):
    return path.replace("\\\\", "\\")


def pack_components(first, second):
    """the lists of files of the two packages: the first one's files, a file that both have, and the second one's file"""
    return components((COMP_EXE, [(first, PACK_EXE)]), (COMP_DAT, [(first, PACK_DAT)]), (COMP_LNK, [(first, PACK_LNK)]),
                      (COMP_DLL, [(first, SHARED_DLL), (second, SHARED_DLL)]), (COMP_OTHER, [(second, OTHER_EXE)]))


check("msi-the-paths-of-a-record", [single(PACK_EXE), single(PACK_DAT), single(PACK_LNK), single(SHARED_DLL)],
      pcmenu.msi_component_paths(registry(pack_components(SQUASHED, OTHER_SQUASHED)), RECORD))
check("msi-the-paths-of-a-record-of-the-other-product", [single(SHARED_DLL), single(OTHER_EXE)],
      pcmenu.msi_component_paths(registry(pack_components(SQUASHED, OTHER_SQUASHED)), OTHER_SQUASHED.lower()))
check("msi-the-paths-of-a-record-of-a-product-that-is-in-none", [], pcmenu.msi_component_paths(registry(pack_components(SQUASHED, OTHER_SQUASHED)), "0" * 32))
check("msi-the-paths-of-nothing", [], pcmenu.msi_component_paths(b"", RECORD))
check("msi-the-paths-need-a-list-of-files", [], pcmenu.msi_component_paths(
    registry(reg_section(CLASSES + "\\\\Products\\\\" + SQUASHED, [(SQUASHED, PACK_EXE)])), RECORD))
check("msi-the-paths-are-at-most", pcmenu.MAX_MSI_PATHS, len(pcmenu.msi_component_paths(
    registry(*[reg_section(SERVICE + "\\\\Components\\\\" + ("%032X" % number), [(SQUASHED, "C:\\\\Program Files\\\\P\\\\f%d.exe" % number)])
               for number in range(pcmenu.MAX_MSI_PATHS + 50)]), RECORD)))
check("msi-a-path-that-is-no-text-is-no-path", [], pcmenu.msi_component_paths(
    registry(reg_section(SERVICE + "\\\\Components\\\\" + "A" * 32, []).rstrip("\n") + '\n"%s"=dword:00000001\n\n' % SQUASHED), RECORD))
check("msi-the-folder-of-the-files", ["Program Files", "Pack"], pcmenu.package_folder([single(PACK_EXE), single(PACK_DAT), single(PACK_LNK), single(SHARED_DLL)]))
check("msi-the-folder-needs-one-place", None, pcmenu.package_folder(["C:\\Program Files\\A\\a.exe", "C:\\Program Files\\B\\b.exe"]))
check("msi-the-folder-is-one-when-the-files-are-in-it-all", ["Program Files", "A"], pcmenu.package_folder(["C:\\Program Files\\A\\a.exe", "C:\\Program Files\\A\\bin\\b.exe"]))
check("msi-the-folder-of-the-system-is-none", None, pcmenu.package_folder(["C:\\windows\\system32\\a.dll", "C:\\Program Files\\Common Files\\x\\a.dll"]))
check("msi-no-files-no-folder", None, pcmenu.package_folder([]))
check("msi-a-file-in-the-place-itself-is-no-folder", None, pcmenu.package_folder(["C:\\Program Files\\a.exe"]))
check("msi-the-folder-is-the-last-thing-to-go-by", (["Program Files", "Pack"], ""), pcmenu.choose_folder({}, [], ["C:\\Program Files\\Pack\\pack.exe"]))
check("msi-the-entry-goes-before-the-record", (["Program Files", "Tool"], ""), pcmenu.choose_folder(
    {"installlocation": "C:\\Program Files\\Tool"}, [], ["C:\\Program Files\\Pack\\pack.exe"]))
check("msi-another-entry-in-the-folder-of-the-record-keeps-it", (None, "another program is in the same folder, so the folder was kept"),
      pcmenu.choose_folder({}, ["program files\\pack\\o.exe"], ["C:\\Program Files\\Pack\\pack.exe"]))

# what goes out of the files
ARP = program(PRODUCT, [("DisplayName", "Pack 1.0"), ("DisplayVersion", "1.0"), ("WindowsInstaller", 1),
                        ("UninstallString", "MsiExec.exe /I%s" % PRODUCT)])
OTHER_ARP = program(OTHER_PRODUCT, [("DisplayName", "Other Pack"), ("WindowsInstaller", 1), ("UninstallString", "MsiExec.exe /I%s" % OTHER_PRODUCT)])
WORLD = registry(FONTS, ARP, OTHER_ARP, package_records(SQUASHED), package_records(OTHER_SQUASHED), upgrade_records(SQUASHED, UPGRADE_A),
                 upgrade_records(OTHER_SQUASHED, UPGRADE_B), pack_components(SQUASHED, OTHER_SQUASHED), MORE)
# what is left when the record of the first package goes: the second one's, whole, and the lists of files and of upgrade codes
# without the first one's lines (a list that has no line left goes too, as the installer service takes such a key away itself)
LEFT = registry(FONTS, ARP, OTHER_ARP, package_records(OTHER_SQUASHED), upgrade_records(OTHER_SQUASHED, UPGRADE_B),
                components((COMP_DLL, [(OTHER_SQUASHED, SHARED_DLL)]), (COMP_OTHER, [(OTHER_SQUASHED, OTHER_EXE)])), MORE)
# 5 sections of the product, 2 lists of upgrade codes and 3 lists of files that are empty now: 10 sections; 2 + 3 + 1 lines
check("msi-drop-takes-the-record-and-its-lines-only", (LEFT, 10, 6), pcmenu.drop_msi_registration(WORLD, RECORD))
check("msi-drop-again-finds-nothing", (LEFT, 0, 0), pcmenu.drop_msi_registration(LEFT, RECORD))
check("msi-drop-with-carriage-returns", (LEFT.replace(b"\n", b"\r\n"), 10, 6), pcmenu.drop_msi_registration(WORLD.replace(b"\n", b"\r\n"), RECORD))
check("msi-drop-from-nothing", (b"", 0, 0), pcmenu.drop_msi_registration(b"", RECORD))
check("msi-drop-the-other-product", (registry(FONTS, ARP, OTHER_ARP, package_records(SQUASHED), upgrade_records(SQUASHED, UPGRADE_A),
                                              components((COMP_EXE, [(SQUASHED, PACK_EXE)]), (COMP_DAT, [(SQUASHED, PACK_DAT)]), (COMP_LNK, [(SQUASHED, PACK_LNK)]),
                                                         (COMP_DLL, [(SQUASHED, SHARED_DLL)])), MORE), 8, 4),
      pcmenu.drop_msi_registration(WORLD, OTHER_SQUASHED.lower()))
check("msi-drop-the-last-section-without-a-blank-line-after-it", (registry(FONTS)[:-1], 1, 0),
      pcmenu.drop_msi_registration(registry(FONTS) + reg_section(CLASSES + "\\\\Features\\\\" + SQUASHED, [("Complete", "x")]).rstrip("\n").encode(), RECORD))
# a list that has nothing left goes, at the end of a file with no blank line after it too; one that was empty before is not ours to take
check("msi-drop-the-last-list-without-a-blank-line-after-it", (registry(FONTS)[:-1], 1, 1),
      pcmenu.drop_msi_registration(registry(FONTS) + reg_section(UPGRADES + "\\\\" + UPGRADE_A, [(SQUASHED, "")]).rstrip("\n").encode(), RECORD))
EMPTY_LIST = registry(FONTS, reg_section(UPGRADES + "\\\\" + UPGRADE_A, []), MORE)
check("msi-drop-a-list-that-was-empty-before-stays", (EMPTY_LIST, 0, 0), pcmenu.drop_msi_registration(EMPTY_LIST, RECORD))
DEFAULT_LIST = registry(FONTS, reg_section(UPGRADES + "\\\\" + UPGRADE_A, [(SQUASHED, "")]).rstrip("\n") + '\n@="x"\n\n', MORE)
check("msi-drop-a-list-with-a-default-value-stays-with-it",
      (registry(FONTS, reg_section(UPGRADES + "\\\\" + UPGRADE_A, []).rstrip("\n") + '\n@="x"\n\n', MORE), 0, 1), pcmenu.drop_msi_registration(DEFAULT_LIST, RECORD))
OTHERS_LIST = registry(FONTS, reg_section(UPGRADES + "\\\\" + UPGRADE_A, [(SQUASHED, ""), (OTHER_SQUASHED, "")]), MORE)
check("msi-drop-a-list-with-another-product-stays-with-it",
      (registry(FONTS, reg_section(UPGRADES + "\\\\" + UPGRADE_A, [(OTHER_SQUASHED, "")]), MORE), 0, 1), pcmenu.drop_msi_registration(OTHERS_LIST, RECORD))
check("msi-drop-two-lists-in-a-row-both-go", (registry(FONTS, MORE), 2, 2), pcmenu.drop_msi_registration(
    registry(FONTS, reg_section(UPGRADES + "\\\\" + UPGRADE_A, [(SQUASHED, "")]), reg_section(CLASSES + "\\\\UpgradeCodes\\\\" + UPGRADE_A, [(SQUASHED, "")]), MORE), RECORD))
check("msi-drop-lists-in-the-same-file-of-one-person", (registry(FONTS), 1, 1), pcmenu.drop_msi_registration(
    registry(FONTS, reg_section(PERSONAL_UPGRADES + "\\\\" + UPGRADE_A, [(SQUASHED, "")])), RECORD))

# the word "kind"
def kind(place, *words, **more):
    result = place.run("kind", *words, **more)
    return result.returncode, result.stdout.splitlines(), result.stderr


place = Place()
drive_files(place, system=registry(ARP, program("Plain", [("DisplayName", "Plain"), ("UninstallString", "C:\\\\Program Files\\\\Plain\\\\u.exe")]),
                                   program("Wrongly", [("DisplayName", "Wrongly"), ("WindowsInstaller", 1), ("UninstallString", "x")]),
                                   program("{23170F69-40C1-2702-2409-000001000001}", [("DisplayName", "Guid"), ("UninstallString", "C:\\\\Program Files\\\\G\\\\u.exe")]),
                                   program("{23170F69-40C1-2702-2409-000001000002}", [("DisplayName", "Service"), ("UninstallString", "msiexec /x {23170F69-40C1-2702-2409-000001000002}")]),
                                   program("{23170F69-40C1-2702-2409-000001000003}", [("DisplayName", "Hidden"), ("WindowsInstaller", 1), ("SystemComponent", 1),
                                                                                      ("UninstallString", "msiexec /x")])),
            user=registry(program("{23170F69-40C1-2702-2409-000001000004}", [("DisplayName", "Of the person"), ("WindowsInstaller", 1), ("UninstallString", "x")])))
check("kind-of-a-package", (0, ["msi"], ""), kind(place, PRODUCT))
check("kind-of-a-package-by-its-command", (0, ["msi"], ""), kind(place, "{23170F69-40C1-2702-2409-000001000002}")[:3])
check("kind-of-a-package-in-the-other-file", (0, ["msi"], ""), kind(place, "{23170F69-40C1-2702-2409-000001000004}"))
check("kind-of-an-ordinary-program", (0, ["other"], ""), kind(place, "Plain"))
check("kind-of-a-name-that-says-it-is-one-and-is-none", (0, ["other"], ""), kind(place, "Wrongly"))
check("kind-of-a-code-with-another-command", (0, ["other"], ""), kind(place, "{23170F69-40C1-2702-2409-000001000001}"))
code, lines, err = kind(place, "{23170F69-40C1-2702-2409-000001000003}")
check("kind-of-a-hidden-one-is-not-in-the-list", (4, [], True), (code, lines, "is not in the list of installed programs" in err))
code, lines, err = kind(place, "Nobody")
check("kind-of-one-that-is-not-there", (4, [], True), (code, lines, "is not in the list of installed programs" in err))
for label, words in (("nothing", ()), ("two-names", ("Plain", "Wrongly")), ("a-name-with-a-bar", ("a|b",)), ("a-leading-space", (" Plain",)), ("a-new-line", ("Plain\nx",))):
    code, lines, err = kind(place, *words)
    check("kind-%s-is-refused" % label, (2, [], True), (code, lines, "kind needs the name of a program" in err))
check("kind-the-administrator-may-look", 0, place.run("kind", PRODUCT, PERSONAL_OS_TEST_UID="0").returncode)
place = Place()
shutil.rmtree(place.drive)
code, lines, err = kind(place, PRODUCT)
check("kind-without-a-drive-says-so", (2, [], True), (code, lines, "there is no .exe drive" in err))
place = Place()
check("kind-without-a-list-it-is-not-in-the-list", 4, kind(place, PRODUCT)[0])

# a package is taken away: the folder from the record, the entry, the record, and nothing of the other package
def pack_place(system=None, user=None):
    place = Place()
    place.exe("Program Files/Pack/pack.exe")
    place.write("Program Files/Pack/data/x.dat", b"data")
    place.exe("Program Files/Other Pack/o.exe")
    place.write("windows/system32/pack.dll", b"shared")
    drive_files(place, system=WORLD if system is None else system, user=user)
    return place


place = pack_place()
before = drive_bytes(place)
code, lines, err = removal(place, PRODUCT)
check("msi-remove-says-what-went", (0, ["Pack 1.0 was taken away.", "Its folder is gone (2 files).",
                                        "Its entry is gone from the list of installed programs.", "The installer's record of it is gone."], ""), (code, lines, err))
check("msi-remove-its-folder-is-gone", False, there(place, "Program Files/Pack"))
check("msi-remove-the-other-package-and-the-shared-file-stay", [True, True], [there(place, "Program Files/Other Pack/o.exe"), there(place, "windows/system32/pack.dll")])
check("msi-remove-leaves-exactly-the-rest-of-the-list", LEFT.replace(ARP.encode(), b""), drive_bytes(place))
check("msi-remove-the-list-shows-the-other-one-only", [OTHER_PRODUCT + "|Other Pack|||0"], listing(place)[1])
check("msi-remove-twice-is-not-in-the-list", 4, removal(place, PRODUCT)[0])
# the other package goes the same way, and takes only its own folder
place = pack_place()
code, lines, err = removal(place, OTHER_PRODUCT)
check("msi-remove-the-other-one", (0, False, True, True), (code, there(place, "Program Files/Other Pack"), there(place, "Program Files/Pack/pack.exe"),
                                                           there(place, "windows/system32/pack.dll")))
check("msi-remove-the-other-one-leaves-the-first-ones-record", True, SQUASHED.encode() in drive_bytes(place) and PRODUCT.encode() in drive_bytes(place))

# no folder in the record: the folder is not found, the entry and the record go all the same
place = pack_place(system=registry(ARP, package_records(SQUASHED), components((COMP_DLL, [(SQUASHED, SHARED_DLL)]))))
code, lines, err = removal(place, PRODUCT)
check("msi-remove-without-a-folder-says-so-and-takes-the-rest", (0, True, True, registry()), (code, "Its folder was not found in the usual places, so no folder was taken away." in lines,
                                                                                            "The installer's record of it is gone." in lines, drive_bytes(place)))
check("msi-remove-without-a-folder-leaves-the-files", [True, True], [there(place, "Program Files/Pack/pack.exe"), there(place, "windows/system32/pack.dll")])
# the files of the record are in two folders: none is taken
place = pack_place(system=registry(ARP, package_records(SQUASHED), components((COMP_EXE, [(SQUASHED, PACK_EXE)]), (COMP_OTHER, [(SQUASHED, OTHER_EXE)]))))
code, lines, err = removal(place, PRODUCT)
check("msi-remove-with-two-folders-takes-none", (0, True, True), (code, there(place, "Program Files/Pack/pack.exe") and there(place, "Program Files/Other Pack/o.exe"),
                                                                   "Its folder was not found in the usual places, so no folder was taken away." in lines))
# the record is in the other file, the entry in the first
place = pack_place(system=registry(FONTS, ARP), user=registry(package_records(SQUASHED), pack_components(SQUASHED, OTHER_SQUASHED)))
code, lines, err = removal(place, PRODUCT)
check("msi-remove-with-the-record-in-the-other-file", (0, False, False, False, "The installer's record of it is gone."),
      (code, there(place, "Program Files/Pack"), SQUASHED.encode() in drive_bytes(place, "user.reg"), PRODUCT.encode() in drive_bytes(place), lines[-1]))
check("msi-remove-with-the-record-in-the-other-file-leaves-the-rest", registry(FONTS), drive_bytes(place))
# a program that has the flag but whose key is no product code is an ordinary one
place = Place()
place.exe("Program Files/Plain/u.exe")
drive_files(place, system=registry(program("Plain", [("DisplayName", "Plain"), ("WindowsInstaller", 1), ("UninstallString", "C:\\\\Program Files\\\\Plain\\\\u.exe")])))
check("msi-remove-an-ordinary-program-has-no-record-words", (0, ["Plain was taken away.", "Its folder is gone (1 file).", "Its entry is gone from the list of installed programs."]),
      removal(place, "Plain")[:2])
# the record of a package is not touched when the program that is taken away is no package
place = Place()
place.exe("Program Files/Plain/u.exe")
keep = package_records(SQUASHED)
drive_files(place, system=registry(program("Plain", [("DisplayName", "Plain"), ("UninstallString", "C:\\\\Program Files\\\\Plain\\\\u.exe")]), keep))
removal(place, "Plain")
check("msi-remove-an-ordinary-program-leaves-a-record-of-another-product", registry(keep), drive_bytes(place))

# how it is called
result = subprocess.run([sys.executable, PROGRAM, "--help"], capture_output=True, text=True)
check("help-names-remove", True, "personal-os-pc-menu remove NAME" in result.stdout)

# ---- programs that made no shortcut -------------------------------------------------------------------------------------------------------------------
# A program of the list of installed programs that no shortcut gave an entry to gets one that starts the file that its own entry names
# for its icon (or the one program in its folder). That entry is as hostile as a shortcut is: a program writes whatever it likes in it.
import json

ICON = "C:\\\\Program Files\\\\Tool\\\\tool.exe"                  # as the registry files write it: every backslash twice


def tool(name, icon=None, location=None, more=()):
    """the values of an installed program whose uninstall command is the installer service's, so that the program is in the list whatever
    files the drive has"""
    values = [("DisplayName", name), ("UninstallString", "msiexec /x something")]
    if icon is not None:
        values.append(("DisplayIcon", icon))
    if location is not None:
        values.append(("InstallLocation", location))
    return values + list(more)


def row(name, *names):
    """what `list` prints for a program entry: id, name, file from the drive, the program"""
    relative = "/".join(("drive_c",) + names)
    return [pcmenu.short_id(relative), name, relative, "C:\\" + "\\".join(names)]


def menu(place, *programs, user=None):
    """-> what `list` prints, split into its four parts, for a drive whose computer's list holds PROGRAMS"""
    drive_files(place, system=registry(*programs), user=user)
    return [line.split("|") for line in place.run("list").stdout.splitlines()]


def tool_place(*files):
    place = Place()
    for relative in files:
        place.exe(relative)
    return place


TOOL_ROW = row("Tool 1.0", "Program Files", "Tool", "tool.exe")
place = tool_place("Program Files/Tool/tool.exe")
check("nolnk-a-program-with-an-icon-gets-an-entry", [TOOL_ROW], menu(place, program("Tool", tool("Tool 1.0", icon=ICON))))
for label, icon in (("quoted", '\\"C:\\\\Program Files\\\\Tool\\\\tool.exe\\"'),
                    ("quoted-with-a-number", '\\"C:\\\\Program Files\\\\Tool\\\\tool.exe\\",0'),
                    ("with-a-number", "C:\\\\Program Files\\\\Tool\\\\tool.exe,0"),
                    ("with-a-number-below-zero", "C:\\\\Program Files\\\\Tool\\\\tool.exe,-101"),
                    ("in-other-letters-and-with-slashes", "c:/PROGRAM FILES/tool/TOOL.EXE"),
                    ("with-spaces-around", "  C:\\\\Program Files\\\\Tool\\\\tool.exe  ")):
    place = tool_place("Program Files/Tool/tool.exe")
    check("nolnk-icon-%s" % label, [TOOL_ROW], menu(place, program("Tool", tool("Tool 1.0", icon=icon))))
place = tool_place("Program Files/Tool/tool.exe")
check("nolnk-the-name-is-cleaned", [row("Tool 1.0 Beta", "Program Files", "Tool", "tool.exe")],
      menu(place, program("Tool", tool("Tool  \\x0007 1.0\\tBeta", icon=ICON))))
place = tool_place("Program Files/Tool/tool.exe")
check("nolnk-the-32-bit-view-and-the-persons-own-list", [TOOL_ROW],
      menu(place, program("Tool", tool("Tool 1.0", icon=ICON), base=WOW)))
place = tool_place("Program Files/Tool/tool.exe")
drive_files(place, user=registry(program("Tool", tool("Tool 1.0", icon=ICON))))
check("nolnk-the-persons-own-list-alone", [TOOL_ROW], [line.split("|") for line in place.run("list").stdout.splitlines()])
place = tool_place("Program Files/Tool/tool.exe")
drive_files(place, system=registry(program("Tool", tool("Tool 1.0", icon=ICON))), user=registry(program("Tool", tool("Tool 1.0", icon=ICON))))
check("nolnk-a-key-in-both-files-is-one-entry", [TOOL_ROW], [line.split("|") for line in place.run("list").stdout.splitlines()])
place = Place()
os.makedirs(os.path.join(place.c, "Users/user/AppData/Local/Programs/Mine"))
place.exe("Users/user/AppData/Local/Programs/Mine/mine.exe")
check("nolnk-a-program-of-the-persons-own-folder", [row("Mine", "Users", "user", "AppData", "Local", "Programs", "Mine", "mine.exe")],
      menu(place, program("Mine", tool("Mine", icon="C:\\\\users\\\\user\\\\AppData\\\\Local\\\\Programs\\\\Mine\\\\mine.exe,0"))))
place = tool_place("Games/Fun/fun.exe")
check("nolnk-a-program-in-a-folder-of-its-own-choice", [row("Fun", "Games", "Fun", "fun.exe")],
      menu(place, program("Fun", tool("Fun", icon="C:\\\\Games\\\\Fun\\\\fun.exe"))))

# the update: the entry file, the list, and what the entry does
place = tool_place("Program Files/Tool/tool.exe")
drive_files(place, system=registry(program("Tool", tool("Tool 1.0", icon=ICON))))
result = place.run("update")
check("nolnk-update-says-what-it-did", (0, "1 PC program(s) in the Start menu, 1 entry made or changed\n"), (result.returncode, result.stdout))
identifier = TOOL_ROW[0]
check("nolnk-the-entry-file-is-named-by-the-number", ["personal-os-pc-%s.desktop" % identifier], list(place.entries()))
check("nolnk-the-entry-reads-like-the-entry-of-a-shortcut", pcmenu.entry_text(identifier, "Tool 1.0"),
      place.entries()["personal-os-pc-%s.desktop" % identifier])
index = os.path.join(place.data, "personal-os", "wine", "menu.index")
with open(index) as handle:
    check("nolnk-the-list-keeps-what-the-entry-starts", {"version": 1, "entries": {identifier: {
        "name": "Tool 1.0", "rel": "drive_c/Program Files/Tool/tool.exe", "kind": "program"}}}, json.load(handle))
check("nolnk-the-list-is-private", 0o600, stat.S_IMODE(os.stat(index).st_mode))
forget("open-app.log")
result = place.run("run", identifier)
check("nolnk-the-entry-opens-the-program-itself", ("-- %s/drive_c/Program Files/Tool/tool.exe\n" % place.drive, 0), (log("open-app.log"), result.returncode))
exec_line = [line for line in place.entries()["personal-os-pc-%s.desktop" % identifier].split("\n") if line.startswith("Exec=")][0][5:]
forget("open-app.log")
result = subprocess.run(["sh", "-c", exec_line], env=place.env(), capture_output=True, text=True, timeout=30)
check("nolnk-the-entry-line-as-the-menu-runs-it", ("-- %s/drive_c/Program Files/Tool/tool.exe\n" % place.drive, 0), (log("open-app.log"), result.returncode))
result = place.run("update")
check("nolnk-a-second-update-changes-nothing", "1 PC program(s) in the Start menu, 0 entries made or changed\n", result.stdout)
result = place.run("list")
check("nolnk-list-changes-nothing", 1, len(place.entries()))
forget("notify.log")
place2 = tool_place("Program Files/Tool/tool.exe")
drive_files(place2, system=registry(program("Tool", tool("Tool 1.0", icon=ICON))))
place2.run("update", "--notify", PERSONAL_OS_NO_NOTICE="0")
check("nolnk-the-notice-names-the-program", "--app-name=open-app --icon=personal-os-pc-program PC program added Tool 1.0 is in the Start menu now.\n", log("notify.log"))
# the program goes, and so does the entry; the entry in the list of programs goes, and so does the entry
os.unlink(os.path.join(place.c, "Program Files/Tool/tool.exe"))
result = place.run("update")
check("nolnk-a-program-that-is-gone-has-no-entry", ("0 PC program(s) in the Start menu, 0 entries made or changed\n", []), (result.stdout, list(place.entries())))
forget("open-app.log")
result = place.run("run", identifier)
check("nolnk-the-entry-of-a-program-that-is-gone-is-refused", (4, "", True), (result.returncode, log("open-app.log"), "is not there any more" in result.stderr))
place.exe("Program Files/Tool/tool.exe")
place.run("update")
check("nolnk-the-entry-is-made-again-with-the-program", 1, len(place.entries()))
drive_files(place, system=registry())
place.run("update")
check("nolnk-a-program-that-left-the-list-has-no-entry", [], list(place.entries()))

# what the list says is looked at again when the entry is used
place = tool_place("Program Files/Tool/tool.exe")
drive_files(place, system=registry(program("Tool", tool("Tool 1.0", icon=ICON))))
place.run("update")
index = os.path.join(place.data, "personal-os", "wine", "menu.index")
tool_dir = os.path.join(place.c, "Program Files/Tool")
with open(os.path.join(tool_dir, "data.exe"), "w") as handle:
    handle.write("this is text, not a program")
os.symlink(os.path.join(tool_dir, "tool.exe"), os.path.join(tool_dir, "link.exe"))
os.symlink(tool_dir, os.path.join(place.c, "Program Files/Linked"))
os.makedirs(os.path.join(tool_dir, "Folder.exe"))
place.exe("Program Files/Tool/library.dll")               # it starts with "MZ" too, and is no program of an entry
place.write(PROGRAMS + "/x/Some.lnk", lnk("C:\\Program Files\\Tool\\tool.exe"))
for label, rel, which in (
        ("a-shortcut-file", "drive_c/%s/x/Some.lnk" % PROGRAMS, "program"),
        ("a-file-that-is-text", "drive_c/Program Files/Tool/data.exe", "program"),
        ("a-link-to-a-program", "drive_c/Program Files/Tool/link.exe", "program"),
        ("a-folder-that-is-a-link", "drive_c/Program Files/Linked/tool.exe", "program"),
        ("a-folder-named-as-a-program", "drive_c/Program Files/Tool/Folder.exe", "program"),
        ("a-file-that-is-no-program-by-its-name", "drive_c/Program Files/Tool/library.dll", "program"),
        ("a-way-out-of-the-drive", "drive_c/Program Files/../../tool.exe", "program"),
        ("a-program-listed-as-a-shortcut", "drive_c/Program Files/Tool/tool.exe", "shortcut"),
        ("a-program-listed-as-another-kind", "drive_c/Program Files/Tool/tool.exe", "other"),
        ("a-program-listed-with-a-number-for-a-kind", "drive_c/Program Files/Tool/tool.exe", 5)):
    with open(index, "w") as handle:
        handle.write(json.dumps({"version": 1, "entries": {identifier: {"name": "x", "rel": rel, "kind": which}}}))
    forget("open-app.log")
    result = place.run("run", identifier)
    check("nolnk-run-refuses-%s" % label, (4, ""), (result.returncode, log("open-app.log")))
with open(index, "w") as handle:
    handle.write(json.dumps({"version": 1, "entries": {identifier: {"name": "x", "rel": "drive_c/Program Files/Tool/tool.exe", "kind": "program"}}}))
forget("open-app.log")
result = place.run("run", identifier)
check("nolnk-run-works-with-a-program-that-is-one", ("-- %s/drive_c/Program Files/Tool/tool.exe\n" % place.drive, 0), (log("open-app.log"), result.returncode))
with open(index, "w") as handle:
    handle.write(json.dumps({"version": 1, "entries": {identifier: {"name": "x", "rel": "drive_c/Program Files/Tool/tool.exe"}}}))
forget("open-app.log")
result = place.run("run", identifier)
check("nolnk-a-list-without-kinds-means-shortcuts", (4, ""), (result.returncode, log("open-app.log")))

# one entry for a program: not when a shortcut gave it one
SHORT = PROGRAMS + "/Tool/Tool 1.0.lnk"
place = tool_place("Program Files/Tool/tool.exe", "Program Files/Elsewhere/e.exe")
place.write(SHORT, lnk("C:\\Program Files\\Elsewhere\\e.exe"))
rows = menu(place, program("Tool", tool("TOOL 1.0", icon=ICON)))
check("nolnk-a-shortcut-with-the-same-name-keeps-the-only-entry", [["Tool 1.0", "drive_c/" + SHORT]], [[found[1], found[2]] for found in rows])
place = tool_place("Program Files/Tool/tool.exe")
place.write(PROGRAMS + "/Tool/Start Tool.lnk", lnk("C:\\Program Files\\Tool\\tool.exe"))
rows = menu(place, program("Tool", tool("Tool 1.0", icon=ICON)))
check("nolnk-a-shortcut-that-starts-the-same-program-keeps-the-only-entry", ["Start Tool"], [found[1] for found in rows])
place = tool_place("Program Files/Tool/tool.exe", "Program Files/Tool/other.exe")
place.write(PROGRAMS + "/Tool/Other.lnk", lnk("C:\\Program Files\\Tool\\other.exe"))
rows = menu(place, program("Tool", tool("Tool 1.0", icon=ICON)))
check("nolnk-a-shortcut-that-starts-another-file-of-the-folder-keeps-the-only-entry", ["Other"], [found[1] for found in rows])
place = tool_place("Program Files/Tool/tool.exe", "Program Files/Tool/bin/b.exe")
place.write(PROGRAMS + "/Tool/Bin.lnk", lnk("C:\\Program Files\\Tool\\bin\\b.exe"))
rows = menu(place, program("Tool", tool("Tool 1.0", icon=ICON)))
check("nolnk-a-shortcut-that-starts-a-file-below-the-folder-keeps-the-only-entry", ["Bin"], [found[1] for found in rows])
place = tool_place("Program Files/Tool/bin/tool.exe", "Program Files/Tool/b.exe")
place.write(PROGRAMS + "/Tool/B.lnk", lnk("C:\\Program Files\\Tool\\b.exe"))
rows = menu(place, program("Tool", tool("Tool 1.0", icon="C:\\\\Program Files\\\\Tool\\\\bin\\\\tool.exe")))
check("nolnk-the-program-folder-is-the-one-below-Program-Files", ["B"], [found[1] for found in rows])
place = tool_place("Program Files/Tool/tool.exe", "Program Files/Elsewhere/e.exe")
place.write(PROGRAMS + "/E/Elsewhere.lnk", lnk("C:\\Program Files\\Elsewhere\\e.exe"))
rows = menu(place, program("Tool", tool("Tool 1.0", icon=ICON)))
check("nolnk-a-shortcut-of-another-folder-leaves-the-program-its-entry", ["Elsewhere", "Tool 1.0"], [found[1] for found in rows])
place = tool_place("Program Files/Tool/tool.exe", "Program Files/lone.exe")
place.write(PROGRAMS + "/Lone.lnk", lnk("C:\\Program Files\\lone.exe"))
rows = menu(place, program("Tool", tool("Tool 1.0", icon=ICON)))
check("nolnk-a-shortcut-to-a-file-right-in-Program-Files-does-not-hide-a-program", ["Lone", "Tool 1.0"], [found[1] for found in rows])
place = tool_place("Program Files/Tool/tool.exe")
rows = menu(place, program("A", tool("A tool", icon=ICON)), program("B", tool("B tool", icon=ICON)))
check("nolnk-two-entries-of-the-list-that-name-one-file-are-one-entry", ["A tool"], [found[1] for found in rows])
place = tool_place("Program Files/Tool/tool.exe", "Program Files/Tool/more.exe")
rows = menu(place, program("A", tool("A tool", icon=ICON)), program("B", tool("B tool", icon="C:\\\\Program Files\\\\Tool\\\\more.exe")))
check("nolnk-two-programs-of-one-folder-are-one-entry", ["A tool"], [found[1] for found in rows])
place = tool_place("Program Files/Tool/tool.exe", "Program Files/Two/two.exe")
rows = menu(place, program("B", tool("Beta", icon="C:\\\\Program Files\\\\Two\\\\two.exe")), program("A", tool("alpha", icon=ICON)))
check("nolnk-two-programs-of-two-folders-are-two-entries-in-the-order-of-their-names", ["alpha", "Beta"], [found[1] for found in rows])

# what is not a program that gets an entry
NOT_BY_ITS_ICON = (
    ("an-icon-file", "C:\\\\Program Files\\\\Tool\\\\tool.ico", ()),
    ("a-file-of-the-system", "C:\\\\Windows\\\\system32\\\\tool.exe", ("Windows/system32/tool.exe",)),
    ("a-file-of-the-installer-service", "C:\\\\Windows\\\\Installer\\\\{AAAAAAAA-0000-0000-0000-000000000000}\\\\ARPPRODUCTICON.exe", ("Windows/Installer/{AAAAAAAA-0000-0000-0000-000000000000}/ARPPRODUCTICON.exe",)),
    ("an-uninstaller", "C:\\\\Program Files\\\\Tool\\\\unins000.exe", ("Program Files/Tool/unins000.exe",)),
    ("an-uninstaller-by-another-name", "C:\\\\Program Files\\\\Tool\\\\Uninstall.exe", ("Program Files/Tool/Uninstall.exe",)),
    ("a-set-up-program", "C:\\\\Program Files\\\\Tool\\\\Setup.exe", ("Program Files/Tool/Setup.exe",)),
    ("an-installer-of-a-runtime", "C:\\\\Program Files\\\\Tool\\\\vc_redist.x64.exe", ("Program Files/Tool/vc_redist.x64.exe",)),
    ("an-updater", "C:\\\\Program Files\\\\Tool\\\\Update.exe", ("Program Files/Tool/Update.exe",)),
    ("a-crash-reporter", "C:\\\\Program Files\\\\Tool\\\\CrashHandler.exe", ("Program Files/Tool/CrashHandler.exe",)),
    ("a-file-in-the-cache-of-installers", "C:\\\\ProgramData\\\\Package Cache\\\\{BBBBBBBB-0000-0000-0000-000000000000}\\\\tool.exe", ("ProgramData/Package Cache/{BBBBBBBB-0000-0000-0000-000000000000}/tool.exe",)),
    ("a-file-in-a-folder-of-an-installer", "C:\\\\Program Files\\\\Tool\\\\Installer\\\\tool.exe", ("Program Files/Tool/Installer/tool.exe",)),
    ("a-variable", "%ProgramFiles%\\\\Tool\\\\tool.exe", ("Program Files/Tool/tool.exe",)),
    ("another-drive", "D:\\\\Program Files\\\\Tool\\\\tool.exe", ("Program Files/Tool/tool.exe",)),
    ("a-short-name", "C:\\\\PROGRA~1\\\\Tool\\\\tool.exe", ("Program Files/Tool/tool.exe",)),
    ("a-way-back", "C:\\\\Program Files\\\\Tool\\\\..\\\\Tool\\\\tool.exe", ("Program Files/Tool/tool.exe",)),
    ("a-file-that-is-not-there", "C:\\\\Program Files\\\\Tool\\\\nothing.exe", ()),
    ("a-file-right-in-the-C-drive", "C:\\\\tool.exe", ("tool.exe",)),
    ("no-icon-but-a-word", "tool", ()),
    ("nothing", "", ()),
)
for label, icon, files in NOT_BY_ITS_ICON:
    place = tool_place(*files)
    check("nolnk-no-entry-for-%s" % label, [], menu(place, program("Tool", tool("Tool 1.0", icon=icon))))
place = Place()
os.makedirs(os.path.join(place.c, "Program Files/Tool/tool.exe"))
check("nolnk-no-entry-for-a-folder-named-as-a-program", [], menu(place, program("Tool", tool("Tool 1.0", icon=ICON))))
place = Place()
place.write("Program Files/Tool/tool.exe", b"this is text, not a program")
check("nolnk-no-entry-for-a-file-that-is-no-program", [], menu(place, program("Tool", tool("Tool 1.0", icon=ICON))))
place = Place()
place.exe("Program Files/Real/tool.exe")
os.makedirs(os.path.join(place.c, "Program Files/Tool"))
os.symlink(os.path.join(place.c, "Program Files/Real/tool.exe"), os.path.join(place.c, "Program Files/Tool/tool.exe"))
check("nolnk-no-entry-for-a-link-to-a-program", [], menu(place, program("Tool", tool("Tool 1.0", icon=ICON))))
place = Place()
place.exe("Program Files/Real/tool.exe")
os.symlink(os.path.join(place.c, "Program Files/Real"), os.path.join(place.c, "Program Files/Tool"))
check("nolnk-no-entry-for-a-program-in-a-folder-that-is-a-link", [], menu(place, program("Tool", tool("Tool 1.0", icon=ICON))))
place = Place()
os.makedirs(os.path.join(place.c, "Program Files/Tool"))
os.mkfifo(os.path.join(place.c, "Program Files/Tool/tool.exe"))
check("nolnk-no-entry-for-a-pipe", [], menu(place, program("Tool", tool("Tool 1.0", icon=ICON))))

# ... and what is not a program that is shown to the person
for label, name in (("a-runtime", "Microsoft Visual C++ 2015-2022 Redistributable (x64) - 14.38.33135"), ("a-dotnet-runtime", "Microsoft .NET Runtime - 8.0.1 (x64)"),
                    ("a-framework", "Some Framework 4"), ("a-driver", "NVIDIA Graphics Driver 551.23"), ("an-update", "Some Update 1.0"),
                    ("a-hotfix", "Hotfix for Some Tool"), ("an-sdk", "Some Tool SDK"), ("a-codec-pack", "Some Codecs"),
                    ("a-web-view", "Microsoft Edge WebView2 Runtime"), ("an-uninstall-link", "Uninstall Tool 1.0")):
    place = tool_place("Program Files/Tool/tool.exe")
    check("nolnk-no-entry-for-%s" % label, [], menu(place, program("Tool", tool(name, icon=ICON))))
place = tool_place("Program Files/Tool/tool.exe")
check("nolnk-an-updater-program-is-a-program", ["Updater Pro"], [found[1] for found in menu(place, program("Tool", tool("Updater Pro", icon=ICON)))])
for label, more in (("a-part-of-the-system", [("SystemComponent", 1)]), ("a-program-that-cannot-be-removed", [("NoRemove", 1)]),
                    ("an-update-of-another-program", [("ParentKeyName", "Other")]), ("a-hotfix-by-its-type", [("ReleaseType", "Hotfix")])):
    place = tool_place("Program Files/Tool/tool.exe")
    check("nolnk-no-entry-for-%s" % label, [], menu(place, program("Tool", tool("Tool 1.0", icon=ICON, more=more))))
place = tool_place("Program Files/Tool/tool.exe")
check("nolnk-no-entry-for-a-program-without-an-uninstall-command", [],
      menu(place, program("Tool", [("DisplayName", "Tool 1.0"), ("DisplayIcon", ICON)])))
place = tool_place("Program Files/Tool/tool.exe")
check("nolnk-no-entry-for-a-part-of-the-engine", [], menu(place, program("Mono", tool("Wine Mono Windows Support", icon=ICON))))
place = tool_place("Program Files/Tool/tool.exe")
check("nolnk-no-entry-for-a-name-that-is-blank", [], menu(place, program("Tool", tool("   ", icon=ICON))))

# a program whose entry names no file but its folder: the one program in it
place = tool_place("Program Files/Tool/tool.exe", "Program Files/Tool/unins000.exe", "Program Files/Tool/Setup.exe")
place.write("Program Files/Tool/readme.txt", b"hello")
check("nolnk-the-only-program-of-the-folder", [TOOL_ROW], menu(place, program("Tool", tool("Tool 1.0", location="C:\\\\Program Files\\\\Tool\\\\"))))
for label, icon in (("an-icon-file", "C:\\\\Program Files\\\\Tool\\\\tool.ico"), ("an-uninstaller", "C:\\\\Program Files\\\\Tool\\\\unins000.exe"),
                    ("a-file-that-is-not-there", "C:\\\\Program Files\\\\Tool\\\\nothing.exe")):
    place = tool_place("Program Files/Tool/tool.exe", "Program Files/Tool/unins000.exe")
    check("nolnk-the-folder-is-looked-at-when-the-icon-is-%s" % label, [TOOL_ROW],
          menu(place, program("Tool", tool("Tool 1.0", icon=icon, location="C:\\\\Program Files\\\\Tool"))))
place = tool_place("Program Files/Tool/tool.exe")
check("nolnk-the-folder-in-other-letters-and-in-quotes", [TOOL_ROW], menu(place, program("Tool", tool("Tool 1.0", location='\\"c:/program files/TOOL\\"'))))
place = tool_place("Program Files/Tool/alpha.exe", "Program Files/Tool/beta.exe")
check("nolnk-two-programs-of-the-folder-and-no-name-that-fits-are-none", [], menu(place, program("Tool", tool("Tool 1.0", location="C:\\\\Program Files\\\\Tool"))))
place = tool_place("Program Files/Tool/alpha.exe", "Program Files/Tool/beta.exe")
check("nolnk-two-programs-of-the-folder-the-one-with-the-name-of-the-program", [row("Alpha Suite", "Program Files", "Tool", "alpha.exe")],
      menu(place, program("Tool", tool("Alpha Suite", location="C:\\\\Program Files\\\\Tool"))))
place = tool_place("Program Files/Tool/alpha.exe", "Program Files/Tool/alphaedit.exe")
check("nolnk-two-programs-of-the-folder-that-both-fit-are-none", [], menu(place, program("Tool", tool("Alpha", location="C:\\\\Program Files\\\\Tool"))))
place = tool_place("Program Files/Tool/ab.exe", "Program Files/Tool/cd.exe")
check("nolnk-a-name-of-two-letters-is-no-name-to-go-by", [], menu(place, program("Tool", tool("ab cd", location="C:\\\\Program Files\\\\Tool"))))
place = tool_place("Program Files/Tool/alpha.exe", "Program Files/Tool/beta.exe")
check("nolnk-a-name-of-no-letters-is-no-name-to-go-by", [], menu(place, program("Tool", tool("\\u30c4\\u30fc", location="C:\\\\Program Files\\\\Tool"))))
place = tool_place("Program Files/Tool/bin/tool.exe")
check("nolnk-only-the-folder-itself-is-looked-at", [], menu(place, program("Tool", tool("Tool 1.0", location="C:\\\\Program Files\\\\Tool"))))
place = tool_place("Program Files/Tool/unins000.exe")
check("nolnk-a-folder-with-only-an-uninstaller-is-none", [], menu(place, program("Tool", tool("Tool 1.0", location="C:\\\\Program Files\\\\Tool"))))
place = tool_place("Tools/Tool/tool.exe")
check("nolnk-a-folder-outside-the-places-for-programs-is-not-looked-at", [], menu(place, program("Tool", tool("Tool 1.0", location="C:\\\\Tools\\\\Tool"))))
place = tool_place("Program Files/tool.exe")
check("nolnk-the-place-for-programs-itself-is-not-looked-at", [], menu(place, program("Tool", tool("Tool 1.0", location="C:\\\\Program Files"))))
place = tool_place("Windows/tool.exe")
check("nolnk-the-folder-of-the-system-is-not-looked-at", [], menu(place, program("Tool", tool("Tool 1.0", location="C:\\\\Windows"))))
place = Place()
place.exe("Program Files/Real/tool.exe")
os.symlink(os.path.join(place.c, "Program Files/Real"), os.path.join(place.c, "Program Files/Tool"))
check("nolnk-a-folder-that-is-a-link-is-not-looked-at", [], menu(place, program("Tool", tool("Tool 1.0", location="C:\\\\Program Files\\\\Tool"))))
place = Place()
os.makedirs(os.path.join(place.c, "Program Files/Tool"))
for number in range(MAX_LOOK := pcmenu.MAX_FOLDER_LOOK + 100):
    place.exe("Program Files/Tool/file%04d.dat" % number)
place.exe("Program Files/Tool/tool.exe")
result_rows = menu(place, program("Tool", tool("Tool 1.0", location="C:\\\\Program Files\\\\Tool")))
check("nolnk-a-folder-with-very-many-files-is-no-trouble", True, len(result_rows) <= 1)
place = Place()
os.makedirs(os.path.join(place.c, "Users/user/AppData/Local/Kingsoft"))
place.exe("Users/user/AppData/Local/Kingsoft/Office/office6/wps.exe")
place.exe("Users/user/AppData/Local/Kingsoft/Office/office6/unins000.exe")
check("nolnk-a-program-of-the-persons-own-folder-by-its-icon-in-a-deeper-folder",
      [row("Office", "Users", "user", "AppData", "Local", "Kingsoft", "Office", "office6", "wps.exe")],
      menu(place, program("Office", tool("Office", icon="C:\\\\Users\\\\user\\\\AppData\\\\Local\\\\Kingsoft\\\\Office\\\\office6\\\\wps.exe,0"))))

# limits and hostile text
place = Place()
programs = []
for number in range(130):
    place.exe("Program Files/P%03d/p%03d.exe" % (number, number))
    programs.append(program("P%03d" % number, tool("Program %03d" % number, icon="C:\\\\Program Files\\\\P%03d\\\\p%03d.exe" % (number, number))))
rows = menu(place, *programs)
check("nolnk-no-more-entries-than-the-limit", (pcmenu.MAX_FALLBACK, "Program 000", "Program %03d" % (pcmenu.MAX_FALLBACK - 1)), (len(rows), rows[0][1], rows[-1][1]))
result = place.run("update")
check("nolnk-the-limit-in-an-update", (0, "%d PC program(s) in the Start menu, %d entries made or changed\n" % (pcmenu.MAX_FALLBACK, pcmenu.MAX_FALLBACK)), (result.returncode, result.stdout))
place = tool_place("Program Files/Tool/tool.exe")
long_icon = "C:\\\\Program Files\\\\Tool\\\\" + "a" * (pcmenu.MAX_REGISTRY_LINE + 10) + ".exe"
drive_files(place, system=registry(program("Tool", tool("Tool 1.0", icon=long_icon))))
result = place.run("list")
check("nolnk-a-line-that-is-too-long-is-not-read", (0, ""), (result.returncode, result.stdout))
place = tool_place("Program Files/Tool/tool.exe")
check("nolnk-a-sign-that-is-nothing-in-a-path-is-no-path", [], menu(place, program("Tool", tool("Tool 1.0", icon="C:\\\\Program Files\\\\Tool\\\\tool.exe\\x0000.exe"))))
place = tool_place("Program Files/Tool/tool.exe")
check("nolnk-the-administrator-may-look", (0, [TOOL_ROW]),
      (lambda: (drive_files(place, system=registry(program("Tool", tool("Tool 1.0", icon=ICON)))),
                (place.run("list", PERSONAL_OS_TEST_UID="0").returncode, [line.split("|") for line in place.run("list", PERSONAL_OS_TEST_UID="0").stdout.splitlines()]))[1])())
place = tool_place("Program Files/Tool/tool.exe")
drive_files(place, system=registry(program("Tool", tool("Tool 1.0", icon=ICON))))
result = place.run("update", PERSONAL_OS_TEST_UID="0")
check("nolnk-the-administrator-makes-no-entry", (6, False), (result.returncode, os.path.exists(place.apps)))
place = Place()
drive_files(place, system=b"\x00\x01 not a registry file at all \xff\xfe" * 100)
result = place.run("list")
check("nolnk-a-file-that-is-no-registry-is-no-trouble", (0, ""), (result.returncode, result.stdout))
place = Place()
result = place.run("list")
check("nolnk-no-registry-files-no-entries", (0, ""), (result.returncode, result.stdout))
place = Place()
os.symlink("/etc/passwd", os.path.join(place.drive, "system.reg"))
result = place.run("list")
check("nolnk-a-registry-file-that-is-a-link-is-not-read", (0, ""), (result.returncode, result.stdout))

# ---- how it is called ------------------------------------------------------------------------------------------------------------------------------
result = subprocess.run([sys.executable, PROGRAM], capture_output=True, text=True)
check("no-words-says-how-and-exits-2", (2, True), (result.returncode, "Usage: personal-os-pc-menu update" in result.stderr))
result = subprocess.run([sys.executable, PROGRAM, "--help"], capture_output=True, text=True)
check("help-says-how-and-exits-0", (0, True), (result.returncode, "personal-os-pc-menu run ID" in result.stdout))
check("help-names-launch", True, "personal-os-pc-menu launch FILE" in result.stdout)
result = subprocess.run([sys.executable, PROGRAM, "frobnicate"], capture_output=True, text=True)
check("an-unknown-word-exits-2", 2, result.returncode)

shutil.rmtree(TMP, ignore_errors=True)
