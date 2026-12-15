#!/usr/bin/python3
"""Tests of personal-os-pc-check (why a PC program does not start, in plain words): made-up programs stand in for everything it
asks (the module list, the engine, the sandbox, the drive's status, open-app) and one of them acts like a PC program that
writes a note when it has started, waits for "go", and writes a note when it is done. Run by run-tests.sh:
python3 pc-check-test.py PERSONAL-OS-PC-CHECK

Every line it prints is "ok NAME" or a line that says what was wrong ("FAIL NAME: ...")."""
import importlib.machinery
import importlib.util
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True     # the program is read from the tree that is made into the image: no cache folder next to it
PROGRAM = os.path.abspath(sys.argv[1])
TMP = tempfile.mkdtemp(prefix="pc-check-test-")
os.chmod(TMP, 0o755)
BIN = os.path.join(TMP, "bin")
HOME = os.path.join(TMP, "home")
RUN = os.path.join(TMP, "run")
SWITCH = os.path.join(TMP, "switch")          # files here switch the made-up programs: "no-layer", "refuse-2", ...
DRIVE = os.path.join(HOME, ".local", "share", "personal-os", "wine", "default")
STATE = os.path.join(HOME, ".local", "state", "personal-os")
for folder in (BIN, HOME, RUN, SWITCH):
    os.makedirs(folder)
os.chmod(RUN, 0o700)

# the other systems' names, made of pieces: this file does not carry them as words (the tests are not scanned, but it is easier
# to read the output of a scan)
OTHER = ["Win" + "dows", "Wi" + "ne", "Lin" + "ux", "Debi" + "an", "Ubun" + "tu", "Andro" + "id"]


def write(path, text, mode=None):
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    if mode:
        os.chmod(path, mode)


def program(name, body):
    write(os.path.join(BIN, name), "#!/bin/sh\n" + body, 0o755)


program("personal-os-module", '''
[ "$1" = list ] || exit 1
if [ -e "%(s)s/module-fails" ]; then echo "module: made-up failure" >&2; exit 3; fi
if [ -e "%(s)s/no-layer" ]; then echo "exe|off|heavy|PC programs"; elif [ -e "%(s)s/planned" ]; then echo "exe|planned|heavy|PC programs"
else echo "exe|on|heavy|PC programs"; fi
echo "vpc|on|heavy|Virtual PCs"
''' % {"s": SWITCH})
program("wine", '''
if [ -e "%(s)s/no-engine-run" ]; then echo "wine: cannot load a library of %(w)s" >&2; exit 1; fi
echo "wine-9.0 (%(u)s 9.0~repack-4)"
''' % {"s": SWITCH, "w": OTHER[0], "u": OTHER[3]})
program("personal-os-sandbox", '''
if [ -e "%(s)s/sandbox-fails" ]; then echo "personal-os-sandbox: bwrap: No permissions to create new namespace (%(l)s)" >&2; echo "second line" >&2; exit 1; fi
exit 0
''' % {"s": SWITCH, "l": OTHER[2]})
program("personal-os-pc-drive", '''
case $1 in
  status)
    if [ -e "%(s)s/busy" ]; then echo busy; sed 's/^/program /' "%(s)s/busy" 2>/dev/null; else echo free; fi ;;
  rundir) [ ! -e "%(s)s/no-rundir" ] || exit 1; echo personal-os-pc/0123456789abcdef ;;
esac
''' % {"s": SWITCH})
program("personal-os-pc-serve", "exit 0\n")
program("dpkg-query", '[ -e "%(s)s/no-version" ] && exit 1; echo 0.3.8\n' % {"s": SWITCH})
# a PC program: it writes that it has started, waits for "go", writes that it is done; "refuse-N" turns number N away at once,
# "hang" keeps all of them from ending, "silent-refuse-N" ends with the code 5 and says nothing
program("open-app", '''
f=$1; d=${f%%/*}; d=$(dirname "$f"); n=${f##*/check-}; n=${n%%.bat}
echo "$PERSONAL_OS_NO_WINDOW|$XDG_STATE_HOME|$f" >> "%(t)s/open-app-calls.log"
if [ -e "%(s)s/refuse-$n" ]; then echo "open-app: check-$n.bat ended after 0 second(s), with the code 5. Another PC program is still running in your .exe drive, %(w)s and %(l)s" >&2; exit 5; fi
if [ -e "%(s)s/silent-refuse-$n" ]; then exit 5; fi
if [ -e "%(s)s/no-start-$n" ]; then exec sleep 317.5; fi
mkdir -p "$XDG_STATE_HOME/personal-os"; echo "fixme:ntdll:made-up note" > "$XDG_STATE_HOME/personal-os/open-app.log"
echo "err:made-up error of the check program" >> "$XDG_STATE_HOME/personal-os/open-app.log"
: > "$d/started-$n.txt"
if [ -e "%(s)s/hang" ]; then exec sleep 317.7; fi
i=0; while [ ! -e "$d/go.txt" ] && [ $i -lt 400 ]; do sleep 0.1; i=$((i + 1)); done
[ -e "%(s)s/no-done-$n" ] || : > "$d/done-$n.txt"
exit 0
''' % {"s": SWITCH, "t": TMP, "w": OTHER[1], "l": OTHER[2]})

write(os.path.join(TMP, "meminfo"), "MemTotal:        3900000 kB\nMemFree:          500000 kB\nMemAvailable:    2400000 kB\n")
os.makedirs(os.path.join(DRIVE, "drive_c"))
write(os.path.join(DRIVE, "system.reg"), "WINE REGISTRY Version 2\n")
write(os.path.join(DRIVE, ".update-timestamp"), "")       # the mark that the engine's set-up writes at its very end

ENV = dict(os.environ)
ENV.update({
    "HOME": HOME, "XDG_RUNTIME_DIR": RUN, "PATH": BIN + ":/usr/bin:/bin", "PERSONAL_OS_TEST_UID": "1000",
    "PERSONAL_OS_MEMINFO": os.path.join(TMP, "meminfo"), "PERSONAL_OS_PC_CHECK_WAIT": "6", "PERSONAL_OS_PC_CHECK_COUNT": "4",
    "WAYLAND_DISPLAY": "wayland-test",
})
for name in ("DISPLAY", "XDG_DATA_HOME", "XDG_STATE_HOME", "PERSONAL_OS_NO_WINDOW", "PERSONAL_OS_OPEN_APP", "PERSONAL_OS_PC_SERVE",
             "PERSONAL_OS_PC_DRIVE_PROGRAM", "PERSONAL_OS_MODULE", "PERSONAL_OS_SANDBOX_PROGRAM", "PERSONAL_OS_ENGINE_PROGRAM",
             "PERSONAL_OS_DPKG_QUERY"):
    ENV.pop(name, None)

loader = importlib.machinery.SourceFileLoader("pccheck", PROGRAM)
spec = importlib.util.spec_from_loader("pccheck", loader)
pccheck = importlib.util.module_from_spec(spec)
loader.exec_module(pccheck)


def check(name, expected, actual):
    if expected == actual:
        print("ok %s" % name)
    else:
        print("FAIL %s: expected %r, got %r" % (name, expected, actual))


def reset():
    for name in os.listdir(SWITCH):
        os.unlink(os.path.join(SWITCH, name))
    for path in (os.path.join(TMP, "open-app-calls.log"),):
        if os.path.exists(path):
            os.unlink(path)


def run(arguments, env=None, timeout=120):
    began = time.time()
    done = subprocess.run([sys.executable, "-I", PROGRAM] + arguments, env=env or ENV, capture_output=True, text=True,
                          timeout=timeout)
    return done.returncode, done.stdout, done.stderr, time.time() - began


def steps_of(text):
    """-> {key: (level, title, detail)}, the result line as (kind, text)"""
    found, result = {}, None
    for line in text.splitlines():
        part = line.split("|")
        if part[0] == "result":
            result = (part[1], part[2])
        elif len(part) == 4:
            found[part[1]] = (part[0], part[2], part[3])
    return found, result


def levels(found):
    return " ".join("%s=%s" % (key, found[key][0]) for key in found)


def machine(extra=None, arguments=None, env=None, timeout=120):
    environment = dict(env or ENV)
    environment.update(extra or {})
    code, out, err, took = run(["--machine"] + (arguments or []), environment, timeout)
    found, result = steps_of(out)
    return code, out, err, found, result, took


def stray(marker):
    """how many programs that the tests started are left (they are named by the number in their command)"""
    done = subprocess.run(["pgrep", "-f", marker], capture_output=True, text=True)
    return len([line for line in done.stdout.split() if line.strip()])


ALL = "version=ok layer=ok engine=ok memory=ok drive=ok disk=ok sandbox=ok screen=ok helper=ok busy=ok lastrun=skip one=ok several=ok"

# ---- everything is in order ------------------------------------------------------------------------------------------------
reset()
code, out, err, found, result, took = machine()
check("all-good-exit", 0, code)
check("all-good-nothing-on-the-error-channel", "", err)
check("all-good-levels", ALL, levels(found))
check("all-good-result", ("good", "Everything that was tried works."), result)
check("all-good-version", "Personal OS version 0.3.8", found["version"][1])
check("all-good-engine-version", "Engine version 9.0.", found["engine"][2])
check("all-good-memory-words", "Memory: 2.3 GB free of 3.7 GB", found["memory"][1])
check("all-good-several-says-all-four", "4 test programs ran at the same moment", found["several"][1])
check("all-good-test-programs-were-started-without-windows", True,
      all(line.startswith("1|") for line in open(os.path.join(TMP, "open-app-calls.log")).read().splitlines()))
check("all-good-five-programs-were-started", 5, len(open(os.path.join(TMP, "open-app-calls.log")).read().splitlines()))
check("all-good-the-folder-of-the-tests-is-gone", [], sorted(os.listdir(os.path.join(DRIVE, "drive_c"))))
check("all-good-no-program-is-left", 0, stray("sleep 317"))
for name in ("version", "layer"):
    check("machine-line-has-four-fields-%s" % name, 4, len(out.splitlines()[["version", "layer"].index(name)].split("|")))
check("machine-the-last-line-is-the-result", "result", out.splitlines()[-1].split("|")[0])
for word in OTHER[:1] + OTHER[2:]:
    check("no-name-of-another-system-%s" % word, False, word in out)
check("the-time-of-a-good-check", True, took < 40)

# the programs wrote their run logs where the check told them to, and not into the person's own
os.makedirs(STATE, exist_ok=True)
write(os.path.join(STATE, "open-app.log"), "err:the person's own last run said this\n")
reset()
code, out, err, found, result, took = machine()
calls = open(os.path.join(TMP, "open-app-calls.log")).read().splitlines()
check("own-log-folder-is-not-used-by-the-test-programs", True,
      all(line.split("|")[1].startswith(RUN + "/") and not line.split("|")[1].startswith(os.path.join(HOME, ".local", "state"))
          for line in calls))
check("own-log-is-kept", "err:the person's own last run said this\n", open(os.path.join(STATE, "open-app.log")).read())
check("own-log-is-told", "note", found["lastrun"][0])
check("own-log-title-has-the-age", True, found["lastrun"][1].startswith("What the last PC program said (just now)"))
check("own-log-detail", "err:the person's own last run said this", found["lastrun"][2])
check("own-log-does-not-stop-the-good-result", ("good", "Everything that was tried works. If one program still does not open, "
                                                  "what it said is shown above: it is that program, not this computer."), result)

# what a log may hold: notes of the engine are left out, signs that are not plain become "?", names of other systems are not shown
write(os.path.join(STATE, "open-app.log"),
      "fixme:ntdll:not shown\nwarn:not shown either\n\x1b[31merr:red text %s here\x07\n" % OTHER[0] + "a" * 400 + "\n"
      "the second line\nlast line of %s\n" % OTHER[3])
code, out, err, found, result, took = machine(arguments=["--quick"])
detail = found["lastrun"][2]
check("log-engine-notes-left-out", False, "not shown" in detail)
check("log-only-the-last-three-lines", 3, len(detail.split(" / ")))
check("log-signs-and-names", False, any(word in out for word in OTHER[:1] + OTHER[2:]))
check("log-lines-are-cut", True, all(len(part) <= 140 for part in detail.split(" / ")))
check("log-no-escape-sign", False, "\x1b" in out)
write(os.path.join(STATE, "open-app.log"), "line with | bars\n")
code, out, err, found, result, took = machine(arguments=["--quick"])
check("log-a-bar-is-no-column", ("line with / bars", True),
      (found["lastrun"][2], all(len(line.split("|")) == 4 for line in out.splitlines() if line.startswith(("ok|", "note|", "problem|", "skip|")))))
check("log-quick-one-skipped", "skip", found["one"][0])
check("log-quick-several-skipped", "skip", found["several"][0])
check("log-quick-says-why", "Left out (--quick).", found["one"][2])
check("log-quick-is-fast", True, took < 15)
# a log like the one that a big office program left on a real laptop: the file that it could not get comes first, the long place of
# the program is cut down to its name, and the two lines about NTLM (nothing here uses it) do not push the cause out
write(os.path.join(STATE, "open-app.log"),
      '0358:err:module:import_dll Library kso.dll (which is needed by L"C:\\\\users\\\\u\\\\office6\\\\ksomisc.exe") not found\n'
      '0358:err:module:loader_init Importing dlls for L"C:\\\\users\\\\u\\\\office6\\\\ksomisc.exe" failed, status c0000135\n'
      '039c:err:winediag:ntlm_check_version ntlm_auth was not found. Make sure that ntlm_auth is in your path.\n'
      '039c:err:ntlm:ntlm_LsaApInitializePackage no NTLM support, expect problems\n')
code, out, err, found, result, took = machine(arguments=["--quick"])
check("log-the-missing-file-is-told-first",
      "err:module:import_dll Library kso.dll (which is needed by ksomisc.exe) not found / "
      "err:module:loader_init Importing dlls for ksomisc.exe failed, status c0000135", found["lastrun"][2])
check("log-ntlm-is-not-told", False, "ntlm" in found["lastrun"][2].lower())
check("log-the-thread-number-is-not-told", False, "0358" in found["lastrun"][2])
os.unlink(os.path.join(STATE, "open-app.log"))
write(os.path.join(STATE, "open-app.log"), "fixme:only notes\n")
code, out, err, found, result, took = machine(arguments=["--quick"])
check("log-with-only-notes-says-nothing", "skip", found["lastrun"][0])
os.unlink(os.path.join(STATE, "open-app.log"))
os.symlink("/etc/hostname", os.path.join(STATE, "open-app.log"))
code, out, err, found, result, took = machine(arguments=["--quick"])
check("log-a-link-is-not-read", "skip", found["lastrun"][0])
os.unlink(os.path.join(STATE, "open-app.log"))

# ---- what is not in order --------------------------------------------------------------------------------------------------
reset()
write(os.path.join(SWITCH, "no-layer"), "")
code, out, err, found, result, took = machine()
check("layer-off-level", "problem", found["layer"][0])
check("layer-off-says-where", True, "Settings, Apps" in found["layer"][2])
check("layer-off-the-engine-is-not-tried", "skip", found["engine"][0])
check("layer-off-the-sandbox-is-not-tried", "skip", found["sandbox"][0])
check("layer-off-no-test-program", ("skip", "skip"), (found["one"][0], found["several"][0]))
check("layer-off-result", ("problems", "One thing needs a look: PC programs are switched off."), result)
check("layer-off-no-program-was-started", False, os.path.exists(os.path.join(TMP, "open-app-calls.log")))
reset()
write(os.path.join(SWITCH, "planned"), "")
check("layer-planned", "problem", machine()[3]["layer"][0])
reset()
write(os.path.join(SWITCH, "module-fails"), "")
found = machine()[3]
check("layer-unreadable-is-a-note", "note", found["layer"][0])
check("layer-unreadable-does-not-stop-the-rest", "ok", found["engine"][0])
reset()
write(os.path.join(SWITCH, "no-version"), "")
check("version-unreadable-is-a-note", "note", machine(arguments=["--quick"])[3]["version"][0])

reset()
env = dict(ENV, PATH=BIN + ":/usr/bin:/bin", PERSONAL_OS_ENGINE_PROGRAM="no-such-engine-program")
code, out, err, found, result, took = machine(env=env)
check("engine-missing-level", "problem", found["engine"][0])
check("engine-missing-no-test-programs", ("skip", "skip"), (found["one"][0], found["several"][0]))
reset()
write(os.path.join(SWITCH, "no-engine-run"), "")
found = machine()[3]
check("engine-that-does-not-start", "problem", found["engine"][0])
check("engine-that-does-not-start-says-it-in-our-words", True, "engine" in found["engine"][2] and OTHER[0] not in found["engine"][2])

reset()
for free, level in ((100000, "problem"), (299 * 1024, "problem"), (500 * 1024, "note"), (700 * 1024, "ok")):
    write(os.path.join(TMP, "meminfo2"), "MemTotal:        3900000 kB\nMemAvailable:    %d kB\n" % free)
    found = machine(extra={"PERSONAL_OS_MEMINFO": os.path.join(TMP, "meminfo2")}, arguments=["--quick"])[3]
    check("memory-%d-kb" % free, level, found["memory"][0])
write(os.path.join(TMP, "meminfo2"), "nothing useful\n")
check("memory-unreadable", "note", machine(extra={"PERSONAL_OS_MEMINFO": os.path.join(TMP, "meminfo2")}, arguments=["--quick"])[3]["memory"][0])
check("memory-missing-file", "note", machine(extra={"PERSONAL_OS_MEMINFO": os.path.join(TMP, "none")}, arguments=["--quick"])[3]["memory"][0])

# the disk, with a made-up answer of the system
class Fake:
    f_frsize = 4096

    def __init__(self, megabytes):
        self.f_bavail = megabytes * 256


real_statvfs = os.statvfs
ctx = pccheck.Context(True)
for ready, free, level in ((True, 300, "problem"), (True, 450, "note"), (True, 2500, "ok"), (False, 900, "problem"),
                           (False, 1500, "note"), (False, 5000, "ok")):
    ctx.drive_ready = ready
    os.statvfs = lambda _path, _free=free: Fake(_free)
    check("disk-%s-%dmb" % ("ready" if ready else "new", free), level, pccheck.step_disk(ctx).level)
os.statvfs = real_statvfs
os.statvfs = lambda _path: (_ for _ in ()).throw(OSError("made up"))
check("disk-unreadable", "note", pccheck.step_disk(ctx).level)
os.statvfs = real_statvfs

# the drive
reset()
shutil.move(DRIVE, DRIVE + ".away")
found = machine()[3]
check("drive-missing-is-a-note", "note", found["drive"][0])
check("drive-missing-says-how-it-is-made", True, "first PC program" in found["drive"][2])
check("drive-missing-no-test-programs", ("skip", "skip"), (found["one"][0], found["several"][0]))
check("drive-missing-says-why-no-test", True, "has to be made first" in found["one"][2])
os.symlink(DRIVE + ".away", DRIVE)
found = machine()[3]
check("drive-a-link-is-a-problem", "problem", found["drive"][0])
check("drive-a-link-no-test-programs", ("skip", "skip"), (found["one"][0], found["several"][0]))
os.unlink(DRIVE)
shutil.move(DRIVE + ".away", DRIVE)
os.unlink(os.path.join(DRIVE, "system.reg"))
found = machine()[3]
check("drive-not-finished-is-a-note", "note", found["drive"][0])
check("drive-not-finished-no-test-programs", ("skip", "skip"), (found["one"][0], found["several"][0]))
write(os.path.join(DRIVE, "system.reg"), "WINE REGISTRY Version 2\n")
# the registry files without any mark of a finished set-up: the set-up was cut short. A note that says what to do; the test programs
# still run (open-app finishes the set-up before it starts them)
os.unlink(os.path.join(DRIVE, ".update-timestamp"))
found = machine()[3]
check("drive-cut-short-is-a-note", "note", found["drive"][0])
check("drive-cut-short-says-what-to-do", True, "switched off" in found["drive"][2] and "Reset .exe drive" in found["drive"][2]
      and "finishes it" in found["drive"][2])
check("drive-cut-short-still-tries-the-test-programs", True, found["one"][0] != "skip")
check("drive-cut-short-names-no-other-system", False, "Windows" in found["drive"][1] + found["drive"][2] or "Wine" in found["drive"][1] + found["drive"][2])
# the mark of open-app (a file next to the drive) says that it was seen to end well
write(DRIVE + ".ready", "")
found = machine()[3]
check("drive-with-the-mark-of-open-app-is-ready", ("ok", "Your .exe drive is ready"), (found["drive"][0], found["drive"][1]))
os.unlink(DRIVE + ".ready")
write(os.path.join(DRIVE, ".update-timestamp"), "")
found = machine()[3]
check("drive-with-the-mark-of-the-set-up-is-ready", ("ok", "Your .exe drive is ready"), (found["drive"][0], found["drive"][1]))
os.chmod(DRIVE, 0o500)
if os.geteuid() != 0:
    found = machine()[3]
    check("drive-closed-is-a-problem", "problem", found["drive"][0])
os.chmod(DRIVE, 0o755)

# the sandbox, the screen, the helper
reset()
write(os.path.join(SWITCH, "sandbox-fails"), "")
code, out, err, found, result, took = machine()
check("sandbox-fails-level", "problem", found["sandbox"][0])
check("sandbox-fails-says-what-it-said", True, "No permissions to create new namespace" in found["sandbox"][2] and
      "second line" in found["sandbox"][2])
check("sandbox-fails-no-name", False, OTHER[2] in out)
check("sandbox-fails-no-test-programs", ("skip", "skip"), (found["one"][0], found["several"][0]))
check("sandbox-fails-result", True, result[0] == "problems" and "safe space" in result[1])
reset()
check("screen-without-any", "problem", machine(env={k: v for k, v in ENV.items() if k != "WAYLAND_DISPLAY"}, arguments=["--quick"])[3]["screen"][0])
check("screen-x-that-is-not-there", "problem", machine(extra={"DISPLAY": ":987654"}, arguments=["--quick"])[3]["screen"][0])
check("screen-wayland", "ok", machine(arguments=["--quick"])[3]["screen"][0])
check("screen-other-display-name", "ok", machine(extra={"DISPLAY": "localhost:10.0"}, arguments=["--quick"])[3]["screen"][0])
write(os.path.join(SWITCH, "no-rundir"), "")
found = machine(arguments=["--quick"])[3]
check("helper-no-place-is-a-note", "note", found["helper"][0])
reset()
env = dict(ENV, PERSONAL_OS_PC_SERVE="no-such-helper")
found = machine(env=env, arguments=["--quick"])[3]
check("helper-missing-is-a-note", "note", found["helper"][0])
check("helper-missing-says-which", True, "no-such-helper" in found["helper"][2])

# what runs in the drive
reset()
write(os.path.join(SWITCH, "busy"), "tray.exe\nupdater.exe\n")
code, out, err, found, result, took = machine(arguments=["--quick"])
check("busy-without-a-helper-socket-is-a-problem", "problem", found["busy"][0])
check("busy-says-which-programs", True, "tray.exe, updater.exe" in found["busy"][2])
check("busy-says-what-to-press", True, "Stop all PC programs" in found["busy"][2])
code, out, err, found, result, took = machine()
check("busy-without-socket-no-test-programs", ("skip", "skip"), (found["one"][0], found["several"][0]))
check("busy-without-socket-nothing-was-started", False, os.path.exists(os.path.join(TMP, "open-app-calls.log")))
os.makedirs(os.path.join(RUN, "personal-os-pc", "0123456789abcdef"), exist_ok=True)
listener = socket.socket(socket.AF_UNIX)
listener.bind(os.path.join(RUN, "personal-os-pc", "0123456789abcdef", "sock"))
code, out, err, found, result, took = machine()
check("busy-with-a-helper-socket-is-fine", "ok", found["busy"][0])
check("busy-with-a-helper-socket-names-the-programs", True, "tray.exe, updater.exe" in found["busy"][2] and found["busy"][1] == "2 PC program(s) run now")
check("busy-with-a-helper-socket-the-test-programs-run", ("ok", "ok"), (found["one"][0], found["several"][0]))
listener.close()
os.unlink(os.path.join(RUN, "personal-os-pc", "0123456789abcdef", "sock"))
reset()

# ---- test programs that go wrong -------------------------------------------------------------------------------------------
write(os.path.join(SWITCH, "refuse-1"), "")
code, out, err, found, result, took = machine()
check("one-refused-level", "problem", found["one"][0])
check("one-refused-says-the-code", True, "code 5" in found["one"][2] and "program 1 did not start" in found["one"][2])
check("one-refused-names-are-in-our-words", False, any(word in out for word in OTHER[:1] + OTHER[2:]))
check("one-refused-several-not-tried", "skip", found["several"][0])
check("one-refused-says-why-not", True, "Even one test program did not run" in found["several"][2])
check("one-refused-result", True, result[0] == "problems" and "A test program did not run" in result[1])
reset()
write(os.path.join(SWITCH, "silent-refuse-1"), "")
found = machine()[3]
check("one-ends-with-5-and-says-nothing", True, found["one"][0] == "problem" and "code 5" in found["one"][2] and "said nothing" in found["one"][2])
reset()
write(os.path.join(SWITCH, "refuse-2"), "")
write(os.path.join(SWITCH, "refuse-3"), "")
code, out, err, found, result, took = machine()
check("several-two-refused-one-ok", "ok", found["one"][0])
check("several-two-refused-level", "problem", found["several"][0])
check("several-two-refused-title", "Only 2 of 4 test programs ran at the same moment", found["several"][1])
check("several-two-refused-both-are-named", True, "program 2 did not start" in found["several"][2] and "program 3 did not start" in found["several"][2])
check("several-two-refused-the-others-are-not-named", False, "program 1 " in found["several"][2] or "program 4 " in found["several"][2])
check("several-two-refused-the-time", True, took < 30)
check("several-two-refused-no-program-is-left", 0, stray("sleep 317"))
check("several-two-refused-folder-gone", [], sorted(os.listdir(os.path.join(DRIVE, "drive_c"))))
reset()
write(os.path.join(SWITCH, "no-done-4"), "")
found = machine()[3]
check("several-one-does-not-finish", True, found["several"][0] == "problem" and "program 4 did not finish" in found["several"][2])
reset()
write(os.path.join(SWITCH, "no-start-3"), "")
env = dict(ENV, PERSONAL_OS_PC_CHECK_WAIT="3")
code, out, err, found, result, took = machine(env=env)
check("several-one-never-starts", True, found["several"][0] == "problem" and "program 3" in found["several"][2])
check("several-one-never-starts-it-is-ended", 0, stray("sleep 317"))
check("several-one-never-starts-the-time", True, took < 40)
reset()
write(os.path.join(SWITCH, "hang"), "")
code, out, err, found, result, took = machine(env=env)
check("hang-level", "problem", found["one"][0])
check("hang-says-it-did-not-end", True, "did not end" in found["one"][2])
check("hang-the-programs-are-ended", 0, stray("sleep 317"))
check("hang-folder-gone", [], sorted(os.listdir(os.path.join(DRIVE, "drive_c"))))
reset()

# ---- a link where the folder of the tests should be: nothing is written through it --------------------------------------------
outside = os.path.join(TMP, "outside")
os.makedirs(outside)
os.symlink(outside, os.path.join(DRIVE, "drive_c", "personal-os-check"))
code, out, err, found, result, took = machine()
check("link-no-test-program-is-run", ("problem", "skip"), (found["one"][0], found["several"][0]))
check("link-says-the-folder-could-not-be-made", True, "could not be made" in found["one"][2])
check("link-nothing-was-written-through-it", [], os.listdir(outside))
check("link-no-program-was-started", False, os.path.exists(os.path.join(TMP, "open-app-calls.log")))
os.unlink(os.path.join(DRIVE, "drive_c", "personal-os-check"))
# the link in place of drive_c
shutil.move(os.path.join(DRIVE, "drive_c"), os.path.join(TMP, "real-drive-c"))
os.symlink(outside, os.path.join(DRIVE, "drive_c"))
found = machine()[3]
check("link-drive-c-no-test-program", "problem", found["one"][0])
check("link-drive-c-nothing-was-written", [], os.listdir(outside))
os.unlink(os.path.join(DRIVE, "drive_c"))
shutil.move(os.path.join(TMP, "real-drive-c"), os.path.join(DRIVE, "drive_c"))
# old notes of an earlier check are cleared away first
os.makedirs(os.path.join(DRIVE, "drive_c", "personal-os-check"))
write(os.path.join(DRIVE, "drive_c", "personal-os-check", "go.txt"), "left from before\n")
write(os.path.join(DRIVE, "drive_c", "personal-os-check", "started-1.txt"), "left from before\n")
write(os.path.join(DRIVE, "drive_c", "personal-os-check", "keep-this.txt"), "the person's own file\n")
code, out, err, found, result, took = machine()
check("old-notes-are-not-believed", ("ok", "ok"), (found["one"][0], found["several"][0]))
check("old-notes-only-the-own-files-are-taken-away", ["keep-this.txt"], sorted(os.listdir(os.path.join(DRIVE, "drive_c", "personal-os-check"))))
shutil.rmtree(os.path.join(DRIVE, "drive_c", "personal-os-check"))

# ---- the words for a person --------------------------------------------------------------------------------------------------
reset()
write(os.path.join(SWITCH, "no-layer"), "")
code, out, err, took = run([])
check("text-exit", 0, code)
check("text-has-the-block-for-the-problem", True, "PROBLEM   PC programs are switched off" in out)
check("text-has-the-detail-under-it", True, "            Open Settings, Apps" in out)
check("text-has-the-result", True, "One thing needs a look: PC programs are switched off." in out)
check("text-says-how-long-it-took", True, "(took " in out)
check("text-not-tried-has-its-own-word", True, "NOT TRIED" in out)
reset()
check("help-exit", 0, run(["--help"])[0])
check("help-says-what-it-is", True, "personal-os-pc-check" in run(["--help"])[1])
code, out, err, took = run(["--nonsense"])
check("bad-option-exit", 2, code)
check("bad-option-says-it", True, "unknown option" in err)
check("administrator-is-refused", 6, run([], dict(ENV, PERSONAL_OS_TEST_UID="0"))[0])
check("administrator-is-told-why", True, "refusing" in run([], dict(ENV, PERSONAL_OS_TEST_UID="0"))[2])

# ---- clean() ---------------------------------------------------------------------------------------------------------------
check("clean-one-line", "a b c", pccheck.clean("a\nb\r\n\tc"))
check("clean-bars", "a / b", pccheck.clean("a | b"))
check("clean-signs", "a?b?[c?", pccheck.clean("a\x00b\x1b[c\x07"))
check("clean-cut", 10, len(pccheck.clean("x" * 100, 10)))
check("clean-names-of-other-systems", "PC engine the system the system", pccheck.clean("%s %s %s %s" % (OTHER[0], OTHER[1], OTHER[2], OTHER[3])))
check("clean-the-phone-system", "the phone system", pccheck.clean(OTHER[5]))
check("clean-letters-of-other-languages-stay", "পরীক্ষা", pccheck.clean("পরীক্ষা"))
check("clean-a-path-with-the-name-in-it-stays", "/usr/lib/x86_64-linux-gnu/x", pccheck.clean("/usr/lib/x86_64-linux-gnu/x"))
check("meaningful-drops-notes", ["err:a"], pccheck.meaningful("fixme:x\nwarn:y\ntrace:z\nerr:a\n\n", 50))
check("meaningful-cuts", [("x" * 20)], pccheck.meaningful("x" * 90, 20))
check("meaningful-drops-notes-with-a-thread-number", ["err:a"], pccheck.meaningful("0024:fixme:x\n0024:warn:y\n0024:trace:z\n0024:err:a\n", 50))
check("meaningful-drops-ntlm", ["err:a"], pccheck.meaningful("039c:err:winediag:ntlm_check_version ntlm_auth was not found\n"
                                                           "039c:err:ntlm:ntlm_LsaApInitializePackage no NTLM support\nerr:a\n", 50))
check("meaningful-the-place-is-cut-to-the-name", ["err:module:loader_init Importing dlls for ksomisc.exe failed, status c0000135"],
      pccheck.meaningful('0358:err:module:loader_init Importing dlls for L"C:\\\\users\\\\me\\\\office6\\\\ksomisc.exe" failed, status c0000135\n', 200))
check("meaningful-a-quoted-word-loses-its-quotes", ["err:x says foo bar"], pccheck.meaningful('err:x says L"foo bar"\n', 200))
CAUSE = "err:module:import_dll Library x.dll (which is needed by y.exe) not found"
check("headline-the-cause-comes-first", [CAUSE, "b3", "b4"],
      pccheck.headline(["a%d" % i for i in range(5)] + [CAUSE] + ["b%d" % i for i in range(5)]))
check("headline-without-a-cause-the-last-three", ["a2", "a3", "a4"], pccheck.headline(["a%d" % i for i in range(5)]))
check("headline-two-causes-at-most", [CAUSE + " 1", CAUSE + " 2", "z"],
      pccheck.headline([CAUSE + " 1", CAUSE + " 2", CAUSE + " 3", "z"]))
check("headline-the-same-line-twice-in-a-row-once", ["a", "b"], pccheck.headline(["a", "b", "b"]))
check("headline-nothing", [], pccheck.headline([]))
check("age-words", ["just now", "10 minutes ago", "3 hours ago", "5 days ago"],
      [pccheck.age_words(10), pccheck.age_words(600), pccheck.age_words(3 * 3600), pccheck.age_words(5 * 86400)])
check("size-words", ["300 MB", "2.0 GB"], [pccheck.size_words(300), pccheck.size_words(2048)])

shutil.rmtree(TMP, ignore_errors=True)
