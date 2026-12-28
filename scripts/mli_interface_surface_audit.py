#!/usr/bin/env python3
"""Audit: the tracked .mli interface surface keeps its shape.

Sixteen tracked .mli files (found 2026-12-28): six vendored under
libraries/ (notty five, uutf one) and ten of our own (one example,
nine test projects). ocaml_source pins the census and fixture_pair
pins .mli/.ml pairing, but the interface content itself was
unpinned: 1784 lines total, 60 top-level val, 18 type, 16 module
and 2 exception declarations, the vendored notty.mli alone at 964
lines while every own interface stays at nine lines or fewer --
that smallness is the point of the exercise (geom.mli says so in
its first line: the interface exposes only what outsiders should
know). Nothing pinned any of it, so an own .mli quietly growing
into a second implementation surface, a vendored header losing its
copyright or do-not-edit notice in a re-vendor, or a seventeenth
interface landing unreviewed would surface only at build time --
later still under the memory gate.

Pinned, 2026-12-28:
- the tracked .mli set is exactly the six vendored plus ten own;
- every .mli has its same-stem .ml tracked beside it;
- declaration census floors: val at least 60, type at least 18,
  module at least 16, exception at least 2, lines at least 1784;
- every own interface is at most 16 lines (currently nine max);
- vendored headers: notty/notty_unix/notty_uucp carry Copyright,
  notty_uucp_data carries Do not edit, the two dashed-banner
  files (notty_grapheme_cluster, uutf) keep their banner;
- no .mli uses include or external; the only top-level open is
  notty_unix opening Notty;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/mli_interface_surface_audit.py
"""
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
VENDORED = [
    "libraries/notty/notty.mli",
    "libraries/notty/notty_grapheme_cluster.mli",
    "libraries/notty/notty_unix.mli",
    "libraries/notty/notty_uucp.mli",
    "libraries/notty/notty_uucp_data.mli",
    "libraries/uutf/uutf.mli",
]
OWN = [
    "examples/project/geom.mli",
    "test/projects/cyclic/ring.mli",
    "test/projects/functors/table.mli",
    "test/projects/interfaces/store.mli",
    "test/projects/labels/geom.mli",
    "test/projects/lazy/config.mli",
    "test/projects/lazy/stream.mli",
    "test/projects/scanf_config/parser.mli",
    "test/projects/variants/eval.mli",
    "test/projects/variants/tok.mli",
]
KNOWN = VENDORED + OWN
FLOORS = {"val": 60, "type": 18, "module": 16, "exception": 2}


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


tracked = subprocess.check_output(
    ["git", "ls-files"], cwd=ROOT, text=True).splitlines()
mli = sorted(p for p in tracked if p.endswith(".mli"))
check("tracked .mli set is exactly six vendored plus ten own",
      mli == sorted(KNOWN), str(mli))
check("every .mli has its .ml tracked beside it",
      all(p[:-1] in tracked for p in KNOWN),
      str([p for p in KNOWN if p[:-1] not in tracked]))

bodies = {rel: read(rel) for rel in KNOWN}
for kind, floor in sorted(FLOORS.items()):
    n = sum(len(re.findall(r"^%s " % kind, bodies[r], re.M))
            for r in KNOWN)
    check("top-level %s census at least %d" % (kind, floor),
          n >= floor, str(n))
total_lines = sum(len(bodies[r].splitlines()) for r in KNOWN)
check("total .mli lines at least 1784", total_lines >= 1784,
      str(total_lines))

fat = [(r, len(bodies[r].splitlines())) for r in OWN
       if len(bodies[r].splitlines()) > 16]
check("every own interface is at most 16 lines", not fat, str(fat))

for rel in ("libraries/notty/notty.mli",
            "libraries/notty/notty_unix.mli",
            "libraries/notty/notty_uucp.mli"):
    check("%s header carries Copyright" % rel,
          "Copyright" in bodies[rel].splitlines()[0],
          bodies[rel].splitlines()[0])
check("notty_uucp_data header says Do not edit",
      bodies["libraries/notty/notty_uucp_data.mli"]
      .splitlines()[0].startswith("(* Do not edit."),
      bodies["libraries/notty/notty_uucp_data.mli"].splitlines()[0])
for rel in ("libraries/notty/notty_grapheme_cluster.mli",
            "libraries/uutf/uutf.mli"):
    check("%s keeps its dashed banner" % rel,
          bodies[rel].splitlines()[0].startswith("(*---"),
          bodies[rel].splitlines()[0])

bad = [(r, kw) for r in KNOWN for kw in ("include", "external")
       if re.search(r"^%s " % kw, bodies[r], re.M)]
check("no .mli uses include or external", not bad, str(bad))
opens = [(r, l) for r in KNOWN
         for l in bodies[r].splitlines() if l.startswith("open ")]
check("the only top-level open is notty_unix opening Notty",
      opens == [("libraries/notty/notty_unix.mli", "open Notty")],
      str(opens))

readme = read("README.md")
ci = read(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/mli_interface_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/mli_interface_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
