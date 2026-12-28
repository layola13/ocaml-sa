#!/usr/bin/env python3
"""Audit: compile.sh default outputs and --help are documented.

compile.sh has default outputs when -o is omitted (single file:
the .ml name minus its suffix; project: DIR/main) and accepts
-h/--help only in the input position, after any mode flags --
prog.ml --help is an unexpected argument. The README usage
block showed -o on every line, never stated the defaults, and
never mentioned --help, so a reader could not tell where the
product lands without -o or that a help flag exists.

Pinned, 2026-12-28:
- the parser really defaults single-file output to the input
  name minus .ml and project output to DIR/main, and -o
  overrides both;
- -h/--help is matched in the input case, before --project,
  and trailing arguments are rejected;
- README's usage block states both defaults and --help;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/compile_default_output_claim_audit.py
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

check("single-file default output strips .ml",
      'OUT="${IN%.ml}"' in compile_sh)
check("project default output is DIR/main",
      'OUT="$DIR/main"' in compile_sh)
check("-o overrides the default",
      'if [ "${1:-}" = "-o" ]' in compile_sh
      and 'OUT="$2"' in compile_sh)
check("-h/--help matched in the input position",
      "-h|--help) usage; exit 0 ;;" in compile_sh
      and compile_sh.index("-h|--help)")
      < compile_sh.index("--project)"))
check("trailing arguments are rejected",
      'die "unexpected argument: $1"' in compile_sh)

start = flat.find("用法速查")
end = flat.find("项目模式下", start)
usage_block = flat[start:end] if start != -1 and end != -1 else ""
check("README usage block found", bool(usage_block))
check("README states the single-file default output",
      "去掉 .ml 后缀" in usage_block)
check("README states the project default output",
      "DIR/main" in usage_block)
check("README mentions --help", "--help" in usage_block)

check("README scripts index lists this audit",
      "scripts/compile_default_output_claim_audit.py" in readme)
check("ci.yml runs this audit",
      "scripts/compile_default_output_claim_audit.py" in
      read(".github/workflows/ci.yml"))

print("%d checks, %d failed" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
