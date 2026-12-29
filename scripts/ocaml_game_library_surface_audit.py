#!/usr/bin/env python3
"""Audit: the OCaml game-library surface.

The gui/graphics audits pin the GUI toolkit and
stdlib Graphics absence and the audio/video audits
pin the media-library absence, but nothing pinned
the established OCaml game-library surface (found
2026-12-29): Tsdl/SDL, raylib and Gamelle, plus
OpenGL/GLFW/Vulkan bindings, are how OCaml programs
open a window, poll input and draw frames, and a
user project written against one of them has no
step here.
Census: no tracked .ml names Tsdl, tsdl, SDL, sdl,
SDL2, raylib, Raylib, gamelle, Gamelle, Game, games,
Games, gaming, sprite, Sprite, sprites, opengl,
OpenGL, GL, glfw, GLFW, vulkan, Vulkan, metal,
Metal, directx, DirectX, unity, Unity, unreal,
Unreal, godot, Godot, pygame, Pygame, love2d,
joystick, Joystick, gamepad, Gamepad, keyboard,
Keyboard, controller, Controller, fps, FPS, shader,
Shader, shaders, texture, Texture, textures, vertex,
Vertex, pixel, Pixel, pixels, framebuffer,
Framebuffer, renderer, Renderer, rendering,
Rendering, Window, canvas or Canvas -- all zero,
quoted or bare; the words game, mouse, Mouse,
fragment, Fragment, window and windows appear only
exactly as censused below -- random-probe, terminal
mouse, code-fragment and sliding-window senses in
the frontend, vendored notty and probes, not games
-- no tracked shader/sprite file exists, and no
tracked path carries a game-library token besides
this audit.
The surface here is vendored notty for terminal
input/output plus the vendored Unix surface over
the SA extern host contract; windowing, GPU and
game input devices are the host side of the
contract, deliberately.
That shape should change only deliberately, not
drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent game-library names appear nowhere in any
  tracked .ml, quoted names included;
- the words game/mouse/Mouse/fragment/Fragment/
  window/windows count exactly as censused;
- no tracked shader/sprite file, and no
  game-library-token path besides this audit;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_game_library_surface_audit.py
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

ZERO_WORDS = ['Tsdl', 'tsdl', 'SDL', 'sdl', 'SDL2', 'raylib', 'Raylib', 'gamelle', 'Gamelle', 'Game', 'games', 'Games', 'gaming', 'sprite', 'Sprite', 'sprites', 'opengl', 'OpenGL', 'GL', 'glfw', 'GLFW', 'vulkan', 'Vulkan', 'metal', 'Metal', 'directx', 'DirectX', 'unity', 'Unity', 'unreal', 'Unreal', 'godot', 'Godot', 'pygame', 'Pygame', 'love2d', 'joystick', 'Joystick', 'gamepad', 'Gamepad', 'keyboard', 'Keyboard', 'controller', 'Controller', 'fps', 'FPS', 'shader', 'Shader', 'shaders', 'texture', 'Texture', 'textures', 'vertex', 'Vertex', 'pixel', 'Pixel', 'pixels', 'framebuffer', 'Framebuffer', 'renderer', 'Renderer', 'rendering', 'Rendering', 'Window', 'canvas', 'Canvas']
QUOTED_ZERO = ['"tsdl"', '"sdl"', '"raylib"', '"gamelle"', '"opengl"', '"glfw"', '"vulkan"', '"sprite"']
WORD_COUNTS = {'game': {'test/corpus/77_random_digest.ml': 1}, 'mouse': {'libraries/notty/notty.ml': 9, 'libraries/notty/notty_unix.ml': 2, 'test/printexc_notty/core.ml': 3}, 'Mouse': {'libraries/notty/notty.ml': 3, 'test/printexc_notty/core.ml': 2}, 'fragment': {'bin/dce.ml': 84, 'bin/main.ml': 24}, 'Fragment': {'bin/dce.ml': 1, 'bin/main.ml': 1}, 'window': {'bin/dce.ml': 5, 'bin/main.ml': 7, 'examples/labels.ml': 4, 'examples/scanf.ml': 5, 'stdlib/unix.ml': 4, 'test/io/11_seek_pos_length.ml': 5, 'test/io/14_close_closed_ops.ml': 2, 'test/threads/23_concurrent_spawn_stdio.ml': 2}, 'windows': {'stdlib/filename.ml': 2}}
SELF = "scripts/ocaml_game_library_surface_audit.py"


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
check("absent game-library names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent game-library names nowhere in tracked .ml",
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
game_files = sorted(
    p for p in tracked
    if re.search(r"\.(glsl|hlsl|shader|sprite|tmx|tsx|aseprite)$", p.lower()))
check("no tracked shader/sprite file", not game_files,
      str(game_files))
paths = sorted(
    p for p in tracked
    if re.search(r"game|sdl|raylib|gamelle|opengl|glfw|vulkan|sprite|shader|game_library", p.lower())
    and p != SELF)
check("no tracked game-library-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
