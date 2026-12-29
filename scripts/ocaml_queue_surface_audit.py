#!/usr/bin/env python3
"""Audit: the frontend's own Queue surface stays known.

The container audit pins bare Queue 13 in main and the
Queue.create/add/pop/is_empty/t/Empty dotted spellings
plus a batch of unused entries at zero.  The rest of
the Queue module surface was unpinned (found
2026-12-29).  Census: bare Queue is main 13, dce and
spawn_plan zero; the 13 are exactly the quoted unit
name twice (the dependency table "Queue" depends on
Seq, and the stdlib unit list), 9 dotted spellings
and 2 bare comment mentions.  Of the dotted 9, only
5 are plain code -- the code_queue worklist's
Queue.t/create/add/is_empty/pop -- while 1 is the
quoted "Queue.create" dispatch spelling and 3 are
Queue.Empty inside comments (one as
Stdlib.Queue.Empty, pinned exactly once).  open
Queue and the mangled prefix are zero, as are the
push/take/take_opt/peek/peek_opt/top/clear/copy/
length/iter/fold/transfer/to_seq/of_seq/add_seq
entry spellings listed below: the frontend drives
exactly one FIFO worklist and nothing else.  There
is a vendored stdlib/queue.ml (164 lines).  The
lowercase queue seam is dce 11, main 47, spawn_plan
0 (code_queue and friends, no module seam).  Tracked
paths carrying queue as a whole token are exactly
stdlib/queue.ml, test/corpus/70_queue_stack.ml and
test/uncaught/u25_queue_empty.ml (this audit aside),
and exactly 7 tracked non-bin .ml files name Queue,
44 mentions in all (70_queue_stack 26, format.ml 8).

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- bare/quoted Queue exactly as censused, per file,
  with the comment residual exact;
- dotted entry census exactly as censused, the
  quoted dispatch spelling and Stdlib.Queue exact;
- open/mangled and the unused dotted entries appear
  nowhere in bin;
- vendored stdlib/queue.ml present;
- lowercase queue seam exactly as censused;
- tracked queue-token paths exactly as censused
  (this audit aside);
- non-bin tracked .ml files naming Queue exactly
  as censused;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_queue_surface_audit.py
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
NON_BIN_QUEUE = {'examples/printexc.ml': 1,
 'stdlib/format.ml': 8, 'test/corpus/70_queue_stack.ml': 26,
 'test/corpus/72_stdlib_alias.ml': 1,
 'test/corpus/99_printexc.ml': 1,
 'test/threads/22_ococ_shape.ml': 5,
 'test/uncaught/u25_queue_empty.ml': 2}
ZERO = [
    r"\bQueue__",
    r"\bQueue\.push\b", r"\bQueue\.take\b",
    r"\bQueue\.take_opt\b", r"\bQueue\.peek\b",
    r"\bQueue\.peek_opt\b", r"\bQueue\.top\b",
    r"\bQueue\.clear\b", r"\bQueue\.copy\b",
    r"\bQueue\.length\b", r"\bQueue\.iter\b",
    r"\bQueue\.fold\b", r"\bQueue\.transfer\b",
    r"\bQueue\.to_seq\b", r"\bQueue\.of_seq\b",
    r"\bQueue\.add_seq\b",
]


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
texts = {p: read_text(p) for p in bin_ml}
bare = {p: len(re.findall(r"\bQueue\b", texts[p]))
        for p in bin_ml}
check("bare Queue exactly dce 0, main 13, spawn_plan 0",
      bare == {"bin/dce.ml": 0, "bin/main.ml": 13,
               "bin/spawn_plan.ml": 0}, str(bare))
quoted = {p: texts[p].count('"Queue"') for p in bin_ml}
check("quoted Queue exactly main 2",
      quoted == {"bin/dce.ml": 0, "bin/main.ml": 2,
                 "bin/spawn_plan.ml": 0}, str(quoted))
dotted_total = {p: len(re.findall(r"\bQueue\.", texts[p]))
                for p in bin_ml}
residual = {p: bare[p] - quoted[p] - dotted_total[p]
            for p in bin_ml}
check("comment residual exactly main 2",
      residual == {"bin/dce.ml": 0, "bin/main.ml": 2,
                   "bin/spawn_plan.ml": 0}, str(residual))
opens = {p: len(re.findall(r"\bopen Queue\b", texts[p]))
         for p in bin_ml}
check("open Queue exactly nowhere",
      opens == {"bin/dce.ml": 0, "bin/main.ml": 0,
                "bin/spawn_plan.ml": 0}, str(opens))
entries = {p: dict(collections.Counter(
    re.findall(r"\bQueue\.(\w+)", texts[p]))) for p in bin_ml}
check("dotted Queue entries exactly as censused",
      entries == {"bin/dce.ml": {},
                  "bin/main.ml": {"t": 1, "create": 2,
                                  "add": 1, "Empty": 3,
                                  "is_empty": 1, "pop": 1},
                  "bin/spawn_plan.ml": {}}, str(entries))
dispatch = {p: texts[p].count('"Queue.create"') for p in bin_ml}
check("quoted Queue.create exactly main 1",
      dispatch == {"bin/dce.ml": 0, "bin/main.ml": 1,
                   "bin/spawn_plan.ml": 0}, str(dispatch))
stdlib_q = {p: len(re.findall(r"\bStdlib\.Queue\b", texts[p]))
            for p in bin_ml}
check("Stdlib.Queue exactly main 1 (comment)",
      stdlib_q == {"bin/dce.ml": 0, "bin/main.ml": 1,
                   "bin/spawn_plan.ml": 0}, str(stdlib_q))
zero_hits = collections.Counter()
for pattern in ZERO:
    for p in bin_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("no mangled/unused entries in bin",
      not zero_hits, str(dict(zero_hits)))
check("vendored stdlib/queue.ml present",
      "stdlib/queue.ml" in tracked)
lower = {p: len(re.findall(r"\bqueue\b", texts[p]))
         for p in bin_ml}
check("lowercase queue exactly dce 11, main 47, spawn_plan 0",
      lower == {"bin/dce.ml": 11, "bin/main.ml": 47,
                "bin/spawn_plan.ml": 0}, str(lower))
queue_paths = sorted(
    p for p in tracked
    if re.search(r"(?<![a-z])queue(?![a-z0-9])", p.lower())
    and p != "scripts/ocaml_queue_surface_audit.py")
check("tracked queue-token paths exactly as censused",
      queue_paths == ["stdlib/queue.ml",
                      "test/corpus/70_queue_stack.ml",
                      "test/uncaught/u25_queue_empty.ml"],
      str(queue_paths))
non_bin = {}
for p in tracked:
    if p.endswith(".ml") and not p.startswith("bin/"):
        n = len(re.findall(r"\bQueue\b", read_text(p)))
        if n:
            non_bin[p] = n
check("non-bin .ml Queue mentions exactly as censused",
      non_bin == NON_BIN_QUEUE, str(non_bin))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_queue_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_queue_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
