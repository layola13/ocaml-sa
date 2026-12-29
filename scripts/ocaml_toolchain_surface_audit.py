#!/usr/bin/env python3
"""Audit: the frontend's external OCaml toolchain surface.

The dune audit pins the link line, the compiler-libs audit
pins the common core units and the backend-units audit pins
the bytecomp/optcomp seam, but nothing pinned which stock
OCaml command-line tools bin itself names (found
2026-12-29).  The shape matters for portability: the driver
leans on ocamldep for unit order and on stock ocamlc for
.cmi production as referee, and deliberately has no package
flags -- one comment says units arrive via -I +unix or
through ocamlfind on the stock side, while our driver
takes explicit include dirs instead.  Census: bin names
exactly four tools, all in main, never quoted (so bin never
spawns them by name; spawning lives in the driver scripts):
ocamldep 14, ocamlc 10, ocamlopt 1 (a Printexc probe
comment), ocamlfind 1 (the no-package-flags comment).
Fourteen further tools -- findlib, opam, ocamlbuild,
ocamlmktop, ocamldebug, ocamlprof, ocamldoc, ocamllex,
ocamlyacc, camlp4, menhir, ppx, ocamlrun, ocamlobjinfo --
appear nowhere in bin.  No tracked path carries any of the
eighteen tool names as a whole token (this audit and the
ocamldoc, ocamllex/ocamlyacc, ppx/camlp4,
opam/findlib, ocamlbuild, menhir and ocamlrun absence audits aside, whose own filenames carry the tool names
they pin),
and non-bin .ml mentions are exactly ocamldep/ocamlc once
each in examples/project/main.ml, ocamlc once in
test/corpus/99_printexc.ml and ocamlopt once in
test/threads/18_finaliser_weak.ml.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly the
  known three;
- the four named tools exactly as censused per file,
  never quoted;
- the fourteen unnamed tools nowhere in bin;
- tracked tool-token paths exactly none (this audit and
  the seven tool-named absence audits aside);
- non-bin tracked .ml tool mentions exactly as censused;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_toolchain_surface_audit.py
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
NAMED = {
    "ocamldep": {"bin/dce.ml": 0, "bin/main.ml": 14,
                 "bin/spawn_plan.ml": 0},
    "ocamlc": {"bin/dce.ml": 0, "bin/main.ml": 10,
               "bin/spawn_plan.ml": 0},
    "ocamlopt": {"bin/dce.ml": 0, "bin/main.ml": 1,
                 "bin/spawn_plan.ml": 0},
    "ocamlfind": {"bin/dce.ml": 0, "bin/main.ml": 1,
                  "bin/spawn_plan.ml": 0},
}
ZERO = [
    "findlib", "opam", "ocamlbuild", "ocamlmktop",
    "ocamldebug", "ocamlprof", "ocamldoc", "ocamllex",
    "ocamlyacc", "camlp4", "menhir", "ppx", "ocamlrun",
    "ocamlobjinfo",
]
TOOL_NAMED_AUDITS = {
    "scripts/ocaml_toolchain_surface_audit.py",
    "scripts/ocaml_ocamldoc_surface_audit.py",
    "scripts/ocaml_ocamllex_ocamlyacc_surface_audit.py",
    "scripts/ocaml_ppx_camlp4_surface_audit.py",
    "scripts/ocaml_opam_findlib_surface_audit.py",
    "scripts/ocaml_ocamlbuild_surface_audit.py",
    "scripts/ocaml_menhir_surface_audit.py",
    "scripts/ocaml_ocamlrun_surface_audit.py",
}
NON_BIN = {
    "ocamldep": {"examples/project/main.ml": 1},
    "ocamlc": {"examples/project/main.ml": 1,
               "test/corpus/99_printexc.ml": 1},
    "ocamlopt": {"test/threads/18_finaliser_weak.ml": 1},
    "ocamlfind": {},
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
texts = {p: read_text(p) for p in bin_ml}
check("toolchain census is 4 named plus 14 zero",
      len(NAMED) == 4 and len(ZERO) == 14)
for tool, expected in sorted(NAMED.items()):
    got = {p: len(re.findall(r"\b" + tool + r"\b", texts[p]))
           for p in bin_ml}
    check("bare %s exactly as censused" % tool,
          got == expected, str(got))
    quoted = {p: texts[p].count('"' + tool + '"') for p in bin_ml}
    check("%s never quoted in bin" % tool,
          quoted == {p: 0 for p in bin_ml}, str(quoted))
zero_hits = collections.Counter()
for tool in ZERO:
    for p in bin_ml:
        n = len(re.findall(r"\b" + tool + r"\b", texts[p]))
        if n:
            zero_hits[p + " " + tool] += n
check("14 further tools appear nowhere in bin",
      not zero_hits, str(dict(zero_hits)))
for token in sorted(list(NAMED) + ZERO):
    paths = sorted(
        p for p in tracked
        if re.search(r"(?<![a-z])" + token + r"(?![a-z0-9])",
                     p.lower())
        and p not in TOOL_NAMED_AUDITS)
    check("tracked %s-token paths exactly none" % token,
          paths == [], str(paths))
for tool, expected in sorted(NON_BIN.items()):
    hits = {}
    for p in tracked:
        if p.endswith(".ml") and not p.startswith("bin/"):
            n = len(re.findall(r"\b" + tool + r"\b", read_text(p)))
            if n:
                hits[p] = n
    check("non-bin .ml %s mentions exactly as censused" % tool,
          hits == expected, str(hits))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_toolchain_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_toolchain_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
