#!/usr/bin/env python3
"""Audit: the frontend's own Callback surface stays known.

No ocaml_* audit pinned Callback (found 2026-12-29):
the frontend itself never calls it.  Callback.register
appears exactly twice in bin/main.ml -- once in the
comment explaining that the named-value registry does
not exist, and once as a preload probe string -- and
dce/spawn_plan have no Callback spelling at all.
register_exception and open Callback are zero.  The
runtime seam is one row, caml_register_named_value
(main 1), which drops the registration and returns
unit: Printexc's initializer registers its uncaught
handler through it, and the driver wires that handler
in directly instead, so dropping loses nothing there.
Callback.register for user code would need a real
registry plus a way for outside code to call in (the
dlopen trampoline conversation); the caml_callback*/
caml_named_value/ocaml_callback*/sa_callback*
spellings are all zero, so no call-in path exists or
is pretended.  One new Callback entry in bin, or one
caml_callback name in the emitted seam, would quietly
promise a host call-in surface every backend (asm, C,
WASM, JS) must then supply, surfacing at integration.

Pinned, 2026-12-29 (counts include this audit itself):
- tracked census at least 750, bin .ml set exactly the
  known three;
- Callback/callback/caml_register_named_value counts
  exactly as censused, per file;
- register_exception, open Callback and the
  caml_callback*/caml_named_value/ocaml_callback*/
  sa_callback* spellings appear nowhere in bin;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_callback_surface_audit.py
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
    r"\bCallback\b": {"bin/main.ml": 2},
    r"Callback\.register\b": {"bin/main.ml": 2},
    r'"Callback\.register"': {"bin/main.ml": 1},
    r"\bcallback\b": {"bin/main.ml": 8},
    r"callback_weight\b": {"bin/main.ml": 2},
    r"iter_callback\b": {"bin/main.ml": 2},
    r"caml_register_named_value\b": {"bin/main.ml": 1},
    r"register_named\w*": {"bin/main.ml": 1},
    r"named_value\w*": {"bin/main.ml": 1},
}
ZERO = [
    r"Callback\.register_exception\b", r"\bregister_exception\b",
    r"open Callback\b", r'"Callback"',
    r"caml_callback\w*", r"caml_named_value\b",
    r"ocaml_callback\w*", r"sa_callback\w*",
    r"\bcaml_callback_exn\b", r"\bcaml_callbackN\b",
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
for pattern, expected in EXACT.items():
    hits = {p: len(re.findall(pattern, texts[p], re.M))
            for p in bin_ml}
    hits = {p: n for p, n in hits.items() if n}
    check("%s counts exactly as censused" % pattern,
          hits == expected, str(hits))
zero_hits = collections.Counter()
for pattern in ZERO:
    for p in bin_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("no register_exception/call-in spellings in bin",
      not zero_hits, str(dict(zero_hits)))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_callback_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_callback_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
