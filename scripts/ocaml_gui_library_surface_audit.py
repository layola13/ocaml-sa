#!/usr/bin/env python3
"""Audit: the OCaml GUI-library surface.

The graphics audit pins the stdlib Graphics
absence and the notty audit pins the vendored
terminal library, but nothing pinned the
established OCaml GUI toolkit surface (found
2026-12-29): lablgtk, bogue, tsdl/SDL and raylib
are how OCaml programs open windows and widgets,
and a user project written against one of them
has no step here.  Census: no tracked .ml names
lablgtk, Lablgtk, LablGtk, bogue, Bogue, tsdl,
Tsdl, sdl, Sdl, SDL, raylib, Raylib, gtk, Gtk,
GTK, qt, Qt, QT, gui, Gui, GUI, Window, widget,
Widget, opengl, OpenGL, glfw, Glfw, GLFW, imgui,
ImGui, curses, Curses or ncurses -- all zero,
quoted or bare; the words window, notty and Notty
appear only exactly as censused below -- window
is a sliding-window/buffer word in frontend
comments, examples and probes, not a GUI window,
and notty is the vendored terminal-UI library,
not a windowing toolkit -- and no tracked path
carries a GUI-library token besides this audit.
The display surface here is terminal output
through the vendored Unix/notty surface plus SA
extern host calls; a graphical front end is the
host side of the contract, deliberately.  That
shape should change only deliberately, not drift
in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent GUI-library names appear nowhere in any
  tracked .ml, quoted names included;
- the words window, notty and Notty count exactly
  as censused;
- no GUI-library-token path besides this audit;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_gui_library_surface_audit.py
"""
import collections
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
BIN_ML = ["bin/dce.ml", "bin/main.ml", "bin/spawn_plan.ml"]
STDLIB_ML = [
    "stdlib/arg.ml", "stdlib/array.ml", "stdlib/atomic.ml",
    "stdlib/bool.ml", "stdlib/buffer.ml", "stdlib/bytes.ml",
    "stdlib/camlinternalAtomic.ml", "stdlib/camlinternalFormat.ml", "stdlib/camlinternalFormatBasics.ml",
    "stdlib/char.ml", "stdlib/condition.ml", "stdlib/ephemeron.ml",
    "stdlib/event.ml", "stdlib/filename.ml", "stdlib/format.ml",
    "stdlib/fun.ml", "stdlib/hashtbl.ml", "stdlib/in_channel.ml",
    "stdlib/int.ml", "stdlib/list.ml", "stdlib/map.ml",
    "stdlib/marshal.ml", "stdlib/mutex.ml", "stdlib/obj.ml",
    "stdlib/option.ml", "stdlib/out_channel.ml", "stdlib/printexc.ml",
    "stdlib/printf.ml", "stdlib/queue.ml", "stdlib/random.ml",
    "stdlib/result.ml", "stdlib/scanf.ml", "stdlib/semaphore.ml",
    "stdlib/seq.ml", "stdlib/set.ml", "stdlib/stack.ml",
    "stdlib/string.ml", "stdlib/thread.ml", "stdlib/uchar.ml",
    "stdlib/unix.ml", "stdlib/weak.ml",
]

ZERO_WORDS = ["lablgtk", "Lablgtk", "LablGtk",
              "bogue", "Bogue", "tsdl", "Tsdl",
              "sdl", "Sdl", "SDL", "raylib",
              "Raylib", "gtk", "Gtk", "GTK",
              "qt", "Qt", "QT", "gui", "Gui",
              "GUI", "Window", "widget", "Widget",
              "opengl", "OpenGL", "glfw", "Glfw",
              "GLFW", "imgui", "ImGui", "curses",
              "Curses", "ncurses"]
QUOTED_ZERO = ['"lablgtk"', '"Lablgtk"',
               '"bogue"', '"Bogue"',
               '"tsdl"', '"Tsdl"',
               '"raylib"', '"Raylib"']
WORD_COUNTS = {
    "window": {"bin/dce.ml": 5, "bin/main.ml": 7,
               "examples/labels.ml": 4,
               "examples/scanf.ml": 5,
               "stdlib/unix.ml": 4,
               "test/io/11_seek_pos_length.ml": 5,
               "test/io/14_close_closed_ops.ml": 2,
               "test/threads/23_concurrent_spawn_stdio.ml": 2},
    "notty": {"bin/main.ml": 19,
              "stdlib/unix.ml": 3,
              "test/printexc_notty/core.ml": 1,
              "test/printexc_notty/tcattr.ml": 2,
              "test/signals/signals.ml": 1,
              "test/signals/termios.ml": 4,
              "test/uncaught/u32_unix_error.ml": 1},
    "Notty": {"bin/main.ml": 8,
              "libraries/notty/notty.ml": 6,
              "libraries/notty/notty_unix.ml": 1,
              "test/printexc_notty/core.ml": 1,
              "test/printexc_notty/unix_io.ml": 1},
}
SELF = "scripts/ocaml_gui_library_surface_audit.py"


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read_text(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8",
              errors="ignore") as f:
        return f.read()


out = subprocess.run(["git", "ls-files"], cwd=ROOT,
                     capture_output=True, text=True, timeout=30)
tracked = out.stdout.splitlines()
check("tracked census at least 750", len(tracked) >= 750,
      "%d tracked" % len(tracked))
bin_ml = sorted(p for p in tracked
                if p.startswith("bin/") and p.endswith(".ml"))
check("bin .ml set is exactly the known three",
      bin_ml == BIN_ML, str(bin_ml))
stdlib_ml = sorted(p for p in tracked
                   if p.startswith("stdlib/")
                   and p.endswith(".ml"))
check("vendored stdlib .ml set exactly as censused",
      stdlib_ml == STDLIB_ML, str(stdlib_ml))
all_ml = [p for p in tracked if p.endswith(".ml")]
texts = {p: read_text(p) for p in all_ml}
zero_hits = collections.Counter()
for word in ZERO_WORDS:
    pattern = r"\b" + re.escape(word) + r"\b"
    for p in all_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + word] += n
check("absent GUI-library names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent GUI-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_COUNTS.items()):
    counts = {}
    pattern = r"\b" + re.escape(word) + r"\b"
    for p in all_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            counts[p] = n
    check("word count %s exactly as censused" % word,
          counts == expected, str(counts))
paths = sorted(
    p for p in tracked
    if re.search(r"lablgtk|bogue|tsdl|raylib|gui_library", p.lower())
    and p != SELF)
check("no tracked GUI-library-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
