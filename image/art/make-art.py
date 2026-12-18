#!/usr/bin/env python3
"""Draw the pictures of the Personal OS look ("Dawn") and put them in the image.

Usage: python3 image/art/make-art.py

Everything is drawn here as SVG text and turned into PNG or JPEG files, which
are what the image ships (so the running system needs no SVG library for
them). The results are kept in the repository; run this again only after
changing a drawing. Needs rsvg-convert (librsvg2-bin), convert (ImageMagick),
pango-view (libpango1.0-bin or pango1.0-tools) and the Inter font.

  panel icons      -> usr/share/personal-os/shell/NAME.png
  window buttons   -> usr/share/themes/PersonalOS/labwc/BUTTON-STATE.png
  program icons    -> usr/share/icons/hicolor/SIZExSIZE/apps/NAME.png
  wallpaper        -> usr/share/personal-os/wallpaper.jpg   (from wallpaper.svg)
  installer        -> etc/calamares/branding/personal-os/{logo,welcome,slide1}.png
  start-up picture -> usr/share/plymouth/themes/personal-os/*.png
  the mark alone   -> usr/share/personal-os/mark.png   (login screen)
  boot-menu picture -> image/bootloaders/splash.svg     (menus of the USB stick)
"""
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "config", "includes.chroot")
TEXT, MUTED, INK = "#eef3fa", "#95a5bf", "#0b1a2b"
SKY, GOLD, CORAL, WARN, GOOD, BAD = "#6cc4ff", "#f2d48a", "#ff6f5e", "#ffc23d", "#5fd38d", "#ff5c5c"
# The round button (the mark) is sky blue at the top left and light gold at the bottom right, like a dawn sky.
ORB = (("0", "#4fb0f8"), ("0.5", "#8fd0ff"), ("0.78", "#f8e6b0"), ("1", "#f0c96f"))


def orb_gradient(name="g"):
    return ('<linearGradient id="%s" x1="0" y1="0" x2="1" y2="1">%s</linearGradient>'
            % (name, "".join('<stop offset="%s" stop-color="%s"/>' % stop for stop in ORB)))


def svg(body, extra=""):
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" '
            'stroke-linecap="round" stroke-linejoin="round" stroke-width="1.7" %s>%s</svg>' % (extra, body))


def line(body, colour=TEXT):
    return svg(body, 'stroke="%s"' % colour)


def tile(a, b, glyph, gradient=None):
    """A program's picture: a rounded square, in a gradient from a to b (or the finished gradient given)."""
    gradient = gradient or ('<linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="%s"/>'
                            '<stop offset="1" stop-color="%s"/></linearGradient>' % (a, b))
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="128" height="128" viewBox="0 0 128 128">'
            '<defs>%s</defs><rect x="8" y="8" width="112" height="112" rx="30" fill="url(#g)"/>%s</svg>' % (gradient, glyph))


# The battery: the outline (light), and in it the charge, a bar from the left that is as long as the charge. See SHELL_BATTERY below.
BATTERY = '<rect x="3" y="8" width="16" height="8" rx="2.2"/><path d="M21 10.8v2.4"/>'
BAR_LEFT, BAR_LONG, BAR_TOP, BAR_HIGH = 4.4, 13.2, 9.4, 5.2
BOLT = "M12.5 9.6 9.1 12.8h2l-1 1.6 3.4-3.2h-2z"
TICK = '<path d="M8.9 12.1l1.9 1.9 3.9-4" stroke-width="1.5" stroke="%s"/>' % INK


def charge(level):
    """what is in the battery: a bar from the left, as long as the level (0 to 100) says, green while there is more than a
    fifth and red from a fifth down; a thin sliver at 0, so that an empty battery is still seen to be a battery that says so"""
    width = BAR_LONG * level / 100.0 if level else 0.9
    return ('<rect x="%s" y="%s" width="%.2f" height="%s" rx="%.2f" fill="%s" stroke="none"/>'
            % (BAR_LEFT, BAR_TOP, width, BAR_HIGH, min(0.9, width / 2), GOOD if level > 20 else BAD))


def mark(level, colour):
    """the bolt of the charger over the bar: in the colour of the state where it lies over the dark of the battery, and dark
    where it lies over the bar (the green or the red), so that it is seen on both, even when the picture is as small as a button"""
    width = BAR_LONG * level / 100.0 if level else 0.9
    return ('<defs><clipPath id="bar"><rect x="%s" y="%s" width="%.2f" height="%s"/></clipPath></defs>'
            '<path d="%s" fill="%s" stroke="none"/><path d="%s" fill="%s" stroke="none" clip-path="url(#bar)"/>'
            % (BAR_LEFT, BAR_TOP, width, BAR_HIGH, BOLT, colour, BOLT, INK))


# A dial: what is using the computer (the rail's button and the one at the left of every window's title)
DIAL = '<path d="M4.6 16.4a8.4 8.4 0 1 1 14.8 0"/><path d="M12 14.2l3.6-4.4"/><circle cx="12" cy="14.6" r="1.1" fill="%s"/>'
WAVES = '<path d="M3.5 9.5a12.5 12.5 0 0 1 17 0M6.6 12.9a8 8 0 0 1 10.8 0M9.6 16.2a3.6 3.6 0 0 1 4.8 0'
SPEAKER = '<path d="M4 10v4h3.2l4.3 3.6V6.4L7.2 10z'

# The panel's icons. "orb" is the mark: a person (a dot over an arc) on a sky of blue and gold.
SHELL = {
    "orb": svg('<defs>%s</defs>'
               '<circle cx="12" cy="12" r="11" fill="url(#g)"/><circle cx="12" cy="8.6" r="2.5" fill="%s"/>'
               '<path d="M6.6 17.2a5.4 5.4 0 0 1 10.8 0" stroke="%s" stroke-width="2.3"/>' % (orb_gradient(), INK, INK)),
    "files": line('<path d="M3.5 7.5a2 2 0 0 1 2-2h3.6l2 2.2h7.4a2 2 0 0 1 2 2v7.8a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z"/>'),
    "web": line('<circle cx="12" cy="12" r="8.5"/>'
                '<path d="M3.5 12h17M12 3.5c2.6 2.4 2.6 14.6 0 17M12 3.5c-2.6 2.4-2.6 14.6 0 17"/>'),
    "terminal": line('<rect x="3.5" y="5" width="17" height="14" rx="3"/><path d="M7.5 10l2.5 2-2.5 2M12.5 14.5h4"/>'),
    "net-wired": line('<rect x="9" y="3.5" width="6" height="5" rx="1.2"/><rect x="3.5" y="15.5" width="6" height="5" rx="1.2"/>'
                      '<rect x="14.5" y="15.5" width="6" height="5" rx="1.2"/><path d="M12 8.5V12M6.5 15.5V12h11v3.5"/>'),
    "net-wifi": line(WAVES + '"/><circle cx="12" cy="19" r="0.6" fill="%s"/>' % TEXT),
    "net-off": line(WAVES + 'M4.5 4.5l15 15"/>', MUTED),
    "vol": line(SPEAKER + 'M15 9.2a4 4 0 0 1 0 5.6M17.6 6.6a7.6 7.6 0 0 1 0 10.8"/>'),
    "vol-muted": line(SPEAKER + 'M15.5 9.5l5 5M20.5 9.5l-5 5"/>', MUTED),
    # the battery: see below, after this list (a picture for every tenth of the charge, in four kinds)
    "power": line('<path d="M12 3.5v8M7 6.2a8 8 0 1 0 10 0"/>'),
    "settings": line('<path d="M4 7h9M17 7h3M4 12h3M11 12h9M4 17h11M19 17h1"/><circle cx="15" cy="7" r="2"/>'
                     '<circle cx="9" cy="12" r="2"/><circle cx="17" cy="17" r="2"/>'),
    # what is using the computer: calm, memory getting short, memory nearly gone
    "dial": line(DIAL % TEXT),
    "dial-tight": line(DIAL % WARN, WARN),
    "dial-full": line(DIAL % BAD, BAD),
    # updates: ready (a circle with an arrow down), a restart finishes the job (a turning arrow)
    "update": line('<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5v7M8.8 11.8l3.2 3.2 3.2-3.2"/>', SKY),
    "update-restart": line('<path d="M19 12a7 7 0 1 1-2.1-5"/><path d="M19.2 4.8v3.6h-3.6"/>', CORAL),
    # the pages of Settings
    "updates": line('<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5v7M8.8 11.8l3.2 3.2 3.2-3.2"/>'),
    "apps": line('<rect x="4" y="4" width="6.5" height="6.5" rx="1.8"/><rect x="13.5" y="4" width="6.5" height="6.5" rx="1.8"/>'
                 '<rect x="4" y="13.5" width="6.5" height="6.5" rx="1.8"/><rect x="13.5" y="13.5" width="6.5" height="6.5" rx="1.8"/>'),
    "screen": line('<rect x="3.5" y="5" width="17" height="11.5" rx="2.5"/><path d="M9 20h6M12 16.5V20"/>'),
    "look": line('<path d="M12 3.5c3.2 3.9 5.6 6.6 5.6 9.6a5.6 5.6 0 0 1-11.2 0c0-3 2.4-5.700 5.6-9.600z"/>'
                 '<path d="M9.300 13.800a2.800 2.800 0 0 0 2.300 2.700"/>'),
    # a picture in a frame: a sun and two mountains (cut off at the inside of the frame)
    "wallpaper": line('<defs><clipPath id="c"><rect x="4.4" y="5.9" width="15.2" height="12.2" rx="2.2"/></clipPath></defs>'
                      '<rect x="3.5" y="5" width="17" height="14" rx="3"/><circle cx="8.8" cy="9.8" r="1.5"/>'
                      '<path d="M2.5 20l7.3-7.3 4 4M12.2 15.5l3.3-3.3 6 6" clip-path="url(#c)"/>'),
    # a clock: a round face with the two hands
    "clock": line('<circle cx="12" cy="12" r="8.5"/><path d="M12 7.2V12l3.200 1.900"/>'),
    "about": line('<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5.500"/><circle cx="12" cy="7.800" r="0.700" fill="%s"/>' % TEXT),
    "lock-small": line('<rect x="6" y="11" width="12" height="9" rx="2.5"/><path d="M8.500 11V8.500a3.500 3.500 0 0 1 7 0V11"/>', MUTED),
    # a mouse (the page of Settings with the speed of the pointer): the body, the line between its buttons, the wheel
    "mouse": line('<rect x="6.5" y="3" width="11" height="18" rx="5.5"/><path d="M12 3v6.500M6.500 9.500h11"/>'),
    # Bluetooth (its page of Settings): the plain shape of a letter that is a knot of two arrows
    "bluetooth": line('<path d="M7 7.500l10 9-5 4.500V3l5 4.500-10 9"/>'),
    # what a Bluetooth device can be (the page's list): headphones, a keyboard, a phone
    "headphones": line('<path d="M4.500 14.500v-2.500a7.500 7.500 0 0 1 15 0v2.500"/><rect x="3.500" y="13.500" width="4" height="7" rx="1.700"/>'
                       '<rect x="16.500" y="13.500" width="4" height="7" rx="1.700"/>'),
    "keyboard": line('<rect x="3" y="6.500" width="18" height="11" rx="2.500"/><path d="M7 10.200h1.200M10.700 10.200h1.200M14.400 10.200h1.200"/>'
                     '<path d="M8 14h8"/>'),
    "phone": line('<rect x="7" y="3" width="10" height="18" rx="2.600"/><path d="M10.500 17.800h3"/>'),
}

# The battery. The outline is light; in it lies the charge, a bar from the left that is as long as the charge, in steps of a
# tenth: green while there is more than a fifth and red from a fifth down (personal-os-battery gives the same steps, level_of).
# With the charger a mark lies over the bar: a bolt (charging), a tick (full), or, in an amber outline (connected, and nothing
# goes in) or a red one (connected, and still going down), a bolt. The names say what is in the picture:
#   battery-60       on battery, a charge of about 60 percent      battery-chg-60   charging
#   battery-hold-60  connected, and nothing goes in                battery-weak-60  connected, and still going down
#   battery-full     connected, and full (a tick on a full bar)    battery          the picture for "no word yet"
for _level in range(0, 101, 10):
    SHELL["battery-%d" % _level] = line(BATTERY + charge(_level))
    SHELL["battery-chg-%d" % _level] = line(BATTERY + charge(_level) + mark(_level, TEXT))
    SHELL["battery-hold-%d" % _level] = line(BATTERY + charge(_level) + mark(_level, WARN), WARN)
    SHELL["battery-weak-%d" % _level] = line(BATTERY + charge(_level) + mark(_level, BAD), BAD)
SHELL["battery-full"] = line(BATTERY + charge(100) + TICK)
SHELL["battery"] = SHELL["battery-50"]

# The three window buttons: a bar (put away), a ring (full size), a dot (close).
BUTTONS = {
    "close": svg('<circle cx="12" cy="12" r="6.2" fill="%s"/>' % CORAL),
    "close_hover": svg('<circle cx="12" cy="12" r="7.4" fill="%s"/>'
                       '<path d="M9.6 9.6l4.8 4.8M14.4 9.6l-4.8 4.8" stroke="%s" stroke-width="1.6"/>' % (CORAL, INK)),
    "max": svg('<circle cx="12" cy="12" r="5.4" stroke="%s" stroke-width="1.8"/>' % MUTED),
    "max_hover": svg('<circle cx="12" cy="12" r="5.4" stroke="%s" stroke-width="1.8"/>' % TEXT),
    "iconify": svg('<rect x="6.2" y="10.7" width="11.6" height="2.6" rx="1.3" fill="%s"/>' % MUTED),
    "iconify_hover": svg('<rect x="6.2" y="10.7" width="11.6" height="2.6" rx="1.3" fill="%s"/>' % TEXT),
}
# and, at the left of the title, the dial that opens "Apps and memory"
BUTTONS["menu"] = line(DIAL % MUTED, MUTED)
BUTTONS["menu_hover"] = line(DIAL % SKY, SKY)
BUTTONS["max_toggled"] = BUTTONS["max"]
BUTTONS["max_toggled_hover"] = BUTTONS["max_hover"]

SLIDERS = ('<path d="M34 46h34M84 46h10M34 64h10M60 64h34M34 82h38M88 82h6" stroke="#fff" stroke-width="7" stroke-linecap="round"/>'
           '<circle cx="76" cy="46" r="8" fill="#fff"/><circle cx="52" cy="64" r="8" fill="#fff"/><circle cx="80" cy="82" r="8" fill="#fff"/>')
APPS = {
    "personal-os": tile(None, None, '<circle cx="64" cy="47" r="13" fill="%s"/><path d="M36 92a28 28 0 0 1 56 0" '
                        'fill="none" stroke="%s" stroke-width="12" stroke-linecap="round"/>' % (INK, INK), orb_gradient()),
    "personal-os-files": tile("#ffd15c", "#ff9a3d",
                              '<path d="M30 46a8 8 0 0 1 8-8h16l8 9h28a8 8 0 0 1 8 8v29a8 8 0 0 1-8 8H38a8 8 0 0 1-8-8z" fill="#fff"/>'
                              '<path d="M30 58h68" stroke="#ff9a3d" stroke-opacity="0.55" stroke-width="4"/>'),
    "personal-os-terminal": tile("#2b3a5c", "#121b2c",
                                 '<path d="M38 50l16 14-16 14" fill="none" stroke="%s" stroke-width="8" stroke-linecap="round" '
                                 'stroke-linejoin="round"/><path d="M64 80h26" stroke="%s" stroke-width="8" stroke-linecap="round"/>' % (GOOD, TEXT)),
    "personal-os-web": tile("#5ab4ff", "#3a6bff",
                            '<circle cx="64" cy="64" r="30" fill="none" stroke="#fff" stroke-width="6"/><path d="M34 64h60M64 34'
                            'c11 9 11 51 0 60M64 34c-11 9-11 51 0 60" fill="none" stroke="#fff" stroke-width="6" stroke-linecap="round"/>'),
    "personal-os-settings": tile("#8fa0bd", "#566383", SLIDERS),
    # the viewer: a framed picture, a sun over two hills
    "personal-os-view": tile("#55e0d0", "#1c97b0",
                             '<rect x="30" y="38" width="68" height="52" rx="9" fill="none" stroke="#fff" stroke-width="6"/>'
                             '<circle cx="50" cy="56" r="6" fill="#fff"/>'
                             '<path d="M37 84l17-17 11 11 10-10 16 16" fill="none" stroke="#fff" stroke-width="6" '
                             'stroke-linecap="round" stroke-linejoin="round"/>'),
    # Notepad: a light sheet with written lines, the last one short
    "personal-os-notepad": tile("#f4f7fb", "#b9c6dc",
                                '<path d="M40 44h48M40 60h48M40 76h48M40 92h28" fill="none" stroke="#3a5a8c" stroke-width="7" '
                                'stroke-linecap="round"/>'),
    "personal-os-tasks": tile("#3ccf91", "#1f8f6b",
                              '<path d="M34 84a34 34 0 1 1 60 0" fill="none" stroke="#fff" stroke-width="8" stroke-linecap="round"/>'
                              '<path d="M64 76l15-19" stroke="#fff" stroke-width="8" stroke-linecap="round"/>'
                              '<circle cx="64" cy="78" r="7" fill="#fff"/>'),
    # a USB stick: the plug with its two contacts, the body with a hole for a cord
    "personal-os-usb": tile("#a58bff", "#5b4fd6",
                            '<rect x="52" y="22" width="24" height="28" rx="5" fill="none" stroke="#fff" stroke-width="6"/>'
                            '<rect x="58" y="30" width="5" height="9" rx="1.5" fill="#fff"/><rect x="66" y="30" width="5" height="9" rx="1.5" fill="#fff"/>'
                            '<rect x="42" y="50" width="44" height="58" rx="12" fill="#fff"/><circle cx="64" cy="88" r="6" fill="#5b4fd6"/>'),
    # the Command Prompt: a black window with a grey bar on top, and in it the writing "C:\>" and the bar of the cursor (all drawn as lines)
    "personal-os-cmd": tile("#8d95a3", "#383e49",
                            '<rect x="22" y="32" width="84" height="64" rx="9" fill="#0c0c0c" stroke="#e4e7ec" stroke-width="3"/>'
                            '<path d="M22 47h84" stroke="#e4e7ec" stroke-width="3"/>'
                            '<circle cx="32" cy="39.500" r="2.200" fill="#e4e7ec"/><circle cx="40" cy="39.500" r="2.200" fill="#e4e7ec"/>'
                            '<circle cx="48" cy="39.500" r="2.200" fill="#e4e7ec"/>'
                            '<g fill="none" stroke="#cccccc" stroke-width="4" stroke-linecap="round" stroke-linejoin="round">'
                            '<path d="M44 62a8 8 0 1 0 0 13"/><path d="M62 61l7 15"/><path d="M74 61l9 7-9 7"/><path d="M88 77h10"/></g>'
                            '<circle cx="54" cy="64.500" r="2.200" fill="#cccccc"/><circle cx="54" cy="74" r="2.200" fill="#cccccc"/>'),
    # PowerShell: a blue window with a light bar on top (three dots), and in it a sign ">", a short bar and a line of "words"
    "personal-os-powershell": tile("#4a8bf0", "#133a8f",
                                   '<rect x="22" y="32" width="84" height="64" rx="9" fill="#012456" stroke="#e4e7ec" stroke-width="3"/>'
                                   '<path d="M22 47h84" stroke="#e4e7ec" stroke-width="3"/>'
                                   '<circle cx="32" cy="39.500" r="2.200" fill="#e4e7ec"/><circle cx="40" cy="39.500" r="2.200" fill="#e4e7ec"/>'
                                   '<circle cx="48" cy="39.500" r="2.200" fill="#e4e7ec"/>'
                                   '<g fill="none" stroke="#eeedf0" stroke-width="4" stroke-linecap="round" stroke-linejoin="round">'
                                   '<path d="M36 61l12 9-12 9"/><path d="M56 82h20"/></g>'
                                   '<path d="M58 62h36" stroke="#6fa8ff" stroke-width="4" stroke-linecap="round"/>'
                                   '<path d="M58 71h24" stroke="#6fa8ff" stroke-opacity="0.55" stroke-width="4" stroke-linecap="round"/>'),
    # the power button (Power off in the Start menu): a ring that is open at the top, and a bar standing in the opening
    "personal-os-power": tile("#ff8f7a", "#d93d5f",
                              '<path d="M44.700 47a30 30 0 1 0 38.600 0" fill="none" stroke="#fff" stroke-width="8" stroke-linecap="round"/>'
                              '<path d="M64 30v36" stroke="#fff" stroke-width="8" stroke-linecap="round"/>'),
    # a PC program (what the Start menu shows for a program that was installed in the .exe drive): a window with its three
    # dots, a picture and two lines of words
    "personal-os-pc-program": tile("#ff918c", "#d3427c",
                                   '<rect x="28" y="36" width="72" height="56" rx="9" fill="#fff"/>'
                                   '<circle cx="37" cy="46" r="3" fill="#d3427c"/><circle cx="45" cy="46" r="3" fill="#d3427c"/>'
                                   '<circle cx="53" cy="46" r="3" fill="#d3427c"/>'
                                   '<path d="M28 56h72" stroke="#d3427c" stroke-opacity="0.22" stroke-width="3"/>'
                                   '<rect x="35" y="64" width="18" height="18" rx="5" fill="#d3427c"/>'
                                   '<path d="M62 69h28M62 78h19" stroke="#d3427c" stroke-width="5.5" stroke-linecap="round"/>'),
}
# Names other programs ask for; the general icon theme has no picture for them.
ALIASES = {"system-file-manager": "personal-os-files", "utilities-terminal": "personal-os-terminal",
           "web-browser": "personal-os-web", "preferences-system": "personal-os-settings",
           "system-software-install": "personal-os"}


def scene(width, height, words=""):
    """The sky of the wallpaper (blue, with a pale gold sun coming up at the right), and optionally a line
    of words at the left: the pictures of the installer."""
    cx, cy, r = width * 0.80, height * 1.08, height * 0.66
    rings = "".join('<circle cx="%.0f" cy="%.0f" r="%.0f" fill="none" stroke="#ffffff" stroke-opacity="%.2f" stroke-width="1.5"/>'
                    % (cx, cy, r * k, o) for k, o in ((1.9, 0.10), (1.6, 0.15), (1.3, 0.24)))
    text = ('<text x="%.0f" y="%.0f" font-family="Inter Variable, Inter, sans-serif" font-weight="700" '
            'font-size="%.0f" fill="%s">%s</text>' % (width * 0.07, height * 0.38, height * 0.16, TEXT, words)) if words else ""
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d"><defs>'
            '<linearGradient id="sky" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#0b2350"/>'
            '<stop offset="0.45" stop-color="#1a54a0"/><stop offset="0.8" stop-color="#4aa3ea"/>'
            '<stop offset="1" stop-color="#8fd0f7"/></linearGradient>'
            '<radialGradient id="cool" cx="0.1" cy="0.05" r="0.7"><stop offset="0" stop-color="#3a86d8" stop-opacity="0.40"/>'
            '<stop offset="1" stop-color="#3a86d8" stop-opacity="0"/></radialGradient>'
            '<radialGradient id="glow" cx="0.5" cy="0.5" r="0.5"><stop offset="0" stop-color="#fff3c8" stop-opacity="0.80"/>'
            '<stop offset="0.4" stop-color="#fbe3a2" stop-opacity="0.34"/><stop offset="1" stop-color="%s" stop-opacity="0"/>'
            '</radialGradient>'
            '<linearGradient id="sun" x1="0.15" y1="0.1" x2="0.85" y2="0.9"><stop offset="0" stop-color="#fff6d6"/>'
            '<stop offset="0.5" stop-color="#f8e0a0"/><stop offset="1" stop-color="#efc874"/></linearGradient></defs>'
            '<rect width="%d" height="%d" fill="url(#sky)"/><rect width="%d" height="%d" fill="url(#cool)"/>'
            '<circle cx="%.0f" cy="%.0f" r="%.0f" fill="url(#glow)"/>%s<circle cx="%.0f" cy="%.0f" r="%.0f" fill="url(#sun)"/>%s</svg>'
            % (width, height, width, height, GOLD, width, height, width, height, cx, cy, r * 2.3, rings, cx, cy, r, text))


def mark(size, words=""):
    """The mark (a person on a sky of blue and gold), optionally with the name under it."""
    orb = ('<defs>%s</defs>'
           '<circle cx="60" cy="60" r="56" fill="url(#g)"/><circle cx="60" cy="43" r="12.5" fill="%s"/>'
           '<path d="M33 86a27 27 0 0 1 54 0" fill="none" stroke="%s" stroke-width="11.5" stroke-linecap="round"/>'
           % (orb_gradient(), INK, INK))
    if not words:
        return '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 120 120">%s</svg>' % (size, size, orb)
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 360 200">'
            '<g transform="translate(120 0)">%s</g><text x="180" y="176" text-anchor="middle" '
            'font-family="Inter Variable, Inter, sans-serif" font-weight="600" font-size="30" fill="%s">%s</text></svg>'
            % (size, size * 200 // 360, orb, TEXT, words))


def throbber(step, steps):
    """One picture of the turning ring: a faint circle and a bright quarter of it."""
    turn = 360.0 * step / steps
    r = 24
    a0, a1 = math.radians(turn - 90), math.radians(turn)
    x0, y0, x1, y1 = 32 + r * math.cos(a0), 32 + r * math.sin(a0), 32 + r * math.cos(a1), 32 + r * math.sin(a1)
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 64 64" fill="none">'
            '<circle cx="32" cy="32" r="%d" stroke="#2c3b55" stroke-width="5"/>'
            '<path d="M%.2f %.2fA%d %d 0 0 1 %.2f %.2f" stroke="%s" stroke-width="5" stroke-linecap="round"/></svg>'
            % (r, x0, y0, r, r, x1, y1, SKY))


# The pieces the start-up picture needs when it has to ask for a disk's
# password: a lock, the box the dots appear in, one dot, and two small signs.
SPLASH = {
    "lock": ('<svg xmlns="http://www.w3.org/2000/svg" width="34" height="34" viewBox="0 0 34 34" fill="none" stroke="%s" '
             'stroke-width="2.2" stroke-linecap="round"><rect x="8" y="15" width="18" height="13" rx="3.5"/>'
             '<path d="M12 15v-3.5a5 5 0 0 1 10 0V15"/></svg>' % MUTED, 34, 34),
    "entry": ('<svg xmlns="http://www.w3.org/2000/svg" width="300" height="40" viewBox="0 0 300 40">'
              '<rect x="1" y="1" width="298" height="38" rx="12" fill="#131d2d" stroke="#2c3b55" stroke-width="2"/></svg>', 300, 40),
    "bullet": ('<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10" viewBox="0 0 10 10">'
               '<circle cx="5" cy="5" r="4" fill="%s"/></svg>' % TEXT, 10, 10),
    "capslock": ('<svg xmlns="http://www.w3.org/2000/svg" width="24" height="28" viewBox="0 0 24 28" fill="none" stroke="%s" '
                 'stroke-width="2" stroke-linejoin="round"><path d="M12 3l9 10h-5v6H8v-6H3z"/><path d="M8 24h8"/></svg>' % WARN, 24, 28),
    "keyboard": ('<svg xmlns="http://www.w3.org/2000/svg" width="36" height="36" viewBox="0 0 36 36" fill="none" stroke="%s" '
                 'stroke-width="2" stroke-linecap="round"><rect x="4" y="10" width="28" height="16" rx="3.5"/>'
                 '<path d="M9 15h2M14 15h2M19 15h2M24 15h3M9 21h18"/></svg>' % MUTED, 36, 36),
}
THROBBER_STEPS = 30


def name_shapes(points=30, colour=TEXT):
    """-> ("Personal OS" as plain shapes, their width, their height). The
    boot-menu picture is turned into a PNG while the image is built, on a
    machine that does not have the system's font; shapes need no font."""
    out = os.path.join(tempfile.mkdtemp(), "name.svg")     # the ending decides the format
    done = subprocess.run(["pango-view", "--no-display", "--font=Inter Variable Semi-Bold %d" % points,
                           "--text=Personal OS", "--foreground=" + colour, "--background=transparent",
                           "--margin=0", "-o", out], capture_output=True, check=False)
    text = ""
    if os.path.exists(out):
        with open(out, encoding="utf-8") as drawn:
            text = drawn.read()
    shutil.rmtree(os.path.dirname(out), ignore_errors=True)
    head = re.search(r'<svg[^>]*width="(\d+)"[^>]*height="(\d+)"[^>]*>', text)
    if done.returncode != 0 or not head:
        sys.exit("pango-view could not draw the name")
    return text[head.end():text.rindex("</svg>")], int(head.group(1)), int(head.group(2))


def boot_picture():
    """The picture behind the boot menus of the USB stick (640x480, the size
    both menus use): the mark and the name; the menu's lines come below."""
    shapes, width, height = name_shapes()
    return ('<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
            'width="640" height="480" viewBox="0 0 640 480"><defs>%s'
            '<radialGradient id="warm" cx="0.5" cy="0.5" r="0.5"><stop offset="0" stop-color="%s" stop-opacity="0.16"/>'
            '<stop offset="1" stop-color="%s" stop-opacity="0"/></radialGradient></defs>'
            '<rect width="640" height="480" fill="#0d1522"/><circle cx="320" cy="118" r="230" fill="url(#warm)"/>'
            '<circle cx="320" cy="118" r="54" fill="url(#orb)"/><circle cx="320" cy="101.6" r="12" fill="%s"/>'
            '<path d="M294 143a26 26 0 0 1 52 0" fill="none" stroke="%s" stroke-width="11" stroke-linecap="round"/>'
            '<g transform="translate(%.1f 196)">%s</g></svg>'
            % (orb_gradient("orb"), SKY, SKY, INK, INK, 320 - width / 2.0, shapes))


def render(text, size, path, height=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    done = subprocess.run(["rsvg-convert", "-w", str(size), "-h", str(height or size), "-o", path],
                          input=text.encode(), check=False)
    if done.returncode != 0:
        sys.exit("rsvg-convert failed for " + path)


def main():
    for tool in ("rsvg-convert", "convert", "pango-view"):
        if not shutil.which(tool):
            sys.exit(tool + " is needed (packages librsvg2-bin, imagemagick and libpango1.0-bin)")
    shell = os.path.join(ROOT, "usr/share/personal-os/shell")
    theme = os.path.join(ROOT, "usr/share/themes/PersonalOS/labwc")
    icons = os.path.join(ROOT, "usr/share/icons/hicolor")
    for name, text in SHELL.items():
        render(text, 48, os.path.join(shell, name + ".png"))
    for name, text in BUTTONS.items():
        for state in ("active", "inactive"):
            render(text, 48, os.path.join(theme, "%s-%s.png" % (name, state)))
    for size in (48, 64, 128):
        folder = os.path.join(icons, "%dx%d" % (size, size), "apps")
        for name, text in APPS.items():
            render(text, size, os.path.join(folder, name + ".png"))
        for alias, name in ALIASES.items():
            shutil.copyfile(os.path.join(folder, name + ".png"), os.path.join(folder, alias + ".png"))
    brand = os.path.join(ROOT, "etc/calamares/branding/personal-os")
    render(APPS["personal-os"], 256, os.path.join(brand, "logo.png"))
    render(scene(457, 300, "Personal OS"), 457, os.path.join(brand, "welcome.png"), 300)
    render(scene(800, 480), 800, os.path.join(brand, "slide1.png"), 480)
    splash = os.path.join(ROOT, "usr/share/plymouth/themes/personal-os")
    render(mark(360, "Personal OS"), 360, os.path.join(splash, "watermark.png"), 200)
    for step in range(THROBBER_STEPS):
        render(throbber(step, THROBBER_STEPS), 64, os.path.join(splash, "throbber-%04d.png" % (step + 1)))
    for name, (text, width, height) in SPLASH.items():
        render(text, width, os.path.join(splash, name + ".png"), height)
    render(mark(256), 256, os.path.join(ROOT, "usr/share/personal-os/mark.png"))
    with open(os.path.join(HERE, "..", "bootloaders", "splash.svg"), "w", encoding="utf-8") as picture:
        picture.write(boot_picture() + "\n")
    wallpaper = os.path.join(ROOT, "usr/share/personal-os/wallpaper.jpg")
    png = wallpaper + ".png"
    subprocess.run(["rsvg-convert", "-w", "2560", "-h", "1600", os.path.join(HERE, "wallpaper.svg"), "-o", png], check=True)
    subprocess.run(["convert", png, "-strip", "-quality", "90", wallpaper], check=True)
    os.remove(png)
    print("drawn: %d panel icons, %d window buttons, %d program icons (+%d other names), the wallpaper, "
          "3 installer pictures, %d pictures of the start-up screen, the mark, the boot-menu picture"
          % (len(SHELL), len(BUTTONS), len(APPS), len(ALIASES), 1 + THROBBER_STEPS + len(SPLASH)))


if __name__ == "__main__":
    main()
