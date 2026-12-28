#!/usr/bin/env python3
"""Static audit of every OCAML_SA_* environment knob (2026-12-28).

The knobs live in four places that drift independently: the frontend
(bin/main.ml, bin/dce.ml, bin/spawn_plan.ml), the generated runtime
template inside bin/main.ml, compile.sh plus scripts/split_units.py,
and the documentation (README.md) plus the frontend cache key
(scripts/frontend_cache.py ENV_KEYS).  This audit pins the agreements
that have each bitten once:

- Boolean knobs share one spelling everywhere: unset, empty, or "0"
  is off, anything else is on.  Presence semantics (set to "0" still
  disables the feature, OCAML_SA_WASM_PROFILE=0 still turns the wasm
  profile on) were the drift this audit was written for.  The one
  default-on knob, OCAML_SA_SHAPE_DCE, is off only at "0" and is
  allowlisted by name.
- OCAML_SA_EXITS validates names exactly like --exits does; a typo
  must not silently drop every backend exit.
- Numeric frontend knobs fail loudly naming the knob instead of a
  bare int_of_string crash (FN_LIMIT) or a silent default (JOBS).
  JOBS=0 keeps meaning auto, matching the python side.
- compile.sh and split_units.py read booleans with the same
  empty/"0"-is-off rule.
- frontend_cache ENV_KEYS covers every switch that changes emitted
  SA, and every key it lists is a knob something actually reads.
- Every OCAML_SA_* name README mentions is implemented somewhere.
- Runtime GC knobs: the name length handed to ocaml_gc_env matches
  the @const string, and the parser keeps its overflow cap.

Run: python3 scripts/env_knob_audit.py   (exit 0 = all green)
"""

import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


main_ml = read("bin/main.ml")
dce_ml = read("bin/dce.ml")
spawn_ml = read("bin/spawn_plan.ml")
compile_sh = read("compile.sh")
split_units = read("scripts/split_units.py")
frontend_cache = read("scripts/frontend_cache.py")
readme = read("README.md")

failures = []
checks = 0


def check(name, ok, detail=""):
    global checks
    checks += 1
    if ok:
        print("ok   %s" % name)
    else:
        failures.append(name)
        print("FAIL %s %s" % (name, detail))


# --- boolean spelling in the frontend -------------------------------------
presence = re.compile(
    r'Sys\.getenv_opt "(OCAML_SA_[A-Z0-9_]+)"\s*(= None|<> None|= Some "1")')
for label, text in (("main.ml", main_ml), ("dce.ml", dce_ml)):
    hits = presence.findall(text)
    check("%s: no presence-semantics boolean knobs" % label, not hits,
          "still present: %s" % (hits,))
    check("%s: env_flag helper with empty/0-is-off" % label,
          'let env_flag name =' in text
          and 'Some ("" | "0") | None -> false' in text)

# The default-on exception stays exactly one and stays spelled =0-off.
check("dce.ml: SHAPE_DCE is the only default-on knob",
      dce_ml.count('<> Some "0"') == 1
      and 'Sys.getenv_opt "OCAML_SA_SHAPE_DCE" <> Some "0"' in dce_ml)

# PROFILE is a path, not a boolean: empty must mean off in both readers.
check("main.ml: PROFILE empty is off for accounting too",
      'Sys.getenv_opt "OCAML_SA_PROFILE" <> None' not in main_ml)

# --- EXITS validation ------------------------------------------------------
check("main.ml: OCAML_SA_EXITS validates like --exits",
      main_ml.count("unknown backend exit") >= 2,
      "found %d validation sites" % main_ml.count("unknown backend exit"))

# --- numeric frontend knobs ------------------------------------------------
fn_block = re.search(r'let fn_limit =.*?\n(?=\(\*|let )', main_ml, re.S)
check("main.ml: FN_LIMIT guarded and loud",
      bool(fn_block) and "int_of_string_opt" in fn_block.group(0)
      and "OCAML_SA_FN_LIMIT is not a line count" in fn_block.group(0))
jobs_block = re.search(r'let jobs =.*?\n    in\n', main_ml, re.S)
check("main.ml: JOBS bad value is loud, 0 stays auto",
      bool(jobs_block)
      and "OCAML_SA_JOBS is not a job count" in jobs_block.group(0)
      and '| None | Some "0" -> 4' in jobs_block.group(0))

# --- shell and python booleans ---------------------------------------------
for knob in ("OCAML_SA_NO_CACHE", "OCAML_SA_STOCK_CMI", "OCAML_SA_KEEP_SA"):
    check("compile.sh: %s empty/0 is off" % knob,
          ('"${%s}" != "0"' % knob) in compile_sh
          or ('"${%s}" = "0"' % knob) in compile_sh)
check("compile.sh: OCAML_SA_SEPARATE=0 is off",
      'if [ "$SEPARATE" = "0" ]; then SEPARATE=""; fi' in compile_sh)
check("split_units.py: LEGACY_STRIP empty/0 is off",
      'os.environ.get("OCAML_SA_LEGACY_STRIP") not in (None, "", "0")'
      in split_units)
check("split_units.py: SEPARATE_STATS empty/0 is off",
      'bool(os.environ.get("OCAML_SA_SEPARATE_STATS"))' not in split_units)

# No python reader may use bare truthiness for a boolean knob: the
# value knobs (paths, counts) all pass a default or compare, so a
# bare get() in a boolean position is the presence drift again.
py_presence = []
for rel in ("scripts/split_units.py", "scripts/frontend_cache.py",
            "scripts/project_cmi.py"):
    for m in re.finditer(
            r'(?:bool\(|if |if not |and not |or )os\.environ\.get'
            r'\("(OCAML_SA_[A-Z0-9_]+)"\)(?!\s+(?:not )?in )', read(rel)):
        py_presence.append((rel, m.group(1)))
check("scripts/*.py: no presence-semantics boolean knobs",
      not py_presence, "still present: %s" % (py_presence,))

# --- frontend cache key coverage -------------------------------------------
env_keys = re.findall(r'"(OCAML_SA_[A-Z0-9_]+)"',
                      frontend_cache.split("ENV_KEYS = [")[1].split("]")[0])
emission_switches = [
    "OCAML_SA_NO_SPLIT_SPLICE", "OCAML_SA_NO_STATE_BLOBS",
    "OCAML_SA_NO_SPLICE_POSITIONAL", "OCAML_SA_NO_INDEX_STREAM",
    "OCAML_SA_NO_TICK_SLIM", "OCAML_SA_WASM_PROFILE",
    "OCAML_SA_NO_FLOAT_UNBOX", "OCAML_SA_EXITS", "OCAML_SA_FN_LIMIT",
]
missing = [k for k in emission_switches if k not in env_keys]
check("frontend_cache: ENV_KEYS covers emission switches", not missing,
      "missing %s" % (missing,))

implemented = set(re.findall(r'OCAML_SA_[A-Z0-9_]+',
                             main_ml + dce_ml + spawn_ml + compile_sh
                             + split_units))
stale_keys = [k for k in env_keys if k not in implemented]
check("frontend_cache: every ENV_KEY is a real knob", not stale_keys,
      "stale %s" % (stale_keys,))

# --- README names are implemented -------------------------------------------
readme_knobs = sorted(set(re.findall(r'OCAML_SA_[A-Z0-9_]+', readme)))
unimplemented = [k for k in readme_knobs if k not in implemented]
check("README: every named knob is implemented", not unimplemented,
      "unimplemented %s" % (unimplemented,))

# --- runtime GC knobs --------------------------------------------------------
consts = dict(re.findall(
    r'@const (OCAML_[A-Z0-9_]+) = utf8:"(OCAML_SA_[A-Z0-9_]+)"', main_ml))
calls = re.findall(r'call @ocaml_gc_env\(&(OCAML_[A-Z0-9_]+), (\d+)\)',
                   main_ml)
bad_len = [(c, n, consts.get(c)) for c, n in calls
           if c in consts and int(n) != len(consts[c])]
check("runtime: ocaml_gc_env name lengths match @const strings",
      not bad_len and len(calls) >= 13,
      "bad %s, calls %d" % (bad_len, len(calls)))
check("runtime: gc env parser keeps overflow cap and loud bad value",
      "1099511627776" in main_ml and "OCAML_GC_BADENV" in main_ml)
runtime_flags = ["OCAML_SA_GC_OFF", "OCAML_SA_GC_POISON",
                 "OCAML_SA_GC_VERBOSE", "OCAML_SA_GC_NO_RETURN"]
check("runtime: GC boolean knobs are >0, so =0 is off",
      all(k in consts.values() for k in runtime_flags))

# --- inventory (printed, and the counts are pinned loosely) ------------------
frontend_knobs = sorted(set(re.findall(
    r'(?:Sys\.getenv_opt|env_flag|env_on) "(OCAML_SA_[A-Z0-9_]+)"',
    main_ml + dce_ml + spawn_ml)))
print("inventory: frontend %d knobs, runtime %d, compile.sh %d, "
      "ENV_KEYS %d, README %d"
      % (len(frontend_knobs), len(consts),
         len(set(re.findall(r'OCAML_SA_[A-Z0-9_]+', compile_sh))),
         len(env_keys), len(readme_knobs)))
check("inventory: frontend knob count in expected band",
      55 <= len(frontend_knobs) <= 90, "got %d" % len(frontend_knobs))

print("%d/%d checks passed" % (checks - len(failures), checks))
sys.exit(1 if failures else 0)
