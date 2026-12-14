#!/usr/bin/python3
"""Helper of layout-check.sh.

  layout-probe.py window [--size WxH] [--maximize] [--seconds N]
      a plain window, all in one loud colour, so that a picture of the screen shows where it was put
  layout-probe.py measure PICTURE
      where the rail is and where the probe window is in a picture of the screen
      (prints: rail=X0..X1 bar=SIDE:Y0..Y1 probe=X0..X1,Y0..Y1; "none" for what is not found; a rail that is a strip
      beside the screen has rail=, one that is a bar along the bottom or the top of the screen (the way it comes) has
      bar=, with the side it is on and its rows)
  layout-probe.py launcher BEFORE OLD NEW POWER [FIRST INI]
      the Start menu: four pictures of the same screen, the empty desktop, then with the launcher as it was before
      version 0.2.6 (a big one, in the middle), with the launcher as it is now, and with the short list of the power
      button; says how big each window is, where it is, and whether it keeps clear of the rail; lines with
      "WRONG" are the ones that are not as wanted (prints one line for each; the last line is the number of wrong ones).
      With FIRST (the launcher as it is now, with the real "Power off" entry among 14 programs that come before it in a
      list sorted by name) and INI (the file the launcher took): says whether the picture of "Power off" (a red tile)
      is in the first row of the list
  layout-probe.py order BEFORE PICTURE INI LABEL
      said, not judged (for reading the log): for each row of the list that the launcher shows in PICTURE, where its writing
      ends and how many pixels of the red tile of "Power off" it holds; then the window itself as a picture in the log
  layout-probe.py clock PICTURE DESIGN POSITION
      the clock of the rail (version 0.2.8: "stacked", "line", "card" or "round" - the designs of the Clock page of
      Settings) in a picture of the screen, with the loud colours that layout-check.sh gives each part of it (the hour
      red, the minutes green, the cards and the face of the watch magenta, the rim and marks of the watch yellow);
      POSITION is where the rail is: left, right, top or bottom. Says whether the design is the one that was asked for,
      in the right place, inside the rail (prints one line for each; lines with "WRONG" are the ones that are not as
      wanted; the last line is the number of wrong ones)
  layout-probe.py clocksheet POSITION LABEL PICTURE...
      prints one picture into the log, as text (a PNG in base64 between PICTURE-BEGIN and PICTURE-END lines): the part
      of each screen picture around the rail, side by side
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
    bar = rail_bar(path)
    print("size=%dx%d rail=%s bar=%s probe=%s" % (width, height, rail, "none" if bar is None else "%s:%d..%d" % bar, probe))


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


def ini_value(path, section, key, default):
    """-> the number that a line "key=NUMBER" (or "key=NUMBERpx") in a part [section] of a launcher file gives, or the default"""
    import configparser
    import re
    parser = configparser.RawConfigParser(strict=False)
    try:
        parser.read(path, encoding="utf-8")
        found = re.match(r"\s*(\d+)(?:px)?\s*$", parser.get(section, key))
    except (OSError, configparser.Error):
        return default
    return int(found.group(1)) if found else default


def power_tile_pixels(picture, box, rows):
    """-> (how many pixels of the red tile of the "Power off" picture lie in the given rows of the window, where the tile's
    pixels are in all (left, top, right, bottom) or None); the tile is a gradient from #ff8f7a to #d93d5f, nothing else
    of the Start menu is that red"""
    from PIL import Image
    img = Image.open(picture).convert("RGB")
    px = img.load()
    inside = 0
    found = []
    for y in range(box[1], box[3]):
        for x in range(box[0], box[2]):
            r, g, b = px[x, y]
            if r >= 200 and 50 <= g <= 150 and 80 <= b <= 135 and r - g >= 70:
                found.append((x, y))
                if rows[0] <= y - box[1] < rows[1]:
                    inside += 1
    if not found:
        return 0, None
    return inside, (min(p[0] for p in found), min(p[1] for p in found), max(p[0] for p in found), max(p[1] for p in found))


def first_entry(before, first, ini):
    """-> [(name, good, text)]: is the picture of "Power off" (a red tile) in the first row of the list that the launcher shows
    in the picture FIRST (the list: 14 programs whose names come before "Power off" in a list sorted by name, and the entry
    itself, which is first only because its name begins with a space), as against the empty desktop BEFORE; INI is the file
    that the launcher took (where its rows are)"""
    box = where_it_differs(before, first)
    if box is None:
        return [("first-list-is-seen", False, "no window appeared")]
    # the first row of entries: under the border, the space above, the row of what you type and the space between
    border = ini_value(ini, "border", "width", 1)
    pad_y = ini_value(ini, "main", "vertical-pad", 10)
    line = ini_value(ini, "main", "line-height", 22)
    inner = ini_value(ini, "main", "inner-pad", 6)
    top = border + pad_y + line + inner
    inside, where = power_tile_pixels(first, box, (top - 2, top + line + 2))
    one_row = where is not None and where[3] - where[1] < line + 4
    return [("power-off-is-the-first-entry", inside >= 60,
             "%d pixels of the red picture of Power off in the first row (rows %d..%d of the window); wanted at least 60; "
             "its pixels are in %s" % (inside, top, top + line - 1, where)),
            # the picture is not cut off and not in a row further down
            ("power-off-is-in-one-row", one_row,
             "the red picture is %s rows high; an entry is %d" % ("?" if where is None else where[3] - where[1] + 1, line))]


def order(before, picture, ini, label):
    """Said, not judged: what each row of the list in PICTURE holds (where its writing ends, how much red of the "Power off"
    tile), and the window as a picture in the log (a PNG in base64 between PICTURE-BEGIN and PICTURE-END lines)"""
    import base64
    import io
    from collections import Counter
    from PIL import Image
    box = where_it_differs(before, picture)
    if box is None:
        print("launcher-order  %-18s no window appeared" % label)
        return
    img = Image.open(picture).convert("RGB")
    px = img.load()
    border = ini_value(ini, "border", "width", 1)
    pad_x = ini_value(ini, "main", "horizontal-pad", 12)
    pad_y = ini_value(ini, "main", "vertical-pad", 10)
    line = ini_value(ini, "main", "line-height", 22)
    inner = ini_value(ini, "main", "inner-pad", 6)
    rows = ini_value(ini, "main", "lines", 6)
    # the box has four pixels more on each side than the window
    left, top = box[0] + 4, box[1] + 4
    first_row = top + border + pad_y + line + inner
    for row in range(rows):
        y0, y1 = first_row + row * line, first_row + (row + 1) * line
        x0, x1 = left + border + pad_x, box[2] - 4 - border - pad_x
        if y1 > box[3] or x1 <= x0:
            break
        colours = Counter(px[x, y] for y in range(y0, y1) for x in range(x0, x1))
        background = colours.most_common(1)[0][0]
        ink = [x for y in range(y0, y1) for x in range(x0, x1) if sum(abs(a - b) for a, b in zip(px[x, y], background)) > 150]
        red = 0
        for y in range(y0, y1):
            for x in range(x0, x1):
                r, g, b = px[x, y]
                if r >= 200 and 50 <= g <= 150 and 80 <= b <= 135 and r - g >= 70:
                    red += 1
        print("launcher-order  %-18s row %d: writing from column %s to %s, red pixels %d" % (
            label, row, (min(ink) - left) if ink else "-", (max(ink) - left) if ink else "-", red))
    shown = img.crop((box[0], box[1], box[2], box[3]))
    shown = shown.resize((shown.size[0] * 2, shown.size[1] * 2), Image.NEAREST)
    buf = io.BytesIO()
    shown.save(buf, "PNG")
    text = base64.b64encode(buf.getvalue()).decode()
    print("PICTURE-BEGIN launcher-%s %dx%d" % (label, shown.size[0], shown.size[1]))
    for i in range(0, len(text), 120):
        print(text[i:i + 120])
    print("PICTURE-END launcher-%s" % label)


def launcher(before, old, new, power, first=None, ini=None):
    from PIL import Image
    width, height = Image.open(before).size
    rail = rail_edges(before)
    bar = None if rail else rail_bar(before)
    # what is left of the screen when the rail has its room (a bar takes rows at the bottom or the top, a strip columns)
    top_room = bar[2] + 1 if bar and bar[0] == "top" else 0
    bottom_room = bar[1] if bar and bar[0] == "bottom" else height
    boxes = {"old": where_it_differs(before, old), "new": where_it_differs(before, new), "power": where_it_differs(before, power)}
    wrong = []

    def say(name, good, text):
        print("launcher  %-34s %s (%s)" % (name, "ok" if good else "WRONG", text))
        if not good:
            wrong.append(name)

    print("launcher  the screen is %dx%d; the rail is at %s" % (width, height, ("columns %d..%d" % rail) if rail else
                                                                   (("the %s, rows %d..%d (a bar)" % bar) if bar else "none")))
    for name, box in boxes.items():
        if box is None:
            say("%s-list-is-seen" % name, False, "no window appeared")
        else:
            print("launcher  %-5s window: columns %d..%d, rows %d..%d, %dx%d" % (name, box[0], box[2] - 1, box[1], box[3] - 1,
                                                                                box[2] - box[0], box[3] - box[1]))
    say("a-rail-is-seen", rail is not None or bar is not None, "the rail's border is the colour of the look")
    if None in boxes.values() or (rail is None and bar is None):
        print("launcher  wrong: %d" % len(wrong))
        return len(wrong)
    old_w, old_h = boxes["old"][2] - boxes["old"][0], boxes["old"][3] - boxes["old"][1]
    new_w, new_h = boxes["new"][2] - boxes["new"][0], boxes["new"][3] - boxes["new"][1]
    # about half of what it was (not smaller than a third: it has to show a few programs)
    say("half-as-wide", 0.30 <= new_w / old_w <= 0.62, "%d of %d px: %d%%; wanted between 30%% and 62%%" % (new_w, old_w, 100 * new_w // old_w))
    say("half-as-high", 0.30 <= new_h / old_h <= 0.62, "%d of %d px: %d%%; wanted between 30%% and 62%%" % (new_h, old_h, 100 * new_h // old_h))
    nb = boxes["new"]
    if bar:
        # at the bottom of the screen, at the left, and clear of the bar (above a bar at the bottom, under one at the top)
        below = bottom_room - nb[3] if bar[0] == "bottom" else nb[1] - top_room
        say("at-the-edge-of-the-room", 0 <= below <= 14, "%d px between the list and the bar (or the screen's edge); wanted at most 14" % below)
        if bar[0] == "bottom":
            say("clear-of-the-bar", nb[3] <= bar[1], "the list ends at row %d, the bar starts at row %d" % (nb[3] - 1, bar[1]))
        else:
            say("clear-of-the-bar", nb[1] >= bar[2] + 1, "the list starts at row %d, the bar ends at row %d" % (nb[1], bar[2]))
        say("at-the-left", 0 <= nb[0] <= 14, "%d px between the left edge of the screen and the list; wanted at most 14" % nb[0])
    else:
        # at the bottom of the screen, beside the rail
        below = height - nb[3]
        say("at-the-bottom", 0 <= below <= 14, "%d px between the list and the bottom of the screen; wanted at most 14" % below)
        beside = nb[0] - (rail[1] + 1)
        say("clear-of-the-rail", beside >= 0, "%d px between the rail and the list; wanted 0 or more" % beside)
        say("close-to-the-rail", beside <= 40, "%d px between the rail and the list; wanted at most 40" % beside)
    # the old one was in the middle of what was left of the screen
    ob = boxes["old"]
    middle = (top_room + bottom_room) / 2
    say("the-old-one-was-in-the-middle", abs((ob[1] + ob[3]) / 2 - middle) <= 14, "its middle is at row %d of %d (the middle of what is left: %d)" % ((ob[1] + ob[3]) // 2, height, middle))
    # the power button's list stays in the middle (it says so on its own line)
    pb = boxes["power"]
    say("power-list-in-the-middle", abs((pb[1] + pb[3]) / 2 - middle) <= 14 and abs((pb[0] + pb[2]) / 2 - width / 2) <= 60,
        "its middle is at column %d, row %d of %dx%d" % ((pb[0] + pb[2]) // 2, (pb[1] + pb[3]) // 2, width, height))
    if first is not None:
        for name, good, text in first_entry(before, first, ini):
            say(name, good, text)
    print("launcher  wrong: %d" % len(wrong))
    return len(wrong)


LOUD = {"hour": (255, 0, 0), "minute": (0, 255, 0), "second": (0, 0, 255), "card": (255, 0, 255), "face": (255, 255, 0)}


def loud_part(img, colour):
    """-> (how many pixels have this loud colour, the box (left, top, right, bottom) around them or None); a pixel has it
    when each of its three colours is far on the same side as the colour's (letters are drawn with soft edges, so only
    the core of a stroke is pure)"""
    from PIL import ImageChops
    red, green, blue = img.split()

    def side(channel, wanted):
        return channel.point(lambda v: 255 if (v > 200 if wanted else v < 60) else 0)
    mask = ImageChops.multiply(ImageChops.multiply(side(red, colour[0]), side(green, colour[1])), side(blue, colour[2]))
    return mask.histogram()[255], mask.getbbox()


def rail_rows(path):
    """-> (top, bottom) rows of the rail's capsule in a picture of the screen (a rail at the top or the bottom), or None"""
    from PIL import Image
    img = Image.open(path).convert("RGB")
    width, height = img.size
    px = img.load()
    border = (44, 59, 85)
    rows = []
    for y in range(height):
        hits = 0
        for x in range(0, width, 2):
            r, g, b = px[x, y]
            if abs(r - border[0]) <= 2 and abs(g - border[1]) <= 2 and abs(b - border[2]) <= 2:
                hits += 1
        if hits >= 60:
            rows.append(y)
    return (rows[0], rows[-1]) if rows else None


def rail_bar(path):
    """-> (side, first row, last row) of a rail that is a bar across the whole screen ("bottom" or "top"), or None. A bar
    has one line of the look's border colour, on the side of the desktop, all the way across; a rail with a capsule
    (a strip, or any rail with two such lines) is not a bar"""
    rows = rail_rows(path)
    if rows is None or rows[1] - rows[0] > 2:
        return None
    from PIL import Image
    height = Image.open(path).size[1]
    return ("bottom", rows[0], height - 1) if rows[0] > height // 2 else ("top", 0, rows[0])


def clock(path, design, position):
    from PIL import Image
    img = Image.open(path).convert("RGB")
    width, height = img.size
    wrong = []

    def say(name, good, text):
        print("clock     %-44s %s (%s)" % ("%s-%s-%s" % (design, position, name), "ok" if good else "WRONG", text))
        if not good:
            wrong.append(name)

    vertical = position in ("left", "right")
    bar = None if vertical else rail_bar(path)
    edges = rail_edges(path) if vertical else ((bar[1], bar[2]) if bar else rail_rows(path))
    say("a-rail-is-seen", edges is not None, "the border of the rail is the colour of the look: %s" % (edges,))
    if bar:
        say("the-bar-is-on-its-side", bar[0] == position, "the bar is at the %s of the screen, rows %d..%d" % (bar[0], bar[1], bar[2]))
    parts = {name: loud_part(img, colour) for name, colour in LOUD.items()}
    print("clock     what is loud in the picture: " + "; ".join(
        "%s %d px%s" % (name, count, "" if box is None else " at %d..%d,%d..%d" % (box[0], box[2] - 1, box[1], box[3] - 1))
        for name, (count, box) in parts.items()))
    hour, minute, card, face = parts["hour"], parts["minute"], parts["card"], parts["face"]
    boxes = [box for count, box in parts.values() if count and box]
    if not boxes:
        say("something-is-drawn", False, "no loud colour at all: the clock is not on the rail")
        print("clock     wrong: %d" % len(wrong))
        return len(wrong)
    whole = (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))
    # in the right half of the screen, and inside the rail
    if position == "left":
        near = whole[2] <= width // 2
    elif position == "right":
        near = whole[0] >= width // 2
    elif position == "top":
        near = whole[3] <= height // 2
    else:
        near = whole[1] >= height // 2
    say("on-the-side-of-the-rail", near, "all of it is at columns %d..%d, rows %d..%d of %dx%d" % (whole[0], whole[2] - 1, whole[1], whole[3] - 1, width, height))
    if bar:
        # the clock is the last of what stands at the end of a bar, so it is in the right half of the screen, and the
        # rest of the end (the network, the sound) is to its left
        say("at-the-end-of-the-bar", whole[0] >= width // 2, "all of it is at columns %d..%d of %d" % (whole[0], whole[2] - 1, width))
    if edges:
        inside = (edges[0] <= whole[0] and whole[2] - 1 <= edges[1]) if vertical else (edges[0] <= whole[1] and whole[3] - 1 <= edges[1])
        say("inside-the-rail", inside, "the rail is at %s %d..%d" % ("columns" if vertical else "rows", edges[0], edges[1]))
    digits = hour[0] >= 15 and minute[0] >= 15
    if design in ("stacked", "line", "card"):
        say("the-digits-are-there", digits, "the hour has %d loud pixels, the minutes %d; wanted 15 or more each" % (hour[0], minute[0]))
        say("no-watch", face[0] == 0, "the rim and marks of a watch would be yellow: %d px" % face[0])
    if design in ("stacked", "line") and digits:
        say("no-cards", card[0] == 0, "a card would be magenta: %d px" % card[0])
        hb, mb = hour[1], minute[1]
        if design == "line" or not vertical:
            # the hour and then the minutes, in one row
            say("the-hour-is-left-of-the-minutes", hb[2] <= mb[0] + 1, "the hour ends at column %d, the minutes start at %d" % (hb[2] - 1, mb[0]))
            say("in-one-row", abs((hb[1] + hb[3]) - (mb[1] + mb[3])) <= 10, "the middles are at rows %d and %d" % ((hb[1] + hb[3]) // 2, (mb[1] + mb[3]) // 2))
        else:
            say("the-hour-is-above-the-minutes", hb[3] <= mb[1] + 1, "the hour ends at row %d, the minutes start at %d" % (hb[3] - 1, mb[1]))
            say("in-one-column", abs((hb[0] + hb[2]) - (mb[0] + mb[2])) <= 12, "the middles are at columns %d and %d" % ((hb[0] + hb[2]) // 2, (mb[0] + mb[2]) // 2))
    if design == "card":
        # two cards: a lot of magenta, and the digits on them
        say("two-cards", card[0] >= 500, "%d magenta px; two cards are some 1600 at the usual size, wanted 500 or more" % card[0])
        if card[1] and digits:
            cb = card[1]
            on = all(cb[0] <= b[0] and b[2] <= cb[2] and cb[1] <= b[1] and b[3] <= cb[3] for b in (hour[1], minute[1]))
            say("the-digits-are-on-the-cards", on, "the cards are at columns %d..%d, rows %d..%d" % (cb[0], cb[2] - 1, cb[1], cb[3] - 1))
    if design == "round":
        say("the-rim-and-marks-are-there", face[0] >= 40, "%d yellow px; the rim and twelve marks of the watch are some 100 at the usual size, wanted 40 or more" % face[0])
        say("the-face-is-filled", card[0] >= 150, "%d magenta px; the face is some 450 at the usual size, wanted 150 or more" % card[0])
        say("the-hands-are-there", hour[0] + minute[0] >= 8, "%d red and %d green px for the two hands; wanted 8 or more together" % (hour[0], minute[0]))
        say("no-digits", hour[0] <= 60 and minute[0] <= 60, "digits would give some 60 px each, the hands about 10: %d and %d" % (hour[0], minute[0]))
        if face[1]:
            fb = face[1]
            w, h = fb[2] - fb[0], fb[3] - fb[1]
            say("the-watch-is-round", abs(w - h) <= 4 and min(w, h) >= 24, "the rim is %d px wide and %d px high; wanted the same, 24 or more" % (w, h))
            inner = [b for b in (hour[1], minute[1]) if b]
            on = all(fb[0] <= b[0] and b[2] <= fb[2] and fb[1] <= b[1] and b[3] <= fb[3] for b in inner)
            say("the-hands-are-in-the-watch", on, "the rim is at columns %d..%d, rows %d..%d" % (fb[0], fb[2] - 1, fb[1], fb[3] - 1))
    print("clock     wrong: %d" % len(wrong))
    return len(wrong)


def clock_sheet(position, label, paths):
    import base64
    import io
    from PIL import Image
    tiles = []
    for path in paths:
        img = Image.open(path).convert("RGB")
        w, h = img.size
        if position == "left":
            box = (0, 0, min(120, w), h)
        elif position == "right":
            box = (max(w - 120, 0), 0, w, h)
        elif position == "top":
            box = (0, 0, w, min(110, h))
        else:
            box = (0, max(h - 110, 0), w, h)
        tiles.append(img.crop(box))
    side_by_side = position in ("left", "right")
    gap = 8
    if side_by_side:
        sheet = Image.new("RGB", (sum(t.size[0] for t in tiles) + gap * (len(tiles) - 1), max(t.size[1] for t in tiles)), (60, 60, 60))
        at = 0
        for tile in tiles:
            sheet.paste(tile, (at, 0))
            at += tile.size[0] + gap
    else:
        sheet = Image.new("RGB", (max(t.size[0] for t in tiles), sum(t.size[1] for t in tiles) + gap * (len(tiles) - 1)), (60, 60, 60))
        at = 0
        for tile in tiles:
            sheet.paste(tile, (0, at))
            at += tile.size[1] + gap
    buf = io.BytesIO()
    sheet.save(buf, "PNG")
    text = base64.b64encode(buf.getvalue()).decode()
    print("PICTURE-BEGIN %s %dx%d" % (label, sheet.size[0], sheet.size[1]))
    for i in range(0, len(text), 120):
        print(text[i:i + 120])
    print("PICTURE-END %s" % label)


if __name__ == "__main__":
    if len(sys.argv) in (6, 8) and sys.argv[1] == "launcher":
        sys.exit(1 if launcher(*sys.argv[2:]) else 0)
    elif len(sys.argv) == 6 and sys.argv[1] == "order":
        order(*sys.argv[2:])
    elif len(sys.argv) == 4 and sys.argv[1] == "patch":
        patch(sys.argv[2], sys.argv[3])
    elif len(sys.argv) >= 2 and sys.argv[1] == "window":
        window(sys.argv[2:])
    elif len(sys.argv) == 3 and sys.argv[1] == "measure":
        measure(sys.argv[2])
    elif len(sys.argv) == 5 and sys.argv[1] == "clock":
        sys.exit(1 if clock(sys.argv[2], sys.argv[3], sys.argv[4]) else 0)
    elif len(sys.argv) >= 5 and sys.argv[1] == "clocksheet":
        clock_sheet(sys.argv[2], sys.argv[3], sys.argv[4:])
    else:
        sys.exit(__doc__)
