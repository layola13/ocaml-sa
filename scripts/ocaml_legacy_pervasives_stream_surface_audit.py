#!/usr/bin/env python3
"""Audit: the legacy Pervasives/Stream absence surface.

The stdlib audit pins Pervasives zero in bin and the
lexing audit pins Stream 3 in bin, but nothing pinned
the two legacy units across every tracked .ml (found
2026-12-29).  Census: the vendored stdlib carries no
pervasives.ml and no stream.ml among its 41 .ml units,
and no tracked .ml names Pervasives, pervasives,
caml_stream or Stream_failure -- all zero, quoted or
bare.  Stream appears exactly 9 times: 3 comment words
in bin/main.ml (streaming the split index, and a user
module named Stream moving under the splitter) and 6
in test/projects/lazy/main.ml, where Stream is that
project's own stream.ml/stream.mli module (dotted
entries exactly take 1, shared 2, Cons 2), never the
legacy stock unit.  No tracked .ml opens Stream or
Pervasives, and the stream-token tracked paths are
exactly the lazy example, the close-std-streams io
test pair and the lazy project's own stream pair.  A
user program opening Pervasives, or naming the legacy
Stream unit without defining its own, therefore has
no vendored unit to resolve against today; that
absence should change only deliberately, with a
vendored unit and primitive table entries, not drift
in unnoticed -- and a user's own Stream module must
keep shadowing the absent legacy name.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units, no pervasives/stream unit);
- Pervasives, pervasives, caml_stream and
  Stream_failure appear nowhere in any tracked .ml,
  and the quoted legacy names appear nowhere either;
- Stream word census exactly as censused (main
  comments plus the lazy project's own module), its
  dotted entries exactly take/shared/Cons there;
- open Stream/Pervasives appears nowhere in any
  tracked .ml;
- tracked stream/pervasives-token paths exactly the
  known five (this audit aside);
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_legacy_pervasives_stream_surface_audit.py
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
ZERO = ["Pervasives", "pervasives", "caml_stream",
        "Stream_failure"]
QUOTED_ZERO = ['"Pervasives"', '"Stream"', '"pervasives"',
               '"stream"']
STREAM_CENSUS = {"bin/main.ml": 3,
                 "test/projects/lazy/main.ml": 6}
STREAM_DOTTED = {"test/projects/lazy/main.ml":
                 {"take": 1, "shared": 2, "Cons": 2}}
TOKEN_PATHS = [
    "examples/lazy_streams.ml",
    "scripts/accept_stream_contract_audit.py",
    "scripts/wasm-ci/stream-probe.mjs",
    "test/io/51_close_std_streams.json",
    "test/io/51_close_std_streams.ml",
    "test/projects/lazy/stream.ml",
    "test/projects/lazy/stream.mli",
]
SELF = "scripts/ocaml_legacy_pervasives_stream_surface_audit.py"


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
for token in ZERO:
    for p in all_ml:
        n = len(re.findall(r"\b" + token + r"\b", texts[p]))
        if n:
            zero_hits[p + " " + token] += n
check("Pervasives and kin nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted legacy names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
hits = {}
for p in all_ml:
    n = len(re.findall(r"\bStream\b", texts[p]))
    if n:
        hits[p] = n
check("Stream word census exactly as censused",
      hits == STREAM_CENSUS, str(hits))
dotted = {}
for p in all_ml:
    entries = collections.Counter(
        re.findall(r"\bStream\.(\w+)", texts[p]))
    if entries:
        dotted[p] = dict(entries)
check("Stream dotted entries exactly as censused",
      dotted == STREAM_DOTTED, str(dotted))
opens = [p for p in all_ml
         if re.search(r"\bopen\s+(Stream|Pervasives)\b",
                      texts[p])]
check("open Stream/Pervasives nowhere in tracked .ml",
      opens == [], str(opens))
paths = sorted(
    p for p in tracked
    if re.search(r"(^|[/_.-])(stream|streams|pervasives)"
                 r"([/_.-]|$)", p.lower())
    and p != SELF)
check("tracked stream/pervasives-token paths exactly "
      "the known seven", paths == TOKEN_PATHS, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
