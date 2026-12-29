#!/usr/bin/env python3
"""Audit: the num/Big_int absence surface stays known.

The numeric surface is pinned (Int32/Int64/Nativeint
and the float spellings), but nothing pinned the old
num library units Big_int, Ratio and Arith_status
(found 2026-12-29).  Census: the vendored stdlib
carries no num.ml, big_int.ml, ratio.ml or
arith_status.ml among its 41 .ml units, and no
tracked .ml file names Big_int, Ratio or
Arith_status -- all zero, quoted or bare, as are the
big_int/arith_status/caml_big_int spellings and
Zarith/zarith.  The word Num is only a local variant
constructor (bin/dce offset type, examples and one
corpus program), never a unit reference; lowercase
num and ratio are ordinary identifiers and comment
words in bin/main and three test programs.  No
tracked path carries a num, big_int or ratio token
(this audit aside); the sole arith-token path is the
corpus arithmetic program.  A user program opening
Big_int or Ratio therefore has no vendored unit to
resolve against today; that absence should change
only deliberately, with a vendored unit and
primitive table entries, not drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units, no num/big_int/ratio/arith_status unit);
- Big_int, Ratio, Arith_status, big_int,
  arith_status, caml_big_int, Zarith and zarith
  appear nowhere in any tracked .ml;
- Num, num and ratio word censuses exactly as
  censused (local constructor / ordinary words);
- tracked num/big_int/ratio/arith-token paths
  exactly the corpus arithmetic program (this audit
  aside);
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_num_bigint_surface_audit.py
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
ZERO = ["Big_int", "Ratio", "Arith_status", "big_int",
        "arith_status", "caml_big_int", "Zarith", "zarith"]
NUM_CENSUS = {"bin/dce.ml": 4, "examples/format_boxes.ml": 7,
              "examples/variants.ml": 21,
              "test/corpus/81_format.ml": 6}
LOWER_CENSUS = {
    "num": {"bin/main.ml": 4},
    "ratio": {"bin/main.ml": 3, "test/marshal/prog.ml": 3,
              "test/projects/scanf_config/main.ml": 3,
              "test/projects/scanf_config/parser.ml": 5},
}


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
check("Big_int/Ratio/Arith_status and kin nowhere in "
      "tracked .ml", not zero_hits, str(dict(zero_hits)))
num_hits = {}
for p in all_ml:
    n = len(re.findall(r"\bNum\b", texts[p]))
    if n:
        num_hits[p] = n
check("Num word census exactly as censused",
      num_hits == NUM_CENSUS, str(num_hits))
for word, census in sorted(LOWER_CENSUS.items()):
    hits = {}
    for p in all_ml:
        n = len(re.findall(r"\b" + word + r"\b", texts[p]))
        if n:
            hits[p] = n
    check("%s word census exactly as censused" % word,
          hits == census, str(hits))
paths = sorted(
    p for p in tracked
    if re.search(r"(^|[/_.-])(num|big_int|ratio|arith)"
                 r"([/_.-]|$)", p.lower())
    and p != "scripts/ocaml_num_bigint_surface_audit.py")
check("tracked num/big_int/ratio/arith-token paths "
      "exactly the corpus arithmetic program",
      paths == ["test/corpus/01_arith.ml"], str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_num_bigint_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_num_bigint_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
