#!/usr/bin/env python3
"""Draw the pictures of the Personal OS look ("Dawn") and put them in the image.

Usage: python3 image/art/make-art.py

Everything is drawn here as SVG text and turned into PNG or JPEG files, which
are what the image ships (so the running system needs no SVG library for
them). The results are kept in the repository; run this again only after
changing a drawing. Needs rsvg-convert (librsvg2-bin) and convert (ImageMagick).

  panel icons      -> usr/share/personal-os/shell/NAME.png
  window buttons   -> usr/share/themes/PersonalOS/labwc/BUTTON-STATE.png
  program icons    -> usr/share/icons/hicolor/SIZExSIZE/apps/NAME.png
  wallpaper        -> usr/share/personal-os/wallpaper.jpg   (from wallpaper.svg)
  installer        -> etc/calamares/branding/personal-os/{logo,welcome,slide1}.png
"""
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "config", "includes.chroot")
TEXT, MUTED, INK = "#edeff5", "#9097ab", "#14161f"
SUN_A, SUN_B, GOOD, BAD = "#ff6f5e", "#ffc23d", "#5fd38d", "#ff5c5c"


def svg(body, extra=""):
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" '
            'stroke-linecap="round" stroke-linejoin="round" stroke-width="1.7" %s>%s</svg>' % (extra, body))


def line(body, colour=TEXT):
    return svg(body, 'stroke="%s"' % colour)


def tile(a, b, glyph):
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="128" height="128" viewBox="0 0 128 128">'
            '<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="%s"/>'
            '<stop offset="1" stop-color="%s"/></linearGradient></defs>'
            '<rect x="8" y="8" width="112" height="112" rx="30" fill="url(#g)"/>%s</svg>' % (a, b, glyph))


BATTERY = '<rect x="3" y="8" width="16" height="8" rx="2.2"/><path d="M21 10.8v2.4"/>'
WAVES = '<path d="M3.5 9.5a12.5 12.5 0 0 1 17 0M6.6 12.9a8 8 0 0 1 10.8 0M9.6 16.2a3.6 3.6 0 0 1 4.8 0'
SPEAKER = '<path d="M4 10v4h3.2l4.3 3.6V6.4L7.2 10z'

# The panel's icons. "orb" is the mark: a person (a dot over an arc) on the sun.
SHELL = {
    "orb": svg('<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="%s"/>'
               '<stop offset="1" stop-color="%s"/></linearGradient></defs>'
               '<circle cx="12" cy="12" r="11" fill="url(#g)"/><circle cx="12" cy="8.6" r="2.5" fill="%s"/>'
               '<path d="M6.6 17.2a5.4 5.4 0 0 1 10.8 0" stroke="%s" stroke-width="2.3"/>' % (SUN_A, SUN_B, INK, INK)),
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
    "battery": line(BATTERY + '<rect x="5.2" y="10.2" width="8" height="3.6" rx="0.8" fill="%s" stroke="none"/>' % TEXT),
    "battery-charging": line(BATTERY + '<path d="M11.8 9.4l-2.6 3h3.6l-2.6 3" stroke="%s"/>' % GOOD),
    "battery-low": line(BATTERY + '<rect x="5.2" y="10.2" width="2.6" height="3.6" rx="0.8" fill="%s" stroke="none"/>' % BAD),
    "power": line('<path d="M12 3.5v8M7 6.2a8 8 0 1 0 10 0"/>'),
}

# The three window buttons: a bar (put away), a ring (full size), a dot (close).
BUTTONS = {
    "close": svg('<circle cx="12" cy="12" r="6.2" fill="%s"/>' % SUN_A),
    "close_hover": svg('<circle cx="12" cy="12" r="7.4" fill="%s"/>'
                       '<path d="M9.6 9.6l4.8 4.8M14.4 9.6l-4.8 4.8" stroke="%s" stroke-width="1.6"/>' % (SUN_A, INK)),
    "max": svg('<circle cx="12" cy="12" r="5.4" stroke="%s" stroke-width="1.8"/>' % MUTED),
    "max_hover": svg('<circle cx="12" cy="12" r="5.4" stroke="%s" stroke-width="1.8"/>' % TEXT),
    "iconify": svg('<rect x="6.2" y="10.7" width="11.6" height="2.6" rx="1.3" fill="%s"/>' % MUTED),
    "iconify_hover": svg('<rect x="6.2" y="10.7" width="11.6" height="2.6" rx="1.3" fill="%s"/>' % TEXT),
}
BUTTONS["max_toggled"] = BUTTONS["max"]
BUTTONS["max_toggled_hover"] = BUTTONS["max_hover"]

SLIDERS = ('<path d="M34 46h34M84 46h10M34 64h10M60 64h34M34 82h38M88 82h6" stroke="#fff" stroke-width="7" stroke-linecap="round"/>'
           '<circle cx="76" cy="46" r="8" fill="#fff"/><circle cx="52" cy="64" r="8" fill="#fff"/><circle cx="80" cy="82" r="8" fill="#fff"/>')
APPS = {
    "personal-os": tile(SUN_A, SUN_B, '<circle cx="64" cy="47" r="13" fill="%s"/><path d="M36 92a28 28 0 0 1 56 0" '
                        'fill="none" stroke="%s" stroke-width="12" stroke-linecap="round"/>' % (INK, INK)),
    "personal-os-files": tile("#ffd15c", "#ff9a3d",
                              '<path d="M30 46a8 8 0 0 1 8-8h16l8 9h28a8 8 0 0 1 8 8v29a8 8 0 0 1-8 8H38a8 8 0 0 1-8-8z" fill="#fff"/>'
                              '<path d="M30 58h68" stroke="#ff9a3d" stroke-opacity="0.55" stroke-width="4"/>'),
    "personal-os-terminal": tile("#2b3050", "#151826",
                                 '<path d="M38 50l16 14-16 14" fill="none" stroke="%s" stroke-width="8" stroke-linecap="round" '
                                 'stroke-linejoin="round"/><path d="M64 80h26" stroke="%s" stroke-width="8" stroke-linecap="round"/>' % (GOOD, TEXT)),
    "personal-os-web": tile("#5aa9ff", "#3a5bff",
                            '<circle cx="64" cy="64" r="30" fill="none" stroke="#fff" stroke-width="6"/><path d="M34 64h60M64 34'
                            'c11 9 11 51 0 60M64 34c-11 9-11 51 0 60" fill="none" stroke="#fff" stroke-width="6" stroke-linecap="round"/>'),
    "personal-os-settings": tile("#8f96ad", "#5b6178", SLIDERS),
}
# Names other programs ask for; the general icon theme has no picture for them.
ALIASES = {"system-file-manager": "personal-os-files", "utilities-terminal": "personal-os-terminal",
           "web-browser": "personal-os-web", "preferences-system": "personal-os-settings",
           "system-software-install": "personal-os"}


def scene(width, height, words=""):
    """The night sky with the sun coming up at the right, and optionally a line
    of words at the left: the pictures of the installer."""
    cx, cy, r = width * 0.80, height * 1.08, height * 0.66
    rings = "".join('<circle cx="%.0f" cy="%.0f" r="%.0f" fill="none" stroke="%s" stroke-opacity="%.2f" stroke-width="1.5"/>'
                    % (cx, cy, r * k, SUN_B, o) for k, o in ((1.9, 0.08), (1.6, 0.11), (1.3, 0.15)))
    text = ('<text x="%.0f" y="%.0f" font-family="Inter Variable, Inter, sans-serif" font-weight="700" '
            'font-size="%.0f" fill="%s">%s</text>' % (width * 0.07, height * 0.38, height * 0.16, TEXT, words)) if words else ""
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d"><defs>'
            '<linearGradient id="sky" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#10131c"/>'
            '<stop offset="0.55" stop-color="#141726"/><stop offset="1" stop-color="#1c1626"/></linearGradient>'
            '<radialGradient id="cool" cx="0.1" cy="0.05" r="0.8"><stop offset="0" stop-color="#2a3566" stop-opacity="0.55"/>'
            '<stop offset="1" stop-color="#2a3566" stop-opacity="0"/></radialGradient>'
            '<radialGradient id="glow" cx="0.5" cy="0.5" r="0.5"><stop offset="0" stop-color="#ff8a4c" stop-opacity="0.5"/>'
            '<stop offset="1" stop-color="%s" stop-opacity="0"/></radialGradient>'
            '<linearGradient id="sun" x1="0.15" y1="0.1" x2="0.85" y2="0.9"><stop offset="0" stop-color="#ffd15c"/>'
            '<stop offset="0.5" stop-color="#ffab4a"/><stop offset="1" stop-color="%s"/></linearGradient></defs>'
            '<rect width="%d" height="%d" fill="url(#sky)"/><rect width="%d" height="%d" fill="url(#cool)"/>'
            '<circle cx="%.0f" cy="%.0f" r="%.0f" fill="url(#glow)"/>%s<circle cx="%.0f" cy="%.0f" r="%.0f" fill="url(#sun)"/>%s</svg>'
            % (width, height, width, height, SUN_A, SUN_A, width, height, width, height, cx, cy, r * 2.3, rings, cx, cy, r, text))


def render(text, size, path, height=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    done = subprocess.run(["rsvg-convert", "-w", str(size), "-h", str(height or size), "-o", path],
                          input=text.encode(), check=False)
    if done.returncode != 0:
        sys.exit("rsvg-convert failed for " + path)


def main():
    for tool in ("rsvg-convert", "convert"):
        if not shutil.which(tool):
            sys.exit(tool + " is needed (packages librsvg2-bin and imagemagick)")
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
    wallpaper = os.path.join(ROOT, "usr/share/personal-os/wallpaper.jpg")
    png = wallpaper + ".png"
    subprocess.run(["rsvg-convert", "-w", "2560", "-h", "1600", os.path.join(HERE, "wallpaper.svg"), "-o", png], check=True)
    subprocess.run(["convert", png, "-strip", "-quality", "90", wallpaper], check=True)
    os.remove(png)
    print("drawn: %d panel icons, %d window buttons, %d program icons (+%d other names), the wallpaper, "
          "3 installer pictures" % (len(SHELL), len(BUTTONS), len(APPS), len(ALIASES)))


if __name__ == "__main__":
    main()
