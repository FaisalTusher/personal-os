#!/usr/bin/env python3
"""make-cursors.py - draw the mouse pointers of Personal OS and write them as a pointer theme.

Usage:
  python3 make-cursors.py --theme DIR     write the theme: DIR/cursors/NAME for every name a program may ask for,
                                          DIR/index.theme and DIR/cursor.theme
  python3 make-cursors.py --svg DIR       write the drawings (one .svg per shape; moving ones: the first picture)
  python3 make-cursors.py --sheet FILE    write a picture of every pointer, on a dark and on a light ground

The pointers are drawn here as small solid objects, in the colours of the look: a glossy sky blue face (pearl
white for the hands), a side of light gold below and to the right, a thin deep blue edge and a soft shadow, with
the light coming from the upper left. Each is drawn on a square of 32 units and made in four sizes (24, 32, 48,
64 pixels nominal; the picture is a little larger, so that the shadow is not cut off); the program that asks
takes the size nearest to the one it wants. Moving pointers (waiting, busy) are twelve pictures that follow
each other.

The files written follow the X pointer format (the one every program of this system reads): a header, a table,
and for each picture its size, its "hot spot" (the pixel that clicks), its time on the screen and its pixels
(32 bits each, colour already multiplied by the opacity).

Needs: rsvg-convert (to turn a drawing into pixels) and python3 with PIL. Nothing else; nothing is written outside
the folder given. The result is kept in the image, in image/config/includes.chroot/usr/share/icons/PersonalOS;
desktop/tests/run-tests.sh looks that every file there can be read, has every name, and looks like what this program
makes now.
"""

import argparse
import hashlib
import io
import math
import os
import shutil
import struct
import subprocess
import sys

try:
    from PIL import Image, ImageChops, ImageDraw
except ImportError:  # the drawing and the file format need PIL
    Image = None

SIZES = (24, 32, 48, 64)
FRAMES = 12
FRAME_MS = 70
# The pointers are drawn on a square of 32 units; the picture is a little larger (36 units, the drawing in its
# upper left part), so that the soft shadow that falls to the lower right is not cut off at the edge. The
# pointer itself has the size it would have in a picture of the nominal size.
CANVAS = 36.0


NAVY = "#0b1a30"
WHITE = "#ffffff"

# The light comes from the upper left. Every pointer is a small solid object: a glossy face (sky blue, or pearl
# white for the hands), a side of light gold below and to the right (its thickness), a thin dark edge round both,
# and a soft shadow on the ground. The rounded look of the face is made with the drawing library's lighting
# (the bevel filter below). "@SS@" is the depth of that lighting, which grows with the size of the picture;
# render() puts the number in.
DEFS = """<defs>
<linearGradient id="face" gradientUnits="userSpaceOnUse" x1="4" y1="2" x2="22" y2="30"><stop offset="0" stop-color="#d8f3ff"/><stop offset="0.5" stop-color="#7ecdff"/><stop offset="1" stop-color="#3189e0"/></linearGradient>
<linearGradient id="pearl" gradientUnits="userSpaceOnUse" x1="4" y1="2" x2="24" y2="30"><stop offset="0" stop-color="#ffffff"/><stop offset="0.55" stop-color="#e2f0fc"/><stop offset="1" stop-color="#a9cbeb"/></linearGradient>
<linearGradient id="gold" gradientUnits="userSpaceOnUse" x1="4" y1="2" x2="26" y2="30"><stop offset="0" stop-color="#fff3c8"/><stop offset="0.5" stop-color="#f3c75e"/><stop offset="1" stop-color="#d4952a"/></linearGradient>
<linearGradient id="goldbox" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#fff3c8"/><stop offset="0.5" stop-color="#f3c75e"/><stop offset="1" stop-color="#d4952a"/></linearGradient>
<linearGradient id="wallgold" gradientUnits="userSpaceOnUse" x1="6" y1="4" x2="22" y2="30"><stop offset="0" stop-color="#ffe7a3"/><stop offset="1" stop-color="#c98d22"/></linearGradient>
<linearGradient id="coral" gradientUnits="userSpaceOnUse" x1="4" y1="2" x2="26" y2="30"><stop offset="0" stop-color="#ffc0b6"/><stop offset="0.5" stop-color="#ff7468"/><stop offset="1" stop-color="#d9424a"/></linearGradient>
<linearGradient id="wallred" gradientUnits="userSpaceOnUse" x1="6" y1="4" x2="22" y2="30"><stop offset="0" stop-color="#e8645f"/><stop offset="1" stop-color="#8e2326"/></linearGradient>
<linearGradient id="steel" gradientUnits="userSpaceOnUse" x1="4" y1="2" x2="26" y2="30"><stop offset="0" stop-color="#4f73a4"/><stop offset="1" stop-color="#0f1f38"/></linearGradient>
<linearGradient id="sheen" gradientUnits="userSpaceOnUse" x1="0" y1="2" x2="0" y2="15"><stop offset="0" stop-color="#ffffff" stop-opacity="0.55"/><stop offset="1" stop-color="#ffffff" stop-opacity="0.12"/></linearGradient>
<radialGradient id="sphere" cx="0.35" cy="0.3" r="0.85"><stop offset="0" stop-color="#eefaff"/><stop offset="0.4" stop-color="#7ecdff"/><stop offset="1" stop-color="#2a7fd8"/></radialGradient>
<filter id="soft" filterUnits="userSpaceOnUse" x="-6" y="-6" width="44" height="44"><feGaussianBlur stdDeviation="1"/></filter>
<filter id="glint" filterUnits="userSpaceOnUse" x="-6" y="-6" width="44" height="44"><feGaussianBlur stdDeviation="0.45"/></filter>
<filter id="bevel" filterUnits="userSpaceOnUse" x="-6" y="-6" width="44" height="44" color-interpolation-filters="sRGB">
<feGaussianBlur in="SourceAlpha" stdDeviation="0.9" result="blur"/>
<feSpecularLighting in="blur" surfaceScale="@SS@" specularConstant="0.9" specularExponent="20" lighting-color="#ffffff" result="spec"><feDistantLight azimuth="225" elevation="42"/></feSpecularLighting>
<feComposite in="spec" in2="SourceAlpha" operator="in" result="spec2"/>
<feDiffuseLighting in="blur" surfaceScale="@SS@" diffuseConstant="1" lighting-color="#ffffff" result="diff"><feDistantLight azimuth="225" elevation="58"/></feDiffuseLighting>
<feComposite in="SourceGraphic" in2="diff" operator="arithmetic" k1="0.62" k2="0.55" k3="0" k4="0" result="lit"/>
<feComposite in="lit" in2="spec2" operator="arithmetic" k1="0" k2="1" k3="0.7" k4="0" result="lit2"/>
<feComposite in="lit2" in2="SourceAlpha" operator="in"/>
</filter>
</defs>"""

DEPTH = (0.95, 1.4)      # the side: how far (to the right, downwards) the back of the pointer lies from its face
SHADOW = (1.5, 2.1)      # where the shadow on the ground falls, further than the back
STEPS = 5                # the side is drawn in this many steps from the face to the back
EDGE = 0.9               # the dark edge round the whole pointer
# a white sheen across the upper part of the face (its lower edge is curved), kept inside the shape
SHEEN = "M0 0 H32 V12.5 C22 10.5 12 9 0 14 Z"


def path(d):
    return ("path", 'd="%s"' % d, None)


def circle(cx, cy, r):
    return ("circle", 'cx="%s" cy="%s" r="%s"' % (cx, cy, r), None)


def rect(x, y, w, h, rx=0):
    return ("rect", 'x="%s" y="%s" width="%s" height="%s" rx="%s"' % (x, y, w, h, rx), None)


def stroked(element, width):
    """A part that is a line of this width (a ring, a bar) and not an area."""
    tag, attrs, _ = element
    return (tag, attrs, width)


def paint(element, colour, grow=0.0, move=""):
    """One part, in `colour`, `grow` wider than it is (all round), moved by the transformation `move`."""
    tag, attrs, width = element
    where = ' transform="%s"' % move if move else ""
    if width is None:
        return '<%s %s fill="%s" stroke="%s" stroke-width="%.3f" stroke-linejoin="round"%s/>' % (tag, attrs, colour, colour, grow, where)
    return '<%s %s fill="none" stroke="%s" stroke-width="%.3f" stroke-linecap="round" stroke-linejoin="round"%s/>' % (
        tag, attrs, colour, width + grow, where)


def glyph(elements, fill="url(#face)", wall="url(#wallgold)", depth=DEPTH, shadow=True, halo=0.0, edge=EDGE,
          turn="", extra="", sheen=True):
    """One pointer as a solid object: shadow on the ground, (a white halo,) the dark edge, the side, the face with
    its rounded light, the sheen on top, then details (`extra`) drawn on the face. All parts of one pointer are
    drawn layer by layer together, so that parts that touch do not cut into each other. `turn` is a
    transformation of the parts themselves (the arrow turned or mirrored); the side and the light stay where
    they are, as they would for an object that is turned."""
    vx, vy = depth

    def layer(colour, grow, t=0.0):
        move = ("translate(%.3f %.3f) " % (vx * t, vy * t) if t else "") + turn
        return "".join(paint(e, colour, grow, move.strip()) for e in elements)

    out = []
    if shadow:
        out.append('<g transform="translate(%s %s)" filter="url(#soft)" opacity="0.4">%s%s</g>' % (
            SHADOW[0], SHADOW[1], layer(NAVY, 2 * EDGE + 0.6), layer(NAVY, 2 * EDGE + 0.6, 1.0)))
    if halo:
        for i in range(STEPS, -1, -1):
            out.append(layer(WHITE, 2 * (edge + halo), i / float(STEPS)))
    for i in range(STEPS, -1, -1):
        out.append(layer(NAVY, 2 * edge, i / float(STEPS)))
    for i in range(STEPS, 0, -1):
        out.append(layer(wall, 0.5, i / float(STEPS)))
    out.append('<g filter="url(#bevel)">%s</g>' % layer(fill, 0.4))
    if sheen:
        ident = "m" + hashlib.md5(("".join(paint(e, "#fff", 0, turn) for e in elements)).encode()).hexdigest()[:8]
        out.append('<mask id="%s" maskUnits="userSpaceOnUse" x="-6" y="-6" width="44" height="44">%s</mask>' % (ident, layer("#ffffff", 0.0)))
        out.append('<g mask="url(#%s)"><path d="%s" fill="url(#sheen)"/></g>' % (ident, SHEEN))
    out.append(extra)
    return "\n".join(out)


def strokes(lines, width, colour=NAVY, rim=1.2, shadow=True):
    """Pointers made of thin lines (the cross hairs): a light rim round a dark line, and a soft shadow."""
    out = ["<g>"]
    if shadow:
        out.append('<g transform="translate(%s %s)" filter="url(#soft)" opacity="0.45">' % (SHADOW[0] - 0.4, SHADOW[1] - 0.4))
        for d in lines:
            out.append('<path d="%s" fill="none" stroke="%s" stroke-width="%s" stroke-linecap="round" stroke-linejoin="round"/>' % (d, NAVY, width + 2 * rim))
        out.append("</g>")
    for d in lines:
        out.append('<path d="%s" fill="none" stroke="%s" stroke-width="%s" stroke-linecap="round" stroke-linejoin="round"/>' % (d, WHITE, width + 2 * rim))
    for d in lines:
        out.append('<path d="%s" fill="none" stroke="%s" stroke-width="%s" stroke-linecap="round" stroke-linejoin="round"/>' % (d, colour, width))
    out.append("</g>")
    return "\n".join(out)


def svg(body):
    return '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d">%s%s</svg>' % (
        CANVAS, CANVAS, CANVAS, CANVAS, DEFS, body)


# ---- the parts the pointers are made of ------------------------------------------------------------------------

ARROW = "M4.8 2.8 L4.8 25.24 L9.75 20.73 L13.49 28.87 L17.45 27.11 L13.82 19.19 L20.86 18.75 Z"
TIP = (4.8, 2.8)
BADGE = (24.0, 23.8)
BADGE_R = 6.0

# the double arrow that points left and right; turned for the others
EW = "M2.6 16 L10 9.2 V13.4 H22 V9.2 L29.4 16 L22 22.8 V18.6 H10 V22.8 Z"
EW_SHORT = "M5.2 16 L11.2 10.6 V13.8 H20.8 V10.6 L26.8 16 L20.8 21.4 V18.2 H11.2 V21.4 Z"

HAND = ("M11.3 15.2 L11.3 6.2 C11.3 4.5 12.3 3.4 13.7 3.4 C15.1 3.4 16.1 4.5 16.1 6.2 L16.1 12.3 "
        "C16.5 11.7 17.3 11.4 18 11.5 C19.1 11.6 19.8 12.3 19.9 13.3 C20.5 12.8 21.3 12.6 22 12.8 "
        "C23.1 13 23.7 13.8 23.8 14.9 C24.4 14.6 25.2 14.6 25.8 14.9 C26.7 15.4 27.1 16.2 27.1 17.3 "
        "L27.1 22 C27.1 25.4 25 28.2 21.8 28.2 L17 28.2 C14.8 28.2 13.3 27.2 12.2 25.6 L7.9 19.4 "
        "C7.3 18.4 7.6 17.3 8.5 16.7 C9.4 16.1 10.5 16.4 11.1 17.2 Z")

FOUR = ("M16 2.6 L20.4 8 H17.7 V14.3 H24 V11.6 L29.4 16 L24 20.4 V17.7 H17.7 V24 H20.4 L16 29.4 "
        "L11.6 24 H14.3 V17.7 H8 V20.4 L2.6 16 L8 11.6 V14.3 H14.3 V8 H11.6 Z")

BAR = ("M10.8 5.2 H14.3 C15.2 5.2 15.8 5.6 16 6.3 C16.2 5.6 16.8 5.2 17.7 5.2 H21.2 V7.4 H18.5 C17.9 7.4 17.5 7.8 17.5 8.5 "
       "V23.5 C17.5 24.2 17.9 24.6 18.5 24.6 H21.2 V26.8 H17.7 C16.8 26.8 16.2 26.4 16 25.7 C15.8 26.4 15.2 26.8 14.3 26.8 "
       "H10.8 V24.6 H13.5 C14.1 24.6 14.5 24.2 14.5 23.5 V8.5 C14.5 7.8 14.1 7.4 13.5 7.4 H10.8 Z")

# a small bright spot of light on the face of a pointer, near the upper left
GLINT = '<circle cx="%s" cy="%s" r="0.85" fill="#ffffff" opacity="0.9" filter="url(#glint)"/>'


def arrow_layers(turn="", glint=(7.3, 6.6)):
    return glyph([path(ARROW)], turn=turn, extra=GLINT % glint)


def badge(inner="", r=BADGE_R, sphere="url(#sphere)"):
    """A round button at the lower right of an arrow: a dark edge, a ring of gold, a sky blue ball with a
    sheen, and the sign (drawn in a box of 10 by 10 units round (0, 0), by the callers) on top."""
    return ('<g transform="translate(%s %s)">'
            '<g transform="translate(1 1.4)" filter="url(#soft)" opacity="0.4"><circle r="%s" fill="%s"/></g>'
            '<circle r="%s" fill="%s"/>'
            '<circle r="%s" fill="url(#goldbox)"/>'
            '<circle r="%s" fill="%s"/>'
            '<ellipse cx="-1.4" cy="-2.1" rx="2.8" ry="1.6" fill="#ffffff" opacity="0.5" transform="rotate(-28 -1.4 -2.1)"/>'
            '%s</g>') % (BADGE[0], BADGE[1], r + EDGE, NAVY, r + EDGE, NAVY, r, r - 0.9, sphere, inner)


def sign(drawn, colour=WHITE):
    """A sign on a button, with a faint shadow so that it stands out of the ball a little."""
    return ('<g transform="translate(0.3 0.45)" opacity="0.4">%s</g>%s' % (drawn(NAVY), drawn(colour)))


def with_badge(drawn):
    return svg(arrow_layers() + badge(sign(drawn)))


def question_mark(colour):
    return ('<g transform="scale(0.78)"><path d="M-2.7 -2.4 C-2.7 -4 -1.5 -5 0 -5 C1.5 -5 2.7 -4 2.7 -2.7 C2.7 -1.4 1.8 -0.9 1 -0.3 '
            'C0.4 0.1 0.1 0.5 0.1 1.4" fill="none" stroke="%s" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>'
            '<circle cx="0.1" cy="4" r="1.2" fill="%s"/></g>') % (colour, colour)


# ---- every shape: name -> (function(frame) -> svg text, hot spot on the 32-unit square, number of frames) ---------

def s_arrow(frame=0):
    return svg(arrow_layers())


def s_hand(frame=0):
    creases = ('<path d="M19.9 14.2 L19.9 19.6 M23.8 15.6 L23.8 20.2" fill="none" stroke="#7aa6cc" stroke-width="0.9" '
               'stroke-linecap="round"/>' + GLINT % (13.2, 6.4))
    return svg(glyph([path(HAND)], fill="url(#pearl)", extra=creases))


def s_text(frame=0):
    # the one dark pointer: a bar of steel with a white halo, so that it can be seen on dark ground as well
    return svg(glyph([path(BAR)], fill="url(#steel)", halo=0.8, edge=0.6, depth=(0.7, 1.0), sheen=False))


def s_vtext(frame=0):
    return svg(glyph([path(BAR)], fill="url(#steel)", halo=0.8, edge=0.6, depth=(0.7, 1.0), sheen=False,
                     turn="rotate(90 16 16)"))


def s_wait(frame=0):
    """A ring of pearl with a gold arc that runs round it (the arc is turned by `frame`, the light stays)."""
    turn = 360.0 * frame / FRAMES
    r, w = 9.2, 3.8
    c = 2 * math.pi * r
    arc = c * 0.3

    def part(colour, width):
        return ('<circle cx="16" cy="16" r="%s" fill="none" stroke="%s" stroke-width="%s" stroke-linecap="round" '
                'stroke-dasharray="%.3f %.3f" transform="rotate(%s 16 16)"/>') % (r, colour, width, arc, c - arc, turn)
    inlay = part(NAVY, w + 1.5) + '<g filter="url(#bevel)">' + part("url(#gold)", w) + "</g>"
    return svg(glyph([stroked(circle(16, 16, r), w)], fill="url(#pearl)", extra=inlay))


def s_progress(frame=0):
    """The arrow with a small button at its lower right in which a gold arc runs round."""
    turn = 360.0 * frame / FRAMES
    r, w = 3.5, 2.0
    c = 2 * math.pi * r
    arc = c * 0.32
    inner = ('<circle r="%s" fill="none" stroke="#ffffff" stroke-opacity="0.8" stroke-width="%s"/>'
             '<circle r="%s" fill="none" stroke="%s" stroke-width="%s" stroke-linecap="round" stroke-dasharray="%.3f %.3f" '
             'transform="rotate(%s)"/>'
             '<circle r="%s" fill="none" stroke="url(#goldbox)" stroke-width="%s" stroke-linecap="round" stroke-dasharray="%.3f %.3f" '
             'transform="rotate(%s)"/>') % (r, w, r, NAVY, w + 1.0, arc, c - arc, turn, r, w, arc, c - arc, turn)
    return svg(arrow_layers() + badge(inner))


def s_help(frame=0):
    return with_badge(question_mark)


def s_context(frame=0):
    def lines(colour):
        return ('<path d="M-3 -2.5 H3 M-3 0 H3 M-3 2.5 H1.2" fill="none" stroke="%s" stroke-width="1.5" stroke-linecap="round"/>' % colour)
    return with_badge(lines)


def s_crosshair(frame=0):
    lines = ["M16 3.8 V12.2", "M16 19.8 V28.2", "M3.8 16 H12.2", "M19.8 16 H28.2"]
    centre = ('<circle cx="16" cy="16" r="2.4" fill="%s"/><circle cx="16" cy="16" r="1.5" fill="url(#goldbox)"/>'
              '<circle cx="15.4" cy="15.3" r="0.55" fill="#ffffff" opacity="0.9"/>') % NAVY
    return svg(strokes(lines, 1.5) + centre)


def s_cell(frame=0):
    plus = "M12.4 5.2 H19.6 V12.4 H26.8 V19.6 H19.6 V26.8 H12.4 V19.6 H5.2 V12.4 H12.4 Z"
    return svg(glyph([path(plus)], fill="url(#pearl)"))


def s_move(frame=0):
    return svg(glyph([path(FOUR)]))


def s_allscroll(frame=0):
    dot = ('<circle cx="16" cy="16" r="2.4" fill="%s"/><circle cx="16" cy="16" r="1.6" fill="url(#goldbox)"/>'
           '<circle cx="15.4" cy="15.3" r="0.55" fill="#ffffff" opacity="0.9"/>') % NAVY
    return svg(glyph([path(FOUR)], extra=dot))


FINGERS_OPEN = [rect(8.2, 9.6, 3.9, 12, 1.95), rect(12.6, 6.4, 3.9, 15, 1.95), rect(17, 7.2, 3.9, 14.4, 1.95), rect(21.4, 10.4, 3.9, 11.4, 1.95)]


def s_grab(frame=0):
    palm = rect(8.2, 15.4, 17.1, 11.8, 5.2)
    thumb = path("M8.6 19.4 L5.2 15 C4.4 13.9 5.2 12.4 6.5 12.6 C7.3 12.7 7.8 13.2 8.4 14 L10.6 17.4 Z")
    return svg(glyph(FINGERS_OPEN + [palm, thumb], fill="url(#pearl)"))


def s_grabbing(frame=0):
    fist = rect(7.4, 13.2, 18.6, 13.8, 6)
    knuckles = [circle(10.8, 13.6, 2.7), circle(15.2, 12.6, 2.9), circle(19.6, 12.8, 2.9), circle(23.2, 14.2, 2.6)]
    thumb = path("M8.2 22.2 L5.6 19 C4.9 18 5.7 16.8 6.8 17 C7.6 17.2 8 17.6 8.6 18.3 L10.4 20.6 Z")
    lines = '<path d="M13 15.4 V18.6 M17.4 15.2 V18.6 M21.6 15.8 V18.8" fill="none" stroke="#7aa6cc" stroke-width="0.9" stroke-linecap="round"/>'
    return svg(glyph([fist] + knuckles + [thumb], fill="url(#pearl)", extra=lines))


def s_notallowed(frame=0):
    ring = stroked(circle(16, 16, 9.4), 4.4)
    bar = stroked(path("M9.4 22.6 L22.6 9.4"), 4.4)
    return svg(glyph([ring, bar], fill="url(#coral)", wall="url(#wallred)"))


def s_copy(frame=0):
    return with_badge(lambda colour: '<path d="M0 -3.4 V3.4 M-3.4 0 H3.4" stroke="%s" stroke-width="2.1" stroke-linecap="round"/>' % colour)


def s_alias(frame=0):
    return with_badge(lambda colour: ('<path d="M-3.2 3 C-3.2 -0.4 -1.5 -1.7 1.5 -1.7 M-0.9 -4.2 L1.6 -1.7 L-0.9 0.8" fill="none" stroke="%s" '
                                      'stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/>' % colour))


def _lens(plus):
    def mark(colour):
        text = '<path d="M9.4 12.2 H14.6" stroke="%s" stroke-width="1.8" stroke-linecap="round"/>' % colour
        if plus:
            text += '<path d="M12 9.6 V14.8" stroke="%s" stroke-width="1.8" stroke-linecap="round"/>' % colour
        return text
    handle = glyph([stroked(path("M18.4 17.6 L25.4 24.6"), 3.6)], fill="url(#gold)", wall="url(#wallgold)", edge=0.8, sheen=False)
    glass = '<circle cx="12" cy="12.2" r="5.6" fill="#e6f6ff" opacity="0.8"/>' + GLINT % (9.0, 8.8) + mark(NAVY)
    ring = glyph([stroked(circle(12, 12.2, 6.9), 2.7)], fill="url(#face)", extra=glass, shadow=False)
    return svg(handle + ring)


def s_zoomin(frame=0):
    return _lens(True)


def s_zoomout(frame=0):
    return _lens(False)


def s_ew(frame=0):
    return svg(glyph([path(EW)]))


def s_ns(frame=0):
    return svg(glyph([path(EW)], turn="rotate(90 16 16)"))


def s_nesw(frame=0):
    return svg(glyph([path(EW)], turn="rotate(-45 16 16)"))


def s_nwse(frame=0):
    return svg(glyph([path(EW)], turn="rotate(45 16 16)"))


def s_col(frame=0):
    return svg(glyph([path(EW_SHORT), rect(14.4, 5.4, 3.2, 21.2, 1.4)]))


def s_row(frame=0):
    return svg(glyph([path(EW_SHORT), rect(14.4, 5.4, 3.2, 21.2, 1.4)], turn="rotate(90 16 16)"))


def s_dnd_ask(frame=0):
    return s_help(frame)


def s_right(frame=0):
    # the arrow turned the other way (a few programs ask for it for menus)
    return svg(arrow_layers(turn="translate(32 0) scale(-1 1)", glint=(32 - 7.3, 6.6)))


def s_up(frame=0):
    return svg(glyph([path("M16 3 L24 14.4 H19 V28.6 H13 V14.4 H8 Z")], extra=GLINT % (12.6, 10.4)))


# name -> (picture, hot spot, frames)
SHAPES = {
    "default": (s_arrow, TIP, 1),
    "pointer": (s_hand, (13.7, 3.6), 1),
    "text": (s_text, (16, 16), 1),
    "vertical-text": (s_vtext, (16, 16), 1),
    "wait": (s_wait, (16, 16), FRAMES),
    "progress": (s_progress, TIP, FRAMES),
    "help": (s_help, TIP, 1),
    "context-menu": (s_context, TIP, 1),
    "crosshair": (s_crosshair, (16, 16), 1),
    "cell": (s_cell, (16, 16), 1),
    "move": (s_move, (16, 16), 1),
    "all-scroll": (s_allscroll, (16, 16), 1),
    "grab": (s_grab, (16, 16), 1),
    "grabbing": (s_grabbing, (16, 16), 1),
    "not-allowed": (s_notallowed, (16, 16), 1),
    "copy": (s_copy, TIP, 1),
    "alias": (s_alias, TIP, 1),
    "zoom-in": (s_zoomin, (12, 12.2), 1),
    "zoom-out": (s_zoomout, (12, 12.2), 1),
    "ew-resize": (s_ew, (16, 16), 1),
    "ns-resize": (s_ns, (16, 16), 1),
    "nesw-resize": (s_nesw, (16, 16), 1),
    "nwse-resize": (s_nwse, (16, 16), 1),
    "col-resize": (s_col, (16, 16), 1),
    "row-resize": (s_row, (16, 16), 1),
    "right_ptr": (s_right, (27.2, 2.8), 1),
    "center_ptr": (s_up, (16, 3), 1),
}

# every other name a program may ask for -> the shape it gets. The names are the ones the standard of the
# desktop uses (as the web's pointer names), the old names of the X system, and what toolkits make of them.
ALIASES = {
    "default": ["left_ptr", "arrow", "top_left_arrow", "dnd-none", "dnd_none", "draft_large", "draft_small", "X_cursor"],
    "pointer": ["hand2", "hand1", "hand", "pointing_hand", "link"],
    "text": ["xterm", "ibeam"],
    "vertical-text": ["vertical_text"],
    "wait": ["watch", "clock"],
    "progress": ["left_ptr_watch", "half-busy", "left_ptr_wait"],
    "help": ["question_arrow", "whats_this", "left_ptr_help", "dnd-ask", "dnd_ask"],
    "context-menu": ["context_menu"],
    "crosshair": ["cross", "tcross", "cross_reverse", "diamond_cross"],
    "cell": ["plus"],
    "move": ["fleur", "size_all", "all-resize", "all_resize"],
    "all-scroll": ["all_scroll"],
    "grab": ["openhand", "hand_open"],
    "grabbing": ["closedhand", "fist", "dnd-move", "dnd_move"],
    "not-allowed": ["crossed_circle", "forbidden", "circle", "no-drop", "no_drop", "not_allowed"],
    "copy": ["dnd-copy", "dnd_copy"],
    "alias": ["dnd-link", "dnd_link"],
    "zoom-in": ["zoom_in"],
    "zoom-out": ["zoom_out"],
    "ew-resize": ["e-resize", "w-resize", "h_double_arrow", "sb_h_double_arrow", "size_hor", "left_side", "right_side",
                  "e_resize", "w_resize", "ew_resize"],
    "ns-resize": ["n-resize", "s-resize", "v_double_arrow", "sb_v_double_arrow", "size_ver", "top_side", "bottom_side",
                  "n_resize", "s_resize", "ns_resize"],
    "nesw-resize": ["ne-resize", "sw-resize", "fd_double_arrow", "size_bdiag", "top_right_corner", "bottom_left_corner",
                    "ne_resize", "sw_resize", "nesw_resize"],
    "nwse-resize": ["nw-resize", "se-resize", "bd_double_arrow", "size_fdiag", "top_left_corner", "bottom_right_corner",
                    "nw_resize", "se_resize", "nwse_resize"],
    "col-resize": ["split_h", "col_resize", "sb_h_double_arrow_split"],
    "row-resize": ["split_v", "row_resize", "sb_v_double_arrow_split"],
}
# names that would be listed twice above (the same file written once)
for _name in ("sb_h_double_arrow_split", "sb_v_double_arrow_split"):
    ALIASES["col-resize"] = [n for n in ALIASES["col-resize"] if n != _name]
    ALIASES["row-resize"] = [n for n in ALIASES["row-resize"] if n != _name]


def all_names():
    names = []
    for key in SHAPES:
        names.append(key)
        names.extend(ALIASES.get(key, []))
    return names


# ---- turning a drawing into pixels -----------------------------------------------------------------------------

def picture_size(size):
    """The side of the picture, in pixels, of a pointer of the nominal size."""
    return int(round(size * CANVAS / 32.0))


def render(svg_text, size):
    """-> a PIL image (RGBA, straight colours) of the drawing for the nominal size: picture_size(size) pixels square"""
    pixels = picture_size(size)
    svg_text = svg_text.replace("@SS@", "%.3f" % (3.0 * pixels / CANVAS))
    result = subprocess.run(["rsvg-convert", "-w", str(pixels), "-h", str(pixels), "-f", "png"],
                            input=svg_text.encode("utf-8"), capture_output=True)
    if result.returncode != 0:
        raise SystemExit("rsvg-convert failed: %s" % result.stderr.decode("utf-8", "replace")[:300])
    return Image.open(io.BytesIO(result.stdout)).convert("RGBA")


def premultiplied(image):
    """The bytes of the X pointer format: B, G, R, A for each pixel, colours already multiplied by the opacity."""
    r, g, b, a = image.split()
    r, g, b = ImageChops.multiply(r, a), ImageChops.multiply(g, a), ImageChops.multiply(b, a)
    return Image.merge("RGBA", (b, g, r, a)).tobytes()


def xcursor(pictures):
    """pictures: [(nominal size, width, height, xhot, yhot, delay, bytes)] -> the file's bytes"""
    header = 16
    toc = 12 * len(pictures)
    offset = header + toc
    chunks = []
    table = []
    for nominal, w, h, xh, yh, delay, data in pictures:
        table.append(struct.pack("<III", 0xFFFD0002, nominal, offset))
        chunk = struct.pack("<IIIIIIIII", 36, 0xFFFD0002, nominal, 1, w, h, xh, yh, delay) + data
        chunks.append(chunk)
        offset += len(chunk)
    return b"Xcur" + struct.pack("<III", header, 0x10000, len(pictures)) + b"".join(table) + b"".join(chunks)


def make_file(name_of_shape):
    function, (hx, hy), frames = SHAPES[name_of_shape]
    pictures = []
    for size in SIZES:
        for frame in range(frames):
            image = render(function(frame), size)
            side = image.width
            xh = min(side - 1, max(0, int(round(hx * side / CANVAS))))
            yh = min(side - 1, max(0, int(round(hy * side / CANVAS))))
            pictures.append((size, side, side, xh, yh, FRAME_MS if frames > 1 else 0, premultiplied(image)))
    return xcursor(pictures)


# index.theme: what a name that this set has not got falls back to (the system's older, plain pointers).
INDEX = """[Icon Theme]
Name=Personal OS
Comment=The mouse pointers of Personal OS: sky blue and light gold, a light rim and a soft shadow
Inherits=Adwaita
"""

# cursor.theme: what "the system's own set" is made to point at (update-alternatives, in the package's install
# script, makes /usr/share/icons/default/index.theme this file). A program that asks for the default set reads
# it and is sent on to the set named here: this one.
CURSOR = """[Icon Theme]
Name=Personal OS
Inherits=PersonalOS
"""


def write_theme(folder):
    cursors = os.path.join(folder, "cursors")
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(cursors)
    for key in SHAPES:
        data = make_file(key)
        for name in [key] + ALIASES.get(key, []):
            with open(os.path.join(cursors, name), "wb") as fh:
                fh.write(data)
    for name, text in (("index.theme", INDEX), ("cursor.theme", CURSOR)):
        with open(os.path.join(folder, name), "w") as fh:
            fh.write(text)


def write_svgs(folder):
    os.makedirs(folder, exist_ok=True)
    for key, (function, _hot, _frames) in SHAPES.items():
        with open(os.path.join(folder, key + ".svg"), "w") as fh:
            fh.write(function(0).replace("@SS@", "3.000") + "\n")


def sheet(path_out):
    """Every pointer, large, on a dark and on a light ground, with its name."""
    cell = 112
    per_row = 7
    keys = list(SHAPES)
    rows = (len(keys) + per_row - 1) // per_row
    width, height = cell * per_row, cell * rows * 2 + 8
    image = Image.new("RGBA", (width, height), (0, 0, 0, 255))
    draw = ImageDraw.Draw(image)
    for band, ground in enumerate(((17, 27, 44, 255), (236, 241, 247, 255))):
        top = band * (cell * rows + 4)
        draw.rectangle((0, top, width, top + cell * rows), fill=ground)
        for index, key in enumerate(keys):
            function, (hx, hy), _frames = SHAPES[key]
            picture = render(function(0), 64)
            x = (index % per_row) * cell + (cell - picture.width) // 2
            y = top + (index // per_row) * cell + 8
            image.alpha_composite(picture, (x, y))
            px, py = x + int(round(hx * picture.width / CANVAS)), y + int(round(hy * picture.width / CANVAS))
            draw.ellipse((px - 2, py - 2, px + 2, py + 2), outline=(255, 80, 80, 255))
            draw.text(((index % per_row) * cell + 6, top + (index // per_row) * cell + 84), key,
                      fill=(200, 215, 235, 255) if band == 0 else (30, 45, 70, 255))
    image.convert("RGB").save(path_out)


def main(argv):
    parser = argparse.ArgumentParser(description="Draw the pointers of Personal OS.")
    parser.add_argument("--theme", metavar="DIR")
    parser.add_argument("--svg", metavar="DIR")
    parser.add_argument("--sheet", metavar="FILE")
    options = parser.parse_args(argv)
    if Image is None:
        print("make-cursors: python3 with PIL is needed", file=sys.stderr)
        return 3
    if shutil.which("rsvg-convert") is None:
        print("make-cursors: rsvg-convert is needed", file=sys.stderr)
        return 3
    if not (options.theme or options.svg or options.sheet):
        parser.print_usage(sys.stderr)
        return 2
    if options.svg:
        write_svgs(options.svg)
    if options.sheet:
        sheet(options.sheet)
    if options.theme:
        write_theme(options.theme)
        print("%d shapes, %d names written to %s" % (len(SHAPES), len(all_names()), options.theme))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
