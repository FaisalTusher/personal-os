#!/usr/bin/python3
"""Tests of personal-os-look: the program that makes every file of the desktop's look (the rail, the
clock, the windows, the launcher, the notices, the terminal, the lock screen, the programs' style, the
login screen) from one list of settings.

Usage: look-test.py [REPO]

Prints "ok NAME" for every check that passes and "FAIL NAME" with the details for every one that does
not (the suite in run-tests.sh counts the "ok" lines). Lines that start with "skipped" are things this
machine cannot check (a login test needs an account that is not the administrator, say).

Needs only Python 3 and a place to make files in. No screen, no network, no Debian, no root. The
programs the tool tells to read their files again (waybar, mako, labwc, swaybg, swayidle, pkill) are
made-up ones that write down what they were asked; nothing real is signalled.
"""
import atexit
import contextlib
import glob
import importlib.machinery
import importlib.util
import io
import itertools
import json
import os
import pwd
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import xml.dom.minidom

sys.dont_write_bytecode = True

REPO = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HERE = os.path.join(REPO, "desktop", "tests")
LOOK = os.path.join(REPO, "desktop", "bin", "personal-os-look")
INC = os.path.join(REPO, "image", "config", "includes.chroot")
SHARE = os.path.join(INC, "usr", "share", "personal-os")
TEMPLATES = os.path.join(REPO, "desktop", "data", "look")
THEMES = os.path.join(REPO, "desktop", "data", "themes")
ICONS = os.path.join(SHARE, "shell")
SKEL = os.path.join(INC, "etc", "skel", ".config")
SNAPSHOT = os.path.join(HERE, "data", "waybar-default.json")      # the rail as it comes: a bar along the bottom
STRIP = os.path.join(HERE, "data", "waybar-strip.json")           # a strip at the left, the way the rail was before the bar

TMP = tempfile.mkdtemp(prefix="look-test-")
os.chmod(TMP, 0o755)        # an account that is not the administrator must be able to read it (login tests)
atexit.register(shutil.rmtree, TMP, True)
BIN = os.path.join(TMP, "bin")
CALLS = os.path.join(TMP, "calls")
os.makedirs(BIN)
for _name in ("swaybg", "swayidle", "pkill", "makoctl", "labwc", "waybar"):
    with open(os.path.join(BIN, _name), "w") as _f:
        _f.write('#!/bin/sh\necho "%s $*" >> "%s"\n' % (_name, CALLS))
        if _name == "pkill":
            # like the real one: "-0" asks whether a program is still there (it is gone: the old rail went away at once),
            # and nothing is found for the rail when FAKE_NO_RAIL is set (no rail is running)
            _f.write('case " $* " in\n  *" -0 "*) exit 1 ;;\n  *" -x waybar "*) if [ "${FAKE_NO_RAIL:-}" = 1 ]; then exit 1; fi ;;\nesac\nexit 0\n')
    os.chmod(os.path.join(BIN, _name), 0o755)
with open(os.path.join(TMP, "cmdline"), "w") as _f:
    _f.write("quiet splash\n")

DEFAULT_PIC = os.path.join(TMP, "default.jpg")
MINE_JPG = os.path.join(TMP, "mine.jpg")
MINE_PNG = os.path.join(TMP, "mine.png")
for _path, _data in ((DEFAULT_PIC, b"\xff\xd8\xff\xe0 the shipped picture"), (MINE_JPG, b"\xff\xd8\xff\xe0 mine"),
                     (MINE_PNG, b"\x89PNG\r\n\x1a\n mine")):
    with open(_path, "wb") as _f:
        _f.write(_data)

# nothing in this program may reach the real desktop of whoever runs it
os.environ["PATH"] = BIN + os.pathsep + os.environ.get("PATH", "/usr/bin:/bin")
for _var in ("WAYLAND_DISPLAY", "XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME", "PERSONAL_OS_LOOK_LOGIN_UID",
             "PERSONAL_OS_LOOK_LOGIN_HOME"):
    os.environ.pop(_var, None)

PASS = 0
FAILED = []


def ok(name, condition, detail=""):
    global PASS
    if condition:
        PASS += 1
        print("ok " + name)
    else:
        FAILED.append(name)
        print("FAIL %s%s" % (name, ("\n  " + str(detail).replace("\n", "\n  ")[:1500]) if detail != "" else ""))


def eq(name, expected, actual):
    ok(name, expected == actual, "expected: %r\nactual:   %r" % (expected, actual))


def has(name, text, pattern):
    ok(name, re.search(pattern, text, re.M) is not None, "wanted a line matching: %s\ngot:\n%s" % (pattern, text[:800]))


def lacks(name, text, pattern):
    ok(name, re.search(pattern, text, re.M) is None, "did not want a line matching: %s\ngot:\n%s" % (pattern, text[:800]))


def skipped(what):
    print("skipped: look-test: %s" % what)


def read(path):
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read()
    except OSError:
        return None


def things(config):
    """everything that is on the rail, in the order it stands there (a strip along the side has one list, a bar along the
    bottom or the top has two: its start and its end)"""
    return list(config.get("modules-left", [])) + list(config.get("modules-center", [])) + list(config.get("modules-right", []))


def read_bytes(path):
    try:
        with open(path, "rb") as handle:
            return handle.read()
    except OSError:
        return None


def write(path, text, binary=False):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb" if binary else "w", **({} if binary else {"encoding": "utf-8"})) as handle:
        handle.write(text)


# ---- running the program ------------------------------------------------------------------------

_counter = itertools.count()


def fresh_home(label="home"):
    """a home folder as a new account gets it: the desktop's own files, and nothing made yet"""
    home = os.path.join(TMP, "%s-%d" % (label, next(_counter)))
    os.makedirs(home)
    shutil.copytree(SKEL, os.path.join(home, ".config"))
    return home


def env_for(home, session=False, extra=None, root_ok=True):
    env = {"HOME": home, "PATH": BIN + ":/usr/bin:/bin", "LANG": "C.UTF-8",
           "PERSONAL_OS_LOOK_TEMPLATES": TEMPLATES, "PERSONAL_OS_LOOK_THEMES": THEMES, "PERSONAL_OS_LOOK_ICONS": ICONS,
           "PERSONAL_OS_SHARE": SHARE, "PERSONAL_OS_DEFAULT_WALLPAPER": DEFAULT_PIC,
           "PERSONAL_OS_SKEL": os.path.join(INC, "etc", "skel"),
           "PERSONAL_OS_CMDLINE": os.path.join(TMP, "cmdline")}
    if os.geteuid() == 0 and root_ok:
        env["PERSONAL_OS_LOOK_ALLOW_ROOT"] = "1"
    if session:
        env["WAYLAND_DISPLAY"] = "wayland-test"
    env.update(extra or {})
    return env


def run(home, *args, session=False, extra=None, root_ok=True, user=None, cwd=None):
    """-> (exit code, what it printed, what it complained about)"""
    options = {} if user is None else {"user": user}
    done = subprocess.run([sys.executable, LOOK] + list(args), env=env_for(home, session, extra, root_ok),
                          capture_output=True, text=True, cwd=cwd or TMP, timeout=120, **options)
    return done.returncode, done.stdout, done.stderr


def setup(home, *args, **kw):
    """an arrangement step of a test (change a setting, apply): it has to work; nothing is counted when it does"""
    rc, out, err = run(home, *args, **kw)
    if rc != 0:
        ok("setup-%s" % "-".join(args)[:60], False, "exit %d: %s" % (rc, err.strip()))
    return rc, out, err


def conf(home):
    return read(os.path.join(home, ".config", "personal-os", "look.conf"))


def cfg(home, *parts):
    return os.path.join(home, ".config", *parts)


def calls():
    return read(CALLS) or ""


def clear_calls():
    write(CALLS, "")


def wait_for_call(pattern, seconds=4.0):
    end = time.time() + seconds
    while time.time() < end:
        if re.search(pattern, calls(), re.M):
            return True
        time.sleep(0.05)
    return False


def engine(home=None, **env):
    """-> the program as a module, with its settings read from the environment given here"""
    saved = dict(os.environ)
    os.environ.update({"HOME": home or os.path.join(TMP, "empty-home"), "PERSONAL_OS_LOOK_TEMPLATES": TEMPLATES,
                       "PERSONAL_OS_LOOK_THEMES": THEMES, "PERSONAL_OS_LOOK_ICONS": ICONS, "PERSONAL_OS_SHARE": SHARE,
                       "PERSONAL_OS_DEFAULT_WALLPAPER": DEFAULT_PIC, "PERSONAL_OS_CMDLINE": os.path.join(TMP, "cmdline")})
    os.environ.update(env)
    try:
        name = "look_under_test_%d" % next(_counter)
        loader = importlib.machinery.SourceFileLoader(name, LOOK)
        spec = importlib.util.spec_from_loader(name, loader)
        module = importlib.util.module_from_spec(spec)
        loader.exec_module(module)
    finally:
        os.environ.clear()
        os.environ.update(saved)
    return module


os.makedirs(os.path.join(TMP, "empty-home"))
M = engine()


# ==== 1. the list of settings ==========================================================================

def registry_tests():
    eq("registry-sound", [], M.check_registry())
    ok("registry-size", len(M.KEYS) >= 200, len(M.KEYS))
    groups = [g[0] for g in M.GROUPS]
    eq("registry-groups", ["colours", "fonts", "desktop", "rail", "clock", "windows", "launcher", "notices", "terminal",
                           "lock", "programs", "apps", "texts", "pointer", "login"], groups)
    ok("registry-every-setting-is-in-a-group", all(k.group in groups for k in M.KEYS.values()))
    ok("registry-no-group-is-empty", all(any(k.group == g for k in M.KEYS.values()) for g in groups))
    ok("registry-labels", all(k.label and len(k.label) < 110 and "@" not in k.label for k in M.KEYS.values()))
    ok("registry-names-are-lowercase-words", all(re.fullmatch(r"[a-z][a-z0-9_]*(\.[a-z0-9_]+)*", n) for n in M.KEYS))
    # the choices a person makes about places and words are not part of a look: choosing another look
    # must not move the rail, bring back the old texts or change which program a button starts
    for name in ("rail.position", "rail.items", "clock.layout", "clock.hours", "clock.seconds", "clock.date", "app.web",
                 "app.terminal", "text.orb", "text.dial", "wallpaper", "wallpaper.mode", "notices.anchor", "lock.timeout",
                 "window.buttons", "login.picture"):
        ok("registry-not-part-of-a-look-" + name, not M.KEYS[name].theme)
    for name in ("color.accent", "clock.hour.color", "terminal.bg", "rail.button", "font.ui", "launcher.opacity"):
        ok("registry-part-of-a-look-" + name, M.KEYS[name].theme)
    # the clock has a colour for each of its parts, and its own typeface and size
    for name in ("clock.hour.color", "clock.minute.color", "clock.second.color", "clock.ampm.color", "clock.date.color",
                 "clock.font", "clock.size", "clock.weight"):
        ok("registry-clock-" + name, name in M.KEYS)


def template_tests():
    names = sorted(glob.glob(os.path.join(TEMPLATES, "*.in")))
    ok("templates-found", len(names) >= 11, len(names))
    values = M.Look().values()
    derived = M.derive(values, "Dawn", ICONS)
    used = set()
    for path in names:
        text = read(path)
        bad = []
        for match in M.PLACE.finditer(text):
            name, how = match.group(1), match.group(2)
            used.add(name)
            if name.startswith("_"):
                if name not in derived and name != "_custom":
                    bad.append(name)
            elif name not in M.KEYS:
                bad.append(name)
            if how and how not in ("px", "hex", "rgb", "alpha"):
                bad.append("%s:%s" % (name, how))
        eq("template-names-known-" + os.path.basename(path), [], bad)
    # every file made in a person's ~/.config says who made it, so that the tool knows it is its own (a
    # file of the person's own, in its place, is kept aside) and the person knows not to edit it
    for path, text, _how in M.targets(values, derived):
        ok("made-file-says-who-made-it-" + os.path.relpath(path, os.path.join(TMP, "empty-home", ".config")).replace("/", "-"),
           M.is_ours(text))
    # every setting does something: a template uses it, another setting follows it, or the program reads it
    refs = set(k.ref for k in M.KEYS.values() if k.ref)
    code = read(LOOK)
    code = code[code.index("PLACEHOLDERS = {"):]
    dynamic = set("%s.%s" % (a, b) for a in ("app", "text") for b in ("files", "web", "terminal"))
    unused = [n for n in M.KEYS if n not in used and n not in refs and n not in dynamic and ('"%s"' % n) not in code]
    eq("every-setting-is-used", [], unused)
    # every template can be made from every look, with nothing left unfilled
    for preset in ("dawn", "daylight", "midnight", "forest"):
        look = M.Look()
        look.preset = preset
        v = look.values()
        d = M.derive(v, look.title(), ICONS)
        leftovers = []
        for path in names:
            base = os.path.basename(path)
            if base == "greeter.css.in":
                text = M.fill(M.template_text(base), v, {"_preset_title": look.title()}, base)
            else:
                text = M.render(base, v, d)
            if re.search(r"@[a-z_][a-z0-9_.]*(:[a-z]+)?@", text):
                leftovers.append(base)
        eq("templates-fully-filled-" + preset, [], leftovers)


def preset_tests():
    shipped = sorted(os.path.basename(f)[:-6] for f in glob.glob(os.path.join(THEMES, "*.theme")))
    eq("presets-shipped", ["dawn", "daylight", "forest", "midnight"], shipped)
    defaults = M.Look().values()
    for name in shipped:
        text = read(os.path.join(THEMES, name + ".theme"))
        title, about, values, problems = M.parse_theme(text, True)
        eq("preset-%s-is-valid" % name, [], problems)
        ok("preset-%s-has-a-title-and-a-description" % name, bool(title) and bool(about))
        ok("preset-%s-values-are-in-one-written-form" % name,
           all(M.clean_value(M.KEYS[n], v) == v for n, v in values.items()))
        if name == "dawn":
            eq("preset-dawn-changes-nothing", {}, values)
        else:
            ok("preset-%s-has-its-own-accent" % name, values.get("color.accent", defaults["color.accent"]) != defaults["color.accent"])
    look = M.Look()
    look.preset = "daylight"
    v = look.values()
    eq("daylight-text", "#1c2030", v["color.text"])
    eq("daylight-follows-its-text", "#1c2030", v["clock.hour.color"])
    eq("daylight-is-not-dark", "no", v["gtk.dark"])
    eq("daylight-title", "Daylight", look.title())
    eq("the-original-look-is-dark", "yes", defaults["gtk.dark"])
    # the looks there are, in order: the shipped ones first
    eq("preset-list", ["dawn", "daylight", "midnight", "forest"], [p[0] for p in M.preset_list()])
    # a look of one's own sits after the shipped ones, and one with the name of a shipped look does not hide it
    home = os.path.join(TMP, "own-looks")
    write(os.path.join(home, ".config", "personal-os", "themes", "mine.theme"), "title=Mine\ncolor.accent=#123456\n")
    write(os.path.join(home, ".config", "personal-os", "themes", "dawn.theme"), "title=Impostor\ncolor.accent=#654321\n")
    own = engine(home)
    names = [(p[0], p[3]) for p in own.preset_list()]
    ok("own-look-listed-after-the-shipped", names[-1] == ("mine", True) or names[-2:] == [("dawn", True), ("mine", True)], names)


# ==== 2. what a value may be ===========================================================================

def val(name, text):
    return M.clean_value(M.KEYS[name], text)


def refuses(name, text):
    try:
        M.clean_value(M.KEYS[name], text)
    except M.Bad:
        return True
    return False


def value_tests():
    good = [
        ("color.accent", "#FFC23D", "#ffc23d"), ("color.accent", "ffc23d", "#ffc23d"), ("color.accent", "#fc3", "#ffcc33"),
        ("color.accent", " #abc ", "#aabbcc"),
        ("rail.button", "42", "42"), ("rail.button", "50px", "50"), ("rail.button", " 50 ", "50"),
        ("launcher.opacity", "0.5", "0.5"), ("launcher.opacity", "1", "1"), ("launcher.opacity", "0.50", "0.5"),
        ("launcher.opacity", "1.0", "1"),
        ("rail.tooltips", "off", "no"), ("rail.tooltips", "YES", "yes"), ("rail.tooltips", "1", "yes"), ("rail.tooltips", "false", "no"),
        ("rail.position", "RIGHT", "right"), ("clock.hours", "12", "12"),
        ("font.ui", "Noto Sans", "Noto Sans"), ("font.ui", "  Inter Variable ", "Inter Variable"), ("font.mono", "DejaVu Sans Mono", "DejaVu Sans Mono"),
        ("text.orb", "Start here", "Start here"), ("text.orb", "চালু করুন", "চালু করুন"),
        ("text.orb", "", ""),
        ("clock.date.format", "%d.%m.%Y", "%d.%m.%Y"), ("clock.date.format", "%a %d %b", "%a %d %b"),
        ("window.buttons", "icon:iconify,close", "icon:iconify,close"), ("window.buttons", "menu:iconify,max,close", "menu:iconify,max,close"),
        ("window.buttons", ":close", ":close"), ("window.buttons", "close", "close"), ("window.buttons", "", ""),
        ("app.web", "firefox", "firefox"), ("app.web", "my-browser --private-window", "my-browser --private-window"),
        ("app.web", "/opt/browser/bin/browser", "/opt/browser/bin/browser"),
        ("rail.items", "orb,clock", "orb,clock"), ("rail.items", " ORB , clock ", "orb,clock"), ("rail.items", "", ""),
        ("launcher.icons", "Papirus-Dark", "Papirus-Dark"), ("gtk.cursor", "", ""), ("gtk.cursor", "Bibata-Modern", "Bibata-Modern"),
        ("wallpaper.mode", "Fit", "fit"),
        ("launcher.margin", "0", "0"), ("launcher.margin", "12px", "12"), ("launcher.margin", " 300 ", "300"),
        ("launcher.anchor", "Top-Right", "top-right"), ("launcher.anchor", "bottom", "bottom"), ("launcher.anchor", "center", "center"),
    ]
    for at, (name, text, want) in enumerate(good):
        eq("accepts-%s-%d" % (name, at), want, val(name, text))
    lo, hi = M.KEYS["rail.button"].lo, M.KEYS["rail.button"].hi
    bad = [("rail.button", str(lo - 1)), ("rail.button", str(hi + 1)), ("rail.button", "abc"), ("rail.button", "4.5"), ("rail.button", ""),
           ("rail.button", "1e3"), ("rail.button", "9999999"), ("rail.button", "4 2"), ("rail.button", "-"),
           ("launcher.opacity", "1.5"), ("launcher.opacity", "-0.1"), ("launcher.opacity", "nan"), ("launcher.opacity", "inf"),
           ("launcher.opacity", "abc"), ("launcher.opacity", ""),
           ("rail.tooltips", "maybe"), ("rail.tooltips", ""), ("rail.position", "middle"), ("rail.position", ""),
           ("wallpaper.mode", "wide"), ("clock.hours", "13"),
           ("color.accent", "red"), ("color.accent", "#12"), ("color.accent", "#1234567"), ("color.accent", "#gggggg"),
           ("color.accent", "ffc23d; rm -rf x"), ("color.accent", ""), ("color.accent", "#ffc23d\n"), ("color.accent", "rgb(1,2,3)"),
           ("color.accent", "url(x)"), ("color.accent", "#ffc23d }"), ("color.accent", "##ffc23d"),
           ("font.ui", 'Inter"; }'), ("font.ui", "a;b"), ("font.ui", "-x"), ("font.ui", ""), ("font.ui", "x" * 65), ("font.ui", "a\nb"),
           ("font.ui", "a{b}"), ("font.ui", "a'b"), ("font.ui", "\\"), ("font.ui", "<b>"), ("font.ui", "a/b"),
           ("text.orb", "x" * 81), ("text.orb", 'a"b'), ("text.orb", "a\\b"), ("text.orb", "<b>"), ("text.orb", "a>b"), ("text.orb", "a&b"),
           ("text.orb", "a\x07b"), ("text.orb", "a\tb"), ("text.orb", "a\nb"), ("text.orb", "a\rb"),
           ("clock.date.format", ""), ("clock.date.format", '%d"'), ("clock.date.format", "%d'"), ("clock.date.format", "{x}"),
           ("clock.date.format", "x" * 41), ("clock.date.format", "%d\\"), ("clock.date.format", "%d&"),
           ("window.buttons", "bogus"), ("window.buttons", "icon:bogus"), ("window.buttons", "close,,max"), ("window.buttons", "a:b:c"),
           ("window.buttons", "close;max"),
           ("app.web", ""), ("app.web", "a;b"), ("app.web", "$(touch x)"), ("app.web", "`id`"), ("app.web", "'unclosed"),
           ("app.web", "x" * 201), ("app.web", "|cat"), ("app.web", "a\nb"),
           ("rail.items", "orb,evil"), ("rail.items", "orb,orb"), ("rail.items", "orb;clock"), ("rail.items", "ORB,orb"),
           ("launcher.icons", "a;b"), ("launcher.icons", "../x"), ("gtk.cursor", "a b;c"),
           ("launcher.margin", "-1"), ("launcher.margin", "301"), ("launcher.margin", "abc"), ("launcher.margin", ""),
           ("launcher.anchor", "middle"), ("launcher.anchor", "bottom left"), ("launcher.anchor", ""), ("launcher.anchor", "bottom-left; x")]
    for at, (name, text) in enumerate(bad):
        ok("refuses-%s-%d" % (name, at), refuses(name, text), repr(text))
    ok("refuses-something-that-is-not-text", refuses("rail.button", 5) and refuses("color.accent", None) and refuses("rail.items", ["orb"]))
    # pictures: only JPEG and PNG, and not too big
    eq("picture-jpeg", MINE_JPG, M.clean_picture(MINE_JPG))
    eq("picture-png", MINE_PNG, M.clean_picture(MINE_PNG))
    eq("picture-empty-is-the-shipped-one", "", M.clean_picture(""))
    eq("picture-default-is-the-shipped-one", "", M.clean_picture("default"))
    for label, path in (("not-a-picture", "/etc/passwd"), ("missing", os.path.join(TMP, "none.jpg")), ("a-folder", TMP)):
        try:
            M.clean_picture(path)
            ok("picture-refuses-" + label, False)
        except M.BadPicture:
            ok("picture-refuses-" + label, True)
    quote = os.path.join(TMP, 'q"uote.jpg')
    write(quote, b"\xff\xd8\xff\xe0 x", binary=True)
    ok("picture-refuses-a-quote-in-the-name", refuses("wallpaper", quote))
    ok("picture-error-is-the-picture-kind", issubclass(M.BadPicture, M.Bad) and M.BadPicture.code == 3 and M.Bad.code == 2)


# ==== 3. what the settings come to =====================================================================

def resolution_tests():
    look = M.Look()
    v = look.values()
    expected = {"color.ink0": "#0d1522", "color.ink1": "#131d2d", "color.text": "#eef3fa", "color.accent": "#6cc4ff",
                "color.gold": "#f2d48a", "color.on_accent": "#0b1a2b", "rail.position": "bottom", "rail.button": "34", "rail.icon": "20",
                "rail.gap": "6", "rail.spacing": "4", "ui.transition": "160",
                "terminal.bg": "#0f1826", "terminal.fg": "#e8eef8", "launcher.opacity": "0.97", "window.shadow.opacity": "0.44",
                "gtk.font.size": "10.5", "clock.hours": "24", "clock.seconds": "no", "clock.date": "no", "clock.layout": "stacked",
                "app.launcher": "personal-os-menu", "app.web": "personal-os-browser", "text.orb": "All programs", "lock.ring.wrong": "#ff5c5c",
                "notices.urgent.border": "#ff5c5c", "wallpaper": "", "wallpaper.mode": "fill", "gtk.dark": "yes"}
    for name, want in expected.items():
        eq("original-" + name, want, v[name])
    ok("original-has-every-setting", set(v) == set(M.KEYS))
    ok("original-values-are-in-one-written-form", all(M.clean_value(M.KEYS[n], x) == x for n, x in v.items() if n != "wallpaper"))
    # what follows what
    eq("clock-hour-follows-text", v["color.text"], v["clock.hour.color"])
    eq("clock-minute-follows-the-second-colour", v["color.gold"], v["clock.minute.color"])
    eq("launcher-letters-follow-the-second-colour", v["color.gold"], v["launcher.match"])
    eq("login-picture-goes-from-the-accent-to-the-second-colour", (v["color.accent"], v["color.gold"]), (v["login.avatar.from"], v["login.avatar.to"]))
    look.over["color.text"] = "#123456"
    eq("clock-hour-follows-a-changed-text", "#123456", look.values()["clock.hour.color"])
    look.over["clock.hour.color"] = "#abcdef"
    eq("clock-hour-own-colour-wins", "#abcdef", look.values()["clock.hour.color"])
    eq("text-elsewhere-still-follows", "#123456", look.values()["login.text"])
    del look.over["clock.hour.color"]
    look.over["color.accent"] = "#0000ff"
    w = look.values()
    ok("accent-reaches-everything-that-follows-it", all(w[n] == "#0000ff" for n in ("launcher.border", "login.accent", "rail.mark", "osd.border")),
       [n for n in ("launcher.border", "login.accent", "rail.mark", "osd.border") if w.get(n) != "#0000ff"])
    del look.over["color.accent"]
    look.over["color.gold"] = "#00ff00"
    w = look.values()
    ok("second-colour-reaches-everything-that-follows-it", all(w[n] == "#00ff00" for n in ("clock.minute.color", "launcher.match", "login.avatar.to")),
       [n for n in ("clock.minute.color", "launcher.match", "login.avatar.to") if w.get(n) != "#00ff00"])
    ok("second-colour-leaves-the-accent-alone", w["login.accent"] == w["color.accent"] and w["login.avatar.from"] == w["color.accent"])
    del look.over["color.gold"]
    look.over["color.accent"] = "#0000ff"
    # a choice that equals what the look gives anyway is not kept as a choice
    look.over = {"color.accent": "#6cc4ff", "color.text": "#123456", "rail.position": "bottom"}
    M.tidy(look)
    eq("tidy-drops-what-the-look-gives-anyway", {"color.text": "#123456"}, look.over)
    look = M.Look()
    look.preset = "daylight"
    look.over = {"color.accent": "#b45309"}
    M.tidy(look)
    eq("tidy-compares-with-the-chosen-look", {}, look.over)
    # the file of choices, with what an earlier version wrote
    look = M.Look().load("accent=5aa9ff\nrail=top\npreset=midnight\nbogus=1\ncolor.text=red\nrail.button=9999\n")
    eq("file-old-accent-line", "#5aa9ff", look.over.get("color.accent"))
    eq("file-old-rail-line", "top", look.over.get("rail.position"))
    eq("file-look-line", "midnight", look.preset)
    ok("file-bad-values-are-dropped", "color.text" not in look.over and "rail.button" not in look.over)
    ok("file-bad-lines-are-reported", len(look.problems) == 3, look.problems)
    ok("file-unknown-line-is-kept", "bogus=1" in look.text())
    ok("file-text-says-the-look", re.search(r"^preset=midnight$", look.text(), re.M) is not None)
    look = M.Look().load("preset=nonsense\n")
    eq("file-unknown-look-falls-back", "dawn", look.preset)
    ok("file-unknown-look-is-reported", any("no look called" in p for p in look.problems))
    look = M.Look().load("# a note\n\n   \ncolor.accent = #123456 \n")
    eq("file-spaces-and-notes", "#123456", look.over.get("color.accent"))
    # a picture that has gone: the shipped one, and a word about it
    look = M.Look()
    gone = os.path.join(TMP, "gone.jpg")
    write(gone, b"\xff\xd8\xff\xe0 x", binary=True)
    look.over["wallpaper"] = gone
    eq("picture-there", gone, look.values()["wallpaper"])
    os.unlink(gone)
    look.problems = []
    eq("picture-gone-is-the-shipped-one", "", look.values()["wallpaper"])
    ok("picture-gone-is-reported", any("is not there" in p for p in look.problems))


# ==== 4. nothing a person types can break out of the file it lands in ==============================

HOSTILE = ["a;b", "}", "{a}", '"; x', "'", "\\", "<b>x</b>", "&amp;", "#fff; } body { color:red", "url(http://x)", "../../etc/passwd",
           "$(touch x)", "`id`", " ", "[urgency=critical]", "%s%n", "@color.text@", "@@", "a#b", "x=y", "1;2", "/*", "*/", "a b",
           "--flag", "é中", "0", "1", "-1", "yes", "no", ",", "a,b", ":", "orb"]


def made_files(look, home):
    """-> {name: text} of everything made from a look: the files of the programs, and the three style sheets"""
    v = look.values()
    d = M.derive(v, look.title(), ICONS)
    out = {}
    for path, text, _how in M.targets(v, d):
        out[os.path.relpath(path, os.path.join(home, ".config"))] = text
    out["rc-theme"] = M.theme_block(v, d)
    out["settings.css"] = M.render("settings.css.in", v, d)
    out["tasks.css"] = M.render("tasks.css.in", v, d)
    out["greeter.css"] = M.fill(M.template_text("greeter.css.in"), v, {"_preset_title": look.title()}, "greeter.css.in")
    return out


SECTION = re.compile(r"\[[^\]]+\]")
LINE = re.compile(r"(#.*|\[[^\]]+\]|[A-Za-z0-9_.\-]+\s*[=:].*|[a-z][a-z\-]*)?")


def shape_problems(name, text, base):
    """-> what is wrong with a made file, in comparison with the same file made from the original look"""
    bad = []
    if "\x00" in text:
        bad.append("a null byte")
    if name == "waybar/config":
        try:
            config = json.loads(text)
        except ValueError as why:
            return ["not JSON: %s" % why]
        known = {"layer", "name", "position", "width", "height", "margin-left", "margin-right", "margin-top", "margin-bottom",
                 "spacing", "modules-left", "modules-center", "modules-right"} | set(things(config))
        extra = sorted(set(config) - known)
        if extra:
            bad.append("keys that nothing asked for: %s" % extra)
        for module, setting in config.items():
            if isinstance(setting, dict):
                for key, value in setting.items():
                    if key.startswith("on-click") and not (isinstance(value, str) and "\n" not in value):
                        bad.append("%s.%s is not one line" % (module, key))
    elif name.endswith(".css"):
        if text.count("{") != base.count("{") or text.count("}") != base.count("}"):
            bad.append("another number of braces (%d/%d, was %d/%d)" % (text.count("{"), text.count("}"), base.count("{"), base.count("}")))
        if "</" in text:
            bad.append("a closing tag")
    elif name == "rc-theme":
        try:
            xml.dom.minidom.parseString("<root>%s</root>" % text)
        except Exception as why:
            bad.append("not well-formed XML: %s" % why)
    else:
        if len(text.splitlines()) != len(base.splitlines()):
            bad.append("another number of lines (%d, was %d)" % (len(text.splitlines()), len(base.splitlines())))
        if SECTION.findall("\n".join(l for l in text.splitlines() if l.startswith("["))) != \
                SECTION.findall("\n".join(l for l in base.splitlines() if l.startswith("["))):
            bad.append("other sections")
        for number, line in enumerate(text.splitlines(), 1):
            if not LINE.fullmatch(line.strip()):
                bad.append("line %d has a shape that is none of: a note, a section, name=value (%r)" % (number, line[:60]))
                break
    return bad


def injection_tests():
    home = os.path.join(TMP, "empty-home")
    base = made_files(M.Look(), home)
    accepted, trouble = 0, []
    for key in M.KEYS.values():
        for text in HOSTILE:
            try:
                value = M.clean_value(key, text)
            except M.Bad:
                continue
            accepted += 1
            look = M.Look()
            look.over[key.name] = value
            try:
                files = made_files(look, home)
            except Exception as why:
                trouble.append("%s=%r: %s: %s" % (key.name, text, type(why).__name__, why))
                continue
            for name, made in files.items():
                for problem in shape_problems(name, made, base[name]):
                    if key.name in ("gtk.cursor", "gtk.cursor.size") and problem.startswith("another number of lines"):
                        continue            # a cursor theme is a line the original look does not have
                    trouble.append("%s=%r made %s with %s" % (key.name, text, name, problem))
    ok("injection-something-was-accepted-to-try", accepted > 400, accepted)
    eq("injection-no-value-breaks-a-file", [], trouble[:8])
    # a word between @ signs in a value is text, not a place to fill in (a value is never read again)
    look = M.Look()
    look.over["text.orb"] = "@color.text@"
    config = json.loads(made_files(look, home)["waybar/config"])
    eq("injection-placeholder-in-a-value-stays-text", "@color.text@", config["custom/orb"]["tooltip-format"])
    # braces in a tooltip are doubled for waybar, which would otherwise take them for places to fill
    look.over["text.orb"] = "{title}"
    config = json.loads(made_files(look, home)["waybar/config"])
    eq("injection-braces-in-a-tooltip-are-doubled", "{{title}}", config["custom/orb"]["tooltip-format"])
    # the places the system fills in: [name] becomes {name}
    look.over["text.network.wired"] = "[ifname] on [ipaddr] [nonsense]"
    config = json.loads(made_files(look, home)["waybar/config"])
    eq("tooltip-places-are-filled-in", "{ifname} on {ipaddr} [nonsense]", config["network"]["tooltip-format"])
    # unknown name in a template: an error that says where, not an empty place
    try:
        M.fill("a @nothing.here@ b", {}, {}, "test.in")
        ok("template-unknown-name-is-an-error", False)
    except M.Bad as why:
        ok("template-unknown-name-is-an-error", "nothing.here" in str(why) and "test.in" in str(why), str(why))
    eq("template-capitals-pass-through", "x @WALLPAPER@ y", M.fill("x @WALLPAPER@ y", {}, {}, "test.in"))


def run_part_one():
    registry_tests()
    template_tests()
    preset_tests()
    value_tests()
    resolution_tests()
    injection_tests()


# ==== 5. the program, as a person runs it ==============================================================

def values_of(home):
    """-> {name: value} of everything, as `list` prints it"""
    rc, out, _err = run(home, "list")
    return dict(re.sub(r"   \(changed\)$", "", line).split("=", 1) for line in out.splitlines() if "=" in line)


def files_with(home, text, files):
    return [f for f in files if text in (read(cfg(home, f)) or "")]


MADE = ("waybar/config", "waybar/style.css", "fuzzel/fuzzel.ini", "mako/config", "foot/foot.ini", "swaylock/config",
        "gtk-3.0/gtk.css", "gtk-3.0/settings.ini", "gtk-4.0/settings.ini", "labwc/themerc-override")


def usage_tests():
    home = fresh_home("usage")
    rc, out, err = run(home)
    eq("usage-nothing-asked", 2, rc)
    has("usage-says-how", err, r"^Usage: personal-os-look show$")
    rc, out, err = run(home, "--help")
    eq("usage-help-exit", 0, rc)
    has("usage-help-lists-set", out, r"^       personal-os-look set NAME VALUE")
    has("usage-help-has-exit-codes", out, r"^Exit codes: 0 done, 2 bad usage")
    rc, out, err = run(home, "nonsense")
    eq("usage-unknown-command", 2, rc)
    has("usage-unknown-command-says", err, r"'nonsense' is not something this program does")
    for label, args in (("get-without-name", ["get"]), ("get-with-two", ["get", "a", "b"]), ("set-without-pairs", ["set"]),
                        ("set-odd", ["set", "color.accent"]), ("reset-nothing", ["reset"]), ("wallpaper-nothing", ["wallpaper"]),
                        ("accent-nothing", ["accent"]), ("rail-nothing", ["rail"]), ("preset-two", ["preset", "a", "b"]),
                        ("export-nothing", ["export"]), ("import-nothing", ["import"]), ("apply-odd", ["apply", "--now"]),
                        ("css-nothing", ["css"]), ("css-unknown", ["css", "everything"]), ("custom-unknown", ["custom", "nonsense"]),
                        ("list-unknown-option", ["list", "--sideways"]), ("login-nothing", ["login"]), ("login-odd", ["login", "now"])):
        eq("usage-" + label, 2, run(home, *args)[0])
    rc, out, err = run("/no/such/home", "show")
    eq("usage-home-must-be-a-folder", 2, rc)
    has("usage-home-says", err, r"HOME is not set to a folder")
    rc, out, err = run(home, "get", "clock.colour")
    eq("get-unknown-exit", 2, rc)
    has("get-unknown-helps", err, r"no setting called 'clock\.colour' \(try: clock\.ampm\.color, ")
    # a setting file that cannot be made (its folder is a file): the exit code says so, and nothing is half-made
    broken = fresh_home("broken")
    write(cfg(broken, "personal-os"), "a file where a folder should be\n")
    rc, out, err = run(broken, "set", "color.accent", "#123456")
    eq("write-fails-exit", 4, rc)
    has("write-fails-says", err, r"a file could not be written")


def show_tests():
    home = fresh_home("show")
    rc, out, err = run(home, "show")
    eq("show-exit", 0, rc)
    shows = dict(line.split("=", 1) for line in out.splitlines())
    eq("show-wallpaper", DEFAULT_PIC, shows["wallpaper"])
    eq("show-accent", "#6cc4ff", shows["accent"])
    eq("show-rail", "bottom", shows["rail"])
    eq("show-default-wallpaper", DEFAULT_PIC, shows["default_wallpaper"])
    eq("show-look", "dawn", shows["preset"])
    eq("show-changed", "0", shows["changed"])
    eq("show-icons", ICONS, shows["icons"])
    eq("show-custom-folder", cfg(home, "personal-os", "custom"), shows["custom_folder"])
    eq("show-transition", "160", shows["transition"])
    # what is new on the screen fades in (what is in a window that opens, a menu, the button of a new window in the taskbar): the
    # programs do it themselves, because the window manager has no animation. A little longer than the fade under the pointer.
    setup(home, "apply", "--force")
    gtk_css, rail_css = read(cfg(home, "gtk-3.0", "gtk.css")), read(cfg(home, "waybar", "style.css"))
    appear = "@keyframes pos-appear { from { opacity: 0; } to { opacity: 1; } }"
    eq("appear-keyframes-for-the-programs", 1, gtk_css.count(appear))
    eq("appear-keyframes-for-the-taskbar", 1, rail_css.count(appear))
    eq("appear-windows-menus-and-tips", 1,
       gtk_css.count("window.background > *, menu, .menu, .context-menu, tooltip > * { animation: pos-appear 200ms ease-out; }"))
    eq("appear-button-of-a-new-window", 1, len(re.findall(r"(?m)^#taskbar button \{[^}]* animation: pos-appear 200ms ease-out; \}$", rail_css)))
    eq("appear-nothing-left-to-fill-in", [], re.findall(r"@_appear@|@_transition@", gtk_css + rail_css))
    eq("fade-rows-tabs-and-switches-too", 1, len(re.findall(
        r"(?m)^button, .*, row, modelbutton, notebook > header tab, switch, switch slider, scale slider, .* \{ transition: all 160ms ease; \}$", gtk_css)))
    setup(home, "set", "ui.transition", "0")
    eq("show-transition-none", "0", dict(l.split("=", 1) for l in run(home, "show")[1].splitlines())["transition"])
    gtk_css, rail_css = read(cfg(home, "gtk-3.0", "gtk.css")), read(cfg(home, "waybar", "style.css"))
    eq("appear-none-when-the-fade-is-off", [1, 1, 0], [gtk_css.count("tooltip > * { animation: none; }"),
       len(re.findall(r"(?m)^#taskbar button \{[^}]* transition: none; animation: none; \}$", rail_css)), (gtk_css + rail_css).count("ms ease")])
    setup(home, "set", "ui.transition", "600")
    eq("appear-follows-the-fade", 1, read(cfg(home, "gtk-3.0", "gtk.css")).count("animation: pos-appear 640ms ease-out;"))
    setup(home, "reset", "ui.transition")
    eq("appear-back-with-the-fade", 1, read(cfg(home, "gtk-3.0", "gtk.css")).count("animation: pos-appear 200ms ease-out;"))
    eq("show-first-lines-stay-the-same", ["wallpaper", "accent", "rail"], [l.split("=")[0] for l in out.splitlines()[:3]])
    rc, out, err = run(home, "list", "--json")
    eq("list-json-exit", 0, rc)
    state = json.loads(out)
    eq("list-json-every-setting", len(M.KEYS), len(state["keys"]))
    eq("list-json-groups", [g[0] for g in M.GROUPS], [g["id"] for g in state["groups"]])
    eq("list-json-looks", ["dawn", "daylight", "midnight", "forest"], [p["name"] for p in state["presets"]])
    ok("list-json-has-login-screen", state["login_screen"] is True)
    ok("list-json-key-fields", all(set(k) >= {"name", "kind", "label", "group", "theme", "value", "base", "changed", "follows", "choices", "lo", "hi"}
                                   for k in state["keys"]))
    eq("list-json-nothing-changed", [], [k["name"] for k in state["keys"] if k["changed"]])
    follows = dict((k["name"], k["follows"]) for k in state["keys"])
    eq("list-json-says-what-follows-what", "color.text", follows["clock.hour.color"])
    eq("list-json-problems", [], state["problems"])
    only = run(home, "list", "clock")[1].splitlines()
    ok("list-group-only-that-group", only and all(l.startswith("clock.") for l in only), only[:3])
    ok("list-group-has-the-clock-colours", "clock.hour.color=#eef3fa" in only)
    eq("list-prefix-works-too", only, run(home, "list", "clock.")[1].splitlines())


def change_tests():
    home = fresh_home("change")
    clear_calls()
    rc, out, err = run(home, "set", "color.accent", "#5AA9FF")
    eq("set-exit", 0, rc)
    eq("set-says-nothing", ("", ""), (out, err))
    eq("get-after-set", "#5aa9ff\n", run(home, "get", "color.accent")[1])
    eq("list-changed", "color.accent=#5aa9ff   (changed)\n", run(home, "list", "--changed")[1])
    has("conf-header", conf(home), r"^# Personal OS look: what you chose")
    has("conf-look", conf(home), r"^preset=dawn$")
    has("conf-choice", conf(home), r"^color\.accent=#5aa9ff$")
    eq("every-file-is-made", [], [f for f in MADE if not os.path.exists(cfg(home, f))])
    old = [f for f in MADE if "6cc4ff" in (read(cfg(home, f)) or "")]
    eq("the-old-accent-is-in-none-of-the-files", [], old)
    eq("the-new-accent-is-in-the-rail", True, "#5aa9ff" in read(cfg(home, "waybar", "style.css")))
    ok("the-new-accent-is-in-the-programs", "#5aa9ff" in read(cfg(home, "gtk-3.0", "gtk.css")))
    ok("the-new-accent-is-in-the-launcher", "5aa9ff" in read(cfg(home, "fuzzel", "fuzzel.ini")))
    ok("the-new-accent-is-in-the-lock-screen", "5aa9ff" in read(cfg(home, "swaylock", "config")))
    ok("the-new-accent-is-in-the-window-theme", "#5aa9ff" in read(cfg(home, "labwc", "themerc-override")))
    has("rail-is-told-to-read-its-files-again", calls(), r"^pkill -u [0-9]+ -USR2 -x waybar$")
    has("notices-are-told-too", calls(), r"^makoctl reload$")
    lacks("the-window-manager-is-not-told-without-a-desktop", calls(), r"^labwc")
    # a second change finds the first one
    setup(home, "set", "color.accent", "#ff8fb3")
    eq("second-change-leaves-nothing-of-the-first", [], files_with(home, "5aa9ff", MADE))
    ok("second-change-is-in", "#ff8fb3" in read(cfg(home, "waybar", "style.css")))
    eq("second-change-one-choice", 1, len(re.findall(r"^color\.accent=", conf(home), re.M)))
    # the made files stay sound
    json.loads(read(cfg(home, "waybar", "config")))
    css = read(cfg(home, "waybar", "style.css"))
    eq("rail-style-braces-match", css.count("{"), css.count("}"))
    # several at once, and all or nothing
    rc, out, err = run(home, "set", "color.text", "#ffffff", "launcher.width", "50", "notices.width", "300")
    eq("set-several-exit", 0, rc)
    eq("set-several-values", ["#ffffff", "50", "300"], [run(home, "get", n)[1].strip() for n in ("color.text", "launcher.width", "notices.width")])
    before = conf(home)
    for label, args in (("a-bad-value", ["set", "color.accent", "#111111", "rail.button", "9999"]),
                        ("an-unknown-name", ["set", "color.accent", "#111111", "nonsense.key", "1"]),
                        ("a-bad-colour", ["set", "launcher.width", "40", "color.text", "red"])):
        rc, out, err = run(home, *args)
        eq("set-refused-" + label, 2, rc)
        eq("set-refused-leaves-everything-" + label, before, conf(home))
    # going back
    rc, out, err = run(home, "reset", "color.accent")
    eq("reset-exit", 0, rc)
    eq("reset-gives-the-original", "#6cc4ff", run(home, "get", "color.accent")[1].strip())
    lacks("reset-removes-the-line", conf(home), r"^color\.accent=")
    ok("reset-keeps-the-others", "color.text=#ffffff" in conf(home))
    rc, out, err = run(home, "reset", "launcher")        # a whole group
    eq("reset-group-exit", 0, rc)
    eq("reset-group-resets-it", M.KEYS["launcher.width"].default, run(home, "get", "launcher.width")[1].strip())
    lacks("reset-group-removes-its-lines", conf(home), r"^launcher\.")
    ok("reset-group-keeps-the-others", "notices.width=300" in conf(home))
    eq("reset-unknown-is-refused", 2, run(home, "reset", "nonsense")[0])
    eq("reset-all-exit", 0, run(home, "reset", "all")[0])
    eq("reset-all-leaves-no-choice", "", run(home, "list", "--changed")[1])
    eq("reset-all-the-original-look", "dawn", dict(l.split("=", 1) for l in run(home, "show")[1].splitlines())["preset"])
    # the files are the original again
    again = fresh_home("original")
    setup(again, "apply")
    eq("reset-all-gives-the-original-files", [], [f for f in MADE if read(cfg(home, f)) != read(cfg(again, f))])
    # the three older commands still work
    eq("accent-command", 0, run(home, "accent", "#5AA9FF")[0])
    ok("accent-command-sets-it", "accent=#5aa9ff" in run(home, "show")[1].splitlines())
    eq("accent-refuses-red", 2, run(home, "accent", "red")[0])
    eq("rail-command", 0, run(home, "rail", "right")[0])
    ok("rail-command-sets-it", "rail=right" in run(home, "show")[1].splitlines())
    eq("rail-command-accepts-top", 0, run(home, "rail", "top")[0])
    eq("rail-command-refuses-the-middle", 2, run(home, "rail", "middle")[0])
    # a setting file of an earlier version is understood, and its lines are kept
    old = fresh_home("old-conf")
    write(cfg(old, "personal-os", "look.conf"), "accent=5aa9ff\nrail=bottom\n")
    shows = dict(line.split("=", 1) for line in run(old, "show")[1].splitlines())
    eq("old-file-accent", "#5aa9ff", shows["accent"])
    eq("old-file-rail", "bottom", shows["rail"])
    eq("old-file-is-no-problem", 0, run(old, "check")[0])


def apply_tests():
    home = fresh_home("apply")
    clear_calls()
    eq("apply-exit", 0, run(home, "apply")[0])
    eq("apply-makes-every-file", [], [f for f in MADE if not os.path.exists(cfg(home, f))])
    before = dict((f, os.stat(cfg(home, f)).st_mtime_ns) for f in MADE)
    time.sleep(0.02)
    clear_calls()
    eq("apply-again-exit", 0, run(home, "apply")[0])
    eq("apply-again-changes-no-file", {}, dict((f, t) for f, t in before.items() if os.stat(cfg(home, f)).st_mtime_ns != t))
    eq("apply-again-tells-no-program", "", calls())
    clear_calls()
    eq("apply-force-exit", 0, run(home, "apply", "--force")[0])
    has("apply-force-rail-reads-again", calls(), r"^pkill -u [0-9]+ -USR2 -x waybar$")
    has("apply-force-notices-read-again", calls(), r"^makoctl reload$")
    # in a session the window manager is told as well, but only when its theme changed or it is forced
    clear_calls()
    setup(home, "apply", "--force", session=True)
    has("apply-force-in-a-session-window-manager", calls(), r"^labwc --reconfigure$")
    clear_calls()
    setup(home, "apply", session=True)
    lacks("apply-without-a-change-tells-no-program-to-read-again", calls(), r"waybar|makoctl|labwc")
    # the files are those of the original look, in the original look
    snapshot = json.load(open(SNAPSHOT))
    eq("original-rail-settings-are-the-snapshot", snapshot, json.load(open(cfg(home, "waybar", "config"))))
    # a strip beside the screen is what it was before the bar came: the same file as the old snapshot, line for line
    strip_home = fresh_home("strip")
    setup(strip_home, "apply")
    setup(strip_home, "set", "rail.position", "left")
    eq("left-rail-settings-are-the-strip-snapshot", json.load(open(STRIP)), json.load(open(cfg(strip_home, "waybar", "config"))))
    # the power button is not on the rail from the start (Lock, log out, restart and shut down are in Settings, under Power),
    # and a person who wants it back adds "power" to the rail's list
    ok("original-rail-has-no-power-button", "custom/power" not in things(snapshot) and "custom/power" not in snapshot)
    eq("original-rail-list-has-no-power", False, "power" in run(home, "get", "rail.items")[1].strip().split(","))
    with_power = fresh_home("with-power")
    setup(with_power, "set", "rail.items", run(with_power, "get", "rail.items")[1].strip() + ",power")
    setup(with_power, "apply")
    brought_back = json.load(open(cfg(with_power, "waybar", "config")))
    eq("power-can-be-added-to-the-rail", "custom/power", things(brought_back)[-1])
    eq("power-button-on-the-rail-opens-the-list", "personal-os-power", brought_back["custom/power"]["on-click"])
    # a file of the person's own in the place of a made one is kept next to it, once
    other = fresh_home("foreign")
    write(cfg(other, "foot", "foot.ini"), "# my own terminal\nfont=mono:size=9\n")
    rc, out, err = run(other, "apply")
    eq("foreign-apply-exit", 0, rc)
    has("foreign-says-it-kept-it", err, r"your own .*foot\.ini was kept as .*foot\.ini\.mine")
    eq("foreign-kept", "# my own terminal\nfont=mono:size=9\n", read(cfg(other, "foot", "foot.ini.mine")))
    ok("foreign-made-file-is-ours", "personal-os-look" in read(cfg(other, "foot", "foot.ini"))[:700])
    rc, out, err = run(other, "check")
    eq("foreign-check-exit", 1, rc)
    has("foreign-check-says", out, r"foot\.ini\.mine was put aside")
    write(cfg(other, "foot", "foot.ini"), "# my own again\n")
    setup(other, "apply")
    eq("foreign-the-first-one-is-kept", "# my own terminal\nfont=mono:size=9\n", read(cfg(other, "foot", "foot.ini.mine")))
    os.unlink(cfg(other, "foot", "foot.ini.mine"))
    eq("foreign-check-is-quiet-when-it-is-gone", 0, run(other, "check")[0])


def look_tests():
    home = fresh_home("looks")
    rc, out, err = run(home, "preset")
    eq("preset-list-exit", 0, rc)
    has("preset-list-marks-the-one-in-use", out, r"^\* dawn  Dawn  - Dark sky-blue surfaces")
    has("preset-list-has-daylight", out, r"^  daylight  Daylight  - ")
    eq("preset-list-has-four", 4, len(out.splitlines()))
    eq("preset-unknown-is-refused", 2, run(home, "preset", "nonsense")[0])
    eq("preset-path-is-refused", 2, run(home, "preset", "../x")[0])
    # a look keeps what is not a look: where the rail is, what it shows, what its buttons start, the words
    setup(home, "set", "rail.position", "bottom", "app.web", "firefox", "text.orb", "Start", "clock.hours", "12", "color.accent", "#123456")
    rc, out, err = run(home, "preset", "daylight")
    eq("preset-use-exit", 0, rc)
    values = values_of(home)
    eq("preset-daylight-text", "#1c2030", values["color.text"])
    eq("preset-replaces-your-colours", "#b45309", values["color.accent"])
    eq("preset-keeps-the-rail-where-it-was", "bottom", values["rail.position"])
    eq("preset-keeps-the-program", "firefox", values["app.web"])
    eq("preset-keeps-the-words", "Start", values["text.orb"])
    eq("preset-keeps-the-hours", "12", values["clock.hours"])
    has("preset-is-in-the-file", conf(home), r"^preset=daylight$")
    lacks("preset-drops-the-colour-choice", conf(home), r"^color\.accent=")
    ok("preset-makes-the-files-light", "#ffffff" in read(cfg(home, "waybar", "style.css")))
    ok("preset-light-programs", "gtk-application-prefer-dark-theme = false" in read(cfg(home, "gtk-3.0", "settings.ini")))
    ok("preset-light-terminal", "background=fbfbfe" in read(cfg(home, "foot", "foot.ini")))
    # your change on top of a look, and back to the look's own value
    setup(home, "set", "color.accent", "#123456")
    eq("on-top-of-a-look", "#123456", values_of(home)["color.accent"])
    setup(home, "reset", "color.accent")
    eq("reset-goes-back-to-the-looks-value", "#b45309", values_of(home)["color.accent"])
    setup(home, "set", "color.accent", "#b45309")
    lacks("a-choice-equal-to-the-look-is-not-kept", run(home, "list", "--changed")[1], r"^color\.accent=")
    # the icons are drawn again in the colours of the look
    rc, out, err = run(home, "icons")
    folder = out.strip()
    ok("icons-for-a-light-look-are-in-the-cache", folder.startswith(os.path.join(home, ".cache", "personal-os", "look-icons-")), folder)
    names = sorted(f for f in os.listdir(ICONS) if f.endswith(".png"))
    eq("icons-every-picture-is-there", names, sorted(f for f in os.listdir(folder) if f.endswith(".png")))
    ok("icons-the-work-is-marked-done", os.path.isfile(os.path.join(folder, "done")))

    def shades(name):
        width, height, rows = M.png_read(open(os.path.join(folder, name), "rb").read())
        return set(tuple(row[i:i + 3]) for row in rows for i in range(0, len(row), 4) if row[i + 3] > 0)
    original = lambda name: set(tuple(r[i:i + 3]) for r in M.png_read(open(os.path.join(ICONS, name), "rb").read())[2] for i in range(0, len(r), 4) if r[i + 3] > 0)
    ok("icons-text-colour-is-the-looks", (28, 32, 48) in shades("settings.png") and (238, 243, 250) not in shades("settings.png"), shades("settings.png"))
    ok("icons-the-sun-keeps-its-colours", shades("orb.png") == original("orb.png"))
    ok("icons-the-tight-dial-is-the-warning-colour", (217, 131, 0) in shades("dial-tight.png"), shades("dial-tight.png"))
    ok("icons-the-update-is-the-accent", (180, 83, 9) in shades("update.png"), shades("update.png"))
    eq("icons-are-the-same-size", [M.png_read(open(os.path.join(ICONS, n), "rb").read())[:2] for n in names],
       [M.png_read(open(os.path.join(folder, n), "rb").read())[:2] for n in names])
    # another look: the old copies are removed, so the cache does not grow
    setup(home, "preset", "midnight")
    cache = os.path.join(home, ".cache", "personal-os")
    eq("icons-only-one-copy-is-kept", 1, len([d for d in os.listdir(cache) if d.startswith("look-icons-")]))
    # the original look uses the pictures that came with the system
    setup(home, "preset", "dawn")
    eq("icons-the-original-look-uses-the-shipped-pictures", ICONS, run(home, "icons")[1].strip())
    # colouring a picture that is not a picture changes nothing
    eq("icons-not-a-picture-stays", b"not a png", M.colour_icon(b"not a png", M.Look().values()))
    data = open(os.path.join(ICONS, "settings.png"), "rb").read()
    width, height, rows = M.png_read(data)
    again = M.png_read(M.png_write(width, height, rows))
    eq("icons-png-roundtrip", (width, height, [bytes(r) for r in rows]), (again[0], again[1], [bytes(r) for r in again[2]]))
    # one colour for the icons
    setup(home, "set", "rail.icon.color", "#ff0000")
    folder = run(home, "icons")[1].strip()
    ok("icons-your-own-colour", (255, 0, 0) in shades("settings.png"))
    ok("icons-your-own-colour-leaves-the-muted-ones", (149, 165, 191) in shades("vol-muted.png") and (149, 165, 191) in shades("net-off.png"))


def rail_tests():
    home = fresh_home("rail")
    setup(home, "apply")
    css = read(cfg(home, "waybar", "style.css"))
    marks = {"left": "inset 3px 0 0", "right": "inset -3px 0 0", "top": "inset 0 3px 0", "bottom": "inset 0 -3px 0"}
    for pos, margin, size, other in (("right", "margin-right", "width", "height"), ("top", "margin-top", "height", "width"),
                                     ("bottom", "margin-bottom", "height", "width"), ("left", "margin-left", "width", "height")):
        eq("rail-%s-exit" % pos, 0, run(home, "set", "rail.position", pos)[0])
        config = json.load(open(cfg(home, "waybar", "config")))
        eq("rail-%s-position" % pos, pos, config["position"])
        eq("rail-%s-distance" % pos, 6 if pos in ("left", "right") else 0, config[margin])
        eq("rail-%s-size" % pos, 44, config[size])
        ok("rail-%s-only-its-own-size-and-margin" % pos,
           other not in config and len([k for k in config if k.startswith("margin-")]) == 1, sorted(config))
        css = read(cfg(home, "waybar", "style.css"))
        has("rail-%s-mark-on-the-inner-edge" % pos, css, r"^#taskbar button\.active \{ background: #243249; box-shadow: %s #6cc4ff; \}$" % re.escape(marks[pos]))
        has("rail-%s-buttons-are-spaced-across" % pos, css, (r"^  margin: 2px 4px;$" if pos in ("left", "right") else r"^  margin: 4px 2px;$"))
    # the size follows the buttons, the space beside them and the border
    setup(home, "set", "rail.button", "50", "rail.spacing", "4", "rail.border.width", "2", "rail.gap", "0")
    config = json.load(open(cfg(home, "waybar", "config")))
    eq("rail-size-follows-its-parts", 50 + 2 * 4 + 2 * 2, config["width"])
    eq("rail-distance-can-be-nothing", 0, config["margin-left"])
    # what is on the rail, and in what order
    setup(home, "reset", "all")
    setup(home, "set", "rail.items", "clock,orb")
    config = json.load(open(cfg(home, "waybar", "config")))
    eq("rail-items-order", ["clock#hour", "clock#minute", "custom/orb"], things(config))
    ok("rail-items-only-what-is-on-it", set(config) == {"layer", "name", "position", "height", "margin-bottom", "spacing", "modules-left",
                                                          "modules-center", "modules-right", "clock#hour", "clock#minute", "custom/orb"}, sorted(config))
    eq("rail-items-nothing-is-fine", 0, run(home, "set", "rail.items", "")[0])
    eq("rail-items-nothing-is-an-empty-rail", [], things(json.load(open(cfg(home, "waybar", "config")))))
    eq("rail-items-twice-is-refused", 2, run(home, "set", "rail.items", "orb,orb")[0])
    eq("rail-items-unknown-is-refused", 2, run(home, "set", "rail.items", "orb,evil")[0])
    setup(home, "reset", "rail.items")
    # buttons start the programs chosen, through the runner that keeps one app from taking the whole computer
    setup(home, "set", "app.web", "my-browser --private", "app.files", "thunar", "app.terminal", "alacritty", "app.launcher", "rofi -show drun")
    config = json.load(open(cfg(home, "waybar", "config")))
    eq("app-web-through-the-runner", "personal-os-run my-browser --private", config["custom/web"]["on-click"])
    eq("app-files-through-the-runner", "personal-os-run thunar", config["custom/files"]["on-click"])
    eq("app-launcher-is-not-an-app-of-its-own", "rofi -show drun", config["custom/orb"]["on-click"])
    has("app-terminal-in-the-launcher", read(cfg(home, "fuzzel", "fuzzel.ini")), r"^terminal=alacritty -e$")
    has("launcher-starts-through-the-runner", read(cfg(home, "fuzzel", "fuzzel.ini")), r"^launch-prefix=personal-os-run$")
    # the words on the rail
    setup(home, "reset", "all")
    setup(home, "set", "text.orb", "Start here", "text.network.wired", "[ifname] on [ipaddr]", "text.dial", "Memory [used] of [total]")
    config = json.load(open(cfg(home, "waybar", "config")))
    eq("text-tooltip", "Start here", config["custom/orb"]["tooltip-format"])
    eq("text-tooltip-places", "{ifname} on {ipaddr}", config["network"]["tooltip-format"])
    eq("text-tooltip-memory", "Memory {used:0.1f} of {total:0.1f}", config["memory"]["tooltip-format"])
    setup(home, "set", "text.orb", "চালু")
    raw = read(cfg(home, "waybar", "config"))
    ok("text-in-another-script-is-kept-as-it-is", "চালু" in raw and "\\u" not in raw)
    setup(home, "set", "rail.tooltips", "no")
    config = json.load(open(cfg(home, "waybar", "config")))
    ok("tooltips-off", config["custom/orb"]["tooltip"] is False and "tooltip-format" not in config["custom/orb"] and
       config["network"]["tooltip"] is False)
    # the battery button: a program of ours says what the battery and the charger do; the words of the tooltip are its own
    # default (the whole sentence) unless a person wrote others, which the program is then given, quoted for the shell
    setup(home, "reset", "all")
    config = json.load(open(cfg(home, "waybar", "config")))
    eq("battery-button-is-the-program", {"format": " ", "exec": "personal-os-battery rail", "return-type": "json", "interval": 10, "signal": 9,
                                         "tooltip": True, "hide-empty-text": True, "on-click": "personal-os-run personal-os-settings power"},
       config["custom/battery"])
    ok("battery-is-not-the-panels-own-module-any-more", "battery" not in config and "battery" not in things(config))
    setup(home, "set", "text.battery", "It's [capacity]% ([state]) [time] - [summary]")
    config = json.load(open(cfg(home, "waybar", "config")))
    eq("battery-words-are-given-to-the-program", "personal-os-battery rail --tip 'It'\\''s [capacity]% ([state]) [time] - [summary]'",
       config["custom/battery"]["exec"])
    setup(home, "set", "rail.tooltips", "no")
    config = json.load(open(cfg(home, "waybar", "config")))
    ok("battery-without-tooltips-says-nothing-and-is-not-asked-for-words", config["custom/battery"]["tooltip"] is False and
       "--tip" not in config["custom/battery"]["exec"], config["custom/battery"])
    setup(home, "reset", "all")
    css = read(cfg(home, "waybar", "style.css"))
    # a picture for every tenth of the charge, and one more kind of picture for each thing the charger does (charging, held at
    # the top, not enough, plugged in), in the style sheet that the look makes; a state that has no picture of its own is drawn
    # as the plain one for its level
    steps = range(0, 101, 10)
    for step in steps:
        ok("battery-style-for-lvl-%d" % step, "#custom-battery.lvl-%d " % step in css, step)
        for kind in ("charging", "hold", "plugged", "weak"):
            ok("battery-style-for-%s-lvl-%d" % (kind, step), "#custom-battery.%s.lvl-%d" % (kind, step) in css, (kind, step))
    for state in ("full", "none"):
        ok("battery-style-for-%s" % state, "#custom-battery.%s " % state in css, state)
    ok("battery-style-has-no-old-level-names", not re.search(r"#custom-battery\.(lvl-25|lvl-75|warning|critical)\b", css), "")
    # the button is drawn like the others: one picture, in the middle, at the size of a button. The rule of the other buttons
    # (no repeat, centred, the button's size) must name it: without it the picture was drawn again and again to fill the button
    shared = [block for block in re.findall(r"([^{}]+)\{([^{}]*)\}", css) if "#custom-battery" in [name.strip() for name in block[0].split(",")]]
    ok("battery-button-has-the-rule-the-other-buttons-have", any("background-repeat: no-repeat" in body and "background-position: center" in body
                                                                  and "min-width" in body for _sel, body in shared), len(shared))
    ok("battery-button-has-the-hover-the-other-buttons-have", any("#custom-battery:hover" in [name.strip() for name in sel.split(",")]
                                                                   for sel, _body in re.findall(r"([^{}]+)\{([^{}]*)\}", css)), "")
    pictures = ["battery", "battery-full"]
    for step in steps:
        pictures += ["battery-%d" % step, "battery-chg-%d" % step, "battery-hold-%d" % step, "battery-weak-%d" % step]
    for picture in pictures:
        ok("battery-picture-%s-is-there" % picture, os.path.isfile(os.path.join(ICONS, picture + ".png")), picture)
        ok("battery-style-uses-picture-%s" % picture, "/%s.png" % picture in css, picture)
    for old_picture in ("battery-25", "battery-75", "battery-warn", "battery-low", "battery-charging"):
        ok("battery-old-picture-%s-is-gone" % old_picture, not os.path.exists(os.path.join(ICONS, old_picture + ".png")) and
           "/%s.png" % old_picture not in css, old_picture)
    # the memory dial's two levels
    setup(home, "reset", "all")
    setup(home, "set", "rail.dial.tight", "70", "rail.dial.full", "85")
    eq("dial-levels", {"tight": 70, "full": 85}, json.load(open(cfg(home, "waybar", "config")))["memory"]["states"])


def bar_tests():
    """The rail as a bar along the bottom or the top of the screen (the way it comes): the launcher, the programs on the rail
    and the open windows at its start, the network, the sound and the clock at its end; the bar touches the edge and goes
    all the way across. At the left or the right it is a strip that floats, and is what it was before the bar."""
    home = fresh_home("bar")
    setup(home, "apply")
    config = json.load(open(cfg(home, "waybar", "config")))
    eq("bar-is-the-rail-as-it-comes", "bottom", config["position"])
    eq("bar-height", 44, config["height"])
    ok("bar-has-no-width-so-it-goes-across", "width" not in config, sorted(config))
    eq("bar-touches-the-edge", 0, config["margin-bottom"])
    ok("bar-has-one-margin-only", [k for k in config if k.startswith("margin-")] == ["margin-bottom"], sorted(config))
    eq("bar-start", ["custom/orb", "custom/files", "custom/web", "custom/terminal", "wlr/taskbar"], config["modules-left"])
    eq("bar-end", ["network", "pulseaudio", "custom/battery", "custom/updates", "memory", "custom/settings", "clock#hour", "clock#minute"],
       config["modules-right"])
    eq("bar-has-nothing-in-the-middle", [], config["modules-center"])
    css = read(cfg(home, "waybar", "style.css"))
    has("bar-window-is-the-panel-with-its-line-on-the-desktop-side", css, r"^window#waybar \{ background: rgba\(19, 29, 45, 1\); border-top: 1px solid #2c3b55; \}$")
    has("bar-groups-have-no-capsule", css, r"^\.modules-left, \.modules-right \{$")
    has("bar-groups-are-clear", css, r"^  background: transparent;\n  border: none;\n  border-radius: 0px;\n  padding: 0 6px;\n\}$")
    lacks("bar-has-no-capsule-of-its-own", css, r"^\.modules-center \{")
    # the mark of the window in use stands at the foot of its button
    has("bar-mark-at-the-foot", css, r"^#taskbar button\.active \{ background: #243249; box-shadow: inset 0 -3px 0 #6cc4ff; \}$")
    # along the top: the same, the line under it
    setup(home, "set", "rail.position", "top")
    config = json.load(open(cfg(home, "waybar", "config")))
    css = read(cfg(home, "waybar", "style.css"))
    eq("bar-top-edge", ("top", 0, 44), (config["position"], config["margin-top"], config["height"]))
    eq("bar-top-start-and-end", (5, 8), (len(config["modules-left"]), len(config["modules-right"])))
    has("bar-top-line-on-the-desktop-side", css, r"^window#waybar \{ background: rgba\(19, 29, 45, 1\); border-bottom: 1px solid #2c3b55; \}$")
    has("bar-top-mark-at-the-top", css, r"box-shadow: inset 0 3px 0 #6cc4ff; \}$")
    # the distance from the edge is for the strip: a bar touches the edge whatever it says
    setup(home, "set", "rail.position", "bottom", "rail.gap", "30")
    config = json.load(open(cfg(home, "waybar", "config")))
    eq("bar-ignores-the-distance", 0, config["margin-bottom"])
    # the strength of the background, the line, the size of the buttons
    setup(home, "set", "rail.opacity", "0.8", "rail.border.width", "0", "rail.button", "40", "rail.spacing", "6", "rail.gap", "6")
    config = json.load(open(cfg(home, "waybar", "config")))
    css = read(cfg(home, "waybar", "style.css"))
    eq("bar-height-follows-the-buttons", 40 + 2 * 6, config["height"])
    has("bar-opacity-and-no-line", css, r"^window#waybar \{ background: rgba\(19, 29, 45, 0\.8\); border-top: none; \}$")
    setup(home, "reset", "all")
    # what is at the start and what is at the end follows the order of the list: what leads it, the launcher and the
    # programs and the open windows, stands at the start; from the first other thing on, everything is at the end
    for items, start, end in (("orb,taskbar", ["custom/orb", "wlr/taskbar"], []),
                              ("files,network,orb", ["custom/files"], ["network", "custom/orb"]),
                              ("clock,orb,taskbar", [], ["clock#hour", "clock#minute", "custom/orb", "wlr/taskbar"]),
                              ("network,sound", [], ["network", "pulseaudio"]),
                              ("orb,web,taskbar,sound,clock", ["custom/orb", "custom/web", "wlr/taskbar"], ["pulseaudio", "clock#hour", "clock#minute"]),
                              ("", [], [])):
        setup(home, "set", "rail.items", items)
        config = json.load(open(cfg(home, "waybar", "config")))
        eq("bar-items-%s-start" % (items.replace(",", "-") or "none"), start, config["modules-left"])
        eq("bar-items-%s-end" % (items.replace(",", "-") or "none"), end, config["modules-right"])
        eq("bar-items-%s-middle" % (items.replace(",", "-") or "none"), [], config["modules-center"])
    setup(home, "reset", "all")
    # the clock, in every design, along the bottom: still in the bar, at its end
    for design in ("stacked", "line", "card", "round"):
        setup(home, "set", "clock.layout", design)
        config = json.load(open(cfg(home, "waybar", "config")))
        parts = [n for n in config["modules-right"] if n.startswith(("clock", "image"))]
        ok("bar-clock-%s-is-at-the-end" % design, len(parts) >= 1 and config["modules-right"][-len(parts):] == parts, config["modules-right"])
        ok("bar-clock-%s-is-not-at-the-start" % design, not any(n.startswith(("clock", "image")) for n in config["modules-left"]), config["modules-left"])
    setup(home, "reset", "all")
    # a strip beside the screen: one capsule in the middle, the distance kept, the window clear
    for pos in ("left", "right"):
        setup(home, "set", "rail.position", pos, "rail.gap", "10")
        config = json.load(open(cfg(home, "waybar", "config")))
        css = read(cfg(home, "waybar", "style.css"))
        eq("strip-%s-edge" % pos, (pos, 10, 44), (config["position"], config["margin-" + pos], config["width"]))
        eq("strip-%s-start-and-end-are-empty" % pos, ([], []), (config["modules-left"], config["modules-right"]))
        eq("strip-%s-holds-everything-in-the-middle" % pos, 13, len(config["modules-center"]))
        has("strip-%s-window-is-clear" % pos, css, r"^window#waybar \{ background: transparent; \}$")
        has("strip-%s-capsule" % pos, css, r"^\.modules-center \{\n  background: rgba\(19, 29, 45, 1\);\n  border: 1px solid #2c3b55;\n  border-radius: 22px;\n  padding: 6px 0;\n\}$")
        lacks("strip-%s-has-no-bar-groups" % pos, css, r"^\.modules-left, \.modules-right")
    setup(home, "reset", "all")
    # a position that was chosen stays chosen: look.conf says where it is, and the bar does not move it
    home2 = fresh_home("bar-chosen")
    write(os.path.join(home2, ".config", "personal-os", "look.conf"), "preset=dawn\nrail.position=left\n")
    setup(home2, "apply")
    config = json.load(open(cfg(home2, "waybar", "config")))
    eq("chosen-left-stays-left", ("left", 6), (config["position"], config["margin-left"]))
    ok("chosen-left-stays-a-strip", len(config["modules-center"]) == 13 and config["modules-left"] == [] and config["modules-right"] == [], config["modules-center"])
    # your own additions to the rail's settings still reach a bar
    home3 = fresh_home("bar-hook")
    setup(home3, "apply")
    write(os.path.join(home3, ".config", "personal-os", "custom", "rail.json"), '{"height": 52, "network": {"interval": 3}}\n')
    setup(home3, "apply")
    config = json.load(open(cfg(home3, "waybar", "config")))
    eq("bar-own-additions-are-merged", (52, 3), (config["height"], config["network"]["interval"]))


def clock_tests():
    home = fresh_home("clock")
    setup(home, "apply")
    setup(home, "set", "rail.position", "left")     # these checks are about a strip beside the screen (a bar has its own: bar_tests)
    config = json.load(open(cfg(home, "waybar", "config")))
    eq("clock-original", ["clock#hour", "clock#minute"], [m for m in things(config) if m.startswith("clock")])
    eq("clock-original-hour-format", "{:%H}", config["clock#hour"]["format"])
    eq("clock-original-minute-format", "{:%M}", config["clock#minute"]["format"])
    # the colour of each part, the first thing asked for
    css = read(cfg(home, "waybar", "style.css"))
    has("clock-hour-original-colour", css, r"^#clock\.hour \{ color: #eef3fa;")
    has("clock-minute-original-colour", css, r"^#clock\.minute \{ color: #f2d48a;")
    clear_calls()
    eq("clock-colour-exit", 0, run(home, "set", "clock.hour.color", "#FF0000", "clock.minute.color", "#00ff00")[0])
    css = read(cfg(home, "waybar", "style.css"))
    has("clock-hour-colour", css, r"^#clock\.hour \{ color: #ff0000;")
    has("clock-minute-colour", css, r"^#clock\.minute \{ color: #00ff00;")
    has("clock-colour-reaches-the-open-rail", calls(), r"^pkill -u [0-9]+ -USR2 -x waybar$")
    eq("clock-other-colours-stay", True, "#95a5bf" in css)
    # the other colours of the clock
    setup(home, "set", "clock.hours", "12", "clock.seconds", "yes", "clock.date", "yes", "clock.second.color", "#0000ff",
        "clock.ampm.color", "#ff00ff", "clock.date.color", "#00ffff")
    config = json.load(open(cfg(home, "waybar", "config")))
    eq("clock-all-parts", ["clock#hour", "clock#minute", "clock#ampm", "clock#second", "clock#date"],
       [m for m in things(config) if m.startswith("clock")])
    eq("clock-twelve-hours", "{:%I}", config["clock#hour"]["format"])
    eq("clock-am-pm", "{:%p}", config["clock#ampm"]["format"])
    eq("clock-seconds-every-second", (1, "{:%S}"), (config["clock#second"]["interval"], config["clock#second"]["format"]))
    eq("clock-date-format", "{:%d %b}", config["clock#date"]["format"])
    css = read(cfg(home, "waybar", "style.css"))
    for part, colour in (("second", "#0000ff"), ("ampm", "#ff00ff"), ("date", "#00ffff")):
        has("clock-%s-colour" % part, css, r"^#clock\.%s \{ color: %s;" % (part, colour))
    # the space after the last part only, and none after the others
    has("clock-gap-only-after-the-last", css, r"^#clock\.date \{ color: #00ffff; font-size: \d+px; margin-bottom: 2px; \}$")
    lacks("clock-no-gap-after-the-others", css, r"^#clock\.(hour|minute|ampm|second) \{[^}]*margin-bottom: 2px")
    # the typeface, the size, the weight
    setup(home, "set", "clock.font", "Noto Serif", "clock.size", "20")
    css = read(cfg(home, "waybar", "style.css"))
    has("clock-typeface-and-size", css, r'^#clock \{ font-family: "Noto Serif", "Inter", "Noto Sans", sans-serif; font-size: 20px;')
    has("clock-small-parts-are-smaller", css, r"^#clock\.second \{ color: #0000ff; font-size: 16px;")
    # one line instead of a stack
    setup(home, "reset", "clock")
    setup(home, "set", "clock.layout", "line", "clock.hours", "12", "clock.seconds", "yes", "clock.hour.color", "#ff0000", "clock.minute.color", "#00ff00",
        "clock.second.color", "#0000ff", "clock.ampm.color", "#ff00ff")
    config = json.load(open(cfg(home, "waybar", "config")))
    # at the side of the screen the rail is as thin as its buttons: the hour and the minutes share the line, the seconds
    # and AM or PM stay under it, as small as in the other designs
    eq("clock-line-at-the-side", ["clock#hour", "clock#ampm", "clock#second"], [m for m in things(config) if m.startswith("clock")])
    eq("clock-line-text", "<span color='#ff0000'>{0:%I}</span><span color='#ff0000'>:</span><span color='#00ff00'>{0:%M}</span>",
       config["clock#hour"]["format"])
    eq("clock-line-the-small-ones-under-it", ("{:%p}", "{:%S}", 1), (config["clock#ampm"]["format"], config["clock#second"]["format"],
                                                                      config["clock#second"]["interval"]))
    # along the top or the bottom everything is in the one line, and the line ticks every second
    setup(home, "set", "rail.position", "bottom")
    config = json.load(open(cfg(home, "waybar", "config")))
    eq("clock-line-one-module", ["clock#hour"], [m for m in things(config) if m.startswith("clock")])
    eq("clock-line-text-all-in-a-row", "<span color='#ff0000'>{0:%I}</span><span color='#ff0000'>:</span><span color='#00ff00'>{0:%M}</span>"
       "<span color='#0000ff'>:{0:%S}</span><span color='#ff00ff'> {0:%p}</span>", config["clock#hour"]["format"])
    eq("clock-line-ticks-every-second", 1, config["clock#hour"]["interval"])
    # a format with several fields that count 0, 1, 2 would ask the rail for things that are not there (and the clock
    # would stay empty): every field of every clock names the one thing the rail hands over
    for name in ("clock#hour", "clock#ampm", "clock#second", "clock#date"):
        for form in (config.get(name) or {}).get("format", ""), (config.get(name) or {}).get("tooltip-format", ""):
            fields = re.findall(r"\{[^{}]*\}", form)
            ok("clock-fields-ask-for-no-more-than-one-thing %s" % name, len(fields) <= 1 or all(f.startswith("{0:") for f in fields), form)
    setup(home, "set", "rail.position", "left")
    # what the pointer shows
    setup(home, "reset", "clock")
    eq("clock-tooltip-original", "{:%A, %d %B %Y}", json.load(open(cfg(home, "waybar", "config")))["clock#hour"]["tooltip-format"])
    setup(home, "set", "clock.tooltip", "%d/%m/%Y")
    eq("clock-tooltip-own", "{:%d/%m/%Y}", json.load(open(cfg(home, "waybar", "config")))["clock#minute"]["tooltip-format"])
    eq("clock-format-with-a-quote-is-refused", 2, run(home, "set", "clock.date.format", "%d'")[0])
    # the colour the clock has by following another setting
    setup(home, "reset", "all")
    setup(home, "set", "rail.position", "left")
    setup(home, "set", "color.text", "#abcdef")
    has("clock-hour-follows-the-text-colour", read(cfg(home, "waybar", "style.css")), r"^#clock\.hour \{ color: #abcdef;")
    setup(home, "set", "color.gold", "#123456")
    has("clock-minute-follows-the-second-colour", read(cfg(home, "waybar", "style.css")), r"^#clock\.minute \{ color: #123456;")
    lacks("clock-minute-does-not-follow-the-accent", read(cfg(home, "waybar", "style.css")), r"^#clock\.minute \{ color: #6cc4ff;")


def clock_design_tests():
    home = fresh_home("clock-designs")
    setup(home, "apply")
    setup(home, "set", "rail.position", "left")        # these checks are about a strip beside the screen; the bar comes after them
    layout = lambda: json.load(open(cfg(home, "waybar", "config")))
    css_of = lambda: read(cfg(home, "waybar", "style.css"))
    run_settings = "personal-os-run personal-os-settings clock"
    # the designs there are, and nothing else
    eq("clock-designs", ["stacked", "line", "card", "round"], [k["choices"] for k in json.loads(run(home, "list", "--json")[1])["keys"]
                                                                if k["name"] == "clock.layout"][0])
    eq("clock-design-nonsense-is-refused", 2, run(home, "set", "clock.layout", "square")[0])
    setup(home, "set", "clock.layout", "Round")
    eq("clock-design-capitals-are-made-small", "round", run(home, "get", "clock.layout")[1].strip())
    setup(home, "reset", "clock.layout")
    eq("clock-card-colour-nonsense-is-refused", 2, run(home, "set", "clock.card.color", "blue")[0])
    eq("clock-face-colour-nonsense-is-refused", 2, run(home, "set", "clock.face.color", "#12345")[0])
    # the original design has no card and no picture of a watch
    lacks("clock-original-has-no-card", css_of(), r"^#clock\.(hour|minute) \{[^}]*background")
    ok("clock-original-has-no-watch", "image#face" not in layout() and "image#face" not in things(layout()))
    # a click on any part of the clock opens its page of Settings (every design, every part)
    for design in ("stacked", "line", "card", "round"):
        setup(home, "set", "clock.layout", design, "clock.hours", "12", "clock.seconds", "yes", "clock.date", "yes")
        config = layout()
        parts = [n for n in things(config) if n.startswith(("clock", "image"))]
        ok("clock-%s-has-parts" % design, len(parts) >= 2, parts)
        ok("clock-%s-click-opens-the-page" % design, all(config[n].get("on-click") == run_settings for n in parts),
           [(n, config[n].get("on-click")) for n in parts])
    # the cards: the same two parts as the digits, each on a card of the card colour, with room between and no dividing line
    setup(home, "reset", "clock")
    setup(home, "set", "clock.layout", "card", "clock.card.color", "#102030")
    config, css = layout(), css_of()
    eq("clock-card-parts", ["clock#hour", "clock#minute"], [m for m in things(config) if m.startswith(("clock", "image"))])
    has("clock-card-hour", css, r"^#clock\.hour \{ color: #eef3fa; margin-top: \d+px;\s+background: #102030; border-radius: 10px 10px 0 0; min-width: \d+px;")
    has("clock-card-minute", css, r"^#clock\.minute \{ color: #f2d48a;[^}]*background: #102030; border-radius: 0 0 10px 10px;")
    lacks("clock-card-has-no-dividing-line", css, r"^#clock\.hour \{[^}]*border-top")
    # ... and along the bottom they sit side by side, the hour card rounded on the left
    setup(home, "set", "rail.position", "bottom")
    css = css_of()
    has("clock-card-side-by-side-hour", css, r"^#clock\.hour \{[^}]*background: #102030; border-radius: 10px 0 0 10px;")
    has("clock-card-side-by-side-minute", css, r"^#clock\.minute \{[^}]*background: #102030; border-radius: 0 10px 10px 0;")
    setup(home, "set", "rail.position", "left")
    # the card follows the corners of the look, but never rounder than its height allows
    setup(home, "set", "shape.radius", "30")
    has("clock-card-corners-are-limited", css_of(), r"^#clock\.hour \{[^}]*border-radius: 14px 14px 0 0;")
    setup(home, "reset", "shape.radius")
    # back to the digits: nothing of the card is left in the style (what the rail drew before must not stay)
    setup(home, "set", "clock.layout", "stacked")
    lacks("clock-back-to-digits-leaves-no-card", css_of(), r"^#clock\.(hour|minute) \{[^}]*background")
    # the watch: one picture, made by the program that draws it, in the colours of the clock
    setup(home, "reset", "clock")
    setup(home, "set", "clock.layout", "round", "clock.card.color", "#102030", "clock.face.color", "#405060", "clock.second.color", "#708090")
    config, css = layout(), css_of()
    eq("clock-round-is-one-picture", ["image#face"], [m for m in things(config) if m.startswith(("clock", "image"))])
    face = config["image#face"]
    # the image test counts the watch in the rail's file the way a person with a shell would: the file names it in the list of
    # things and defines it once more, so "image#face" stands on two lines, and on one of them with a colon after it
    text = read(cfg(home, "waybar", "config")) or ""
    eq("clock-round-is-named-on-two-lines", 2, sum(1 for line in text.splitlines() if "image#face" in line))
    eq("clock-round-is-defined-on-one-line", 1, sum(1 for line in text.splitlines() if '"image#face":' in line))
    eq("clock-round-exec", "'personal-os-clockface' 'face' '--size' '31' '--fill' '#102030' '--ring' '#405060' '--hour' '#eef3fa' "
       "'--minute' '#f2d48a' '--second' '#708090' '--seconds' 'no' '--tip' '%A, %d %B %Y'", face["exec"])
    eq("clock-round-size", (31, 5, True), (face["size"], face["interval"], face["tooltip"]))
    has("clock-round-has-its-style", css, r"^#image\.face \{ margin: 0; padding: 0; margin-top: \d+px; padding-top: \d+px; border-top: 1px solid #[0-9a-f]{6};")
    # with the seconds the hand moves: the picture is made every second, with the thin hand
    setup(home, "set", "clock.seconds", "yes")
    face = layout()["image#face"]
    eq("clock-round-seconds", (1, True), (face["interval"], "'--seconds' 'yes'" in face["exec"]))
    # the size follows the digits (the watch is about twice as big), and never wider than the buttons
    setup(home, "set", "clock.size", "10")
    ok("clock-round-smaller", "'--size' '22'" in layout()["image#face"]["exec"], layout()["image#face"]["exec"])
    setup(home, "set", "clock.size", "40")
    button = run(home, "get", "rail.button")[1].strip()
    ok("clock-round-never-wider-than-a-button", "'--size' '%s'" % button in layout()["image#face"]["exec"], (button, layout()["image#face"]["exec"]))
    setup(home, "reset", "clock.size")
    # no tooltips: the watch says nothing when the pointer rests on it, and is not asked for the words
    setup(home, "set", "rail.tooltips", "no")
    face = layout()["image#face"]
    ok("clock-round-without-tooltips", face["tooltip"] is False and "--tip" not in face["exec"], face)
    setup(home, "set", "rail.tooltips", "yes")
    # the date stays under the watch, in its own part
    setup(home, "set", "clock.date", "yes")
    eq("clock-round-date-under-it", ["image#face", "clock#date"], [m for m in things(layout()) if m.startswith(("clock", "image"))])
    # a tooltip is one word to the shell: nothing in it can leave it (the program is started by the rail through the shell)
    for hostile in ("$(touch /tmp/x)", "`id`", "a;b", "a b|c", "x\\y", "x'y", 'x"y', "x<y", "x>y", "x&y", "x{y}"):
        rc = run(home, "set", "clock.tooltip", hostile)[0]
        if rc == 0:
            exec_line = layout()["image#face"]["exec"]
            ok("clock-hostile-tooltip-stays-one-word %r" % hostile, "'--tip' '%s'" % hostile in exec_line and "'" not in hostile, exec_line)
            setup(home, "reset", "clock.tooltip")
    # the typeface cannot get out of the style either
    eq("clock-font-with-a-brace-is-refused", 2, run(home, "set", "clock.font", "x}{")[0])
    # reset the whole part: the digits again
    setup(home, "reset", "clock")
    eq("clock-reset-gives-the-digits-back", "stacked", run(home, "get", "clock.layout")[1].strip())


def rail_restart_tests():
    home = fresh_home("restart")
    setup(home, "apply")
    clear_calls()
    # in a desktop: the rail goes, and when it is gone a new one starts (the old one must not be signalled to read again)
    setup(home, "set", "clock.layout", "round", session=True)
    text = calls()
    has("restart-stops-the-rail", text, r"^pkill -u [0-9]+ -x waybar$")
    has("restart-waits-until-it-is-gone", text, r"^pkill -u [0-9]+ -0 -x waybar$")
    has("restart-starts-a-new-rail", text, r"^waybar $")
    lacks("restart-does-not-signal-the-old-rail", text, r"-USR2")
    order = [m.group(0) for m in re.finditer(r"^(pkill -u [0-9]+ -x waybar|pkill -u [0-9]+ -0 -x waybar|waybar )$", text, re.M)]
    eq("restart-order", ["pkill", "pkill", "waybar"], [line.split()[0] for line in order])
    ok("restart-stops-first", order and order[0].endswith("-x waybar") and " -0 " not in order[0], order)
    # a change that does not touch the rail does not restart it
    clear_calls()
    setup(home, "set", "launcher.width", "60", session=True)
    lacks("restart-only-when-the-rail-changed", calls(), r"waybar")
    # no rail running: nothing is started (the look tool does not open a rail that was not there)
    clear_calls()
    setup(home, "set", "clock.layout", "card", session=True, extra={"FAKE_NO_RAIL": "1"})
    lacks("restart-no-rail-no-new-rail", calls(), r"^waybar $")
    lacks("restart-no-rail-no-signal", calls(), r"-USR2")
    # a programme run from a console (no desktop): the rail is only told to read its files again
    clear_calls()
    setup(home, "set", "clock.layout", "line")
    has("no-desktop-the-rail-is-told-to-read-again", calls(), r"^pkill -u [0-9]+ -USR2 -x waybar$")
    lacks("no-desktop-no-new-rail", calls(), r"^waybar $")


def program_tests():
    home = fresh_home("programs")
    setup(home, "apply")
    # the programs' own settings
    setup(home, "set", "gtk.font", "Noto Sans", "gtk.font.size", "12", "gtk.dark", "no", "gtk.cursor", "Bibata-Modern", "gtk.cursor.size", "32")
    ini = read(cfg(home, "gtk-3.0", "settings.ini"))
    has("gtk-font", ini, r"^gtk-font-name = Noto Sans 12$")
    has("gtk-light", ini, r"^gtk-application-prefer-dark-theme = false$")
    has("gtk-cursor", ini, r"^gtk-cursor-theme-name = Bibata-Modern$")
    has("gtk-cursor-size", ini, r"^gtk-cursor-theme-size = 32$")
    eq("gtk-4-the-same", ini, read(cfg(home, "gtk-4.0", "settings.ini")))
    # the window buttons of programs that draw their own title bar (the web browser) follow the ones of the windows
    has("gtk-buttons-follow-the-windows", ini, r"^gtk-decoration-layout = menu:minimize,maximize,close$")
    setup(home, "set", "window.buttons", "icon:shade,iconify,max,desk,close")
    has("gtk-buttons-without-shade-and-desk", read(cfg(home, "gtk-3.0", "settings.ini")), r"^gtk-decoration-layout = icon:minimize,maximize,close$")
    setup(home, "set", "window.buttons", ":close")
    has("gtk-buttons-only-close", read(cfg(home, "gtk-3.0", "settings.ini")), r"^gtk-decoration-layout = :close$")
    setup(home, "set", "window.buttons", "menu,iconify,max,close")
    has("gtk-buttons-all-on-the-left", read(cfg(home, "gtk-3.0", "settings.ini")), r"^gtk-decoration-layout = menu,minimize,maximize,close:$")
    setup(home, "reset", "window.buttons")
    ok("gtk-scroll-bars-are-always-shown", "gtk-overlay-scrolling = false" in ini)
    setup(home, "reset", "all")
    # The same values are put in the settings store: on this desktop the toolkit's programs and the web browser read
    # their window buttons, typeface, icon set and pointer from there when the system has the schemas for it, and then
    # do not look at the settings.ini files (without this the browser's title bar had only the close button). The store
    # of the test is a file that takes a line for each value, the way the tool puts them.
    store_file = os.path.join(TMP, "settings-store")
    for stale in (store_file,):
        if os.path.exists(stale):
            os.unlink(stale)
    via = {"extra": {"PERSONAL_OS_LOOK_STORE": store_file}}

    def in_store():
        found = {}
        for line in (read(store_file) or "").splitlines():
            schema, key, value = line.split(" ", 2)
            found[(schema, key)] = value
        return found

    interface, wm = "org.gnome.desktop.interface", "org.gnome.desktop.wm.preferences"
    setup(home, "apply", **via)
    got = in_store()
    eq("store-buttons-as-the-original-look", got.get((wm, "button-layout")), json.dumps("appmenu:minimize,maximize,close"))
    eq("store-font-as-the-original-look", got.get((interface, "font-name")), json.dumps("Inter Variable 10.5"))
    eq("store-icons-as-the-original-look", got.get((interface, "icon-theme")), json.dumps("Adwaita"))
    eq("store-dark-as-the-original-look", got.get((interface, "color-scheme")), json.dumps("prefer-dark"))
    eq("store-pointer-as-the-original-look", got.get((interface, "cursor-theme")), json.dumps("PersonalOS"))
    eq("store-pointer-size-is-the-systems-own", got.get((interface, "cursor-size")), "default")
    setup(home, "set", "gtk.font", "Noto Sans", "gtk.font.size", "12", "gtk.dark", "no", "gtk.cursor", "Bibata-Modern",
          "gtk.cursor.size", "32", **via)
    got = in_store()
    eq("store-font-is-what-look-says", got.get((interface, "font-name")), json.dumps("Noto Sans 12"))
    eq("store-light-is-what-look-says", got.get((interface, "color-scheme")), json.dumps("default"))
    eq("store-pointer-is-what-look-says", got.get((interface, "cursor-theme")), json.dumps("Bibata-Modern"))
    eq("store-pointer-size-is-what-look-says", got.get((interface, "cursor-size")), "32")
    setup(home, "set", "gtk.cursor", "", "gtk.cursor.size", "0", **via)
    got = in_store()
    eq("store-no-pointer-is-the-systems-own", got.get((interface, "cursor-theme")), "default")
    eq("store-no-pointer-size-is-the-systems-own", got.get((interface, "cursor-size")), "default")
    # the toolkit turns the store's "appmenu" into its "menu" and the store's "menu" into its "icon", so the store is
    # told the layout the other way round; the buttons themselves are the ones of gtk-decoration-layout
    for asked, wanted in (("icon:shade,iconify,max,desk,close", "menu:minimize,maximize,close"), (":close", ":close"),
                          ("menu,iconify,max,close", "appmenu,minimize,maximize,close:"),
                          ("iconify,max,close:menu", "minimize,maximize,close:appmenu")):
        setup(home, "set", "window.buttons", asked, **via)
        eq("store-buttons-%s" % asked.replace(":", "-").replace(",", "-"), in_store().get((wm, "button-layout")), json.dumps(wanted))
    setup(home, "reset", "all", **via)
    eq("store-buttons-back-to-the-original", in_store().get((wm, "button-layout")), json.dumps("appmenu:minimize,maximize,close"))
    # no session and no administrator's rights over the store: nothing is started, nothing breaks
    rc, _out, err = run(home, "apply")
    ok("store-without-a-session-says-nothing", rc == 0 and not err.strip(), err.strip())
    # the terminal
    setup(home, "set", "terminal.bg", "#000000", "terminal.opacity", "0.9", "terminal.size", "14", "terminal.title", "My terminal")
    foot = read(cfg(home, "foot", "foot.ini"))
    has("terminal-background", foot, r"^background=000000$")
    has("terminal-opacity", foot, r"^alpha=0\.9$")
    has("terminal-title", foot, r"^title=My terminal$")
    has("terminal-size", foot, r"^font=monospace:size=14$")
    setup(home, "reset", "terminal")
    lacks("terminal-original-has-no-alpha-line", read(cfg(home, "foot", "foot.ini")), r"^alpha=")
    # the launcher
    setup(home, "set", "launcher.width", "50", "launcher.lines", "12", "launcher.opacity", "0.8", "launcher.font", "Noto Sans", "launcher.size", "15")
    fuzzel = read(cfg(home, "fuzzel", "fuzzel.ini"))
    has("launcher-width", fuzzel, r"^width=50$")
    has("launcher-lines", fuzzel, r"^lines=12$")
    has("launcher-opacity", fuzzel, r"^background=[0-9a-f]{6}cc$")
    has("launcher-font", fuzzel, r"^font=Noto Sans:size=15$")
    setup(home, "reset", "launcher")
    # the launcher as it comes (the Start menu): small, at the bottom of the screen, beside the rail, an entry measured in pixels
    fuzzel = read(cfg(home, "fuzzel", "fuzzel.ini"))
    has("launcher-original-place", fuzzel, r"^anchor=bottom-left$")
    has("launcher-original-distance-x", fuzzel, r"^x-margin=6$")
    has("launcher-original-distance-y", fuzzel, r"^y-margin=6$")
    has("launcher-original-entry-height-is-in-pixels", fuzzel, r"^line-height=22px$")
    has("launcher-original-width", fuzzel, r"^width=24$")
    has("launcher-original-lines", fuzzel, r"^lines=6$")
    has("launcher-original-text", fuzzel, r"^font=Inter Variable:size=10$")
    # the text is as big on every screen as the text of the other programs (the launcher's own default sizes it by the screen's dots
    # to the inch, which came out nearly twice as big on a laptop)
    has("launcher-text-is-not-sized-by-the-screens-dpi", fuzzel, r"^dpi-aware=no$")
    ok("launcher-text-is-not-bigger-than-the-programs", float(M.KEYS["launcher.size"].default) <= float(M.KEYS["gtk.font.size"].default), M.KEYS["launcher.size"].default)
    has("launcher-original-pads", fuzzel, r"^horizontal-pad=12$")
    has("launcher-original-corners", fuzzel, r"^radius=12$")
    # about half of what it was (40 letters, 8 entries of 30 points, text of 13 points, pads of 22 and 18 px)
    width, lines, line = (int(M.KEYS[n].default) for n in ("launcher.width", "launcher.lines", "launcher.line"))
    ok("launcher-is-about-half-as-wide-as-before", 40 * 0.55 <= width <= 40 * 0.65, width)
    ok("launcher-entries-take-about-half-the-height-of-before", 8 * 40 * 0.4 <= lines * line <= 8 * 40 * 0.55, lines * line)
    # a place and a distance of your own; the entry stays measured in pixels
    setup(home, "set", "launcher.anchor", "top-right", "launcher.margin", "30", "launcher.line", "40")
    fuzzel = read(cfg(home, "fuzzel", "fuzzel.ini"))
    has("launcher-place-of-your-own", fuzzel, r"^anchor=top-right$")
    has("launcher-distance-of-your-own-x", fuzzel, r"^x-margin=30$")
    has("launcher-distance-of-your-own-y", fuzzel, r"^y-margin=30$")
    has("launcher-entry-height-of-your-own-in-pixels", fuzzel, r"^line-height=40px$")
    setup(home, "set", "launcher.anchor", "center")
    has("launcher-in-the-middle-when-you-ask", read(cfg(home, "fuzzel", "fuzzel.ini")), r"^anchor=center$")
    setup(home, "reset", "launcher")
    has("launcher-back-at-the-bottom-after-a-reset", read(cfg(home, "fuzzel", "fuzzel.ini")), r"^anchor=bottom-left$")
    # the notices
    setup(home, "set", "notices.anchor", "bottom-left", "notices.width", "400", "notices.timeout", "0")
    mako = read(cfg(home, "mako", "config"))
    has("notices-corner", mako, r"^anchor=bottom-left$")
    has("notices-width", mako, r"^width=400$")
    has("notices-never-go-away-by-themselves", mako, r"^default-timeout=0$")
    has("update-notice-also-stays-when-the-setting-is-0", mako, r'(?m)^\[app-name="personal-os-update"\]\ndefault-timeout=0$')
    setup(home, "reset", "notices")
    mako = read(cfg(home, "mako", "config"))
    # the notice about updates: it goes away by itself (a bit later than the others), a click opens Settings AND closes it
    has("update-notice-is-finite", mako, r'(?m)^\[app-name="personal-os-update"\]\ndefault-timeout=20000$')
    has("update-notice-click-closes-and-opens-settings", mako,
        r'(?m)^on-button-left=exec makoctl dismiss -n "\$id" 2>/dev/null \|\| makoctl dismiss; personal-os-run personal-os-settings updates$')
    has("other-notices-use-the-setting", mako, r"(?m)^default-timeout=8000$")
    setup(home, "set", "notices.timeout", "30")
    has("update-notice-follows-a-longer-setting", read(cfg(home, "mako", "config")),
        r'(?m)^\[app-name="personal-os-update"\]\ndefault-timeout=30000$')
    setup(home, "reset", "notices")
    # the lock screen
    setup(home, "reset", "all")
    setup(home, "set", "lock.bg", "#001122", "lock.ring", "#ff00ff") if "lock.ring" in M.KEYS else run(home, "set", "lock.bg", "#001122")
    lock = read(cfg(home, "swaylock", "config"))
    has("lock-colour", lock, r"^color=001122$")
    has("lock-ring-always-there", lock, r"^indicator-idle-visible$")
    setup(home, "set", "lock.picture", "no")
    lock = read(cfg(home, "swaylock", "config"))
    lacks("lock-without-a-picture-has-no-image", lock, r"^image=")
    has("lock-without-a-picture-is-one-colour", lock, r"^scaling=solid_color$")
    # the windows: buttons, frame, title; the theme block in rc.xml is the only part of it that is made
    setup(home, "reset", "all")
    rc_before = read(cfg(home, "labwc", "rc.xml"))
    setup(home, "set", "window.buttons", "icon:iconify,close")
    rc = read(cfg(home, "labwc", "rc.xml"))
    ok("windows-buttons-in-rc-xml", "<layout>icon:iconify,close</layout>" in rc, rc[:400])
    eq("windows-one-theme-block", 1, rc.count("personal-os-look: begin"))
    eq("windows-the-block-is-closed-once", 1, rc.count("personal-os-look: end"))
    try:
        xml.dom.minidom.parseString(rc)
        ok("windows-rc-xml-is-well-formed", True)
    except Exception as why:
        ok("windows-rc-xml-is-well-formed", False, why)
    outside = lambda text: re.sub(r"[ \t]*<!-- personal-os-look: begin.*?<!-- personal-os-look: end -->", "", text, flags=re.S)
    eq("windows-the-rest-of-rc-xml-is-untouched", outside(rc_before), outside(rc))
    clear_calls()
    setup(home, "set", "window.buttons", "menu:iconify,max,close", session=True)
    has("windows-manager-reads-its-files-again", calls(), r"^labwc --reconfigure$")
    # the speed of the mouse and of the touchpad: made into the same block of rc.xml, one number for each kind of device
    setup(home, "reset", "all")
    rc = read(cfg(home, "labwc", "rc.xml"))
    ok("pointer-speed-block-is-in-rc-xml", "<pointerSpeed>" in rc and rc.count("<pointerSpeed>") == 2, rc[:600])
    speeds = lambda text: re.findall(r'<device category="(default|touchpad)">\s*<pointerSpeed>([^<]*)</pointerSpeed>', text)
    eq("pointer-speed-starts-at-what-the-device-suggests", [("default", "0"), ("touchpad", "0")], speeds(rc))
    setup(home, "set", "pointer.mouse.speed", "-0.5")
    rc = read(cfg(home, "labwc", "rc.xml"))
    eq("pointer-speed-of-a-mouse-only", [("default", "-0.5"), ("touchpad", "0")], speeds(rc))
    setup(home, "set", "pointer.touchpad.speed", "0.75", "pointer.mouse.speed", "-1")
    rc = read(cfg(home, "labwc", "rc.xml"))
    eq("pointer-speed-of-both", [("default", "-1"), ("touchpad", "0.75")], speeds(rc))
    try:
        xml.dom.minidom.parseString(rc)
        ok("pointer-speed-rc-xml-is-well-formed", True)
    except Exception as why:
        ok("pointer-speed-rc-xml-is-well-formed", False, why)
    eq("pointer-speed-the-rest-of-rc-xml-is-untouched", outside(rc_before), outside(rc))
    clear_calls()
    setup(home, "set", "pointer.touchpad.speed", "0.25", session=True)
    has("pointer-speed-manager-reads-its-files-again", calls(), r"^labwc --reconfigure$")
    for name, word in (("too-fast", "1.5"), ("too-slow", "-1.01"), ("not-a-number", "fast"), ("nan", "nan"), ("empty", "")):
        rc_, out_, err_ = run(home, "set", "pointer.mouse.speed", word)
        eq("pointer-speed-%s-is-refused" % name, 2, rc_)         # (2 is "what you typed cannot be used")
        eq("pointer-speed-%s-changes-nothing" % name, [("default", "-1"), ("touchpad", "0.25")], speeds(read(cfg(home, "labwc", "rc.xml"))))
    setup(home, "reset", "pointer.mouse.speed", "pointer.touchpad.speed")
    eq("pointer-speed-reset", [("default", "0"), ("touchpad", "0")], speeds(read(cfg(home, "labwc", "rc.xml"))))
    # rc.xml of the person's own, without the marked place: the theme file still changes, and the program says what it cannot do
    other = fresh_home("no-markers")
    write(cfg(other, "labwc", "rc.xml"), "<labwc_config>\n  <theme><name>Mine</name></theme>\n</labwc_config>\n")
    rc, out, err = run(other, "apply")
    eq("no-markers-apply-exit", 0, rc)
    has("no-markers-says-what-cannot-be-done", err, r"has no place marked for the window theme")
    eq("no-markers-rc-xml-untouched", "<labwc_config>\n  <theme><name>Mine</name></theme>\n</labwc_config>\n", read(cfg(other, "labwc", "rc.xml")))
    rc, out, err = run(other, "check")
    eq("no-markers-check-exit", 1, rc)
    has("no-markers-check-says", out, r"has no place marked for the window theme")
    # the style sheets printed for the programs of the system
    rc, out, err = run(home, "css", "settings")
    eq("css-settings-exit", 0, rc)
    ok("css-settings-is-a-sheet", "window#settings" in out and out.count("{") == out.count("}"))
    setup(home, "set", "color.accent", "#123456")
    ok("css-settings-follows-the-look", "#123456" in run(home, "css", "settings")[1])
    tasks = run(home, "css", "tasks")[1]
    ok("css-tasks-has-both-sheets", "window#settings" in tasks and ".front {" in tasks and tasks.count("{") == tasks.count("}"), tasks[:200])


def wallpaper_tests():
    home = fresh_home("wallpaper")
    shows = lambda: dict(line.split("=", 1) for line in run(home, "show")[1].splitlines())
    eq("wallpaper-jpeg-exit", 0, run(home, "wallpaper", MINE_JPG)[0])
    eq("wallpaper-kept", MINE_JPG, shows()["wallpaper"])
    has("wallpaper-in-the-file", conf(home), r"^wallpaper=%s$" % re.escape(MINE_JPG))
    lock = read(cfg(home, "swaylock", "config"))
    has("wallpaper-on-the-lock-screen", lock, r"^image=%s$" % re.escape(MINE_JPG))
    has("wallpaper-lock-ring-stays", lock, r"^indicator-idle-visible$")
    eq("wallpaper-png-exit", 0, run(home, "wallpaper", MINE_PNG)[0])
    eq("wallpaper-png-kept", MINE_PNG, shows()["wallpaper"])
    for label, path in (("not-a-picture", "/etc/passwd"), ("missing", os.path.join(TMP, "not-there.jpg")), ("a-folder", TMP)):
        eq("wallpaper-refuses-" + label, 3, run(home, "wallpaper", path)[0])
        eq("set-wallpaper-refuses-" + label, 3, run(home, "set", "wallpaper", path)[0])
    eq("wallpaper-unchanged-after-refusals", MINE_PNG, shows()["wallpaper"])
    eq("wallpaper-relative-name", 0, run(home, "wallpaper", "mine.jpg", cwd=TMP)[0])
    eq("wallpaper-relative-name-is-kept-whole", MINE_JPG, shows()["wallpaper"])
    # the other choices are kept beside it
    setup(home, "set", "color.accent", "#5fd38d")
    eq("wallpaper-and-accent-side-by-side", (MINE_JPG, "#5fd38d", "bottom"), (shows()["wallpaper"], shows()["accent"], shows()["rail"]))
    eq("wallpaper-default-exit", 0, run(home, "wallpaper", "default")[0])
    eq("wallpaper-default-is-the-shipped-one", DEFAULT_PIC, shows()["wallpaper"])
    lacks("wallpaper-default-leaves-no-line", conf(home), r"^wallpaper=")
    has("wallpaper-default-lock-screen", read(cfg(home, "swaylock", "config")), r"^image=%s$" % re.escape(DEFAULT_PIC))
    # a chosen picture that has gone away: the shipped one, and a word about it, not a black screen
    gone = os.path.join(TMP, "gone-soon.jpg")
    shutil.copy(MINE_JPG, gone)
    setup(home, "wallpaper", gone)
    os.unlink(gone)
    eq("wallpaper-gone-the-shipped-one", DEFAULT_PIC, shows()["wallpaper"])
    rc, out, err = run(home, "check")
    eq("wallpaper-gone-check-exit", 1, rc)
    has("wallpaper-gone-check-says", out, r"the wallpaper picture .*gone-soon\.jpg is not there")
    # the choice is not forgotten: a stick that is plugged in again brings the picture back
    setup(home, "set", "color.accent", "#444444")
    has("wallpaper-gone-is-not-forgotten", conf(home), r"^wallpaper=%s$" % re.escape(gone))
    shutil.copy(MINE_JPG, gone)
    eq("wallpaper-back-again", gone, shows()["wallpaper"])
    os.unlink(gone)
    setup(home, "apply")
    has("wallpaper-gone-lock-screen-has-the-shipped-one", read(cfg(home, "swaylock", "config")), r"^image=%s$" % re.escape(DEFAULT_PIC))
    # in a desktop session the picture is shown at once; without one nothing is started
    other = fresh_home("wallpaper-session")
    clear_calls()
    setup(other, "wallpaper", MINE_JPG)
    lacks("wallpaper-no-session-starts-nothing", calls(), r"swaybg|swayidle")
    setup(other, "wallpaper", "default")
    clear_calls()
    setup(other, "wallpaper", MINE_JPG, session=True)
    ok("wallpaper-session-shows-it", wait_for_call(r"^swaybg -c #0d1522 -i %s -m fill$" % re.escape(MINE_JPG)), calls())
    has("wallpaper-session-puts-the-old-one-away", calls(), r"^pkill -u [0-9]+ -x swaybg$")
    clear_calls()
    setup(other, "set", "wallpaper.mode", "fit", session=True)
    ok("wallpaper-mode-shown-at-once", wait_for_call(r"^swaybg -c #0d1522 -i %s -m fit$" % re.escape(MINE_JPG)), calls())
    clear_calls()
    setup(other, "set", "wallpaper.color", "#112233", session=True)
    ok("wallpaper-colour-shown-at-once", wait_for_call(r"^swaybg -c #112233 -i %s -m fit$" % re.escape(MINE_JPG)), calls())
    clear_calls()
    setup(other, "set", "launcher.width", "44", session=True)
    time.sleep(0.2)
    lacks("wallpaper-other-changes-leave-it-alone", calls(), r"swaybg")
    eq("wallpaper-bad-mode-is-refused", 2, run(other, "set", "wallpaper.mode", "wide")[0])
    eq("wallpaper-bad-colour-is-refused", 2, run(other, "set", "wallpaper.color", "black")[0])


def undo_tests():
    home = fresh_home("undo")
    rc, out, err = run(home, "undo")
    eq("undo-nothing-exit", 1, rc)
    has("undo-nothing-says", err, r"nothing to take back")
    setup(home, "set", "color.accent", "#111111")
    setup(home, "set", "color.accent", "#222222")
    eq("undo-first-exit", 0, run(home, "undo")[0])
    eq("undo-first-takes-back-the-last", "#111111", run(home, "get", "color.accent")[1].strip())
    ok("undo-first-makes-the-files-again", "#111111" in read(cfg(home, "waybar", "style.css")) and "#222222" not in read(cfg(home, "waybar", "style.css")))
    eq("undo-second-exit", 0, run(home, "undo")[0])
    eq("undo-second-goes-back-to-the-original", "#6cc4ff", run(home, "get", "color.accent")[1].strip())
    eq("undo-nothing-left-exit", 1, run(home, "undo")[0])
    # a change that changes nothing is not something to take back
    setup(home, "set", "color.accent", "#333333")
    folder = os.path.join(home, ".local", "state", "personal-os", "look-undo")
    count = len(os.listdir(folder))
    setup(home, "set", "color.accent", "#333333")
    setup(home, "reset", "launcher.width")
    eq("undo-no-copy-for-a-change-that-changes-nothing", count, len(os.listdir(folder)))
    # going back works for the other ways of changing
    setup(home, "preset", "daylight")
    setup(home, "undo")
    eq("undo-a-look-change", ("dawn", "#333333"), (dict(l.split("=", 1) for l in run(home, "show")[1].splitlines())["preset"], run(home, "get", "color.accent")[1].strip()))
    setup(home, "reset", "all")
    setup(home, "undo")
    eq("undo-a-reset", "#333333", run(home, "get", "color.accent")[1].strip())
    setup(home, "wallpaper", MINE_JPG)
    setup(home, "undo")
    eq("undo-a-wallpaper", DEFAULT_PIC, dict(l.split("=", 1) for l in run(home, "show")[1].splitlines())["wallpaper"])
    # thirty steps are kept
    many = fresh_home("undo-many")
    program = engine(many)
    codes = [program.cmd_set(["rail.gap", str(11 + n)]) for n in range(36)]
    eq("undo-many-changes-work", [0] * 36, codes)
    eq("undo-thirty-are-kept", 30, len(os.listdir(os.path.join(many, ".local", "state", "personal-os", "look-undo"))))
    eq("undo-the-last-of-them-goes-back-one-step", 0, run(many, "undo")[0])
    eq("undo-one-step-back", "45", run(many, "get", "rail.gap")[1].strip())


def share_tests():
    home = fresh_home("share")
    setup(home, "set", "color.accent", "#123456", "clock.hour.color", "#ff0000", "font.ui", "Noto Sans", "rail.position", "bottom",
          "text.orb", "Start here", "wallpaper.color", "#101010")
    target = os.path.join(TMP, "shared.theme")
    rc, out, err = run(home, "export", target, "My Test")
    eq("export-exit", 0, rc)
    eq("export-prints-where", target + "\n", out)
    text = read(target)
    has("export-title", text, r"^title=My Test$")
    has("export-accent", text, r"^color\.accent=#123456$")
    has("export-clock-colour", text, r"^clock\.hour\.color=#ff0000$")
    has("export-typeface", text, r"^font\.ui=Noto Sans$")
    lacks("export-no-empty-description", text, r"^description=$")
    lacks("export-holds-no-place-or-word", text, r"^(rail\.position|text\.orb|app\.web|clock\.hours|wallpaper)=")
    has("export-holds-the-colour-behind-the-picture", text, r"^wallpaper\.color=#101010$")
    ok("export-holds-every-part-of-a-look", len([l for l in text.splitlines() if "=" in l and not l.startswith(("title=", "#"))]) ==
       len([k for k in M.KEYS.values() if k.theme]))
    # use it in another account
    other = fresh_home("share-other")
    rc, out, err = run(other, "import", target)
    eq("import-exit", 0, rc)
    eq("import-prints-its-name", "my-test\n", out)
    eq("import-is-kept-as-a-look-of-ones-own", True, os.path.isfile(cfg(other, "personal-os", "themes", "my-test.theme")))
    shows = dict(line.split("=", 1) for line in run(other, "show")[1].splitlines())
    eq("import-is-in-use", "my-test", shows["preset"])
    values = values_of(other)
    eq("import-accent", "#123456", values["color.accent"])
    eq("import-clock-colour", "#ff0000", values["clock.hour.color"])
    eq("import-typeface", "Noto Sans", values["font.ui"])
    eq("import-leaves-the-places-alone", ("bottom", "All programs"), (values["rail.position"], values["text.orb"]))
    ok("import-makes-the-files", "#ff0000" in read(cfg(other, "waybar", "style.css")))
    has("import-listed-as-ones-own", run(other, "preset")[1], r"^\* my-test  My Test  \(yours\)$")
    rc, out, err = run(other, "import", target)
    eq("import-again-another-name", "my-test-2\n", out)
    # what is exported is what is imported
    again = os.path.join(TMP, "shared-again.theme")
    run(other, "export", again, "My Test")
    eq("export-after-import-is-the-same", text, read(again))
    # a file that cannot be used changes nothing
    before_conf, before_themes = conf(other), sorted(os.listdir(cfg(other, "personal-os", "themes")))
    bad = {"unknown-setting": "title=X\nbogus.key=1\n", "not-part-of-a-look": "title=X\nrail.position=top\n",
           "bad-value": "title=X\ncolor.accent=red\n", "nothing-in-it": "title=X\n# only a note\n",
           "a-picture-is-not-part-of-a-look": "title=X\nwallpaper=/etc/passwd\n", "markup-in-a-value": "title=X\nfont.ui=a<b>\n",
           "binary": "title=X\n\x00\x01\x02", "too-big": "title=X\n" + "color.accent=#123456\n" * 8000}
    for label, content in bad.items():
        path = os.path.join(TMP, "bad-%s.theme" % label)
        write(path, content)
        rc, out, err = run(other, "import", path)
        eq("import-refuses-" + label, 2, rc)
        eq("import-refuses-and-changes-nothing-" + label, (before_conf, before_themes), (conf(other), sorted(os.listdir(cfg(other, "personal-os", "themes")))))
    eq("import-refuses-a-missing-file", 2, run(other, "import", os.path.join(TMP, "no-such.theme"))[0])
    eq("import-refuses-a-folder", 2, run(other, "import", TMP)[0])
    # a title that is not plain: the file's name is used; markup in the description is dropped
    odd = os.path.join(TMP, "odd name.theme")
    write(odd, "title=<b>bold</b>\ndescription=a <i>look</i> & more\ncolor.accent=#654321\n")
    rc, out, err = run(other, "import", odd)
    eq("import-odd-title-exit", 0, rc)
    eq("import-odd-title-uses-the-file-name", "odd-name\n", out)
    theme = read(cfg(other, "personal-os", "themes", "odd-name.theme"))
    has("import-odd-title-is-plain", theme, r"^title=odd name$")
    has("import-odd-description-has-no-markup", theme, r"^description=a ilook/i  more$")
    # the shipped looks cannot be hidden or replaced by an import
    clash = os.path.join(TMP, "clash.theme")
    write(clash, "title=Dawn\ncolor.accent=#654321\n")
    eq("import-a-shipped-name-gets-another", "dawn-2\n", run(other, "import", clash)[1])
    eq("preset-dawn-is-still-the-shipped-one", "#6cc4ff", (setup(other, "preset", "dawn"), run(other, "get", "color.accent")[1].strip())[1])
    # a title for the file that is not plain is refused when exporting
    eq("export-bad-title", 2, run(home, "export", os.path.join(TMP, "x.theme"), "<script>")[0])
    eq("export-unwritable-place", 4, run(home, "export", os.path.join(MINE_JPG, "inside", "x.theme"), "Fine")[0])
    rc, out, err = run(home, "export", os.path.join(TMP, "untitled.theme"))
    eq("export-without-a-title", 0, rc)
    has("export-default-title", read(os.path.join(TMP, "untitled.theme")), r"^title=My look$")
    # the relative name is made in the folder the program was started in
    rc, out, err = run(home, "export", "relative.theme", cwd=TMP)
    eq("export-relative-name", os.path.join(TMP, "relative.theme") + "\n", out)


def custom_tests():
    home = fresh_home("custom")
    rc, out, err = run(home, "custom")
    lines = out.splitlines()
    eq("custom-exit", 0, rc)
    eq("custom-folder", cfg(home, "personal-os", "custom"), lines[0])
    eq("custom-files", ["rail.css", "rail.json", "windows.themerc", "gtk.css", "settings.css", "launcher.ini", "notices.conf", "terminal.ini",
                        "lock.conf"], [l.split()[0] for l in lines[1:]])
    ok("custom-all-empty-at-first", all(" empty " in l for l in lines[1:]), lines)
    setup(home, "apply")
    base = read(cfg(home, "waybar", "style.css"))
    rc, out, err = run(home, "custom", "rail.css")
    path = cfg(home, "personal-os", "custom", "rail.css")
    eq("custom-makes-the-file", path + "\n", out)
    has("custom-file-has-a-header", read(path), r"^/\* Personal OS: your own additions to the taskbar's style")
    has("custom-header-only-is-still-empty", run(home, "custom")[1], r"^  rail\.css +empty ")
    setup(home, "apply")
    eq("custom-header-only-changes-nothing", base, read(cfg(home, "waybar", "style.css")))
    # the rail's style: added at the end
    write(path, read(path) + "\n#clock.hour { color: #ff00ff; }\n")
    has("custom-in-use", run(home, "custom")[1], r"^  rail\.css +in use ")
    setup(home, "apply")
    made = read(cfg(home, "waybar", "style.css"))
    eq("custom-css-is-the-last-thing", "#clock.hour { color: #ff00ff; }", made.rstrip().splitlines()[-1])
    eq("custom-css-keeps-what-was-made", base.rstrip(), made[:len(base.rstrip())])
    eq("custom-check-is-quiet", 0, run(home, "check")[0])
    clear_calls()
    setup(home, "set", "color.accent", "#123456")
    ok("custom-css-survives-a-change", read(cfg(home, "waybar", "style.css")).rstrip().endswith("#clock.hour { color: #ff00ff; }"))
    # the rail's settings: merged into the made ones, not replacing them
    setup(home, "custom", "rail.json")
    eq("custom-json-starts-as-nothing", "{}\n", read(cfg(home, "personal-os", "custom", "rail.json")))
    write(cfg(home, "personal-os", "custom", "rail.json"), '{"spacing": 5, "custom/orb": {"tooltip-format": "Mine"}, "reload_style_on_change": true}\n')
    setup(home, "apply")
    config = json.load(open(cfg(home, "waybar", "config")))
    eq("custom-json-adds", (5, True), (config["spacing"], config["reload_style_on_change"]))
    eq("custom-json-merges-into-a-module", ("Mine", "{:%H}"[:0] + " "), (config["custom/orb"]["tooltip-format"], config["custom/orb"]["format"]))
    write(cfg(home, "personal-os", "custom", "rail.json"), "{oops")
    rc, out, err = run(home, "apply")
    eq("custom-json-broken-apply-exit", 0, rc)
    eq("custom-json-broken-leaves-the-made-settings", 0, json.load(open(cfg(home, "waybar", "config")))["spacing"])
    rc, out, err = run(home, "check")
    eq("custom-json-broken-check-exit", 1, rc)
    has("custom-json-broken-check-says", out, r"rail\.json is not valid JSON")
    write(cfg(home, "personal-os", "custom", "rail.json"), "[1, 2]")
    rc, out, err = run(home, "check")
    eq("custom-json-not-an-object-check", 1, rc)
    has("custom-json-not-an-object-check-says", out, r"rail\.json must be one JSON object")
    os.unlink(cfg(home, "personal-os", "custom", "rail.json"))
    # the other files: where each is added
    adds = {"windows.themerc": ("labwc/themerc-override", "window.active.border.color: #ff0000"),
            "launcher.ini": ("fuzzel/fuzzel.ini", "lines=3"), "terminal.ini": ("foot/foot.ini", "[tweak]"),
            "lock.conf": ("swaylock/config", "show-failed-attempts"), "gtk.css": ("gtk-3.0/gtk.css", "button { border-radius: 0; }")}
    for name, (target, line) in adds.items():
        setup(home, "custom", name)
        write(cfg(home, "personal-os", "custom", name), read(cfg(home, "personal-os", "custom", name)) + "\n" + line + "\n")
    setup(home, "apply")
    for name, (target, line) in adds.items():
        eq("custom-%s-is-the-last-line" % name, line, read(cfg(home, target)).rstrip().splitlines()[-1])
    setup(home, "custom", "notices.conf")
    write(cfg(home, "personal-os", "custom", "notices.conf"), "# mine\nmax-visible=3\n")
    setup(home, "apply")
    mako = read(cfg(home, "mako", "config")).splitlines()
    ok("custom-notices-go-before-the-urgent-section", "max-visible=3" in mako and mako.index("max-visible=3") < mako.index("[urgency=critical]"), mako)
    setup(home, "custom", "settings.css")
    write(cfg(home, "personal-os", "custom", "settings.css"), "/* mine */\nwindow#settings { background: #010203; }\n")
    ok("custom-settings-css-is-printed-last", run(home, "css", "settings")[1].rstrip().endswith("window#settings { background: #010203; }"))
    # a file that is too big is left out, and said
    write(cfg(home, "personal-os", "custom", "gtk.css"), "/* big */\n" + "x" * (300 * 1024))
    setup(home, "apply")
    ok("custom-too-big-is-left-out", "xxxxxxxx" not in read(cfg(home, "gtk-3.0", "gtk.css")))
    rc, out, err = run(home, "check")
    eq("custom-too-big-check-exit", 1, rc)
    has("custom-too-big-check-says", out, r"gtk\.css cannot be read \(it must be text, at most 256 KB\)")


def start_tests():
    home = fresh_home("start")
    clear_calls()
    began = time.time()
    rc, out, err = run(home, "start")
    took = time.time() - began
    eq("start-exit", 0, rc)
    ok("start-is-quick", took < 5, "%.1f seconds" % took)
    eq("start-makes-every-file", [], [f for f in MADE if not os.path.exists(cfg(home, f))])
    eq("start-without-a-desktop-starts-nothing", "", calls())
    # in a desktop session, with the original look: the picture, and the lock timer
    clear_calls()
    eq("start-session-exit", 0, run(home, "start", session=True)[0])
    ok("start-shows-the-wallpaper", wait_for_call(r"^swaybg -c #0d1522 -i %s -m fill$" % re.escape(DEFAULT_PIC)), calls())
    ok("start-starts-the-lock-timer", wait_for_call(r"^swayidle -w timeout 300 swaylock -f before-sleep swaylock -f$"), calls())
    # with the program that keeps the screen unlocked while a song or a video plays, the timer calls it (and tells it
    # when somebody is back); the lock before sleep does not wait for anything
    idlebin = os.path.join(TMP, "idlebin")
    os.makedirs(idlebin, exist_ok=True)
    write(os.path.join(idlebin, "personal-os-idle"), "#!/bin/sh\nexit 0\n")
    os.chmod(os.path.join(idlebin, "personal-os-idle"), 0o755)
    with_idle = {"PATH": idlebin + ":" + BIN + ":/usr/bin:/bin"}
    clear_calls()
    run(home, "start", session=True, extra=with_idle)
    ok("start-lock-timer-waits-for-media",
       wait_for_call(r"^swayidle -w timeout 300 personal-os-idle lock resume personal-os-idle resume before-sleep swaylock -f$"), calls())
    has("start-puts-the-old-ones-away", calls(), r"^pkill -u [0-9]+ -x swaybg$")
    lacks("start-the-original-look-needs-no-window-manager-reload", calls(), r"^labwc")
    # a look of one's own: the window manager reads its files again (it was started before they were made)
    setup(home, "set", "color.accent", "#123456")
    clear_calls()
    run(home, "start", session=True)
    has("start-own-look-window-manager-reads-again", calls(), r"^labwc --reconfigure$")
    # the minutes come from the settings
    setup(home, "set", "lock.timeout", "12")
    clear_calls()
    run(home, "start", session=True)
    ok("start-lock-timer-minutes", wait_for_call(r"^swayidle -w timeout 720 swaylock -f before-sleep swaylock -f$"), calls())
    clear_calls()
    run(home, "start", session=True, extra=with_idle)
    ok("start-lock-timer-minutes-with-the-idle-program",
       wait_for_call(r"^swayidle -w timeout 720 personal-os-idle lock resume personal-os-idle resume before-sleep swaylock -f$"), calls())
    setup(home, "set", "lock.timeout", "0")
    clear_calls()
    run(home, "start", session=True)
    ok("start-lock-timer-never", wait_for_call(r"^swayidle -w before-sleep swaylock -f$"), calls())
    clear_calls()
    run(home, "start", session=True, extra=with_idle)
    ok("start-lock-timer-never-with-the-idle-program", wait_for_call(r"^swayidle -w before-sleep swaylock -f$"), calls())
    # the live session has no lock timer: its password is known to everybody, and an installation must not end behind a locked screen
    live = os.path.join(TMP, "cmdline-live")
    write(live, "BOOT_IMAGE=/live/vmlinuz boot=live quiet splash\n")
    clear_calls()
    run(home, "start", session=True, extra={"PERSONAL_OS_CMDLINE": live, **with_idle})
    ok("start-live-still-shows-the-wallpaper", wait_for_call(r"^swaybg "), calls())
    time.sleep(0.2)
    lacks("start-live-has-no-lock-timer", calls(), r"swayidle")
    # the size of the screen that was chosen in Settings is put back first of all; the screen program is asked in every
    # session (it does nothing on a real computer that has no chosen size, and gives a virtual PC's small screen room)
    sizebin = os.path.join(TMP, "sizebin")
    os.makedirs(sizebin, exist_ok=True)
    write(os.path.join(sizebin, "personal-os-screen"), '#!/bin/sh\necho "personal-os-screen $*" >> "%s"\nexit 0\n' % CALLS)
    os.chmod(os.path.join(sizebin, "personal-os-screen"), 0o755)
    with_size = {"PATH": sizebin + ":" + BIN + ":/usr/bin:/bin"}
    clear_calls()
    run(home, "start", session=True, extra=with_size)
    time.sleep(0.3)
    ok("start-with-no-chosen-size-still-asks-the-screen-program", wait_for_call(r"^personal-os-screen start$"), calls())
    write(cfg(home, "personal-os", "screen.conf"), "VGA-1=1280x720\n")
    clear_calls()
    run(home, "start", session=True, extra=with_size)
    ok("start-puts-the-chosen-size-back", wait_for_call(r"^personal-os-screen start$"), calls())
    first = [line for line in calls().splitlines() if line]
    ok("start-puts-the-size-back-before-anything-else", bool(first) and first[0] == "personal-os-screen start", first[:3])
    ok("start-then-follows-the-window-of-a-virtual-pc", wait_for_call(r"^personal-os-screen follow$"), calls())
    order = [line for line in calls().splitlines() if line.startswith("personal-os-screen ")]
    ok("start-follows-after-the-size-is-put-back", order[:2] == ["personal-os-screen start", "personal-os-screen follow"], order[:3])
    clear_calls()
    run(home, "start", extra=with_size)
    time.sleep(0.3)
    lacks("start-without-a-desktop-no-size", calls(), r"personal-os-screen")
    lacks("start-without-a-desktop-no-follow", calls(), r"personal-os-screen follow")
    os.unlink(cfg(home, "personal-os", "screen.conf"))
    # the offer to add Google Chrome is started in the background in a desktop session (the program itself decides
    # whether to ask: it does nothing in the live session, when Chrome is there, after "never", without a network)
    offerbin = os.path.join(TMP, "offerbin")
    os.makedirs(offerbin, exist_ok=True)
    write(os.path.join(offerbin, "personal-os-browser"), '#!/bin/sh\necho "personal-os-browser $*" >> "%s"\nexit 0\n' % CALLS)
    os.chmod(os.path.join(offerbin, "personal-os-browser"), 0o755)
    with_offer = {"PATH": offerbin + ":" + BIN + ":/usr/bin:/bin"}
    clear_calls()
    run(home, "start", session=True, extra=with_offer)
    ok("start-offers-chrome-in-a-session", wait_for_call(r"^personal-os-browser --offer$"), calls())
    clear_calls()
    run(home, "start", extra=with_offer)
    time.sleep(0.3)
    lacks("start-without-a-desktop-no-chrome-offer", calls(), r"personal-os-browser")
    clear_calls()
    run(home, "start", session=True, extra={"PERSONAL_OS_CMDLINE": live, **with_offer})
    time.sleep(0.3)
    lacks("start-live-no-chrome-offer", calls(), r"personal-os-browser")
    clear_calls()
    run(home, "start", session=True)
    time.sleep(0.3)
    lacks("start-without-the-browser-program-no-offer", calls(), r"personal-os-browser")
    # the notices about the charger and the battery are started in the background in a desktop session (the program ends at
    # once on a computer without a battery, and runs once at a time)
    watchbin = os.path.join(TMP, "watchbin")
    os.makedirs(watchbin, exist_ok=True)
    write(os.path.join(watchbin, "personal-os-battery"), '#!/bin/sh\necho "personal-os-battery $*" >> "%s"\nexit 0\n' % CALLS)
    os.chmod(os.path.join(watchbin, "personal-os-battery"), 0o755)
    with_watch = {"PATH": watchbin + ":" + BIN + ":/usr/bin:/bin"}
    clear_calls()
    run(home, "start", session=True, extra=with_watch)
    ok("start-watches-the-battery-in-a-session", wait_for_call(r"^personal-os-battery watch$"), calls())
    clear_calls()
    run(home, "start", extra=with_watch)
    time.sleep(0.3)
    lacks("start-without-a-desktop-no-battery-watch", calls(), r"personal-os-battery")
    clear_calls()
    run(home, "start", session=True)
    time.sleep(0.3)
    lacks("start-without-the-battery-program-no-watch", calls(), r"personal-os-battery")
    # Bluetooth is put back as it was chosen (off until it is switched on in Settings): the program is asked once at the start of
    # a desktop session, in the background, and not in a console or where it is not installed
    blue = os.path.join(TMP, "bluebin")
    os.makedirs(blue, exist_ok=True)
    write(os.path.join(blue, "personal-os-bluetooth"), '#!/bin/sh\necho "personal-os-bluetooth $*" >> "%s"\nexit 0\n' % CALLS)
    os.chmod(os.path.join(blue, "personal-os-bluetooth"), 0o755)
    with_blue = {"PATH": blue + ":" + BIN + ":/usr/bin:/bin"}
    clear_calls()
    run(home, "start", session=True, extra=with_blue)
    ok("start-puts-bluetooth-back-in-a-session", wait_for_call(r"^personal-os-bluetooth restore$"), calls())
    clear_calls()
    run(home, "start", extra=with_blue)
    time.sleep(0.3)
    lacks("start-without-a-desktop-no-bluetooth", calls(), r"personal-os-bluetooth")
    clear_calls()
    run(home, "start", session=True)
    time.sleep(0.3)
    lacks("start-without-the-bluetooth-program-nothing", calls(), r"personal-os-bluetooth")
    # the Start menu of the PC programs that were installed is made again once at the start of a desktop session, in the
    # background, and not in a console or where the program is not installed
    menubin = os.path.join(TMP, "menubin")
    os.makedirs(menubin, exist_ok=True)
    write(os.path.join(menubin, "personal-os-pc-menu"), '#!/bin/sh\necho "personal-os-pc-menu $*" >> "%s"\nexit 0\n' % CALLS)
    os.chmod(os.path.join(menubin, "personal-os-pc-menu"), 0o755)
    write(os.path.join(menubin, "personal-os-pc-warm"), '#!/bin/sh\necho "personal-os-pc-warm $*" >> "%s"\nexit 0\n' % CALLS)
    os.chmod(os.path.join(menubin, "personal-os-pc-warm"), 0o755)
    with_menu = {"PATH": menubin + ":" + BIN + ":/usr/bin:/bin"}
    clear_calls()
    run(home, "start", session=True, extra=with_menu)
    ok("start-makes-the-pc-programs-menu-in-a-session", wait_for_call(r"^personal-os-pc-menu update$"), calls())
    # and the files that PC programs use are read ahead, later and behind everything else (personal-os-pc-warm)
    ok("start-reads-the-pc-programs-files-ahead-in-a-session", wait_for_call(r"^personal-os-pc-warm warm --later$"), calls())
    clear_calls()
    run(home, "start", extra=with_menu)
    time.sleep(0.3)
    lacks("start-without-a-desktop-no-pc-programs-menu", calls(), r"personal-os-pc-menu")
    clear_calls()
    run(home, "start", session=True)
    time.sleep(0.3)
    lacks("start-without-the-menu-program-nothing", calls(), r"personal-os-pc-menu")
    clear_calls()
    run(home, "start", session=True, extra={"PERSONAL_OS_CMDLINE": live, **with_menu})
    ok("start-in-the-live-session-makes-the-menu-too", wait_for_call(r"^personal-os-pc-menu update$"), calls())
    # "Power off" is kept at the top of the Start menu: the program that does it is started once at the start of a desktop session, in
    # the background, with no word (also in the live session and for a home that an older version made), and not in a console or where
    # it is not installed
    orderbin = os.path.join(TMP, "orderbin")
    os.makedirs(orderbin, exist_ok=True)
    write(os.path.join(orderbin, "personal-os-start-order"), '#!/bin/sh\necho "personal-os-start-order $*" >> "%s"\nexit 0\n' % CALLS)
    os.chmod(os.path.join(orderbin, "personal-os-start-order"), 0o755)
    with_order = {"PATH": orderbin + ":" + BIN + ":/usr/bin:/bin"}
    clear_calls()
    run(home, "start", session=True, extra=with_order)
    ok("start-keeps-power-off-first-in-a-session", wait_for_call(r"^personal-os-start-order $"), calls())
    eq("start-keeps-power-off-first-once", 1, len([line for line in calls().splitlines() if line.startswith("personal-os-start-order")]))
    clear_calls()
    run(home, "start", extra=with_order)
    time.sleep(0.3)
    lacks("start-without-a-desktop-no-order", calls(), r"personal-os-start-order")
    clear_calls()
    run(home, "start", session=True)
    time.sleep(0.3)
    lacks("start-without-the-order-program-nothing", calls(), r"personal-os-start-order")
    clear_calls()
    run(home, "start", session=True, extra={"PERSONAL_OS_CMDLINE": live, **with_order})
    ok("start-in-the-live-session-keeps-power-off-first-too", wait_for_call(r"^personal-os-start-order $"), calls())
    # the brightness that was chosen last is put back at the start of a desktop session: the program is started once, in the
    # background, with the one word (also in the live session), and not in a console or where it is not installed
    lightbin = os.path.join(TMP, "lightbin")
    os.makedirs(lightbin, exist_ok=True)
    write(os.path.join(lightbin, "personal-os-brightness"), '#!/bin/sh\necho "personal-os-brightness $*" >> "%s"\nexit 0\n' % CALLS)
    os.chmod(os.path.join(lightbin, "personal-os-brightness"), 0o755)
    with_light = {"PATH": lightbin + ":" + BIN + ":/usr/bin:/bin"}
    clear_calls()
    run(home, "start", session=True, extra=with_light)
    ok("start-puts-the-brightness-back-in-a-session", wait_for_call(r"^personal-os-brightness restore$"), calls())
    eq("start-puts-the-brightness-back-once", 1, len([line for line in calls().splitlines() if line.startswith("personal-os-brightness")]))
    clear_calls()
    run(home, "start", extra=with_light)
    time.sleep(0.3)
    lacks("start-without-a-desktop-no-brightness", calls(), r"personal-os-brightness")
    clear_calls()
    run(home, "start", session=True)
    time.sleep(0.3)
    lacks("start-without-the-brightness-program-nothing", calls(), r"personal-os-brightness")
    clear_calls()
    run(home, "start", session=True, extra={"PERSONAL_OS_CMDLINE": live, **with_light})
    ok("start-in-the-live-session-puts-the-brightness-back-too", wait_for_call(r"^personal-os-brightness restore$"), calls())
    # a wallpaper chosen is the one shown
    setup(home, "reset", "lock.timeout")
    setup(home, "wallpaper", MINE_PNG)
    clear_calls()
    run(home, "start", session=True)
    ok("start-shows-the-chosen-wallpaper", wait_for_call(r"^swaybg -c #0d1522 -i %s -m fill$" % re.escape(MINE_PNG)), calls())
    # problems are said, and the desktop still comes up
    write(cfg(home, "personal-os", "look.conf"), "color.accent=red\nbogus=1\n")
    rc, out, err = run(home, "start")
    eq("start-problems-exit", 0, rc)
    has("start-problems-said-bad-value", err, r"look\.conf line 1: a colour looks like")
    has("start-problems-said-unknown", err, r"look\.conf line 2: 'bogus' is not a setting of this version")
    broken = fresh_home("start-broken")
    write(cfg(broken, "waybar"), "a file where a folder should be\n")
    rc, out, err = run(broken, "start")
    eq("start-cannot-write-still-exit-0", 0, rc)
    has("start-cannot-write-says", err, r"the look could not be set up")


def refresh_tests():
    """the desktop's own files in a home that was made by an older version: the ones that the person never
    changed are replaced by the ones of the new version, the others are left alone"""
    me = engine()
    names = me.DESKTOP_FILES
    eq("refresh-the-files", ("rc.xml", "menu.xml", "autostart", "environment"), tuple(names))
    # the list of shipped versions: well formed, and it holds every file of this tree
    lines = [line for line in (read(os.path.join(SHARE, "skel-stock.list")) or "").splitlines() if line.strip() and not line.startswith("#")]
    ok("refresh-list-is-not-empty", len(lines) >= len(names), len(lines))
    ok("refresh-list-is-well-formed", all(re.fullmatch(r"[0-9a-f]{64}  (rc\.xml|menu\.xml|autostart|environment)", line) for line in lines),
       [line for line in lines if not re.fullmatch(r"[0-9a-f]{64}  (rc\.xml|menu\.xml|autostart|environment)", line)][:3])
    ok("refresh-list-has-no-doubles", len(lines) == len(set(lines)), len(lines) - len(set(lines)))
    listed = me.read_stock_list()
    for name in names:
        text = read(os.path.join(SKEL, "labwc", name))
        ok("refresh-list-has-this-version-of-%s" % name, text is not None and me.stock_hash(name, text) in listed.get(name, ()),
           "run image/update/skel-stock.py after changing %s" % name)
    # what "the same" means: the made part of rc.xml and the installer's entry of the menu do not count
    rc = read(os.path.join(SKEL, "labwc", "rc.xml"))
    other = re.sub(r"(<!-- personal-os-look: begin[^\n]*\n).*?(\n[ \t]*<!-- personal-os-look: end -->)", r"\1<theme><name>x</name></theme>\2", rc, flags=re.S)
    ok("refresh-the-test-changed-the-made-part", other != rc)
    eq("refresh-made-part-does-not-count", me.stock_hash("rc.xml", rc), me.stock_hash("rc.xml", other))
    ok("refresh-the-rest-of-rc-counts", me.stock_hash("rc.xml", rc) != me.stock_hash("rc.xml", rc.replace("W-Return", "W-x")))
    menu = read(os.path.join(SKEL, "labwc", "menu.xml"))
    withit = menu if 'label="Install Personal OS"' in menu else menu.replace("</menu>", '<item label="Install Personal OS"><action name="Execute"><command>x</command></action></item>\n  </menu>')
    eq("refresh-installer-entry-does-not-count", me.stock_hash("menu.xml", menu), me.stock_hash("menu.xml", withit))

    # a fake older version of everything, in a skeleton and a list of its own
    old_rc = rc.replace("W-Return", "W-x")                  # (an older rc.xml)
    old_menu = menu.replace("Reload settings", "Reload the settings")
    old_auto = (read(os.path.join(SKEL, "labwc", "autostart")) or "") + "# old\n"
    old_env = (read(os.path.join(SKEL, "labwc", "environment")) or "") + "OLD=1\n"
    old = {"rc.xml": old_rc, "menu.xml": old_menu, "autostart": old_auto, "environment": old_env}
    skel = os.path.join(TMP, "refresh-skel")
    for name in names:
        write(os.path.join(skel, ".config", "labwc", name), read(os.path.join(SKEL, "labwc", name)))
    stock = os.path.join(TMP, "refresh-stock.list")
    write(stock, "# test list\n" + "".join("%s  %s\n" % (me.stock_hash(n, t), n) for n, t in old.items()))
    extra = {"PERSONAL_OS_SKEL": skel, "PERSONAL_OS_STOCK_LIST": stock}

    def home_with(texts, label):
        home = fresh_home(label)
        for name, text in texts.items():
            write(cfg(home, "labwc", name), text)
        return home

    def mine(home, name):
        return read(cfg(home, "labwc", name))

    # 1. a home of an older version, never touched: every file is replaced, and the desktop is told to read them again
    home = home_with(old, "refresh-old")
    os.chmod(cfg(home, "labwc", "autostart"), 0o755)
    clear_calls()
    rc_, out, err = run(home, "start", session=True, extra=extra)
    eq("refresh-exit", 0, rc_)
    for name in names:
        shipped = read(os.path.join(skel, ".config", "labwc", name))
        if name == "rc.xml":
            eq("refresh-replaces-rc.xml-apart-from-the-made-part", me.stock_text(name, shipped), me.stock_text(name, mine(home, name)))
        else:
            eq("refresh-replaces-%s" % name, shipped, mine(home, name))
        ok("refresh-leaves-no-new-file-for-%s" % name, not os.path.exists(cfg(home, "labwc", name + ".personal-os-new")))
    eq("refresh-keeps-the-mode-of-autostart", 0o755, os.stat(cfg(home, "labwc", "autostart")).st_mode & 0o777)
    eq("refresh-says-nothing", "", err)
    has("refresh-the-desktop-reads-its-files-again", calls(), r"^labwc --reconfigure$")
    # ... and the second start finds nothing to do
    clear_calls()
    run(home, "start", session=True, extra=extra)
    lacks("refresh-twice-reads-nothing-again", calls(), r"^labwc")
    # 2. the person's own look: the made part of rc.xml is made again over the new file
    home = home_with(old, "refresh-look")
    setup(home, "set", "window.radius", "11", extra=extra)
    write(cfg(home, "labwc", "rc.xml"), re.sub(r"(<!-- personal-os-look: begin[^\n]*\n).*?(\n[ \t]*<!-- personal-os-look: end -->)", r"\1<theme><name>mine</name></theme>\2", old_rc, flags=re.S))
    run(home, "start", session=True, extra=extra)
    now = mine(home, "rc.xml")
    ok("refresh-the-new-rc-has-the-new-keys", "W-Return" in now and "W-x" not in now)
    ok("refresh-the-made-part-follows-the-settings", "<cornerRadius>11</cornerRadius>" in now, "the made part:\n" + now[:900])
    ok("refresh-the-made-part-is-not-the-old-one", "<name>mine</name>" not in now)
    # 3. a file with changes of the person is left alone, and the new one is put next to it
    home = home_with(old, "refresh-changed")
    own = old_rc.replace("<keybind key=\"W-d\">", "<keybind key=\"W-q\">")
    ok("refresh-the-test-changed-the-keys", own != old_rc)
    write(cfg(home, "labwc", "rc.xml"), own)
    rc_, out, err = run(home, "start", session=True, extra=extra)
    eq("refresh-changed-exit", 0, rc_)
    eq("refresh-changed-file-is-left-alone", own, mine(home, "rc.xml"))
    eq("refresh-changed-new-one-is-next-to-it", read(os.path.join(skel, ".config", "labwc", "rc.xml")), mine(home, "rc.xml.personal-os-new"))
    has("refresh-changed-says-so", err, r"rc\.xml has changes of yours, so it was left as it is; the one of this version of Personal OS is next to it, as .*rc\.xml\.personal-os-new")
    eq("refresh-the-others-are-replaced-anyway", read(os.path.join(skel, ".config", "labwc", "menu.xml")), mine(home, "menu.xml"))
    # the note is not repeated while the new one is next to it
    rc_, out, err = run(home, "start", session=True, extra=extra)
    eq("refresh-changed-says-it-once", "", err)
    # 4. a file that is the new version already, or older than any that was shipped and changed: nothing
    home = home_with({}, "refresh-new")
    clear_calls()
    rc_, out, err = run(home, "start", session=True, extra=extra)
    eq("refresh-new-home-says-nothing", "", err)
    lacks("refresh-new-home-reads-nothing-again", calls(), r"^labwc")
    ok("refresh-new-home-has-no-new-files", not glob.glob(cfg(home, "labwc", "*.personal-os-new")))
    # 5. a link is not followed, a file that is not there is not made, a file that cannot be read is left alone
    home = home_with(old, "refresh-links")
    target = os.path.join(TMP, "refresh-link-target")
    write(target, old_menu)
    os.unlink(cfg(home, "labwc", "menu.xml"))
    os.symlink(target, cfg(home, "labwc", "menu.xml"))
    os.unlink(cfg(home, "labwc", "environment"))
    run(home, "start", session=True, extra=extra)
    ok("refresh-link-stays-a-link", os.path.islink(cfg(home, "labwc", "menu.xml")))
    eq("refresh-link-target-is-untouched", old_menu, read(target))
    ok("refresh-missing-file-is-not-made", not os.path.exists(cfg(home, "labwc", "environment")))
    eq("refresh-the-rest-is-replaced-anyway", read(os.path.join(skel, ".config", "labwc", "autostart")), mine(home, "autostart"))
    binary = fresh_home("refresh-binary")
    with open(cfg(binary, "labwc", "autostart"), "wb") as handle:
        handle.write(b"\xff\xfe not text")
    rc_, out, err = run(binary, "start", session=True, extra=extra)
    eq("refresh-binary-exit", 0, rc_)
    eq("refresh-binary-is-left-alone", b"\xff\xfe not text", read_bytes(cfg(binary, "labwc", "autostart")))
    # 6. no list, no skeleton: nothing is touched
    home = home_with(old, "refresh-nolist")
    run(home, "start", session=True, extra={"PERSONAL_OS_SKEL": skel, "PERSONAL_OS_STOCK_LIST": os.path.join(TMP, "no-such-list")})
    eq("refresh-without-a-list-menu-stays", old_menu, mine(home, "menu.xml"))
    ok("refresh-without-a-list-nothing-is-put-next-to-it", not glob.glob(cfg(home, "labwc", "*.personal-os-new")))
    home = home_with(old, "refresh-noskel")
    run(home, "start", session=True, extra={"PERSONAL_OS_SKEL": os.path.join(TMP, "no-such-skel"), "PERSONAL_OS_STOCK_LIST": stock})
    eq("refresh-without-a-skeleton-menu-stays", old_menu, mine(home, "menu.xml"))
    ok("refresh-without-a-skeleton-nothing-is-put-next-to-it", not glob.glob(cfg(home, "labwc", "*.personal-os-new")))
    # 7. a list that is damaged is read as far as it goes
    write(stock, "garbage\n" + "%s  %s\n" % (me.stock_hash("menu.xml", old_menu), "menu.xml") + "zz  rc.xml\n" + "%s  other.xml\n" % ("0" * 64))
    home = home_with(old, "refresh-garbage")
    run(home, "start", session=True, extra=extra)
    eq("refresh-garbage-list-still-replaces-the-listed", read(os.path.join(skel, ".config", "labwc", "menu.xml")), mine(home, "menu.xml"))
    eq("refresh-garbage-list-does-not-replace-the-unlisted", old_rc, mine(home, "rc.xml"))


def check_tests():
    home = fresh_home("check")
    rc, out, err = run(home, "check")
    eq("check-original-exit", 0, rc)
    eq("check-original-says", "Nothing wrong with the look.\n", out)
    write(cfg(home, "personal-os", "look.conf"), "color.accent=red\nbogus=1\nrail.button=9999\npreset=nonsense\nclock.hours=12\n")
    rc, out, err = run(home, "check")
    eq("check-problems-exit", 1, rc)
    has("check-problem-colour", out, r"^look\.conf line 1: a colour looks like")
    has("check-problem-unknown", out, r"^look\.conf line 2: 'bogus' is not a setting of this version")
    has("check-problem-range", out, r"^look\.conf line 3: rail\.button must be between 24 and 96")
    has("check-problem-look", out, r"^look\.conf line 4: there is no look called 'nonsense'")
    eq("check-the-good-line-is-used", "12", run(home, "get", "clock.hours")[1].strip())
    # a change on top of a file with problems keeps what is not understood, and drops what cannot be used
    setup(home, "set", "launcher.width", "44")
    saved = conf(home)
    has("check-unknown-line-is-kept", saved, r"^bogus=1$")
    lacks("check-bad-value-is-dropped", saved, r"^(color\.accent=red|rail\.button=9999)$")
    has("check-the-good-choice-is-kept", saved, r"^clock\.hours=12$")


def concurrency_tests():
    home = fresh_home("concurrent")
    setup(home, "apply")
    pairs = [("launcher.width", "41"), ("notices.width", "301"), ("terminal.size", "12"), ("rail.gap", "11"), ("clock.size", "17"),
             ("shape.radius", "9"), ("lock.radius", "65"), ("gtk.scrollbar", "10")]
    codes = []

    def go(name, value):
        codes.append(run(home, "set", name, value)[0])
    threads = [threading.Thread(target=go, args=pair) for pair in pairs]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    eq("concurrent-all-worked", [0] * len(pairs), codes)
    changed = dict(l.split("=", 1) for l in run(home, "list", "--changed")[1].splitlines())
    eq("concurrent-nothing-was-lost", sorted(n for n, _v in pairs), sorted(changed))
    json.loads(read(cfg(home, "waybar", "config")))
    eq("concurrent-files-match-the-settings", [], [f for f in MADE if not os.path.exists(cfg(home, f))])
    again = fresh_home("concurrent-one-by-one")
    for name, value in pairs:
        setup(again, "set", name, value)
    eq("concurrent-same-files-as-one-by-one", [], [f for f in MADE if read(cfg(home, f)) != read(cfg(again, f))])


def render_tests():
    """the files that come with the system are made by the tool from the templates: the same as the original look"""
    shipped = {"etc": "/usr/share/personal-os/wallpaper.jpg"}
    extra = {"PERSONAL_OS_DEFAULT_WALLPAPER": shipped["etc"]}
    rc, out, err = run(TMP, "render", "--check", INC, extra=extra, root_ok=False)
    eq("render-the-shipped-files-are-the-original-look", (0, "", ""), (rc, out, err))
    root = os.path.join(TMP, "render-root")
    wanted = ["usr/share/themes/PersonalOS/labwc/themerc", "etc/xdg/foot/foot.ini", "etc/swaylock/config", "etc/gtk-3.0/settings.ini",
              "etc/gtk-4.0/settings.ini", "usr/share/glib-2.0/schemas/90_personal-os.gschema.override",
              "usr/share/personal-os/settings.css", "usr/share/personal-os/tasks.css",
              "usr/share/personal-os/greeter.css", "etc/skel/.config/labwc/rc.xml"]
    for name in wanted:
        write(os.path.join(root, name), read(os.path.join(INC, name)))
    eq("render-copy-is-the-original-look", 0, run(TMP, "render", "--check", root, extra=extra, root_ok=False)[0])
    original = read(os.path.join(root, "etc/swaylock/config"))
    write(os.path.join(root, "etc/swaylock/config"), original.replace("color=0d1522", "color=000000"))
    rc, out, err = run(TMP, "render", "--check", root, extra=extra, root_ok=False)
    eq("render-check-sees-a-change", (1, "differs from the original look: etc/swaylock/config\n"), (rc, out))
    eq("render-check-changes-nothing", True, "color=000000" in read(os.path.join(root, "etc/swaylock/config")))
    rc, out, err = run(TMP, "render", root, extra=extra, root_ok=False)
    eq("render-makes-it-again", (0, "made etc/swaylock/config\n"), (rc, out))
    eq("render-made-the-original", original, read(os.path.join(root, "etc/swaylock/config")))
    os.unlink(os.path.join(root, "etc/xdg/foot/foot.ini"))
    rc, out, err = run(TMP, "render", "--check", root, extra=extra, root_ok=False)
    eq("render-check-sees-a-missing-file", (1, "differs from the original look: etc/xdg/foot/foot.ini\n"), (rc, out))
    run(TMP, "render", root, extra=extra, root_ok=False)
    eq("render-makes-a-missing-file", read(os.path.join(INC, "etc/xdg/foot/foot.ini")), read(os.path.join(root, "etc/xdg/foot/foot.ini")))
    # the window theme inside rc.xml, between its two marks
    rc_path = os.path.join(root, "etc/skel/.config/labwc/rc.xml")
    original_rc = read(rc_path)
    write(rc_path, original_rc.replace("menu:iconify,max,close", "close"))
    rc, out, err = run(TMP, "render", "--check", root, extra=extra, root_ok=False)
    eq("render-check-sees-the-window-theme", (1, "differs from the original look: etc/skel/.config/labwc/rc.xml\n"), (rc, out))
    run(TMP, "render", root, extra=extra, root_ok=False)
    eq("render-made-the-window-theme", original_rc, read(rc_path))
    write(rc_path, "<labwc_config></labwc_config>\n")
    rc, out, err = run(TMP, "render", "--check", root, extra=extra, root_ok=False)
    eq("render-check-says-when-the-marks-are-gone", 1, rc)
    has("render-check-says-which", out, r"rc\.xml \(it has no place marked for the window theme\)")
    eq("render-needs-a-folder", 2, run(TMP, "render", extra=extra, root_ok=False)[0])
    eq("render-check-needs-a-folder", 2, run(TMP, "render", "--check", extra=extra, root_ok=False)[0])
    # a system built without a login screen has no template for it, and nothing to make
    plain = os.path.join(TMP, "templates-without-login")
    shutil.copytree(TEMPLATES, plain)
    os.unlink(os.path.join(plain, "greeter.css.in"))
    no_login = os.path.join(TMP, "render-root-no-login")
    for name in wanted:
        if not name.endswith("greeter.css"):
            write(os.path.join(no_login, name), read(os.path.join(INC, name)))
    rc, out, err = run(TMP, "render", "--check", no_login, extra=dict(extra, PERSONAL_OS_LOOK_TEMPLATES=plain), root_ok=False)
    eq("render-without-a-login-screen", (0, ""), (rc, out))
    home = fresh_home("no-login-screen")
    state = json.loads(run(home, "list", "--json", extra={"PERSONAL_OS_LOOK_TEMPLATES": plain})[1])
    eq("list-json-says-there-is-no-login-screen", False, state["login_screen"])
    rc, out, err = run(home, "login", "apply", extra={"PERSONAL_OS_LOOK_TEMPLATES": plain, "PERSONAL_OS_LOOK_LOGIN_UID": "65534"})
    eq("login-without-a-login-screen-is-refused", 2, rc)
    has("login-without-a-login-screen-says", err, r"built without a login screen of its own")


def root_tests():
    home = fresh_home("root")
    if os.geteuid() != 0:
        skipped("the administrator's guard (this run is not the administrator)")
        return
    rc, out, err = run(home, "set", "color.accent", "#123456", root_ok=False)
    eq("root-cannot-change-one-persons-look", 2, rc)
    has("root-says-why", err, r"run it as that person")
    eq("root-nothing-was-made", False, os.path.exists(cfg(home, "personal-os", "look.conf")))
    for command in (["show"], ["list"], ["start"], ["apply"], ["undo"]):
        eq("root-refused-" + command[0], 2, run(home, *command, root_ok=False)[0])
    eq("root-may-check-the-shipped-files", 0, run(TMP, "render", "--check", INC, root_ok=False, extra={"PERSONAL_OS_DEFAULT_WALLPAPER": "/usr/share/personal-os/wallpaper.jpg"})[0])


# ==== 6. the login screen (the one part that is made as the administrator) ===============================

def login_account():
    """-> the number of an account that is not the administrator, whose look the login tests may read, or None"""
    if os.geteuid() == 0:
        for name in ("nobody", "daemon", "bin", "sys"):
            try:
                pw = pwd.getpwnam(name)
            except KeyError:
                continue
            if pw.pw_uid != 0:
                return pw.pw_uid
        return None
    try:
        pwd.getpwuid(os.getuid())
    except KeyError:
        return None
    return os.getuid()


def login_run(program, what, uid, home, tamper=None):
    saved = dict(os.environ)
    os.environ["PERSONAL_OS_LOOK_LOGIN_UID"] = str(uid)
    os.environ["PERSONAL_OS_LOOK_LOGIN_HOME"] = home
    out, err = io.StringIO(), io.StringIO()
    old = program.as_user
    if tamper is not None:
        program.as_user = tamper
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = program.main(["login", what])
    finally:
        program.as_user = old
        os.environ.clear()
        os.environ.update(saved)
    return code, out.getvalue(), err.getvalue()


def blob(values, title="Dawn", picture=b""):
    meta = json.dumps({"values": values, "title": title}).encode("utf-8")
    return struct.pack(">I", len(meta)) + meta + picture


def login_tests():
    uid = login_account()
    if uid is None:
        skipped("the login screen (no account to read a look as)")
        return
    user = fresh_home("login-user")
    etc = os.path.join(TMP, "login-etc")
    program = engine(user, PERSONAL_OS_LOGIN_DIR=etc)
    write(os.path.join(etc, "greeter.conf"), "# the system's own\nsession=my-desktop\n")
    rc, out, err = login_run(program, "apply", uid, user)
    eq("login-apply-exit", 0, rc)
    eq("login-apply-says", "The login screen uses the look 'Dawn'.\n", out)
    eq("login-original-look-is-the-shipped-sheet", read(os.path.join(SHARE, "greeter.css")), read(os.path.join(etc, "greeter.css")))
    conf_text = read(os.path.join(etc, "greeter.conf"))
    has("login-conf-keeps-the-systems-own-lines", conf_text, r"^session=my-desktop$")
    has("login-conf-block-begins", conf_text, r"^# personal-os-look: begin")
    has("login-conf-block-ends", conf_text, r"^# personal-os-look: end$")
    has("login-conf-clock", conf_text, r"^clock=yes$")
    lacks("login-conf-no-picture-line-for-the-original", conf_text, r"^wallpaper=")
    # the person's look: colours in the sheet, the picture beside it
    setup(user, "set", "color.accent", "#123456", "login.picture", "desktop", "login.clock", "no", "login.name.size", "30")
    setup(user, "wallpaper", MINE_JPG)
    rc, out, err = login_run(program, "apply", uid, user)
    eq("login-own-look-exit", 0, rc)
    sheet = read(os.path.join(etc, "greeter.css"))
    ok("login-own-accent", "#123456" in sheet and "#6cc4ff" not in sheet)
    has("login-own-size", sheet, r"font-size: 30px")
    ok("login-sheet-keeps-the-place-for-the-picture", '@WALLPAPER@' in sheet)
    conf_text = read(os.path.join(etc, "greeter.conf"))
    eq("login-conf-one-block-only", 1, conf_text.count("personal-os-look: begin"))
    has("login-conf-picture", conf_text, r"^wallpaper=%s$" % re.escape(os.path.join(etc, "login-wallpaper.jpg")))
    has("login-conf-no-clock", conf_text, r"^clock=no$")
    has("login-conf-still-keeps-the-systems-own-lines", conf_text, r"^session=my-desktop$")
    eq("login-picture-is-a-copy", read_bytes(MINE_JPG), read_bytes(os.path.join(etc, "login-wallpaper.jpg")))
    # another picture type: the old copy goes
    setup(user, "wallpaper", MINE_PNG)
    login_run(program, "apply", uid, user)
    eq("login-png-copy-only", (False, True), (os.path.exists(os.path.join(etc, "login-wallpaper.jpg")), os.path.exists(os.path.join(etc, "login-wallpaper.png"))))
    # no picture at all
    setup(user, "set", "login.picture", "none")
    login_run(program, "apply", uid, user)
    has("login-no-picture", read(os.path.join(etc, "greeter.conf")), r"^wallpaper=none$")
    eq("login-no-picture-no-copy", [], [f for f in os.listdir(etc) if f.startswith("login-wallpaper")])
    eq("login-conf-one-block-after-three-applies", 1, read(os.path.join(etc, "greeter.conf")).count("personal-os-look: begin"))
    # what the login screen does with "no picture": the picture's layer is left out of the sheet, the rest is kept
    greeter = importlib.machinery.SourceFileLoader("greeter_under_test", os.path.join(REPO, "desktop", "bin", "personal-os-greeter")).load_module()
    greeter.CSS_FILES = (os.path.join(etc, "greeter.css"),)
    shown = greeter.css_text({"wallpaper": "none"})
    ok("login-no-picture-sheet-is-whole", "url(" not in shown and "linear-gradient" in shown and "@WALLPAPER@" not in shown and shown.count("{") == shown.count("}"))
    # back to the original
    rc, out, err = login_run(program, "reset", uid, user)
    eq("login-reset-exit", 0, rc)
    eq("login-reset-says", "The login screen is the original one again.\n", out)
    eq("login-reset-removes-what-was-made", ["greeter.conf"], sorted(os.listdir(etc)))
    conf_text = read(os.path.join(etc, "greeter.conf"))
    eq("login-reset-keeps-the-systems-own-lines", "# the system's own\nsession=my-desktop\n", conf_text)
    eq("login-reset-again-is-fine", 0, login_run(program, "reset", uid, user)[0])
    # a look that has been tampered with on its way to the administrator's part is refused, and nothing is written
    names = program.login_keys()
    good = dict((n, program.Look().values()[n]) for n in names)
    fresh = os.path.join(TMP, "login-etc-tampered")
    program2 = engine(user, PERSONAL_OS_LOGIN_DIR=fresh)
    cases = {
        "css-injection-in-a-colour": dict(good, **{"login.accent": "red; } * { display: none"}),
        "a-quote-in-a-typeface": dict(good, **{"login.font": 'x"; } y {'}),
        "a-number-out-of-range": dict(good, **{"login.name.size": "9999"}),
        "a-picture-mode-that-is-none-of-them": dict(good, **{"login.picture": "evil"}),
        "a-number-where-text-is-wanted": dict(good, **{"login.text": 5}),
        "a-line-break-in-a-colour": dict(good, **{"login.text": "#ffffff\n} body {"}),
        "a-missing-setting": dict((n, v) for n, v in good.items() if n != "login.panel"),
    }
    for label, values in cases.items():
        rc, out, err = login_run(program2, "apply", uid, user, tamper=lambda pw, job, v=values: blob(v))
        eq("login-tampered-refused-" + label, 2, rc)
        eq("login-tampered-writes-nothing-" + label, [], sorted(os.listdir(fresh)) if os.path.isdir(fresh) else [])
    for label, data in (("not-a-look-at-all", b"xx"), ("the-reading-failed", None), ("a-length-that-is-too-long", struct.pack(">I", 99999) + b"{}"),
                        ("not-json", struct.pack(">I", 3) + b"abc")):
        rc, out, err = login_run(program2, "apply", uid, user, tamper=lambda pw, job, d=data: d)
        eq("login-tampered-refused-" + label, 2, rc)
        eq("login-tampered-writes-nothing-" + label, [], sorted(os.listdir(fresh)) if os.path.isdir(fresh) else [])
    desktop = dict(good, **{"login.picture": "desktop"})
    for label, picture in (("a-picture-that-is-none-of-the-two-kinds", b"GIF89a not a jpeg or a png"), ("a-text-file", b"#!/bin/sh\nrm -rf /\n")):
        rc, out, err = login_run(program2, "apply", uid, user, tamper=lambda pw, job, p=picture: blob(desktop, picture=p))
        eq("login-tampered-refused-" + label, 2, rc)
        eq("login-tampered-writes-nothing-" + label, [], sorted(os.listdir(fresh)) if os.path.isdir(fresh) else [])
    # a picture is only used when the look asks for it
    rc, out, err = login_run(program2, "apply", uid, user, tamper=lambda pw, job: blob(good, picture=b"\xff\xd8\xff\xe0 sent anyway"))
    eq("login-a-picture-nobody-asked-for-is-left-out", (0, ["greeter.conf", "greeter.css"]), (rc, sorted(os.listdir(fresh))))
    # a title that is not plain: "Custom"; nothing of it reaches the sheet
    rc, out, err = login_run(program2, "apply", uid, user, tamper=lambda pw, job: blob(good, title="<script>alert(1)</script>"))
    eq("login-odd-title-exit", 0, rc)
    ok("login-odd-title-does-not-reach-the-sheet", "<script>" not in read(os.path.join(fresh, "greeter.css")))
    eq("login-odd-title-is-custom", "The login screen uses the look 'Custom'.\n", out)
    # who may ask
    for label, forced in (("the-administrator", "0"), ("nobody-at-all", "4242424"), ("not-a-number", "abc"), ("a-negative-number", "-1"), ("empty", "")):
        saved = os.environ.get("PERSONAL_OS_LOOK_LOGIN_UID")
        os.environ["PERSONAL_OS_LOOK_LOGIN_UID"] = forced
        err = io.StringIO()
        try:
            with contextlib.redirect_stderr(err):
                if forced == "":
                    os.environ["PKEXEC_UID"] = ""
                    os.environ["SUDO_UID"] = ""
                code = program2.main(["login", "apply"]) if os.geteuid() == 0 or forced else 2
        finally:
            os.environ.pop("PKEXEC_UID", None)
            os.environ.pop("SUDO_UID", None)
            if saved is None:
                os.environ.pop("PERSONAL_OS_LOOK_LOGIN_UID", None)
            else:
                os.environ["PERSONAL_OS_LOOK_LOGIN_UID"] = saved
        eq("login-refused-for-" + label, 2, code)
    # the folder it writes in must be the administrator's own, and not a link
    link = os.path.join(TMP, "login-etc-link")
    os.makedirs(os.path.join(TMP, "login-elsewhere"), exist_ok=True)
    os.symlink(os.path.join(TMP, "login-elsewhere"), link)
    program3 = engine(user, PERSONAL_OS_LOGIN_DIR=link)
    rc, out, err = login_run(program3, "apply", uid, user)
    eq("login-folder-that-is-a-link-is-refused", 2, rc)
    has("login-folder-link-says", err, r"must not be a link")
    eq("login-folder-link-nothing-was-written", [], os.listdir(os.path.join(TMP, "login-elsewhere")))
    if os.geteuid() == 0:
        other = os.path.join(TMP, "login-etc-not-ours")
        os.makedirs(other)
        os.chown(other, uid, uid)
        program4 = engine(user, PERSONAL_OS_LOGIN_DIR=other)
        rc, out, err = login_run(program4, "apply", uid, user)
        eq("login-folder-of-somebody-else-is-refused", 2, rc)
        has("login-folder-of-somebody-else-says", err, r"does not belong to the administrator")
        eq("login-folder-of-somebody-else-nothing-was-written", [], os.listdir(other))
    # asked by an ordinary person: the system's password window is started, with this program and nothing else
    pk_log = os.path.join(TMP, "pkexec.log")
    fake = os.path.join(TMP, "fake-pkexec")
    write(fake, '#!/bin/sh\necho "$*" >> "%s"\nexit 0\n' % pk_log)
    os.chmod(fake, 0o755)
    write(pk_log, "")
    os.chmod(pk_log, 0o666)         # the made-up password window is started by the account that asks
    home = fresh_home("login-pkexec")
    if os.geteuid() == 0:
        os.chown(home, uid, uid)
        for base, dirs, files in os.walk(home):
            for name in dirs + files:
                os.chown(os.path.join(base, name), uid, uid)
        who = {"user": uid}
    else:
        who = {}
    rc, out, err = run(home, "login", "apply", extra={"PERSONAL_OS_PKEXEC": fake}, root_ok=False, **who)
    eq("login-asks-the-password-window-exit", 0, rc)
    eq("login-asks-the-password-window-with-this-program-only", "%s login apply\n" % os.path.realpath(LOOK), read(pk_log))
    rc, out, err = run(home, "login", "reset", extra={"PERSONAL_OS_PKEXEC": fake}, root_ok=False, **who)
    eq("login-reset-asks-the-same", "%s login apply\n%s login reset\n" % (os.path.realpath(LOOK), os.path.realpath(LOOK)), read(pk_log))
    rc, out, err = run(home, "login", "apply", extra={"PERSONAL_OS_PKEXEC": os.path.join(TMP, "no-such-pkexec")}, root_ok=False, **who)
    eq("login-without-the-password-window", 2, rc)
    has("login-without-the-password-window-says", err, r"the password window .* cannot be started")


# ==== run ================================================================================================

def main():
    began = time.time()
    for part in (registry_tests, template_tests, preset_tests, value_tests, resolution_tests, injection_tests, usage_tests, show_tests,
                 change_tests, apply_tests, look_tests, rail_tests, bar_tests, clock_tests, clock_design_tests, rail_restart_tests, program_tests, wallpaper_tests, undo_tests, share_tests,
                 custom_tests, start_tests, refresh_tests, check_tests, concurrency_tests, render_tests, root_tests, login_tests):
        try:
            part()
        except Exception as why:                  # a test that cannot run is a failure, with its reason
            import traceback
            FAILED.append(part.__name__)
            print("FAIL %s stopped: %s: %s\n  %s" % (part.__name__, type(why).__name__, why, traceback.format_exc().strip().replace("\n", "\n  ")[-900:]))
    print("look-test: %d passed, %d failed, %.1f seconds" % (PASS, len(FAILED), time.time() - began), file=sys.stderr)
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
