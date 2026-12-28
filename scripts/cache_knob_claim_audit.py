#!/usr/bin/env python3
"""Audit: the build-cache/scheduling knobs are in the README.

Four switches README never mentioned steer the build caches and
their scheduling: OCAML_SA_NO_DCE_CACHE drops only the DCE
summary cache while the unit cache stays, OCAML_SA_DCE_WARM
opts in that many summary warmers (off by default, a positive
number opts in, unset/zero/unparsable is silently off, and
jobs <= 1 forces it off), OCAML_SA_NO_BUNDLE_OVERLAP=1 joins
the bundle serially exactly as the old driver did for A/B
(jobs < 2 is serial anyway), and OCAML_SA_BACKEND_PROFILE_LOG
appends the backend [timing]/[profile] lines the splitter
otherwise swallows (empty is off, append only). A fifth name,
OCAML_SA_BACKEND_CACHE, is retired: nothing reads it any more,
it survives only in a historical comment in split_units.py,
and the backend cache is on by default with OCAML_SA_NO_CACHE
as the off switch -- setting it changes nothing, and README
not saying so invites people to flip a dead switch.

Pinned, 2026-12-28:
- NO_DCE_CACHE and NO_BUNDLE_OVERLAP go through env_on
  (unset, empty or "0" is off, anything else on);
- NO_DCE_CACHE only removes the dce subdirectory of the
  cache dir; NO_CACHE already took the whole directory away;
- NO_DCE_CACHE is in frontend_cache.py's ENV_KEYS, so a hot
  build cannot replay the old setting; DCE_WARM and
  NO_BUNDLE_OVERLAP are scheduling only and stay out;
- DCE_WARM: jobs <= 1 forces 0, otherwise max 0 of the parsed
  value with unparsable defaulting to 0 -- silently off;
- bundle overlap needs jobs >= 2 and the NO_ switch off;
- BACKEND_PROFILE_LOG appends the whole backend stderr when
  set non-empty, unset/empty changes nothing;
- BACKEND_CACHE is read nowhere: its only mention outside
  this audit is the historical split_units.py comment, and
  the backend cache defaults on behind NO_CACHE;
- README's usage block names all five with those semantics,
  including the retired warning;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/cache_knob_claim_audit.py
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
split_py = read("scripts/split_units.py")
cache_py = read("scripts/frontend_cache.py")
ci = read(".github/workflows/ci.yml")

# --- source semantics -------------------------------------------------------
check("main env_on spelling: unset, empty or 0 is off",
      'let env_on name =\n'
      '    match Sys.getenv_opt name with Some ("" | "0") | None '
      '-> false | Some _ -> true' in main_ml)
check("NO_DCE_CACHE removes only the dce cache subdirectory",
      '| Some d when not (env_on "OCAML_SA_NO_DCE_CACHE") ->\n'
      '          let d = Filename.concat d "dce" in' in main_ml)
check("NO_CACHE is what takes the whole cache directory away",
      'OCAML_SA_NO_CACHE\n'
      '       already took the directory away; '
      'OCAML_SA_NO_DCE_CACHE is for' in main_ml)
check("NO_DCE_CACHE is in frontend_cache ENV_KEYS",
      '"OCAML_SA_NO_DCE_CACHE"' in cache_py)
check("DCE_WARM and NO_BUNDLE_OVERLAP stay out of ENV_KEYS",
      '"OCAML_SA_DCE_WARM"' not in cache_py
      and '"OCAML_SA_NO_BUNDLE_OVERLAP"' not in cache_py)
check("DCE_WARM: jobs <= 1 forces the warmer off",
      "let warm_limit =\n      if jobs <= 1 then 0" in main_ml)
check("DCE_WARM: unparsable or negative silently means off",
      '| Some v -> max 0 (Option.value (int_of_string_opt v) '
      '~default:0)' in main_ml)
check("DCE_WARM comment: positive opts in, rest means off",
      "OCAML_SA_DCE_WARM to a positive number opts in with that"
      in main_ml
      and "unset, zero, or unparsable means off" in main_ml)
check("bundle overlap needs jobs >= 2 and NO_BUNDLE_OVERLAP off",
      'jobs >= 2 && not (env_on "OCAML_SA_NO_BUNDLE_OVERLAP")'
      in main_ml)
check("NO_BUNDLE_OVERLAP joins serially as the old driver did",
      "OCAML_SA_NO_BUNDLE_OVERLAP=1 joins in [gen_bundle] "
      "exactly as" in main_ml)
check("BACKEND_PROFILE_LOG appends backend stderr when set",
      'profile_log = os.environ.get("OCAML_SA_BACKEND_PROFILE_LOG")'
      in split_py
      and 'with open(profile_log, "a") as fh:\n'
      '            fh.write(r.stderr)' in split_py)
check("BACKEND_PROFILE_LOG comment: unset changes nothing",
      "Unset, nothing changes." in split_py)
check("BACKEND_CACHE survives only as a historical comment",
      split_py.count("OCAML_SA_BACKEND_CACHE") == 1
      and "(OCAML_SA_BACKEND_CACHE=1), because there its"
      in split_py
      and "OCAML_SA_BACKEND_CACHE" not in main_ml
      and "OCAML_SA_BACKEND_CACHE" not in cache_py)
check("backend cache defaults on, NO_CACHE is the off switch",
      "is back on by default and OCAML_SA_NO_CACHE=1 is the off"
      in split_py)

# --- README claims ----------------------------------------------------------
for knob in ("OCAML_SA_NO_DCE_CACHE", "OCAML_SA_DCE_WARM",
             "OCAML_SA_NO_BUNDLE_OVERLAP",
             "OCAML_SA_BACKEND_PROFILE_LOG",
             "OCAML_SA_BACKEND_CACHE"):
    check("README names %s" % knob, knob in flat)
check("README: NO_DCE_CACHE drops only the summary cache",
      "OCAML_SA_NO_DCE_CACHE=1 只关 DCE summary 缓存" in flat)
check("README: DCE_WARM default off, bad value silently off",
      "OCAML_SA_DCE_WARM 默认关" in flat
      and "写错、零或未设都静默关" in flat)
check("README: DCE_WARM forced off at jobs not above 1",
      "jobs 不大于 1 时恒关" in flat)
check("README: NO_BUNDLE_OVERLAP serial join for A/B",
      "OCAML_SA_NO_BUNDLE_OVERLAP=1 回旧式串行 join bundle"
      in flat)
check("README: BACKEND_PROFILE_LOG appends, empty is off",
      "OCAML_SA_BACKEND_PROFILE_LOG=path 追加后端" in flat
      and "空为关、只追加不截断" in flat)
check("README: BACKEND_CACHE retired, setting it does nothing",
      "OCAML_SA_BACKEND_CACHE 已退役" in flat
      and "设了也不生效" in flat)
check("README scripts index lists this audit",
      "scripts/cache_knob_claim_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/cache_knob_claim_audit.py" in ci)

print("%d/%d checks passed" % (CHECKS[0] - len(FAILS), CHECKS[0]))
sys.exit(1 if FAILS else 0)
