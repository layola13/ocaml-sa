#!/usr/bin/env python3
"""Audit: the ppx/camlp4 preprocessor absence surface.

The toolchain audit pins only that bin never names the
ppx and camlp4 tools, but nothing pinned the stock
preprocessor surface itself (found 2026-12-29).
Census: no tracked .ml names ppx, camlp4, camlp5,
Ppxlib or Ast_mapper -- all zero, quoted or bare; no
tracked .ml or .mli carries a deriving attribute;
Parsetree appears exactly once, in bin/main.ml, where
the frontend reads an attribute itself; and no tracked
path carries a ppx or camlp token.  This frontend
parses OCaml source itself and runs no preprocessor
step, so a user project relying on ppx extensions or
deriving has no expansion step here today.  That
absence should change only deliberately, with a
preprocessor story, not drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- ppx, camlp4, camlp5, Ppxlib and Ast_mapper appear
  nowhere in any tracked .ml, and the quoted ppx and
  camlp4 names appear nowhere either;
- no deriving attribute in any tracked .ml or .mli;
- Parsetree exactly once, in bin/main.ml;
- tracked ppx/camlp-token paths exactly none (this
  audit aside);
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_ppx_camlp4_surface_audit.py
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
ZERO_PATTERNS = [r"\bppx\b", r"\bcamlp4\b", r"\bcamlp5\b",
                 r"\bPpxlib\b", r"\bAst_mapper\b"]
QUOTED_ZERO = ['"ppx"', '"camlp4"']
SELF = "scripts/ocaml_ppx_camlp4_surface_audit.py"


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
for pattern in ZERO_PATTERNS:
    for p in all_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("preprocessor names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted preprocessor names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
deriving_hits = collections.Counter()
for p in tracked:
    if p.endswith((".ml", ".mli")):
        n = read_text(p).count("[@@deriving")
        if n:
            deriving_hits[p] += n
check("no deriving attribute in tracked .ml/.mli",
      not deriving_hits, str(dict(deriving_hits)))
parsetree = {p: len(re.findall(r"\bParsetree\b", texts[p]))
             for p in all_ml}
parsetree = {p: n for p, n in parsetree.items() if n}
check("Parsetree exactly once in bin/main.ml",
      parsetree == {"bin/main.ml": 1}, str(parsetree))
paths = sorted(
    p for p in tracked
    if re.search(r"(^|[/_.-])(ppx|camlp[45]?)([/_.-]|$)",
                 p.lower())
    and p != SELF)
check("tracked ppx/camlp-token paths exactly none",
      paths == [], str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
