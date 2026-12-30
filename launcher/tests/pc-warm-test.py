#!/usr/bin/python3
"""Tests of personal-os-pc-warm (reading the files of PC programs ahead after a session has started): a made-up /proc, made-up
folders of the system and a made-up .exe drive. Run by run-tests.sh: python3 pc-warm-test.py PERSONAL-OS-PC-WARM

Every line it prints is "ok NAME" or a line that says what was wrong ("FAIL NAME: ...")."""
import os
import shutil
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True     # the program is read from the tree that is made into the image: no cache folder next to it
PROGRAM = os.path.abspath(sys.argv[1])
TMP = os.path.realpath(tempfile.mkdtemp(prefix="pc-warm-test-"))
SYS = os.path.join(TMP, "usr")
PROC = os.path.join(TMP, "proc")
HOME = os.path.join(TMP, "home")
DRIVE = os.path.join(HOME, ".local", "share", "personal-os", "wine", "default")
LIST = os.path.join(HOME, ".local", "state", "personal-os", "pc-warm.list")
MEMINFO = os.path.join(TMP, "meminfo")
BLOCK = 64 * 1024


def check(name, expected, actual):
    if expected == actual:
        print("ok %s" % name)
    else:
        print("FAIL %s: expected %r, got %r" % (name, expected, actual))


def put(path, size=1, text=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as handle:
        handle.write(text.encode() if text is not None else b"x" * size)
    return path


def run(*args, **more):
    env = {"PATH": "/usr/bin:/bin", "HOME": HOME, "PERSONAL_OS_TEST_UID": "1000", "PERSONAL_OS_WARM_ROOTS": SYS,
           "PERSONAL_OS_WARM_PROC": PROC, "PERSONAL_OS_WARM_MEMINFO": MEMINFO, "PERSONAL_OS_WARM_WAIT": "0"}
    env.update(more)
    done = subprocess.run([sys.executable, "-B", PROGRAM] + list(args), env=env, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=60, check=False)
    return done.returncode, done.stdout, done.stderr


def maps(pid, rows):
    """a made-up program PID with the files ROWS = [(path, offset, size)] in its memory"""
    lines, at = [], 0x7f0000000000
    for path, offset, size in rows:
        lines.append("%x-%x r--p %08x fe:00 %d                    %s" % (at, at + size, offset, 1234 if path else 0, path))
        at += size + 0x10000
    lines.append("7ffc00000000-7ffc00021000 rw-p 00000000 00:00 0                          [stack]")
    put(os.path.join(PROC, str(pid), "maps"), text="\n".join(lines) + "\n")


def listed():
    try:
        with open(LIST, encoding="utf-8") as handle:
            return [tuple(line.split("\t")) for line in handle.read().splitlines()]
    except OSError:
        return None


def read_bytes(path):
    """-> how much of the file the system has read so far is not something a test can ask; the time of the last reading is"""
    return os.stat(path).st_atime_ns


put(MEMINFO, text="MemTotal:       8000000 kB\nMemAvailable:   6000000 kB\n")
NTDLL = put(os.path.join(SYS, "lib", "x86_64-linux-gnu", "wine", "x86_64-windows", "ntdll.dll"), 300 * 1024)
USER32 = put(os.path.join(SYS, "lib", "x86_64-linux-gnu", "wine", "x86_64-windows", "user32.dll"), 200 * 1024)
LIBX = put(os.path.join(SYS, "lib", "x86_64-linux-gnu", "libX11.so.6"), 100 * 1024)
OTHER = put(os.path.join(SYS, "lib", "libother.so"), 50 * 1024)
FONT = put(os.path.join(SYS, "share", "fonts", "truetype", "a", "A.ttf"), 70 * 1024)
put(os.path.join(SYS, "share", "fonts", "truetype", "a", "readme.txt"), 10)
WFONT = put(os.path.join(SYS, "share", "wine", "fonts", "tahoma.ttf"), 10 * 1024)
SECRET = put(os.path.join(TMP, "outside", "secret.txt"), 5000)
DOC = put(os.path.join(HOME, "Documents", "letter.txt"), 5000)

# ---- words
rc, out, err = run("--help")
check("help-exit", 0, rc)
check("help-says-what-it-does", True, "opens sooner" in out)
for label, args in (("nothing", []), ("unknown", ["bogus"]), ("note-with-a-word", ["note", "x"]), ("warm-with-a-word", ["warm", "now"]),
                    ("list-with-a-word", ["list", "x"])):
    rc, out, err = run(*args)
    check("usage-%s" % label, (2, True), (rc, err.startswith("Usage:")))
rc, out, err = run("note", PERSONAL_OS_TEST_UID="0")
check("administrator-is-refused", (6, True), (rc, "refusing" in err))
rc, out, err = run("warm", PERSONAL_OS_TEST_UID="0")
check("administrator-is-refused-for-warm", 6, rc)

# ---- no .exe drive: nothing is written, nothing is read
maps(100, [(NTDLL, 0, 300 * 1024)])
rc, out, err = run("note")
check("no-drive-note", (0, "", None), (rc, err, listed()))
rc, out, err = run("warm")
check("no-drive-warm", (0, ""), (rc, err))

# ---- a drive, and programs of the engine that run
SYSTEM_REG = put(os.path.join(DRIVE, "system.reg"), 90 * 1024)
put(os.path.join(DRIVE, "user.reg"), 1000)
KERNEL = put(os.path.join(DRIVE, "drive_c", "windows", "system32", "kernel32.dll"), 20 * 1024)
APP = put(os.path.join(DRIVE, "drive_c", "Program Files", "App", "app.exe"), 20 * 1024)
shutil.rmtree(PROC)
maps(100, [(NTDLL, 0, 100 * 1024), (NTDLL, 200 * 1024, 100 * 1024), ("", 0, 4096), (LIBX, 0, 100 * 1024), (KERNEL, 0, 20 * 1024),
           (APP, 0, 20 * 1024), (SECRET, 0, 5000), (DOC, 0, 5000), (SYSTEM_REG, 0, 4096), (NTDLL + " (deleted)", 0, 4096)])
maps(200, [(USER32, 64 * 1024, 4096), (NTDLL, 0, 4096)])
maps(300, [(OTHER, 0, 50 * 1024)])                          # not a program of the engine: no file in a folder "wine"
put(os.path.join(PROC, "self", "maps"), text="x")           # not a number
put(os.path.join(PROC, "400", "status"), text="no maps here")
rc, out, err = run("note")
check("note-exit", (0, ""), (rc, err))
got = listed()
check("note-engine-files-with-their-parts", [(NTDLL, "0-1,3-4"), (LIBX, "0-1"), (KERNEL, "0-0"), (SYSTEM_REG, "0-0"), (USER32, "1-1")],
      got[:5] if got else got)
check("note-then-the-typefaces-whole", [(FONT, "0-1"), (WFONT, "0-0")], sorted(got[5:]) if got else got)
names = [row[0] for row in got or []]
check("note-never-a-program-of-the-drive", False, APP in names)
check("note-never-a-document-or-a-file-outside", [False, False], [DOC in names, SECRET in names])
check("note-not-of-a-program-that-is-not-the-engines", False, OTHER in names)
check("note-list-is-the-persons-alone", ("0o600", "0o700"), (oct(os.stat(LIST).st_mode & 0o777), oct(os.stat(os.path.dirname(LIST)).st_mode & 0o777)))
before = os.stat(LIST).st_ino
rc, out, err = run("note")
check("note-again-writes-nothing", before, os.stat(LIST).st_ino)

# ---- another program later (a 32-bit one): what is in use now comes first, what was known stays
WOW = put(os.path.join(SYS, "lib", "i386-linux-gnu", "wine", "i386-windows", "ntdll.dll"), 100 * 1024)
shutil.rmtree(PROC)
maps(500, [(WOW, 0, 100 * 1024), (NTDLL, 0, 4096)])
rc, out, err = run("note")
got = listed()
check("note-later-keeps-what-was-known", [(WOW, "0-1"), (NTDLL, "0-0"), (LIBX, "0-1")], got[:3] if got else got)
check("note-later-has-everything", 8, len(got or []))
# no PC program runs: the list stays as it is
shutil.rmtree(PROC)
os.makedirs(PROC)
before = open(LIST).read()
rc, out, err = run("note")
check("note-with-nothing-running-leaves-the-list", (0, before), (rc, open(LIST).read()))

# ---- list
rc, out, err = run("list")
check("list-exit", 0, rc)
check("list-last-line", "8 file(s), 0 MB", out.splitlines()[-1])
check("list-names-a-part-not-the-whole", "65536 %s" % NTDLL, out.splitlines()[1])

# ---- warm: only what may be read, whatever the list says
with open(LIST, "w") as handle:
    handle.write("%s\t0-0\n" % NTDLL)
    handle.write("%s\t0-0\n" % SECRET)                       # outside the folders
    handle.write("%s\t0-0\n" % DOC)                          # a document
    handle.write("%s\t0-0\n" % APP)                          # a program of the drive
    handle.write("%s/../../outside/secret.txt\t0-0\n" % SYS)  # a way out
    handle.write("relative/path\t0-0\n")
    handle.write("%s\tnot-a-part\n" % USER32)
    handle.write("%s\t5-2\n" % USER32)
    handle.write("%s\n" % LIBX)                              # no parts
    handle.write("%s\t0-0\n" % os.path.join(SYS, "lib", "link.so"))
    handle.write("%s\t0-9999\n" % KERNEL)                    # more than the file has
    handle.write("%s\t0-0\n" % NTDLL)                        # twice
os.symlink(SECRET, os.path.join(SYS, "lib", "link.so"))
rc, out, err = run("list")
check("list-takes-only-what-may-be-read", ["65536 %s" % NTDLL, "%d %s" % (20 * 1024, KERNEL), "2 file(s), 0 MB"], out.splitlines())
for path in (NTDLL, KERNEL, SECRET, DOC, APP, USER32, LIBX):
    os.utime(path, ns=(10 ** 18, 10 ** 18))                  # the time of the last reading, long ago
rc, out, err = run("warm")
check("warm-exit", (0, "", ""), (rc, out, err))
check("warm-leaves-the-others-alone", [10 ** 18] * 5, [os.stat(path).st_atime_ns for path in (SECRET, DOC, APP, USER32, LIBX)])
# a folder of the way that is a link is not followed
os.rename(os.path.join(SYS, "lib", "x86_64-linux-gnu"), os.path.join(TMP, "moved"))
os.symlink(os.path.join(TMP, "moved"), os.path.join(SYS, "lib", "x86_64-linux-gnu"))
rc, out, err = run("list")
check("a-folder-that-is-a-link-is-not-followed", ["%d %s" % (20 * 1024, KERNEL), "1 file(s), 0 MB"], out.splitlines())
os.unlink(os.path.join(SYS, "lib", "x86_64-linux-gnu"))
os.rename(os.path.join(TMP, "moved"), os.path.join(SYS, "lib", "x86_64-linux-gnu"))

# ---- warm reads nothing when memory is short, when it cannot be told, or when there is no list
TRACE = os.path.join(TMP, "trace.py")
put(TRACE, text='''import os, sys, runpy
seen = []
real = os.pread
def pread(fd, size, offset):
    data = real(fd, size, offset)
    seen.append(len(data))
    return data
os.pread = pread
sys.argv = sys.argv[2:]
try:
    runpy.run_path(sys.argv[0], run_name="__main__")
except SystemExit:
    pass
open(os.environ["TRACE_OUT"], "w").write(str(sum(seen)))
''')
OUT = os.path.join(TMP, "trace.out")


def traced(*args, **more):
    env = {"PATH": "/usr/bin:/bin", "HOME": HOME, "PERSONAL_OS_TEST_UID": "1000", "PERSONAL_OS_WARM_ROOTS": SYS,
           "PERSONAL_OS_WARM_PROC": PROC, "PERSONAL_OS_WARM_MEMINFO": MEMINFO, "PERSONAL_OS_WARM_WAIT": "0", "TRACE_OUT": OUT}
    env.update(more)
    if os.path.exists(OUT):
        os.unlink(OUT)
    subprocess.run([sys.executable, "-B", TRACE, "x", PROGRAM] + list(args), env=env, stdin=subprocess.DEVNULL,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60, check=False)
    return int(open(OUT).read()) if os.path.exists(OUT) else None


check("warm-reads-the-parts-that-the-list-names", 65536 + 20 * 1024, traced("warm"))
started = time.time()
check("warm-later-reads-them-too", 65536 + 20 * 1024, traced("warm", "--later"))
check("warm-later-waits-as-long-as-it-is-told", True, time.time() - started < 20)
put(MEMINFO, text="MemTotal:       8000000 kB\nMemAvailable:   500000 kB\n")
check("warm-reads-nothing-when-memory-is-short", 0, traced("warm"))
put(MEMINFO, text="MemTotal:       8000000 kB\n")
check("warm-reads-nothing-when-memory-cannot-be-told", 0, traced("warm"))
put(MEMINFO, text="MemTotal:       8000000 kB\nMemAvailable:   6000000 kB\n")
os.unlink(LIST)
check("warm-reads-nothing-without-a-list", 0, traced("warm"))
os.symlink(SECRET, LIST)
check("warm-reads-nothing-through-a-list-that-is-a-link", 0, traced("warm"))
maps(600, [(NTDLL, 0, 4096)])
rc, out, err = run("note")
check("note-does-not-write-through-a-list-that-is-a-link", (0, True, 5000), (rc, os.path.islink(LIST), os.path.getsize(SECRET)))
os.unlink(LIST)

# ---- the limits: a list of very many files, and a program with very many
with open(LIST, "w") as handle:
    for number in range(7000):
        handle.write("%s\t0-0\n" % put(os.path.join(SYS, "lib", "many", "f%d.so" % number), 10) if number < 50 else
                     "%s\t0-0\n" % os.path.join(SYS, "lib", "many", "f%d.so" % number))
rc, out, err = run("list")
check("list-of-very-many-names-takes-the-ones-that-are-there", "50 file(s), 0 MB", out.splitlines()[-1])

shutil.rmtree(TMP, ignore_errors=True)
