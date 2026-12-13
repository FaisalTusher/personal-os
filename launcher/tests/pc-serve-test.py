#!/usr/bin/python3
"""Tests of personal-os-pc-serve (the small program inside the sandbox of a PC program that starts the next PC program next
to it): what it takes as a request and what it refuses (read from the program itself), and the real thing with a stand-in
for Wine that writes down how it was called (the command for each kind, the folder, the environment, the number it ends
with, what it says on its error output, two at once, too many, a client that goes away, nonsense, a grandchild that keeps
the error output open). Run by run-tests.sh: python3 pc-serve-test.py PERSONAL-OS-PC-SERVE

Every line it prints is "ok NAME" or a line that says what was wrong ("FAIL NAME: ...")."""
import atexit
import importlib.machinery
import importlib.util
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time

sys.dont_write_bytecode = True     # the program is read from the tree that is made into the image: no cache folder next to it
PROGRAM = os.path.abspath(sys.argv[1])
TMP = tempfile.mkdtemp(prefix="pc-serve-test-")
os.chmod(TMP, 0o755)
DRIVE = os.path.join(TMP, "drive")
LOGS = os.path.join(TMP, "calls")
SOCK = os.path.join(TMP, "sock")
os.makedirs(os.path.join(DRIVE, "drive_c", "app"))
os.makedirs(LOGS)

loader = importlib.machinery.SourceFileLoader("pcserve", PROGRAM)
spec = importlib.util.spec_from_loader("pcserve", loader)
pcserve = importlib.util.module_from_spec(spec)
loader.exec_module(pcserve)

STARTED = []


def clean_up():
    """whatever happens (also an error in this test), the servers it started and its folder are gone at the end"""
    for process in STARTED:
        if process.poll() is None:
            process.kill()
            process.wait(10)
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


def hexed(text):
    return os.fsencode(text).hex()


# ---- the stand-in for Wine: it writes down what it was asked, and does what the name of the file says -------------------------
WINE = os.path.join(TMP, "fakewine")
with open(WINE, "w") as handle:
    handle.write('''#!/bin/sh
# writes down: the words it got, the folder, WINEDEBUG; then does what the name of the last word says
last=
for a in "$@"; do last=$a; done
n=$(ls "$LOGS" | wc -l)
{ for a in "$@"; do printf '%s\\n' "$a"; done; } > "$LOGS/call-$n.args"
pwd > "$LOGS/call-$n.cwd"
printf '%s\\n' "${WINEDEBUG-unset}" > "$LOGS/call-$n.debug"
case $last in
  *fail3*)    echo "err:module:something went wrong" >&2; echo "to the output"; exit 3 ;;
  *fail255*)  exit 255 ;;
  *killed*)   kill -TERM $$ ;;
  *slow*)     sleep 1 ;;
  *marker*)   sleep 1; : > "$LOGS/marker-done"; exit 0 ;;
  *noisy*)    i=0; while [ $i -lt 4000 ]; do echo "err:module:line number $i of a program that says a great deal"; i=$((i + 1)); done >&2; exit 2 ;;
  *loud*)     i=0; while [ $i -lt 3000 ]; do echo "line $i of what is said on the output"; i=$((i + 1)); done; exit 0 ;;
  *grandchild*) sleep 40 & echo $! > "$LOGS/grandchild.pid"; echo "err:module:started something that stays" >&2; exit 0 ;;
esac
exit 0
''')
os.chmod(WINE, 0o755)

BASE_ENV = dict(os.environ)
BASE_ENV.update({"LOGS": LOGS, "PERSONAL_OS_PC_SERVE_WINE": WINE, "PERSONAL_OS_PC_SERVE_WAIT": "0.6", "PERSONAL_OS_PC_SERVE_MAX": "8"})
BASE_ENV.pop("WINEDEBUG", None)
BASE_ENV.pop("WINEPREFIX", None)


def start_server(env=None, sock=SOCK, drive=DRIVE):
    process = subprocess.Popen([sys.executable, "-I", PROGRAM, "--sock", sock, "--drive", drive], env=env or BASE_ENV,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    STARTED.append(process)

    def ready():
        if process.poll() is not None:
            return True
        probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        probe.settimeout(1)
        try:
            probe.connect(sock)
        except OSError:
            return False
        finally:
            probe.close()
        return True

    wait_until(ready, 10)
    return process


def talk(data, sock=SOCK, until_closed=True, timeout=15):
    """-> the lines that the server says to what is sent (a request line, or anything else)"""
    connection = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    connection.settimeout(timeout)
    answer = b""
    try:
        connection.connect(sock)
        connection.sendall(data)
        while True:
            chunk = connection.recv(65536)
            if not chunk:
                break
            answer += chunk
    except (socket.timeout, OSError):
        pass
    finally:
        connection.close()
    return answer.decode("ascii", "replace").splitlines()


def request(kind, path, sock=SOCK):
    return talk(("PCJOIN1 %s %s\n" % (kind, hexed(path))).encode("ascii"), sock)


def calls():
    return sorted((name for name in os.listdir(LOGS) if name.endswith(".args")), key=lambda name: int(name[5:-5]))


def last_call():
    names = calls()
    if not names:
        return None
    base = names[-1][:-5]
    return (open(os.path.join(LOGS, base + ".args")).read().splitlines(),
            open(os.path.join(LOGS, base + ".cwd")).read().strip(),
            open(os.path.join(LOGS, base + ".debug")).read().strip())


# ---- usage and start ----------------------------------------------------------------------------------------------------------
def run(arguments, env=None, timeout=20):
    done = subprocess.run([sys.executable, "-I", PROGRAM] + arguments, env=env or BASE_ENV, capture_output=True, text=True,
                          timeout=timeout)
    return done.returncode, done.stdout, done.stderr


check("help-says-the-usage", (0, True), (lambda r: (r[0], "Usage: personal-os-pc-serve --sock FILE --drive DIR" in r[1]))(run(["--help"])))
check("no-words-is-bad-usage", 2, run([])[0])
check("one-word-is-bad-usage", 2, run(["--sock"])[0])
check("words-in-the-wrong-order-are-bad-usage", 2, run(["--drive", DRIVE, "--sock", SOCK])[0])
check("extra-word-is-bad-usage", 2, run(["--sock", SOCK, "--drive", DRIVE, "more"])[0])
check("relative-socket-is-bad-usage", 2, run(["--sock", "sock", "--drive", DRIVE])[0])
check("missing-drive-is-bad-usage", 2, run(["--sock", SOCK, "--drive", os.path.join(TMP, "nothing")])[0])

other = os.path.join(TMP, "other-drive")
os.makedirs(other)
env = dict(BASE_ENV, WINEPREFIX=other)
check("another-drive-than-the-sandbox-was-made-for-is-refused", 1, run(["--sock", SOCK, "--drive", DRIVE], env=env, timeout=10)[0])
check("and-no-socket-is-made", False, os.path.exists(SOCK))

os.makedirs(SOCK)
check("a-folder-where-the-socket-should-be-ends-it", 1, run(["--sock", SOCK, "--drive", DRIVE], timeout=10)[0])
os.rmdir(SOCK)

# a socket that an earlier sandbox left is replaced; a link in its place is taken away, not followed
old = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
old.bind(SOCK)
old.close()
server = start_server()
check("a-leftover-socket-is-replaced-and-works", ["ok", "done 0"], request("exe", make(os.path.join(DRIVE, "drive_c", "app", "a.exe"))))
server.terminate()
server.wait(10)
victim = make(os.path.join(TMP, "victim"), "precious")
os.unlink(SOCK)
os.symlink(victim, SOCK)
server = start_server()
check("a-link-where-the-socket-should-be-is-not-followed", "precious", open(victim).read())
check("and-the-socket-is-a-socket", True, os.path.exists(SOCK) and not os.path.islink(SOCK))
check("the-socket-is-for-the-person-alone", "0o600", oct(os.stat(SOCK).st_mode & 0o777))
server.terminate()
server.wait(10)

# ---- what is a request ----------------------------------------------------------------------------------------------------------
real_drive = os.path.realpath(DRIVE)
judge = pcserve.Server(real_drive, None)
APP = os.path.join(real_drive, "drive_c", "app")
exe = make(os.path.join(APP, "good.exe"))
msi = make(os.path.join(APP, "good.msi"))
lnk = make(os.path.join(APP, "Good.LNK"))
bat = make(os.path.join(APP, "good.bat"))
cmd = make(os.path.join(APP, "good.cmd"))


def line(kind, path):
    return ("PCJOIN1 %s %s" % (kind, hexed(path))).encode("ascii")


check("exe-is-taken", ("exe", exe), judge.check(line("exe", exe)))
check("msi-is-taken", ("msi", msi), judge.check(line("msi", msi)))
check("a-shortcut-with-capital-letters-is-taken", ("lnk", lnk), judge.check(line("lnk", lnk)))
check("bat-is-taken", ("bat", bat), judge.check(line("bat", bat)))
check("cmd-is-taken-as-bat", ("bat", cmd), judge.check(line("bat", cmd)))
anything = make(os.path.join(APP, "setup.bin"))
check("an-exe-may-have-any-ending", ("exe", anything), judge.check(line("exe", anything)))
check("msi-needs-its-ending", "kind", judge.check(line("msi", exe)))
check("lnk-needs-its-ending", "kind", judge.check(line("lnk", exe)))
check("bat-needs-its-ending", "kind", judge.check(line("bat", exe)))

good = line("exe", exe)
for name, text in (
    ("another-word-first", b"PCJOIN2 exe " + hexed(exe).encode()),
    ("lower-case-magic", b"pcjoin1 exe " + hexed(exe).encode()),
    ("a-word-missing", b"PCJOIN1 " + hexed(exe).encode()),
    ("a-word-too-many", good + b" more"),
    ("two-spaces", b"PCJOIN1  exe " + hexed(exe).encode()),
    ("no-words-at-all", b""),
    ("hex-with-capital-letters", b"PCJOIN1 exe " + hexed(exe).upper().encode()),
    ("hex-of-odd-length", b"PCJOIN1 exe " + hexed(exe).encode() + b"a"),
    ("not-hex", b"PCJOIN1 exe " + exe.encode()),
    ("empty-hex", b"PCJOIN1 exe "),
    ("too-long", b"PCJOIN1 exe " + b"61" * 1501),
    ("a-letter-from-another-alphabet", "PCJOIN1 exe ра".encode("utf-8")),
):
    check("not-a-request-%s" % name, "request", judge.check(text))

for name, kind in (("capital-letters", "EXE"), ("a-shell", "sh"), ("a-command", "cmd"), ("a-path", "/bin/sh")):
    check("not-a-kind-%s" % name, "kind", judge.check(("PCJOIN1 %s %s" % (kind, hexed(exe))).encode("ascii")))

check("a-nul-in-the-name", "path", judge.check(b"PCJOIN1 exe " + exe.encode().hex().encode() + b"00" + b"61"))
check("a-new-line-in-the-name", "path", judge.check(b"PCJOIN1 exe " + (exe + "\n").encode().hex().encode()))
check("a-relative-name", "path", judge.check(line("exe", "drive_c/app/good.exe")))
check("a-missing-file", "path", judge.check(line("exe", os.path.join(APP, "nothing.exe"))))
check("a-folder-is-not-a-file", "path", judge.check(line("exe", APP)))
check("a-file-outside-the-drive", "drive", judge.check(line("exe", "/etc/passwd")))
check("a-file-in-a-folder-that-starts-like-the-drive", "drive",
      judge.check(line("exe", make(os.path.join(TMP, "drive-evil", "drive_c", "x.exe")))))
check("a-way-out-with-two-dots", "drive", judge.check(line("exe", os.path.join(APP, "..", "..", "..", "victim"))))
os.symlink("/etc/passwd", os.path.join(APP, "out.exe"))
check("a-link-to-a-file-outside", "drive", judge.check(line("exe", os.path.join(APP, "out.exe"))))
os.symlink(exe, os.path.join(APP, "in.exe"))
check("a-link-to-a-file-inside-is-the-file", ("exe", exe), judge.check(line("exe", os.path.join(APP, "in.exe"))))
os.symlink("/etc", os.path.join(APP, "folder"))
check("a-file-through-a-link-to-a-folder-outside", "drive", judge.check(line("exe", os.path.join(APP, "folder", "passwd"))))
check("the-drive-itself", "drive", judge.check(line("exe", real_drive)))

# ---- the real thing, with the stand-in for Wine -----------------------------------------------------------------------------------
server = start_server()
check("the-server-is-there", True, os.path.exists(SOCK))

check("an-exe-is-started-and-ends", ["ok", "done 0"], request("exe", exe))
check("an-exe-is-called-with-its-file-only", ([exe], APP), last_call()[:2])
for what, kind, path, words in (("an-msi-is-called-with-msiexec", "msi", msi, ["msiexec", "/i", msi]),
                                ("a-shortcut-is-called-with-start", "lnk", lnk, ["start", "/wait", "/unix", lnk]),
                                ("a-batch-file-is-called-with-cmd", "bat", bat, ["cmd", "/c", bat]),
                                ("a-batch-file-named-cmd-is-too", "bat", cmd, ["cmd", "/c", cmd])):
    request(kind, path)
    check(what, words, last_call()[0])
check("the-folder-of-the-file-is-where-it-starts", APP, last_call()[1])

fail3 = make(os.path.join(APP, "fail3.exe"))
answer = request("exe", fail3)
check("an-ending-number-is-handed-back", ["ok", True, "done 3"], [answer[0], answer[1].startswith("detail "), answer[-1]])
check("what-it-said-on-the-error-output-is-handed-back", "err:module:something went wrong\n",
      bytes.fromhex(answer[1].split(" ", 1)[1]).decode())
check("what-it-said-on-the-output-is-not", True, all("to the output" not in text for text in answer))
check("the-highest-number", ["ok", "done 255"], request("exe", make(os.path.join(APP, "fail255.exe"))))
check("a-program-that-is-ended-by-a-signal-says-so", ["ok", "done 143"], request("exe", make(os.path.join(APP, "killed.exe"))))
check("a-quiet-program-has-no-detail-line", True, all(not text.startswith("detail") for text in request("exe", exe)))

answer = request("exe", make(os.path.join(APP, "noisy.exe")))
detail = bytes.fromhex(answer[1].split(" ", 1)[1]) if len(answer) > 2 else b""
check("a-program-that-says-a-great-deal-is-held-to-the-last-part", (True, True, "done 2"),
      (0 < len(detail) <= pcserve.DETAIL, b"line number 3999" in detail, answer[-1]))
check("and-it-is-not-the-first-part", False, b"line number 0 " in detail)
answer = request("exe", make(os.path.join(APP, "loud.exe")))
check("a-program-that-says-a-great-deal-on-the-output-is-not-held-up", ["ok", "done 0"], answer)

# Wine's own notes
request("exe", exe)
check("the-notes-about-what-is-not-done-are-off-by-default", "fixme-all", last_call()[2])
server.terminate()
server.wait(10)
for given, wanted in (("-all", "fixme-all"), ("fixme-all", "fixme-all"), ("", "fixme-all"), ("+relay", "+relay"), ("err+all", "err+all")):
    server = start_server(dict(BASE_ENV, WINEDEBUG=given))
    request("exe", exe)
    check("winedebug-%s-becomes-%s" % (given or "empty", wanted), wanted, last_call()[2])
    server.terminate()
    server.wait(10)

# two at once, and too many
server = start_server()
slow = make(os.path.join(APP, "slow.exe"))
results = []


def one(index):
    results.append((index, request("exe", slow)))


started = time.monotonic()
threads = [threading.Thread(target=one, args=(index,)) for index in range(2)]
for thread in threads:
    thread.start()
for thread in threads:
    thread.join(20)
taken = time.monotonic() - started
check("two-programs-run-at-the-same-time", (2, True), (len([r for r in results if r[1] == ["ok", "done 0"]]), taken < 1.9))

results.clear()
LIMIT = 8            # what the servers of this test were told (PERSONAL_OS_PC_SERVE_MAX); the program's own is much higher
threads = [threading.Thread(target=one, args=(index,)) for index in range(LIMIT + 1)]
for thread in threads:
    thread.start()
    time.sleep(0.05)
for thread in threads:
    thread.join(30)
refused = [r for r in results if r[1] == ["no busy"]]
done = [r for r in results if r[1] == ["ok", "done 0"]]
check("the-ninth-at-the-same-time-is-turned-away", (1, LIMIT), (len(refused), len(done)))
# a person who opens one program after the other wants none of them refused: the limit of the real program is high, and it can be set
check("the-limit-of-the-program-is-high", True, pcserve.MAX_RUNNING >= 32)
for text, expected in (("3", 3), ("0", 1), ("5000", 1000), ("many", 64), ("", 64)):
    looked = subprocess.run([sys.executable, "-I", "-B", "-c", "import importlib.machinery as m, importlib.util as u, sys;"
                             "l = m.SourceFileLoader('s', sys.argv[1]); s = u.spec_from_loader('s', l); x = u.module_from_spec(s);"
                             "l.exec_module(x); print(x.MAX_RUNNING)", PROGRAM],
                            env=dict(BASE_ENV, PERSONAL_OS_PC_SERVE_MAX=text), capture_output=True, text=True, timeout=30)
    check("the-limit-from-%s" % (text or "nothing"), str(expected), looked.stdout.strip())
check("and-the-next-one-after-that-is-taken", ["ok", "done 0"], request("exe", slow))

# someone who goes away: the program goes on
marker = make(os.path.join(APP, "marker.exe"))
connection = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
connection.connect(SOCK)
connection.sendall(("PCJOIN1 exe %s\n" % hexed(marker)).encode())
connection.close()
check("a-program-goes-on-when-the-one-who-asked-has-gone", True, wait_until(lambda: os.path.exists(os.path.join(LOGS, "marker-done")), 10))
check("and-the-server-answers-the-next", ["ok", "done 0"], request("exe", exe))

# nonsense
check("a-line-that-is-not-a-request-is-said-so", ["no request"], talk(b"hello\n"))
check("binary-nonsense", ["no request"], talk(bytes(range(256)) + b"\n"))
check("a-very-long-line", ["no request"], talk(b"A" * 6000 + b"\n"))
check("a-line-that-never-ends-is-not-waited-for-for-ever", ["no request"], talk(b"PCJOIN1 exe 61"))
check("a-connection-that-says-nothing", ["no request"], talk(b""))
check("the-server-still-works-after-all-that", ["ok", "done 0"], request("exe", exe))

# a program that leaves something running that keeps the error output open: the answer does not wait for it
grand = make(os.path.join(APP, "grandchild.exe"))
started = time.monotonic()
answer = request("exe", grand)
taken = time.monotonic() - started
check("a-program-that-leaves-something-running-is-answered-at-once", (True, True), (answer[-1] == "done 0", taken < 3))
check("and-what-it-said-is-handed-back", True, any(text.startswith("detail ") for text in answer))
pidfile = os.path.join(LOGS, "grandchild.pid")
if os.path.exists(pidfile):
    try:
        os.kill(int(open(pidfile).read()), signal.SIGKILL)
    except (OSError, ValueError):
        pass
server.terminate()
server.wait(10)

# no Wine to start
server = start_server(dict(BASE_ENV, PERSONAL_OS_PC_SERVE_WINE="/nonexistent/wine"))
check("a-program-that-cannot-be-started", ["no start"], request("exe", exe))
server.terminate()
server.wait(10)
env = dict(BASE_ENV, PATH=os.path.join(TMP, "empty-path"))
env.pop("PERSONAL_OS_PC_SERVE_WINE")
server = start_server(env)
check("no-wine-on-the-path", ["no start"], request("exe", exe))
server.terminate()
server.wait(10)

# nothing is left
for process in STARTED:
    if process.poll() is None:
        process.kill()
        process.wait(10)
check("nothing-is-left-running", [], [process.pid for process in STARTED if process.poll() is None])
shutil.rmtree(TMP, ignore_errors=True)
sys.exit(1 if FAILED[0] else 0)
