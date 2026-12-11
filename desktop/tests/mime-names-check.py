#!/usr/bin/env python3
"""mime-names-check.py - look that the words for kinds of files name no other system.

Usage: mime-names-check.py PACKAGE_XML

PACKAGE_XML is the file as it lies in the image (usr/local/share/mime/packages/personal-os.xml). Each line printed
starts with "ok", "skip" or "FAIL" and a name; the exit status is 1 when a line starts with FAIL. Needs python3 with
the GLib bindings (gi) and update-mime-database (the package shared-mime-info); without them the checks are skipped.

What is looked at:
  - the file is well formed, every kind in it has exactly one plain comment (the words are the same in every
    language), and no comment has a word that security/check-names.sh looks for
  - made into a list of its own the way the image does it (update-mime-database), read the way the file manager
    reads it (the description of a kind, through XDG_DATA_DIRS, ours first): a ".exe" file is a "PC program", an
    installer package a "PC installer package", a phone app a "Phone app package" and so on
  - and then every kind that the system knows (the system's own list is read too: it is Debian's, with the
    additions of the programs that are installed) has a description without one of those words, so that a new kind
    that a later version of the list brings with another system's name in it is found here and not by the person
"""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

NS = "{http://www.freedesktop.org/standards/shared-mime-info}"
XML_LANG = "{http://www.w3.org/XML/1998/namespace}lang"

# what a person meets most, by the name of the file: (file name, the words the file manager is to use)
EXPECTED = (
    ("setup.exe", "PC program"),
    ("SETUP.EXE", "PC program"),
    ("setup.msi", "PC installer package"),
    ("run.bat", "PC batch file"),
    ("program.lnk", "PC shortcut"),
    ("app.apk", "Phone app package"),
    ("package.deb", "Software package"),
    ("favicon.ico", "Icon image"),
    ("picture.bmp", "BMP image"),
)

failed = 0


def say(word, name, why=""):
    global failed
    if word == "FAIL":
        failed += 1
    print("%s %s%s" % (word, name, (": " + why) if why else ""))


def forbidden_words():
    """-> the regular expression of the words that no text of Personal OS may have, read from the one place that
    says them: the names check"""
    here = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(here, "..", "..", "security", "check-names.sh")
    try:
        with open(path, encoding="utf-8") as lines:
            for line in lines:
                found = re.match(r"^WORDS='([^']+)'", line)
                if found:
                    return re.compile(r"(^|[^A-Za-z0-9_])(%s)([^A-Za-z0-9_]|$)" % found.group(1))
    except OSError:
        pass
    return None


def read_file(path, bad):
    """-> {kind: words}; says what is wrong with the file"""
    try:
        root = ET.parse(path).getroot()
    except (OSError, ET.ParseError) as problem:
        say("FAIL", "file-is-well-formed", str(problem))
        return {}
    say("ok", "file-is-well-formed")
    kinds, wrong = {}, []
    for entry in root.iter(NS + "mime-type"):
        kind = entry.get("type") or ""
        comments = entry.findall(NS + "comment")
        if kind in kinds:
            wrong.append("%s is there twice" % kind)
        if len(comments) != 1 or comments[0].get(XML_LANG):
            wrong.append("%s must have one plain comment" % kind)
            continue
        words = (comments[0].text or "").strip()
        if not words or bad.search(words):
            wrong.append("%s says '%s'" % (kind, words))
        kinds[kind] = words
    say("FAIL" if wrong else "ok", "every-kind-has-one-clean-comment", "; ".join(wrong[:8]))
    say("ok" if kinds else "FAIL", "file-has-kinds", "%d kinds" % len(kinds))
    return kinds


def main(arguments):
    if len(arguments) != 1:
        print(__doc__.split("\n\n")[0], file=sys.stderr)
        return 2
    package_xml = arguments[0]
    bad = forbidden_words()
    if bad is None:
        say("FAIL", "words-are-known", "the names check (security/check-names.sh) has no line WORDS='...'")
        return 1
    read_file(package_xml, bad)
    if not shutil.which("update-mime-database"):
        say("skip", "list-of-its-own", "update-mime-database is not installed")
        return 1 if failed else 0

    folder = tempfile.mkdtemp(prefix="mime-names-")
    try:
        share = os.path.join(folder, "share")
        os.makedirs(os.path.join(share, "mime", "packages"))
        shutil.copy(package_xml, os.path.join(share, "mime", "packages", "personal-os.xml"))
        done = subprocess.run(["update-mime-database", os.path.join(share, "mime")], capture_output=True, text=True,
                              timeout=120, check=False)
        if done.returncode != 0:
            say("FAIL", "list-of-its-own", "update-mime-database ended with %d: %s" % (done.returncode, done.stderr[-300:]))
            return 1
        say("ok", "list-of-its-own")

        # the file manager reads the list through XDG_DATA_DIRS: set before GLib is used (it reads it only once)
        os.environ["XDG_DATA_DIRS"] = "%s:/usr/share" % share
        for name in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
            os.environ.pop(name, None)
        try:
            import gi
            gi.require_version("Gio", "2.0")
            from gi.repository import Gio
        except (ImportError, ValueError) as problem:
            say("skip", "read-like-the-file-manager", "GLib's bindings are not there: %s" % problem)
            return 1 if failed else 0

        for filename, words in EXPECTED:
            kind = Gio.content_type_guess(filename, None)[0]
            got = Gio.content_type_get_description(kind)
            say("ok" if got == words else "FAIL", "file-%s" % filename, "" if got == words else
                "the kind is %s and is described as '%s', wanted '%s'" % (kind, got, words))
        everything = Gio.content_types_get_registered()
        offenders = []
        for kind in sorted(everything):
            words = Gio.content_type_get_description(kind) or ""
            if bad.search(words):
                offenders.append("%s: %s" % (kind, words))
        say("FAIL" if offenders else "ok", "no-kind-names-another-system",
            "%d of %d kinds, for example: %s" % (len(offenders), len(everything), " | ".join(offenders[:6]))
            if offenders else "%d kinds read" % len(everything))
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
