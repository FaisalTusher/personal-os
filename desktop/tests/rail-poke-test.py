#!/usr/bin/python3
"""Tests of personal-os-rail-poke, with stand-ins for the taskbar that are real processes called waybar. Run by run-tests.sh:
python3 rail-poke-test.py PERSONAL-OS-RAIL-POKE

A stand-in starts without listening for any signal (as the real taskbar does for its first moments: it is loading its
programs and files), and some time later takes some real-time signals over and says in a file which one it heard. The program
must leave the one that is starting alone, and must tell the one that listens, and only for the signals it listens for. (A
real-time signal that reaches a program that does not listen ends it. That is what happened to the taskbar of a laptop in
versions 0.3.2 and 0.3.3, when the program that watches the battery signalled it with pkill while the desktop was starting.)

Every line it prints is "ok NAME" or a line that says what was wrong ("FAIL NAME: ...")."""
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True
PROGRAM = os.path.abspath(sys.argv[1])
TMP = tempfile.mkdtemp(prefix="rail-poke-test-")
STARTED = []

STAND_IN = r'''
import signal, sys, time
log, ready, wait, numbers = sys.argv[1], sys.argv[2], float(sys.argv[3]), [int(n) for n in sys.argv[4].split(",") if n]
time.sleep(wait)                                  # starting: no signal is listened for yet


def heard(number, _frame):
    with open(log, "a") as handle:
        handle.write("%d\n" % (number - signal.SIGRTMIN))


for n in numbers:
    signal.signal(signal.SIGRTMIN + n, heard)
with open(ready, "w") as handle:
    handle.write("ready\n")
while True:
    time.sleep(0.05)
'''
SCRIPT = os.path.join(TMP, "stand-in.py")
with open(SCRIPT, "w") as handle:
    handle.write(STAND_IN)


def check(name, expected, actual):
    if expected == actual:
        print("ok %s" % name)
    else:
        print("FAIL %s:\n  expected: %r\n  actual:   %r" % (name, expected, actual))


def until(condition, seconds=10):
    end = time.time() + seconds
    while time.time() < end:
        if condition():
            return True
        time.sleep(0.02)
    return False


def poke(*args):
    done = subprocess.run([sys.executable, "-I", PROGRAM] + list(args), capture_output=True, text=True, timeout=30)
    return done.returncode, done.stdout, done.stderr


class Taskbar:
    """a process with the name that the real taskbar has (the name of the file that was started), listening from `wait`
    seconds after it started to the signals `numbers`"""

    def __init__(self, wait, numbers, name="waybar"):
        self.dir = tempfile.mkdtemp(prefix="one-", dir=TMP)
        link = os.path.join(self.dir, name)
        os.symlink(sys.executable, link)
        self.log = os.path.join(self.dir, "heard")
        self.ready = os.path.join(self.dir, "ready")
        self.proc = subprocess.Popen([link, SCRIPT, self.log, self.ready, str(wait), ",".join(str(n) for n in numbers)],
                                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        STARTED.append(self.proc)
        # the process has its name from the first moment (the checks below need it)
        until(lambda: self.name() == name, 5)

    def name(self):
        try:
            with open("/proc/%d/status" % self.proc.pid) as handle:
                return handle.readline().split(None, 1)[1].strip()
        except (OSError, IndexError):
            return ""

    def alive(self):
        return self.proc.poll() is None

    def is_ready(self):
        return os.path.exists(self.ready)

    def heard(self):
        try:
            with open(self.log) as handle:
                return handle.read().split()
        except OSError:
            return []

    def stop(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill()


try:
    # --- what it says when it is used wrongly --------------------------------------------------------
    for label, args in (("nothing", []), ("zero", ["0"]), ("too-big", ["31"]), ("negative", ["-1"]), ("text", ["nine"]),
                        ("a-digit-and-text", ["9x"]), ("two-numbers", ["8", "9"]), ("a-sign-for-a-digit", ["\u00b2"])):
        rc, out, err = poke(*args)
        check("wrong-use-%s-is-refused" % label, (2, "", True), (rc, out, "personal-os-rail-poke:" in err))
    rc, out, _err = poke("--help")
    check("help-gives-the-usage", (0, True), (rc, "Usage: personal-os-rail-poke N" in out))
    check("help-tells-why", True, "ended by it" in out)

    # --- the stand-ins really are called as the taskbar is, and listen as told ------------------------
    probe = Taskbar(0.0, [9])
    check("stand-in-is-called-waybar", "waybar", probe.name())
    check("stand-in-takes-the-signal-over", True, until(probe.is_ready))
    probe.stop()

    # --- a taskbar that is still starting: it must not be signalled (the signal would end it) ----------
    for round_number in range(1, 6):
        starting = Taskbar(0.6, [8, 9])
        code = poke("9")[0]
        check("starting-taskbar-round-%d-poke-is-not-a-fault" % round_number, 0, code)
        check("starting-taskbar-round-%d-is-not-ended" % round_number, True, starting.alive())
        check("starting-taskbar-round-%d-is-not-told" % round_number, [], starting.heard())
        check("starting-taskbar-round-%d-starts-up-in-the-end" % round_number, True, until(starting.is_ready))
        starting.stop()

    # --- a taskbar that listens: it is told, once for each poke ----------------------------------------
    listening = Taskbar(0.0, [8, 9])
    until(listening.is_ready)
    check("listening-taskbar-is-told-9", (0, True), (poke("9")[0], until(lambda: listening.heard() == ["9"])))
    check("listening-taskbar-is-told-8-too", (0, True), (poke("8")[0], until(lambda: listening.heard() == ["9", "8"])))
    poke("9")
    check("each-poke-tells-once", True, until(lambda: listening.heard() == ["9", "8", "9"]))
    time.sleep(0.3)
    check("nothing-else-is-heard", ["9", "8", "9"], listening.heard())
    check("listening-taskbar-is-alive", True, listening.alive())
    listening.stop()

    # --- a taskbar that listens for another number only: it is left alone ------------------------------
    other = Taskbar(0.0, [8])
    until(other.is_ready)
    check("poke-for-a-number-that-is-not-listened-for-is-not-a-fault", 0, poke("9")[0])
    time.sleep(0.3)
    check("taskbar-that-does-not-listen-for-this-number-is-not-ended", True, other.alive())
    check("taskbar-that-does-not-listen-for-this-number-is-not-told", [], other.heard())
    check("the-number-it-listens-for-still-reaches-it", True, (poke("8")[0] == 0) and until(lambda: other.heard() == ["8"]))
    other.stop()

    # --- only a program with the taskbar's name -------------------------------------------------------
    stranger = Taskbar(0.0, [9], name="waybarx")
    until(stranger.is_ready)
    poke("9")
    time.sleep(0.4)
    check("a-program-with-another-name-is-not-told", ([], True), (stranger.heard(), stranger.alive()))
    stranger.stop()

    # --- two taskbars (one that goes and one that comes): the one that listens is told, the other is not ---
    old = Taskbar(0.0, [9])
    new = Taskbar(1.5, [9])
    until(old.is_ready)
    poke("9")
    check("the-old-one-is-told", True, until(lambda: old.heard() == ["9"]))
    check("the-new-one-is-not-ended-and-not-told", (True, []), (new.alive(), new.heard()))
    until(new.is_ready)
    poke("9")
    check("the-new-one-is-told-when-it-listens", True, until(lambda: new.heard() == ["9"]))
    check("the-old-one-is-told-again", True, until(lambda: old.heard() == ["9", "9"]))
    old.stop()
    new.stop()

    # --- nobody to tell is not a fault, and nothing is printed ----------------------------------------
    rc, out, err = poke("9")
    check("nobody-to-tell-is-not-a-fault", (0, "", ""), (rc, out, err))

    # --- the program has no other way to signal -----------------------------------------------------------
    with open(PROGRAM, encoding="utf-8") as handle:
        text = handle.read()
    code = text.split('"""', 2)[2]                        # (what comes after the description at the top)
    check("the-program-does-not-use-pkill-or-killall", [], [w for w in ("pkill", "killall", "os.system", "shell=True") if w in code])
finally:
    for proc in STARTED:
        if proc.poll() is None:
            proc.kill()
            try:
                proc.wait(5)
            except subprocess.TimeoutExpired:
                pass
    shutil.rmtree(TMP, ignore_errors=True)
    signal.signal(signal.SIGINT, signal.SIG_DFL)
