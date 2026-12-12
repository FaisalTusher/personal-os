#!/usr/bin/python3
"""Opens the Sound and screen page of the Settings window on a virtual screen, with a made-up personal-os-screen
that keeps its state in a file the way the real one does, and checks the Screen size card: what it shows, what
each button asks of the program, and what the window does while a new size is on trial. Run by run-tests.sh when
GTK and Xvfb are there:  xvfb-run -a python3 screen-gui-test.py SETTINGS-PROGRAM WORK-FOLDER

Every line it prints is "ok NAME" or a line that says what was wrong ("FAIL NAME: ...")."""
import importlib.machinery
import importlib.util
import json
import os
import sys
import time

sys.dont_write_bytecode = True
settings_path, work = sys.argv[1:3]
os.makedirs(work, exist_ok=True)
log = os.path.join(work, "screen.log")
state = os.path.join(work, "screen-state.json")
fake = os.path.join(work, "personal-os-screen")

FAKE = r'''#!/usr/bin/python3
import json, os, sys, time
log, state = os.environ["SCREEN_GUI_LOG"], os.environ["SCREEN_GUI_STATE"]
with open(log, "a") as handle:
    handle.write(" ".join(sys.argv[1:]) + "\n")
if os.path.exists(state + ".down"):
    print("made-up failure: no desktop", file=sys.stderr)
    sys.exit(3)
data = json.load(open(state))
# a size on trial goes back by itself when its time is up, as the real program does
if data.get("trial") and time.time() > data["trial"]["until"]:
    data["current"] = data["trial"]["before"]
    data["trial"] = None
args = sys.argv[1:]
cmd = args[0] if args else ""
if cmd == "list":
    outs = []
    for name in data["names"]:
        outs.append({"name": name, "title": "Virtual screen", "enabled": True, "current": data["current"],
                     "chosen": data.get("chosen", ""), "hz": 60.0,
                     "scale": float(data.get("scale", 1.0)), "scale_chosen": data.get("scale_chosen", ""),
                     "recommended_scale": data.get("recommended", 1.25), "dpi": data.get("dpi", 157),
                     "scales": data.get("scales", ["1", "1.25", "1.5", "1.75", "2"]),
                     "sizes": [{"size": s, "hz": 60.0, "current": s == data["current"], "preferred": s == data["preferred"]}
                               for s in data["sizes"]]})
    print(json.dumps({"outputs": outs, "virtual": bool(data.get("virtual"))}))
elif cmd == "try":
    size = args[1]
    if size in data.get("refuse", []):
        print("personal-os-screen: the screen did not take %s" % size, file=sys.stderr)
        sys.exit(1)
    data["trial"] = {"before": data["current"], "size": size, "until": time.time() + data["seconds"]}
    data["current"] = size
    print("%s is now %s; it goes back to %s in %d seconds unless it is kept" % (args[2], size, data["trial"]["before"], data["seconds"]))
elif cmd == "scale":
    if args[1] in data.get("refuse_scale", []):
        print("personal-os-screen: %s would leave this screen too small to use at 200%%: made-up reason" % args[2], file=sys.stderr)
        print("second line", file=sys.stderr)
        sys.exit(2)
    data["scale_chosen"] = "" if args[1] == "auto" else args[1]
    data["scale"] = data.get("recommended", 1.25) if args[1] == "auto" else float(args[1])
    print("%s is now at %d%%" % (args[2], round(data["scale"] * 100)))
elif cmd == "keep":
    if not data.get("trial"):
        print("personal-os-screen: no size is waiting to be kept", file=sys.stderr)
        sys.exit(1)
    data["chosen"] = data["trial"]["size"]
    data["trial"] = None
elif cmd == "revert":
    if data.get("trial"):
        data["current"] = data["trial"]["before"]
        data["trial"] = None
elif cmd == "reset":
    data["chosen"] = ""
    data["current"] = data["preferred"]
json.dump(data, open(state, "w"))
'''
with open(fake, "w") as handle:
    handle.write(FAKE)
os.chmod(fake, 0o755)
os.environ["PERSONAL_OS_SCREEN"] = fake
os.environ["SCREEN_GUI_LOG"] = log
os.environ["SCREEN_GUI_STATE"] = state


def new_state(**more):
    data = {"names": ["VGA-1"], "sizes": ["1920x1080", "1280x720", "1024x768", "800x600"], "preferred": "1024x768",
            "current": "1024x768", "chosen": "", "seconds": 3, "trial": None, "refuse": ["4000x3000"]}
    data.update(more)
    with open(state, "w") as handle:
        json.dump(data, handle)
    for leftover in (log, state + ".down"):
        if os.path.exists(leftover):
            os.unlink(leftover)


new_state()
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


def walk(widget):
    yield widget
    if isinstance(widget, Gtk.Container):
        for child in widget.get_children():
            yield from walk(child)


def calls():
    try:
        return open(log).read().splitlines()
    except OSError:
        return []


def wait_for(condition, seconds=8.0):
    end = time.time() + seconds
    while time.time() < end:
        pump(0.1)
        if condition():
            return True
    return condition()


def texts(widget):
    found = []
    for part in walk(widget):
        if isinstance(part, Gtk.Label) and part.get_text() and not isinstance(part.get_parent(), Gtk.Button):
            found.append(part.get_text())
        elif isinstance(part, Gtk.Button) and part.get_label():
            found.append("[%s]%s" % (part.get_label(), "" if part.get_sensitive() else "(off)"))
    return found


def button(widget, label):
    for part in walk(widget):
        if isinstance(part, Gtk.Button) and part.get_label() == label:
            return part
    return None


def combo(widget):
    return [part for part in walk(widget) if isinstance(part, Gtk.ComboBoxText)]


def entries(box):
    model = box.get_model()
    return [row[0] for row in model]


def revealed(widget):
    return [part.get_reveal_child() for part in walk(widget) if isinstance(part, Gtk.Revealer)]


app = s.Settings((Gtk, GLib, Gdk, GdkPixbuf, Pango), s.parse_arguments(["sound"]))
pump(2.0)
page = app.page_boxes["sound"]

# ---- what the card shows ------------------------------------------------------------------------------------------
check("asked-the-program-for-the-sizes", True, "list" in calls())
boxes = combo(page)
check("a-choice-of-sizes-and-a-choice-of-scales", 2, len(boxes))
choose = boxes[0]
check("sizes-listed-with-their-shape", ["1920 × 1080 (16:9)", "1280 × 720 (16:9)", "1024 × 768 (4:3), recommended", "800 × 600 (4:3)"],
      entries(choose))
check("the-size-in-use-is-chosen", "1024x768", choose.get_active_id())
check("title", True, "Screen size" in texts(page))
check("apply-waits-for-another-size", "[Apply](off)", [t for t in texts(page) if t.startswith("[Apply")][0])
check("no-question-yet", [False], revealed(page))
check("no-chosen-size-row-yet", False, "Chosen size" in texts(page))
check("a-real-screen-has-no-size-by-hand", (False, False), (any(isinstance(p, Gtk.SpinButton) for p in walk(page)),
                                                               any(isinstance(p, Gtk.Expander) for p in walk(page))))
check("a-real-screen-says-it-takes-only-the-listed-sizes", True, any(t.endswith(" This screen takes only the sizes in this list.") for t in texts(page)))
check("terminal-hint-says-the-program", True, any("personal-os-screen set 1280x720" in t for t in texts(page)))

# ---- the size of the text and the buttons (the scale) -----------------------------------------------------------------------
check("scale-row-there", True, "Size of text and buttons" in texts(page))
check("scale-row-says-the-dots-and-the-recommendation", True,
      any(t.endswith("This screen has about 157 dots per inch; 125% is recommended for it.") for t in texts(page)))
check("scale-row-says-what-it-does", True, any(t.startswith("Makes the text, buttons and windows bigger or smaller, and keeps them sharp") for t in texts(page)))
check("scale-is-a-second-choice", 2, len(combo(page)))
scale_box = combo(page)[1]
check("scales-listed-with-the-recommended-one-first", ["Recommended (125%)", "100%", "125%", "150%", "175%", "200%"], entries(scale_box))
check("recommended-is-chosen-when-nothing-was", "auto", scale_box.get_active_id())
check("choosing-the-scale-needs-no-apply-button", 1, len([t for t in texts(page) if t.startswith("[Apply")]))
check("nothing-was-asked-of-the-scale-by-opening-the-page", False, any(c.startswith("scale ") for c in calls()))
scale_box.set_active_id("1.5")
check("scale-asked-at-once", True, wait_for(lambda: "scale 1.5 VGA-1" in calls()))
pump(0.5)
check("scale-says-nothing-when-it-worked", True, not any(t.startswith("personal-os-screen") for t in texts(page)))
check("scale-is-kept-by-the-program", "1.5", json.load(open(state)).get("scale_chosen"))
scale_box.set_active_id("auto")
check("recommended-asked-as-auto", True, wait_for(lambda: "scale auto VGA-1" in calls()))
pump(0.5)
new_state(scale_chosen="1.75")
app.on_page(None, [e for e in app.menu.get_children() if e.page == "sound"][0])
pump(1.5)
page = app.page_boxes["sound"]
check("a-chosen-scale-is-shown", "1.75", combo(page)[1].get_active_id())
new_state(scale_chosen="3")
app.on_page(None, [e for e in app.menu.get_children() if e.page == "sound"][0])
pump(1.5)
page = app.page_boxes["sound"]
check("a-chosen-scale-that-does-not-fit-shows-the-recommended-one", "auto", combo(page)[1].get_active_id())
new_state(refuse_scale=["2"])
app.on_page(None, [e for e in app.menu.get_children() if e.page == "sound"][0])
pump(1.5)
page = app.page_boxes["sound"]
combo(page)[1].set_active_id("2")
check("scale-refused-asked", True, wait_for(lambda: "scale 2 VGA-1" in calls()))
pump(0.8)
check("scale-refused-says-the-first-line-of-the-reason", True,
      "personal-os-screen: VGA-1 would leave this screen too small to use at 200%: made-up reason" in texts(page))
new_state(scales=["1"], dpi=0, recommended=1.0)
app.on_page(None, [e for e in app.menu.get_children() if e.page == "sound"][0])
pump(1.5)
page = app.page_boxes["sound"]
check("a-small-screen-has-100-percent-only", ["Recommended (100%)", "100%"], entries(combo(page)[1]))
check("a-screen-that-says-no-size-says-so", True, any(t.endswith("This screen does not say how big it is, so 100% is recommended.") for t in texts(page)))
new_state()
app.on_page(None, [e for e in app.menu.get_children() if e.page == "sound"][0])
pump(1.5)
page = app.page_boxes["sound"]
choose = combo(page)[0]

# ---- a size is tried, then kept ---------------------------------------------------------------------------------------
choose.set_active_id("1280x720")
pump(0.3)
check("apply-can-be-pressed-after-another-choice", "[Apply]", [t for t in texts(page) if t.startswith("[Apply")][0])
choose.set_active_id("1024x768")
pump(0.3)
check("apply-waits-again-when-the-old-size-is-chosen", "[Apply](off)", [t for t in texts(page) if t.startswith("[Apply")][0])
choose.set_active_id("1280x720")
button(page, "Apply").clicked()
check("try-asked", True, wait_for(lambda: "try 1280x720 VGA-1" in calls()))
pump(0.8)
check("question-shown", [True], revealed(page))
check("question-counts-down", True, any(t.startswith("Keep this size? The old size comes back in ") for t in texts(page)))
check("question-takes-the-number-of-seconds-of-the-program", True, any(t.endswith("in 3 s.") or t.endswith("in 2 s.") for t in texts(page)))
check("apply-off-while-it-is-tried", "[Apply](off)", [t for t in texts(page) if t.startswith("[Apply")][0])
before = len([c for c in calls() if c == "list"])
button(page, "Keep").clicked()
check("keep-asked", True, wait_for(lambda: "keep" in calls()))
check("page-asks-again-after-keep", True, wait_for(lambda: len([c for c in calls() if c == "list"]) > before))
pump(0.8)
page = app.page_boxes["sound"]
check("kept-size-is-the-one-in-use", "1280x720", combo(page)[0].get_active_id())
check("kept-size-is-said", True, "1280 × 720 (16:9) is used each time the desktop starts." in texts(page))
check("question-gone-after-keep", [False], revealed(page))
pump(4.5)
check("kept-size-stays", "1280x720", json.load(open(state))["current"])

# ---- a size is tried, then given up ------------------------------------------------------------------------------------
combo(page)[0].set_active_id("800x600")
button(page, "Apply").clicked()
check("second-try-asked", True, wait_for(lambda: "try 800x600 VGA-1" in calls()))
pump(0.8)
check("question-shown-again", [True], revealed(page))
button(page, "Go back").clicked()
check("go-back-asked", True, wait_for(lambda: "revert" in calls()))
pump(1.0)
page = app.page_boxes["sound"]
check("after-going-back-the-old-size", "1280x720", combo(page)[0].get_active_id())
check("question-gone-after-going-back", [False], revealed(page))

# ---- a size is tried and nobody answers ---------------------------------------------------------------------------------
combo(page)[0].set_active_id("1920x1080")
button(page, "Apply").clicked()
check("third-try-asked", True, wait_for(lambda: "try 1920x1080 VGA-1" in calls()))
pump(0.8)
check("question-shown-a-third-time", [True], revealed(page))
before = len([c for c in calls() if c == "list"])
check("page-looks-again-when-the-time-is-up", True, wait_for(lambda: len([c for c in calls() if c == "list"]) > before, 10))
pump(0.8)
page = app.page_boxes["sound"]
check("unanswered-size-went-back", "1280x720", combo(page)[0].get_active_id())
check("question-gone-when-time-is-up", [False], revealed(page))
check("nothing-was-kept-by-itself", "1280x720", json.load(open(state)).get("chosen"))

# ---- a size by hand (only a virtual screen has the entry: a real one takes the sizes in its list, nothing else) -----------------
new_state(virtual=True, current="1280x720", chosen="1280x720")
app.on_page(None, [e for e in app.menu.get_children() if e.page == "sound"][0])
pump(1.5)
page = app.page_boxes["sound"]
check("a-virtual-screen-has-the-size-by-hand", True, any(isinstance(p, Gtk.Expander) for p in walk(page)))
spins = [p for p in walk(page) if isinstance(p, Gtk.SpinButton)]
check("hand-made-size-starts-from-the-size-in-use", [1280, 720], [int(p.get_value()) for p in spins])
spins[0].set_value(1366)
spins[1].set_value(768)
button(page, "Try").clicked()
check("hand-made-size-asked", True, wait_for(lambda: "try 1366x768 VGA-1" in calls()))
pump(0.8)
check("hand-made-size-question-shown", [True], revealed(page))
button(page, "Go back").clicked()
check("hand-made-size-given-up", True, wait_for(lambda: calls()[-1:] != ["try 1366x768 VGA-1"] and "revert" in calls()[-3:]))
pump(1.0)
page = app.page_boxes["sound"]
spins = [p for p in walk(page) if isinstance(p, Gtk.SpinButton)]
spins[0].set_value(4000)
spins[1].set_value(3000)
button(page, "Try").clicked()
check("refused-size-asked", True, wait_for(lambda: "try 4000x3000 VGA-1" in calls()))
pump(0.8)
check("refused-size-says-so", True, any(t.startswith("The screen did not take 4000 × 3000 (4:3). A virtual PC may need more video memory") for t in texts(page)))
check("refused-size-no-question", [False], revealed(page))
check("refused-size-try-can-be-pressed-again", "[Try]", [t for t in texts(page) if t == "[Try]" or t == "[Try](off)"][0])

# ---- back to the screen's own size ----------------------------------------------------------------------------------------
check("own-size-button-there", True, button(page, "Use the screen's own size") is not None)
button(page, "Use the screen's own size").clicked()
check("own-size-asked", True, wait_for(lambda: "reset VGA-1" in calls()))
pump(1.0)
page = app.page_boxes["sound"]
check("own-size-is-in-use-again", "1024x768", combo(page)[0].get_active_id())
check("own-size-row-gone", False, "Chosen size" in texts(page))

# ---- the page is left while a size is on trial --------------------------------------------------------------------------------
combo(page)[0].set_active_id("1280x720")
button(page, "Apply").clicked()
check("trial-before-leaving-asked", True, wait_for(lambda: calls().count("try 1280x720 VGA-1") >= 1))
pump(0.8)
check("count-down-runs", True, app.screen_timer is not None)
for entry in app.menu.get_children():
    if entry.page == "network":
        app.menu.select_row(entry)
        app.on_page(None, entry)
pump(0.5)
check("leaving-stops-the-count-down", None, app.screen_timer)
before = len([c for c in calls() if c == "list"])
pump(5.0)
check("nothing-asks-again-from-another-page", before, len([c for c in calls() if c == "list"]))

# ---- no answer from the program, more than one screen, one size only -------------------------------------------------------------
new_state()
open(state + ".down", "w").close()
app.on_page(None, [e for e in app.menu.get_children() if e.page == "sound"][0])
pump(1.5)
page = app.page_boxes["sound"]
check("no-answer-says-so", True, any("cannot be changed from here now" in t for t in texts(page)))
check("no-answer-no-choice", [], combo(page))

new_state(names=["HDMI-A-1", "DP-2"])
app.on_page(None, [e for e in app.menu.get_children() if e.page == "sound"][0])
pump(1.5)
page = app.page_boxes["sound"]
check("two-screens-two-titles", ["Screen size: HDMI-A-1", "Screen size: DP-2"], [t for t in texts(page) if t.startswith("Screen size")])
check("two-screens-two-choices-each", 4, len(combo(page)))
check("two-screens-two-scale-titles", ["Size of text and buttons: HDMI-A-1", "Size of text and buttons: DP-2"],
      [t for t in texts(page) if t.startswith("Size of text and buttons")])
button_on_second = [b for b in walk(page) if isinstance(b, Gtk.Button) and b.get_label() == "Apply"][1]
combo(page)[2].set_active_id("800x600")
button_on_second.clicked()
check("second-screen-is-the-one-asked", True, wait_for(lambda: "try 800x600 DP-2" in calls()))
pump(0.5)
button(page, "Go back").clicked()
pump(1.0)

new_state(sizes=["1024x768"])
app.on_page(None, [e for e in app.menu.get_children() if e.page == "sound"][0])
pump(1.5)
page = app.page_boxes["sound"]
check("one-size-only-says-so", True, "This screen lists one size only: its own." in texts(page))
check("one-size-only-still-shows-it", ["1024 × 768 (4:3), recommended"], entries(combo(page)[0]))

new_state(current="1366x768")          # a size that is in use but not in the list (a size made by hand)
app.on_page(None, [e for e in app.menu.get_children() if e.page == "sound"][0])
pump(1.5)
page = app.page_boxes["sound"]
check("size-by-hand-in-use-is-shown", "1366x768", combo(page)[0].get_active_id())
check("size-by-hand-in-use-is-in-the-list", True, "1366 × 768 (16:9)" in entries(combo(page)[0]))
new_state(chosen="auto")
app.on_page(None, [e for e in app.menu.get_children() if e.page == "sound"][0])
pump(1.5)
check("chosen-auto-is-said", True, "The screen's own size is used each time the desktop starts." in texts(app.page_boxes["sound"]))

# a virtual PC: the card says why the picture is stretched, and what to choose
new_state(virtual=True)
app.on_page(None, [e for e in app.menu.get_children() if e.page == "sound"][0])
pump(1.5)
page = app.page_boxes["sound"]
check("virtual-pc-says-it-stretches", True, any(t.startswith("This is a virtual PC: the program that shows it stretches the picture") for t in texts(page)))
check("virtual-pc-says-the-shape-to-choose", True, any("16:9 fills a full screen on most monitors" in t for t in texts(page)))
check("virtual-pc-says-the-screen-follows-the-window", True, any("the screen takes that size by itself, unless you choose one here" in t for t in texts(page)))
check("virtual-pc-says-that-a-stretched-picture-is-blurred", True, any("a stretched picture looks blurred" in t for t in texts(page)))
check("virtual-pc-still-lists-the-sizes", 4, len(entries(combo(page)[0])))
new_state()
app.on_page(None, [e for e in app.menu.get_children() if e.page == "sound"][0])
pump(1.5)
check("real-computer-does-not-say-it", False, any("This is a virtual PC" in t for t in texts(app.page_boxes["sound"])))

# a size that the screen refuses: what it says depends on the kind of computer and on whether the size is in the list
VIDEO = "A virtual PC may need more video memory for a bigger size: in the program that runs it, give it more (128 MB, for example) and start it again."
new_state(virtual=True, refuse=["1920x1080", "4000x3000"])
app.on_page(None, [e for e in app.menu.get_children() if e.page == "sound"][0])
pump(1.5)
page = app.page_boxes["sound"]
combo(page)[0].set_active_id("1920x1080")
pump(0.3)
button(page, "Apply").clicked()
check("virtual-pc-listed-size-refused-asked", True, wait_for(lambda: "try 1920x1080 VGA-1" in calls()))
pump(0.8)
check("virtual-pc-listed-size-refused-says-video-memory", True, "The screen did not take 1920 × 1080 (16:9). " + VIDEO in texts(page))
check("virtual-pc-listed-size-refused-no-question", [False], revealed(page))
spins = [p for p in walk(page) if isinstance(p, Gtk.SpinButton)]
spins[0].set_value(4000)
spins[1].set_value(3000)
button(page, "Try").clicked()
check("virtual-pc-unlisted-size-refused-asked", True, wait_for(lambda: "try 4000x3000 VGA-1" in calls()))
pump(0.8)
check("virtual-pc-unlisted-size-refused-says-both", True,
      "The screen did not take 4000 × 3000 (4:3). " + VIDEO + " A size that is not in the list above is only taken by some virtual screens." in texts(page))
new_state(refuse=["1920x1080"])
app.on_page(None, [e for e in app.menu.get_children() if e.page == "sound"][0])
pump(1.5)
page = app.page_boxes["sound"]
combo(page)[0].set_active_id("1920x1080")
pump(0.3)
button(page, "Apply").clicked()
check("real-screen-listed-size-refused-asked", True, wait_for(lambda: "try 1920x1080 VGA-1" in calls()))
pump(0.8)
check("real-screen-listed-size-refused-says-only-that", True, "The screen did not take 1920 × 1080 (16:9)." in texts(page))
check("real-screen-says-nothing-of-video-memory", False, any("video memory" in t for t in texts(page)))
check("refused-text-function-real-listed", "The screen did not take 1920 × 1080 (16:9).", s.refused_text("1920x1080", True, False))
check("refused-text-function-real-unlisted", "The screen did not take 4000 × 3000 (4:3). This screen takes only the sizes in its list above.", s.refused_text("4000x3000", False, False))
check("refused-text-function-virtual-listed", "The screen did not take 1920 × 1080 (16:9). " + VIDEO, s.refused_text("1920x1080", True, True))
