#!/usr/bin/python3
"""Helper of layout-check.sh.

  layout-probe.py window [--size WxH] [--maximize] [--seconds N]
      a plain window, all in one loud colour, so that a picture of the screen shows where it was put
  layout-probe.py measure PICTURE
      where the rail is and where the probe window is in a picture of the screen
      (prints: rail=X0..X1 probe=X0..X1,Y0..Y1; "none" for what is not found)
  layout-probe.py launcher BEFORE OLD NEW POWER
      the Start menu: four pictures of the same screen, the empty desktop, then with the launcher as it was before
      version 0.2.6 (a big one, in the middle), with the launcher as it is now, and with the short list of the power
      button; says how big each window is, where it is, and whether it keeps clear of the rail; lines with
      "WRONG" are the ones that are not as wanted (prints one line for each; the last line is the number of wrong ones)
  layout-probe.py patch VARIANT HOME
      changes the rail's and the window manager's files in HOME, which personal-os-look made, to
      one of the ways of keeping room for the rail that layout-check.sh can compare:
        current   as made (the rail asks for the room itself; the window manager keeps none)
        zone      the same, written out again
        margin    the window manager keeps the room; the rail asks for none and sits inside it
        both      both of them (to see what happens when the two are added up)
      (the way "current" works was found right in the real window manager; the others stay for trying things)
"""
import sys


def window(args):
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gdk, GLib, Gtk
    width, height, maximize, seconds = 400, 300, False, 8
    i = 0
    while i < len(args):
        if args[i] == "--size":
            width, height = (int(n) for n in args[i + 1].split("x"))
            i += 1
        elif args[i] == "--maximize":
            maximize = True
        elif args[i] == "--seconds":
            seconds = int(args[i + 1])
            i += 1
        i += 1
    win = Gtk.Window(title="layout probe")
    win.set_default_size(width, height)
    css = Gtk.CssProvider()
    css.load_from_data(b"window, window.background, window box, window drawingarea { background: #ff00ff; }")
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_USER)
    # the content: a big area of the loud colour, which is what the picture is searched for
    area = Gtk.DrawingArea()
    area.set_size_request(width, height)
    area.connect("draw", lambda widget, cr: (cr.set_source_rgb(1, 0, 1), cr.paint(), False)[-1])
    win.add(area)
    if maximize:
        win.maximize()
    win.connect("destroy", Gtk.main_quit)
    win.show_all()
    GLib.timeout_add_seconds(seconds, Gtk.main_quit)
    Gtk.main()


def measure(path):
    from PIL import Image, ImageChops
    img = Image.open(path).convert("RGB")
    width, height = img.size
    red, green, blue = img.split()
    # the probe window: pure magenta
    mask = ImageChops.multiply(ImageChops.multiply(red.point(lambda v: 255 if v > 250 else 0),
                                                   green.point(lambda v: 255 if v < 5 else 0)),
                               blue.point(lambda v: 255 if v > 250 else 0))
    box = mask.getbbox()
    probe = "none" if box is None else "%d..%d,%d..%d" % (box[0], box[2] - 1, box[1], box[3] - 1)
    # the rail: the long vertical lines of the border of its capsule (the colour is the one in the look)
    px = img.load()
    border = (44, 59, 85)
    columns = []
    for x in range(width):
        hits = 0
        for y in range(0, height, 2):
            r, g, b = px[x, y]
            if abs(r - border[0]) <= 2 and abs(g - border[1]) <= 2 and abs(b - border[2]) <= 2:
                hits += 1
        if hits >= 60:
            columns.append(x)
    rail = "none" if not columns else "%d..%d" % (columns[0], columns[-1])
    print("size=%dx%d rail=%s probe=%s" % (width, height, rail, probe))


def patch(variant, home):
    import json
    import re
    if variant == "current":
        return
    path = home + "/.config/waybar/config"
    with open(path) as fh:
        config = json.load(fh)
    pos = config["position"]
    size = config["width" if pos in ("left", "right") else "height"]
    gap = config.get("margin-" + pos, 0)
    if config.get("exclusive") is False and variant != "margin":
        # as made by this tree: the margin of the rail is the gap itself already
        pass
    room = size + gap + 4
    margins = dict(top=0, bottom=0, left=0, right=0)
    if variant == "zone":
        config.pop("exclusive", None)
        config["margin-" + pos] = gap
    elif variant == "margin":
        config["exclusive"] = False
        config["margin-" + pos] = gap - room
        margins[pos] = room
    elif variant == "both":
        config.pop("exclusive", None)
        config["margin-" + pos] = gap
        margins[pos] = room
    else:
        sys.exit("unknown variant: " + variant)
    with open(path, "w") as fh:
        json.dump(config, fh, indent=2)
    rc = home + "/.config/labwc/rc.xml"
    with open(rc) as fh:
        text = fh.read()
    tag = '<margin top="%d" bottom="%d" left="%d" right="%d" />' % (
        margins["top"], margins["bottom"], margins["left"], margins["right"])
    new, count = re.subn(r"<margin [^>]*/>", tag, text)
    if count == 0:
        # the look tool no longer makes a line for it: put one after the theme
        new, count = re.subn(r"(</theme>)", r"\1\n  " + tag, text, count=1)
    if count != 1:
        sys.exit("rc.xml has %d margin lines, not 1" % count)
    with open(rc, "w") as fh:
        fh.write(new)
    print("patched: %s: rail %s, margin-%s %s, window manager keeps %s" % (
        variant, "asks for room" if "exclusive" not in config else "asks for none", pos, config["margin-" + pos], tag))


def where_it_differs(path_a, path_b):
    """-> the box (left, top, right, bottom) that a window takes up where two pictures of the screen differ, or None;
    small marks (the clock changing a digit) do not count: only what stays when thin things are rubbed away"""
    from PIL import Image, ImageChops, ImageFilter
    a = Image.open(path_a).convert("RGB")
    b = Image.open(path_b).convert("RGB")
    diff = ImageChops.difference(a, b).convert("L").point(lambda v: 255 if v > 8 else 0)
    box = diff.filter(ImageFilter.MinFilter(9)).getbbox()
    if box is None:
        return None
    return (max(box[0] - 4, 0), max(box[1] - 4, 0), min(box[2] + 4, a.size[0]), min(box[3] + 4, a.size[1]))


def rail_edges(path):
    """-> (left, right) columns of the rail's capsule in a picture of the screen, or None"""
    from PIL import Image
    img = Image.open(path).convert("RGB")
    width, height = img.size
    px = img.load()
    border = (44, 59, 85)
    columns = []
    for x in range(width):
        hits = 0
        for y in range(0, height, 2):
            r, g, b = px[x, y]
            if abs(r - border[0]) <= 2 and abs(g - border[1]) <= 2 and abs(b - border[2]) <= 2:
                hits += 1
        if hits >= 60:
            columns.append(x)
    return (columns[0], columns[-1]) if columns else None


def launcher(before, old, new, power):
    from PIL import Image
    width, height = Image.open(before).size
    rail = rail_edges(before)
    boxes = {"old": where_it_differs(before, old), "new": where_it_differs(before, new), "power": where_it_differs(before, power)}
    wrong = []

    def say(name, good, text):
        print("launcher  %-34s %s (%s)" % (name, "ok" if good else "WRONG", text))
        if not good:
            wrong.append(name)

    print("launcher  the screen is %dx%d; the rail is at columns %s" % (width, height, "%d..%d" % rail if rail else "none"))
    for name, box in boxes.items():
        if box is None:
            say("%s-list-is-seen" % name, False, "no window appeared")
        else:
            print("launcher  %-5s window: columns %d..%d, rows %d..%d, %dx%d" % (name, box[0], box[2] - 1, box[1], box[3] - 1,
                                                                                box[2] - box[0], box[3] - box[1]))
    say("a-rail-is-seen", rail is not None, "the rail's border is the colour of the look")
    if None in boxes.values() or rail is None:
        print("launcher  wrong: %d" % len(wrong))
        return len(wrong)
    old_w, old_h = boxes["old"][2] - boxes["old"][0], boxes["old"][3] - boxes["old"][1]
    new_w, new_h = boxes["new"][2] - boxes["new"][0], boxes["new"][3] - boxes["new"][1]
    # about half of what it was (not smaller than a third: it has to show a few programs)
    say("half-as-wide", 0.30 <= new_w / old_w <= 0.62, "%d of %d px: %d%%; wanted between 30%% and 62%%" % (new_w, old_w, 100 * new_w // old_w))
    say("half-as-high", 0.30 <= new_h / old_h <= 0.62, "%d of %d px: %d%%; wanted between 30%% and 62%%" % (new_h, old_h, 100 * new_h // old_h))
    # at the bottom of the screen, beside the rail
    nb = boxes["new"]
    below = height - nb[3]
    say("at-the-bottom", 0 <= below <= 14, "%d px between the list and the bottom of the screen; wanted at most 14" % below)
    beside = nb[0] - (rail[1] + 1)
    say("clear-of-the-rail", beside >= 0, "%d px between the rail and the list; wanted 0 or more" % beside)
    say("close-to-the-rail", beside <= 40, "%d px between the rail and the list; wanted at most 40" % beside)
    # the old one was in the middle of what was left of the screen
    ob = boxes["old"]
    say("the-old-one-was-in-the-middle", abs((ob[1] + ob[3]) / 2 - height / 2) <= 14, "its middle is at row %d of %d" % ((ob[1] + ob[3]) // 2, height))
    # the power button's list stays in the middle (it says so on its own line)
    pb = boxes["power"]
    say("power-list-in-the-middle", abs((pb[1] + pb[3]) / 2 - height / 2) <= 14 and abs((pb[0] + pb[2]) / 2 - width / 2) <= 60,
        "its middle is at column %d, row %d of %dx%d" % ((pb[0] + pb[2]) // 2, (pb[1] + pb[3]) // 2, width, height))
    print("launcher  wrong: %d" % len(wrong))
    return len(wrong)


if __name__ == "__main__":
    if len(sys.argv) == 6 and sys.argv[1] == "launcher":
        sys.exit(1 if launcher(*sys.argv[2:6]) else 0)
    elif len(sys.argv) == 4 and sys.argv[1] == "patch":
        patch(sys.argv[2], sys.argv[3])
    elif len(sys.argv) >= 2 and sys.argv[1] == "window":
        window(sys.argv[2:])
    elif len(sys.argv) == 3 and sys.argv[1] == "measure":
        measure(sys.argv[2])
    else:
        sys.exit(__doc__)
