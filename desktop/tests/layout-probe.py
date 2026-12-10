#!/usr/bin/python3
"""Helper of layout-check.sh.

  layout-probe.py window [--size WxH] [--maximize] [--seconds N]
      a plain window, all in one loud colour, so that a picture of the screen shows where it was put
  layout-probe.py measure PICTURE
      where the rail is and where the probe window is in a picture of the screen
      (prints: rail=X0..X1 probe=X0..X1,Y0..Y1; "none" for what is not found)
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


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "patch":
        patch(sys.argv[2], sys.argv[3])
    elif len(sys.argv) >= 2 and sys.argv[1] == "window":
        window(sys.argv[2:])
    elif len(sys.argv) == 3 and sys.argv[1] == "measure":
        measure(sys.argv[2])
    else:
        sys.exit(__doc__)
