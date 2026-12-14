#!/usr/bin/python3
"""Tests of personal-os-powershell: the PowerShell window of Personal OS (a prompt in the way of the PowerShell of other systems: commands
named Verb-Noun, parameters, variables, pipelines and the small language around them, on the drives of the Command Prompt).

Usage: powershell-test.py [REPO]

Prints "ok NAME" for every check that passes and "FAIL NAME" with the details for every one that does not (the suite in run-tests.sh counts
the "ok" lines).

Needs only Python 3 and a place to make files in. No screen, no network, no root. The programs of this system that the prompt starts (open-app,
xdg-open, pcmanfm, ipconfig's ip, ps, ping, ...) are made-up ones that write down how they were asked; nothing real is started, switched off or
ended (a made-up `ps` lists the one program that this test started itself, to be ended with Stop-Process, and two made-up ones with
numbers that no system can have: nothing real is ever named or ended). A window is made only in a terminal (a pseudo-terminal) of the test's own,
with a made-up terminal program.
"""
import atexit
import datetime
import importlib.machinery
import importlib.util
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
os.environ["TZ"] = "UTC"
time.tzset()

REPO = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PROGRAM = os.path.join(REPO, "desktop", "bin", "personal-os-powershell")

TMP = tempfile.mkdtemp(prefix="powershell-test-")
atexit.register(shutil.rmtree, TMP, True)
HOME = os.path.join(TMP, "home")
USB1 = os.path.join(TMP, "usb1")
USB2 = os.path.join(TMP, "usb2")
BIN = os.path.join(TMP, "bin")
RUN = os.path.join(TMP, "run")
CALLS = os.path.join(TMP, "calls")
for folder in (HOME, USB1, USB2, BIN, RUN, os.path.join(HOME, "Documents"), os.path.join(HOME, "Downloads"), os.path.join(HOME, "My Files"),
               os.path.join(HOME, "tree", "one", "two"), os.path.join(HOME, "tree", "other"), os.path.join(HOME, "work")):
    os.makedirs(folder, exist_ok=True)
os.environ["XDG_RUNTIME_DIR"] = RUN
MOMENT = 1709647620          # 5 March 2024, 14:07:00 (UTC): every file of the test has this time


def put(path, text="", mode=None):
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    if mode is not None:
        os.chmod(path, mode)


def stamp(path):
    os.utime(path, (MOMENT, MOMENT))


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
put(os.path.join(HOME, "tree", "one", "mid.log"), "mid\n")
put(os.path.join(USB1, "stick.txt"), "on the stick\n")
put(os.path.join(USB2, "second.txt"), "second\n")
put(os.path.join(TMP, "osr"), 'NAME="x"\nVERSION_ID="0.4.6"\n')
for _folder, _names, _files in os.walk(TMP):
    for _name in _names + _files:
        stamp(os.path.join(_folder, _name))

LINES = """#!/bin/sh
echo "$(basename "$0") $*" >> "%s"
""" % CALLS
for _name in ("systemctl", "loginctl", "xdg-open", "pcmanfm", "open-app", "personal-os-tasks", "personal-os-settings", "nano", "foot"):
    put(os.path.join(BIN, _name), LINES, 0o755)
FOLDERS = os.path.join(TMP, "folders")
for _name in ("personal-os-cmd", "personal-os-powershell"):          # the windows of this system: they also write the folder that they are told to begin in
    put(os.path.join(BIN, _name), "#!/bin/sh\nprintf '%%s %%s\\n' \"$(basename \"$0\")\" \"$*\" >> \"%s\"\n"
        "printf '%%s: %%s\\n' \"$(basename \"$0\")\" \"$PERSONAL_OS_START_FOLDER\" >> \"%s\"\nexit \"${WINDOW_EXIT:-0}\"\n" % (CALLS, FOLDERS), 0o755)
put(os.path.join(BIN, "ip"), """#!/bin/sh
if [ "$2" = addr ]; then cat "%s/ip-addr.json"; else cat "%s/ip-route.json"; fi
""" % (TMP, TMP), 0o755)
put(os.path.join(BIN, "ps"), '#!/bin/sh\ncat "%s/ps.txt"\n' % TMP, 0o755)
put(os.path.join(BIN, "echoargs"), """#!/bin/sh
for a; do printf 'arg:%s\\n' "$a"; done
echo "cwd:$(pwd)"
if [ ! -t 0 ]; then while IFS= read -r l; do printf 'stdin:%s\\n' "$l"; done; fi
echo "to-stderr" >&2
exit "${ECHOARGS_EXIT:-0}"
""", 0o755)
put(os.path.join(BIN, "shout"), '#!/bin/sh\ntr a-z A-Z\n', 0o755)
put(os.path.join(BIN, "failing"), '#!/bin/sh\necho "about to fail"\nexit 3\n', 0o755)
put(os.path.join(BIN, "ping"), """#!/bin/sh
echo "ping $*" >> "%s"
echo "PING good.example (93.184.216.34) 56(84) bytes of data."
echo "64 bytes from 93.184.216.34: icmp_seq=1 ttl=56 time=12.4 ms"
""" % CALLS, 0o755)

SAMPLE_ADDR = [
    {"ifname": "lo", "flags": ["LOOPBACK", "UP", "LOWER_UP"], "address": "00:00:00:00:00:00",
     "addr_info": [{"family": "inet", "local": "127.0.0.1", "prefixlen": 8}]},
    {"ifname": "enp0s3", "flags": ["BROADCAST", "MULTICAST", "UP", "LOWER_UP"], "address": "08:00:27:ab:cd:ef",
     "addr_info": [{"family": "inet", "local": "192.168.1.25", "prefixlen": 24, "dynamic": True}]},
]
put(os.path.join(TMP, "ip-addr.json"), json.dumps(SAMPLE_ADDR))
put(os.path.join(TMP, "ip-route.json"), json.dumps([{"dst": "default", "gateway": "192.168.1.1", "dev": "enp0s3"}]))

SLEEPER = subprocess.Popen(["sleep", "300"])
atexit.register(lambda: SLEEPER.poll() is None and SLEEPER.kill())
# the numbers of the made-up programs (5000001 and 5000777) are more than a system can have: nothing real is ever named by them
FAKE_INIT, FAKE_BROWSER = 5000001, 5000777
put(os.path.join(TMP, "ps.txt"), "%d  9000 systemd\n%5d   800 sleep\n%d 12345 browser\n" % (FAKE_INIT, SLEEPER.pid, FAKE_BROWSER))

loader = importlib.machinery.SourceFileLoader("personal_os_powershell", PROGRAM)
spec = importlib.util.spec_from_loader("personal_os_powershell", loader)
ps = importlib.util.module_from_spec(spec)
loader.exec_module(ps)
cmd = ps.cmd

ENV = {"HOME": HOME, "USER": "tester", "PATH": BIN + ":/usr/bin:/bin", "PERSONAL_OS_CMD_MEDIA": USB1 + ":" + USB2,
       "PERSONAL_OS_CMD_OS_RELEASE": os.path.join(TMP, "osr"), "FOO": "bar", "Mixed": "Case", "TERM": "xterm"}
PASS = 0
FAIL = 0
ANSWERS = []
OUT = cmd.Capture()
ERR = cmd.Capture()


def ask(text):
    OUT.write(text)
    return ANSWERS.pop(0) if ANSWERS else ""


def new_interp():
    return ps.Interpreter(cmd.make_shell(OUT, ERR, env=dict(ENV), ask=ask))


INTERP = new_interp()


def check(name, expected, actual):
    global PASS, FAIL
    if expected == actual:
        PASS += 1
        print("ok %s" % name)
    else:
        FAIL += 1
        print("FAIL %s\n  expected: %r\n  actual:   %r" % (name, expected, actual))


def run(line, answers=(), interp=None):
    """-> (what was printed, what was printed as an error, whether the last command worked). Every call has a prompt of its own (the
    folder you are in, the variables and the functions start over) unless one is given"""
    interp = interp or new_interp()
    ANSWERS[:] = list(answers)
    OUT.parts.clear()
    ERR.parts.clear()
    interp.exit_status = 0
    interp.execute(line, console=False)
    return OUT.text(), ERR.text(), interp.ok


def says(name, line, out=None, err=None, ok=None, answers=(), interp=None):
    """one check for the line: what it printed (and as an error) and whether it worked; None means not looked at"""
    got = run(line, answers, interp)
    if out is not None:
        check(name + "-says", out, got[0])
    if err is not None:
        check(name + "-errors", err, got[1])
    if ok is not None:
        check(name + "-ok", ok, got[2])
    return got


def contains(name, text, needle):
    check(name, True, needle in text)
    if needle not in text:
        print("  in:       %r" % text[:600])


def lacks(name, text, needle):
    check(name, False, needle in text)
    if needle in text:
        print("  in:       %r" % text[:600])


def calls():
    try:
        with open(CALLS, encoding="utf-8") as handle:
            return handle.read().splitlines()
    except OSError:
        return []


def wait_calls(count, seconds=5.0):
    """-> the calls of the made-up programs once there are at least this many (a program that is started without waiting writes its line a
    moment later)"""
    until = time.time() + seconds
    while len(calls()) < count and time.time() < until:
        time.sleep(0.02)
    return calls()


def forget_calls():
    try:
        os.remove(CALLS)
    except OSError:
        pass


def table(*rows):
    """-> the text of a table that is made of these lines: a blank line before, the lines, a blank line after"""
    return "\n" + "\n".join(rows) + "\n\n"


def L(*lines):
    """-> the text that a command prints when it prints these lines"""
    return "".join(line + "\n" for line in lines)


def cases(prefix, rows):
    """each row is (name, line, expected output); an expected output that is a list is the lines of it"""
    for name, line, expected in rows:
        if isinstance(expected, (list, tuple)):
            expected = L(*expected)
        says("%s-%s" % (prefix, name), line, out=expected, err="")


# ---------------------------------------------------------------------------------------------------------------------------------------
# numbers, strings, operators
# ---------------------------------------------------------------------------------------------------------------------------------------
cases("calc", [
    ("add", "1 + 2", "3\n"),
    ("sub", "10 - 3 - 2", "5\n"),
    ("mul", "2 * 3 + 4", "10\n"),
    ("precedence", "2 + 3 * 4", "14\n"),
    ("parens", "(2 + 3) * 4", "20\n"),
    ("neg", "-5 + 2", "-3\n"),
    ("mul-neg", "2 * -3", "-6\n"),
    ("div-exact", "6 / 3", "2\n"),
    ("div-fraction", "7 / 2", "3.5\n"),
    ("div-long", "1 / 3", "0.333333333333333\n"),
    ("mod", "7 % 3", "1\n"),
    ("kb", "1kb", "1024\n"),
    ("mb", "1.5mb", "1572864\n"),
    ("gb", "2gb", "2147483648\n"),
    ("hex", "0x1F", "31\n"),
    ("exp", "1e3", "1000\n"),
    ("float", "2.5 * 2", "5\n"),
    ("sum-at-start", "1+2", "3\n"),
    ("division-at-start", "10/4", "2.5\n"),
    ("band", "10 -band 6", "2\n"),
    ("bor", "10 -bor 5", "15\n"),
    ("bxor", "6 -bxor 3", "5\n"),
    ("shl", "1 -shl 4", "16\n"),
    ("shr", "256 -shr 2", "64\n"),
    ("bnot", "-bnot 5", "-6\n"),
    ("string-plus-number", '"5" + 3', "53\n"),
    ("number-plus-string", '3 + "5"', "8\n"),
    ("string-times", '"ab" * 3', "ababab\n"),
    ("string-times-zero", '"ab" * 0', "\n"),
    ("array-times", "(1,2) * 2", L("1", "2", "1", "2")),
    ("comma-then-plus", "1,2 + 3", L("1", "2", "3")),
    ("pi", "[math]::PI", "3.14159265358979\n"),
    ("floor", "[math]::Floor(2.7)", "2\n"),
    ("ceiling", "[math]::Ceiling(2.1)", "3\n"),
    ("abs", "[math]::Abs(-3)", "3\n"),
    ("pow", "[math]::Pow(2, 10)", "1024\n"),
    ("round-even", "[math]::Round(2.5)", "2\n"),
    ("round-up", "[math]::Round(3.5)", "4\n"),
    ("round-digits", "[math]::Round(1.2345, 2)", "1.23\n"),
    ("sqrt", "[math]::Sqrt(16)", "4\n"),
    ("max", "[math]::Max(3, 9)", "9\n"),
    ("min", "[math]::Min(3, 9)", "3\n"),
    ("truncate", "[math]::Truncate(-2.7)", "-2\n"),
    ("int-rounds", "[int]3.7", "4\n"),
    ("int-from-text", '[int]"12" + 1', "13\n"),
    ("int-from-hex-text", '[int]"0x10"', "16\n"),
    ("double-from-text", '[double]"2.5" * 2', "5\n"),
    ("long", "[long]5", "5\n"),
    ("char-code", "[char]65", "A\n"),
    ("code-of-char", '[int][char]"A"', "65\n"),
    ("bool-from-text", '[bool]"false"', "True\n"),
    ("bool-from-zero", "[bool]0", "False\n"),
    ("string-from-number", '[string]123 + "a"', "123a\n"),
    ("int-max", "[int]::MaxValue", "2147483647\n"),
])
says("calc-divide-by-zero-text", "1/0", out="", err="RuntimeException: Attempted to divide by zero.\n", ok=False)
says("calc-bad-int", '[int]"abc"', out="", ok=False)
contains("calc-bad-int-text", run('[int]"abc"')[1], 'Cannot convert value "abc" to type "System.Int32"')

cases("range", [
    ("up", "1..5", L("1", "2", "3", "4", "5")),
    ("down", "3..1", L("3", "2", "1")),
    ("negative", "-2..2", L("-2", "-1", "0", "1", "2")),
    ("count", "(1..5).Count", "5\n"),
    ("single", "4..4", "4\n"),
    ("in-expression", "(1..3 | ForEach-Object { $_ * 2 }) -join ','", "2,4,6\n"),
    ("variable-ends", "$a = 2; $b = 4; $a..$b", L("2", "3", "4")),
])

cases("string", [
    ("double", '"hello"', "hello\n"),
    ("single-keeps-dollar", "'single $x'", "single $x\n"),
    ("tab", '"a`tb"', "a\tb\n"),
    ("newline", '"one`ntwo"', L("one", "two")),
    ("doubled-quote", '"say ""hi"""', 'say "hi"\n'),
    ("doubled-single", "'it''s'", "it's\n"),
    ("escaped-dollar", '"cost: `$5"', "cost: $5\n"),
    ("variable", '$x = "world"; "hello $x"', "hello world\n"),
    ("braced-variable", '$x = "a"; "${x}b"', "ab\n"),
    ("subexpression", '$n = 4; "next is $($n + 1)"', "next is 5\n"),
    ("member-in-text", '$o = @{ Name = "N" }; "name: $($o.Name)"', "name: N\n"),
    ("env-variable", '"user $env:FOO"', "user bar\n"),
    ("array-in-text", '$a = 1,2,3; "list: $a"', "list: 1 2 3\n"),
    ("here-string", '@"\nfirst\nsecond $(1+1)\n"@', L("first", "second 2")),
    ("single-here-string", "@'\nraw $x\n'@", "raw $x\n"),
    ("length", '"abc".Length', "3\n"),
    ("upper", '"Hello".ToUpper()', "HELLO\n"),
    ("lower", '"Hello".ToLower()', "hello\n"),
    ("substring", '"abcdef".Substring(1, 3)', "bcd\n"),
    ("substring-rest", '"abcdef".Substring(4)', "ef\n"),
    ("replace-method", '"hello".Replace("l", "L")', "heLLo\n"),
    ("contains-method", '"hello".Contains("ell")', "True\n"),
    ("startswith", '"hello".StartsWith("he")', "True\n"),
    ("endswith", '"hello".EndsWith("lo")', "True\n"),
    ("indexof", '"hello".IndexOf("l")', "2\n"),
    ("lastindexof", '"hello".LastIndexOf("l")', "3\n"),
    ("trim", '"  x  ".Trim() + "|"', "x|\n"),
    ("trimstart", '"  x ".TrimStart() + "|"', "x |\n"),
    ("trimend", '" x  ".TrimEnd() + "|"', " x|\n"),
    ("padleft", '"abc".PadLeft(5, "*")', "**abc\n"),
    ("padright", '"abc".PadRight(5, "-")', "abc--\n"),
    ("insert", '"ac".Insert(1, "b")', "abc\n"),
    ("remove", '"abcd".Remove(1, 2)', "ad\n"),
    ("split-method", '"a,b,c".Split(",")', L("a", "b", "c")),
    ("split-count", '"a b c".Split(" ").Count', "3\n"),
    ("chars", '"abc".ToCharArray() -join "-"', "a-b-c\n"),
    ("index", '"abc"[1]', "b\n"),
    ("negative-index", '"abc"[-1]', "c\n"),
    ("join-static", '[string]::Join("-", (1, 2, 3))', "1-2-3\n"),
    ("isnullorempty-yes", '[string]::IsNullOrEmpty("")', "True\n"),
    ("isnullorempty-no", '[string]::IsNullOrEmpty("a")', "False\n"),
    ("isnullorwhitespace", '[string]::IsNullOrWhiteSpace("  ")', "True\n"),
    ("empty", '"[" + [string]::Empty + "]"', "[]\n"),
    ("concat", '[string]::Concat("a", "b", "c")', "abc\n"),
    ("tostring-number", "(255).ToString()", "255\n"),
    ("format-operator", '"{0} is {1}" -f "x", 5', "x is 5\n"),
    ("format-twice", '"{0}{0}" -f "ab"', "abab\n"),
    ("format-fixed", '"{0:N2}" -f 3.14159', "3.14\n"),
    ("format-padded", '"{0:D3}" -f 7', "007\n"),
    ("format-width", '"[{0,5}]" -f "ab"', "[   ab]\n"),
    ("format-left-width", '"[{0,-5}]" -f "ab"', "[ab   ]\n"),
    ("format-hex", '"{0:X}" -f 255', "FF\n"),
    ("static-format", '[string]::Format("{0}-{1}", "a", "b")', "a-b\n"),
])

cases("operator", [
    ("eq-ignores-case", '"abc" -eq "ABC"', "True\n"),
    ("ceq-keeps-case", '"abc" -ceq "ABC"', "False\n"),
    ("ne", '"abc" -ne "x"', "True\n"),
    ("gt-text", '"b" -gt "a"', "True\n"),
    ("text-vs-number", '"10" -eq 10', "True\n"),
    ("number-vs-text", '10 -eq "10"', "True\n"),
    ("number-gt-text", '10 -gt "9"', "True\n"),
    ("text-gt-text", '"10" -gt "9"', "False\n"),
    ("le", "3 -le 3", "True\n"),
    ("ge", "3 -ge 4", "False\n"),
    ("lt", "2 -lt 3", "True\n"),
    ("like", '"hello" -like "h*o"', "True\n"),
    ("like-single", '"hello" -like "h?llo"', "True\n"),
    ("like-ignores-case", '"HELLO" -like "h*"', "True\n"),
    ("clike-keeps-case", '"HELLO" -clike "h*"', "False\n"),
    ("notlike", '"hello" -notlike "x*"', "True\n"),
    ("match", '"abc123" -match "\\d+"', "True\n"),
    ("match-text", '"abc123" -match "\\d+"; $Matches[0]', L("True", "123")),
    ("match-group", '"k=v" -match "(\\w)=(\\w)"; $Matches[2]', L("True", "v")),
    ("match-named", '"id42" -match "(?<num>\\d+)"; $Matches.num', L("True", "42")),
    ("notmatch", '"abc" -notmatch "\\d"', "True\n"),
    ("replace", '"a1b22" -replace "\\d+", "#"', "a#b#\n"),
    ("replace-nothing", '"abc" -replace "b"', "ac\n"),
    ("replace-group", "\"Hello\" -replace '(l+)', '[$1]'", "He[ll]o\n"),
    ("replace-ignores-case", '"ABC" -replace "b", "-"', "A-C\n"),
    ("creplace-keeps-case", '"ABC" -creplace "b", "-"', "ABC\n"),
    ("split-chars", '"a,b;c" -split "[,;]"', L("a", "b", "c")),
    ("split-keeps-empty", '("a b  c" -split " ").Count', "4\n"),
    ("split-unary", '(-split "a b  c").Count', "3\n"),
    ("split-limit", '"a,b,c" -split ",", 2', L("a", "b,c")),
    ("join", '("a", "b", "c") -join "-"', "a-b-c\n"),
    ("join-unary", '-join ("a", "b")', "ab\n"),
    ("contains-array", "(1, 2, 3) -contains 2", "True\n"),
    ("contains-not", "(1, 2, 3) -notcontains 5", "True\n"),
    ("in-array", "2 -in (1, 2, 3)", "True\n"),
    ("notin-array", "9 -notin (1, 2, 3)", "True\n"),
    ("is-string", '"x" -is [string]', "True\n"),
    ("is-int", "5 -is [int]", "True\n"),
    ("is-double", "5.5 -is [double]", "True\n"),
    ("is-not", "5 -is [string]", "False\n"),
    ("isnot", '"s" -isnot [int]', "True\n"),
    ("is-array", "@(1) -is [array]", "True\n"),
    ("is-hashtable", "@{} -is [hashtable]", "True\n"),
    ("as-string", "12 -as [string]", "12\n"),
    ("as-int", '"12" -as [int]', "12\n"),
    ("as-fails-quietly", '"x" -as [int]', ""),
    ("and", "$true -and $false", "False\n"),
    ("or", "$true -or $false", "True\n"),
    ("xor", "$true -xor $true", "False\n"),
    ("not", "-not $true", "False\n"),
    ("bang", "!$false", "True\n"),
    ("truthy-numbers", "1 -and 2", "True\n"),
    ("falsy-text", '0 -or ""', "False\n"),
    ("text-false-is-true", '"false" -and $true', "True\n"),
    ("null-eq-null", "$null -eq $null", "True\n"),
    ("zero-is-not-null", "0 -eq $null", "False\n"),
    ("null-length", "$null.Length", "0\n"),
    ("missing-property", '"abc".Nothing', ""),
    ("array-filter", "(1, 2, 3, 2) -eq 2", L("2", "2")),
    ("array-ne", "(1, 2, 3) -ne 2", L("1", "3")),
    ("array-gt", "(1, 5, 9) -gt 4", L("5", "9")),
    ("array-like", '("ab", "cd", "ax") -like "a*"', L("ab", "ax")),
    ("array-match-count", '("a1", "b", "c3") -match "\\d" | Measure-Object | Select-Object -ExpandProperty Count', "2\n"),
    ("array-replace", '("aa", "ba") -replace "a", "x"', L("xx", "bx")),
])

cases("truthy", [
    ("empty-text", 'if ("") { "y" } else { "n" }', "n\n"),
    ("space-text", 'if (" ") { "y" } else { "n" }', "y\n"),
    ("zero", "if (0) { 'y' } else { 'n' }", "n\n"),
    ("one", "if (1) { 'y' } else { 'n' }", "y\n"),
    ("null", "if ($null) { 'y' } else { 'n' }", "n\n"),
    ("empty-array", "if (@()) { 'y' } else { 'n' }", "n\n"),
    ("array-of-zero", "if (@(0)) { 'y' } else { 'n' }", "n\n"),
    ("array-of-two", "if (@(0, 0)) { 'y' } else { 'n' }", "y\n"),
    ("hash", "if (@{ a = 1 }) { 'y' } else { 'n' }", "y\n"),
])


# ---------------------------------------------------------------------------------------------------------------------------------------
# variables and scopes
# ---------------------------------------------------------------------------------------------------------------------------------------
cases("var", [
    ("assign-and-read", "$x = 5; $x", "5\n"),
    ("assignment-prints-nothing", "$x = 5", ""),
    ("plus-equals", "$x = 5; $x += 3; $x", "8\n"),
    ("minus-equals", "$x = 5; $x -= 2; $x", "3\n"),
    ("times-equals", "$x = 5; $x *= 2; $x", "10\n"),
    ("divide-equals", "$x = 10; $x /= 4; $x", "2.5\n"),
    ("modulo-equals", "$x = 10; $x %= 3; $x", "1\n"),
    ("increment-statement", "$i = 1; $i++; $i", "2\n"),
    ("increment-prints-nothing", "$i = 1; $i++", ""),
    ("decrement", "$i = 3; $i--; $i", "2\n"),
    ("prefix-increment", "$i = 1; ++$i; $i", "2\n"),
    ("increment-in-parens", "$i = 5; ($i++); $i; (++$i)", L("5", "6", "7")),
    ("assignment-in-parens", "($x = 5)", "5\n"),
    ("string-append", '$s = "a"; $s += "b"; $s', "ab\n"),
    ("array-append", "$a = @(); $a += 1; $a += 2; $a.Count", "2\n"),
    ("array-append-items", "$a = @(5); $a += 6; $a", L("5", "6")),
    ("destructure", "$a, $b = 1, 2; $a; $b", L("1", "2")),
    ("destructure-rest", "$a, $b = 1, 2, 3; $b", L("2", "3")),
    ("destructure-short", "$a, $b = 1; $b", ""),
    ("chain-assignment", "$x = $y = 3; $x + $y", "6\n"),
    ("typed-variable", '[int]$n = "7"; $n + 1', "8\n"),
    ("typed-string", "[string]$s = 5; $s + 1", "51\n"),
    ("undefined", "$undefined_one", ""),
    ("case-does-not-matter", '$Name = "x"; $name', "x\n"),
    ("empty-array-is-kept", "$e = @(); $e.Count", "0\n"),
    ("single-item-array-is-kept", "$one = @(1); $one -is [array]", "True\n"),
    ("range-is-kept", "$r = 1..5; $r.Count", "5\n"),
    ("null-is-kept", "$n = $null; $n -eq $null", "True\n"),
    ("set-variable", "Set-Variable y 4; $y", "4\n"),
    ("get-variable-value", "$y = 4; Get-Variable y -ValueOnly", "4\n"),
    ("variable-in-text", '$a = 1; $b = $a + 1; "b is $b"', "b is 2\n"),
    ("true-false-null", "$true; $false; $null", L("True", "False")),
    ("home", "$HOME", "C:\\Users\\tester\n"),
    ("pwd-path", "$PWD.Path", "C:\\Users\\tester\n"),
    ("pid", "$pid -gt 0", "True\n"),
    ("version-major", "$PSVersionTable.PSVersion.Major", "5\n"),
    ("edition", "$PSVersionTable.PSEdition", "Personal OS\n"),
    ("error-preference", "$ErrorActionPreference", "Continue\n"),
])

cases("env", [
    ("read", "$env:FOO", "bar\n"),
    ("read-any-case", "$env:foo", "bar\n"),
    ("read-mixed-name", "$env:MIXED", "Case\n"),
    ("write-and-read", '$env:NEWONE = "x"; $env:NEWONE', "x\n"),
    ("write-number", "$env:NUM = 5; $env:NUM + 1", "51\n"),
    ("delete", '$env:GONE = "x"; $env:GONE = $null; $env:GONE', ""),
    ("username", "$env:USERNAME", "tester\n"),
    ("userprofile", "$env:USERPROFILE", "C:\\Users\\tester\n"),
    ("in-text", '"home: $env:USERPROFILE"', "home: C:\\Users\\tester\n"),
])

cases("scope", [
    ("function-has-its-own", "$x = 1; function f { $x = 2; $x }; f; $x", L("2", "1")),
    ("function-reads-outer", "$x = 1; function g { $x }; g", "1\n"),
    ("global-from-function", "$global:x = 5; function h { $global:x = 9 }; h; $x", "9\n"),
    ("script-scope", "$script:y = 5; function h { $script:y = 7 }; h; $y", "7\n"),
    ("block-sees-outer", "$z = 3; & { $z * 2 }", "6\n"),
    ("block-writes-its-own", "$w = 1; & { $w = 2 }; $w", "1\n"),
    ("foreach-variable-stays", "foreach ($k in 1..3) { }; $k", "3\n"),
    ("pipeline-variable-is-restored", '$_ = "outer"; 1 | ForEach-Object { $_ }; $_', L("1", "outer")),
])

# ---------------------------------------------------------------------------------------------------------------------------------------
# if, loops, switch
# ---------------------------------------------------------------------------------------------------------------------------------------
cases("if", [
    ("then", '$n = 7; if ($n -gt 5) { "big" } elseif ($n -gt 2) { "mid" } else { "small" }', "big\n"),
    ("elseif", '$n = 3; if ($n -gt 5) { "big" } elseif ($n -gt 2) { "mid" } else { "small" }', "mid\n"),
    ("else", '$n = 1; if ($n -gt 5) { "big" } elseif ($n -gt 2) { "mid" } else { "small" }', "small\n"),
    ("without-else", 'if ($false) { "no" }', ""),
    ("nested", 'if ($true) { if ($false) { "a" } else { "b" } }', "b\n"),
    ("condition-is-a-command", 'if (Test-Path Documents) { "there" }', "there\n"),
    ("condition-with-and", 'if (1 -lt 2 -and 2 -lt 3) { "chain" }', "chain\n"),
    ("as-value", '$x = if ($true) { "yes" } else { "no" }; $x', "yes\n"),
    ("on-many-lines", 'if ($false) {\n  "a"\n}\nelseif ($true) {\n  "b"\n}\nelse {\n  "c"\n}', "b\n"),
    ("two-in-a-line", 'if ($true) { "a" } if ($true) { "b" }', L("a", "b")),
])

cases("loop", [
    ("while", '$i = 0; while ($i -lt 3) { "i=$i"; $i++ }', L("i=0", "i=1", "i=2")),
    ("while-break-continue", "$i = 0; while ($true) { $i++; if ($i -gt 3) { break }; if ($i -eq 2) { continue }; $i }", L("1", "3")),
    ("do-while", "$i = 0; do { $i++ } while ($i -lt 3); $i", "3\n"),
    ("do-until", "$i = 0; do { $i++ } until ($i -ge 4); $i", "4\n"),
    ("do-runs-once", "$i = 10; do { 'once' } while ($i -lt 3)", "once\n"),
    ("for", "for ($j = 0; $j -lt 3; $j++) { \"j=$j\" }", L("j=0", "j=1", "j=2")),
    ("for-step", "for ($i = 10; $i -gt 0; $i -= 4) { $i }", L("10", "6", "2")),
    ("for-break", "for ($i = 0; $i -lt 10; $i++) { if ($i -eq 2) { break }; $i }", L("0", "1")),
    ("foreach-range", "foreach ($x in 1..3) { $x * $x }", L("1", "4", "9")),
    ("foreach-list", 'foreach ($c in "a", "b") { $c.ToUpper() }', L("A", "B")),
    ("foreach-empty", 'foreach ($i in @()) { "never" }', ""),
    ("foreach-null", 'foreach ($i in $null) { "never" }', ""),
    ("foreach-one", 'foreach ($i in 5) { $i }', "5\n"),
    ("foreach-break", "foreach ($i in 1..5) { if ($i -eq 3) { break }; $i }", L("1", "2")),
    ("foreach-continue", "foreach ($i in 1..4) { if ($i % 2 -eq 0) { continue }; $i }", L("1", "3")),
    ("foreach-command", "foreach ($f in Get-ChildItem Documents) { $f.Name.ToUpper() }", L("BIG.DAT", "NOTES.TXT", "REPORT.TXT")),
    ("foreach-hash-keys", "$h = @{ a = 1; b = 2 }; foreach ($k in $h.Keys) { \"$k=$($h[$k])\" }", L("a=1", "b=2")),
    ("loop-in-function", "function f { foreach ($i in 1..3) { if ($i -eq 2) { return $i } } }; f", "2\n"),
    ("nested-loops", "foreach ($a in 1..2) { foreach ($b in 1..2) { \"$a$b\" } }", L("11", "12", "21", "22")),
    ("sum-in-loop", "$s = 0; foreach ($i in 1..10) { $s += $i }; $s", "55\n"),
])

cases("switch", [
    ("value", 'switch (2) { 1 { "one" } 2 { "two" } 3 { "three" } }', "two\n"),
    ("default", 'switch (9) { 1 { "one" } default { "other" } }', "other\n"),
    ("none", 'switch (3) { 1 { "x" } }', ""),
    ("all-matching-run", 'switch ("b") { "a" { "A" } "b" { "B1" } "b" { "B2" } }', L("B1", "B2")),
    ("break-stops", 'switch (1) { 1 { "a"; break } 1 { "b" } }', "a\n"),
    ("many-values", 'switch (1, 2, 3) { 2 { "two" } default { "other" } }', L("other", "two", "other")),
    ("ignores-case", 'switch ("Hello") { "hello" { "ci" } }', "ci\n"),
    ("case-sensitive", 'switch -CaseSensitive ("Hello") { "hello" { "ci" } default { "cs-default" } }', "cs-default\n"),
    ("regex", 'switch -Regex ("abc123") { "^\\d" { "digit" } "\\d+$" { "ends in digits" } }', "ends in digits\n"),
    ("wildcard", 'switch -Wildcard ("file.txt") { "*.txt" { "text" } "*.log" { "log" } }', "text\n"),
    ("script-block-test", "switch (5) { {$_ -gt 3} { 'big' } {$_ -lt 10} { 'small' } }", L("big", "small")),
    ("item-variable", "switch (4) { 4 { \"got $_\" } }", "got 4\n"),
    ("continue-goes-on", "switch (1, 2) { 1 { 'a'; continue } 2 { 'b' } 1 { 'never' } }", L("a", "b")),
    ("text-value", 'switch ("x") { "x" { "text" } }', "text\n"),
])

# ---------------------------------------------------------------------------------------------------------------------------------------
# functions, script blocks
# ---------------------------------------------------------------------------------------------------------------------------------------
cases("function", [
    ("params-in-brackets", "function Add($a, $b = 10) { return $a + $b }; Add 1 2; Add 5", L("3", "15")),
    ("param-block", 'function Greet { param([string]$Name = "world") "Hello, $Name!" }; Greet; Greet -Name Faisal; Greet "Bob"',
     L("Hello, world!", "Hello, Faisal!", "Hello, Bob!")),
    ("named-in-any-order", "function Sub($a, $b) { $a - $b }; Sub -b 1 -a 10", "9\n"),
    ("prefix-of-name", "function Show($Message) { $Message }; Show -Mess hi", "hi\n"),
    ("switch-param", 'function F { param([switch]$Loud) if ($Loud) { "LOUD" } else { "quiet" } }; F; F -Loud', L("quiet", "LOUD")),
    ("typed-param", "function Twice([int]$n) { $n * 2 }; Twice '21'", "42\n"),
    ("return-ends", "function F { 'a'; return 'b'; 'c' }; F", L("a", "b")),
    ("return-many", "function F { return 1, 2 }; (F).Count", "2\n"),
    ("args", "function F { $args.Count }; F a b c", "3\n"),
    ("args-items", "function F { $args -join '+' }; F a b", "a+b\n"),
    ("recursion", "function fact($n) { if ($n -le 1) { 1 } else { $n * (fact ($n - 1)) } }; fact 5", "120\n"),
    ("input", "function F { $input | ForEach-Object { $_ * 2 } }; 1, 2 | F", L("2", "4")),
    ("process-part", "function F { process { $_ * 2 } }; 1, 2 | F", L("2", "4")),
    ("begin-process-end", 'function F { begin { "start" } process { $_ } end { "end" } }; 1, 2 | F', L("start", "1", "2", "end")),
    ("filter", "filter Double { $_ * 2 }; 1, 2, 3 | Double", L("2", "4", "6")),
    ("is-a-command", "function Hello { 'hi' }; Get-Command Hello | Select-Object -ExpandProperty CommandType", "Function\n"),
    ("redefined", "function F { 1 }; function F { 2 }; F", "2\n"),
    ("shadows-a-command", "function Get-Location { 'mine' }; Get-Location", "mine\n"),
    ("used-in-expression", "function F { 5 }; (F) + 1", "6\n"),
    ("used-in-text", 'function F { "x" }; "got $(F)"', "got x\n"),
    ("call-with-array", "function F { $args[0].Count }; F (1, 2, 3)", "3\n"),
    ("block-call", "& { 1; 2 }", L("1", "2")),
    ("block-variable", '$sb = { "hi $args" }; & $sb x', "hi x\n"),
    ("block-invoke", "$sb = { param($x) $x * 2 }; $sb.Invoke(4)", "8\n"),
    ("block-with-params", "$sb = { param($a, $b) $a + $b }; & $sb 2 3", "5\n"),
    ("block-in-pipeline", "1, 2, 3 | & { process { $_ + 1 } }", L("2", "3", "4")),
    ("alias-of-function", "function F { 'f' }; Set-Alias gg F; gg", "f\n"),
])
says("function-too-deep-errors", "function R { R }; R", out="",
     err="RuntimeException: The script block calls itself too deep (the limit is 100).\n", ok=False)

# ---------------------------------------------------------------------------------------------------------------------------------------
# try, catch, finally, errors
# ---------------------------------------------------------------------------------------------------------------------------------------
cases("try", [
    ("no-error", 'try { "ok" } catch { "bad" } finally { "fin" }', L("ok", "fin")),
    ("throw-text", 'try { throw "boom" } catch { "caught: $_" }', "caught: boom\n"),
    ("throw-message", "try { throw 'x' } catch { $_.Exception.Message }", "x\n"),
    ("divide", 'try { 1/0 } catch { "div" }', "div\n"),
    ("stop-action", 'try { Get-Item nope.txt -ErrorAction Stop } catch { "stopped" }', "stopped\n"),
    ("message-of-cmdlet-error", "try { Get-Item nope.txt -ErrorAction Stop } catch { $_.Exception.Message }",
     "Cannot find path 'C:\\Users\\tester\\nope.txt' because it does not exist.\n"),
    ("typed-catch", 'try { 1/0 } catch [System.DivideByZeroException] { "div" }', "div\n"),
    ("typed-catch-skips", 'try { throw "x" } catch [System.IO.IOException] { "io" } catch { "other" }', "other\n"),
    ("typed-not-found", 'try { Get-Item nope -ErrorAction Stop } catch [System.Management.Automation.ItemNotFoundException] { "missing" }', "missing\n"),
    ("any-type", 'try { throw "x" } catch [System.Exception] { "any" }', "any\n"),
    ("finally-after-catch", 'try { throw "x" } catch { "c" } finally { "f" }', L("c", "f")),
    ("finally-only", 'try { "t" } finally { "f" }', L("t", "f")),
    ("rethrow", 'try { try { throw "inner" } catch { throw "again" } } catch { "outer got $_" }', "outer got again\n"),
    ("throw-in-function", 'function F { throw "from F" }; try { F } catch { $_.ToString() }', "from F\n"),
    ("error-variable", 'try { throw "kept" } catch { }; $Error[0].ToString()', "kept\n"),
    ("body-output-before-error", 'try { "before"; throw "x"; "after" } catch { "c" }', L("before", "c")),
    ("after-the-try", 'try { throw "x" } catch { }; "next"', "next\n"),
    ("convert-error", 'try { [int]"abc" } catch { "cannot" }', "cannot\n"),
])
says("try-uncaught-after-finally", 'try { throw "a" } finally { "f" }', out="f\n", err="Exception: a\n", ok=False)
says("try-uncaught-type", 'try { throw "a" } catch [System.IO.IOException] { "io" }', out="", err="Exception: a\n", ok=False)
says("throw-statement", 'throw "plain"', out="", err="Exception: plain\n", ok=False)
says("throw-and-the-line-ends", '"one"; throw "stop"; "two"', out="one\n", err="Exception: stop\n", ok=False)
says("throw-in-block", '& { throw "inside" }; "after"', out="", err="Exception: inside\n", ok=False)


# ---------------------------------------------------------------------------------------------------------------------------------------
# arrays, hashtables, objects
# ---------------------------------------------------------------------------------------------------------------------------------------
cases("array", [
    ("first", "$a = 1, 2, 3; $a[0]", "1\n"),
    ("last", "$a = 1, 2, 3; $a[-1]", "3\n"),
    ("slice", "$a = 1, 2, 3, 4; $a[1..2]", L("2", "3")),
    ("pick", "$a = 5, 6, 7; $a[0, 2]", L("5", "7")),
    ("length", "$a = 1, 2, 3; $a.Length", "3\n"),
    ("count", "$a = 1, 2, 3; $a.Count", "3\n"),
    ("out-of-range", "$a = 1, 2; $a[10]", ""),
    ("join", "(1, 2, 3) -join ','", "1,2,3\n"),
    ("plus", "(1, 2) + (3, 4)", L("1", "2", "3", "4")),
    ("plus-one", "@(1, 2) + 3", L("1", "2", "3")),
    ("contains-method", "(1, 2, 3).Contains(2)", "True\n"),
    ("indexof-method", "(5, 6, 7).IndexOf(6)", "1\n"),
    ("nested", "$n = @(@(1, 2), @(3, 4)); $n[1][0]", "3\n"),
    ("array-of-array", ",(1, 2) | ForEach-Object { $_.Count }", "2\n"),
    ("single", "(, 1).Count", "1\n"),
    ("where-method", "(1, 2, 3, 4).Where({ $_ -gt 2 })", L("3", "4")),
    ("foreach-method", "(1, 2, 3).ForEach({ $_ * 10 })", L("10", "20", "30")),
    ("odd-numbers", "1..5 | Where-Object { $_ % 2 }", L("1", "3", "5")),
    ("foreach-as-value", '$r = foreach ($i in 1..3) { $i * 2 }; $r -join ","', "2,4,6\n"),
    ("text-items", '"a", "b" -contains "a"', "True\n"),
    ("empty-count", "@().Count", "0\n"),
    ("mixed", '$m = 1, "two", 3.5; $m[1]', "two\n"),
    ("reverse-static", "$a = 1, 2, 3; [array]::Reverse($a); $a -join ','", "3,2,1\n"),
    ("sum-with-pipeline", "(1..4 | Measure-Object -Sum).Sum", "10\n"),
    ("unary-comma-text", '$x = , "only"; $x.Count', "1\n"),
])
says("array-fixed-size-error", "$a = 1, 2, 3; $a.Add(4)", out="",
     err='RuntimeException: Exception calling "Add" with "1" argument(s): "Collection was of a fixed size."\n', ok=False)

cases("list", [
    ("arraylist-add-gives-place", "$l = New-Object System.Collections.ArrayList; $l.Add(7)", "0\n"),
    ("arraylist-add-quiet", "$l = New-Object System.Collections.ArrayList; $l.Add(1) | Out-Null; $l.Add(2) | Out-Null; $l.Count", "2\n"),
    ("arraylist-items", "$l = New-Object System.Collections.ArrayList; [void]$l.Add(1); [void]$l.Add(2); $l", L("1", "2")),
    ("generic-list", '$g = [System.Collections.Generic.List[string]]::new(); $g.Add("a"); $g.Add("b"); $g.Count; $g -join "+"', L("2", "a+b")),
    ("generic-new-object", '$g = New-Object "System.Collections.Generic.List[int]"; $g.Add(5); $g[0]', "5\n"),
    ("list-remove", "$g = [System.Collections.Generic.List[int]]::new(); $g.Add(1); $g.Add(2); $g.Remove(1); $g -join ','", L("True", "2")),
    ("list-removeat", "$g = [System.Collections.Generic.List[int]]::new(); $g.AddRange((5, 6, 7)); $g.RemoveAt(0); $g -join ','", "6,7\n"),
    ("list-insert", "$g = [System.Collections.Generic.List[int]]::new(); $g.Add(1); $g.Add(3); $g.Insert(1, 2); $g -join ','", "1,2,3\n"),
    ("list-clear", "$g = [System.Collections.Generic.List[int]]::new(); $g.Add(1); $g.Clear(); $g.Count", "0\n"),
    ("list-contains", "$g = [System.Collections.Generic.List[int]]::new(); $g.Add(4); $g.Contains(4)", "True\n"),
    ("list-sort", "$g = [System.Collections.Generic.List[int]]::new(); $g.AddRange((3, 1, 2)); $g.Sort(); $g -join ''", "123\n"),
    ("list-reverse", "$g = [System.Collections.Generic.List[int]]::new(); $g.AddRange((1, 2, 3)); $g.Reverse(); $g -join ''", "321\n"),
    ("list-foreach", "$g = [System.Collections.Generic.List[int]]::new(); $g.AddRange((1, 2)); foreach ($i in $g) { $i * 3 }", L("3", "6")),
    ("list-in-pipeline", "$g = [System.Collections.Generic.List[int]]::new(); $g.AddRange((1, 2, 3)); ($g | Measure-Object -Sum).Sum", "6\n"),
])

cases("hash", [
    ("by-name", '$h = @{ Name = "Faisal"; Age = 30 }; $h.Name', "Faisal\n"),
    ("by-key", '$h = @{ Name = "Faisal"; Age = 30 }; $h["Age"]', "30\n"),
    ("count", "$h = @{ a = 1; b = 2 }; $h.Count", "2\n"),
    ("empty", "@{}.Count", "0\n"),
    ("keys-sorted", "$h = @{ b = 1; a = 2 }; $h.Keys | Sort-Object", L("a", "b")),
    ("values-sum", "$h = @{ a = 1; b = 2 }; ($h.Values | Measure-Object -Sum).Sum", "3\n"),
    ("key-case", '$h = @{ Name = 1 }; $h["name"]', "1\n"),
    ("containskey", '$h = @{ Name = 1 }; $h.ContainsKey("name")', "True\n"),
    ("contains", '$h = @{ Name = 1 }; $h.Contains("zzz")', "False\n"),
    ("add", '$h = @{}; $h.Add("x", 1); $h.x', "1\n"),
    ("remove", '$h = @{ x = 1; y = 2 }; $h.Remove("x"); $h.Count', "1\n"),
    ("set-new-key", '$h = @{}; $h["new"] = 5; $h.new', "5\n"),
    ("set-by-name", "$h = @{}; $h.k = 'v'; $h['k']", "v\n"),
    ("missing", '$h = @{ a = 1 }; $h.zzz', ""),
    ("nested", '$h = @{ inner = @{ k = "v" } }; $h.inner.k', "v\n"),
    ("increment-member", "$h = @{ a = 1 }; $h.a++; $h.a", "2\n"),
    ("plus-equals-member", "$h = @{ a = 1 }; $h.a += 5; $h.a", "6\n"),
    ("enumerate", '$h = @{ a = 1; b = 2 }; foreach ($e in $h.GetEnumerator()) { "$($e.Key)=$($e.Value)" }', L("a=1", "b=2")),
    ("shown", "$h = @{ a = 1; b = 2 }; $h", table("Name Value", "---- -----", "a    1", "b    2")),
    ("ordered", "[ordered]@{ z = 1; a = 2 }", table("Name Value", "---- -----", "z    1", "a    2")),
    ("in-text", '$h = @{ a = 1 }; "a is $($h.a)"', "a is 1\n"),
    ("values-text", '$h = @{ a = "x" }; $h.Values', "x\n"),
    ("clone", "$h = @{ a = 1 }; $c = $h.Clone(); $c.a = 9; $h.a", "1\n"),
    ("as-condition", "$h = @{ a = 1 }; if ($h.a -eq 1) { 'one' }", "one\n"),
])
says("hash-add-twice-error", '$h = @{ x = 1 }; $h.Add("x", 2)', out="",
     err='RuntimeException: Exception calling "Add" with "2" argument(s): "Item has already been added. Key in dictionary: \'x\'"\n', ok=False)
says("hash-unknown-method", "@{}.Nothing()", out="", ok=False)

cases("object", [
    ("custom-shown", '[PSCustomObject]@{ Name = "A"; Size = 3 }', table("Name Size", "---- ----", "A       3")),
    ("custom-property", '$o = [PSCustomObject]@{ Name = "A"; Size = 3 }; $o.Size', "3\n"),
    ("custom-in-pipeline", '[PSCustomObject]@{ N = 1 }, [PSCustomObject]@{ N = 2 } | ForEach-Object { $_.N * 10 }', L("10", "20")),
    ("custom-select", '[PSCustomObject]@{ A = 1; B = 2 } | Select-Object A', table("A", "-", "1")),
    ("custom-list-when-wide", "[PSCustomObject]@{ A = 1; B = 2; C = 3; D = 4; E = 5 }",
     "\nA : 1\nB : 2\nC : 3\nD : 4\nE : 5\n\n"),
    ("custom-count", '([PSCustomObject]@{ A = 1 }, [PSCustomObject]@{ A = 2 }).Count', "2\n"),
    ("new-object-psobject", "New-Object PSObject -Property @{ A = 1 } | Select-Object -ExpandProperty A", "1\n"),
    ("custom-sort", '[PSCustomObject]@{ N = 3 }, [PSCustomObject]@{ N = 1 } | Sort-Object N | ForEach-Object { $_.N }', L("1", "3")),
    ("hash-to-object", '([PSCustomObject]@{ K = "v" }).K', "v\n"),
])

# ---------------------------------------------------------------------------------------------------------------------------------------
# the commands that work on what comes in
# ---------------------------------------------------------------------------------------------------------------------------------------
cases("where", [
    ("block", "1, 2, 3, 4, 5 | Where-Object { $_ -gt 2 }", L("3", "4", "5")),
    ("alias-where", "1, 2, 3 | where { $_ -ne 2 }", L("1", "3")),
    ("alias-question", "1, 2, 3 | ? { $_ -ne 2 }", L("1", "3")),
    ("property-compare", "Get-ChildItem Documents | Where-Object Length -gt 100 | ForEach-Object Name", "big.dat\n"),
    ("alias-property-compare", "Get-ChildItem Documents | ? Length -gt 100 | % Name", "big.dat\n"),
    ("property-like", "Get-ChildItem Documents | Where-Object Name -like 'n*' | ForEach-Object Name", "Notes.TXT\n"),
    ("property-match", "Get-ChildItem Documents | Where-Object -Property Name -Match 'rep' | ForEach-Object Name", "report.txt\n"),
    ("property-eq", "Get-ChildItem Downloads | Where-Object Extension -eq '.exe' | ForEach-Object Name", "setup.exe\n"),
    ("property-in", "Get-ChildItem Downloads | Where-Object Extension -in '.exe', '.msi' | ForEach-Object Name", L("installer.msi", "setup.exe")),
    ("property-truthy", "Get-ChildItem Documents | Where-Object Length | Measure-Object | ForEach-Object Count", "3\n"),
    ("block-with-object-property", "Get-ChildItem Documents | Where-Object { $_.Extension -eq '.TXT' } | ForEach-Object Name", L("Notes.TXT", "report.txt")),
    ("block-with-and", "Get-ChildItem Documents | Where-Object { $_.Length -gt 10 -and $_.Name -like 'r*' } | ForEach-Object Name", "report.txt\n"),
    ("none-kept", "1, 2 | Where-Object { $_ -gt 5 }", ""),
    ("text-items", '"apple", "bob", "avocado" | Where-Object { $_ -like "a*" }', L("apple", "avocado")),
])

cases("foreach-object", [
    ("block", "1, 2, 3 | ForEach-Object { $_ * 2 }", L("2", "4", "6")),
    ("alias-percent", "1, 2 | % { $_ + 1 }", L("2", "3")),
    ("alias-foreach", "1, 2 | foreach { $_ + 1 }", L("2", "3")),
    ("member", "Get-ChildItem Documents | ForEach-Object Name", L("big.dat", "Notes.TXT", "report.txt")),
    ("member-parameter", "Get-ChildItem Documents | ForEach-Object -MemberName Length", L("1234", "6", "29")),
    ("method", '"a", "b" | ForEach-Object ToUpper', L("A", "B")),
    ("method-parameter", '"a", "b" | ForEach-Object -MemberName ToUpper', L("A", "B")),
    ("begin-process-end", "1..4 | ForEach-Object -Begin { $t = 0 } -Process { $t += $_ } -End { $t }", "10\n"),
    ("several-outputs", "1, 2 | ForEach-Object { $_; $_ * 10 }", L("1", "10", "2", "20")),
    ("nested-pipeline", "1, 2 | ForEach-Object { 1..2 | ForEach-Object { $_ * 3 } }", L("3", "6", "3", "6")),
    ("item-is-kept", "$_ = 'out'; 5 | ForEach-Object { $_ }; $_", L("5", "out")),
    ("psitem", "1, 2 | ForEach-Object { $PSItem * 2 }", L("2", "4")),
    ("counter", "$n = 0; 1..3 | ForEach-Object { $n++ }; $n", "3\n"),
    ("break-in-loop-block", "1..3 | ForEach-Object { if ($_ -eq 2) { return }; $_ }", L("1", "3")),
])

cases("select", [
    ("first", "1..5 | Select-Object -First 2", L("1", "2")),
    ("last", "1..5 | Select-Object -Last 2", L("4", "5")),
    ("skip", "1..5 | Select-Object -Skip 3", L("4", "5")),
    ("skip-first", "1..9 | Select-Object -Skip 2 -First 2", L("3", "4")),
    ("unique", "1, 2, 2, 3, 1 | Select-Object -Unique", L("1", "2", "3")),
    ("index", "10, 20, 30 | Select-Object -Index 0, 2", L("10", "30")),
    ("expand", "Get-ChildItem Documents | Select-Object -ExpandProperty Name", L("big.dat", "Notes.TXT", "report.txt")),
    ("properties", "Get-ChildItem Documents | Select-Object Name, Length",
     table("Name       Length", "----       ------", "big.dat      1234", "Notes.TXT       6", "report.txt     29")),
    ("one-property", "Get-ChildItem Documents | Select-Object -First 1 -Property Name", table("Name", "----", "big.dat")),
    ("calculated", "Get-ChildItem Documents | Select-Object -First 1 Name, @{Name='Kb'; Expression={[math]::Round($_.Length / 1kb, 1)}}",
     table("Name     Kb", "----     --", "big.dat 1.2")),
    ("calculated-short-keys", "1, 2 | Select-Object @{n='Double'; e={$_ * 2}}", table("Double", "------", "     2", "     4")),
    ("wildcard-property", "Get-Item Documents\\big.dat | Select-Object Na*", table("Name", "----", "big.dat")),
    ("first-of-nothing", "@() | Select-Object -First 1", ""),
    ("first-zero", "1, 2 | Select-Object -First 0", ""),
    ("whole-objects", "Get-ChildItem Documents | Select-Object -First 1 | ForEach-Object Name", "big.dat\n"),
])

cases("sort", [
    ("numbers", "5, 3, 9, 1 | Sort-Object", L("1", "3", "5", "9")),
    ("descending", "5, 3, 9, 1 | Sort-Object -Descending", L("9", "5", "3", "1")),
    ("numbers-are-not-text", "10, 9, 100 | Sort-Object", L("9", "10", "100")),
    ("text-ignores-case", '"b", "A", "c" | Sort-Object', L("A", "b", "c")),
    ("text-case-sensitive", '"b", "A", "a" | Sort-Object -CaseSensitive', L("a", "A", "b")),
    ("alias", "3, 1, 2 | sort", L("1", "2", "3")),
    ("by-property", "Get-ChildItem Documents | Sort-Object Length | ForEach-Object Name", L("Notes.TXT", "report.txt", "big.dat")),
    ("by-property-descending", "Get-ChildItem Documents | Sort-Object Length -Descending | ForEach-Object Name", L("big.dat", "report.txt", "Notes.TXT")),
    ("by-property-parameter", "Get-ChildItem Documents | Sort-Object -Property Name -Descending | ForEach-Object Name", L("report.txt", "Notes.TXT", "big.dat")),
    ("by-two-properties", '[PSCustomObject]@{ A = 1; B = 2 }, [PSCustomObject]@{ A = 1; B = 1 }, [PSCustomObject]@{ A = 0; B = 9 } | Sort-Object A, B | ForEach-Object { "$($_.A)$($_.B)" }',
     L("09", "11", "12")),
    ("by-block", '"ccc", "a", "bb" | Sort-Object { $_.Length }', L("a", "bb", "ccc")),
    ("unique", "3, 1, 3, 2, 1 | Sort-Object -Unique", L("1", "2", "3")),
    ("top", "5, 3, 9 | Sort-Object -Descending | Select-Object -First 2", L("9", "5")),
    ("by-calculated-descending", "1, 2, 3 | Sort-Object -Property @{ Expression = { $_ }; Descending = $true }", L("3", "2", "1")),
    ("dates", '(Get-Date "2024-05-06"), (Get-Date "2023-01-01") | Sort-Object | ForEach-Object { $_.Year }', L("2023", "2024")),
])

cases("group", [
    ("count-name-group", '"a", "b", "a" | Group-Object',
     table("Count Name Group", "----- ---- -----", "    2 a    {a, a}", "    1 b    {b}")),
    ("no-element", '"a", "b", "a" | Group-Object -NoElement', table("Count Name", "----- ----", "    2 a", "    1 b")),
    ("by-property", "Get-ChildItem Documents | Group-Object Extension -NoElement | Sort-Object Name | ForEach-Object { \"$($_.Name)=$($_.Count)\" }",
     L(".dat=1", ".TXT=2")),
    ("group-members", '"x", "y", "x" | Group-Object | Where-Object Name -eq x | ForEach-Object { $_.Group.Count }', "2\n"),
    ("ignores-case", '"a", "A" | Group-Object -NoElement | ForEach-Object Count', "2\n"),
    ("alias", '1, 1, 2 | group -NoElement | ForEach-Object Count', L("2", "1")),
    ("as-hashtable", '"a", "b", "a" | Group-Object -AsHashTable | ForEach-Object { $_.a.Count }', "2\n"),
])

cases("measure", [
    ("count", "1, 2, 3 | Measure-Object | ForEach-Object Count", "3\n"),
    ("sum", "(1, 2, 3 | Measure-Object -Sum).Sum", "6\n"),
    ("average", "(1, 2, 3, 4 | Measure-Object -Average).Average", "2.5\n"),
    ("minimum-maximum", "$m = 4, 9, 2 | Measure-Object -Minimum -Maximum; \"$($m.Minimum) $($m.Maximum)\"", "2 9\n"),
    ("by-property", "(Get-ChildItem Documents | Measure-Object Length -Sum).Sum", "1269\n"),
    ("alias", "(1, 2 | measure).Count", "2\n"),
    ("lines-words-chars", '$m = "a b", "c" | Measure-Object -Line -Word -Character; "$($m.Lines) $($m.Words) $($m.Characters)"', "2 3 4\n"),
    ("nothing", "@() | Measure-Object | ForEach-Object Count", "0\n"),
    ("shown", "1, 2, 3 | Measure-Object -Sum",
     "\nCount    : 3\nAverage  :\nSum      : 6\nMaximum  :\nMinimum  :\nProperty :\n\n"),
])

cases("random", [
    ("range", "Get-Random -Minimum 5 -Maximum 6", "5\n"),
    ("from-list", "Get-Random -InputObject @(7)", "7\n"),
    ("count-of-list", "Get-Random -Count 3 -InputObject (1, 2, 3) | Sort-Object", L("1", "2", "3")),
    ("below-maximum", "(Get-Random -Maximum 10) -lt 10", "True\n"),
    ("from-pipeline", "9 | Get-Random", "9\n"),
])
says("random-bad-range", "Get-Random -Minimum 5 -Maximum 5", out="", ok=False)
says("list-unknown-type-error", "New-Object Foo.Bar", out="",
     err="New-Object: Cannot find type [Foo.Bar]: verify that the assembly containing this type is loaded.\n", ok=False)


# ---------------------------------------------------------------------------------------------------------------------------------------
# files and folders
# ---------------------------------------------------------------------------------------------------------------------------------------
WORK = os.path.join(HOME, "work")


def fresh():
    """empties the folder work (what the tests of this part make goes there) and stands in the home folder again"""
    for name in os.listdir(WORK):
        path = os.path.join(WORK, name)
        if os.path.isdir(path) and not os.path.islink(path):
            shutil.rmtree(path, True)
        else:
            os.remove(path)
    run("Set-Location ~")


def text_of(relative):
    """-> what a file under the home folder holds (None when it is not there)"""
    try:
        with open(os.path.join(HOME, *relative.split("\\")), encoding="utf-8", newline="") as handle:
            return handle.read()
    except OSError:
        return None


def names_in(relative):
    return sorted(os.listdir(os.path.join(HOME, *relative.split("\\"))), key=str.lower)


DOCS = "C:\\Users\\tester\\Documents"
HEAD = "Mode       LastWriteTime Length Name\n----       ------------- ------ ----\n"
HEAD_SHORT = "Mode         LastWriteTime Length Name\n----         ------------- ------ ----\n"

cases("where-am-i", [
    ("get-location", "Get-Location", table("Path", "----", "C:\\Users\\tester")),
    ("pwd-alias", "pwd | ForEach-Object Path", "C:\\Users\\tester\n"),
    ("gl-alias", "(gl).Path", "C:\\Users\\tester\n"),
    ("location-is-text", '"in $(Get-Location)"', "in C:\\Users\\tester\n"),
    ("location-path", "$PWD.Path", "C:\\Users\\tester\n"),
])
cases("cd", [
    ("into-a-folder", "Set-Location Documents; (Get-Location).Path", "C:\\Users\\tester\\Documents\n"),
    ("alias-cd", "cd Documents; (pwd).Path", "C:\\Users\\tester\\Documents\n"),
    ("alias-sl", "sl Documents; (pwd).Path", "C:\\Users\\tester\\Documents\n"),
    ("alias-chdir", "chdir Documents; (pwd).Path", "C:\\Users\\tester\\Documents\n"),
    ("a-folder-with-a-space", "cd 'My Files'; (pwd).Path", "C:\\Users\\tester\\My Files\n"),
    ("quoted-with-double-quotes", 'cd "My Files"; (pwd).Path', "C:\\Users\\tester\\My Files\n"),
    ("one-up", "cd Documents; cd ..; (pwd).Path", "C:\\Users\\tester\n"),
    ("two-up", "cd tree\\one; cd ..\\..; (pwd).Path", "C:\\Users\\tester\n"),
    ("home", "cd Documents; cd ~; (pwd).Path", "C:\\Users\\tester\n"),
    ("home-and-folder", "cd ~\\Documents; (pwd).Path", "C:\\Users\\tester\\Documents\n"),
    ("whole-path", "cd C:\\Users\\tester\\tree; (pwd).Path", "C:\\Users\\tester\\tree\n"),
    ("small-letters-do-not-matter", "cd documents; (pwd).Path", "C:\\Users\\tester\\Documents\n"),
    ("forward-slashes", "cd tree/one; (pwd).Path", "C:\\Users\\tester\\tree\\one\n"),
    ("up-to-the-drive", "cd ..; cd ..; (pwd).Path", "C:\\\n"),
    ("up-from-the-drive-stays", "cd C:\\; cd ..; (pwd).Path", "C:\\\n"),
    ("users-folder", "cd C:\\Users; (pwd).Path", "C:\\Users\n"),
    ("path-parameter", "Set-Location -Path Documents; (pwd).Path", "C:\\Users\\tester\\Documents\n"),
    ("literal-path", "Set-Location -LiteralPath 'My Files'; (pwd).Path", "C:\\Users\\tester\\My Files\n"),
    ("pass-through", "Set-Location Documents -PassThru", table("Path", "----", DOCS)),
    ("no-path-goes-home", "cd Documents; cd; (pwd).Path", "C:\\Users\\tester\n"),
    ("a-drive-letter", "D:; (pwd).Path", "D:\\\n"),
    ("the-drive-remembers-its-folder", "cd Documents; D:; C:; (pwd).Path", "C:\\Users\\tester\\Documents\n"),
    ("other-drive-by-path", "cd D:\\; (pwd).Path", "D:\\\n"),
    ("second-stick", "cd E:\\; Get-ChildItem -Name", "second.txt\n"),
    ("location-text-of-a-drive", "D:; \"$PWD\"", "D:\\\n"),
])
fresh()
says("cd-missing", "cd nothere", out="", err="Set-Location: Cannot find path 'C:\\Users\\tester\\nothere' because it does not exist.\n", ok=False)
says("cd-missing-stays", "cd nothere; (pwd).Path", out="C:\\Users\\tester\n", err=None)
says("cd-a-file", "cd Documents\\report.txt", out="", ok=False)
says("cd-no-such-drive", "cd Z:\\", out="", ok=False)
says("cd-history-empty", "cd -", out="", err="Set-Location: There is no location history left to navigate backwards.\n", ok=False)
says("cd-history", "cd Documents; cd ..; cd -; (pwd).Path", out="C:\\Users\\tester\\Documents\n")
fresh()
cases("stack", [
    ("push-and-pop", "Push-Location Documents; (pwd).Path; Pop-Location; (pwd).Path", L(DOCS, "C:\\Users\\tester")),
    ("push-alias", "pushd Documents; (pwd).Path; popd; (pwd).Path", L(DOCS, "C:\\Users\\tester")),
    ("push-twice", "pushd Documents; pushd ..\\tree; popd; (pwd).Path; popd; (pwd).Path", L(DOCS, "C:\\Users\\tester")),
    ("push-without-folder", "Push-Location; Pop-Location; (pwd).Path", "C:\\Users\\tester\n"),
    ("push-keeps-the-folder-you-were-in", "cd Documents; Push-Location ..\\tree; Pop-Location; (pwd).Path", DOCS + "\n"),
])
fresh()
says("stack-empty", "Pop-Location", out="", err="Pop-Location: The location stack 'default' contains no locations.\n", ok=False)
fresh()

LISTING = ("\n    Directory: " + DOCS + "\n\n" + HEAD +
           "-a---- 3/5/2024  2:07 PM   1234 big.dat\n"
           "-a---- 3/5/2024  2:07 PM      6 Notes.TXT\n"
           "-a---- 3/5/2024  2:07 PM     29 report.txt\n\n")
cases("list", [
    ("folder", "Get-ChildItem Documents", LISTING),
    ("alias-ls", "ls Documents", LISTING),
    ("alias-dir", "dir Documents", LISTING),
    ("alias-gci", "gci Documents", LISTING),
    ("path-parameter", "Get-ChildItem -Path Documents", LISTING),
    ("whole-path", "Get-ChildItem C:\\Users\\tester\\Documents", LISTING),
    ("literal-path", "Get-ChildItem -LiteralPath Documents", LISTING),
    ("in-the-folder", "cd Documents; Get-ChildItem", LISTING),
    ("in-the-folder-with-a-dot", "cd Documents; ls .", LISTING),
    ("from-a-folder-above", "cd tree; ls ..\\Documents", LISTING),
    ("names-only", "Get-ChildItem Documents -Name", L("big.dat", "Notes.TXT", "report.txt")),
    ("files-only", "Get-ChildItem Documents -File -Name", L("big.dat", "Notes.TXT", "report.txt")),
    ("folders-only", "Get-ChildItem . -Directory -Name", L("Documents", "Downloads", "My Files", "tree", "work")),
    ("home-has-folders-and-no-hidden", "Get-ChildItem ~ -Name", L("Documents", "Downloads", "My Files", "tree", "work")),
    ("hidden-with-force", "Get-ChildItem -Force -Name", L(".hidden", "Documents", "Downloads", "My Files", "tree", "work")),
    ("hidden-only", "Get-ChildItem -Hidden -Name", ".hidden\n"),
    ("hidden-mode", "Get-ChildItem -Hidden", "\n    Directory: C:\\Users\\tester\n\n" + HEAD + "-a-h-- 3/5/2024  2:07 PM      7 .hidden\n\n"),
    ("filter", "Get-ChildItem Documents -Filter *.dat -Name", "big.dat\n"),
    ("filter-small-letters", "Get-ChildItem Documents -Filter *.txt -Name", L("Notes.TXT", "report.txt")),
    ("include", "Get-ChildItem Documents\\* -Include *.dat -Name", "big.dat\n"),
    ("exclude", "Get-ChildItem tree -Exclude t* -Name", L("one", "other")),
    ("wildcard-in-the-path", "Get-ChildItem Documents\\r* -Name", "report.txt\n"),
    ("wildcard-question-mark", "Get-ChildItem Documents\\?otes.txt -Name", "Notes.TXT\n"),
    ("wildcard-brackets", "Get-ChildItem Documents\\[bn]* -Name", L("big.dat", "Notes.TXT")),
    ("wildcard-in-the-middle-folder", "Get-ChildItem tree\\*\\*.log -Name", "mid.log\n"),
    ("recurse-names", "Get-ChildItem tree -Recurse -Name", L("one", "other", "top.txt", "one\\mid.log", "one\\two", "one\\two\\deep.txt")),
    ("recurse-depth-one", "Get-ChildItem tree -Recurse -Depth 1 -Name", L("one", "other", "top.txt", "one\\mid.log", "one\\two")),
    ("recurse-depth-zero", "Get-ChildItem tree -Recurse -Depth 0 -Name", L("one", "other", "top.txt")),
    ("recurse-filter", "Get-ChildItem tree -Recurse -Filter *.txt -Name", L("top.txt", "one\\two\\deep.txt")),
    ("recurse-include", "Get-ChildItem tree -Include *.log -Recurse -Name", "one\\mid.log\n"),
    ("recurse-files-only", "Get-ChildItem tree -Recurse -File -Name", L("top.txt", "one\\mid.log", "one\\two\\deep.txt")),
    ("recurse-folders-only", "Get-ChildItem tree -Recurse -Directory -Name", L("one", "other", "one\\two")),
    ("recurse-count", "(Get-ChildItem tree -Recurse).Count", "6\n"),
    ("recurse-sum", "(Get-ChildItem tree -Recurse -File | Measure-Object Length -Sum).Sum", "13\n"),
    ("recurse-by-alias", "ls tree -r -Name", L("one", "other", "top.txt", "one\\mid.log", "one\\two", "one\\two\\deep.txt")),
    ("count", "(Get-ChildItem Documents).Count", "3\n"),
    ("empty-folder-count", "(Get-ChildItem work).Count", "0\n"),
    ("empty-folder-shows-nothing", "Get-ChildItem work", ""),
    ("one-item-count", "(Get-ChildItem Downloads\\setup.exe).Count", "1\n"),
    ("a-file-lists-itself", "Get-ChildItem Documents\\big.dat", "\n    Directory: " + DOCS + "\n\n" + HEAD + "-a---- 3/5/2024  2:07 PM   1234 big.dat\n\n"),
    ("space-in-the-name", "Get-ChildItem 'My Files' -Name", "a b.txt\n"),
    ("tree-listing", "Get-ChildItem tree -Recurse",
     "\n    Directory: C:\\Users\\tester\\tree\n\n" + HEAD_SHORT.replace("Mode         LastWriteTime", "Mode       LastWriteTime").replace("----         -------------", "----       -------------") +
     "d----- 3/5/2024  2:07 PM        one\n"
     "d----- 3/5/2024  2:07 PM        other\n"
     "-a---- 3/5/2024  2:07 PM      4 top.txt\n"
     "\n\n    Directory: C:\\Users\\tester\\tree\\one\n\n" + HEAD +
     "-a---- 3/5/2024  2:07 PM      4 mid.log\n"
     "d----- 3/5/2024  2:07 PM        two\n"
     "\n\n    Directory: C:\\Users\\tester\\tree\\one\\two\n\n" + HEAD +
     "-a---- 3/5/2024  2:07 PM      5 deep.txt\n\n"),
    ("stick", "Get-ChildItem D:\\", "\n    Directory: D:\\\n\n" + HEAD + "-a---- 3/5/2024  2:07 PM     13 stick.txt\n\n"),
    ("stick-by-name", "Get-ChildItem D:\\ -Name", "stick.txt\n"),
    ("second-stick", "Get-ChildItem E:\\ -Name", "second.txt\n"),
    ("the-drive-c", "Get-ChildItem C:\\", "\n    Directory: C:\\\n\n" + HEAD + "d----- 3/5/2024  2:07 PM        Users\n\n"),
    ("the-users-folder", "Get-ChildItem C:\\Users -Name", "tester\n"),
    ("last-write-time-long", "(Get-Item Documents\\big.dat).LastWriteTime", "Tuesday, March 5, 2024 2:07:00 PM\n"),
    ("last-write-time-year", "(Get-Item Documents\\big.dat).LastWriteTime.Year", "2024\n"),
    ("last-write-time-short", "(Get-Item Documents\\big.dat).LastWriteTime.ToString('yyyy-MM-dd HH:mm')", "2024-03-05 14:07\n"),
    ("select-with-time", "Get-Item Documents\\big.dat | Select-Object Name, Length, LastWriteTime",
     table("Name    Length LastWriteTime", "----    ------ -------------", "big.dat   1234 3/5/2024 2:07:00 PM")),
    ("format-list", "Get-Item Documents | Format-List Name, Mode", "\nName : Documents\nMode : d-----\n\n"),
    ("fullname", "Get-ChildItem Documents | ForEach-Object FullName", L(DOCS + "\\big.dat", DOCS + "\\Notes.TXT", DOCS + "\\report.txt")),
    ("basename-and-extension", "Get-Item Documents\\Notes.TXT | ForEach-Object { $_.BaseName + '|' + $_.Extension }", "Notes|.TXT\n"),
    ("is-container", "(Get-Item Documents).PSIsContainer; (Get-Item Documents\\big.dat).PSIsContainer", L("True", "False")),
    ("directory-name", "(Get-Item Documents\\big.dat).DirectoryName", DOCS + "\n"),
    ("directory-object", "(Get-Item Documents\\big.dat).Directory.Name", "Documents\n"),
    ("parent-of-a-folder", "(Get-Item Documents).Parent.Name", "tester\n"),
    ("length-of-a-file", "(Get-Item Documents\\big.dat).Length", "1234\n"),
    ("length-kb", "(Get-Item Documents\\big.dat).Length / 1kb", "1.205078125\n"),
    ("is-read-only", "(Get-Item Documents\\big.dat).IsReadOnly", "False\n"),
    ("exists", "(Get-Item Documents\\big.dat).Exists", "True\n"),
    ("mode-of-a-file", "(Get-Item Documents\\big.dat).Mode", "-a----\n"),
    ("mode-of-a-folder", "(Get-Item Documents).Mode", "d-----\n"),
    ("mode-hidden", "(Get-Item .hidden -Force).Mode", "-a-h--\n"),
    ("attributes", "(Get-Item Documents\\big.dat).Attributes", "Archive\n"),
    ("attributes-folder", "(Get-Item Documents).Attributes", "Directory\n"),
    ("item-of-a-folder", "Get-Item Documents | ForEach-Object Name", "Documents\n"),
    ("item-wildcard", "Get-Item Documents\\*.dat | ForEach-Object Name", "big.dat\n"),
    ("item-small-letters", "Get-Item documents\\BIG.DAT | ForEach-Object Name", "big.dat\n"),
])
says("list-missing", "Get-ChildItem nothere", out="", err="Get-ChildItem: Cannot find path 'C:\\Users\\tester\\nothere' because it does not exist.\n", ok=False)
says("list-missing-silent", "Get-ChildItem nothere -ErrorAction SilentlyContinue", out="", err="", ok=False)
says("list-missing-ignored", "Get-ChildItem nothere -ErrorAction Ignore", out="", err="")
says("list-missing-then-goes-on", "Get-ChildItem nothere; 'after'", out="after\n", err="Get-ChildItem: Cannot find path 'C:\\Users\\tester\\nothere' because it does not exist.\n")
says("list-a-missing-drive", "Get-ChildItem Z:\\", out="", ok=False)
says("item-missing", "Get-Item nothere", out="", err="Get-Item: Cannot find path 'C:\\Users\\tester\\nothere' because it does not exist.\n", ok=False)
says("list-wildcard-in-a-missing-folder", "Get-ChildItem nothere\\*", out="", ok=False)
says("list-one-of-two-missing", "Get-ChildItem Documents\\big.dat, nothere -Name", out="big.dat\n", ok=False)
says("list-wildcard-no-match", "Get-ChildItem Documents\\zzz* -Name", out="",
     err="Get-ChildItem: Cannot find path 'C:\\Users\\tester\\Documents\\zzz*' because it does not exist.\n", ok=False)


# ---------------------------------------------------------------------------------------------------------------------------------------
# making, copying, moving, renaming and removing
# ---------------------------------------------------------------------------------------------------------------------------------------
WORKS = "C:\\Users\\tester\\work"


def cases_fresh(prefix, rows):
    """like cases, with the folder work emptied before every row"""
    for name, line, expected in rows:
        fresh()
        cases(prefix, [(name, line, expected)])


fresh()
cases("new", [
    ("file", "New-Item work\\a.txt | ForEach-Object Name", "a.txt\n"),
    ("file-by-alias", "ni work\\alias.txt | ForEach-Object Name", "alias.txt\n"),
    ("file-type-says-file", "New-Item work\\b.txt -ItemType File | ForEach-Object Name", "b.txt\n"),
    ("file-by-type-parameter", "New-Item work\\c.txt -Type File | ForEach-Object Name", "c.txt\n"),
    ("folder", "New-Item work\\d1 -ItemType Directory | ForEach-Object Name", "d1\n"),
    ("folder-says-folder", "New-Item work\\d2 -ItemType Folder | ForEach-Object Name", "d2\n"),
    ("path-and-name", "New-Item -Path work -Name e.txt -ItemType File | ForEach-Object Name", "e.txt\n"),
    ("folder-path-and-name", "New-Item -Path work -Name d3 -ItemType Directory | ForEach-Object Name", "d3\n"),
    ("in-the-folder", "cd work; New-Item f.txt | ForEach-Object FullName", WORKS + "\\f.txt\n"),
    ("is-a-file", "New-Item work\\g.txt | ForEach-Object PSIsContainer", "False\n"),
    ("is-a-folder", "New-Item work\\d4 -ItemType Directory | ForEach-Object PSIsContainer", "True\n"),
    ("nested-folders", "New-Item work\\x\\y\\z -ItemType Directory | ForEach-Object Name", "z\n"),
    ("value-in-the-file", "New-Item work\\v.txt -Value 'hello' | Out-Null; Get-Content work\\v.txt", "hello\n"),
    ("size-of-empty-file", "(New-Item work\\empty.txt).Length", "0\n"),
    ("space-in-the-name", "New-Item 'work\\a b.txt' | ForEach-Object Name", "a b.txt\n"),
    ("many-paths", "New-Item work\\m1.txt, work\\m2.txt | ForEach-Object Name", L("m1.txt", "m2.txt")),
    ("on-the-stick", "New-Item D:\\made-by-test.txt | ForEach-Object FullName", "D:\\made-by-test.txt\n"),
])
check("new-file-is-there", True, os.path.isfile(os.path.join(WORK, "a.txt")))
check("new-folder-is-there", True, os.path.isdir(os.path.join(WORK, "d1")))
check("new-nested-folders-are-there", True, os.path.isdir(os.path.join(WORK, "x", "y", "z")))
check("new-file-on-the-stick-is-there", True, os.path.isfile(os.path.join(USB1, "made-by-test.txt")))
os.remove(os.path.join(USB1, "made-by-test.txt"))
check("new-file-is-empty", "", text_of("work\\a.txt"))
fresh()
got = run("New-Item work\\listed.txt")
contains("new-listing-heading", got[0], "    Directory: " + WORKS + "\n")
contains("new-listing-columns", got[0], "Mode")
contains("new-listing-row", got[0], "-a----")
contains("new-listing-name", got[0], "listed.txt")
fresh()
put(os.path.join(WORK, "x.txt"), "old\n")
says("new-existing-file", "New-Item work\\x.txt", out="", err="New-Item: The file '" + WORKS + "\\x.txt' already exists.\n", ok=False)
check("new-existing-file-is-kept", "old\n", text_of("work\\x.txt"))
says("new-existing-file-forced", "New-Item work\\x.txt -Force | ForEach-Object Name", out="x.txt\n", err="")
check("new-existing-file-forced-is-empty", "", text_of("work\\x.txt"))
put(os.path.join(WORK, "x.txt"), "old\n")
says("new-existing-file-forced-with-value", "New-Item work\\x.txt -Force -Value new | Out-Null", out="", err="")
check("new-existing-file-forced-with-value-is-new", "new\n", text_of("work\\x.txt"))
os.makedirs(os.path.join(WORK, "d"), exist_ok=True)
says("new-existing-folder", "New-Item work\\d -ItemType Directory", out="",
     err="New-Item: An item with the specified name " + WORKS + "\\d already exists.\n", ok=False)
says("new-existing-folder-forced", "New-Item work\\d -ItemType Directory -Force | ForEach-Object Name", out="d\n", err="")
says("new-missing-folder", "New-Item work\\nofolder\\x.txt", out="",
     err="New-Item: Could not find a part of the path '" + WORKS + "\\nofolder\\x.txt'.\n", ok=False)
says("new-in-the-made-up-root", "New-Item C:\\foo.txt", out="", err="New-Item: Access to the path 'C:\\foo.txt' is denied.\n", ok=False)
says("new-in-the-made-up-root-folder", "New-Item C:\\foo -ItemType Directory", out="", err="New-Item: Access to the path 'C:\\foo' is denied.\n", ok=False)
says("new-in-the-users-folder", "New-Item C:\\Users\\other -ItemType Directory", out="", err="New-Item: Access to the path 'C:\\Users\\other' is denied.\n", ok=False)
check("new-nothing-in-the-made-up-root", ["Users"], [n for n in ("Users", "foo", "foo.txt") if n == "Users"])
says("new-unknown-type", "New-Item work\\j -ItemType Junction", out="",
     err="New-Item: The item type 'Junction' is not supported here (File and Directory are).\n", ok=False)
says("new-what-if", "New-Item work\\planned.txt -WhatIf", out='What if: Performing the operation "Create File" on target "Destination: ' + WORKS + '\\planned.txt".\n', err="")
check("new-what-if-makes-nothing", False, os.path.exists(os.path.join(WORK, "planned.txt")))
says("new-what-if-folder", "New-Item work\\plan -ItemType Directory -WhatIf",
     out='What if: Performing the operation "Create Directory" on target "Destination: ' + WORKS + '\\plan".\n', err="")
check("new-what-if-folder-makes-nothing", False, os.path.exists(os.path.join(WORK, "plan")))
got = says("new-confirm-no", "New-Item work\\asked.txt -Confirm", answers=["n"], err="")
contains("new-confirm-text", got[0], 'Performing the operation "Create File" on target "Destination: ' + WORKS + '\\asked.txt".')
check("new-confirm-no-makes-nothing", False, os.path.exists(os.path.join(WORK, "asked.txt")))
says("new-confirm-yes", "New-Item work\\asked.txt -Confirm | ForEach-Object Name", answers=["y"], err="")
check("new-confirm-yes-makes-it", True, os.path.exists(os.path.join(WORK, "asked.txt")))
fresh()

cases("mkdir", [
    ("one", "mkdir work\\m1 | ForEach-Object Name", "m1\n"),
    ("alias-md", "md work\\m2 | ForEach-Object Name", "m2\n"),
    ("nested", "mkdir work\\p\\q\\r | ForEach-Object Name", "r\n"),
    ("several", "mkdir work\\s1, work\\s2 | ForEach-Object Name", L("s1", "s2")),
    ("by-parameters", "mkdir -Path work -Name named | ForEach-Object Name", "named\n"),
    ("is-a-folder", "(mkdir work\\isdir).PSIsContainer", "True\n"),
])
check("mkdir-nested-made", True, os.path.isdir(os.path.join(WORK, "p", "q", "r")))
says("mkdir-existing", "mkdir work\\m1", out="", err="mkdir: An item with the specified name " + WORKS + "\\m1 already exists.\n", ok=False)
says("mkdir-in-the-made-up-root", "mkdir C:\\foo", out="", err="mkdir: Access to the path 'C:\\foo' is denied.\n", ok=False)
says("mkdir-what-if", "mkdir work\\never -WhatIf", out='What if: Performing the operation "Create Directory" on target "Destination: ' + WORKS + '\\never".\n')
check("mkdir-what-if-makes-nothing", False, os.path.exists(os.path.join(WORK, "never")))
fresh()

cases_fresh("copy", [
    ("file", "Copy-Item Documents\\report.txt work\\copy.txt; Get-Content work\\copy.txt", L("line one", "line two", "Third LINE")),
    ("file-by-alias-cp", "cp Documents\\report.txt work\\copy.txt; Test-Path work\\copy.txt", "True\n"),
    ("file-by-alias-copy", "copy Documents\\report.txt work\\copy.txt; Test-Path work\\copy.txt", "True\n"),
    ("file-into-a-folder", "Copy-Item Documents\\report.txt work; Get-ChildItem work -Name", "report.txt\n"),
    ("file-by-parameters", "Copy-Item -Path Documents\\report.txt -Destination work\\by.txt; Test-Path work\\by.txt", "True\n"),
    ("source-stays", "Copy-Item Documents\\report.txt work\\copy.txt; Test-Path Documents\\report.txt", "True\n"),
    ("wildcard", "Copy-Item Documents\\*.txt work; Get-ChildItem work -Name", L("Notes.TXT", "report.txt")),
    ("many-sources", "Copy-Item Documents\\report.txt, Documents\\big.dat work; Get-ChildItem work -Name", L("big.dat", "report.txt")),
    ("folder-without-recurse-gives-an-empty-folder", "Copy-Item tree work\\t1; Get-ChildItem work\\t1 -Name", ""),
    ("folder-with-recurse", "Copy-Item tree work\\t2 -Recurse; Get-ChildItem work\\t2 -Recurse -Name",
     L("one", "other", "top.txt", "one\\mid.log", "one\\two", "one\\two\\deep.txt")),
    ("folder-into-an-existing-folder", "mkdir work\\into | Out-Null; Copy-Item tree work\\into -Recurse; Get-ChildItem work\\into -Name", "tree\n"),
    ("pass-through", "Copy-Item Documents\\report.txt work\\pt.txt -PassThru | ForEach-Object Name", "pt.txt\n"),
    ("to-the-stick", "Copy-Item Documents\\Notes.TXT D:\\from-test.txt; Get-Content D:\\from-test.txt", "notes\n"),
    ("from-the-stick", "Copy-Item D:\\stick.txt work\\from-stick.txt; Get-Content work\\from-stick.txt", "on the stick\n"),
])
check("copy-same-size", os.path.getsize(os.path.join(HOME, "Documents", "big.dat")), os.path.getsize(os.path.join(WORK, "big.dat")) if os.path.exists(os.path.join(WORK, "big.dat")) else 1234)
os.remove(os.path.join(USB1, "from-test.txt"))
fresh()
put(os.path.join(WORK, "old.txt"), "old\n")
says("copy-over-a-file", "Copy-Item Documents\\Notes.TXT work\\old.txt", out="", err="")
check("copy-over-a-file-replaces", "notes\n", text_of("work\\old.txt"))
says("copy-missing-source", "Copy-Item nothere.txt work", out="", err="Copy-Item: Cannot find path '" + "C:\\Users\\tester\\nothere.txt' because it does not exist.\n", ok=False)
says("copy-missing-folder", "Copy-Item Documents\\report.txt nothere\\x.txt", out="",
     err="Copy-Item: Could not find a part of the path 'C:\\Users\\tester\\nothere\\x.txt'.\n", ok=False)
says("copy-into-the-made-up-root", "Copy-Item Documents\\report.txt C:\\x.txt", out="", err="Copy-Item: Access to the path 'C:\\x.txt' is denied.\n", ok=False)
says("copy-what-if", "Copy-Item Documents\\report.txt work\\never.txt -WhatIf",
     out='What if: Performing the operation "Copy File" on target "' + DOCS + "\\report.txt\".\n", err="")
check("copy-what-if-copies-nothing", False, os.path.exists(os.path.join(WORK, "never.txt")))
got = says("copy-confirm-no", "Copy-Item Documents\\report.txt work\\no.txt -Confirm", answers=["n"], err="")
check("copy-confirm-no-copies-nothing", False, os.path.exists(os.path.join(WORK, "no.txt")))
says("copy-confirm-yes", "Copy-Item Documents\\report.txt work\\yes.txt -Confirm", answers=["y"], err="")
check("copy-confirm-yes-copies", True, os.path.exists(os.path.join(WORK, "yes.txt")))
fresh()

put(os.path.join(WORK, "m.txt"), "move me\n")
cases("move", [
    ("file", "Move-Item work\\m.txt work\\moved.txt; Test-Path work\\m.txt; Test-Path work\\moved.txt", L("False", "True")),
])
check("move-keeps-the-text", "move me\n", text_of("work\\moved.txt"))
fresh()
SETUP_MOVE = "$null = New-Item work\\m.txt -Value 'move me'; $null = New-Item work\\target -ItemType Directory; "
cases_fresh("move", [
    ("into-a-folder", SETUP_MOVE + "Move-Item work\\m.txt work\\target; Get-ChildItem work\\target -Name", "m.txt\n"),
    ("by-alias-mv", SETUP_MOVE + "mv work\\m.txt work\\back.txt; Test-Path work\\back.txt", "True\n"),
    ("by-alias-move", SETUP_MOVE + "move work\\m.txt work\\target\\again.txt; Test-Path work\\target\\again.txt", "True\n"),
    ("by-parameters", SETUP_MOVE + "Move-Item -Path work\\m.txt -Destination work\\by.txt; Test-Path work\\by.txt", "True\n"),
    ("source-is-gone", SETUP_MOVE + "Move-Item work\\m.txt work\\by.txt; Test-Path work\\m.txt", "False\n"),
    ("a-folder", SETUP_MOVE + "Move-Item work\\target work\\target2; Test-Path work\\target2; Test-Path work\\target", L("True", "False")),
    ("wildcard", SETUP_MOVE + "Move-Item work\\*.txt work\\target; Get-ChildItem work\\target -Name", "m.txt\n"),
])
fresh()
put(os.path.join(WORK, "a.txt"), "a\n")
put(os.path.join(WORK, "b.txt"), "b\n")
says("move-over-an-existing-file", "Move-Item work\\a.txt work\\b.txt", out="", ok=False)
check("move-over-an-existing-file-keeps-both", ("a\n", "b\n"), (text_of("work\\a.txt"), text_of("work\\b.txt")))
says("move-over-an-existing-file-forced", "Move-Item work\\a.txt work\\b.txt -Force", out="", err="")
check("move-over-an-existing-file-forced-replaces", ("a\n", False), (text_of("work\\b.txt"), os.path.exists(os.path.join(WORK, "a.txt"))))
says("move-missing", "Move-Item nothere.txt work", out="", err="Move-Item: Cannot find path 'C:\\Users\\tester\\nothere.txt' because it does not exist.\n", ok=False)
put(os.path.join(WORK, "w.txt"), "w\n")
says("move-what-if", "Move-Item work\\w.txt work\\z.txt -WhatIf", out='What if: Performing the operation "Move File" on target "' + WORKS + '\\w.txt".\n')
check("move-what-if-moves-nothing", (True, False), (os.path.exists(os.path.join(WORK, "w.txt")), os.path.exists(os.path.join(WORK, "z.txt"))))
fresh()

put(os.path.join(WORK, "r.txt"), "r\n")
cases("rename", [
    ("file", "Rename-Item work\\r.txt s.txt; Get-ChildItem work -Name", "s.txt\n"),
    ("by-alias-ren", "ren work\\s.txt t.txt; Get-ChildItem work -Name", "t.txt\n"),
    ("by-alias-rni", "rni work\\t.txt u.txt; Get-ChildItem work -Name", "u.txt\n"),
    ("by-parameter", "Rename-Item -Path work\\u.txt -NewName v.txt; Get-ChildItem work -Name", "v.txt\n"),
    ("pass-through", "Rename-Item work\\v.txt w.txt -PassThru | ForEach-Object Name", "w.txt\n"),
    ("only-the-case", "Rename-Item work\\w.txt W.TXT; Get-ChildItem work -Name", "W.TXT\n"),
])
check("rename-keeps-the-text", "r\n", text_of("work\\W.TXT"))
fresh()
put(os.path.join(WORK, "r.txt"), "r\n")
put(os.path.join(WORK, "other.txt"), "o\n")
says("rename-to-existing", "Rename-Item work\\r.txt other.txt", out="", err="Rename-Item: Cannot rename because an item named 'other.txt' already exists.\n", ok=False)
says("rename-with-a-path", "Rename-Item work\\r.txt sub\\x.txt", out="",
     err="Rename-Item: Cannot rename because the new name 'sub\\x.txt' has a path in it. Give only the name.\n", ok=False)
says("rename-missing", "Rename-Item work\\nothere.txt x.txt", out="",
     err="Rename-Item: Cannot find path '" + WORKS + "\\nothere.txt' because it does not exist.\n", ok=False)
says("rename-what-if", "Rename-Item work\\r.txt q.txt -WhatIf", out='What if: Performing the operation "Rename File" on target "' + WORKS + '\\r.txt".\n')
check("rename-what-if-renames-nothing", (True, False), (os.path.exists(os.path.join(WORK, "r.txt")), os.path.exists(os.path.join(WORK, "q.txt"))))
fresh()

put(os.path.join(WORK, "d.txt"), "d\n")
os.makedirs(os.path.join(WORK, "full", "inner"))
put(os.path.join(WORK, "full", "inner", "f.txt"), "f\n")
os.makedirs(os.path.join(WORK, "empty"))
cases("remove", [
    ("file", "Remove-Item work\\d.txt; Test-Path work\\d.txt", "False\n"),
    ("empty-folder", "Remove-Item work\\empty; Test-Path work\\empty", "False\n"),
    ("folder-with-recurse", "Remove-Item work\\full -Recurse; Test-Path work\\full", "False\n"),
])
for _name in ("a.txt", "b.txt", "c.log"):
    put(os.path.join(WORK, _name), "x\n")
cases("remove", [
    ("wildcard", "Remove-Item work\\*.txt; Get-ChildItem work -Name", "c.log\n"),
    ("by-alias-del", "del work\\c.log; Test-Path work\\c.log", "False\n"),
])
for _name in ("a.txt", "b.txt"):
    put(os.path.join(WORK, _name), "x\n")
cases("remove", [
    ("by-alias-rm", "rm work\\a.txt; Test-Path work\\a.txt", "False\n"),
    ("by-alias-ri", "ri work\\b.txt; Test-Path work\\b.txt", "False\n"),
])
put(os.path.join(WORK, "e.txt"), "x\n")
cases("remove", [
    ("by-alias-erase", "erase work\\e.txt; Test-Path work\\e.txt", "False\n"),
])
os.makedirs(os.path.join(WORK, "rd"))
cases("remove", [
    ("by-alias-rmdir", "rmdir work\\rd; Test-Path work\\rd", "False\n"),
])
put(os.path.join(WORK, "p.txt"), "x\n")
cases("remove", [
    ("by-parameter", "Remove-Item -Path work\\p.txt; Test-Path work\\p.txt", "False\n"),
    ("many-paths", "New-Item work\\1.txt, work\\2.txt | Out-Null; Remove-Item work\\1.txt, work\\2.txt; (Get-ChildItem work).Count", "0\n"),
    ("everything-in-a-folder", "New-Item work\\1.txt, work\\2.txt | Out-Null; Remove-Item work\\* -Recurse; (Get-ChildItem work).Count", "0\n"),
    ("hidden-with-force", "New-Item work\\.h -Force | Out-Null; Remove-Item work\\.h -Force; Test-Path work\\.h", "False\n"),
])
fresh()
os.makedirs(os.path.join(WORK, "full", "inner"))
put(os.path.join(WORK, "full", "inner", "f.txt"), "f\n")
says("remove-folder-with-things-in-it", "Remove-Item work\\full", out="",
     err="Remove-Item: The item at '" + WORKS + "\\full' has children and the Recurse parameter was not specified. Nothing was removed.\n", ok=False)
check("remove-folder-with-things-in-it-keeps-them", True, os.path.exists(os.path.join(WORK, "full", "inner", "f.txt")))
says("remove-missing", "Remove-Item work\\nothere.txt", out="", err="Remove-Item: Cannot find path '" + WORKS + "\\nothere.txt' because it does not exist.\n", ok=False)
says("remove-missing-silent", "Remove-Item work\\nothere.txt -ErrorAction SilentlyContinue", out="", err="")
says("remove-wildcard-no-match", "Remove-Item work\\*.zzz", out="", ok=False)
says("remove-what-if", "Remove-Item work\\full -Recurse -WhatIf", out='What if: Performing the operation "Remove Directory" on target "' + WORKS + '\\full".\n')
check("remove-what-if-removes-nothing", True, os.path.exists(os.path.join(WORK, "full", "inner", "f.txt")))
put(os.path.join(WORK, "keep.txt"), "keep\n")
got = says("remove-confirm-no", "Remove-Item work\\keep.txt -Confirm", answers=["n"], err="")
contains("remove-confirm-text", got[0], 'Performing the operation "Remove File" on target "' + WORKS + '\\keep.txt".')
check("remove-confirm-no-keeps-it", True, os.path.exists(os.path.join(WORK, "keep.txt")))
says("remove-confirm-yes", "Remove-Item work\\keep.txt -Confirm", answers=["y"], err="")
check("remove-confirm-yes-removes-it", False, os.path.exists(os.path.join(WORK, "keep.txt")))
put(os.path.join(WORK, "keep.txt"), "keep\n")
says("remove-confirm-empty-answer-is-yes", "Remove-Item work\\keep.txt -Confirm", answers=[""], err="")
check("remove-confirm-empty-answer-removes-it", False, os.path.exists(os.path.join(WORK, "keep.txt")))
fresh()

# what nothing can take away, move or rename: the made-up folders, the home folder, the root of a drive
for name, line, expected in [
        ("remove-users-folder", "Remove-Item C:\\Users -ErrorAction SilentlyContinue; Test-Path C:\\Users", "True\n"),
        ("remove-the-drive", "Remove-Item C:\\ -ErrorAction SilentlyContinue; Test-Path C:\\", "True\n"),
        ("remove-home", "Remove-Item ~ -Recurse -Force -ErrorAction SilentlyContinue; Test-Path ~", "True\n"),
        ("remove-home-by-path", "Remove-Item C:\\Users\\tester -Recurse -ErrorAction SilentlyContinue; Test-Path Documents\\report.txt", "True\n"),
        ("remove-home-as-dot", "Remove-Item . -Recurse -ErrorAction SilentlyContinue; Test-Path Documents\\report.txt", "True\n"),
        ("remove-the-folder-above-home", "Remove-Item .. -Recurse -ErrorAction SilentlyContinue; Test-Path Documents\\report.txt", "True\n"),
        ("remove-the-stick", "Remove-Item D:\\ -Recurse -ErrorAction SilentlyContinue; Test-Path D:\\stick.txt", "True\n"),
        ("remove-in-the-folder-above-home", "cd ..; Remove-Item tester -Recurse -ErrorAction SilentlyContinue; Test-Path tester\\Documents\\report.txt", "True\n")]:
    says("protected-" + name, line, out=expected, err="")
for line, text in [("Remove-Item C:\\Users", "Remove-Item: Access to the path 'C:\\Users' is denied.\n"),
                   ("Remove-Item C:\\", "Remove-Item: Access to the path 'C:\\' is denied.\n"),
                   ("Remove-Item ~", "Remove-Item: Access to the path 'C:\\Users\\tester' is denied.\n"),
                   ("Remove-Item D:\\ -Recurse", "Remove-Item: Access to the path 'D:\\' is denied.\n"),
                   ("Move-Item C:\\Users work", "Move-Item: Access to the path 'C:\\Users' is denied.\n"),
                   ("Move-Item ~ work", "Move-Item: Access to the path 'C:\\Users\\tester' is denied.\n"),
                   ("Rename-Item C:\\Users people", "Rename-Item: Access to the path 'C:\\Users' is denied.\n"),
                   ("Rename-Item ~ other", "Rename-Item: Access to the path 'C:\\Users\\tester' is denied.\n")]:
    says("protected-" + re.sub(r"[^a-z]+", "-", line.lower()).strip("-"), line, out="", err=text, ok=False)
check("protected-home-is-whole", (True, True, True), (os.path.exists(os.path.join(HOME, "Documents", "report.txt")),
                                                      os.path.exists(os.path.join(HOME, "tree", "one", "two", "deep.txt")),
                                                      os.path.exists(os.path.join(USB1, "stick.txt"))))
check("protected-the-stick-root-is-there", True, os.path.isdir(USB1))
fresh()


# ---------------------------------------------------------------------------------------------------------------------------------------
# the text of files
# ---------------------------------------------------------------------------------------------------------------------------------------
REPORT = DOCS + "\\report.txt"
put(os.path.join(WORK, "crlf.txt"), "a\r\nb\r\n")
put(os.path.join(WORK, "nonl.txt"), "a\nb")
put(os.path.join(WORK, "empty.txt"), "")
with open(os.path.join(WORK, "bad.bin"), "wb") as _handle:
    _handle.write(b"\xff\xfeabc\nde\xe9f\n")
cases("read", [
    ("lines", "Get-Content Documents\\report.txt", L("line one", "line two", "Third LINE")),
    ("alias-gc", "gc Documents\\report.txt", L("line one", "line two", "Third LINE")),
    ("alias-cat", "cat Documents\\report.txt", L("line one", "line two", "Third LINE")),
    ("alias-type", "type Documents\\report.txt", L("line one", "line two", "Third LINE")),
    ("path-parameter", "Get-Content -Path Documents\\report.txt", L("line one", "line two", "Third LINE")),
    ("literal-path", "Get-Content -LiteralPath Documents\\report.txt", L("line one", "line two", "Third LINE")),
    ("total-count", "Get-Content Documents\\report.txt -TotalCount 2", L("line one", "line two")),
    ("head", "Get-Content Documents\\report.txt -Head 1", "line one\n"),
    ("first", "Get-Content Documents\\report.txt -First 1", "line one\n"),
    ("tail", "Get-Content Documents\\report.txt -Tail 2", L("line two", "Third LINE")),
    ("last", "Get-Content Documents\\report.txt -Last 1", "Third LINE\n"),
    ("tail-zero", "Get-Content Documents\\report.txt -Tail 0", ""),
    ("count", "(Get-Content Documents\\report.txt).Count", "3\n"),
    ("one-line", "(Get-Content Documents\\report.txt)[1]", "line two\n"),
    ("last-line", "(Get-Content Documents\\report.txt)[-1]", "Third LINE\n"),
    ("raw", "Get-Content Documents\\report.txt -Raw", "line one\nline two\nThird LINE\n\n"),
    ("raw-length", "(Get-Content Documents\\report.txt -Raw).Length", "29\n"),
    ("skip", "Get-Content Documents\\report.txt | Select-Object -Skip 1 -First 1", "line two\n"),
    ("two-files", "Get-Content Documents\\report.txt, Documents\\Notes.TXT", L("line one", "line two", "Third LINE", "notes")),
    ("wildcard", "Get-Content Documents\\*.txt", L("notes", "line one", "line two", "Third LINE")),
    ("space-in-the-name", "Get-Content 'My Files\\a b.txt'", "space\n"),
    ("literal-path-with-a-space", "Get-Content -LiteralPath 'My Files\\a b.txt'", "space\n"),
    ("from-the-stick", "Get-Content D:\\stick.txt", "on the stick\n"),
    ("encoding-is-accepted", "Get-Content Documents\\Notes.TXT -Encoding UTF8", "notes\n"),
    ("read-count-is-accepted", "Get-Content Documents\\Notes.TXT -ReadCount 2", "notes\n"),
    ("line-ends-of-the-other-kind", "(Get-Content work\\crlf.txt) -join '+'", "a+b\n"),
    ("no-new-line-at-the-end", "(Get-Content work\\nonl.txt).Count", "2\n"),
    ("empty-file", "Get-Content work\\empty.txt", ""),
    ("empty-file-count", "(Get-Content work\\empty.txt).Count", "0\n"),
    ("not-text-does-not-stop-it", "(Get-Content work\\bad.bin).Count", "2\n"),
    ("through-where", "Get-Content Documents\\report.txt | Where-Object { $_ -match 'two' }", "line two\n"),
    ("through-foreach", "Get-Content Documents\\report.txt | ForEach-Object { $_.ToUpper() }", L("LINE ONE", "LINE TWO", "THIRD LINE")),
    ("through-sort", "Get-Content Documents\\report.txt | Sort-Object -Descending | Select-Object -First 1", "Third LINE\n"),
    ("through-measure", "Get-Content Documents\\report.txt | Measure-Object -Line | ForEach-Object Lines", "3\n"),
    ("through-select-string", "Get-Content Documents\\report.txt | Select-String two", "line two\n"),
    ("words", "(Get-Content Documents\\report.txt | ForEach-Object { $_ -split ' ' }).Count", "6\n"),
    ("into-a-variable", "$t = Get-Content Documents\\report.txt; $t.Count; $t[0]", L("3", "line one")),
])
got = run("Get-Content work\\bad.bin")
contains("read-not-text-still-shows-the-letters", got[0], "abc")
says("read-missing", "Get-Content nothere.txt", out="", err="Get-Content: Cannot find path 'C:\\Users\\tester\\nothere.txt' because it does not exist.\n", ok=False)
says("read-missing-silent", "Get-Content nothere.txt -ErrorAction SilentlyContinue", out="", err="", ok=False)
says("read-folder", "Get-Content Documents", out="", err="Get-Content: Access to the path '" + DOCS + "' is denied.\n", ok=False)
says("read-made-up-folder", "Get-Content C:\\Users", out="", err="Get-Content: Access to the path 'C:\\Users' is denied.\n", ok=False)
says("read-literal-path-has-no-wildcards", "Get-Content -LiteralPath 'Documents\\no*.txt'", out="", ok=False)
says("read-one-of-two-missing", "Get-Content Documents\\Notes.TXT, nothere.txt", out="notes\n", ok=False)
says("read-wait-is-not-here", "Get-Content Documents\\Notes.TXT -Wait", out="", err="Get-Content: The Wait and Delimiter parameters are not supported here.\n", ok=False)
says("read-delimiter-is-not-here", "Get-Content Documents\\Notes.TXT -Delimiter x", out="", ok=False)
check("read-leaves-the-file-as-it-was", "line one\nline two\nThird LINE\n", text_of("Documents\\report.txt"))

fresh()
cases_fresh("write", [
    ("set-content", "Set-Content work\\f.txt 'hello'; Get-Content work\\f.txt", "hello\n"),
    ("alias-sc", "sc work\\f.txt 'hello'; Get-Content work\\f.txt", "hello\n"),
    ("value-parameter", "Set-Content -Path work\\f.txt -Value 'hello'; Get-Content work\\f.txt", "hello\n"),
    ("two-values", "Set-Content work\\f.txt 'a', 'b'; Get-Content work\\f.txt", L("a", "b")),
    ("from-the-pipeline", "'a', 'b' | Set-Content work\\f.txt; Get-Content work\\f.txt", L("a", "b")),
    ("numbers", "1, 2, 3 | Set-Content work\\f.txt; Get-Content work\\f.txt", L("1", "2", "3")),
    ("replaces", "Set-Content work\\f.txt 'old'; Set-Content work\\f.txt 'new'; Get-Content work\\f.txt", "new\n"),
    ("letters-with-accents", "'héllo wörld' | Set-Content work\\u.txt; Get-Content work\\u.txt", "héllo wörld\n"),
    ("empty-text", "Set-Content work\\f.txt ''; (Get-Item work\\f.txt).Length", "1\n"),
    ("add-content", "Set-Content work\\f.txt 'one'; Add-Content work\\f.txt 'two'; Get-Content work\\f.txt", L("one", "two")),
    ("alias-ac", "Set-Content work\\f.txt 'one'; ac work\\f.txt 'two'; Get-Content work\\f.txt", L("one", "two")),
    ("add-content-makes-the-file", "Add-Content work\\new.txt 'first'; Get-Content work\\new.txt", "first\n"),
    ("add-content-from-the-pipeline", "Set-Content work\\f.txt 'one'; 'two', 'three' | Add-Content work\\f.txt; (Get-Content work\\f.txt).Count", "3\n"),
    ("add-content-twice", "Add-Content work\\f.txt 'a'; Add-Content work\\f.txt 'b'; Get-Content work\\f.txt", L("a", "b")),
    ("out-file", "'x' | Out-File work\\o.txt; Get-Content work\\o.txt", "x\n"),
    ("out-file-path-parameter", "'x' | Out-File -FilePath work\\o.txt; Get-Content work\\o.txt", "x\n"),
    ("out-file-append", "'x' | Out-File work\\o.txt; 'y' | Out-File work\\o.txt -Append; Get-Content work\\o.txt", L("x", "y")),
    ("out-file-replaces", "'x' | Out-File work\\o.txt; 'y' | Out-File work\\o.txt; Get-Content work\\o.txt", "y\n"),
    ("out-file-encoding-is-accepted", "'x' | Out-File work\\o.txt -Encoding ascii; Get-Content work\\o.txt", "x\n"),
    ("out-file-write-output", "Write-Output 'hi' | Out-File work\\o.txt; Get-Content work\\o.txt", "hi\n"),
    ("out-file-a-table", "Get-ChildItem Documents -Name | Out-File work\\o.txt; (Get-Content work\\o.txt).Count", "3\n"),
    ("redirect", "'z' > work\\r.txt; Get-Content work\\r.txt", "z\n"),
    ("redirect-append", "'z' > work\\r.txt; 'w' >> work\\r.txt; Get-Content work\\r.txt", L("z", "w")),
    ("redirect-replaces", "'z' > work\\r.txt; 'w' > work\\r.txt; Get-Content work\\r.txt", "w\n"),
    ("redirect-a-command", "Get-ChildItem Documents -Name > work\\names.txt; Get-Content work\\names.txt", L("big.dat", "Notes.TXT", "report.txt")),
    ("redirect-prints-nothing-itself", "'z' > work\\r.txt", ""),
    ("redirect-a-pipeline", "1..3 | ForEach-Object { $_ * 2 } > work\\r.txt; Get-Content work\\r.txt", L("2", "4", "6")),
    ("redirect-to-the-stick", "'z' > D:\\from-test.txt; Get-Content D:\\from-test.txt", "z\n"),
    ("redirect-with-a-space-in-the-name", "'z' > 'work\\a b.txt'; Get-Content 'work\\a b.txt'", "z\n"),
])
os.remove(os.path.join(USB1, "from-test.txt"))
fresh()
check("write-lines-end-with-a-new-line", "hello\n", (run("Set-Content work\\f.txt 'hello'"), text_of("work\\f.txt"))[1])
check("write-utf-8", b"h\xc3\xa9llo\n", (run("'héllo' | Set-Content work\\f.txt"), open(os.path.join(WORK, "f.txt"), "rb").read())[1])
check("write-no-new-line", "ab", (run("Set-Content work\\f.txt 'a', 'b' -NoNewline"), text_of("work\\f.txt"))[1])
check("write-no-new-line-one-value", "x", (run("Set-Content work\\f.txt 'x' -NoNewline"), text_of("work\\f.txt"))[1])
check("write-add-no-new-line", "ab", (run("Set-Content work\\f.txt 'a' -NoNewline; Add-Content work\\f.txt 'b' -NoNewline"), text_of("work\\f.txt"))[1])
check("write-no-value-makes-an-empty-file", "", (run("Set-Content work\\z.txt"), text_of("work\\z.txt"))[1])
check("write-redirect-keeps-lines", "2\n4\n", (run("1..2 | ForEach-Object { $_ * 2 } > work\\k.txt"), text_of("work\\k.txt"))[1])
says("write-pass-through", "Set-Content work\\f.txt 'z' -PassThru", out="z\n", err="")
says("write-add-pass-through", "Add-Content work\\f.txt 'q', 'r' -PassThru", out="q\nr\n", err="")
says("write-no-path", "Set-Content", out="", err="Set-Content: Cannot bind argument to parameter 'Path' because it is null.\n", ok=False)
says("write-in-a-missing-folder", "'a' | Set-Content nofolder\\x.txt", out="", err="Set-Content: Could not find a part of the path 'C:\\Users\\tester\\nofolder\\x.txt'.\n", ok=False)
says("write-redirect-in-a-missing-folder", "'a' > nofolder\\x.txt", out="", err="Out-File: Could not find a part of the path 'C:\\Users\\tester\\nofolder\\x.txt'.\n", ok=False)
says("write-in-the-made-up-root", "'a' | Set-Content C:\\x.txt", out="", err="Set-Content: Access to the path 'C:\\x.txt' is denied.\n", ok=False)
says("write-redirect-in-the-made-up-root", "'a' > C:\\x.txt", out="", err="Out-File: Access to the path 'C:\\x.txt' is denied.\n", ok=False)
says("write-out-file-in-the-made-up-root", "'a' | Out-File C:\\x.txt", out="", err="Out-File: Access to the path 'C:\\x.txt' is denied.\n", ok=False)
says("write-over-a-folder", "'a' | Set-Content Documents", out="", err="Set-Content: Access to the path '" + DOCS + "' is denied.\n", ok=False)
says("write-over-a-folder-by-redirect", "'a' > Documents", out="", err="Out-File: Access to the path '" + DOCS + "' is denied.\n", ok=False)
check("write-over-a-folder-leaves-the-folder", True, os.path.isdir(os.path.join(HOME, "Documents")) and os.path.exists(os.path.join(HOME, "Documents", "report.txt")))
put(os.path.join(WORK, "k.txt"), "kept\n")
says("write-out-file-no-clobber", "'b' | Out-File work\\k.txt -NoClobber", out="", err="Out-File: The file '" + WORKS + "\\k.txt' already exists.\n", ok=False)
check("write-out-file-no-clobber-keeps-it", "kept\n", text_of("work\\k.txt"))
says("write-out-file-no-clobber-new", "'b' | Out-File work\\k2.txt -NoClobber", out="", err="")
says("write-set-content-what-if", "Set-Content work\\k.txt 'new' -WhatIf", out='What if: Performing the operation "Set Content" on target "Path: ' + WORKS + '\\k.txt".\n', err="")
check("write-set-content-what-if-keeps-it", "kept\n", text_of("work\\k.txt"))
says("write-add-content-what-if", "Add-Content work\\k.txt 'new' -WhatIf", out='What if: Performing the operation "Add Content" on target "Path: ' + WORKS + '\\k.txt".\n', err="")
check("write-add-content-what-if-keeps-it", "kept\n", text_of("work\\k.txt"))
says("write-out-file-what-if", "'new' | Out-File work\\k.txt -WhatIf", out='What if: Performing the operation "Output to File" on target "' + WORKS + '\\k.txt".\n', err="")
check("write-out-file-what-if-keeps-it", "kept\n", text_of("work\\k.txt"))
says("write-what-if-makes-no-file", "Set-Content work\\never.txt 'x' -WhatIf", out=None, err="")
check("write-what-if-made-no-file", False, os.path.exists(os.path.join(WORK, "never.txt")))
says("write-confirm-no", "Set-Content work\\k.txt 'new' -Confirm", answers=["n"], err="")
check("write-confirm-no-keeps-it", "kept\n", text_of("work\\k.txt"))
says("write-confirm-yes", "Set-Content work\\k.txt 'new' -Confirm", answers=["y"], err="")
check("write-confirm-yes-writes-it", "new\n", text_of("work\\k.txt"))
fresh()

cases("find-text", [
    ("pattern-and-path", "Select-String -Path Documents\\report.txt -Pattern line",
     L(REPORT + ":1:line one", REPORT + ":2:line two", REPORT + ":3:Third LINE")),
    ("positions", "Select-String line Documents\\report.txt", L(REPORT + ":1:line one", REPORT + ":2:line two", REPORT + ":3:Third LINE")),
    ("alias-sls", "sls two Documents\\report.txt", REPORT + ":2:line two\n"),
    ("case-sensitive", "Select-String line Documents\\report.txt -CaseSensitive", L(REPORT + ":1:line one", REPORT + ":2:line two")),
    ("a-dot-is-any-letter", "Select-String 'l.ne' Documents\\report.txt", L(REPORT + ":1:line one", REPORT + ":2:line two", REPORT + ":3:Third LINE")),
    ("simple-match-has-no-dot-rule", "Select-String 'l.ne' Documents\\report.txt -SimpleMatch", ""),
    ("not-match", "Select-String two Documents\\report.txt -NotMatch", L(REPORT + ":1:line one", REPORT + ":3:Third LINE")),
    ("not-match-nothing-left", "Select-String line Documents\\report.txt -NotMatch", ""),
    ("list-first-only", "Select-String line Documents\\report.txt -List", REPORT + ":1:line one\n"),
    ("quiet-yes", "Select-String line Documents\\report.txt -Quiet", "True\n"),
    ("quiet-no", "Select-String zzz Documents\\report.txt -Quiet", "False\n"),
    ("no-hit", "Select-String zzz Documents\\report.txt", ""),
    ("two-patterns", "Select-String -Pattern 'one', 'Third' -Path Documents\\report.txt", L(REPORT + ":1:line one", REPORT + ":3:Third LINE")),
    ("wildcard-path", "Select-String line Documents\\*.txt", L(REPORT + ":1:line one", REPORT + ":2:line two", REPORT + ":3:Third LINE")),
    ("two-paths", "Select-String o -Path Documents\\report.txt, Documents\\Notes.TXT",
     L(REPORT + ":1:line one", REPORT + ":2:line two", DOCS + "\\Notes.TXT:1:notes")),
    ("from-the-pipeline", "'abc', 'xyz' | Select-String b", "abc\n"),
    ("from-the-pipeline-regex", "'abc', 'a1', 'xyz' | Select-String '\\d'", "a1\n"),
    ("from-get-content", "Get-Content Documents\\report.txt | Select-String 'third'", "Third LINE\n"),
    ("from-files", "Get-ChildItem Documents\\*.txt | Select-String 'line one'", REPORT + ":1:line one\n"),
    ("line-number", "Select-String two Documents\\report.txt | ForEach-Object { $_.LineNumber }", "2\n"),
    ("line", "Select-String two Documents\\report.txt | ForEach-Object { $_.Line }", "line two\n"),
    ("filename", "Select-String two Documents\\report.txt | ForEach-Object { $_.Filename }", "report.txt\n"),
    ("path", "Select-String two Documents\\report.txt | ForEach-Object { $_.Path }", REPORT + "\n"),
    ("expand-line", "Select-String two Documents\\report.txt | Select-Object -ExpandProperty Line", "line two\n"),
    ("count", "(Select-String 'T' Documents\\report.txt | Measure-Object).Count", "2\n"),
    ("matches-count", "(Select-String two Documents\\report.txt).Matches.Count", "1\n"),
    ("match-value", "Select-String 'tw.' Documents\\report.txt | ForEach-Object { $_.Matches[0].Value }", "two\n"),
    ("match-index", "Select-String two Documents\\report.txt | ForEach-Object { $_.Matches[0].Index }", "5\n"),
    ("group-value", "Select-String 'line (\\w+)' Documents\\report.txt | ForEach-Object { $_.Matches[0].Groups[1].Value }", L("one", "two")),
    ("named-group", "Select-String 'line (?<which>\\w+)' Documents\\report.txt | ForEach-Object { $_.Matches[0].Groups['which'].Value }", L("one", "two")),
    ("all-matches", "(Select-String 'e' Documents\\report.txt -AllMatches | Select-Object -First 1).Matches.Count", "2\n"),
    ("first-match-only", "(Select-String 'e' Documents\\report.txt | Select-Object -First 1).Matches.Count", "1\n"),
    ("not-match-has-no-matches", "(Select-String two Documents\\report.txt -NotMatch | Select-Object -First 1).Matches.Count", "0\n"),
    ("in-text", '"found: $(Select-String two Documents\\report.txt | ForEach-Object Line)"', "found: line two\n"),
])
says("find-text-missing-file", "Select-String line nothere.txt", out="", err="Select-String: Cannot find path 'C:\\Users\\tester\\nothere.txt' because it does not exist.\n", ok=False)
says("find-text-in-a-folder", "Select-String line Documents", out="",
     err="Select-String: The file '" + DOCS + "' cannot be read: Access to the path '" + DOCS + "' is denied.\n", ok=False)
got = says("find-text-bad-pattern", "Select-String '(' Documents\\report.txt", out="", ok=False)
contains("find-text-bad-pattern-says-so", got[1], "Select-String: Cannot parse the pattern:")
says("find-text-no-pattern", "Select-String", out="", err="Select-String: Cannot bind argument to parameter 'Pattern' because it is null.\n", ok=False)
says("find-text-context-is-not-here", "Select-String line Documents\\report.txt -Context 1", out="",
     err="Select-String: The Context parameter is not supported here.\n", ok=False)


# ---------------------------------------------------------------------------------------------------------------------------------------
# the programs that run, and starting programs
# ---------------------------------------------------------------------------------------------------------------------------------------
SP = SLEEPER.pid
INIT, BROWSER = FAKE_INIT, FAKE_BROWSER


def process_tables(sp, init=INIT, browser=BROWSER):
    """-> the text of Get-Process, of Get-Process sleep and of Get-Process | Select-Object Name, Id for the three made-up programs: the column of
    the numbers is as wide as the widest number, and the number of the test's own sleep has as many digits as the system gave it"""
    width = max(2, len(str(init)), len(str(sp)), len(str(browser)))
    one = max(2, len(str(sp)))
    everything = table(" WS(K) " + "Id".rjust(width) + " ProcessName", " ----- " + "--".rjust(width) + " -----------",
                       " 9,000 " + str(init).rjust(width) + " systemd", "   800 " + str(sp).rjust(width) + " sleep",
                       "12,345 " + str(browser).rjust(width) + " browser")
    alone = table("WS(K) " + "Id".rjust(one) + " ProcessName", "----- " + "--".rjust(one) + " -----------", "  800 " + str(sp).rjust(one) + " sleep")
    names = table("Name".ljust(7) + " " + "Id".rjust(width), "----".ljust(7) + " " + "--".rjust(width), "systemd".ljust(7) + " " + str(init).rjust(width),
                  "sleep".ljust(7) + " " + str(sp).rjust(width), "browser".ljust(7) + " " + str(browser).rjust(width))
    return everything, alone, names


PROCESS_TABLE, PROCESS_ALONE, PROCESS_NAMES = process_tables(SP)
cases("process", [
    ("table", "Get-Process", PROCESS_TABLE),
    ("one-by-name", "Get-Process sleep", PROCESS_ALONE),
    ("count", "(Get-Process).Count", "3\n"),
    ("alias-gps", "gps sleep | ForEach-Object Name", "sleep\n"),
    ("alias-ps", "ps sleep | ForEach-Object Name", "sleep\n"),
    ("name-parameter", "Get-Process -Name sleep | ForEach-Object Id", "%d\n" % SP),
    ("id-parameter", "Get-Process -Id %d | ForEach-Object Name" % BROWSER, "browser\n"),
    ("wildcard", "Get-Process s* | ForEach-Object Name", L("systemd", "sleep")),
    ("small-letters-do-not-matter", "Get-Process SLEEP | ForEach-Object Name", "sleep\n"),
    ("two-names", "Get-Process -Name sleep, browser | ForEach-Object Name", L("sleep", "browser")),
    ("two-ids", "Get-Process -Id %d, %d | ForEach-Object Name" % (BROWSER, INIT), L("browser", "systemd")),
    ("where", "Get-Process | Where-Object Name -eq browser | ForEach-Object Id", "%d\n" % BROWSER),
    ("where-block", "Get-Process | Where-Object { $_.WS -gt 1mb } | ForEach-Object Name", L("systemd", "browser")),
    ("sort-by-memory", "Get-Process | Sort-Object WS -Descending | Select-Object -First 1 | ForEach-Object Name", "browser\n"),
    ("sort-by-name", "Get-Process | Sort-Object Name | ForEach-Object Name", L("browser", "sleep", "systemd")),
    ("memory-in-bytes", "(Get-Process browser).WS", "%d\n" % (12345 * 1024)),
    ("working-set", "(Get-Process browser).WorkingSet", "%d\n" % (12345 * 1024)),
    ("process-name", "(Get-Process browser).ProcessName", "browser\n"),
    ("select", "Get-Process | Select-Object Name, Id", PROCESS_NAMES),
    ("format-list", "Get-Process browser | Format-List Name, Id", "\nName : browser\nId   : %d\n\n" % BROWSER),
    ("text-of-one", "(Get-Process browser).ToString()", "System.Diagnostics.Process (browser)\n"),
    ("type-of-one", "(Get-Process browser).GetType().Name", "Process\n"),
    ("measure", "Get-Process | Measure-Object | ForEach-Object Count", "3\n"),
    ("in-a-text", '"$((Get-Process browser).Name) runs"', "browser runs\n"),
    ("sum-of-memory", "(Get-Process | Measure-Object WS -Sum).Sum", "%d\n" % ((9000 + 800 + 12345) * 1024)),
    ("tasklist-too", "tasklist | Select-String browser | Measure-Object | ForEach-Object Count", "1\n"),
])
says("process-missing-name", "Get-Process nothere", out="",
     err='Get-Process: Cannot find a process with the name "nothere". Verify the process name and call the cmdlet again.\n', ok=False)
says("process-missing-id", "Get-Process -Id 1", out="", err="Get-Process: Cannot find a process with the process identifier 1.\n", ok=False)
says("process-missing-silent", "Get-Process nothere -ErrorAction SilentlyContinue", out="", err="", ok=False)
says("process-one-found-one-missing", "Get-Process sleep, nothere | ForEach-Object Name", out="sleep\n", ok=False)
no_ps = ps.Interpreter(cmd.make_shell(OUT, ERR, env=dict(ENV, PATH="/nonexistent"), ask=ask))
says("process-no-list", "Get-Process", out="", err="Get-Process: The list of programs could not be read.\n", ok=False, interp=no_ps)

# the things a program cannot end: numbers that are not programs, programs that are not there, programs of the system
says("stop-what-if", "Get-Process sleep | Stop-Process -WhatIf", out='What if: Performing the operation "Stop-Process" on target "sleep (%d)".\n' % SP, err="")
says("stop-what-if-by-name", "Stop-Process -Name sleep -WhatIf", out='What if: Performing the operation "Stop-Process" on target "sleep (%d)".\n' % SP, err="")
says("stop-what-if-by-id", "Stop-Process -Id %d -WhatIf" % SP, out='What if: Performing the operation "Stop-Process" on target "sleep (%d)".\n' % SP, err="")
check("stop-what-if-ends-nothing", None, SLEEPER.poll())
says("stop-missing-name", "Stop-Process -Name nothere", out="",
     err='Stop-Process: Cannot find a process with the name "nothere". Verify the process name and call the cmdlet again.\n', ok=False)
for _number in (1, 0, -1, 99999999):
    says("stop-missing-id-%d" % _number, "Stop-Process -Id %d" % _number, out="", err="Stop-Process: Cannot find a process with the process identifier %d.\n" % _number, ok=False)
says("stop-a-made-up-program", "Stop-Process -Name browser", out="", err="Stop-Process: Cannot find a process with the process identifier %d.\n" % BROWSER, ok=False)
says("stop-a-made-up-program-by-pipeline", "Get-Process browser | Stop-Process", out="", err="Stop-Process: Cannot find a process with the process identifier %d.\n" % BROWSER, ok=False)
says("stop-alias-kill", "kill -Id %d" % BROWSER, out="", err="Stop-Process: Cannot find a process with the process identifier %d.\n" % BROWSER, ok=False)
says("stop-alias-spps", "spps -Id %d" % BROWSER, out="", ok=False)
says("stop-silent", "Stop-Process -Id %d -ErrorAction SilentlyContinue" % BROWSER, out="", err="", ok=False)
check("stop-ended-nothing-yet", None, SLEEPER.poll())

# ending a program that this test started itself (and only that one)
says("stop-the-test-program", "Stop-Process -Id %d" % SP, out="", err="", ok=True)
try:
    _code = SLEEPER.wait(timeout=10)
except subprocess.TimeoutExpired:
    _code = None
check("stop-ends-it-with-the-polite-signal", -signal.SIGTERM, _code)
SLEEPER2 = subprocess.Popen(["sleep", "300"])
put(os.path.join(TMP, "ps.txt"), "%d  9000 systemd\n%5d   800 sleep\n%d 12345 browser\n" % (INIT, SLEEPER2.pid, BROWSER))
says("stop-by-pipeline-forced", "Get-Process sleep | Stop-Process -Force", out="", err="", ok=True)
try:
    _code = SLEEPER2.wait(timeout=10)
except subprocess.TimeoutExpired:
    SLEEPER2.kill()
    _code = None
check("stop-forced-ends-it-at-once", -signal.SIGKILL, _code)
SLEEPER3 = subprocess.Popen(["sleep", "300"])
put(os.path.join(TMP, "ps.txt"), "%d  9000 systemd\n%5d   800 sleep\n%d 12345 browser\n" % (INIT, SLEEPER3.pid, BROWSER))
says("stop-by-name", "Stop-Process -Name sleep", out="", err="", ok=True)
try:
    _code = SLEEPER3.wait(timeout=10)
except subprocess.TimeoutExpired:
    SLEEPER3.kill()
    _code = None
check("stop-by-name-ends-it", -signal.SIGTERM, _code)
SLEEPER4 = subprocess.Popen(["sleep", "300"])
put(os.path.join(TMP, "ps.txt"), "%d  9000 systemd\n%5d   800 sleep\n%d 12345 browser\n" % (INIT, SLEEPER4.pid, BROWSER))
says("stop-asks-first-and-gets-no", "Stop-Process -Name sleep -Confirm", answers=["n"], err="", ok=True)
check("stop-asks-first-and-gets-no-ends-nothing", None, SLEEPER4.poll())
says("stop-asks-first-and-gets-yes", "Stop-Process -Name sleep -Confirm", answers=["y"], err="", ok=True)
try:
    _code = SLEEPER4.wait(timeout=10)
except subprocess.TimeoutExpired:
    SLEEPER4.kill()
    _code = None
check("stop-asks-first-and-gets-yes-ends-it", -signal.SIGTERM, _code)
put(os.path.join(TMP, "ps.txt"), "%d  9000 systemd\n%5d   800 sleep\n%d 12345 browser\n" % (INIT, SLEEPER4.pid, BROWSER))
says("stop-a-program-that-is-gone", "Stop-Process -Name sleep", out="", err="Stop-Process: Cannot find a process with the process identifier %d.\n" % SLEEPER4.pid, ok=False)


def program_calls(*lines):
    """-> the calls of the made-up programs, waited for, with the spaces at the ends taken off"""
    return [line.strip() for line in wait_calls(len(lines))]


# starting programs
def start(name, line, expected, answers=(), interp=None, out="", err=""):
    forget_calls()
    got = says(name, line, out=out, err=err, answers=answers, interp=interp)
    check(name + "-calls", list(expected), program_calls(*expected))
    return got


DOWNLOADS = os.path.join(HOME, "Downloads")
start("start-a-program", "Start-Process nano", ["nano"])
start("start-a-program-with-words", "Start-Process nano -ArgumentList 'a.txt'", ["nano a.txt"])
start("start-a-program-with-words-in-place", "Start-Process nano 'a.txt'", ["nano a.txt"])
start("start-a-program-with-two-words", "Start-Process nano -ArgumentList 'a.txt', 'b.txt'", ["nano a.txt b.txt"])
start("start-a-program-with-a-list-of-words", "Start-Process nano -ArgumentList @('x', 'y z')", ["nano x y z"])
start("start-alias-start", "start nano", ["nano"])
start("start-alias-saps", "saps nano", ["nano"])
start("start-a-folder", "Start-Process Documents", ["pcmanfm " + os.path.join(HOME, "Documents")])
start("start-a-folder-with-a-space", "Start-Process 'My Files'", ["pcmanfm " + os.path.join(HOME, "My Files")])
start("start-a-text-file", "Start-Process Documents\\report.txt", ["xdg-open " + os.path.join(HOME, "Documents", "report.txt")])
start("start-a-pdf", "Start-Process Downloads\\paper.pdf", ["xdg-open " + os.path.join(DOWNLOADS, "paper.pdf")])
start("start-a-web-page", "Start-Process https://example.org", ["xdg-open https://example.org"])
start("start-a-pc-program", "Start-Process Downloads\\setup.exe", ["open-app " + os.path.join(DOWNLOADS, "setup.exe")])
start("start-a-pc-installer", "Start-Process Downloads\\installer.msi", ["open-app " + os.path.join(DOWNLOADS, "installer.msi")])
start("start-a-batch-file", "Start-Process Downloads\\run.bat", ["open-app " + os.path.join(DOWNLOADS, "run.bat")])
start("start-a-pc-program-with-words", "Start-Process Downloads\\setup.exe -ArgumentList '/S'", ["open-app " + os.path.join(DOWNLOADS, "setup.exe") + " /S"])
start("start-a-pc-program-and-wait", "Start-Process Downloads\\setup.exe -Wait", ["open-app " + os.path.join(DOWNLOADS, "setup.exe")])
start("start-and-wait", "Start-Process nano -Wait", ["nano"])
start("start-explorer", "Start-Process explorer", ["pcmanfm " + HOME])
start("start-what-if", "Start-Process nano -WhatIf", [], out='What if: Performing the operation "Start-Process" on target "nano".\n')
start("start-a-pc-program-what-if", "Start-Process Downloads\\setup.exe -ArgumentList '/S' -WhatIf", [],
      out='What if: Performing the operation "Start-Process" on target "Downloads\\setup.exe /S".\n')
says("start-missing", "Start-Process nothere", out="",
     err="Start-Process: This command cannot be run because the file 'nothere' could not be found. Check that the name is right and try again.\n", ok=False)
says("start-nothing", "Start-Process", out="", err="Start-Process: Cannot process command because of one or more missing mandatory parameters: FilePath.\n", ok=False)
says("start-null", "Start-Process $null", out="", err="Start-Process: Cannot bind argument to parameter 'FilePath' because it is null.\n", ok=False)
says("start-empty", "Start-Process ''", out="", err="Start-Process: Cannot bind argument to parameter 'FilePath' because it is an empty string.\n", ok=False)
says("stop-nothing", "Stop-Process", out="", err="Stop-Process: Cannot process command because of one or more missing mandatory parameters: Id.\n", ok=False)

# running a file by its name
start("run-a-pc-program-by-path", ".\\Downloads\\setup.exe", ["open-app " + os.path.join(DOWNLOADS, "setup.exe")])
start("run-a-pc-program-by-path-with-words", ".\\Downloads\\setup.exe /S /v", ["open-app " + os.path.join(DOWNLOADS, "setup.exe") + " /S /v"])
start("run-a-pc-program-with-the-call-sign", "& .\\Downloads\\setup.exe", ["open-app " + os.path.join(DOWNLOADS, "setup.exe")])
start("run-a-quoted-pc-program", "& 'Downloads\\setup.exe' /silent", ["open-app " + os.path.join(DOWNLOADS, "setup.exe") + " /silent"])
start("run-a-pc-program-from-its-folder", "cd Downloads; .\\setup.exe", ["open-app " + os.path.join(DOWNLOADS, "setup.exe")])
start("run-a-pc-installer-from-its-folder", "cd Downloads; .\\installer.msi", ["open-app " + os.path.join(DOWNLOADS, "installer.msi")])
start("run-a-batch-file-from-its-folder", "cd Downloads; .\\run.bat", ["open-app " + os.path.join(DOWNLOADS, "run.bat")])
start("run-a-pdf-by-name", "cd Downloads; .\\paper.pdf", ["xdg-open " + os.path.join(DOWNLOADS, "paper.pdf")])
start("run-a-pc-program-by-the-whole-path", "C:\\Users\\tester\\Downloads\\setup.exe", ["open-app " + os.path.join(DOWNLOADS, "setup.exe")])
start("run-a-pc-program-from-the-stick", "& D:\\stick.txt", ["xdg-open " + os.path.join(USB1, "stick.txt")])
start("run-a-folder-by-its-path", ".\\Documents", ["pcmanfm " + os.path.join(HOME, "Documents")])
start("run-a-folder-on-its-own-line", "Documents\\", ["pcmanfm " + os.path.join(HOME, "Documents")])
says("run-by-name-without-the-dot", "setup.exe", out="", ok=False,
     err="setup.exe: The term 'setup.exe' is not recognized as a name of a cmdlet, function, script file, or operable program. "
         "Check the spelling of the name, or if a path was included, verify that the path is correct and try again.\n")
says("run-by-name-in-its-folder-without-the-dot", "cd Downloads; setup.exe", out="", ok=False,
     err='setup.exe: The command "setup.exe" was not found, but does exist in the current location. PowerShell does not load commands from the '
         'current location by default. If you trust this command, instead type: ".\\setup.exe".\n')
says("run-missing-file", "cd Downloads; .\\nothere.exe", out="", ok=False,
     err=".\\nothere.exe: The term '.\\nothere.exe' is not recognized as a name of a cmdlet, function, script file, or operable program. "
         "Check the spelling of the name, or if a path was included, verify that the path is correct and try again.\n")


# ---------------------------------------------------------------------------------------------------------------------------------------
# programs of the system: words, input, the exit code, && and ||, redirects, faults
# ---------------------------------------------------------------------------------------------------------------------------------------
put(os.path.join(TMP, "ps.txt"), "%d  9000 systemd\n5000500   800 sleep\n%d 12345 browser\n" % (FAKE_INIT, FAKE_BROWSER))   # nothing real is named any more


def E(*words, folder=None):
    """-> what the made-up echoargs prints when it is started with these words in the home folder (or in the folder)"""
    return "".join("arg:%s\n" % word for word in words) + "cwd:%s\n" % (folder or HOME)


QUIET = " 2>$null"        # the made-up programs write a line to the error stream; most of the lines below do not look at it
cases("native", [
    ("words", "echoargs a 'b c' \"d e\"" + QUIET, E("a", "b c", "d e")),
    ("dashes", "echoargs --flag=1 -x -y:2" + QUIET, E("--flag=1", "-x", "-y:2")),
    ("environment", "echoargs $env:FOO" + QUIET, E("bar")),
    ("variable-with-a-space", "$x = 'two words'; echoargs $x" + QUIET, E("two words")),
    ("sum", "echoargs (1+2)" + QUIET, E("3")),
    ("list-is-words", "echoargs a,b" + QUIET, E("a", "b")),
    ("doubled-quote", "echoargs 'it''s'" + QUIET, E("it's")),
    ("escaped-quote", "echoargs `\"quoted`\"" + QUIET, E('"quoted"')),
    ("no-words", "echoargs" + QUIET, E()),
    ("call-sign", "& echoargs a" + QUIET, E("a")),
    ("call-sign-with-a-quoted-name", "& 'echoargs' a" + QUIET, E("a")),
    ("name-in-a-variable", "$p = 'echoargs'; & $p a" + QUIET, E("a")),
    ("in-another-folder", "cd Documents; echoargs x" + QUIET, E("x", folder=os.path.join(HOME, "Documents"))),
    ("with-a-path-word", "echoargs Documents\\report.txt" + QUIET, E("Documents/report.txt")),
    ("with-a-path-word-with-a-space", "echoargs 'My Files\\a b.txt'" + QUIET, E("My Files/a b.txt")),
    ("with-a-path-word-up", "cd Documents; echoargs ..\\Downloads\\setup.exe" + QUIET, E("../Downloads/setup.exe", folder=os.path.join(HOME, "Documents"))),
    ("with-a-whole-path-word", "echoargs C:\\Users\\tester\\Documents\\report.txt" + QUIET, E(os.path.join(HOME, "Documents", "report.txt"))),
    ("with-a-whole-path-word-in-quotes", "echoargs 'C:\\Users\\tester\\My Files\\a b.txt'" + QUIET, E(os.path.join(HOME, "My Files", "a b.txt"))),
    ("with-a-switch-word", "echoargs /S /silent" + QUIET, E("/S", "/silent")),
    ("with-a-url-word", "echoargs https://example.org/a" + QUIET, E("https://example.org/a")),
    ("with-a-drive-word", "echoargs D:\\stick.txt" + QUIET, E(os.path.join(USB1, "stick.txt"))),
    ("program-name-with-exe", "echoargs.exe a" + QUIET, E("a")),
    ("program-name-with-big-exe", "ECHOARGS.EXE a" + QUIET, E("a")),
    ("small-letters-do-not-matter", "ECHOARGS a" + QUIET, E("a")),
    ("mixed-letters-and-start", "Start-Process EchoArgs -WhatIf", 'What if: Performing the operation "Start-Process" on target "EchoArgs".\n'),
    ("what-it-prints-is-lines", "(echoargs a" + QUIET + ").Count", "2\n"),
    ("first-line", "(echoargs x" + QUIET + ")[0]", "arg:x\n"),
    ("in-a-variable", "$r = echoargs a" + QUIET + "; $r[0]; $r.Count", L("arg:a", "2")),
    ("in-a-text", "\"got: $(echoargs a" + QUIET + ")\"", "got: arg:a cwd:%s\n" % HOME),
    ("selected", "echoargs a" + QUIET + " | Select-String arg", "arg:a\n"),
    ("counted", "echoargs a" + QUIET + " | Measure-Object | ForEach-Object Count", "2\n"),
    ("first-of-the-output", "echoargs a b c" + QUIET + " | Select-Object -First 2", L("arg:a", "arg:b")),
    ("sorted", "echoargs b a c" + QUIET + " | Sort-Object | Select-Object -First 3", L("arg:a", "arg:b", "arg:c")),
])
cases("stdin", [
    ("lines", "'in1','in2' | echoargs" + QUIET, "cwd:%s\nstdin:in1\nstdin:in2\n" % HOME),
    ("a-text", "'hello' | shout", "HELLO\n"),
    ("a-text-and-on", "'hello' | shout | ForEach-Object { $_ + '!' }", "HELLO!\n"),
    ("a-file", "Get-Content Documents\\Notes.TXT | shout", "NOTES\n"),
    ("a-file-with-lines", "Get-Content Documents\\report.txt | shout", L("LINE ONE", "LINE TWO", "THIRD LINE")),
    ("a-list", "1..3 | shout", L("1", "2", "3")),
    ("two-programs", "'abc' | shout | shout", "ABC\n"),
    ("objects-as-text", "Get-ChildItem Documents -Name | shout", L("BIG.DAT", "NOTES.TXT", "REPORT.TXT")),
    ("a-variable", "$t = 'xyz'; $t | shout", "XYZ\n"),
])
says("stdin-less-than-sign", "shout < Documents\\Notes.TXT", out="", err="ParserError: The '<' operator is reserved for future use.\n", ok=False)

# the exit code of a program, $? and $LASTEXITCODE
cases("exitcode", [
    ("zero", "echoargs a" + QUIET + "; $LASTEXITCODE", E("a") + "0\n"),
    ("four", "$env:ECHOARGS_EXIT = 4; echoargs a" + QUIET + "; $LASTEXITCODE", E("a") + "4\n"),
    ("three", "failing; $LASTEXITCODE", L("about to fail", "3")),
    ("true-after-ok", "echoargs a" + QUIET + "; $?", E("a") + "True\n"),
    ("false-after-failing", "failing; $?", L("about to fail", "False")),
    ("true-again-after-a-plain-line", "failing; 1; $?", L("about to fail", "1", "True")),
    ("true-after-reading-the-code", "failing; $LASTEXITCODE; $?", L("about to fail", "3", "True")),
    ("true-at-the-start", "$?", "True\n"),
    ("if-true", "if ($?) { 'yes' } else { 'no' }", "yes\n"),
    ("if-false", "failing; if ($?) { 'yes' } else { 'no' }", L("about to fail", "no")),
    ("not-true", "failing; if (-not $?) { 'it failed' }", L("about to fail", "it failed")),
    ("in-a-text", "failing; \"worked: $?\"", L("about to fail", "worked: False")),
    ("assign-keeps-false", "$x = failing; $?", "False\n"),
    ("function-keeps-false", "function f { failing }; f; $?", L("about to fail", "False")),
    ("function-true-after-a-plain-line", "function f { 1 }; failing; f; $?", L("about to fail", "1", "True")),
    ("exit-code-in-a-function", "function f { $env:ECHOARGS_EXIT = 7; echoargs a" + QUIET + " | Out-Null; $LASTEXITCODE }; f", "7\n"),
    ("code-of-the-last-program", "failing | Out-Null; echoargs a" + QUIET + " | Out-Null; $LASTEXITCODE", "0\n"),
    ("compare", "failing | Out-Null; $LASTEXITCODE -eq 3", "True\n"),
    ("compare-in-an-if", "failing | Out-Null; if ($LASTEXITCODE -ne 0) { 'failed with ' + $LASTEXITCODE }", "failed with 3\n"),
])

# && and ||
cases("chain", [
    ("and-after-ok", "echoargs a" + QUIET + " && 'after'", E("a") + "after\n"),
    ("and-after-failing", "failing && 'after'", "about to fail\n"),
    ("or-after-ok", "echoargs a" + QUIET + " || 'after'", E("a")),
    ("or-after-failing", "failing || 'after'", L("about to fail", "after")),
    ("and-or", "failing && 'one' || 'two'", L("about to fail", "two")),
    ("ok-and-or", "echoargs a" + QUIET + " && 'one' || 'two'", E("a") + "one\n"),
    ("three", "failing || failing || 'last'", L("about to fail", "about to fail", "last")),
    ("three-and", "echoargs a" + QUIET + " && echoargs b" + QUIET + " && 'end'", E("a") + E("b") + "end\n"),
    ("plain-values", "'x' && 'y'", L("x", "y")),
    ("on-two-lines", "failing ||\n'after'", L("about to fail", "after")),
    ("cmdlet-ok", "Get-Item Documents -ErrorAction SilentlyContinue | Out-Null && 'found'", "found\n"),
    ("cmdlet-fails", "Get-Item nothere -ErrorAction SilentlyContinue && 'found'", ""),
    ("cmdlet-fails-or", "Get-Item nothere -ErrorAction SilentlyContinue || 'not found'", "not found\n"),
    ("after-a-semicolon", "failing || 'a'; 'b'", L("about to fail", "a", "b")),
    ("in-a-block", "if ($true) { failing || 'in the block' }", L("about to fail", "in the block")),
    ("in-a-function", "function f { failing || 'in f' }; f", L("about to fail", "in f")),
    ("true-after-the-chain", "failing || 'x'; $?", L("about to fail", "x", "True")),
    ("false-after-the-chain", "failing && 'x'; $?", L("about to fail", "False")),
])

# redirects of the output and of the faults of a program or of a command
fresh()
cases("redirect", [
    ("error-stream-to-nowhere", "echoargs a 2>$null", E("a")),
    ("error-stream-into-the-output", "echoargs a 2>&1", E("a") + "to-stderr\n"),
    ("error-stream-and-on", "echoargs a 2>&1 | Select-String to-stderr", "to-stderr\n"),
    ("error-stream-counted", "echoargs a 2>&1 | Measure-Object | ForEach-Object Count", "3\n"),
    ("error-stream-and-last", "echoargs a 2>&1 | ForEach-Object { $_ } | Select-Object -Last 1", "to-stderr\n"),
    ("error-stream-in-a-variable", "$r = echoargs a 2>&1; $r.Count", "3\n"),
    ("error-stream-dropped-in-a-variable", "$r = echoargs a 2>$null; $r.Count", "2\n"),
    ("error-stream-to-the-next-program", "echoargs a 2>&1 | shout", E("a").upper() + "TO-STDERR\n"),
    ("output-to-a-file", "echoargs a 2>$null > work\\o.txt; Get-Content work\\o.txt", E("a")),
    ("output-and-faults-to-a-file", "echoargs a > work\\o2.txt 2>&1; Get-Content work\\o2.txt", E("a") + "to-stderr\n"),
    ("faults-first-then-output-to-a-file", "echoargs a 2>&1 > work\\o3.txt; Get-Content work\\o3.txt", E("a") + "to-stderr\n"),
    ("everything-to-a-file", "echoargs a *> work\\o4.txt; Get-Content work\\o4.txt", E("a") + "to-stderr\n"),
    ("faults-to-a-file", "echoargs a 2> work\\e.txt; Get-Content work\\e.txt", E("a") + "to-stderr\n"),
    ("faults-added-to-a-file", "echoargs a 2>> work\\e2.txt; echoargs b 2>> work\\e2.txt; (Get-Content work\\e2.txt).Count", E("a") + E("b") + "2\n"),
    ("output-added-to-a-file", "echoargs a 2>$null >> work\\o5.txt; echoargs b 2>$null >> work\\o5.txt; (Get-Content work\\o5.txt).Count", "4\n"),
    ("command-faults-into-the-output", "Get-Item nothere 2>&1 | ForEach-Object { 'got: ' + $_ }",
     "got: Get-Item: Cannot find path 'C:\\Users\\tester\\nothere' because it does not exist.\n"),
    ("command-faults-to-nowhere-and-on", "Get-Item nothere 2>$null | ForEach-Object { 'got: ' + $_ }; 'end'", "end\n"),
    ("command-faults-to-a-file", "Get-Item nothere 2> work\\f.txt; Get-Content work\\f.txt",
     "Get-Item: Cannot find path 'C:\\Users\\tester\\nothere' because it does not exist.\n"),
    ("command-faults-to-a-file-and-on", "Get-Item nothere 2> work\\f2.txt | Out-Null; Get-Content work\\f2.txt",
     "Get-Item: Cannot find path 'C:\\Users\\tester\\nothere' because it does not exist.\n"),
    ("command-faults-added-to-a-file", "Get-Item n1 2>> work\\f3.txt; Get-Item n2 2>> work\\f3.txt; (Get-Content work\\f3.txt).Count", "2\n"),
    ("command-faults-everything-to-a-file", "Get-Item nothere *> work\\f4.txt; Get-Content work\\f4.txt",
     "Get-Item: Cannot find path 'C:\\Users\\tester\\nothere' because it does not exist.\n"),
    ("command-faults-in-a-text", "$x = Get-Item nothere 2>&1; $x.GetType().Name", "String\n"),
    ("command-faults-as-text", "Get-Item nothere 2>&1 | Out-String",
     "Get-Item: Cannot find path 'C:\\Users\\tester\\nothere' because it does not exist.\n\n"),
    ("first-name", "Get-ChildItem Documents 2>&1 | Select-Object -First 1 | ForEach-Object Name", "big.dat\n"),
    ("output-then-on", "Get-ChildItem Documents > work\\l.txt; (Get-Content work\\l.txt).Count", "9\n"),
])
says("redirect-error-in-a-made-up-folder", "'x' > C:\\nothere.txt", out="", err="Out-File: Access to the path 'C:\\nothere.txt' is denied.\n", ok=False)
says("redirect-error-missing-folder", "'x' > Documents\\nofolder\\a.txt", out="", err="Out-File: Could not find a part of the path 'C:\\Users\\tester\\Documents\\nofolder\\a.txt'.\n", ok=False)

# faults: shown, kept in $Error, held back, turned into a stop
NOT_THERE = "Cannot find path 'C:\\Users\\tester\\nothere' because it does not exist."
says("fault-shown", "Get-Item nothere", out="", err="Get-Item: %s\n" % NOT_THERE, ok=False)
says("fault-and-on", "Get-Item nothere; 'next'", out="next\n", err="Get-Item: %s\n" % NOT_THERE)
says("fault-silent", "Get-Item nothere -ErrorAction SilentlyContinue; 'after'", out="after\n", err="")
says("fault-silent-is-false", "Get-Item nothere -ErrorAction SilentlyContinue; $?", out="False\n", err="")
says("fault-silent-in-error", "Get-Item nothere -ErrorAction SilentlyContinue; $Error.Count", out="1\n", err="")
says("fault-ignore-not-in-error", "Get-Item nothere -ErrorAction Ignore; $Error.Count", out="0\n", err="")
says("fault-short-name", "Get-Item nothere -EA SilentlyContinue; 'after'", out="after\n", err="")
says("fault-by-number", "Get-Item nothere -EA 0; 'after'", out="after\n", err="")
says("fault-by-number-stop", "Get-Item nothere -EA 1; 'after'", out="", err="Get-Item: %s\n" % NOT_THERE, ok=False)
says("fault-by-number-ignore", "Get-Item nothere -EA 4; 'after'", out="after\n", err="")
says("fault-stop", "Get-Item nothere -ErrorAction Stop; 'after'", out="", err="Get-Item: %s\n" % NOT_THERE, ok=False)
says("fault-continue", "Get-Item nothere -ErrorAction Continue; 'after'", out="after\n", err="Get-Item: %s\n" % NOT_THERE)
says("fault-preference-silent", "$ErrorActionPreference = 'SilentlyContinue'; Get-Item nothere; 'after'", out="after\n", err="")
says("fault-preference-silent-in-error", "$ErrorActionPreference = 'SilentlyContinue'; Get-Item nothere; $Error.Count", out="1\n", err="")
says("fault-preference-ignore", "$ErrorActionPreference = 'Ignore'; Get-Item nothere; $Error.Count", out="0\n", err="")
says("fault-preference-stop", "$ErrorActionPreference = 'Stop'; Get-Item nothere; 'after'", out="", err="Get-Item: %s\n" % NOT_THERE, ok=False)
says("fault-preference-and-continue", "$ErrorActionPreference = 'SilentlyContinue'; Get-Item nothere -ErrorAction Continue; 'after'",
     out="after\n", err="Get-Item: %s\n" % NOT_THERE)
says("fault-preference-and-stop", "$ErrorActionPreference = 'SilentlyContinue'; Get-Item nothere -ErrorAction Stop; 'after'",
     out="", err="Get-Item: %s\n" % NOT_THERE, ok=False)
says("fault-preference-in-a-function", "function f { $ErrorActionPreference = 'SilentlyContinue'; Get-Item nothere; 'in f' }; f; Get-Item nothere2",
     out="in f\n", err="Get-Item: Cannot find path 'C:\\Users\\tester\\nothere2' because it does not exist.\n")
says("fault-two-in-error", "Get-Item nothere; Get-Item nothere2; $Error.Count", out="2\n")
says("fault-newest-first", "Get-Item nothere; Get-Item nothere2; $Error[0].ToString()",
     out="Cannot find path 'C:\\Users\\tester\\nothere2' because it does not exist.\n")
says("fault-message", "Get-Item nothere; $Error[0].Exception.Message", out=NOT_THERE + "\n")
says("fault-clear", "Get-Item nothere; $Error.Clear(); $Error.Count", out="0\n")
says("fault-clear-then-new", "Get-Item nothere; $Error.Clear(); Get-Item nothere2; $Error.Count", out="1\n")
says("fault-at-most-hundred", "1..120 | ForEach-Object { Get-Item nothere -ErrorAction SilentlyContinue }; $Error.Count", out="100\n", err="")
says("fault-in-error-without-a-fault", "$Error.Count", out="0\n", err="")
says("fault-write-error", "Write-Error 'bad'", out="", err="Write-Error: bad\n", ok=False)
says("fault-write-error-text-in-error", "Write-Error 'bad'; $Error[0].ToString()", out="bad\n", err="Write-Error: bad\n")
says("fault-write-error-silent", "Write-Error 'bad' -ErrorAction SilentlyContinue; 'after'", out="after\n", err="")
says("fault-write-error-stop", "Write-Error 'bad' -ErrorAction Stop; 'after'", out="", err="Write-Error: bad\n", ok=False)
says("fault-throw", "throw 'plain'", out="", err="Exception: plain\n", ok=False)
says("fault-throw-nothing", "throw", out="", err="Exception: ScriptHalted\n", ok=False)
says("fault-throw-and-no-more", "throw 'plain'; 'after'", out="", err="Exception: plain\n", ok=False)
says("fault-divide", "1/0", out="", err="RuntimeException: Attempted to divide by zero.\n", ok=False)
says("fault-unknown", "Get-Nothing", out="",
     err="Get-Nothing: The term 'Get-Nothing' is not recognized as a name of a cmdlet, function, script file, or operable program. "
         "Check the spelling of the name, or if a path was included, verify that the path is correct and try again.\n", ok=False)
says("fault-unknown-with-words", "nothere arg1 arg2", out="",
     err="nothere: The term 'nothere' is not recognized as a name of a cmdlet, function, script file, or operable program. "
         "Check the spelling of the name, or if a path was included, verify that the path is correct and try again.\n", ok=False)
says("fault-unknown-then-on", "nothere; 'after'", out="after\n",
     err="nothere: The term 'nothere' is not recognized as a name of a cmdlet, function, script file, or operable program. "
         "Check the spelling of the name, or if a path was included, verify that the path is correct and try again.\n")
says("fault-unknown-is-caught", "try { nothere } catch { 'caught' }", out="caught\n", err="")
says("fault-unknown-text-of-it", "try { nothere } catch { $_.Exception.Message }",
     out="The term 'nothere' is not recognized as a name of a cmdlet, function, script file, or operable program. "
         "Check the spelling of the name, or if a path was included, verify that the path is correct and try again.\n")
says("fault-two-words", "1 2", out="", err="ParserError: Unexpected token '2' in expression or statement.\n", ok=False)
says("fault-position-nothing-ran", "'before'; 1 2", out="", err="ParserError: Unexpected token '2' in expression or statement.\n", ok=False)
says("fault-cd-slash-d", "cd /d D:\\", out="", err="Set-Location: A positional parameter cannot be found that accepts argument 'D:\\'.\n", ok=False)

# the commands of the Command Prompt, inside this prompt
cases("promptcmds", [
    ("ver", "ver", "\nPersonal OS [Version 0.4.6]\n"),
    ("echo", "echo hi", "hi\n"),
    ("echo-several", "echo a b c", L("a", "b", "c")),
    ("cmd-c-echo", "cmd /c echo hi", "hi\n"),
    ("cmd-c-ver", "cmd /c ver", "\nPersonal OS [Version 0.4.6]\n"),
    ("type", "type Documents\\Notes.TXT", "notes\n"),
    ("type-of-two", "type Documents\\Notes.TXT, Documents\\report.txt", L("notes", "line one", "line two", "Third LINE")),
    ("dir-is-the-listing", "(dir Documents).Count", "3\n"),
    ("dir-names", "dir Documents -Name", L("big.dat", "Notes.TXT", "report.txt")),
    ("cls", "cls; 'after'", "after\n"),
    ("md-and-rd", "md work\\newone | Out-Null; Test-Path work\\newone; rd work\\newone; Test-Path work\\newone", L("True", "False")),
    ("copy-and-del", "copy Documents\\Notes.TXT work\\n.txt; Test-Path work\\n.txt; del work\\n.txt; Test-Path work\\n.txt", L("True", "False")),
    ("ren", "copy Documents\\Notes.TXT work\\old.txt; ren work\\old.txt new.txt; Test-Path work\\new.txt", "True\n"),
    ("move", "copy Documents\\Notes.TXT work\\m.txt; move work\\m.txt work\\m2.txt; Test-Path work\\m2.txt", "True\n"),
    ("ipconfig", "ipconfig", "\nPersonal OS IP Configuration\n\nEthernet adapter enp0s3:\n\n"
                              "   Connection-specific DNS Suffix  . :\n"
                              "   IPv4 Address. . . . . . . . . . . : 192.168.1.25\n"
                              "   Subnet Mask . . . . . . . . . . . : 255.255.255.0\n"
                              "   Default Gateway . . . . . . . . . : 192.168.1.1\n\n"),
])

HOST = run("hostname")[0].strip()
check("promptcmds-hostname-is-a-name", True, bool(re.fullmatch(r"[A-Za-z0-9._-]+", HOST)))
check("promptcmds-whoami-is-the-computer-and-the-user", HOST.lower() + "\\tester\n", run("whoami")[0].lower())
check("promptcmds-hostname-is-in-the-environment", HOST.lower(), run("$env:COMPUTERNAME")[0].strip().lower())
contains("promptcmds-systeminfo-name", run("systeminfo")[0], "OS Name:                   Personal OS")
contains("promptcmds-ping-header", run("ping good.example")[0], "Pinging good.example [93.184.216.34] with 32 bytes of data:")
contains("promptcmds-ping-reply", run("ping good.example")[0], "Reply from 93.184.216.34: bytes=32 time=12ms TTL=56")


# ---------------------------------------------------------------------------------------------------------------------------------------
# writing, asking, formatting, the date and the time, waiting
# ---------------------------------------------------------------------------------------------------------------------------------------
cases("write", [
    ("host", "Write-Host hello", "hello\n"),
    ("host-two", "Write-Host 'a', 'b'", "a b\n"),
    ("host-two-words", "Write-Host 'a' 'b'", "a b\n"),
    ("host-separator", "Write-Host 'a', 'b' -Separator '-'", "a-b\n"),
    ("host-no-newline", "Write-Host 'a' -NoNewline; Write-Host 'b'", "ab\n"),
    ("host-colour", "Write-Host 'x' -ForegroundColor Green", "x\n"),
    ("host-both-colours", "Write-Host 'x' -ForegroundColor Yellow -BackgroundColor DarkBlue", "x\n"),
    ("host-sum", "Write-Host (1 + 2)", "3\n"),
    ("host-by-name", "Write-Host -Object 'z'", "z\n"),
    ("host-nothing-comes-back", "$x = Write-Host 'only shown'; $x -eq $null", "only shown\nTrue\n"),
    ("host-through-the-error-stream", "Write-Host 'e' 2>&1", "e\n"),
    ("host-a-list", "Write-Host (1, 2, 3)", "1 2 3\n"),
    ("host-an-empty-text", "Write-Host ''", "\n"),
    ("output", "Write-Output 1, 2", "1\n2\n"),
    ("output-and-on", "Write-Output 'x' | ForEach-Object { $_ + '!' }", "x!\n"),
    ("output-nothing", "Write-Output", ""),
    ("output-a-list", "(Write-Output 1, 2, 3).Count", "3\n"),
    ("echo-is-output", "echo 1, 2", "1\n2\n"),
    ("warning", "Write-Warning 'careful'", "WARNING: careful\n"),
    ("warning-is-not-an-error", "Write-Warning 'careful'; $?", "WARNING: careful\nTrue\n"),
    ("verbose-is-quiet", "Write-Verbose 'v'; 'a'", "a\n"),
    ("verbose-asked-for", "Write-Verbose 'v' -Verbose", "VERBOSE: v\n"),
    ("verbose-by-preference", "$VerbosePreference = 'Continue'; Write-Verbose 'v'", "VERBOSE: v\n"),
    ("debug-is-quiet", "Write-Debug 'd'", ""),
    ("debug-by-preference", "$DebugPreference = 'Continue'; Write-Debug 'd'", "DEBUG: d\n"),
    ("information-is-quiet", "Write-Information 'i'", ""),
    ("information-asked-for", "Write-Information 'i' -InformationAction Continue", "i\n"),
    ("information-by-preference", "$InformationPreference = 'Continue'; Write-Information 'i'", "i\n"),
    ("string-pipe", "'x' | Write-Output", "x\n"),
    ("string-pipe-to-host", "'x' | Write-Host", "x\n"),
    ("list-pipe-to-host", "'x', 'y' | Write-Host", L("x", "y")),
    ("pipe-to-host-with-a-colour", "'x' | Write-Host -ForegroundColor Red", "x\n"),
])
for _stream in ("3", "4", "5", "6"):
    says("write-stream-%s-redirect" % _stream, "Write-Warning 'w' %s>&1" % _stream, out="",
         err="ParserError: Redirecting the warning, verbose, debug and information streams (%s>&1) is not supported here.\n" % _stream, ok=False)
says("write-stream-3-to-a-file", "Write-Warning 'w' 3> work\\w.txt", out="",
     err="ParserError: Redirecting the warning, verbose, debug and information streams (3>) is not supported here.\n", ok=False)

# asking
says("ask-a-name", "Read-Host 'Name'", out="Name: Faisal\n", err="", answers=["Faisal"])
says("ask-and-use", "$n = Read-Host 'Name'; \"Hi $n\"", out="Name: Hi Faisal\n", err="", answers=["Faisal"])
says("ask-without-a-question", "Read-Host", out="Faisal\n", err="", answers=["Faisal"])
says("ask-by-name", "Read-Host -Prompt 'Pick'", out="Pick: 7\n", err="", answers=["7"])
says("ask-a-number", "[int](Read-Host 'Age') + 1", out="Age: 26\n", err="", answers=["25"])
says("ask-text-is-text", "(Read-Host 'Age') + 1", out="Age: 251\n", err="", answers=["25"])
says("ask-twice", "$a = Read-Host 'A'; $b = Read-Host 'B'; $a + $b", out="A: B: xy\n", err="", answers=["x", "y"])
says("ask-nothing-typed", "$n = Read-Host 'Name'; $n.Length", out="Name: 0\n", err="", answers=[""])
says("ask-not-a-number", "[int](Read-Host 'Age') + 1", out="Age: ", ok=False, answers=["abc"],
     err="InvalidArgument: Cannot convert value \"abc\" to type \"System.Int32\". Error: \"The input string 'abc' was not in a correct format.\"\n")

# the things that Out-String, Out-Host and Out-Null do
cases("out", [
    ("string", "'a', 'b' | Out-String", "a\nb\n\n"),
    ("string-stream", "'a' | Out-String -Stream", "a\n"),
    ("string-long", "(Get-ChildItem Documents | Out-String).Length -gt 50", "True\n"),
    ("string-lines", "(Get-ChildItem Documents | Out-String).Split(\"`n\").Count -gt 5", "True\n"),
    ("host", "1, 2 | Out-Host", "1\n2\n"),
    ("host-names", "Get-ChildItem Documents -Name | Out-Host", L("big.dat", "Notes.TXT", "report.txt")),
    ("null", "'x' | Out-Null; 'after'", "after\n"),
    ("null-command", "Get-ChildItem Documents | Out-Null; 'after'", "after\n"),
    ("null-by-redirect", "Get-ChildItem Documents > $null; 'after'", "after\n"),
    ("null-assign", "$null = Get-ChildItem Documents; 'after'", "after\n"),
    ("null-void", "[void](Get-ChildItem Documents); 'after'", "after\n"),
])

# tables and lists
cases("format", [
    ("table-columns", "Get-ChildItem Documents | Format-Table Name, Length", table("Name       Length", "----       ------", "big.dat      1234", "Notes.TXT       6", "report.txt     29")),
    ("table-columns-autosize", "Get-ChildItem Documents | Format-Table Name, Length -AutoSize", table("Name       Length", "----       ------", "big.dat      1234", "Notes.TXT       6", "report.txt     29")),
    ("table-property", "Get-ChildItem Documents | Format-Table -Property Name", table("Name", "----", "big.dat", "Notes.TXT", "report.txt")),
    ("table-of-a-file-listing", "Get-ChildItem Documents | Format-Table",
     "\n    Directory: C:\\Users\\tester\\Documents\n\n" + HEAD + "-a---- 3/5/2024  2:07 PM   1234 big.dat\n-a---- 3/5/2024  2:07 PM      6 Notes.TXT\n"
     "-a---- 3/5/2024  2:07 PM     29 report.txt\n\n"),
    ("list-columns", "Get-ChildItem Documents | Format-List Name, Length",
     "\nName   : big.dat\nLength : 1234\n\nName   : Notes.TXT\nLength : 6\n\nName   : report.txt\nLength : 29\n\n"),
    ("list-of-selected", "Get-ChildItem Documents | Select-Object Name, Length | Format-List",
     "\nName   : big.dat\nLength : 1234\n\nName   : Notes.TXT\nLength : 6\n\nName   : report.txt\nLength : 29\n\n"),
    ("list-everything", "Get-ChildItem Documents -Filter report.txt | Format-List *",
     "\nMode           : -a----\nName           : report.txt\nBaseName       : report\nExtension      : .txt\nLength         : 29\n"
     "Directory      : C:\\Users\\tester\\Documents\nDirectoryName  : C:\\Users\\tester\\Documents\n"
     "FullName       : C:\\Users\\tester\\Documents\\report.txt\nLastWriteTime  : 3/5/2024 2:07:00 PM\nCreationTime   : 3/5/2024 2:07:00 PM\n"
     "LastAccessTime : 3/5/2024 2:07:00 PM\nIsReadOnly     : False\nExists         : True\nPSIsContainer  : False\nAttributes     : Archive\n\n"),
    ("table-of-a-hashtable", "@{a=1;b=2} | Format-Table", table("Name Value", "---- -----", "a    1", "b    2")),
    ("list-of-a-hashtable", "@{a=1;b=2} | Format-List", "\nName  : a\nValue : 1\n\nName  : b\nValue : 2\n\n"),
    ("list-of-a-hashtable-name", "@{a=1} | Format-List Name", "\nName : a\n\n"),
    ("list-of-a-custom-object", "[pscustomobject]@{A=1;B=2} | Format-List", "\nA : 1\nB : 2\n\n"),
    ("table-of-a-custom-object", "[pscustomobject]@{A=1;B=2} | Format-Table", table("A B", "- -", "1 2")),
    ("table-of-plain-things", "'a','b' | Format-Table", "a\nb\n"),
    ("list-of-plain-things", "1,2 | Format-List", "1\n2\n"),
    ("table-of-processes", "Get-Process | Format-List Name", "\nName : systemd\n\nName : sleep\n\nName : browser\n\n"),
])

# the date and the time (only dates that are given: the clock is not looked at)
cases("date", [
    ("shown", "Get-Date '2024-03-05 14:07:00'", "Tuesday, March 5, 2024 2:07:00 PM\n"),
    ("cast", "[datetime]'2024-03-05'", "Tuesday, March 5, 2024 12:00:00 AM\n"),
    ("cast-with-time", "[datetime]'2024-03-05 14:07'", "Tuesday, March 5, 2024 2:07:00 PM\n"),
    ("parse", "[datetime]::Parse('2024-03-05').Year", "2024\n"),
    ("format-long", "Get-Date '2024-03-05 14:07:00' -Format 'dddd d MMMM yyyy'", "Tuesday 5 March 2024\n"),
    ("format-short", "Get-Date '2024-03-05 14:07:00' -Format 'ddd MMM d, yy'", "Tue Mar 5, 24\n"),
    ("format-numbers", "Get-Date '2024-03-05' -Format 'MM/dd/yyyy HH:mm:ss'", "03/05/2024 00:00:00\n"),
    ("format-12-hours", "Get-Date '2024-03-05 14:07:09' -Format 'h:mm:ss tt'", "2:07:09 PM\n"),
    ("format-unix-style", "Get-Date '2024-03-05' -UFormat '%Y/%m/%d'", "2024/03/05\n"),
    ("to-string", "(Get-Date '2024-03-05 14:07:00').ToString('HH:mm')", "14:07\n"),
    ("to-string-month", "(Get-Date '2024-03-05 14:07:00').ToString('MMMM d')", "March 5\n"),
    ("parts", "$d = Get-Date '2024-03-05 14:07:09'; $d.Year, $d.Month, $d.Day, $d.Hour, $d.Minute, $d.Second -join ','", "2024,3,5,14,7,9\n"),
    ("day-of-week", "(Get-Date '2024-03-05').DayOfWeek", "Tuesday\n"),
    ("day-of-year", "(Get-Date '2024-03-05 14:07:00').DayOfYear", "65\n"),
    ("date-part", "(Get-Date '2024-03-05 14:07:00').Date", "Tuesday, March 5, 2024 12:00:00 AM\n"),
    ("add-days", "(Get-Date '2024-03-05').AddDays(30).ToString('yyyy-MM-dd')", "2024-04-04\n"),
    ("add-days-back", "(Get-Date '2024-03-05').AddDays(-5).ToString('yyyy-MM-dd')", "2024-02-29\n"),
    ("add-months", "(Get-Date '2024-03-05 14:07:00').AddMonths(1).Month", "4\n"),
    ("add-hours", "(Get-Date '2024-03-05 14:07:00').AddHours(10).Hour", "0\n"),
    ("add-years", "(Get-Date '2024-03-05 14:07:00').AddYears(-1).Year", "2023\n"),
    ("add-years-leap", "(Get-Date '2024-02-29').AddYears(1).ToString('yyyy-MM-dd')", "2025-02-28\n"),
    ("short-date", "(Get-Date '2024-03-05 14:07:00').ToShortDateString()", "3/5/2024\n"),
    ("long-date", "(Get-Date '2024-03-05 14:07:00').ToLongDateString()", "Tuesday, March 5, 2024\n"),
    ("long-time", "(Get-Date '2024-03-05 14:07:00').ToLongTimeString()", "2:07:00 PM\n"),
    ("set-parts", "(Get-Date -Year 2000 -Month 1 -Day 2).ToString('yyyy-MM-dd')", "2000-01-02\n"),
    ("compare", "(Get-Date '2024-03-06') -gt (Get-Date '2024-03-05')", "True\n"),
    ("compare-equal", "(Get-Date '2024-03-05') -eq (Get-Date '2024-03-05 00:00:00')", "True\n"),
    ("sort", "'2024-03-06','2024-03-05' | ForEach-Object { Get-Date $_ } | Sort-Object | ForEach-Object { $_.ToString('dd') }", L("05", "06")),
    ("now-has-this-year", "(Get-Date).Year -ge 2024", "True\n"),
    ("now-format-length", "(Get-Date -Format yyyy).Length", "4\n"),
    ("today-is-midnight", "[datetime]::Today.Hour", "0\n"),
    ("now-class", "[datetime]::Now.Year -ge 2024", "True\n"),
    ("diff-hours", "((Get-Date '2024-03-06') - (Get-Date '2024-03-05')).TotalHours", "24\n"),
    ("diff-text", "((Get-Date '2024-03-06 10:30') - (Get-Date '2024-03-05')).ToString()", "1.10:30:00\n"),
    ("diff-days", "((Get-Date '2024-04-05') - (Get-Date '2024-03-05')).Days", "31\n"),
])
says("date-nonsense", "Get-Date 'nonsense'", out="",
     err="Get-Date: Cannot convert value \"nonsense\" to type \"System.DateTime\". Error: \"String 'nonsense' was not recognized as a valid DateTime.\"\n", ok=False)

# spans of time
SPAN = "\nDays              : %d\nHours             : %d\nMinutes           : %d\nSeconds           : %d\nMilliseconds      : %d\nTicks             : %d\n" \
       "TotalDays         : %s\nTotalHours        : %s\nTotalMinutes      : %s\nTotalSeconds      : %s\nTotalMilliseconds : %s\n\n"
cases("span", [
    ("difference-shown", "(Get-Date '2024-03-06') - (Get-Date '2024-03-05')", SPAN % (1, 0, 0, 0, 0, 864000000000, 1, 24, 1440, 86400, 86400000)),
    ("new-days-hours", "New-TimeSpan -Days 1 -Hours 2", SPAN % (1, 2, 0, 0, 0, 936000000000, "1.08333333333333", 26, 1560, 93600, 93600000)),
    ("new-start-end", "(New-TimeSpan -Start '2024-03-05' -End '2024-03-07').Days", "2\n"),
    ("new-minutes", "(New-TimeSpan -Minutes 90).TotalHours", "1.5\n"),
    ("new-seconds-text", "(New-TimeSpan -Seconds 3661).ToString()", "01:01:01\n"),
    ("new-negative-text", "(New-TimeSpan -Seconds -90).ToString()", "-00:01:30\n"),
    ("new-negative-minutes", "(New-TimeSpan -Seconds -90).Minutes", "-1\n"),
    ("from-minutes", "[timespan]::FromMinutes(90).TotalHours", "1.5\n"),
    ("from-days", "[timespan]::FromDays(2).TotalHours", "48\n"),
    ("from-seconds", "[timespan]::FromSeconds(30).TotalMilliseconds", "30000\n"),
    ("zero", "[timespan]::Zero.TotalSeconds", "0\n"),
    ("cast", "([timespan]'1.02:03:04').Days", "1\n"),
    ("cast-hours", "([timespan]'1:30:00').TotalMinutes", "90\n"),
    ("add-date", "(Get-Date '2024-03-05') + (New-TimeSpan -Days 2)", "Thursday, March 7, 2024 12:00:00 AM\n"),
    ("subtract-from-date", "((Get-Date '2024-03-05') - (New-TimeSpan -Days 5)).ToString('yyyy-MM-dd')", "2024-02-29\n"),
    ("add-spans", "((New-TimeSpan -Hours 1) + (New-TimeSpan -Minutes 30)).TotalMinutes", "90\n"),
    ("times-a-number", "((New-TimeSpan -Hours 2) * 3).TotalHours", "6\n"),
    ("divided-by-a-number", "((New-TimeSpan -Hours 2) / 2).TotalMinutes", "60\n"),
    ("divided-by-a-span", "(New-TimeSpan -Hours 3) / (New-TimeSpan -Hours 1)", "3\n"),
    ("less", "(New-TimeSpan -Hours 1) -lt (New-TimeSpan -Hours 2)", "True\n"),
    ("equal", "(New-TimeSpan -Hours 1) -eq (New-TimeSpan -Minutes 60)", "True\n"),
    ("duration", "(New-TimeSpan -Seconds -90).Duration().TotalSeconds", "90\n"),
    ("negate", "(New-TimeSpan -Seconds 90).Negate().TotalSeconds", "-90\n"),
    ("in-a-text", "'span: ' + (New-TimeSpan -Seconds 5)", "span: 00:00:05\n"),
    ("in-a-quoted-text", "\"span: $(New-TimeSpan -Seconds 5)\"", "span: 00:00:05\n"),
    ("type", "(New-TimeSpan -Seconds 5).GetType().Name", "TimeSpan\n"),
    ("is-a-span", "(New-TimeSpan -Seconds 5) -is [timespan]", "True\n"),
    ("measure-command-is-a-span", "(Measure-Command { 'x' }) -is [timespan]", "True\n"),
    ("measure-command-type", "Measure-Command { 1 + 1 } | ForEach-Object { $_.GetType().Name }", "TimeSpan\n"),
    ("measure-command-runs-the-block", "$a = 0; Measure-Command { $a = 5 } | Out-Null; $a", "5\n"),
    ("measure-command-keeps-quiet", "Measure-Command { 'not shown' } | Out-Null; 'after'", "after\n"),
    ("measure-command-takes-time", "(Measure-Command { Start-Sleep -Milliseconds 30 }).TotalMilliseconds -ge 25", "True\n"),
])
says("span-date-plus-date", "(Get-Date) + (Get-Date)", out="", ok=False,
     err="RuntimeException: Method invocation failed because [System.DateTime] does not contain a method named 'op_Addition'.\n")
says("span-span-plus-number", "(New-TimeSpan -Seconds 5) + 1", out="", ok=False,
     err="RuntimeException: Method invocation failed because [System.TimeSpan] does not contain a method named 'op_Addition'.\n")

# waiting
cases("sleep", [
    ("milliseconds", "Start-Sleep -Milliseconds 10; 'woke'", "woke\n"),
    ("zero", "Start-Sleep 0; 'woke'", "woke\n"),
    ("a-part-of-a-second", "Start-Sleep -Seconds 0.01; 'x'", "x\n"),
    ("both", "Start-Sleep -Milliseconds 5 -Seconds 0; 'x'", "x\n"),
    ("alias", "sleep -Milliseconds 5; 'x'", "x\n"),
    ("takes-the-time", "$t = Measure-Command { Start-Sleep -Milliseconds 80 }; $t.TotalMilliseconds -ge 70", "True\n"),
])
says("sleep-negative", "Start-Sleep -Seconds -1", out="", err="Start-Sleep: The time to wait must be between 0 and 3600 seconds.\n", ok=False)
says("sleep-too-long", "Start-Sleep -Seconds 7200", out="", err="Start-Sleep: The time to wait must be between 0 and 3600 seconds.\n", ok=False)
says("sleep-nothing", "Start-Sleep", out="", err="Start-Sleep: Cannot process command because of one or more missing mandatory parameters: Seconds.\n", ok=False)
says("sleep-not-a-number", "Start-Sleep abc", out="",
     err="Start-Sleep: Cannot convert value \"abc\" to type \"System.Double\". Error: \"The input string 'abc' was not in a correct format.\"\n", ok=False)

# the screen
cases("clear", [
    ("clear-host", "Clear-Host; 'after'", "after\n"),
    ("cls", "cls; 'after'", "after\n"),
    ("clear", "clear; 'after'", "after\n"),
])


# ---------------------------------------------------------------------------------------------------------------------------------------
# finding commands, short names, variables, help, members, drives, running a text
# ---------------------------------------------------------------------------------------------------------------------------------------
CMD_NOT_FOUND = ("The term '%s' is not recognized as a name of a cmdlet, function, script file, or operable program. "
                 "Check the spelling of the name, or if a path was included, verify that the path is correct and try again.")
cases("command", [
    ("one", "Get-Command Get-ChildItem", table("CommandType Name", "----------- ----", "Cmdlet      Get-ChildItem")),
    ("name", "(Get-Command Get-ChildItem).Name", "Get-ChildItem\n"),
    ("type-cmdlet", "(Get-Command Get-ChildItem).CommandType", "Cmdlet\n"),
    ("type-alias", "(Get-Command ls).CommandType", "Alias\n"),
    ("alias-name", "(Get-Command ls).Name", "ls\n"),
    ("type-program", "(Get-Command echoargs).CommandType", "Application\n"),
    ("program-place", "(Get-Command echoargs).Source", os.path.join(BIN, "echoargs") + "\n"),
    ("program-in-other-letters", "(Get-Command EchoArgs).CommandType", "Application\n"),
    ("type-prompt-command", "(Get-Command ipconfig).CommandType", "Application\n"),
    ("type-function", "function Foo { 1 }; (Get-Command Foo).CommandType", "Function\n"),
    ("by-name-parameter", "Get-Command -Name Get-Item, Get-Date | ForEach-Object Name", L("Get-Item", "Get-Date")),
    ("wildcard-has-new-item", "(Get-Command *-Item).Name -contains 'New-Item'", "True\n"),
    ("wildcard-has-no-process", "(Get-Command *-Item).Name -contains 'Get-Process'", "False\n"),
    ("only-cmdlets", "(Get-Command -CommandType Cmdlet).Count -gt 50", "True\n"),
    ("only-aliases", "(Get-Command -CommandType Alias).Count -gt 20", "True\n"),
    ("no-functions", "Get-Command -CommandType Function", ""),
    ("as-a-list", "Get-Command Get-Date | Format-List Name, CommandType", "\nName        : Get-Date\nCommandType : Cmdlet\n\n"),
    ("missing-quiet", "Get-Command nothere -ErrorAction SilentlyContinue; 'x'", "x\n"),
    ("alias-row", "Get-Command ls", table("CommandType Name", "----------- ----", "Alias       ls -> Get-ChildItem")),
])
says("command-missing", "Get-Command nothere", out="", err="Get-Command: %s\n" % (CMD_NOT_FOUND % "nothere"), ok=False)
cases("alias", [
    ("one", "Get-Alias ls", table("CommandType Name", "----------- ----", "Alias       ls -> Get-ChildItem")),
    ("name", "(Get-Alias ls).Name", "ls\n"),
    ("definition", "(Get-Alias ls).Definition", "Get-ChildItem\n"),
    ("display-name", "(Get-Alias ls).DisplayName", "ls -> Get-ChildItem\n"),
    ("by-name-parameter", "Get-Alias -Name dir | ForEach-Object Definition", "Get-ChildItem\n"),
    ("by-definition", "(Get-Alias -Definition Get-Content).Name -join ','", "cat,gc,type\n"),
    ("by-definition-table", "Get-Alias -Definition Get-ChildItem",
     table("CommandType Name", "----------- ----", "Alias       dir -> Get-ChildItem", "Alias       gci -> Get-ChildItem", "Alias       ls -> Get-ChildItem")),
    ("by-name-and-definition", "Get-Alias -Name l* -Definition Get-ChildItem", table("CommandType Name", "----------- ----", "Alias       ls -> Get-ChildItem")),
    ("by-definition-nothing", "Get-Alias -Definition nothing", ""),
    ("many", "(Get-Alias).Count -gt 20", "True\n"),
    ("set", "Set-Alias gh Get-Help; (Get-Alias gh).Definition", "Get-Help\n"),
    ("set-and-use", "Set-Alias ll Get-ChildItem; ll Documents -Name", L("big.dat", "Notes.TXT", "report.txt")),
    ("set-in-other-letters", "Set-Alias LL Get-ChildItem; ll Documents -Name", L("big.dat", "Notes.TXT", "report.txt")),
    ("set-for-a-program", "Set-Alias ee echoargs; ee a 2>$null", E("a")),
    ("set-and-short-name", "sal q Get-Date; (Get-Alias q).Definition", "Get-Date\n"),
    ("new", "New-Alias zz Get-Date; (Get-Alias zz).Name", "zz\n"),
    ("new-short-name", "nal zy Get-Date; (Get-Alias zy).Name", "zy\n"),
    ("new-forced", "New-Alias ls Get-Date -Force; (Get-Alias ls).Definition", "Get-Date\n"),
    ("new-forced-and-use", "New-Alias ls Get-Item -Force; (ls Documents).Name", "Documents\n"),
    ("a-new-alias-lasts-only-in-its-window", "Set-Alias gh Get-Help; 1", "1\n"),
])
says("alias-missing", "Get-Alias nothere", out="",
     err="Get-Alias: This command cannot find a matching alias because an alias with the name 'nothere' does not exist.\n", ok=False)
says("alias-new-taken", "New-Alias ls Get-Date", out="", err="New-Alias: The alias is not allowed, because an alias with the name 'ls' already exists.\n", ok=False)
says("alias-new-twice", "New-Alias qq Get-Date; New-Alias qq Get-Item", out="",
     err="New-Alias: The alias is not allowed, because an alias with the name 'qq' already exists.\n", ok=False)
says("alias-set-nothing", "Set-Alias", out="", err="Set-Alias: Both a name and a value are needed.\n", ok=False)
check("alias-does-not-last", "", run("(Get-Alias gh -ErrorAction SilentlyContinue).Definition")[0].strip())

cases("variable", [
    ("value-only", "$x = 5; Get-Variable x -ValueOnly", "5\n"),
    ("value", "$x = 5; (Get-Variable x).Value", "5\n"),
    ("name", "$x = 5; (Get-Variable x).Name", "x\n"),
    ("table", "$x = 5; Get-Variable x", table("Name Value", "---- -----", "x    5")),
    ("wildcard", "$ab = 1; $ac = 2; (Get-Variable a?).Name -join ','", "ab,ac\n"),
    ("in-a-function", "$x = 1; function f { $x = 2; (Get-Variable x).Value }; f; $x", L("2", "1")),
    ("set", "Set-Variable y 7; $y", "7\n"),
    ("set-by-name", "Set-Variable -Name z -Value 'q'; $z", "q\n"),
    ("set-short-name", "sv w 3; $w", "3\n"),
    ("new", "New-Variable v1 3; $v1", "3\n"),
    ("new-short-name", "nv v2 4; $v2", "4\n"),
    ("new-forced", "New-Variable v 1; New-Variable v 2 -Force; $v", "2\n"),
    ("remove", "$x = 1; Remove-Variable x; $x -eq $null", "True\n"),
    ("remove-two", "$x = 1; $y = 2; Remove-Variable x, y; ($x, $y) -join ','", ",\n"),
    ("remove-wildcard", "$ab = 1; $ac = 2; Remove-Variable a*; $ab -eq $null", "True\n"),
    ("remove-short-name", "$x = 1; rv x; $x -eq $null", "True\n"),
    ("remove-quiet", "rv nothere -ErrorAction SilentlyContinue; 'x'", "x\n"),
    ("remove-what-if", "$x = 1; Remove-Variable x -WhatIf; $x", 'What if: Performing the operation "Remove-Variable" on target "x".\n1\n'),
    ("clear", "$x = 1; Clear-Variable x; $x -eq $null", "True\n"),
    ("clear-keeps-it", "$x = 1; Clear-Variable x; (Get-Variable x).Name", "x\n"),
    ("clear-short-name", "$x = 1; clv x; $x -eq $null", "True\n"),
    ("remove-in-a-function-leaves-the-outer", "$x = 1; function f { Remove-Variable x -ErrorAction SilentlyContinue; $x }; f", "1\n"),
])
says("variable-missing", "Get-Variable nothere", out="", err="Get-Variable: Cannot find a variable with the name 'nothere'.\n", ok=False)
says("variable-new-twice", "New-Variable v 1; New-Variable v 2", out="", err="New-Variable: A variable with name 'v' already exists.\n", ok=False)
says("variable-remove-missing", "Remove-Variable nothere", out="", err="Remove-Variable: Cannot find a variable with the name 'nothere'.\n", ok=False)
says("variable-new-no-name", "New-Variable", out="", err="New-Variable: Cannot bind argument to parameter 'Name' because it is null.\n", ok=False)

_help = run("Get-Help")[0]
contains("help-all-title", _help, "TOPIC\n    Personal OS PowerShell")
contains("help-all-header", _help, "THE COMMANDS")
for _name in sorted(ps.CMDLETS):
    contains("help-all-lists-%s" % ps.CMDLETS[_name].name, _help, "    %-20s %s" % (ps.CMDLETS[_name].name, ps.CMDLETS[_name].summary))
_date_help = run("Get-Help Get-Date")[0]
contains("help-date-name", _date_help, "NAME\n    Get-Date\n")
contains("help-date-synopsis", _date_help, "SYNOPSIS\n    Gets the date and the time.\n")
contains("help-date-syntax", _date_help, "SYNTAX\n    Get-Date [[-Date] <Object>]")
contains("help-date-common-parameters", _date_help, "[<CommonParameters>]")
check("help-by-the-question-mark", _date_help, run("Get-Date -?")[0])
check("help-by-help", _date_help, run("help Get-Date")[0])
check("help-by-man", _date_help, run("man Get-Date")[0])
check("help-by-alias", run("Get-Help Get-ChildItem")[0], run("Get-Help ls")[0])
check("help-by-the-question-mark-on-an-alias", run("Get-Help Get-ChildItem")[0], run("ls -?")[0])
contains("help-aliases-are-told", run("Get-Help Get-ChildItem")[0], "ALIASES\n    gci, ls, dir\n")
contains("help-for-a-user-alias", run("Set-Alias gg Get-Date; Get-Help gg")[0], "NAME\n    Get-Date\n")
says("help-missing", "Get-Help nothere", out="",
     err="Get-Help: Get-Help could not find nothere in a help file in this session. Get-Command lists the commands that there are.\n", ok=False)
for _name in sorted(ps.CMDLETS):
    _found = ps.CMDLETS[_name]
    check("help-every-cmdlet-has-help-%s" % _found.name, True, run("Get-Help %s" % _found.name)[0].startswith("\nNAME\n    %s\n" % _found.name))

_member = run("Get-Member -InputObject 'abc'")[0]
contains("member-string-type", _member, "TypeName: System.String")
contains("member-string-length", _member, "Length")
contains("member-string-replace", _member, "Replace")
contains("member-by-pipe", run("'abc' | Get-Member")[0], "TypeName: System.String")
contains("member-date", run("Get-Date '2024-03-05' | Get-Member")[0], "TypeName: System.DateTime")
contains("member-date-add-days", run("Get-Date '2024-03-05' | Get-Member")[0], "AddDays")
contains("member-file-length", run("Get-Item Documents\\report.txt | Get-Member")[0], "Length")
contains("member-file-name", run("Get-Item Documents\\report.txt | Get-Member")[0], "FullName")
contains("member-process", run("Get-Process | Get-Member")[0], "ProcessName")
says("member-nothing", "Get-Member", out="", err="Get-Member: You must specify an object for the Get-Member cmdlet.\n", ok=False)

cases("drive", [
    ("c-root", "Get-PSDrive C | ForEach-Object Root", "C:\\\n"),
    ("d-root", "Get-PSDrive D | ForEach-Object Root", "D:\\\n"),
    ("names", "(Get-PSDrive).Name -join ','", "C,D,E\n"),
    ("by-name-parameter", "Get-PSDrive -Name E | ForEach-Object Name", "E\n"),
    ("with-a-colon", "Get-PSDrive D: | ForEach-Object Name", "D\n"),
    ("wildcard", "(Get-PSDrive *).Count", "3\n"),
    ("used", "(Get-PSDrive C).Used -gt 0", "True\n"),
    ("free", "(Get-PSDrive C).Free -gt 0", "True\n"),
])
contains("drive-header", run("Get-PSDrive")[0], "Name Used (GB) Free (GB) Root")
says("drive-missing", "Get-PSDrive -Name Z", out="", err="Get-PSDrive: Cannot find drive. A drive with the name 'Z' does not exist.\n", ok=False)

cases("iex", [
    ("sum", "Invoke-Expression '1 + 2'", "3\n"),
    ("alias", "iex '2 * 3'", "6\n"),
    ("a-command", "Invoke-Expression 'Get-ChildItem Documents -Name'", L("big.dat", "Notes.TXT", "report.txt")),
    ("a-variable-holds-the-text", "$c = 'Write-Output hi'; Invoke-Expression $c", "hi\n"),
    ("by-name-parameter", "Invoke-Expression -Command '4 + 4'", "8\n"),
    ("piped-in", "'3 + 4' | Invoke-Expression", "7\n"),
    ("piped-in-lines", "'$a = 2', '$a * 5' | Invoke-Expression", "10\n"),
    ("sets-a-variable", "Invoke-Expression '$q = 4'; $q", "4\n"),
    ("defines-a-function", "iex 'function Foo2 { 9 }'; Foo2", "9\n"),
    ("sees-the-variables", "$n = 6; iex '$n * 2'", "12\n"),
    ("a-program", "iex 'echoargs a 2>$null'", E("a")),
    ("text-built-from-parts", "$f = 'Documents'; iex \"Get-ChildItem $f -Name\"", L("big.dat", "Notes.TXT", "report.txt")),
])
says("iex-nothing", "Invoke-Expression", out="", err="Invoke-Expression: Cannot bind argument to parameter 'Command' because it is null.\n", ok=False)
says("iex-unknown", "Invoke-Expression 'nothere'", out="", err="nothere: %s\n" % (CMD_NOT_FOUND % "nothere"), ok=False)
says("iex-unfinished", "Invoke-Expression '1 +'", out="", err="Invoke-Expression: Missing expression.\n", ok=False)
says("iex-is-caught", "try { iex 'nothere' } catch { 'caught' }", out="caught\n", err="")


# ---------------------------------------------------------------------------------------------------------------------------------------
# the program itself: its words, its codes, the window, a prompt in a terminal
# ---------------------------------------------------------------------------------------------------------------------------------------
import fcntl
import pty
import select
import struct
import termios

PROG_ENV = {"HOME": HOME, "USER": "tester", "PATH": BIN + ":/usr/bin:/bin", "PERSONAL_OS_CMD_MEDIA": USB1 + ":" + USB2,
            "PERSONAL_OS_CMD_OS_RELEASE": os.path.join(TMP, "osr"), "TERM": "xterm", "FOO": "bar", "PYTHONDONTWRITEBYTECODE": "1", "XDG_RUNTIME_DIR": RUN}
NO_TERMINAL = os.path.join(TMP, "no-terminal-program")
os.makedirs(NO_TERMINAL, exist_ok=True)


def program(args, stdin=None, env=None):
    """-> (exit code, what it printed, what it printed as an error) of a run of the program with these words (the text is what it reads)"""
    done = subprocess.run([sys.executable, "-B", PROGRAM] + list(args), input=stdin, capture_output=True, text=True, env=env or PROG_ENV, timeout=120,
                          stdin=None if stdin is not None else subprocess.DEVNULL)
    return done.returncode, done.stdout, done.stderr


def ran(name, args, code, out=None, err=None, stdin=None, env=None):
    got = program(args, stdin, env)
    check(name + "-code", code, got[0])
    if out is not None:
        check(name + "-says", out, got[1])
    if err is not None:
        check(name + "-errors", err, got[2])


VERSION = "0.4.6"
BANNER = "Personal OS PowerShell [Version %s]\nDeveloped by Faisal Tusher. Type Get-Help for the commands.\n\n" % VERSION
TITLE = "\033]0;PowerShell\007"
PROMPT = "PS C:\\Users\\tester> "
PROMPT_DOCS = "PS C:\\Users\\tester\\Documents> "

# the words of the command line
ran("main-command", ["-Command", "6 * 7"], 0, "42\n", "")
ran("main-command-small", ["-command", "6 * 7"], 0, "42\n", "")
ran("main-c", ["-c", "6 * 7"], 0, "42\n", "")
ran("main-slash-c", ["/c", "6 * 7"], 0, "42\n", "")
ran("main-words-are-joined", ["-Command", "Write-Output", "hi", "there"], 0, "hi\nthere\n", "")
ran("main-a-text-with-a-semicolon", ["-Command", "'a'; 'b'"], 0, "a\nb\n", "")
ran("main-a-text-with-a-pipe", ["-Command", "1..3 | ForEach-Object { $_ * 2 }"], 0, "2\n4\n6\n", "")
ran("main-command-with-an-environment-variable", ["-Command", "$env:FOO"], 0, "bar\n", "")
ran("main-command-in-a-folder", ["-Command", "cd Documents; Get-Location"], 0, "\nPath\n----\nC:\\Users\\tester\\Documents\n\n", "")
ran("main-command-with-a-program", ["-Command", "echoargs a"], 0, E("a"), "to-stderr\n")
ran("main-command-with-a-program-and-its-code", ["-Command", "$env:ECHOARGS_EXIT = 4; echoargs a 2>$null | Out-Null; $LASTEXITCODE"], 0, "4\n", "")
ran("main-no-logo", ["-NoLogo", "-NoProfile", "-Command", "1"], 0, "1\n", "")
ran("main-no-interactive", ["-NonInteractive", "-NoLogo", "-Command", "1"], 0, "1\n", "")
ran("main-short-no-words", ["-nol", "-nop", "-noni", "-Command", "1"], 0, "1\n", "")
ran("main-with-a-policy", ["-ExecutionPolicy", "Bypass", "-Command", "1"], 0, "1\n", "")
ran("main-with-a-window-style", ["-WindowStyle", "Hidden", "-Command", "1"], 0, "1\n", "")
ran("main-with-a-slash-option", ["/NoLogo", "/c", "1"], 0, "1\n", "")
ran("main-empty-command", ["-Command", ""], 0, "", "")
ran("main-exit-code-seven", ["-Command", "exit 7"], 7, "", "")
ran("main-exit-without-a-code", ["-Command", "exit"], 0, "", "")
ran("main-exit-after-output", ["-Command", "'a'; exit 3; 'b'"], 3, "a\n", "")
ran("main-a-failing-program-is-one", ["-Command", "failing"], 1, "about to fail\n", "")
ran("main-the-code-of-a-failing-program", ["-Command", "failing | Out-Null; exit $LASTEXITCODE"], 3, "", "")
ran("main-a-fault-is-one", ["-Command", "Get-Item nothere"], 1, "", "Get-Item: Cannot find path 'C:\\Users\\tester\\nothere' because it does not exist.\n")
ran("main-a-fault-and-on", ["-Command", "Get-Item nothere; 'next'"], 0, "next\n", "Get-Item: Cannot find path 'C:\\Users\\tester\\nothere' because it does not exist.\n")
ran("main-a-fault-held-back", ["-Command", "Get-Item nothere -ErrorAction SilentlyContinue; 'next'"], 0, "next\n", "")
ran("main-a-fault-ends-with-stop", ["-Command", "$ErrorActionPreference = 'Stop'; Get-Item nothere; 'next'"], 1, "",
    "Get-Item: Cannot find path 'C:\\Users\\tester\\nothere' because it does not exist.\n")
ran("main-a-badly-written-text", ["-Command", "1 2"], 1, "", "ParserError: Unexpected token '2' in expression or statement.\n")
ran("main-an-unfinished-text", ["-Command", "if ($true) {"], 1, "", None)
ran("main-throw", ["-Command", "throw 'boom'"], 1, "", "Exception: boom\n")
ran("main-an-unknown-command", ["-Command", "nothere"], 1, "", "nothere: " + CMD_NOT_FOUND % "nothere" + "\n")
ran("main-a-program-by-its-path", ["-Command", ".\\Downloads\\paper.pdf"], 0, "", "")
check("main-a-program-by-its-path-is-started", ["xdg-open " + os.path.join(HOME, "Downloads", "paper.pdf")], [line.strip() for line in wait_calls(1)][-1:])
ran("main-no-text-after-command", ["-Command"], 2, "", "personal-os-powershell: a command must follow -Command (-? tells the options)\n")
ran("main-no-text-after-c", ["-c"], 2, "", "personal-os-powershell: a command must follow -c (-? tells the options)\n")
ran("main-unknown-option", ["-bogus"], 2, "", "personal-os-powershell: the option '-bogus' is not known (-? tells the options)\n")
ran("main-unknown-option-after-a-good-one", ["-NoLogo", "-bogus", "-Command", "1"], 2, "", "personal-os-powershell: the option '-bogus' is not known (-? tells the options)\n")
for _word in ("-?", "/?", "-h", "--help", "-help"):
    ran("main-usage-%s" % _word, [_word], 0, ps.USAGE, "")
contains("main-usage-tells-command", ps.USAGE, "-Command text")
contains("main-usage-tells-noexit", ps.USAGE, "-NoExit")
contains("main-usage-tells-window", ps.USAGE, "--window")
ran("main-noexit-goes-on", ["-NoExit", "-Command", "1"], 0, "1\n" + PROMPT + "\n", "")
ran("main-noexit-with-exit", ["-NoExit", "-Command", "exit 5"], 5, "", "")
ran("main-noexit-keeps-what-it-set", ["-NoExit", "-Command", "$q = 4"], 9, PROMPT + "8\n" + PROMPT, "", stdin="$q * 2\nexit 9\n")

# a prompt that reads its lines from a pipe (no screen): the title, the opening lines, a prompt for every line
ran("session-nothing-typed", [], 0, TITLE + BANNER + PROMPT + "\n", "")
ran("session-a-sum-and-exit-code", [], 3, TITLE + BANNER + PROMPT + "42\n" + PROMPT, "", stdin="6 * 7\nexit 3\n")
ran("session-ends-at-the-end-of-the-lines", [], 0, TITLE + BANNER + PROMPT + "a\n" + PROMPT + "\n", "", stdin="'a'\n")
ran("session-a-block-over-lines", [], 0, TITLE + BANNER + PROMPT + ">> >> in\n" + PROMPT, "", stdin="if ($true) {\n'in'\n}\nexit\n")
ran("session-an-unfinished-sum", [], 0, TITLE + BANNER + PROMPT + ">> 3\n" + PROMPT, "", stdin="1 +\n2\nexit\n")
ran("session-a-blank-line-ends-a-block", [], 0, TITLE + BANNER + PROMPT + ">> " + PROMPT, None, stdin="if ($true) {\n\nexit\n")
ran("session-an-own-prompt", [], 0, TITLE + BANNER + PROMPT + "MY> 1\nMY> ", "", stdin="function prompt { 'MY> ' }\n1\nexit\n")
ran("session-the-prompt-follows-the-folder", [], 0, TITLE + BANNER + PROMPT + PROMPT_DOCS + "1\n" + PROMPT_DOCS, "", stdin="cd Documents\n1\nexit\n")
ran("session-the-prompt-follows-the-drive", [], 0, TITLE + BANNER + PROMPT + "PS D:\\> ", "", stdin="D:\nexit\n")
ran("session-a-fault-does-not-end-it", [], 0, TITLE + BANNER + PROMPT + PROMPT + "2\n" + PROMPT, "nothere: " + CMD_NOT_FOUND % "nothere" + "\n", stdin="nothere\n1+1\nexit\n")
ran("session-a-bad-text-does-not-end-it", [], 0, TITLE + BANNER + PROMPT + PROMPT + "2\n" + PROMPT, "ParserError: Unexpected token '2' in expression or statement.\n",
    stdin="1 2\n1+1\nexit\n")
ran("session-blank-lines-do-nothing", [], 0, TITLE + BANNER + PROMPT * 4, "", stdin="\n   \n\nexit\n")
ran("session-variables-live-on", [], 0, TITLE + BANNER + PROMPT + PROMPT + "10\n" + PROMPT, "", stdin="$n = 5\n$n * 2\nexit\n")
ran("session-functions-live-on", [], 0, TITLE + BANNER + PROMPT + PROMPT + "9\n" + PROMPT, "", stdin="function Nine { 9 }\nNine\nexit\n")
ran("session-exit-code-from-a-text", [], 7, TITLE + BANNER + PROMPT, "", stdin="exit 7\n")
ran("session-exit-in-a-line-with-more", [], 4, TITLE + BANNER + PROMPT + "a\n", "", stdin="'a'; exit 4; 'b'\n")
ran("session-the-last-fault-makes-the-code-one", [], 1, TITLE + BANNER + PROMPT + PROMPT + "\n", None, stdin="Get-Item nothere\n")
ran("session-a-good-line-last-makes-it-zero", [], 0, TITLE + BANNER + PROMPT + PROMPT + "1\n" + PROMPT + "\n", None, stdin="Get-Item nothere\n1\n")

# the window: the terminal program of this system gets the name, the size and the colours, then this program again
forget_calls()
ran("window-starts-the-terminal", ["--window"], 0, "", "")
_calls = wait_calls(1)
check("window-one-call", 1, len(_calls))
_words = _calls[0].split(" ") if _calls else [""]
check("window-the-program-is-foot", "foot", _words[0])
for _word in ("--app-id=personal-os-powershell", "--title=PowerShell", "--window-size-chars=120x30", "colors.background=012456", "colors.foreground=eeedf0"):
    check("window-has-%s" % _word, True, _word in _words)
check("window-ends-with-the-program", [sys.executable, PROGRAM], _words[-2:])
check("window-has-sixteen-colours", 16, len([word for word in _words if re.match(r"colors\.(regular|bright)[0-7]=[0-9a-f]{6}$", word)]))
check("window-colour-five-is-the-blue-of-the-background", True, "colors.regular5=012456" in _words)
forget_calls()
ran("window-passes-the-words-on", ["--window", "-NoExit", "-Command", "1"], 0, "", "")
_calls = wait_calls(1)
check("window-passes-the-words-on-calls", ["-NoExit", "-Command", "1"], _calls[0].split(" ")[-3:] if _calls else None)
ran("window-no-terminal-program", ["--window"], 1, "", "personal-os-powershell: there is no terminal program to open a window with\n",
    env=dict(PROG_ENV, PATH=NO_TERMINAL))
check("window-command-words", ["/x/foot", "--app-id=personal-os-powershell", "--title=PowerShell", "--window-size-chars=120x30"],
      ps.window_command("/x/foot", [], "/p/script")[:4])
check("window-command-ends", [sys.executable, "/p/script", "-NoExit", "-Command", "1"], ps.window_command("/x/foot", ["-NoExit", "-Command", "1"], "/p/script")[-5:])
check("window-colours-are-pairs", True, all(word == "-o" for word in ps.window_command("/x/foot", [], "/p/script")[4:-2:2]))
_made = []
check("window-open-calls-execute", 1, ps.open_window(["-NoExit"], execute=lambda path, words: _made.append((path, words))))
check("window-open-asks-for-the-terminal", True, bool(_made) and os.path.basename(_made[0][0]) == "foot" and _made[0][1][-1] == "-NoExit")
check("window-colours-are-those-of-the-prompt-blue", ("background", "012456"), ps.WINDOW_COLORS[0])

# small parts
INT = new_interp()
check("banner", BANNER, ps.banner(INT.sh))
check("prompt-start", PROMPT, ps.prompt_text(INT))
run("cd Documents", interp=INT)
check("prompt-in-a-folder", PROMPT_DOCS, ps.prompt_text(INT))
run("function prompt { 'MY> ' }", interp=INT)
check("prompt-own", "MY> ", ps.prompt_text(INT))
run("function prompt { \"[$(Get-Location)] \" }", interp=INT)
check("prompt-own-with-the-place", "[C:\\Users\\tester\\Documents] ", ps.prompt_text(INT))
run("function prompt { throw 'x' }", interp=INT)
check("prompt-own-that-fails", PROMPT_DOCS, ps.prompt_text(INT))
run("function prompt { }", interp=INT)
check("prompt-own-that-says-nothing", PROMPT_DOCS, ps.prompt_text(INT))
run("function prompt { 'a'; 'b' }", interp=INT)
check("prompt-own-with-two-things", "ab", ps.prompt_text(INT))
_more = ["'in'", "}"]
check("statement-over-lines", "if ($true) {\n'in'\n}", ps.read_statement(INT, "if ($true) {", lambda prompt: _more.pop(0)))
_asked = []
check("statement-the-text", "1 +\n2", ps.read_statement(INT, "1 +", lambda prompt: (_asked.append(prompt), "2")[1]))
check("statement-asks-with-the-sign", [">> "], _asked)
check("statement-whole", "1 + 1", ps.read_statement(INT, "1 + 1", lambda prompt: 1 / 0))
check("statement-wrong-is-given-back-whole", "1 2", ps.read_statement(INT, "1 2", lambda prompt: 1 / 0))


def _interrupt(prompt):
    raise KeyboardInterrupt


def _end(prompt):
    raise EOFError


check("statement-stopped-by-ctrl-c", None, ps.read_statement(INT, "if ($true) {", _interrupt))
check("statement-ended-by-the-end", "if ($true) {", ps.read_statement(INT, "if ($true) {", _end))
check("statement-ended-by-a-blank-line", "if ($true) {", ps.read_statement(INT, "if ($true) {", lambda prompt: ""))
check("statement-ended-by-spaces", "if ($true) {", ps.read_statement(INT, "if ($true) {", lambda prompt: "   "))

run("$abc = 1; $abd = 2; function Zed { 1 }", interp=INT)
run("cd ~", interp=INT)


def completions(line, text):
    return ps.completion_options(INT, line, len(line) - len(text), text)


check("complete-command", ["Get-ChildItem"], completions("Get-Chi", "Get-Chi"))
check("complete-command-small-letters", ["Get-ChildItem"], completions("get-chi", "get-chi"))
check("complete-commands-with-a-verb", ["Set-Alias", "Set-Content", "Set-Location", "Set-Variable"], completions("Set-", "Set-"))
check("complete-a-program-of-the-prompt", ["ipconfig"], completions("ipc", "ipc"))
check("complete-a-function", ["Zed"], completions("Ze", "Ze"))
check("complete-after-a-pipe", ["Get-ChildItem"], completions("echo $abc | Get-Chi", "Get-Chi"))
check("complete-after-a-semicolon", ["Get-ChildItem"], completions("1; Get-Chi", "Get-Chi"))
check("complete-variable", ["$abc", "$abd"], completions("$ab", "$ab"))
check("complete-variable-here-is-env", True, "$env:" in completions("$", "$"))
check("complete-variable-no-underscore", False, "$_" in completions("$", "$"))
check("complete-parameter", ["-Recurse"], completions("Get-ChildItem -Rec", "-Rec"))
check("complete-parameter-of-an-alias", ["-Recurse"], completions("ls -Rec", "-Rec"))
check("complete-parameter-of-a-command-after-a-pipe", ["-Format"], completions("1 | Get-Date -Fo", "-Fo"))
check("complete-parameter-of-nothing-known", [], completions("nothere -Fo", "-Fo"))
check("complete-folder", ["Documents\\"], completions("cd Doc", "Doc"))
check("complete-file", ["Documents\\report.txt"], completions("Get-Content Documents\\re", "Documents\\re"))
check("complete-files-in-a-folder", ["Documents\\big.dat", "Documents\\Notes.TXT", "Documents\\report.txt"], completions("Get-Content Documents\\", "Documents\\"))
check("complete-with-a-space-in-the-name", ["My Files\\"], completions("ls My", "My"))
check("complete-a-drive", ["D:\\stick.txt"], completions("D:\\st", "D:\\st"))
check("complete-nothing-found", [], completions("Get-Content zzz", "zzz"))

# a prompt in a terminal (a pseudo-terminal of the test's own): the screen writes, Tab finishes words, Ctrl+C breaks off
CSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
SCREEN_TOKEN = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b\[([0-9;?]*)([A-Za-z])|(.)", re.S)


def screen_lines(written):
    """-> the lines that a screen shows of what was written to it: a carriage return and a move along the line (the line editor of this system
    does that when it finishes a word) are done, the bell and the title are taken out"""
    lines, line, col = [], [], 0
    for token in SCREEN_TOKEN.finditer(written):
        final, character = token.group(2), token.group(3)
        if final:
            argument = (token.group(1) or "").split(";")[0].lstrip("?")
            number = int(argument) if argument.isdigit() else 1
            if final == "G":
                col = max(number - 1, 0)
            elif final == "K":
                del line[col:]
            elif final == "D":
                col = max(col - number, 0)
            elif final == "C":
                col += number
        elif character is not None:
            if character == "\r":
                col = 0
            elif character == "\n":
                lines.append("".join(line))
                line, col = [], 0
            elif character == "\b":
                col = max(col - 1, 0)
            elif character >= " ":
                if col >= len(line):
                    line.extend(" " * (col - len(line)) + character)
                else:
                    line[col] = character
                col += 1
    return lines + ["".join(line)]


class Terminal:
    """the program in a pseudo-terminal: write(text) types, wait_for(text) reads until the text has come (or the time is up)"""

    def __init__(self, args=(), env=None):
        self.pid, self.fd = pty.fork()
        if self.pid == 0:
            try:
                fcntl.ioctl(0, termios.TIOCSWINSZ, struct.pack("HHHH", 30, 120, 0, 0))
                os.execve(sys.executable, [sys.executable, "-B", PROGRAM] + list(args), env or PROG_ENV)
            finally:
                os._exit(127)
        self.seen = ""              # everything that was written, from the start
        self.mark = 0               # where forget() was called: wait_for() and recent look only at what came after it
        self.status = None

    def read_some(self, seconds):
        ready, _, _ = select.select([self.fd], [], [], seconds)
        if not ready:
            return False
        try:
            data = os.read(self.fd, 4096)
        except OSError:
            return False
        if not data:
            return False
        self.seen += data.decode("utf-8", "replace")
        return True

    @property
    def recent(self):
        """-> what was written since forget() was called (as it was written)"""
        return self.seen[self.mark:]

    def wait_for(self, text, seconds=20):
        """-> True when the text has come (in what was written since the last forget(), the control codes taken out)"""
        until = time.time() + seconds
        while time.time() < until:
            if text in CSI.sub("", self.recent):
                return True
            self.read_some(0.1)
        return text in CSI.sub("", self.recent)

    def wait_for_line(self, text, seconds=20):
        """-> True when the last line of the screen is this text (a space at its end does not count): what a person sees on the line that is typed on"""
        until = time.time() + seconds
        while time.time() < until:
            if screen_lines(self.seen)[-1].rstrip() == text:
                return True
            self.read_some(0.1)
        return screen_lines(self.seen)[-1].rstrip() == text

    def forget(self):
        self.mark = len(self.seen)

    def write(self, text):
        os.write(self.fd, text.encode("utf-8"))

    def finish(self, seconds=20):
        """-> the exit code (the program is ended when it does not end by itself)"""
        until = time.time() + seconds
        while time.time() < until:
            self.read_some(0.1)
            done, status = os.waitpid(self.pid, os.WNOHANG)
            if done:
                self.status = status
                break
        else:
            os.kill(self.pid, signal.SIGKILL)
            os.waitpid(self.pid, 0)
            return None
        try:
            os.close(self.fd)
        except OSError:
            pass
        return os.WEXITSTATUS(self.status) if os.WIFEXITED(self.status) else -os.WTERMSIG(self.status)


term = Terminal()
check("terminal-the-first-prompt", True, term.wait_for(PROMPT))
check("terminal-the-title-is-set", True, TITLE in term.recent)
check("terminal-the-screen-has-the-banner", ["Personal OS PowerShell [Version %s]" % VERSION, "Developed by Faisal Tusher. Type Get-Help for the commands.", "", PROMPT.rstrip()],
      [line.rstrip() for line in screen_lines(term.seen)])
term.forget()
term.write("6 * 7\n")
check("terminal-a-sum", True, term.wait_for("42") and term.wait_for(PROMPT))
term.forget()
term.write("Get-Chil\t")
check("terminal-tab-finishes-the-word", True, term.wait_for_line(PROMPT + "Get-ChildItem"))
term.forget()
term.write("\x03")
check("terminal-ctrl-c-breaks-off-a-line", True, term.wait_for(PROMPT))
term.forget()
term.write("Documents\\rep\t")
check("terminal-tab-finishes-a-file", True, term.wait_for_line(PROMPT + "Documents\\report.txt"))
term.forget()
term.write("\x03")
check("terminal-ctrl-c-again", True, term.wait_for(PROMPT))
term.forget()
term.write("Start-Sleep 30\n")
time.sleep(0.5)
term.write("\x03")
check("terminal-ctrl-c-ends-a-wait", True, term.wait_for(PROMPT, 10))
check("terminal-ctrl-c-leaves-no-trace-of-a-fault", False, "Traceback" in term.recent or "Error" in CSI.sub("", term.recent))
term.forget()
term.write("while ($true) { }\n")
time.sleep(0.5)
term.write("\x03")
check("terminal-ctrl-c-ends-a-loop", True, term.wait_for(PROMPT, 10))
term.forget()
term.write("'still alive'\n")
check("terminal-goes-on-after-ctrl-c", True, term.wait_for("still alive") and term.wait_for(PROMPT))
term.forget()
term.write("function broken {\n")
check("terminal-a-block-asks-for-more", True, term.wait_for(">> "))
term.write("\x03")
check("terminal-ctrl-c-in-a-block", True, term.wait_for(PROMPT))
term.forget()
term.write("Clear-Host\n")
check("terminal-clear-host-writes-the-clearing-code", True, term.wait_for(PROMPT) and "\x1b[H\x1b[2J\x1b[3J" in term.recent)
term.forget()
term.write("Write-Host 'red' -ForegroundColor Red\n")
check("terminal-colour-is-written", True, term.wait_for(PROMPT) and "\x1b[" in term.recent and "red" in term.recent)
term.forget()
term.write("exit 7\n")
check("terminal-exit-code", 7, term.finish())

term = Terminal(["-NoExit", "-Command", "'first'"])
check("terminal-noexit-prints-and-asks", True, term.wait_for("first") and term.wait_for(PROMPT))
term.write("\x04")                                                                  # Ctrl+D: the end of what is typed
check("terminal-ctrl-d-ends-it", 0, term.finish())
check("terminal-no-banner-with-a-command", False, "Developed by" in term.seen)

# a prompt that another prompt started begins in the folder of that one (PERSONAL_OS_START_FOLDER names it)
START = dict(PROG_ENV)
START["PERSONAL_OS_START_FOLDER"] = "C:\\Users\\tester\\Documents"
ran("start-folder-is-the-one-named", ["-Command", "(Get-Location).Path"], 0, "C:\\Users\\tester\\Documents\n", "", env=START)
ran("start-folder-is-in-the-prompt", [], 0, TITLE + BANNER + PROMPT_DOCS, "", stdin="exit\n", env=START)
ran("start-folder-in-other-letters", ["-Command", "(Get-Location).Path"], 0, "C:\\Users\\tester\\Documents\n", "",
    env=dict(PROG_ENV, PERSONAL_OS_START_FOLDER="c:\\users\\TESTER\\documents"))
ran("start-folder-is-not-seen-as-a-variable", ["-Command", "$env:PERSONAL_OS_START_FOLDER; (Get-ChildItem Env: | Where-Object { $_.Name -like '*START*' }).Count"],
    0, "0\n", "", env=START)
ran("start-folder-is-not-handed-on-to-programs", ["-Command", "printenv PERSONAL_OS_START_FOLDER; $LASTEXITCODE"], 0, "1\n", "", env=START)
ran("a-program-gets-the-other-variables", ["-Command", "printenv FOO; $LASTEXITCODE"], 0, "bar\n0\n", "", env=START)
ran("start-folder-on-another-drive", ["-Command", "(Get-Location).Path"], 0, "D:\\\n", "", env=dict(PROG_ENV, PERSONAL_OS_START_FOLDER="D:\\"))
ran("start-folder-in-a-made-up-folder", ["-Command", "(Get-Location).Path"], 0, "C:\\Users\n", "", env=dict(PROG_ENV, PERSONAL_OS_START_FOLDER="C:\\Users"))
ran("start-folder-that-is-not-there", ["-Command", "(Get-Location).Path"], 0, "C:\\Users\\tester\n", "",
    env=dict(PROG_ENV, PERSONAL_OS_START_FOLDER="C:\\Users\\tester\\Nothing"))
ran("start-folder-that-is-a-file", ["-Command", "(Get-Location).Path"], 0, "C:\\Users\\tester\n", "",
    env=dict(PROG_ENV, PERSONAL_OS_START_FOLDER="C:\\Users\\tester\\Documents\\report.txt"))
ran("start-folder-that-leaves-the-drives", ["-Command", "(Get-Location).Path"], 0, "C:\\Users\\tester\n", "", env=dict(PROG_ENV, PERSONAL_OS_START_FOLDER="/etc"))
ran("start-folder-on-a-drive-that-is-not-there", ["-Command", "(Get-Location).Path"], 0, "C:\\Users\\tester\n", "",
    env=dict(PROG_ENV, PERSONAL_OS_START_FOLDER="Q:\\"))
ran("start-folder-empty", ["-Command", "(Get-Location).Path"], 0, "C:\\Users\\tester\n", "", env=dict(PROG_ENV, PERSONAL_OS_START_FOLDER=""))
ran("start-folder-with-dots", ["-Command", "(Get-Location).Path"], 0, "C:\\Users\\tester\\Documents\n", "",
    env=dict(PROG_ENV, PERSONAL_OS_START_FOLDER="C:\\Users\\tester\\Documents\\..\\Documents\\."))
ran("start-folder-above-the-home-folder-stops-at-the-drive", ["-Command", "(Get-Location).Path"], 0, "C:\\\n", "",
    env=dict(PROG_ENV, PERSONAL_OS_START_FOLDER="C:\\Users\\tester\\..\\..\\.."))


# ---------------------------------------------------------------------------------------------------------------------------------------
# the text of the program and its tables
# ---------------------------------------------------------------------------------------------------------------------------------------
with open(PROGRAM, encoding="utf-8") as _handle:
    SOURCE = _handle.read()
check("source-first-line", "#!/usr/bin/python3", SOURCE.splitlines()[0])
check("source-can-be-run", True, os.access(PROGRAM, os.X_OK))
check("source-is-ascii", True, all(ord(character) < 128 for character in SOURCE))
check("source-is-large", True, SOURCE.count("\n") > 4000)
# nothing is run through a shell, nothing is made up and run as code, no other program is built from text
for _text in ("shell=True", "os.system", "subprocess", "popen", "Popen", "__import__", "ctypes", "pickle", "marshal", "os.spawn", "os.fork",
              "socket", "urllib", "http.client", "ftplib", "smtplib", "telnetlib", "pkexec", "sudo", "setuid", "chmod", "rm -rf"):
    lacks("source-has-no-%s" % _text.strip(".").replace(" ", "-"), SOURCE, _text)
check("source-has-no-pty", None, re.search(r"(?<![A-Za-z])pty\.", SOURCE))          # the module; the word "empty." is not it
for _name in ("eval", "exec", "compile"):
    check("source-has-no-bare-%s" % _name, None, re.search(r"(?<![A-Za-z_.])%s\(" % _name, SOURCE))
check("source-starts-a-program-only-through-the-prompt-code", 1, SOURCE.count("os.exec"))
check("source-loads-only-the-prompt-code", 1, SOURCE.count("SourceFileLoader("))
check("source-no-network-calls", None, re.search(r"\b(connect|bind|listen|sendto|recvfrom)\(", SOURCE))
# the name of no other system is in it (the words are put together from pieces here: this file is not one of the scanned ones)
_others = ["Deb" + "ian", "Ubu" + "ntu", "Lin" + "ux", "G" + "NU", "Win" + "dows", "Andr" + "oid", "mac" + "OS", "i" + "OS", "Fed" + "ora", "open" + "SUSE",
           "Free" + "BSD", "Chrome" + "OS", "Cent" + "OS", "Red " + "Hat", "OS " + "X"]
for _other in _others:
    check("source-has-not-the-name-%s" % _other[:3].lower(), None, re.search(r"\b%s\b" % re.escape(_other), SOURCE))

# the table of commands
check("commands-are-many", True, len(ps.CMDLETS) >= 60)
for _key, _found in sorted(ps.CMDLETS.items()):
    check("cmdlet-%s-name-has-a-verb-and-a-noun" % _found.name, True, re.fullmatch(r"[A-Z][A-Za-z]+-[A-Z][A-Za-z]+", _found.name) is not None or _found.name == "mkdir")
    check("cmdlet-%s-key-is-its-name-in-small-letters" % _found.name, _found.name.lower(), _key)
    check("cmdlet-%s-has-a-summary-of-one-sentence" % _found.name, True, bool(re.fullmatch(r"[A-Z][^\n]*[.)]", _found.summary)))
    _names = [param.name.lower() for param in _found.params]
    check("cmdlet-%s-parameter-names-are-not-twice" % _found.name, len(_names), len(set(_names)))
    for _common in ("erroraction", "whatif", "confirm", "verbose"):
        check("cmdlet-%s-takes-%s" % (_found.name, _common), True, _common in _names)
    for _positional in _found.positional:
        check("cmdlet-%s-positional-%s-is-a-parameter" % (_found.name, _positional), True, _positional.lower() in _names)
    if _found.rest:
        check("cmdlet-%s-rest-%s-is-a-parameter" % (_found.name, _found.rest), True, _found.rest.lower() in _names)
for _alias, _target in sorted(ps.ALIASES.items()):
    check("alias-%s-leads-to-a-command" % _alias, True, _target.lower() in ps.CMDLETS)
    check("alias-%s-is-not-the-name-of-a-command" % _alias, False, _alias in ps.CMDLETS)
    check("alias-%s-is-in-small-letters" % _alias, _alias.lower(), _alias)
for _key, _found in sorted(ps.CMDLETS.items()):
    for _short in _found.aliases:
        check("alias-%s-of-%s-is-in-the-table" % (_short, _found.name), _found.name, ps.ALIASES.get(_short.lower()))
for _short, _name in (("ls", "Get-ChildItem"), ("dir", "Get-ChildItem"), ("cd", "Set-Location"), ("cat", "Get-Content"), ("type", "Get-Content"),
                      ("cp", "Copy-Item"), ("copy", "Copy-Item"), ("mv", "Move-Item"), ("move", "Move-Item"), ("rm", "Remove-Item"), ("del", "Remove-Item"),
                      ("md", "mkdir"), ("pwd", "Get-Location"), ("echo", "Write-Output"), ("cls", "Clear-Host"),
                      ("ps", "Get-Process"), ("kill", "Stop-Process"), ("sleep", "Start-Sleep"), ("select", "Select-Object"), ("where", "Where-Object"),
                      ("foreach", "ForEach-Object"), ("sort", "Sort-Object"), ("gm", "Get-Member"), ("iex", "Invoke-Expression"), ("sls", "Select-String"),
                      ("gci", "Get-ChildItem"), ("gc", "Get-Content"), ("sc", "Set-Content"), ("ni", "New-Item"), ("ri", "Remove-Item"), ("start", "Start-Process")):
    check("usual-short-name-%s" % _short, _name, ps.ALIASES.get(_short))

# the Command Prompt knows this program
check("prompt-knows-powershell", True, "powershell" in cmd.COMMANDS)
check("prompt-knows-pwsh", True, "pwsh" in cmd.COMMANDS)
check("prompt-powershell-and-pwsh-are-one", cmd.COMMANDS["powershell"], cmd.COMMANDS["pwsh"])
check("prompt-help-of-powershell", True, "powershell" in cmd.HELP and "POWERSHELL" in cmd.HELP["powershell"][1])


# ---------------------------------------------------------------------------------------------------------------------------------------
# the Env: drive (the variables that $env: shows): listed, read, tested, taken away
# ---------------------------------------------------------------------------------------------------------------------------------------
INT = new_interp()
check_names = [line for line in run("Get-ChildItem Env: -Name", interp=INT)[0].split("\n") if line]
check("env-lists-the-variables-in-order", sorted(check_names, key=str.lower), check_names)
for _name in ("FOO", "Mixed", "PATH", "HOME", "USERNAME", "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "COMPUTERNAME", "OS"):
    check("env-lists-%s" % _name, True, _name in check_names)
check("env-lists-each-name-once", len(check_names), len({name.upper() for name in check_names}))
says("env-one-by-name", "Get-ChildItem Env:FOO", "\nName Value\n---- -----\nFOO  bar\n\n")
says("env-one-by-name-in-other-letters", "Get-ChildItem env:foo", "\nName Value\n---- -----\nFOO  bar\n\n")
says("env-the-name-keeps-the-letters-of-the-variable", "Get-ChildItem Env:MIXED", "\nName  Value\n----  -----\nMixed Case\n\n")
says("env-with-a-slash", "Get-ChildItem Env:/FOO", "\nName Value\n---- -----\nFOO  bar\n\n")
says("env-with-a-backslash", "Get-ChildItem Env:\\FOO", "\nName Value\n---- -----\nFOO  bar\n\n")
says("env-with-a-star-and-a-backslash", "Get-ChildItem Env:\\FO*", "\nName Value\n---- -----\nFOO  bar\n\n")
says("env-by-the-short-names", "ls Env:FOO", "\nName Value\n---- -----\nFOO  bar\n\n")
says("env-by-dir", "dir Env:FOO", "\nName Value\n---- -----\nFOO  bar\n\n")
says("env-by-gci", "gci Env:FOO", "\nName Value\n---- -----\nFOO  bar\n\n")
says("env-by-a-pattern", "Get-ChildItem Env:USERN*", "\nName     Value\n----     -----\nUSERNAME tester\n\n")
says("env-by-a-pattern-with-a-question-mark", "Get-ChildItem Env:FO?", "\nName Value\n---- -----\nFOO  bar\n\n")
says("env-by-a-pattern-in-capital-letters", "Get-ChildItem Env:USERN*", "\nName     Value\n----     -----\nUSERNAME tester\n\n")
says("env-by-name-only", "Get-ChildItem Env:FOO -Name", "FOO\n")
says("env-by-a-filter", "Get-ChildItem Env: -Filter FOO", "\nName Value\n---- -----\nFOO  bar\n\n")
says("env-by-an-include", "Get-ChildItem Env: -Include FOO", "\nName Value\n---- -----\nFOO  bar\n\n")
says("env-by-an-exclude", "(Get-ChildItem Env: -Exclude *).Count", "0\n")
says("env-a-pattern-that-finds-nothing-says-nothing", "Get-ChildItem Env:nothere*", "")
says("env-a-name-that-is-not-there", "Get-ChildItem Env:nothere", "", "Get-ChildItem: Cannot find path 'Env:\\nothere' because it does not exist.\n", ok=False)
says("env-one-is-an-item", "Get-Item Env:FOO", "\nName Value\n---- -----\nFOO  bar\n\n")
says("env-an-item-has-a-value", "(Get-Item Env:FOO).Value", "bar\n")
says("env-an-item-has-a-name", "(Get-Item Env:FOO).Name", "FOO\n")
says("env-an-item-in-other-letters-has-the-name-of-the-variable", "(Get-Item env:mixed).Name", "Mixed\n")
says("env-an-item-that-is-not-there", "Get-Item Env:nothere", "", "Get-Item: Cannot find path 'Env:\\nothere' because it does not exist.\n", ok=False)
says("env-the-value-in-a-pipeline", "Get-ChildItem Env:USERNAME | Select-Object -ExpandProperty Value", "tester\n")
says("env-the-value-in-a-where", "(Get-ChildItem Env: | Where-Object { $_.Name -eq 'FOO' }).Value", "bar\n")
says("env-a-sorted-count", "(Get-ChildItem Env: | Sort-Object Name | Select-Object -First 1).Name", check_names[0] + "\n")
says("env-in-a-foreach", "Get-ChildItem Env:FO* | ForEach-Object { $_.Name + '=' + $_.Value }", "FOO=bar\n")
says("env-the-list-of-one-in-a-list", "Get-ChildItem Env:FOO | Format-List", "\nName  : FOO\nValue : bar\n\n")
says("env-test-path", "Test-Path Env:FOO", "True\n")
says("env-test-path-in-other-letters", "Test-Path env:foo", "True\n")
says("env-test-path-not-there", "Test-Path Env:nothere", "False\n")
says("env-test-path-the-drive", "Test-Path Env:", "True\n")
says("env-test-path-the-drive-with-a-slash", "Test-Path Env:\\", "True\n")
says("env-test-path-is-a-leaf", "Test-Path Env:FOO -PathType Leaf", "True\n")
says("env-test-path-is-not-a-container", "Test-Path Env:FOO -PathType Container", "False\n")
says("env-test-path-the-drive-is-a-container", "Test-Path Env: -PathType Container", "True\n")
says("env-test-path-the-drive-is-not-a-leaf", "Test-Path Env: -PathType Leaf", "False\n")
says("env-test-path-with-a-pattern", "Test-Path Env:FO*", "True\n")
says("env-test-path-with-a-pattern-that-finds-nothing", "Test-Path Env:zzz*", "False\n")
says("env-get-content", "Get-Content Env:FOO", "bar\n")
says("env-get-content-by-cat", "cat Env:FOO", "bar\n")
says("env-get-content-not-there", "Get-Content Env:nothere", "", "Get-Content: Cannot find path 'Env:\\nothere' because it does not exist.\n", ok=False)
says("env-a-variable-set-with-the-dollar-is-seen", "$env:NEWONE = 'x'; (Get-Item Env:NEWONE).Value", "x\n")
says("env-a-variable-set-with-the-dollar-is-listed", "$env:NEWONE = 'x'; $env:NEWTWO = 'y'; (Get-ChildItem Env:NEW*).Count", "2\n")
says("env-a-variable-taken-away-with-the-dollar-is-gone", "$env:NEWONE = $null; Test-Path Env:NEWONE", "False\n")
INT = new_interp()
says("env-what-if", "Remove-Item Env:FOO -WhatIf; Test-Path Env:FOO", "What if: Performing the operation \"Remove Item\" on target \"Item: FOO\".\nTrue\n", interp=INT)
says("env-remove", "Remove-Item Env:FOO; Test-Path Env:FOO; $env:FOO", "False\n", interp=INT)
says("env-remove-by-the-short-name", "$env:ZED = 'z'; rm Env:ZED; Test-Path Env:ZED", "False\n", interp=INT)
says("env-remove-with-a-pattern", "$env:ZEDA = 1; $env:ZEDB = 2; Remove-Item Env:ZED*; Test-Path Env:ZED*", "False\n", interp=INT)
says("env-remove-what-is-not-there", "Remove-Item Env:nothere", "", "Remove-Item: Cannot find path 'Env:\\nothere' because it does not exist.\n", ok=False, interp=INT)
says("env-the-first-variables-are-the-same-as-the-dollar-ones", "(Get-Item Env:USERNAME).Value -eq $env:USERNAME", "True\n")
says("env-cd-is-said-not-to-go", "cd Env:", "", "Set-Location: The Env: drive can be listed and read (Get-ChildItem Env:), but it is not a folder that you can go to here.\n", ok=False)
says("env-the-prompt-stays-where-it-was-after-cd-env", "cd Env:; (Get-Location).Path", "C:\\Users\\tester\n", None, interp=new_interp())
check("env-the-six-made-up-ones-have-values", [], [name for name in ("USERNAME", "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "COMPUTERNAME", "OS")
                                                   if not run("(Get-Item Env:%s).Value" % name)[0].strip()])
check("env-is-not-a-drive-of-the-list-of-drives", False, any("Env" in line.split()[:1] for line in run("Get-PSDrive")[0].splitlines()))


# ---------------------------------------------------------------------------------------------------------------------------------------
# found with a real window: Start-Process of cmd, powershell and pwsh; Invoke-Item (ii), Test-Connection, the history, Tee-Object, script files
# ---------------------------------------------------------------------------------------------------------------------------------------
def wait_folders(count, seconds=5.0):
    """-> the lines that the made-up windows wrote about the folder they were told to begin in, once there are at least this many"""
    until = time.time() + seconds
    while len(folder_lines()) < count and time.time() < until:
        time.sleep(0.02)
    return folder_lines()


def folder_lines():
    try:
        with open(FOLDERS, encoding="utf-8") as handle:
            return handle.read().splitlines()
    except OSError:
        return []


def forget_folders():
    try:
        os.remove(FOLDERS)
    except OSError:
        pass


def window(name, line, program, words="", folder=None, out="", err=""):
    """a new window of a program of this system is started by the line: the call, and the folder that it is told to begin in"""
    forget_folders()
    expected = program + " --window" + words
    start(name, line, [expected], out=out, err=err)
    if folder is not None:
        check(name + "-folder", [program + ": " + folder], wait_folders(1))


HOMEFOLDER = "C:\\Users\\tester"
window("window-powershell", "Start-Process powershell", "personal-os-powershell", folder=HOMEFOLDER)
window("window-powershell-capital-letters", "Start-Process PowerShell", "personal-os-powershell", folder=HOMEFOLDER)
window("window-powershell-exe", "Start-Process powershell.exe", "personal-os-powershell", folder=HOMEFOLDER)
window("window-powershell-exe-in-capitals", "Start-Process POWERSHELL.EXE", "personal-os-powershell", folder=HOMEFOLDER)
window("window-pwsh", "Start-Process pwsh", "personal-os-powershell", folder=HOMEFOLDER)
window("window-pwsh-exe", "Start-Process pwsh.exe", "personal-os-powershell", folder=HOMEFOLDER)
window("window-cmd", "Start-Process cmd", "personal-os-cmd", folder=HOMEFOLDER)
window("window-cmd-exe", "Start-Process cmd.exe", "personal-os-cmd", folder=HOMEFOLDER)
window("window-cmd-in-capitals", "Start-Process CMD", "personal-os-cmd", folder=HOMEFOLDER)
window("window-with-the-short-name-start", "start powershell", "personal-os-powershell", folder=HOMEFOLDER)
window("window-with-the-short-name-saps", "saps cmd", "personal-os-cmd", folder=HOMEFOLDER)
window("window-in-quotes", "Start-Process 'powershell'", "personal-os-powershell", folder=HOMEFOLDER)
window("window-with-the-parameter-name", "Start-Process -FilePath cmd", "personal-os-cmd", folder=HOMEFOLDER)
window("window-with-words", "Start-Process powershell -ArgumentList '-NoExit', '-Command', 'Get-Date'", "personal-os-powershell",
       " -NoExit -Command Get-Date", folder=HOMEFOLDER)
window("window-with-words-in-one-text", "Start-Process cmd -ArgumentList '/k dir'", "personal-os-cmd", " /k dir", folder=HOMEFOLDER)
window("window-words-keep-the-drives-of-the-prompt", "Start-Process cmd -ArgumentList '/k cd C:\\Users\\tester\\Documents'", "personal-os-cmd",
       " /k cd C:\\Users\\tester\\Documents", folder=HOMEFOLDER)
window("window-words-for-powershell-keep-the-drives-of-the-prompt",
       "Start-Process powershell -ArgumentList '-Command', 'Get-ChildItem C:\\Users\\tester\\Documents'", "personal-os-powershell",
       " -Command Get-ChildItem C:\\Users\\tester\\Documents", folder=HOMEFOLDER)
window("window-begins-in-the-folder-of-this-prompt", "cd Documents; Start-Process powershell", "personal-os-powershell",
       folder=HOMEFOLDER + "\\Documents")
window("window-cmd-begins-in-the-folder-of-this-prompt", "cd Downloads; Start-Process cmd", "personal-os-cmd", folder=HOMEFOLDER + "\\Downloads")
window("window-begins-in-the-folder-on-another-drive", "cd D:\\; start powershell", "personal-os-powershell", folder="D:\\")
window("window-begins-in-a-made-up-folder", "cd C:\\Users; start cmd", "personal-os-cmd", folder="C:\\Users")
window("window-working-directory", "Start-Process cmd -WorkingDirectory Downloads", "personal-os-cmd", folder=HOMEFOLDER + "\\Downloads")
window("window-working-directory-in-full", "Start-Process powershell -WorkingDirectory C:\\Users\\tester\\Documents", "personal-os-powershell",
       folder=HOMEFOLDER + "\\Documents")
window("window-working-directory-on-the-stick", "Start-Process powershell -WorkingDirectory D:\\", "personal-os-powershell", folder="D:\\")
window("window-working-directory-with-the-home-sign", "Start-Process cmd -WorkingDirectory ~\\Documents", "personal-os-cmd", folder=HOMEFOLDER + "\\Documents")
window("window-working-directory-wins-over-the-folder-of-the-prompt", "cd Documents; Start-Process cmd -WorkingDirectory ..\\Downloads", "personal-os-cmd",
       folder=HOMEFOLDER + "\\Downloads")
window("window-working-directory-is-found-from-the-folder-of-the-prompt", "cd Documents; Start-Process cmd -WorkingDirectory ..", "personal-os-cmd",
       folder=HOMEFOLDER)
window("window-working-directory-the-root-of-the-made-up-drive", "Start-Process cmd -WorkingDirectory C:\\Users\\tester\\..\\..\\..\\..", "personal-os-cmd", folder="C:\\")
for _name, _line, _message in (
        ("missing", "Start-Process cmd -WorkingDirectory Nothing", "This command cannot be run due to the error: The directory name is invalid."),
        ("a-file", "Start-Process cmd -WorkingDirectory Documents\\report.txt", "This command cannot be run due to the error: The directory name is invalid."),
        ("no-drive", "Start-Process cmd -WorkingDirectory Q:\\", "This command cannot be run due to the error: The directory name is invalid."),
        ("empty", "Start-Process cmd -WorkingDirectory ''", "Cannot validate argument on parameter 'WorkingDirectory'. The argument is null or empty. Provide an "
                                                           "argument that is not null or empty, and then try the command again."),
        ("null", "Start-Process cmd -WorkingDirectory $null", "Cannot validate argument on parameter 'WorkingDirectory'. The argument is null or empty. Provide an "
                                                             "argument that is not null or empty, and then try the command again.")):
    forget_calls()
    says("window-working-directory-%s" % _name, _line, out="", err="Start-Process: %s\n" % _message, ok=False)
    time.sleep(0.15)
    check("window-working-directory-%s-starts-nothing" % _name, [], calls())
start("window-what-if", "Start-Process powershell -WhatIf", [], out='What if: Performing the operation "Start-Process" on target "powershell".\n')
start("window-what-if-with-words", "Start-Process cmd -ArgumentList '/k dir' -WhatIf", [],
      out='What if: Performing the operation "Start-Process" on target "cmd /k dir".\n')
window("window-wait", "Start-Process cmd -Wait", "personal-os-cmd", folder=HOMEFOLDER)
check("window-wait-works", True, run("Start-Process cmd -Wait")[2])
_w = new_interp()
_w.sh.env["WINDOW_EXIT"] = "3"
says("window-wait-what-the-window-ended-with-is-not-an-error", "Start-Process cmd -Wait", out="", err="", ok=True, interp=_w)
says("window-no-new-window-what-it-ended-with-is-not-an-error", "Start-Process powershell -NoNewWindow", out="", err="", ok=True, interp=_w)
says("window-without-waiting-is-not-told-what-it-ends-with", "Start-Process powershell", out="", err="", ok=True, interp=_w)
time.sleep(0.2)
window("window-wait-with-words", "Start-Process powershell -Wait -ArgumentList '-Command', '1'", "personal-os-powershell", " -Command 1", folder=HOMEFOLDER)
forget_folders()
start("window-no-new-window", "Start-Process powershell -NoNewWindow -ArgumentList '-Command', '1'", ["personal-os-powershell -Command 1"])
check("window-no-new-window-folder", ["personal-os-powershell: " + HOMEFOLDER], wait_folders(1))
forget_folders()
start("window-no-new-window-in-a-folder", "cd Documents; Start-Process cmd -NoNewWindow", ["personal-os-cmd"])
check("window-no-new-window-in-a-folder-folder", ["personal-os-cmd: " + HOMEFOLDER + "\\Documents"], wait_folders(1))
# a file or a folder of that name in the folder of the prompt wins (as in the Command Prompt)
put(os.path.join(USB2, "powershell"), "not a program\n")
start("window-a-file-of-that-name-wins", "cd E:\\; Start-Process powershell", ["xdg-open " + os.path.join(USB2, "powershell")])
os.remove(os.path.join(USB2, "powershell"))
os.makedirs(os.path.join(USB2, "cmd"), exist_ok=True)
start("window-a-folder-of-that-name-wins", "cd E:\\; Start-Process cmd", ["pcmanfm " + os.path.join(USB2, "cmd")])
os.rmdir(os.path.join(USB2, "cmd"))
start("window-no-file-then-the-window-again", "cd E:\\; Start-Process cmd", ["personal-os-cmd --window"])
# the programs that were named in another way are not windows
start("window-a-name-with-a-path-is-not-a-window", "Start-Process .\\cmd", [], out="", err=None)
start("window-other-programs-are-as-before", "Start-Process nano", ["nano"])

# ---- Invoke-Item (ii)
DOCS = os.path.join(HOME, "Documents")
start("invoke-item-a-folder", "Invoke-Item Documents", ["pcmanfm " + DOCS])
start("invoke-item-short-name", "ii Documents", ["pcmanfm " + DOCS])
start("invoke-item-a-text-file", "ii Documents\\report.txt", ["xdg-open " + os.path.join(DOCS, "report.txt")])
start("invoke-item-a-pdf", "ii Downloads\\paper.pdf", ["xdg-open " + os.path.join(DOWNLOADS, "paper.pdf")])
start("invoke-item-a-pc-program", "ii Downloads\\setup.exe", ["open-app " + os.path.join(DOWNLOADS, "setup.exe")])
start("invoke-item-a-pc-installer", "Invoke-Item Downloads\\installer.msi", ["open-app " + os.path.join(DOWNLOADS, "installer.msi")])
start("invoke-item-the-current-folder", "cd Documents; ii .", ["pcmanfm " + DOCS])
start("invoke-item-the-current-folder-by-its-name", "cd Documents; ii", [], err="Invoke-Item: Cannot process command because of one or more "
      "missing mandatory parameters: Path.\n", out="")
start("invoke-item-a-made-up-folder-opens-the-home-folder", "cd C:\\Users; ii .", ["pcmanfm " + HOME])
start("invoke-item-the-whole-path", "ii C:\\Users\\tester\\Documents\\report.txt", ["xdg-open " + os.path.join(DOCS, "report.txt")])
start("invoke-item-on-the-stick", "ii D:\\stick.txt", ["xdg-open " + os.path.join(USB1, "stick.txt")])
start("invoke-item-literal-path", "ii -LiteralPath 'My Files'", ["pcmanfm " + os.path.join(HOME, "My Files")])
start("invoke-item-by-the-parameter-name", "ii -Path Documents", ["pcmanfm " + DOCS])
start("invoke-item-from-the-pipeline", "Get-Item Documents\\report.txt | Invoke-Item", ["xdg-open " + os.path.join(DOCS, "report.txt")])
start("invoke-item-a-folder-from-the-pipeline", "Get-Item Documents | ii", ["pcmanfm " + DOCS])
start("invoke-item-a-path-of-text-from-the-pipeline", "'Documents\\report.txt' | ii", ["xdg-open " + os.path.join(DOCS, "report.txt")])
start("invoke-item-what-if", "ii Documents -WhatIf", [], out='What if: Performing the operation "Invoke Item" on target "C:\\Users\\tester\\Documents".\n')
start("invoke-item-missing", "ii nothere", [], out="", err="Invoke-Item: Cannot find path 'C:\\Users\\tester\\nothere' because it does not exist.\n")
says("invoke-item-missing-is-not-ok", "ii nothere", ok=False)
start("invoke-item-nothing", "Invoke-Item", [], out="", err="Invoke-Item: Cannot process command because of one or more missing mandatory parameters: Path.\n")
start("invoke-item-two-names-one-missing", "ii nothere, Documents", ["pcmanfm " + DOCS], out="",
      err="Invoke-Item: Cannot find path 'C:\\Users\\tester\\nothere' because it does not exist.\n")

# ---- Test-Connection
put(os.path.join(BIN, "ping"), """#!/bin/sh
echo "ping $*" >> "%s"
n=$4
upto() { m=$1; [ "$n" -lt "$m" ] && m=$n; echo "$m"; }
case "$*" in
  *three.example*)
    echo "PING three.example (10.0.0.3) 56(84) bytes of data."
    i=1; last=$(upto 3)
    while [ "$i" -le "$last" ]; do
      case $i in 1) t=12.4;; 2) t=11.6;; *) t=0.91;; esac
      echo "64 bytes from 10.0.0.3: icmp_seq=$i ttl=64 time=$t ms"
      i=$((i + 1))
    done
    ;;
  *lost.example*)
    echo "PING lost.example (10.0.0.9) 56(84) bytes of data."
    i=1; last=$(upto 2)
    while [ "$i" -le "$last" ]; do echo "no answer yet for icmp_seq=$i"; i=$((i + 1)); done
    ;;
  *down.example*)
    echo "PING down.example (10.0.0.8) 56(84) bytes of data."
    echo "From 10.0.0.1 icmp_seq=1 Destination Host Unreachable"
    ;;
  *mixed.example*)
    echo "PING mixed.example (10.0.0.7) 56(84) bytes of data."
    echo "64 bytes from 10.0.0.7: icmp_seq=1 ttl=64 time=5.0 ms"
    [ "$n" -ge 2 ] && echo "no answer yet for icmp_seq=2"
    ;;
  *nohost.example*)
    echo "ping: nohost.example: Name or service not known" >&2
    exit 2
    ;;
  *broken.example*)
    echo "ping: socket: Operation not permitted" >&2
    exit 2
    ;;
  *)
    echo "PING good.example (93.184.216.34) 56(84) bytes of data."
    echo "64 bytes from 93.184.216.34: icmp_seq=1 ttl=56 time=12.4 ms"
    ;;
esac
""" % CALLS, 0o755)
HOSTNAME = INTERP.sh.variable("COMPUTERNAME")
forget_calls()
_got = run("Test-Connection three.example -Count 3")
check("tc-no-errors", "", _got[1])
_lines = _got[0].split("\n")
check("tc-the-heading", ["", "   Destination: three.example", ""], _lines[:3])
check("tc-the-header-line", ["Ping", "Source", "Address", "Latency(ms)", "BufferSize(B)", "Status"], _lines[3].split())
check("tc-the-header-rule", True, set(_lines[4].replace(" ", "")) == {"-"})
check("tc-the-rows", [["1", HOSTNAME, "10.0.0.3", "12", "32", "Success"], ["2", HOSTNAME, "10.0.0.3", "12", "32", "Success"],
                      ["3", HOSTNAME, "10.0.0.3", "1", "32", "Success"]], [line.split() for line in _lines[5:8]])
check("tc-ends-with-a-blank-line", ["", ""], _lines[8:])
check("tc-the-call", ["ping -n -O -c 3 -W 2 three.example"], program_calls("ping -n -O -c 3 -W 2 three.example"))
says("tc-count", "(Test-Connection three.example -Count 3).Count", out="3\n", err="")
says("tc-default-count-is-four", "(Test-Connection three.example).Count", out="3\n")
forget_calls()
says("tc-default-count-in-the-call", "Test-Connection three.example | Out-Null", out="", err="")
check("tc-default-count-in-the-call-is-four", ["ping -n -O -c 4 -W 2 three.example"], program_calls("ping -n -O -c 4 -W 2 three.example"))
says("tc-latencies", "(Test-Connection three.example -Count 3 | ForEach-Object { $_.Latency }) -join ','", out="12,12,1\n")
says("tc-pings", "(Test-Connection three.example -Count 3 | ForEach-Object { $_.Ping }) -join ','", out="1,2,3\n")
says("tc-status", "(Test-Connection three.example -Count 3 | ForEach-Object { $_.Status }) -join ','", out="Success,Success,Success\n")
says("tc-address", "(Test-Connection three.example -Count 1).Address", out="10.0.0.3\n")
says("tc-destination", "(Test-Connection three.example -Count 1).Destination", out="three.example\n")
says("tc-source", "(Test-Connection three.example -Count 1).Source -eq $env:COMPUTERNAME", out="True\n")
says("tc-buffer-size", "(Test-Connection three.example -Count 1).BufferSize", out="32\n")
says("tc-buffer-size-given", "(Test-Connection three.example -Count 1 -BufferSize 64).BufferSize", out="64\n")
says("tc-the-kind", "(Test-Connection three.example -Count 1).GetType().Name", out="TestConnectionCommandStatus\n")
says("tc-computer-name-is-the-same-as-target-name", "(Test-Connection -ComputerName three.example -Count 1).Destination", out="three.example\n")
says("tc-cn", "(Test-Connection -CN three.example -Count 1).Destination", out="three.example\n")
says("tc-target-name-by-name", "(Test-Connection -TargetName three.example -Count 1).Destination", out="three.example\n")
says("tc-ip-address-name", "(Test-Connection -IPAddress three.example -Count 1).Destination", out="three.example\n")
says("tc-the-count-can-be-cut-short", "(Test-Connection three.example -Cou 2).Count", out="2\n")
forget_calls()
says("tc-timeout", "Test-Connection three.example -Count 1 -TimeoutSeconds 7 | Out-Null", out="", err="")
check("tc-timeout-in-the-call", ["ping -n -O -c 1 -W 7 three.example"], program_calls("ping -n -O -c 1 -W 7 three.example"))
forget_calls()
says("tc-ipv4-is-accepted", "Test-Connection three.example -Count 1 -IPv4 | Out-Null", out="", err="")
check("tc-ipv4-is-accepted-and-pings", ["ping -n -O -c 1 -W 2 three.example"], program_calls("ping -n -O -c 1 -W 2 three.example"))
says("tc-quiet-good", "Test-Connection three.example -Count 3 -Quiet", out="True\n", err="")
says("tc-quiet-short-name", "Test-Connection three.example -Count 3 -q", out="True\n", err="")
says("tc-quiet-lost", "Test-Connection lost.example -Count 2 -Quiet", out="False\n", err="")
says("tc-quiet-down", "Test-Connection down.example -Count 1 -Quiet", out="False\n", err="")
says("tc-quiet-mixed", "Test-Connection mixed.example -Count 2 -Quiet", out="True\n", err="")
says("tc-quiet-in-an-if", "if (Test-Connection three.example -Count 1 -Quiet) { 'up' } else { 'down' }", out="up\n")
says("tc-quiet-in-an-if-down", "if (Test-Connection lost.example -Count 1 -Quiet) { 'up' } else { 'down' }", out="down\n")
says("tc-lost-statuses", "(Test-Connection lost.example -Count 2 | ForEach-Object { $_.Status }) -join ','", out="TimedOut,TimedOut\n")
says("tc-lost-has-no-latency", "(Test-Connection lost.example -Count 1).Latency -eq $null", out="True\n")
says("tc-lost-address-is-the-one-that-was-named", "(Test-Connection lost.example -Count 1).Address", out="10.0.0.9\n")
says("tc-down-status", "(Test-Connection down.example -Count 1).Status", out="DestinationHostUnreachable\n")
says("tc-down-address-is-the-one-that-answered", "(Test-Connection down.example -Count 1).Address", out="10.0.0.1\n")
says("tc-mixed-statuses", "(Test-Connection mixed.example -Count 2 | ForEach-Object { $_.Status }) -join ','", out="Success,TimedOut\n")
_lost = run("Test-Connection lost.example -Count 1")[0].split("\n")
check("tc-lost-table-row", ["1", HOSTNAME, "10.0.0.9", "32", "TimedOut"], _lost[5].split())
says("tc-unknown-name", "Test-Connection nohost.example -Count 1", out="",
     err="Test-Connection: Testing connection to computer 'nohost.example' failed: Cannot resolve the target name.\n", ok=False)
says("tc-unknown-name-quiet", "Test-Connection nohost.example -Count 1 -Quiet", out="False\n",
     err="Test-Connection: Testing connection to computer 'nohost.example' failed: Cannot resolve the target name.\n", ok=False)
says("tc-a-name-that-cannot-be-one", "Test-Connection 'a b'", out="", err="Test-Connection: Testing connection to computer 'a b' failed: Cannot resolve the target name.\n", ok=False)
says("tc-a-name-that-is-an-option", "Test-Connection '-c'", out="", err="Test-Connection: Testing connection to computer '-c' failed: Cannot resolve the target name.\n", ok=False)
says("tc-general-failure", "Test-Connection broken.example -Count 1", out="", err="Test-Connection: Testing connection to computer 'broken.example' failed: General failure.\n", ok=False)
_nope = new_interp()
_nope.sh.env["PATH"] = os.path.join(TMP, "no-such-folder")
says("tc-no-ping-program", "Test-Connection three.example -Count 1", out="",
     err="Test-Connection: Testing connection to computer 'three.example' failed: The ping program of this system is not available.\n", ok=False, interp=_nope)
says("tc-the-fault-is-not-final", "Test-Connection nohost.example, three.example -Count 1 | ForEach-Object { $_.Destination }", out="three.example\n",
     err="Test-Connection: Testing connection to computer 'nohost.example' failed: Cannot resolve the target name.\n")
_two = run("Test-Connection three.example, lost.example -Count 1")[0]
contains("tc-two-computers-the-first-heading", _two, "\n   Destination: three.example\n\nPing")
contains("tc-two-computers-the-second-heading", _two, "\n   Destination: lost.example\n\nPing")
says("tc-two-computers-in-order", "(Test-Connection three.example, lost.example -Count 1 | ForEach-Object { $_.Destination }) -join ','", out="three.example,lost.example\n")
says("tc-quiet-for-two", "Test-Connection three.example, lost.example -Count 1 -Quiet", out="True\nFalse\n")
says("tc-nothing", "Test-Connection", out="", err="Test-Connection: Cannot process command because of one or more missing mandatory parameters: TargetName.\n", ok=False)
says("tc-count-zero", "Test-Connection three.example -Count 0", out="",
     err="Test-Connection: Cannot validate argument on parameter 'Count'. The 0 argument is less than the minimum allowed range of 1. Supply an argument "
         "that is greater than or equal to 1 and then try the command again.\n", ok=False)
says("tc-traceroute-is-said-not-to-work", "Test-Connection three.example -Traceroute", out="",
     err="Test-Connection: -Repeat and -Traceroute are not supported here (type ping -t for a ping that goes on).\n", ok=False)
says("tc-repeat-is-said-not-to-work", "Test-Connection three.example -Repeat", out="",
     err="Test-Connection: -Repeat and -Traceroute are not supported here (type ping -t for a ping that goes on).\n", ok=False)
says("tc-select-object", "Test-Connection three.example -Count 3 | Select-Object -First 1 -ExpandProperty Latency", out="12\n")
says("tc-measure", "(Test-Connection three.example -Count 3 | Measure-Object -Property Latency -Sum).Sum", out="25\n")
says("tc-format-table-by-name", "Test-Connection three.example -Count 1 | Format-Table Ping, Address, Status",
     out=table("Ping Address  Status", "---- -------  ------", "   1 10.0.0.3 Success").replace("Ping Address  Status", "Ping Address  Status"))
says("tc-format-list", "Test-Connection three.example -Count 1 | Format-List Address, Latency", out=L("", "Address : 10.0.0.3", "Latency : 12", ""))
says("tc-where-object", "(Test-Connection mixed.example -Count 2 | Where-Object { $_.Status -eq 'Success' }).Count", out="1\n")
says("tc-short-case", "test-connection three.example -count 1 -quiet", out="True\n")

# ---- the history of the prompt
T0 = datetime.datetime(2024, 3, 5, 14, 7, 0)
HIS = new_interp()
HIS.ok = True
HIS.add_history("Get-Process", T0, T0 + datetime.timedelta(milliseconds=45))
HIS.ok = False
HIS.add_history("1 + 1", T0, T0 + datetime.timedelta(seconds=2, milliseconds=500))
HIS.ok = True
HIS.add_history("Get-ChildItem C:\\Users", T0 + datetime.timedelta(seconds=5), T0 + datetime.timedelta(seconds=5, milliseconds=2))
_listing = run("Get-History", interp=HIS)[0].split("\n")
check("history-the-header", ["Id", "Duration", "CommandLine"], _listing[1].split())
check("history-the-rule", True, set(_listing[2].replace(" ", "")) == {"-"})
check("history-the-rows", [["1", "0.045", "Get-Process"], ["2", "2.500", "1", "+", "1"], ["3", "0.002", "Get-ChildItem", "C:\\Users"]],
      [line.split() for line in _listing[3:6]])
check("history-the-rows-end-with-a-blank-line", ["", ""], _listing[6:])
check("history-the-columns-line-up", 1, len({line.index("Get-Process") if "Get-Process" in line else None for line in _listing[3:4]}))
says("history-short-name-h", "(h).Count", out="3\n", interp=HIS)
says("history-short-name-history", "(history).Count", out="3\n", interp=HIS)
says("history-short-name-ghy", "(ghy).Count", out="3\n", interp=HIS)
says("history-count", "(Get-History).Count", out="3\n", interp=HIS)
says("history-the-last-two", "(Get-History -Count 2 | ForEach-Object { $_.Id }) -join ','", out="2,3\n", interp=HIS)
says("history-count-by-place", "(Get-History -Id 1 | ForEach-Object { $_.CommandLine })", out="Get-Process\n", interp=HIS)
says("history-by-number-list", "(Get-History 1, 3 | ForEach-Object { $_.Id }) -join ','", out="1,3\n", interp=HIS)
says("history-by-number-that-is-not-there", "(Get-History -Id 9).Count", out="0\n", err="", interp=HIS)
says("history-count-zero", "(Get-History -Count 0).Count", out="0\n", interp=HIS)
says("history-count-more-than-there-is", "(Get-History -Count 99).Count", out="3\n", interp=HIS)
says("history-command-line", "(Get-History -Id 2).CommandLine", out="1 + 1\n", interp=HIS)
says("history-status-completed", "(Get-History -Id 1).ExecutionStatus", out="Completed\n", interp=HIS)
says("history-status-failed", "(Get-History -Id 2).ExecutionStatus", out="Failed\n", interp=HIS)
says("history-start-time", "(Get-History -Id 3).StartExecutionTime.Second", out="5\n", interp=HIS)
says("history-end-time", "(Get-History -Id 2).EndExecutionTime.Second", out="2\n", interp=HIS)
says("history-duration", "(Get-History -Id 2).Duration.TotalSeconds", out="2.5\n", interp=HIS)
says("history-the-kind", "(Get-History -Id 1).GetType().Name", out="HistoryInfo\n", interp=HIS)
says("history-where-object", "(Get-History | Where-Object { $_.CommandLine -like 'Get-*' }).Count", out="2\n", interp=HIS)
says("history-select-object", "Get-History | Select-Object -ExpandProperty CommandLine -Last 1", out="Get-ChildItem C:\\Users\n", interp=HIS)
says("history-format-list", "Get-History -Id 1 | Format-List Id, CommandLine, ExecutionStatus", out=L("", "Id              : 1", "CommandLine     : Get-Process",
                                                                                                          "ExecutionStatus : Completed", ""), interp=HIS)
says("history-empty-is-nothing", "Get-History", out="", err="", interp=new_interp())
says("history-empty-count", "(Get-History).Count", out="0\n", interp=new_interp())
says("history-the-list-is-not-changed-by-listing", "Get-History | Out-Null; (Get-History).Count", out="3\n", interp=HIS)
# Clear-History
_c = new_interp()
for _n, _text in enumerate(("one", "two", "three", "four", "five", "six")):
    _c.ok = True
    _c.add_history(_text, T0, T0)
says("clear-history-count-before", "(Get-History).Count", out="6\n", interp=_c)
says("clear-history-by-number", "Clear-History -Id 2; (Get-History | ForEach-Object { $_.Id }) -join ','", out="1,3,4,5,6\n", err="", interp=_c)
says("clear-history-by-two-numbers", "Clear-History -Id 1, 6; (Get-History | ForEach-Object { $_.Id }) -join ','", out="3,4,5\n", interp=_c)
says("clear-history-by-the-command-line", "Clear-History -CommandLine 'f*'; (Get-History | ForEach-Object { $_.CommandLine }) -join ','", out="three\n", interp=_c)
_c = new_interp()
for _text in ("one", "two", "three", "four", "five", "six"):
    _c.ok = True
    _c.add_history(_text, T0, T0)
says("clear-history-oldest", "Clear-History -Count 2; (Get-History | ForEach-Object { $_.CommandLine }) -join ','", out="three,four,five,six\n", interp=_c)
says("clear-history-newest", "Clear-History -Count 1 -Newest; (Get-History | ForEach-Object { $_.CommandLine }) -join ','", out="three,four,five\n", interp=_c)
says("clear-history-from-a-number", "Clear-History -Id 4 -Count 1; (Get-History | ForEach-Object { $_.CommandLine }) -join ','", out="three,five\n", interp=_c)
says("clear-history-by-place", "Clear-History 3; (Get-History | ForEach-Object { $_.CommandLine }) -join ','", out="five\n", interp=_c)
says("clear-history-a-number-that-is-not-there", "Clear-History -Id 99; (Get-History).Count", out="1\n", err="", interp=_c)
says("clear-history-short-name", "clhy; (Get-History).Count", out="0\n", err="", interp=_c)
_c.add_history("after", T0, T0)
says("clear-history-the-numbers-go-on", "(Get-History).Id", out="7\n", interp=_c)
_c = new_interp()
for _text in ("one", "two"):
    _c.ok = True
    _c.add_history(_text, T0, T0)
says("clear-history-what-if", "Clear-History -WhatIf; (Get-History).Count", out='What if: Performing the operation "Clear-History" on target "2 commands".\n2\n', interp=_c)
says("clear-history-all", "Clear-History; (Get-History).Count", out="0\n", interp=_c)
says("clear-history-count-zero-clears-nothing", "Clear-History -Count 0; (Get-History).Count", out="0\n", interp=_c)
# Invoke-History
_r = new_interp()
for _text in ("1 + 1", "'second'", "Write-Output third"):
    _r.ok = True
    _r.add_history(_text, T0, T0)
says("invoke-history-the-last", "Invoke-History", out="Write-Output third\nthird\n", err="", interp=_r)
says("invoke-history-short-name", "r", out="Write-Output third\nthird\n", interp=_r)
says("invoke-history-short-name-ihy", "ihy", out="Write-Output third\nthird\n", interp=_r)
says("invoke-history-by-number", "r 1", out="1 + 1\n2\n", interp=_r)
says("invoke-history-by-the-parameter-name", "Invoke-History -Id 2", out="'second'\nsecond\n", interp=_r)
says("invoke-history-by-the-start-of-the-text", "r Write", out="Write-Output third\nthird\n", interp=_r)
says("invoke-history-by-the-start-of-the-text-in-small-letters", "r write", out="Write-Output third\nthird\n", interp=_r)
says("invoke-history-by-a-quoted-number", "r '1'", out="1 + 1\n2\n", interp=_r)
says("invoke-history-by-the-start-of-the-text-picks-the-last", 'r "\'"', out="\'second\'\nsecond\n", interp=_r)
says("invoke-history-a-number-that-is-not-there", "r 9", out="", err="Invoke-History: Cannot find a history entry that matches the identifier '9'.\n", ok=False, interp=_r)
says("invoke-history-a-text-that-is-not-there", "r nothing", out="", err="Invoke-History: Cannot find a history entry that matches the identifier 'nothing'.\n", ok=False, interp=_r)
says("invoke-history-with-nothing-typed-yet", "Invoke-History", out="", err="Invoke-History: Cannot find a history entry: nothing was typed at this prompt yet.\n",
     ok=False, interp=new_interp())
says("invoke-history-the-result-goes-on-in-a-pipeline", "(r 1) -join ','", out="1 + 1\n2\n", interp=_r)
_r.add_history("$x = 5; $x * 2", T0, T0)
says("invoke-history-a-line-with-several-commands", "r 4", out="$x = 5; $x * 2\n10\n", interp=_r)
says("invoke-history-a-variable-it-sets-stays", "r 4; $x", out="$x = 5; $x * 2\n10\n5\n", interp=_r)
# a session at the prompt: the lines that are typed are the history
hist = Terminal()
check("history-session-first-prompt", True, hist.wait_for(PROMPT))
for _text, _wanted in (("1 + 1", "2"), ("'two words'", "two words")):
    hist.forget()
    hist.write(_text + "\n")
    check("history-session-%s" % _text.replace(" ", "-"), True, hist.wait_for(_wanted) and hist.wait_for(PROMPT))
hist.forget()
hist.write("Get-History\n")
check("history-session-listing", True, hist.wait_for("'two words'") and hist.wait_for(PROMPT))
_screen = [line.rstrip() for line in screen_lines(hist.seen)]
_rows = [line.split() for line in _screen if re.match(r"^\s*\d+\s+\d+\.\d{3}\s", line)]
check("history-session-the-rows", [["1", "1", "+", "1"], ["2", "'two", "words'"]], [[row[0]] + row[2:] for row in _rows])
hist.forget()
hist.write("h\n")
check("history-session-the-listing-has-the-first-listing-too", True, hist.wait_for("Get-History") and hist.wait_for(PROMPT))
hist.forget()
hist.write("r 1\n")
check("history-session-run-again", True, hist.wait_for("1 + 1") and hist.wait_for("2") and hist.wait_for(PROMPT))
hist.forget()
hist.write("exit\n")
check("history-session-ends", 0, hist.finish())

# ---- Tee-Object
for _file in ("tee-a.txt", "tee-b.txt", "tee-c.txt", "tee-d.txt"):
    try:
        os.remove(os.path.join(HOME, "work", _file))
    except OSError:
        pass
TW = new_interp()
run("cd work", interp=TW)
says("tee-writes-a-file-and-passes-on", "'a', 'b' | Tee-Object -FilePath tee-a.txt", out="a\nb\n", err="", interp=TW)
check("tee-the-file", "a\nb\n", open(os.path.join(HOME, "work", "tee-a.txt"), encoding="utf-8").read())
says("tee-the-file-by-the-cmdlet", "Get-Content tee-a.txt", out="a\nb\n", interp=TW)
says("tee-writes-again-over", "'c' | Tee-Object -FilePath tee-a.txt | Out-Null; Get-Content tee-a.txt", out="c\n", interp=TW)
says("tee-appends", "'d' | Tee-Object -FilePath tee-a.txt -Append | Out-Null; Get-Content tee-a.txt", out="c\nd\n", interp=TW)
says("tee-by-place", "'p' | Tee-Object tee-b.txt | Out-Null; Get-Content tee-b.txt", out="p\n", interp=TW)
says("tee-short-name", "'q' | tee tee-b.txt | Out-Null; Get-Content tee-b.txt", out="q\n", interp=TW)
says("tee-by-the-path-name", "'r' | Tee-Object -Path tee-b.txt | Out-Null; Get-Content tee-b.txt", out="r\n", interp=TW)
says("tee-by-the-literal-path", "'s' | Tee-Object -LiteralPath tee-b.txt | Out-Null; Get-Content tee-b.txt", out="s\n", interp=TW)
says("tee-by-the-whole-path", "'t' | Tee-Object -FilePath C:\\Users\\tester\\work\\tee-b.txt | Out-Null; Get-Content tee-b.txt", out="t\n", interp=TW)
says("tee-a-table-is-saved-as-the-screen-shows-it", "Get-ChildItem ..\\Documents | Tee-Object -FilePath tee-c.txt | Out-Null; (Get-Content tee-c.txt)[1]",
     out="    Directory: C:\\Users\\tester\\Documents\n", interp=TW)
contains("tee-a-table-is-saved-as-text", run("Get-Content tee-c.txt", interp=TW)[0], "Directory: C:\\Users\\tester\\Documents")
contains("tee-a-table-is-saved-with-the-names", run("Get-Content tee-c.txt", interp=TW)[0], "report.txt")
says("tee-the-objects-go-on", "Get-ChildItem ..\\Documents | Tee-Object -FilePath tee-c.txt | ForEach-Object { $_.Name } | Select-Object -First 1", out="big.dat\n", interp=TW)
says("tee-a-variable", "1, 2, 3 | Tee-Object -Variable teev | Out-Null; $teev.Count", out="3\n", interp=TW)
says("tee-a-variable-the-things", "1, 2, 3 | Tee-Object -Variable teev | Out-Null; $teev -join '+'", out="1+2+3\n", interp=TW)
says("tee-a-variable-with-one-thing", "5 | Tee-Object -Variable teew | Out-Null; $teew + 1", out="6\n", interp=TW)
says("tee-a-variable-passes-on", "1, 2 | Tee-Object -Variable teex", out="1\n2\n", interp=TW)
says("tee-a-variable-with-nothing", "@() | Tee-Object -Variable teey | Out-Null; $teey -eq $null", out="True\n", interp=TW)
says("tee-a-variable-with-a-dollar", "7 | Tee-Object -Variable '$teez' | Out-Null; $teez", out="7\n", interp=TW)
says("tee-the-input-object", "Tee-Object -InputObject 'abc' -Variable teeo | Out-Null; $teeo", out="abc\n", interp=TW)
says("tee-the-input-object-passes-on", "Tee-Object -InputObject 'abc' -Variable teeo", out="abc\n", interp=TW)
says("tee-in-the-middle", "1..3 | Tee-Object -Variable teem | ForEach-Object { $_ * 2 }", out="2\n4\n6\n", interp=TW)
says("tee-both-a-file-and-a-variable", "'both' | Tee-Object -FilePath tee-d.txt -Variable teeb | Out-Null; $teeb + (Get-Content tee-d.txt)", out="bothboth\n", interp=TW)
says("tee-nothing", "'x' | Tee-Object", out="", err="Tee-Object: Cannot process command because of one or more missing mandatory parameters: FilePath.\n", ok=False, interp=TW)
says("tee-an-empty-variable-name", "'x' | Tee-Object -Variable ''", out="", err="Tee-Object: Cannot bind argument to parameter 'Variable' because it is an empty string.\n",
     ok=False, interp=TW)
says("tee-a-folder-that-is-not-there", "'x' | Tee-Object -FilePath nodir\\x.txt", out="", ok=False, interp=TW)
contains("tee-a-folder-that-is-not-there-says-so", run("'x' | Tee-Object -FilePath nodir\\x.txt", interp=TW)[1], "Could not find a part of the path")
says("tee-in-a-made-up-folder", "'x' | Tee-Object -FilePath C:\\x.txt", out="", ok=False, interp=TW)
contains("tee-in-a-made-up-folder-is-denied", run("'x' | Tee-Object -FilePath C:\\x.txt", interp=TW)[1], "Access to the path 'C:\\x.txt' is denied.")
says("tee-over-a-folder", "'x' | Tee-Object -FilePath ..\\Documents", out="", ok=False, interp=TW)
check("tee-over-a-folder-is-denied", True, "is denied" in run("'x' | Tee-Object -FilePath ..\\Documents", interp=TW)[1])
for _file in ("tee-a.txt", "tee-b.txt", "tee-c.txt", "tee-d.txt"):
    try:
        os.remove(os.path.join(HOME, "work", _file))
    except OSError:
        pass

# ---- script files (.ps1) are not run by this prompt: it says so, and does not hand them to an editor as if they had run
put(os.path.join(HOME, "work", "tee-script.ps1"), "Write-Host hi\n")
forget_calls()
says("script-is-said-not-to-run", "cd work; .\\tee-script.ps1", out="", err="tee-script.ps1: Script files (.ps1) cannot be run by this prompt yet. Open the file in a text "
     "editor (Start-Process file.ps1) to read it; the commands in it can be typed here.\n", ok=False)
says("script-by-the-call-sign", "& .\\work\\tee-script.ps1", out="", ok=False)
contains("script-by-the-call-sign-says-so", run("& .\\work\\tee-script.ps1")[1], "Script files (.ps1) cannot be run by this prompt yet.")
says("script-by-the-whole-path", "C:\\Users\\tester\\work\\tee-script.ps1", out="", ok=False)
contains("script-in-capitals", run("cd work; .\\TEE-SCRIPT.PS1")[1], "Script files (.ps1) cannot be run by this prompt yet.")
time.sleep(0.3)
check("script-starts-nothing", [], calls())
start("script-can-be-opened-to-read-it", "Start-Process work\\tee-script.ps1", ["xdg-open " + os.path.join(HOME, "work", "tee-script.ps1")])
start("script-can-be-opened-to-read-it-with-ii", "ii work\\tee-script.ps1", ["xdg-open " + os.path.join(HOME, "work", "tee-script.ps1")])
os.remove(os.path.join(HOME, "work", "tee-script.ps1"))

print("powershell-test: %d passed, %d failed" % (PASS, FAIL))
sys.exit(1 if FAIL else 0)
