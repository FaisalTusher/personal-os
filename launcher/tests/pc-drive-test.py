#!/usr/bin/python3
"""Tests of personal-os-pc-drive (what keeps the .exe drive busy, and stopping it): a made-up process list for what it
reads and decides, and real processes for what it ends (a sandbox made of copies of the shell called bwrap, a program
that holds the lock of the drive, programs that are named like the ones of the PC layer). Run by run-tests.sh:
python3 pc-drive-test.py PERSONAL-OS-PC-DRIVE

Every line it prints is "ok NAME" or a line that says what was wrong ("FAIL NAME: ...")."""
import importlib.machinery
import importlib.util
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True     # the program is read from the tree that is made into the image: no cache folder next to it
PROGRAM = os.path.abspath(sys.argv[1])
TMP = tempfile.mkdtemp(prefix="pc-drive-test-")
os.chmod(TMP, 0o755)
BIN = os.path.join(TMP, "bin")
os.makedirs(BIN)
LOCK = os.path.join(TMP, "drive.lock")
DRIVE = os.path.join(TMP, "drive")          # the lock is DRIVE.lock

ENV = dict(os.environ)
ENV["PERSONAL_OS_TEST_UID"] = "1000"        # the tests may run as root; this stands for a person's own session
ENV["HOME"] = os.path.join(TMP, "home")
ENV.pop("XDG_DATA_HOME", None)
ENV.pop("PERSONAL_OS_PROC", None)
os.makedirs(ENV["HOME"])

loader = importlib.machinery.SourceFileLoader("pcdrive", PROGRAM)
spec = importlib.util.spec_from_loader("pcdrive", loader)
pcdrive = importlib.util.module_from_spec(spec)
loader.exec_module(pcdrive)

STARTED = []                                # every process that this test starts; the ones that are left are ended at the end


def check(name, expected, actual):
    if expected == actual:
        print("ok %s" % name)
    else:
        print("FAIL %s: expected %r, got %r" % (name, expected, actual))


def run(arguments, env=None, timeout=60):
    """-> (exit code, what it said on its output, what it said on its error channel)"""
    done = subprocess.run([sys.executable, "-I", PROGRAM] + arguments, env=env or ENV, capture_output=True, text=True,
                          timeout=timeout)
    return done.returncode, done.stdout, done.stderr


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    try:
        with open("/proc/%d/status" % pid) as handle:
            return "\nState:\tZ" not in handle.read()    # not a zombie that nobody has collected
    except OSError:
        return False


def wait_until(test, seconds=10.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if test():
            return True
        time.sleep(0.05)
    return test()


def stat_of(entry):
    """-> (parent, start time) of a real process from /proc/PID/stat (read here on its own, not with the program's own code)"""
    try:
        with open("/proc/%s/stat" % entry, "rb") as handle:
            fields = handle.read().decode("utf-8", "replace").rsplit(")", 1)[1].split()
        return int(fields[1]), fields[19]
    except (OSError, ValueError, IndexError):
        return None


def pids_below(pid):
    """-> pid and everything below it, as the system tells"""
    parents = {}
    for entry in os.listdir("/proc"):
        if entry.isdigit():
            facts = stat_of(entry)
            if facts:
                parents[int(entry)] = facts[0]
    found, queue = [], [pid]
    while queue:
        number = queue.pop()
        if number in found:
            continue
        found.append(number)
        queue.extend(child for child, parent in parents.items() if parent == number)
    return found


TRACK = {}        # pid -> start time: what a scenario started, so that only that is ended at the end of it (never a number reused)


def remember(pids):
    for number in pids:
        facts = stat_of(number)
        if facts:
            TRACK[number] = facts[1]


# ---- a made-up process list ------------------------------------------------------------------------------------------------------------
FAKE = os.path.join(TMP, "proc")
os.makedirs(FAKE)
ME = os.getuid()


def make(pid, name, parent, owner=ME, cmdline=None, fds=()):
    folder = os.path.join(FAKE, str(pid))
    os.makedirs(os.path.join(folder, "fd"), exist_ok=True)
    with open(os.path.join(folder, "status"), "w") as handle:
        handle.write("Name:\t%s\nUmask:\t0022\nState:\tS (sleeping)\nPid:\t%d\nPPid:\t%d\nUid:\t%d\t%d\t%d\t%d\n"
                     % (name, pid, parent, owner, owner, owner, owner))
    with open(os.path.join(folder, "cmdline"), "wb") as handle:
        handle.write(cmdline if cmdline is not None else (name.encode() + b"\0"))
    for number, target in enumerate(fds, start=9):
        os.symlink(target, os.path.join(folder, "fd", str(number)))


def clear_fake():
    shutil.rmtree(FAKE)
    os.makedirs(FAKE)


def exe(path, *words):
    return (path.encode() + b"\0") + b"".join(word.encode() + b"\0" for word in words)


with open(LOCK, "w"):
    pass
pcdrive.PROC = FAKE

# what is read from a process list
make(100, "sh", 1, cmdline=b"sh\0-c\0whatever\0")
check("status-file-is-read", ("sh", 1, ME), pcdrive.read_status(100))
check("status-of-a-process-that-is-gone", None, pcdrive.read_status(999))
os.makedirs(os.path.join(FAKE, "101"))
with open(os.path.join(FAKE, "101", "status"), "w") as handle:
    handle.write("Name:\tx\nPPid:\tnot-a-number\nUid:\t1\n")
check("damaged-status-file-is-not-trusted", None, pcdrive.read_status(101))
make(102, "my program", 100)
check("name-with-a-space", "my program", pcdrive.read_status(102)[0])
os.makedirs(os.path.join(FAKE, "self"))
os.makedirs(os.path.join(FAKE, "sys"))
check("only-numbers-are-processes", [100, 102], sorted(pcdrive.processes()))
clear_fake()

# a sandbox as the system shows it: the program that started it (a shell), the outer bwrap, the inner bwrap, the holder
# (a shell) with its program, and a program that was left running in the background by the first one
make(10, "sh", 1)                                                   # the sandbox's script
make(11, "bwrap", 10)                                               # outer
make(12, "bwrap", 11)                                               # inner (pid 1 of the sandbox)
make(13, "sh", 12, fds=[LOCK])                                      # holder
make(14, "wine64-preloader", 13, cmdline=exe("C:\\Program Files\\Foo\\foo.exe", "/silent"))
make(15, "wineserver64", 12, cmdline=exe("wineserver64", "-p0"))
make(16, "services.exe", 12, cmdline=exe("C:\\windows\\system32\\services.exe"))
make(17, "winedevice.exe", 12, cmdline=exe("C:\\windows\\system32\\winedevice.exe"))
make(18, "ping.exe", 12, cmdline=exe("C:\\windows\\system32\\ping.exe", "-n", "120", "127.0.0.1"))
make(19, "wineserver64", 12, cmdline=exe("wineserver64", "-w"))
make(20, "tray", 12, cmdline=exe("C:\\Users\\x\\AppData\\Local\\Tray App\\TRAY.EXE"))
make(21, "sleep", 1)                                                # not part of it
make(22, "sh", 1, fds=[LOCK])                                       # has the lock file open, but is not in a sandbox
everyone = pcdrive.processes()
check("holder-is-found-by-its-open-lock", [13, 22], pcdrive.holders(LOCK, everyone))
check("sandbox-of-the-holder", (12, 11), pcdrive.sandbox_of(13, everyone))
check("a-process-outside-a-sandbox-is-not-one", None, pcdrive.sandbox_of(22, everyone))
check("everything-below-the-inner-sandbox", [13, 14, 15, 16, 17, 18, 19, 20], pcdrive.below(12, everyone))
check("below-a-process-with-nothing-below", [], pcdrive.below(21, everyone))
check("ancestors", {14, 13, 12, 11, 10}, pcdrive.ancestors(14, everyone))
check("program-name-from-a-windows-path", "foo.exe", pcdrive.program_name(14))
check("program-name-with-capitals-and-spaces", "TRAY.EXE", pcdrive.program_name(20))
check("program-name-of-wine-itself-is-not-one", "", pcdrive.program_name(15))
check("programs-that-run-in-the-sandbox", ["foo.exe", "ping.exe", "TRAY.EXE"], pcdrive.running_programs(12, 13, everyone))
check("wine-parts-are-not-programs", False, any(name.lower() in pcdrive.PARTS for name in pcdrive.running_programs(12, 13, everyone)))

# other people's processes are not looked at
make(30, "sh", 1, owner=ME + 1, fds=[LOCK])
check("a-holder-of-somebody-else-is-skipped", [13, 22], pcdrive.holders(LOCK, pcdrive.processes()))
# a different spelling of the lock's place (a link) is the same lock
os.symlink(LOCK, os.path.join(TMP, "link.lock"))
make(31, "sh", 12, fds=[os.path.join(TMP, "link.lock")])
check("a-link-to-the-lock-is-the-lock", [13, 22, 31], pcdrive.holders(LOCK, pcdrive.processes()))
# a loop in the list (cannot happen, but must not hang)
make(40, "bwrap", 41)
make(41, "bwrap", 40)
everyone = pcdrive.processes()
check("a-loop-does-not-hang-below", [40, 41], pcdrive.below(41, everyone))
check("a-loop-does-not-hang-ancestors", {40, 41}, pcdrive.ancestors(40, everyone))
clear_fake()

# names that are not to be trusted: they go into a window
make(50, "bwrap", 1)
make(51, "sh", 50, fds=[LOCK])
make(52, "x", 50, cmdline=exe("C:\\a\\<b>Evil & \"quoted\" `x` $(y);.exe"))
make(53, "x", 50, cmdline=exe("/home/someone/" + "L" * 100 + ".exe"))
make(54, "x", 50, cmdline=exe("C:\\a\\\u00e9\u4e2d\u6587.exe"))
make(55, "x", 50, cmdline=exe("notanexe.txt"))
make(56, "x", 50, cmdline=b"")
make(57, "x", 50, cmdline=b"\0\0")
make(58, "x", 50, cmdline=exe("C:\\a\\good.exe"))
make(59, "x", 50, cmdline=exe("C:\\other\\good.exe"))
everyone = pcdrive.processes()
names = pcdrive.running_programs(50, 51, everyone)
check("names-have-only-plain-signs", True, all(all(c.isalnum() or c in " ._()+,-" for c in name) for name in names))
check("a-markup-name-is-made-plain", "bEvil  quoted x (y).exe", pcdrive.program_name(52))
check("a-long-name-is-cut", 40, len(pcdrive.program_name(53)))
check("letters-of-other-languages-are-kept", "\u00e9\u4e2d\u6587.exe", pcdrive.program_name(54))
make(91, "x", 50, cmdline=exe("C:\\a\\\u202egnp.exe"))
make(92, "x", 50, cmdline=exe("C:\\a\\ctl\x07\x1b[31mred.exe"))
check("a-direction-change-is-dropped", "gnp.exe", pcdrive.program_name(91))
check("control-characters-are-dropped", "ctl31mred.exe", pcdrive.program_name(92))
check("a-program-that-is-not-an-exe-is-not-named", "", pcdrive.program_name(55))
check("an-empty-command-line-is-not-named", "", pcdrive.program_name(56))
check("an-empty-first-word-is-not-named", "", pcdrive.program_name(57))
check("the-same-name-is-said-once", 1, names.count("good.exe"))
clear_fake()
# more names than are wanted
make(60, "bwrap", 1)
make(61, "sh", 60, fds=[LOCK])
for number in range(70, 90):
    make(number, "x", 60, cmdline=exe("C:\\p\\prog%02d.exe" % number))
check("no-more-names-than-the-limit", pcdrive.MAX_NAMES, len(pcdrive.running_programs(60, 61, pcdrive.processes())))
clear_fake()

# ---- the lock: held, or not --------------------------------------------------------------------------------------------------------------
check("a-lock-that-is-not-there-is-free", False, pcdrive.held(os.path.join(TMP, "nothing.lock")))
check("a-lock-nobody-holds-is-free", False, pcdrive.held(LOCK))
check("looking-does-not-keep-the-lock", False, pcdrive.held(LOCK))
check("looking-makes-no-file", False, os.path.exists(os.path.join(TMP, "nothing.lock")))
import fcntl  # noqa: E402  (only needed from here)
mine = open(LOCK, "a")
fcntl.flock(mine, fcntl.LOCK_EX)
check("a-lock-that-is-held-is-held", True, pcdrive.held(LOCK))
mine.close()
check("a-lock-that-is-given-back-is-free", False, pcdrive.held(LOCK))
os.mkdir(os.path.join(TMP, "folder.lock"))
check("a-folder-is-no-lock", False, pcdrive.held(os.path.join(TMP, "folder.lock")))

# ---- the command line ----------------------------------------------------------------------------------------------------------------------
code, out, err = run(["--help"])
check("help-exit", 0, code)
check("help-says-the-two-words", True, "status" in out and "stop" in out)
check("no-words-is-wrong", 2, run([])[0])
check("an-unknown-word-is-wrong", 2, run(["dance"])[0])
check("too-many-words-is-wrong", 2, run(["status", "a", "b"])[0])
NODRIVE = os.path.join(TMP, "nodrive")
code, out, err = run(["status", NODRIVE])
check("status-of-a-free-drive", (0, "free\n"), (code, out))
check("status-makes-no-lock-file", False, os.path.exists(NODRIVE + ".lock"))
code, out, err = run(["stop", NODRIVE])
check("stop-of-a-free-drive", (0, "", ""), (code, out, err))
check("stop-makes-no-lock-file", False, os.path.exists(NODRIVE + ".lock"))
check("status-of-a-lock-that-nobody-holds", (0, "free\n"), run(["status", DRIVE])[:2])
check("stop-of-a-lock-that-nobody-holds", (0, "", ""), run(["stop", DRIVE]))
# the default place of the drive is the person's own
default = os.path.join(ENV["HOME"], ".local", "share", "personal-os", "wine", "default")
os.makedirs(os.path.dirname(default))
mine = open(default + ".lock", "a")
fcntl.flock(mine, fcntl.LOCK_EX)
check("status-of-the-persons-own-drive", "busy", run(["status"])[1].split("\n")[0])
mine.close()
check("status-of-the-persons-own-drive-when-free", "free\n", run(["status"])[1])
other = os.path.join(TMP, "elsewhere")
os.makedirs(other)
env = dict(ENV, XDG_DATA_HOME=other)
os.makedirs(os.path.join(other, "personal-os", "wine"))
mine = open(os.path.join(other, "personal-os", "wine", "default.lock"), "a")
fcntl.flock(mine, fcntl.LOCK_EX)
check("the-data-folder-of-the-person-is-followed", "busy", run(["status"], env=env)[1].split("\n")[0])
mine.close()
if os.getuid() == 0:
    environment = dict(ENV)
    del environment["PERSONAL_OS_TEST_UID"]
    check("administrator-is-refused", 6, run(["stop", DRIVE], env=environment)[0])
    check("administrator-can-still-read-the-help", 0, run(["--help"], env=environment)[0])
else:
    check("administrator-is-refused-not-tried-as-an-ordinary-person", True, True)
    check("administrator-can-still-read-the-help-not-tried-as-an-ordinary-person", True, True)

# ---- a made-up list, through the command ---------------------------------------------------------------------------------------------------------
fake_env = dict(ENV, PERSONAL_OS_PROC=FAKE)
make(10, "sh", 1)
make(11, "bwrap", 10)
make(12, "bwrap", 11)
make(13, "sh", 12, fds=[DRIVE + ".lock"])
make(14, "wine64-preloader", 13, cmdline=exe("C:\\Program Files\\Foo\\foo.exe"))
make(18, "ping.exe", 12, cmdline=exe("C:\\windows\\system32\\ping.exe", "-n", "120"))
make(19, "wineserver64", 12, cmdline=exe("wineserver64", "-w"))
mine = open(DRIVE + ".lock", "a")
fcntl.flock(mine, fcntl.LOCK_EX)
code, out, err = run(["status", DRIVE], env=fake_env)
check("status-says-what-runs", (0, "busy\nprogram foo.exe\nprogram ping.exe\n"), (code, out))
# the lock is held by somebody that the list does not show: busy, and no names
code, out, err = run(["status", DRIVE], env=dict(ENV, PERSONAL_OS_PROC=os.path.join(TMP, "empty-proc")))
check("status-of-an-unknown-holder-is-busy-without-names", (0, "busy\n"), (code, out))
# "stop" with only a made-up list: no process that it does not know is touched (the numbers are made up)
code, out, err = run(["stop", DRIVE], env=dict(ENV, PERSONAL_OS_PROC=os.path.join(TMP, "empty-proc"), PERSONAL_OS_PC_DRIVE_WAIT="0.1"))
check("stop-with-an-unknown-holder-says-so", (1, True), (code, "could not be found" in err))
mine.close()
clear_fake()

# ---- real processes -----------------------------------------------------------------------------------------------------------------------------
SH = shutil.which("sh") or "/bin/sh"
shutil.copy(SH, os.path.join(BIN, "bwrap"))
os.chmod(os.path.join(BIN, "bwrap"), 0o755)
SLEEP = shutil.which("sleep") or "/bin/sleep"
os.makedirs(os.path.join(TMP, "Program Files"))
PING = os.path.join(TMP, "Program Files", "ping.exe")
shutil.copy(SLEEP, PING)
os.chmod(PING, 0o755)
works = subprocess.run([os.path.join(BIN, "bwrap"), "-c", "exit 7"]).returncode == 7 and subprocess.run([PING, "0"]).returncode == 0
check("the-stand-ins-for-the-sandbox-work", True, works)

HOLDER = os.path.join(TMP, "holder.py")
with open(HOLDER, "w") as handle:
    handle.write('''import fcntl, os, signal, subprocess, sys, time
lock, ready, program, ignore = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4] == "ignore"
f = open(lock, "a")
fcntl.flock(f, fcntl.LOCK_EX)
child = subprocess.Popen([program, "60"], executable=program)
if ignore:
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
else:
    def go(*_):
        child.kill()
        os._exit(0)
    signal.signal(signal.SIGTERM, go)
open(ready, "w").close()
child.wait()
time.sleep(60)
''')

OUTER = os.path.join(TMP, "outer.sh")
INNER = os.path.join(TMP, "inner.sh")


def make_sandbox(ignore_term=False, extra_in_inner=True):
    """-> the process that started the sandbox. Outer bwrap -> inner bwrap -> holder (-> program) and, beside the holder,
    a program that was left in the background. With ignore_term nothing in it listens to the polite word."""
    ready = os.path.join(TMP, "ready-%d" % len(STARTED))
    trap = "trap '' TERM" if ignore_term else "trap 'kill $h $x 2>/dev/null; exit 0' TERM"
    outer_trap = "trap '' TERM" if ignore_term else "trap 'kill $c 2>/dev/null; exit 0' TERM"
    with open(OUTER, "w") as handle:
        handle.write('%s\n"%s" "%s" &\nc=$!\nwait $c\n' % (outer_trap, os.path.join(BIN, "bwrap"), INNER))
    with open(INNER, "w") as handle:
        handle.write('h=\nx=\n%s\n"%s" "%s" "%s" "%s" "%s" %s &\nh=$!\n%s\nwait\n' % (
            trap, sys.executable, HOLDER, LOCK, ready, PING, "ignore" if ignore_term else "polite",
            ('"%s" 60 &\nx=$!' % PING) if extra_in_inner else ""))
    process = subprocess.Popen([os.path.join(BIN, "bwrap"), OUTER], start_new_session=True,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    STARTED.append(process)
    if not wait_until(lambda: os.path.exists(ready), 15):
        remember(pids_below(process.pid))
        return None
    wait_until(lambda: len(pids_below(process.pid)) >= (5 if extra_in_inner else 4), 5)
    remember(pids_below(process.pid))
    return process


def end_all():
    """end what the scenario left (only what it started, known by number and start time), and wait for the drive"""
    for number, started in list(TRACK.items()):
        facts = stat_of(number)
        if facts and facts[1] == started:
            try:
                os.kill(number, signal.SIGKILL)
            except OSError:
                pass
    TRACK.clear()
    for process in STARTED:
        try:
            process.wait(timeout=5)
        except (subprocess.TimeoutExpired, OSError):
            pass
    wait_until(lambda: not pcdrive.held(LOCK), 5)


sandbox = make_sandbox()
check("a-sandbox-of-stand-ins-is-running", True, sandbox is not None)
if sandbox is not None:
    everything = pids_below(sandbox.pid)
    pcdrive.PROC = "/proc"
    check("the-lock-is-held-by-the-sandbox", True, pcdrive.held(LOCK))
    seen = run(["status", DRIVE])
    check("status-of-a-real-sandbox", (0, "busy\nprogram ping.exe\n"), (seen[0], seen[1]))
    # somebody that has nothing to do with it
    stranger = subprocess.Popen([SLEEP, "60"])
    STARTED.append(stranger)
    remember([stranger.pid])
    started = time.monotonic()
    code, out, err = run(["stop", DRIVE])
    took = time.monotonic() - started
    check("stop-exit", 0, code)
    check("stop-says-nothing-when-it-worked", ("", ""), (out, err))
    check("stop-frees-the-drive", False, pcdrive.held(LOCK))
    check("stop-ends-everything-in-the-sandbox", [], [number for number in everything if alive(number)])
    check("stop-is-quick-when-the-sandbox-listens", True, took < 3.0)
    check("stop-leaves-a-stranger-alone", True, alive(stranger.pid))
    stranger.kill()
    stranger.wait()
    check("status-after-the-stop", (0, "free\n"), run(["status", DRIVE])[:2])
    end_all()

# a sandbox that does not listen to the polite word: ended by force
sandbox = make_sandbox(ignore_term=True)
check("a-sandbox-that-does-not-listen-is-running", True, sandbox is not None)
if sandbox is not None:
    everything = pids_below(sandbox.pid)
    started = time.monotonic()
    code, out, err = run(["stop", DRIVE], env=dict(ENV, PERSONAL_OS_PC_DRIVE_WAIT="0.5"))
    took = time.monotonic() - started
    check("stop-by-force-exit", 0, code)
    check("stop-by-force-frees-the-drive", False, pcdrive.held(LOCK))
    check("stop-by-force-ends-everything", [], [number for number in everything if alive(number)])
    check("stop-by-force-waits-before-it-forces", True, took >= 0.45)
    check("stop-by-force-does-not-wait-for-long", True, took < 8.0)
    end_all()

# a sandbox with no program left in the background beside the holder's own: the same, and the name is the holder's program
sandbox = make_sandbox(extra_in_inner=False)
check("a-sandbox-with-one-program-is-running", True, sandbox is not None)
if sandbox is not None:
    check("status-names-the-one-program", (0, "busy\nprogram ping.exe\n"), run(["status", DRIVE])[:2])
    check("stop-of-a-sandbox-with-one-program", 0, run(["stop", DRIVE])[0])
    end_all()

# the program that is asked to stop the drive stands inside the sandbox itself: it must never end its own parents
INSIDE = os.path.join(TMP, "inside.py")
with open(INSIDE, "w") as handle:
    handle.write('''import os, subprocess, sys
result = subprocess.run([sys.executable, "-I", sys.argv[1], "stop", sys.argv[2]], capture_output=True, text=True,
                        env=dict(os.environ, PERSONAL_OS_PC_DRIVE_WAIT="0.3"))
open(sys.argv[3], "w").write("%d\\n%s" % (result.returncode, result.stderr))
''')

OUTER2 = os.path.join(TMP, "outer2.sh")
INNER2 = os.path.join(TMP, "inner2.sh")
HOLDER2 = os.path.join(TMP, "holder2.py")
ANSWER = os.path.join(TMP, "answer")
with open(HOLDER2, "w") as handle:
    handle.write('''import fcntl, os, subprocess, sys, time
lock, ready, inside, program, drive, answer = sys.argv[1:7]
f = open(lock, "a")
fcntl.flock(f, fcntl.LOCK_EX)
open(ready, "w").close()
end = time.time() + 15
while not os.path.exists(ready + ".go") and time.time() < end:
    time.sleep(0.05)
child = subprocess.Popen([sys.executable, "-I", inside, program, drive, answer],
                         env=dict(os.environ, PERSONAL_OS_TEST_UID="1000"))
child.wait()
time.sleep(30)
''')
with open(OUTER2, "w") as handle:
    handle.write('"%s" "%s" &\nc=$!\nwait $c\n' % (os.path.join(BIN, "bwrap"), INNER2))
with open(INNER2, "w") as handle:
    handle.write('"%s" "%s" "%s" "%s" "%s" "%s" "%s" "%s" &\nwait\n' % (
        sys.executable, HOLDER2, LOCK, os.path.join(TMP, "ready-inside"), INSIDE, PROGRAM, DRIVE, ANSWER))
process = subprocess.Popen([os.path.join(BIN, "bwrap"), OUTER2], start_new_session=True, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL)
STARTED.append(process)
READY2 = os.path.join(TMP, "ready-inside")
wait_until(lambda: os.path.exists(READY2), 15)
remember(pids_below(process.pid))           # known before the program under test acts, so that whatever happens is cleared away
open(READY2 + ".go", "w").close()
wait_until(lambda: os.path.exists(ANSWER), 15)
answer = open(ANSWER).read() if os.path.exists(ANSWER) else ""
check("stop-from-inside-the-sandbox-is-refused", "1", answer.split("\n")[0])
check("stop-from-inside-says-it-did-not-find-it", True, "could not be found" in answer)
check("stop-from-inside-does-not-end-its-parents", True, alive(process.pid))
end_all()

# nothing of this test is left
left = [process.pid for process in STARTED if alive(process.pid)]
check("nothing-is-left-running", [], left)
check("the-drive-is-free-at-the-end", False, pcdrive.held(LOCK))
shutil.rmtree(TMP, ignore_errors=True)
