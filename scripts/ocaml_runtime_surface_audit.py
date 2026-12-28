#!/usr/bin/env python3
"""Audit: the frontend's own runtime-introspection surface stays known.

The OCaml frontend's Marshal/Obj/Gc/thread surface was
unpinned (found 2026-12-28): bin holds exactly three .ml
files, and Marshal appears main 24, dce 8 (to_string 5+1,
from_string 3+1, to_channel 6+1, from_channel 6+1,
from_bytes 1+1, data_size 1+1, to_buffer and to_bytes
main 1 each, header_size dce 2); Obj appears main 19
(repr 4, magic 2, set_field 2, field/tag/size 1 each,
Ephemeron spelling 5, mostly table rows and comments);
Gc appears main 59, dce 7 (get 7, set 10, quick_stat 8+2,
stat 3, minor 2, compact 1, finalise 2); Thread main 12
(create 5, exit 4, self 2), Mutex main 3, Condition
main 2, Weak.create and Random.int one table row each.
Marshal.from_channel_with_digest, Obj.dup, Obj.with_tag,
Gc.finalise_release, Gc.full_major, Thread.kill,
Thread.join, Random.self_init, Random.init, Weak.set and
Dynlink are all zero.  unsafe_surface pins cast and
unchecked-access spellings, ocaml_process/env/file/
net_time pin the external surfaces, but the runtime
introspection surface was unpinned: one casual
from_string on untrusted bytes or Obj.set_field slipped
into bin would quietly give the compiler an untrusted
input or a representation-layer back door, surfacing only
at review -- later still behind the memory gate.

Pinned, 2026-12-28 (counts include this audit itself):
- tracked census at least 737, bin .ml set exactly the
  known three (index paths, so an untracked scratch file
  cannot pad or trip the counts);
- Marshal/Obj/Gc/thread counts exactly as censused,
  per file;
- digest-checked unmarshal, object duplication, thread
  kill/join, random seeding and Dynlink spellings appear
  nowhere in bin;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/ocaml_runtime_surface_audit.py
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
EXACT = {
    r"Marshal\.": {"bin/dce.ml": 8, "bin/main.ml": 24},
    r"Marshal\.to_string\b": {"bin/dce.ml": 1, "bin/main.ml": 5},
    r"Marshal\.from_string\b": {"bin/dce.ml": 1, "bin/main.ml": 3},
    r"Marshal\.to_channel\b": {"bin/dce.ml": 1, "bin/main.ml": 6},
    r"Marshal\.from_channel\b": {"bin/dce.ml": 1, "bin/main.ml": 6},
    r"Marshal\.from_bytes\b": {"bin/dce.ml": 1, "bin/main.ml": 1},
    r"Marshal\.header_size\b": {"bin/dce.ml": 2},
    r"Obj\.": {"bin/main.ml": 19},
    r"Obj\.repr\b": {"bin/main.ml": 4},
    r"Obj\.magic\b": {"bin/main.ml": 2},
    r"Obj\.set_field\b": {"bin/main.ml": 2},
    r"Obj\.Ephemeron\b": {"bin/main.ml": 5},
    r"Gc\.": {"bin/dce.ml": 7, "bin/main.ml": 59},
    r"Gc\.get\b": {"bin/main.ml": 7},
    r"Gc\.set\b": {"bin/main.ml": 10},
    r"Gc\.quick_stat\b": {"bin/dce.ml": 2, "bin/main.ml": 8},
    r"Gc\.compact\b": {"bin/main.ml": 1},
    r"Thread\.": {"bin/main.ml": 12},
    r"Thread\.create\b": {"bin/main.ml": 5},
    r"Thread\.exit\b": {"bin/main.ml": 4},
    r"Mutex\.": {"bin/main.ml": 3},
    r"Condition\.": {"bin/main.ml": 2},
    r"Weak\.create\b": {"bin/main.ml": 1},
    r"Random\.int\b": {"bin/main.ml": 1},
}
ZERO = [
    r"Marshal\.from_channel_with_digest\b",
    r"Marshal\.from_string_with_digest\b",
    r"Obj\.dup\b", r"Obj\.with_tag\b",
    r"Gc\.finalise_release\b", r"Gc\.full_major\b",
    r"Gc\.major\b", r"Gc\.alarm\b",
    r"Thread\.kill\b", r"Thread\.join\b",
    r"Thread\.delay\b", r"Thread\.yield\b",
    r"Random\.self_init\b", r"Random\.init\b",
    r"Random\.full_init\b",
    r"Weak\.set\b", r"Weak\.get\b",
    r"Dynlink\.",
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
check("tracked census at least 737", len(tracked) >= 737,
      "%d tracked" % len(tracked))
bin_ml = sorted(p for p in tracked
                if p.startswith("bin/") and p.endswith(".ml"))
check("bin .ml set is exactly the known three",
      bin_ml == BIN_ML, str(bin_ml))

texts = {p: read_text(p) for p in bin_ml}
for pattern, expected in EXACT.items():
    hits = {p: len(re.findall(pattern, texts[p])) for p in bin_ml}
    hits = {p: n for p, n in hits.items() if n}
    check("%s counts exactly as censused" % pattern,
          hits == expected, str(hits))

zero_hits = collections.Counter()
for pattern in ZERO:
    for p in bin_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("no digest-unmarshal, dup, kill/join, seeding or Dynlink in bin",
      not zero_hits, str(dict(zero_hits)))

readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_runtime_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_runtime_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
