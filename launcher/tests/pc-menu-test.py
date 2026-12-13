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

# ---- how it is called ------------------------------------------------------------------------------------------------------------------------------
result = subprocess.run([sys.executable, PROGRAM], capture_output=True, text=True)
check("no-words-says-how-and-exits-2", (2, True), (result.returncode, "Usage: personal-os-pc-menu update" in result.stderr))
result = subprocess.run([sys.executable, PROGRAM, "--help"], capture_output=True, text=True)
check("help-says-how-and-exits-0", (0, True), (result.returncode, "personal-os-pc-menu run ID" in result.stdout))
check("help-names-launch", True, "personal-os-pc-menu launch FILE" in result.stdout)
result = subprocess.run([sys.executable, PROGRAM, "frobnicate"], capture_output=True, text=True)
check("an-unknown-word-exits-2", 2, result.returncode)

shutil.rmtree(TMP, ignore_errors=True)
