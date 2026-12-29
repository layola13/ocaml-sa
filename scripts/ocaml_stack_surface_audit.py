#!/usr/bin/env python3
"""Audit: the frontend's own Stack surface stays known.

The container audit pins bare Stack 3 in main, the
Stack.create spelling once and a batch of unused
entries at zero.  The rest of the Stack module
surface was unpinned (found 2026-12-29).  Census:
bare Stack is main 3, dce and spawn_plan zero; the
3 are exactly the quoted unit name twice (the
dependency table "Stack" depends on List and Seq,
and the stdlib unit list) plus the quoted
"Stack.create" dispatch spelling once, with no
comment residual and no plain code call: unlike
the Queue worklist, the frontend never drives a
Stack itself.  open Stack, the mangled prefix and
Stdlib.Stack are zero, as are the t/Empty/push/
pop/top_opt/clear/copy/length/iter/fold/is_empty/
to_seq/of_seq/add_seq entry spellings listed
below: stack algebra stays inside the vendored
module (Format's own stack is the big non-bin
consumer).  There is a vendored stdlib/stack.ml
(65 lines).  The lowercase stack seam is dce 39,
main 159, spawn_plan 0 (shadow stack and call
stack vocabulary, no module seam).  Tracked paths
carrying stack as a whole token are exactly
stdlib/stack.ml, test/corpus/70_queue_stack.ml and
test/threads/19_churn_stack.ml (this audit aside),
and exactly 6 tracked non-bin .ml files name Stack,
75 mentions in all (format.ml 35, 70_queue_stack
24).

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- bare/quoted Stack exactly as censused, per file,
  with the comment residual exact;
- dotted entry census exactly the quoted create;
- open/mangled/Stdlib.Stack and the unused dotted
  entries appear nowhere in bin;
- vendored stdlib/stack.ml present;
- lowercase stack seam exactly as censused;
- tracked stack-token paths exactly as censused
  (this audit aside);
- non-bin tracked .ml files naming Stack exactly
  as censused;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_stack_surface_audit.py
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
NON_BIN_STACK = {'stdlib/format.ml': 35,
 'stdlib/printexc.ml': 1, 'test/corpus/48_modules.ml': 7,
 'test/corpus/54_labels_modules.ml': 7,
 'test/corpus/70_queue_stack.ml': 24,
 'test/corpus/99_printexc.ml': 1}
ZERO = [
    r"\bStack__", r"\bStdlib\.Stack\b",
    r"\bStack\.t\b", r"\bStack\.Empty\b",
    r"\bStack\.push\b", r"\bStack\.pop\b",
    r"\bStack\.pop_opt\b", r"\bStack\.top\b",
    r"\bStack\.top_opt\b", r"\bStack\.clear\b",
    r"\bStack\.copy\b", r"\bStack\.length\b",
    r"\bStack\.iter\b", r"\bStack\.fold\b",
    r"\bStack\.is_empty\b", r"\bStack\.to_seq\b",
    r"\bStack\.of_seq\b", r"\bStack\.add_seq\b",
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
bare = {p: len(re.findall(r"\bStack\b", texts[p]))
        for p in bin_ml}
check("bare Stack exactly dce 0, main 3, spawn_plan 0",
      bare == {"bin/dce.ml": 0, "bin/main.ml": 3,
               "bin/spawn_plan.ml": 0}, str(bare))
quoted = {p: texts[p].count('"Stack"') for p in bin_ml}
check("quoted Stack exactly main 2",
      quoted == {"bin/dce.ml": 0, "bin/main.ml": 2,
                 "bin/spawn_plan.ml": 0}, str(quoted))
dotted_total = {p: len(re.findall(r"\bStack\.", texts[p]))
                for p in bin_ml}
residual = {p: bare[p] - quoted[p] - dotted_total[p]
            for p in bin_ml}
check("comment residual exactly nowhere",
      residual == {"bin/dce.ml": 0, "bin/main.ml": 0,
                   "bin/spawn_plan.ml": 0}, str(residual))
opens = {p: len(re.findall(r"\bopen Stack\b", texts[p]))
         for p in bin_ml}
check("open Stack exactly nowhere",
      opens == {"bin/dce.ml": 0, "bin/main.ml": 0,
                "bin/spawn_plan.ml": 0}, str(opens))
entries = {p: dict(collections.Counter(
    re.findall(r"\bStack\.(\w+)", texts[p]))) for p in bin_ml}
check("dotted Stack entries exactly create 1 in main",
      entries == {"bin/dce.ml": {},
                  "bin/main.ml": {"create": 1},
                  "bin/spawn_plan.ml": {}}, str(entries))
dispatch = {p: texts[p].count('"Stack.create"') for p in bin_ml}
check("quoted Stack.create exactly main 1",
      dispatch == {"bin/dce.ml": 0, "bin/main.ml": 1,
                   "bin/spawn_plan.ml": 0}, str(dispatch))
zero_hits = collections.Counter()
for pattern in ZERO:
    for p in bin_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("no mangled/Stdlib.Stack/unused entries in bin",
      not zero_hits, str(dict(zero_hits)))
check("vendored stdlib/stack.ml present",
      "stdlib/stack.ml" in tracked)
lower = {p: len(re.findall(r"\bstack\b", texts[p]))
         for p in bin_ml}
check("lowercase stack exactly dce 39, main 159, spawn_plan 0",
      lower == {"bin/dce.ml": 39, "bin/main.ml": 159,
                "bin/spawn_plan.ml": 0}, str(lower))
stack_paths = sorted(
    p for p in tracked
    if re.search(r"(?<![a-z])stack(?![a-z0-9])", p.lower())
    and p != "scripts/ocaml_stack_surface_audit.py")
check("tracked stack-token paths exactly as censused",
      stack_paths == ["stdlib/stack.ml",
                      "test/corpus/70_queue_stack.ml",
                      "test/threads/19_churn_stack.ml"],
      str(stack_paths))
non_bin = {}
for p in tracked:
    if p.endswith(".ml") and not p.startswith("bin/"):
        n = len(re.findall(r"\bStack\b", read_text(p)))
        if n:
            non_bin[p] = n
check("non-bin .ml Stack mentions exactly as censused",
      non_bin == NON_BIN_STACK, str(non_bin))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_stack_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_stack_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
