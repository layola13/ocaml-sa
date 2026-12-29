#!/usr/bin/env python3
"""Audit: the OCaml video-library surface.

The gui audit pins the GUI toolkit absence, the
image audit pins the image-library absence and
the audio audit pins the audio-library absence,
but nothing pinned the established OCaml
video-library surface (found 2026-12-29):
gstreamer and vlc bindings and mp4/mkv/webm
codecs are how OCaml programs play, record and
stream video, and a user project written against
one of them has no step here.  Census: no tracked
.ml names gstreamer, GStreamer, vlc, VLC, mp4,
MP4, mkv, MKV, h264, H264, h265, hevc, vp8, vp9,
av1, webm, WebM, video, Video, movie, Movie,
film, Film, camera, Camera, webcam, Webcam or
subtitle -- all zero, quoted or bare; the words
streaming, codec, encoder and decoder appear
only exactly as censused below -- streaming
emission, the unix codec comments and the uutf
UTF codec, not video -- no tracked video file
exists, and no tracked path carries a
video-library token besides this audit.  The byte
surface here is vendored Bytes/Buffer plus SA
extern host calls; cameras, players and codecs
are the host side of the contract, deliberately.
That shape should change only deliberately, not
drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent video-library names appear nowhere in
  any tracked .ml, quoted names included;
- the words streaming/codec/encoder/decoder count
  exactly as censused;
- no tracked video file, and no video-library-
  token path besides this audit;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_video_library_surface_audit.py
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

ZERO_WORDS = ["gstreamer", "GStreamer", "vlc", "VLC",
              "mp4", "MP4", "mkv", "MKV", "h264",
              "H264", "h265", "hevc", "vp8", "vp9",
              "av1", "webm", "WebM", "video", "Video",
              "movie", "Movie", "film", "Film",
              "camera", "Camera", "webcam", "Webcam",
              "subtitle", "Subtitle"]
QUOTED_ZERO = ['"gstreamer"', '"vlc"', '"mp4"',
               '"mkv"', '"webm"', '"video"',
               '"camera"', '"webcam"']
WORD_COUNTS = {
    "streaming": {"bin/dce.ml": 1, "bin/main.ml": 1,
                  "stdlib/unix.ml": 1},
    "codec": {"bin/main.ml": 1, "stdlib/unix.ml": 1},
    "encoder": {"libraries/uutf/uutf.ml": 4},
    "decoder": {"bin/dce.ml": 1, "bin/main.ml": 3,
                "libraries/uutf/uutf.ml": 13,
                "stdlib/unix.ml": 12},
}
SELF = "scripts/ocaml_video_library_surface_audit.py"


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
check("absent video-library names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent video-library names nowhere in tracked .ml",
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
video_files = sorted(
    p for p in tracked
    if re.search(r"\.(mp4|mkv|webm|mov|avi|mpg|mpeg)$", p.lower()))
check("no tracked video file", not video_files,
      str(video_files))
paths = sorted(
    p for p in tracked
    if re.search(r"gstreamer|vlc|webcam|video_library", p.lower())
    and p != SELF)
check("no tracked video-library-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
