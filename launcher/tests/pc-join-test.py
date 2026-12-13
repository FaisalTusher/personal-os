#!/usr/bin/python3
"""Tests of the part of personal-os-pc-drive that starts a PC program next to the one that runs ("rundir", "join", "tidy"):
the name of the folder, what is sent to the sandbox and what is believed of the answer (a made-up sandbox that says all kinds of
things, good and bad), the copy of a file that lies outside the drive (where it goes, where it must never go, how it is named),
the clearing away of old copies, and the whole way with the real personal-os-pc-serve and a stand-in for Wine. Run by
run-tests.sh: python3 pc-join-test.py PERSONAL-OS-PC-DRIVE PERSONAL-OS-PC-SERVE

Every line it prints is "ok NAME" or a line that says what was wrong ("FAIL NAME: ...")."""
import atexit
import fcntl
import importlib.machinery
import importlib.util
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time

sys.dont_write_bytecode = True     # the programs are read from the tree that is made into the image: no cache folder next to them
PROGRAM = os.path.abspath(sys.argv[1])
SERVER = os.path.abspath(sys.argv[2])
TMP = tempfile.mkdtemp(prefix="pc-join-test-")
os.chmod(TMP, 0o755)
RUNTIME = os.path.join(TMP, "run")
os.makedirs(RUNTIME, mode=0o700)
DRIVE = os.path.join(TMP, "drive")
LOCK = DRIVE + ".lock"
APP = os.path.join(DRIVE, "drive_c", "app")
OUTSIDE = os.path.join(TMP, "outside")
os.makedirs(APP)
os.makedirs(OUTSIDE)
open(LOCK, "w").close()

ENV = dict(os.environ)
ENV["PERSONAL_OS_TEST_UID"] = "1000"        # the tests may run as root; this stands for a person's own session
ENV["HOME"] = os.path.join(TMP, "home")
ENV["XDG_RUNTIME_DIR"] = RUNTIME
ENV["PERSONAL_OS_PC_JOIN_WAIT"] = "0.7"
for name in ("XDG_DATA_HOME", "PERSONAL_OS_PROC", "PERSONAL_OS_PC_INBOX_MAX"):
    ENV.pop(name, None)
os.makedirs(ENV["HOME"])

loader = importlib.machinery.SourceFileLoader("pcdrive", PROGRAM)
spec = importlib.util.spec_from_loader("pcdrive", loader)
pcdrive = importlib.util.module_from_spec(spec)
loader.exec_module(pcdrive)

STARTED = []
OPEN = []


def clean_up():
    for process in STARTED:
        if process.poll() is None:
            process.kill()
            process.wait(10)
    for number in OPEN:
        try:
            os.close(number)
        except OSError:
            pass
    shutil.rmtree(TMP, ignore_errors=True)


atexit.register(clean_up)


FAILED = [0]


def check(name, expected, actual):
    if expected == actual:
        print("ok %s" % name)
    else:
        FAILED[0] += 1
        print("FAIL %s: expected %r, got %r" % (name, expected, actual))


def wait_until(test, seconds=10.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if test():
            return True
        time.sleep(0.03)
    return test()


def make(path, text="MZ", mode=0o755):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as handle:
        handle.write(text)
    os.chmod(path, mode)
    return path


def run(arguments, env=None, timeout=60):
    """-> (exit code, what it said on its output, what it said on its error channel)"""
    done = subprocess.run([sys.executable, "-I", PROGRAM] + arguments, env=env or ENV, capture_output=True, text=True,
                          timeout=timeout)
    return done.returncode, done.stdout, done.stderr


def hold_lock():
    """takes the lock of the drive, as a sandbox does; -> the number to give back"""
    number = os.open(LOCK, os.O_WRONLY | os.O_APPEND)
    fcntl.flock(number, fcntl.LOCK_EX)
    OPEN.append(number)
    return number


def give_back(number):
    os.close(number)
    OPEN.remove(number)


# ---- usage ------------------------------------------------------------------------------------------------------------------------
check("join-needs-a-kind-and-a-file", 2, run(["join"])[0])
check("join-needs-a-file", 2, run(["join", "exe"])[0])
check("join-takes-only-known-kinds", 2, run(["join", "dll", "/x"])[0])
check("join-takes-no-third-word", 2, run(["join", "exe", "/x", "/y"])[0])
check("join-takes-no-unknown-option", 2, run(["join", "--quick", "exe", "/x"])[0])
check("an-option-without-its-word", 2, run(["join", "exe", "/x", "--status"])[0])
check("help-names-join", True, "join" in run(["--help"])[1])
if os.getuid() == 0:
    env = dict(ENV)
    env.pop("PERSONAL_OS_TEST_UID")
    check("join-refuses-to-work-for-the-administrator", 6, run(["join", "exe", "/x"], env=env)[0])
    check("rundir-refuses-to-work-for-the-administrator", 6, run(["rundir"], env=env)[0])
    check("tidy-refuses-to-work-for-the-administrator", 6, run(["tidy"], env=env)[0])

# ---- rundir -----------------------------------------------------------------------------------------------------------------------
code, out, _err = run(["rundir", DRIVE])
name = out.strip()
check("rundir-says-a-name", (0, True), (code, bool(re.fullmatch(r"personal-os-pc/[0-9a-f]{16}", name))))
check("rundir-makes-the-folders-for-the-person-alone", ("0o700", "0o700"),
      (oct(os.stat(os.path.join(RUNTIME, "personal-os-pc")).st_mode & 0o777), oct(os.stat(os.path.join(RUNTIME, name)).st_mode & 0o777)))
check("rundir-says-the-same-name-again", (0, name + "\n"), run(["rundir", DRIVE])[:2])
os.symlink(DRIVE, os.path.join(TMP, "drive-link"))
check("rundir-says-the-same-name-for-another-spelling", (0, name + "\n"), run(["rundir", os.path.join(TMP, "drive-link")])[:2])
other = run(["rundir", os.path.join(TMP, "another-drive")])
check("rundir-says-another-name-for-another-drive", (0, True), (other[0], other[1].strip() != name))
env = dict(ENV, XDG_DATA_HOME=os.path.dirname(DRIVE))
os.makedirs(os.path.join(os.path.dirname(DRIVE), "personal-os", "wine", "default"), exist_ok=True)
check("rundir-without-a-drive-takes-the-persons-own", 0, run(["rundir"], env=env)[0])
env = dict(ENV)
env.pop("XDG_RUNTIME_DIR")
check("rundir-without-a-session-folder", (1, ""), run(["rundir", DRIVE], env=env)[:2])
check("rundir-with-a-session-folder-that-is-not-one", (1, ""), run(["rundir", DRIVE], env=dict(ENV, XDG_RUNTIME_DIR="run"))[:2])
check("rundir-with-a-session-folder-that-is-not-there", (1, ""), run(["rundir", DRIVE], env=dict(ENV, XDG_RUNTIME_DIR=os.path.join(TMP, "nothing")))[:2])

bad = os.path.join(TMP, "run2")
os.makedirs(bad, mode=0o700)
os.symlink(OUTSIDE, os.path.join(bad, "personal-os-pc"))
check("rundir-does-not-go-through-a-link", (1, ""), run(["rundir", DRIVE], env=dict(ENV, XDG_RUNTIME_DIR=bad))[:2])
check("and-nothing-was-made-where-the-link-leads", [], os.listdir(OUTSIDE))
bad = os.path.join(TMP, "run3")
os.makedirs(os.path.join(bad, "personal-os-pc"), mode=0o755)
os.chmod(os.path.join(bad, "personal-os-pc"), 0o755)
os.chmod(bad, 0o700)
check("rundir-refuses-a-folder-that-others-can-enter", (1, ""), run(["rundir", DRIVE], env=dict(ENV, XDG_RUNTIME_DIR=bad))[:2])
check("the-runtime-folder-of-the-test-has-the-name-now", True, os.path.isdir(os.path.join(RUNTIME, name)))
SOCK = os.path.join(RUNTIME, name, "sock")


# ---- a made-up sandbox -----------------------------------------------------------------------------------------------------------------
class Fake:
    """listens at SOCK, remembers the request line, says what it is told to, and goes"""

    def __init__(self, script, hold=0.0):
        self.script = script
        self.hold = hold
        self.request = None
        if os.path.exists(SOCK) or os.path.islink(SOCK):
            os.unlink(SOCK)
        self.listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.listener.bind(SOCK)
        self.listener.listen(2)
        self.thread = threading.Thread(target=self.serve, daemon=True)
        self.thread.start()

    def serve(self):
        try:
            self.listener.settimeout(20)
            connection, _ = self.listener.accept()
        except OSError:
            return
        try:
            data = b""
            connection.settimeout(5)
            while b"\n" not in data:
                chunk = connection.recv(512)
                if not chunk:
                    break
                data += chunk
            self.request = data
            for step in self.script:
                if isinstance(step, float):
                    time.sleep(step)
                elif isinstance(step, bytes):
                    connection.sendall(step)
                else:
                    connection.sendall((step + "\n").encode("ascii"))
            time.sleep(self.hold)
        except OSError:
            pass
        finally:
            connection.close()

    def end(self):
        self.thread.join(15)
        self.listener.close()
        if os.path.exists(SOCK):
            os.unlink(SOCK)


TOOK = [0.0]       # how long the last join took


def join(kind, path, script, hold=0.0, drive=DRIVE, env=None):
    """-> (exit code, what the program said on its error channel, the word in the file for "joined", the request that the
    sandbox got)"""
    status = os.path.join(TMP, "status")
    open(status, "w").close()
    fake = Fake(script, hold)
    began = time.monotonic()
    result = run(["join", "--status", status, "--drive", drive, kind, path], env=env)
    TOOK[0] = time.monotonic() - began
    fake.end()
    return result[0], result[2], open(status).read().strip(), fake.request


exe = make(os.path.join(APP, "good.exe"))
real_exe = os.path.realpath(exe)
good_request = ("PCJOIN1 exe %s\n" % os.fsencode(real_exe).hex()).encode()

code, said, status, request = join("exe", exe, ["ok", "done 0"])
check("a-program-is-started-and-ends", (0, "", "joined", good_request), (code, said, status, request))
check("the-number-of-the-program-is-the-number-of-the-join", (3, "joined"), join("exe", exe, ["ok", "done 3"])[:3:2])
check("the-highest-number", 255, join("exe", exe, ["ok", "done 255"])[0])
check("a-number-above-that-is-the-highest", 255, join("exe", exe, ["ok", "done 999"])[0])
check("a-program-that-ends-after-a-while", (0, "joined"), join("exe", exe, ["ok", 0.6, "done 0"])[:3:2])
for kind in ("msi", "lnk", "bat"):
    path = make(os.path.join(APP, "good." + kind))
    request = join(kind, path, ["ok", "done 0"])[3]
    check("the-kind-%s-is-sent" % kind, ("PCJOIN1 %s %s\n" % (kind, os.fsencode(os.path.realpath(path)).hex())).encode(), request)
check("a-name-with-a-new-line-cannot-end-the-line", True,
      join("exe", make(os.path.join(APP, "evil\nname.exe")), ["ok", "done 0"])[3].count(b"\n") == 1)
check("a-name-with-a-space-and-letters-of-another-alphabet", 0,
      join("exe", make(os.path.join(APP, "Прог рам.exe")), ["ok", "done 0"])[0])

# nothing took the program: 7, and the file for "joined" stays empty
check("the-sandbox-says-no", (7, ""), join("exe", exe, ["no drive"])[:3:2])
check("the-sandbox-says-nothing-and-closes", (7, ""), join("exe", exe, [])[:3:2])
result = join("exe", exe, [], hold=2.0)
check("the-sandbox-says-nothing-and-waits-only-a-moment", (7, "", True), (result[0], result[2], TOOK[0] < 1.9))
check("the-sandbox-says-something-else-first", (7, ""), join("exe", exe, ["hello", "ok", "done 0"])[:3:2])
check("the-sandbox-says-ok-with-more", (7, ""), join("exe", exe, ["ok now", "done 0"])[:3:2])
check("the-sandbox-says-ok-in-capital-letters", (7, ""), join("exe", exe, ["OK", "done 0"])[:3:2])
check("the-sandbox-sends-a-very-long-line", (7, ""), join("exe", exe, [b"o" * 30000])[:3:2])
check("the-sandbox-sends-nothing-but-bytes", (7, ""), join("exe", exe, [bytes(range(256)) * 20])[:3:2])
if os.getuid() == 0:
    # a socket that somebody else made is not used (the administrator, who runs this test, can give it away)
    own = os.path.join(TMP, "status")
    open(own, "w").close()
    fake = Fake(["ok", "done 0"])
    os.chown(SOCK, 12345, 12345)
    result = run(["join", "--status", own, "--drive", DRIVE, "exe", exe])
    asked = fake.request
    helper = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    helper.connect(SOCK)        # lets the made-up sandbox go
    helper.close()
    fake.end()
    check("a-socket-of-somebody-else-is-not-used", (7, "", None), (result[0], open(own).read(), asked))

# said ok, then something that cannot be believed: the program was started, so the join is "joined" and the number is 1
for what, script in (("closes-before-the-end", ["ok"]), ("says-nonsense", ["ok", "done"]), ("says-a-letter-for-a-number", ["ok", "done x"]),
                     ("says-a-minus-number", ["ok", "done -1"]), ("says-four-digits", ["ok", "done 0000"]),
                     ("says-the-number-twice", ["ok", "done 0 done 1"]), ("says-another-word", ["ok", "end 0"]),
                     ("sends-a-long-line", ["ok", b"d" * 30000 + b"\n"]), ("sends-bytes-without-a-line-end", ["ok", b"\xff" * 500])):
    result = join("exe", exe, script)
    check("after-ok-the-sandbox-%s" % what, (1, "joined"), (result[0], result[2]))
check("after-ok-the-sandbox-says-what-went-wrong", True, "closed before it ended" in join("exe", exe, ["ok"])[1])

# what a program said is shown, in plain signs only
shown = join("exe", exe, ["ok", "detail " + b"err:module:the engine says this\nand this\n".hex(), "done 2"])
check("what-the-program-said-is-shown", (2, "err:module:the engine says this\nand this\n"), (shown[0], shown[1]))
text = b"\x1b[31mred\x1b[0m <b>bold</b> \xe2\x80\xaegpj.exe\x00 nul \xff\xfe bytes\n" + b"x" * 400 + b"\n\n   \n"
shown = join("exe", exe, ["ok", "detail " + text.hex(), "done 0"])[1].splitlines()
check("only-plain-signs-are-shown", True, all(all(" " <= letter <= "~" for letter in line) for line in shown))
check("a-long-line-is-cut", True, all(len(line) <= 300 for line in shown))
check("a-line-with-nothing-in-it-is-not-shown", True, all(line.strip() for line in shown))
many = b"".join(b"line %d\n" % number for number in range(100))
shown = join("exe", exe, ["ok", "detail " + many.hex(), "done 0"])[1].splitlines()
check("only-the-last-lines-are-shown", (pcdrive.SAYS_AT_MOST, "line 99"), (len(shown), shown[-1]))
result = join("exe", exe, ["ok", "detail zz", "done 0"])
check("detail-that-is-not-hex-is-an-answer-that-is-not-understood", (1, True), (result[0], "not understood" in result[1]))
result = join("exe", exe, ["ok", "detail abc", "done 0"])
check("detail-of-odd-length-is-not-shown", ("", 0), (result[1], result[0]))

# there is nobody there
status = os.path.join(TMP, "status")
open(status, "w").close()
check("no-socket-is-7", (7, ""), (run(["join", "--status", status, "--drive", DRIVE, "exe", exe])[0], open(status).read()))
old = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
old.bind(SOCK)
old.close()
check("a-socket-that-nobody-listens-at-is-7", (7, ""), (run(["join", "--status", status, "--drive", DRIVE, "exe", exe])[0], open(status).read()))
os.unlink(SOCK)
make(SOCK, "not a socket")
check("a-file-where-the-socket-should-be-is-7", (7, ""), (run(["join", "--status", status, "--drive", DRIVE, "exe", exe])[0], open(status).read()))
os.unlink(SOCK)
os.symlink(os.path.join(TMP, "run", "elsewhere"), SOCK)
check("a-link-where-the-socket-should-be-is-7", 7, run(["join", "--status", status, "--drive", DRIVE, "exe", exe])[0])
os.unlink(SOCK)
check("a-file-that-is-not-there-is-7", 7, run(["join", "--status", status, "--drive", DRIVE, "exe", os.path.join(APP, "none.exe")])[0])
check("a-folder-is-7", 7, run(["join", "--status", status, "--drive", DRIVE, "exe", APP])[0])
check("a-name-that-is-not-complete-is-7", 7, run(["join", "--status", status, "--drive", DRIVE, "exe", "good.exe"])[0])
env = dict(ENV)
env.pop("XDG_RUNTIME_DIR")
check("no-session-folder-is-7", 7, run(["join", "--drive", DRIVE, "exe", exe], env=env)[0])
fake = Fake(["ok", "done 0"])
code = run(["join", "--status", os.path.join(TMP, "nofolder", "status"), "--drive", DRIVE, "exe", exe])[0]
fake.end()
check("a-status-file-that-cannot-be-written-does-not-stop-the-program", 0, code)

# ---- a file outside the drive ---------------------------------------------------------------------------------------------------------
INBOX = os.path.join(DRIVE, "drive_c", "pc-inbox")
outer = make(os.path.join(OUTSIDE, "Thunderbird Setup 162.0.exe"), "MZ" + "outside" * 100)
check("a-file-outside-without-a-sandbox-that-runs-is-7-and-not-copied", (7, False), (join("exe", outer, ["ok", "done 0"])[0], os.path.exists(INBOX)))
lock = hold_lock()
check("a-file-outside-without-a-socket-is-not-copied", (7, False), (run(["join", "--drive", DRIVE, "exe", outer])[0], os.path.exists(INBOX)))
if os.getuid() == 0:
    # and a socket that somebody else made takes nothing either: the copy is made only for a sandbox that is the person's own
    fake = Fake(["ok", "done 0"])
    os.chown(SOCK, 12345, 12345)
    result = run(["join", "--drive", DRIVE, "exe", outer])
    helper = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    helper.connect(SOCK)        # lets the made-up sandbox go
    helper.close()
    fake.end()
    check("a-file-outside-and-a-socket-of-somebody-else-is-7-and-not-copied", (7, False), (result[0], os.path.exists(INBOX)))
code, said, status, request = join("exe", outer, ["ok", "done 0"])
copies = [os.path.join(INBOX, folder, name) for folder in os.listdir(INBOX) for name in os.listdir(os.path.join(INBOX, folder))]
check("a-file-outside-is-copied-into-the-drive-and-joined", (0, "joined", 1), (code, status, len(copies)))
sent = request.decode().split(" ")[2].strip()
check("the-sandbox-is-given-the-copy-not-the-original", (os.path.realpath(copies[0]) if copies else None), os.fsdecode(bytes.fromhex(sent)))
check("the-copy-has-the-same-content-and-its-own-name", ("MZ" + "outside" * 100, "Thunderbird Setup 162.0.exe"),
      (open(copies[0]).read(), os.path.basename(copies[0])))
check("the-copy-and-its-folder-are-the-persons-alone", ("0o700", "0o700"),
      (oct(os.stat(copies[0]).st_mode & 0o777), oct(os.stat(os.path.dirname(copies[0])).st_mode & 0o777)))
check("the-original-is-left-as-it-was", "MZ" + "outside" * 100, open(outer).read())
join("exe", outer, ["ok", "done 0"])
check("every-copy-has-a-folder-of-its-own", 2, len(os.listdir(INBOX)))

# a link to a file
link = os.path.join(OUTSIDE, "link.exe")
os.symlink(outer, link)
before = len(os.listdir(INBOX))
check("a-link-to-a-file-is-copied-as-the-file", (0, before + 1), (join("exe", link, ["ok", "done 0"])[0], len(os.listdir(INBOX))))

# too big, no room
env = dict(ENV, PERSONAL_OS_PC_INBOX_MAX="100")
before = len(os.listdir(INBOX))
check("a-file-that-is-too-big-is-7-and-not-copied", (7, before), (join("exe", outer, ["ok", "done 0"], env=env)[0], len(os.listdir(INBOX))))
env = dict(ENV, PERSONAL_OS_PC_INBOX_MAX="1400")
check("a-file-just-small-enough-is-copied", 0, join("exe", outer, ["ok", "done 0"], env=env)[0])
check("a-file-that-is-not-a-regular-file-is-7", 7, run(["join", "--drive", DRIVE, "exe", "/dev/null"])[0])

# names
for given, wanted in (("Setup.exe", "Setup.exe"), ("Thunderbird Setup 162.0.exe", "Thunderbird Setup 162.0.exe"),
                      ("SumatraPDF-3.6.1-64-install (1).exe", "SumatraPDF-3.6.1-64-install (1).exe"),
                      ("x<y>&z|q.exe", "xyzq.exe"), ("a\"b'c.exe", "abc.exe"), ("SETUP.EXE", "SETUP.exe"),
                      ("‮gpj.exe", "gpj.exe"), ("Программа.exe", "Программа.exe"),
                      (".exe", "program.exe"), ("..exe", "exe"), ("a.msi", "a.msi"),
                      ("x" * 100 + ".exe", "x" * 60 + ".exe"), ("name.tar.gz.exe", "name.tar.gz.exe"), ("noending", "noending"),
                      ("<>.exe", "program.exe"), ("a\nb.exe", "ab.exe"), ("dir/inside.exe", "inside.exe"),
                      ("é.exe", "é.exe")):
    check("the-name-%s" % ascii(given), wanted, pcdrive.inbox_name(os.path.join(OUTSIDE, given)))

# a program in the drive that leads the copy astray
hostile = os.path.join(TMP, "hostile")
os.makedirs(os.path.join(hostile, "drive_c"))
open(hostile + ".lock", "w").close()
elsewhere = os.path.join(TMP, "elsewhere")
os.makedirs(elsewhere)
def hostile_drive(what):
    """makes the drive of "hostile" as a program in it could have left it, with a link (or a file) where the copy goes"""
    for entry in os.listdir(hostile):
        full = os.path.join(hostile, entry)
        if os.path.islink(full) or os.path.isfile(full):
            os.unlink(full)
        else:
            shutil.rmtree(full)
    if what == "drive_c-is-a-link":
        os.symlink(elsewhere, os.path.join(hostile, "drive_c"))
        return
    os.makedirs(os.path.join(hostile, "drive_c"))
    if what == "pc-inbox-is-a-link":
        os.symlink(elsewhere, os.path.join(hostile, "drive_c", "pc-inbox"))
    elif what == "pc-inbox-is-somebody-elses":
        os.makedirs(os.path.join(hostile, "drive_c", "pc-inbox"))
        os.chown(os.path.join(hostile, "drive_c", "pc-inbox"), 12345, 12345)
    else:
        make(os.path.join(hostile, "drive_c", "pc-inbox"), "in the way")


for what in ("drive_c-is-a-link", "pc-inbox-is-a-link", "pc-inbox-is-a-file") + (("pc-inbox-is-somebody-elses",) if os.getuid() == 0 else ()):
    hostile_drive(what)
    check("stage-when-%s-is-refused" % what, None, pcdrive.stage(hostile, outer))
    check("and-nothing-lands-where-the-link-leads-when-%s" % what, [], os.listdir(elsewhere))
    if what == "pc-inbox-is-somebody-elses":
        check("and-nothing-lands-in-the-folder-of-somebody-else", [], os.listdir(os.path.join(hostile, "drive_c", "pc-inbox")))
check("stage-of-a-missing-file", None, pcdrive.stage(DRIVE, os.path.join(OUTSIDE, "missing.exe")))
fifo = os.path.join(OUTSIDE, "pipe.exe")
os.mkfifo(fifo)
check("stage-of-a-pipe", None, pcdrive.stage(DRIVE, fifo))
give_back(lock)

# ---- tidy -------------------------------------------------------------------------------------------------------------------------------
os.makedirs(INBOX, exist_ok=True)
for old_one in os.listdir(INBOX):
    shutil.rmtree(os.path.join(INBOX, old_one))
old_folder = os.path.join(INBOX, "old")
new_folder = os.path.join(INBOX, "new")
for folder in (old_folder, os.path.join(old_folder, "deeper"), new_folder):
    os.makedirs(folder, exist_ok=True)
make(os.path.join(old_folder, "a.exe"))
make(os.path.join(old_folder, "deeper", "b.exe"))
make(os.path.join(new_folder, "c.exe"))
os.symlink(OUTSIDE, os.path.join(old_folder, "link-out"))
precious = make(os.path.join(OUTSIDE, "precious.txt"), "do not touch")
long_ago = time.time() - 3 * 86400
os.utime(old_folder, (long_ago, long_ago))
lock = hold_lock()
check("tidy-does-nothing-while-something-runs", (0, True), (run(["tidy", DRIVE])[0], os.path.exists(old_folder)))
give_back(lock)
check("tidy-takes-away-an-old-copy", (0, False), (run(["tidy", DRIVE])[0], os.path.exists(old_folder)))
check("tidy-keeps-a-new-one", True, os.path.exists(os.path.join(new_folder, "c.exe")))
check("tidy-does-not-follow-a-link", ("do not touch", True), (open(precious).read(), os.path.exists(os.path.join(OUTSIDE, "Thunderbird Setup 162.0.exe"))))
os.makedirs(os.path.join(INBOX, "link-folder-target"))
os.symlink(OUTSIDE, os.path.join(INBOX, "linked"))
os.utime(os.path.join(INBOX, "linked"), (long_ago, long_ago), follow_symlinks=False)
check("tidy-leaves-a-link-in-the-inbox-and-what-it-leads-to", (0, "do not touch"), (run(["tidy", DRIVE])[0], open(precious).read()))
deep = os.path.join(INBOX, "deep")
path = deep
for _number in range(30):
    path = os.path.join(path, "d")
os.makedirs(path)
os.utime(deep, (long_ago, long_ago))
check("tidy-copes-with-a-folder-that-is-too-deep", (0, True), (run(["tidy", DRIVE])[0], os.path.exists(new_folder)))
check("tidy-without-an-inbox", 0, run(["tidy", os.path.join(TMP, "no-drive")])[0])
shutil.rmtree(INBOX)
os.symlink(OUTSIDE, INBOX)
check("tidy-does-not-go-through-a-link-to-the-inbox", (0, "do not touch"), (run(["tidy", DRIVE])[0], open(precious).read()))
os.unlink(INBOX)

# ---- the whole way: the real server, a stand-in for Wine ------------------------------------------------------------------------------
LOGS = os.path.join(TMP, "calls")
os.makedirs(LOGS)
WINE = os.path.join(TMP, "fakewine")
with open(WINE, "w") as handle:
    handle.write('''#!/bin/sh
last=
for a in "$@"; do last=$a; done
{ for a in "$@"; do printf '%s\\n' "$a"; done; } > "$LOGS/last.args"
cat "$last" > "$LOGS/last.content" 2>/dev/null
pwd > "$LOGS/last.cwd"
case $last in
  *fail3*) echo "err:module:it did not work, says the engine" >&2; exit 3 ;;
esac
exit 0
''')
os.chmod(WINE, 0o755)
env = dict(ENV, LOGS=LOGS, PERSONAL_OS_PC_SERVE_WINE=WINE, WINEPREFIX=DRIVE)
server = subprocess.Popen([sys.executable, "-I", SERVER, "--sock", SOCK, "--drive", DRIVE], env=env, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL, start_new_session=True)
STARTED.append(server)
wait_until(lambda: os.path.exists(SOCK), 10)
time.sleep(0.2)
inside = make(os.path.join(APP, "inside.exe"), "MZ inside")
status = os.path.join(TMP, "status")
open(status, "w").close()
result = run(["join", "--status", status, "--drive", DRIVE, "exe", inside])
check("whole-way-a-program-in-the-drive", (0, "joined"), (result[0], open(status).read().strip()))
check("whole-way-it-is-started-where-it-is", ([os.path.realpath(inside)], "MZ inside"),
      (open(os.path.join(LOGS, "last.args")).read().splitlines(), open(os.path.join(LOGS, "last.content")).read()))
lock = hold_lock()
outer = make(os.path.join(OUTSIDE, "fail3 setup.exe"), "MZ the one from outside")
open(status, "w").close()
result = run(["join", "--status", status, "--drive", DRIVE, "exe", outer])
check("whole-way-a-program-outside-the-drive", (3, "joined", "err:module:it did not work, says the engine\n"),
      (result[0], open(status).read().strip(), result[2]))
started = open(os.path.join(LOGS, "last.args")).read().splitlines()
check("whole-way-it-is-the-copy-that-is-started", (True, "MZ the one from outside", os.path.dirname(started[0])),
      (started[0].startswith(os.path.realpath(INBOX) + os.sep), open(os.path.join(LOGS, "last.content")).read(),
       open(os.path.join(LOGS, "last.cwd")).read().strip()))
big = make(os.path.join(OUTSIDE, "big.exe"), "x" * 5000)
open(status, "w").close()
result = run(["join", "--status", status, "--drive", DRIVE, "exe", big], env=dict(ENV, PERSONAL_OS_PC_INBOX_MAX="4000"))
check("whole-way-too-big-is-7", (7, ""), (result[0], open(status).read()))
give_back(lock)
server.terminate()
server.wait(10)
open(status, "w").close()
check("whole-way-after-the-sandbox-has-ended-is-7", (7, ""), (run(["join", "--status", status, "--drive", DRIVE, "exe", inside])[0], open(status).read()))

check("nothing-is-left-running", [], [process.pid for process in STARTED if process.poll() is None])
sys.exit(1 if FAILED[0] else 0)
