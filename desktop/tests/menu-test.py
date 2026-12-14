#!/usr/bin/python3
"""Tests of personal-os-menu: the program that opens the Start menu and closes it when it is open already (the round button of the
taskbar, the logo key and D, Alt + F3), and that closes it for a click on the empty desktop (--close).

Usage: menu-test.py [REPO]

Prints "ok NAME" for every check that passes and "FAIL NAME: ..." for every one that does not; the last line says how many passed.

Needs only Python 3 and the shell. No screen, no network, no root. The two programs that it starts, pkill (which ends the Start menu) and
fuzzel (the Start menu), are made-up ones that write down how they were asked; nothing real is started or ended.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True

REPO = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PROGRAM = os.path.join(REPO, "desktop", "bin", "personal-os-menu")
PASSED = FAILED = 0


def ok(name, condition, detail=""):
    global PASSED, FAILED
    if condition:
        PASSED += 1
        print("ok " + name)
    else:
        FAILED += 1
        print("FAIL %s: %s" % (name, detail))


def eq(name, want, got):
    ok(name, want == got, "wanted %r, got %r" % (want, got))


TMP = tempfile.mkdtemp(prefix="menu-test.")


def make_bin(name, pkill=None, fuzzel=None, with_id=True):
    """a folder of made-up programs: pkill that ends with the given status (None: there is none), fuzzel that ends with the given status
    (None: there is none); both write down how they were asked in the file `calls` of the folder"""
    folder = os.path.join(TMP, name)
    os.makedirs(folder)
    calls = os.path.join(folder, "calls")
    for program, status in (("pkill", pkill), ("fuzzel", fuzzel)):
        if status is None:
            continue
        path = os.path.join(folder, program)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write('#!/bin/sh\nprintf "%%s" "%s" >> "%s"\nfor a in "$@"; do printf " [%%s]" "$a" >> "%s"; done\n'
                         'printf "\\n" >> "%s"\nexit %d\n' % (program, calls, calls, calls, status))
        os.chmod(path, 0o755)
    if with_id:
        os.symlink(shutil.which("id") or "/usr/bin/id", os.path.join(folder, "id"))
    return folder


def run(folder, *args):
    """-> (exit status, what it said on the error output, the calls that the made-up programs got, one per line)"""
    env = {"PATH": folder, "HOME": TMP, "LANG": "C.UTF-8"}
    done = subprocess.run(["/bin/sh", PROGRAM] + list(args), env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30,
                          check=False)
    try:
        with open(os.path.join(folder, "calls"), encoding="utf-8") as handle:
            calls = handle.read().splitlines()
    except OSError:
        calls = []
    return done.returncode, done.stderr.decode("utf-8", "replace").strip(), calls, done.stdout.decode("utf-8", "replace")


UID = str(os.getuid())
CLOSE_CALL = "pkill [-U] [%s] [-x] [fuzzel]" % UID

# ---- the program as text ----------------------------------------------------------------------------------------------------
with open(PROGRAM, encoding="utf-8") as handle:
    TEXT = handle.read()
ok("is-a-shell-program", TEXT.startswith("#!/bin/sh\n"))
ok("is-executable", os.access(PROGRAM, os.X_OK))
ok("ends-only-the-menu-of-the-person", len(re.findall(r"\bpkill\b", re.sub(r"^\s*#.*$", "", TEXT, flags=re.M))) == 2 and
   'pkill -U "$(id -u)" -x fuzzel' in TEXT, "it must end programs only with: pkill -U \"$(id -u)\" -x fuzzel")
ok("has-no-bare-pkill-of-everybody", all(word.startswith("-U") for word in re.findall(r"\bpkill\s+(-\S+)", re.sub(r"^\s*#.*$", "", TEXT, flags=re.M))))
ok("starts-nothing-through-a-shell-string", "eval" not in TEXT and "sh -c" not in TEXT)

# ---- the menu is open -------------------------------------------------------------------------------------------------------
folder = make_bin("open-toggle", pkill=0, fuzzel=0)
status, said, calls, out = run(folder)
eq("toggle-open-ends-well", 0, status)
eq("toggle-open-ends-the-menu-of-this-person", [CLOSE_CALL], calls)
eq("toggle-open-says-nothing", ("", ""), (said, out))

folder = make_bin("open-close", pkill=0, fuzzel=0)
status, said, calls, out = run(folder, "--close")
eq("close-open-ends-well", 0, status)
eq("close-open-ends-the-menu-of-this-person", [CLOSE_CALL], calls)

# ---- the menu is not open ---------------------------------------------------------------------------------------------------
folder = make_bin("shut-toggle", pkill=1, fuzzel=0)
status, said, calls, out = run(folder)
eq("toggle-shut-ends-well", 0, status)
eq("toggle-shut-opens-the-menu-once-with-no-words", [CLOSE_CALL, "fuzzel"], calls)

folder = make_bin("shut-toggle-fails", pkill=1, fuzzel=7)
status, said, calls, out = run(folder)
eq("toggle-shut-gives-the-launchers-own-status", 7, status)

folder = make_bin("shut-close", pkill=1, fuzzel=0)
status, said, calls, out = run(folder, "--close")
eq("close-shut-ends-well", 0, status)
eq("close-shut-starts-nothing", [CLOSE_CALL], calls)
eq("close-shut-says-nothing", ("", ""), (said, out))

# ---- the pieces that may be missing -----------------------------------------------------------------------------------------
folder = make_bin("no-pkill", pkill=None, fuzzel=0)
status, said, calls, out = run(folder)
eq("no-pkill-toggle-opens-the-menu", (0, ["fuzzel"]), (status, calls))
folder = make_bin("no-pkill-close", pkill=None, fuzzel=0)
status, said, calls, out = run(folder, "--close")
eq("no-pkill-close-does-nothing-and-ends-well", (0, []), (status, calls))

folder = make_bin("no-launcher", pkill=1, fuzzel=None)
status, said, calls, out = run(folder)
eq("no-launcher-toggle-says-so", (1, "personal-os-menu: the launcher (fuzzel) is not installed"), (status, said))
folder = make_bin("no-launcher-close", pkill=1, fuzzel=None)
status, said, calls, out = run(folder, "--close")
eq("no-launcher-close-is-no-matter", (0, ""), (status, said))

# ---- words that it does not take --------------------------------------------------------------------------------------------
for name, args in (("an-unknown-option", ["--open"]), ("a-word", ["fuzzel"]), ("a-dash", ["-"]), ("an-empty-word", [""])):
    folder = make_bin("bad-" + name, pkill=0, fuzzel=0)
    status, said, calls, out = run(folder, *args)
    ok("refuses-" + name, status == 2 and said.startswith("personal-os-menu: unknown option: ") and calls == [], "%r %r %r" % (status, said, calls))
folder = make_bin("bad-two-words", pkill=0, fuzzel=0)
status, said, calls, out = run(folder, "--close", "--close")
ok("refuses-two-words", status == 2 and "too many words" in said and calls == [], "%r %r %r" % (status, said, calls))

folder = make_bin("help", pkill=0, fuzzel=0)
for flag in ("--help", "-h"):
    status, said, calls, out = run(folder, flag)
    ok("help-%s-tells-both-ways-and-starts-nothing" % flag.lstrip("-"),
       status == 0 and "personal-os-menu --close" in out and "opens the Start menu" in out and calls == [] and said == "",
       "%r %r %r" % (status, said, calls))

# ---- a hostile place to be in: odd names in the folder where it runs, odd environment --------------------------------------
folder = make_bin("hostile", pkill=1, fuzzel=0)
odd = os.path.join(TMP, "odd folder; touch pwned")
os.makedirs(odd)
for name in ("--close", "-x", "fuzzel"):
    open(os.path.join(odd, name), "w").close()
env = {"PATH": folder, "HOME": TMP, "LANG": "C.UTF-8", "IFS": "x", "ENV": "/nonexistent", "BASH_ENV": "/nonexistent"}
done = subprocess.run(["/bin/sh", PROGRAM], cwd=odd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30, check=False)
with open(os.path.join(folder, "calls"), encoding="utf-8") as handle:
    hostile_calls = handle.read().splitlines()
eq("odd-folder-and-environment-change-nothing", (0, [CLOSE_CALL, "fuzzel"], False),
   (done.returncode, hostile_calls, os.path.exists(os.path.join(odd, "pwned"))))

shutil.rmtree(TMP, ignore_errors=True)
print("menu-test: %d passed, %d failed" % (PASSED, FAILED))
sys.exit(1 if FAILED else 0)
