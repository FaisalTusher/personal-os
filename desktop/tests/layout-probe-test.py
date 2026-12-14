#!/usr/bin/python3
"""Tests for the part of layout-probe.py that says whether the entry "Power off" is the first of the Start menu.

layout-check.sh (run in the cloud, with the real launcher) takes pictures of the Start menu with the real entry among 14 other
programs (with the program that keeps the entry at the top, for a person who opened nothing and for one who opened programs, and
without it) and asks layout-probe.py whether the red picture of "Power off" is in the first row. The decision is made here with
made-up pictures, so that it is known that it says no when the entry is not the first, not there, cut off or too small, that it takes
the rows of the list from the file that the launcher took, and that the control (the entry is NOT first without the program) says
the opposite.

  layout-probe-test.py

Prints one line for each check ("ok NAME" or "FAIL NAME: what was found") and, last, how many passed. Needs PIL.
"""
import importlib.util
import os
import sys
import tempfile

sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("layout_probe", os.path.join(HERE, "layout-probe.py"))
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)

from PIL import Image, ImageDraw  # noqa: E402

PASS = 0
FAIL = 0


def check(name, expected, actual):
    global PASS, FAIL
    if expected == actual:
        PASS += 1
        print("ok %s" % name)
    else:
        FAIL += 1
        print("FAIL %s: wanted %r, got %r" % (name, expected, actual))


SCREEN = (700, 360)
WINDOW = (30, 40, 30 + 338, 40 + 182)   # where the made-up launcher is (a 22-pixel row, as the look makes it)
BACKGROUND = (11, 26, 43)
TILE = ((255, 143, 122), (217, 61, 95))  # the gradient of the picture of "Power off"

DEFAULT_INI = """[main]
font=sans:size=10
width=24
lines=6
horizontal-pad=12
vertical-pad=10
inner-pad=6
line-height=22px

[border]
width=1
radius=12
"""
OTHER_INI = """[main]
width=40
vertical-pad=18
inner-pad=10
line-height=30

[border]
width=2
"""


def empty_screen():
    return Image.new("RGB", SCREEN, (0, 0, 0))


def window_with(tile_row_top=None, tile_size=15, text_rows=()):
    """a made-up picture of the screen: the launcher's window and, where tile_row_top says (rows from the top of the window), a red
    tile of tile_size pixels with a gradient, at the left; text_rows are rows where a line of light text is drawn"""
    img = empty_screen()
    draw = ImageDraw.Draw(img)
    draw.rectangle(WINDOW, fill=BACKGROUND)
    for top in text_rows:
        draw.rectangle((WINDOW[0] + 50, WINDOW[1] + top, WINDOW[0] + 150, WINDOW[1] + top + 8), fill=(238, 243, 250))
    if tile_row_top is not None:
        for step in range(tile_size):
            mix = step / max(tile_size - 1, 1)
            colour = tuple(round(TILE[0][i] + (TILE[1][i] - TILE[0][i]) * mix) for i in range(3))
            y = WINDOW[1] + tile_row_top + step
            draw.line((WINDOW[0] + 14, y, WINDOW[0] + 14 + tile_size - 1, y), fill=colour)
    return img


def run(first_picture, ini_text=DEFAULT_INI, measure=None, **more):
    """-> {name: good} of what first_entry() (or, where measure is given, that function of the probe) says about a made-up picture"""
    with tempfile.TemporaryDirectory() as tmp:
        before = os.path.join(tmp, "before.png")
        first = os.path.join(tmp, "first.png")
        ini = os.path.join(tmp, "fuzzel.ini")
        empty_screen().save(before)
        first_picture.save(first)
        if ini_text is not None:
            with open(ini, "w", encoding="utf-8") as fh:
                fh.write(ini_text)
        return {name: good for name, good, _text in (measure or probe.first_entry)(before, first, ini, **more)}


# ---- where the rows of the list are (the launcher's file) ----------------------------------------------------------------------
with tempfile.TemporaryDirectory() as tmp:
    path = os.path.join(tmp, "fuzzel.ini")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(DEFAULT_INI)
    check("ini-line-height-in-pixels", 22, probe.ini_value(path, "main", "line-height", 99))
    check("ini-number-without-px", 6, probe.ini_value(path, "main", "inner-pad", 99))
    check("ini-same-key-in-two-parts-main", 24, probe.ini_value(path, "main", "width", 99))
    check("ini-same-key-in-two-parts-border", 1, probe.ini_value(path, "border", "width", 99))
    check("ini-missing-key-gives-the-default", 99, probe.ini_value(path, "main", "no-such-key", 99))
    check("ini-missing-part-gives-the-default", 99, probe.ini_value(path, "colors", "text", 99))
    check("ini-missing-file-gives-the-default", 99, probe.ini_value(os.path.join(tmp, "nothing.ini"), "main", "width", 99))
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("[main]\nline-height=tall\n")
    check("ini-not-a-number-gives-the-default", 99, probe.ini_value(path, "main", "line-height", 99))
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("this is not a launcher file\n")
    check("ini-garbage-gives-the-default", 99, probe.ini_value(path, "main", "line-height", 99))

# ---- the picture of "Power off" in the first row: the rows of the window are 39..60 (border 1, space 10, what you type 22, space 6)
good = run(window_with(tile_row_top=42, text_rows=(70, 92, 114)))
check("tile-in-the-first-row-is-seen", True, good.get("power-off-is-the-first-entry"))
check("tile-in-the-first-row-is-one-row", True, good.get("power-off-is-in-one-row"))
second = run(window_with(tile_row_top=39 + 22 + 3, text_rows=(48, 92, 114)))
check("tile-in-the-second-row-is-not-the-first-entry", False, second.get("power-off-is-the-first-entry"))
last = run(window_with(tile_row_top=39 + 5 * 22 + 3, text_rows=(48, 70, 92)))
check("tile-in-the-last-row-is-not-the-first-entry", False, last.get("power-off-is-the-first-entry"))
none = run(window_with(tile_row_top=None, text_rows=(48, 70, 92)))
check("no-tile-is-not-the-first-entry", False, none.get("power-off-is-the-first-entry"))
check("no-tile-is-not-one-row", False, none.get("power-off-is-in-one-row"))
small = run(window_with(tile_row_top=42, tile_size=6))
check("a-speck-of-red-is-not-the-first-entry", False, small.get("power-off-is-the-first-entry"))
long_tile = run(window_with(tile_row_top=42, tile_size=40))
check("a-tile-through-several-rows-is-not-one-row", False, long_tile.get("power-off-is-in-one-row"))
check("a-tile-through-several-rows-still-starts-in-the-first-row", True, long_tile.get("power-off-is-the-first-entry"))
nothing = run(empty_screen())
check("no-window-says-so", {"first-list-is-seen": False}, nothing)

# the rows come from the file: a launcher with taller rows (30), more space (18 above, 10 between) and a border of 2 has
# its first row at 2 + 18 + 30 + 10 = 60, and a tile there is the first entry; the same picture, read with the usual numbers, is not
tall = window_with(tile_row_top=63, text_rows=(100, 130))
check("rows-from-the-file-tile-in-the-first-row", True, run(tall, OTHER_INI).get("power-off-is-the-first-entry"))
check("rows-from-the-file-the-usual-numbers-do-not-fit", False, run(tall, DEFAULT_INI).get("power-off-is-the-first-entry"))
check("no-file-the-usual-numbers", True, run(window_with(tile_row_top=42), None).get("power-off-is-the-first-entry"))

# the same list for a person who opened programs before: the names of the checks end in "-after-use", the decision is the same
after_use = run(window_with(tile_row_top=42, text_rows=(70, 92, 114)), suffix="-after-use")
check("after-use-tile-in-the-first-row-is-seen", True, after_use.get("power-off-is-the-first-entry-after-use"))
check("after-use-tile-in-the-first-row-is-one-row", True, after_use.get("power-off-is-in-one-row-after-use"))
check("after-use-the-names-are-only-the-ones-with-the-ending", {"power-off-is-the-first-entry-after-use", "power-off-is-in-one-row-after-use"}, set(after_use))
after_use_second = run(window_with(tile_row_top=39 + 22 + 3, text_rows=(48, 92, 114)), suffix="-after-use")
check("after-use-tile-in-the-second-row-is-not-the-first-entry", False, after_use_second.get("power-off-is-the-first-entry-after-use"))
check("after-use-no-window-says-so", {"first-list-is-seen-after-use": False}, run(empty_screen(), suffix="-after-use"))

# the control (the list made without the program that keeps the entry first): the entry is not in the first row
bare = run(window_with(tile_row_top=39 + 5 * 22 + 3, text_rows=(48, 70, 92)), measure=probe.not_first)
check("control-tile-far-down-is-not-first", True, bare.get("power-off-is-not-first-without-the-program"))
control_none = run(window_with(tile_row_top=None, text_rows=(48, 70, 92)), measure=probe.not_first)
check("control-no-tile-is-not-first", True, control_none.get("power-off-is-not-first-without-the-program"))
control_first = run(window_with(tile_row_top=42, text_rows=(70, 92, 114)), measure=probe.not_first)
check("control-tile-in-the-first-row-says-no", False, control_first.get("power-off-is-not-first-without-the-program"))
check("control-no-window-says-so", {"without-the-program-list-is-seen": False}, run(empty_screen(), measure=probe.not_first))
check("control-takes-the-rows-from-the-file", False, run(tall, OTHER_INI, measure=probe.not_first).get("power-off-is-not-first-without-the-program"))
check("control-the-usual-numbers-do-not-fit-a-tall-list", True, run(tall, DEFAULT_INI, measure=probe.not_first).get("power-off-is-not-first-without-the-program"))

# the colour: the blue of the launcher's own selection and the white of its text are not the red tile
blue = empty_screen()
ImageDraw.Draw(blue).rectangle(WINDOW, fill=BACKGROUND)
ImageDraw.Draw(blue).rectangle((WINDOW[0] + 8, WINDOW[1] + 40, WINDOW[0] + 330, WINDOW[1] + 61), fill=(28, 53, 86))
ImageDraw.Draw(blue).rectangle((WINDOW[0] + 14, WINDOW[1] + 42, WINDOW[0] + 29, WINDOW[1] + 57), fill=(238, 243, 250))
check("the-selection-bar-and-white-are-not-the-tile", False, run(blue).get("power-off-is-the-first-entry"))

print("layout-probe-test: %d passed, %d failed" % (PASS, FAIL))
sys.exit(1 if FAIL else 0)
