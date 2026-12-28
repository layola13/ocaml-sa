#!/usr/bin/env python3
"""Audit: the readable-names switch is documented in the usage block.

The frontend spells reserved registers and labels short by
default (v_sh, v_ab, L_XR and kin -- the shipping, fast form)
and expands them at the output boundary under --readable-names
or OCAML_SA_READABLE_NAMES=1 for debugging. The price: a
readable build drops the split index (its offsets describe the
short text), so a separate build's splitter falls back to
reading the text, slow and correct. compile.sh does not pass
the flag through, so through compile.sh the environment
variable is the way. README's usage block named none of this:
a reader debugging a .sa had no way to find the long spelling,
and no warning that a readable separate build gets slower.

Pinned, 2026-12-28:
- the frontend parses --readable-names and defaults it from
  OCAML_SA_READABLE_NAMES with the boolean spelling;
- the expansion table maps the short spellings to the long
  ones (v_sh to v_shadow, v_ab to v_argbuf, L_XR to L_EXNRET);
- a readable build drops the split index in both the stream
  and the .sa-plus-.idx paths;
- compile.sh does not pass --readable-names through;
- README's usage block names the switch, the env spelling,
  the compile.sh route, and the dropped-index price;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/readable_names_claim_audit.py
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

check("frontend defaults readable_names from the env switch",
      'let readable_names = ref (env_on "OCAML_SA_READABLE_NAMES")'
      in main_ml)
check("frontend parses --readable-names",
      '"--readable-names" :: rest -> readable_names := true'
      in main_ml)
check("expansion table maps short spellings to long ones",
      '("v_sh", "v_shadow")' in main_ml
      and '("v_ab", "v_argbuf")' in main_ml
      and '("L_XR", "L_EXNRET")' in main_ml)
check("readable stream build sends an empty index",
      '"ocaml-sa-split-stream 1 0 %d\\n"' in main_ml
      and "readable_expand (Dce.output_contents sa)" in main_ml)
check("readable .sa build drops the .idx",
      "match (if !readable_names then None else split_index) with"
      in main_ml)
check("compile.sh does not pass --readable-names through",
      "--readable-names" not in compile_sh)

start = flat.find("常用环境变量")
end = flat.find("wasm 档（v2）", start)
para = flat[start:end] if start != -1 and end != -1 else ""
check("README usage env paragraph found", bool(para))
check("README names the env switch and the long spelling",
      "OCAML_SA_READABLE_NAMES=1" in para and "v_shadow" in para)
check("README says compile.sh goes through the env switch",
      "经 compile.sh 用环境变量" in para)
check("README names the dropped-index price",
      "丢 split index" in para and "慢但正确" in para)

check("README scripts index lists this audit",
      "scripts/readable_names_claim_audit.py" in readme)
check("ci.yml runs this audit",
      "scripts/readable_names_claim_audit.py" in
      read(".github/workflows/ci.yml"))

print("%d checks, %d failed" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
