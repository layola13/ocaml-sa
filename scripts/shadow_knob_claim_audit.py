#!/usr/bin/env python3
"""Audit: the nine shadow-frame knobs are in the README.

The DCE emission pass reads nine shadow-frame switches README
never mentioned: six bisection kill switches
(OCAML_SA_NO_SHADOW_SHRINK keeps the generator-sized frame,
OCAML_SA_NO_SHADOW_REUSE ignores the slot colouring and compacts
alone, OCAML_SA_NO_SHADOW_INLINE keeps the push call everywhere,
OCAML_SA_NO_SHADOW_OUTLINE restores the inlined entry whole,
OCAML_SA_NO_SHADOW_LEAF keeps the older leaf entry,
OCAML_SA_NO_SHADOW_ZERO_ELIDE keeps every zero store) and three
thresholds (OCAML_SA_SHADOW_INLINE_MAX, default 16;
OCAML_SA_SHADOW_OUTLINE_MAX, default 16;
OCAML_SA_SHADOW_ZERO_HELPER_MIN, default 3, 0 keeps the caller
stores). Anyone bisecting frame size or entry cost had no way to
find them, and no warning that the whole family only rewrites
under DCE Full -- std/no keep a live function's entry exactly as
generated, so flipping them there measures nothing.

Pinned, 2026-12-28:
- the six NO_ switches go through env_flag (unset, empty or "0"
  is off, anything else on) and negate the rewrite;
- every rewrite is gated on Full: shadow_*_on () is
  current_mode = Full && the switch;
- INLINE_MAX and OUTLINE_MAX default to 16, ZERO_HELPER_MIN to
  3; all three take a non-negative integer and fail loudly on
  anything else;
- ZERO_HELPER_MIN=0 keeps the caller zero stores (the off
  spelling for the helper hand-back);
- all nine are in frontend_cache.py's ENV_KEYS, so a hot build
  cannot replay the old setting;
- README's usage block names all nine with those semantics,
  including the Full-only warning;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/shadow_knob_claim_audit.py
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
dce_ml = read("bin/dce.ml")
cache_py = read("scripts/frontend_cache.py")
ci = read(".github/workflows/ci.yml")

# --- source semantics -------------------------------------------------------
check("dce env_flag spelling: unset, empty or 0 is off",
      'let env_flag name =\n'
      '  match Sys.getenv_opt name with Some ("" | "0") | None '
      '-> false | Some _ -> true' in dce_ml)
for var, knob in (("shadow_shrink", "OCAML_SA_NO_SHADOW_SHRINK"),
                  ("shadow_reuse", "OCAML_SA_NO_SHADOW_REUSE"),
                  ("shadow_inline", "OCAML_SA_NO_SHADOW_INLINE"),
                  ("shadow_outline", "OCAML_SA_NO_SHADOW_OUTLINE"),
                  ("shadow_leaf", "OCAML_SA_NO_SHADOW_LEAF")):
    check("%s negates %s through env_flag" % (var, knob),
          'let %s = not (env_flag "%s")' % (var, knob) in dce_ml)
check("shadow_zero_elide negates its NO_ switch through env_flag",
      'let shadow_zero_elide =\n'
      '  not (env_flag "OCAML_SA_NO_SHADOW_ZERO_ELIDE")' in dce_ml)
for var in ("shadow_shrink", "shadow_reuse", "shadow_inline",
            "shadow_outline", "shadow_leaf", "shadow_zero_elide"):
    check("%s_on gated on Full" % var,
          'let %s_on () = !current_mode = Full && %s' % (var, var)
          in dce_ml)
check("Std keeps a live entry exactly as generated",
      "The shadow rewrites are part of [Full]; [Std] keeps a live"
      in dce_ml)
for var, knob, default, err in (
        ("shadow_inline_max", "OCAML_SA_SHADOW_INLINE_MAX", 16,
         "is not a frame width"),
        ("shadow_outline_max", "OCAML_SA_SHADOW_OUTLINE_MAX", 16,
         "is not a frame width"),
        ("shadow_zero_helper_min", "OCAML_SA_SHADOW_ZERO_HELPER_MIN",
         3, "is not a store count")):
    check("%s default %d, non-negative int, loud on bad value"
          % (knob, default),
          'match Sys.getenv_opt "%s" with\n  | None -> %d'
          % (knob, default) in dce_ml
          and "| Some n when n >= 0 -> n" in dce_ml
          and '("%s %s: " ^ v)' % (knob, err) in dce_ml)
check("ZERO_HELPER_MIN=0 keeps the caller stores",
      "0 keeps the caller stores" in dce_ml
      and "shadow_zero_helper_min > 0" in dce_ml)
for knob in ("OCAML_SA_NO_SHADOW_SHRINK", "OCAML_SA_NO_SHADOW_REUSE",
             "OCAML_SA_NO_SHADOW_INLINE",
             "OCAML_SA_SHADOW_INLINE_MAX",
             "OCAML_SA_NO_SHADOW_OUTLINE",
             "OCAML_SA_SHADOW_OUTLINE_MAX",
             "OCAML_SA_NO_SHADOW_LEAF",
             "OCAML_SA_NO_SHADOW_ZERO_ELIDE",
             "OCAML_SA_SHADOW_ZERO_HELPER_MIN"):
    check("frontend cache key sees %s" % knob,
          '"%s"' % knob in cache_py)

# --- README claims ----------------------------------------------------------
for knob in ("OCAML_SA_NO_SHADOW_SHRINK", "OCAML_SA_NO_SHADOW_REUSE",
             "OCAML_SA_NO_SHADOW_INLINE",
             "OCAML_SA_NO_SHADOW_OUTLINE",
             "OCAML_SA_NO_SHADOW_LEAF",
             "OCAML_SA_NO_SHADOW_ZERO_ELIDE",
             "OCAML_SA_SHADOW_INLINE_MAX",
             "OCAML_SA_SHADOW_OUTLINE_MAX",
             "OCAML_SA_SHADOW_ZERO_HELPER_MIN"):
    check("README names %s" % knob, knob in flat)
for phrase in ("shadow 帧二分开关",
               "只在 DCE Full 生效",
               "std/no 档入口照生成样保留",
               "定的帧宽",
               "忽略槽位着色、只做压缩",
               "push 处处保留调用",
               "整段内联入口",
               "保留旧 leaf 入口",
               "保留全部零存",
               "内联帧宽阈值默认 16",
               "outline 零存转 memset 帧宽默认 16",
               "零存交 helper 最小存数默认 3",
               "=0 保留 caller 零存",
               "阈值须非负整数、写错响亮报错"):
    check("README claims: %s" % phrase, phrase in flat)

check("README scripts index lists this audit",
      "scripts/shadow_knob_claim_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/shadow_knob_claim_audit.py" in ci)

print("%d/%d checks green" % (CHECKS[0] - len(FAILS), CHECKS[0]))
sys.exit(1 if FAILS else 0)
