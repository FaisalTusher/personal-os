#!/usr/bin/env python3
"""cursor-check.py - look that the mouse pointer set of Personal OS can be used by the programs that read it.

Usage: cursor-check.py THEME_DIR [--made-now DIR]

THEME_DIR is the set as it lies in the image (usr/share/icons/PersonalOS). Each line printed starts with "ok",
"skip" or "FAIL" and a name; the exit status is 1 when a line starts with FAIL. Needs python3 only (the loader
check also needs libXcursor, the library that the programs of the system use; without it that part is skipped).

  --made-now DIR   DIR is what desktop/tools/make-cursors.py --theme makes at this moment: the files in THEME_DIR
                   must be the same pictures (sizes, hot spots, times equal; the pixels alike, not byte for byte,
                   because another version of the drawing library may place a pixel of an edge differently).

What is looked at:
  - the two small text files: the set's own index (what a name it has not got falls back to) and cursor.theme
    (what "the system's own set" is sent on to: this set, by its own name, and not any other)
  - every name a program may ask for is a file of its own (not a link: the package may not carry links there)
  - every file is a well-formed pointer file with the four sizes, every picture square (a little larger than its
    nominal size, room for the shadow), the hot spot (the pixel that clicks) inside it, colours already multiplied by
    the opacity, something drawn and something clear, and nothing cut off at the edge
  - only the waiting pointers move (twelve pictures per size, 70 ms each); all others stand still
  - the pointer library reads every file, at every size, and finds the set from the system's own name
"""

import ctypes
import ctypes.util
import os
import shutil
import struct
import sys
import tempfile

SIZES = (24, 32, 48, 64)
FRAMES = 12
FRAME_MS = 70

# The names a program may ask for: the names of the CSS and of the freedesktop standard, and the older X names.
NAMES_STANDARD = """
default context-menu help pointer progress wait cell crosshair text vertical-text alias copy move no-drop
not-allowed grab grabbing all-scroll col-resize row-resize n-resize e-resize s-resize w-resize ne-resize nw-resize
se-resize sw-resize ew-resize ns-resize nesw-resize nwse-resize zoom-in zoom-out
""".split()
NAMES_X = """
left_ptr right_ptr center_ptr arrow top_left_arrow hand1 hand2 xterm ibeam watch left_ptr_watch left_ptr_wait
half-busy clock fleur size_all cross tcross crossed_circle question_arrow whats_this left_ptr_help
sb_h_double_arrow sb_v_double_arrow h_double_arrow v_double_arrow split_h split_v top_side bottom_side left_side
right_side top_left_corner top_right_corner bottom_left_corner bottom_right_corner size_hor size_ver size_bdiag
size_fdiag fd_double_arrow bd_double_arrow openhand closedhand dnd-move dnd-copy dnd-link dnd-none dnd-ask
X_cursor
""".split()
NAMES = NAMES_STANDARD + NAMES_X
# The ones that move (everything the system shows while it is busy)
MOVING = {"wait", "watch", "clock", "progress", "left_ptr_watch", "left_ptr_wait", "half-busy"}

failed = 0


def say(kind, name, detail=""):
    global failed
    if kind == "FAIL":
        failed += 1
    print(("%s %s %s" % (kind, name, detail)).rstrip())


def read_pointer_file(path):
    """-> {nominal size: [(width, height, xhot, yhot, delay, pixels bytes)]}, raises ValueError when malformed"""
    with open(path, "rb") as fh:
        data = fh.read()
    if len(data) < 16 or data[:4] != b"Xcur":
        raise ValueError("not a pointer file (no 'Xcur' at the start)")
    header, version, count = struct.unpack("<III", data[4:16])
    if header != 16 or version != 0x10000:
        raise ValueError("header %d version %#x" % (header, version))
    if count < 1 or 16 + 12 * count > len(data):
        raise ValueError("table of %d pictures does not fit" % count)
    found = {}
    for index in range(count):
        kind, nominal, position = struct.unpack("<III", data[16 + 12 * index:28 + 12 * index])
        if kind != 0xFFFD0002:
            raise ValueError("picture %d is of kind %#x, not an image" % (index, kind))
        if position + 36 > len(data):
            raise ValueError("picture %d starts outside the file" % index)
        size_of_header, kind2, nominal2, version2, w, h, xh, yh, delay = struct.unpack("<IIIIIIIII", data[position:position + 36])
        if (size_of_header, kind2, nominal2, version2) != (36, 0xFFFD0002, nominal, 1):
            raise ValueError("picture %d: header does not say what the table says" % index)
        if not (0 < w <= 256 and 0 < h <= 256):
            raise ValueError("picture %d: size %dx%d" % (index, w, h))
        end = position + 36 + 4 * w * h
        if end > len(data):
            raise ValueError("picture %d: pixels run out of the file" % index)
        found.setdefault(nominal, []).append((w, h, xh, yh, delay, data[position + 36:end]))
    return found


def look_at_the_texts(theme):
    try:
        index = open(os.path.join(theme, "index.theme")).read()
        system = open(os.path.join(theme, "cursor.theme")).read()
    except OSError as err:
        say("FAIL", "texts", "cannot read index.theme or cursor.theme: %s" % err)
        return
    lines = [x.strip() for x in index.splitlines() if x.strip() and not x.startswith("#")]
    if lines[:1] == ["[Icon Theme]"] and "Inherits=Adwaita" in lines and any(x.startswith("Name=") for x in lines):
        say("ok", "index-theme", "falls back to the plain set of the system")
    else:
        say("FAIL", "index-theme", "expected an [Icon Theme] with a Name and Inherits=Adwaita, got: %r" % index)
    lines = [x.strip() for x in system.splitlines() if x.strip() and not x.startswith("#")]
    inherits = [x for x in lines if x.startswith("Inherits=")]
    if lines[:1] == ["[Icon Theme]"] and inherits == ["Inherits=PersonalOS"]:
        say("ok", "cursor-theme", "the system's own set is sent on to this one")
    else:
        say("FAIL", "cursor-theme", "expected a single Inherits=PersonalOS (a different one would send every program to another set, "
                                    "default would loop), got: %r" % system)


def look_at_the_files(theme):
    folder = os.path.join(theme, "cursors")
    try:
        present = sorted(os.listdir(folder))
    except OSError as err:
        say("FAIL", "folder", "no cursors folder: %s" % err)
        return {}
    links = [n for n in present if os.path.islink(os.path.join(folder, n))]
    if links:
        say("FAIL", "no-links", "links are not allowed here (the update package cannot carry them): %s" % " ".join(links[:8]))
    else:
        say("ok", "no-links", "%d files, all plain files" % len(present))
    missing = [n for n in NAMES if n not in present]
    if missing:
        say("FAIL", "names", "missing: %s" % " ".join(missing))
    else:
        say("ok", "names", "all %d names a program may ask for are there" % len(NAMES))
    unclean = [n for n in present if not n or not all(c.isalnum() or c in "-_" for c in n)]
    if unclean:
        say("FAIL", "file-names", "names with strange characters: %s" % " ".join(unclean[:8]))
    else:
        say("ok", "file-names", "only letters, digits, - and _")
    parsed = {}
    bad = []
    for name in present:
        path = os.path.join(folder, name)
        try:
            parsed[name] = read_pointer_file(path)
        except (OSError, ValueError, struct.error) as err:
            bad.append("%s: %s" % (name, err))
    if bad:
        say("FAIL", "well-formed", "; ".join(bad[:6]))
    else:
        say("ok", "well-formed", "%d files read" % len(parsed))
    problems = {"sizes": [], "square": [], "hotspot": [], "moving": [], "delay": [], "pixels": [], "clear": [], "drawn": [],
                "edge": []}
    for name, sizes in sorted(parsed.items()):
        if sorted(sizes) != list(SIZES):
            problems["sizes"].append("%s has %s" % (name, sorted(sizes)))
            continue
        want = FRAMES if name in MOVING else 1
        for size, pictures in sizes.items():
            if len(pictures) != want:
                problems["moving"].append("%s at %d: %d pictures, expected %d" % (name, size, len(pictures), want))
            for w, h, xh, yh, delay, pixels in pictures:
                if w != h or not (size <= w <= size * 5 // 4):
                    problems["square"].append("%s: %dx%d at %d" % (name, w, h, size))
                if not (0 <= xh < w and 0 <= yh < h):
                    problems["hotspot"].append("%s: (%d,%d) in %dx%d" % (name, xh, yh, w, h))
                if delay != (FRAME_MS if name in MOVING else 0):
                    problems["delay"].append("%s: %d ms" % (name, delay))
                solid = 0
                dense = 0
                clear = 0
                for position in range(0, len(pixels), 4):
                    b, g, r, a = pixels[position:position + 4]
                    if a == 0:
                        clear += 1
                        if b or g or r:
                            problems["pixels"].append("%s: colour on a clear pixel" % name)
                            break
                    else:
                        solid += 1
                        if a >= 128:
                            dense += 1
                        if b > a or g > a or r > a:
                            problems["pixels"].append("%s: colour above its opacity" % name)
                            break
                if not solid:
                    problems["drawn"].append("%s at %d: nothing drawn" % (name, size))
                elif dense > 0.6 * w * h:
                    problems["drawn"].append("%s at %d: %d%% covered" % (name, size, 100 * dense // (w * h)))
                if not clear:
                    problems["clear"].append("%s at %d: nothing clear" % (name, size))
                # the outermost ring of pixels is (nearly) clear: a shadow that is cut off at the edge shows as a straight line
                ring = [pixels[4 * (y * w + x) + 3] for y in (0, h - 1) for x in range(w)] + \
                       [pixels[4 * (y * w + x) + 3] for x in (0, w - 1) for y in range(h)]
                if ring and max(ring) > 8:
                    problems["edge"].append("%s at %d: opacity %d at the edge" % (name, size, max(ring)))
    for key, what in (("sizes", "the four sizes " + str(SIZES)), ("square", "square pictures (a little larger than the nominal size)"),
                      ("edge", "nothing cut off at the edge of the picture"),
                      ("hotspot", "the hot spot inside the picture"), ("moving", "twelve pictures per size for the moving pointers only"),
                      ("delay", "70 ms for the moving pointers, none for the others"),
                      ("pixels", "colours multiplied by the opacity"),
                      ("drawn", "something drawn, but not a block"), ("clear", "some clear ground round the drawing")):
        if problems[key]:
            say("FAIL", "pictures-" + key, "%s: %s" % (what, "; ".join(sorted(set(problems[key]))[:6])))
        else:
            say("ok", "pictures-" + key, what)
    # a pointer that moves must move: the twelve pictures at 32 pixels are all different
    stuck = []
    for name in sorted(MOVING & set(parsed)):
        frames = [p[5] for p in parsed[name].get(32, [])]
        if len(set(frames)) != len(frames):
            stuck.append(name)
    if stuck:
        say("FAIL", "moving-differ", "pictures that repeat: %s" % " ".join(stuck))
    else:
        say("ok", "moving-differ", "every picture of a moving pointer differs from the others")
    return parsed


def compare_with(parsed, made_now):
    folder = os.path.join(made_now, "cursors")
    try:
        names = sorted(os.listdir(folder))
    except OSError as err:
        say("FAIL", "made-now", "cannot read %s: %s" % (folder, err))
        return
    if names != sorted(parsed):
        say("FAIL", "made-now-names", "the files differ from the ones made now: only here: %s; only made now: %s" % (
            " ".join(sorted(set(parsed) - set(names))[:6]), " ".join(sorted(set(names) - set(parsed))[:6])))
        return
    worst = (0.0, "")
    for name in names:
        now = read_pointer_file(os.path.join(folder, name))
        here = parsed[name]
        if sorted(now) != sorted(here):
            say("FAIL", "made-now-sizes", name)
            return
        total = 0
        count = 0
        for size in here:
            if len(now[size]) != len(here[size]):
                say("FAIL", "made-now-pictures", "%s at %d" % (name, size))
                return
            for a, b in zip(here[size], now[size]):
                if a[:5] != b[:5]:
                    say("FAIL", "made-now-hotspot-or-time", "%s at %d: %s against %s" % (name, size, a[:5], b[:5]))
                    return
                total += sum(abs(x - y) for x, y in zip(a[5], b[5]))
                count += len(a[5])
        mean = float(total) / max(count, 1)
        if mean > worst[0]:
            worst = (mean, name)
    if worst[0] > 2.0:
        say("FAIL", "made-now-pixels", "%s differs from what the program makes now by %.2f of 255 per byte (more than 2): "
                                       "run desktop/tools/make-cursors.py --theme again and keep the result" % (worst[1], worst[0]))
    else:
        say("ok", "made-now", "the same pictures as the program makes now (largest difference %.3f of 255 per byte)" % worst[0])


class XcursorImage(ctypes.Structure):
    _fields_ = [("version", ctypes.c_uint32), ("size", ctypes.c_uint32), ("width", ctypes.c_uint32), ("height", ctypes.c_uint32),
                ("xhot", ctypes.c_uint32), ("yhot", ctypes.c_uint32), ("delay", ctypes.c_uint32),
                ("pixels", ctypes.POINTER(ctypes.c_uint32))]


class XcursorImages(ctypes.Structure):
    _fields_ = [("nimage", ctypes.c_int), ("images", ctypes.POINTER(ctypes.POINTER(XcursorImage))), ("name", ctypes.c_char_p)]


def load_library():
    for name in ("libXcursor.so.1", ctypes.util.find_library("Xcursor")):
        if name:
            try:
                lib = ctypes.CDLL(name)
                lib.XcursorFilenameLoadImages.restype = ctypes.POINTER(XcursorImages)
                lib.XcursorFilenameLoadImages.argtypes = [ctypes.c_char_p, ctypes.c_int]
                lib.XcursorLibraryLoadImages.restype = ctypes.POINTER(XcursorImages)
                lib.XcursorLibraryLoadImages.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int]
                lib.XcursorImagesDestroy.argtypes = [ctypes.POINTER(XcursorImages)]
                return lib
            except (OSError, AttributeError):
                pass
    return None


def describe(images):
    """-> [(width, height, xhot, yhot, delay, first pixel)] of what the library gave back"""
    out = []
    for index in range(images.contents.nimage):
        image = images.contents.images[index].contents
        out.append((image.width, image.height, image.xhot, image.yhot, image.delay, image.pixels[0]))
    return out


def look_with_the_library(theme, parsed):
    lib = load_library()
    if lib is None:
        say("skip", "library", "libXcursor is not on this computer")
        return
    bad = []
    count = 0
    for name in sorted(parsed):
        for size in SIZES:
            images = lib.XcursorFilenameLoadImages(os.path.join(theme, "cursors", name).encode(), size)
            if not images:
                bad.append("%s at %d: not read" % (name, size))
                continue
            got = describe(images)
            lib.XcursorImagesDestroy(images)
            count += 1
            want = parsed[name][size]
            if len(got) != len(want) or any((g[0], g[1], g[2], g[3], g[4]) != tuple(w[:5]) for g, w in zip(got, want)):
                bad.append("%s at %d: the library sees %s" % (name, size, got[:1]))
    if bad:
        say("FAIL", "library-reads-files", "; ".join(bad[:6]))
    else:
        say("ok", "library-reads-files", "the pointer library reads %d (file, size) pairs and sees what the files say" % count)


def look_at_the_chain(theme, parsed):
    """The system's own set -> this set -> the plain set, the way the library walks it: in a folder that holds only
    these (the real arrangement is made by update-alternatives, which cannot be done here)."""
    if load_library() is None:
        say("skip", "chain", "libXcursor is not on this computer")
        return
    script = r'''
import ctypes, json, os, sys
sys.path.insert(0, %(here)r)
import importlib.util
spec = importlib.util.spec_from_file_location("cc", %(me)r)
cc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cc)
lib = cc.load_library()
out = {}
for key, (name, theme_name) in {"default": ("left_ptr", b"default"), "fallback": ("only_in_the_plain_set", b"default"),
                                "none": ("nowhere", b"default"), "own": ("progress", b"PersonalOS")}.items():
    images = lib.XcursorLibraryLoadImages(name.encode(), theme_name, 32)
    out[key] = cc.describe(images) if images else None
print(json.dumps(out))
'''
    with tempfile.TemporaryDirectory() as tmp:
        icons = os.path.join(tmp, "icons")
        os.makedirs(os.path.join(icons, "default"))
        os.makedirs(os.path.join(icons, "Adwaita", "cursors"))
        shutil.copytree(theme, os.path.join(icons, "PersonalOS"))
        shutil.copy(os.path.join(theme, "cursor.theme"), os.path.join(icons, "default", "index.theme"))
        shutil.copy(os.path.join(theme, "cursors", "default"), os.path.join(icons, "Adwaita", "cursors", "only_in_the_plain_set"))
        with open(os.path.join(icons, "Adwaita", "index.theme"), "w") as fh:
            fh.write("[Icon Theme]\nName=Adwaita\n")
        import json
        import subprocess
        env = dict(os.environ, XCURSOR_PATH=icons, XCURSOR_THEME="", XCURSOR_SIZE="")
        run = subprocess.run([sys.executable, "-c", script % {"here": os.path.dirname(os.path.abspath(__file__)),
                                                              "me": os.path.abspath(__file__)}],
                             env=env, capture_output=True, text=True)
        if run.returncode != 0:
            say("FAIL", "chain", "the helper stopped: %s" % run.stderr.strip()[-300:])
            return
        got = json.loads(run.stdout.strip().splitlines()[-1])
    want_default = [list(p[:5]) for p in parsed["left_ptr"][32]]
    seen = [x[:5] for x in (got["default"] or [])]
    if got["default"] and seen == want_default:
        say("ok", "chain-default", "asked for the default set, a program is given this set's pointer (same size and hot spot)")
    else:
        say("FAIL", "chain-default", "asked for the default set, the library gave %s, expected %s" % (seen, want_default))
    want_plain = [list(p[:5]) for p in parsed["default"][32]]
    seen = [x[:5] for x in (got["fallback"] or [])]
    if got["fallback"] and seen == want_plain:
        say("ok", "chain-fallback", "a name this set has not got is taken from the plain set it falls back to")
    else:
        say("FAIL", "chain-fallback", "the fallback to the plain set did not work: %s" % (got["fallback"],))
    if got["none"] is None:
        say("ok", "chain-end", "a name nobody has is not found (no loop)")
    else:
        say("FAIL", "chain-end", "a name nobody has was found: %s" % (got["none"],))
    if got["own"] and len(got["own"]) == FRAMES:
        say("ok", "chain-moving", "the busy pointer comes with its %d pictures" % FRAMES)
    else:
        say("FAIL", "chain-moving", "the busy pointer: %s" % (got["own"],))


def main(argv):
    if not argv or argv[0].startswith("-"):
        print(__doc__)
        return 2
    theme = argv[0]
    made_now = None
    if len(argv) == 3 and argv[1] == "--made-now":
        made_now = argv[2]
    elif len(argv) != 1:
        print(__doc__)
        return 2
    look_at_the_texts(theme)
    parsed = look_at_the_files(theme)
    if parsed and not failed:
        look_with_the_library(theme, parsed)
        look_at_the_chain(theme, parsed)
        if made_now:
            compare_with(parsed, made_now)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
