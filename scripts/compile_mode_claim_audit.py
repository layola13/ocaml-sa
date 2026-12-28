#!/usr/bin/env python3
"""Audit: compile.sh's three modes are documented everywhere.

compile.sh parses three mode flags -- --separate, --single
and --chunks-only, last one wins -- and OCAML_SA_SEPARATE
sets the separate default from the environment. The README
usage block listed only --separate and --chunks-only, never
mentioned --single or OCAML_SA_SEPARATE, and compile.sh's own
header comment lacked the --single lines too. A reader of
the README had no way to force the whole-program shape back
or to learn the environment default exists.

Pinned, 2026-12-28:
- the parser really accepts all three flags, last-wins, and
  --single clears both SEPARATE and CHUNKS_ONLY;
- OCAML_SA_SEPARATE seeds SEPARATE (0 means off);
- compile.sh's header comment and usage() name all three;
- README's usage block lists --single and states the
  last-wins rule plus the OCAML_SA_SEPARATE default;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/compile_mode_claim_audit.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


readme = read("README.md")
flat = " ".join(readme.split())
compile_sh = read("compile.sh")
header = compile_sh.split("set -euo pipefail")[0]

for flag in ("--separate", "--single", "--chunks-only"):
    check("parser accepts %s" % flag,
          '"%s"' % flag in compile_sh)
check("--single clears SEPARATE and CHUNKS_ONLY",
      '--single) SEPARATE=""; CHUNKS_ONLY="" ;;' in compile_sh)
check("mode flags are last-wins in the parser loop",
      "Mode flags are last-wins" in compile_sh)
check("OCAML_SA_SEPARATE seeds the separate default",
      'SEPARATE="${OCAML_SA_SEPARATE:-}"' in compile_sh
      and 'if [ "$SEPARATE" = "0" ]' in compile_sh)

for flag in ("--separate", "--single", "--chunks-only"):
    check("compile.sh header comment names %s" % flag,
          flag in header)
check("usage() names all three modes",
      "[--separate|--single|--chunks-only]" in compile_sh)

start = flat.find("用法速查")
end = flat.find("项目模式下", start)
usage_block = flat[start:end] if start != -1 and end != -1 else ""
check("README usage block found", bool(usage_block))
for flag in ("--separate", "--single", "--chunks-only"):
    check("README usage block lists %s" % flag,
          flag in usage_block)
check("README states the last-wins rule",
      "最后一个为准" in usage_block)
check("README states the OCAML_SA_SEPARATE default",
      "OCAML_SA_SEPARATE" in usage_block)

check("README scripts index lists this audit",
      "scripts/compile_mode_claim_audit.py" in readme)
check("ci.yml runs this audit",
      "scripts/compile_mode_claim_audit.py" in
      read(".github/workflows/ci.yml"))

print("%d checks, %d failed" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
