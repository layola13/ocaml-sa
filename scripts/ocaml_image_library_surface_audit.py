#!/usr/bin/env python3
"""Audit: the OCaml image-library surface.

The gui audit pins the GUI toolkit absence and
the graphics audit pins the stdlib Graphics
absence, but nothing pinned the established
OCaml image-library surface (found 2026-12-29):
imagelib and camlimages are how OCaml programs
decode and encode PNG/JPEG/GIF images, and a
user project written against one of them has no
step here.  Census: no tracked .ml names
imagelib, Imagelib, camlimages, Camlimages,
FFmpeg, png, Png, PNG, jpeg, Jpeg, JPEG, jpg,
JPG, gif, Gif, GIF, bmp, BMP, webp, WebP, svg,
Svg, SVG, Image, pixel, Pixel or Bitmap -- all
zero, quoted or bare; the words ffmpeg, image
and bitmap appear only exactly as censused
below -- ffmpeg is a subprocess-access probe
name, image is the notty terminal-image word
and bitmap is a DCE/format bitset word, none of
them an image codec -- no tracked image file
exists, and no tracked path carries an
image-library token besides this audit.  The
byte surface here is vendored Bytes/Buffer plus
SA extern host calls; image codecs are the host
side of the contract, deliberately.  That shape
should change only deliberately, not drift in
unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent image-library names appear nowhere in
  any tracked .ml, quoted names included;
- the words ffmpeg, image and bitmap count
  exactly as censused;
- no tracked image file, and no image-library-
  token path besides this audit;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_image_library_surface_audit.py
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

ZERO_WORDS = ["imagelib", "Imagelib", "camlimages",
              "Camlimages", "FFmpeg", "png", "Png",
              "PNG", "jpeg", "Jpeg", "JPEG", "jpg",
              "JPG", "gif", "Gif", "GIF", "bmp",
              "BMP", "webp", "WebP", "svg", "Svg",
              "SVG", "Image", "pixel", "Pixel",
              "Bitmap"]
QUOTED_ZERO = ['"imagelib"', '"Imagelib"',
               '"camlimages"', '"Camlimages"',
               '"png"', '"jpeg"', '"gif"']
WORD_COUNTS = {
    "ffmpeg": {"test/unix/31_access_path.ml": 3},
    "image": {"bin/main.ml": 1,
              "libraries/notty/notty.ml": 9,
              "libraries/notty/notty_unix.ml": 4,
              "stdlib/unix.ml": 1,
              "test/printexc_notty/core.ml": 4},
    "bitmap": {"bin/dce.ml": 15, "bin/main.ml": 21,
               "stdlib/camlinternalFormat.ml": 1,
               "test/corpus/95_scanf.ml": 1,
               "test/threads/05_condition_prodcons.ml": 1},
}
SELF = "scripts/ocaml_image_library_surface_audit.py"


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
check("absent image-library names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent image-library names nowhere in tracked .ml",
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
image_files = sorted(
    p for p in tracked
    if re.search(r"\.(png|jpe?g|gif|bmp|webp|svg)$", p.lower()))
check("no tracked image file", not image_files,
      str(image_files))
paths = sorted(
    p for p in tracked
    if re.search(r"imagelib|camlimages|image_library", p.lower())
    and p != SELF)
check("no tracked image-library-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
