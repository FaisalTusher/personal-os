#!/usr/bin/python3
"""One Settings window at a time: a second start asks the open window for a page and ends. Run by run-tests.sh when
GTK and Xvfb are there:  xvfb-run -a python3 single-gui-test.py SETTINGS-PROGRAM WORK-FOLDER

Every line it prints is "ok NAME" or a line that says what was wrong ("FAIL NAME: ...")."""
import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys
import time

sys.dont_write_bytecode = True
settings_path, work = sys.argv[1:3]
run_folder = os.path.join(work, "run")
os.makedirs(run_folder, exist_ok=True)
os.chmod(run_folder, 0o700)
os.environ["XDG_RUNTIME_DIR"] = run_folder

loader = importlib.machinery.SourceFileLoader("settings", settings_path)
spec = importlib.util.spec_from_loader("settings", loader)
s = importlib.util.module_from_spec(spec)
loader.exec_module(s)

import gi  # noqa: E402

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, Pango  # noqa: E402


def check(name, expected, actual):
    if expected == actual:
        print("ok %s" % name)
    else:
        print("FAIL %s:\n  expected: %r\n  actual:   %r" % (name, expected, actual))


def pump(seconds):
    end = time.time() + seconds
    while time.time() < end:
        while Gtk.events_pending():
            Gtk.main_iteration()
        time.sleep(0.02)


def ask_again(*arguments, wait=True):
    """a second start of the program, as a person's click would make it -> (exit status, seconds it took)"""
    began = time.time()
    done = subprocess.Popen([sys.executable, settings_path] + list(arguments), env=dict(os.environ), stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL)
    while done.poll() is None and time.time() - began < 20:
        pump(0.05)          # this window lives in this program: it has to be able to answer while the other one asks
    status = done.poll()
    if status is None:
        done.kill()
    return status, time.time() - began


def page_shown(window):
    row = window.menu.get_selected_row()
    return row.page if row is not None else None


# ---- the one window -----------------------------------------------------------
wanted = s.parse_arguments(["look"])
first, lock = s.take_the_place(wanted)
check("first-start-is-the-one", (True, True), (first, lock is not None))
check("the-lock-file-holds-our-number", "%d" % os.getpid(), open(os.path.join(run_folder, "personal-os-settings.lock")).read().strip())
check("the-lock-file-is-private", 0o600, os.stat(os.path.join(run_folder, "personal-os-settings.lock")).st_mode & 0o777)

modules = (Gtk, GLib, Gdk, GdkPixbuf, Pango)
window = s.Settings(modules, wanted)
window.listen_for_requests(os.path.join(run_folder, "personal-os-settings.request"))
pump(0.5)
check("shows-the-page-asked-for-first", "look", page_shown(window))

# a second start: asks for another page, and ends
status, took = ask_again("updates")
check("second-start-ends-well", 0, status)
check("second-start-is-quick", True, took < 5)
pump(0.5)
check("the-open-window-shows-the-other-page", "updates", page_shown(window))
check("the-window-is-still-shown", True, window.window.get_visible())
check("the-request-is-used-up", False, os.path.exists(os.path.join(run_folder, "personal-os-settings.request")))
check("no-scraps-left", [], sorted(n for n in os.listdir(run_folder) if n not in ("personal-os-settings.lock",)))

# the same page again: it is drawn again
box = window.page_boxes["updates"]
before = list(box.get_children())
status, _ = ask_again("updates")
pump(0.5)
check("the-same-page-again-ends-well", 0, status)
check("the-same-page-is-drawn-again", True, list(box.get_children()) != before or len(before) == 0)

# the apps page, with what the launcher says: which kind of app, and which file
status, _ = ask_again("apps", "--want", "wine", "--file", "/home/me/Downloads/Setup.exe")
pump(0.5)
check("apps-request-ends-well", 0, status)
check("apps-page-is-shown", "apps", page_shown(window))
check("apps-request-keeps-the-layer", "wine", window.wanted["want"])
check("apps-request-keeps-the-file", "/home/me/Downloads/Setup.exe", window.wanted["file"])

# a window that was minimised or hidden comes back
window.window.iconify()
pump(0.3)
status, _ = ask_again("sound")
pump(0.5)
check("minimised-window-comes-back-page", "sound", page_shown(window))
check("minimised-window-comes-back-shown", True, window.window.get_visible())

# five more starts at once: one window, five quick ends
procs = [subprocess.Popen([sys.executable, settings_path, "about"], env=dict(os.environ), stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL) for _ in range(5)]
end = time.time() + 20
while any(p.poll() is None for p in procs) and time.time() < end:
    pump(0.05)
check("five-at-once-all-end-well", [0] * 5, [p.poll() for p in procs])
pump(0.5)
check("five-at-once-the-page", "about", page_shown(window))
for p in procs:
    if p.poll() is None:
        p.kill()

# ---- what a request may hold (read_request) ----------------------------------
pages = [p[0] for p in s.PAGES]
import tempfile  # noqa: E402
req = os.path.join(tempfile.mkdtemp(prefix="request-", dir=work), "req")   # a folder of its own, new each time


def put(text):
    if os.path.lexists(req):
        os.unlink(req)          # never write through whatever stands there
    with open(req, "w") as handle:
        handle.write(text)


def read(text):
    put(text)
    return s.read_request(req, pages)


check("request-good", {"page": "network", "want": "", "file": "", "token": ""}, read(json.dumps({"page": "network"})))
check("request-removed-after-reading", False, os.path.exists(req))
check("request-unknown-page", None, read(json.dumps({"page": "../../etc/passwd"})))
check("request-not-json", None, read("not json"))
check("request-a-list", None, read("[1, 2]"))
check("request-want-with-a-slash", "", read(json.dumps({"page": "apps", "want": "../x"}))["want"])
check("request-file-with-a-line-break", "", read(json.dumps({"page": "apps", "file": "a\nb"}))["file"])
check("request-file-too-long", "", read(json.dumps({"page": "apps", "file": "a" * 2000}))["file"])
check("request-file-is-kept", "/tmp/a b.exe", read(json.dumps({"page": "apps", "file": "/tmp/a b.exe"}))["file"])
check("request-token-with-spaces", "", read(json.dumps({"page": "apps", "token": "a b"}))["token"])
check("request-not-text-at-all", None, read(json.dumps({"page": 5})))
put("x" * 5000)
check("request-too-big", None, s.read_request(req, pages))
check("request-too-big-removed", False, os.path.exists(req))
target = os.path.join(os.path.dirname(req), "somewhere-else")
with open(target, "w") as handle:
    handle.write(json.dumps({"page": "network"}))
if os.path.lexists(req):
    os.unlink(req)
os.symlink(target, req)
check("request-a-link-is-not-read", None, s.read_request(req, pages))
check("request-a-link-target-is-untouched", json.dumps({"page": "network"}), open(target).read())
check("request-a-link-is-removed", False, os.path.lexists(req))
check("request-missing", None, s.read_request(req, pages))
