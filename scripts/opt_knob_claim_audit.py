#!/usr/bin/env python3
"""Audit: the optimisation bisection knobs are in the README.

Twelve NO_* switches README never mentioned each turn off one
size/speed optimisation for one-binary A/B measurement:
alloc helpers, tag-specialised blk variants, the modify-field
helper, dead shadow-spill elimination for blk operands, copy
propagation, backward copy propagation, shared return-1 exit,
call facts, condition-context generation, literal headers,
the v_gc rename and tick slimming. Plus OCAML_SA_FIELD_COPY_MIN,
the kept-field threshold for record-update copies (default 8,
0 disables, bad value loud). All thirteen sit in
frontend_cache.py's ENV_KEYS, so a hot build cannot replay the
old setting; the twelve NO_* go through env_flag (unset, empty
or "0" is off, anything else on -- so =0 does not disable the
optimisation).

Pinned, 2026-12-28:
- each NO_* is read exactly as not (env_flag "OCAML_SA_NO_...")
  in bin/main.ml (dead-spill in bin/dce.ml);
- env_flag spelling in both files;
- FIELD_COPY_MIN: default 8, 0 disables, negative/unparsable
  fails loudly naming the variable;
- all thirteen names are in frontend_cache.py's ENV_KEYS;
- README's usage block names all thirteen with those semantics;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/opt_knob_claim_audit.py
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
main_ml = read("bin/main.ml")
dce_ml = read("bin/dce.ml")
cache_py = read("scripts/frontend_cache.py")
ci = read(".github/workflows/ci.yml")

MAIN_KNOBS = ("OCAML_SA_NO_ALLOC_HELPER",
              "OCAML_SA_NO_BLK_TAG_VARIANT",
              "OCAML_SA_NO_MODIFY_HELPER",
              "OCAML_SA_NO_COPY_PROP",
              "OCAML_SA_NO_BACKWARD_COPY",
              "OCAML_SA_NO_RET1_SHARE",
              "OCAML_SA_NO_CALL_FACTS",
              "OCAML_SA_NO_GEN_COND",
              "OCAML_SA_NO_LIT_HDR",
              "OCAML_SA_NO_VGC_RENAME",
              "OCAML_SA_NO_TICK_SLIM")
ALL_KNOBS = MAIN_KNOBS + ("OCAML_SA_NO_DEAD_SPILL_BLK",
                          "OCAML_SA_FIELD_COPY_MIN")

# --- source semantics -------------------------------------------------------
check("main env_flag spelling: unset, empty or 0 is off",
      'let env_flag name =\n'
      '  match Sys.getenv_opt name with Some ("" | "0") | None '
      '-> false | Some _ -> true' in main_ml)
check("dce env_flag spelling matches",
      'let env_flag name =\n'
      '  match Sys.getenv_opt name with Some ("" | "0") | None '
      '-> false | Some _ -> true' in dce_ml)
for knob in MAIN_KNOBS:
    check("%s read as not (env_flag ...) in main.ml" % knob,
          'not (env_flag "%s")' % knob in main_ml)
check("NO_DEAD_SPILL_BLK read as not (env_flag ...) in dce.ml",
      'not (env_flag "OCAML_SA_NO_DEAD_SPILL_BLK")' in dce_ml)
check("FIELD_COPY_MIN default 8, 0 disables",
      "OCAML_SA_FIELD_COPY_MIN sets the kept-field threshold "
      "(default\n   8); 0 disables." in main_ml
      and '| None -> 8' in main_ml)
check("FIELD_COPY_MIN bad value fails loudly naming the variable",
      '"ocaml-sa: OCAML_SA_FIELD_COPY_MIN is not a field count: "'
      in main_ml
      and "| Some n when n >= 0 -> n" in main_ml)
for knob in ALL_KNOBS:
    check("%s is in frontend_cache ENV_KEYS" % knob,
          '"%s"' % knob in cache_py)

# --- README claims ----------------------------------------------------------
for knob in ALL_KNOBS:
    check("README names %s" % knob, knob in flat)
check("README: NO_* family is one-binary A/B bisection",
      "优化二分开关" in flat and "一个二进制做 A/B" in flat)
check("README: =0 does not disable the optimisation",
      "=0 不关优化" in flat)
check("README: whole family in frontend cache env keys",
      "全族进 frontend cache 环境键" in flat)
check("README: FIELD_COPY_MIN default 8, 0 disables, bad loud",
      "OCAML_SA_FIELD_COPY_MIN" in flat
      and "默认 8、=0 关" in flat
      and "写错响亮报错" in flat)
check("README scripts index lists this audit",
      "scripts/opt_knob_claim_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/opt_knob_claim_audit.py" in ci)

print("%d/%d checks passed" % (CHECKS[0] - len(FAILS), CHECKS[0]))
sys.exit(1 if FAILS else 0)
