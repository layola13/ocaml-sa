#!/usr/bin/env python3
"""Audit: the frontend's own container surface stays known.

The OCaml frontend's Queue/Stack/Set/Map surface was
unpinned (found 2026-12-29): bin holds exactly three
.ml files, and the spelling census (strings, comments
and emitted runtime names included, as in the sibling
surface audits) has Queue 13 in main (the code_queue
worklist create/add/pop/is_empty plus capability-list
and Queue.Empty spellings), Stack 3 in main (one
Stack.create capability spelling, no real stack),
Set 8 in main (String.Set mem/elements/cardinal and
one Set.of_list comment), and Map exactly once in
main (a capability-list spelling, no real map). The
remaining Queue/Stack/Set/Map entry points and the
Set.Make/Map.Make functor spellings are zero. The
collection audit pins List/Array/Option and the hash
audit pins Hashtbl, but the container modules the
frontend itself drives its worklist with were
unpinned: one new Map.add or Queue.transfer slipped
into bin would quietly change the frontend's own
data-structure surface, surfacing only at review.

Pinned, 2026-12-29 (counts include this audit itself):
- tracked census at least 750, bin .ml set exactly the
  known three;
- Queue/Stack/Set/Map counts exactly as censused,
  per file;
- the unused container entry points and functor
  spellings appear nowhere in bin;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_container_surface_audit.py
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
    r"\bQueue\b": {'bin/main.ml': 13},
    r"\bQueue\.create\b": {'bin/main.ml': 2},
    r"\bQueue\.add\b": {'bin/main.ml': 1},
    r"\bQueue\.pop\b": {'bin/main.ml': 1},
    r"\bQueue\.is_empty\b": {'bin/main.ml': 1},
    r"\bQueue\.t\b": {'bin/main.ml': 1},
    r"\bQueue\.Empty\b": {'bin/main.ml': 3},
    r"\bStack\b": {'bin/main.ml': 3},
    r"\bStack\.create\b": {'bin/main.ml': 1},
    r"\bSet\b": {'bin/main.ml': 8},
    r"\bString\.Set\b": {'bin/main.ml': 5},
    r"\bSet\.mem\b": {'bin/main.ml': 1},
    r"\bSet\.elements\b": {'bin/main.ml': 2},
    r"\bSet\.cardinal\b": {'bin/main.ml': 2},
    r"\bSet\.of_list\b": {'bin/main.ml': 1},
    r"\bMap\b": {'bin/main.ml': 1},
}
ZERO = [r"\bQueue\.push\b",
        r"\bQueue\.take\b",
        r"\bQueue\.peek\b",
        r"\bQueue\.peek_opt\b",
        r"\bQueue\.top\b",
        r"\bQueue\.clear\b",
        r"\bQueue\.copy\b",
        r"\bQueue\.length\b",
        r"\bQueue\.iter\b",
        r"\bQueue\.fold\b",
        r"\bQueue\.transfer\b",
        r"\bQueue\.to_seq\b",
        r"\bQueue\.of_seq\b",
        r"\bQueue\.add_seq\b",
        r"\bStack\.push\b",
        r"\bStack\.pop\b",
        r"\bStack\.top\b",
        r"\bStack\.clear\b",
        r"\bStack\.copy\b",
        r"\bStack\.length\b",
        r"\bStack\.iter\b",
        r"\bStack\.fold\b",
        r"\bStack\.is_empty\b",
        r"\bStack\.to_seq\b",
        r"\bStack\.of_seq\b",
        r"\bSet\.empty\b",
        r"\bSet\.singleton\b",
        r"\bSet\.add\b",
        r"\bSet\.remove\b",
        r"\bSet\.union\b",
        r"\bSet\.inter\b",
        r"\bSet\.diff\b",
        r"\bSet\.compare\b",
        r"\bSet\.equal\b",
        r"\bSet\.subset\b",
        r"\bSet\.iter\b",
        r"\bSet\.fold\b",
        r"\bSet\.for_all\b",
        r"\bSet\.exists\b",
        r"\bSet\.filter\b",
        r"\bSet\.partition\b",
        r"\bSet\.split\b",
        r"\bSet\.find\b",
        r"\bSet\.choose\b",
        r"\bSet\.min_elt\b",
        r"\bSet\.max_elt\b",
        r"\bSet\.to_seq\b",
        r"\bSet\.of_seq\b",
        r"\bSet\.map\b",
        r"\bSet\.Make\b",
        r"\bMap\.empty\b",
        r"\bMap\.add\b",
        r"\bMap\.remove\b",
        r"\bMap\.find\b",
        r"\bMap\.find_opt\b",
        r"\bMap\.mem\b",
        r"\bMap\.iter\b",
        r"\bMap\.fold\b",
        r"\bMap\.map\b",
        r"\bMap\.mapi\b",
        r"\bMap\.filter\b",
        r"\bMap\.partition\b",
        r"\bMap\.split\b",
        r"\bMap\.merge\b",
        r"\bMap\.union\b",
        r"\bMap\.bindings\b",
        r"\bMap\.cardinal\b",
        r"\bMap\.choose\b",
        r"\bMap\.min_binding\b",
        r"\bMap\.max_binding\b",
        r"\bMap\.to_seq\b",
        r"\bMap\.of_seq\b",
        r"\bMap\.Make\b"]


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
check("no unused container entry points in bin",
      not zero_hits, str(dict(zero_hits)))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_container_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_container_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
