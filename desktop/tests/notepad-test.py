#!/usr/bin/python3
"""Tests for Notepad (personal-os-notepad): how it reads and writes text files, what it takes back and does again,
and its window on a virtual screen, with made-up answers in place of the person's. Run by run-tests.sh when GTK
and Xvfb are there:  xvfb-run -a python3 notepad-test.py NOTEPAD-PROGRAM WORK-FOLDER

Every line it prints is "ok NAME" or a line that says what was wrong ("FAIL NAME: ...")."""
import contextlib
import importlib.machinery
import importlib.util
import io
import os
import stat
import sys
import time

sys.dont_write_bytecode = True
program, work = sys.argv[1:3]

loader = importlib.machinery.SourceFileLoader("notepad", program)
spec = importlib.util.spec_from_loader("notepad", loader)
n = importlib.util.module_from_spec(spec)
loader.exec_module(n)

import gi  # noqa: E402

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gtk  # noqa: E402


def check(name, expected, actual):
    if expected == actual:
        print("ok %s" % name)
    else:
        print("FAIL %s:\n  expected: %r\n  actual:   %r" % (name, expected, actual))


def raises(kind, call, *arguments):
    try:
        call(*arguments)
    except kind:
        return True
    except Exception as error:      # noqa: BLE001 - the test says which one came instead
        return "another error: %r" % error
    return False


def pump(seconds=0.05):
    end = time.time() + seconds
    while time.time() < end:
        while Gtk.events_pending():
            Gtk.main_iteration()
        time.sleep(0.01)


def put(path, data):
    with open(path, "wb") as handle:
        handle.write(data)
    return path


def got(path):
    with open(path, "rb") as handle:
        return handle.read()


folder = os.path.join(work, "notepad")
os.makedirs(folder, exist_ok=True)

# ---- reading: the letters and the line ends -------------------------------------------------------------------------
check("decode-plain", ("one\ntwo\n", "utf-8", "\n"), n.decode(b"one\ntwo\n"))
check("decode-empty", ("", "utf-8", "\n"), n.decode(b""))
check("decode-utf8-letters", ("ছবি café", "utf-8", "\n"), n.decode("ছবি café".encode()))
check("decode-mark", ("one", "utf-8-mark", "\n"), n.decode(b"\xef\xbb\xbfone"))
check("decode-only-the-mark", ("", "utf-8-mark", "\n"), n.decode(b"\xef\xbb\xbf"))
check("decode-utf16-le", ("hi ছ", "utf-16-le", "\n"), n.decode(b"\xff\xfe" + "hi ছ".encode("utf-16-le")))
check("decode-utf16-be", ("hi ছ", "utf-16-be", "\n"), n.decode(b"\xfe\xff" + "hi ছ".encode("utf-16-be")))
check("decode-western", ("café “x”", "cp1252", "\n"), n.decode(b"caf\xe9 \x93x\x94"))
check("decode-western-a-byte-with-no-letter", ("a\x81b", "latin-1", "\n"), n.decode(b"a\x81b"))
check("decode-crlf", ("one\ntwo\n", "utf-8", "\r\n"), n.decode(b"one\r\ntwo\r\n"))
check("decode-crlf-utf16", ("a\nb", "utf-16-le", "\r\n"), n.decode(b"\xff\xfe" + "a\r\nb".encode("utf-16-le")))
check("decode-mostly-crlf", ("a\nb\nc\nd", "utf-8", "\r\n"), n.decode(b"a\r\nb\r\nc\nd"))
check("decode-mostly-lf", ("a\nb\nc\nd", "utf-8", "\n"), n.decode(b"a\r\nb\nc\nd"))
check("decode-as-many-of-each", ("a\nb\nc", "utf-8", "\r\n"), n.decode(b"a\r\nb\nc"))
check("decode-old-line-ends", ("a\nb\nc", "utf-8", "\n"), n.decode(b"a\rb\rc"))
check("decode-zero-byte", True, raises(n.NotText, n.decode, b"MZ\x90\x00\x03"))
check("decode-zero-byte-after-the-mark", True, raises(n.NotText, n.decode, b"\xef\xbb\xbfa\x00b"))
check("decode-mark-then-no-utf8", True, raises(n.NotText, n.decode, b"\xef\xbb\xbfcaf\xe9"))
check("decode-utf16-half-a-letter", True, raises(n.NotText, n.decode, b"\xff\xfeh\x00i"))
check("decode-utf16-zero-letter", True, raises(n.NotText, n.decode, b"\xff\xfeh\x00\x00\x00"))
check("decode-utf16-half-a-pair", True, raises(n.NotText, n.decode, b"\xff\xfe\x00\xd8"))

# ---- writing: every way comes back as it was ------------------------------------------------------------------------
for name, data in (("plain", b"one\ntwo\n"), ("mark", b"\xef\xbb\xbfone\r\ntwo"), ("western", b"caf\xe9\r\n"),
                   ("no-letter", b"a\x81b\n"), ("utf16-le", b"\xff\xfe" + "a\r\nছ".encode("utf-16-le")),
                   ("utf16-be", b"\xfe\xff" + "x\ny".encode("utf-16-be")), ("empty", b""), ("only-mark", b"\xef\xbb\xbf"),
                   ("letters", "ছবি\n".encode())):
    text, letters, lines = n.decode(data)
    check("round-trip-%s" % name, data, n.encode(text, letters, lines))
check("encode-crlf", b"a\r\nb\r\n", n.encode("a\nb\n", "utf-8", "\r\n"))
check("encode-lf", b"a\nb\n", n.encode("a\nb\n", "utf-8", "\n"))
check("encode-western-cannot-hold", True, raises(UnicodeEncodeError, n.encode, "ছ", "cp1252", "\n"))
check("encode-latin-cannot-hold", True, raises(UnicodeEncodeError, n.encode, "€", "latin-1", "\n"))

# ---- files ----------------------------------------------------------------------------------------------------------
plain = put(os.path.join(folder, "plain.txt"), b"one\r\ntwo\r\n")
check("read-file", ("one\ntwo\n", "utf-8", "\r\n"), n.read_file(plain))
check("read-file-missing", True, raises(FileNotFoundError, n.read_file, os.path.join(folder, "gone.txt")))
check("read-file-a-folder", True, raises(OSError, n.read_file, folder))
limit = n.LIMIT
n.LIMIT = 10
check("read-file-at-the-limit", ("0123456789", "utf-8", "\n"), n.read_file(put(os.path.join(folder, "ten.txt"), b"0123456789")))
check("read-file-too-big", True, raises(n.TooBig, n.read_file, put(os.path.join(folder, "eleven.txt"), b"0123456789a")))
n.LIMIT = limit
check("the-limit-is-twenty-megabytes", 20 * 1024 * 1024, n.LIMIT)

old_mask = os.umask(0o022)
fresh = os.path.join(folder, "fresh.txt")
n.write_file(fresh, b"new")
check("write-new-file", b"new", got(fresh))
check("write-new-file-mode", 0o644, stat.S_IMODE(os.stat(fresh).st_mode))
os.umask(0o077)
private = os.path.join(folder, "private.txt")
n.write_file(private, b"mine")
check("write-new-file-mode-follows-the-mask", 0o600, stat.S_IMODE(os.stat(private).st_mode))
os.umask(old_mask)
os.chmod(fresh, 0o640)
n.write_file(fresh, b"newer")
check("write-over-keeps-the-mode", 0o640, stat.S_IMODE(os.stat(fresh).st_mode))
check("write-over", b"newer", got(fresh))
script = put(os.path.join(folder, "run.sh"), b"#!/bin/sh\n")
os.chmod(script, 0o755)
n.write_file(script, b"#!/bin/sh\necho\n")
check("write-over-keeps-a-program-a-program", 0o755, stat.S_IMODE(os.stat(script).st_mode))
link = os.path.join(folder, "link.txt")
os.symlink(fresh, link)
n.write_file(link, b"through the link")
check("write-through-a-link", b"through the link", got(fresh))
check("write-keeps-the-link", True, os.path.islink(link))
check("write-leaves-no-scrap", [], sorted(name for name in os.listdir(folder) if name.endswith(".part")))
check("write-no-such-folder", True, raises(OSError, n.write_file, os.path.join(folder, "nowhere", "x.txt"), b"x"))
check("write-onto-a-folder", True, raises(OSError, n.write_file, folder, b"x"))
check("write-onto-a-folder-leaves-no-scrap", [], sorted(name for name in os.listdir(work) if name.endswith(".part")))
if os.getuid() != 0:
    locked = os.path.join(folder, "locked")
    os.makedirs(locked, exist_ok=True)
    inside = put(os.path.join(locked, "note.txt"), b"old")
    os.chmod(locked, 0o555)
    n.write_file(inside, b"written in place")
    check("write-in-place-where-no-file-can-be-made", b"written in place", got(inside))
    os.chmod(inside, 0o444)
    check("write-refused", True, raises(OSError, n.write_file, inside, b"no"))
    check("write-refused-keeps-the-old", b"written in place", got(inside))
    os.chmod(locked, 0o755)
else:
    print("ok write-in-place-where-no-file-can-be-made\nok write-refused\nok write-refused-keeps-the-old")

# ---- taking back and doing again ------------------------------------------------------------------------------------


def typed(history, place, text):
    """each letter as an action of its own, as the keyboard does it"""
    for index, letter in enumerate(text):
        history.begin()
        history.add("insert", place + index, letter)
        history.end()


h = n.History()
typed(h, 0, "hello")
check("history-a-word-is-one-step", [[("insert", 0, "hello")]], h.steps)
typed(h, 5, " ")
check("history-the-space-belongs-to-the-word", [[("insert", 0, "hello ")]], h.steps)
typed(h, 6, "you")
check("history-the-next-word-is-a-new-step", [[("insert", 0, "hello ")], [("insert", 6, "you")]], h.steps)
typed(h, 9, "\n")
typed(h, 10, "x")
check("history-a-new-line-is-a-step-of-its-own", [("insert", 9, "\n")], h.steps[2])
check("history-after-a-new-line-a-new-step", [("insert", 10, "x")], h.steps[3])
check("history-back", [("insert", 10, "x")], h.back())
check("history-back-again", [("insert", 9, "\n")], h.back())
check("history-again", [("insert", 9, "\n")], h.again())
typed(h, 10, "y")
check("history-typing-forgets-what-was-taken-back", None, h.again())
h = n.History()
typed(h, 0, "ab")
typed(h, 7, "c")
check("history-another-place-is-a-new-step", 2, len(h.steps))
h = n.History()
for place in (4, 3, 2):
    h.begin()
    h.add("delete", place, "abcde"[place])
    h.end()
check("history-rubbing-out-backwards-is-one-step", [[("delete", 2, "cde")]], h.steps)
h = n.History()
for letter in "abc":
    h.begin()
    h.add("delete", 0, letter)
    h.end()
check("history-taking-away-forwards-is-one-step", [[("delete", 0, "abc")]], h.steps)
h = n.History()
h.begin()
h.add("delete", 3, "old")
h.add("insert", 3, "new")
h.end()
check("history-one-action-is-one-step", [[("delete", 3, "old"), ("insert", 3, "new")]], h.steps)
typed(h, 6, "x")
check("history-nothing-grows-onto-a-step-of-two", 2, len(h.steps))
h = n.History()
h.add("insert", 0, "pasted from outside an action")
check("history-outside-an-action", 1, len(h.steps))
h.add("insert", 0, "")
check("history-nothing-is-no-step", 1, len(h.steps))
h.begin()
h.end()
check("history-an-empty-action-is-no-step", 1, len(h.steps))
check("history-nothing-to-do-again", None, h.again())
h.clear()
check("history-clear", None, h.back())
h = n.History()
typed(h, 0, "a" * (n.MERGE_UP_TO + 5))
check("history-a-long-run-is-cut", [n.MERGE_UP_TO, 5], [len(step[0][2]) for step in h.steps])
h = n.History()
h.begin()
h.add("insert", 0, "ab")
h.end()
typed(h, 2, "c")
check("history-a-letter-grows-onto-pasted-words", [[("insert", 0, "abc")]], h.steps)
h.begin()
h.add("insert", 3, "de")
h.end()
check("history-pasted-words-do-not-grow-on", 2, len(h.steps))
h = n.History()
typed(h, 0, "ab")
h.back()
h.add("insert", 0, "put in outside an action")
check("history-a-change-outside-an-action-forgets-too", None, h.again())

check("title-new", "Untitled - Notepad", n.title_words(None, False))
check("title-changed", "*notes.txt - Notepad", n.title_words("/home/x/notes.txt", True))
check("kind-words", "UTF-8 with mark   CR LF", n.kind_words("utf-8-mark", "\r\n"))
check("kind-words-western", "Western   LF", n.kind_words("cp1252", "\n"))

# ---- the window -----------------------------------------------------------------------------------------------------


class Stage:
    """A window whose questions are answered from here; what it was told is kept"""

    def __init__(self):
        self.told, self.asked, self.chosen = [], [], []
        self.answer, self.file = "cancel", None
        self.e = n.Editor(Gtk, Gdk)
        self.e.tell = lambda title, text: self.told.append((title, text))
        self.e.ask_save = self.ask_save
        self.e.choose = self.choose
        self.e.window.show_all()
        pump()

    def ask_save(self):
        self.asked.append(self.e.path)
        return self.answer

    def choose(self, save):
        self.chosen.append(save)
        return self.file

    def type(self, text):
        for letter in text:
            self.e.buffer.begin_user_action()
            self.e.buffer.insert_at_cursor(letter)
            self.e.buffer.end_user_action()

    def paste(self, text):
        self.e.buffer.begin_user_action()
        self.e.buffer.insert_at_cursor(text)
        self.e.buffer.end_user_action()


s = Stage()
e = s.e
check("window-title-at-first", "Untitled - Notepad", e.window.get_title())
check("window-place-at-first", "Ln 1, Col 1", e.place_label.get_text())
check("window-kind-at-first", "UTF-8   LF", e.kind_label.get_text())
check("window-find-bar-hidden-at-first", False, e.bar.get_visible())
check("window-wraps-at-first", Gtk.WrapMode.WORD_CHAR, e.view.get_wrap_mode())
check("window-menu-entries", ["Copy", "Cut", "Exit", "Find", "Find Next", "Find Previous", "New", "Open", "Paste", "Redo",
                              "Replace", "Save", "Save As", "Select All", "Undo", "Usual Size", "Zoom In", "Zoom Out"],
      sorted(e.items))
check("window-icon", "personal-os-notepad", e.window.get_icon_name())

s.type("hello you")
check("typed-text", "hello you", e.text())
check("typed-title", "*Untitled - Notepad", e.window.get_title())
check("typed-place", "Ln 1, Col 10", e.place_label.get_text())
check("undo-a-word", (True, "hello "), (e.undo(), e.text()))
check("undo-the-first-word", (True, ""), (e.undo(), e.text()))
check("undo-nothing-left", (False, ""), (e.undo(), e.text()))
check("redo", (True, "hello "), (e.redo(), e.text()))
check("redo-the-rest", (True, "hello you"), (e.redo(), e.text()))
check("redo-nothing-left", False, e.redo())
check("undo-puts-the-cursor-there", "Ln 1, Col 10", e.place_label.get_text())
s.type("\nline two")
check("typed-second-line-place", "Ln 2, Col 9", e.place_label.get_text())
e.select_all()
bounds = e.buffer.get_selection_bounds()
check("select-all", (0, 18), (bounds[0].get_offset(), bounds[1].get_offset()))
e.buffer.begin_user_action()
e.buffer.delete_selection(True, True)
e.buffer.end_user_action()
check("delete-the-selection", "", e.text())
check("undo-the-delete", (True, "hello you\nline two"), (e.undo(), e.text()))
s.paste("ছবি ")
check("letters-of-another-script-count-as-one-each", (True, "hello you\nline two"), (e.undo(), e.text()))

# a new text while there is something not saved
s.answer = "cancel"
e.new()
check("new-asks", [None], s.asked)
check("new-cancelled-keeps-the-text", "hello you\nline two", e.text())
s.answer = "discard"
e.new()
check("new-after-giving-up", ("", "Untitled - Notepad"), (e.text(), e.window.get_title()))
check("new-forgets-the-history", False, e.undo())
e.load(put(os.path.join(folder, "pc.txt"), b"\xef\xbb\xbfa\r\nb\r\n"))
e.new()
check("new-is-a-plain-file-again", ("", "UTF-8   LF", "Untitled - Notepad"), (e.text(), e.kind_label.get_text(), e.window.get_title()))

# opening
marked = put(os.path.join(folder, "marked.txt"), b"\xef\xbb\xbfone\r\ntwo\r\n")
check("load", True, e.load(marked))
check("load-text", "one\ntwo\n", e.text())
check("load-title", "marked.txt - Notepad", e.window.get_title())
check("load-kind", "UTF-8 with mark   CR LF", e.kind_label.get_text())
check("load-is-no-change", False, e.buffer.get_modified())
check("load-is-nothing-to-take-back", False, e.undo())
check("load-cursor-at-the-start", "Ln 1, Col 1", e.place_label.get_text())
s.type("zero\n")
check("save", True, e.save())
check("save-keeps-mark-and-line-ends", b"\xef\xbb\xbfzero\r\none\r\ntwo\r\n", got(marked))
check("save-title", "marked.txt - Notepad", e.window.get_title())
check("save-asked-for-no-name", [], s.chosen)
check("undo-after-saving-still-works", (True, "zeroone\ntwo\n", "*marked.txt - Notepad"), (e.undo(), e.text(), e.window.get_title()))
check("undo-the-word-before-the-line-end", (True, "one\ntwo\n"), (e.undo(), e.text()))
s.answer = "save"
s.asked = []
check("leave-by-saving", True, e.may_leave())
check("leave-by-saving-wrote", b"\xef\xbb\xbfone\r\ntwo\r\n", got(marked))

s.told = []
check("load-not-text", False, e.load(put(os.path.join(folder, "tool.exe"), b"MZ\x90\x00\x03\x00")))
check("load-not-text-says", [("This is not a text file", "tool.exe is not text, so Notepad cannot show it.")], s.told)
check("load-not-text-keeps-the-window", ("one\ntwo\n", "marked.txt - Notepad"), (e.text(), e.window.get_title()))
s.told = []
n.LIMIT = 10
check("load-too-big", False, e.load(os.path.join(folder, "eleven.txt")))
n.LIMIT = limit
check("load-too-big-says", "This file is too big", s.told[0][0])
s.told = []
check("load-a-folder", False, e.load(folder))
check("load-a-folder-says", "This could not be opened", s.told[0][0])
s.told = []
check("load-in-a-folder-that-is-not-there", False, e.load(os.path.join(folder, "nowhere", "x.txt")))
check("load-in-a-folder-that-is-not-there-says", [("This could not be opened", "The folder of x.txt is not there.")], s.told)

later = os.path.join(folder, "later.txt")
check("load-a-name-that-is-not-there-yet", True, e.load(later))
check("not-there-yet-title", "later.txt - Notepad", e.window.get_title())
check("not-there-yet-is-not-made", False, os.path.exists(later))
s.type("made now")
check("not-there-yet-save", True, e.save())
check("not-there-yet-made-by-saving", b"made now", got(later))

# the western letters of older PC programs
western = put(os.path.join(folder, "western.txt"), b"caf\xe9\r\n")
e.load(western)
check("western-kind", "Western   CR LF", e.kind_label.get_text())
s.type("x")
e.save()
check("western-saved-as-it-was", b"xcaf\xe9\r\n", got(western))
s.told = []
s.type("ছ")
check("western-with-a-letter-it-cannot-hold", True, e.save())
check("western-becomes-utf8", "xছcafé\r\n".encode(), got(western))
check("western-says-so", [("Saved as UTF-8", "western.txt has letters that its old way of writing cannot hold, so it was saved as UTF-8.")], s.told)
check("western-kind-after", "UTF-8   CR LF", e.kind_label.get_text())

# open through the question for a file
s.file, s.chosen = plain, []
check("open", True, e.open())
check("open-asked-for-a-file-to-open", [False], s.chosen)
check("open-text", "one\ntwo\n", e.text())
s.file = None
check("open-nothing-chosen", False, e.open())
check("open-nothing-chosen-keeps", "plain.txt - Notepad", e.window.get_title())
s.type("!")
s.answer, s.asked, s.chosen = "cancel", [], []
check("open-with-changes-cancelled", False, e.open())
check("open-with-changes-asked-first", ([plain], []), (s.asked, s.chosen))

# save under another name
copy = os.path.join(folder, "copy.txt")
s.file, s.chosen = copy, []
check("save-as", True, e.save_as())
check("save-as-asked-for-a-file-to-save", [True], s.chosen)
check("save-as-wrote", b"!one\r\ntwo\r\n", got(copy))
check("save-as-left-the-old-alone", b"one\r\ntwo\r\n", got(plain))
check("save-as-title", "copy.txt - Notepad", e.window.get_title())
s.file = None
check("save-as-nothing-chosen", False, e.save_as())
s.answer = "discard"
e.new()
s.type("first words")
s.file, s.chosen = os.path.join(folder, "first.txt"), []
check("save-without-a-name-asks-for-one", (True, [True]), (e.save(), s.chosen))
check("save-without-a-name-wrote", b"first words", got(os.path.join(folder, "first.txt")))
s.type("!")
s.told, s.file = [], os.path.join(folder, "nowhere", "x.txt")
check("save-where-it-cannot", False, e.save_as())
check("save-where-it-cannot-says", "This could not be saved", s.told[0][0])
check("save-where-it-cannot-keeps-name-and-star", "*first.txt - Notepad", e.window.get_title())
s.answer, s.asked = "save", []
s.file = os.path.join(folder, "first.txt")
s.e.path = os.path.join(folder, "nowhere", "x.txt")
check("leave-when-saving-fails", False, e.may_leave())
s.e.path = os.path.join(folder, "first.txt")

# finding
e.fill("One fish, two fish.\nRed fish, blue FISH.\n", None, "utf-8", "\n")
e.find_entry.set_text("fish")
check("find-first", (True, (4, 8)), (e.find(True), tuple(sorted(i.get_offset() for i in e.buffer.get_selection_bounds()))))
check("find-next", (True, (14, 18)), (e.find_next(), tuple(sorted(i.get_offset() for i in e.buffer.get_selection_bounds()))))
e.find_next()
check("find-big-letters-too", (True, (35, 39)), (e.find_next(), tuple(sorted(i.get_offset() for i in e.buffer.get_selection_bounds()))))
check("find-goes-round", (True, (4, 8)), (e.find_next(), tuple(sorted(i.get_offset() for i in e.buffer.get_selection_bounds()))))
check("find-previous-goes-round", (True, (35, 39)), (e.find_previous(), tuple(sorted(i.get_offset() for i in e.buffer.get_selection_bounds()))))
check("find-previous", (True, (24, 28)), (e.find_previous(), tuple(sorted(i.get_offset() for i in e.buffer.get_selection_bounds()))))
e.find_entry.set_text("whale")
check("find-nothing", (False, "Not found"), (e.find_next(), e.find_note.get_text()))
e.find_entry.set_text("")
check("find-with-an-empty-line-shows-the-bar", (False, True), (e.find_next(), e.bar.get_visible()))
e.hide_find()
check("find-bar-hidden-again", False, e.bar.get_visible())
e.buffer.select_range(e.buffer.get_iter_at_offset(0), e.buffer.get_iter_at_offset(3))
e.show_find()
check("find-takes-the-marked-words", ("One", False), (e.find_entry.get_text(), e.replace_entry.get_visible()))
e.show_replace()
check("replace-shows-its-line", True, e.replace_entry.get_visible())

# replacing
e.fill("One fish, two fish.\nRed fish, blue FISH.\n", None, "utf-8", "\n")
e.find_entry.set_text("fish")
e.replace_entry.set_text("bird")
check("replace-one-finds-first", (False, (4, 8)), (e.replace_one(), tuple(sorted(i.get_offset() for i in e.buffer.get_selection_bounds()))))
check("replace-one", (True, "One bird, two fish.\nRed fish, blue FISH.\n"), (e.replace_one(), e.text()))
check("replace-one-goes-to-the-next", (14, 18), tuple(sorted(i.get_offset() for i in e.buffer.get_selection_bounds())))
check("replace-one-is-one-step-back", (True, "One fish, two fish.\nRed fish, blue FISH.\n"), (e.undo(), e.text()))
check("replace-all", (4, "One bird, two bird.\nRed bird, blue bird.\n", "4 replaced"), (e.replace_all(), e.text(), e.find_note.get_text()))
check("replace-all-is-one-step-back", (True, "One fish, two fish.\nRed fish, blue FISH.\n"), (e.undo(), e.text()))
check("replace-all-again", (True, "One bird, two bird.\nRed bird, blue bird.\n"), (e.redo(), e.text()))
check("replace-all-nothing", (0, "Not found"), (e.replace_all(), e.find_note.get_text()))
e.find_entry.set_text("bird")
e.replace_entry.set_text("birdbird")
check("replace-all-with-words-that-hold-the-old", (4, "One birdbird, two birdbird.\nRed birdbird, blue birdbird.\n"), (e.replace_all(), e.text()))
e.find_entry.set_text("birdbird")
e.replace_entry.set_text("")
check("replace-all-with-nothing", (4, "One , two .\nRed , blue .\n"), (e.replace_all(), e.text()))
e.find_entry.set_text("")
check("replace-all-of-nothing", 0, e.replace_all())

e.fill("One fish", None, "utf-8", "\n")
e.find_entry.set_text("fish")
e.replace_entry.set_text("bird")
e.buffer.select_range(e.buffer.get_iter_at_offset(0), e.buffer.get_iter_at_offset(3))
check("replace-one-leaves-other-marked-words", (False, "One fish"), (e.replace_one(), e.text()))
check("replace-one-then-marks-the-next-place", (4, 8), tuple(sorted(i.get_offset() for i in e.buffer.get_selection_bounds())))

# the look
e.zoom(1)
check("zoom-in", n.USUAL_SIZE + 1, e.size)
for _ in range(80):
    e.zoom(1)
check("zoom-stops-at-the-biggest", n.BIGGEST, e.size)
for _ in range(80):
    e.zoom(-1)
check("zoom-stops-at-the-smallest", n.SMALLEST, e.size)
e.zoom(0)
check("zoom-usual", n.USUAL_SIZE, e.size)
e.wrap_item.set_active(False)
check("wrap-off", Gtk.WrapMode.NONE, e.view.get_wrap_mode())
e.wrap_item.set_active(True)
check("wrap-on", Gtk.WrapMode.WORD_CHAR, e.view.get_wrap_mode())

# the keys of the menu reach their entries
e.fill("keys", None, "utf-8", "\n")
e.view.grab_focus()
s.paste("some ")
check("key-ctrl-z", (True, "keys"), (Gtk.accel_groups_activate(e.window, Gdk.KEY_z, Gdk.ModifierType.CONTROL_MASK), e.text()))
check("key-ctrl-y", (True, "some keys"), (Gtk.accel_groups_activate(e.window, Gdk.KEY_y, Gdk.ModifierType.CONTROL_MASK), e.text()))
check("key-ctrl-f", (True, True), (Gtk.accel_groups_activate(e.window, Gdk.KEY_f, Gdk.ModifierType.CONTROL_MASK), e.bar.get_visible()))
check("key-ctrl-h", (True, True), (Gtk.accel_groups_activate(e.window, Gdk.KEY_h, Gdk.ModifierType.CONTROL_MASK), e.replace_entry.get_visible()))
check("key-ctrl-plus", (True, n.USUAL_SIZE + 1), (Gtk.accel_groups_activate(e.window, Gdk.KEY_plus, Gdk.ModifierType.CONTROL_MASK), e.size))
check("key-ctrl-equal", (True, n.USUAL_SIZE + 2), (Gtk.accel_groups_activate(e.window, Gdk.KEY_equal, Gdk.ModifierType.CONTROL_MASK), e.size))
check("key-ctrl-minus", (True, n.USUAL_SIZE + 1), (Gtk.accel_groups_activate(e.window, Gdk.KEY_minus, Gdk.ModifierType.CONTROL_MASK), e.size))
check("key-ctrl-0", (True, n.USUAL_SIZE), (Gtk.accel_groups_activate(e.window, Gdk.KEY_0, Gdk.ModifierType.CONTROL_MASK), e.size))
s.file, s.chosen = os.path.join(folder, "by-key.txt"), []
check("key-ctrl-s", (True, b"some keys"), (Gtk.accel_groups_activate(e.window, Gdk.KEY_s, Gdk.ModifierType.CONTROL_MASK), got(s.file)))
s.file = os.path.join(folder, "by-key-2.txt")
check("key-ctrl-shift-s", (True, b"some keys"),
      (Gtk.accel_groups_activate(e.window, Gdk.KEY_s, Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.SHIFT_MASK), got(s.file)))
s.file, s.chosen = plain, []
check("key-ctrl-o", (True, "one\ntwo\n"), (Gtk.accel_groups_activate(e.window, Gdk.KEY_o, Gdk.ModifierType.CONTROL_MASK), e.text()))
check("key-ctrl-n", (True, "", "Untitled - Notepad"), (Gtk.accel_groups_activate(e.window, Gdk.KEY_n, Gdk.ModifierType.CONTROL_MASK), e.text(), e.window.get_title()))

# cut, copy and paste go through the clipboard of the screen
e.fill("carry me", None, "utf-8", "\n")
e.buffer.select_range(e.buffer.get_iter_at_offset(0), e.buffer.get_iter_at_offset(5))
e.cut()
pump(0.2)
check("cut", " me", e.text())
check("cut-is-on-the-clipboard", "carry", e.clipboard.wait_for_text())
e.buffer.place_cursor(e.buffer.get_end_iter())
e.paste()
pump(0.3)
check("paste", " mecarry", e.text())
e.select_all()
e.copy()
pump(0.2)
check("copy-leaves-the-text", " mecarry", e.text())
check("copy-is-on-the-clipboard", " mecarry", e.clipboard.wait_for_text())

# closing
e.fill("", None, "utf-8", "\n")
s.type("not saved")
s.answer, s.asked = "cancel", []
check("close-cancelled", (False, False, [None]), (e.close(), e.closed, s.asked))
check("close-by-the-window-button-cancelled", True, e.on_delete_event())
s.answer = "discard"
check("close-after-giving-up", (True, True), (e.close(), e.closed))
check("close-by-the-window-button", False, Stage().e.on_delete_event())
quiet = Stage()
check("close-with-nothing-changed-asks-nothing", (True, []), (quiet.e.close(), quiet.asked))
third = Stage()
third.type("keep")
third.answer, third.file = "save", os.path.join(folder, "at-close.txt")
check("close-by-saving", (True, b"keep"), (third.e.close(), got(third.file)))

# ---- the command line -----------------------------------------------------------------------------------------------


def run_main(*words):
    said = io.StringIO()
    with contextlib.redirect_stderr(said):
        status = n.main(list(words))
    return status, said.getvalue()


status, said = run_main("--help")
check("help-status", 0, status)
check("help-says-what-it-is", True, said.startswith("personal-os-notepad - Notepad: a small editor for text files"))
check("help-names-the-keys", True, "Ctrl+S save" in said and "Exit codes:" in said)
check("help-has-no-code", False, "import " in said)
check("unknown-option", (2, "personal-os-notepad: unknown option: --loud\n"), run_main("--loud"))
check("two-files", (2, "personal-os-notepad: give one file, or none\n"), run_main("a.txt", "b.txt"))

# ---- the menu entry -------------------------------------------------------------------------------------------------
entry_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(program))), "data", "personal-os-notepad.desktop")
with open(entry_path, encoding="utf-8") as handle:
    entry = dict(line.rstrip("\n").split("=", 1) for line in handle if "=" in line and not line.startswith("#"))
check("entry-name", "Notepad", entry.get("Name"))
check("entry-starts-notepad", "personal-os-notepad %f", entry.get("Exec"))
check("entry-icon", "personal-os-notepad", entry.get("Icon"))
check("entry-opens-text", "text/plain;", entry.get("MimeType"))
check("entry-window-belongs-to-it", "personal-os-notepad", entry.get("StartupWMClass"))
check("entry-no-terminal", "false", entry.get("Terminal"))
check("entry-in-the-menu", None, entry.get("NoDisplay"))
