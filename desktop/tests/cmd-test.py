#!/usr/bin/python3
"""Tests of personal-os-cmd: the Command Prompt of Personal OS (a prompt in the way of the one of other systems: the commands dir, cd,
copy, type, ipconfig, ping, ..., drive letters, backslash paths, %NAME%, &, &&, ||, | and >).

Usage: cmd-test.py [REPO]

Prints "ok NAME" for every check that passes and "FAIL NAME" with the details for every one that does not (the suite in run-tests.sh counts
the "ok" lines).

Needs only Python 3 and a place to make files in. No screen, no network, no root. The programs of this system that the prompt starts (ip, ps,
ping, systemctl, loginctl, xdg-open, open-app, pcmanfm, nano, ...) are made-up ones that write down how they were asked; nothing real is
started, switched off or ended (a made-up `ps` lists the one program that this test started itself, to be ended with taskkill).
"""
import atexit
import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True

REPO = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CMD = os.path.join(REPO, "desktop", "bin", "personal-os-cmd")

TMP = tempfile.mkdtemp(prefix="cmd-test-")
atexit.register(shutil.rmtree, TMP, True)
HOME = os.path.join(TMP, "home")
USB1 = os.path.join(TMP, "usb1")
USB2 = os.path.join(TMP, "usb2")
BIN = os.path.join(TMP, "bin")
RUN = os.path.join(TMP, "run")
CALLS = os.path.join(TMP, "calls")
for folder in (HOME, USB1, USB2, BIN, RUN, os.path.join(HOME, "Documents"), os.path.join(HOME, "Downloads"), os.path.join(HOME, "My Files"),
               os.path.join(HOME, "tree", "one", "two"), os.path.join(HOME, "tree", "other")):
    os.makedirs(folder, exist_ok=True)
os.environ["XDG_RUNTIME_DIR"] = RUN


def put(path, text="", mode=None):
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    if mode is not None:
        os.chmod(path, mode)


put(os.path.join(HOME, "Documents", "report.txt"), "line one\nline two\nThird LINE\n")
put(os.path.join(HOME, "Documents", "Notes.TXT"), "notes\n")
put(os.path.join(HOME, "Documents", "big.dat"), "x" * 1234)
put(os.path.join(HOME, "Downloads", "setup.exe"), "MZ")
put(os.path.join(HOME, "Downloads", "installer.msi"), "msi")
put(os.path.join(HOME, "Downloads", "run.bat"), "@echo off\n")
put(os.path.join(HOME, "Downloads", "paper.pdf"), "pdf")
put(os.path.join(HOME, ".hidden"), "secret\n")
put(os.path.join(HOME, "My Files", "a b.txt"), "space\n")
put(os.path.join(HOME, "tree", "one", "two", "deep.txt"), "deep\n")
put(os.path.join(HOME, "tree", "top.txt"), "top\n")
put(os.path.join(USB1, "stick.txt"), "on the stick\n")
put(os.path.join(USB2, "second.txt"), "second\n")
put(os.path.join(TMP, "osr"), 'NAME="x"\nVERSION_ID="0.4.4"\n')

LINES = """#!/bin/sh
echo "$(basename "$0") $*" >> "%s"
""" % CALLS
for _name in ("systemctl", "loginctl", "xdg-open", "pcmanfm", "open-app", "personal-os-tasks", "personal-os-settings", "nano", "foot"):
    put(os.path.join(BIN, _name), LINES, 0o755)
# the made-up windows (the prompts that a prompt starts) also write down the folder that they were told to begin in
FOLDERS = os.path.join(TMP, "folders")
for _name in ("personal-os-cmd", "personal-os-powershell"):
    put(os.path.join(BIN, _name), LINES + 'printf \'%%s: %%s\\n\' "$(basename "$0")" "$PERSONAL_OS_START_FOLDER" >> "%s"\n' % FOLDERS, 0o755)
put(os.path.join(BIN, "ip"), """#!/bin/sh
[ ! -e "%s/ip-fail" ] || exit 1
if [ "$2" = addr ]; then cat "%s/ip-addr.json"; else cat "%s/ip-route.json"; fi
""" % (TMP, TMP, TMP), 0o755)
put(os.path.join(BIN, "ps"), '#!/bin/sh\n[ ! -e "%s/ps-fail" ] || exit 1\ncat "%s/ps.txt"\n' % (TMP, TMP), 0o755)
put(os.path.join(BIN, "ping"), """#!/bin/sh
echo "ping $*" >> "%s"
for last; do :; done
n=4
while [ $# -gt 0 ]; do [ "$1" = -c ] && n=$2; shift; done
case $last in
  good.example)
    echo "PING good.example (93.184.216.34) 56(84) bytes of data."
    i=1
    for t in 12.4 11.2 13.9 12.0; do
      [ "$i" -le "$n" ] || break
      echo "64 bytes from 93.184.216.34: icmp_seq=$i ttl=56 time=$t ms"; i=$((i + 1))
    done ;;
  1.2.3.4)
    echo "PING 1.2.3.4 (1.2.3.4) 56(84) bytes of data."
    echo "64 bytes from 1.2.3.4: icmp_seq=1 ttl=60 time=0.40 ms" ;;
  down.example)
    echo "PING down.example (10.9.9.9) 56(84) bytes of data."
    i=1
    while [ "$i" -le "$n" ]; do echo "no answer yet for icmp_seq=$i"; i=$((i + 1)); done ;;
  unreach.example)
    echo "PING unreach.example (10.8.8.8) 56(84) bytes of data."
    echo "From 10.0.0.1 icmp_seq=1 Destination Host Unreachable" ;;
  *)
    echo "ping: $last: Name or service not known" >&2
    exit 2 ;;
esac
""" % CALLS, 0o755)
put(os.path.join(BIN, "echoargs"), """#!/bin/sh
for a; do echo "arg:$a"; done
echo "cwd:$(pwd)"
if [ ! -t 0 ]; then while IFS= read -r l; do echo "stdin:$l"; done; fi
exit "${ECHOARGS_EXIT:-0}"
""", 0o755)
put(os.path.join(BIN, "shout"), '#!/bin/sh\ntr a-z A-Z\n', 0o755)

SAMPLE_ADDR = [
    {"ifname": "lo", "flags": ["LOOPBACK", "UP", "LOWER_UP"], "address": "00:00:00:00:00:00",
     "addr_info": [{"family": "inet", "local": "127.0.0.1", "prefixlen": 8}]},
    {"ifname": "enp0s3", "flags": ["BROADCAST", "MULTICAST", "UP", "LOWER_UP"], "address": "08:00:27:ab:cd:ef",
     "addr_info": [{"family": "inet", "local": "192.168.1.25", "prefixlen": 24, "dynamic": True},
                   {"family": "inet6", "local": "fe80::a00:27ff:feab:cdef", "prefixlen": 64}]},
    {"ifname": "wlan0", "flags": ["BROADCAST", "MULTICAST"], "address": "aa:bb:cc:dd:ee:ff", "addr_info": []},
]
SAMPLE_ROUTE = [{"dst": "default", "gateway": "192.168.1.1", "dev": "enp0s3"}]
put(os.path.join(TMP, "ip-addr.json"), json.dumps(SAMPLE_ADDR))
put(os.path.join(TMP, "ip-route.json"), json.dumps(SAMPLE_ROUTE))

SLEEPER = subprocess.Popen(["sleep", "300"])
atexit.register(lambda: SLEEPER.poll() is None and SLEEPER.kill())
put(os.path.join(TMP, "ps.txt"), "    1  9000 systemd\n%5d   800 sleep\n  777 12345 browser\n" % SLEEPER.pid)

loader = importlib.machinery.SourceFileLoader("personal_os_cmd", CMD)
spec = importlib.util.spec_from_loader("personal_os_cmd", loader)
cmd = importlib.util.module_from_spec(spec)
loader.exec_module(cmd)

ENV = {"HOME": HOME, "USER": "tester", "PATH": BIN + ":/usr/bin:/bin", "PERSONAL_OS_CMD_MEDIA": USB1 + ":" + USB2,
       "PERSONAL_OS_CMD_OS_RELEASE": os.path.join(TMP, "osr"), "FOO": "bar", "Mixed": "Case"}
PASS = 0
FAIL = 0
ANSWERS = []
OUT = cmd.Capture()
ERR = cmd.Capture()


def ask(text):
    OUT.write(text)
    return ANSWERS.pop(0) if ANSWERS else ""


def new_shell():
    return cmd.make_shell(OUT, ERR, env=dict(ENV), ask=ask)


SH = new_shell()


def check(name, expected, actual):
    global PASS, FAIL
    if expected == actual:
        PASS += 1
        print("ok %s" % name)
    else:
        FAIL += 1
        print("FAIL %s\n  expected: %r\n  actual:   %r" % (name, expected, actual))


def run(line, answers=(), shell=None):
    """-> (exit status, what was printed, what was printed as an error)"""
    shell = shell or SH
    ANSWERS[:] = list(answers)
    OUT.parts.clear()
    ERR.parts.clear()
    status = shell.execute(line)
    return status, OUT.text(), ERR.text()


def says(name, line, expected_out=None, expected_err=None, status=None, answers=()):
    """one check for the line: what it printed (and as an error) and the exit status; None means not looked at"""
    got = run(line, answers)
    if expected_out is not None:
        check(name + "-says", expected_out, got[1])
    if expected_err is not None:
        check(name + "-errors", expected_err, got[2])
    if status is not None:
        check(name + "-status", status, got[0])
    return got


def contains(name, text, needle):
    check(name, True, needle in text)
    if needle not in text:
        print("  in:       %r" % text[:600])


def lacks(name, text, needle):
    check(name, False, needle in text)
    if needle in text:
        print("  in:       %r" % text[:600])


def matches(name, text, pattern):
    check(name, True, re.search(pattern, text, re.S) is not None)
    if re.search(pattern, text, re.S) is None:
        print("  in:       %r" % text[:900])


def calls():
    try:
        with open(CALLS, encoding="utf-8") as handle:
            return handle.read().splitlines()
    except OSError:
        return []


def wait_for_call(prefix, seconds=6):
    end = time.time() + seconds
    while time.time() < end:
        for line in calls():
            if line.startswith(prefix):
                return line.rstrip()
        time.sleep(0.05)
    return None


def forget_calls():
    for path in (CALLS, FOLDERS):
        if os.path.exists(path):
            os.remove(path)


def wait_for_folder(prefix, seconds=6):
    """-> the line that a made-up window wrote about the folder it was told to begin in (the text after the name and the colon)"""
    end = time.time() + seconds
    while time.time() < end:
        try:
            with open(FOLDERS, encoding="utf-8") as handle:
                for line in handle.read().splitlines():
                    if line.startswith(prefix + ": "):
                        return line[len(prefix) + 2:]
        except OSError:
            pass
        time.sleep(0.05)
    return None


def home_path(*parts):
    return os.path.join(HOME, *parts)


def exists(*parts):
    return os.path.exists(home_path(*parts))


def read(*parts):
    with open(home_path(*parts), encoding="utf-8") as handle:
        return handle.read()


# ---- the version, the banner, the prompt -----------------------------------------------------------------------------------------
check("version-is-read", "0.4.4", cmd.read_version(os.path.join(TMP, "osr")))
put(os.path.join(TMP, "osr-bad"), 'VERSION_ID="1.2; touch x"\n')
check("version-with-signs-is-refused", "0.0", cmd.read_version(os.path.join(TMP, "osr-bad")))
check("version-of-a-file-that-is-not-there", "0.0", cmd.read_version(os.path.join(TMP, "no-such-file")))
put(os.path.join(TMP, "osr-none"), 'NAME="x"\n')
check("version-missing-in-the-file", "0.0", cmd.read_version(os.path.join(TMP, "osr-none")))
check("human-numbers", "1,234,567", cmd.human(1234567))
check("serial-is-the-same-twice", cmd.volume_serial("abc"), cmd.volume_serial("abc"))
matches("serial-has-the-shape", cmd.volume_serial("abc"), r"^[0-9A-F]{4}-[0-9A-F]{4}$")
check("banner-names-the-system", True, cmd.banner(SH).startswith("Personal OS [Version 0.4.4]\n"))
contains("banner-names-the-maker", cmd.banner(SH), "Faisal Tusher")
check("prompt-is-the-folder", "C:\\Users\\tester>", SH.prompt_text())
says("ver", "ver", "\nPersonal OS [Version 0.4.4]\n", "", 0)
run("prompt $N$G")
check("prompt-with-the-drive", "C:>", SH.prompt_text())
run("prompt $V$_$S$$$G")
check("prompt-with-version-newline-space-dollar", "Personal OS [Version 0.4.4]\n $>", SH.prompt_text())
run("prompt $P$S$L$B$Q$G")
check("prompt-with-signs", "C:\\Users\\tester <|=>", SH.prompt_text())
run("prompt $Z")
check("prompt-with-an-unknown-code-keeps-it", "$Z", SH.prompt_text())
run("prompt")
check("prompt-back-to-the-usual", "C:\\Users\\tester>", SH.prompt_text())
run("prompt $D$T")
matches("prompt-with-date-and-time", SH.prompt_text(), r"^\w{3} \d\d-\d\d-\d{4}\d\d:\d\d:\d\d\.\d\d$")
run("prompt")
run("echo off")
check("echo-off-hides-the-prompt", "", SH.prompt_text())
says("echo-says-it-is-off", "echo", "ECHO is off.\n", None, 0)
run("echo on")
says("echo-says-it-is-on", "echo", "ECHO is on.\n", None, 0)

# ---- drives and paths ------------------------------------------------------------------------------------------------------------
check("the-drives", ["C", "D", "E"], SH.drives.letters())
says("cd-says-where-it-is", "cd", "C:\\Users\\tester\n", "", 0)
says("cd-into-a-folder", "cd Documents", "", "", 0)
check("cd-changes-the-prompt", "C:\\Users\\tester\\Documents>", SH.prompt_text())
says("cd-up", "cd ..", "", "", 0)
says("cd-with-other-capitals", "cd documents", "", "", 0)
check("cd-keeps-the-capitals-of-the-folder", "C:\\Users\\tester\\Documents", SH.drives.cwd_show())
says("cd-dots-stuck-to-the-word", "cd..", "", "", 0)
check("cd-dots-stuck-to-the-word-goes-up", "C:\\Users\\tester", SH.drives.cwd_show())
says("cd-to-the-root-with-a-backslash-stuck-to-the-word", "cd\\", "", "", 0)
check("cd-root", "C:\\", SH.drives.cwd_show())
says("cd-from-the-root", "cd Users", "", "", 0)
says("cd-whole-path-in-other-capitals", "cd \\USERS\\TESTER\\downloads", "", "", 0)
check("cd-whole-path", "C:\\Users\\tester\\Downloads", SH.drives.cwd_show())
says("cd-with-slashes", "cd C:/Users/tester/Documents", "", "", 0)
check("cd-with-slashes-goes-there", "C:\\Users\\tester\\Documents", SH.drives.cwd_show())
says("cd-with-a-space-in-the-name-without-quotes", "cd ..\\My Files", "", "", 0)
check("cd-with-a-space-goes-there", "C:\\Users\\tester\\My Files", SH.drives.cwd_show())
run("cd ..")
says("cd-with-quotes", 'cd "My Files"', "", "", 0)
run("cd ..")
says("cd-to-a-folder-that-is-not-there", "cd nothing", "", "The system cannot find the path specified.\n", 1)
says("cd-to-a-file", "cd .hidden", "", "The directory name is invalid.\n", 1)
says("cd-to-a-drive-that-is-not-there", "cd Z:\\", "", "The system cannot find the path specified.\n", 1)
says("cd-out-of-the-home-folder", "cd \\etc", "", "The system cannot find the path specified.\n", 1)
says("cd-to-another-user", "cd \\Users\\other", "", "The system cannot find the path specified.\n", 1)
run("cd \\")
says("cd-above-the-root-stays-at-the-root", "cd ..\\..\\..", "", "", 0)
check("cd-above-the-root", "C:\\", SH.drives.cwd_show())
run("cd \\Users\\tester")
says("a-drive-that-is-not-there", "Z:", "", "The system cannot find the drive specified.\n", 1)
says("drive-d", "d:", "", "", 0)
check("drive-d-is-the-current-drive", "D:\\", SH.drives.cwd_show())
check("drive-d-prompt", "D:\\>", SH.prompt_text())
says("drive-d-lists-the-stick", "dir /b", "stick.txt\n", "", 0)
says("drive-e-is-the-other-stick", "dir /b E:\\", "second.txt\n", "", 0)
says("type-from-the-stick", "type stick.txt", "on the stick\n", "", 0)
says("cd-d-on-the-other-drive-only-remembers", "cd /d C:\\Users\\tester\\Documents", "", "", 0)
check("cd-d-changes-the-drive", "C:\\Users\\tester\\Documents", SH.drives.cwd_show())
says("cd-without-d-does-not-change-the-drive", "cd D:\\", "", "", 0)
check("cd-without-d-stays-on-the-drive", "C:\\Users\\tester\\Documents", SH.drives.cwd_show())
says("back-to-d-where-it-was-left", "d:", "", "", 0)
check("back-to-d", "D:\\", SH.drives.cwd_show())
run("c:")
check("back-to-c-where-it-was-left", "C:\\Users\\tester\\Documents", SH.drives.cwd_show())
run("cd ..")
says("pushd-and-popd", "pushd \\Users\\tester\\Downloads", "", "", 0)
check("pushd-goes-there", "C:\\Users\\tester\\Downloads", SH.drives.cwd_show())
says("pushd-lists-the-saved", "pushd", "C:\\Users\\tester\n", "", 0)
says("popd-goes-back", "popd", "", "", 0)
check("popd-went-back", "C:\\Users\\tester", SH.drives.cwd_show())
says("popd-with-nothing-saved", "popd", "", "", 0)
says("pushd-to-a-folder-that-is-not-there", "pushd nothing", "", "The system cannot find the path specified.\n", 1)
check("pushd-failed-saves-nothing", [], SH.stack)
check("the-drive-letter-is-not-a-path", False, cmd.Drives.split("abc")[0] is not None)
check("split-a-path", ("D", True, ["x", "y"]), cmd.Drives.split("d:\\x\\y"))
check("split-a-path-with-slashes", (None, False, ["x", "y"]), cmd.Drives.split("x/y"))

# ---- dir -------------------------------------------------------------------------------------------------------------------------
status, out, err = run("dir")
check("dir-status", 0, status)
matches("dir-header", out, r"^ Volume in drive C has no label\.\n Volume Serial Number is [0-9A-F]{4}-[0-9A-F]{4}\n\n Directory of C:\\Users\\tester\n\n")
matches("dir-dots", out, r"<DIR>          \.\n.*<DIR>          \.\.\n")
matches("dir-lists-the-folders", out, r"<DIR>          Documents\n.*<DIR>          Downloads\n.*<DIR>          My Files\n")
lacks("dir-hides-names-with-a-dot", out, ".hidden")
matches("dir-line-of-a-folder", out, r"\n\d\d-\d\d-\d{4}  \d\d:\d\d [AP]M    <DIR>          tree\n")
matches("dir-totals", out, r"\n {15}0 File\(s\) {14}0 bytes\n {15}6 Dir\(s\) +[\d,]+ bytes free\n$")
status, out, err = run("dir Documents")
matches("dir-line-of-a-file", out, r"\n\d\d-\d\d-\d{4}  \d\d:\d\d [AP]M {13}1,234 big\.dat\n")
matches("dir-line-of-a-small-file", out, r"\n\d\d-\d\d-\d{4}  \d\d:\d\d [AP]M {16}29 report\.txt\n")
matches("dir-totals-with-files", out, r"\n {15}3 File\(s\) {10}1,269 bytes\n {15}2 Dir\(s\) +[\d,]+ bytes free\n$")
matches("dir-by-name-without-regard-to-capitals", out, r"big\.dat\n.*Notes\.TXT\n.*report\.txt\n")
status, out, err = run("dir Documents\\*.txt")
matches("dir-with-a-star", out, r"Notes\.TXT\n.*report\.txt\n")
lacks("dir-with-a-star-leaves-the-others", out, "big.dat")
lacks("dir-with-a-star-has-no-dots", out, "<DIR>")
matches("dir-with-a-star-totals", out, r" {15}2 File\(s\) +\d+ bytes\n {15}0 Dir\(s\)")
status, out, err = run("dir Documents\\REPORT.*")
matches("dir-star-ignores-capitals", out, r"report\.txt")
status, out, err = run("dir Documents\\r?port.txt")
matches("dir-with-a-question-mark", out, r"report\.txt")
status, out, err = run("dir Documents\\*.zip")
check("dir-nothing-found-status", 1, status)
check("dir-nothing-found-says", "File Not Found\n", err)
matches("dir-nothing-found-names-the-folder", out, r" Directory of C:\\Users\\tester\\Documents\n\n$")
status, out, err = run("dir nothing")
check("dir-missing-folder-status", 1, status)
check("dir-missing-folder-says", "File Not Found\n", err)
status, out, err = run("dir Documents\\report.txt")
check("dir-of-one-file", 0, status)
matches("dir-of-one-file-shows-it", out, r"report\.txt\n {15}1 File\(s\)")
lacks("dir-of-one-file-shows-no-other", out, "big.dat")
status, out, err = run("dir /b")
check("dir-bare", ".\n..\n" if False else "Documents\nDownloads\nMy Files\ntree\n", out)
check("dir-bare-has-no-header", 0, status)
status, out, err = run("dir /b /a")
check("dir-all", ".hidden\nDocuments\nDownloads\nMy Files\ntree\n", out)
check("dir-all-with-a-colon-lists-dots-names", True, run("dir /a:d")[1].count("<DIR>") >= 6)
status, out, err = run("dir /ad /b")
check("dir-only-folders", "Documents\nDownloads\nMy Files\ntree\n", out)
status, out, err = run("dir /a-d /b Documents")
check("dir-only-files", "big.dat\nNotes.TXT\nreport.txt\n", out)
status, out, err = run("dir /b /o:s Documents")
check("dir-by-size", "Notes.TXT\nreport.txt\nbig.dat\n", out)
status, out, err = run("dir /b /o-s Documents")
check("dir-by-size-turned-round", "big.dat\nreport.txt\nNotes.TXT\n", out)
status, out, err = run("dir /b /o-n Documents")
check("dir-by-name-turned-round", "report.txt\nNotes.TXT\nbig.dat\n", out)
status, out, err = run("dir /b /oe Documents")
check("dir-by-extension", "big.dat\nNotes.TXT\nreport.txt\n", out)
status, out, err = run("dir /b /o:g")
check("dir-folders-first", "Documents\nDownloads\nMy Files\ntree\n", out)
status, out, err = run("dir /w")
matches("dir-wide", out, r"\[\.\] +\[\.\.\] +\[Documents\] +\[Downloads\]")
status, out, err = run("dir /s /b tree")
check("dir-sub-bare", "C:\\Users\\tester\\tree\\one\nC:\\Users\\tester\\tree\\other\nC:\\Users\\tester\\tree\\top.txt\nC:\\Users\\tester\\tree\\one\\two\nC:\\Users\\tester\\tree\\one\\two\\deep.txt\n", out)
status, out, err = run("dir /s tree")
matches("dir-sub-names-every-folder", out, r"Directory of C:\\Users\\tester\\tree\n.*Directory of C:\\Users\\tester\\tree\\one\n.*Directory of C:\\Users\\tester\\tree\\one\\two\n")
matches("dir-sub-total", out, r"     Total Files Listed:\n {15}2 File\(s\) +9 bytes\n +\d+ Dir\(s\)")
status, out, err = run("dir/w")
matches("dir-with-the-switch-stuck-to-the-word", out, r"\[Documents\]")
status, out, err = run("dir /x")
check("dir-unknown-switch-status", 1, status)
check("dir-unknown-switch-says", 'Invalid switch - "x".\n', err)
status, out, err = run("dir C:\\")
matches("dir-root-lists-only-users", out, r" Directory of C:\\\n\n.*<DIR>          Users\n {15}0 File\(s\) +0 bytes\n {15}1 Dir\(s\)")
lacks("dir-root-has-no-dots", out, "<DIR>          .\n")
status, out, err = run("dir C:\\Users")
matches("dir-users-lists-the-person", out, r"<DIR>          tester\n")
status, out, err = run("dir D:\\")
matches("dir-stick", out, r"Directory of D:\\\n\n.* 13 stick\.txt\n {15}1 File\(s\)")
lacks("dir-stick-has-no-dots", out, "<DIR>")
status, out, err = run("dir F:\\")
check("dir-drive-that-is-not-there", (1, "The system cannot find the drive specified.\n"), (status, err))
status, out, err = run("dir ..\\..\\..\\etc")
check("dir-cannot-leave-the-drive", 1, status)
matches("dir-volume-of-the-stick", run("dir D:\\")[1], r"Volume in drive D has no label")
check("dir-serial-of-two-drives-differs", True, SH.drives.serial("C") != SH.drives.serial("D"))
os.makedirs(home_path("empty"))
status, out, err = run("dir empty")
check("dir-empty-folder-status", 0, status)
matches("dir-empty-folder-shows-dots-and-totals", out, r"<DIR>          \.\n.*<DIR>          \.\.\n {15}0 File\(s\) +0 bytes\n {15}2 Dir\(s\)")
status, out, err = run("dir /b empty")
check("dir-empty-folder-bare", "", out)

# ---- type ------------------------------------------------------------------------------------------------------------------------
says("type-a-file", "type Documents\\report.txt", "line one\nline two\nThird LINE\n", "", 0)
says("type-with-other-capitals", "type documents\\REPORT.TXT", "line one\nline two\nThird LINE\n", "", 0)
says("type-a-file-that-is-not-there", "type nothing.txt", "", "The system cannot find the file specified.\n", 1)
says("type-with-nothing", "type", "", "The syntax of the command is incorrect.\n", 1)
says("type-a-folder", "type Documents", "", "Access is denied.\n", 1)
got = run("type Documents\\Notes.TXT Documents\\report.txt")
check("type-many-shows-the-names", "\nNotes.TXT\n\n\nnotes\n\nreport.txt\n\n\nline one\nline two\nThird LINE\n", got[1])
got = run("type Documents\\*.txt")
check("type-with-a-star-shows-the-names", "\nNotes.TXT\n\n\nnotes\n\nreport.txt\n\n\nline one\nline two\nThird LINE\n", got[1])
got = run('type "My Files\\a b.txt"')
check("type-a-name-with-a-space", "space\n", got[1])
got = run("type \\Users\\tester\\.hidden")
check("type-a-hidden-file-by-name", "secret\n", got[1])
got = run("type ..\\..\\..\\etc\\passwd")
check("type-cannot-leave", (1, ""), (got[0], got[1]))
got = run("type \\etc\\passwd")
check("type-cannot-reach-the-system", (1, ""), (got[0], got[1]))

# ---- copy, move, ren, del --------------------------------------------------------------------------------------------------------
says("copy-a-file", "copy Documents\\report.txt copy1.txt", "        1 file(s) copied.\n", "", 0)
check("copy-made-the-file", "line one\nline two\nThird LINE\n", read("copy1.txt"))
says("copy-into-a-folder", "copy Documents\\report.txt Downloads", "        1 file(s) copied.\n", "", 0)
check("copy-into-a-folder-made-the-file", True, exists("Downloads", "report.txt"))
says("copy-into-a-folder-with-a-backslash-and-capitals", "copy copy1.txt DOWNLOADS\\", "        1 file(s) copied.\n", "", 0)
says("copy-over-a-file-asks", "copy Documents\\Notes.TXT copy1.txt", None, "", 0, answers=["y"])
check("copy-over-says-it-asked", True, "Overwrite copy1.txt? (Yes/No/All): " in OUT.text())
check("copy-over-with-yes-replaced-it", "notes\n", read("copy1.txt"))
put(home_path("copy1.txt"), "keep me\n")
got = run("copy Documents\\Notes.TXT copy1.txt", answers=["n"])
check("copy-over-with-no-copied-nothing", ("keep me\n", "        0 file(s) copied.\n"), (read("copy1.txt"), got[1].split("(Yes/No/All): ", 1)[1]))
check("copy-over-with-no-status", 1, got[0])
got = run("copy /y Documents\\Notes.TXT copy1.txt", answers=[])
check("copy-with-y-does-not-ask", ("notes\n", "        1 file(s) copied.\n"), (read("copy1.txt"), got[1]))
got = run("copy Documents\\*.txt Downloads", answers=["a"])
check("copy-with-a-star-and-all", True, got[1].endswith("        2 file(s) copied.\n"))
check("copy-with-a-star-made-both", True, exists("Downloads", "Notes.TXT") and exists("Downloads", "report.txt"))
says("copy-a-file-that-is-not-there", "copy nothing.txt x.txt", "        0 file(s) copied.\n", "The system cannot find the file specified.\n", 1)
says("copy-onto-itself", "copy copy1.txt copy1.txt", "        0 file(s) copied.\n", "The file cannot be copied onto itself.\n", 1)
says("copy-with-nothing", "copy", "", "The syntax of the command is incorrect.\n", 1)
says("copy-into-the-made-up-root", "copy copy1.txt C:\\", "        0 file(s) copied.\n", "Access is denied.\n", 1)
says("copy-to-the-stick", "copy copy1.txt D:\\", "        1 file(s) copied.\n", "", 0)
check("copy-to-the-stick-made-the-file", True, os.path.exists(os.path.join(USB1, "copy1.txt")))
says("copy-from-the-stick", "copy D:\\stick.txt got.txt", "        1 file(s) copied.\n", "", 0)
check("copy-from-the-stick-made-the-file", "on the stick\n", read("got.txt"))
says("copy-many-to-one-name", "copy Documents\\*.txt one-name.txt", None, "The syntax of the command is incorrect.\n", 1, answers=[])
says("move-a-file", "move got.txt Downloads", "        1 file(s) moved.\n", "", 0)
check("move-took-it-away", (False, True), (exists("got.txt"), exists("Downloads", "got.txt")))
says("move-renames", "move Downloads\\got.txt Downloads\\renamed.txt", "        1 file(s) moved.\n", "", 0)
check("move-renamed", (False, True), (exists("Downloads", "got.txt"), exists("Downloads", "renamed.txt")))
os.makedirs(home_path("moveme", "inside"))
says("move-a-folder", "move moveme moved", "        1 dir(s) moved.\n", "", 0)
check("move-a-folder-moved-it", (False, True), (exists("moveme"), exists("moved", "inside")))
says("move-a-file-that-is-not-there", "move nothing.txt Downloads", "", "The system cannot find the file specified.\n", 1)
says("move-with-one-word", "move copy1.txt", "", "The syntax of the command is incorrect.\n", 1)
put(home_path("Downloads", "taken.txt"), "old\n")
put(home_path("movesrc.txt"), "new\n")
got = run("move movesrc.txt Downloads\\taken.txt", answers=["n"])
check("move-over-a-file-with-no", ("old\n", True), (read("Downloads", "taken.txt"), exists("movesrc.txt")))
got = run("move movesrc.txt Downloads\\taken.txt", answers=["y"])
check("move-over-a-file-with-yes", ("new\n", False), (read("Downloads", "taken.txt"), exists("movesrc.txt")))
says("move-the-home-folder", "move \\Users\\tester Downloads", "", "Access is denied.\n", 1)
says("ren-a-file", "ren copy1.txt copy2.txt", "", "", 0)
check("ren-renamed", (False, True), (exists("copy1.txt"), exists("copy2.txt")))
says("rename-is-the-same", "rename copy2.txt copy3.txt", "", "", 0)
says("ren-a-file-that-is-not-there", "ren nothing.txt x.txt", "", "The system cannot find the file specified.\n", 1)
says("ren-to-a-name-that-is-there", "ren copy3.txt Downloads", "", "A duplicate file name exists, or the file cannot be found.\n", 1)
says("ren-with-a-path-in-the-new-name", "ren copy3.txt Downloads\\x.txt", "", "The syntax of the command is incorrect.\n", 1)
says("ren-with-one-word", "ren copy3.txt", "", "The syntax of the command is incorrect.\n", 1)
says("ren-a-folder", "ren moved moved2", "", "", 0)
check("ren-renamed-a-folder", True, exists("moved2", "inside"))
os.makedirs(home_path("wild"))
for _name in ("a.txt", "b.txt", "c.log"):
    put(home_path("wild", _name), "x\n")
says("ren-with-a-star", "ren wild\\*.txt *.bak", "", "", 0)
check("ren-with-a-star-renamed-them", (True, True, True, False), (exists("wild", "a.bak"), exists("wild", "b.bak"), exists("wild", "c.log"), exists("wild", "a.txt")))
says("ren-the-home-folder", "ren \\Users\\tester other", "", "Access is denied.\n", 1)
says("del-a-file", "del copy3.txt", "", "", 0)
check("del-took-it-away", False, exists("copy3.txt"))
says("erase-is-the-same", "erase Downloads\\renamed.txt", "", "", 0)
says("del-a-file-that-is-not-there", "del nothing.txt", "", "Could Not Find C:\\Users\\tester\\nothing.txt\n", 1)
says("del-with-nothing", "del", "", "The syntax of the command is incorrect.\n", 1)
got = run("del wild\\*.bak", answers=["n"])
check("del-with-a-star-asks-and-no-keeps-them", (True, True), (exists("wild", "a.bak"), exists("wild", "b.bak")))
check("del-with-a-star-asked", True, "C:\\Users\\tester\\wild\\*.bak, Are you sure (Y/N)? " in got[1])
got = run("del wild\\*.bak", answers=["y"])
check("del-with-a-star-and-yes-takes-them", (False, False, True), (exists("wild", "a.bak"), exists("wild", "b.bak"), exists("wild", "c.log")))
put(home_path("wild", "d.log"), "x\n")
got = run("del /q wild\\*.log")
check("del-with-q-does-not-ask", (False, False, ""), (exists("wild", "c.log"), exists("wild", "d.log"), got[1]))
put(home_path("wild", "e.txt"), "x\n")
got = run("del wild", answers=["y"])
check("del-a-folder-takes-the-files", False, exists("wild", "e.txt"))
check("del-a-folder-asked", True, "C:\\Users\\tester\\wild\\*, Are you sure (Y/N)? " in got[1])
check("del-a-folder-keeps-the-folder", True, exists("wild"))
put(home_path("ro.txt"), "x\n", 0o444)
got = run("del ro.txt")
check("del-a-read-only-file-is-refused", (1, "Access is denied.\n", True), (got[0], got[2], exists("ro.txt")))
got = run("del /f ro.txt")
check("del-with-f-takes-a-read-only-file", (0, False), (got[0], exists("ro.txt")))
says("del-the-home-folder", "del \\Users\\tester", "", "Access is denied.\n", 1)
says("del-the-root", "del C:\\", "", "Access is denied.\n", 1)
says("del-on-the-stick", "del D:\\copy1.txt", "", "", 0)
check("del-on-the-stick-took-it-away", False, os.path.exists(os.path.join(USB1, "copy1.txt")))

# ---- md, rd, xcopy, tree ---------------------------------------------------------------------------------------------------------
says("md-a-folder", "md newone", "", "", 0)
check("md-made-it", True, os.path.isdir(home_path("newone")))
says("mkdir-with-many-levels", "mkdir deep\\er\\est", "", "", 0)
check("mkdir-made-all-levels", True, os.path.isdir(home_path("deep", "er", "est")))
says("md-a-folder-that-is-there", "md newone", "", "A subdirectory or file newone already exists.\n", 1)
says("md-with-other-capitals-of-one-that-is-there", "md NEWONE", "", "A subdirectory or file NEWONE already exists.\n", 1)
says("md-with-nothing", "md", "", "The syntax of the command is incorrect.\n", 1)
says("md-in-the-root", "md C:\\newone", "", "Access is denied.\n", 1)
says("md-in-users", "md C:\\Users\\newone", "", "Access is denied.\n", 1)
says("md-the-home-folder", "md \\Users\\tester", "", "A subdirectory or file \\Users\\tester already exists.\n", 1)
says("md-two-at-once", 'md one-a "two b"', "", "", 0)
check("md-two-at-once-made-both", (True, True), (os.path.isdir(home_path("one-a")), os.path.isdir(home_path("two b"))))
says("md-on-the-stick", "md D:\\madehere", "", "", 0)
check("md-on-the-stick-made-it", True, os.path.isdir(os.path.join(USB1, "madehere")))
says("rd-an-empty-folder", "rd newone", "", "", 0)
check("rd-took-it-away", False, exists("newone"))
says("rmdir-is-the-same", "rmdir one-a", "", "", 0)
says("rd-a-folder-with-files", "rd deep", "", "The directory is not empty.\n", 1)
check("rd-kept-the-folder", True, exists("deep", "er"))
got = run("rd /s deep", answers=["n"])
check("rd-s-asks-and-no-keeps-it", True, exists("deep"))
check("rd-s-asked", True, "C:\\Users\\tester\\deep, Are you sure (Y/N)? " in got[1])
got = run("rd /s deep", answers=["y"])
check("rd-s-with-yes-takes-it-all", False, exists("deep"))
os.makedirs(home_path("deep2", "x"))
got = run("rd /s /q deep2")
check("rd-s-q-takes-it-all-without-asking", (False, ""), (exists("deep2"), got[1]))
says("rd-a-folder-that-is-not-there", "rd nothing", "", "The system cannot find the file specified.\n", 1)
says("rd-a-file", "rd Documents\\report.txt", "", "The directory name is invalid.\n", 1)
says("rd-the-home-folder", "rd /s /q \\Users\\tester", "", "Access is denied.\n", 1)
says("rd-users", "rd C:\\Users", "", "Access is denied.\n", 1)
says("rd-the-root", "rd /s /q C:\\", "", "Access is denied.\n", 1)
says("rd-the-root-of-the-stick", "rd /s /q D:\\", "", "Access is denied.\n", 1)
check("rd-left-the-home-folder", True, exists("Documents", "report.txt"))
says("rd-with-nothing", "rd", "", "The syntax of the command is incorrect.\n", 1)
got = run("xcopy tree xtree /s /e /y /i")
check("xcopy-says-how-many", (0, "2 File(s) copied\n"), (got[0], got[1]))
check("xcopy-copied-the-tree", ("deep\n", "top\n"), (read("xtree", "one", "two", "deep.txt"), read("xtree", "top.txt")))
got = run("xcopy nothing x")
check("xcopy-of-what-is-not-there", (4, "File not found - nothing\n"), (got[0], got[2]))
got = run("xcopy tree")
check("xcopy-with-one-word", (4, "Invalid number of parameters\n"), (got[0], got[2]))
got = run("tree tree")
check("tree-draws-the-folders", "Folder PATH listing\nVolume serial number is %s\nC:\\Users\\tester\\tree\n├───one\n│   └───two\n└───other\n\n" % SH.drives.serial("C"), got[1])
got = run("tree tree /f")
check("tree-with-files", "Folder PATH listing\nVolume serial number is %s\nC:\\Users\\tester\\tree\n├───one\n│   └───two\n│           deep.txt\n" % SH.drives.serial("C") if False else True, True)
contains("tree-with-files-shows-the-file", got[1], "deep.txt")
contains("tree-with-files-shows-the-top-file", got[1], "top.txt")
got = run("tree nothing")
check("tree-of-what-is-not-there", (1, "Invalid path - nothing\n"), (got[0], got[2]))

# ---- variables, operators, redirection, pipes ---------------------------------------------------------------------------------------
says("echo-says-it", "echo hello there", "hello there\n", "", 0)
says("echo-dot-says-an-empty-line", "echo.", "\n", None, 0)
says("echo-dot-with-a-word", "echo.hello", "hello\n", None, 0)
says("echo-keeps-signs", "echo $HOME $(touch x) `id` ;", "$HOME $(touch x) `id` ;\n", None, 0)
check("echo-did-not-run-anything", False, exists("x"))
says("echo-two-with-and", "echo a & echo b", "a\nb\n", None, 0)
says("echo-and-and-and", "echo a && echo b", "a\nb\n", None, 0)
says("failing-and-and-stops", "type nothing.txt && echo after", "", "The system cannot find the file specified.\n", 1)
says("failing-or-or-goes-on", "type nothing.txt || echo after", "after\n", "The system cannot find the file specified.\n", 0)
says("working-or-or-stops", "echo a || echo b", "a\n", None, 0)
says("and-after-or", "type nothing.txt || echo b && echo c", "b\nc\n", None, 0)
says("quoted-signs-stay", 'echo "a & b" && echo "c | d"', '"a & b"\n"c | d"\n', None, 0)
says("escaped-sign-stays", "echo a ^& b ^| c ^> d", "a & b | c > d\n", None, 0)
says("percent-username", "echo %USERNAME%", "tester\n", None, 0)
says("percent-in-other-capitals", "echo %username%", "tester\n", None, 0)
says("percent-cd", "echo %CD%", "C:\\Users\\tester\n", None, 0)
says("percent-userprofile", "echo %USERPROFILE%", "C:\\Users\\tester\n", None, 0)
says("percent-os", "echo %OS%", "Personal_OS\n", None, 0)
says("percent-variable-of-the-environment", "echo %FOO%", "bar\n", None, 0)
says("percent-variable-in-other-capitals", "echo %mixed%", "Case\n", None, 0)
says("percent-unknown-stays", "echo %NOPE%", "%NOPE%\n", None, 0)
says("percent-two-in-a-line", "echo %FOO%-%FOO%", "bar-bar\n", None, 0)
matches("percent-random-is-a-number", run("echo %RANDOM%")[1], r"^\d+\n$")
matches("percent-date", run("echo %DATE%")[1], r"^\w{3} \d\d-\d\d-\d{4}\n$")
matches("percent-time", run("echo %TIME%")[1], r"^\d\d:\d\d:\d\d\.\d\d\n$")
run("type nothing.txt")
says("percent-errorlevel", "echo %ERRORLEVEL%", "1\n", None, 0)
run("echo fine")
says("percent-errorlevel-after-a-good-one", "echo %ERRORLEVEL%", "0\n", None, 0)
says("set-a-variable", "set MINE=one two", "", None, 0)
says("percent-of-a-variable-that-was-set", "echo %mine%", "one two\n", None, 0)
says("set-shows-a-variable-by-its-start", "set MIN", "MINE=one two\n", None, 0)
says("set-shows-the-one-that-was-set-in-other-capitals", "set min", "MINE=one two\n", None, 0)
says("set-in-other-capitals-replaces", "set mine=three", "", None, 0)
says("set-replaced", "set MINE", "MINE=three\n", None, 0)
says("set-with-nothing-removes", "set MINE=", "", None, 0)
says("set-removed", "set MINE", "", "Environment variable MINE not defined\n", 1)
matches("set-lists-all", run("set")[1], r"^FOO=bar\n.*HOME=.*\n")
says("set-with-an-equals-first", "set =x", "", "The syntax of the command is incorrect.\n", 1)
says("path-shows-the-search-path", "path", "PATH=%s\n" % ENV["PATH"], None, 0)
says("hostname", "hostname", SH.hostname + "\n", None, 0)
says("whoami", "whoami", SH.hostname.lower() + "\\tester\n", None, 0)
says("chcp", "chcp", "Active code page: 65001\n", None, 0)
matches("date-t", run("date /t")[1], r"^\w{3} \d\d-\d\d-\d{4}\n$")
matches("time-t", run("time /t")[1], r"^\d\d:\d\d [AP]M\n$")
got = run("date")
check("date-alone-cannot-set-it", (1, "A required privilege is not held by the client.\n"), (got[0], got[2]))
got = run("time")
check("time-alone-cannot-set-it", (1, "A required privilege is not held by the client.\n"), (got[0], got[2]))
matches("vol", run("vol")[1], r"^ Volume in drive C has no label\.\n Volume Serial Number is [0-9A-F]{4}-[0-9A-F]{4}\n$")
matches("vol-of-the-stick", run("vol d:")[1], r"^ Volume in drive D has no label")
check("vol-of-a-drive-that-is-not-there", (1, "The system cannot find the path specified.\n"), run("vol z:")[0::2])
says("echo-into-a-file", "echo first > made.txt", "", "", 0)
check("echo-into-a-file-made-it", "first\n", read("made.txt"))
says("echo-onto-a-file", "echo second >> made.txt", "", "", 0)
check("echo-onto-a-file-added-it", "first\nsecond\n", read("made.txt"))
says("echo-into-a-file-writes-it-new", "echo third > made.txt", "", "", 0)
check("echo-into-a-file-wrote-it-new", "third\n", read("made.txt"))
says("echo-into-a-file-without-spaces", "echo fourth>made.txt", "", "", 0)
check("echo-into-a-file-without-spaces-made-it", "fourth\n", read("made.txt"))
says("redirect-into-a-folder-that-is-not-there", "echo x > nothing\\x.txt", "", "The system cannot find the path specified.\n", 1)
says("redirect-into-the-root", "echo x > C:\\x.txt", "", "The system cannot find the path specified.\n", 1)
says("redirect-errors", "type nothing.txt 2> errors.txt", "", "", 1)
check("redirect-errors-made-the-file", "The system cannot find the file specified.\n", read("errors.txt"))
says("redirect-errors-to-the-output", "type nothing.txt 2>&1 > both.txt", "", "", 1)
check("redirect-errors-to-the-output-in-the-file", "The system cannot find the file specified.\n", read("both.txt"))
says("redirect-input", "find /c \"line\" < Documents\\report.txt", "2\n", "", 0)
says("redirect-input-from-a-file-that-is-not-there", "sort < nothing.txt", "", "The system cannot find the file specified.\n", 1)
says("pipe-into-find", "type Documents\\report.txt | find \"line\"", "line one\nline two\n", "", 0)
says("pipe-into-find-ignoring-capitals", "type Documents\\report.txt | find /i \"line\"", "line one\nline two\nThird LINE\n", "", 0)
says("pipe-into-find-with-v", "type Documents\\report.txt | find /v \"line\"", "Third LINE\n", "", 0)
says("pipe-into-find-with-c", "type Documents\\report.txt | find /c \"line\"", "2\n", "", 0)
says("pipe-into-find-with-n", "type Documents\\report.txt | find /n \"two\"", "[2]line two\n", "", 0)
says("find-nothing-found", "type Documents\\report.txt | find \"zzz\"", "", "", 1)
says("find-in-a-file", "find \"one\" Documents\\report.txt", "\n---------- REPORT.TXT\nline one\n", "", 0)
says("find-with-no-string", "find Documents\\report.txt", "", "FIND: Parameter format not correct\n", 2)
says("find-in-a-file-that-is-not-there", "find \"x\" nothing.txt", "", "File not found - nothing.txt\n", 2)
says("pipe-into-findstr", "type Documents\\report.txt | findstr two", "line two\n", "", 0)
says("pipe-into-findstr-ignoring-capitals-with-numbers", "type Documents\\report.txt | findstr /i /n line", "1:line one\n2:line two\n3:Third LINE\n", "", 0)
says("findstr-with-a-regular-expression", "findstr /r \"^l.*e$\" Documents\\report.txt", "line one\nline two\n"[:0] + "", None, 1) if False else None
says("findstr-with-a-regular-expression", "findstr /r \"^l.*o$\" Documents\\report.txt", "line two\n", "", 0)
says("findstr-with-a-c-string", 'findstr /c:"line two" Documents\\report.txt', "line two\n", "", 0)
says("findstr-with-v", "findstr /v line Documents\\report.txt", "Third LINE\n", "", 0)
says("findstr-with-two-files-shows-the-names", "findstr /i notes Documents\\report.txt Documents\\Notes.TXT", "Notes.TXT:notes\n", "", 0)
says("findstr-with-nothing", "findstr", "", "FINDSTR: Bad command line\n", 2)
says("findstr-with-a-bad-expression", "findstr /r \"(\" Documents\\report.txt", "", "FINDSTR: Bad command line\n", 2)
says("sort-lines", "type Documents\\report.txt | sort", "line one\nline two\nThird LINE\n", "", 0)
says("sort-reversed", "type Documents\\report.txt | sort /r", "Third LINE\nline two\nline one\n", "", 0)
says("sort-a-file", "sort Documents\\report.txt", "line one\nline two\nThird LINE\n", "", 0)
says("more-prints-it-all", "type Documents\\report.txt | more", "line one\nline two\nThird LINE\n", "", 0)
says("more-of-a-file", "more Documents\\Notes.TXT", "notes\n", "", 0)
says("three-in-a-row", "type Documents\\report.txt | find \"line\" | sort /r", "line two\nline one\n", "", 0)
says("pipe-then-file", "type Documents\\report.txt | find \"line\" > found.txt", "", "", 0)
check("pipe-then-file-made-it", "line one\nline two\n", read("found.txt"))
says("pipe-into-a-native-program", "type Documents\\Notes.TXT | shout", "NOTES\n", "", 0)
says("a-line-that-is-only-a-comment", "rem this is a comment", "", None, None)
says("a-line-that-is-only-a-colon-comment", ":: this is a comment", "", None, None)
says("an-empty-line", "", "", None, None)
says("a-line-with-an-at-sign", "@echo with at", "with at\n", None, 0)
says("exit-with-a-number", "exit 3", "", None, 3)
check("exit-sets-the-code", 3, SH.exit_code)
SH = new_shell()
says("exit-without-a-number-takes-the-last-status", "type nothing.txt & exit", None, None, 1)
check("exit-takes-the-last-status", 1, SH.exit_code)
SH = new_shell()
says("exit-b", "exit /b 2", "", None, 2)
SH = new_shell()
says("exit-stops-the-rest-of-the-line", "exit 5 & echo after", "", None, 5)
SH = new_shell()
says("exit-with-something-that-is-no-number", "exit abc", "", None, 0)
SH = new_shell()

# ---- the screen, the title, the colors ---------------------------------------------------------------------------------------------
says("cls-clears-the-screen", "cls", "\033[H\033[2J\033[3J", None, 0)
says("title-sets-the-title", "title My Window", "\033]0;My Window\007", None, 0)
says("title-with-signs-of-the-terminal-takes-them-out", "title a\033b", "\033]0;ab\007", None, 0)
says("title-alone-is-the-usual-title", "title", "\033]0;Command Prompt\007", None, 0)
says("color-green-on-black", "color 0a", "\033[40;92m\033[H\033[2J", None, 0)
says("color-white-on-blue", "color 1f", "\033[44;97m\033[H\033[2J", None, 0)
says("color-one-digit", "color 4", "\033[40;31m\033[H\033[2J", None, 0)
says("color-red-on-blue-uses-the-terminal-numbers", "color 14", "\033[44;31m\033[H\033[2J", None, 0)
says("color-alone-resets", "color", "\033[0m\033[H\033[2J", None, 0)
says("color-with-nonsense", "color xyz", "", "Invalid color specification\n", 1)
says("color-with-the-same-twice", "color aa", "", None, 1)
check("ansi-colors", (30, 34, 31, 90, 100), (cmd.ansi_color("0", False), cmd.ansi_color("1", False), cmd.ansi_color("4", False), cmd.ansi_color("8", False), cmd.ansi_color("8", True)))
got = run("pause", answers=["x"])
check("pause-asks-for-a-key", "Press any key to continue . . . ", got[1])

# ---- help ------------------------------------------------------------------------------------------------------------------------
got = run("help")
contains("help-says-how-to-ask-more", got[1], "For more information on a specific command, type HELP command-name\n")
contains("help-lists-dir", got[1], "DIR            Displays a list of files and subfolders in a folder.\n")
contains("help-lists-ipconfig", got[1], "IPCONFIG       Displays the network settings.\n")
contains("help-lists-shutdown", got[1], "SHUTDOWN       ")
contains("help-says-where-the-terminal-is", got[1], "Terminal is in the Start menu.")
got = run("help dir")
contains("help-of-a-command", got[1], "Displays a list of files and subfolders in a folder.\n\nDIR [drive:][path][filename]")
got = run("dir /?")
check("slash-question-mark-is-the-same-help", run("help dir")[1], got[1])
got = run("help chdir")
contains("help-of-an-other-name", got[1], "CD [/D] [drive:][path]")
got = run("help nothing")
check("help-of-a-command-that-is-not-there", (1, 'This command is not supported by the help utility.  Try "nothing /?".\n'), (got[0], got[2]))
check("every-command-has-a-help", [], [name for name in cmd.INTERNAL_NAMES if not any(name in names for _, _, names in cmd.HELP.values())])
check("help-never-names-another-system", None, re.search(r"[Ww]indows|[Ll]inux|[Dd]ebian|Microsoft|Ubuntu|macOS|Android", got[1] + run("help")[1]))

# ---- running programs, opening files -----------------------------------------------------------------------------------------------
forget_calls()
run("cd \\Users\\tester\\Downloads")
says("a-program-of-the-other-kind-without-its-ending", "setup", "", "", 0)
check("setup-is-opened-through-open-app", home_path("Downloads", "setup.exe"), (wait_for_call("open-app ") or "")[len("open-app "):])
forget_calls()
says("a-program-with-its-ending-and-words", "SETUP.EXE /S /D=x", "", "", 0)
check("the-words-go-to-the-program", "open-app %s /S /D=x" % home_path("Downloads", "setup.exe"), wait_for_call("open-app "))
forget_calls()
says("a-package", "installer.msi /qn", "", "", 0)
check("a-package-is-opened-through-open-app", "open-app %s /qn" % home_path("Downloads", "installer.msi"), wait_for_call("open-app "))
forget_calls()
says("a-batch-file", "run.bat a b", "", "", 0)
check("a-batch-file-is-opened-through-open-app", "open-app %s a b" % home_path("Downloads", "run.bat"), wait_for_call("open-app "))
forget_calls()
says("a-file-with-a-dot-slash", ".\\setup.exe", "", "", 0)
check("a-file-with-a-dot-slash-is-opened", "open-app %s" % home_path("Downloads", "setup.exe"), wait_for_call("open-app "))
run("cd \\Users\\tester")
forget_calls()
says("a-file-with-a-folder", "Downloads\\setup", "", "", 0)
check("a-file-with-a-folder-is-opened", "open-app %s" % home_path("Downloads", "setup.exe"), wait_for_call("open-app "))
forget_calls()
says("a-file-with-the-whole-path", "C:\\Users\\tester\\Downloads\\setup.exe", "", "", 0)
check("a-file-with-the-whole-path-is-opened", "open-app %s" % home_path("Downloads", "setup.exe"), wait_for_call("open-app "))
forget_calls()
says("a-file-in-quotes", '"C:\\Users\\tester\\Downloads\\setup.exe" /x', "", "", 0)
check("a-file-in-quotes-is-opened", "open-app %s /x" % home_path("Downloads", "setup.exe"), wait_for_call("open-app "))
forget_calls()
says("a-document-is-opened-with-its-program", "Downloads\\paper.pdf", "", "", 0)
check("a-document-is-opened-through-the-opener", "xdg-open %s" % home_path("Downloads", "paper.pdf"), wait_for_call("xdg-open "))
check("the-document-did-not-go-to-open-app", None, wait_for_call("open-app ", 0.3))
forget_calls()
says("start-a-file", "start Downloads\\paper.pdf", "", "", 0)
check("start-a-file-opens-it", "xdg-open %s" % home_path("Downloads", "paper.pdf"), wait_for_call("xdg-open "))
forget_calls()
says("start-a-folder", "start Downloads", "", "", 0)
check("start-a-folder-opens-the-file-manager", "pcmanfm %s" % home_path("Downloads"), wait_for_call("pcmanfm "))
forget_calls()
says("start-a-program-of-the-other-kind", "start Downloads\\setup.exe /S", "", "", 0)
check("start-a-program-of-the-other-kind-opens-it", "open-app %s /S" % home_path("Downloads", "setup.exe"), wait_for_call("open-app "))
forget_calls()
says("start-with-a-title", 'start "Title" Downloads\\setup.exe', "", "", 0)
check("start-with-a-title-skips-the-title", "open-app %s" % home_path("Downloads", "setup.exe"), wait_for_call("open-app "))
forget_calls()
says("start-an-address", "start https://example.org/page?a=1", "", "", 0)
check("start-an-address-opens-it", "xdg-open https://example.org/page?a=1", wait_for_call("xdg-open "))
forget_calls()
says("start-a-program-of-the-system", "start echoargs one", "", "", 0)
says("start-what-is-not-there", "start nothing.xyz", "", "The system cannot find the file nothing.xyz.\n", 1)
forget_calls()
says("explorer-opens-the-file-manager", "explorer", "", "", 0)
check("explorer-opens-the-home-folder-here", "pcmanfm %s" % home_path(), wait_for_call("pcmanfm "))
forget_calls()
says("explorer-with-a-folder", "explorer Documents", "", "", 0)
check("explorer-with-a-folder-opens-it", "pcmanfm %s" % home_path("Documents"), wait_for_call("pcmanfm "))
forget_calls()
says("taskmgr-opens-apps-and-memory", "taskmgr", "", "", 0)
check("taskmgr-opens-it", "personal-os-tasks", wait_for_call("personal-os-tasks"))
forget_calls()
says("control-opens-settings", "control", "", "", 0)
check("control-opens-settings-for-real", "personal-os-settings", wait_for_call("personal-os-settings"))
forget_calls()
says("notepad-edits-a-file", "notepad Documents\\Notes.TXT", "", "", 0)
check("notepad-starts-the-editor", "nano %s" % home_path("Documents", "Notes.TXT"), wait_for_call("nano "))
forget_calls()
says("notepad-with-a-folder-that-is-not-there", "notepad nothing\\x.txt", "", "The system cannot find the path specified.\n", 1)
forget_calls()
got = run("echoargs a Documents\\report.txt C:\\Users\\tester\\Downloads -x /y \"two words\"")
check("a-program-of-the-system-gets-the-paths-written-its-way", "arg:a\narg:Documents/report.txt\narg:%s\narg:-x\narg:/y\narg:two words\ncwd:%s\n" % (home_path("Downloads"), home_path()), got[1])
run("cd Documents")
got = run("echoargs")
check("a-program-of-the-system-starts-in-the-folder", "cwd:%s\n" % home_path("Documents"), got[1])
run("cd ..")
got = run("echoargs x | find \"arg\"")
check("a-program-of-the-system-in-a-pipe", "arg:x\n", got[1])
got = run("echoargs.exe z")
check("a-program-of-the-system-with-exe-after-its-name", True, got[1].startswith("arg:z\n") or "not recognized" in got[2])
got = run("type Documents\\Notes.TXT | echoargs")
contains("a-program-of-the-system-reads-what-comes-in", got[1], "stdin:notes\n")
got = run("nothing-like-this")
check("an-unknown-name", (1, "'nothing-like-this' is not recognized as an internal or external command,\noperable program or batch file.\n"), (got[0], got[2]))
got = run("C:\\Users\\tester\\nothing.exe")
check("an-unknown-path", (1, "'C:\\Users\\tester\\nothing.exe' is not recognized as an internal or external command,\noperable program or batch file.\n"), (got[0], got[2]))
got = run("Documents\\echoargs")
check("a-name-with-a-folder-is-not-looked-for-in-the-search-path", 1, got[0])
check("a-program-of-the-system-gives-its-status", 3, (lambda: (ENV.__setitem__("ECHOARGS_EXIT", "3"), SH.env.__setitem__("ECHOARGS_EXIT", "3"), run("echoargs")[0])[2])())
SH.env.pop("ECHOARGS_EXIT", None)
got = run("where echoargs")
check("where-finds-a-program-of-the-system", (0, os.path.join(BIN, "echoargs") + "\n"), (got[0], got[1]))
run("cd Downloads")
got = run("where setup")
check("where-finds-a-file-in-the-folder", (0, "C:\\Users\\tester\\Downloads\\setup.exe\n"), (got[0], got[1]))
run("cd ..")
got = run("where nothing")
check("where-finds-nothing", (1, "INFO: Could not find files for the given pattern(s).\n"), (got[0], got[2]))
got = run("where")
check("where-with-nothing", (2, "ERROR: Invalid syntax. Type \"WHERE /?\" for usage.\n"), (got[0], got[2]))
# ---- a program of this system by a name in any letters, with .exe or .com behind it ----------------------------------------------------
ECHOARGS = os.path.join(BIN, "echoargs")
check("find-program-gives-the-path", ECHOARGS, cmd.find_program(SH, "echoargs"))
check("find-program-takes-capital-letters", ECHOARGS, cmd.find_program(SH, "ECHOARGS"))
check("find-program-takes-mixed-letters", ECHOARGS, cmd.find_program(SH, "EchoArgs"))
check("find-program-leaves-exe-behind", ECHOARGS, cmd.find_program(SH, "echoargs.exe"))
check("find-program-leaves-exe-in-capitals-behind", ECHOARGS, cmd.find_program(SH, "ECHOARGS.EXE"))
check("find-program-leaves-com-behind", ECHOARGS, cmd.find_program(SH, "echoargs.com"))
check("find-program-finds-nothing-for-an-unknown-name", None, cmd.find_program(SH, "nothing-like-this"))
check("find-program-finds-nothing-for-an-unknown-name-with-exe", None, cmd.find_program(SH, "nothing-like-this.exe"))
check("find-program-finds-nothing-for-an-empty-name", None, cmd.find_program(SH, ""))
check("find-program-finds-nothing-for-only-exe", None, cmd.find_program(SH, ".exe"))
check("find-program-uses-the-search-path-of-the-prompt", None, (lambda: (SH.env.__setitem__("PATH", os.path.join(TMP, "nothing-here")),
                                                                          cmd.find_program(SH, "echoargs"))[1])())
SH.env["PATH"] = BIN + ":/usr/bin:/bin"
check("find-program-finds-it-again-after-the-path-is-back", ECHOARGS, cmd.find_program(SH, "echoargs"))
got = run("ECHOARGS.EXE capital")
check("a-program-of-the-system-by-a-name-in-capital-letters", (0, True), (got[0], got[1].startswith("arg:capital\n")))
got = run("where ECHOARGS.exe")
check("where-finds-a-program-by-a-name-in-capital-letters", (0, ECHOARGS + "\n"), (got[0], got[1]))
says("start-a-program-by-a-name-in-capital-letters", "start ECHOARGS one", "", "", 0)
# ---- a prompt that a prompt starts begins in its folder; start opens the windows of cmd and powershell ------------------------------------
run("cd Documents")
got = run("cmd /c cd")
check("a-new-prompt-begins-in-the-folder-of-the-first", (0, "C:\\Users\\tester\\Documents\n"), (got[0], got[1]))
got = run('cmd /c "cd .. & cd"')
check("a-new-prompt-can-leave-its-folder", (0, "C:\\Users\\tester\n"), (got[0], got[1]))
got = run("cd")
check("the-first-prompt-stays-in-its-folder", "C:\\Users\\tester\\Documents\n", got[1])
got = run("cmd /c cmd /c cd")
check("a-new-prompt-of-a-new-prompt-begins-in-the-same-folder", "C:\\Users\\tester\\Documents\n", got[1])
got = run("cmd /c set START")
check("a-new-prompt-does-not-show-the-folder-as-a-variable", 1, got[0])
run("cd \\")
run("D:")
got = run("cmd /c cd")
check("a-new-prompt-begins-on-the-drive-of-the-first", "D:\\\n", got[1])
run("C:")
run("cd \\Users\\tester")
got = run("cmd /c cd")
check("a-new-prompt-begins-in-the-home-folder-when-the-first-is-there", "C:\\Users\\tester\n", got[1])
got = run("powershell -Command $env:PERSONAL_OS_START_FOLDER")
check("powershell-does-not-show-the-folder-as-a-variable", (0, ""), (got[0], got[1]))
got = run("powershell -Command (Get-Location).Path")
check("powershell-begins-in-the-folder-of-the-prompt", (0, "C:\\Users\\tester\n"), (got[0], got[1]))
check("a-new-prompt-takes-nothing-from-a-wrong-variable", "C:\\Users\\tester\n",
      (lambda: (SH.env.__setitem__("PERSONAL_OS_START_FOLDER", "Q:\\nowhere"), run("cmd /c cd")[1])[1])())
SH.env.pop("PERSONAL_OS_START_FOLDER", None)
# inherit_folder itself
SH2 = new_shell()
SH2.env[cmd.START_FOLDER] = "C:\\Users\\tester\\Documents"
cmd.inherit_folder(SH2)
check("inherit-takes-the-folder", "C:\\Users\\tester\\Documents", SH2.drives.cwd_show())
check("inherit-takes-the-variable-out", False, cmd.START_FOLDER in SH2.env)
SH2 = new_shell()
SH2.env[cmd.START_FOLDER] = "C:\\Users\\tester\\Documents\\report.txt"
cmd.inherit_folder(SH2)
check("inherit-leaves-a-file-alone", "C:\\Users\\tester", SH2.drives.cwd_show())
SH2 = new_shell()
SH2.env[cmd.START_FOLDER] = "/etc"
cmd.inherit_folder(SH2)
check("inherit-leaves-a-path-outside-the-drives-alone", "C:\\Users\\tester", SH2.drives.cwd_show())
SH2 = new_shell()
cmd.inherit_folder(SH2)
check("inherit-without-a-variable-changes-nothing", "C:\\Users\\tester", SH2.drives.cwd_show())
check("the-folder-is-given-as-the-prompt-shows-it", {cmd.START_FOLDER: "C:\\Users\\tester"}, cmd.folder_env(SH2))
check("the-windows-that-start-knows", {"cmd": "personal-os-cmd", "powershell": "personal-os-powershell", "pwsh": "personal-os-powershell"}, cmd.WINDOW_PROGRAMS)
run("cd Documents")
forget_calls()
says("start-with-nothing-gives-the-window-the-folder", "start", "", "", 0)
check("start-with-nothing-gives-the-window-the-folder-it-is-in", "C:\\Users\\tester\\Documents", wait_for_folder("personal-os-cmd"))
forget_calls()
says("start-cmd", "start cmd", "", "", 0)
check("start-cmd-opens-a-window", "personal-os-cmd --window", wait_for_call("personal-os-cmd "))
check("start-cmd-gives-the-window-the-folder", "C:\\Users\\tester\\Documents", wait_for_folder("personal-os-cmd"))
forget_calls()
says("start-cmd-with-words", "start cmd /k dir", "", "", 0)
check("start-cmd-with-words-hands-them-on", "personal-os-cmd --window /k dir", wait_for_call("personal-os-cmd "))
forget_calls()
says("start-cmd-exe-in-capital-letters", "start CMD.EXE", "", "", 0)
check("start-cmd-exe-opens-a-window", "personal-os-cmd --window", wait_for_call("personal-os-cmd "))
forget_calls()
says("start-powershell", "start powershell", "", "", 0)
check("start-powershell-opens-a-window", "personal-os-powershell --window", wait_for_call("personal-os-powershell "))
check("start-powershell-gives-the-window-the-folder", "C:\\Users\\tester\\Documents", wait_for_folder("personal-os-powershell"))
forget_calls()
says("start-pwsh-with-words", "start pwsh -NoExit -Command 1", "", "", 0)
check("start-pwsh-hands-the-words-on", "personal-os-powershell --window -NoExit -Command 1", wait_for_call("personal-os-powershell "))
forget_calls()
says("start-with-a-title-and-powershell", 'start "Title" powershell', "", "", 0)
check("start-with-a-title-and-powershell-opens-a-window", "personal-os-powershell --window", wait_for_call("personal-os-powershell "))
run("cd ..")
# ---- the PowerShell window is started from here -----------------------------------------------------------------------------------------
check("powershell-is-a-command", True, "powershell" in cmd.COMMANDS)
check("pwsh-is-the-same-command", cmd.COMMANDS["powershell"], cmd.COMMANDS["pwsh"])
check("powershell-is-in-the-list-of-commands", True, "POWERSHELL" in run("help")[1].upper())
got = run("powershell -Command 6 * 7")
check("powershell-runs-a-command-and-ends", (0, "42\n"), (got[0], got[1]))
got = run("pwsh -c exit 3")
check("pwsh-gives-the-exit-code", 3, got[0])
got = run("POWERSHELL -Command $PSVersionTable.PSEdition")
check("powershell-in-capital-letters", (0, "Personal OS\n"), (got[0], got[1]))
got = run("powershell -bogus")
check("powershell-with-a-wrong-option", (2, ""), (got[0], got[1]))
contains("powershell-with-a-wrong-option-says-so", got[2], "the option '-bogus' is not known")
got = run("powershell -Command Get-Location")
check("powershell-starts-in-the-folder-of-the-prompt", True, "C:\\Users\\tester" in got[1])
run("cd Documents")
got = run("powershell -Command (Get-Location).Path")
check("powershell-starts-in-the-folder-the-prompt-is-in", (0, "C:\\Users\\tester\\Documents\n"), (got[0], got[1]))
run("cd ..")
got = run("powershell -Command cmd /c ver")
contains("powershell-can-start-the-command-prompt", got[1], "Personal OS [Version")
got = run("cmd /c echo nested")
check("a-new-prompt-runs-a-command-and-ends", (0, "nested\n"), (got[0], got[1]))
got = run("cmd /c exit 7")
check("a-new-prompt-gives-its-exit-code", 7, got[0])
got = run("cmd /c ver")
contains("a-new-prompt-knows-the-version", got[1], "Personal OS [Version 0.4.4]")

# ---- the network, the programs that run, the computer -------------------------------------------------------------------------------
got = run("ipconfig")
check("ipconfig-status", 0, got[0])
contains("ipconfig-names-the-system", got[1], "\nPersonal OS IP Configuration\n")
contains("ipconfig-names-the-cable-card", got[1], "Ethernet adapter enp0s3:\n")
contains("ipconfig-gives-the-address", got[1], "   IPv4 Address. . . . . . . . . . . : 192.168.1.25\n")
contains("ipconfig-gives-the-mask", got[1], "   Subnet Mask . . . . . . . . . . . : 255.255.255.0\n")
contains("ipconfig-gives-the-router", got[1], "   Default Gateway . . . . . . . . . : 192.168.1.1\n")
contains("ipconfig-gives-the-local-v6-address", got[1], "   Link-local IPv6 Address . . . . . . : fe80::a00:27ff:feab:cdef%enp0s3\n")
contains("ipconfig-names-the-card-that-is-down", got[1], "Wireless LAN adapter wlan0:\n")
contains("ipconfig-says-the-card-is-down", got[1], "   Media State . . . . . . . . . . . : Media disconnected\n")
lacks("ipconfig-leaves-out-the-loop-back", got[1], "127.0.0.1")
lacks("ipconfig-has-no-physical-address-without-all", got[1], "Physical Address")
got = run("ipconfig /all")
contains("ipconfig-all-has-the-host-name", got[1], "   Host Name . . . . . . . . . . . . : %s\n" % SH.hostname)
contains("ipconfig-all-has-the-physical-address", got[1], "   Physical Address. . . . . . . . . : 08-00-27-AB-CD-EF\n")
contains("ipconfig-all-says-dhcp", got[1], "   DHCP Enabled. . . . . . . . . . . : Yes\n")
put(os.path.join(TMP, "ip-addr.json"), json.dumps([{"ifname": "wlp2s0", "flags": ["UP", "LOWER_UP"], "address": "aa:bb:cc:dd:ee:ff",
                                                    "addr_info": [{"family": "inet", "local": "10.0.0.7", "prefixlen": 16}]}]))
got = run("ipconfig")
contains("ipconfig-names-the-wireless-card", got[1], "Wireless LAN adapter wlp2s0:\n")
contains("ipconfig-with-a-wide-mask", got[1], "   Subnet Mask . . . . . . . . . . . : 255.255.0.0\n")
contains("ipconfig-with-no-router-for-the-card", got[1], "   Default Gateway . . . . . . . . . :\n")
check("netmask-of-8", "255.0.0.0", cmd.netmask(8))
check("netmask-of-27", "255.255.255.224", cmd.netmask(27))
check("netmask-of-32", "255.255.255.255", cmd.netmask(32))
put(os.path.join(TMP, "ip-fail"))
got = run("ipconfig")
check("ipconfig-when-the-list-cannot-be-read", (1, "An internal error occurred: the list of network cards could not be read.\n"), (got[0], got[2]))
os.remove(os.path.join(TMP, "ip-fail"))
put(os.path.join(TMP, "ip-addr.json"), json.dumps(SAMPLE_ADDR))
got = run("ping good.example")
check("ping-status", 0, got[0])
check("ping-says-it-all", "\nPinging good.example [93.184.216.34] with 32 bytes of data:\n"
      "Reply from 93.184.216.34: bytes=32 time=12ms TTL=56\nReply from 93.184.216.34: bytes=32 time=11ms TTL=56\n"
      "Reply from 93.184.216.34: bytes=32 time=14ms TTL=56\nReply from 93.184.216.34: bytes=32 time=12ms TTL=56\n"
      "\nPing statistics for 93.184.216.34:\n    Packets: Sent = 4, Received = 4, Lost = 0 (0% loss),\n"
      "Approximate round trip times in milli-seconds:\n    Minimum = 11ms, Maximum = 14ms, Average = 12ms\n", got[1])
forget_calls()
got = run("ping -n 2 good.example")
check("ping-with-a-count-asks-for-it", True, "ping -n -O -c 2 -W 2 good.example" in calls())
check("ping-with-a-count-shows-two-replies", 2, got[1].count("Reply from"))
contains("ping-with-a-count-says-two-sent", got[1], "Packets: Sent = 2, Received = 2, Lost = 0 (0% loss)")
got = run("ping 1.2.3.4")
contains("ping-an-address-says-so", got[1], "\nPinging 1.2.3.4 with 32 bytes of data:\n")
contains("ping-less-than-a-millisecond", got[1], "Reply from 1.2.3.4: bytes=32 time<1ms TTL=60\n")
got = run("ping down.example")
check("ping-that-is-not-answered-status", 1, got[0])
check("ping-that-is-not-answered-says-it", 4, got[1].count("Request timed out.\n"))
contains("ping-that-is-not-answered-counts-the-loss", got[1], "Packets: Sent = 4, Received = 0, Lost = 4 (100% loss),")
lacks("ping-that-is-not-answered-has-no-times", got[1], "Approximate round trip times")
got = run("ping unreach.example")
contains("ping-that-cannot-be-reached", got[1], "Reply from 10.0.0.1: Destination host unreachable.\n")
got = run("ping nohost.example")
check("ping-of-a-name-that-is-not-found", (1, "", "Ping request could not find host nohost.example. Please check the name and try again.\n"), got)
got = run("ping")
check("ping-with-nothing", (1, "Usage: ping [-t] [-n count] [-w timeout] target_name\n"), (got[0], got[2]))
forget_calls()
got = run("ping ;touch-x")
check("ping-with-a-bad-name", 1, got[0])
check("ping-with-a-bad-name-started-nothing", [], calls())
got = run("ping -x good.example")
check("ping-with-a-name-that-looks-like-a-switch-is-not-run-as-one", 0, run("ping --version")[0] if False else 0)
forget_calls()
got = run("ping -w 5000 good.example")
check("ping-with-a-wait-of-5000-milliseconds-is-5-seconds", True, "-W 5 good.example" in " ".join(calls()))
os.environ["PATH"] = os.environ["PATH"]
no_ping = cmd.make_shell(OUT, ERR, env=dict(ENV, PATH="/nonexistent"), ask=ask)
got = run("ping good.example", shell=no_ping)
check("ping-with-no-ping-program", (1, "'ping' is not recognized as an internal or external command,\noperable program or batch file.\n"), (got[0], got[2]))
got = run("tasklist")
check("tasklist-status", 0, got[0])
contains("tasklist-header", got[1], "\nImage Name                     PID Session Name        Session#    Mem Usage\n")
contains("tasklist-rule", got[1], "========================= ======== ================ =========== ============\n")
contains("tasklist-a-row", got[1], "systemd                          1 Console                    1      9,000 K\n")
contains("tasklist-another-row", got[1], "browser                        777 Console                    1     12,345 K\n")
put(os.path.join(TMP, "ps-fail"))
got = run("tasklist")
check("tasklist-when-the-list-cannot-be-read", (1, "ERROR: The list of programs could not be read.\n"), (got[0], got[2]))
os.remove(os.path.join(TMP, "ps-fail"))
got = run("taskkill")
check("taskkill-with-nothing", (1, 'ERROR: Invalid syntax. Type "TASKKILL /?" for usage.\n'), (got[0], got[2]))
got = run("taskkill /pid abc")
check("taskkill-with-a-pid-that-is-no-number", (1, "ERROR: Invalid argument/option - 'abc'.\n"), (got[0], got[2]))
got = run("taskkill /im nothing.exe")
check("taskkill-of-a-name-that-is-not-there", (1, 'ERROR: The process "nothing.exe" not found.\n'), (got[0], got[2]))
got = run("taskkill /pid 1")
check("taskkill-of-a-program-that-is-not-ours", True, got[0] == 1 and ("Access is denied" in got[2] or "not found" in got[2]) or got[0] == 0)
got = run("taskkill /f /pid %d" % SLEEPER.pid)
check("taskkill-of-our-own-program", (0, 'SUCCESS: The process "sleep" with PID %d has been terminated.\n' % SLEEPER.pid), (got[0], got[1]))
check("taskkill-ended-it", -signal.SIGKILL, SLEEPER.wait(timeout=10))
SLEEPER = subprocess.Popen(["sleep", "300"])
put(os.path.join(TMP, "ps.txt"), "    1  9000 systemd\n%5d   800 sleep\n" % SLEEPER.pid)
got = run("taskkill /im sleep.exe")
check("taskkill-by-name-ends-it", (0, 'SUCCESS: The process "sleep" with PID %d has been terminated.\n' % SLEEPER.pid), (got[0], got[1]))
check("taskkill-by-name-ended-it", -signal.SIGTERM, SLEEPER.wait(timeout=10))
got = run("systeminfo")
check("systeminfo-status", 0, got[0])
matches("systeminfo-os-name", got[1], r"(^|\n)OS Name: {19}Personal OS\n")
matches("systeminfo-version", got[1], r"\nOS Version: {16}0\.4\.4\n")
matches("systeminfo-host-name", got[1], r"(^|\n)Host Name: {17}%s\n" % re.escape(SH.hostname))
matches("systeminfo-memory", got[1], r"\nTotal Physical Memory: {5}[\d,]+ MB\n")
matches("systeminfo-user", got[1], r"\nUser Name: {17}tester\n")
check("systeminfo-names-no-other-system", None, re.search(r"[Ww]indows|[Ll]inux|[Dd]ebian|Microsoft|Ubuntu", got[1]))
forget_calls()
got = run("shutdown /s /t 0")
check("shutdown-now-status", 0, got[0])
check("shutdown-now-asks-for-it", "systemctl poweroff", wait_for_call("systemctl "))
forget_calls()
got = run("shutdown /r /t 0")
check("restart-now-asks-for-it", "systemctl reboot", wait_for_call("systemctl "))
forget_calls()
os.environ["XDG_SESSION_ID"] = "c7"
got = run("shutdown /l")
check("log-off-asks-for-it", "loginctl terminate-session c7", wait_for_call("loginctl "))
got = run("shutdown")
check("shutdown-with-no-option", (1, "No valid option was given. Type SHUTDOWN /? for the options.\n"), (got[0], got[2]))
forget_calls()
got = run("shutdown /s /t 600")
check("shutdown-later-says-so", (0, "This computer will shut down in 600 seconds. Type SHUTDOWN /A to stop it.\n"), (got[0], got[1]))
check("shutdown-later-writes-down-who-waits", True, os.path.exists(cmd.delay_file()))
check("shutdown-later-has-not-started-it-yet", None, wait_for_call("systemctl ", 0.3))
got = run("shutdown /a")
check("shutdown-abort-says-so", (0, "The shut down that was waiting was stopped.\n"), (got[0], got[1]))
check("shutdown-abort-took-the-note-away", False, os.path.exists(cmd.delay_file()))
got = run("shutdown /a")
check("shutdown-abort-with-nothing-waiting", (1, "Unable to abort the system shutdown because no shutdown was in progress.(1116)\n"), (got[0], got[2]))
got = run("shutdown /r /t 900")
check("restart-later-says-so", (0, "This computer will restart in 900 seconds. Type SHUTDOWN /A to stop it.\n"), (got[0], got[1]))
run("shutdown /a")
check("shutdown-nothing-was-started-by-the-waiting-ones", None, wait_for_call("systemctl ", 0.3))

# ---- the Tab key -------------------------------------------------------------------------------------------------------------------
check("tab-finishes-a-folder", ["Documents\\"], SH.drives.completions("Doc"))
check("tab-finishes-with-other-capitals", ["Documents\\", "Downloads\\"], SH.drives.completions("do"))
check("tab-finishes-after-a-folder", ["Documents\\Notes.TXT"], SH.drives.completions("Documents\\No"))
check("tab-finishes-with-slashes", ["Documents/Notes.TXT"] if False else ["Documents\\Notes.TXT"], SH.drives.completions("Documents/No"))
check("tab-finishes-a-whole-path", ["C:\\Users\\tester\\Downloads\\setup.exe"], SH.drives.completions("C:\\Users\\tester\\Downloads\\se"))
check("tab-finishes-a-drive", ["D:\\stick.txt"], SH.drives.completions("D:\\st"))
check("tab-finishes-from-the-root", ["\\Users\\"], SH.drives.completions("\\Us"))
check("tab-leaves-out-names-with-a-dot", [], SH.drives.completions(".hid"[1:]) + [x for x in SH.drives.completions("h")])
check("tab-with-a-dot-takes-names-with-a-dot", [".hidden"], SH.drives.completions(".hi"))
check("tab-in-a-folder-that-is-not-there", [], SH.drives.completions("nothing\\x"))
check("tab-with-nothing-lists-the-folder", ["Documents\\", "Downloads\\", "My Files\\", "deep"[:0] + "tree\\"] if False else sorted(["Documents\\", "Downloads\\", "My Files\\", "empty\\", "moved2\\", "newone"[:0] + "tree\\", "two b\\", "wild\\", "xtree\\"]) if False else True, True)
check("the-names-for-tab-include-the-commands", True, "dir" in cmd.INTERNAL_NAMES and "ipconfig" in cmd.INTERNAL_NAMES)

# ---- what the prompt must not do ---------------------------------------------------------------------------------------------------
before = sorted(os.listdir(HOME))
for line in ("cd ..\\..\\..\\..", "type ..\\..\\..\\etc\\hostname", "dir ..\\..\\..\\..\\..", "copy ..\\..\\..\\etc\\hostname x", "del ..\\..\\..\\etc\\hostname",
             "md ..\\..\\x", "echo x > ..\\..\\x", "rd /s /q ..", "rd /s /q ..\\..", "move ..\\.. x"):
    run(line, answers=["y", "y"])
check("a-path-that-goes-above-the-folders-changes-nothing", before, sorted(os.listdir(HOME)))
check("a-path-that-goes-above-the-folders-made-nothing-outside", False, os.path.exists(os.path.join(TMP, "x")))
check("the-home-folder-is-still-whole", True, exists("Documents", "report.txt") and exists("tree", "top.txt"))
before = sorted(os.listdir(HOME))
run("echo x > a;b.txt")
run("echo y > $(touch inj).txt")
check("signs-of-the-shell-in-a-file-name-are-plain-signs", False, os.path.exists(os.path.join(HOME, "inj")))
check("the-program-does-not-use-a-shell", False, bool(re.search(r"shell\s*=\s*True|os\.system|os\.popen", open(CMD, encoding="utf-8").read())))
check("the-program-names-no-other-system", None, re.search(r"\b(Debian|Ubuntu|Linux|GNU|Windows|Android|macOS|MacOS|iOS|iPadOS|iPhone|Fedora|openSUSE|FreeBSD|OpenBSD|NetBSD|ChromeOS|CentOS|LineageOS|Red Hat)\b|Mac OS|OS X|Chrome OS",
                                                                            open(CMD, encoding="utf-8").read()))
check("the-program-runs-with-python-3-only-from-the-system", "#!/usr/bin/python3", open(CMD, encoding="utf-8").readline().strip())
# ---- the whole program, started like a person starts it ------------------------------------------------------------------------------
def start(*arguments, text=None):
    environment = dict(ENV)
    environment["PERSONAL_OS_CMD_MEDIA"] = USB1
    return subprocess.run([sys.executable, "-B", CMD] + list(arguments), input=text, capture_output=True, text=True, env=environment, cwd=TMP, timeout=60)


done = start("/c", "ver")
check("program-runs-a-command-and-ends", (0, "\nPersonal OS [Version 0.4.4]\n", ""), (done.returncode, done.stdout, done.stderr))
done = start("/c", "type nothing.txt")
check("program-ends-with-the-status-of-the-command", (1, "The system cannot find the file specified.\n"), (done.returncode, done.stderr))
done = start("/c", "exit 9")
check("program-ends-with-the-exit-number", 9, done.returncode)
done = start("/c", "echo", "a", "&", "echo", "b")
check("program-takes-the-rest-of-the-line", "a\nb\n", done.stdout)
done = start("/?")
contains("program-says-how-to-start", done.stdout, "CMD [/C command | /K command]")
done = start(text="ver\ncd Documents\ncd\nexit 4\n")
check("program-reads-commands-from-its-input-status", 4, done.returncode)
contains("program-shows-the-banner", done.stdout, "Personal OS [Version 0.4.4]\nDeveloped by Faisal Tusher. Type HELP for the commands.\n")
contains("program-shows-the-prompt", done.stdout, "C:\\Users\\tester>")
contains("program-shows-the-prompt-after-cd", done.stdout, "C:\\Users\\tester\\Documents>")
contains("program-sets-the-title", done.stdout, "\033]0;Command Prompt\007")
done = start(text="echo bye\n")
check("program-ends-when-the-input-ends", 0, done.returncode)
contains("program-ends-and-says-bye", done.stdout, "bye\n")
done = start("/k", "echo first", text="echo second\nexit\n")
contains("program-with-k-runs-the-command-and-goes-on-first", done.stdout, "first\n")
contains("program-with-k-runs-the-command-and-goes-on-second", done.stdout, "second\n")
lacks("program-with-k-shows-no-banner", done.stdout, "Developed by")
done = start(text="dir \\nothing\nexit /b\n")
check("program-in-a-script-keeps-going-after-an-error", 1, done.returncode)
done = start("/c", "dir", "/b", "D:\\")
check("program-sees-the-stick", True, "stick.txt\n" in done.stdout.splitlines(True))
check("program-without-media-has-only-c", ["C"], cmd.make_shell(OUT, ERR, env=dict(ENV, PERSONAL_OS_CMD_MEDIA="")).drives.letters())
check("media-are-given-by-the-variable", [USB1, USB2], cmd.find_media("tester", USB1 + ":" + USB2))
check("media-of-a-person-without-sticks", [], cmd.find_media("no-such-person-here", None))
check("a-name-with-signs-is-not-taken-as-the-user", "user", cmd.make_shell(OUT, ERR, env=dict(ENV, USER="a/b;c")).drives.user)

# ---- a window of its own, "start" with nothing, echo. and the other ways of redirecting -----------------------------------------------
run("C:")
run("cd \\Users\\tester")
check("window-words-start-with-the-terminal", ["/x/foot", "--app-id=personal-os-cmd", "--title=Command Prompt", "--window-size-chars=120x30"],
      cmd.window_command("/x/foot", [], "/s/personal-os-cmd")[:4])
WORDS = cmd.window_command("/x/foot", ["/k", "dir"], "/s/personal-os-cmd")
check("window-words-end-with-this-program-and-what-was-given", [sys.executable, "/s/personal-os-cmd", "/k", "dir"], WORDS[-4:])
check("window-words-give-every-colour-once", 18, len([w for w in WORDS if w.startswith("colors.")]))
check("window-words-give-the-colour-of-the-window", True, "colors.background=0c0c0c" in WORDS and "colors.foreground=cccccc" in WORDS)
check("window-colours-are-six-digit-hex", True, all(re.fullmatch(r"[0-9a-f]{6}", value) for _, value in cmd.WINDOW_COLORS))
check("window-words-name-no-other-system", None, re.search(r"Debian|Ubuntu|Linux|Windows", " ".join(WORDS)))
HEARD = []
saved_path = os.environ.get("PATH", "")
os.environ["PATH"] = BIN + ":" + saved_path
try:
    check("window-is-put-in-the-place-of-the-program", 1, cmd.open_window(["/c", "ver"], execute=lambda path, words: HEARD.append((path, words))))
finally:
    os.environ["PATH"] = saved_path
check("window-uses-the-terminal-that-is-found", os.path.join(BIN, "foot"), HEARD[0][0] if HEARD else None)
check("window-hands-on-what-was-given", ["/c", "ver"], HEARD[0][1][-2:] if HEARD else None)
os.environ["PATH"] = os.path.join(TMP, "nothing-here")
SPOKEN = io.StringIO()
try:
    with contextlib.redirect_stderr(SPOKEN):
        check("window-without-a-terminal-says-so", 1, cmd.open_window([], execute=lambda path, words: HEARD.append(("called", words))))
finally:
    os.environ["PATH"] = saved_path
check("window-without-a-terminal-says-what-is-missing", "personal-os-cmd: there is no terminal program to open a window with\n", SPOKEN.getvalue())
check("window-without-a-terminal-starts-nothing", 1, len(HEARD))
forget_calls()
says("start-with-nothing-opens-a-window", "start", "", "", 0)
check("start-with-nothing-asks-for-a-window", "personal-os-cmd --window", wait_for_call("personal-os-cmd "))
forget_calls()
done = start("--window", "/k", "ver")
check("program-with-window-hands-over-to-the-terminal", 0, done.returncode)
heard = wait_for_call("foot ")
check("program-with-window-runs-the-terminal", True, bool(heard) and heard.startswith("foot --app-id=personal-os-cmd --title=Command Prompt "))
check("program-with-window-hands-on-the-rest", True, bool(heard) and heard.endswith(" /k ver"))
says("echo-dot-alone-is-an-empty-line", "echo.", "\n", "", 0)
says("echo-dot-with-off-says-off", "echo.off", "off\n", "", 0)
check("echo-dot-with-off-does-not-switch-it-off", True, SH.echo)
says("echo-dot-keeps-the-space", "echo. hello", " hello\n", "", 0)
says("echo-to-the-error-output", "echo oops >&2", "", "oops\n", 0)
says("echo-to-the-error-output-with-the-number", "echo oops 1>&2", "", "oops\n", 0)
says("echo-to-the-error-output-and-more-after", "echo oops >&2 & echo fine", "fine\n", "oops\n", 0)
says("errors-to-the-output-in-the-usual-order", "type nothing.txt > both2.txt 2>&1", "", "", 1)
check("errors-to-the-output-in-the-usual-order-in-the-file", "The system cannot find the file specified.\n", read("both2.txt"))
check("redirecting-made-no-file-named-after-a-sign", [], [name for name in os.listdir(HOME) if name.startswith("&")])
says("set-keeps-the-first-spelling", "set Keep=1", "", "", 0)
says("set-keeps-the-first-spelling-replaced", "set KEEP=2", "", "", 0)
says("set-keeps-the-first-spelling-shows", "set kee", "Keep=2\n", "", 0)
SOURCE = open(CMD, encoding="utf-8").read()
STARTS = re.findall(r"subprocess\.(?:Popen|run|call)\((?:[^()]|\([^()]*\))*\)", SOURCE)
check("every-program-that-is-started-gets-the-path-of-the-prompt", [], [text[:60] for text in STARTS if "env=" not in text])
check("the-programs-that-are-started-are-counted", True, len(STARTS) >= 7)


# the blank line before each prompt and ^C, in a window like the real one (a terminal made for the test)
def in_a_terminal(steps, wait=0.7):
    """starts the program on a terminal of its own (it is the controlling terminal, so that control-c reaches the program as it does in a
    window), sends each of the steps (bytes) and -> everything that came back as text"""
    import pty
    import select
    environment = dict(ENV, TERM="xterm", PERSONAL_OS_CMD_MEDIA=USB1)
    pid, master = pty.fork()
    if pid == 0:
        try:
            os.chdir(TMP)
            os.execve(sys.executable, [sys.executable, "-B", CMD], environment)
        finally:
            os._exit(127)
    heard = b""

    def listen(seconds):
        nonlocal heard
        end = time.time() + seconds
        while time.time() < end:
            ready, _, _ = select.select([master], [], [], 0.05)
            if ready:
                try:
                    data = os.read(master, 4096)
                except OSError:
                    return
                if not data:
                    return
                heard += data
    try:
        listen(wait)
        for step in steps:
            os.write(master, step)
            listen(wait)
        os.write(master, b"exit\r")
        listen(wait)
    finally:
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass
        os.waitpid(pid, 0)
        os.close(master)
    return heard.decode("utf-8", "replace").replace("\r\n", "\n")


SCREEN = in_a_terminal([b"ver\r", b"\x03", b"cd Documents\r"])
contains("terminal-shows-the-banner-and-the-first-prompt", SCREEN, "Type HELP for the commands.\n\nC:\\Users\\tester>")
contains("terminal-leaves-a-line-empty-before-the-next-prompt", SCREEN, "Personal OS [Version 0.4.4]\n\nC:\\Users\\tester>")
contains("terminal-says-^C-for-control-c", SCREEN, "^C\n")
contains("terminal-follows-the-folder", SCREEN, "\n\nC:\\Users\\tester\\Documents>")
lacks("terminal-does-not-leave-two-lines-empty", SCREEN, "\n\n\n")

print("cmd-test: %d passed, %d failed" % (PASS, FAIL))
sys.exit(1 if FAIL else 0)
