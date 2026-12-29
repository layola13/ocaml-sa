#!/usr/bin/env python3
"""Audit: the OCaml web-framework library surface.

The async-runtime audit pins the Lwt/Async/Eio
absence, but nothing pinned the established OCaml
web-framework / HTTP library surface (found
2026-12-29): Dream, Opium, Cohttp, httpaf and
Conduit are how most OCaml programs serve or fetch
HTTP, and a user project written against one of
them has no step here.  Census: no tracked .ml
names dream, Dream, opium, Opium, cohttp, Cohttp,
httpaf, Httpaf, conduit, Conduit, websocket,
Websocket or WebSocket -- all zero, quoted or
bare; the words http, HTTP and https appear only
in vendored filename/bytes/unix, the notty
grapheme table and the unix server example/probe,
exactly as censused below, and no tracked path
carries a web-framework token besides this audit.
This frontend compiles OCaml source to SA itself;
networking here is the vendored Unix socket surface
over the SA extern host contract, not a web
framework.  That shape should change only
deliberately, not drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent web-framework names appear nowhere in any
  tracked .ml, quoted names included;
- the words http, HTTP and https count exactly as
  censused;
- no tracked web-framework-token path besides this
  audit;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_web_framework_surface_audit.py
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

ZERO_WORDS = ["dream", "Dream", "opium", "Opium",
              "cohttp", "Cohttp", "httpaf", "Httpaf",
              "conduit", "Conduit", "websocket",
              "Websocket", "WebSocket", "Http", "Https",
              "HTTPS"]
QUOTED_ZERO = ['"dream"', '"Dream"', '"opium"', '"cohttp"',
               '"Cohttp"', '"httpaf"', '"conduit"',
               '"websocket"']
WORD_COUNTS = {
    "http": {"libraries/notty/notty_grapheme_cluster.ml": 3,
             "stdlib/filename.ml": 2},
    "HTTP": {"examples/unix_server.ml": 2,
             "stdlib/unix.ml": 1,
             "test/unix/13_tcp_server.ml": 2},
    "https": {"stdlib/bytes.ml": 1,
              "stdlib/filename.ml": 4},
}
SELF = "scripts/ocaml_web_framework_surface_audit.py"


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
check("absent web-framework names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent web-framework names nowhere in tracked .ml",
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
    if re.search(r"dream|opium|cohttp|httpaf|conduit|web_framework|websocket", p.lower())
    and p != SELF)
check("no tracked web-framework-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
