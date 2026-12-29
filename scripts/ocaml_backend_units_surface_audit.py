#!/usr/bin/env python3
"""Audit: the frontend names no bytecomp/optcomp backend unit.

The dune audit pins the link line to compiler-libs.common
plus unix, and the compiler-libs audit pins the common
core units the frontend actually uses, but nothing pinned
the other side of that seam (found 2026-12-29): the
bytecomp, middle-end and optcomp unit names.  The
frontend stops at the Typedtree and emits target-neutral
SA for the asm/C/WASM/JS backends; one Lambda, Translcore,
Bytegen, Asmgen or Cmm reference slipped into bin would
quietly tie it to stock's bytecode or native pipeline,
surfacing only at backend integration.  Census of 52
named backend units: 48 appear nowhere in bin at all,
and the remaining four -- Closure, Inlining, Split, Emit
-- appear exactly once each, all in dce comments
(closure construction, inlining cost, split-stream,
emit into a side buffer), never dotted, quoted or
opened.  The lowercase seam is a single lambda in a
main comment (stock's own lambda shape for binding
operators); bytegen/asmgen/cmm/clambda/flambda/
translcore/bytecomp/optcomp/middle_end and the dotted
library spellings compiler-libs.bytecomp/optcomp are
all zero.  No tracked path carries lambda, bytegen,
asmgen, cmm, clambda, flambda, bytecomp or optcomp as a
whole token, and no tracked non-bin .ml names Lambda,
Bytegen, Asmgen, Cmm, Clambda, Translcore or Emitcode;
Flambda appears once, in the vendored
stdlib/camlinternalAtomic.ml header.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly the
  known three;
- the 52 backend unit names exactly as censused, per
  file, the four comment words never dotted/quoted/open;
- lowercase backend seam exactly as censused, library
  spellings zero;
- tracked backend-token paths exactly none (this audit
  aside);
- non-bin tracked .ml backend mentions exactly as
  censused;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_backend_units_surface_audit.py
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
ZERO_UNITS = [
    "Arch", "Archaux", "Arm_proc", "Asmgen", "Bytegen",
    "Clambda", "Cmm", "Cmmgen", "Coloring", "Compilenv",
    "Dll", "Emitaux", "Emitcode", "Flambda", "Genprintval",
    "Instr", "Interf", "Lambda", "Linearize", "Mach",
    "Opcodes", "Polling", "Power_proc", "Printclambda",
    "Printcmm", "Printlambda", "Printlinear", "Printmach",
    "Proc", "Regalloc", "Reload", "Riscv_proc", "S390x_proc",
    "Schedgen", "Selection", "Simplif", "Spill", "Symtable",
    "Translclass", "Translcore", "Translinfo", "Translmod",
    "Translobj", "X86_ast", "X86_dsl", "X86_gas", "X86_masm",
    "X86_proc",
]
COMMENT_UNITS = ["Closure", "Emit", "Inlining", "Split"]
LOWER = {
    "lambda": {"bin/dce.ml": 0, "bin/main.ml": 1,
               "bin/spawn_plan.ml": 0},
    "bytegen": 0, "asmgen": 0, "cmm": 0, "clambda": 0,
    "flambda": 0, "translcore": 0, "bytecomp": 0,
    "optcomp": 0, "middle_end": 0,
}
PATH_TOKENS = ["lambda", "bytegen", "asmgen", "cmm",
               "clambda", "flambda", "bytecomp", "optcomp"]
NON_BIN = {
    "Lambda": {}, "Bytegen": {}, "Asmgen": {}, "Cmm": {},
    "Clambda": {}, "Translcore": {}, "Emitcode": {},
    "Flambda": {"stdlib/camlinternalAtomic.ml": 1},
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
check("backend unit census is 48 zero plus 4 comment words",
      len(ZERO_UNITS) == 48 and len(COMMENT_UNITS) == 4)
zero_hits = collections.Counter()
for unit in ZERO_UNITS:
    for p in bin_ml:
        n = len(re.findall(r"\b" + unit + r"\b", texts[p]))
        if n:
            zero_hits[p + " " + unit] += n
check("48 backend units appear nowhere in bin",
      not zero_hits, str(dict(zero_hits)))
for unit in COMMENT_UNITS:
    bare = {p: len(re.findall(r"\b" + unit + r"\b", texts[p]))
            for p in bin_ml}
    check("bare %s exactly dce 1, main 0, spawn_plan 0" % unit,
          bare == {"bin/dce.ml": 1, "bin/main.ml": 0,
                   "bin/spawn_plan.ml": 0}, str(bare))
    shaped = {p: (len(re.findall(r"\b" + unit + r"\.", texts[p]))
                  + texts[p].count('"' + unit + '"')
                  + len(re.findall(r"\bopen " + unit + r"\b",
                                   texts[p])))
              for p in bin_ml}
    check("%s never dotted, quoted or opened" % unit,
          shaped == {"bin/dce.ml": 0, "bin/main.ml": 0,
                     "bin/spawn_plan.ml": 0}, str(shaped))
for word, expected in sorted(LOWER.items()):
    got = {p: len(re.findall(r"\b" + word + r"\b", texts[p]))
           for p in bin_ml}
    want = expected if isinstance(expected, dict) else {
        p: expected for p in bin_ml}
    check("lowercase %s exactly as censused" % word,
          got == want, str(got))
for lib in ["compiler-libs.bytecomp", "compiler-libs.optcomp",
            "compiler-libs.middle_end"]:
    got = {p: texts[p].count(lib) for p in bin_ml}
    check("%s spelling nowhere in bin" % lib,
          got == {p: 0 for p in bin_ml}, str(got))
for token in PATH_TOKENS:
    paths = sorted(
        p for p in tracked
        if re.search(r"(?<![a-z])" + token + r"(?![a-z0-9])",
                     p.lower())
        and p != "scripts/ocaml_backend_units_surface_audit.py")
    check("tracked %s-token paths exactly none" % token,
          paths == [], str(paths))
for unit, expected in sorted(NON_BIN.items()):
    hits = {}
    for p in tracked:
        if p.endswith(".ml") and not p.startswith("bin/"):
            n = len(re.findall(r"\b" + unit + r"\b", read_text(p)))
            if n:
                hits[p] = n
    check("non-bin .ml %s mentions exactly as censused" % unit,
          hits == expected, str(hits))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_backend_units_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_backend_units_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
