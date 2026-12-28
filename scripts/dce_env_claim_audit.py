#!/usr/bin/env python3
"""Audit: the OCAML_SA_NO_DCE alias and its precedence are documented.

compile.sh resolves the DCE mode from OCAML_SA_DCE (full by
default, std, no), and OCAML_SA_NO_DCE is an older alias for
turning elimination off -- but only when OCAML_SA_DCE is unset,
and OCAML_SA_NO_DCE=0 does not turn anything off. An unknown
OCAML_SA_DCE value dies loudly (exit 2) instead of silently
building another tier. README's quickstart documented the three
modes and --no-dce but never the alias or the precedence, so a
reader who set both variables could believe elimination was off
when the explicit OCAML_SA_DCE still won.

Pinned, 2026-12-28:
- compile.sh applies NO_DCE only when DCE is unset and NO_DCE
  is set and not 0, mapping it to OCAML_SA_DCE=no;
- compile.sh accepts exactly full|std|no and dies on unknown
  values;
- the frontend still parses --no-dce to Dce.No;
- README's DCE paragraph names the alias, the precedence, the
  =0 no-op, and the loud failure on unknown values;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/dce_env_claim_audit.py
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
main_ml = read("bin/main.ml")

check("NO_DCE applies only when DCE unset and NO_DCE not 0",
      '[ -z "${OCAML_SA_DCE:-}" ] && '
      '[ -n "${OCAML_SA_NO_DCE:-}" ] && '
      '[ "${OCAML_SA_NO_DCE}" != "0" ]' in compile_sh)
check("NO_DCE maps to OCAML_SA_DCE=no",
      "OCAML_SA_DCE=no" in compile_sh)
check("compile.sh accepts exactly full|std|no",
      'case "${OCAML_SA_DCE:-full}" in' in compile_sh
      and "full|std|no)" in compile_sh)
check("unknown DCE value dies loudly",
      "unknown OCAML_SA_DCE" in compile_sh
      and "exit 2" in compile_sh)
check("frontend parses --no-dce to Dce.No",
      '"--no-dce" :: rest -> set_dce_mode Dce.No' in main_ml)

start = flat.find("死代码消除默认 full")
end = flat.find("想看读数给 --dce-stats", start)
para = flat[start:end] if start != -1 and end != -1 else ""
check("README DCE paragraph found", bool(para))
check("README names OCAML_SA_NO_DCE=1 alias",
      "OCAML_SA_NO_DCE=1" in para and "别名" in para)
check("README says alias only when DCE unset",
      "只在 OCAML_SA_DCE 未设时生效" in para)
check("README says NO_DCE=0 does not turn off",
      "=0 不关" in para)
check("README says unknown DCE value fails loudly",
      "未知 DCE 值响亮退出" in para)

check("README scripts index lists this audit",
      "scripts/dce_env_claim_audit.py" in readme)
check("ci.yml runs this audit",
      "scripts/dce_env_claim_audit.py" in
      read(".github/workflows/ci.yml"))

print("%d checks, %d failed" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
