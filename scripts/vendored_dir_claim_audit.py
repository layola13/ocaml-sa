#!/usr/bin/env python3
"""Audit: the vendored-directory overrides are documented.

The frontend finds its vendored stdlib, vendored libraries and
library .cmi directory through candidate lists, each headed by
an environment override (OCAML_SA_STDLIB, OCAML_SA_LIBRARIES,
OCAML_SA_LIBRARY_CMI) -- the same names its not-found errors
tell the user to set. The override is not unconditional: it is
only the first candidate and still has to pass a sentinel-file
check (list.ml, notty/notty.ml, notty.cmi), so pointing it at
the wrong directory silently falls through to the relative and
executable-relative candidates instead of failing loudly.
README's usage block named none of the three switches: a
reader who moved the frontend or the directories had no way
to point it at them, and no warning that a wrong override is
ignored rather than reported.

Pinned, 2026-12-28:
- each override heads its candidate list in bin/main.ml, ahead
  of the relative and executable-relative candidates;
- each candidate still has to pass its sentinel-file check;
- the not-found errors name the switch to set;
- compile.sh exports OCAML_SA_LIBRARY_CMI itself;
- README's usage block names the three switches, the sentinel
  check, the silent fall-through, and the compile.sh export;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/vendored_dir_claim_audit.py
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


def fn_slice(start_marker, end_marker):
    start = main_ml.find(start_marker)
    end = main_ml.find(end_marker, start)
    return main_ml[start:end] if start != -1 and end != -1 else ""


stdlib_fn = fn_slice("let vendored_dir ()", "let libraries_dir ()")
libraries_fn = fn_slice("let libraries_dir ()", "let library_cmi_dir ()")
cmi_fn = fn_slice("let library_cmi_dir ()", "let readable_expand")

check("OCAML_SA_STDLIB heads the stdlib candidates",
      0 <= stdlib_fn.find('Sys.getenv_opt "OCAML_SA_STDLIB"')
      < stdlib_fn.find('@ [ "stdlib";')
      < stdlib_fn.find('"../../../stdlib"'))
check("stdlib candidate must contain list.ml",
      'Filename.concat d "list.ml"' in stdlib_fn)
check("OCAML_SA_LIBRARIES heads the libraries candidates",
      0 <= libraries_fn.find('Sys.getenv_opt "OCAML_SA_LIBRARIES"')
      < libraries_fn.find('@ [ "libraries";')
      < libraries_fn.find('"../../../libraries"'))
check("libraries candidate must contain notty/notty.ml",
      'Filename.concat d "notty/notty.ml"' in libraries_fn)
check("OCAML_SA_LIBRARY_CMI heads the library-cmi candidates",
      0 <= cmi_fn.find('Sys.getenv_opt "OCAML_SA_LIBRARY_CMI"')
      < cmi_fn.find('@ [ "_build/ocaml-sa-libraries";')
      < cmi_fn.find('"../../ocaml-sa-libraries"'))
check("library-cmi candidate must contain notty.cmi",
      'Filename.concat d "notty.cmi"' in cmi_fn)
check("not-found errors name the switch to set",
      r"set OCAML_SA_STDLIB\n" in main_ml
      and r"set OCAML_SA_LIBRARIES\n" in main_ml
      and r"OCAML_SA_LIBRARY_CMI\n" in main_ml)
check("compile.sh exports OCAML_SA_LIBRARY_CMI itself",
      'export OCAML_SA_LIBRARY_CMI="$LIB_CMI"' in compile_sh)

start = flat.find("常用环境变量")
end = flat.find("wasm 档（v2）", start)
para = flat[start:end] if start != -1 and end != -1 else ""
check("README usage env paragraph found", bool(para))
check("README names the three directory overrides",
      "OCAML_SA_STDLIB" in para
      and "OCAML_SA_LIBRARIES" in para
      and "OCAML_SA_LIBRARY_CMI" in para)
check("README names the sentinel-file check",
      "哨兵文件校验" in para and "list.ml" in para
      and "notty/notty.ml" in para and "notty.cmi" in para)
check("README warns a wrong override falls through silently",
      "指错目录不响亮报错" in para and "落到相对目录" in para)
check("README says compile.sh exports the cmi override itself",
      "library-cmi 由脚本自动导出" in para)

check("README scripts index lists this audit",
      "scripts/vendored_dir_claim_audit.py" in readme)
check("ci.yml runs this audit",
      "scripts/vendored_dir_claim_audit.py" in
      read(".github/workflows/ci.yml"))

print("%d checks, %d failed" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
