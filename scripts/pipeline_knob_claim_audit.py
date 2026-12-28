#!/usr/bin/env python3
"""Audit: the pipeline knobs are in the README.

Eleven switches README never mentioned gate the compile
pipeline rather than one optimisation: OCAML_SA_EXITS (the
backend-exit capability list), OCAML_SA_SHAPE_DCE (the one
default-on boolean, off only at "0"), seven NO_* same-binary
A/B switches (state blobs, index streaming, splice positional
lookup, split-stream version, meta index, worker pool, split
index), OCAML_SA_WORKER_SPACE_OVERHEAD (worker/bundle GC
space_overhead, bad value silently ignored) and
OCAML_SA_SPLIT_TIMING (splitter phase wall-clock).

Pinned, 2026-12-28:
- EXITS: six known names, five on by default (itimer off),
  a set value replaces the list, unknown name exits 2 loudly;
- SHAPE_DCE read as getenv_opt <> Some "0" in bin/dce.ml;
- the NO_* reads and their env_flag/env_on spelling in
  bin/main.ml, bin/dce.ml and scripts/split_units.py;
- WORKER_SPACE_OVERHEAD: default 1000 without OCAMLRUNPARAM,
  unparsable value ignored, in both worker and bundle child;
- EXITS, SHAPE_DCE and the four split/state NO_* are in
  frontend_cache.py's ENV_KEYS; the other five are not;
- README's usage block names all eleven with those semantics;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/pipeline_knob_claim_audit.py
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
split_py = read("scripts/split_units.py")
cache_py = read("scripts/frontend_cache.py")
ci = read(".github/workflows/ci.yml")

ALL_KNOBS = ("OCAML_SA_EXITS", "OCAML_SA_SHAPE_DCE",
             "OCAML_SA_NO_STATE_BLOBS", "OCAML_SA_NO_INDEX_STREAM",
             "OCAML_SA_NO_SPLICE_POSITIONAL",
             "OCAML_SA_NO_SPLIT_SPLICE", "OCAML_SA_NO_META_INDEX",
             "OCAML_SA_NO_WORKER_POOL", "OCAML_SA_NO_SPLIT_INDEX",
             "OCAML_SA_WORKER_SPACE_OVERHEAD",
             "OCAML_SA_SPLIT_TIMING")
IN_CACHE_KEYS = ("OCAML_SA_EXITS", "OCAML_SA_SHAPE_DCE",
                 "OCAML_SA_NO_SPLIT_SPLICE",
                 "OCAML_SA_NO_STATE_BLOBS",
                 "OCAML_SA_NO_SPLICE_POSITIONAL",
                 "OCAML_SA_NO_INDEX_STREAM")
NOT_IN_CACHE_KEYS = tuple(k for k in ALL_KNOBS
                          if k not in IN_CACHE_KEYS)

# --- source semantics -------------------------------------------------------
check("EXITS: six known capability names",
      '[ ("signals", 1); ("sigmask", 2); ("itimer", 4); '
      '("ioctl", 8);' in main_ml
      and '("pty_fd", 16); ("term_restore", 32) ]' in main_ml)
check("EXITS: unset defaults five on, itimer off",
      '[ "signals"; "sigmask"; "ioctl"; "pty_fd"; '
      '"term_restore" ]' in main_ml)
check("EXITS: unknown name exits 2 loudly",
      '"ocaml-sa: unknown backend exit %s (known: %s)\\n"'
      in main_ml and "exit 2" in main_ml)
check("SHAPE_DCE: default-on, off only at 0",
      'let shape_enabled = Sys.getenv_opt "OCAML_SA_SHAPE_DCE" '
      '<> Some "0"' in dce_ml)
check("NO_STATE_BLOBS read via env_flag in dce.ml",
      'if env_flag "OCAML_SA_NO_STATE_BLOBS" then' in dce_ml)
check("NO_INDEX_STREAM read via env_flag in dce.ml",
      'when not (env_flag "OCAML_SA_NO_INDEX_STREAM")' in dce_ml)
check("NO_SPLICE_POSITIONAL read via env_flag in dce.ml",
      'not (env_flag "OCAML_SA_NO_SPLICE_POSITIONAL")' in dce_ml)
check("NO_SPLIT_SPLICE read via env_flag in main.ml",
      'not (env_flag "OCAML_SA_NO_SPLIT_SPLICE")' in main_ml)
check("NO_META_INDEX read via env_on in main.ml",
      'let meta_index_on = not (env_on "OCAML_SA_NO_META_INDEX")'
      in main_ml)
check("NO_WORKER_POOL read via env_on in main.ml",
      'let pool_on = not (env_on "OCAML_SA_NO_WORKER_POOL")'
      in main_ml)
check("NO_SPLIT_INDEX read in split_units.py, twice",
      split_py.count('os.environ.get("OCAML_SA_NO_SPLIT_INDEX") '
                     'not in (None, "", "0")') == 2)
check("SPLIT_TIMING read in split_units.py",
      'split_timing = os.environ.get("OCAML_SA_SPLIT_TIMING") '
      'not in (None, "", "0")' in split_py)
check("WORKER_SPACE_OVERHEAD: both children, default 1000, "
      "bad value ignored",
      main_ml.count('Sys.getenv_opt '
                    '"OCAML_SA_WORKER_SPACE_OVERHEAD"') == 2
      and main_ml.count("Gc.space_overhead = 1000") == 2
      and main_ml.count("| None -> ())") >= 2)
for knob in IN_CACHE_KEYS:
    check("%s is in frontend_cache ENV_KEYS" % knob,
          '"%s"' % knob in cache_py)
for knob in NOT_IN_CACHE_KEYS:
    check("%s is not in frontend_cache ENV_KEYS" % knob,
          '"%s"' % knob not in cache_py)

# --- README claims ----------------------------------------------------------
for knob in ALL_KNOBS:
    check("README names %s" % knob, knob in flat)
check("README: EXITS default five on, itimer off, typo loud",
      "未设时除 itimer 外五项默认开" in flat
      and "写错名字响亮报错 exit 2" in flat)
check("README: SHAPE_DCE only =0 turns it off",
      "OCAML_SA_SHAPE_DCE 是唯一默认开的布尔开关，只有 =0 关"
      in flat)
check("README: WORKER_SPACE_OVERHEAD bad value silently ignored",
      "写错静默忽略、 不响亮报错" in flat)
check("README: cache-key split stated",
      "进 frontend cache 环境键， 翻开关热编不串档；其余五项"
      in flat)
check("README scripts index lists this audit",
      "scripts/pipeline_knob_claim_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/pipeline_knob_claim_audit.py" in ci)

print("%d/%d checks passed" % (CHECKS[0] - len(FAILS), CHECKS[0]))
sys.exit(1 if FAILS else 0)
