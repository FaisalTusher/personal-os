#!/usr/bin/python3
"""skel-stock.py - keep the list of every version of the desktop's own files that Personal OS has shipped.

Every account has its own copy of a few files of the desktop (the keys and the mouse in rc.xml, the menu, the
start-up list, the environment). An update of the system cannot change the copies that exist, so the desktop
(personal-os-look start) replaces a copy that is exactly one of the versions that were shipped, which the person
therefore never changed, by the one of the new version. This list is what "one of the versions that were shipped"
means. It only ever grows: a version is never taken out, because a computer may still have it.

Usage: python3 image/update/skel-stock.py [--from-git] [--check]

  (nothing)    put the files of this tree into the list, if they are not in it yet
  --from-git   also every version that the history of this repository holds (done once, for the versions
               that were shipped before the list existed)
  --check      change nothing; exit 1 when a file of this tree is not in the list (the tests run this)

Whoever changes one of these files in image/config/includes.chroot/etc/skel/.config/labwc/ runs this
afterwards, so that the new version is in the list too: the next update then knows it for what it is.
"""
import importlib.machinery
import importlib.util
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
SKEL = os.path.join(REPO, "image", "config", "includes.chroot", "etc", "skel", ".config", "labwc")
LIST = os.path.join(REPO, "image", "config", "includes.chroot", "usr", "share", "personal-os", "skel-stock.list")
LOOK = os.path.join(REPO, "desktop", "bin", "personal-os-look")

HEADER = """# Every version of the desktop's own files that Personal OS has shipped, as the program
# personal-os-look reads them (personal-os-look start): the SHA-256 of the file's text, without
# the made part of rc.xml and without the menu's entry for the installer, and the file's name.
# A copy in a person's home that is exactly one of these was never changed by the person and is
# replaced by the file of the new version; any other copy is left alone. The list only grows.
# Made and checked by image/update/skel-stock.py (do not edit by hand).
"""


def load_look():
    os.environ.setdefault("HOME", "/nonexistent")
    sys.dont_write_bytecode = True
    loader = importlib.machinery.SourceFileLoader("personal_os_look", LOOK)      # (the program has no .py at the end)
    spec = importlib.util.spec_from_loader("personal_os_look", loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def read_list():
    found = []
    if os.path.isfile(LIST):
        with open(LIST, encoding="utf-8") as handle:
            for line in handle:
                words = line.split("#", 1)[0].split()
                if len(words) == 2:
                    found.append((words[1], words[0]))
    return found


def git(*args):
    return subprocess.run(["git", "-C", REPO] + list(args), capture_output=True, check=True).stdout


def versions_in_history(look):
    found = []
    for name in look.DESKTOP_FILES:
        path = "image/config/includes.chroot/etc/skel/.config/labwc/" + name
        commits = git("log", "--format=%H", "--", path).decode().split()
        for commit in reversed(commits):            # the oldest first
            try:
                text = git("show", "%s:%s" % (commit, path)).decode("utf-8")
            except (subprocess.CalledProcessError, UnicodeDecodeError):
                continue                             # (the commit that took the file away, or a file that is not text)
            found.append((name, look.stock_hash(name, text)))
    return found


def versions_in_tree(look):
    found = []
    for name in look.DESKTOP_FILES:
        path = os.path.join(SKEL, name)
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as handle:
                found.append((name, look.stock_hash(name, handle.read())))
    return found


def main(argv):
    if any(a not in ("--from-git", "--check") for a in argv):
        sys.stderr.write(__doc__[__doc__.index("Usage:"):])
        return 2
    look = load_look()
    have = read_list()
    known = set(have)
    wanted = versions_in_tree(look)
    if "--check" in argv:
        missing = [name for name, digest in wanted if (name, digest) not in known]
        for name in missing:
            sys.stderr.write("skel-stock.py: this tree's %s is not in %s; run image/update/skel-stock.py\n" % (name, LIST))
        return 1 if missing else 0
    add = []
    if "--from-git" in argv:
        add += versions_in_history(look)
    add += wanted
    lines = list(have)
    for name, digest in add:
        if (name, digest) not in known:
            known.add((name, digest))
            lines.append((name, digest))
    os.makedirs(os.path.dirname(LIST), exist_ok=True)
    with open(LIST, "w", encoding="utf-8") as handle:
        handle.write(HEADER)
        for name, digest in lines:
            handle.write("%s  %s\n" % (digest, name))
    print("%d versions in %s (%d added)" % (len(lines), os.path.relpath(LIST, REPO), len(lines) - len(have)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
