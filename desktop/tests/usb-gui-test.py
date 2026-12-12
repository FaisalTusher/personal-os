#!/usr/bin/python3
"""Opens the window "Make a USB stick" (the real program) on a virtual screen, with the real writer working in a made-up
computer (a made-up /sys, plain files for the sticks, and a made-up pkexec that only passes the call on), and checks
what each thing does from the first look to the last: the list of sticks (a stick that can be written, one that cannot
and why, none, two), the choice of the image (one that can start a computer, one that cannot), the question before
anything happens, the writing and the check with the bar that follows them, what is on the stick afterwards, a password
that was not given, a write that ends badly in each of the ways it can, stopping (before and after the password, with
the writer ignoring the signal, as it does when it runs as the administrator), and closing the window while it works.
Run by run-tests.sh when GTK and Xvfb are there:
    xvfb-run -a python3 usb-gui-test.py WINDOW-PROGRAM WRITER-PROGRAM WORK-FOLDER

Every line it prints is "ok NAME" or a line that says what was wrong."""
import importlib.machinery
import importlib.util
import os
import re
import stat
import sys
import time

sys.dont_write_bytecode = True
window_path, writer_path, work = sys.argv[1:4]
work = os.path.realpath(work)
root = os.path.join(work, "root")
bin_dir = os.path.join(work, "bin")
os.makedirs(bin_dir, exist_ok=True)
os.makedirs(os.path.join(work, "home"), exist_ok=True)

# ---- the made-up computer, the made-up pkexec and the writers -----------------------------------------------------

USB_PATH = "sys/devices/pci0000:00/0000:00:14.0/usb1/1-1/1-1:1.0/host6/target6:0:0/6:0:0:0/block"
disks = {"count": 0}


def mkdisk(name, sectors=250000, ro=0, vendor="SanDisk ", model="Ultra           "):
    base = os.path.join(root, USB_PATH, name)
    os.makedirs(os.path.join(base, "device"), exist_ok=True)
    os.makedirs(os.path.join(root, "sys", "block"), exist_ok=True)
    os.makedirs(os.path.join(root, "dev"), exist_ok=True)
    for file, value in (("size", sectors), ("ro", ro), ("dev", "8:%d" % (disks["count"] * 16))):
        with open(os.path.join(base, file), "w") as handle:
            handle.write("%s\n" % value)
    disks["count"] += 1
    with open(os.path.join(base, "device", "vendor"), "w") as handle:
        handle.write(vendor + "\n")
    with open(os.path.join(base, "device", "model"), "w") as handle:
        handle.write(model + "\n")
    link = os.path.join(root, "sys", "block", name)
    if not os.path.islink(link):
        os.symlink(base, link)
    node = os.path.join(root, "dev", name)
    with open(node, "wb") as handle:
        handle.truncate(sectors * 512)
    return node


def world(*names):
    """a made-up computer with these USB sticks (each 128 MB), and nothing mounted"""
    os.system("rm -rf '%s'" % root)
    disks["count"] = 0
    os.makedirs(os.path.join(root, "proc", "self"), exist_ok=True)
    open(os.path.join(root, "proc", "self", "mountinfo"), "w").close()
    with open(os.path.join(root, "proc", "swaps"), "w") as handle:
        handle.write("Filename\t\t\t\tType\t\tSize\t\tUsed\t\tPriority\n")
    os.makedirs(os.path.join(root, "sys", "block"), exist_ok=True)
    os.makedirs(os.path.join(root, "dev"), exist_ok=True)
    return [mkdisk(name) for name in names]


def script(path, text):
    with open(path, "w") as handle:
        handle.write(text)
    os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR)


script(os.path.join(work, "writer"), '#!/bin/sh\nexec env PERSONAL_OS_ROOT="%s" PERSONAL_OS_TEST_UID=0 PATH="%s:$PATH" "%s" "$@"\n'
       % (root, bin_dir, writer_path))
# a writer that does what the file "script" says when it is asked to write, and the real one for the rest
script(os.path.join(work, "writer-script"), '#!/bin/sh\ncase "$1" in\n  --list|--check-image) exec "%s/writer" "$@" ;;\nesac\n'
       'trap \'\' TERM\n. "%s/script"\n' % (work, work))
script(os.path.join(work, "pkexec"), '#!/bin/sh\nmode=$(cat "%s/pkexec-mode" 2>/dev/null)\n'
       'echo "$*" > "%s/pkexec-args"\n'
       'if [ "$mode" = dismiss ]; then\n  echo "Error executing command as another user: Not authorized" >&2\n  exit 126\nfi\n'
       'exec "$@"\n' % (work, work))
script(os.path.join(bin_dir, "umount"), '#!/bin/sh\nexit 0\n')

os.environ["PERSONAL_OS_USB_WRITER"] = os.path.join(work, "writer")
os.environ["PERSONAL_OS_PKEXEC"] = os.path.join(work, "pkexec")
os.environ["PERSONAL_OS_USB_POLL"] = "1"
os.environ["HOME"] = os.path.join(work, "home")
os.environ["PATH"] = os.path.dirname(window_path) + os.pathsep + os.environ["PATH"]

# the images: one that can start a computer, one that cannot
IMG = os.path.join(work, "personal-os.iso")
with open(IMG, "wb") as handle:
    handle.write(b"A" * 5242880)
with open(IMG, "r+b") as handle:
    handle.seek(510)
    handle.write(b"\x55\xaa")
NOBOOT = os.path.join(work, "setup-disc.iso")
with open(NOBOOT, "wb") as handle:
    handle.write(b"B" * 5242880)
SMALL = os.path.join(work, "small.img")
with open(SMALL, "wb") as handle:
    handle.write(b"C" * 100)

loader = importlib.machinery.SourceFileLoader("usbwindow", window_path)
spec = importlib.util.spec_from_loader("usbwindow", loader)
u = importlib.util.module_from_spec(spec)
loader.exec_module(u)

import gi  # noqa: E402

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

Gtk.main_quit = lambda *_ignored: None            # there is no main loop here: the test pumps events itself

OTHER_SYSTEMS = re.compile(r"(^|[^A-Za-z0-9_])(Debian|Ubuntu|Linux|GNU|Windows|Android|macOS|MacOS|iOS|iPadOS|iPhone|Fedora|openSUSE|"
                           r"FreeBSD|OpenBSD|NetBSD|ChromeOS|CentOS|LineageOS|Mac OS|OS X|Red Hat|Chrome OS)([^A-Za-z0-9_]|$)")


def check(name, expected, actual):
    if expected == actual:
        print("ok %s" % name)
    else:
        print("FAIL %s:\n  expected: %r\n  actual:   %r" % (name, expected, actual))


def check_has(name, text, pattern):
    if re.search(pattern, text):
        print("ok %s" % name)
    else:
        print("FAIL %s:\n  wanted a match for: %s\n  in: %r" % (name, pattern, text))


def pump(seconds):
    end = time.time() + seconds
    while time.time() < end:
        while Gtk.events_pending():
            Gtk.main_iteration()
        time.sleep(0.02)


def until(condition, seconds=20):
    end = time.time() + seconds
    while time.time() < end:
        pump(0.05)
        try:
            if condition():
                return True
        except Exception:
            pass
    return False


def walk(widget):
    yield widget
    if isinstance(widget, Gtk.Container):
        for child in widget.get_children():
            yield from walk(child)


def every_word(widget):
    found = []
    for part in walk(widget):
        if isinstance(part, Gtk.Button):
            found.append(part.get_label() or "")
        if isinstance(part, Gtk.Label):
            found.append(part.get_text())
    return [word for word in found if word]


def read(path):
    with open(path, "rb") as handle:
        return handle.read()


seen_bar = []
original_line = u.Window.line


def recording_line(self, text):
    original_line(self, text)
    seen_bar.append(self.bar_words.get_text())


u.Window.line = recording_line
questions = []


def new_window(answer=True, image=None):
    """a window whose questions are answered (and written down) instead of being shown"""
    seen_bar.clear()
    questions.clear()
    shown = u.Window((Gtk, GLib, Gdk), image)

    def ask(primary, secondary, ok, danger=True):
        questions.append((primary, secondary, ok, danger))
        return answer() if callable(answer) else answer
    shown.ask = ask
    pump(0.2)
    return shown


def done(shown):
    shown.window.destroy()
    pump(0.1)


# ---- the rules on their own ---------------------------------------------------------------------------------------
check("rules-sizes-in-the-words-sticks-are-sold-in", "128 MB 16.0 GB 512 GB 900 bytes",
      "%s %s %s %s" % (u.human(128000000), u.human(16008609792), u.human(512110190592), u.human(900)))
check("rules-a-step", ("step", "write"), u.parse("STEP write"))
check("rules-a-bar", ("progress", "check", 5, 10), u.parse("PROGRESS check 5 10"))
check("rules-done", ("done",), u.parse("DONE"))
check("rules-a-sentence-loses-the-name-of-the-program", ("text", "the image does not fit"),
      u.parse("personal-os-usb-write: the image does not fit"))
check("rules-a-bar-without-a-total-is-text", "text", u.parse("PROGRESS write 5 0")[0])
check("rules-time-left-needs-some-time-and-some-progress", ("", "", "less than a minute left", "about 5 minutes left", "about 1 minute left"),
      (u.left_words(10, 100, 0, 2), u.left_words(0, 100, 0, 10), u.left_words(50, 100, 0, 20), u.left_words(10, 100, 0, 30),
       u.left_words(50, 100, 0, 70)))
check("rules-done-means-the-stick-is-ready", True, u.outcome(0, "check", True, "")[0])
check_has("rules-done-says-how-to-start", u.outcome(0, "check", True, "")[1], "press the key that chooses the start-up drive")
check("rules-exit-0-without-done-is-not-ready", False, u.outcome(0, "check", False, "")[0])
check_has("rules-password-not-given", u.outcome(126, None, False, "")[1], "^The password was not given or not accepted, so nothing was written\\.$")
check_has("rules-stopped-before-the-writing", u.outcome(4, "prepare", False, "")[1], "^Stopped\\. Nothing was written\\.$")
check_has("rules-stopped-while-writing", u.outcome(4, "write", False, "")[1], "only a part of the image")
check_has("rules-killed-while-writing", u.outcome(-15, "write", False, "")[1], "only a part of the image")
check_has("rules-stopped-while-checking", u.outcome(4, "check", False, "")[1], "was not read back")
check_has("rules-a-faulty-stick", u.outcome(3, "check", False, "")[1], "does not hold what was written")
check_has("rules-a-write-error", u.outcome(5, "write", False, "writing to the stick failed: x")[1], "^writing to the stick failed: x\\. The stick holds only a part")
check("rules-a-sentence-gets-its-full-stop", ("a.", "b!", "c?", "", "d."), (u.sentence("a"), u.sentence("b!"), u.sentence("c?"), u.sentence("  "), u.sentence(" d. ")))
check_has("rules-a-refusal", u.outcome(1, "prepare", False, "/dev/sdb cannot be written: it is in use")[1], "in use\\. Nothing was written\\.$")

# ---- the list of sticks ---------------------------------------------------------------------------------------------
world("sdb")
w = new_window()
check("list-title", "Make a USB stick", w.window.get_title())
check("list-one-stick-is-chosen-by-itself", "SanDisk Ultra, 128 MB  (sdb)", w.combo.get_active_text())
check("list-the-start-button-waits-for-an-image", False, w.start.get_sensitive())
check("list-the-warning-is-always-there", "Everything on the USB stick will be erased.", w.warning.get_text())
check("list-no-bar-and-no-result-at-first", (False, False, False), (w.bar.get_visible(), w.bar_words.get_visible(), w.result.get_visible()))
check("list-nothing-to-say-about-one-stick", "", w.stick_words.get_text())
done(w)

world()
w = new_window()
check("list-no-stick", None, w.combo.get_active_id())
check_has("list-no-stick-says-so", w.stick_words.get_text(), "^No USB stick or SD card found\\. Plug one in")
# one is plugged in: it shows up by itself (the window looks every second), and is chosen
mkdisk("sdb")
check("list-a-plugged-in-stick-appears", True, until(lambda: w.combo.get_active_id() == "/dev/sdb", 6))
os.remove(os.path.join(root, "sys", "block", "sdb"))
check("list-a-pulled-out-stick-disappears", True, until(lambda: w.combo.get_active_id() is None, 6))
done(w)

world("sdb", "sdc")
w = new_window()
check("list-two-sticks-none-is-chosen-for-you", None, w.combo.get_active_id())
check_has("list-two-sticks-asks-to-choose", w.stick_words.get_text(), "^Choose the stick that is to be erased")
w.set_image(IMG)
check("list-two-sticks-start-waits-for-the-choice", False, w.start.get_sensitive())
w.combo.set_active_id("/dev/sdc")
pump(0.1)
check("list-two-sticks-start-ready-after-the-choice", True, w.start.get_sensitive())
pump(2.5)
check("list-the-choice-stays-while-the-list-is-made-again", "/dev/sdc", w.combo.get_active_id())
done(w)

world("sdb")
mkdisk("sdc", ro=1, vendor="Kingston", model="DataTraveler")
w = new_window()
check("list-a-write-protected-stick-is-not-offered", ["/dev/sdb"], [stick["device"] for stick in w.found if stick["ok"]])
check_has("list-a-write-protected-stick-is-explained", w.stick_words.get_text(), "^Cannot be used: Kingston DataTraveler, 128 MB: it is write-protected")
check("list-the-other-stick-is-chosen", "/dev/sdb", w.combo.get_active_id())
done(w)

world("sdb")
os.remove(os.path.join(root, "dev", "sdb")) if False else None
u.WRITER = os.path.join(work, "no-such-program")
w = new_window()
check_has("list-no-writer-says-so", w.stick_words.get_text(), "program that writes sticks is missing")
check("list-no-writer-start-is-off", False, w.start.get_sensitive())
done(w)
u.WRITER = os.path.join(work, "writer")

# ---- the image --------------------------------------------------------------------------------------------------------
world("sdb")
w = new_window()
check("image-at-first", "No file chosen yet.", w.image_words.get_text())
check("image-ok", True, w.set_image(IMG))
check("image-ok-says-name-and-size", "personal-os.iso  (5.2 MB)", w.image_words.get_text())
check("image-ok-start-is-ready", True, w.start.get_sensitive())
check("image-without-a-boot-sector", False, w.set_image(NOBOOT))
check_has("image-without-a-boot-sector-says-why", w.image_words.get_text(), "^setup-disc\\.iso: that file does not start a computer from a stick")
check("image-without-a-boot-sector-start-is-off", False, w.start.get_sensitive())
check("image-too-small", False, w.set_image(SMALL))
check_has("image-too-small-says-why", w.image_words.get_text(), "too small to be a disk image")
check("image-not-there", False, w.set_image(os.path.join(work, "not-there.iso")))
check_has("image-not-there-says-why", w.image_words.get_text(), "^not-there\\.iso: that file cannot be read")
check("image-a-good-one-after-a-bad-one", True, w.set_image(IMG))
check("image-a-good-one-after-a-bad-one-start-is-ready", True, w.start.get_sensitive())
done(w)
w = new_window(image=IMG)
check("image-handed-over-at-the-start", "personal-os.iso  (5.2 MB)", w.image_words.get_text())
check("image-handed-over-start-is-ready", True, w.start.get_sensitive())
done(w)

# ---- the question -------------------------------------------------------------------------------------------------------
sticks_now = world("sdb")
before = read(sticks_now[0])
w = new_window(answer=False, image=IMG)
w.start.clicked()
pump(0.5)
check("question-asked-once", 1, len(questions))
check("question-names-the-stick-and-the-file", "Erase SanDisk Ultra (128 MB) and write personal-os.iso on it?", questions[0][0])
check_has("question-says-it-cannot-be-undone", questions[0][1], "This cannot be undone\\. Your password is asked next\\.")
check("question-the-button-says-what-it-does", ("Erase and write", True), (questions[0][2], questions[0][3]))
check("question-no-writer-was-started", None, w.job)
check("question-no-password-asked", False, os.path.exists(os.path.join(work, "pkexec-args")))
check("question-nothing-written", before, read(sticks_now[0]))
done(w)

# ---- the writing ------------------------------------------------------------------------------------------------------
sticks_now = world("sdb")
with open(sticks_now[0], "r+b") as handle:
    handle.write(b"J" * 2097152)
if os.path.exists(os.path.join(work, "pkexec-args")):
    os.remove(os.path.join(work, "pkexec-args"))
w = new_window(image=IMG)
w.start.clicked()
check("write-the-writer-runs", True, w.job is not None)
check("write-while-it-works-the-buttons-are-off", (False, False, False, "Stop"),
      (w.start.get_sensitive(), w.choose.get_sensitive(), w.combo.get_sensitive(), w.close.get_label()))
check("write-the-bar-is-shown", (True, True), (w.bar.get_visible(), w.bar_words.get_visible()))
check("write-it-ends", True, until(lambda: w.job is None, 30))
pump(0.3)
check("write-the-result-is-good", True, w.result.get_visible() and w.result.get_style_context().has_class("front"))
check_has("write-the-result-says-done", w.result.get_text(), "^Done\\. The stick is ready, and it was read back")
check("write-the-bar-is-hidden-again", (False, False), (w.bar.get_visible(), w.bar_words.get_visible()))
w.set_image(NOBOOT)
check("write-another-file-takes-the-old-result-away", False, w.result.get_visible())
w.set_image(IMG)
w.start.clicked()
until(lambda: w.job is None, 30)
check("write-the-result-is-back-after-another-writing", True, w.result.get_visible())
check("write-the-buttons-are-back", (True, True, True, "Close"),
      (w.start.get_sensitive(), w.choose.get_sensitive(), w.combo.get_sensitive(), w.close.get_label()))
check("write-the-password-window-was-asked-for-the-program-the-stick-and-its-size",
      "%s write /dev/sdb 128000000" % os.path.join(work, "writer"), read(os.path.join(work, "pkexec-args")).decode().strip())
check("write-the-image-is-on-the-stick", True, read(sticks_now[0])[:5242880] == read(IMG))
check("write-the-old-start-is-gone", True, read(sticks_now[0])[510:512] == b"\x55\xaa")
check("write-the-bar-said-writing", True, any(text.startswith("Writing the image") for text in seen_bar))
check("write-the-bar-said-checking", True, any(text.startswith("Checking what was written") for text in seen_bar))
check("write-the-bar-said-100-percent", True, any("100%" in text for text in seen_bar))
done(w)

# ---- a password that was not given -------------------------------------------------------------------------------------
sticks_now = world("sdb")
before = read(sticks_now[0])
with open(os.path.join(work, "pkexec-mode"), "w") as handle:
    handle.write("dismiss\n")
w = new_window(image=IMG)
w.start.clicked()
check("password-not-given-it-ends", True, until(lambda: w.job is None, 20))
pump(0.3)
check("password-not-given-says-so", "The password was not given or not accepted, so nothing was written.", w.result.get_text())
check("password-not-given-is-a-notice", True, w.result.get_style_context().has_class("notice"))
check("password-not-given-nothing-written", before, read(sticks_now[0]))
check("password-not-given-start-is-ready-again", True, w.start.get_sensitive())
done(w)
os.remove(os.path.join(work, "pkexec-mode"))

# ---- a write that ends badly --------------------------------------------------------------------------------------------
u.WRITER = os.path.join(work, "writer-script")
for name, body, words in (
        ("error", 'echo "STEP prepare"; echo "STEP write"; echo "PROGRESS write 0 100"; '
                  'echo "personal-os-usb-write: writing to the stick failed: Input/output error (the stick may be faulty)" >&2; exit 5',
         "^writing to the stick failed: Input/output error \\(the stick may be faulty\\)\\. The stick holds only a part of the image now\\.$"),
        ("faulty", 'echo "STEP prepare"; echo "STEP write"; echo "STEP check"; echo "PROGRESS check 50 100"; '
                   'echo "personal-os-usb-write: the stick does not hold what was written" >&2; exit 3',
         "^The stick does not hold what was written\\. It may be faulty"),
        ("refused", 'echo "personal-os-usb-write: /dev/sdb cannot be written: it is in use (its files are at /mnt/x)" >&2; exit 1',
         "^/dev/sdb cannot be written: it is in use \\(its files are at /mnt/x\\)\\. Nothing was written\\.$"),
        ("stopped-by-itself", 'echo "STEP prepare"; echo "STEP write"; exit 4', "only a part of the image"),
        ("odd-status", 'echo "something unexpected" >&2; exit 9', "^something unexpected\\.$"),
        ("said-nothing", "exit 9", "^It did not work \\(status 9\\)\\.$"),
        ("ready-but-silent", 'echo "STEP prepare"; echo "STEP write"; echo "STEP check"; exit 0', "^It did not work \\(status 0\\)\\.$")):
    world("sdb")
    script(os.path.join(work, "script"), body + "\n")
    w = new_window(image=IMG)
    w.start.clicked()
    check("bad-%s-ends" % name, True, until(lambda: w.job is None, 20))
    pump(0.2)
    check_has("bad-%s-says" % name, w.result.get_text(), words)
    check("bad-%s-is-a-notice" % name, True, w.result.get_style_context().has_class("notice"))
    check("bad-%s-the-window-is-ready-again" % name, True, w.start.get_sensitive())
    done(w)

# ---- stopping -------------------------------------------------------------------------------------------------------------
# the writer takes its time and ignores the signal (as it does when it runs as the administrator): it ends when nobody reads
script(os.path.join(work, "script"),
       'echo "STEP prepare"; echo "STEP write"; i=0; while [ $i -lt 100 ]; do echo "PROGRESS write $i 100"; sleep 0.1; i=$((i + 2)); done; '
       'echo "STEP check"; echo "DONE"\n')
world("sdb")
w = new_window(image=IMG)
w.start.clicked()
check("stop-it-is-writing", True, until(lambda: any(text.startswith("Writing the image") and "%" in text for text in seen_bar), 10))
w.close.clicked()
pump(0.1)
check("stop-asks-first", ("Stop writing the stick?", "Stop writing"), (questions[-1][0], questions[-1][2]))
check("stop-it-ends", True, until(lambda: w.job is None, 20))
pump(0.3)
check_has("stop-says-what-the-stick-holds", w.result.get_text(), "^Stopped\\. The stick holds only a part of the image now and will not start a computer\\.")
check("stop-the-window-is-ready-again", (True, "Close"), (w.start.get_sensitive(), w.close.get_label()))
done(w)

# the person answers "no" to the question: it goes on to the end
world("sdb")
w = new_window(answer=lambda: len(questions) == 1, image=IMG)        # yes to the first question (start), no to the second (stop)
w.start.clicked()
until(lambda: any("%" in text for text in seen_bar), 10)
w.close.clicked()
pump(0.3)
check("stop-answered-no-it-goes-on", True, w.job is not None and not w.stopping)
check("stop-answered-no-it-ends-well", True, until(lambda: w.job is None, 30))
check_has("stop-answered-no-and-it-was-done", w.result.get_text(), "^It did not work|^Done")
done(w)

# stopped at once, before anything was said (the password window still open): the signal reaches the program
script(os.path.join(work, "script"), 'trap - TERM; sleep 30\n')
world("sdb")
w = new_window(image=IMG)
w.start.clicked()
pump(0.4)
check("stop-early-bar-waits-for-the-password", "Waiting for your password ...", w.bar_words.get_text())
w.close.clicked()
check("stop-early-it-ends", True, until(lambda: w.job is None, 20))
pump(0.2)
check("stop-early-nothing-was-written", "Stopped. Nothing was written.", w.result.get_text())
done(w)

# closing the window while it works asks, and then stops and closes
script(os.path.join(work, "script"),
       'echo "STEP prepare"; echo "STEP write"; i=0; while [ $i -lt 100 ]; do echo "PROGRESS write $i 100"; sleep 0.1; i=$((i + 2)); done; echo DONE\n')
world("sdb")
w = new_window(image=IMG)
w.start.clicked()
until(lambda: any("%" in text for text in seen_bar), 10)
check("close-asks-and-the-window-stays-for-now", True, w.on_delete(w.window, None))
check("close-asked-the-same-question", "Stop writing the stick?", questions[-1][0])
check("close-the-window-closes-when-the-writer-has-ended", True, until(lambda: w.gone, 20))
pump(0.1)
w = new_window(image=IMG)                                           # idle: closing needs no question
questions.clear()
check("close-idle-closes-at-once", False, w.on_delete(w.window, None))
check("close-idle-asks-nothing", 0, len(questions))
w.close.clicked()
pump(0.1)
check("close-the-button-closes-an-idle-window", True, w.gone)

# ---- every word that is shown --------------------------------------------------------------------------------------------
world("sdb")
w = new_window(image=IMG)
w.start.clicked()
until(lambda: w.job is None, 30)
words = every_word(w.window) + [questions[0][0], questions[0][1]] if questions else every_word(w.window)
check("words-name-no-other-system", [], [word for word in words if OTHER_SYSTEMS.search(word)])
check("words-the-buttons", ["Choose a file ...", "Look again", "Close", "Erase the stick and write the image"],
      [part.get_label() for part in walk(w.window) if isinstance(part, Gtk.Button)])
done(w)
with open(window_path, encoding="utf-8") as handle:
    program = handle.read()
check("program-names-no-other-system", [], [line for line in program.splitlines() if OTHER_SYSTEMS.search(line)])
check("program-never-uses-sudo-or-su", [], [line for line in program.splitlines() if re.search(r'"(sudo|su)"', line)])
check("program-starts-the-writer-only-through-pkexec", 1, program.count('subprocess.Popen([PKEXEC, WRITER, "write"'))
