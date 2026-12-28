#!/usr/bin/env python3
"""Audit: OCAML_SA_KEEP_SA is documented where users look.

Separate linking streams the SA straight into the splitter and
never writes the whole .sa; compile.sh even removes a stale
OUT.sa/OUT.sa.idx left by an earlier build. Keeping the whole
.sa plus index beside the binary (for bisection, or handing
bear one file) takes OCAML_SA_KEEP_SA=1. docs/SEPARATE-SUPPLY.md
says so, but README's usage block listed the common environment
variables without it, so a reader following README alone could
not find the .sa after a separate build or learn the switch.

Pinned, 2026-12-28:
- compile.sh really streams (and drops stale .sa/.idx) when
  KEEP_SA is unset or 0, and keeps the whole .sa otherwise;
- docs/SEPARATE-SUPPLY.md still documents the switch;
- README's usage block names OCAML_SA_KEEP_SA=1 and says the
  separate default writes no whole .sa;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/keep_sa_claim_audit.py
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
supply = read("docs/SEPARATE-SUPPLY.md")

check("streaming path gated on KEEP_SA unset or 0",
      '[ -z "${OCAML_SA_KEEP_SA:-}" ] || '
      '[ "${OCAML_SA_KEEP_SA}" = "0" ]' in compile_sh)
check("streaming path removes stale whole .sa and index",
      'rm -f "$OUT.sa" "$OUT.sa.idx"' in compile_sh)
check("compile.sh comment says KEEP_SA=1 keeps whole .sa",
      "OCAML_SA_KEEP_SA=1 keeps the old" in compile_sh
      and "whole .sa and index beside the binary" in compile_sh)
check("SEPARATE-SUPPLY documents the switch",
      "OCAML_SA_KEEP_SA=1" in supply)

start = flat.find("用法速查")
end = flat.find("wasm 档", start)
usage_block = flat[start:end] if start != -1 and end != -1 else ""
check("README usage block found", bool(usage_block))
check("README names OCAML_SA_KEEP_SA=1",
      "OCAML_SA_KEEP_SA=1" in usage_block)
check("README says separate default writes no whole .sa",
      "分离链接默认不落整份 .sa" in usage_block)
check("README says KEEP_SA keeps .sa plus index",
      "保留整份 .sa 与 index" in usage_block)

check("README scripts index lists this audit",
      "scripts/keep_sa_claim_audit.py" in readme)
check("ci.yml runs this audit",
      "scripts/keep_sa_claim_audit.py" in
      read(".github/workflows/ci.yml"))

print("%d checks, %d failed" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
