#!/usr/bin/env python3
"""Audit: the frontend's own Random surface stays known.

Only fragments were pinned before (found 2026-12-29):
ocaml_runtime pins Random.int's one table row and
self_init/init/full_init at zero, ocaml_hash mentions
Random in passing.  The bare name, the quoted unit
name and the entropy seam underneath were unpinned.
The census is main-only: bare Random 6 in main (one
comment on seeding running Digest.string, four quoted
unit names in the dependency tables -- Random's own
row plus Hashtbl, Filename and Ephemeron rows listing
it -- and the Random.int table row), dce and
spawn_plan zero.  The only dotted entry spelling is
Random.int once; every other entry (bool, float,
bits, int32, int64, nativeint, full_int, self_init,
init, full_init, State and friends) is absent from
the frontend's own source, so the vendored random.ml
is the only implementation and the frontend never
calls it.  The lowercase seam is exactly three names:
ocaml_random_seed 3 (extern list, the
caml_sys_random_seed primitive's call, the runtime
template definition), sa_crypto_random_bytes 3
(extern declaration, template comment, the call
inside ocaml_random_seed) and caml_sys_random_seed 2
(primitive table row, template comment), plus the
bare words random 2, getrandom 2 and rand 2, all in
comments.  open Random and a Random__ mangled prefix
are zero.  That seam is the whole entropy story: if
ocaml_random_seed stopped calling
sa_crypto_random_bytes, or the primitive row drifted,
user Random.self_init would silently seed from
something else, surfacing only at review -- later
still behind the memory gate.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- bare Random and quoted unit name exactly as
  censused, per file;
- dotted Random.<entry> spellings exactly as
  censused (Random.int once, nothing else);
- lowercase random seam exactly as censused;
- open Random, Random__ and Random.State spellings
  appear nowhere in bin;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_random_surface_audit.py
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

BARE = {"bin/main.ml": 6}
QUOTED = {"bin/main.ml": 4}
DOTTED = {"bin/main.ml": {"Random.int": 1}}
SEAM = {"bin/main.ml": {
    "caml_sys_random_seed": 2, "getrandom": 2,
    "ocaml_random_seed": 3, "rand": 2, "random": 2,
    "sa_crypto_random_bytes": 3}}
ZERO = [
    r"\bopen Random\b",
    r"\bRandom__",
    r"\bRandom\.State\b",
]


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read_text(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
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
texts = {p: read_text(p) for p in bin_ml}
bare = {}
for p in bin_ml:
    n = len(re.findall(r"\bRandom\b", texts[p]))
    if n:
        bare[p] = n
check("bare Random exactly as censused", bare == BARE, str(bare))
quoted = {}
for p in bin_ml:
    n = texts[p].count('"Random"')
    if n:
        quoted[p] = n
check("quoted Random unit name exactly as censused",
      quoted == QUOTED, str(quoted))
dotted = {}
for p in bin_ml:
    c = dict(sorted(collections.Counter(
        re.findall(r"\b(Random\.[A-Za-z_][A-Za-z0-9_']*)",
                   texts[p])).items()))
    if c:
        dotted[p] = c
check("dotted Random.<entry> exactly as censused",
      dotted == DOTTED, str(dotted))
seam = {}
for p in bin_ml:
    c = collections.Counter(
        name for name in re.findall(r"\b([a-z][a-z0-9_]*)\b",
                                    texts[p])
        if "random" in name or name == "rand")
    if c:
        seam[p] = dict(sorted(c.items()))
check("lowercase random seam exactly as censused",
      seam == SEAM, str(seam))
zero_hits = collections.Counter()
for pattern in ZERO:
    for p in bin_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("no open Random/Random__/Random.State spellings",
      not zero_hits, str(dict(zero_hits)))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_random_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_random_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
