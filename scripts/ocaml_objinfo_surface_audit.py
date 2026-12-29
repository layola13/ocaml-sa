#!/usr/bin/env python3
"""Audit: the ocamlobjinfo / stock object-file absence surface.

The toolchain audit pins only that bin never names the
ocamlobjinfo tool, but nothing pinned the stock
bytecode/archive object surface itself (found
2026-12-29).  Census: tracked .cmo and .cmi files are
exactly seven pairs, six under test/cli and one under
test/unix, as CLI fixtures; no tracked .cma, .cmx or
.cmxa archive/native object exists; and no tracked .ml
names ocamlobjinfo, Objinfo, cmo, cma, cmx or cmxa --
all zero, quoted or bare.  This frontend compiles OCaml
source to SA itself and neither reads nor inspects stock
bytecode or native objects, so a user library shipped
only as a .cma/.cmxa has no ingestion step here today.
That absence should change only deliberately, with an
object-format story, not drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- tracked .cmo/.cmi set exactly the seven known pairs;
- no tracked .cma/.cmx/.cmxa file;
- ocamlobjinfo, Objinfo, cmo, cma, cmx and cmxa appear
  nowhere in any tracked .ml, and the quoted
  ocamlobjinfo name appears nowhere either;
- tracked objinfo-token paths exactly none (this audit
  aside);
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_objinfo_surface_audit.py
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

OBJECT_PAIRS = [
    "test/cli/csv_sum", "test/cli/log_filter",
    "test/cli/replace", "test/cli/top_words",
    "test/cli/tree", "test/cli/wc",
    "test/unix/26_lockf",
]
ZERO_PATTERNS = [r"\bocamlobjinfo\b", r"\bObjinfo\b",
                 r"\bcmo\b", r"\bcma\b", r"\bcmx\b",
                 r"\bcmxa\b"]
QUOTED_ZERO = ['"ocamlobjinfo"']
SELF = "scripts/ocaml_objinfo_surface_audit.py"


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
objects = sorted(p for p in tracked
                 if p.endswith((".cmo", ".cmi")))
expected = sorted(stem + ext for stem in OBJECT_PAIRS
                  for ext in (".cmi", ".cmo"))
check("tracked .cmo/.cmi exactly the seven known pairs",
      objects == expected, str(objects))
archives = sorted(p for p in tracked
                  if p.endswith((".cma", ".cmx", ".cmxa")))
check("no tracked .cma/.cmx/.cmxa file", archives == [],
      str(archives))
all_ml = [p for p in tracked if p.endswith(".ml")]
texts = {p: read_text(p) for p in all_ml}
zero_hits = collections.Counter()
for pattern in ZERO_PATTERNS:
    for p in all_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("objinfo/object names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted ocamlobjinfo name nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
paths = sorted(
    p for p in tracked
    if re.search(r"(^|[/_.-])objinfo([/_.-]|$)", p.lower())
    and p != SELF)
check("tracked objinfo-token paths exactly none",
      paths == [], str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
